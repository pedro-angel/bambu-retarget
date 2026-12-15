"""Tests for tools/gate.py (GO / NO-GO decision, deliverable handling, report).

Run: make test
"""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gate as G  # noqa: E402


def vg_ok():
    return {"go": True, "reload_ok": True, "plates": 1,
            "checks": [{"name": "layer_height", "ok": True, "measured": 0.08, "expected": 0.08},
                       {"name": "filament_changes", "ok": True, "measured": {"count": 3}, "expected": 3}],
            "order": [{"label": 1, "object_id": 4, "filament": 4, "colour": "#000000", "height": 3.3}],
            "time_s": 7200.0, "grams": {"1": 5.0, "2": 7.0}, "filaments": [{"id": 1, "colour": "#FFFFFF"},
                                                                       {"id": 2, "colour": "#61C680"}],
            "warnings": [{"text": "tree support default to organic support", "critical": False}]}


def plan_ok():
    return {
        "scale": 0.42946, "target_height_mm": 50.0,
        "parts": {"1:0": {"delta": 0.041, "source": "solved"},
                  "2:0": {"delta": 0.02, "source": "solved"},
                  "3:0": {"delta": 0.04, "source": "solved"},
                  "5:0": {"delta": 0.0, "source": "pinned"},
                  "7:0": {"delta": 0.0, "source": "pinned", "thicken": {"to": 0.45, "max": 0.13}}},
        "joints": [{"a": "1:0", "b": "2:0", "residual": -0.0004, "flagged": False},
                   {"a": "3:0", "b": "2:0", "residual": -0.0002, "flagged": False}],
        "zones": [{"part": "2:0", "kind": "reprofile", "params": {"max_disp_final": 0.35}},
                  {"part": "1:0", "kind": "protect", "params": {}}],
    }


def mesh_row(limit, disp, **kw):
    m = {"written": True, "inverted": 0, "file_flipped": 0, "max_disp": disp, "limit": limit,
         "limit_reprofile": 0.35, "topology_same": True, "file_faces_same": True, "file_max_disp": disp}
    m.update(kw)
    return m


def vf_ok():
    return {
        "name": "t",
        "scale": {"written": 0.42946, "plan": 0.42946},
        "joints": [
            {"a": "1:0", "b": "2:0", "type": "clearance", "status": "verified", "target": 0.164, "p25": 0.161},
            {"a": "3:0", "b": "2:0", "type": "press", "status": "verified", "target": 0.04, "p25": 0.033},
            {"a": "5:0", "b": "2:0", "type": "eye_socket", "status": "verified", "target": 0.2, "p25": 0.199},
            {"a": "1:0", "b": "2:0", "type": "snap_ball", "status": "verified", "target": None, "p25": 0.001},
            {"a": "6:0", "b": "2:0", "type": "clearance", "status": "approx", "target": None, "p25": -0.3},
            {"a": "7:0", "b": "1:0", "type": "clearance", "status": "unverified", "target": None, "p25": None},
        ],
        "eyes": [{"joint": "5:0–2:0", "status": "verified", "lip": 0.067, "lip_target": 0.0658,
                  "interior": 0.198, "interior_target": 0.2, "overhang": 0.298, "overhang_target": 0.3}],
        "snaps": [{"joint": "1:0–2:0", "status": "verified", "undercut": 0.311}],
        "height": {"measured": 50.01, "target": 50.0},
        "mesh": {"1:0": mesh_row(0.082, 0.07),
                 "2:0": mesh_row(0.04, 0.198, file_max_disp_outside_reprofile=0.0398, file_max_disp_reprofile=0.198),
                 "3:0": mesh_row(0.08, 0.055),
                 "5:0": {"written": False, "file_max_disp": 0.0},
                 "7:0": mesh_row(0.13, 0.13, folded_vertices=0, self_overlap_samples=0)},
        "reseat": [{"part": "1:0", "min_z": 0.0}],
        "thin": {"7:0": {"pinned_thin": True, "coverage": 0.97, "n_thin": 500},
                 "1:0": {"pinned_thin": False, "coverage": 0.5, "n_thin": 20},
                 "5:0": {"pinned_thin": False, "coverage": None, "n_thin": 0}},
    }


def failing(vg, vf, plan, fresh=None):
    go, rows = G.decide(vg, vf, plan, fresh)
    return go, [r["name"] for r in rows if r["decides"] and not r["ok"]]


def test_baseline_is_go():
    go, bad = failing(vg_ok(), vf_ok(), plan_ok())
    assert go, bad


@pytest.mark.parametrize("p25", [0.143, 0.215])  # target 0.164: bounds 0.144 .. 0.214
def test_nogo_on_verified_joint_out_of_bounds(p25):
    vf = vf_ok()
    vf["joints"][0]["p25"] = p25
    go, bad = failing(vg_ok(), vf, plan_ok())
    assert not go and bad == ["1:0–2:0 (clearance) p25"]


def test_approx_and_unverified_listed_not_deciding():
    vf = vf_ok()
    vf["joints"][4]["target"] = 0.1
    vf["joints"][4]["p25"] = -0.5
    go, rows = G.decide(vg_ok(), vf, plan_ok())
    assert go
    names = [r["name"] for r in rows if not r["decides"]]
    assert any(n.startswith("6:0–2:0") for n in names) and any(n.startswith("7:0–1:0") for n in names)
    md = G.render_report(rows, vg_ok(), vf, plan_ok(), "nota")
    sec = md.split("## Juntas APROXIMADAS y SIN VERIFICAR")[1]
    assert "6:0–2:0" in sec and "APROXIMADA" in sec and "7:0–1:0" in sec and "SIN VERIFICAR" in sec
    assert "se engrosan por un solo lado" in sec


def test_nogo_on_thin_coverage_below_090():
    vf = vf_ok()
    vf["thin"]["7:0"]["coverage"] = 0.89
    assert not G.decide(vg_ok(), vf, plan_ok())[0]
    vf2 = vf_ok()
    vf2["thin"]["7:0"]["coverage"] = None
    assert not G.decide(vg_ok(), vf2, plan_ok())[0]
    vf3 = vf_ok()
    vf3["thin"]["1:0"]["coverage"] = 0.1  # not pinned thin: reported only
    assert G.decide(vg_ok(), vf3, plan_ok())[0]


def test_nogo_when_verify_gcode_not_go():
    for mut in (lambda v: v.update(go=False), lambda v: v["checks"][0].update(ok=False),
                lambda v: v.update(reload_ok=False),
                lambda v: v["warnings"].append({"text": "object too close to others", "critical": True}),
                lambda v: v.clear()):
        vg = vg_ok()
        mut(vg)
        assert not G.decide(vg, vf_ok(), plan_ok())[0]


@pytest.mark.parametrize("mutate", [
    lambda v: v["eyes"][0].update(lip=0.09),
    lambda v: v["eyes"][0].update(interior=0.17),
    lambda v: v["eyes"][0].update(overhang=0.36),
    lambda v: v["snaps"][0].update(undercut=0.28),
    lambda v: v["height"].update(measured=50.31),
    lambda v: v["mesh"]["1:0"].update(inverted=1),
    lambda v: v["mesh"]["1:0"].update(file_flipped=1),
    lambda v: v["mesh"]["1:0"].update(topology_same=False),
    lambda v: v["mesh"]["1:0"].update(file_max_disp=0.0),   # the 3MF does not carry the override
    lambda v: v["reseat"][0].update(min_z=0.03),
    lambda v: v["scale"].update(written=0.4292),
])
def test_nogo_on_each_fit_item(mutate):
    vf = vf_ok()
    mutate(vf)
    assert not G.decide(vg_ok(), vf, plan_ok())[0]


# --- item 2: folded / self-overlap
@pytest.mark.parametrize("mutate", [
    lambda v: v["mesh"]["7:0"].update(folded_vertices=88),
    lambda v: v["mesh"]["7:0"].update(self_overlap_samples=3),
    lambda v: v["mesh"]["7:0"].pop("self_overlap_samples"),   # thickened part must report it
    lambda v: v["mesh"]["7:0"].pop("folded_vertices"),
    lambda v: v["mesh"]["1:0"].update(folded_vertices=1),     # any part that reports it
])
def test_nogo_on_folds_and_self_overlap(mutate):
    vf = vf_ok()
    mutate(vf)
    go, bad = failing(vg_ok(), vf, plan_ok())
    assert not go and any("folded_vertices" in n or "self_overlap_samples" in n for n in bad)


# --- item 3: no vacuous passes
@pytest.mark.parametrize("mutate", [
    lambda v, p: v["joints"][1].update(target=None),           # verified press without target
    lambda v, p: v["joints"][1].update(p25=None),              # ... without measurement
    lambda v, p: v["joints"][3].update(p25=None),              # verified snap without measurement
    lambda v, p: v.update(eyes=[]),                            # verified eye joint without eye rows
    lambda v, p: v.update(snaps=[]),                           # verified snap joint without undercut
    lambda v, p: v["eyes"][0].update(lip_target=None),
    lambda v, p: v.update(joints=[]),
    lambda v, p: v.update(mesh={}),
    lambda v, p: v.update(reseat=[]),
    lambda v, p: v.pop("thin"),
    lambda v, p: v.pop("height"),
    lambda v, p: v["mesh"].pop("3:0"),                         # a plan part without a mesh row
    lambda v, p: v["mesh"]["3:0"].update(file_max_disp=None),
    lambda v, p: p.update(parts={}),
])
def test_nogo_on_vacuous_inputs(mutate):
    vf, plan = vf_ok(), plan_ok()
    mutate(vf, plan)
    assert not G.decide(vg_ok(), vf, plan)[0]


def test_file_max_disp_none_is_a_row_not_a_crash():
    vf = vf_ok()
    vf["mesh"]["5:0"]["file_max_disp"] = None
    go, bad = failing(vg_ok(), vf, plan_ok())
    assert not go and bad == ["5:0 desplazamiento medido en el 3MF"]


# --- item 4: flagged residuals
def test_nogo_on_flagged_residual_and_report_shows_residuals():
    plan = plan_ok()
    plan["joints"][1].update(flagged=True, residual=-0.031)
    go, rows = G.decide(vg_ok(), vf_ok(), plan)
    assert not go
    assert [r["name"] for r in rows if r["decides"] and not r["ok"]] == ["3:0–2:0 (press) residuo del plan"]
    md = G.render_report(rows, vg_ok(), vf_ok(), plan, "nota")
    assert "-0.0310 (marcado)" in md and "-0.0004" in md
    plan2 = plan_ok()
    plan2["joints"].pop(0)  # verified joint missing from the plan
    assert not G.decide(vg_ok(), vf_ok(), plan2)[0]


# --- item 5: staleness chain
def test_freshness_chain():
    mt = {"fit_plan.json": 1, "fit_apply.json": 2, "retargeted.3mf": 3, "slice/sliced.3mf": 4,
          "verify_gcode.json": 5, "verify_fit.json": 6}
    assert all(r["ok"] for r in G.freshness_rows(mt))
    for name, t in (("fit_apply.json", 0.5), ("retargeted.3mf", 1.5), ("slice/sliced.3mf", 2.5),
                    ("verify_fit.json", 3.9), ("verify_gcode.json", 3.0)):
        m = dict(mt, **{name: t})
        rows = G.freshness_rows(m)
        bad = [r for r in rows if not r["ok"]]
        assert bad and any(name in r["name"] for r in bad), name
        assert not G.decide(vg_ok(), vf_ok(), plan_ok(), rows)[0]
    m = dict(mt)
    m["fit_apply.json"] = None
    assert not all(r["ok"] for r in G.freshness_rows(m))


# --- item 6: limits from the plan, measurement from the file
def test_limits_recomputed_from_plan():
    vf, plan = vf_ok(), plan_ok()
    vf["mesh"]["3:0"].update(file_max_disp=0.085, max_disp=0.085, limit=0.09)  # fit_apply claims 0.09
    go, bad = failing(vg_ok(), vf, plan)                                      # plan: 2 x 0.04 = 0.08
    assert not go and set(bad) == {"3:0 desplazamiento máx. (3MF)", "3:0 límite de fit_apply = límite del plan"}
    vf = vf_ok()
    vf["mesh"]["7:0"].update(file_max_disp=0.14, max_disp=0.14)  # thickened: limit = thicken.max 0.13
    assert not G.decide(vg_ok(), vf, plan_ok())[0]
    vf = vf_ok()
    vf["mesh"]["2:0"].update(file_max_disp_reprofile=0.36, file_max_disp=0.36, max_disp=0.36)
    assert not G.decide(vg_ok(), vf, plan_ok())[0]
    vf = vf_ok()
    vf["mesh"]["2:0"].update(file_max_disp_outside_reprofile=0.05)  # outside the eye zone: 2 x 0.02
    assert not G.decide(vg_ok(), vf, plan_ok())[0]
    assert G.part_limits(plan_ok(), "5:0") == (0.01, None)
    assert G.part_limits(plan_ok(), "2:0") == (0.04, 0.35)


# --- item 1: deliverable handling
def _setup(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    b = tmp_path / "build" / "t"
    (b / "slice").mkdir(parents=True)
    job = tmp_path / "job.toml"
    job.write_text('name = "t"\nsource = "x.3mf"\nscale = 1.0\n[output]\n'
                   'deliverable = "out/t/T.3mf"\nreport = "out/t/report.md"\n')
    t0 = 1_000_000
    for i, (n, data) in enumerate((("fit_plan.json", json.dumps(plan_ok())), ("fit_apply.json", "{}"),
                                   ("retargeted.3mf", "PK"), ("slice/sliced.3mf", "PK fake"),
                                   ("verify_gcode.json", json.dumps(vg_ok())),
                                   ("verify_fit.json", json.dumps(vf_ok())))):
        (b / n).write_text(data)
        os.utime(b / n, (t0 + i, t0 + i))
    return job, b


def test_main_go_then_nogo_removes_own_deliverable(tmp_path, monkeypatch):
    job, b = _setup(tmp_path, monkeypatch)
    assert G.main([str(job)]) == 0
    dp = tmp_path / "out/t/T.3mf"
    assert dp.read_text() == "PK fake" and not (tmp_path / "out/t/T.3mf.tmp").exists()
    rep = (tmp_path / "out/t/report.md").read_text()
    assert "**GO**" in rep and "Juntas APROXIMADAS y SIN VERIFICAR" in rep
    bad = vf_ok()
    bad["thin"]["7:0"]["coverage"] = 0.5
    (b / "verify_fit.json").write_text(json.dumps(bad))
    assert G.main([str(job)]) == 1
    assert not dp.exists()
    rep = (tmp_path / "out/t/report.md").read_text()
    assert "NO-GO" in rep and "Se ha borrado" in rep


def test_main_nogo_writes_review_copy_and_go_removes_it(tmp_path, monkeypatch):
    job, b = _setup(tmp_path, monkeypatch)
    good = (b / "verify_fit.json").read_text()
    bad = vf_ok()
    bad["joints"][0]["p25"] = 0.5
    (b / "verify_fit.json").write_text(json.dumps(bad))
    assert G.main([str(job)]) == 1
    rp = tmp_path / "out/t/no-go/T.3mf"
    assert rp.read_text() == "PK fake" and not (tmp_path / "out/t/T.3mf").exists()
    rep = (tmp_path / "out/t/report.md").read_text()
    assert "NO-GO" in rep and "out/t/no-go/T.3mf" in rep and "no es un entregable" in rep
    (b / "verify_fit.json").write_text(good)
    assert G.main([str(job)]) == 0
    assert not rp.exists() and (tmp_path / "out/t/T.3mf").read_text() == "PK fake"


def test_main_nogo_leaves_foreign_review_copy(tmp_path, monkeypatch):
    job, b = _setup(tmp_path, monkeypatch)
    rp = tmp_path / "out/t/no-go/T.3mf"
    rp.parent.mkdir(parents=True)
    rp.write_text("someone else's file")
    bad = vf_ok()
    bad["joints"][0]["p25"] = 0.5
    (b / "verify_fit.json").write_text(json.dumps(bad))
    assert G.main([str(job)]) == 1
    assert rp.read_text() == "someone else's file"
    assert "no lo copió esta puerta" in (tmp_path / "out/t/report.md").read_text()


def test_main_nogo_leaves_foreign_file(tmp_path, monkeypatch):
    job, b = _setup(tmp_path, monkeypatch)
    dp = tmp_path / "out/t/T.3mf"
    dp.parent.mkdir(parents=True)
    dp.write_text("someone else's file")
    bad = vf_ok()
    bad["joints"][0]["p25"] = 0.5
    (b / "verify_fit.json").write_text(json.dumps(bad))
    assert G.main([str(job)]) == 1
    assert dp.read_text() == "someone else's file"
    assert "no lo copió esta puerta" in (tmp_path / "out/t/report.md").read_text()


def test_main_stale_report_is_nogo_and_named(tmp_path, monkeypatch, capsys):
    job, b = _setup(tmp_path, monkeypatch)
    t = (b / "slice/sliced.3mf").stat().st_mtime
    os.utime(b / "verify_fit.json", (t - 100, t - 100))
    assert G.main([str(job)]) == 1
    assert not (tmp_path / "out/t/T.3mf").exists()
    assert "verify_fit.json" in capsys.readouterr().out


# --- declared exceptions, print tests and the report's first screen
import datetime  # noqa: E402


def exc(**kw):
    e = {"group": "zona fina", "check": "7:0 cobertura de extrusión", "measured": 0.836,
         "accepted_by": "propietario", "date": datetime.date(2026, 12, 6), "reason": "puntas del clip"}
    e.update(kw)
    return e


def vf_thin(cov=0.8363):
    vf = vf_ok()
    vf["thin"]["7:0"]["coverage"] = cov
    return vf


def test_exception_on_matching_red_row_gives_accepted_nogo():
    go, rows = G.decide(vg_ok(), vf_thin(), plan_ok())
    unused = G.apply_exceptions(rows, [exc()])
    assert not go and unused == []
    assert G.verdict(rows) == "NO-GO aceptado"
    assert [r["name"] for r in rows if r.get("exception")] == ["7:0 cobertura de extrusión"]


def test_exception_does_not_cover_a_different_measurement():
    _, rows = G.decide(vg_ok(), vf_thin(0.80), plan_ok())
    unused = G.apply_exceptions(rows, [exc()])
    assert G.verdict(rows) == "NO-GO"
    assert len(unused) == 1 and "0.836" in unused[0]["why"] and "0.800" in unused[0]["why"]


def test_exception_does_not_cover_other_red_rows():
    vf = vf_thin()
    vf["joints"][0]["p25"] = 0.5
    _, rows = G.decide(vg_ok(), vf, plan_ok())
    G.apply_exceptions(rows, [exc()])
    assert G.verdict(rows) == "NO-GO"


def test_exception_for_a_passing_or_absent_row_is_reported_unused():
    _, rows = G.decide(vg_ok(), vf_ok(), plan_ok())
    unused = G.apply_exceptions(rows, [exc(), exc(check="no existe")])
    assert G.verdict(rows) == "GO"
    assert ["pasa" in unused[0]["why"], "no existe" in unused[1]["why"]] == [True, True]


@pytest.mark.parametrize("bad", [
    {"exceptions": [{"group": "zona fina", "check": "x"}]},                       # missing fields
    {"exceptions": [exc(group="frescura")]},                                     # stale inputs cannot be accepted
    {"exceptions": [exc(group="grupo")]},
    {"print_tests": [{"date": "2026-12-08", "result": "bien"}]},                  # result not valid / invalid
    {"print_tests": [{"result": "valid"}]},
])
def test_parse_acceptance_rejects_malformed(bad):
    with pytest.raises(ValueError):
        G.parse_acceptance(bad)


def _job_with(job, extra):
    job.write_text(job.read_text() + extra)


EXC_TOML = ('\n[[exceptions]]\ngroup = "zona fina"\ncheck = "7:0 cobertura de extrusión"\nmeasured = 0.836\n'
            'accepted_by = "propietario"\ndate = 2026-12-06\nreason = "puntas del clip"\n')


def test_main_accepted_exception_publishes_and_header_says_so(tmp_path, monkeypatch, capsys):
    job, b = _setup(tmp_path, monkeypatch)
    (b / "verify_fit.json").write_text(json.dumps(vf_thin()))
    _job_with(job, EXC_TOML)
    assert G.main([str(job)]) == 0
    dp = tmp_path / "out/t/T.3mf"
    assert dp.read_text() == "PK fake"
    head = "\n".join((tmp_path / "out/t/report.md").read_text().splitlines()[:12])
    assert "NO-GO aceptado" in head and "propietario" in head and "2026-12-06" in head
    assert G._sha256(dp) in head
    assert capsys.readouterr().out.strip().endswith("NO-GO ACEPTADO")


def test_main_exception_with_other_red_row_stays_nogo(tmp_path, monkeypatch):
    job, b = _setup(tmp_path, monkeypatch)
    vf = vf_thin()
    vf["joints"][0]["p25"] = 0.5
    (b / "verify_fit.json").write_text(json.dumps(vf))
    _job_with(job, EXC_TOML)
    assert G.main([str(job)]) == 1
    assert not (tmp_path / "out/t/T.3mf").exists()


def test_main_malformed_exception_exits_2_and_publishes_nothing(tmp_path, monkeypatch, capsys):
    job, b = _setup(tmp_path, monkeypatch)
    _job_with(job, '\n[[exceptions]]\ngroup = "zona fina"\n')
    assert G.main([str(job)]) == 2
    assert not (tmp_path / "out/t/T.3mf").exists() and not (tmp_path / "out/t/report.md").exists()
    assert "exceptions" in capsys.readouterr().err


def test_print_test_in_header_states_whether_it_is_the_current_file(tmp_path, monkeypatch):
    job, b = _setup(tmp_path, monkeypatch)
    import hashlib
    sha = hashlib.sha256(b"PK fake").hexdigest()
    _job_with(job, f'\n[[print_tests]]\ndate = 2026-12-08\nresult = "valid"\nsha256 = "{sha}"\nnote = "monta bien"\n'
                   '\n[[print_tests]]\ndate = 2026-12-07\nresult = "invalid"\nsha256 = "00"\n'
                   '\n[[print_tests]]\ndate = 2026-12-05\nresult = "valid"\n')
    assert G.main([str(job)]) == 0
    rep = (tmp_path / "out/t/report.md").read_text()
    head = "\n".join(rep.splitlines()[:12])
    assert "Impresión real" in head and "2026-12-08" in head and "válida" in head
    assert "es el entregable actual" in rep and "no es el entregable actual" in rep and "sin huella" in rep
    assert "monta bien" in rep


def test_report_first_screen_then_annex():
    go, rows = G.decide(vg_ok(), vf_thin(), plan_ok())
    G.apply_exceptions(rows, [exc()])
    md = G.render_report(rows, vg_ok(), vf_thin(), plan_ok(), "nota")
    main_part, annex = md.split("## Anexo")
    assert "## Filas en rojo" in main_part and "puntas del clip" in main_part
    assert "## Juntas APROXIMADAS y SIN VERIFICAR" in main_part
    assert "## Todas las comprobaciones" in annex and "## Todas las comprobaciones" not in main_part
    assert len(main_part.splitlines()) < 60


def test_report_without_print_test_says_none():
    go, rows = G.decide(vg_ok(), vf_ok(), plan_ok())
    head = "\n".join(G.render_report(rows, vg_ok(), vf_ok(), plan_ok(), "nota").splitlines()[:12])
    assert "Impresión real" in head and "ninguna registrada" in head


def test_repeated_slicer_warnings_are_grouped():
    vg = vg_ok()
    vg["warnings"] = [{"text": "tree support default", "critical": False}] * 7 + [{"text": "otro", "critical": False}]
    go, rows = G.decide(vg, vf_ok(), plan_ok())
    md = G.render_report(rows, vg, vf_ok(), plan_ok(), "nota")
    assert md.count("tree support default") == 1 and "(×7)" in md and "otro" in md


# --- groove re-profile
def plan_vf_groove(**g):
    plan, vf = plan_ok(), vf_ok()
    plan["zones"].append({"part": "2:0", "kind": "reprofile",
                          "params": {"mode": "groove", "joint": "2:0 groove", "depth_target_final": 0.5,
                                     "fill_bound_final": 0.66, "max_disp_final": 0.35}})
    row = {"part": "2:0", "joint": "2:0 groove", "name": "strap", "depth_target": 0.5, "depth": 0.505, "depth_min": 0.49, "depth_max": 0.51,
           "depth_before": 1.16, "thickness_min_before": 0.55, "thickness_min": 1.2, "columns": 290,
           "outside_disp_max": 0.0, "back_disp_max": 0.0, "fill_disp_max": 0.64}
    row.update(g)
    vf["grooves"] = [row]
    return plan, vf


def test_groove_rows_pass_and_thickness_is_reported_only():
    plan, vf = plan_vf_groove()
    go, rows = G.decide(vg_ok(), vf, plan)
    assert go
    gr = [r for r in rows if r["group"] == "surco"]
    assert [(r["name"], r["decides"]) for r in gr] == [
        ("2:0 profundidad del surco", True),
        ("2:0 espesor mínimo en el surco", False),
        ("2:0 desplazamiento fuera del surco respecto a la retracción sola", True),
        ("2:0 relleno del surco respecto a la retracción sola", True)]
    md = G.render_report(rows, vg_ok(), vf, plan, "nota")
    assert "## Surcos re-perfilados" in md and "1.160" in md and "0.550" in md


@pytest.mark.parametrize("g, bad", [
    (dict(depth=0.525), "2:0 profundidad del surco"),        # target 0.5 +/- 0.02
    (dict(depth=None), "2:0 profundidad del surco"),
    (dict(outside_disp_max=0.0011), "2:0 desplazamiento fuera del surco respecto a la retracción sola"),
    (dict(fill_disp_max=0.6611), "2:0 relleno del surco respecto a la retracción sola"),  # bound 0.66 (+ 0.001 file)
    (dict(fill_disp_max=None), "2:0 relleno del surco respecto a la retracción sola"),
])
def test_nogo_on_groove_rows(g, bad):
    plan, vf = plan_vf_groove(**g)
    go, names = failing(vg_ok(), vf, plan)
    assert not go and names == [bad]


def test_nogo_when_a_planned_groove_is_not_measured():
    plan, vf = plan_vf_groove()
    vf.pop("grooves")
    go, names = failing(vg_ok(), vf, plan)
    assert not go and names == ["2:0 groove medido"]


# --- local outward thickening
def plan_vf_thicken(**g):
    plan, vf = plan_ok(), vf_ok()
    plan["zones"].append({"part": "2:0", "kind": "reprofile",
                          "params": {"mode": "thicken", "joint": "2:0 thicken", "amount_final": 0.66,
                                     "blend_final": 4.5, "min_clearance": {"3:0": 0.07, "1:0": 0.12},
                                     "max_overhang_step": 0.11, "fill_bound_final": 0.66, "max_disp_final": 0.35}})
    row = {"part": "2:0", "joint": "2:0 thicken", "name": "strap", "amount": 0.66, "added": 0.652, "added_min": 0.64,
           "added_max": 0.66, "columns": 300, "clearance_before": {"3:0": 0.071, "1:0": 0.122},
           "clearance": {"3:0": 0.075, "1:0": 0.125}, "min_clearance": {"3:0": 0.07, "1:0": 0.12},
           "overhang_step_before": 0.02, "overhang_step": 0.02, "max_overhang_step": 0.11,
           "outside_disp_max": 0.0, "back_disp_max": 0.0, "fill_disp_max": 0.655}
    row.update(g)
    vf["thickened"] = [row]
    return plan, vf


def test_thicken_rows_pass():
    plan, vf = plan_vf_thicken()
    go, rows = G.decide(vg_ok(), vf, plan)
    assert go
    tr = [r for r in rows if r["group"] == "engrosado"]
    assert [(r["name"], r["decides"]) for r in tr] == [
        ("2:0 espesor añadido en la zona", True),
        ("2:0 desplazamiento fuera de la zona respecto a la retracción sola", True),
        ("2:0 engrosado respecto a la retracción sola", True),
        ("2:0 holgura mínima a 3:0 en la zona", True),
        ("2:0 holgura mínima a 1:0 en la zona", True),
        ("2:0 escalón de voladizo por capa en la zona", True)]
    md = G.render_report(rows, vg_ok(), vf, plan, "nota")
    assert "## Zonas engrosadas" in md and "0.652" in md and "0.071" in md


@pytest.mark.parametrize("g, bad", [
    (dict(added=0.635), "2:0 espesor añadido en la zona"),                    # 0.66 +/- 0.02
    (dict(added=0.685), "2:0 espesor añadido en la zona"),
    (dict(added=None), "2:0 espesor añadido en la zona"),
    (dict(outside_disp_max=0.0011), "2:0 desplazamiento fuera de la zona respecto a la retracción sola"),
    (dict(fill_disp_max=0.6611), "2:0 engrosado respecto a la retracción sola"),  # bound 0.66 (+ 0.001 file)
    (dict(clearance={"3:0": 0.0699, "1:0": 0.125}), "2:0 holgura mínima a 3:0 en la zona"),
    (dict(clearance={"3:0": 0.075}), "2:0 holgura mínima a 1:0 en la zona"),
    (dict(overhang_step=0.1101), "2:0 escalón de voladizo por capa en la zona"),
    (dict(overhang_step=None), "2:0 escalón de voladizo por capa en la zona"),
])
def test_nogo_on_thicken_rows(g, bad):
    plan, vf = plan_vf_thicken(**g)
    go, names = failing(vg_ok(), vf, plan)
    assert not go and names == [bad]


def test_nogo_when_a_planned_thickening_is_not_measured():
    plan, vf = plan_vf_thicken()
    vf.pop("thickened")
    go, names = failing(vg_ok(), vf, plan)
    assert not go and names == ["2:0 thicken medido"]


# --- declared gap to a neighbour
def plan_vf_gap(**g):
    plan, vf = plan_ok(), vf_ok()
    plan["zones"].append({"part": "2:0", "kind": "reprofile",
                          "params": {"mode": "gap", "joint": "2:0 gap 3:0", "neighbour": "3:0", "target_final": 0.11,
                                     "blend_final": 0.1, "min_ligament": 0.66, "max_overhang_step": 0.11,
                                     "fill_bound_final": 0.12, "max_disp_final": 0.13}})
    row = {"part": "2:0", "joint": "2:0 gap 3:0", "neighbour": "3:0", "name": "plate", "target": 0.11,
           "gap_min_before": 0.0222, "gap_p5_before": 0.0418, "gap_median_before": 0.0505, "gap_min": 0.11,
           "gap_p5": 0.1133, "gap_median": 0.1195, "gap_max": 0.17, "near_faces": 300, "wall_faces": 190,
           "ligament_before": 0.93, "ligament": 0.86, "min_ligament": 0.66, "max_overhang_step": 0.11,
           "overhang_step_before": 0.0, "overhang_step": 0.0, "layer": 0.06,
           "outside_disp_max": 0.0, "back_disp_max": 0.0, "fill_disp_max": 0.106}
    row.update(g)
    vf["gaps"] = [row]
    return plan, vf


def test_gap_rows_pass():
    plan, vf = plan_vf_gap()
    go, rows = G.decide(vg_ok(), vf, plan)
    assert go
    tr = [r for r in rows if r["group"] == "holgura"]
    assert [(r["name"], r["decides"]) for r in tr] == [
        ("2:0 holgura mínima a 3:0 en la zona (exacta)", True),
        ("2:0 holgura a 3:0: p5 / mediana", False),
        ("2:0 ligamento mínimo detrás de la pared", True),
        ("2:0 desplazamiento fuera de la zona respecto a la retracción sola", True),
        ("2:0 desplazamiento de la pared respecto a la retracción sola", True),
        ("2:0 escalón de voladizo por capa en la pared", True)]
    md = G.render_report(rows, vg_ok(), vf, plan, "nota")
    assert "## Holguras declaradas" in md and "0.0222 → 0.1100" in md and "0.9300 → 0.8600 (0.660)" in md


@pytest.mark.parametrize("g, bad", [
    (dict(gap_min=0.10999), "2:0 holgura mínima a 3:0 en la zona (exacta)"),   # the minimum decides, at the target
    (dict(gap_min=None), "2:0 holgura mínima a 3:0 en la zona (exacta)"),
    (dict(ligament=0.6599), "2:0 ligamento mínimo detrás de la pared"),
    (dict(outside_disp_max=0.0011), "2:0 desplazamiento fuera de la zona respecto a la retracción sola"),
    (dict(fill_disp_max=0.1211), "2:0 desplazamiento de la pared respecto a la retracción sola"),  # 0.12 + 0.001
    (dict(overhang_step=0.1101), "2:0 escalón de voladizo por capa en la pared"),
    (dict(overhang_step=None), "2:0 escalón de voladizo por capa en la pared"),
])
def test_nogo_on_gap_rows(g, bad):
    plan, vf = plan_vf_gap(**g)
    go, names = failing(vg_ok(), vf, plan)
    assert not go and names == [bad]


def test_nogo_when_a_planned_gap_is_not_measured():
    plan, vf = plan_vf_gap()
    vf.pop("gaps")
    go, names = failing(vg_ok(), vf, plan)
    assert not go and names == ["2:0 gap 3:0 medido"]
