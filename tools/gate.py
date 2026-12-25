# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Final GO / NO-GO gate over the G-code and fit verification reports.

Usage::

    uv run tools/gate.py models/<name>/job.toml

Reads ``build/<name>/verify_gcode.json`` (tools/verify_gcode.py),
``build/<name>/verify_fit.json`` (tools/verify_fit.py) and
``build/<name>/fit_plan.json`` (tools/fit_plan.py), evaluates every item of the
spec's verification list (design doc, "Revisión adversaria del diseño" ->
"Verificación"), writes ``[output] report`` (Spanish, ``out/<name>/report.md`` by
default) and:

* on GO, copies ``build/<name>/slice/sliced.3mf`` to ``[output] deliverable``
  (written to a temporary name, renamed into place) and records its SHA-256 in
  ``build/<name>/gate_deliverable.json``;
* on NO-GO, deletes a deliverable at that path whose SHA-256 matches that record
  (an earlier output of this tool) and says so in the report; a file there that
  this tool did not write is left alone and named in the report;
* on NO-GO, also copies the sliced project to ``no-go/<deliverable name>`` next to
  the deliverable path (``review_copy``), so that the owner can open the rejected
  result in the slicer; that copy is not a deliverable. It is recorded in
  ``build/<name>/gate_review.json`` and removed on the next GO; a file there that
  this tool did not write is left alone and named in the report;
* on "NO-GO aceptado" (every red deciding row is covered by an exception
  declared in the job), copies the deliverable as on GO.

Owner decisions are data in the job file; no threshold changes::

    [[exceptions]]                 # one per accepted red row
    group = "zona fina"            # the row's "grupo" and "comprobación" in the report
    check = "12:3 cobertura de extrusión"
    measured = 0.836               # the accepted value; another measurement is not covered
    accepted_by = "propietario"
    date = 2026-12-06
    reason = "..."

    [[print_tests]]                # real prints of the deliverable
    date = 2026-12-08
    result = "valid"               # or "invalid"
    sha256 = "..."                 # optional: the file that was printed
    note = "..."                   # optional

Rows of the groups ``frescura`` and ``grupo`` (stale or missing inputs) cannot
be accepted. The report opens with the verdict, the deliverable, the latest
print test and the red rows; the measurement tables follow in an annex.

Exit 0 = GO or NO-GO aceptado, 1 = NO-GO (including missing or stale inputs,
named in the report), 2 = malformed job (nothing written).

Thresholds: the bands below (joint, lip, undercut, height, coverage, re-seat) are
this tool's; ``verify_fit.py`` imports them to print bounds and ``fit_plan.py``
imports ``JOINT_LO`` / ``JOINT_HI`` to weight its residual penalty. Displacement
limits come from the fit plan (``max(2 delta, 0.01)``, the part's
``thicken.max`` for thickened parts, each eye re-profile zone's
``max_disp_final``) and are cross-checked against ``fit_apply.json``'s ``limit``;
the target height and the residual flag come from the fit policy in the plan.
A re-profiled groove (``mode = "groove"`` zone) decides on its depth measured on
the output (its target +/- ``GROOVE_TOL``), on what the fill moved outside the
groove (at most ``DISP_FILE_TOL``) and on the fill itself against the groove's
own bound ``fill_bound_final`` (deepest column depth - target; owner decision
2026-12-13; + ``DISP_FILE_TOL`` for the 3MF); its thinnest wall is reported only.
A thickened region (``mode = "thicken"`` zone) decides on the thickness added,
measured on the output (its amount +/- ``THICKEN_TOL``), on what moved outside
it (at most ``DISP_FILE_TOL``), on the fill against its amount (+
``DISP_FILE_TOL``), on the signed minimum clearance of the region to each
neighbour declared in ``min_clearance`` (at least the declared value) and on
the largest outward step from layer to layer in print pose (at most the
declared ``max_overhang_step``).
A gap zone (``mode = "gap"`` zone) decides on the exact minimum distance of
the part's faces near the neighbour to the neighbour's wall, measured on the
output where the whole deficit applies (at least its target: the minimum, not
a percentile, so that one tight spot fails), on the ligament behind the wall
(at least ``min_ligament``), on what moved outside the window (at most
``DISP_FILE_TOL``), on the gap's displacement against ``max_disp`` (+
``DISP_FILE_TOL``) and on the wall's largest step from layer to layer in print
pose (at most ``max_overhang_step``); its 5th percentile and median are
reported only.
"""

from __future__ import annotations

import collections
import hashlib
import json
import os
import shutil
import sys
import tomllib
from pathlib import Path

# ---------------------------------------------------------------- thresholds
JOINT_LO = 0.02          # verified joint: target - 0.02 <= p25
JOINT_HI = 0.05          #                 p25 <= target + 0.05
LIP_TOL = 0.02           # eye lip within lip_target +/- 0.02
UNDERCUT_MIN = 0.29      # snap-ball undercut (final mm)
HEIGHT_TOL = 0.30        # assembled height target +/- 0.30
COVERAGE_MIN = 0.90      # thin-zone extrusion coverage on parts pinned as thin
RESEAT_TOL = 0.02        # bed-touching part min z within 0.02 of 0 in print pose
SCALE_RTOL = 1e-6        # build-item scale vs fit_plan scale (relative)
DISP_FILE_TOL = 1e-3     # file displacement vs fit_apply max_disp (mm)
LIMIT_TOL = 1e-6         # fit_apply limit vs plan-derived limit (mm)
GROOVE_TOL = 0.02        # re-profiled groove depth within its target +/- 0.02 (as the eye lip)
THICKEN_TOL = 0.02       # thickness added in a thickened region within its amount +/- 0.02 (as the groove depth)

# inputs in the order they must have been produced (mtime non-decreasing)
CHAIN = ("fit_plan.json", "fit_apply.json", "retargeted.3mf", "slice/sliced.3mf")
REPORTS = ("verify_gcode.json", "verify_fit.json")


def joint_bounds(target: float) -> tuple[float, float]:
    return target - JOINT_LO, target + JOINT_HI


def lip_bounds(target: float) -> tuple[float, float]:
    return target - LIP_TOL, target + LIP_TOL


def height_bounds(target: float) -> tuple[float, float]:
    return target - HEIGHT_TOL, target + HEIGHT_TOL


def _within(x, lo, hi) -> bool:
    if x is None or isinstance(x, bool):
        return False
    return (lo is None or x >= lo - 1e-12) and (hi is None or x <= hi + 1e-12)


def _row(group, name, measured, expected, ok, decides=True, note=""):
    return {"group": group, "name": name, "measured": measured, "expected": expected,
            "ok": bool(ok), "decides": bool(decides), "note": note}


def _fmt_b(lo, hi):
    return f"{lo:.3f} … {hi:.3f}"


def _jname(a, b):
    return f"{a}–{b}"


# ---------------------------------------------------------------- evaluation


def part_limits(plan: dict, key: str) -> tuple[float, float | None]:
    """(limit outside re-profile zones, limit inside them or None) from the plan."""
    pp = plan["parts"][key]
    if "thicken" in pp:
        lim = float(pp["thicken"]["max"])
    else:
        lim = max(2 * float(pp["delta"]), 0.01)
    rz = [float(z["params"]["max_disp_final"]) for z in plan.get("zones", [])
          if z["part"] == key and z["kind"] == "reprofile"]
    return lim, (max(rz) if rz else None)


def _mesh_rows(vf: dict, plan: dict) -> list[dict]:
    rows = []
    mesh = vf.get("mesh") or {}
    for k, pp in plan.get("parts", {}).items():
        m = mesh.get(k)
        if m is None:
            rows.append(_row("malla", f"{k} medida en el 3MF", None, "presente", False))
            continue
        fd = m.get("file_max_disp")
        if fd is None:
            rows.append(_row("malla", f"{k} desplazamiento medido en el 3MF", None, "valor", False))
            continue
        lim, lim_rz = part_limits(plan, k)
        thick = "thicken" in pp
        moves = thick or float(pp["delta"]) > 0 or lim_rz is not None
        if not moves:
            rows.append(_row("malla", f"{k} sin desplazar", fd, "≤ 0.001", fd <= DISP_FILE_TOL))
            continue
        out_d = m.get("file_max_disp_outside_reprofile", fd if lim_rz is None else None)
        rows.append(_row("malla", f"{k} desplazamiento máx. (3MF)", out_d, f"≤ {lim:.5f}",
                         _within(out_d, None, lim)))
        if lim_rz is not None:
            in_d = m.get("file_max_disp_reprofile")
            rows.append(_row("malla", f"{k} desplazamiento máx. en cuencas (3MF)", in_d, f"≤ {lim_rz}",
                             _within(in_d, None, lim_rz)))
        fl = m.get("limit")
        rows.append(_row("malla", f"{k} límite de fit_apply = límite del plan", fl, round(lim, 6),
                         fl is not None and abs(fl - lim) <= LIMIT_TOL))
        if lim_rz is not None:
            flr = m.get("limit_reprofile")
            rows.append(_row("malla", f"{k} límite en cuencas de fit_apply = plan", flr, lim_rz,
                             flr is not None and abs(flr - lim_rz) <= LIMIT_TOL))
        rows.append(_row("malla", f"{k} 3MF contiene el desplazamiento", fd, m.get("max_disp"),
                         m.get("max_disp") is not None and abs(fd - m["max_disp"]) <= DISP_FILE_TOL))
        rows.append(_row("malla", f"{k} triángulos invertidos", [m.get("inverted"), m.get("file_flipped")], [0, 0],
                         m.get("inverted") == 0 and m.get("file_flipped") == 0))
        rows.append(_row("malla", f"{k} misma topología", bool(m.get("topology_same") and m.get("file_faces_same")),
                         True, bool(m.get("topology_same") and m.get("file_faces_same"))))
        for f in ("folded_vertices", "self_overlap_samples"):
            if f in m or thick:
                rows.append(_row("malla", f"{k} {f}", m.get(f), 0, m.get(f) == 0))
    return rows


def evaluate_fit(vf: dict, plan: dict) -> list[dict]:
    """Decision rows from verify_fit.json and fit_plan.json dicts. Approx /
    unverified joints yield rows with ``decides = False``; a verified joint
    without a target or a measurement, and an empty or missing group, fail."""
    rows = []
    for g in ("joints", "mesh", "reseat", "thin", "height", "scale"):
        if not vf.get(g):
            rows.append(_row("grupo", f"verify_fit: {g}", None, "presente y no vacío", False))
    if not plan.get("parts"):
        rows.append(_row("grupo", "fit_plan: parts", None, "presente y no vacío", False))

    sc = vf.get("scale") or {}
    w, p = sc.get("written"), plan.get("scale")
    rows.append(_row("escala", "escala del 3MF = escala del plan", w, p,
                     w is not None and p is not None and abs(w - p) <= SCALE_RTOL * abs(p)))

    pj = {(j["a"], j["b"]): j for j in plan.get("joints", [])}
    eyes = {e["joint"]: e for e in vf.get("eyes", [])}
    snaps = {s["joint"]: s for s in vf.get("snaps", [])}
    for j in vf.get("joints", []):
        dec = j["status"] == "verified"
        nm = f"{_jname(j['a'], j['b'])} ({j['type']})"
        if j["type"] in ("clearance", "press", "eye_socket"):
            if j.get("target") is None:
                rows.append(_row("junta", f"{nm} objetivo", None, "definido", not dec, dec, j["status"]))
            else:
                lo, hi = joint_bounds(j["target"])
                rows.append(_row("junta", f"{nm} p25", j.get("p25"), _fmt_b(lo, hi),
                                 _within(j.get("p25"), lo, hi), dec, j["status"]))
        else:  # snap_ball: decided by the undercut row
            rows.append(_row("junta", f"{nm} p25 (informativo)", j.get("p25"), "sin objetivo",
                             j.get("p25") is not None or not dec, dec, j["status"]))
        if dec and j["type"] in ("clearance", "press"):
            q = pj.get((j["a"], j["b"]))
            rows.append(_row("junta", f"{nm} residuo del plan", None if q is None else q.get("residual"),
                             "flagged = false", q is not None and q.get("flagged") is False))
        if dec and j["type"] == "eye_socket" and _jname(j["a"], j["b"]) not in eyes:
            rows.append(_row("ojo", f"{nm} medidas del ojo", None, "presentes", False))
        if dec and j["type"] == "snap_ball" and _jname(j["a"], j["b"]) not in snaps:
            rows.append(_row("rótula", f"{nm} socavado", None, "medido", False))

    for e in vf.get("eyes", []):
        dec = e.get("status", "verified") == "verified"
        for label, key, tkey, bounds in (("labio (mediana por sectores)", "lip", "lip_target", lip_bounds),
                                         ("holgura interior", "interior", "interior_target", joint_bounds),
                                         ("holgura en voladizo", "overhang", "overhang_target", joint_bounds)):
            t = e.get(tkey)
            if t is None:
                rows.append(_row("ojo", f"{e['joint']} {label}", e.get(key), "objetivo definido", False, dec))
                continue
            lo, hi = bounds(t)
            rows.append(_row("ojo", f"{e['joint']} {label}", e.get(key), _fmt_b(lo, hi),
                             _within(e.get(key), lo, hi), dec))

    for s in vf.get("snaps", []):
        dec = s.get("status", "verified") == "verified"
        rows.append(_row("rótula", f"{s['joint']} socavado", s.get("undercut"), f"≥ {UNDERCUT_MIN}",
                         _within(s.get("undercut"), UNDERCUT_MIN, None), dec))

    gm = {g.get("joint"): g for g in vf.get("grooves", [])}
    for z in plan.get("zones", []):
        p = z.get("params", {})
        if p.get("mode") != "groove":
            continue
        g = gm.get(p["joint"])
        if g is None:
            rows.append(_row("surco", f"{p['joint']} medido", None, "presente", False))
            continue
        k, t = z["part"], p["depth_target_final"]
        rows.append(_row("surco", f"{k} profundidad del surco", g.get("depth"), _fmt_b(t - GROOVE_TOL, t + GROOVE_TOL),
                         _within(g.get("depth"), t - GROOVE_TOL, t + GROOVE_TOL)))
        rows.append(_row("surco", f"{k} espesor mínimo en el surco", g.get("thickness_min"),
                         f"informativo (antes {_n(g.get('thickness_min_before'))})", g.get("thickness_min") is not None,
                         decides=False))
        od = g.get("outside_disp_max")
        rows.append(_row("surco", f"{k} desplazamiento fuera del surco respecto a la retracción sola", od,
                         f"≤ {DISP_FILE_TOL}", _within(od, None, DISP_FILE_TOL)))
        fd, fb = g.get("fill_disp_max"), p.get("fill_bound_final")
        rows.append(_row("surco", f"{k} relleno del surco respecto a la retracción sola", fd,
                         f"≤ {_n(fb, 4)} (profundidad del surco − objetivo)",
                         fb is not None and _within(fd, None, fb + DISP_FILE_TOL)))

    tm = {g.get("joint"): g for g in vf.get("thickened", [])}
    for z in plan.get("zones", []):
        p = z.get("params", {})
        if p.get("mode") != "thicken":
            continue
        g = tm.get(p["joint"])
        if g is None:
            rows.append(_row("engrosado", f"{p['joint']} medido", None, "presente", False))
            continue
        k, amt = z["part"], p["amount_final"]
        rows.append(_row("engrosado", f"{k} espesor añadido en la zona", g.get("added"),
                         _fmt_b(amt - THICKEN_TOL, amt + THICKEN_TOL),
                         _within(g.get("added"), amt - THICKEN_TOL, amt + THICKEN_TOL)))
        od = g.get("outside_disp_max")
        rows.append(_row("engrosado", f"{k} desplazamiento fuera de la zona respecto a la retracción sola", od,
                         f"≤ {DISP_FILE_TOL}", _within(od, None, DISP_FILE_TOL)))
        fd, fb = g.get("fill_disp_max"), p.get("fill_bound_final")
        rows.append(_row("engrosado", f"{k} engrosado respecto a la retracción sola", fd, f"≤ {_n(fb, 4)} (cantidad)",
                         fb is not None and _within(fd, None, fb + DISP_FILE_TOL)))
        for nb, mn in p.get("min_clearance", {}).items():
            c = (g.get("clearance") or {}).get(nb)
            rows.append(_row("engrosado", f"{k} holgura mínima a {nb} en la zona", c,
                             f"≥ {mn} (antes {_n((g.get('clearance_before') or {}).get(nb), 4)})",
                             _within(c, mn, None)))
        ms = p.get("max_overhang_step")
        rows.append(_row("engrosado", f"{k} escalón de voladizo por capa en la zona", g.get("overhang_step"),
                         f"≤ {ms} (antes {_n(g.get('overhang_step_before'), 4)})",
                         ms is not None and _within(g.get("overhang_step"), None, ms)))

    pm = {g.get("joint"): g for g in vf.get("gaps", [])}
    for z in plan.get("zones", []):
        p = z.get("params", {})
        if p.get("mode") != "gap":
            continue
        g = pm.get(p["joint"])
        if g is None:
            rows.append(_row("holgura", f"{p['joint']} medido", None, "presente", False))
            continue
        k, nb, t = z["part"], p["neighbour"], p["target_final"]
        rows.append(_row("holgura", f"{k} holgura mínima a {nb} en la zona (exacta)", g.get("gap_min"),
                         f"≥ {t} (antes {_n(g.get('gap_min_before'), 4)})", _within(g.get("gap_min"), t, None)))
        rows.append(_row("holgura", f"{k} holgura a {nb}: p5 / mediana", g.get("gap_p5"),
                         f"informativo (mediana {_n(g.get('gap_median'), 4)})", g.get("gap_p5") is not None,
                         decides=False))
        ml = p.get("min_ligament")
        rows.append(_row("holgura", f"{k} ligamento mínimo detrás de la pared", g.get("ligament"),
                         f"≥ {ml} (antes {_n(g.get('ligament_before'), 4)})", _within(g.get("ligament"), ml, None)))
        od = g.get("outside_disp_max")
        rows.append(_row("holgura", f"{k} desplazamiento fuera de la zona respecto a la retracción sola", od,
                         f"≤ {DISP_FILE_TOL}", _within(od, None, DISP_FILE_TOL)))
        fd, fb = g.get("fill_disp_max"), p.get("fill_bound_final")
        rows.append(_row("holgura", f"{k} desplazamiento de la pared respecto a la retracción sola", fd,
                         f"≤ {_n(fb, 4)} (max_disp)", fb is not None and _within(fd, None, fb + DISP_FILE_TOL)))
        ms = p.get("max_overhang_step")
        rows.append(_row("holgura", f"{k} escalón de voladizo por capa en la pared", g.get("overhang_step"),
                         f"≤ {ms} (antes {_n(g.get('overhang_step_before'), 4)})",
                         ms is not None and _within(g.get("overhang_step"), None, ms)))

    h = vf.get("height") or {}
    target_h = plan.get("target_height_mm", h.get("target"))
    if target_h is None:
        rows.append(_row("altura", "altura montada", h.get("measured"), "objetivo definido", False))
    else:
        lo, hi = height_bounds(target_h)
        rows.append(_row("altura", "altura montada", h.get("measured"), _fmt_b(lo, hi),
                         _within(h.get("measured"), lo, hi)))

    rows += _mesh_rows(vf, plan)

    for r in vf.get("reseat", []):
        rows.append(_row("asiento", f"{r['part']} apoyada en la cama", r.get("min_z"), f"|z| ≤ {RESEAT_TOL}",
                         r.get("min_z") is not None and abs(r["min_z"]) <= RESEAT_TOL))

    for k, t in (vf.get("thin") or {}).items():
        dec = bool(t.get("pinned_thin"))
        cov = t.get("coverage")
        if cov is None and not dec:
            rows.append(_row("zona fina", f"{k} cobertura de extrusión", None, "sin zona fina", True, False))
            continue
        rows.append(_row("zona fina", f"{k} cobertura de extrusión", cov, f"≥ {COVERAGE_MIN}",
                         _within(cov, COVERAGE_MIN, None), dec))
    return rows


def evaluate_gcode(vg: dict) -> list[dict]:
    if not vg:
        return [_row("G-code", "verify_gcode.json", None, "presente", False)]
    rows = [_row("G-code", "verify_gcode go", vg.get("go"), True, vg.get("go") is True),
            _row("G-code", "recarga con la CLI (reload_ok)", vg.get("reload_ok"), True, vg.get("reload_ok") is True)]
    crit = [w["text"] for w in vg.get("warnings", []) if w.get("critical")]
    rows.append(_row("G-code", "avisos críticos", crit, [], not crit))
    if not vg.get("checks"):
        rows.append(_row("G-code", "comprobaciones de verify_gcode", None, "presentes", False))
    for c in vg.get("checks", []):
        rows.append(_row("G-code", c["name"], c.get("measured"), c.get("expected"), c.get("ok") is True, True))
    return rows


def freshness_rows(mtimes: dict) -> list[dict]:
    """``mtimes``: {name: mtime or None} for CHAIN + REPORTS. Each chain file must
    be no older than the previous one, both reports no older than the slice."""
    rows = []
    prev = None
    for n in CHAIN:
        t = mtimes.get(n)
        if t is None:
            rows.append(_row("frescura", f"{n} existe", None, "presente", False))
        elif prev is not None and mtimes.get(prev) is not None and t < mtimes[prev]:
            rows.append(_row("frescura", f"{n} posterior a {prev}", "más antiguo", "más reciente", False,
                             note=f"{n} es anterior a {prev}: hay que regenerarlo"))
        prev = n
    for n in REPORTS:
        t = mtimes.get(n)
        if t is None:
            rows.append(_row("frescura", f"{n} existe", None, "presente", False))
        elif mtimes.get(CHAIN[-1]) is not None and t < mtimes[CHAIN[-1]]:
            rows.append(_row("frescura", f"{n} posterior a {CHAIN[-1]}", "más antiguo", "más reciente", False,
                             note=f"{n} es anterior al laminado: hay que regenerarlo"))
    if not rows:
        rows.append(_row("frescura", "orden de generación de los ficheros", "correcto", "correcto", True))
    return rows


def decide(vg: dict, vf: dict, plan: dict, fresh: list[dict] | None = None) -> tuple[bool, list[dict]]:
    rows = (fresh or []) + evaluate_gcode(vg) + evaluate_fit(vf, plan)
    return all(r["ok"] for r in rows if r["decides"]), rows


# ---------------------------------------------------------------- owner decisions

ACCEPT_FIELDS = ("group", "check", "measured", "accepted_by", "date", "reason")
NOT_ACCEPTABLE = ("frescura", "grupo")   # stale or missing inputs: the other measurements cannot be trusted
PRINT_RESULTS = {"valid": "válida", "invalid": "no válida"}


def parse_acceptance(job: dict) -> tuple[list[dict], list[dict]]:
    """``[[exceptions]]`` and ``[[print_tests]]`` of a job; ValueError on a malformed entry."""
    excs, prints = list(job.get("exceptions", [])), list(job.get("print_tests", []))
    for i, e in enumerate(excs, 1):
        miss = [f for f in ACCEPT_FIELDS if f not in e]
        if miss:
            raise ValueError(f"[[exceptions]] #{i}: missing {', '.join(miss)}")
        if e["group"] in NOT_ACCEPTABLE:
            raise ValueError(f"[[exceptions]] #{i}: rows of group '{e['group']}' (missing or stale inputs) "
                             "cannot be accepted")
    for i, pt in enumerate(prints, 1):
        if "date" not in pt:
            raise ValueError(f"[[print_tests]] #{i}: missing date")
        if pt.get("result") not in PRINT_RESULTS:
            raise ValueError(f"[[print_tests]] #{i}: result must be one of {', '.join(PRINT_RESULTS)}")
    return excs, prints


def _same_measure(a, b) -> bool:
    def num(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool)
    if num(a) and num(b):
        return _n(float(a)) == _n(float(b))   # equal as the report prints them (3 decimals)
    return a == b


def apply_exceptions(rows: list[dict], exceptions: list[dict]) -> list[dict]:
    """Attach each exception to the red deciding row it names (same group, name
    and measured value) as ``row["exception"]``. ``ok`` is never changed.
    Returns the exceptions that attached to nothing, each with a ``why``."""
    unused = []
    for e in exceptions:
        hits = [r for r in rows if r["group"] == e["group"] and r["name"] == e["check"]]
        red = [r for r in hits if r["decides"] and not r["ok"]]
        match = [r for r in red if _same_measure(r["measured"], e["measured"])]
        for r in match:
            r["exception"] = e
        if match:
            continue
        if not hits:
            why = "no existe ninguna fila con ese grupo y comprobación"
        elif not red:
            why = "la fila pasa o no decide: la excepción ya no hace falta"
        else:
            why = f"medido distinto: aceptado {_n(e['measured'])}, actual {_n(red[0]['measured'])}"
        unused.append({**e, "why": why})
    return unused


def verdict(rows: list[dict]) -> str:
    red = [r for r in rows if r["decides"] and not r["ok"]]
    if not red:
        return "GO"
    return "NO-GO aceptado" if all(r.get("exception") for r in red) else "NO-GO"


def _print_status(pt: dict, deliverable_sha: str | None) -> str:
    if not pt.get("sha256"):
        return "sin huella: no consta qué fichero se imprimió"
    if deliverable_sha is None:
        return "no hay entregable con el que comparar la huella"
    return "es el entregable actual" if pt["sha256"] == deliverable_sha else "no es el entregable actual"


# ---------------------------------------------------------------- report


def _n(x, nd=3):
    if x is None:
        return "—"
    if isinstance(x, bool):
        return "sí" if x else "no"
    if isinstance(x, float):
        return f"{x:.{nd}f}"
    return str(x)


STATUS_ES = {"verified": "VERIFICADA", "approx": "APROXIMADA", "unverified": "SIN VERIFICAR"}


def versions_line(stages: dict[str, dict]) -> str:
    """Tools and slicer that made the 3MF, from the ``tool_version`` each stage
    recorded in its JSON (``stages``: {stage: JSON}) and slice's ``slicer_version``."""
    tools = {n: f"`{d['tool_version']}`" if d.get("tool_version") else "no registrada" for n, d in stages.items()}
    one = set(tools.values())
    t = one.pop() if len(one) == 1 else "según la etapa: " + ", ".join(f"{n} {v}" for n, v in tools.items())
    return f"bambu-retarget {t}; {stages['slice'].get('slicer_version') or 'laminador no registrado'}."


def render_report(rows: list[dict], vg: dict, vf: dict, plan: dict, deliverable_note: str,
                  unused=(), prints=(), deliverable_sha: str | None = None,
                  versions: str | None = None) -> str:
    """First screen: verdict, deliverable, latest print test, red rows, joints
    that do not decide, print summary. Measurement tables go to the annex."""
    S: dict[str, list[str]] = {}
    dec = [r for r in rows if r["decides"]]
    failed = [r for r in dec if not r["ok"]]
    if not failed:
        res = f"Las {len(dec)} comprobaciones decisorias pasan."
    else:
        acc = [r["exception"] for r in failed if r.get("exception")]
        who = sorted({f"{e['accepted_by']} el {e['date']}" for e in acc})
        res = (f"{len(failed)} de {len(dec)} comprobaciones decisorias en rojo; con excepción declarada: {len(acc)}"
               + (f" (aceptada por {', '.join(who)})" if who else "") + ".")
    prints = sorted(prints, key=lambda pt: str(pt["date"]), reverse=True)
    if prints:
        pt = prints[0]
        pline = f"{pt['date']}, {PRINT_RESULTS[pt['result']]}; {_print_status(pt, deliverable_sha)}."
    else:
        pline = "ninguna registrada."
    nd = collections.Counter(j["status"] for j in vf.get("joints", []) if j["status"] != "verified")
    L = S["head"] = [f"# Informe de verificación — {vf.get('name', '')}\n",
                     f"- Resultado: **{verdict(rows)}**. {res}",
                     f"- Entregable: {deliverable_note}",
                     *([f"- Versiones: {versions}"] if versions else []),
                     f"- Impresión real: {pline}",
                     f"- Juntas que no deciden: {nd.get('approx', 0)} APROXIMADAS y {nd.get('unverified', 0)} "
                     "SIN VERIFICAR.", ""]
    if failed:
        L.append("## Filas en rojo\n")
        L.append("| grupo | comprobación | medido | esperado | nota | excepción |\n|---|---|---|---|---|---|")
        for r in failed:
            e = r.get("exception")
            es = f"aceptada por {e['accepted_by']} el {e['date']}: {e['reason']}" if e else "no"
            L.append(f"| {r['group']} | {r['name']} | {_n(r['measured'])} | {r['expected']} | {r.get('note', '')} | "
                     f"{es} |")
        L.append("")
    if unused:
        L.append("## Excepciones declaradas que no se aplican\n")
        L.append("| grupo | comprobación | medido aceptado | motivo |\n|---|---|---|---|")
        for e in unused:
            L.append(f"| {e['group']} | {e['check']} | {_n(e['measured'])} | {e['why']} |")
        L.append("")
    if prints:
        L.append("## Impresiones reales\n")
        L.append("| fecha | resultado | fichero impreso | nota |\n|---|---|---|---|")
        for pt in prints:
            L.append(f"| {pt['date']} | {PRINT_RESULTS[pt['result']]} | {_print_status(pt, deliverable_sha)} | "
                     f"{pt.get('note', '')} |")
        L.append("")

    sc = vf.get("scale") or {}
    h = vf.get("height") or {}
    L = S["escala"] = ["## Escala y altura\n"]
    L.append(f"Factor de escala escrito en el 3MF: {_n(sc.get('written'), 6)} (plan de ajuste: {_n(plan.get('scale'), 6)}). "
             f"Altura montada medida sobre las mallas del 3MF de salida: {_n(h.get('measured'))} mm "
             f"(objetivo {_n(plan.get('target_height_mm'), 1)} ± {HEIGHT_TOL} mm; piezas con pose fiable).\n")

    pj = {(j["a"], j["b"]): j for j in plan.get("joints", [])}
    L = S["juntas"] = ["## Juntas\n"]
    L.append("Holgura p25 medida en mm finales sobre las mallas del 3MF de salida, en la pose montada. "
             f"Banda admitida: objetivo − {JOINT_LO} … objetivo + {JOINT_HI}. El residuo es el del plan de ajuste "
             "(δ_A + δ_B − lo necesario); un residuo marcado es NO-GO. Solo las juntas VERIFICADAS deciden.\n")
    L.append("| junta | piezas | tipo | estado | p25 medido | objetivo | banda | residuo del plan | ¿pasa? |\n"
             "|---|---|---|---|---|---|---|---|---|")
    for j in vf.get("joints", []):
        band = _fmt_b(*joint_bounds(j["target"])) if j.get("target") is not None else "—"
        ok = "—"
        if j.get("target") is not None:
            ok = "sí" if _within(j.get("p25"), *joint_bounds(j["target"])) else "no"
        q = pj.get((j["a"], j["b"]), {})
        res = q.get("residual")
        rs = "—" if res is None else f"{res:+.4f}" + (" (marcado)" if q.get("flagged") else "")
        L.append(f"| {_jname(j['a'], j['b'])} | {j.get('name_a', '')} / {j.get('name_b', '')} | {j['type']} | "
                 f"{STATUS_ES.get(j['status'], j['status'])} | {_n(j.get('p25'))} | {_n(j.get('target'))} | {band} | "
                 f"{rs} | {ok} |")
    L.append("")

    L = S["ojos"] = ["## Ojos y rótulas\n"]
    L.append("| junta | magnitud | medido | objetivo | banda |\n|---|---|---|---|---|")
    for e in vf.get("eyes", []):
        for label, key, tkey, bounds in (("labio (mediana por sectores)", "lip", "lip_target", lip_bounds),
                                         ("holgura interior", "interior", "interior_target", joint_bounds),
                                         ("holgura en voladizo", "overhang", "overhang_target", joint_bounds)):
            t = e.get(tkey)
            L.append(f"| {e['joint']} | {label} | {_n(e.get(key))} | {_n(t)} | "
                     f"{_fmt_b(*bounds(t)) if t is not None else '—'} |")
    for s in vf.get("snaps", []):
        L.append(f"| {s['joint']} | socavado de la rótula | {_n(s.get('undercut'))} | ≥ {UNDERCUT_MIN} | — |")
    L.append("")

    L = S["malla"] = ["## Cambio de malla por pieza\n"]
    L.append("δ = retracción de la pieza (mm). Las piezas demasiado finas para retraerse (los puños) no se "
             "retraen: se engrosan por un solo lado hasta `thin_thicken_to`, con un desplazamiento máximo de "
             "`thin_thicken_max`. El desplazamiento se mide comparando el 3MF de salida con el de origen; el límite "
             "se calcula a partir del plan.\n")
    L.append("| pieza | nombre | δ (mm) | engrosado | origen | desplazamiento máx. (mm) | límite (mm) |\n"
             "|---|---|---|---|---|---|---|")
    for k, m in (vf.get("mesh") or {}).items():
        pp = plan.get("parts", {}).get(k, {})
        th = pp.get("thicken")
        ths = f"hasta {th['to']} (máx. {th['max']})" if th else "no"
        lim = _n(part_limits(plan, k)[0], 4) if k in plan.get("parts", {}) else "—"
        L.append(f"| {k} | {m.get('name', '')} | {_n(m.get('delta'), 4)} | {ths} | {m.get('source', '')} | "
                 f"{_n(m.get('file_max_disp'), 4)} | {lim} |")
    L.append("")

    L = S["surcos"] = []
    if vf.get("grooves"):
        L += ["## Surcos re-perfilados\n",
              "Surco declarado en `fit.toml` (`[[fit.groove]]`): se añade material solo por la cara visible para que el "
              "surco tenga la profundidad objetivo; la cara de atrás y el resto de la pieza quedan donde los deja la "
              "retracción. Profundidad: mediana por columnas a lo largo del surco, desde la línea entre los dos bordes "
              "de la ventana. Espesor, medido en la dirección hacia fuera: el mínimo en la ventana y la mediana bajo el "
              "fondo del surco. Medido sobre la malla de origen escalada (antes) y la del 3MF de salida (después).\n",
              "Relleno: lo que el fondo sale hacia fuera respecto a la retracción sola; su límite es la profundidad de "
              "la columna más honda menos el objetivo (decisión del propietario 2026-12-13), así que nunca pasa del "
              "objetivo ni llega a la cara junto al surco.\n",
              "| pieza | profundidad antes | objetivo | después (mín.–máx.) | espesor mínimo antes → después | "
              "espesor bajo el fondo antes → después | relleno (límite) | desplazado fuera del surco |\n"
              "|---|---|---|---|---|---|---|---|"]
        for g in vf["grooves"]:
            L.append(f"| {g['part']} | {_n(g.get('depth_before'))} | {_n(g.get('depth_target'))} | {_n(g.get('depth'))} "
                     f"({_n(g.get('depth_min'))}–{_n(g.get('depth_max'))}) | {_n(g.get('thickness_min_before'))} → "
                     f"{_n(g.get('thickness_min'))} | {_n(g.get('thickness_floor_before'))} → "
                     f"{_n(g.get('thickness_floor'))} | {_n(g.get('fill_disp_max'), 4)} ({_n(g.get('fill_bound'), 4)}) | "
                     f"{_n(g.get('outside_disp_max'), 4)} |")
        L.append("")

    L = S["engrosados"] = []
    if vf.get("thickened"):
        L += ["## Zonas engrosadas\n",
              "Zona declarada en `fit.toml` (`[[fit.thicken]]`): la pieza se hace más gruesa solo por la cara visible, "
              "con una rampa al principio de la zona; la cara de atrás no se mueve. Espesor añadido: mediana (mínimo–"
              "máximo) por rayos sobre la cara delantera donde se aplica la cantidad entera, en la dirección hacia "
              "fuera, 3MF de salida menos la misma pieza con solo la retracción (y sus otras zonas). Holgura: "
              "distancia mínima con signo de la superficie de la zona a cada pieza vecina declarada, exacta entre "
              "triángulos (negativa = se cortan), antes (origen escalado) y después (salida). "
              "Escalón de voladizo: lo que una capa sobresale hacia fuera respecto a la de debajo, en la pose de "
              "impresión, a las alturas de capa del G-code.\n",
              "| pieza | espesor añadido (mín.–máx.) | cantidad | relleno (límite) | desplazado fuera de la zona | "
              "holguras antes → después (mínimo) | escalón por capa antes → después (máximo) |\n"
              "|---|---|---|---|---|---|---|"]
        for g in vf["thickened"]:
            cl = "; ".join(f"{nb} {_n((g.get('clearance_before') or {}).get(nb), 4)} → "
                           f"{_n((g.get('clearance') or {}).get(nb), 4)} ({_n(mn)})"
                           for nb, mn in (g.get("min_clearance") or {}).items())
            L.append(f"| {g['part']} | {_n(g.get('added'))} ({_n(g.get('added_min'))}–{_n(g.get('added_max'))}) | "
                     f"{_n(g.get('amount'))} | {_n(g.get('fill_disp_max'), 4)} ({_n(g.get('fill_bound'), 4)}) | "
                     f"{_n(g.get('outside_disp_max'), 4)} | {cl} | {_n(g.get('overhang_step_before'), 4)} → "
                     f"{_n(g.get('overhang_step'), 4)} ({_n(g.get('max_overhang_step'))}) |")
        L.append("")

    L = S["holguras"] = []
    if vf.get("gaps"):
        L += ["## Holguras declaradas\n",
              "Zona declarada en `fit.toml` (`[[fit.gap]]`): dentro de la ventana, la pared de la pieza se aleja de la "
              "pared de la pieza vecina hasta quedar a la holgura objetivo, medida en perpendicular a la cara de la "
              "vecina (sigue su conicidad); solo se quita material y la vecina no se toca. Se mide donde se aplica la "
              "holgura entera (la ventana menos la transición de sus extremos), antes (origen escalado) y después "
              "(salida). Mínima: distancia exacta entre triángulos de las caras de la pieza cercanas a la vecina "
              "(decide; un solo punto estrecho la baja). p5 y mediana: por muestras sobre la pared. Ligamento: "
              "material más fino detrás de la pared, en horizontal hacia el borde de la pieza. Escalón por capa: lo "
              "que una capa de la pared sobresale respecto a la de debajo en la pose de impresión, a la mayor altura "
              "de capa del G-code.\n",
              "| pieza | vecina | objetivo | mínima antes → después | p5 antes → después | mediana antes → después | "
              "ligamento antes → después (mínimo) | desplazamiento (máximo) | desplazado fuera de la zona | "
              "escalón por capa antes → después (máximo) |\n|---|---|---|---|---|---|---|---|---|---|"]
        for g in vf["gaps"]:
            L.append(f"| {g['part']} | {g.get('neighbour')} | {_n(g.get('target'))} | {_n(g.get('gap_min_before'), 4)} → "
                     f"{_n(g.get('gap_min'), 4)} | {_n(g.get('gap_p5_before'), 4)} → {_n(g.get('gap_p5'), 4)} | "
                     f"{_n(g.get('gap_median_before'), 4)} → {_n(g.get('gap_median'), 4)} | "
                     f"{_n(g.get('ligament_before'), 4)} → {_n(g.get('ligament'), 4)} ({_n(g.get('min_ligament'))}) | "
                     f"{_n(g.get('fill_disp_max'), 4)} ({_n(g.get('fill_bound'), 4)}) | {_n(g.get('outside_disp_max'), 4)} | "
                     f"{_n(g.get('overhang_step_before'), 4)} → {_n(g.get('overhang_step'), 4)} "
                     f"({_n(g.get('max_overhang_step'))}) |")
        L.append("")

    L = S["fina"] = ["## Zonas finas: cobertura de extrusión\n"]
    L.append("Cobertura: fracción de los puntos que el escalado dejó finos (espesor < 0,42 mm en la geometría "
             "solo escalada, antes del ajuste) que tienen una extrusión de modelo de la misma pieza a menos de "
             "0,3 mm en XY en su capa. La población es fija: no cambia al engrosar, así que mide si las zonas "
             f"finas se imprimen. Decide solo en las piezas fijadas como finas (mínimo {COVERAGE_MIN}). "
             "«Cobertura de lo que sigue fino» usa los puntos aún < 0,42 mm tras el ajuste (informativa); "
             "«superficie sin cubrir» = puntos finos sin extrusión / todos los puntos de la superficie.\n")
    L.append("| pieza | nombre | puntos finos (escalado) | cobertura | cobertura de lo que sigue fino | "
             "superficie sin cubrir | fijada como fina |\n|---|---|---|---|---|---|---|")
    for k, t in (vf.get("thin") or {}).items():
        L.append(f"| {k} | {t.get('name', '')} | {t.get('n_thin', 0)} | {_n(t.get('coverage'))} | "
                 f"{_n(t.get('coverage_remaining_thin'))} | {_n(t.get('uncovered_surface_fraction'), 4)} | "
                 f"{'sí' if t.get('pinned_thin') else 'no'} |")
    L.append("")

    L = S["impresion"] = ["## Impresión\n"]
    order = vg.get("order", [])
    if order:
        L.append("Orden de impresión (por objeto, el más alto al final):\n")
        L.append("| orden | objeto | filamento | color | altura (mm) |\n|---|---|---|---|---|")
        for i, o in enumerate(order, 1):
            L.append(f"| {i} | {o.get('object_id')} | {o.get('filament')} | {o.get('colour')} | {_n(o.get('height'), 2)} |")
        L.append("")
    fc = next((c for c in vg.get("checks", []) if c["name"] == "filament_changes"), None)
    if fc:
        L.append(f"Cambios de filamento: {fc['measured'].get('count') if isinstance(fc['measured'], dict) else fc['measured']}.")
    t = vg.get("time_s")
    if t:
        L.append(f"Tiempo estimado: {t / 3600:.2f} h ({int(t // 3600)} h {int(t % 3600 // 60)} min).")
    cols = {str(f["id"]): f["colour"] for f in vg.get("filaments", [])}
    if vg.get("grams"):
        L.append("\n| filamento | color | gramos |\n|---|---|---|")
        for fid, g in vg["grams"].items():
            L.append(f"| {fid} | {cols.get(fid, '')} | {g:.2f} |")
        L.append(f"| total | | {sum(vg['grams'].values()):.2f} |")
    L.append("")

    L = S["avisos"] = ["## Avisos del laminador\n"]
    ws = vg.get("warnings", [])
    if not ws:
        L.append("Ninguno.\n")
    for (crit, text), n in collections.Counter((bool(w.get("critical")), w["text"]) for w in ws).items():
        L.append(f"- [{'crítico' if crit else 'no crítico'}] {text}" + (f" (×{n})" if n > 1 else ""))
    L.append("")

    L = S["otras"] = ["## Juntas APROXIMADAS y SIN VERIFICAR\n"]
    other = [j for j in vf.get("joints", []) if j["status"] != "verified"]
    if not other:
        L.append("Ninguna.\n")
    else:
        L.append("Estas juntas no deciden el resultado. Qué significa para el montaje:\n")
        L.append("- APROXIMADA: las dos piezas tienen pose de montaje, pero aproximada; la holgura medida no es "
                 "fiable. La pieza recibe la retracción por defecto. Conviene probar el encaje a mano tras imprimir.")
        L.append("- SIN VERIFICAR: al menos una pieza no tiene pose de montaje; la holgura no se ha medido. "
                 "El brazo derecho hereda la retracción del izquierdo; los puños no se retraen pero se engrosan por "
                 "un solo lado (hasta `thin_thicken_max`), lo que puede apretar su encaje en el brazo. "
                 "Su encaje solo se comprueba con una impresión de prueba; si aprieta o baila, se ajusta con `bias` "
                 "(en `fit.toml` o por junta en `joints.toml`).\n")
        L.append("| junta | piezas | estado | nota |\n|---|---|---|---|")
        for j in other:
            L.append(f"| {_jname(j['a'], j['b'])} | {j.get('name_a', '')} / {j.get('name_b', '')} | "
                     f"{STATUS_ES.get(j['status'], j['status'])} | {j.get('note', '')} |")
    L.append("")

    L = S["todas"] = ["## Todas las comprobaciones\n"]
    L.append("| grupo | comprobación | medido | esperado | ¿pasa? | decide |\n|---|---|---|---|---|---|")
    for r in rows:
        m = r["measured"]
        ms = json.dumps(m, ensure_ascii=False) if isinstance(m, (list, dict)) else _n(m)
        if len(ms) > 80:
            ms = ms[:77] + "..."
        es = r["expected"] if isinstance(r["expected"], str) else json.dumps(r["expected"], ensure_ascii=False)
        if len(es) > 80:
            es = es[:77] + "..."
        L.append(f"| {r['group']} | {r['name']} | {ms.replace('|', '/')} | {es.replace('|', '/')} | "
                 f"{'sí' if r['ok'] else 'NO'} | {'sí' if r['decides'] else 'no'} |")
    L.append("")
    annex = ["## Anexo: mediciones\n", "Tablas completas de las que sale el resultado de arriba.\n"]
    order = ("head", "otras", "impresion"), ("escala", "juntas", "ojos", "malla", "surcos", "engrosados", "holguras",
                                             "fina", "avisos", "todas")
    return "\n".join([x for k in order[0] for x in S[k]] + annex + [x for k in order[1] for x in S[k]])


# ---------------------------------------------------------------- deliverable


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def publish(v: str, sliced: Path, dp: Path, record: Path) -> str:
    """Copy on GO and on "NO-GO aceptado" (temp name + rename), remove this
    tool's earlier copy on NO-GO. ``v`` is ``verdict()``. Returns the sentence
    for the report."""
    if v != "NO-GO":
        dp.parent.mkdir(parents=True, exist_ok=True)
        tmp = dp.with_name(dp.name + ".tmp")
        shutil.copyfile(sliced, tmp)
        os.replace(tmp, dp)
        record.write_text(json.dumps({"path": str(dp), "sha256": _sha256(dp)}, indent=1))
        how = "" if v == "GO" else " bajo las excepciones declaradas en el job"
        return f"El proyecto laminado se ha copiado a `{dp}`{how}. Se abre en BambuStudio y se envía a la A1."
    msg = "No se ha copiado ningún proyecto laminado: hay filas en rojo sin excepción declarada (lista abajo)."
    if dp.exists():
        rec = json.loads(record.read_text()) if record.is_file() else {}
        if rec.get("path") == str(dp) and rec.get("sha256") == _sha256(dp):
            dp.unlink()
            record.unlink()
            msg += f" Se ha borrado `{dp}`, que esta puerta había copiado en una ejecución anterior con GO."
        else:
            msg += (f" Existe `{dp}`, pero no lo copió esta puerta (o ha cambiado desde entonces): no se ha tocado "
                    "y no corresponde a este resultado.")
    return msg


def review_copy(v: str, sliced: Path, rp: Path, record: Path) -> str:
    """On NO-GO, copy the sliced project to ``rp`` for inspection (not a
    deliverable); otherwise remove this tool's earlier copy. Only a file this
    tool wrote (path and SHA-256 in ``record``) is replaced or removed. Returns
    the sentence for the report ("" when there is nothing to say)."""
    rec = json.loads(record.read_text()) if record.is_file() else {}
    own = rp.is_file() and rec.get("path") == str(rp) and rec.get("sha256") == _sha256(rp)
    if rp.exists() and not own:
        return (f" Existe `{rp}`, pero no lo copió esta puerta (o ha cambiado desde entonces): no se ha tocado "
                "y no corresponde a este resultado.")
    if v != "NO-GO":
        if own:
            rp.unlink()
            record.unlink()
            return f" Se ha borrado la copia de revisión `{rp}` de una ejecución anterior con NO-GO."
        return ""
    if not sliced.is_file():
        return f" No hay copia de revisión: `{sliced}` no existe."
    rp.parent.mkdir(parents=True, exist_ok=True)
    tmp = rp.with_name(rp.name + ".tmp")
    shutil.copyfile(sliced, tmp)
    os.replace(tmp, rp)
    record.write_text(json.dumps({"path": str(rp), "sha256": _sha256(rp)}, indent=1))
    return (f" Copia de revisión del proyecto laminado RECHAZADO en `{rp}`: sirve para abrirlo en BambuStudio "
            "y examinarlo, no es un entregable.")


# ---------------------------------------------------------------- main


def _load(p: Path) -> dict:
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def main(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("job")
    a = ap.parse_args(argv)
    job = tomllib.loads(Path(a.job).read_text())
    name = job["name"]
    build = Path("build") / name
    out = job.get("output", {})
    report_path = Path(out.get("report", f"out/{name}/report.md"))
    deliverable = out.get("deliverable")
    if not deliverable:
        print(f"gate: {a.job} has no [output] deliverable", file=sys.stderr)
        return 2
    try:
        exceptions, prints = parse_acceptance(job)
    except ValueError as e:
        print(f"gate: {a.job}: {e}", file=sys.stderr)
        return 2
    mt = {n: (build / n).stat().st_mtime if (build / n).is_file() else None for n in CHAIN + REPORTS}
    fresh = freshness_rows(mt)
    vg, vf, plan = _load(build / "verify_gcode.json"), _load(build / "verify_fit.json"), _load(build / "fit_plan.json")
    _, rows = decide(vg, vf, plan, fresh)
    unused = apply_exceptions(rows, exceptions)
    v = verdict(rows)
    dp = Path(deliverable)
    note = publish(v, build / "slice" / "sliced.3mf", dp, build / "gate_deliverable.json")
    sha = _sha256(dp) if dp.is_file() else None
    if sha:
        note += f" SHA-256 del fichero presente: `{sha}`."
    note += review_copy(v, build / "slice" / "sliced.3mf", dp.parent / "no-go" / dp.name, build / "gate_review.json")
    versions = versions_line({"fit_plan": plan, "fit_apply": _load(build / "fit_apply.json"),
                              "retarget": _load(build / "retarget.json"), "slice": _load(build / "slice" / "slice.json")})
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_report(rows, vg, vf, plan, note, unused, prints, sha, versions))
    for r in rows:
        if r["decides"] and not r["ok"]:
            print(f"{'ACCEPTED' if r.get('exception') else 'FAIL'} {r['group']:9} {r['name']}: "
                  f"measured {json.dumps(r['measured'], ensure_ascii=False)} "
                  f"expected {r['expected']}" + (f" ({r['note']})" if r.get("note") else ""))
    for e in unused:
        print(f"UNUSED exception {e['group']} {e['check']}: {e['why']}")
    print(f"{sum(r['ok'] for r in rows if r['decides'])}/{sum(r['decides'] for r in rows)} deciding checks pass; "
          f"report {report_path}")
    print(note)
    print(v.upper())
    return 1 if v == "NO-GO" else 0


if __name__ == "__main__":
    sys.exit(main())
