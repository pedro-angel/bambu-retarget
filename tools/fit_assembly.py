# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.5", "scipy==1.18.1", "trimesh==5.2.2", "matplotlib==3.11.2"]
# ///
"""Reconstruct an assembled pose by contact fitting, for 3MF projects whose
stored assembly is missing or incoherent.

Parts are placed one at a time, in plan order, against the union of the parts
already placed. Each step inserts the moving part along a direction (e.g. drop
along -Z, push along +Y) from a guessed position: for every lateral offset (and
optional rotation about the insertion axis) on a coarse grid, the deepest
insertion that keeps interpenetration below a threshold is found by bisection;
the candidate with the largest contact area wins and is refined by a pattern
search over translation. Distances use point-to-plane distance to dense
surface samples of the placed parts (KD-tree), so no watertightness is needed.

Plan file (JSON)::

    {"steps": [
      {"part": "24:3", "fixed": true, "rot": "raw", "place": "bottom_at_origin"},
      {"part": "16:1", "rot": "raw", "dir": [0,0,-1], "guess": [0,0,40],
       "lateral": 6, "back": 40, "rot_search": [-20, 20, 5], "against": ["24:3"]}
    ]}

* ``part``: ``"<object id>:<volume index>"`` as reported by inspect_3mf.py.
* ``rot``: ``"raw"`` (mesh file frame), ``"asm"`` (rotation of the stored
  assemble transform) or a 3x3 matrix / ``{"axis": [..], "deg": a}`` applied
  to the raw frame.
* ``matrix``: a 4x4 raw->assembled pose to use as is (no fitting).
* ``guess``: assembled-pose position of the part's raw-bbox centre to start from.
* ``against``: keys of placed parts to fit against (default: all placed).
* ``rot_search`` ([min,max,step] deg about the insertion axis) and ``rot_grid``
  (extra axes, ``[{"axis": [1,0,0], "range": [-10,10,2]}]``) add a rotation
  grid to the insertion search.
* ``mode: "sphere"`` instead matches a ball/socket: ``a_feature``/``b_feature``
  give ``convex``, radius range ``r`` and an optional raw-frame ``region``;
  ``orient: [[range, step], ...]`` then searches the rotation about the centre.

Output: ``{"poses": {key: 4x4 raw->assembled matrix}, "steps": [...diagnostics]}``
which ``inspect_3mf.py --poses`` accepts.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inspect_3mf as I  # noqa: E402

PEN_TOL = 0.08  # mm of interpenetration ignored (mesh noise / press fits)
CONTACT = 0.4  # mm: surface closer than this counts as contact
PEN_W = 30.0  # penalty weight (mm^2 of contact per mm^3 of penetration)


class Field:
    """Signed point-to-plane distance to the union of placed meshes."""

    def __init__(self, meshes, spacing=0.15, seed=0):
        rng = np.random.default_rng(seed)
        pts, nrm = [], []
        for m in meshes:
            n = int(max(20_000, m.area / spacing**2))
            p, fi = I.sample_surface(m, n, rng)
            pts.append(p)
            nrm.append(m.face_normals[fi])
        self.pts, self.nrm = np.vstack(pts), np.vstack(nrm)
        self.tree = cKDTree(self.pts)

    def sdf(self, q, k: int = 8):
        """Signed distance (positive outside). Magnitude: point-to-plane distance
        to the nearest sample near the surface, Euclidean further away. Sign: a
        distance-weighted vote of the k nearest samples' half-spaces, which keeps
        points just outside convex edges from reading as inside."""
        dist, i = self.tree.query(q, k=k, distance_upper_bound=5.0)
        out = np.full(len(q), 5.0)
        ok = np.isfinite(dist[:, 0])
        d, ii = dist[ok], i[ok]
        valid = np.isfinite(d)
        ii = np.where(valid, ii, ii[:, :1])
        v = q[ok][:, None, :] - self.pts[ii]
        pp = np.einsum("mkc,mkc->mk", v, self.nrm[ii])
        wgt = np.where(valid, 1.0 / (d + 0.05), 0.0)
        sgn = np.where((wgt * np.sign(pp)).sum(1) >= 0, 1.0, -1.0)
        mag = np.where(d[:, 0] < 0.6, np.abs(pp[:, 0]), d[:, 0])
        out[ok] = sgn * mag
        return out


def rot_from_spec(spec, part: I.Part) -> np.ndarray:
    if spec in (None, "raw"):
        return np.eye(3)
    if spec == "asm":
        r = part.asm_tf[:3, :3]
        return r / np.cbrt(np.linalg.det(r))
    if isinstance(spec, dict):
        rots = spec if "seq" not in spec else None
        if rots is not None:
            return Rotation.from_rotvec(np.radians(spec["deg"]) * I.unit(np.array(spec["axis"], float))).as_matrix()
        out = np.eye(3)
        for s in spec["seq"]:
            out = Rotation.from_rotvec(np.radians(s["deg"]) * I.unit(np.array(s["axis"], float))).as_matrix() @ out
        return out
    return np.array(spec, float)


def score(field, a_pts, w, R, t):
    d = field.sdf(a_pts @ R.T + t)
    pen = float((w * np.clip(-d - PEN_TOL, 0, 3)).sum())
    contact = float((w * ((d >= -PEN_TOL) & (d <= CONTACT))).sum())
    return contact - PEN_W * pen, contact, pen


def _rot_candidates(u, rot_search, rot_grid):
    """Yield (label, R) for the rotation grid: about the insertion axis u
    (rot_search=[min,max,step] deg) times optional extra axes
    (rot_grid=[{"axis": [..], "range": [min,max,step]}, ...])."""
    axes = [(u, rot_search)] if rot_search else [(u, [0, 0, 1])]
    for g in rot_grid or []:
        axes.append((I.unit(np.array(g["axis"], float)), g["range"]))
    grids = [np.arange(r[0], r[1] + 1e-9, r[2]) for _, r in axes]
    for combo in np.array(np.meshgrid(*grids, indexing="ij")).reshape(len(axes), -1).T:
        R = np.eye(3)
        for (ax, _), ang in zip(axes, combo):
            R = Rotation.from_rotvec(np.radians(ang) * ax).as_matrix() @ R
        yield combo.tolist(), R


def fit_step(field, a_pts, w, R0, guess, u, lateral, lat_step, back, rot_search, pen_thr, rot_grid=None):
    u = I.unit(np.asarray(u, float))
    e1 = I.unit(np.cross(u, [1, 0, 0] if abs(u[0]) < 0.9 else [0, 1, 0]))
    e2 = np.cross(u, e1)
    best = None
    offs = np.arange(-lateral, lateral + 1e-9, lat_step)
    for ang, Rr in _rot_candidates(u, rot_search, rot_grid):
        R = Rr @ R0
        for a in offs:
            for b in offs:
                base = np.asarray(guess, float) + a * e1 + b * e2
                # coarse scan along u, then bisection on the first penetrating step
                lo, prev = -back, None
                s = -back
                hit = None
                while s <= back:
                    _, c, p = score(field, a_pts, w, R, base + s * u)
                    if p > pen_thr:
                        hit = s
                        break
                    prev = s
                    s += 1.0
                if prev is None:
                    continue
                if hit is None:
                    depth = prev
                else:
                    lo, hi = prev, hit
                    for _ in range(8):
                        mid = (lo + hi) / 2
                        if score(field, a_pts, w, R, base + mid * u)[2] > pen_thr:
                            hi = mid
                        else:
                            lo = mid
                    depth = lo
                sc, c, p = score(field, a_pts, w, R, base + depth * u)
                if best is None or sc > best[0]:
                    best = (sc, c, p, R, base + depth * u, ang, hit is not None)
    if best is None:
        raise RuntimeError("no non-penetrating start position; increase 'back'")
    sc, c, p, R, t, ang, seated = best
    # pattern search refinement over translation
    step = max(lat_step / 2, 0.5)
    dirs = np.vstack([np.eye(3), -np.eye(3)])
    while step >= 0.02:
        improved = True
        while improved:
            improved = False
            for dv in dirs:
                cand = t + dv * step
                s2 = score(field, a_pts, w, R, cand)
                if s2[0] > sc + 1e-6:
                    sc, c, p, t = s2[0], s2[1], s2[2], cand
                    improved = True
        step /= 2
    return {"R": R, "t": t, "score": sc, "contact_mm2": c, "pen_mm3": p, "rot_deg": ang, "seated": seated}


def _jsonable(v):
    if isinstance(v, np.ndarray):
        return np.round(v, 4).tolist()
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    return v


def find_sphere(mesh: trimesh.Trimesh, convex: bool, r_range, region=None, rng=None) -> dict:
    """Locate a spherical patch (ball if convex, socket if concave) by a Hough
    vote of surface samples along their normals, then refine by least squares.

    ``region`` = [[xmin,ymin,zmin],[xmax,ymax,zmax]] restricts the samples
    (coordinates of ``mesh``)."""
    rng = rng or np.random.default_rng(0)
    pts, fi = I.sample_surface(mesh, int(min(2_000_000, mesh.area / 0.04)), rng)
    nrm = mesh.face_normals[fi]
    if region is not None:
        sel = np.all((pts > np.array(region[0])) & (pts < np.array(region[1])), axis=1)
        pts, nrm = pts[sel], nrm[sel]
    best = None
    for r in np.arange(r_range[0], r_range[1] + 1e-9, 0.25):
        c = pts - r * nrm if convex else pts + r * nrm
        tree = cKDTree(c)
        probe = c[:: max(1, len(c) // 20000)]
        cnt = np.array([len(x) for x in tree.query_ball_point(probe, 0.2)])
        j = int(cnt.argmax())
        support = cnt[j] * 0.04 / (4 * np.pi * r * r)  # fraction of a full sphere
        if best is None or support > best[0]:
            best = (support, r, probe[j])
    support, r, c0 = best
    # least-squares refinement on samples whose voted centre is near c0
    cv = pts - r * nrm if convex else pts + r * nrm
    sel = np.linalg.norm(cv - c0, axis=1) < 0.6
    q = pts[sel]
    A = np.c_[2 * q, np.ones(len(q))]
    sol, *_ = np.linalg.lstsq(A, (q**2).sum(1), rcond=None)
    c = sol[:3]
    rad = math.sqrt(sol[3] + c @ c)
    rms = float(np.sqrt(np.mean((np.linalg.norm(q - c, axis=1) - rad) ** 2)))
    return {"center": c, "radius": rad, "rms": rms, "n": int(sel.sum()), "support": float(support)}


def orient_about(field, a_pts, w, R0, center_raw, center_world, rng_deg, step_deg):
    """Grid search of rotations (rotation vectors within +-rng_deg) about a fixed
    joint centre, maximising contact minus penetration penalty."""
    g = np.radians(np.arange(-rng_deg, rng_deg + 1e-9, step_deg))
    best = None
    for rx in g:
        for ry in g:
            for rz in g:
                R = Rotation.from_rotvec([rx, ry, rz]).as_matrix() @ R0
                t = center_world - R @ center_raw
                sc = score(field, a_pts, w, R, t)
                if best is None or sc[0] > best[0][0]:
                    best = (sc, R, t)
    return best


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", type=int, default=6000, help="moving-part surface samples per step")
    ap.add_argument("--pen-thr", type=float, default=0.3, help="mm^3 of penetration that stops an insertion")
    args = ap.parse_args(argv)
    objs, _ = I.load_project(args.file)
    parts = {p.key: p for o in objs for p in o.parts}
    plan = json.loads(Path(args.plan).read_text())
    rng = np.random.default_rng(0)
    poses: dict[str, np.ndarray] = {}
    meshes: dict[str, trimesh.Trimesh] = {}
    diags = []
    for st in plan["steps"]:
        p = parts[st["part"]]
        R0 = rot_from_spec(st.get("rot"), p)
        raw = trimesh.Trimesh(p.verts, p.faces, process=True)
        if "matrix" in st:  # pose given explicitly (e.g. carried over from an earlier run)
            Mx = np.array(st["matrix"], float)
            res = {"R": Mx[:3, :3], "t": Mx[:3, 3], "fixed": True, "given": True}
        elif st.get("fixed"):
            v = raw.vertices @ R0.T
            t = np.zeros(3)
            if st.get("place") == "bottom_at_origin":
                lo, hi = v.min(0), v.max(0)
                t = -np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
            elif "t" in st:
                t = np.array(st["t"], float)
            res = {"R": R0, "t": t, "fixed": True}
        elif st.get("mode") == "sphere":
            # ball-and-socket: put the centre of A's spherical feature on B's.
            fa, fb = st["a_feature"], st["b_feature"]
            sa = find_sphere(raw, fa["convex"], fa["r"], fa.get("region"))
            bkey = fb["part"]
            braw = trimesh.Trimesh(parts[bkey].verts, parts[bkey].faces, process=True)
            sb = find_sphere(braw, fb["convex"], fb["r"], fb.get("region"))
            cb = I.apply(poses[bkey], sb["center"][None])[0]
            t = cb - R0 @ sa["center"]
            res = {"R": R0, "t": t, "a_sphere": {k: v for k, v in sa.items()}, "b_sphere": sb,
                   "b_center_world": cb}
            if st.get("orient"):
                against = st.get("against") or list(meshes)
                field = Field([meshes[k] for k in against])
                pts, _ = I.sample_surface(raw, args.samples, rng)
                w = np.full(len(pts), raw.area / len(pts))
                R = R0
                for rng_deg, step in st["orient"]:
                    sc, R, t = orient_about(field, pts, w, R, sa["center"], cb, rng_deg, step)
                res.update(R=R, t=t, score=sc[0], contact_mm2=sc[1], pen_mm3=sc[2],
                           rotvec_deg=np.degrees(Rotation.from_matrix(R @ R0.T).as_rotvec()))
        else:
            against = st.get("against") or list(meshes)
            field = Field([meshes[k] for k in against])
            pts, _ = I.sample_surface(raw, args.samples, rng)
            w = np.full(len(pts), raw.area / len(pts))
            res = fit_step(field, pts, w, R0, st["guess"], st.get("dir", [0, 0, -1]), st.get("lateral", 4.0),
                           st.get("lat_step", 1.0), st.get("back", 20.0), st.get("rot_search"), args.pen_thr,
                           st.get("rot_grid"))
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = res["R"], res["t"]
        poses[p.key] = M
        meshes[p.key] = trimesh.Trimesh(I.apply(M, raw.vertices), raw.faces, process=False)
        d = {"part": p.key, "name": p.name, **{k: _jsonable(v) for k, v in res.items() if k != "R"}}
        d["bbox"] = I.bbox_dict(meshes[p.key].vertices)
        diags.append(d)
        print(json.dumps({k: d[k] for k in d if k != "bbox"}), file=sys.stderr)
    Path(args.out).write_text(json.dumps({"poses": {k: v.tolist() for k, v in poses.items()}, "steps": diags},
                                         indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
