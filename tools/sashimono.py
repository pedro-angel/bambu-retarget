# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.5", "scipy==1.18.1", "manifold3d==4.0.0", "trimesh==5.2.2"]
# ///
"""Interlocking joints for printed parts: build, check, calculate, draw.

  list                        the catalog
  show JOINT [size=mm ...]    sizes, what it holds, how it goes together
  make JOINT [size=mm ...]    check it; with --out also write it: STL per
                              part as it lies on the plate, STL of the whole,
                              3MF with the named parts, drawing, report
  cut MODEL.stl JOINT ...     cut a model in two with a splice in between
  coupon JOINT ...            the same small joint with several plays
  strength JOINT ... LOAD     does it hold this load? at which size?
  angles JOINT ...            a force turned from one direction to another
  table JOINT w=20,30 h=10,20 what each combination of sizes holds
  docs FOLDER                 the skill's catalog, tables and drawings

Sizes are in mm; `show JOINT` lists them. A joint that fails a check is not
written. Exit code: 0 good, 1 a check or a load fails, 2 wrong use.
"""
import argparse
import itertools
import inspect
import json
import struct
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np
from manifold3d import Manifold, ManifoldError, Mesh64, OpType

import joinery_catalog as cat
import joinery_core as c
import joinery_draw as draw
import joinery_strength as st

PLAY, PLAY_UP = 0.10, 0.20
# nozzle -> (line width, layer) of Bambu Lab's standard A1 profiles
NOZZLES = {0.2: (0.22, 0.10), 0.4: (0.42, 0.20), 0.8: (0.82, 0.40)}
BED = 256.0
ESTIMATE = ("Calculated, not measured: solid walls, parts printed as they "
            "lie in the files. Load a print before relying on it.")


class Wrong(Exception):
    """Wrong use: exit 2."""


# ---------- sizes ----------

def sizes(words, many=False):
    out = {}
    for w in words:
        k, eq, v = w.partition("=")
        try:
            vals = [float(x) for x in v.split(",")]
        except ValueError:
            vals = []
        if not eq or not vals or (len(vals) > 1 and not many):
            raise Wrong(f"'{w}' is not size=number")
        vals = [int(x) if k in ("n", "pins") else x for x in vals]
        out[k] = vals if many else vals[0]
    return out


def with_play(name, given, play):
    """A joint whose keys take up the play has to know it."""
    if "play" in inspect.signature(cat.JOINTS[name]["build"]).parameters:
        return {"play": play, **given}
    return given


def used(name, given):
    """All sizes of a joint, also those that follow from others."""
    joint = cat.build(name, **given)
    out = {}
    for k, p in inspect.signature(cat.JOINTS[name]["build"]) \
            .parameters.items():
        if k in given:
            out[k] = given[k]
        elif p.default is not None:
            out[k] = p.default
    for label, p, q, *_ in joint.dims:
        out.setdefault(label, round(float(np.linalg.norm(
            np.subtract(q, p))), 3))
    return joint, out


# ---------- checks ----------

def checks(joint, solids, play, play_up, nozzle=0.4, holds=None):
    """[(good, what)]: everything that can be known before printing."""
    out = []

    def say(ok, text):
        out.append((bool(ok), text))
    for p in joint.parts:
        for s, which in ((p.solid, "drawn"), (solids[p.name], "with play")):
            n = len(s.decompose())
            if n != 1:
                say(False, f"{p.name} {which} is {n} bodies")
    pairs = list(itertools.combinations(joint.parts, 2))
    for p, q in pairs:
        v = (p.solid ^ q.solid).volume()
        if v > 1e-3:
            say(False, f"{p.name} and {q.name} overlap by {v:.2f} mm3")
    if not all(ok for ok, _ in out):
        return out
    say(True, "every part is one closed body and none overlap")
    patches = c.contacts(joint)
    touch = {(i, j) for i, j, *_ in patches}
    gaps = {f"{p.name}-{q.name}": solids[p.name].min_gap(
        solids[q.name], 2 * play + 1)
        for p, q in pairs
        if (joint.parts.index(p), joint.parts.index(q)) in touch}
    low = min(gaps, key=gaps.get)
    lo, hi = min(play, play_up), max(play, play_up)
    say(all(lo - 0.005 <= g <= hi + 0.005 for g in gaps.values()),
        f"play {play:g} mm per face, {play_up:g} where a face looks up or "
        f"down on the plate; closest parts: {low}, {gaps[low]:.2f} mm")
    held = set(c.Freedom(joint, patches).held())
    if holds is None:
        say(held, f"the shape holds: {', '.join(held) or 'nothing'}")
    else:
        lost = holds - held
        say(not lost, "the shape holds "
            + (f"everything the catalog says ({len(holds)} of 12 motions)"
               if not lost else f"no longer: {', '.join(sorted(lost))}"))
    lost = [] if joint.params.get("composed") else \
        c.slips(joint, play, play_up)
    loose = joint.params.get("loose", lost)
    if lost and not c.turns_only(lost):
        say(False, "too small for its play, the parts would slip past each "
            f"other: {', '.join(lost)}")
    elif loose:
        say(True, f"but its play lets it turn: {', '.join(loose)}. Do not "
            "count on it there")
    bad = c.walk(joint, solids)
    say(not bad, "it goes together and comes apart without collision"
        if not bad else f"it does not go together: {bad[0]}")
    line, layer = NOZZLES[nozzle]
    for p in joint.parts:
        r = c.printing(solids[p.name], p.up, layer, line)
        why = []
        if r["height"] > BED:
            why.append(f"{r['height']:.0f} mm high, {BED:.0f} is the limit")
        if r["hanging"]:
            why.append(f"{r['hanging']:.1f} mm2 hang in the air")
        if r["span"] > 25:
            why.append(f"a bridge of {r['span']:.0f} mm, 25 is the limit")
        if r["lost"]:
            why.append(f"{r['lost']:.1f} mm2 of wall thinner than two lines "
                       f"({2 * line:.2f} mm)")
        bridge = f", longest bridge {r['span']:.0f} mm" \
            if r["span"] > 2 else ""
        say(not why, f"{p.name} prints without supports{bridge}" if not why
            else f"{p.name}: {'; '.join(why)}")
    return out


def tell(found):
    for ok, text in found:
        print(f"{'  ok' if ok else 'FAIL'}  {text}")
    return all(ok for ok, _ in found)


# ---------- files ----------

def write_stl(path, solids):
    tri = np.concatenate([c.triangles(s) for s in solids])
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    size = np.linalg.norm(n, axis=1)
    rec = np.zeros(len(tri), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)),
                                    ("a", "<u2")])
    rec["n"] = n / np.where(size > 0, size, 1)[:, None]
    rec["v"] = tri
    path.write_bytes(b"sashimono".ljust(80, b"\0")
                     + struct.pack("<I", len(tri)) + rec.tobytes())


def read_model(path):
    import trimesh
    m = trimesh.load(path, force="mesh")
    m.merge_vertices()
    try:
        s = Manifold(Mesh64(np.asarray(m.vertices, float),
                            np.asarray(m.faces, np.uint64)))
        if s.volume() > 0:
            return s
    except ManifoldError:
        pass
    raise Wrong(f"{path} is not a closed mesh; run mesh-repair first")


def packed(lying, gap=6.0):
    """Rows of parts on the plate: name -> (x, y) of the middle."""
    place, x, y, row = {}, 0.0, 0.0, 0.0
    size = {k: np.array(s.bounding_box()) for k, s in lying.items()}
    size = {k: b[3:] - b[:3] for k, b in size.items()}
    room = BED - 20
    for k in sorted(size, key=lambda k: -size[k][1]):
        w, d, _ = size[k]
        if w > room or d > room:
            raise ValueError(f"{k} is {w:.0f} x {d:.0f} mm, too large for "
                             "the plate")
        if x + w > room:
            x, y, row = 0.0, y + row + gap, 0.0
        place[k] = (x + w / 2, y + d / 2)
        x, row = x + w + gap, max(row, d)
    if y + row > room:
        raise ValueError("the parts do not fit on one plate")
    all_ = np.array([(*np.subtract(p, size[k][:2] / 2),
                      *np.add(p, size[k][:2] / 2))
                     for k, p in place.items()])
    mid = (all_[:, :2].min(0) + all_[:, 2:].max(0)) / 2
    return {k: np.array(p) - mid + BED / 2 for k, p in place.items()}


def write_3mf(path, lying):
    """Plain 3MF: one named object per part, laid out on one plate."""
    place = packed(lying)
    obj, items = [], []
    for i, (k, s) in enumerate(lying.items(), 1):
        m = s.to_mesh64()
        v = np.asarray(m.vert_properties)[:, :3]
        obj.append(
            f'<object id="{i}" type="model" name={quoteattr(k)}><mesh>'
            "<vertices>" + "".join(
                f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>'
                for x, y, z in v) + "</vertices><triangles>" + "".join(
                f'<triangle v1="{a}" v2="{b}" v3="{d}"/>'
                for a, b, d in np.asarray(m.tri_verts))
            + "</triangles></mesh></object>")
        x, y = place[k]
        items.append(f'<item objectid="{i}" transform="1 0 0 0 1 0 0 0 1 '
                     f'{x:.3f} {y:.3f} 0"/>')
    model = ('<?xml version="1.0" encoding="UTF-8"?>\n<model '
             'unit="millimeter" xml:lang="en-US" xmlns="http://schemas.'
             'microsoft.com/3dmanufacturing/core/2015/02"><resources>'
             + "".join(obj) + "</resources><build>" + "".join(items)
             + "</build></model>")
    rel = "http://schemas.openxmlformats.org/package/2006/"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in (
                ("[Content_Types].xml",
                 f'<Types xmlns="{rel}content-types"><Default Extension='
                 '"rels" ContentType="application/vnd.openxmlformats-package'
                 '.relationships+xml"/><Default Extension="model" '
                 'ContentType="application/vnd.ms-package.3dmanufacturing-'
                 '3dmodel+xml"/></Types>'),
                ("_rels/.rels",
                 f'<Relationships xmlns="{rel}relationships"><Relationship '
                 'Target="/3D/3dmodel.model" Id="r1" Type="http://schemas.'
                 'microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
                 "</Relationships>"),
                ("3D/3dmodel.model", model)):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, text)


def write_all(folder, stem, joint, solids, title, report, lines):
    folder = Path(folder)
    lying = {k: c.on_plate(solids[k], joint[k].up) for k in joint.names}
    files = {folder / f"{stem}_{k}.stl": (write_stl, [s])
             for k, s in lying.items()}
    files[folder / f"{stem}_assembled.stl"] = (write_stl,
                                               list(solids.values()))
    files[folder / f"{stem}_parts.3mf"] = (
        write_3mf, {f"{stem}_{k}": s for k, s in lying.items()})
    sheet = draw.blueprint(joint, solids, title, lines)
    files[folder / f"{stem}.svg"] = (Path.write_text, sheet)
    files[folder / f"{stem}.json"] = (
        Path.write_text, json.dumps(report, indent=1) + "\n")
    old = [p.name for p in files if p.exists()]
    if old:
        raise Wrong(f"{folder} already has {', '.join(old)}; give another "
                    "--name")
    packed(lying)                       # fails before anything is written
    folder.mkdir(parents=True, exist_ok=True)
    for path, (f, what) in files.items():
        f(path, what)
        print(f"      {path}")


# ---------- strength in words ----------

NEWTON = ("pull", "push", "up", "down", "side+", "side-")


def strong(joint, play, play_up, solids=None):
    lost = c.slips(joint, play, play_up)
    if not c.turns_only(lost):
        raise ValueError("it is too small for its play, the parts would slip "
                         f"past each other: {', '.join(lost)}")
    s = st.Strength(joint, play, play_up, solids=solids)
    s.loose = [c.cases(joint)[k][1] for k in lost]
    return s


def table(joint, solids=None, play=PLAY, play_up=PLAY_UP):
    s = strong(joint, play, play_up, solids)
    return {p: s.table(p) for p in st.PLASTICS}


def figure(v):
    return f"{v:.3g}" if v < 1000 else f"{round(v, -1):.0f}"


def rows(tab):
    """Markdown: load, and per plastic where it breaks and what to use."""
    head = "| Load | " + " | ".join(
        f"{st.PLASTICS[p]['name']}: breaks | short | lasting" for p in tab) \
        + " | gives way first |"
    out = [head, "|---" * (2 + 3 * len(tab)) + "|"]
    for k in next(iter(tab.values())):
        unit, by = ("N", 1.0) if k in NEWTON else ("N m", 1000.0)
        cells = []
        for p in tab:
            r = tab[p][k]
            h = r["holds"] / by
            cells += ["free"] * 3 if h == 0 else \
                [f"{figure(h)} {unit}"] + [figure(h * st.ADVICE[a])
                                           for a in ("short", "lasting")]
        causes = {p: why(tab[p][k]) for p in tab}
        cause = "; ".join(f"{p.upper()}: {w}" for p, w in causes.items()) \
            if len(set(causes.values())) > 1 else next(iter(causes.values()))
        out.append(f"| {k} | " + " | ".join(cells) + f" | {cause} |")
    return out


def why(r):
    if not r.get("part"):
        return "not held"
    where = f"{r['mode']} of {r['part']}"
    if r.get("across"):
        where += ", between layers"
    slip = [k for k, v in r.get("rub", {}).items() if v > st.FRICTION]
    return where + (f"; {', '.join(slip)} must not slide out" if slip else "")


def the_load(joint, a):
    """Force (N), moment (N mm) and the point it acts at, from the options."""
    u, w = joint.up, joint.away
    s = np.cross(u, w)
    F = w * (a.pull - a.push) + s * a.side - u * a.weight * st.G
    M = 1000 * (s * a.bend + u * a.bend_side + w * a.twist)
    if a.force:
        F = F + vector(a.force)
    if a.moment:
        M = M + 1000 * vector(a.moment)
    if not np.any(F) and not np.any(M):
        return None
    return F, M


def vector(text):
    try:
        v = np.array([float(x) for x in text.split(",")])
    except ValueError:
        v = np.zeros(0)
    if len(v) != 3:
        raise Wrong(f"'{text}' is not x,y,z")
    return v


def scale_for(s, F, M, arm, plastic, share):
    """Factor on every size of the joint at which the load uses `share` of
    the strength; the load and its arm stay. Same shape, so forces go with
    the square and moments with the cube."""
    def use(k):
        return s.under(F / k ** 2, M / k ** 3, plastic,
                       s.bed.o + arm / k)["use"]
    lo, hi = 0.1, 20.0
    if use(hi) > share:
        return None
    for _ in range(12):
        k = np.sqrt(lo * hi)
        lo, hi = (k, hi) if use(k) > share else (lo, k)
    return hi


FIXED = {"n", "pins", "slope", "taper", "play", "r"}    # do not grow


def enough(a, s, F, M, arm, plastic, share):
    """The size at which the load is all right: calculated by scaling, then
    built and calculated again, because the play does not grow."""
    k = scale_for(s, F, M, arm, plastic, share)
    given = sizes(a.sizes)
    base = {n: p.default for n, p in inspect.signature(
        cat.JOINTS[a.joint]["build"]).parameters.items()
        if isinstance(p.default, float) and n != "play"}
    for _ in range(4 if k else 0):
        new = {n: v if n in FIXED else np.ceil(2 * v * k) / 2
               for n, v in {**base, **given}.items()}
        k *= 1.08
        try:
            joint = cat.build(a.joint, **with_play(a.joint, new, a.play))
            solids = c.fitted(joint, a.play, a.play_up)
            if not all(ok for ok, _ in checks(joint, solids, a.play,
                                              a.play_up)):
                continue
            big = strong(joint, a.play, a.play_up, solids)
        except ValueError:
            continue
        if big.under(F, M, plastic, big.bed.o + arm)["use"] <= share:
            return "enough with " + " ".join(
                f"{n}={v:g}" for n, v in new.items()
                if n in given or n not in FIXED)
    return "no larger size of this shape found that is enough"


# ---------- commands ----------

def do_list(a):
    kind = None
    for n, j in cat.JOINTS.items():
        if j["kind"] != kind:
            kind = j["kind"]
            print(f"\n{kind}")
        print(f"  {n:24} {j['english']}. {j['use']}")
    return 0


def do_show(a):
    given = sizes(a.sizes)
    joint, all_ = used(a.joint, given)
    j = cat.JOINTS[a.joint]
    print(f"{cat.title(a.joint)} ({j['kind']}). "
          f"Japanese name: {j['japanese']}")
    print(j["use"])
    print("Holds by its shape:", ", ".join(sorted(j["holds"])))
    print("Open:", j["free"])
    if joint.note:
        print("Note:", joint.note)
    print("Assembly:", "; ".join(draw.order(joint)))
    print("Sizes (mm):", ", ".join(f"{k}={v:.4g}" for k, v in all_.items()))
    rest = [k for k in inspect.signature(j["build"]).parameters
            if k not in all_]
    print("Can also be set:", ", ".join(rest),
          "(stub: length of the members beyond the joint)")
    print("Sources:", j["source"], "(references/sources.md of the skill)")
    return 0


def deliver(a, joint, solids, title, params, holds):
    found = checks(joint, solids, a.play, a.play_up, a.nozzle, holds)
    if getattr(a, "supports", False):
        found = [(True, "needs supports: " + t) if not ok and "hang" in t
                 else (ok, t) for ok, t in found]
    good = tell(found)
    if not good:
        print("\nNot written: a check fails.")
        return 1
    if not a.out:
        return 0
    tab = table(joint, solids, a.play, a.play_up)
    lines = ["Assembly: " + "; ".join(draw.order(joint))]
    if joint.note:
        lines.append("Note: " + joint.note)
    report = dict(
        joint=a.joint, sizes=params, play=a.play, play_up=a.play_up,
        nozzle=a.nozzle, checks=[t for _, t in found],
        assembly=draw.order(joint), note=joint.note, basis=ESTIMATE,
        advice=st.ADVICE,
        breaks_at={st.PLASTICS[p]["name"]: {
            k: dict(value=round(r["holds"] / (1 if k in NEWTON else 1000), 3),
                    unit="N" if k in NEWTON else "N m", first=why(r))
            for k, r in t.items()} for p, t in tab.items()})
    print()
    write_all(a.out, a.name or a.joint, joint, solids, title, report, lines)
    print()
    print("\n".join(rows(tab)))
    print("\n" + ESTIMATE)
    return 0


def do_make(a):
    given = with_play(a.joint, sizes(a.sizes), a.play)
    joint, params = used(a.joint, given)
    j = cat.JOINTS[a.joint]
    if a.total:
        if j["kind"] != "splice" or "stub" in given:
            raise Wrong("--total is for a splice without stub=")

        def span(joint):
            b = np.array([p.solid.bounding_box() for p in joint.parts])
            return b[:, 3].max() - b[:, 0].min()
        one, two = (span(cat.build(a.joint, **given, stub=s))
                    for s in (1000.0, 1001.0))
        stub = 1000 + (a.total - one) / (two - one)
        if stub < 5:
            raise ValueError(f"the joint alone is longer than {a.total:g}")
        joint, params = used(a.joint, dict(given, stub=round(stub, 3)))
    return deliver(a, joint, c.fitted(joint, a.play, a.play_up),
                   cat.title(a.joint), params,
                   j["holds"])


AXES = {"x": c.X, "y": c.Y, "z": c.Z, "-x": -c.X, "-y": -c.Y, "-z": -c.Z}


def cut(model, name, given, axis, up, at):
    """The splice `name` cut into a model: (joint in the model's place,
    turned so that `axis` is x and `up` is z)."""
    if cat.JOINTS[name]["kind"] != "splice":
        raise Wrong(f"{name} is not a splice; cut takes: " + ", ".join(
            n for n, j in cat.JOINTS.items() if j["kind"] == "splice"))
    if {"w", "h", "stub"} & set(given):
        raise Wrong("w, h and stub come from the model")
    if abs(axis @ up) > 1e-9:
        raise Wrong("--up must be across --axis")
    s = c._apply(model, np.array([axis, np.cross(up, axis), up]))
    s = s.translate((-at, 0, 0))
    bb = np.array(s.bounding_box())
    if not bb[0] < 0 < bb[3]:
        raise Wrong(f"--at {at:g} lies outside the model, which goes from "
                    f"{bb[0] + at:.1f} to {bb[3] + at:.1f}")
    zone = np.array(s.trim_by_plane((1, 0, 0), -0.01).trim_by_plane(
        (-1, 0, 0), -0.01).bounding_box())
    for _ in range(4):                  # the joint's length follows w
        w, h = zone[4] - zone[1], zone[5] - zone[2]
        joint = cat.build(name, w=w, h=h, stub=2 * (bb[3] - bb[0]) + w,
                          **given)
        x = np.vstack([t.reshape(-1, 3) for *_, t in c.contacts(joint)])
        lo, hi = x[:, 0].min(), x[:, 0].max()
        if lo < bb[0] or hi > bb[3]:
            raise ValueError(f"the joint needs {-lo:.0f} mm before and "
                             f"{hi:.0f} mm after the cut")
        new = np.array(s.trim_by_plane((1, 0, 0), lo - 0.01).trim_by_plane(
            (-1, 0, 0), -hi - 0.01).bounding_box())
        same = np.allclose(new[[1, 2, 4, 5]], zone[[1, 2, 4, 5]], atol=1e-3)
        zone = new
        if same:
            break
    else:
        raise ValueError("the model gets wider along the joint: cut it "
                         "where its section stays the same")
    flat = c._apply(s, c.TO_Z[0])
    areas = [flat.slice(float(v)).area() for v in np.linspace(lo, hi, 15)]
    if max(areas) > 1.1 * min(areas):
        raise ValueError(f"the section changes along the joint, from "
                         f"{min(areas):.0f} to {max(areas):.0f} mm2; cut "
                         "where it stays the same")
    s = s.translate((0, -(zone[1] + zone[4]) / 2, -zone[2]))
    for p in joint.parts:
        p.body = p.body or p.solid
        if p.name not in joint.proud:
            p.solid = p.solid ^ s
        if p.name == "a":       # beyond the joint the model is a's or b's,
            p.solid = p.solid + s.trim_by_plane((-1, 0, 0), -lo)
        if p.name == "b":       # however wide it is there
            p.solid = p.solid + s.trim_by_plane((1, 0, 0), hi)
        if p.solid.is_empty():
            raise ValueError(f"the model has no material where {p.name} "
                             "should be")
    left = s - Manifold.batch_boolean([p.solid for p in joint.parts],
                                      OpType.Add)
    gone = left.trim_by_plane((-1, 0, 0), -lo).volume() \
        + left.trim_by_plane((1, 0, 0), hi).volume()
    if gone > 0.1:
        raise RuntimeError(f"the cut would lose {gone:.1f} mm3 of the model")
    return joint, dict(w=round(w, 3), h=round(h, 3), **given)


def do_cut(a):
    model = read_model(a.model)
    joint, params = cut(model, a.joint, with_play(
        a.joint, sizes(a.sizes), a.play), AXES[a.axis],
                           AXES[a.up], a.at)
    params.update(model=Path(a.model).name, axis=a.axis, up=a.up, at=a.at)
    j = cat.JOINTS[a.joint]
    a.name = a.name or f"{Path(a.model).stem}_{a.joint}"
    return deliver(a, joint, c.fitted(joint, a.play, a.play_up),
                   f"{a.name}: {j['english']}", params,
                   j["holds"])


def marked(solid, up, end, n):
    """n small holes in the upper face, as near to the far end as they fit:
    the parts of a test series can be told apart."""
    s = c.on_plate(solid, up)
    top = s.bounding_box()[5]
    face = s.slice(top - 0.3).offset(-1.8)
    d = (c.turn(up) @ end)[:2]
    if np.linalg.norm(d) < 0.5:
        d = np.array([1.0, 0.0])
    d /= np.linalg.norm(d)
    side = np.array([-d[1], d[0]])
    x0, y0, x1, y1 = face.bounds()
    best = None
    for x in np.arange(x0, x1, 0.8):
        for y in np.arange(y0, y1, 0.8):
            pts = [np.array([x, y]) + side * 3.0 * i for i in range(n)]
            if all(st._raster(face, np.array([p[0]]), np.array([p[1]]))[0, 0]
                   for p in pts) and (best is None
                                      or pts[0] @ d > best[0] + 1e-6):
                best = (pts[0] @ d, pts)
    if best is None:
        raise ValueError("no room for the marks: larger stub")
    for p in best[1]:
        s = s - Manifold.cylinder(2, 0.8, 0.8, 24).translate(
            (p[0], p[1], top - 0.6))
    return s


def do_coupon(a):
    given = sizes(a.sizes)
    plays = [float(x) for x in a.plays.split(",")]
    lying, good = {}, True
    same = with_play(a.joint, {}, 0) == {}      # the keys, in every set
    for i, play in enumerate(plays, 1):
        up = a.play_up
        joint = cat.build(a.joint, **with_play(a.joint, given, play))
        solids = c.fitted(joint, play, up)
        found = checks(joint, solids, play, up, a.nozzle,
                       cat.JOINTS[a.joint]["holds"])
        print(f"{i} mark{'s' * (i > 1)}: play {play:g} mm per face")
        if not c.turns_only(c.slips(joint, play, up)):
            print("      left out: the joint is too small for this play")
            continue
        good &= tell([f for f in found if not f[0]] or [(True, "all checks")])
        for p in joint.parts:
            name = f"{i}_play{play:.2f}_{p.name}"
            lying[name] = c.on_plate(solids[p.name], p.up) \
                if draw.is_key(p) and same else marked(
                    solids[p.name], p.up,
                    np.cross(p.held, p.up) if p.end is None else p.end, i)
    if not good or not lying:
        return 1
    folder = Path(a.out)
    path = folder / f"{a.name or a.joint + '_fit_test'}.3mf"
    if path.exists():
        raise Wrong(f"{path} exists; give another --name")
    packed(lying)
    folder.mkdir(parents=True, exist_ok=True)
    write_3mf(path, lying)
    write_stl(path.with_suffix(".stl"), [
        s.translate((*(packed(lying)[k]), 0)) for k, s in lying.items()])
    print(f"\n      {path}\n      {path.with_suffix('.stl')}")
    grams = sum(s.volume() for s in lying.values()) * 1.25e-3
    print(f"{len(lying)} parts, about {grams:.0f} g solid; smaller sizes or "
          "a short stub save plastic, the play is the same.")
    if same and any(map(draw.is_key, joint.parts)):
        print("Keys carry no marks: they are the same in every set.")
    print("Take the smallest play that closes by hand and give it to make as --play.")
    return 0


def do_strength(a):
    joint, params = used(a.joint, with_play(a.joint, sizes(a.sizes),
                                            a.play))
    s = strong(joint, a.play, a.play_up)
    load = the_load(joint, a)
    which = st.PLASTICS if a.plastic == "both" else [a.plastic]
    print(f"{a.joint}: " + ", ".join(f"{k}={v:.4g}"
                                     for k, v in params.items()))
    if load is None:
        print("\n".join(rows({p: s.table(p) for p in which})))
        print("\n" + ESTIMATE)
        return 0
    F, M = load
    if a.between:
        return held_twice(a, joint, s, F, M, which)
    arm = joint.away * a.arm
    at = s.bed.o + arm
    if a.at:
        at = vector(a.at)
        arm = at - s.bed.o
    share = st.ADVICE[a.time]
    print(f"Load on {joint.load}, {joint.ground} held: force "
          f"{np.round(F, 1).tolist()} N at {np.round(at, 1).tolist()} mm, "
          f"moment {np.round(M / 1000, 2).tolist()} N m")
    good = True
    for p in which:
        r = s.under(F, M, p, at)
        name = st.PLASTICS[p]["name"]
        if np.isinf(r["use"]):
            print(f"FAIL  {name}: the shape does not hold this load; "
                  f"{cat.JOINTS[a.joint]['free']}")
            good = False
            continue
        slip = {k: v for k, v in r["rub"].items() if v > st.FRICTION}
        ok = r["use"] <= share and not slip
        good &= ok
        print(f"{'  ok' if ok else 'FAIL'}  {name}: breaks at "
              f"{1 / r['use']:.1f} times this load ({why(r)}); wanted for a "
              f"{a.time} load: {1 / share:.0f} times")
        if slip:
            print(f"      {', '.join(slip)} would slide out: needs friction "
                  f"{max(slip.values()):.2f}, counted on "
                  f"{st.FRICTION}. Fix it with glue or a stop.")
        if not ok and not slip:
            print("      " + enough(a, s, F, M, arm, p, share))
    print(ESTIMATE)
    return 0 if good else 1


def held_twice(a, joint, s, F, M, which):
    """A bar with this joint at both ends and the load in its middle."""
    if np.any(M) or a.arm or a.at or abs(F @ joint.away) > 1e-9:
        raise Wrong("--between takes only --weight, --side or a --force "
                    "across the bar")
    span, load = a.between, float(np.linalg.norm(F))
    # an end that cannot turn gets F L / 8, one that can turn leaves F L / 4
    # to the middle of the bar; the real one lies between them
    turn = np.cross(joint.away, F / 2) * span / 4
    w, h = joint.section
    share = st.ADVICE[a.time]
    print(f"A bar held by this joint at both ends, {span:g} mm free, "
          f"{load:.1f} N in the middle")
    good = True
    for p in which:
        out = []
        for what, m in (("joint, ends that cannot turn", turn),
                        ("joint, ends that can turn", 0 * turn)):
            r = s.under(F / 2, m, p)
            slip = any(v > st.FRICTION for v in r["rub"].values())
            out.append((np.inf if slip else r["use"], f"{what} ({why(r)})"))
        bar = st.bar(joint, p)
        side = np.cross(joint.up, joint.away)
        out.append((abs(F @ joint.up) * span / 4 / bar["bend down"]
                    + abs(F @ side) * span / 4 / bar["bend side+"],
                    f"the bar itself, {w:g} x {h:g} mm, in its middle"))
        use, what = max(out)
        ok = use <= share
        good &= ok
        print(f"{'  ok' if ok else 'FAIL'}  {st.PLASTICS[p]['name']}: "
              + (f"the shape does not hold this load: {what}"
                 if np.isinf(use) else
                 f"breaks at {1 / use:.1f} times this load, wanted for a "
                 f"{a.time} load: {1 / share:.0f} times. First: {what}"))
    print("How far the bar sags is not calculated. " + ESTIMATE)
    return 0 if good else 1


def do_angles(a):
    joint, params = used(a.joint, with_play(a.joint, sizes(a.sizes),
                                            a.play))
    s = strong(joint, a.play, a.play_up)
    way = {k: f for k, (f, m) in c.cases(joint).items() if k in NEWTON}
    print(f"{a.joint}, force through the middle of the joint, from "
          f"{a.start} (0) to {a.to}: N where it breaks "
          f"(short x {st.ADVICE['short']:.2f}, lasting x "
          f"{st.ADVICE['lasting']:.2f})\n")
    print("| Angle | " + " | ".join(m["name"] + " | gives way first"
                                    for m in st.PLASTICS.values()) + " |")
    print("|---" * (1 + 2 * len(st.PLASTICS)) + "|")
    for deg in np.arange(0, 90 + 1e-9, a.step):
        v = np.radians(deg)
        f = np.cos(v) * way[a.start] + np.sin(v) * way[a.to]
        f[np.abs(f) < 1e-12] = 0
        cells = []
        for p in st.PLASTICS:
            r = s.under(f, np.zeros(3), p)
            cells += ["free" if np.isinf(r["use"])
                      else figure(1 / r["use"]), why(r)]
        print(f"| {deg:.0f} | " + " | ".join(cells) + " |")
    print("\n" + ESTIMATE)
    return 0


def _one(job):
    name, given, play, play_up = job
    try:
        return table(cat.build(name, **with_play(name, given, play)), None, play, play_up)
    except ValueError as e:
        return str(e)


def do_table(a):
    many = sizes(a.sizes, True)
    combos = [dict(zip(many, v)) for v in itertools.product(*many.values())]
    if len(combos) > 60:
        raise Wrong(f"{len(combos)} combinations; 60 at most")
    for g in combos[:1]:
        cat.build(a.joint, **g)
    loads = a.loads.split(",")
    known = list(c.cases(cat.build(a.joint, **combos[0])))
    if set(loads) - set(known):
        raise Wrong(f"loads are: {', '.join(known)}")
    with ProcessPoolExecutor() as pool:
        got = list(pool.map(_one, [(a.joint, g, a.play, a.play_up)
                                   for g in combos]))
    share = st.ADVICE.get(a.time, 1.0)
    print(f"{a.joint}: " + ("load that breaks it"
                            if a.time == "breaks" else
                            f"advised {a.time} load, {share:.2f} of the "
                            "calculated strength")
          + "; pull, push, up, down, side in N, the others in N m\n")
    print("| " + " | ".join(many) + " | Plastic | " + " | ".join(loads)
          + " |")
    print("|---" * (len(many) + 1 + len(loads)) + "|")
    for g, t in zip(combos, got):
        first = " | ".join(f"{v:g}" for v in g.values())
        if isinstance(t, str):
            print(f"| {first} | cannot be built: {t} |" + " |" * len(loads))
            continue
        for p, r in t.items():
            print(f"| {first} | {st.PLASTICS[p]['name']} | " + " | ".join(
                "free" if r[k]["holds"] == 0 else figure(
                    r[k]["holds"] * share / (1 if k in NEWTON else 1000))
                for k in loads) + " |")
    print("\n" + ESTIMATE)
    return 0


def _page(name):
    j = cat.JOINTS[name]
    joint, params = used(name, {})
    solids = c.fitted(joint, PLAY, PLAY_UP)
    order = "; ".join(draw.order(joint))
    sheet = draw.blueprint(joint, solids, cat.title(name), [
        "Assembly: " + order, "Open: " + j["free"]])
    tab = table(joint, solids)
    w, h = joint.section
    text = [f"## {name}", "", f"{j['english'].capitalize()} ({j['kind']}). "
            f"{j['use']}", "",
            f"- Japanese name: {j['japanese']}",
            f"- Drawing: [{name}.svg](../blueprints/{name}.svg)",
            f"- Open: {j['free']}", f"- Assembly: {order}",
            "- Sizes, default: " + ", ".join(
                f"`{k}={v:.4g}`" for k, v in params.items())]
    text += [f"- Note: {joint.note}"] if joint.note else []
    text += [f"- Sources: {j['source']}", ""]
    bar = {p: st.bar(joint, p) for p in tab}
    part = [f"{k} {100 * tab['petg'][k]['holds'] / bar['petg'][k]:.0f} %"
            for k in ("pull", "down", "side+", "bend down", "bend side+",
                      "twist+") if tab["petg"][k]["holds"]]
    return (name, sheet, "\n".join(text),
            "\n".join([f"## {name}, section {w:g} x {h:g} mm", ""]
                      + rows(tab)
                      + ["", "Of an uncut bar: " + ", ".join(part), ""]))


def do_docs(a):
    root = Path(a.folder)
    if not (root / "SKILL.md").exists():
        raise Wrong(f"{root} holds no SKILL.md")
    with ProcessPoolExecutor() as pool:
        pages = list(pool.map(_page, cat.JOINTS))
    (root / "blueprints").mkdir(exist_ok=True)
    (root / "references").mkdir(exist_ok=True)
    for name, sheet, _, _ in pages:
        (root / "blueprints" / f"{name}.svg").write_text(sheet)
    (root / "blueprints" / "overview.svg").write_text(draw.overview(
        [(cat.label(n), cat.build(n)) for n in cat.JOINTS], 5))
    made = ("Written by `bambu-retarget sashimono docs`; change the tools, "
            "not this file.\n\n")
    (root / "references" / "catalog.md").write_text(
        "# The joints\n\n![All joints](../blueprints/overview.svg)\n\n" + made + "Parts, axes and load names: "
        "[strength.md](strength.md).\n\n"
        + "\n".join(p[2] for p in pages))
    (root / "references" / "strength-tables.md").write_text(
        "# What each joint holds at its default size\n\n" + made
        + ESTIMATE + "\n\n`breaks`: calculated. `short`: a third of it, for "
        "a load of minutes. `lasting`: a sixth, for a load that stays. "
        "`free`: only friction holds that motion. For the same shape at k "
        "times the size, forces grow with k² and moments with k³; for "
        "other proportions run `table`.\n\n" + "\n".join(p[3]
                                                         for p in pages))
    print(f"{len(pages)} joints written to {root}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="bambu-retarget sashimono", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, f, joint=True):
        p = sub.add_parser(name)
        p.set_defaults(f=f)
        if joint:
            p.add_argument("joint", type=cat.key)
            p.add_argument("sizes", nargs="*", metavar="size=mm")
        return p

    def fit(p, files=False):
        p.add_argument("--play", type=float, default=PLAY,
                       help="gap per face, mm (default %(default)s)")
        p.add_argument("--play-up", type=float, default=PLAY_UP,
                       help="gap of faces that look up or down on the plate")
        if files:
            p.add_argument("--nozzle", type=float, default=0.4,
                           choices=sorted(NOZZLES))
            p.add_argument("--out", help="folder; without it only checks")
            p.add_argument("--name", help="start of the file names")
    add("list", do_list, False)
    add("show", do_show)
    p = add("make", do_make)
    fit(p, True)
    p.add_argument("--total", type=float, help="a splice: length of the "
                   "whole bar, the joint in the middle")
    p = sub.add_parser("cut")
    p.set_defaults(f=do_cut)
    p.add_argument("model", help="closed STL or 3MF, mm")
    p.add_argument("joint", type=cat.key)
    p.add_argument("sizes", nargs="*", metavar="size=mm")
    p.add_argument("--axis", required=True, choices=["x", "y", "z"],
                   help="along the bar to cut")
    p.add_argument("--up", required=True, choices=list(AXES),
                   help="the joint's z: up on the plate")
    p.add_argument("--at", type=float, required=True,
                   help="where along the axis, in the model's coordinates")
    p.add_argument("--supports", action="store_true",
                   help="accept a model that hangs in the air as it lies")
    fit(p, True)
    p = add("coupon", do_coupon)
    p.add_argument("--plays", default="0.05,0.10,0.15,0.20")
    p.add_argument("--play-up", type=float, default=PLAY_UP,
                   help="as in make, the same in every set")
    p.add_argument("--nozzle", type=float, default=0.4,
                   choices=sorted(NOZZLES))
    p.add_argument("--out", required=True)
    p.add_argument("--name")
    p = add("strength", do_strength)
    fit(p)
    p.add_argument("--plastic", choices=["both", *st.PLASTICS],
                   default="both")
    p.add_argument("--time", choices=list(st.ADVICE), default="lasting")
    for o, t in (("pull", "N, along the loaded member"),
                 ("push", "N, against the joint"), ("side", "N, sideways"),
                 ("weight", "kg, hanging from the loaded member"),
                 ("bend", "N m, far end pressed down"),
                 ("bend-side", "N m, sideways"), ("twist", "N m")):
        p.add_argument(f"--{o}", type=float, default=0.0, help=t)
    p.add_argument("--arm", type=float, default=0.0, help="mm from the "
                   "middle of the joint to where the forces act")
    p.add_argument("--between", type=float, metavar="MM", help="a bar with "
                   "this joint at both ends, the load in its middle: the "
                   "free length")
    p.add_argument("--force", help="x,y,z in N, in the joint's axes")
    p.add_argument("--moment", help="x,y,z in N m")
    p.add_argument("--at", help="x,y,z in mm where the forces act")
    p = add("angles", do_angles)
    fit(p)
    p.add_argument("--from", dest="start", choices=NEWTON, default="pull")
    p.add_argument("--to", choices=NEWTON, default="down")
    p.add_argument("--step", type=float, default=15)
    p = add("table", do_table)
    fit(p)
    p.add_argument("--time", choices=["breaks", *st.ADVICE],
                   default="lasting")
    p.add_argument("--loads",
                   default="pull,down,side+,bend down,bend side+,twist+")
    p = sub.add_parser("docs")
    p.set_defaults(f=do_docs)
    p.add_argument("folder")
    # "--up -x" and "--force -1,0,0": the minus is not another option
    words, argv = list(sys.argv[1:] if argv is None else argv), []
    while words:
        w = words.pop(0)
        if w in ("--up", "--force", "--moment", "--at") and words:
            w += "=" + words.pop(0)
        argv.append(w)
    a = ap.parse_args(argv)
    try:
        if getattr(a, "joint", None) and a.joint not in cat.JOINTS:
            raise Wrong(f"no joint '{a.joint}'; there are: "
                        f"{', '.join(cat.JOINTS)}")
        return a.f(a)
    except (Wrong, KeyError) as e:
        print(f"sashimono: {e.args[0]}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"sashimono: {a.joint} cannot be made so: {e}",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
