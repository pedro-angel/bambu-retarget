# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.5", "scipy==1.18.1", "trimesh==5.2.2", "matplotlib==3.11.2", "embreex==4.4.0.post1"]
# ///
"""Fit plan: per-part retraction (delta), protected and re-profiled zones, and
the scale factor, for a multi-part print re-targeted to a new height.

Usage::

    uv run tools/fit_plan.py models/<name>/job.toml

Reads ``job.toml`` (``name``, ``source``), ``models/<name>/fit.toml`` ([fit]
policy, paths of the poses and joints files) and ``joints.toml``. Measures each
joint's original p25 gap in the assembled pose (``inspect_3mf.analyse_pair``),
solves the bounded problem ``min sum(d^2) + w sum(c(res))``, ``0 <= d <= delta_max``
over verified clearance / press joints (``c`` weights a negative residual by
``(JOINT_HI / JOINT_LO)^2``, the gate's joint band; ``meshops.solve_deltas``),
iterates with the height rule ``s = (target_height + d_top + d_bottom) / H_orig``
to a fixed point, fits the ball / socket spheres and writes ``build/<name>/fit_plan.json``.
A verified snap_ball joint with total ``bias`` > 0 (fit.toml plus joint) gets an
enlarge zone on its socket (``snap_zones``); with bias 0 both sides are protected.
Each ``[[fit.groove]]`` table of fit.toml becomes a ``reprofile`` zone with
``mode = "groove"`` (``groove_zones``): the groove inside the declared window is
made ``depth`` deep by adding material on its outward side. A groove zone is
bounded by its own geometry, not by ``REPROFILE_MAX_DISP`` (owner decision
2026-12-13): the floor moves out by at most the groove's deepest column minus
the target depth (``fill_bound_final``), so the fill never passes the target
and never reaches the face beside the groove; the window's displacement bound
(``max_disp_final``) is that plus the part's retraction limit
``max(2 delta, 0.01)``, since the fill is added to the retraction.
Each ``[[fit.thicken]]`` table becomes a ``reprofile`` zone with ``mode =
"thicken"`` (``thicken_zones``): the part is made ``amount`` thicker on its
outward side inside the window, ramping in over ``blend``; its bound is the
amount (plus the retraction limit for the window), and the plan exits if the
thickened region would intersect a declared neighbour or come closer to it
than its ``min_clearance``.
Each ``[[fit.gap]]`` table becomes a ``reprofile`` zone with ``mode =
"gap"`` (``gap_zones``): inside the window the part's wall moves away from
the neighbour's wall until it is ``target`` from it (material removed, the
neighbour untouched); the plan predicts the displacement and the ligament on
the scaled-only geometry and exits if either breaks its declared bound.

Zone coordinates (``center``, ``radius``, ``params.axis``, ``params.down_dir``)
are in the assembled pose at original scale (poses are rigid, so they equal
raw-mesh units). Lengths in ``params`` ending in ``_final`` are final mm.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tomllib
from pathlib import Path

import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fit_assembly as FA  # noqa: E402
import gate as G  # noqa: E402
import inspect_3mf as I  # noqa: E402
import meshops as MO  # noqa: E402
from bambu_job import tool_version  # noqa: E402

JOINT_TYPES = ("clearance", "press", "snap_ball", "eye_socket")
STATUSES = ("verified", "approx", "unverified")
REPROFILE_MAX_DISP = 0.35  # final mm: displacement limit inside eye and snap socket re-profile zones (fit_apply,
                           # gate); groove zones have their own bound (groove_zones)
GROOVE_STEP = 0.02         # final mm: ray grid of a groove profile (fit_plan, fit_apply, verify_fit)
GROOVE_KEYS = ("part", "center_orig", "along", "outward", "half_extents_orig", "depth")
THICKEN_KEYS = ("part", "center_orig", "along", "outward", "half_extents_orig", "amount", "blend", "min_clearance",
                "max_overhang_step")
GAP_KEYS = ("part", "neighbour", "center_orig", "along", "outward", "half_extents_orig", "target", "blend",
            "min_ligament", "max_disp", "max_overhang_step")
WINDOW_MODES = ("groove", "thicken", "gap")  # reprofile zones given by a window (meshops.groove_window), not a sphere


def die(msg: str):
    sys.exit(f"fit_plan: {msg}")


# --------------------------------------------------------------------------
# inputs
# --------------------------------------------------------------------------


def load_inputs(job_path: str):
    job = tomllib.loads(Path(job_path).read_text())
    name = job.get("name") or die(f"{job_path}: no 'name'")
    fit_path = Path(job_path).parent / "fit.toml"
    if not fit_path.exists():
        die(f"{fit_path} not found")
    fit = tomllib.loads(fit_path.read_text()).get("fit") or die(f"{fit_path}: no [fit] table")
    return job, name, fit


def rigid_scale(m: np.ndarray, what: str) -> float:
    """Uniform scale of a 4x4 transform; exits on non-uniform scale."""
    sv = np.linalg.svd(m[:3, :3], compute_uv=False)
    if sv.max() - sv.min() > 1e-6 * sv.max():
        die(f"{what}: non-uniform scale {np.round(sv, 6).tolist()}")
    return float(sv.mean())


def check_component_scale(key: str, comp_tf: np.ndarray) -> None:
    """Poses map raw mesh vertices to the assembled pose without the component
    transform, so a component that scales its mesh would make poses, zones and
    thicknesses inconsistent. Exit naming the part and its scale."""
    sv = np.linalg.svd(np.asarray(comp_tf)[:3, :3], compute_uv=False)
    if np.abs(sv - 1.0).max() > 1e-6:
        die(f"part {key}: component transform has scale {np.round(sv, 6).tolist()}; only scale 1 is supported")


def lip_target(lip, lip_orig: float, s: float) -> float:
    """Final radial lip: ``"scaled"`` keeps the original lip times s; a number
    is the radial interference in final mm."""
    if lip == "scaled":
        return lip_orig * s
    if isinstance(lip, (int, float)) and not isinstance(lip, bool) and lip >= 0:
        return float(lip)
    die(f"lip = {lip!r}: expected \"scaled\" or a non-negative number (final mm)")


def validate_joints(doc: dict, parts: dict) -> tuple[dict, list]:
    """Check joints.toml against the project's parts. ``parts`` maps key ->
    subtype. Exits 1 naming the first bad key or value."""
    pt = doc.get("parts", {})
    for k, v in pt.items():
        if k not in parts:
            die(f"joints.toml: unknown part key {k!r}")
        if parts[k] != "normal_part":
            die(f"joints.toml: part {k!r} is a {parts[k]}; modifiers and blockers are never displaced")
        if "inherit" in v and v["inherit"] not in pt:
            die(f"joints.toml: part {k!r} inherits from unknown key {v['inherit']!r}")
    joints = doc.get("joint", [])
    for j in joints:
        for side in ("a", "b"):
            if j.get(side) not in parts:
                die(f"joints.toml: unknown part key {j.get(side)!r}")
            if j[side] not in pt:
                die(f"joints.toml: part {j[side]!r} is used by a joint but missing from [parts]")
        if j.get("type") not in JOINT_TYPES:
            die(f"joints.toml: joint {j['a']}-{j['b']}: bad type {j.get('type')!r}")
        if j.get("status") not in STATUSES:
            die(f"joints.toml: joint {j['a']}-{j['b']}: bad status {j.get('status')!r}")
    return pt, joints


# --------------------------------------------------------------------------
# pure planning (unit-tested)
# --------------------------------------------------------------------------


def joint_target(j: dict, gap: float, fit: dict) -> float:
    bias = fit.get("bias", 0.0) + j.get("bias", 0.0)
    if j["type"] == "clearance":
        return min(gap, fit["clearance_cap"]) + bias
    if j["type"] == "press":
        return fit["press_target"] + bias
    raise ValueError(j["type"])


def plan_deltas(part_table: dict, joints: list, gaps: dict, thick_p5_orig: dict, fit: dict, s: float):
    """Per-part delta for a given scale.

    ``gaps``: {joint index: gap_orig_p25}; ``thick_p5_orig``: {key: p5 thickness
    in original mm (already times the part's own transform scale)}.
    Returns (parts {key: {delta, source}}, rows [per-joint dicts]).
    """
    pinned = {}
    for k in part_table:
        if part_table[k].get("pin"):
            pinned[k] = "pinned (joints.toml)"
        elif k in thick_p5_orig and thick_p5_orig[k] * s < fit["thin_guard"]:
            pinned[k] = f"pinned (p5 thickness {thick_p5_orig[k] * s:.3f} < {fit['thin_guard']})"
    for j in joints:
        if j["type"] == "eye_socket" and j["status"] == "verified":
            pinned[j["a"]] = "pinned (eyeball)"
    solve = [(i, j) for i, j in enumerate(joints)
             if j["status"] == "verified" and j["type"] in ("clearance", "press")]
    eqs, rows = [], []
    for i, j in solve:
        tgt = joint_target(j, gaps[i], fit)
        rhs = max(0.0, tgt - s * gaps[i])
        eqs.append((j["a"], j["b"], rhs))
    free = sorted({k for _, j in solve for k in (j["a"], j["b"]) if k not in pinned})
    # the residual penalty follows the gate's joint band: tight by JOINT_LO costs as much as loose by JOINT_HI
    deltas, res = MO.solve_deltas(free, eqs, fit["delta_max"], fit["w"], band=(G.JOINT_LO, G.JOINT_HI),
                                  fixed={k: 0.0 for k in pinned})
    out = {}
    for k, v in part_table.items():
        if k in pinned:
            out[k] = {"delta": 0.0, "source": "pinned", "why": pinned[k]}
        elif k in free:
            out[k] = {"delta": deltas[k], "source": "solved"}
    for k, v in part_table.items():
        if k in out:
            continue
        if "inherit" in v:
            src = v["inherit"]
            d = out[src]["delta"] if src in out else fit["default_delta"]
            out[k] = {"delta": d, "source": "inherited", "from": src}
        else:
            out[k] = {"delta": fit["default_delta"], "source": "default"}
    for (i, j), (a, b, rhs), r in zip(solve, eqs, res):
        rows.append({"index": i, "target": joint_target(j, gaps[i], fit), "rhs": rhs, "residual": r})
    return out, rows


def extreme_delta(height_coord, thickness_orig, delta: float, s: float, fit: dict) -> float:
    """Effective retraction (final mm) of a part's extreme in the up direction:
    vertices near the extreme move by ``delta * guard``; the extreme after
    retraction is the highest of them. ``height_coord`` is the signed height of
    each vertex (original mm, larger = more extreme)."""
    w = MO.thickness_guard_weight(np.asarray(thickness_orig) * s, delta, fit["thin_guard"], fit["thin_ramp"])
    h = np.asarray(height_coord) * s
    near = h >= h.max() - 2 * fit["delta_max"]
    return float(h.max() - (h[near] - delta * w[near]).max())


def mark_thicken(parts_out: dict, fit: dict) -> None:
    """Parts pinned because they are thin get a ``thicken`` entry (fit_apply
    grows their sub-printable walls); nothing else does."""
    to = float(fit.get("thin_thicken_to", 0.0))
    for v in parts_out.values():
        if to > 0 and v["source"] == "pinned" and v.get("why", "").startswith("pinned (p5 thickness"):
            side = fit.get("thin_thicken_side", "both")
            if side not in ("outer", "both"):
                die(f"thin_thicken_side = {side!r}: expected \"outer\" or \"both\"")
            v["thicken"] = {"to": to, "max": float(fit["thin_thicken_max"]), "side": side}


def height_scale(target_h: float, h_orig: float, d_top: float, d_bottom: float) -> float:
    return (target_h + d_top + d_bottom) / h_orig


def snap_bias(j: dict, fit: dict) -> float:
    """Total bias of a snap_ball joint (final mm): fit.toml ``bias`` + the
    joint's ``bias``, as for every joint type. Exits on a non-number, on a
    negative total (a socket smaller than the ball interferes with it over the
    whole interior) and on a total above ``REPROFILE_MAX_DISP``."""
    jid = f"{j['a']}-{j['b']}"
    parts = (fit.get("bias", 0.0), j.get("bias", 0.0))
    for x in parts:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
            die(f"joint {jid}: bias {x!r} is not a number (final mm)")
    b = float(parts[0] + parts[1])
    if b < 0:
        die(f"joint {jid}: snap_ball bias {b:g} (fit.toml {parts[0]:g} + joint {parts[1]:g}) is negative; a socket "
            f"smaller than the ball would interfere with it over the whole interior, only bias >= 0 is supported")
    if b > REPROFILE_MAX_DISP:
        die(f"joint {jid}: snap_ball bias {b:g} exceeds the re-profile displacement limit {REPROFILE_MAX_DISP} (final mm)")
    return b


def snap_zones(a: str, b: str, c, R: float, sock: dict, prof: dict, s: float, k_b: float, fit: dict, j: dict,
               sock_mesh: trimesh.Trimesh):
    """Zones of a verified snap_ball joint. ``c``, ``R``: ball centre and radius;
    ``sock``: fitted socket sphere (``center``, ``radius``); ``prof``: its
    ``socket_profile``; ``k_b``: final mm per mesh unit of the socket part;
    ``sock_mesh``: socket part in the assembled pose (outward faces).

    Bias 0: both ball and socket are ``protect`` zones (left as scaled). Bias
    > 0: the socket zone becomes a ``reprofile`` zone with ``mode = "enlarge"``:
    fit_apply moves the socket surface with its mouth (``meshops.socket_surface``,
    bounded by the zone's support) radially about the fitted socket centre by
    the bias, with the ``meshops.socket_enlarge_target`` falloff. The predicted
    undercut is measured as the original one (``mouth_opening``) on the socket
    enlarged here. Returns (zones, extra fields for the spheres entry)."""
    tol, fall = fit["zone_tol"], fit["zone_falloff"]
    jid = f"{a}-{b}"
    undercut = R - prof["rho_mouth_orig"]
    bias = snap_bias(j, fit)
    zones = [{"part": part, "kind": "protect", "center": I.r3(cc, 4), "radius": round(rad, 4),
              "params": {"joint": jid, "tol_final": tol, "falloff_final": fall,
                         "undercut_orig": round(undercut, 4), "undercut_target_final": round(undercut * s, 4)}}
             for part, cc, rad in ((a, c, R), (b, np.asarray(sock["center"]), float(sock["radius"])))]
    if bias == 0:
        return zones, {}
    cs, rs = np.array(zones[1]["center"]), zones[1]["radius"]
    r_max = rs + (tol + fall) / k_b
    v0, f = np.asarray(sock_mesh.vertices, float), np.asarray(sock_mesh.faces)
    tgt, info = MO.socket_enlarge_target(v0, f, cs, rs, bias / k_b, r_max)
    if info["cut"]:
        die(f"joint {jid}: the socket surface of {b} continues beyond the zone (radius {r_max:.4f} mesh units); "
            f"a bias cannot widen it as a whole")
    v1, _, _ = MO.fix_flips(v0, MO.reprofile_socket(v0, cs, lambda _: tgt), f)
    rho1, _ = mouth_opening(v1, trimesh.Trimesh(v1, f, process=False).vertex_normals, c, prof["axis"], R)
    if rho1 <= prof["rho_mouth_orig"] + 1e-9:
        die(f"joint {jid}: bias {bias:g} widens the socket of {b} but not its mouth (opening "
            f"{prof['rho_mouth_orig']:.4f} -> {rho1:.4f}); the mouth surface does not face the socket centre")
    pred = round((R - rho1) * s, 4)
    zones[1] = {"part": b, "kind": "reprofile", "center": zones[1]["center"], "radius": rs,
                "params": {"joint": jid, "mode": "enlarge", "bias_final": bias, "tol_final": tol,
                           "falloff_final": fall, "surface_r_max_orig": round(r_max, 6),
                           "blend_final": round(MO.SOCKET_ENLARGE_BLEND * bias, 5),
                           "r_socket_scaled_final": round(rs * s, 5), "r_socket_target_final": round(rs * s + bias, 5),
                           "rho_mouth_orig": round(prof["rho_mouth_orig"], 4), "rho_mouth_predicted_orig": round(rho1, 4),
                           "undercut_orig": round(undercut, 4), "undercut_scaled_final": round(undercut * s, 4),
                           "undercut_target_final": pred,
                           "n_vertices_surface": info["surface"], "n_vertices_blend": info["blend"],
                           "max_disp_final": REPROFILE_MAX_DISP}}
    return zones, {"bias_final": bias, "undercut_scaled_final": round(undercut * s, 4), "undercut_predicted_final": pred}


def _vec3(x, what: str) -> list[float]:
    ok = isinstance(x, list) and len(x) == 3 and all(
        isinstance(e, (int, float)) and not isinstance(e, bool) and math.isfinite(e) for e in x)
    if not ok:
        die(f"{what}: expected a list of 3 numbers, got {x!r}")
    return [float(e) for e in x]


def _window_decl(d, what: str, keys: tuple, asm: dict):
    """The window keys shared by ``[[fit.groove]]`` and ``[[fit.thicken]]``:
    exits on a non-table, an unknown or missing key, a part without an
    assembled pose or a bad vector. Returns (part, centre, along, outward,
    half extents), the vectors as lists of floats."""
    if not isinstance(d, dict):
        die(f"{what}: expected a table")
    extra = sorted(set(d) - set(keys))
    if extra:
        die(f"{what}: unknown key {extra[0]!r} (expected {', '.join(keys)})")
    miss = [k for k in keys if k not in d]
    if miss:
        die(f"{what}: missing {', '.join(miss)}")
    key = d["part"]
    if key not in asm:
        die(f"{what}: part {key!r} has no assembled pose")
    c = _vec3(d["center_orig"], f"{what} center_orig")
    al = _vec3(d["along"], f"{what} along")
    ou = _vec3(d["outward"], f"{what} outward")
    he = _vec3(d["half_extents_orig"], f"{what} half_extents_orig")
    if min(he) <= 0:
        die(f"{what}: half_extents_orig must be positive, got {he}")
    return key, c, al, ou, he


def _positive(x, what: str, name: str) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0:
        die(f"{what}: {name} must be a positive number (final mm), got {x!r}")
    return float(x)


def groove_zones(decls: list, asm: dict, s: float, part_scale: dict, deltas: dict) -> list[dict]:
    """Zones of the ``[[fit.groove]]`` declarations of fit.toml.

    Each declaration names a part with an assembled pose (``part``), a window
    in the assembled pose at original scale (``center_orig``, ``along`` = the
    groove direction, ``outward`` = the visible side, ``half_extents_orig`` =
    half-sizes along / across / outward, see ``meshops.groove_window``) and the
    target ``depth`` (final mm, > 0 and below the groove's deepest column).
    ``meshops.groove_fill`` is run on the part in the assembled pose to check
    the declaration and predict the fill; the zone is a ``reprofile`` zone with
    ``mode = "groove"``. Its bound is the groove's own (owner decision
    2026-12-13; the 0.35 limit of socket re-profiles was set for eye-socket
    interiors and would stop a groove from reaching its target): the floor moves
    out by at most ``fill_bound_final`` = deepest column depth - target, which
    keeps the fill short of the target and of the face beside the groove; the
    window's displacement bound ``max_disp_final`` adds the part's retraction
    limit ``max(2 delta, 0.01)`` (``deltas``: final mm per part, as rounded in
    the plan), since the fill is added to the retraction. Exits naming the
    declaration on an unknown or missing key, a bad value, a ``groove_fill``
    refusal or a fill above its bound."""
    zones = []
    for i, d in enumerate(decls, 1):
        what = f"[[fit.groove]] #{i}"
        key, c, al, ou, he = _window_decl(d, what, GROOVE_KEYS, asm)
        dep = d["depth"]
        if isinstance(dep, bool) or not isinstance(dep, (int, float)) or not math.isfinite(dep) or dep <= 0:
            die(f"{what}: depth must be a positive number (final mm), got {dep!r}")
        k = s * part_scale[key]
        m = asm[key]
        try:
            _, ea, _, eo = MO.groove_frame(c, al, ou)
            _, info = MO.groove_fill(m.vertices, m.faces, c, al, ou, he, dep / k, GROOVE_STEP / k)
        except ValueError as e:
            die(f"{what} on part {key}: {e}")
        fill = info["fill_max"] * k
        bound = info["depth_before"]["max"] * k - dep
        if fill > bound + 1e-9:
            die(f"{what} on part {key}: a groove {dep:g} deep moves its floor by {fill:.5f} mm, above its own bound "
                f"{bound:.5f} (deepest column {info['depth_before']['max'] * k:.4f} - target; final mm)")
        lim = max(2 * round(float(deltas[key]), 5), 0.01)
        zones.append({"part": key, "kind": "reprofile", "center": c,
                      "params": {"joint": f"{key} groove", "mode": "groove", "along": ea.tolist(), "outward": eo.tolist(),
                                 "half_extents_orig": he, "depth_target_final": float(dep),
                                 "depth_scaled_final": {q: round(x * k, 4) for q, x in info["depth_before"].items()},
                                 "thickness_min_scaled_final": None if info["thickness_min_before"] is None
                                 else round(info["thickness_min_before"] * k, 4),
                                 "fill_max_final": round(fill, 4), "n_vertices_moved": info["moved"],
                                 "columns": info["columns"], "fill_bound_final": round(bound, 5),
                                 "max_disp_final": round(bound + lim, 5)}})
    return zones


def thicken_zones(decls: list, asm: dict, s: float, part_scale: dict, deltas: dict) -> list[dict]:
    """Zones of the ``[[fit.thicken]]`` declarations of fit.toml: a part made
    thicker on its visible side inside a window.

    Each declaration names a part with an assembled pose (``part``), a window
    as ``[[fit.groove]]`` does (``center_orig``, ``along``, ``outward``,
    ``half_extents_orig``, assembled pose, original scale; here ``along`` points
    from the ramp into the full amount), the ``amount`` of thickening and the
    ``blend`` (length of the ramp from the window's start), the
    ``min_clearance`` to keep to each neighbouring part ({part key: final mm})
    and ``max_overhang_step`` (largest outward step from layer to layer in
    print pose, checked by verify-fit and the gate), all final mm.
    ``meshops.thicken_fill`` is run on the part in the assembled pose; the
    clearance of the window region (``meshops.window_clearance``) to each
    declared neighbour, in the assembled pose at scaled-only geometry, is
    measured before and after (a prediction: the retraction comes later). The
    thickening must not make the region intersect a neighbour; the declared
    minimum clearance is checked on the final geometry, retraction included,
    by ``fit_apply.thicken_clearance``. The zone is a ``reprofile`` zone with ``mode =
    "thicken"``; its bound is the amount (``fill_bound_final``), and the
    window's displacement bound ``max_disp_final`` adds the part's retraction
    limit ``max(2 delta, 0.01)``. Exits naming the declaration on an unknown
    or missing key, a bad value, a ``thicken_fill`` refusal, or a neighbour the
    thickened region would intersect."""
    zones = []
    for i, d in enumerate(decls, 1):
        what = f"[[fit.thicken]] #{i}"
        key, c, al, ou, he = _window_decl(d, what, THICKEN_KEYS, asm)
        amount = _positive(d["amount"], what, "amount")
        blend = _positive(d["blend"], what, "blend")
        step_max = _positive(d["max_overhang_step"], what, "max_overhang_step")
        mc = d["min_clearance"]
        if not isinstance(mc, dict):
            die(f"{what}: min_clearance must be a table of part key = final mm, got {mc!r}")
        for nb, x in mc.items():
            if nb == key:
                die(f"{what}: min_clearance names the part itself ({key})")
            if nb not in asm:
                die(f"{what}: min_clearance part {nb!r} has no assembled pose")
            if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0:
                die(f"{what}: min_clearance for {nb} must be a number >= 0 (final mm), got {x!r}")
        k = s * part_scale[key]
        m = asm[key]
        try:
            _, ea, _, eo = MO.groove_frame(c, al, ou)
            disp, info = MO.thicken_fill(m.vertices, m.faces, c, al, ou, he, amount / k, blend / k, GROOVE_STEP / k)
        except ValueError as e:
            die(f"{what} on part {key}: {e}")
        others = {nb: (asm[nb].vertices, asm[nb].faces) for nb in mc}
        moved = m.vertices + disp[:, None] * eo
        before = MO.window_clearance(m.vertices, m.faces, c, al, ou, he, others, GROOVE_STEP / k) if others else {}
        after = MO.window_clearance(moved, m.faces, c, al, ou, he, others, GROOVE_STEP / k) if others else {}
        tol = 1e-9 * float(np.ptp(m.vertices, 0).max())
        for nb in mc:
            if after[nb] < 0 and after[nb] < before[nb] - tol:
                die(f"{what} on part {key}: the thickened region intersects {nb} (signed distance "
                    f"{after[nb] * k:.4f} mm, final)")
        lim = max(2 * round(float(deltas[key]), 5), 0.01)
        zones.append({"part": key, "kind": "reprofile", "center": c,
                      "params": {"joint": f"{key} thicken", "mode": "thicken", "along": ea.tolist(),
                                 "outward": eo.tolist(), "half_extents_orig": he, "amount_final": amount,
                                 "blend_final": blend, "min_clearance": {nb: float(x) for nb, x in mc.items()},
                                 "max_overhang_step": step_max, "fill_max_final": round(info["fill_max"] * k, 4),
                                 "n_vertices_moved": info["moved"], "front_rays": info["front_rays"],
                                 "stretch_from_orig": round(info["stretch_from"], 4),
                                 "clearance_before_final": {nb: round(x * k, 4) for nb, x in before.items()},
                                 "clearance_predicted_final": {nb: round(x * k, 4) for nb, x in after.items()},
                                 "fill_bound_final": amount, "max_disp_final": round(amount + lim, 5)}})
    return zones


def gap_zones(decls: list, asm: dict, s: float, part_scale: dict, deltas: dict) -> list[dict]:
    """Zones of the ``[[fit.gap]]`` declarations of fit.toml: a part's wall
    kept at a target gap from a neighbouring part's wall inside a window.

    Each declaration names a part with an assembled pose (``part``), the
    ``neighbour`` whose wall it must clear (another posed part, which does not
    move), a window as ``[[fit.groove]]`` gives it (``center_orig``,
    ``along``, ``outward`` (it only orients the box), ``half_extents_orig``,
    assembled pose, original scale), the ``target`` gap, the ``blend`` of the
    fade at the window's ends along ``along``, ``min_ligament`` (thinnest
    material to leave behind the wall), ``max_disp`` (largest displacement
    the gap may take) and ``max_overhang_step`` (print pose, checked by
    verify-fit and the gate), all final mm. ``meshops.gap_fill`` is run on the
    part against the neighbour in the assembled pose at scaled-only geometry;
    its largest displacement and the ligament after it
    (``meshops.gap_ligament``) are predictions: fit_apply recomputes the gap
    on the final geometry, retraction included, and checks both bounds there.
    The zone is a ``reprofile`` zone with ``mode = "gap"``; its bound is
    ``max_disp`` (``fill_bound_final``), the window's displacement bound
    ``max_disp_final`` adds the part's retraction limit ``max(2 delta,
    0.01)``. Exits naming the declaration on an unknown or missing key, a bad
    value, a ``gap_fill`` refusal, or a predicted displacement or ligament
    beyond its bound."""
    zones = []
    for i, d in enumerate(decls, 1):
        what = f"[[fit.gap]] #{i}"
        key, c, al, ou, he = _window_decl(d, what, GAP_KEYS, asm)
        nb = d["neighbour"]
        if nb == key:
            die(f"{what}: the neighbour is the part itself ({key})")
        if nb not in asm:
            die(f"{what}: neighbour {nb!r} has no assembled pose")
        target = _positive(d["target"], what, "target")
        blend = _positive(d["blend"], what, "blend")
        lig_min = _positive(d["min_ligament"], what, "min_ligament")
        dmax = _positive(d["max_disp"], what, "max_disp")
        step_max = _positive(d["max_overhang_step"], what, "max_overhang_step")
        k = s * part_scale[key]
        m, n = asm[key], asm[nb]
        try:
            _, ea, _, eo = MO.groove_frame(c, al, ou)
            disp, info = MO.gap_fill(m.vertices, m.faces, c, al, ou, he, n.vertices, n.faces, target / k, blend / k)
        except ValueError as e:
            die(f"{what} on part {key}: {e}")
        if info["disp_max"] * k > dmax + 1e-9:
            die(f"{what} on part {key}: the gap needs a displacement of {info['disp_max'] * k:.4f} mm, above its "
                f"max_disp {dmax:g} (final mm)")
        lig = MO.gap_ligament(m.vertices + disp, m.faces, info["wall_faces"], n.vertices, n.faces, ea) * k
        if lig < lig_min - 1e-9:
            die(f"{what} on part {key}: the ligament left would be {lig:.4f} mm, below its min_ligament "
                f"{lig_min:g} (final mm)")
        lim = max(2 * round(float(deltas[key]), 5), 0.01)
        zones.append({"part": key, "kind": "reprofile", "center": c,
                      "params": {"joint": f"{key} gap {nb}", "mode": "gap", "neighbour": nb, "along": ea.tolist(),
                                 "outward": eo.tolist(), "half_extents_orig": he, "target_final": target,
                                 "blend_final": blend, "min_ligament": lig_min, "max_overhang_step": step_max,
                                 "gap_before_final": round(info["gap_before"] * k, 6),
                                 "disp_predicted_final": round(info["disp_max"] * k, 5),
                                 "ligament_predicted_final": round(lig, 4), "n_vertices_moved": info["moved"],
                                 "fill_bound_final": dmax, "max_disp_final": round(dmax + lim, 5)}})
    return zones


# --------------------------------------------------------------------------
# geometry
# --------------------------------------------------------------------------


def lsq_sphere(p: np.ndarray):
    """Algebraic least-squares sphere through points: (centre, radius)."""
    A = np.c_[2 * p, np.ones(len(p))]
    sol, *_ = np.linalg.lstsq(A, (p**2).sum(1), rcond=None)
    return sol[:3], float(math.sqrt(sol[3] + sol[:3] @ sol[:3]))


def socket_profile(mesh: trimesh.Trimesh, center, r_ball: float):
    """Socket around ``center`` on ``mesh`` (assembled pose): mouth axis, rim
    polar angle, interior radius, narrowest mouth opening."""
    v, n = mesh.vertices, mesh.vertex_normals
    sel = MO.socket_vertices(v, n, center, r_ball)
    if sel.sum() < 20:
        return None
    q = v[sel] - center
    r = np.linalg.norm(q, axis=1)
    u = q / r[:, None]
    wa = MO.vertex_areas(v, mesh.faces)[sel]
    axis = -I.unit((u * wa[:, None]).sum(0))
    th = np.degrees(np.arccos(np.clip(u @ axis, -1, 1)))
    deep = (th > 90) & (th < 150)
    r_int = float(np.median(r[deep])) if deep.any() else float(np.median(r))
    tol = MO.SPHERE_RTOL * r_int
    # rim: walk from the equator towards the mouth until the radius leaves the sphere
    theta_rim = 90.0
    for lo in np.arange(89.0, -1.0, -1.0):
        m = (th >= lo) & (th < lo + 1)
        if m.sum() < 3:
            continue
        if abs(np.median(r[m]) - r_int) > tol:
            break
        theta_rim = float(lo)
    rho_med, rho_sectors = mouth_opening(v, n, center, axis, r_ball)
    return {"axis": axis, "theta_rim_deg": theta_rim, "r_interior_orig": r_int, "rho_mouth_orig": rho_med,
            "rho_sectors_orig": rho_sectors, "n_vertices": int(sel.sum()), "theta_min_deg": float(th.min())}


def mouth_opening(vertices, normals, center, axis, r_ball: float, sectors: int = 24):
    """Narrowest opening radius of a socket on its mouth side: per azimuth
    sector, the minimum distance from the mouth axis of socket-wall vertices
    with polar angle < 90 deg; returns (median over sectors, per-sector list).
    The median keeps local overhangs (e.g. a brow over an eye) from deciding."""
    sel = MO.socket_vertices(vertices, normals, center, r_ball)
    q = vertices[sel] - center
    ax = I.unit(np.asarray(axis, float))
    a = q @ ax
    perp = q - np.outer(a, ax)
    rho = np.linalg.norm(perp, axis=1)
    e1 = I.unit(np.cross(ax, [1, 0, 0] if abs(ax[0]) < 0.9 else [0, 1, 0]))
    e2 = np.cross(ax, e1)
    phi = np.arctan2(perp @ e2, perp @ e1)
    sec = ((phi + np.pi) / (2 * np.pi) * sectors).astype(int) % sectors
    mouth = a > 0
    vals = []
    for k in range(sectors):
        m = mouth & (sec == k)
        vals.append(float(rho[m].min()) if m.any() else float("nan"))
    vals = np.array(vals)
    return float(np.nanmedian(vals)), [round(float(x), 4) for x in vals]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job", help="models/<name>/job.toml")
    ap.add_argument("--contact", type=float, default=1.0, help="mating-surface window (mm, original scale)")
    ap.add_argument("--spacing", type=float, default=0.2, help="surface sample spacing (mm, original scale)")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)

    job, name, fit = load_inputs(args.job)
    src = job.get("source") or die(f"{args.job}: no 'source'")
    if not Path(src).exists():
        die(f"source 3MF {src} not found")
    objs, _ = I.load_project(src)
    allparts = {p.key: p for o in objs for p in o.parts}
    doc = tomllib.loads(Path(fit["joints"]).read_text())
    part_table, joints = validate_joints(doc, {k: p.subtype for k, p in allparts.items()})
    poses = json.loads(Path(fit["poses"]).read_text())["poses"]
    for k, v in part_table.items():
        if v.get("pose") in ("verified", "approx") and k not in poses:
            die(f"part {k!r} has pose {v['pose']!r} but no entry in {fit['poses']}")
    ui = "XYZ".index(fit.get("up", "+Z")[1])
    usign = 1.0 if fit.get("up", "+Z")[0] == "+" else -1.0

    for k in part_table:
        check_component_scale(k, allparts[k].comp_tf)
    part_scale = {k: rigid_scale(allparts[k].print_tf, f"part {k}") for k in part_table}
    asm: dict[str, trimesh.Trimesh] = {}
    for k in part_table:
        if k in poses:
            M = np.array(poses[k])
            if abs(rigid_scale(M, f"pose of {k}") - 1) > 1e-6:
                die(f"pose of {k} is not rigid")
            allparts[k].asm_tf, allparts[k].asm_known = M, True
            asm[k] = I.make_mesh(allparts[k], M)

    # thickness (original mm, including the part's own scale)
    thick_p5, thick_v = {}, {}
    for k in part_table:
        p = allparts[k]
        vm, fm, _ = MO.merge_vertices(p.verts, p.faces)
        t = MO.local_thickness(vm, fm) * part_scale[k]
        thick_p5[k] = MO.weighted_percentile(t, MO.vertex_areas(vm, fm), 5)
        thick_v[k] = (vm, t)
        print(f"  thickness p5 {k}: {thick_p5[k]:.3f} mm (original)", file=sys.stderr)

    # gaps
    rng = np.random.default_rng(args.seed)
    idx_cache: dict[str, I.SurfaceIndex] = {}

    def sidx(k):
        if k not in idx_cache:
            idx_cache[k] = I.SurfaceIndex(asm[k], spacing=args.spacing)
        return idx_cache[k]

    gaps, pairs = {}, {}
    for i, j in enumerate(joints):
        a, b = j["a"], j["b"]
        if j["status"] == "unverified" or a not in asm or b not in asm:
            continue
        pr = I.analyse_pair(allparts[a], allparts[b], asm[a], asm[b], sidx(a), sidx(b), rng,
                            args.contact, args.spacing)
        pairs[i] = pr
        p25 = [pr[s][f"gap_p25_mm"] for s in ("a_side", "b_side") if pr.get(s) and "gap_p25_mm" in pr[s]]
        if not p25:
            if j["status"] == "verified":
                die(f"joint {a}-{b}: no mating surface within {args.contact} mm")
            continue
        gaps[i] = float(np.mean(p25))
        print(f"  gap {a}-{b}: p25 {gaps[i]:.3f} (sides {p25})", file=sys.stderr)

    # height from reliably posed parts
    rel = [k for k, v in part_table.items() if v.get("pose") == "verified"]
    zmax = {k: float((asm[k].vertices[:, ui] * usign).max()) for k in rel}
    zmin = {k: float((asm[k].vertices[:, ui] * usign).min()) for k in rel}
    top, bottom = max(zmax, key=zmax.get), min(zmin, key=zmin.get)
    h_orig = zmax[top] - zmin[bottom]
    target_h = fit["target_height_mm"]

    def extreme_heights(parts_out, s):
        out = []
        for k, sign in ((top, 1.0), (bottom, -1.0)):
            vm, t = thick_v[k]
            hc = sign * usign * I.apply(np.array(poses[k]), vm)[:, ui]
            out.append(extreme_delta(hc, t, parts_out[k]["delta"], s, fit))
        return out

    s = target_h / h_orig
    for it in range(100):
        parts_out, rows = plan_deltas(part_table, joints, gaps, thick_p5, fit, s)
        d_top, d_bot = extreme_heights(parts_out, s)
        s_new = height_scale(target_h, h_orig, d_top, d_bot)
        if abs(s_new - s) < 1e-12:
            s = s_new
            break
        s = s_new
    else:
        die("scale / delta fixed point did not converge in 100 iterations")
    parts_out, rows = plan_deltas(part_table, joints, gaps, thick_p5, fit, s)
    d_top, d_bot = extreme_heights(parts_out, s)
    rowmap = {r["index"]: r for r in rows}

    # spheres and zones
    zones, spheres = [], []
    print_down = {}
    for k in part_table:
        p = allparts[k]
        if k in poses:
            Rp = p.print_tf[:3, :3] / part_scale[k]
            Ra = np.array(poses[k])[:3, :3]
            print_down[k] = Ra @ (Rp.T @ np.array([0, 0, -1.0]))
    for i, j in enumerate(joints):
        if j["status"] != "verified" or j["type"] not in ("snap_ball", "eye_socket"):
            continue
        a, b = j["a"], j["b"]
        rr = j.get("r_range") or die(f"joint {a}-{b}: {j['type']} needs r_range")
        cen = np.array(pairs[i]["a_side"]["mating_centroid_asm"])
        half = rr[1] + 2.0
        region = [(cen - half).tolist(), (cen + half).tolist()]
        ball = FA.find_sphere(asm[a], True, rr, None if j["type"] == "eye_socket" else region)
        sock = FA.find_sphere(asm[b], False, rr, region)
        # Refit on the ball's vertices (they lie on the sphere; facets are chords inside it),
        # so clearances are measured from the ball's outermost surface.
        c_s, R_s = np.asarray(ball["center"]), float(ball["radius"])
        bv = asm[a].vertices
        near = np.abs(np.linalg.norm(bv - c_s, axis=1) - R_s) < 0.02 * R_s
        c, R = lsq_sphere(bv[near])
        rms_v = float(np.sqrt(np.mean((np.linalg.norm(bv[near] - c, axis=1) - R) ** 2)))
        prof = socket_profile(asm[b], c, R)
        if prof is None:
            die(f"joint {a}-{b}: no socket surface found around the ball")
        sp = {"joint": f"{a}-{b}", "type": j["type"],
              "ball": {"part": a, "center": I.r3(c, 4), "radius": round(R, 4), "rms": round(rms_v, 4),
                       "n_vertices": int(near.sum()), "radius_surface_samples": round(R_s, 4),
                       "rms_surface_samples": round(ball["rms"], 4)},
              "socket": {"part": b, "center": I.r3(sock["center"], 4), "radius": round(float(sock["radius"]), 4),
                         "rms": round(sock["rms"], 4), "n": sock["n"]},
              "center_offset": round(float(np.linalg.norm(c - sock["center"])), 4),
              "note": "poses were fitted by matching these sphere centres, so center_offset is not an independent check",
              "socket_profile": {"axis": I.r3(prof["axis"], 4), "theta_rim_deg": prof["theta_rim_deg"],
                                 "r_interior_orig": round(prof["r_interior_orig"], 4),
                                 "rho_mouth_orig": round(prof["rho_mouth_orig"], 4),
                                 "rho_sectors_orig": prof["rho_sectors_orig"]}}
        undercut = R - prof["rho_mouth_orig"]
        sp["undercut_orig"] = round(undercut, 4)
        spheres.append(sp)
        tol, fall = fit["zone_tol"], fit["zone_falloff"]
        if j["type"] == "snap_ball":
            zs, extra = snap_zones(a, b, c, R, sock, prof, s, s * part_scale[b], fit, j, asm[b])
            zones += zs
            sp.update(extra)
        else:
            bias = fit.get("bias", 0.0) + j.get("bias", 0.0)
            lip_orig = R - prof["rho_mouth_orig"]
            zones.append({"part": b, "kind": "reprofile", "center": I.r3(c, 4), "radius": round(R, 4),
                          "params": {"joint": f"{a}-{b}", "axis": I.r3(prof["axis"], 5),
                                     "down_dir": I.r3(print_down[b], 5),
                                     "theta_rim_deg": prof["theta_rim_deg"],
                                     "band_deg": fit["eye_mouth_band_deg"], "blend_deg": fit["eye_blend_deg"],
                                     # informational: fit_apply selects with meshops.socket_vertices
                                     # from the zone radius and socket_r_interior_orig
                                     "r_window_orig": [round(x, 4) for x in MO.socket_window(R)],
                                     "r_ball_final": round(R * s, 5),
                                     "r_interior_final": round(R * s + fit["eye_interior"] + bias, 5),
                                     "overhang_extra_final": fit["eye_overhang_extra"],
                                     "overhang_deg": 45.0,
                                     "lip": fit["lip"], "lip_orig": round(lip_orig, 4),
                                     "lip_target_final": round(lip_target(fit["lip"], lip_orig, s), 5),
                                     # numeric lip: band radius so that the opening radius at the rim
                                     # (r sin theta_rim) equals R_eye_final - lip; None = band as scaled
                                     "r_band_final": None if fit["lip"] == "scaled" else round(
                                         (R * s - lip_target(fit["lip"], lip_orig, s))
                                         / math.sin(math.radians(prof["theta_rim_deg"])), 5),
                                     "socket_r_interior_orig": round(prof["r_interior_orig"], 4),
                                     "tol_final": tol, "falloff_final": fall,
                                     "max_disp_final": REPROFILE_MAX_DISP}})

    zones += groove_zones(fit.get("groove", []), asm, s, part_scale, {k: v["delta"] for k, v in parts_out.items()})
    zones += thicken_zones(fit.get("thicken", []), asm, s, part_scale, {k: v["delta"] for k, v in parts_out.items()})
    zones += gap_zones(fit.get("gap", []), asm, s, part_scale, {k: v["delta"] for k, v in parts_out.items()})

    jrows = []
    for i, j in enumerate(joints):
        g = gaps.get(i)
        r = rowmap.get(i)
        da, db = parts_out[j["a"]]["delta"], parts_out[j["b"]]["delta"]
        row = {"a": j["a"], "b": j["b"], "type": j["type"], "status": j["status"], "note": j.get("note", ""),
               "gap_orig_p25": None if g is None else round(g, 4),
               "gap_scaled": None if g is None else round(s * g, 4),
               "target": None if r is None else round(r["target"], 4),
               "delta_a": round(da, 4), "delta_b": round(db, 4),
               "residual": None if r is None else round(r["residual"], 5),
               "predicted_gap": None if r is None else round(s * g + da + db, 4)}
        row["flagged"] = bool(r is not None and abs(r["residual"]) > fit["residual_flag"])
        jrows.append(row)

    mark_thicken(parts_out, fit)
    for k in parts_out:
        parts_out[k].update(name=part_table[k].get("name", ""), mesh_id=allparts[k].part_id,
                            thickness_p5_final=round(thick_p5[k] * s, 4))
        parts_out[k]["delta"] = round(parts_out[k]["delta"], 5)
    plan = {"scale": s, "height_orig_mm": round(h_orig, 4), "target_height_mm": target_h,
            "top_part": top, "bottom_part": bottom,
            "effective_delta_top": round(d_top, 5), "effective_delta_bottom": round(d_bot, 5),
            "predicted_height_mm": round(s * h_orig - d_top - d_bot, 4),
            "fixed_point_iterations": it + 1, "policy": fit, "parts": parts_out, "joints": jrows,
            "zones": zones, "spheres": spheres,
            "conventions": {"zones": "center/radius/axis/down_dir in the assembled pose at original scale "
                                     "(= raw mesh units; poses are rigid)",
                            "lengths": "final mm unless the name ends in _orig"}}
    out = Path("build") / name / "fit_plan.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    plan["tool_version"] = tool_version()
    out.write_text(json.dumps(plan, indent=1))

    print(f"scale s = {s:.6f}  H_orig = {h_orig:.3f} mm  top {top} bottom {bottom}  "
          f"predicted height {plan['predicted_height_mm']:.3f} mm")
    hdr = f"{'joint':12} {'type':10} {'status':10} {'gap_p25':>8} {'scaled':>7} {'target':>7} {'d_A':>6} {'d_B':>6} {'resid':>8}"
    print(hdr)
    for r in jrows:
        f = lambda x, n=3: "-" if x is None else f"{x:.{n}f}"
        print(f"{r['a'] + '-' + r['b']:12} {r['type']:10} {r['status']:10} {f(r['gap_orig_p25']):>8} "
              f"{f(r['gap_scaled']):>7} {f(r['target']):>7} {r['delta_a']:6.3f} {r['delta_b']:6.3f} "
              f"{f(r['residual'], 4):>8}{'  FLAGGED' if r['flagged'] else ''}")
    for k, v in parts_out.items():
        print(f"  part {k:5} delta {v['delta']:.4f} {v['source']:9} p5 {v['thickness_p5_final']:.3f}  {v['name']}")
    for sp in spheres:
        print(f"  sphere {sp['joint']}: ball r {sp['ball']['radius']} rms {sp['ball']['rms']}, socket r "
              f"{sp['socket']['radius']} rms {sp['socket']['rms']}, offset {sp['center_offset']}, "
              f"rim {sp['socket_profile']['theta_rim_deg']} deg, undercut/lip orig {sp['undercut_orig']}"
              + (f", bias {sp['bias_final']}: undercut final {sp['undercut_scaled_final']} -> "
                 f"{sp['undercut_predicted_final']} predicted" if "bias_final" in sp else ""))
    for z in zones:
        p = z["params"]
        if p.get("mode") == "groove":
            print(f"  groove {z['part']}: depth {p['depth_scaled_final']['median']} -> {p['depth_target_final']} final, "
                  f"floor moves up to {p['fill_max_final']} mm (own bound {p['fill_bound_final']}; window "
                  f"{p['max_disp_final']} with the retraction), thinnest wall "
                  f"{p['thickness_min_scaled_final']} mm, {p['n_vertices_moved']} vertices")
        if p.get("mode") == "thicken":
            print(f"  thicken {z['part']}: {p['amount_final']} mm outward, blend {p['blend_final']} mm, "
                  f"{p['n_vertices_moved']} vertices; clearance before -> predicted "
                  + ", ".join(f"{nb} {p['clearance_before_final'][nb]} -> {p['clearance_predicted_final'][nb]} "
                              f"(min {x})" for nb, x in p["min_clearance"].items()))
        elif p.get("mode") == "gap":
            print(f"  gap {z['part']} from {p['neighbour']}: target {p['target_final']} mm, before "
                  f"{p['gap_before_final']}, predicted displacement {p['disp_predicted_final']} (max {p['fill_bound_final']}), "
                  f"ligament {p['ligament_predicted_final']} (min {p['min_ligament']})")
    print(f"wrote {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
