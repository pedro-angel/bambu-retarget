# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.5", "scipy==1.18.1", "trimesh==5.2.2", "matplotlib==3.11.2", "embreex==4.4.0.post1"]
# ///
"""Apply a fit plan to the meshes: per-part retraction with thickness guard and
zone weights, then socket re-profiling. Writes mesh-local vertex overrides.

Usage::

    uv run tools/fit_apply.py models/<name>/job.toml

Reads ``build/<name>/fit_plan.json`` (written by fit_plan.py), the source 3MF,
the poses and ``fit.toml``. For every part with delta > 0 or a zone it writes
``build/<name>/vertex_overrides/<mesh_id>.npy`` (float64 N x 3, mesh-local, same
vertex order and count as the mesh in the 3MF) and summarises every part in
``build/<name>/fit_apply.json``. Mesh operations run on a merged copy (exactly
coincident vertices welded) and are written back in the original order.

Per vertex (final mm): ``delta_v = delta_part * guard(thickness) * prod(1 - zone)``
where ``guard`` is 0 below ``thin_guard + 2 delta`` (smooth over ``thin_ramp``)
and each protect / reprofile zone is a solid ball ``radius + zone_tol`` with a
``zone_falloff`` transition. Vertices on the socket sphere of a reprofile zone
(``meshops.socket_vertices`` with the socket radius) are then moved radially to
the plan's targets; other surface in the socket window keeps its scaled shape.
A reprofile zone with ``mode = "enlarge"`` (snap-ball bias) instead moves the
socket surface with its mouth (``meshops.socket_surface``) radially about the
socket centre by ``bias_final``, with the ``meshops.socket_enlarge_target``
falloff, added to the retraction. A reprofile zone with ``mode = "groove"``
(fit.toml ``[[fit.groove]]``) does not reduce the retraction; the displacement
of ``meshops.groove_fill`` (along the zone's outward axis, inside its window)
is added to it, so outside the window every vertex is where the retraction
alone puts it. A reprofile zone with ``mode = "thicken"`` (fit.toml
``[[fit.thicken]]``) works the same way with ``meshops.thicken_fill`` (the
part made thicker on its outward side). After the fills, a flip repair that
moves any vertex outside the windows stops the run, as do flipped triangles
and new edge-triangle crossings; a thicken zone's region that intersects a
declared neighbour, or comes closer to it than its ``min_clearance``, on the
final geometry of both (``thicken_clearance``), stops it too. A reprofile
zone with ``mode = "gap"`` (fit.toml ``[[fit.gap]]``) moves the part's wall
away from its neighbour's output (``meshops.gap_fill``) on the geometry the
retraction and the other fills give; parts with a gap zone are processed
last, a neighbour with a gap zone of its own stops the run, and so do a
ligament below ``min_ligament`` or a gap displacement above ``max_disp``
(``meshops.gap_stats`` on the output). Each re-profile zone holds the vertices in it
to its own ``max_disp_final`` (the smallest where zones overlap):
``REPROFILE_MAX_DISP`` for socket zones, the groove's own bound for groove
zones (owner decision 2026-12-13, see ``fit_plan.groove_zones``), amount plus
retraction limit for thicken zones; ``limit_reprofile`` reports the largest
bound of the part's zones (``REPROFILE_MAX_DISP`` without zones).
Final-mm lengths become mesh units by dividing by ``s`` and the
part's own uniform transform scale.
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inspect_3mf as I  # noqa: E402
import meshops as MO  # noqa: E402
from bambu_job import tool_version  # noqa: E402
from fit_plan import (GROOVE_STEP, REPROFILE_MAX_DISP, WINDOW_MODES, check_component_scale, load_inputs,  # noqa: E402
                      rigid_scale)


def die(msg: str):
    sys.exit(f"fit_apply: {msg}")


def apply_part(verts, faces, delta, k, fit, zones_raw, gap_nb=None):
    """Displace one part. ``k`` = final mm per mesh unit. ``zones_raw`` = zones
    with centre / axis / down_dir already in this mesh's coordinates;
    ``gap_nb`` = {gap zone joint: (vertices, faces) of its neighbour's output
    in this mesh's coordinates}. Returns (new vertices in original order,
    stats)."""
    vm, fm, inv = MO.merge_vertices(verts, faces)
    tri_vol = np.einsum("ij,ij->i", vm[fm[:, 0]], np.cross(vm[fm[:, 1]], vm[fm[:, 2]])).sum() / 6
    fo = fm if tri_vol >= 0 else fm[:, ::-1]  # outward orientation for the computation only
    nrm = MO.vertex_normals(vm, fo)
    th_final = MO.local_thickness(vm, fo) * k
    w_guard = MO.thickness_guard_weight(th_final, delta, fit["thin_guard"], fit["thin_ramp"])
    w_zone = np.ones(len(vm))
    in_reprofile = np.zeros(len(vm), bool)
    lim_rz = np.full(len(vm), np.inf)  # each re-profile zone's own bound on its vertices (smallest where they overlap)
    in_window = np.zeros(len(vm), bool)
    for z in zones_raw:
        if z["params"].get("mode") in WINDOW_MODES:  # added to the retraction, which it does not reduce
            win = MO.groove_window(vm, z["center"], z["along"], z["outward"], z["params"]["half_extents_orig"])
            in_reprofile |= win
            in_window |= win
            lim_rz[win] = np.minimum(lim_rz[win], float(z["params"]["max_disp_final"]))
            continue
        mask = MO.sphere_zone_mask(vm, z["center"], z["radius"], z["params"]["tol_final"] / k,
                                   z["params"]["falloff_final"] / k)
        w_zone *= 1.0 - mask
        if z["kind"] == "reprofile":
            in_reprofile |= mask > 0
            lim_rz[mask > 0] = np.minimum(lim_rz[mask > 0], float(z["params"].get("max_disp_final", REPROFILE_MAX_DISP)))
    field = delta * w_guard * w_zone / k
    if delta > 0:
        v1, rinfo = MO.retract(vm, fo, field, return_info=True)
    else:
        v1, rinfo = vm.copy(), {"faces_fixed": 0, "flip_rounds": 0, "capped": 0}
    socket_moved = np.zeros(len(vm), bool)
    grooves, thickened, gaps, fill = {}, {}, {}, np.zeros_like(vm)
    for z in zones_raw:
        if z["kind"] != "reprofile":
            continue
        p = z["params"]
        if p.get("mode") == "gap":  # on the geometry the retraction and the other fills give (below)
            gaps[p["joint"]] = z
            continue
        if p.get("mode") in WINDOW_MODES:
            # the groove floor / the thickened front moves along the zone's outward axis; added to the retraction
            try:
                if p["mode"] == "groove":
                    g, gi = MO.groove_fill(vm, fo, z["center"], z["along"], z["outward"], p["half_extents_orig"],
                                           p["depth_target_final"] / k, GROOVE_STEP / k)
                else:
                    g, gi = MO.thicken_fill(vm, fo, z["center"], z["along"], z["outward"], p["half_extents_orig"],
                                            p["amount_final"] / k, p["blend_final"] / k, GROOVE_STEP / k)
            except ValueError as e:
                die(f"{p['mode']} zone {p['joint']}: {e}")
            fill += g[:, None] * MO.groove_frame(z["center"], z["along"], z["outward"])[3]
            (grooves if p["mode"] == "groove" else thickened)[p["joint"]] = (z, g, gi)
            continue
        if p.get("mode") == "enlarge":
            # snap-ball bias: the socket surface with its mouth moves radially by the bias, added to the
            # retraction (zero inside radius + tol, where the surface lies unless it continues outward)
            tgt, info = MO.socket_enlarge_target(vm, fo, z["center"], z["radius"], p["bias_final"] / k,
                                                 p["surface_r_max_orig"])
            if info["cut"]:
                die(f"enlarge zone {p['joint']}: the socket surface continues beyond the zone "
                    f"(radius {p['surface_r_max_orig']} mesh units)")
            ok = np.isfinite(tgt)
            v1[ok] += MO.reprofile_socket(vm[ok], z["center"], lambda _: tgt[ok]) - vm[ok]
            socket_moved |= ok & (np.abs(tgt - np.linalg.norm(vm - z["center"], axis=1)) > 1e-12)
            continue
        if p.get("socket_r_interior_orig") is None:
            die(f"reprofile zone {p.get('joint')}: fit_plan.json has no socket_r_interior_orig (re-run fit_plan)")
        # only the socket sphere moves (meshops.socket_vertices with r_socket)
        sel = MO.socket_vertices(vm, nrm, z["center"], z["radius"], r_socket=p["socket_r_interior_orig"])
        tgt = MO.socket_target_radius(vm, z["center"], z["axis"], p["theta_rim_deg"], p["band_deg"],
                                      p["blend_deg"], p["r_interior_final"] / k, p["overhang_extra_final"] / k,
                                      z["down_dir"], p["overhang_deg"],
                                      r_band=None if p.get("r_band_final") is None else p["r_band_final"] / k)
        tgt[~sel] = np.nan
        q = vm - z["center"]
        r = np.linalg.norm(q, axis=1)
        ok = np.isfinite(tgt)
        v1[ok] = z["center"] + q[ok] * (tgt[ok] / r[ok])[:, None]
        socket_moved |= ok & (np.abs(tgt - r) > 1e-12)
    gst, tst, pst = {}, {}, {}
    if grooves or thickened or gaps:
        before_fill = MO.fix_flips(vm, v1, fo)[0]  # what the retraction (and sockets) alone give
        v1 = v1 + fill
    if gaps:
        # each gap wall moves away from its neighbour's output by what it lacks, on the geometry the retraction and
        # the other fills give (the gap is measured on what is printed)
        base = MO.fix_flips(vm, v1, fo)[0]
        v1 = base.copy()
        for jid, z in gaps.items():
            p = z["params"]
            if gap_nb is None or jid not in gap_nb:
                die(f"gap zone {jid}: no neighbour mesh")
            try:
                g, gi = MO.gap_fill(v1, fo, z["center"], z["along"], z["outward"], p["half_extents_orig"],
                                    *gap_nb[jid], p["target_final"] / k, p["blend_final"] / k)
            except ValueError as e:
                die(f"gap zone {jid}: {e}")
            v1 = v1 + g
            gaps[jid] = (z, gi)
    v2, rounds, touched = MO.fix_flips(vm, v1, fo)
    flipped = int(MO.flipped_faces(vm, v2, fo).sum())
    if grooves or thickened or gaps:
        # nothing outside the windows (nor behind their inner faces) moves: the flip repair after the fill may not
        # reach out of them
        off = np.linalg.norm(v2[~in_window] - before_fill[~in_window], axis=1).max(initial=0.0) * k
        if off > 1e-9:
            die(f"the flip repair after the window fill moved vertices outside the windows by {off:.3g} mm")
    for jid, (z, g, gi) in thickened.items():
        tst[jid] = {"moved": int((g > 0).sum()), "fill_max": round(gi["fill_max"] * k, 5),
                    "amount": z["params"]["amount_final"], "blend": z["params"]["blend_final"],
                    "stretch_from_orig": round(gi["stretch_from"], 5), "front_rays": gi["front_rays"],
                    # crossings the fills added to the retracted mesh (pairs they did not move are not counted)
                    "new_crossings": len(MO.new_crossings(before_fill, v2, fo))}
    for jid, (z, g, gi) in grooves.items():
        p = z["params"]
        after = MO.groove_profile(v2, fo, z["center"], z["along"], z["outward"], p["half_extents_orig"], GROOVE_STEP / k)
        r = lambda x: None if x is None else round(x * k, 5)  # noqa: E731
        gst[jid] = {"moved": int((g > 0).sum()), "fill_max": r(gi["fill_max"]),
                    "depth_before": r(gi["depth_before"]["median"]), "depth_target": p["depth_target_final"],
                    "depth_after": r(after["depth_median"]), "thickness_min_before": r(gi["thickness_min_before"]),
                    "thickness_min_after": r(after["thickness_min"]),
                    # crossings the fill added to the retracted mesh (pairs it did not move are not counted)
                    "new_crossings": len(MO.new_crossings(before_fill, v2, fo))}
    for jid, (z, gi) in gaps.items():
        p = z["params"]
        win = MO.groove_window(vm, z["center"], z["along"], z["outward"], p["half_extents_orig"])
        try:
            g = MO.gap_stats(v2, fo, z["center"], z["along"], z["outward"], p["half_extents_orig"], *gap_nb[jid],
                             p["target_final"] / k, p["blend_final"] / k, GROOVE_STEP / k)
        except ValueError as e:
            die(f"gap zone {jid}: {e}")
        r = lambda x: round(float(x) * k, 5)  # noqa: E731
        pst[jid] = {"neighbour": p["neighbour"], "target": p["target_final"], "blend": p["blend_final"],
                    "moved": gi["moved"], "rounds": gi["rounds"], "gap_before": r(gi["gap_before"]),
                    "gap_min": r(g["gap_min"]), "gap_p5": r(g["gap_p5"]), "gap_median": r(g["gap_median"]),
                    "gap_max": r(g["gap_max"]), "near_faces": g["near_faces"], "wall_faces": g["wall_faces"],
                    "ligament": r(g["ligament"]), "min_ligament": p["min_ligament"],
                    # the gap's own displacement: from the retracted (and otherwise filled) surface
                    "disp_max": r(np.linalg.norm(v2[win] - base[win], axis=1).max(initial=0.0)),
                    "max_disp": p["fill_bound_final"],
                    # crossings the gap added to the retracted mesh (pairs it did not move are not counted)
                    "new_crossings": len(MO.new_crossings(base, v2, fo))}
    disp = np.linalg.norm(v2 - vm, axis=1) * k
    out = v2[inv]
    limit = max(2 * delta, 0.01)
    outside = ~in_reprofile
    st = {"delta": delta, "max_disp": round(float(disp.max(initial=0)), 5),
          "max_disp_outside_reprofile": round(float(disp[outside].max(initial=0)), 5),
          "max_disp_reprofile": round(float(disp[in_reprofile].max(initial=0)), 5),
          "limit": limit, "limit_reprofile": max((float(z["params"].get("max_disp_final", REPROFILE_MAX_DISP))
                                                  for z in zones_raw if z["kind"] == "reprofile"),
                                                 default=REPROFILE_MAX_DISP),
          "limit_ok": bool(disp[outside].max(initial=0) <= limit + 1e-9
                           and (disp[in_reprofile] <= lim_rz[in_reprofile] + 1e-9).all()),
          "flipped": flipped, "inverted": flipped,
          "retract_faces_fixed": rinfo["faces_fixed"], "retract_flip_rounds": rinfo["flip_rounds"],
          "retract_capped_vertices": rinfo["capped"],
          "final_flip_fix_rounds": rounds, "final_faces_fixed": touched,
          "guarded_fraction": round(float((w_guard < 0.999).mean()), 5),
          "zone_fraction": round(float((w_zone < 0.999).mean()), 5),
          "socket_vertices_moved": int(socket_moved.sum()),
          "vertices": int(len(verts)), "merged_vertices": int(len(vm)),
          "topology_same": bool(out.shape == np.asarray(verts).shape)}
    if gst:
        st["groove"] = gst
    if tst:
        st["thicken"] = tst
    if pst:
        st["gap"] = pst
    return out, st


def thicken_clearance(zone: dict, s: float, verts, faces, others: dict) -> dict:
    """Signed clearance of a thicken zone's region to each declared neighbour
    on the final geometry: ``verts`` = the part's output vertices in the
    assembled pose at final scale, ``others`` = {key: (vertices, faces)} of
    the neighbours' outputs in the same frame (``meshops.window_clearance``,
    window = the zone's, scaled by ``s``). Exits if the region intersects a
    neighbour or comes closer than its declared ``min_clearance``.
    Returns {key: final mm}."""
    p = zone["params"]
    win = (np.asarray(zone["center"], float) * s, p["along"], p["outward"], [float(x) * s for x in p["half_extents_orig"]])
    got = MO.window_clearance(verts, faces, *win, others, GROOVE_STEP) if others else {}
    for nb, x in p["min_clearance"].items():
        if got[nb] < 0:
            die(f"thicken zone {p['joint']}: the thickened region intersects {nb} (signed distance {got[nb]:.4f} mm, "
                "final geometry)")
        if got[nb] < x - 1e-9:
            die(f"thicken zone {p['joint']}: neighbour {nb}: the thickened region comes {got[nb]:.4f} mm from it, "
                f"below its declared minimum clearance {x:g} (final mm, final geometry)")
    return {nb: round(float(x), 4) for nb, x in got.items()}


def zones_raw(zones: list, pose) -> list:
    """Plan zones (assembled pose) in the coordinates of the part's raw mesh:
    centre through the inverse pose, ``axis`` / ``down_dir`` / ``along`` /
    ``outward`` of the params through its rotation, as top-level keys."""
    Minv = np.linalg.inv(np.array(pose))
    out = []
    for z in zones:
        zz = dict(z)
        zz["center"] = I.apply(Minv, np.array([z["center"]]))[0]
        for key in ("axis", "down_dir", "along", "outward"):
            if key in z["params"]:
                zz[key] = Minv[:3, :3] @ np.array(z["params"][key])
        out.append(zz)
    return out


def thicken_part(verts, faces, th: dict, k: float):
    """Thicken a part pinned as thin (see meshops.thicken_thin). ``k`` = final
    mm per mesh unit. Returns (new vertices in original order, stats)."""
    vm, fm, inv = MO.merge_vertices(verts, faces)
    vol = np.einsum("ij,ij->i", vm[fm[:, 0]], np.cross(vm[fm[:, 1]], vm[fm[:, 2]])).sum() / 6
    fo = fm if vol >= 0 else fm[:, ::-1]
    n_s = int(min(400_000, max(50_000, 4 * len(fo))))
    # the fold loop accepts a result only if this acceptance sample set (seed 12345) is clean, among others
    v1, info = MO.thicken_thin(vm, fo, th["to"], th["max"], k=k, side=th.get("side", "both"), return_info=True,
                               final_check=(12345, n_s))
    flipped = int(MO.flipped_faces(vm, v1, fo).sum())
    # self-overlap on the mesh as written: the acceptance set (seed 12345) and an independent set (seed 777)
    # created by thickening (random area samples plus four fixed points per face)
    zone = MO.input_defect_zone(vm, fo)  # source self-crossings / shut creases and 2 rings: rays not classifiable
    overlap, n_samples = MO.overlap_samples(v1, fo, n=n_s, seed=12345, reference=vm, per_face=True, exclude=zone)
    overlap_alt, _ = MO.overlap_samples(v1, fo, n=n_s, seed=777, reference=vm, exclude=zone)
    overlap_src, _ = MO.overlap_samples(vm, fo, n=n_s, seed=12345, per_face=True)  # defects already in the source mesh
    t0 = info["thickness_before"]
    t1 = info["thickness_after"]
    a0, a1 = MO.vertex_areas(vm, fo), MO.vertex_areas(v1, fo)
    disp = np.linalg.norm(v1 - vm, axis=1) * k
    out = v1[inv]
    limit = float(th["max"])
    st = {"delta": 0.0, "thicken": th, "max_disp": round(float(disp.max(initial=0)), 5),
          "max_disp_outside_reprofile": round(float(disp.max(initial=0)), 5), "max_disp_reprofile": 0.0,
          "limit": limit, "limit_reprofile": REPROFILE_MAX_DISP, "limit_ok": bool(disp.max(initial=0) <= limit + 1e-9),
          "thickened_fraction": round(info["thickened_fraction"], 5),
          "growth_reduced_vertices": info["clearance_limited"],
          "fold_rounds": info["fold_rounds"], "folded_vertices": info["folded_vertices"],
          "self_overlap_samples": overlap, "self_overlap_samples_total": n_samples,
          "self_overlap_samples_independent_seed": overlap_alt,
          "self_overlap_method": "surface samples (random + 4 fixed per face), inward face-normal ray, hits must alternate exit/entry; "
                                 "counted only where the same sample is clean on the source mesh, a flagged ray must fail on most of 4 "
                                 "sideways re-casts, faces in the source's defect zone (self-crossings, shut creases, "
                                 "2 rings) are not sampled",
          "defect_zone_vertex_fraction": round(float(zone.mean()), 4),
          "new_crossings": len(MO.new_crossings(vm, v1, fo)), "input_crossings": info["input_crossings"],
          "self_overlap_samples_source_mesh": overlap_src,
          "side": info["side"], "bore_side_max_disp": round(info["bore_side_max_disp"], 6),
          "bore_side_max_abs_disp": round(info["bore_side_max_abs_disp"], 6),
          "bore_axis": info["bore_axis"], "bore_point": info["bore_point"],
          "thickness_p1_before": round(MO.weighted_percentile(t0, a0, 1), 4),
          "thickness_p5_before": round(MO.weighted_percentile(t0, a0, 5), 4),
          "thickness_p1_after": round(MO.weighted_percentile(t1, a1, 1), 4),
          "thickness_p5_after": round(MO.weighted_percentile(t1, a1, 5), 4),
          "thickness_min_after": round(float(t1[np.isfinite(t1)].min()), 4),
          "flipped": flipped, "inverted": flipped, "retract_faces_fixed": info["faces_fixed"],
          "retract_flip_rounds": info["flip_rounds"], "guarded_fraction": 0.0,
          "vertices": int(len(verts)), "merged_vertices": int(len(vm)),
          "topology_same": bool(out.shape == np.asarray(verts).shape)}
    return out, st


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job", help="models/<name>/job.toml")
    args = ap.parse_args(argv)
    job, name, fit = load_inputs(args.job)
    build = Path("build") / name
    plan_path = build / "fit_plan.json"
    if not plan_path.exists():
        die(f"{plan_path} not found (run fit_plan.py first)")
    plan = json.loads(plan_path.read_text())
    s = float(plan["scale"])
    objs, _ = I.load_project(job["source"])
    allparts = {p.key: p for o in objs for p in o.parts}
    poses = json.loads(Path(fit["poses"]).read_text())["poses"]
    for key in plan["parts"]:
        if key not in allparts:
            die(f"fit_plan.json: unknown part key {key!r}")
        if allparts[key].subtype != "normal_part":
            die(f"fit_plan.json: part {key!r} is a {allparts[key].subtype}; never displaced")

    odir = build / "vertex_overrides"
    odir.mkdir(parents=True, exist_ok=True)
    for old in odir.glob("*.npy"):  # files written by an earlier run of this tool
        old.unlink()
    report = {"scale": s, "parts": {}}
    gap_parts = {z["part"] for z in plan["zones"] if z["params"].get("mode") == "gap"}
    for z in (z for z in plan["zones"] if z["params"].get("mode") == "gap"):
        nb = z["params"]["neighbour"]
        if nb in gap_parts:
            die(f"gap zone {z['params']['joint']}: its neighbour {nb} has a gap zone of its own (chained gaps)")
        if nb not in allparts or nb not in poses or z["part"] not in poses:
            die(f"gap zone {z['params']['joint']}: part or neighbour without mesh or pose")
    order = [k for k in plan["parts"] if k not in gap_parts] + [k for k in plan["parts"] if k in gap_parts]
    for key in order:  # parts with a gap zone last: they read their neighbour's output
        pp = plan["parts"][key]
        delta = float(pp["delta"])
        zones = [z for z in plan["zones"] if z["part"] == key]
        p = allparts[key]
        if "thicken" in pp or delta > 0 or zones:
            check_component_scale(key, p.comp_tf)
        if "thicken" in pp:
            if delta > 0 or zones:
                die(f"part {key}: thicken is only for parts pinned thin (delta 0, no zones)")
            p = allparts[key]
            k = s * rigid_scale(p.print_tf, f"part {key}")
            out, st = thicken_part(p.verts, p.faces, pp["thicken"], k)
            if out.shape != p.verts.shape:
                die(f"part {key}: override has {len(out)} vertices, mesh has {len(p.verts)}")
            if st["inverted"]:
                die(f"part {key}: {st['inverted']} flipped triangles remain")
            if st["folded_vertices"] or st["self_overlap_samples"]:
                die(f"part {key}: thickening left {st['folded_vertices']} folded vertices and "
                    f"{st['self_overlap_samples']} self-overlap samples")
            np.save(odir / f"{p.part_id}.npy", out.astype(np.float64))
            st.update(written=True, mesh_id=p.part_id, source=pp["source"], part_scale=k / s)
            report["parts"][key] = st
            print(f"  {key:5} mesh {p.part_id:3} thicken to {pp['thicken']['to']} max {pp['thicken']['max']}: "
                  f"max_disp {st['max_disp']:.4f} thickened {st['thickened_fraction']:.4f} p1/p5 "
                  f"{st['thickness_p1_before']:.3f}/{st['thickness_p5_before']:.3f} -> "
                  f"{st['thickness_p1_after']:.3f}/{st['thickness_p5_after']:.3f} flipped {st['inverted']} "
                  f"folded {st['folded_vertices']} overlap {st['self_overlap_samples']} bore {st['bore_side_max_disp']:.4f}")
            continue
        if delta <= 0 and not zones:
            report["parts"][key] = {"delta": 0.0, "written": False, "source": pp["source"]}
            continue
        ps = rigid_scale(p.print_tf, f"part {key}")
        k = s * ps
        zr = []
        if zones:
            if key not in poses:
                die(f"part {key} has zones but no pose")
            zr = zones_raw(zones, poses[key])
        gnb = None
        if key in gap_parts:
            gnb = {}
            for z in zones:
                if z["params"].get("mode") != "gap":
                    continue
                nb = z["params"]["neighbour"]
                nv = np.load(odir / f"{allparts[nb].part_id}.npy") if report["parts"].get(nb, {}).get("written") \
                    else allparts[nb].verts
                M = np.linalg.inv(np.array(poses[key], float)) @ np.array(poses[nb], float)
                gnb[z["params"]["joint"]] = (I.apply(M, nv), allparts[nb].faces)
        out, st = apply_part(p.verts, p.faces, delta, k, fit, zr, gnb) if gnb else \
            apply_part(p.verts, p.faces, delta, k, fit, zr)
        if out.shape != p.verts.shape:
            die(f"part {key}: override has {len(out)} vertices, mesh has {len(p.verts)}")
        if st["flipped"]:
            die(f"part {key}: {st['flipped']} flipped triangles remain")
        for mode in WINDOW_MODES:
            for jid, g in st.get(mode, {}).items():
                if g["new_crossings"]:
                    die(f"part {key}: {mode} zone {jid} left {g['new_crossings']} new edge-triangle crossings")
        for jid, g in st.get("gap", {}).items():
            if g["ligament"] < g["min_ligament"] - 1e-9:
                die(f"part {key}: gap zone {jid}: ligament {g['ligament']:.4f} mm, below its min_ligament "
                    f"{g['min_ligament']:g}")
            if g["disp_max"] > g["max_disp"] + 1e-9:
                die(f"part {key}: gap zone {jid}: displacement {g['disp_max']:.4f} mm, above its max_disp "
                    f"{g['max_disp']:g}")
        np.save(odir / f"{p.part_id}.npy", out.astype(np.float64))
        st.update(written=True, mesh_id=p.part_id, source=pp["source"], part_scale=ps)
        report["parts"][key] = st
        print(f"  {key:5} mesh {p.part_id:3} delta {delta:.4f} max_disp {st['max_disp']:.4f} "
              f"(limit {st['limit']:.3f}, reprofile {st['max_disp_reprofile']:.4f}) flipped {st['flipped']} "
              f"guarded {st['guarded_fraction']:.4f} zone {st['zone_fraction']:.4f} socket {st['socket_vertices_moved']}")
        for jid, g in st.get("groove", {}).items():
            print(f"        {jid}: depth {g['depth_before']} -> {g['depth_after']} (target {g['depth_target']}), thinnest "
                  f"wall {g['thickness_min_before']} -> {g['thickness_min_after']}, fill max {g['fill_max']}, "
                  f"{g['moved']} vertices, new crossings {g['new_crossings']}")
        for jid, g in st.get("thicken", {}).items():
            print(f"        {jid}: {g['amount']} mm outward (blend {g['blend']}), fill max {g['fill_max']}, "
                  f"{g['moved']} vertices, new crossings {g['new_crossings']}")
        for jid, g in st.get("gap", {}).items():
            print(f"        {jid}: gap {g['gap_before']} -> min {g['gap_min']} p5 {g['gap_p5']} median {g['gap_median']} "
                  f"(target {g['target']}), displacement {g['disp_max']} (max {g['max_disp']}), ligament "
                  f"{g['ligament']} (min {g['min_ligament']}), {g['moved']} vertices, new crossings {g['new_crossings']}")
    for z in (z for z in plan["zones"] if z["params"].get("mode") == "thicken"):
        S = np.diag([s, s, s, 1.0])

        def final(key):  # output vertices (or the source's where none is written), assembled pose, final mm
            v = np.load(odir / f"{allparts[key].part_id}.npy") if report["parts"].get(key, {}).get("written") \
                else allparts[key].verts
            return I.apply(S @ np.array(poses[key], float), v), allparts[key].faces
        for nb in z["params"]["min_clearance"]:
            if nb not in allparts or nb not in poses:
                die(f"thicken zone {z['params']['joint']}: neighbour {nb} has no mesh or no pose")
        got = thicken_clearance(z, s, *final(z["part"]), {nb: final(nb) for nb in z["params"]["min_clearance"]})
        report["parts"][z["part"]]["thicken"][z["params"]["joint"]]["clearance_final"] = got
        print(f"        {z['params']['joint']}: clearance " + ", ".join(
            f"{nb} {x} (min {z['params']['min_clearance'][nb]})" for nb, x in got.items()))
    report["tool_version"] = tool_version()
    (build / "fit_apply.json").write_text(json.dumps(report, indent=1))
    bad = [k for k, v in report["parts"].items() if v.get("written") and not v["limit_ok"]]
    if bad:
        print(f"displacement limit exceeded: {bad}", file=sys.stderr)
        return 1
    print(f"wrote {build / 'fit_apply.json'} and {sum(v.get('written', False) for v in report['parts'].values())} overrides",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
