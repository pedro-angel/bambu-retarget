"""Printed joints: geometry, checks, strength, files."""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest
from manifold3d import Manifold, OpType

import joinery_catalog as cat
import joinery_core as c
import joinery_draw as draw
import joinery_strength as st
import sashimono

SKILL = Path(__file__).resolve().parents[1] / "skills" / "sashimono"
NAMES = list(cat.JOINTS)


def verdict(joint, play=0.10, play_up=0.20, holds=None):
    return sashimono.checks(joint, c.fitted(joint, play, play_up), play,
                            play_up, holds=holds)


def failures(found):
    return [t for ok, t in found if not ok]


# ---------- the catalog ----------

@pytest.mark.parametrize("name", NAMES)
def test_joint_passes_every_check(name):
    joint = cat.build(name)
    assert failures(verdict(joint, holds=cat.JOINTS[name]["holds"])) == []


@pytest.mark.parametrize("name", NAMES)
def test_the_catalog_says_exactly_what_the_shape_holds(name):
    assert set(c.Freedom(cat.build(name)).held()) == cat.JOINTS[name]["holds"]


@pytest.mark.parametrize("name", NAMES)
def test_strength_and_freedom_agree_on_what_is_open(name):
    joint = cat.build(name)
    s = st.Strength(joint, cell=2)
    for k, (force, moment) in c.cases(joint).items():
        held = np.isfinite(s.under(force, moment, "petg")["use"])
        assert held == (k in cat.JOINTS[name]["holds"]), k


@pytest.mark.parametrize("name", NAMES)
def test_the_skill_has_the_drawing_and_the_page_of_today(name):
    joint = cat.build(name)
    order = "; ".join(draw.order(joint))
    j = cat.JOINTS[name]
    page = (SKILL / "references" / "catalog.md").read_text() \
        .split(f"## {name}\n")[1].split("\n## ")[0]
    _, params = sashimono.used(name, {})
    for text in (j["japanese"], j["use"], j["free"], order, *(
            f"`{k}={v:.4g}`" for k, v in params.items())):
        assert text in page, f"run `sashimono docs`: {text}"
    svg = (SKILL / "blueprints" / f"{name}.svg").read_text()
    for label, p, q, *_ in joint.dims:
        size = np.linalg.norm(np.subtract(q, p))
        assert f">{label} {size:.4g}<" in svg, "run `sashimono docs`"


def test_everything_can_be_read_without_japanese(capsys):
    texts = [f.read_text() for f in SKILL.rglob("*")
             if f.suffix in (".md", ".svg", ".py")]
    texts += [run(capsys, "list")[1]]
    texts += [run(capsys, "show", n)[1] for n in NAMES]
    assert all(ord(ch) < 0x2E80 for t in texts for ch in t)


def test_the_japanese_name_works_too(capsys):
    assert len({j["japanese"] for j in cat.JOINTS.values()}) == len(NAMES)
    for name in NAMES:
        old = cat.JOINTS[name]["japanese"]
        assert run(capsys, "show", old) == run(capsys, "show", name)


def test_every_source_is_explained():
    text = (SKILL / "references" / "sources.md").read_text()
    for j in cat.JOINTS.values():
        for key in j["source"].split("; "):
            assert key in text or key.rsplit("-", 1)[0] in text, key


def test_a_joint_too_small_for_its_play_is_refused(capsys):
    for words in (["dovetail-splice", "w=10", "h=5"],
                  ["dovetail-splice", "w=12", "h=5", "--play", "0.2"],
                  ["gooseneck-splice", "w=6", "h=5"],
                  ["butterfly-key", "w=5", "h=5", "--play", "0.2"]):
        code, out = run(capsys, "make", *words)
        assert code == 1 and "slip past" in out, (words, out)
    code, out = run(capsys, "strength", "dovetail-splice", "w=10", "h=5", "--pull",
                    "4")
    assert code == 1 and "slip past" in out


@pytest.mark.parametrize("words", [
    ["sliding-dovetail", "w=200"], ["pinned-scarf", "length=200"],
    ["pinned-scarf", "length=160"]])
def test_a_long_joint_is_sound(words, capsys):
    code, out = run(capsys, "make", *words)
    assert code == 0, out


def test_a_thin_plate_may_twist_out_but_holds_its_pull(capsys):
    code, out = run(capsys, "make", "dovetail-splice", "w=60", "h=5")
    assert code == 0 and "lets it turn: twist+, twist-" in out
    code, out = run(capsys, "strength", "dovetail-splice", "w=60", "h=5",
                    "--pull", "50")
    assert code == 0, out
    code, out = run(capsys, "strength", "dovetail-splice", "w=60", "h=5",
                    "--pull", "50", "--twist", "0.01")
    assert code == 1 and "does not hold" in out


# ---------- the checks find what is wrong ----------

def two(a, b, **more):
    return c.Joint([c.Part("a", a, c.Z, end=-c.X), c.Part("b", b, c.Z,
                                                          end=c.X)],
                   "a", "b", c.X, c.Z, [(["b"], [(0, 0, 30)])], **more)


def test_a_plain_lap_does_not_hold_a_pull():
    joint = two(c.box(-20, 0, 0, 10, 0, 10) + c.box(-1, 10, 0, 10, 0, 5),
                c.box(0, 30, 0, 10, 5, 10) + c.box(10, 30, 0, 10, 0, 10))
    assert "pull" not in c.Freedom(joint).held()
    assert "push" in c.Freedom(joint).held()
    assert np.isinf(st.Strength(joint).under(c.X, 0 * c.X, "pla")["use"])
    assert any("no longer: pull" in t for t in failures(
        verdict(joint, holds={"pull", "push"})))


def test_overlap_is_found():
    joint = two(c.box(-20, 1, 0, 10, 0, 10), c.box(0, 20, 0, 10, 0, 10))
    assert any("overlap" in t for t in failures(verdict(joint)))


def test_a_way_out_through_material_is_found():
    joint = cat.build("dovetail-splice")
    joint.apart = [(["b"], [(60, 0, 0)])]
    assert any("does not go together: b hits a" in t
               for t in failures(verdict(joint)))


def test_a_part_in_the_air_and_a_thin_wall_are_found():
    table = c.box(0, 10, 0, 10, 0, 10) + c.box(0, 40, 0, 10, 8, 10)
    assert c.printing(table, c.Z)["hanging"] > 0
    assert c.printing(table, -c.Z)["ok"]
    fin = c.box(0, 20, 0, 20, 0, 5) + c.box(0, 20, 0, 0.5, 5, 20)
    assert c.printing(fin, c.Z)["lost"] > 0


@pytest.mark.parametrize("name", ["dovetail-splice", "keyed-tongue-splice",
                                  "sliding-dovetail", "hidden-dovetail"])
@pytest.mark.parametrize("play", [0.05, 0.25])
def test_the_play_is_the_play_asked_for(name, play):
    joint = cat.build(name)
    s = c.fitted(joint, play, play)
    for i, j in {(i, j) for i, j, *_ in c.contacts(joint)}:
        gap = s[joint.names[i]].min_gap(s[joint.names[j]], 2)
        assert gap == pytest.approx(play, abs=0.005)


# ---------- strength ----------

def tongue(neck, head, lug, shank=10.0, t=10.0, w=100.0):
    """A T-shaped tongue of `a` in a wide `b`, which does not break."""
    plan = c.polygon([(-20, -w / 2), (0, -w / 2), (0, -neck / 2),
                      (shank, -neck / 2), (shank, -head / 2),
                      (shank + lug, -head / 2), (shank + lug, head / 2),
                      (shank, head / 2), (shank, neck / 2), (0, neck / 2),
                      (0, w / 2), (-20, w / 2)])
    a = c.prism(plan, 0, t)
    return two(a, c.box(0, 60, -w / 2, w / 2, 0, t) - a, section=(w, t))


@pytest.mark.parametrize("neck, head, lug", [(6, 20, 12), (12, 20, 4),
                                             (12, 24, 3)])
def test_a_tongue_breaks_where_a_hand_calculation_says(neck, head, lug):
    r = st.Strength(tongue(neck, head, lug), play=0).under(
        c.X, 0 * c.X, "petg")
    # the neck in tension; each lug a short beam with half the load
    side = (head - neck) / 2
    shear = 1.5 * 0.5 / (10 * lug) / (0.577 * 50)
    bend = 0.5 * side / 2 * 6 / (10 * lug ** 2) / 50
    hand = min(50 * neck * 10, 1 / np.hypot(shear, bend))
    assert 1 / r["first"] == pytest.approx(hand, rel=0.07)
    assert r["part"] == "a"


def test_force_grows_with_the_square_and_moment_with_the_cube():
    small, large = (st.Strength(cat.build("dovetail-splice", w=w, h=h, r=r), 0,
                                0, cell=cell).table("pla")
                    for w, h, r, cell in ((15, 10, 0.5, 0.25),
                                          (30, 20, 1, 0.5)))
    assert large["pull"]["holds"] == pytest.approx(
        4 * small["pull"]["holds"], rel=0.02)
    assert large["bend side+"]["holds"] == pytest.approx(
        8 * small["bend side+"]["holds"], rel=0.02)


def test_the_pressures_balance_the_load():
    joint = cat.build("pinned-scarf")
    s = st.Strength(joint, cell=1.5)
    F, M = np.array([30.0, -20.0, -50.0]), np.array([200.0, 900.0, -400.0])
    f, _ = s.bed.solve(F, M)
    b = joint.names.index("b")
    sign = (s.bed.J == b) * 1.0 - (s.bed.I == b)
    on = (sign * f)[:, None] * s.bed.N
    assert on.sum(0) == pytest.approx(-F, rel=0.01)
    assert np.cross(s.bed.P - s.bed.o, on).sum(0) \
        == pytest.approx(-M, rel=0.01)
    assert (f >= 0).all()


def test_layers_across_the_neck_are_weaker():
    j = tongue(6, 20, 12)
    flat = st.Strength(j, play=0).under(c.X, 0 * c.X, "petg")
    for p in j.parts:
        p.up = c.X
    standing = st.Strength(j, play=0).under(c.X, 0 * c.X, "petg")
    assert flat["use"] / standing["use"] == pytest.approx(29 / 50, rel=0.02)
    assert standing["across"] and not flat["across"]


def test_an_arm_makes_a_weight_heavier():
    s = st.Strength(cat.build("housed-dovetail"), cell=1.0)
    near, far = (s.under(-c.Z * 10, 0 * c.X, "pla", s.bed.o + c.X * x)["use"]
                 for x in (0, 200))
    assert far > 3 * near


# ---------- command line ----------

def run(capsys, *words):
    code = sashimono.main(list(words))
    out = capsys.readouterr()
    return code, out.out + out.err


def test_make_writes_every_file(tmp_path, capsys):
    code, out = run(capsys, "make", "wedged-tenon", "--out", str(tmp_path),
                    "--name", "leg")
    assert code == 0, out
    assert {p.name for p in tmp_path.iterdir()} == {
        "leg_a.stl", "leg_b.stl", "leg_wedge.stl", "leg_assembled.stl",
        "leg_parts.3mf", "leg.svg", "leg.json"}
    with zipfile.ZipFile(tmp_path / "leg_parts.3mf") as z:
        model = z.read("3D/3dmodel.model").decode()
    assert model.count("<object ") == 3 and 'name="leg_wedge"' in model
    report = json.loads((tmp_path / "leg.json").read_text())
    assert "not measured" in report["basis"]
    part = sashimono.read_model(tmp_path / "leg_b.stl")
    want = c.fitted(cat.build("wedged-tenon"))["b"]
    assert part.volume() == pytest.approx(want.volume(), rel=1e-4)
    assert part.bounding_box()[2] == pytest.approx(0, abs=1e-6)
    code, out = run(capsys, "make", "wedged-tenon", "--out", str(tmp_path),
                    "--name", "leg")
    assert code == 2 and "already has" in out


def test_a_bad_joint_is_not_written(tmp_path, capsys):
    out_dir = tmp_path / "new"
    code, out = run(capsys, "make", "wedged-tenon", "w=120", "d=120", "h=120",
                    "--out", str(out_dir))
    assert code == 1 and "a bridge of" in out and not out_dir.exists()
    code, out = run(capsys, "make", "dovetail-splice", "neck=40")
    assert code == 1 and "neck < head" in out


@pytest.mark.parametrize("words, says", [
    (["make", "nope"], "no joint 'nope'"),
    (["make", "dovetail-splice", "wide=3"], "has no wide"),
    (["make", "dovetail-splice", "w=ten"], "not size=number"),
    (["table", "dovetail-splice", "--loads", "fall"], "loads are"),
    (["strength", "dovetail-splice", "--force", "1,2"], "not x,y,z")])
def test_wrong_use_says_why(words, says, capsys):
    code, out = run(capsys, *words)
    assert code == 2 and says in out


def test_strength_says_yes_no_and_open(capsys):
    code, out = run(capsys, "strength", "housed-dovetail", "--weight", "1",
                    "--arm", "100")
    assert code == 0 and out.count("  ok") == 2 and "Calculated" in out
    code, out = run(capsys, "strength", "housed-dovetail", "--weight", "30",
                    "--arm", "200")
    assert code == 1 and "enough with w=" in out
    # dovetail-splice is open upwards: no part of a load may go there
    for load in (["--weight", "1"], ["--weight", "0.03", "--arm", "1200"],
                 ["--pull", "100", "--weight", "0.15"],
                 ["--force", "-1,0,-0.5"]):
        code, out = run(capsys, "strength", "dovetail-splice", *load)
        assert code == 1 and "does not hold" in out, load


def test_a_proposed_size_can_be_made(capsys):
    code, out = run(capsys, "strength", "wedged-tenon", "--weight", "10",
                    "--arm", "300", "--plastic", "pla")
    assert code == 1 and "no larger size" in out     # its bridge gets long
    code, out = run(capsys, "strength", "pinned-tenon", "--weight", "5",
                    "--arm", "250", "--plastic", "pla")
    new = out.split("enough with ")[1].split("\n")[0].split()
    code, out = run(capsys, "strength", "pinned-tenon", *new, "--weight",
                    "5", "--arm", "250", "--plastic", "pla")
    assert code == 0, out


def test_the_size_it_proposes_is_enough(capsys):
    joint = cat.build("housed-dovetail", r=0.5)
    s = st.Strength(joint, 0, 0)
    F, arm = -c.Z * 300, c.X * 200
    k = sashimono.scale_for(s, F, 0 * F, arm, "pla", 1 / 6)
    big = st.Strength(cat.build("housed-dovetail", w=30 * k, h=30 * k,
                                r=0.5 * k), 0, 0)
    assert big.under(F, 0 * F, "pla", big.bed.o + arm)["use"] \
        == pytest.approx(1 / 6, rel=0.05)


def test_coupon_marks_the_sets(tmp_path, capsys):
    code, out = run(capsys, "coupon", "dovetail-splice", "w=16", "h=8", "--plays",
                    "0.1,0.2,0.05", "--out", str(tmp_path))
    assert code == 0 and out.count("left out") == 1, out
    j = cat.build("dovetail-splice", w=16, h=8)
    b = j["b"]
    plain = c.on_plate(b.solid, b.up).volume()
    hole = plain - sashimono.marked(b.solid, b.up, b.end, 1).volume()
    three = plain - sashimono.marked(b.solid, b.up, b.end, 3).volume()
    assert hole > 0.9 and three == pytest.approx(3 * hole, rel=1e-3)


# ---------- cut and compose ----------

@pytest.mark.parametrize("name", [n for n in NAMES
                                  if cat.JOINTS[n]["kind"] == "splice"])
def test_a_cut_loses_no_part_of_the_model(name):
    model = c.box(0, 24, 0, 16, -200, 260)
    joint, _ = sashimono.cut(model, name, {}, c.Z, c.Y, 30)
    left = Manifold.batch_boolean([p.solid for p in joint.parts],
                                  OpType.Add).volume()
    assert 0.98 * model.volume() < left < 1.01 * model.volume()


@pytest.mark.parametrize("name", ["gooseneck-splice", "keyed-scarf",
                                  "seated-dovetail-splice"])
def test_total_is_the_length_of_the_bar(name, tmp_path, capsys):
    code, out = run(capsys, "make", name, "w=20", "h=12", "--total", "200",
                    "--out", str(tmp_path))
    assert code == 0, out
    tri = sashimono.read_model(tmp_path / f"{name}_assembled.stl")
    b = tri.bounding_box()
    assert b[3] - b[0] == pytest.approx(200, abs=0.01)


def test_keys_with_a_taper_follow_the_play(capsys):
    _, one = run(capsys, "make", "keyed-tongue-splice", "--play", "0.2")
    j = cat.build("keyed-tongue-splice", **sashimono.with_play(
        "keyed-tongue-splice", {}, 0.2))
    assert j.proud["key1"] == pytest.approx(2 * 0.2 / 0.05)


def test_a_cut_keeps_what_is_wider_beyond_the_joint():
    model = c.box(-100, 100, 0, 30, 0, 12) + c.box(-100, -70, -30, 60, 0, 12) \
        + c.box(70, 100, 0, 30, 0, 40)
    joint, _ = sashimono.cut(model, "dovetail-splice", {}, c.X, c.Z, 0)
    assert sum(p.solid.volume() for p in joint.parts) \
        == pytest.approx(model.volume(), rel=1e-4)
    for name in ("dovetail-splice", "keyed-scarf", "pinned-scarf"):
        joint, _ = sashimono.cut(model, name, {}, c.X, c.Z, 0)
        # a high end of a does not stop b from lifting out
        assert c.walk(joint, c.fitted(joint)) == [], name


def test_cut_keeps_the_model(tmp_path, capsys):
    bar = c.box(5, 35, -100, 100, 3, 15) - c.box(15, 25, -80, -60, 0, 20)
    sashimono.write_stl(tmp_path / "bar.stl", [bar])
    code, out = run(capsys, "cut", str(tmp_path / "bar.stl"), "gooseneck-splice",
                    "--axis", "y", "--up", "z", "--at", "20", "--out",
                    str(tmp_path / "o"), "--play", "0.1")
    assert code == 0, out
    whole = sum(sashimono.read_model(p).volume()
                for p in (tmp_path / "o").glob("*_[ab].stl"))
    assert 0.985 * bar.volume() < whole < bar.volume()


@pytest.mark.parametrize("at, says", [("95", "the joint needs"),
                                      ("300", "lies outside"),
                                      ("40", "section changes")])
def test_cut_refuses_a_bad_place(tmp_path, capsys, at, says):
    bar = c.box(0, 30, -100, 100, 0, 12) + c.box(-10, 40, 42, 60, 0, 12)
    sashimono.write_stl(tmp_path / "bar.stl", [bar])
    code, out = run(capsys, "cut", str(tmp_path / "bar.stl"), "dovetail-splice",
                    "--axis", "y", "--up", "z", "--at", at)
    assert code in (1, 2) and says in out


def test_the_example_box():
    sys.path.insert(0, str(SKILL / "examples"))
    try:
        import box
        joint, parts = box.design()
    finally:
        sys.path.pop(0)
    assert failures(sashimono.checks(joint, parts, box.PLAY,
                                     box.PLAY_UP)) == []
    assert {"pull", "up", "down", "twist+"} <= set(c.Freedom(joint).held())


def test_compose_refuses_a_part_on_another_side():
    corner = cat.build("through-dovetail", t=6, h=40)
    bars = [c.Part("a", c.box(-60, 6, 0, 6, 0, 40), c.Z, end=-c.X),
            c.Part("b", c.box(0, 6, -60, 6, 0, 40), -c.X, end=-c.Y)]
    with pytest.raises(ValueError, match="prints with"):
        c.compose(bars, [(corner, c.place((0, 0, 0)), {"a": "a", "b": "b"})],
                  "b", "a", -c.X, c.Z, [(["a"], [(0, 20, 0)])])


# ---------- drawing ----------

def test_a_hidden_face_is_not_drawn():
    solids = {"a": c.box(0, 10, 0, 10, 0, 10),
              "b": c.box(2, 8, 2, 8, 12, 14)}
    seen, _ = draw.scene(solids, np.eye(3))
    area = {k: sum(v.area() for p, _, v, _ in seen if p == k)
            for k in solids}
    assert area["b"] == pytest.approx(36, rel=0.01)
    assert area["a"] == pytest.approx(64, rel=0.01)


def test_the_launcher_knows_the_command():
    root = SKILL.parents[1]
    assert "sashimono) run sashimono" in (root / "bin" / "bambu-retarget") \
        .read_text()
    assert subprocess.run(["bash", "-n", root / "bin" / "bambu-retarget"]) \
        .returncode == 0


def test_a_solid_that_is_not_closed_is_refused(tmp_path):
    tri = c.triangles(Manifold.cube((5, 5, 5)))[:-1]
    rec = np.zeros(len(tri), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)),
                                    ("a", "<u2")])
    rec["v"] = tri
    (tmp_path / "open.stl").write_bytes(
        b"\0" * 80 + np.uint32(len(tri)).tobytes() + rec.tobytes())
    with pytest.raises(sashimono.Wrong, match="not a closed mesh"):
        sashimono.read_model(tmp_path / "open.stl")


def test_a_bar_between_two_joints(capsys):
    code, out = run(capsys, "strength", "pinned-tenon", "--weight", "4",
                    "--between", "120", "--plastic", "petg")
    assert code == 0 and "ok" in out, out
    # a long bar gives way in its own middle: F L / 4 on the full section
    _, out = run(capsys, "strength", "pinned-tenon", "--force=0,0,-100",
                 "--between", "4000", "--plastic", "petg")
    assert "First: " in out
    times = float(out.split("breaks at ")[1].split(" times")[0])
    hand = 50 * 12 * 30 ** 2 / 6 / (100 * 4000 / 4)
    assert times <= round(hand, 1) + 0.05
    code, out = run(capsys, "strength", "pinned-tenon", "--pull", "5",
                    "--between", "100")
    assert code == 2 and "across the bar" in out
    code, out = run(capsys, "strength", "butterfly-key", "--force", "0,0,20",
                    "--between", "60")
    assert code == 1 and "must not slide out" in out


def test_shear_across_the_layers_also_splits_them():
    # a 20 x 20 tenon, short, loaded across: 1.5 V / A against the layers
    t = c.box(-1, 6, -10, 10, 10, 30)
    a = c.box(-60, 0, -30, 30, 0, 40) + t
    joint = two(a, c.box(0, 80, -30, 30, 0, 40) - t, section=(60, 40))
    down = st.Strength(joint, 0, 0).under(-c.Z, 0 * c.X, "petg")
    assert 1 / down["use"] < 1.03 * 0.577 * 29 * 400 / 1.5


def test_a_part_higher_than_the_printer_is_refused(capsys):
    code, out = run(capsys, "make", "three-way-mitre", "stub=300")
    assert code == 1 and "is the limit" in out


def test_an_angle_section_does_not_twist_like_a_block():
    s = np.zeros((120, 120), bool)
    s[:24], s[:, :24] = True, True              # L 30 x 30 x 6, 0.25 mm
    made = st.Sections.__new__(st.Sections)
    made.items = []
    made._add(None, None, s, 0, [1, 2], c.X, 0.0, np.zeros(3), 0.25)
    thin = 54 * 6 ** 2 / 3
    assert 0.8 * thin < 1 / made.items[0]["twist"] < 1.2 * thin
    s = np.zeros((180, 80), bool)
    s[:, :15], s[60:120, :65] = True, True      # T: 36 x 3 and 12 x 10, 0.2
    made._add(None, None, s, 0, [1, 2], c.X, 0.0, np.zeros(3), 0.2)
    assert 1 / made.items[1]["twist"] < 392     # by the torsion equation
    made._add(None, None, np.ones((120, 80), bool), 0, [1, 2], c.X, 0.0,
              np.zeros(3), 0.25)
    assert 0.85 * 2904 < 1 / made.items[2]["twist"] < 2904
