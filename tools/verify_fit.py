# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.5", "scipy==1.18.1", "trimesh==5.2.2", "matplotlib==3.11.2", "embreex==4.4.0.post1"]
# ///
"""Fit verification on what will actually be printed.

Usage::

    uv run tools/verify_fit.py models/<name>/job.toml

Reads the meshes back from ``build/<name>/retargeted.3mf`` (through
``part_map.json``), applies the build-item scale written in that file and the
assembled poses, and measures:

* per joint of ``joints.toml``: p25 gap (``inspect_3mf.analyse_pair``), target
  and status (only VERIFIED joints decide, in ``gate.py``);
* eye sockets: lip (median over azimuth sectors of the narrowest mouth
  opening), interior clearance and clearance where the socket ceiling
  overhangs in print pose; snap balls: undercut (``socket_stats``);
* assembled height over the reliably posed parts;
* mesh validity per part: ``fit_apply.json`` (inverted, max_disp, limit,
  topology) cross-checked against the vertices in the file;
* re-seat: every normal part touching the bed in the source still has min z
  within 0.02 mm of 0 in print pose;
* thin-zone extrusion coverage (``thin_coverage``): the deciding population is
  fixed on the SCALED-ONLY geometry -- surface samples of the part's source mesh
  (source 3MF vertices, no overrides, the output's transform chain and scale)
  whose local thickness there is < 0.42 mm final, i.e. the zones that scaling
  made sub-printable. Each is tested for a model extrusion (not support, skirt,
  brim, prime tower) within 0.3 mm in XY on its layer of
  ``slice/plate_1.gcode``, counting only segments inside the part's own output
  XY footprint dilated by 0.5 mm. Samples are evaluated at their source
  position: thickening moves the surface outward by at most
  ``thin_thicken_max``, and the extrusion centreline of a wall lies inside it,
  so a printed thickened wall still passes within 0.3 mm of the source surface.
  A population taken after the fit (``coverage_remaining_thin``, reported only)
  shrinks as walls become printable and so measures only what is still thin.
* re-profiled grooves (``reprofile`` zones with ``mode = "groove"``,
  ``groove_measure``): groove depth (median of the column depths of
  ``meshops.groove_profile``), the thinnest wall and the wall under the floor
  along the zone's outward axis, on the scaled source and on the output mesh;
  and (``groove_displacement``) the largest distance between the output
  vertices outside the zone's window and the same vertices after the
  retraction alone (``fit_apply.apply_part`` without the groove zones), i.e.
  what the fill moved outside the groove (``back_disp_max``: the part of it
  behind the groove, the face that mates with the next part), and the same
  distance inside the window (``fill_disp_max``, the fill), which the gate
  holds to the groove's own bound ``fill_bound_final`` (deepest column depth -
  target; owner decision 2026-12-13).
* thickened regions (``reprofile`` zones with ``mode = "thicken"``,
  ``thicken_measure``): the thickness added along the zone's outward axis
  where the full amount applies (solid length per front ray of
  ``meshops.groove_profile``, output minus the retraction alone with the
  part's other zones), the exact signed minimum
  clearance of the region to each neighbour named in ``min_clearance``
  (``meshops.window_clearance``; scaled sources before, output meshes after),
  the largest outward step from layer to layer of the region in print pose at
  the object's layer heights from the G-code (``meshops.overhang_steps``), and
  the same displacement figures as a groove (``groove_displacement``, with the
  part's other zones in the reference).
* gap zones (``reprofile`` zones with ``mode = "gap"``, ``gap_measure``): the
  gap of the part's wall to its neighbour's wall in the window, where the whole
  deficit applies (``meshops.gap_stats``: exact minimum over the faces near the
  neighbour, 5th percentile, median and largest over samples of the wall),
  the ligament behind the wall, both on the scaled sources (before) and the
  output meshes (after); the largest step from layer to layer of the wall in
  print pose at the object's largest layer height in the G-code
  (``meshops.face_overhang``); and the same displacement figures as a groove
  (``groove_displacement``, with the part's other zones in the reference).

Writes ``build/<name>/verify_fit.json``; exits 1 if the gate's evaluation of
these rows is NO-GO (the G-code side is decided by verify_gcode.py / gate.py).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fit_apply as FAp  # noqa: E402
import gate as G  # noqa: E402
import inspect_3mf as I  # noqa: E402
import meshops as MO  # noqa: E402
from bambu_job import sliced_object_ids  # noqa: E402
from fit_plan import GROOVE_STEP, WINDOW_MODES, load_inputs, lsq_sphere  # noqa: E402

THIN_MM = 0.42           # spec: "zonas con espesor final < 0,42 mm"
COVER_RADIUS = 0.3       # spec: "extrusión a menos de 0,3 mm en su capa"
THIN_SPACING = 0.05      # surface sample spacing for the thin-zone sampler (final mm)
SOCKET_SPACING = 0.05    # surface sample spacing for socket statistics (final mm)
OVERHANG_MEASURE_DEG = 50.0  # overhang ramp of the re-profile ends at 45 + 5 deg
DEEP_DEG = 100.0         # socket interior: polar angle beyond this from the mouth axis
NON_MODEL = re.compile(r"support|skirt|brim|prime tower|wipe tower|custom", re.I)


def die(msg: str):
    sys.exit(f"verify_fit: {msg}")


# --------------------------------------------------------------------------
# socket statistics (eye lip / interior / overhang, snap undercut)
# --------------------------------------------------------------------------


def socket_stats(mesh: trimesh.Trimesh, center, r_ball: float, print_rot=None, axis=None, rng=None,
                 spacing: float = SOCKET_SPACING, sectors: int = 24) -> dict:
    """Statistics of a concave spherical socket around ``center`` for a ball of
    radius ``r_ball`` (same units as the mesh).

    Surface samples in the socket window (``meshops.socket_vertices``: radius
    in [0.85, 1.10] r_ball, normal pointing to the centre) form the socket.
    ``axis`` = mouth direction (default: minus the mean of the sample
    directions). Per azimuth sector the narrowest opening on
    the mouth side (``a > 0``) is taken; ``lip = r_ball - median(sector minima)``
    (= the undercut of a snap ball). ``interior`` = median radius - r_ball over
    samples deeper than ``DEEP_DEG``; ``overhang`` = the same over the deep
    samples whose surface normal, in print pose (``print_rot`` maps assembled
    directions to print directions; identity if None), points downward by more
    than ``OVERHANG_MEASURE_DEG`` from the horizontal.
    """
    rng = rng if rng is not None else np.random.default_rng(0)
    c = np.asarray(center, float)
    near = np.linalg.norm(mesh.triangles_center - c, axis=1) < 1.3 * r_ball
    if not near.any():
        return {"n_samples": 0}
    sub = mesh.submesh([np.flatnonzero(near)], append=True)
    n = int(min(2_000_000, max(20_000, sub.area / spacing**2)))
    pts, fi = I.sample_surface(sub, n, rng)
    nrm = sub.face_normals[fi]
    q = pts - c
    r = np.linalg.norm(q, axis=1)
    u = q / np.maximum(r, 1e-12)[:, None]
    sel = MO.socket_vertices(pts, nrm, c, r_ball)
    if sel.sum() < 100:
        return {"n_samples": int(sel.sum())}
    q, r, u = q[sel], r[sel], u[sel]
    ax = I.unit(np.asarray(axis, float)) if axis is not None else -I.unit(u.mean(0))
    th = np.degrees(np.arccos(np.clip(u @ ax, -1, 1)))
    a = q @ ax
    perp = q - np.outer(a, ax)
    rho = np.linalg.norm(perp, axis=1)
    e1 = I.unit(np.cross(ax, [1.0, 0, 0] if abs(ax[0]) < 0.9 else [0, 1.0, 0]))
    e2 = np.cross(ax, e1)
    sec = ((np.arctan2(perp @ e2, perp @ e1) + np.pi) / (2 * np.pi) * sectors).astype(int) % sectors
    mouth = a > 0
    mins = np.array([rho[mouth & (sec == k)].min() for k in range(sectors) if (mouth & (sec == k)).any()])
    R = np.eye(3) if print_rot is None else np.asarray(print_rot, float)
    n_print = (-u) @ R.T
    below = np.degrees(np.arcsin(np.clip(-n_print[:, 2], -1, 1)))
    deep = th > DEEP_DEG
    over = deep & (below > OVERHANG_MEASURE_DEG)
    out = {"n_samples": int(len(r)), "sectors_with_mouth": int(len(mins)),
           "mouth_rho_median": float(np.median(mins)) if len(mins) else None,
           "lip": float(r_ball - np.median(mins)) if len(mins) else None,
           "lip_sector_min": float(r_ball - mins.max()) if len(mins) else None,
           "lip_sector_max": float(r_ball - mins.min()) if len(mins) else None,
           "interior": float(np.median(r[deep]) - r_ball) if deep.any() else None,
           "interior_p5": float(np.percentile(r[deep], 5) - r_ball) if deep.any() else None,
           "overhang": float(np.median(r[over]) - r_ball) if over.any() else None,
           "overhang_samples": int(over.sum()), "axis": I.r3(ax, 5)}
    return out


def ball_fit(mesh: trimesh.Trimesh, c0, r0: float):
    """Refit a ball on the mesh vertices within 2 % of the expected sphere."""
    v = mesh.vertices
    sel = np.abs(np.linalg.norm(v - c0, axis=1) - r0) < 0.02 * r0
    if sel.sum() < 20:
        die(f"ball fit: only {int(sel.sum())} vertices near the expected sphere (r {r0:.3f})")
    c, R = lsq_sphere(v[sel])
    rms = float(np.sqrt(np.mean((np.linalg.norm(v[sel] - c, axis=1) - R) ** 2)))
    return c, R, rms


# --------------------------------------------------------------------------
# G-code extrusion segments and thin-zone coverage
# --------------------------------------------------------------------------

_WORD = re.compile(r"([A-Za-z])\s*(-?\d*\.?\d+(?:[eE][-+]?\d+)?)")


def _arc_points(x0, y0, x1, y1, i, j, cw: bool, max_sag: float = 0.002):
    """Points along a G2 (cw) / G3 (ccw) arc from (x0, y0) to (x1, y1) about
    (x0 + i, y0 + j), chord sagitta <= ``max_sag``. Start == end: full circle."""
    cx, cy = x0 + i, y0 + j
    r = math.hypot(i, j)
    a0 = math.atan2(y0 - cy, x0 - cx)
    a1 = math.atan2(y1 - cy, x1 - cx)
    if cw:
        sweep = a0 - a1
    else:
        sweep = a1 - a0
    sweep %= 2 * math.pi
    if sweep < 1e-9:
        sweep = 2 * math.pi
    step = 2 * math.acos(max(-1.0, min(1.0, 1 - max_sag / r))) if r > max_sag else math.pi / 2
    n = max(1, math.ceil(sweep / max(step, 1e-6)))
    t = np.linspace(0, sweep, n + 1)
    ang = a0 - t if cw else a0 + t
    pts = np.c_[cx + r * np.cos(ang), cy + r * np.sin(ang)]
    pts[0], pts[-1] = (x0, y0), (x1, y1)
    return pts


def parse_extrusions(lines) -> dict:
    """Model extrusion segments of a Bambu / Orca G-code.

    Returns ``{label: {layer_z: array (n, 4) of x0 y0 x1 y1}}``. ``label`` is the
    object label of the enclosing ``; start printing object, unique label id: N``
    block (None outside any block); ``layer_z`` the ``; Z_HEIGHT:`` of the current
    layer (rounded to 1e-4). Extruding = positive E (M83) or E increase (M82).
    Features matching support / skirt / brim / prime tower / custom are skipped.
    G2/G3 arcs (I/J centre offsets) become chords with sagitta <= 2 um.
    """
    segs: dict = {}
    x = y = 0.0
    e_abs = 0.0
    absolute_xy, relative_e = True, True
    label, layer, feature = None, None, ""
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line[0] == ";":
            if line.startswith("; Z_HEIGHT:"):
                layer = round(float(line.split(":", 1)[1]), 4)
            elif line.startswith("; FEATURE:"):
                feature = line.split(":", 1)[1].strip()
            elif line.startswith("; start printing object, unique label id:"):
                label = int(line.rsplit(":", 1)[1])
            elif line.startswith("; stop printing object"):
                label = None
            continue
        code = line.split(";", 1)[0].strip()
        if not code:
            continue
        head = code.split(None, 1)[0].upper()
        if head == "G90":
            absolute_xy = True
            continue
        if head == "G91":
            absolute_xy = False
            continue
        if head == "M83":
            relative_e = True
            continue
        if head == "M82":
            relative_e = False
            continue
        if head not in ("G0", "G1", "G2", "G3", "G92"):
            continue
        w = {k.upper(): float(v) for k, v in _WORD.findall(code[len(head):])}
        if head == "G92":
            if "E" in w:
                e_abs = w["E"]
            continue
        nx = (w["X"] if absolute_xy else x + w["X"]) if "X" in w else x
        ny = (w["Y"] if absolute_xy else y + w["Y"]) if "Y" in w else y
        extruding = False
        if "E" in w:
            if relative_e:
                extruding = w["E"] > 0
            else:
                extruding = w["E"] > e_abs
                e_abs = w["E"]
        if extruding and layer is not None and not NON_MODEL.search(feature) and head != "G0":
            if head in ("G2", "G3") and ("I" in w or "J" in w):
                p = _arc_points(x, y, nx, ny, w.get("I", 0.0), w.get("J", 0.0), head == "G2")
                seg = np.c_[p[:-1], p[1:]]
            elif (nx, ny) != (x, y):
                seg = np.array([[x, y, nx, ny]])
            else:
                seg = None
            if seg is not None:
                segs.setdefault(label, {}).setdefault(layer, []).append(seg)
        x, y = nx, ny
    return {lb: {z: np.vstack(v) for z, v in d.items()} for lb, d in segs.items()}


def _point_segment_dist(p: np.ndarray, s: np.ndarray) -> np.ndarray:
    """Min distance from each 2-D point to a set of segments (n, 4)."""
    a, b = s[:, :2], s[:, 2:]
    ab = b - a
    L2 = np.maximum((ab**2).sum(1), 1e-18)
    out = np.full(len(p), np.inf)
    for k in range(0, len(p), 256):
        pp = p[k:k + 256]
        t = np.clip(((pp[:, None, :] - a[None]) * ab[None]).sum(2) / L2[None], 0, 1)
        d = np.linalg.norm(pp[:, None, :] - (a[None] + t[..., None] * ab[None]), axis=2)
        out[k:k + 256] = d.min(1)
    return out


def layer_index(layer_tops: np.ndarray, z: np.ndarray, tol: float = 1e-3) -> np.ndarray:
    """Index of the layer containing each z: the lowest layer whose top is >= z
    (within ``tol``); -1 above the last layer."""
    idx = np.searchsorted(layer_tops, z - tol, side="left")
    return np.where(idx < len(layer_tops), idx, -1)


FOOT_DILATE = 0.5       # thin-zone coverage counts only segments inside the part's footprint + 0.5 mm
FOOT_SPACING = 0.1      # surface sample spacing of the footprint (final mm)
FOOT_STEP = 0.25        # a segment is tested every 0.25 mm along its length


def part_footprint(verts, faces, to_plate, rng=None, spacing: float = FOOT_SPACING):
    """KD-tree over the XY projection of dense surface samples of a part in plate
    coordinates (the projection of the whole surface covers the footprint)."""
    from scipy.spatial import cKDTree

    rng = rng if rng is not None else np.random.default_rng(0)
    m = trimesh.Trimesh(I.apply(to_plate, np.asarray(verts, float)), faces, process=False)
    n = int(min(2_000_000, max(5_000, m.area / spacing**2)))
    pts, _ = I.sample_surface(m, n, rng)
    return {"tree": cKDTree(np.vstack([pts[:, :2], m.vertices[:, :2]])), "tol": FOOT_DILATE + spacing}


def in_footprint(segs: np.ndarray, foot: dict, step: float = FOOT_STEP) -> np.ndarray:
    """Per segment: True if every point along it (every ``step``) lies within the
    dilated footprint."""
    if len(segs) == 0:
        return np.zeros(0, bool)
    L = np.hypot(segs[:, 2] - segs[:, 0], segs[:, 3] - segs[:, 1])
    nsub = np.maximum(1, np.ceil(L / step).astype(int))
    idx = np.repeat(np.arange(len(segs)), nsub + 1)
    start = np.repeat(np.cumsum(np.r_[0, nsub[:-1] + 1]), nsub + 1)
    t = (np.arange(len(idx)) - start) / np.repeat(nsub, nsub + 1)
    p = segs[idx, :2] + t[:, None] * (segs[idx, 2:] - segs[idx, :2])
    d, _ = foot["tree"].query(p)
    worst = np.zeros(len(segs))
    np.maximum.at(worst, idx, d)
    return worst <= foot["tol"]


def coverage(points: np.ndarray, layers: dict, radius: float = COVER_RADIUS, foot: dict | None = None) -> np.ndarray:
    """Per point (plate x, y, z): True if an extrusion segment of the layer
    containing z lies within ``radius`` in XY. ``layers`` = {layer_z: segs};
    ``foot`` (``part_footprint``) restricts the segments to those inside the
    part's own dilated footprint, so a neighbouring part of the same object
    cannot cover it."""
    if not layers or len(points) == 0:
        return np.zeros(len(points), bool)
    tops = np.array(sorted(layers))
    li = layer_index(tops, points[:, 2])
    hit = np.zeros(len(points), bool)
    for k in np.unique(li):
        if k < 0:
            continue
        m = np.flatnonzero(li == k)
        p = points[m, :2]
        s = layers[tops[k]]
        lo, hi = p.min(0) - radius, p.max(0) + radius
        keep = ~((np.maximum(s[:, 0], s[:, 2]) < lo[0]) | (np.minimum(s[:, 0], s[:, 2]) > hi[0])
                 | (np.maximum(s[:, 1], s[:, 3]) < lo[1]) | (np.minimum(s[:, 1], s[:, 3]) > hi[1]))
        s = s[keep]
        if foot is not None and len(s):
            s = s[in_footprint(s, foot)]
        if not len(s):
            continue
        hit[m] = _point_segment_dist(p, s) <= radius
    return hit


def thin_coverage(src_verts, src_faces, out_verts, out_faces, to_plate_src, to_plate_out, layers: dict,
                  rng=None) -> dict:
    """Thin-zone coverage of one part (see the module docstring).

    ``coverage``: over samples of the SOURCE mesh thinner than ``THIN_MM`` (fixed
    population). ``coverage_remaining_thin``: over samples of the OUTPUT mesh
    still thinner than ``THIN_MM`` (old definition, informational).
    ``uncovered_surface_fraction``: uncovered source-thin samples / all source
    surface samples. Segments count only inside the output part's footprint."""
    rng = rng if rng is not None else np.random.default_rng(0)
    foot = part_footprint(out_verts, out_faces, to_plate_out, rng)
    ps, ts, ns = thin_samples(src_verts, src_faces, to_plate_src, rng=rng)
    hs = coverage(ps, layers, foot=foot)
    po, to, no = thin_samples(out_verts, out_faces, to_plate_out, rng=rng)
    ho = coverage(po, layers, foot=foot)
    out = {"n_samples": ns, "n_thin": int(len(ps)), "thin_fraction": round(len(ps) / max(ns, 1), 5),
           "coverage": round(float(hs.mean()), 4) if len(ps) else None,
           "uncovered_surface_fraction": round(float((~hs).sum()) / max(ns, 1), 5),
           "thin_thickness_p50": round(float(np.median(ts)), 4) if len(ps) else None,
           "n_samples_output": no, "n_thin_remaining": int(len(po)),
           "coverage_remaining_thin": round(float(ho.mean()), 4) if len(po) else None}
    if len(ps) and (~hs).any():
        miss = ps[~hs]
        out["uncovered_z_range"] = I.r3([miss[:, 2].min(), miss[:, 2].max()])
    return out


def thin_samples(verts: np.ndarray, faces: np.ndarray, to_plate: np.ndarray, thin_mm: float = THIN_MM,
                 spacing: float = THIN_SPACING, rng=None):
    """Surface samples of a part whose final local thickness is < ``thin_mm``.

    ``to_plate`` maps mesh coordinates to plate coordinates (uniform scale k).
    Thickness = ``meshops.local_thickness`` on the welded, outward-oriented mesh,
    times k, interpolated barycentrically at area-uniform samples (spacing in
    final mm). Returns (plate points (n, 3), thickness per point, total samples).
    """
    rng = rng if rng is not None else np.random.default_rng(0)
    k = float(np.cbrt(abs(np.linalg.det(to_plate[:3, :3]))))
    vm, fm, _ = MO.merge_vertices(verts, faces)
    vol = np.einsum("ij,ij->i", vm[fm[:, 0]], np.cross(vm[fm[:, 1]], vm[fm[:, 2]])).sum() / 6
    fo = fm if vol >= 0 else fm[:, ::-1]
    t = MO.local_thickness(vm, fo) * k
    t = np.where(np.isfinite(t), t, 1e9)
    m = trimesh.Trimesh(I.apply(to_plate, vm), fo, process=False)
    n = int(min(3_000_000, max(10_000, m.area / spacing**2)))
    areas = m.area_faces
    fi = rng.choice(len(areas), size=n, p=areas / areas.sum())
    a, b = rng.random(n), rng.random(n)
    flip = a + b > 1
    a[flip], b[flip] = 1 - a[flip], 1 - b[flip]
    w0 = 1 - a - b
    tri = m.vertices[m.faces[fi]]
    pts = w0[:, None] * tri[:, 0] + a[:, None] * tri[:, 1] + b[:, None] * tri[:, 2]
    tt = w0 * t[fo[fi, 0]] + a * t[fo[fi, 1]] + b * t[fo[fi, 2]]
    sel = tt < thin_mm
    return pts[sel], tt[sel], n


# --------------------------------------------------------------------------
# re-profiled grooves
# --------------------------------------------------------------------------


def groove_displacement(zone: dict, verts, faces, out_verts, delta: float, k: float, policy: dict,
                        other_zones_raw: list, pose, gap_nb=None) -> dict:
    """How far the output vertices of a part with a groove or thicken zone are
    from where the retraction alone (``fit_apply.apply_part`` with the part's
    other zones, ``other_zones_raw``, already in raw coordinates) puts them, in final mm
    (``k`` = final mm per mesh unit): the largest outside the window
    (``outside_disp_max``), in the window's footprint behind its inner face
    (``back_disp_max``) and in the window (``fill_disp_max``, the fill, held to
    the groove's own bound), and the vertex counts outside and behind. ``verts``
    / ``out_verts`` are the part's raw source and output vertices; ``pose`` is
    its assembled pose, in which the zone is given; ``gap_nb`` = the
    neighbour meshes of the other zones' gap zones (``fit_apply.apply_part``)."""
    ref, _ = FAp.apply_part(verts, faces, delta, k, policy, other_zones_raw, gap_nb) if gap_nb else \
        FAp.apply_part(verts, faces, delta, k, policy, other_zones_raw)
    (zr,) = FAp.zones_raw([zone], pose)
    he = zone["params"]["half_extents_orig"]
    win = MO.groove_window(verts, zr["center"], zr["along"], zr["outward"], he)
    _, ea, et, eo = MO.groove_frame(zr["center"], zr["along"], zr["outward"])
    q = np.asarray(verts, float) - zr["center"]
    behind = (np.abs(q @ ea) <= he[0]) & (np.abs(q @ et) <= he[1]) & (q @ eo < -he[2])
    d = np.linalg.norm(np.asarray(out_verts, float) - ref, axis=1) * k
    return {"outside_disp_max": round(float(d[~win].max(initial=0.0)), 6),
            "back_disp_max": round(float(d[behind].max(initial=0.0)), 6),
            "fill_disp_max": round(float(d[win].max(initial=0.0)), 6),
            "n_outside": int((~win).sum()), "n_behind": int(behind.sum())}


def groove_measure(zone: dict, s: float, src_v, src_f, out_v, out_f) -> dict:
    """Depth, thinnest wall and median wall under the groove floor of a
    groove zone (``meshops.groove_profile``) on the scaled source mesh and on
    the output mesh, both in the assembled pose at final scale (the zone is in
    the assembled pose at original scale; ``s`` = final / original)."""
    p = zone["params"]
    win = (np.asarray(zone["center"], float) * s, p["along"], p["outward"],
           np.asarray(p["half_extents_orig"], float) * s, GROOVE_STEP)
    b = MO.groove_profile(src_v, src_f, *win)
    a = MO.groove_profile(out_v, out_f, *win)
    r = lambda x: None if x is None else round(x, 4)  # noqa: E731
    return {"part": zone["part"], "joint": p["joint"], "depth_target": p["depth_target_final"],
            "depth_before": r(b["depth_median"]), "depth": r(a["depth_median"]), "depth_min": r(a["depth_min"]),
            "depth_max": r(a["depth_max"]), "thickness_min_before": r(b["thickness_min"]),
            "thickness_min": r(a["thickness_min"]), "thickness_floor_before": r(b["thickness_floor_median"]),
            "thickness_floor": r(a["thickness_floor_median"]), "columns": int(a["valid"].sum())}


def thicken_measure(zone: dict, s: float, src_v, src_f, out_v, out_f, nb_src: dict, nb_out: dict,
                    ref_v=None) -> dict:
    """Thickness added and clearances of a thicken zone, on the scaled source
    mesh (before) and the output mesh (after), both in the assembled pose at
    final scale (the zone is in the assembled pose at original scale; ``s`` =
    final / original). Added thickness: per front ray (``meshops.front_rays``
    of the source profile) where the full amount applies (``a >= -L +
    blend``), the solid length along the outward axis after minus before;
    median, min and max. "Before" is ``ref_v`` when given (the part's
    vertices where the retraction alone puts them, same faces, same frame), so
    the part's retraction does not count against the thickening; else the
    scaled source. The profile window is grown by the amount on its
    outer side so that it holds the thickened front. Clearances:
    ``meshops.window_clearance`` of the region to each neighbour, ``nb_src`` /
    ``nb_out`` = {key: (vertices, faces)} in the same frame."""
    p = zone["params"]
    amt = float(p["amount_final"])
    L, W, D = (float(x) * s for x in p["half_extents_orig"])
    c = np.asarray(zone["center"], float) * s
    eo = np.asarray(p["outward"], float)
    grown = (c + eo * amt / 2, p["along"], p["outward"], (L, W, D + amt / 2), GROOVE_STEP)
    b = MO.groove_profile(src_v if ref_v is None else ref_v, src_f, *grown)
    a = MO.groove_profile(out_v, out_f, *grown)
    full = (b["a"] >= -L + float(p["blend_final"]))[:, None] & MO.front_rays(b, -(D + amt / 2))
    added = (a["thickness"] - b["thickness"])[full]
    added = added[np.isfinite(added)]
    win = (c, p["along"], p["outward"], (L, W, D))
    r = lambda x: None if x is None else round(float(x), 4)  # noqa: E731
    return {"part": zone["part"], "joint": p["joint"], "amount": amt,
            "added": r(np.median(added)) if len(added) else None, "added_min": r(added.min()) if len(added) else None,
            "added_max": r(added.max()) if len(added) else None, "columns": int(len(added)),
            "clearance_before": {k: r(x) for k, x in MO.window_clearance(src_v, src_f, *win, nb_src,
                                                                          GROOVE_STEP).items()} if nb_src else {},
            "clearance": {k: r(x) for k, x in MO.window_clearance(out_v, out_f, *win, nb_out,
                                                                   GROOVE_STEP).items()} if nb_out else {},
            "min_clearance": dict(p["min_clearance"]), "max_overhang_step": p["max_overhang_step"]}


def gap_measure(zone: dict, s: float, src_v, src_f, out_v, out_f, nb_src, nb_out) -> dict:
    """Gap of a gap zone's wall to its neighbour (``meshops.gap_stats``) on the
    scaled source meshes (before) and the output meshes (after), all in the
    assembled pose at final scale (``nb_src`` / ``nb_out`` = the neighbour's
    (vertices, faces)); the zone is in the assembled pose at original scale,
    ``s`` = final / original. Also returns the measured faces of each (keys
    ``faces_before`` / ``faces``, not for the report)."""
    p = zone["params"]
    win = (np.asarray(zone["center"], float) * s, p["along"], p["outward"],
           [float(x) * s for x in p["half_extents_orig"]])
    args = (float(p["target_final"]), float(p["blend_final"]), GROOVE_STEP)
    try:
        b = MO.gap_stats(src_v, src_f, *win, *nb_src, *args)
        a = MO.gap_stats(out_v, out_f, *win, *nb_out, *args)
    except ValueError as e:
        die(f"gap zone {p['joint']}: {e}")
    r = lambda x: None if x is None else round(float(x), 5)  # noqa: E731
    return {"part": zone["part"], "joint": p["joint"], "neighbour": p["neighbour"], "target": p["target_final"],
            "gap_min_before": r(b["gap_min"]), "gap_p5_before": r(b["gap_p5"]),
            "gap_median_before": r(b["gap_median"]), "gap_min": r(a["gap_min"]), "gap_p5": r(a["gap_p5"]),
            "gap_median": r(a["gap_median"]), "gap_max": r(a["gap_max"]), "near_faces": a["near_faces"],
            "wall_faces": a["wall_faces"], "ligament_before": r(b["ligament"]), "ligament": r(a["ligament"]),
            "min_ligament": p["min_ligament"], "max_overhang_step": p["max_overhang_step"],
            "faces_before": b["faces"], "faces": a["faces"]}


def zone_in_print(zone: dict, pose, print_tf, k: float):
    """A window zone (assembled pose, original scale) in plate coordinates:
    (centre, along, outward, half extents in final mm). ``print_tf`` maps the
    part's raw mesh to the plate (scale ``k`` = final mm per mesh unit)."""
    P = np.asarray(print_tf, float)
    A = np.asarray(pose, float)
    c = I.apply(P @ np.linalg.inv(A), np.array([zone["center"]]))[0]
    R = (P[:3, :3] / k) @ A[:3, :3].T
    p = zone["params"]
    return c, R @ np.asarray(p["along"], float), R @ np.asarray(p["outward"], float), \
        [float(x) * k for x in p["half_extents_orig"]]


def layer_mids(tops) -> np.ndarray:
    """Slicing heights of a G-code's layers (the middle of each, from the bed)."""
    t = np.asarray(sorted(tops), float)
    return (np.r_[0.0, t[:-1]] + t) / 2


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def lip_target(zone_params: dict, sphere: dict) -> float:
    """Eye lip target (final mm) recorded in fit_plan.json: the re-profile zone's
    ``lip_target_final`` (``lip = "scaled"`` or a number in fit.toml), else the
    sphere entry's; exits if the plan records none."""
    for d in (zone_params, sphere):
        v = d.get("lip_target_final")
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    die(f"fit_plan.json: no numeric lip_target_final for joint {zone_params.get('joint')}")


def uscale(A: np.ndarray) -> float:
    sv = np.linalg.svd(A[:3, :3], compute_uv=False)
    if sv.max() - sv.min() > 1e-6 * sv.max():
        die(f"non-uniform scale {np.round(sv, 8).tolist()}")
    return float(sv.mean())


def keyed_parts(path: Path, part_map: dict, file_object: dict | None = None) -> dict:
    """{key: inspect_3mf.Part} of a 3MF, resolved through part_map.json (key ->
    mesh_id); a mismatch between the map and the file exits 1.

    file_object ({source object id: object id in this file}) is given for the sliced
    3MF, where BambuStudio has renumbered objects and meshes: the part is then the
    same volume index of the mapped object, and its name and subtype must match."""
    objs, _ = I.load_project(str(path))
    out = {}
    if file_object is not None:
        by_key = {p.key: p for o in objs for p in o.parts}
        for k, pm in part_map.items():
            oid, idx = k.split(":")
            if int(oid) not in file_object:
                die(f"{path}: no build item for object {oid} of part {k}")
            p = by_key.get(f"{file_object[int(oid)]}:{idx}")
            if p is None:
                die(f"{path}: part {k} (object {file_object[int(oid)]} in this file, volume {idx}) not found")
            if (p.name, p.subtype) != (pm["name"], pm["subtype"]):
                die(f"{path}: part {k} is '{p.name}' ({p.subtype}), part_map says '{pm['name']}' ({pm['subtype']})")
            out[k] = p
        return out
    by_mesh = {p.part_id: p for o in objs for p in o.parts}
    for k, pm in part_map.items():
        p = by_mesh.get(pm["mesh_id"])
        if p is None:
            die(f"{path}: part {k} -> mesh {pm['mesh_id']} not found")
        if p.key != k:
            die(f"{path}: mesh {pm['mesh_id']} is part {p.key}, part_map says {k}")
        out[k] = p
    return out


def gcode_labels(sliced: Path) -> dict:
    """{object_id: G-code label} from the sliced 3MF's model_settings.config."""
    import zipfile
    import xml.etree.ElementTree as ET

    with zipfile.ZipFile(sliced) as z:
        ms = ET.fromstring(z.read("Metadata/model_settings.config"))
    out = {}
    for mi in ms.iter("model_instance"):
        md = {m.get("key"): m.get("value") for m in mi.findall("metadata")}
        out[int(md["object_id"])] = int(md["identify_id"])
    return out


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job", help="models/<name>/job.toml")
    ap.add_argument("--contact", type=float, default=1.0, help="mating window (mm, original scale), as fit_plan")
    ap.add_argument("--spacing", type=float, default=0.2, help="sample spacing (mm, original scale), as fit_plan")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)

    job, name, fit = load_inputs(args.job)
    build = Path("build") / name
    paths = {k: build / v for k, v in {"plan": "fit_plan.json", "apply": "fit_apply.json", "map": "part_map.json",
                                       "rt": "retargeted.3mf", "sliced": "slice/sliced.3mf",
                                       "gcode": "slice/plate_1.gcode"}.items()}
    for k, p in paths.items():
        if not p.is_file():
            die(f"{p} not found")
    if paths["rt"].stat().st_mtime < paths["apply"].stat().st_mtime:
        die(f"{paths['rt']} is older than {paths['apply']}; re-run retarget")
    plan = json.loads(paths["plan"].read_text())
    applied = json.loads(paths["apply"].read_text())
    part_map = json.loads(paths["map"].read_text())
    poses = json.loads(Path(fit["poses"]).read_text())["poses"]
    import tomllib

    jdoc = tomllib.loads(Path(fit["joints"]).read_text())
    ptable, joints = jdoc.get("parts", {}), jdoc.get("joint", [])
    ui = "XYZ".index(fit.get("up", "+Z")[1])
    usign = 1.0 if fit.get("up", "+Z")[0] == "+" else -1.0
    rng = np.random.default_rng(args.seed)

    src = keyed_parts(Path(job["source"]), part_map)
    rt = keyed_parts(paths["rt"], part_map)
    normal = [k for k, pm in part_map.items() if pm["subtype"] == "normal_part"]

    # ---- scale as written: build item of the retargeted file / source item
    objs_rt, _ = I.load_project(str(paths["rt"]))
    objs_src, _ = I.load_project(job["source"])
    src_item = {o.id: uscale(o.build_tf) for o in objs_src}
    item_scales = {o.id: uscale(o.build_tf) / src_item[o.id] for o in objs_rt}
    s = float(np.mean(list(item_scales.values())))
    if max(item_scales.values()) - min(item_scales.values()) > 1e-9 * s:
        die(f"build items carry different scales {item_scales}")
    part_k = {k: uscale(rt[k].print_tf) for k in normal}  # final mm per mesh unit, per part
    # the scale fit_apply itself used (s x the source's part scale): the reference recomputations of fit_apply below
    # take exactly its inputs, since a gap zone's repairs are discrete and need not follow a 1e-10 change of scale
    k_apply = {k: float(plan["scale"]) * float(applied["parts"][k]["part_scale"]) if "part_scale" in applied["parts"].get(k, {})
               else part_k[k] for k in normal}
    for k in normal:
        if abs(part_k[k] / uscale(src[k].print_tf) - s) > 1e-6 * s:
            die(f"part {k}: print scale {part_k[k]} does not equal item scale {s} x source scale")
        # poses map raw mesh vertices to the assembly; a scaled component would make
        # the printed part differ in size from the posed one
        cs = uscale(rt[k].comp_tf)
        if abs(cs - 1.0) > 1e-6:
            die(f"part {k}: component transform has scale {cs:.8f}; only unscaled components are supported")
    S = np.diag([s, s, s, 1.0])
    print(f"scale written {s:.10f}  plan {plan['scale']:.10f}", file=sys.stderr)

    # ---- assembled meshes from the file
    asm: dict[str, trimesh.Trimesh] = {}
    for k in normal:
        if k in poses:
            rt[k].asm_tf = S @ np.array(poses[k])
            rt[k].asm_known = True
            asm[k] = I.make_mesh(rt[k], rt[k].asm_tf)

    idx_cache: dict[str, I.SurfaceIndex] = {}

    def sidx(k):
        if k not in idx_cache:
            idx_cache[k] = I.SurfaceIndex(asm[k], spacing=args.spacing * s)
        return idx_cache[k]

    pjoints = {(j["a"], j["b"]): j for j in plan["joints"]}
    spheres = {sp["joint"]: sp for sp in plan["spheres"]}
    zones = {z["params"]["joint"]: z for z in plan["zones"] if z["kind"] == "reprofile"}
    nm = lambda k: ptable.get(k, {}).get("name", "")  # noqa: E731
    jrows, eyes, snaps = [], [], []
    for j in joints:
        a, b = j["a"], j["b"]
        pj = pjoints.get((a, b), {})
        row = {"a": a, "b": b, "name_a": nm(a), "name_b": nm(b), "type": j["type"], "status": j["status"],
               "note": j.get("note", ""), "target": pj.get("target"), "p25": None}
        if a in asm and b in asm:
            pr = I.analyse_pair(rt[a], rt[b], asm[a], asm[b], sidx(a), sidx(b), rng,
                                args.contact * s, args.spacing * s)
            p25 = [pr[x]["gap_p25_mm"] for x in ("a_side", "b_side") if pr.get(x) and "gap_p25_mm" in pr[x]]
            row["p25"] = round(float(np.mean(p25)), 4) if p25 else None
            row["sides_p25"] = p25
            row["penetration_depth_mm"] = pr.get("penetration_depth_mm")
        else:
            row["why_unmeasured"] = "a part has no assembled pose"
        jid = f"{a}-{b}"
        if j["type"] in ("eye_socket", "snap_ball") and jid in spheres:
            sp = spheres[jid]
            c0 = np.array(sp["ball"]["center"]) * s
            c, R, rms = ball_fit(asm[a], c0, sp["ball"]["radius"] * s)
            Rp = rt[b].print_tf[:3, :3] / part_k[b]
            rot = Rp @ np.array(poses[b])[:3, :3].T  # assembled direction -> print direction
            st = socket_stats(asm[b], c, R, rot, axis=sp["socket_profile"]["axis"], rng=rng)
            base = {"joint": f"{a}–{b}", "status": j["status"], "r_ball": round(R, 4), "ball_rms": round(rms, 4),
                    **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in st.items()}}
            if j["type"] == "eye_socket":
                p = zones[jid]["params"]
                it = p["r_interior_final"] - p["r_ball_final"]
                base.update(lip_target=lip_target(p, sp), interior_target=round(it, 4),
                            overhang_target=round(it + p["overhang_extra_final"], 4))
                row["target"] = round(it, 4)  # the socket interior clearance is the eye joint's gap target
                eyes.append(base)
            else:
                base["undercut"] = base.get("lip")
                base["undercut_min"] = G.UNDERCUT_MIN
                snaps.append(base)
        if row["target"] is not None:
            row["lo"], row["hi"] = G.joint_bounds(row["target"])
        jrows.append(row)
        print(f"  joint {a}-{b} {j['type']:10} {j['status']:10} p25 {row['p25']} target {row['target']}",
              file=sys.stderr)

    # ---- height from reliably posed parts
    rel = [k for k, v in ptable.items() if v.get("pose") == "verified"]
    zs = np.concatenate([asm[k].vertices[:, ui] * usign for k in rel])
    height = {"measured": round(float(zs.max() - zs.min()), 4), "target": plan["target_height_mm"],
              "parts": rel}

    # ---- mesh validity: fit_apply.json, cross-checked against the file
    mesh = {}
    for k in normal:
        if k not in plan["parts"]:
            continue
        fa = applied["parts"].get(k, {})
        v0, v1 = src[k].verts, rt[k].verts
        faces_same = bool(np.array_equal(src[k].faces, rt[k].faces))
        same_count = v0.shape == v1.shape
        disp = np.linalg.norm(v1 - v0, axis=1) * part_k[k] if same_count else None
        fd = float(disp.max(initial=0.0)) if disp is not None else None
        in_rz = np.zeros(len(v0), bool)
        for z in plan["zones"]:
            if z["part"] != k or z["kind"] != "reprofile":
                continue
            if z["params"].get("mode") in WINDOW_MODES:
                (zr,) = FAp.zones_raw([z], poses[k])
                in_rz |= MO.groove_window(v0, zr["center"], zr["along"], zr["outward"], z["params"]["half_extents_orig"])
                continue
            c_raw = I.apply(np.linalg.inv(np.array(poses[k])), np.array([z["center"]]))[0]
            in_rz |= MO.sphere_zone_mask(v0, c_raw, z["radius"], z["params"]["tol_final"] / part_k[k],
                                         z["params"]["falloff_final"] / part_k[k]) > 0
        flipped = int(MO.flipped_faces(v0, v1, src[k].faces).sum()) if same_count and faces_same else None
        m = {"name": nm(k), "delta": plan["parts"][k]["delta"], "source": plan["parts"][k]["source"],
             "written": bool(fa.get("written")), "file_max_disp": None if fd is None else round(fd, 5),
             "file_flipped": flipped, "file_faces_same": faces_same and same_count}
        if disp is not None and in_rz.any():
            m["file_max_disp_outside_reprofile"] = round(float(disp[~in_rz].max(initial=0.0)), 5)
            m["file_max_disp_reprofile"] = round(float(disp[in_rz].max(initial=0.0)), 5)
        if "thicken" in plan["parts"][k]:
            m["thicken"] = plan["parts"][k]["thicken"]
        for f in ("max_disp", "max_disp_outside_reprofile", "max_disp_reprofile", "limit", "limit_reprofile",
                  "inverted", "topology_same", "folded_vertices", "self_overlap_samples"):
            if f in fa:
                m[f] = fa[f]
        mesh[k] = m

    def gap_nb(k, zones):  # neighbour outputs of the part's gap zones among ``zones``, in its raw frame
        out = {}
        for x in zones:
            if x["params"].get("mode") == "gap":
                nb = x["params"]["neighbour"]
                if nb not in rt or nb not in poses:
                    die(f"gap zone {x['params']['joint']}: neighbour {nb} has no mesh or no pose")
                M = np.linalg.inv(np.array(poses[k], float)) @ np.array(poses[nb], float)
                out[x["params"]["joint"]] = (I.apply(M, rt[nb].verts), rt[nb].faces)
        return out or None

    # ---- re-profiled grooves: depth and thinnest wall, and nothing moved outside the groove
    grooves = []
    for z in plan["zones"]:
        if z["params"].get("mode") != "groove":
            continue
        k = z["part"]
        M = S @ np.array(poses[k])
        g = groove_measure(z, s, I.apply(M, src[k].verts), src[k].faces, I.apply(M, rt[k].verts), rt[k].faces)
        others = [x for x in plan["zones"] if x["part"] == k and x is not z]
        g.update(name=nm(k), **groove_displacement(z, src[k].verts, src[k].faces, rt[k].verts, plan["parts"][k]["delta"],
                                                   k_apply[k], plan["policy"], FAp.zones_raw(others, poses[k]), poses[k],
                                                   gap_nb(k, others)))
        g["fill_bound"] = z["params"].get("fill_bound_final")
        grooves.append(g)
        print(f"  groove {k}: depth {g['depth_before']} -> {g['depth']} (target {g['depth_target']}, columns "
              f"{g['depth_min']}..{g['depth_max']}), thinnest wall {g['thickness_min_before']} -> {g['thickness_min']}, "
              f"wall under the floor {g['thickness_floor_before']} -> {g['thickness_floor']}, "
              f"moved outside the groove {g['outside_disp_max']} (behind it {g['back_disp_max']}), fill "
              f"{g['fill_disp_max']} (own bound {g['fill_bound']})", file=sys.stderr)

    # ---- re-seat: bed-touching parts in the source still at z = 0
    reseat = []
    for k in normal:
        z_src = float(I.apply(src[k].print_tf, src[k].verts)[:, 2].min())
        if z_src <= I.BED_TOL:
            z_rt = float(I.apply(rt[k].print_tf, rt[k].verts)[:, 2].min())
            reseat.append({"part": k, "name": nm(k), "min_z_source": round(z_src, 4), "min_z": round(z_rt, 4)})

    # ---- thin-zone extrusion coverage on the sliced job
    rt_order = json.loads((build / "retarget.json").read_text())["order"]
    sl = keyed_parts(paths["sliced"], part_map,
                     {src_id: file_id for file_id, src_id in sliced_object_ids(paths["sliced"], rt_order).items()})
    labels = gcode_labels(paths["sliced"])
    with paths["gcode"].open(errors="replace") as f:
        ext = parse_extrusions(f)
    guard = plan["policy"]["thin_guard"]
    thin = {}
    for k in normal:
        # BambuStudio re-centres an edited mesh on export and moves the component
        # transform to compensate; compare the geometry in plate coordinates.
        if sl[k].verts.shape != rt[k].verts.shape or not np.array_equal(sl[k].faces, rt[k].faces):
            die(f"part {k}: mesh in {paths['sliced']} has a different vertex / face count than {paths['rt']}")
        dev = float(np.abs(I.apply(sl[k].print_tf, sl[k].verts) - I.apply(rt[k].print_tf, rt[k].verts)).max())
        if dev > 1e-4:
            die(f"part {k}: print-pose geometry in {paths['sliced']} differs from {paths['rt']} by {dev:.2e} mm")
        pp = plan["parts"].get(k, {})
        pinned_thin = bool(pp.get("source") == "pinned" and (
            pp.get("thickness_p5_final", 1e9) < guard or "joints.toml" in pp.get("why", "")))
        lab = labels.get(sl[k].object_id)
        # source vertices live in the retargeted file's mesh frame (overrides only
        # replace coordinates), so rt's print transform places them on the plate
        tc = thin_coverage(src[k].verts, src[k].faces, sl[k].verts, sl[k].faces, rt[k].print_tf, sl[k].print_tf,
                           ext.get(lab, {}), rng=rng)
        thin[k] = {"name": nm(k), "pinned_thin": pinned_thin, "object_id": sl[k].object_id, "gcode_label": lab,
                   **tc}
        print(f"  thin {k}: {tc['n_thin']} / {tc['n_samples']} source samples < {THIN_MM} mm, coverage "
              f"{tc['coverage']}, remaining-thin coverage {tc['coverage_remaining_thin']} "
              f"({tc['n_thin_remaining']} samples), uncovered surface {tc['uncovered_surface_fraction']}"
              f"{' (pinned thin)' if pinned_thin else ''}", file=sys.stderr)

    # ---- thickened regions: thickness added, clearances, layer steps in print pose, nothing moved outside
    thickened = []
    for z in plan["zones"]:
        if z["params"].get("mode") != "thicken":
            continue
        k = z["part"]
        M = S @ np.array(poses[k])
        nbs = list(z["params"]["min_clearance"])
        for nb in nbs:
            if nb not in asm:
                die(f"thicken zone {z['params']['joint']}: neighbour {nb} has no assembled mesh")
        nb_src = {nb: (I.apply(S @ np.array(poses[nb]), src[nb].verts), src[nb].faces) for nb in nbs}
        nb_out = {nb: (asm[nb].vertices, asm[nb].faces) for nb in nbs}
        others = [x for x in plan["zones"] if x["part"] == k and x is not z]
        gnb = gap_nb(k, others)
        ref_args = (src[k].verts, src[k].faces, plan["parts"][k]["delta"], k_apply[k], plan["policy"],
                    FAp.zones_raw(others, poses[k]))
        ref, _ = FAp.apply_part(*ref_args, gnb) if gnb else FAp.apply_part(*ref_args)
        g = thicken_measure(z, s, I.apply(M, src[k].verts), src[k].faces, I.apply(M, rt[k].verts), rt[k].faces,
                            nb_src, nb_out, ref_v=I.apply(M, ref))
        g.update(name=nm(k), **groove_displacement(z, src[k].verts, src[k].faces, rt[k].verts, plan["parts"][k]["delta"],
                                                   k_apply[k], plan["policy"], FAp.zones_raw(others, poses[k]), poses[k],
                                                   gnb))
        g["fill_bound"] = z["params"].get("fill_bound_final")
        tops = list(ext.get(labels.get(sl[k].object_id), {}))
        if not tops:
            die(f"thicken zone {z['params']['joint']}: no layers of part {k} in {paths['gcode']}")
        win = zone_in_print(z, poses[k], rt[k].print_tf, part_k[k])
        hs = layer_mids(tops)
        ob = MO.overhang_steps(I.apply(rt[k].print_tf, src[k].verts), src[k].faces, *win, hs, GROOVE_STEP)
        oa = MO.overhang_steps(I.apply(rt[k].print_tf, rt[k].verts), rt[k].faces, *win, hs, GROOVE_STEP)
        g.update(overhang_step_before=round(ob["step_max"], 4), overhang_step=round(oa["step_max"], 4),
                 overhang_at_height=None if oa["at_height"] is None else round(oa["at_height"], 3),
                 overhang_pairs=oa["pairs"], layers=len(hs))
        thickened.append(g)
        print(f"  thicken {k}: added {g['added']} ({g['added_min']}..{g['added_max']}, amount {g['amount']}), "
              f"clearance " + ", ".join(f"{nb} {g['clearance_before'].get(nb)} -> {g['clearance'].get(nb)} (min {x})"
                                        for nb, x in g["min_clearance"].items())
              + f", layer step {g['overhang_step_before']} -> {g['overhang_step']} (max {g['max_overhang_step']}), "
              f"moved outside {g['outside_disp_max']} (behind {g['back_disp_max']}), fill {g['fill_disp_max']} "
              f"(bound {g['fill_bound']})", file=sys.stderr)

    # ---- gap zones: gap to the neighbour, ligament, layer steps in print pose, nothing moved outside
    gapped = []
    for z in plan["zones"]:
        if z["params"].get("mode") != "gap":
            continue
        k, nb = z["part"], z["params"]["neighbour"]
        if nb not in rt or nb not in poses:
            die(f"gap zone {z['params']['joint']}: neighbour {nb} has no mesh or no pose")
        M, Mn = S @ np.array(poses[k]), S @ np.array(poses[nb])
        g = gap_measure(z, s, I.apply(M, src[k].verts), src[k].faces, I.apply(M, rt[k].verts), rt[k].faces,
                        (I.apply(Mn, src[nb].verts), src[nb].faces), (I.apply(Mn, rt[nb].verts), rt[nb].faces))
        others = [x for x in plan["zones"] if x["part"] == k and x is not z]
        g.update(name=nm(k), **groove_displacement(z, src[k].verts, src[k].faces, rt[k].verts, plan["parts"][k]["delta"],
                                                   k_apply[k], plan["policy"], FAp.zones_raw(others, poses[k]), poses[k],
                                                   gap_nb(k, others)))
        g["fill_bound"] = z["params"].get("fill_bound_final")
        tops = sorted(ext.get(labels.get(sl[k].object_id), {}))
        if not tops:
            die(f"gap zone {z['params']['joint']}: no layers of part {k} in {paths['gcode']}")
        layer = float(np.diff(tops).max()) if len(tops) > 1 else float(tops[0])  # first layer (on the bed) excluded
        g.update(overhang_step_before=round(MO.face_overhang(I.apply(rt[k].print_tf, src[k].verts), src[k].faces,
                                                             g.pop("faces_before"), layer), 4),
                 overhang_step=round(MO.face_overhang(I.apply(rt[k].print_tf, rt[k].verts), rt[k].faces,
                                                      g.pop("faces"), layer), 4), layer=round(layer, 4))
        gapped.append(g)
        print(f"  gap {k} from {nb}: min {g['gap_min_before']} -> {g['gap_min']} (target {g['target']}), p5 "
              f"{g['gap_p5_before']} -> {g['gap_p5']}, median {g['gap_median_before']} -> {g['gap_median']}, ligament "
              f"{g['ligament_before']} -> {g['ligament']} (min {g['min_ligament']}), layer step {g['overhang_step_before']} "
              f"-> {g['overhang_step']} (max {g['max_overhang_step']}), moved outside {g['outside_disp_max']}, "
              f"displacement {g['fill_disp_max']} (bound {g['fill_bound']})", file=sys.stderr)

    vf = {"name": name, "scale": {"written": s, "plan": plan["scale"], "items": item_scales},
          "joints": jrows, "eyes": eyes, "snaps": snaps, "height": height, "mesh": mesh,
          "reseat": reseat, "thin": thin, **({"grooves": grooves} if grooves else {}),
          **({"thickened": thickened} if thickened else {}), **({"gaps": gapped} if gapped else {}),
          "conventions": {"lengths": "final mm", "source": str(paths["rt"]), "thin_plate_coords": str(paths["sliced"]),
                          "gcode": str(paths["gcode"])}}
    rows = G.evaluate_fit(vf, plan)
    vf["go"] = all(r["ok"] for r in rows if r["decides"])
    vf["rows"] = rows
    (build / "verify_fit.json").write_text(json.dumps(vf, indent=1, ensure_ascii=False))

    print(f"{'group':9} {'check':52} {'measured':>12}  expected  ok  decides")
    for r in rows:
        mv = r["measured"]
        ms = f"{mv:.4f}" if isinstance(mv, float) else str(mv)
        print(f"{r['group']:9} {r['name'][:52]:52} {ms:>12}  {r['expected']}  {'yes' if r['ok'] else 'NO'}"
              f"  {'yes' if r['decides'] else 'no'}")
    print("fit GO" if vf["go"] else "fit NO-GO")
    print(f"wrote {build / 'verify_fit.json'}", file=sys.stderr)
    return 0 if vf["go"] else 1


if __name__ == "__main__":
    sys.exit(main())
