"""Mesh check and repair, on meshes broken on purpose. Where BambuStudio is
installed, its own mesh statistics are the judge of the repaired file.

Run: make test
"""

import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import mesh_check as C  # noqa: E402

STUDIO = shutil.which("bambu-studio") or "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"


def ball(r=10.0, sub=3):
    m = trimesh.creation.icosphere(sub, r)
    return np.array(m.vertices), np.array(m.faces)


def box(at=(0, 0, 0), size=5.0):
    m = trimesh.creation.box((size,) * 3)
    return np.array(m.vertices) + at, np.array(m.faces)


def join(*ms):
    n = np.cumsum([0] + [len(v) for v, _ in ms])
    return np.vstack([v for v, _ in ms]), np.vstack([f + k for (_, f), k in zip(ms, n)])


def shared(v, f):
    u, inv = np.unique(v.round(9), axis=0, return_inverse=True)
    return u, inv.ravel()[f]


def volume(v, f):
    return trimesh.Trimesh(v, f, process=False).volume


V, F = ball()
VOL = volume(V, F)
FIN = (np.vstack([V, V[F[0][:1]] * 1.1]), np.vstack([F, [F[0][0], F[0][1], len(V)]]))
FIN_IN = (np.vstack([V, V[F[0][:1]] * 0.9]), np.vstack([F, [F[0][0], F[0][1], len(V)]]))
# the triangles of a cap have their own vertices, 0.002 mm off
CAP = V[F].mean(1)[:, 2] > 8
CRACK = (np.vstack([V, V + 0.001]), np.where(CAP[:, None], F + len(V), F))
TURNED = np.where((np.arange(len(F)) < 9)[:, None], F[:, ::-1], F)
# a neighbour's edge is split in two, this side's is not
TJ_V = np.vstack([V, V[F[0][:2]].mean(0)])
TJ = (TJ_V, np.vstack([F[1:], [[F[0][0], len(V), F[0][2]], [len(V), F[0][1], F[0][2]]]]))

BROKEN = {  # mesh, volume after the repair, triangles after the repair
    "one triangle missing": ((V, F[1:]), VOL, len(F)),
    "turned triangles": ((V, TURNED), VOL, len(F)),
    "inside out": ((V, F[:, ::-1]), VOL, len(F)),
    "repeated triangle": ((V, np.vstack([F, F[:1]])), VOL, len(F)),
    "repeated triangle, turned": ((V, np.vstack([F, F[:1, ::-1]])), VOL, len(F)),
    "collapsed triangle": ((V, np.vstack([F, [[3, 3, 5]]])), VOL, len(F)),
    "fin outside": (FIN, VOL, len(F)),
    "fin outside, turned": ((FIN[0], np.vstack([F, FIN[1][-1:, ::-1]])), VOL, len(F)),
    "fin inside": (FIN_IN, VOL, len(F)),
    "fin inside, turned": ((FIN_IN[0], np.vstack([F, FIN_IN[1][-1:, ::-1]])), VOL, len(F)),
    "loose triangle": ((np.vstack([V, box()[0][:3] + 30]), np.vstack([F, np.arange(3) + len(V)])), VOL, len(F)),
    "crack": (CRACK, VOL, len(F)),
    "T-junction": (TJ, VOL, len(F) + 2),
    "bodies on one edge": (shared(*join(box(), box((5, 5, 0)))), 250.0, 24),
    "holes that touch at a corner": ((V, np.delete(F, [0, 1, 700], 0)), VOL, len(F)),
}


@pytest.mark.parametrize("name", BROKEN)
def test_a_broken_mesh_is_found_and_closed(name):
    (v, f), vol, n = BROKEN[name]
    assert any(C.defects(v, f).values())
    r = C.repair(v, f)
    w, g = v[r["vertex_source"]], r["faces"]
    assert not any(C.defects(w, g).values())
    assert trimesh.Trimesh(w, g, process=False).is_watertight
    assert volume(w, g) == pytest.approx(vol, rel=2e-3)
    assert len(g) == n


@pytest.mark.parametrize("name", BROKEN)
def test_kept_triangles_stay_where_they_were(name):
    (v, f), *_ = BROKEN[name]
    r = C.repair(v, f)
    old = r["face_source"] >= 0
    now = np.sort(v[r["vertex_source"]][r["faces"][old]], axis=1)
    was = np.sort(v[f[r["face_source"][old]]], axis=1)
    assert np.abs(now - was).max() <= C.WELD
    assert (np.diff(r["face_source"][old]) > 0).all()


def test_closed_meshes_have_no_defects():
    hollow = join(ball(), (ball(5)[0], ball(5)[1][:, ::-1]))      # a cavity points inwards and is right
    for v, f in (ball(), box(), hollow, join(box(), box((5, 5, 0))), join(ball(), box())):
        assert not any(C.defects(v, f).values())


def test_a_cavity_survives_a_repair():
    v, f = join(ball(), (ball(5)[0], ball(5)[1][:, ::-1]))
    r = C.repair(v, f[1:])
    assert volume(v[r["vertex_source"]], r["faces"]) == pytest.approx(volume(v, f), rel=2e-3)


def test_a_hole_above_the_limit_is_refused_and_closed_when_asked():
    f = F[~CAP]
    with pytest.raises(C.Unrepairable, match="--max-hole"):
        C.repair(V, f)
    r = C.repair(V, f, max_hole=20)
    assert not any(C.defects(V[r["vertex_source"]], r["faces"]).values())
    # the limit is in final millimetres
    assert C.repair(V, f, scale=0.1)["done"]["holes_closed_mm"][0] < 2


def test_a_patch_through_the_part_is_refused():
    v, f = box(size=10.0)
    top = v[f].mean(1)[:, 2] > 4.9
    spike = trimesh.creation.cone(1.0, 6.0)
    m = join((v, f[~top]), (np.array(spike.vertices) + [0, 0, 2], np.array(spike.faces)))
    with pytest.raises(C.Unrepairable, match="cut through"):
        C.repair(*m, max_hole=20)


def test_a_moebius_strip_is_refused():
    a = np.linspace(0, 2 * np.pi, 20, endpoint=False)
    rim = lambda s: np.c_[np.cos(a) * (3 + s * np.cos(a / 2)), np.sin(a) * (3 + s * np.cos(a / 2)), s * np.sin(a / 2)]  # noqa: E731
    v, f = np.vstack([rim(-1), rim(1)]), []
    for i in range(20):
        j, (p, q) = (i + 1) % 20, ((i + 1) % 20, (i + 1) % 20 + 20) if i < 19 else (20, 0)
        f += [[i, p, i + 20], [p, q, i + 20]]
    with pytest.raises(C.Unrepairable, match="one side"):
        C.repair(v, np.array(f), max_hole=20)


def test_needless_triangles_are_counted_at_the_printed_size():
    v, f = box()
    for _ in range(5):
        v, f = trimesh.remesh.subdivide(v, f)
    assert C.triangles_needed(v, f, C.RESOLUTION) == 12
    v, f = ball(sub=5)
    full, small = C.triangles_needed(v, f, 0.012), C.triangles_needed(v, f, 0.012 / 0.2)
    assert small < full < len(f)
    assert C.triangles_needed(v, f[1:], 0.012) is None


# ------------------------------------------------------------------ files

MODEL = """<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
 <resources>
  <object id="1" type="model"><mesh><vertices>
%s
  </vertices><triangles>
%s
  </triangles></mesh></object>
  <object id="2" type="model"><mesh><vertices>
%s
  </vertices><triangles>
%s
  </triangles></mesh></object>
 </resources>
 <build><item objectid="1"/><item objectid="2" transform="1 0 0 0 1 0 0 0 1 40 0 0"/></build>
</model>"""


def rows(v, f, paint):
    return ("\n".join(f'<vertex x="{x!r}" y="{y!r}" z="{z!r}"/>' for x, y, z in v.tolist()),
            "\n".join(f'<triangle v1="{a}" v2="{b}" v3="{c}" paint_color="{paint(i)}"/>' for i, (a, b, c) in enumerate(f.tolist())))


def project(path, broken, extra=None):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", C.CONTENT_TYPES)
        z.writestr("_rels/.rels", C.RELS)
        z.writestr("3D/3dmodel.model", MODEL % (*rows(*broken, lambda i: "8" if i % 2 else "0C"), *rows(*box(), lambda i: "4")))
        for n, d in {"Metadata/note.bin": b"\0\1kept", **(extra or {})}.items():
            z.writestr(n, d)
    return path


def painted(path, oid):
    text = zipfile.ZipFile(path).read("3D/3dmodel.model").decode()
    block = re.search(rf'<object id="{oid}".*?</object>', text, re.S).group(0)
    return re.findall(r'<triangle [^>]*?/>', block)


def test_repair_keeps_paint_the_other_mesh_and_every_other_entry(tmp_path):
    src = project(tmp_path / "a.3mf", (V, F[1:]))
    out = tmp_path / "b.3mf"
    assert C.main(["check", str(src)]) == 1
    assert C.main(["repair", str(src), "--out", str(out)]) == 0
    assert C.main(["check", str(out)]) == 0
    was, now = painted(src, 1), painted(out, 1)
    code = lambda r: re.search(r'paint_color="(\w+)"', r).group(1)  # noqa: E731
    assert [code(r) for r in was] == [code(r) for r in now[:-1]]
    assert code(now[-1]) in ("8", "0C")                           # the patch is painted like a neighbour
    assert painted(src, 2) == painted(out, 2)
    a, b = zipfile.ZipFile(src), zipfile.ZipFile(out)
    assert a.namelist() == b.namelist()
    assert all(a.read(n) == b.read(n) for n in a.namelist() if n != "3D/3dmodel.model")


def test_nothing_is_written_when_a_part_cannot_be_repaired(tmp_path, capsys):
    out = tmp_path / "b.3mf"
    assert C.main(["repair", str(project(tmp_path / "a.3mf", (V, F[~CAP]))), "--out", str(out)]) == 1
    assert "NOT REPAIRED" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == [tmp_path / "a.3mf"]


def test_a_closed_project_is_left_alone(tmp_path, capsys):
    out = tmp_path / "b.3mf"
    assert C.main(["repair", str(project(tmp_path / "a.3mf", (V, F))), "--out", str(out)]) == 0
    assert "already closed" in capsys.readouterr().out and not out.exists()


def test_refused_inputs(tmp_path):
    src = project(tmp_path / "a.3mf", (V, F[1:]), {"Metadata/plate_1.gcode": "G1"})
    (tmp_path / "bad.3mf").write_text("no zip")
    (tmp_path / "there.3mf").write_text("mine")
    for a in (["repair", str(src), "--out", str(tmp_path / "b.3mf")],          # sliced: its G-code would be stale
              ["repair", str(src), "--out", str(tmp_path / "b.stl")],
              ["repair", str(src), "--out", str(tmp_path / "there.3mf")],
              ["check", str(tmp_path / "none.3mf")], ["check", str(tmp_path / "bad.3mf")],
              ["check", str(src), "--scale", "0"]):
        with pytest.raises(SystemExit) as e:
            C.main(a)
        assert e.value.code == 2
    assert (tmp_path / "there.3mf").read_text() == "mine"


def studio_info(path):
    t = subprocess.run([STUDIO, "--info", str(path)], capture_output=True, text=True, timeout=120,
                       cwd=path.parent).stdout  # it leaves a result.json where it runs
    return dict(re.findall(r"^(\w+) = +(\S+)$", t, re.M))


@pytest.mark.skipif(not Path(STUDIO).exists(), reason="BambuStudio is not installed")
def test_bambustudio_finds_every_repaired_mesh_closed(tmp_path):
    # one file with all the broken meshes side by side: one start of the slicer each, before and after
    ms = [(v + [30.0 * i, 0, 0], f) for i, ((v, f), *_) in enumerate(BROKEN.values())]
    v, f = join(*ms)
    trimesh_in, out = tmp_path / "a.3mf", tmp_path / "b.3mf"
    C.write_plain_3mf(trimesh_in, v, f)
    before = studio_info(trimesh_in)
    assert before["manifold"] == "no" and int(before["open_edges"]) > 0
    assert C.main(["repair", str(trimesh_in), "--out", str(out)]) == 0
    after = studio_info(out)
    assert after["manifold"] == "yes" and "open_edges" not in after
    assert int(after["number_of_facets"]) == sum(n for *_, n in BROKEN.values())
    assert float(after["volume"]) == pytest.approx(sum(vol for _, vol, _ in BROKEN.values()), rel=2e-3)


def test_an_stl_becomes_a_closed_3mf(tmp_path):
    v, f = BROKEN["bodies on one edge"][0]
    src, out = tmp_path / "a.stl", tmp_path / "b.3mf"
    trimesh.Trimesh(v, f, process=False).export(src)
    assert C.main(["check", str(src)]) == 1
    assert C.main(["repair", str(src), "--out", str(out)]) == 0
    assert C.main(["check", str(out)]) == 0
