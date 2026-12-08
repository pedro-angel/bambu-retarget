"""Tests for retarget_3mf.py (synthetic two-cube 3MF) and verify_gcode.py (synthetic G-code).

    uv run --with pytest --with numpy --with scipy --with defusedxml pytest tests/test_retarget.py
    E2E_JOB=<project>/models/<name>/job.toml ... pytest tests/test_retarget.py   # adds the end-to-end run on a real file
"""

import json
import os
import re
import shutil
import zipfile
from pathlib import Path

import numpy as np
import pytest

import retarget_3mf as rt
import verify_gcode as vg
from bambu_job import Job

ROOT = Path(__file__).resolve().parents[1]

CUBE_V = [(x, y, z) for z in (0, 10) for y in (0, 10) for x in (0, 10)]
CUBE_T = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4),
          (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]
IDENT = "1 0 0 0 1 0 0 0 1"


def mesh_obj(mid, paint):
    """paint: None, a code for all triangles, or a list of codes per triangle."""
    vs = "".join(f'     <vertex x="{x}" y="{y}" z="{z}"/>\n' for x, y, z in CUBE_V)
    ts = ""
    for i, (a, b, c) in enumerate(CUBE_T):
        code = paint[i] if isinstance(paint, list) else paint
        pc = f' paint_color="{code}"' if code else ""
        ts += f'     <triangle v1="{a}" v2="{b}" v3="{c}"{pc}/>\n'
    return (f'  <object id="{mid}" type="model">\n   <mesh>\n    <vertices>\n{vs}    </vertices>\n'
            f'    <triangles>\n{ts}    </triangles>\n   </mesh>\n  </object>\n')


def make_3mf(path: Path, paint_a="8", paint_b=None, second_part_dz=None, inline=False):
    """Object 3 (mesh 1, optional mesh 5 as a second part) and object 6 (mesh 2), one per plate.

    inline: the meshes are objects of 3D/3dmodel.model and the components carry no p:path
    (layout written by BambuStudio for some MakerWorld projects); else 3D/Objects/object_1.model."""
    head = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" '
            'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
            'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">\n <resources>\n')
    mesh_objs = mesh_obj(1, paint_a) + mesh_obj(2, paint_b)
    if second_part_dz is not None:
        mesh_objs += mesh_obj(5, paint_a)
    meshes = head + mesh_objs + " </resources>\n <build/>\n</model>\n"
    pp = "" if inline else 'p:path="/3D/Objects/object_1.model" '
    comp_a = f'    <component {pp}objectid="1" transform="{IDENT} 0 0 5"/>\n'
    if second_part_dz is not None:
        comp_a += f'    <component {pp}objectid="5" transform="{IDENT} 20 0 {5 + second_part_dz}"/>\n'
    root = (head + (mesh_objs if inline else "") +
            f'  <object id="3" type="model">\n   <components>\n{comp_a}   </components>\n  </object>\n'
            '  <object id="6" type="model">\n   <components>\n'
            f'    <component {pp}objectid="2" transform="{IDENT} 0 0 0"/>\n'
            '   </components>\n  </object>\n </resources>\n <build>\n'
            f'  <item objectid="3" transform="{IDENT} 100 50 -5" printable="1"/>\n'
            f'  <item objectid="6" transform="{IDENT} 30 30 0" printable="1"/>\n </build>\n</model>\n')
    part5 = ('    <part id="5" subtype="normal_part"><metadata key="name" value="a2"/>'
             '<metadata key="extruder" value="1"/></part>\n') if second_part_dz is not None else ""
    settings = ('<?xml version="1.0" encoding="UTF-8"?>\n<config>\n'
                '  <object id="3">\n    <metadata key="name" value="A"/>\n    <metadata key="extruder" value="1"/>\n'
                '    <part id="1" subtype="normal_part"><metadata key="name" value="a"/><metadata key="extruder" value="1"/></part>\n'
                + part5 +
                '  </object>\n  <object id="6">\n    <metadata key="name" value="B"/>\n    <metadata key="extruder" value="1"/>\n'
                '    <part id="2" subtype="normal_part"><metadata key="name" value="b"/></part>\n  </object>\n'
                '  <plate>\n    <metadata key="plater_id" value="1"/>\n    <metadata key="locked" value="false"/>\n'
                '    <metadata key="thumbnail_file" value="Metadata/plate_1.png"/>\n'
                '    <model_instance><metadata key="object_id" value="3"/><metadata key="instance_id" value="0"/>'
                '<metadata key="identify_id" value="100"/></model_instance>\n  </plate>\n'
                '  <plate>\n    <metadata key="plater_id" value="2"/>\n    <metadata key="locked" value="false"/>\n'
                '    <metadata key="thumbnail_file" value="Metadata/plate_2.png"/>\n'
                '    <model_instance><metadata key="object_id" value="6"/><metadata key="instance_id" value="0"/>'
                '<metadata key="identify_id" value="200"/></model_instance>\n  </plate>\n'
                '  <assemble>\n   <assemble_item object_id="3" instance_id="0" transform="1 0 0 0 1 0 0 0 1 0 0 0" offset="0 0 0"/>\n  </assemble>\n'
                '</config>\n')
    proj = {"filament_colour": ["#FFFFFF", "#00FF00"], "print_sequence": "by layer",
            "different_settings_to_system": ["sparse_infill_density", "", ""], "sparse_infill_density": "35%",
            "extruder_clearance_height_to_rod": "34"}
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("3D/3dmodel.model", root)
        if not inline:
            z.writestr("3D/Objects/object_1.model", meshes)
        z.writestr("Metadata/model_settings.config", settings)
        z.writestr("Metadata/project_settings.config", json.dumps(proj))
        z.writestr("Metadata/plate_1.png", b"png1")
        z.writestr("Metadata/plate_2.png", b"png2")
        z.writestr("Metadata/filament_sequence.json", '{"plate_1": {}, "plate_2": {}}')
        z.writestr("Auxiliaries/keep.txt", b"designer data")


def make_profiles(root: Path):
    (root / "machine").mkdir(parents=True)
    (root / "process").mkdir(parents=True)
    (root / "machine" / "base.json").write_text(json.dumps({"printable_height": "256", "nozzle_height": "4.76",
                                                            "printable_area": ["0x0", "256x0", "256x256", "0x256"]}))
    (root / "machine" / "tmpl.json").write_text(json.dumps({"name": "tmpl", "machine_start_gcode": ";real start"}))
    (root / "machine" / "M.json").write_text(json.dumps({
        "name": "M", "inherits": "base", "include": ["tmpl"], "printer_model": "Test",
        "extruder_clearance_height_to_rod": "25", "extruder_clearance_height_to_lid": "256",
        "extruder_clearance_max_radius": "73", "extruder_clearance_dist_to_rod": "56.5"}))
    (root / "process" / "P.json").write_text(json.dumps({"name": "P", "layer_height": "0.08", "skirt_loops": "0"}))


def make_job(tmp: Path, scale=0.5, overrides=False, **kw) -> Job:
    src = tmp / "src.3mf"
    make_3mf(src, **kw)
    make_profiles(tmp / "profiles")
    (tmp / "job.toml").write_text(f'''
name = "t"
source = "{src}"
scale = {scale}
vertex_overrides = {"true" if overrides else "false"}
[output]
build_dir = "{tmp / 'build'}"
[filaments]
colours = ["#FFFFFF", "#00FF00"]
assignment = "auto"
[plate]
size = [256, 256]
margin = 3.0
[printer]
profiles_dir = "{tmp / 'profiles'}"
machine = "M"
process = "P"
[printer.process_overrides]
print_sequence = "by object"
[fit]
unknown_table_is_ignored = 1
''')
    return Job(tmp / "job.toml")


def mesh_file(z):
    """Name of the archive member that holds the meshes."""
    return "3D/Objects/object_1.model" if "3D/Objects/object_1.model" in z.namelist() else "3D/3dmodel.model"


def out_files(job):
    z = zipfile.ZipFile(job.retargeted)
    return z, z.read("Metadata/model_settings.config").decode(), z.read(mesh_file(z)).decode()


def world_vertices(job, obj_id):
    """Print-pose vertices per part of an output object."""
    z = zipfile.ZipFile(job.retargeted)
    objects, items = rt.read_root(z.read("3D/3dmodel.model").decode())
    meshes = {int(m.group(1)): rt.Mesh("f", int(m.group(1)), m.group(0))
              for m in rt.OBJ_RE.finditer(z.read(mesh_file(z)).decode()) if "<mesh>" in m.group(0)}
    (A, t), = [(A, t) for oid, A, t in items if oid == obj_id]
    return {p.key: (meshes[p.mesh_id].vertices @ p.A.T + p.t) @ A.T + t for p in objects[obj_id]}


# ------------------------------------------------------------------ retarget

def test_paint_stripped_and_extruder_assigned(tmp_path):
    job = make_job(tmp_path, paint_a="8", paint_b=None)
    rep = rt.retarget(job)
    z, settings, mesh = out_files(job)
    assert "paint_color" not in mesh
    # object 3 painted '8' -> filament 2; object 6 unpainted -> its extruder metadata (1)
    assert re.search(r'<object id="3">\s*<metadata key="name" value="A" />\s*<metadata key="extruder" value="2" />', settings)
    assert re.search(r'<part id="1"[^>]*>\s*<metadata key="name" value="a" />\s*<metadata key="extruder" value="2" />', settings)
    assert re.search(r'<object id="6">\s*<metadata key="name" value="B" />\s*<metadata key="extruder" value="1" />', settings)
    assert re.search(r'<part id="2"[^>]*>.*?<metadata key="extruder" value="1" />', settings, re.S)
    assert {o["id"]: o["filament"] for o in rep["objects"]} == {3: 2, 6: 1}
    pm = json.loads(job.part_map.read_text())
    assert pm["3:0"]["filament"] == 2 and pm["3:0"]["mesh_id"] == 1 and pm["6:0"]["subtype"] == "normal_part"
    proj = json.loads(z.read("Metadata/project_settings.config"))
    assert proj["filament_colour"] == ["#FFFFFF", "#00FF00"] and proj["print_sequence"] == "by object"
    assert proj["extruder_clearance_height_to_rod"] == "25"
    assert z.read("Auxiliaries/keep.txt") == b"designer data"


def test_mixed_paint_fails(tmp_path, capsys):
    job = make_job(tmp_path, paint_a=["8"] * 6 + ["4"] * 6)
    with pytest.raises(SystemExit) as e:
        rt.retarget(job)
    assert e.value.code == 1
    err = capsys.readouterr().err
    assert "mesh 1" in err and "mixed paint_color" in err and "'8'" in err and "'4'" in err


def test_override_count_mismatch_fails(tmp_path, capsys):
    job = make_job(tmp_path, overrides=True)
    d = job.build_dir / "vertex_overrides"
    d.mkdir(parents=True)
    np.save(d / "1.npy", np.zeros((7, 3)))
    with pytest.raises(SystemExit) as e:
        rt.retarget(job)
    assert e.value.code == 1
    err = capsys.readouterr().err
    assert "3:0" in err and "has 7 vertices" in err and "mesh has 8" in err


def test_scale_and_seat(tmp_path):
    # second part 0.03 mm above the first (seated); override raises the first part by 0.5 mm
    job = make_job(tmp_path, scale=0.5, overrides=True, second_part_dz=0.03)
    d = job.build_dir / "vertex_overrides"
    d.mkdir(parents=True)
    v = np.array(CUBE_V, dtype=float)
    v[:, 2] += 0.5
    np.save(d / "1.npy", v)
    rep = rt.retarget(job)
    parts = world_vertices(job, 3)
    zmin = {k: float(p[:, 2].min()) for k, p in parts.items()}
    assert zmin["3:0"] == pytest.approx(0, abs=1e-6) and zmin["3:1"] == pytest.approx(0, abs=1e-6)
    size = parts["3:0"].max(0) - parts["3:0"].min(0)
    assert size == pytest.approx([5, 5, 5], abs=1e-6)        # 10 mm cube x 0.5
    obj6 = world_vertices(job, 6)["6:0"]
    assert obj6[:, 2].min() == pytest.approx(0, abs=1e-9)
    # 3:1 (0.03 above) is the lowest after the override, so only 3:0 moves (down by 0.47)
    assert [(s["part"], round(s["dz_orig"], 6)) for s in rep["seat"]] == [("3:0", -0.47)]


def test_override_written_at_full_precision(tmp_path):
    # rounding to 1e-6 inverted a sliver triangle of a real part; the file must carry the exact floats
    job = make_job(tmp_path, scale=0.5, overrides=True)
    d = job.build_dir / "vertex_overrides"
    d.mkdir(parents=True)
    v = np.array(CUBE_V, dtype=float) + np.array([1e-9, 3.3333333333e-7, 0.123456789012345])
    np.save(d / "1.npy", v)
    rt.retarget(job)
    with zipfile.ZipFile(job.retargeted) as z:
        text = next(z.read(n).decode() for n in z.namelist() if n.endswith(".model") and b'id="1"' in z.read(n)
                    and b"<mesh" in z.read(n))
    blk = re.search(r'<object id="1"[^>]*>.*?</object>', text, re.S).group(0)
    got = np.array(re.findall(r'<vertex x="([^"]*)" y="([^"]*)" z="([^"]*)"', blk), float)
    assert np.array_equal(got, v)


def test_single_plate_rewrite(tmp_path):
    job = make_job(tmp_path)
    rep = rt.retarget(job)
    z, settings, _ = out_files(job)
    assert settings.count("<plate>") == 1
    assert settings.count("<model_instance>") == 2
    assert '<metadata key="print_sequence" value="by object" />' in settings
    assert "<assemble" not in settings and rep["assemble"] == "deleted"
    names = z.namelist()
    assert "Metadata/plate_2.png" not in names and "Metadata/plate_1.png" in names
    assert json.loads(z.read("Metadata/filament_sequence.json")) == {"plate_1": {}}
    # build items written in print order (shorter object first) and inside the plate with the margin
    root = z.read("3D/3dmodel.model").decode()
    assert [int(x) for x in re.findall(r'<item objectid="(\d+)"', root)] == rep["order"]
    for o in rep["objects"]:
        x0, y0, x1, y1 = o["footprint_bbox"]
        assert x0 >= 3 - 1e-6 and y0 >= 3 - 1e-6 and x1 <= 253 + 1e-6 and y1 <= 253 + 1e-6


def test_scale_from_fit_plan(tmp_path):
    job = make_job(tmp_path)
    job.data["scale"] = "fit_plan"
    with pytest.raises(SystemExit):
        job.scale                       # fit_plan.json missing -> exit 1
    job.build_dir.mkdir(parents=True)
    (job.build_dir / "fit_plan.json").write_text('{"scale": 0.43}')
    assert job.scale == 0.43


def test_inline_meshes_paint_override_scale_and_seat(tmp_path):
    """Meshes stored as objects of 3D/3dmodel.model, components without p:path."""
    job = make_job(tmp_path, scale=0.5, overrides=True, inline=True, second_part_dz=0.0)
    over = job.vertex_overrides_dir
    over.mkdir(parents=True)
    v = np.array(CUBE_V, dtype=float)
    v[:, 2] += 0.123456789012345  # part 3:0 lifted; it must be re-seated on the object's lowest point
    np.save(over / "1.npy", v)
    r = rt.retarget(job)
    z, settings, meshes = out_files(job)
    assert "3D/Objects/object_1.model" not in z.namelist()
    assert "paint_color" not in meshes
    assert {o["id"]: o["filament"] for o in r["objects"]} == {3: 2, 6: 1}
    assert [o["part"] for o in r["seat"]] == ["3:0"]
    assert json.loads(job.part_map.read_text())["3:0"]["mesh_file"] == "3D/3dmodel.model"
    for oid in (3, 6):
        w = world_vertices(job, oid)
        allv = np.concatenate(list(w.values()))
        assert abs(allv[:, 2].min()) < 1e-9
        assert abs(np.ptp(allv[:, 2]) - 5.0) < 1e-6
        for k, pv in w.items():
            assert abs(pv[:, 2].min()) < 1e-6, k
    # build items in print order, both objects still component objects
    root = z.read("3D/3dmodel.model").decode()
    assert len(re.findall(r"<item\b", root)) == 2 and root.count("<components>") == 2


def test_build_item_that_is_a_mesh_object_fails(tmp_path, capsys):
    job = make_job(tmp_path, inline=True)
    with zipfile.ZipFile(job.source) as zin:
        data = {n: zin.read(n) for n in zin.namelist()}
    data["3D/3dmodel.model"] = data["3D/3dmodel.model"].replace(b'<item objectid="6"', b'<item objectid="2"')
    with zipfile.ZipFile(job.source, "w") as zout:
        for n, d in data.items():
            zout.writestr(n, d)
    with pytest.raises(SystemExit) as e:
        rt.retarget(job)
    assert e.value.code == 1
    assert "build item 2 is not a component object" in capsys.readouterr().err


def test_sliced_object_ids_follow_build_order(tmp_path, capsys):
    """BambuStudio renumbers objects on export; the build-item position identifies them."""
    from bambu_job import sliced_object_ids
    f = tmp_path / "sliced.3mf"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("3D/3dmodel.model", '<model><resources><object id="5"/><object id="12"/></resources>'
                   '<build p:UUID="x">\n<item objectid="5" p:UUID="a" transform="1"/><item objectid="12"/></build></model>')
    assert sliced_object_ids(f, [12, 7]) == {5: 12, 12: 7}
    with pytest.raises(SystemExit):
        sliced_object_ids(f, [12, 7, 3])
    assert "build items [5, 12]" in capsys.readouterr().err


def test_decode_paint():
    assert [rt.decode_paint(c) for c in ("4", "8", "0C", "1C", "EC")] == [1, 2, 3, 4, 17]
    with pytest.raises(SystemExit):
        rt.decode_paint("5")  # split triangle


# ------------------------------------------------------------------ verify_gcode

def gcode(layer="0.08", rod="25", objects=None, extra_change=False, xy=(50, 50)):
    """objects: list of (label, filament, height); one M620 per object start."""
    objects = objects or [(10, 1, 3.0), (20, 2, 10.0)]
    out = ["; HEADER_BLOCK_START", f"; max_z_height: {max(h for _, _, h in objects)}", "; HEADER_BLOCK_END",
           "; CONFIG_BLOCK_START", "; printer_model = Test", f"; layer_height = {layer}",
           f"; extruder_clearance_height_to_rod = {rod}", "; printable_area = 0x0,256x0,256x256,0x256",
           "; CONFIG_BLOCK_END", ";real start", f"M620 S{objects[0][1] - 1}A"]
    prev = objects[0][1]
    for label, fil, h in objects:
        if fil != prev:
            out.append(f"M620 S{fil - 1}A")
            prev = fil
        out.append(f"; start printing object, unique label id: {label}")
        out += [f"G1 Z{h}", f"G1 X{xy[0]} Y{xy[1]} E1.0"]
        if extra_change:
            out += [f"M620 S{fil % 2}A", "G1 X60 Y60 E1.0", f"M620 S{fil - 1}A", "G1 X61 Y61 E1.0"]
        out.append("; stop printing object, unique label id")
    out += ["M620 S255", "T255"]
    return out


CTX = {"printer_model": "Test", "layer_height": 0.08, "filaments": [1, 2],
       "label_to_object": {10: 1, 20: 2, 30: 3}, "expected_order": [1, 2], "predicted_max_height": 10.0,
       "start_marker": ";real start", "plate": (256, 256)}


def failed(lines, ctx=CTX):
    ctx = dict(ctx, gcode_text_head="\n".join(lines))
    return {c["name"] for c in vg.checks_from(vg.analyse(lines), ctx) if not c["ok"]}


def test_gcode_good_passes():
    assert failed(gcode()) == set()


def test_gcode_wrong_layer_height():
    assert "layer_height" in failed(gcode(layer="0.12"))


def test_gcode_extra_filament_change():
    f = failed(gcode(extra_change=True))
    assert "filament_changes" in f and "filament_blocks_contiguous" in f


def test_gcode_non_contiguous_filament_block():
    objs = [(10, 1, 3.0), (30, 2, 5.0), (20, 1, 10.0)]
    ctx = dict(CTX, expected_order=[1, 3, 2])
    f = failed(gcode(objects=objs), ctx)
    assert "filament_blocks_contiguous" in f and "filament_changes" in f


def test_gcode_object_taller_than_rod_before_last():
    objs = [(10, 1, 26.0), (20, 2, 30.0)]
    ctx = dict(CTX, predicted_max_height=30.0)
    assert failed(gcode(objects=objs), ctx) == {"earlier_objects_below_height_limit"}
    # no later object in its Y band: the slicer's limit is the lid height
    assert failed(gcode(objects=objs), dict(ctx, height_limits={1: 256.0})) == set()


def test_earlier_object_is_placed_in_front(tmp_path):
    r = rt.retarget(make_job(tmp_path))
    first, last = r["objects"]
    assert (first["side"], last["side"]) == ("front", "back")
    assert first["footprint_bbox"][3] < last["footprint_bbox"][1]


def test_compact_placement_keeps_rule_and_moves_to_centre(tmp_path):
    job = make_job(tmp_path)
    far = rt.retarget(job)
    (tmp_path / "job.toml").write_text((tmp_path / "job.toml").read_text().replace(
        "margin = 3.0", 'margin = 3.0\nplacement = "compact"\ncompact_extra = 10.0'))
    near = rt.retarget(Job(tmp_path / "job.toml"))
    need = near["rule"]["pairs"][0]["required"]
    assert near["rule"]["ok"] and [v["limit"] for v in near["rule"]["vertical"]] == [v["limit"] for v in far["rule"]["vertical"]]
    assert need + 10.0 <= near["rule"]["pairs"][0]["hull_distance"] < need + 10.1
    assert near["rule"]["pairs"][0]["hull_distance"] < far["rule"]["pairs"][0]["hull_distance"]


def test_gcode_extents_outside_plate():
    assert "xy_inside_plate" in failed(gcode(xy=(258, 50)))


def test_gcode_initial_load_is_not_a_change():
    a = vg.analyse(gcode())
    assert a["initial_loads"] == [1] and a["changes"] == [2]


# ------------------------------------------------------------------ end to end (slow)

@pytest.mark.slow
@pytest.mark.skipif(not os.environ.get("E2E_JOB"), reason="set E2E_JOB=<project>/models/<name>/job.toml")
def test_end_to_end_real_file(tmp_path):
    import slice_3mf
    src_job = Path(os.environ["E2E_JOB"]).resolve()
    project = src_job.parents[2]  # <project>/models/<name>/job.toml
    text = src_job.read_text()
    text = text.replace('source = "', f'source = "{project}/', 1)
    text = text.replace("[output]", f'[output]\nbuild_dir = "{tmp_path / "build"}"', 1)
    (tmp_path / "job.toml").write_text(text)
    job = Job(tmp_path / "job.toml")
    rep = rt.retarget(job)
    assert rep["order"][-1] == max(rep["objects"], key=lambda o: o["height"])["id"]
    slice_3mf.slice_job(job)
    r = vg.verify(job)
    assert r["go"], [c for c in r["checks"] if not c["ok"]]


def _project(path, plates, colours):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Metadata/model_settings.config",
                   "<config>" + "".join(f'<plate><metadata key="plater_id" value="{i + 1}"/></plate>'
                                        for i in range(plates)) + "</config>")
        z.writestr("Metadata/project_settings.config", json.dumps({"filament_colour": colours}))


@pytest.mark.parametrize("plates,colours,ok", [(1, ["#FFFFFF"] * 4, True), (2, ["#FFFFFF"] * 4, False),
                                               (1, ["#FFFFFF"] * 3, False)])
def test_reload_checks_plates_and_filaments(tmp_path, monkeypatch, plates, colours, ok):
    def fake_run(cmd, stdout, stderr, timeout):
        out = Path(cmd[cmd.index("--outputdir") + 1])
        _project(out / cmd[cmd.index("--export-3mf") + 1], plates, colours)
        (out / "result.json").write_text(json.dumps({"return_code": 0}))
        return type("R", (), {"returncode": 0})()

    monkeypatch.setattr(vg.subprocess, "run", fake_run)
    src = tmp_path / "in.3mf"
    src.write_bytes(b"x")
    r = vg.reload_3mf("cli", src, tmp_path / "reload", 4)
    assert r["ok"] is ok and r["plates"] == plates and r["filaments"] == len(colours)


def test_reload_fails_without_reexport(tmp_path, monkeypatch):
    def fake_run(cmd, stdout, stderr, timeout):
        (Path(cmd[cmd.index("--outputdir") + 1]) / "result.json").write_text(json.dumps({"return_code": 0}))
        return type("R", (), {"returncode": 0})()

    monkeypatch.setattr(vg.subprocess, "run", fake_run)
    src = tmp_path / "in.3mf"
    src.write_bytes(b"x")
    assert vg.reload_3mf("cli", src, tmp_path / "reload", 4)["ok"] is False


def test_declare_overrides_lists_keys_and_keeps_other_entries(tmp_path):
    import json, zipfile
    import pytest
    import slice_3mf
    from bambu_job import JobError
    p = tmp_path / "s.3mf"
    cfg = {"enable_support": "1", "wall_generator": "arachne",
           "different_settings_to_system": ["enable_prime_tower", "", "x"]}
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("Metadata/project_settings.config", json.dumps(cfg))
        z.writestr("Metadata/plate_1.gcode", "G1 X1\n")
    listed = slice_3mf.declare_overrides(p, ["enable_support", "wall_generator"])
    assert listed == ["enable_prime_tower", "enable_support", "wall_generator"]
    with zipfile.ZipFile(p) as z:
        out = json.loads(z.read("Metadata/project_settings.config"))
        assert z.read("Metadata/plate_1.gcode") == b"G1 X1\n"
    assert out["different_settings_to_system"] == ["enable_prime_tower;enable_support;wall_generator", "", "x"]
    assert out["enable_support"] == "1"
    with pytest.raises(JobError):
        slice_3mf.declare_overrides(p, ["not_a_key"])
