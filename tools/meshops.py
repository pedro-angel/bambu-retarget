# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.5", "scipy==1.18.1", "trimesh==5.2.2", "embreex==4.4.0.post1"]
# ///
"""Pure mesh operations for fit adjustment of multi-part prints.

Every function takes and returns plain arrays (vertices N x 3 float, faces
M x 3 int) and has no file or model knowledge. Units are whatever the caller
uses; callers convert final millimetres to mesh units before calling.

* ``retract``        - move each vertex inwards so that every adjacent face
                       plane retreats by the vertex's delta (least squares over
                       the adjacent face planes, ``|d| <= 2 delta``), then undo
                       displacement at flipped faces by iterative halving.
* ``local_thickness`` - per-vertex wall thickness along the inward normal (ray).
* ``sphere_zone_mask`` - 1 inside a solid ball (radius + tol), smooth falloff
                       to 0 over ``falloff`` beyond it.
* ``socket_target_radius`` / ``reprofile_socket`` - radial re-profiling of a
                       spherical socket with an untouched mouth band.
* ``socket_surface`` / ``socket_enlarge_target`` - a socket's concave surface
                       with its mouth, and its radial enlargement with a
                       falloff over the edge-path distance.
* ``groove_profile`` / ``groove_fill`` - depth and wall thickness of a groove
                       in a declared window, and the displacement along the
                       window's outward axis that makes it shallower.
* ``thicken_fill``   - displacement along the same window's outward axis that
                       makes a part thicker on its visible side (ramp along
                       the window, walls stretched behind the front);
                       ``window_clearance`` / ``overhang_steps`` measure the
                       region against neighbours and layer by layer.
* ``solve_deltas``   - bounded least squares for per-part retraction.
"""

from __future__ import annotations

import numpy as np

# --------------------------------------------------------------------------
# basics
# --------------------------------------------------------------------------


def merge_vertices(vertices: np.ndarray, faces: np.ndarray):
    """Merge exactly coincident vertices. Returns (v_merged, f_merged, inverse)
    with ``v_merged[inverse] == vertices``."""
    vu, inv = np.unique(np.asarray(vertices, float), axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    return vu, inv[np.asarray(faces)], inv


def face_normals(vertices: np.ndarray, faces: np.ndarray):
    """(unit normals, areas) per face; degenerate faces get a zero normal."""
    tri = vertices[faces]
    cr = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(cr, axis=1)
    n = cr / np.where(ln == 0, 1, ln)[:, None]
    return n, ln / 2


def vertex_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    n, a = face_normals(vertices, faces)
    vn = np.zeros_like(vertices, dtype=float)
    for k in range(3):
        np.add.at(vn, faces[:, k], n * a[:, None])
    ln = np.linalg.norm(vn, axis=1)
    return vn / np.where(ln == 0, 1, ln)[:, None]


def vertex_areas(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    _, a = face_normals(vertices, faces)
    va = np.zeros(len(vertices))
    for k in range(3):
        np.add.at(va, faces[:, k], a / 3)
    return va


def smoothstep(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def flipped_faces(v0: np.ndarray, v1: np.ndarray, faces: np.ndarray, min_cos: float = 0.0) -> np.ndarray:
    """Boolean per face: the displaced triangle's normal is reversed (or the
    triangle collapsed) relative to the original; with ``min_cos`` > 0 also a
    triangle whose normal turned so far that its cosine to the original is
    below ``min_cos``."""
    n0, a0 = face_normals(v0, faces)
    tri = v1[faces]
    cr = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(cr, axis=1)
    c = (cr * n0).sum(1)
    return ((c <= 0) | (c < min_cos * ln)) & (a0 > 0)


def fix_flips(v0: np.ndarray, v1: np.ndarray, faces: np.ndarray, max_iter: int = 40, smooth_iter: int = 30,
              locked=None, min_cos: float = 0.0):
    """Remove flipped faces from a displacement field.

    First up to ``smooth_iter`` rounds of local averaging: each vertex of a
    flipped face takes the mean displacement of the vertices of its flipped
    faces (a face whose vertices share one displacement cannot flip, and the
    average keeps the retreat of the surrounding planes). Remaining flips: the
    displacement of their vertices is halved per round; after ``max_iter``
    halvings the rest are reset to ``v0``. ``smooth_iter = 0`` gives pure
    halving. Vertices in ``locked`` keep their displacement during the
    averaging (they are still halved). Returns (vertices, rounds, faces_touched)."""
    d = np.array(v1 - v0, float)
    free = np.ones(len(d), bool) if locked is None else ~np.asarray(locked, bool)
    touched = np.zeros(len(faces), bool)
    rounds = 0
    for _ in range(smooth_iter):
        bad = flipped_faces(v0, v0 + d, faces, min_cos)
        if not bad.any():
            return v0 + d, rounds, int(touched.sum())
        touched |= bad
        rounds += 1
        fb = faces[bad]
        acc = np.zeros_like(d)
        cnt = np.zeros(len(d))
        mean_f = d[fb].mean(1)
        for k in range(3):
            np.add.at(acc, fb[:, k], mean_f)
            np.add.at(cnt, fb[:, k], 1)
        idx = (cnt > 0) & free
        d[idx] = acc[idx] / cnt[idx, None]
    for it in range(max_iter + 1):
        bad = flipped_faces(v0, v0 + d, faces, min_cos)
        if not bad.any():
            return v0 + d, rounds, int(touched.sum())
        touched |= bad
        rounds += 1
        idx = np.unique(faces[bad])
        d[idx] *= 0.0 if it == max_iter else 0.5
    return v0 + d, rounds, int(touched.sum())


# --------------------------------------------------------------------------
# retraction
# --------------------------------------------------------------------------


def retract(vertices, faces, delta_field, max_factor: float = 2.0, return_info: bool = False, cap_abs=None,
            face_weight=None, locked=None, min_cos: float = 0.0):
    """Retract a closed, outward-oriented surface by a per-vertex distance.

    For each vertex the displacement ``d`` minimises
    ``sum_f a_f (n_f . d + delta_v)^2`` over its adjacent faces (minimum-norm
    solution for rank-deficient cases), so flat regions move ``-delta n``, edges
    and corners move so that every adjacent face plane retreats by ``delta``.
    ``|d|`` is capped at ``max_factor * delta`` (and ``cap_abs``); flipped
    faces are fixed by ``fix_flips``. ``face_weight`` (per face, default 1)
    scales each face's equation: ``n_f . d = -delta_v * face_weight_f``, so a
    face with weight 0 keeps its plane (its vertices may only slide in it).
    """
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    dl = np.broadcast_to(np.asarray(delta_field, float), (len(v),)).copy()
    n, a = face_normals(v, f)
    M = np.zeros((len(v), 3, 3))
    b = np.zeros((len(v), 3))
    nn = np.einsum("fi,fj->fij", n, n) * a[:, None, None]
    for k in range(3):
        np.add.at(M, f[:, k], nn)
        np.add.at(b, f[:, k], n * (a if face_weight is None else a * np.asarray(face_weight, float))[:, None])
    w, U = np.linalg.eigh(M)  # ascending
    wmax = np.maximum(w[:, -1:], 1e-300)
    inv = np.where(w > 1e-3 * wmax, 1.0 / np.where(w == 0, 1, w), 0.0)
    # pinv(M) b = U diag(inv) U^T b
    proj = np.einsum("nji,nj->ni", U, b) * inv
    d = -dl[:, None] * np.einsum("nij,nj->ni", U, proj)
    ln = np.linalg.norm(d, axis=1)
    cap = max_factor * np.abs(dl)
    if cap_abs is not None:
        cap = np.minimum(cap, cap_abs)
    over = ln > cap
    d[over] *= (cap[over] / ln[over])[:, None]
    out, rounds, touched = fix_flips(v, v + d, f, locked=locked, min_cos=min_cos)
    if not return_info:
        return out
    disp = np.linalg.norm(out - v, axis=1)
    return out, {"max_disp": float(disp.max(initial=0.0)), "flip_rounds": rounds,
                 "faces_fixed": touched, "capped": int(over.sum()),
                 "flipped": int(flipped_faces(v, out, f).sum())}


# --------------------------------------------------------------------------
# thickness
# --------------------------------------------------------------------------


_RAY_CACHE: dict = {}


def _ray_mesh(v, f):
    """The ray intersector for (v, f), embree only. At most two embree scenes
    are alive: embreex scenes are freed only by the cyclic garbage collector,
    and a few hundred unfreed scenes crash the process (segmentation fault
    in scene creation, reproduced with trimesh 5.2.2 / embreex 4.4.0.post1);
    the oldest scene is dropped and collected before a new one is built.
    Non-finite vertices or out-of-range faces raise ValueError instead of
    reaching embree."""
    import gc
    import hashlib

    import trimesh
    import trimesh.ray

    if not trimesh.ray.has_embree:
        raise RuntimeError("meshops: trimesh ray backend is not embree (install embreex); "
                           "ray results would differ and be slow")
    v = np.ascontiguousarray(v, dtype=float)
    f = np.ascontiguousarray(f, dtype=np.int64)
    key = (hashlib.blake2b(v.tobytes(), digest_size=16).digest(), hashlib.blake2b(f.tobytes(), digest_size=16).digest())
    m = _RAY_CACHE.get(key)
    if m is not None:
        return m
    if not np.isfinite(v).all():
        raise ValueError(f"meshops: mesh has {int((~np.isfinite(v)).any(1).sum())} non-finite vertices")
    if len(f) and (f.min() < 0 or f.max() >= len(v)):
        raise ValueError("meshops: face index out of range")
    if len(_RAY_CACHE) >= 2:  # keep the last two (a mesh and its reference alternate)
        _RAY_CACHE.pop(next(iter(_RAY_CACHE)))
        gc.collect()
    m = trimesh.Trimesh(v, f, process=False)
    _RAY_CACHE[key] = m
    return m


def _clean_rays(origins, dirs):
    """Mask of rays embree can take: finite origin and direction, nonzero
    direction."""
    o = np.asarray(origins, float)
    d = np.asarray(dirs, float)
    return np.isfinite(o).all(1) & np.isfinite(d).all(1) & (np.abs(d).sum(1) > 0)


def _ray_first(v, f, origins, dirs):
    """First hit of each ray on the mesh (v, f): (distance, triangle index),
    ``inf`` / -1 when nothing is hit. Requires the embree backend."""
    m = _ray_mesh(v, f)
    origins = np.asarray(origins, float)
    dirs = np.asarray(dirs, float)
    t = np.full(len(origins), np.inf)
    tri = np.full(len(origins), -1)
    idx = np.where(_clean_rays(origins, dirs))[0]
    if len(idx) == 0:
        return t, tri
    loc, ri, ti = m.ray.intersects_location(origins[idx], dirs[idx], multiple_hits=False)
    ri = idx[ri]
    t[ri] = np.linalg.norm(loc - origins[ri], axis=1)
    tri[ri] = ti
    return t, tri


def overlap_rays(v, f, origins, dirs, tol: float = 1e-7, grazing: float = 0.1):
    """Self-overlap test along rays that start just inside a closed surface.

    On a closed surface that does not cross itself, the hits along a ray from
    an interior point alternate exit, entry, exit, ... (sign of ``n . dir``:
    +, -, +, ...). Two consecutive hits with the same sign (after merging hits
    closer than ``tol``, i.e. on a shared edge) mean the ray passes a region
    covered twice. Rays meeting any face with ``|cos| < grazing`` are not
    classified (counted clean). Returns (violating mask, first offending
    triangle per ray or -1)."""
    m = _ray_mesh(v, f)
    origins = np.asarray(origins, float)
    dirs = np.asarray(dirs, float)
    nf, _ = face_normals(np.asarray(v, float), np.asarray(f))
    bad = np.zeros(len(origins), bool)
    culprit = np.full(len(origins), -1)
    idx = np.where(_clean_rays(origins, dirs))[0]  # unusable rays are not classified
    if len(idx) == 0:
        return bad, culprit
    loc, ri, ti = m.ray.intersects_location(origins[idx], dirs[idx], multiple_hits=True)
    ri = idx[ri]
    if len(ri) == 0:
        return bad, culprit
    dist = np.einsum("ij,ij->i", loc - origins[ri], dirs[ri])
    cosang = np.einsum("ij,ij->i", nf[ti], dirs[ri])
    sgn = np.sign(cosang)
    # a ray that meets any face at a grazing angle cannot be classified reliably
    graze = np.zeros(len(origins), bool)
    graze[ri[np.abs(cosang) < grazing]] = True
    order = np.lexsort((dist, ri))
    ri, ti, dist, sgn = ri[order], ti[order], dist[order], sgn[order]
    keep = np.ones(len(ri), bool)
    same = (ri[1:] == ri[:-1]) & (np.abs(dist[1:] - dist[:-1]) < tol)
    keep[1:] &= ~same
    ri, ti, sgn = ri[keep], ti[keep], sgn[keep]
    start = np.r_[True, ri[1:] != ri[:-1]]
    first_bad = start & (sgn < 0)                                   # first hit is an entry
    pair_bad = np.r_[False, (~start[1:]) & (sgn[1:] == sgn[:-1]) & (sgn[1:] != 0)]  # no alternation
    viol = (first_bad | pair_bad) & ~graze[ri]
    bad[ri[viol]] = True
    culprit[ri[viol][::-1]] = ti[viol][::-1]
    return bad, culprit


def unique_edges(faces) -> np.ndarray:
    f = np.asarray(faces)
    e = np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
    return np.unique(e, axis=0)


def edge_crossings(vertices, faces, edges=None) -> set:
    """Exact-in-floating-point self-intersection test: every mesh edge is cast
    as a segment against all triangles (embree, all hits); a hit strictly
    inside the segment on a triangle that shares no vertex with the edge is a
    crossing. Returns the set of (edge index, triangle index) pairs; an empty
    set means no triangle pierces another (coplanar overlaps excepted)."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    m = _ray_mesh(v, f)
    e = unique_edges(f) if edges is None else edges
    o = v[e[:, 0]]
    dv = v[e[:, 1]] - o
    ln = np.linalg.norm(dv, axis=1)
    ok = (ln > 0) & np.isfinite(ln)
    u = np.zeros_like(dv)
    u[ok] = dv[ok] / ln[ok, None]
    idx = np.where(ok)[0]
    if len(idx) == 0:
        return set()
    loc, ri, ti = m.ray.intersects_location(o[idx], u[idx], multiple_hits=True)
    if len(ri) == 0:
        return set()
    ei = idx[ri]
    dist = np.einsum("ij,ij->i", loc - o[ei], u[ei])
    tol = 1e-9 * (float(np.ptp(v, 0).max()) or 1.0)
    inside = (dist > tol) & (dist < ln[ei] - tol)
    shares = (f[ti] == e[ei, 0:1]).any(1) | (f[ti] == e[ei, 1:2]).any(1)
    keep = inside & ~shares
    return set(zip(ei[keep].tolist(), ti[keep].tolist()))


def new_crossings(v0, v1, faces, edges=None, base=None) -> set:
    """Edge-triangle crossings of the displaced mesh v1 that involve at least
    one moved vertex and were not crossings of v0. A pair whose five vertices
    did not move has the same geometry as in v0, so it is not new (embree's
    all-hits enumeration can report such near-degenerate pairs on one BVH and
    not the other)."""
    f = np.asarray(faces)
    e = unique_edges(f) if edges is None else edges
    b = edge_crossings(v0, f, e) if base is None else base
    moved = np.any(np.asarray(v1) != np.asarray(v0), axis=1)
    out = set()
    for ei, ti in edge_crossings(v1, f, e) - b:
        if moved[e[ei]].any() or moved[f[ti]].any():
            out.add((ei, ti))
    return out


def edge_face_pairs(faces) -> np.ndarray:
    """(E, 2) face indices of the two faces on every manifold edge."""
    f = np.asarray(faces)
    e = np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
    fid = np.tile(np.arange(len(f)), 3)
    _, inv, cnt = np.unique(e, axis=0, return_inverse=True, return_counts=True)
    order = np.argsort(inv, kind="stable")
    inv_s, fid_s = inv[order], fid[order]
    first = np.r_[0, np.cumsum(cnt)[:-1]]
    two = cnt == 2
    return np.c_[fid_s[first[two]], fid_s[first[two] + 1]]


def _pair_edges(faces, fp) -> np.ndarray:
    """(E, 2) shared vertices of each face pair, in the order they appear in
    the first face (so the edge direction is the first face's winding)."""
    f = np.asarray(faces)
    fa, fb = f[fp[:, 0]], f[fp[:, 1]]
    sh = (fa[:, :, None] == fb[:, None, :]).any(2)  # (E, 3): which corners of fa are shared
    # the two shared corners are (0,1), (1,2) or (2,0) in fa's cyclic order
    i = np.where(sh[:, 0] & sh[:, 1], 0, np.where(sh[:, 1] & sh[:, 2], 1, 2))
    r = np.arange(len(f[fp[:, 0]]))
    return np.c_[fa[r, i], fa[r, (i + 1) % 3]]


def new_creases(v0, v1, faces, limit: float = -0.5, pairs=None) -> np.ndarray:
    """Vertex mask of the faces on edges folded over by a displacement: the
    signed angle between the two faces' normals about their shared edge
    passed through 180 deg (taking the smaller rotation from before to
    after), i.e. one face turned over onto the other. A crease that only got
    sharper does not pass 180 deg and is not a fold. ``limit`` is unused
    (kept for the call signature). ``edge_crossings`` ignores
    triangles that share a vertex, so it cannot see this."""
    f = np.asarray(faces)
    fp = edge_face_pairs(f) if pairs is None else pairs
    pe = _pair_edges(f, fp)
    out = []
    for vv in (np.asarray(v0, float), np.asarray(v1, float)):
        n, _ = face_normals(vv, f)
        c = np.einsum("ij,ij->i", n[fp[:, 0]], n[fp[:, 1]])
        sn = np.einsum("ij,ij->i", np.cross(n[fp[:, 0]], n[fp[:, 1]]), vv[pe[:, 1]] - vv[pe[:, 0]])
        out.append(np.arctan2(sn, c))
    th0, th1 = out
    d = (th1 - th0 + np.pi) % (2 * np.pi) - np.pi  # the smaller rotation from before to after
    bad = np.abs(th0 + d) > np.pi                  # it passes the 180 deg (faces on top of each other)
    mark = np.zeros(len(v0), bool)
    mark[f[fp[bad]].ravel()] = True
    return mark


def input_defect_zone(vertices, faces, ring: int = 2, crease_cos: float = -0.5) -> np.ndarray:
    """Vertex mask of a mesh's own defects and their ``ring`` rings: vertices
    of self-crossing edges / triangles (``edge_crossings``) and of edges whose
    two faces are nearly folded shut (normal cosine below ``crease_cos``).
    Rays started there have ill-conditioned hit lists."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    e = unique_edges(f)
    m = _crossing_vertices(edge_crossings(v, f, e), e, f, len(v))
    fp = edge_face_pairs(f)
    n, _ = face_normals(v, f)
    c = np.einsum("ij,ij->i", n[fp[:, 0]], n[fp[:, 1]])
    m[f[fp[c < crease_cos]].ravel()] = True
    return _k_ring(m, f, len(v), ring) if ring else m


def _crossing_vertices(pairs, edges, faces, n):
    mark = np.zeros(n, bool)
    if pairs:
        pe, pt = np.array(sorted(pairs)).T
        mark[edges[pe].ravel()] = True
        mark[np.asarray(faces)[pt].ravel()] = True
    return mark


def local_thickness(vertices, faces, eps: float = 1e-4, directions=None, return_tri: bool = False):
    """Per-vertex thickness: distance from the vertex along the inward vertex
    normal (or along ``-directions`` when given, unit outward vectors) to the
    first surface hit (``inf`` when nothing is hit, e.g. open meshes)."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    vn = vertex_normals(v, f) if directions is None else np.asarray(directions, float)
    scale = float(np.ptp(v, 0).max()) or 1.0
    t, tri = _ray_first(v, f, v - vn * eps * scale, -vn)
    t = t + np.where(np.isfinite(t), eps * scale, 0.0)
    return (t, tri) if return_tri else t


def face_min_thickness(vertices, faces, eps: float = 1e-4, reference=None) -> np.ndarray:
    """Per-vertex thickness as the minimum over the vertex's adjacent faces of
    the distance along that face's inward normal. At an edge or corner the
    averaged vertex normal points diagonally and over-reads the wall; the
    face rays do not. With ``reference`` (the same mesh before a displacement)
    the ray directions are the reference's normals, cast from the displaced
    positions on the displaced mesh, so a before / after comparison measures
    the wall along the same lines (tilted transition faces would otherwise
    send their rays sideways)."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    vr = v if reference is None else np.asarray(reference, float)
    n, a = face_normals(vr, f)
    scale = float(np.ptp(v, 0).max()) or 1.0
    vid = f.ravel()
    d = np.repeat(n, 3, axis=0)
    ok = np.repeat(a > 0, 3)
    t = np.full(len(vid), np.inf)
    vn = vertex_normals(vr, f)
    # start inside along the vertex normal too, so a ray from an edge vertex
    # does not run in the plane of the neighbouring face
    o = v[vid[ok]] - (d[ok] + vn[vid[ok]]) * eps * scale
    tt, _ = _ray_first(v, f, o, -d[ok])
    t[ok] = tt + np.where(np.isfinite(tt), eps * scale, 0.0)
    out = np.full(len(v), np.inf)
    np.minimum.at(out, vid, t)
    return out


def outward_clearance(vertices, faces, eps: float = 1e-4) -> np.ndarray:
    """Per-vertex distance along the outward vertex normal to the first surface
    of the same mesh (``inf`` when nothing is hit)."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    vn = vertex_normals(v, f)
    scale = float(np.ptp(v, 0).max()) or 1.0
    return _ray_first(v, f, v + vn * eps * scale, vn)[0]


def _ring_mean(values, faces, n):
    """Mean of ``values`` over each vertex's edge neighbours (and itself)."""
    e = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    acc = np.array(values, float).copy()
    cnt = np.ones(n)
    np.add.at(acc, e[:, 0], values[e[:, 1]])
    np.add.at(cnt, e[:, 0], 1)
    np.add.at(acc, e[:, 1], values[e[:, 0]])
    np.add.at(cnt, e[:, 1], 1)
    return acc / cnt


def bore_axis(vertices, faces):
    """Axis of a ring- or tube-like part: (point, unit axis).

    Candidates are the three principal axes of the vertex cloud. For each, the
    point is the least-squares intersection of the surface normal lines
    projected on the plane normal to the axis (on a ring, bore and outer wall
    normals all pass through the centre); the chosen axis maximises the
    area-weighted radiality ``sum a |n . r_hat|`` (r_hat = direction from the
    axis line to the face centre, normal to the axis)."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    n, a = face_normals(v, f)
    c = v[f].mean(1)
    cen = (c * a[:, None]).sum(0) / a.sum()
    _, vec = np.linalg.eigh(np.cov((v - cen).T))
    best = None
    for ax in vec.T:
        P = np.eye(3) - np.outer(ax, ax)
        npp = n @ P
        ln = np.linalg.norm(npp, axis=1)
        ok = ln > 0.3
        u = npp[ok] / ln[ok, None]
        A = np.zeros((3, 3))
        y = np.zeros(3)
        for wgt, uu, cc in ((a[ok], u, c[ok]),):
            Q = P[None] - np.einsum("ni,nj->nij", uu, uu)  # projector normal to the line, in the plane
            A = (Q * wgt[:, None, None]).sum(0)
            y = np.einsum("nij,nj->i", Q * wgt[:, None, None], cc)
        A += np.outer(ax, ax)  # fix the free coordinate along the axis
        y += ax * (ax @ cen)
        p = np.linalg.solve(A, y)
        r = (c - p) @ P
        r_hat = r / np.maximum(np.linalg.norm(r, axis=1), 1e-12)[:, None]
        score = float((a * np.abs((n * r_hat).sum(1))).sum() / a.sum())
        if best is None or score > best[0]:
            best = (score, p, ax)
    return best[1], best[2]


def side_weight(vertices, faces, point, axis, ramp: float = 0.3):
    """Per face: 1 where the face normal points away from the axis line
    (``n . r_hat >= ramp``), 0 where it is tangential or points towards the
    axis (the bore), smooth in between."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    n, _ = face_normals(v, f)
    P = np.eye(3) - np.outer(axis, axis)
    r = (v[f].mean(1) - point) @ P
    r_hat = r / np.maximum(np.linalg.norm(r, axis=1), 1e-12)[:, None]
    return smoothstep((n * r_hat).sum(1) / ramp)


def _k_ring(mask, faces, n, k):
    m = mask.astype(float)
    for _ in range(k):
        m = _ring_mean(m, faces, n)
    return m > 0


def overlap_samples(vertices, faces, n: int = 50_000, seed: int = 0, return_marks: bool = False, reference=None,
                    per_face: bool = False, n_jitter: int = 4, exclude=None):
    """Self-overlap estimate on a mesh: ``n`` area-uniform surface samples,
    each casting a ray along its face's inward normal from just inside the
    surface; a sample counts when the hit sequence is not a clean
    exit / entry alternation (``overlap_rays``). With ``reference`` (the
    vertices of the same mesh before an operation) the same barycentric
    samples are tested on it too, and only samples clean there but not after
    count: overlaps the operation created, not defects of the input.
    With ``per_face`` four fixed points per face are added, so no face, however
    small, goes untested. Returns (count, samples tested) and, with
    ``return_marks``, a vertex mask of the sampled and offending faces.
    ``exclude`` (vertex mask, e.g. ``input_defect_zone`` of the input) drops
    samples on faces touching it."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    nrm, a = face_normals(v, f)
    rng = np.random.default_rng(seed)
    fi = rng.choice(len(f), size=n, p=a / a.sum())
    b1, b2 = rng.random(n), rng.random(n)
    fl = b1 + b2 > 1
    b1[fl], b2[fl] = 1 - b1[fl], 1 - b2[fl]
    # keep samples off the face's edges (every barycentric weight >= 0.01): a ray
    # started on an edge runs along the neighbouring face and its hit list is
    # not reliable; a real overlap covers area, not only edge lines
    bw = 0.01 + 0.97 * np.c_[1 - b1 - b2, b1, b2]
    if per_face:  # plus four fixed points in every face (centroid and towards each corner)
        fixed = np.array([[1 / 3, 1 / 3, 1 / 3], [0.7, 0.15, 0.15], [0.15, 0.7, 0.15], [0.15, 0.15, 0.7]])
        real = np.where(a > 0)[0]  # degenerate faces have no normal to cast along
        fi = np.concatenate([fi, np.repeat(real, len(fixed))])
        bw = np.vstack([bw, np.tile(fixed, (len(real), 1))])
    if exclude is not None:  # vertex mask: no samples on faces touching it
        keep = ~np.asarray(exclude, bool)[f[fi]].any(1)
        fi, bw = fi[keep], bw[keep]
    n = len(fi)

    def test(vv):
        nn, _ = face_normals(vv, f)
        p = (vv[f[fi]] * bw[:, :, None]).sum(1)
        d = nn[fi]
        eps = 1e-5 * (float(np.ptp(vv, 0).max()) or 1.0)
        o = p - d * eps
        bad, cul = overlap_rays(vv, f, o, -d)
        # a flagged ray is re-cast from ``n_jitter`` origins moved sideways by
        # eps; it counts only if most of them fail too. A ray that slips
        # through a shared edge or vertex (the BVH test is not watertight)
        # fails alone; a real overlap covers an area and fails for all.
        idx = np.where(bad & np.isfinite(o).all(1) & (np.abs(d).sum(1) > 0))[0]
        if len(idx) and n_jitter:
            jr = np.random.default_rng(seed + 7919)
            rep = np.tile(idx, n_jitter)  # all re-casts in one call (one BVH)
            j = jr.normal(size=(len(rep), 3))
            j -= np.einsum("ij,ij->i", j, d[rep])[:, None] * d[rep]
            j *= eps / np.maximum(np.linalg.norm(j, axis=1), 1e-30)[:, None]
            fails = overlap_rays(vv, f, o[rep] + j, -d[rep])[0].reshape(n_jitter, len(idx)).sum(0)
            keep = fails * 2 > n_jitter
            bad[idx[~keep]] = False
            cul[idx[~keep]] = -1
        return bad, cul

    bad, cul = test(v)
    if reference is not None:
        bad &= ~test(np.asarray(reference, float))[0]
    if not return_marks:
        return int(bad.sum()), n
    mark = np.zeros(len(v), bool)
    mark[f[fi[bad]].ravel()] = True
    c = cul[bad]
    mark[f[c[c >= 0]].ravel()] = True
    return int(bad.sum()), n, mark


def lipschitz(g, vertices, faces, slope: float, k: float = 1.0, up: bool = False, max_iter: int = 1000):
    """Make a per-vertex field Lipschitz along mesh edges: |g_a - g_b| <=
    slope * k * |edge|. ``up=False``: the largest field <= g (cliffs are
    lowered into ramps); ``up=True``: the smallest field >= g (peaks keep
    their value and get ramped shoulders)."""
    g = np.array(g, float)
    v = np.asarray(vertices, float)
    e = unique_edges(faces)
    lim = slope * k * np.linalg.norm(v[e[:, 0]] - v[e[:, 1]], axis=1)
    for _ in range(max_iter):
        old = g.copy()
        if up:
            np.maximum.at(g, e[:, 0], g[e[:, 1]] - lim)
            np.maximum.at(g, e[:, 1], g[e[:, 0]] - lim)
        else:
            np.minimum.at(g, e[:, 0], g[e[:, 1]] + lim)
            np.minimum.at(g, e[:, 1], g[e[:, 0]] + lim)
        if np.array_equal(g, old):
            break
    return g


def thicken_thin(vertices, faces, target_thickness: float, max_step: float, k: float = 1.0, side: str = "both",
                 margin: float = 0.02, smooth_iter: int = 0, halve_rounds: int = 5, fold_check: bool = True,
                 clearance: bool = True, defect_ring: int = 3, confirm_seeds: int = 6, final_check=None,
                 max_slope: float = 0.5,
                 return_info: bool = False):
    """Grow a closed, outward-oriented surface where it is thinner than
    ``target_thickness`` (final units; mesh units times ``k`` = final).

    * ``side = "both"``: every thin surface grows ``g = min((target - t)/2, max_step)``.
    * ``side = "outer"``: only faces whose normal points away from the part's
      bore axis (``bore_axis``; weight ``side_weight``: n . r_hat >= 0.3 full,
      tangential or bore-facing 0) grow, by ``g = min(target - t, max_step)``;
      a vertex grows by the smallest weight of its faces, so vertices on an
      edge with a bore or tangential face stay and bore faces keep their plane.

    Input self-intersections (``edge_crossings`` of the input) and their
    ``defect_ring`` rings do not grow.

    ``t`` is ``face_min_thickness``. ``g`` is 0 where ``t >= target`` (continuous transition), at most the free
    space outside the surface minus ``margin`` (halved for "both"), and
    smoothed over ``smooth_iter`` 1-ring rounds (never above its unsmoothed
    value; ray thickness is noisy near knife edges). The displacement is the
    plane-constrained least squares of ``retract`` with a negative distance
    and per-face side weights, capped at ``max_step``, then the flipped-face
    repair.

    Folds / self-overlap: no edge may pierce a triangle unless it already did
    in the input (``new_crossings``), no two neighbouring faces may fold over
    each other (``new_creases``: signed dihedral passing 180 deg), and no surface sample may start a ray
    outside the solid or see two layers (``overlap_samples`` against the
    input, samples re-drawn every round). The growth of the vertices of every new
    crossing edge and triangle and of every offending sample's faces, and of
    their 1-ring, is halved for
    ``halve_rounds`` rounds, then set to 0 on that ring (widened by one ring
    only when it holds no growth any more); the displacement is recomputed
    every round until no new crossing remains (g = 0 everywhere is the
    trivial end point, so the loop terminates). The returned vertices always
    come from the final ``g``.

    Smoothness: with ``max_slope`` the growth field is made Lipschitz along
    the surface (|dg/ds| <= max_slope): the per-vertex target is raised into
    ramped shoulders around its peaks, then locks, caps and the fold loop's
    cuts are lowered into ramps. Without it, growth of up to 0.2 mm next to
    a fixed vertex 0.02 mm away raises spikes and fins (thin themselves).
    """
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    nv = len(v)
    vn0 = vertex_normals(v, f)
    t = face_min_thickness(v, f) * k
    if side == "outer":
        point, axis = bore_axis(v, f)
        fw = side_weight(v, f, point, axis)
        vw = np.ones(nv)  # a vertex grows only if every adjacent face may (edges with the bore stay)
        for j in range(3):
            np.minimum.at(vw, f[:, j], fw)
        g_raw = np.clip(target_thickness - t, 0.0, max_step) * vw
        share = 1.0
    elif side == "both":
        fw, point, axis = None, None, None
        g_raw = np.clip((target_thickness - t) / 2, 0.0, max_step)
        share = 0.5
    else:
        raise ValueError(f"side must be 'outer' or 'both', not {side!r}")
    g_raw = np.where(np.isfinite(g_raw), g_raw, 0.0)
    # input self-intersections (edges piercing triangles): no growth within
    # ``defect_ring`` rings of them, so they neither spread nor get re-counted
    edges = unique_edges(f)
    base_pairs = edge_crossings(v, f, edges)
    base_v = _crossing_vertices(base_pairs, edges, f, nv)
    if defect_ring and base_v.any():
        g_raw[_k_ring(base_v, f, nv, defect_ring)] = 0.0
    grow = g_raw > 0
    g = g_raw.copy()
    if grow.any():
        if clearance:
            oc = outward_clearance(v, f) * k
            g = np.minimum(g, np.clip((oc - margin) * share, 0.0, None))
        cap = g.copy()
        for _ in range(smooth_iter):
            g = np.minimum(_ring_mean(g, f, nv), cap)
        if max_slope:
            # growth may change by at most ``max_slope`` mm per mm along the surface: peaks get
            # ramped shoulders, then every cap / lock / zero becomes a ramp, so no spike or fin forms
            lock_ok = (vw > 0) if side == "outer" else np.ones(nv, bool)
            if defect_ring and base_v.any():
                lock_ok &= ~_k_ring(base_v, f, nv, defect_ring)
            up = lipschitz(g, v, f, max_slope, k, up=True)
            g = np.where(lock_ok, np.minimum(up, max_step), 0.0)
            if clearance:
                g = np.minimum(g, np.clip((oc - margin) * share, 0.0, None))
            g = lipschitz(g, v, f, max_slope, k)

    def displace(gg):
        # vertices that do not grow are locked: the flip repair may not drag them along
        # faces may not turn by more than ~75 deg (a nearly-perpendicular turn folds the surface
        # without reversing a normal)
        return retract(v, f, -gg / k, max_factor=1.0, return_info=True, cap_abs=max_step / k, face_weight=fw,
                       locked=gg <= 0, min_cos=0.25)

    rounds, ring_k = 0, 1
    out, info = displace(g)
    new_pairs: set = set()
    n_samp = int(min(800_000, max(20_000, 8 * len(f))))
    fpairs = edge_face_pairs(f)
    cmark = np.zeros(nv, bool)
    zone = input_defect_zone(v, f)  # fixed: never reassigned in the loop
    while fold_check and grow.any():
        new_pairs = new_crossings(v, out, f, edges, base_pairs)
        cmark = new_creases(v, out, f, pairs=fpairs)
        smark = np.zeros(nv, bool)
        n_bad = 0
        # a clean result must hold on the caller's acceptance sample set (``final_check``) and on
        # several further sample sets re-drawn every round
        checks = ([] if final_check is None else [(int(final_check[1]), int(final_check[0]), True)])
        checks += [(n_samp, 1000 * rounds + extra + 1, extra == 0) for extra in range(confirm_seeds)]
        for n_c, seed_c, pf in checks:
            n_bad, _, smark = overlap_samples(out, f, n=n_c, seed=seed_c, return_marks=True, reference=v,
                                              per_face=pf, exclude=zone)
            if n_bad:
                break
        if not new_pairs and n_bad == 0 and not cmark.any():
            break
        if not (g > 0).any():
            raise RuntimeError("thicken_thin: new overlaps with zero growth (should not happen)")
        rounds += 1
        mark = _crossing_vertices(new_pairs, edges, f, nv) | smark | cmark
        if rounds <= halve_rounds:
            g[_k_ring(mark, f, nv, 1)] *= 0.5
        else:
            zring = _k_ring(mark, f, nv, ring_k)
            if not (g[zring] > 0).any():
                ring_k += 1  # no growth left where it crosses: widen (guarantees termination)
                zring = _k_ring(mark, f, nv, ring_k)
            g[zring] = 0.0
        if max_slope:
            g = lipschitz(g, v, f, max_slope, k)
        out, info = displace(g)
    folded = _crossing_vertices(new_pairs, edges, f, nv) | cmark
    if not return_info:
        return out
    t_after = face_min_thickness(out, f, reference=v) * k  # same estimator and ray lines as thickness_before
    disp = out - v
    bore_disp = bore_abs = 0.0
    if fw is not None and (fw < 1e-6).any():
        nf, _ = face_normals(v, f)
        bf = fw < 1e-6
        # motion of bore-face vertices along the bore face's outward normal (towards the axis, i.e.
        # into the bore); negative values open the bore and are not counted
        nd = np.einsum("fj,fkj->fk", nf[bf], disp[f[bf]])
        bore_disp = float(np.clip(nd, 0, None).max(initial=0.0)) * k
        bore_abs = float(np.abs(nd).max(initial=0.0)) * k
    info.update(thickened_fraction=float((g > 0).mean()), thickness_before=t, thickness_after=t_after,
                fold_rounds=rounds, folded_vertices=int(folded.sum()) if fold_check else -1,
                new_crossings=len(new_pairs), input_crossings=len(base_pairs),
                input_defect_zone_vertices=int(zone.sum()) if fold_check else 0,
                preexisting_overlap_vertices=int(base_v.sum()),
                clearance_limited=int((grow & (g < g_raw - 1e-12)).sum()),
                bore_side_max_disp=bore_disp, bore_side_max_abs_disp=bore_abs, side=side,
                bore_point=None if point is None else point.tolist(),
                bore_axis=None if axis is None else axis.tolist())
    return out, info


def thickness_guard_weight(thickness_final, delta_final, thin_guard: float, ramp: float = 0.1):
    """0 where final thickness < thin_guard + 2 delta, rising smoothly to 1 over
    ``ramp`` (final mm)."""
    th = np.asarray(thickness_final, float)
    lim = thin_guard + 2 * np.asarray(delta_final, float)
    return smoothstep((th - lim) / ramp)


def weighted_percentile(values, weights, q: float) -> float:
    ok = np.isfinite(values)
    v, w = np.asarray(values)[ok], np.asarray(weights)[ok]
    o = np.argsort(v)
    c = np.cumsum(w[o])
    return float(v[o][np.searchsorted(c, q / 100 * c[-1])])


# --------------------------------------------------------------------------
# zones
# --------------------------------------------------------------------------


def sphere_zone_mask(vertices, center, radius: float, tol: float, falloff: float = 0.0) -> np.ndarray:
    """Weight 1 inside the solid ball ``|v - c| <= radius + tol``, smooth falloff
    to 0 at ``radius + tol + falloff``."""
    r = np.linalg.norm(np.asarray(vertices, float) - np.asarray(center, float), axis=1)
    edge = radius + tol
    if falloff <= 0:
        return (r <= edge).astype(float)
    return 1.0 - smoothstep((r - edge) / falloff)


SOCKET_WINDOW = (0.85, 1.10)  # socket candidates: radius within these multiples of the ball radius
SPHERE_RTOL = 0.004           # on the socket sphere: |r - r_socket| <= SPHERE_RTOL * r_socket


def socket_window(r_ball: float) -> tuple[float, float]:
    """Radius window of socket candidates for a ball of radius ``r_ball``."""
    return SOCKET_WINDOW[0] * r_ball, SOCKET_WINDOW[1] * r_ball


def socket_vertices(vertices, normals, center, r_ball: float, r_socket: float | None = None,
                    min_inward: float = 0.5):
    """Mask of points (vertices or surface samples, with their outward normals)
    on a concave spherical socket around ``center`` for a ball of radius
    ``r_ball``: radius in ``socket_window(r_ball)`` and normal pointing towards
    the centre (``-u . n >= min_inward``). This window is what socket
    measurements see (mouth opening, interior, rim).

    With ``r_socket`` (the socket's own sphere radius about ``center``) only the
    points on that sphere: ``|r - r_socket| <= SPHERE_RTOL * r_socket``, the
    tolerance by which ``fit_plan.socket_profile`` finds the rim. This is the
    set a re-profile moves: other inward-facing surface in the window (a
    relief ring or groove next to the mouth) is not part of the sphere and
    keeps its scaled shape."""
    q = np.asarray(vertices, float) - np.asarray(center, float)
    r = np.linalg.norm(q, axis=1)
    u = q / np.where(r == 0, 1, r)[:, None]
    lo, hi = socket_window(r_ball)
    sel = (r >= lo) & (r <= hi) & ((-u * normals).sum(1) >= min_inward)
    if r_socket is not None:
        sel &= np.abs(r - r_socket) <= SPHERE_RTOL * r_socket
    return sel


def polar_angle_deg(vertices, center, axis) -> np.ndarray:
    """Angle between (v - c) and the socket's mouth axis, degrees (0 = mouth)."""
    q = np.asarray(vertices, float) - np.asarray(center, float)
    u = q / np.maximum(np.linalg.norm(q, axis=1), 1e-12)[:, None]
    ax = np.asarray(axis, float) / np.linalg.norm(axis)
    return np.degrees(np.arccos(np.clip(u @ ax, -1, 1)))


def socket_target_radius(vertices, center, axis, theta_rim_deg: float, band_deg: float, blend_deg: float,
                         r_interior: float, overhang_extra: float = 0.0, down_dir=None,
                         overhang_deg: float = 45.0, overhang_ramp_deg: float = 5.0, r_band: float | None = None):
    """Target radius per vertex for socket re-profiling (NaN = leave as is).

    * theta < theta_rim: outside the socket, NaN.
    * mouth band theta_rim .. theta_rim + band: current radius (unchanged), or
      ``r_band`` when given (numeric lip).
    * blend over ``blend_deg`` to ``r_interior`` (+ ``overhang_extra`` where the
      socket surface normal, ``-(v - c)``, points within ``90 - overhang_deg``
      degrees of ``down_dir``, i.e. downward by more than overhang_deg from the
      horizontal; smooth over ``overhang_ramp_deg``).
    """
    v = np.asarray(vertices, float)
    c = np.asarray(center, float)
    q = v - c
    r = np.linalg.norm(q, axis=1)
    u = q / np.maximum(r, 1e-12)[:, None]
    th = polar_angle_deg(v, c, axis)
    b = smoothstep((th - theta_rim_deg - band_deg) / max(blend_deg, 1e-9))
    target = np.full(len(v), r_interior, float)
    if overhang_extra and down_dir is not None:
        dn = np.asarray(down_dir, float) / np.linalg.norm(down_dir)
        below = np.degrees(np.arcsin(np.clip((-u) @ dn, -1, 1)))  # angle of the normal below horizontal
        target = target + overhang_extra * smoothstep((below - overhang_deg) / overhang_ramp_deg)
    base = r if r_band is None else np.full(len(v), float(r_band))
    out = base + b * (target - base)
    out[th < theta_rim_deg] = np.nan
    return out


SOCKET_ENLARGE_BLEND = 3.0  # enlargement falloff length in multiples of the enlargement (slope <= 0.5)


def socket_surface(vertices, faces, center, r_socket: float, r_max: float, min_inward: float = 0.5):
    """Mask of the vertices of a socket's concave surface, mouth included:
    the socket sphere (``socket_vertices`` with ``r_socket`` about ``center``)
    grown through every face that faces the centre (``-u . n >= min_inward``,
    ``u`` from the centre to the face centroid) and lies within ``r_max``,
    connected to it through shared vertices. A mouth bore narrower than the
    sphere faces the centre and is taken whole, both vertex rings; an entry
    chamfer, a flat face round the mouth or the outer wall does not face the
    centre and stops the growth. ``faces`` must be outward oriented.

    Returns (mask, cut): ``cut`` = faces that face the centre, touch the
    surface and reach beyond ``r_max`` (the surface continues past the bound)."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    c = np.asarray(center, float)
    seed = socket_vertices(v, vertex_normals(v, f), c, r_socket, r_socket=r_socket)
    fn, _ = face_normals(v, f)
    q = v[f].mean(1) - c
    u = q / np.maximum(np.linalg.norm(q, axis=1), 1e-12)[:, None]
    facing = (-u * fn).sum(1) >= min_inward
    within = (np.linalg.norm(v - c, axis=1)[f] <= r_max).all(1)
    sel = seed.copy()
    while True:
        grown = seed.copy()
        grown[f[facing & within & sel[f].any(1)].ravel()] = True
        if np.array_equal(grown, sel):
            break
        sel = grown
    return sel, int((facing & ~within & sel[f].any(1)).sum())


def socket_enlarge_target(vertices, faces, center, r_socket: float, enlarge: float, r_max: float):
    """Target radius per vertex (NaN = leave as is) that enlarges a socket
    radially about ``center`` by ``enlarge``: the ``socket_surface`` vertices
    get ``r + enlarge``; around it the enlargement decays with the edge-path
    distance ``d`` from the surface as ``enlarge * (1 - smoothstep(d / L))``,
    ``L = SOCKET_ENLARGE_BLEND * enlarge``, so the surface joins the untouched
    mesh (an entry chamfer, a vent) without a step. Returns (target, info) with
    vertex counts ``surface`` and ``blend`` and the ``cut`` face count of
    ``socket_surface``."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra

    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    surf, cut = socket_surface(v, f, center, r_socket, r_max)
    r = np.linalg.norm(v - np.asarray(center, float), axis=1)
    tgt = np.full(len(v), np.nan)
    tgt[surf] = r[surf] + enlarge
    blend = np.zeros(len(v), bool)
    L = SOCKET_ENLARGE_BLEND * enlarge
    if enlarge > 0 and surf.any():
        e = unique_edges(f)
        w = np.linalg.norm(v[e[:, 0]] - v[e[:, 1]], axis=1)
        g = coo_matrix((np.r_[w, w], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])),
                       shape=(len(v), len(v))).tocsr()
        d = dijkstra(g, directed=False, indices=np.flatnonzero(surf), min_only=True, limit=L)
        blend = ~surf & (d < L)
        tgt[blend] = r[blend] + enlarge * (1.0 - smoothstep(d[blend] / L))
    return tgt, {"surface": int(surf.sum()), "blend": int(blend.sum()), "cut": cut}


def reprofile_socket(vertices, center, r_target_fn) -> np.ndarray:
    """Move vertices radially (about ``center``) to ``r_target_fn(vertices)``;
    NaN targets leave the vertex where it is."""
    v = np.asarray(vertices, float)
    c = np.asarray(center, float)
    rt = np.asarray(r_target_fn(v), float)
    q = v - c
    r = np.linalg.norm(q, axis=1)
    ok = np.isfinite(rt) & (r > 0)
    out = v.copy()
    out[ok] = c + q[ok] * (rt[ok] / r[ok])[:, None]
    return out


# --------------------------------------------------------------------------
# groove re-profile
# --------------------------------------------------------------------------

GROOVE_EDGE_FRACTION = 0.25  # the fill fades to 0 over the outer quarter of the window's across half-width


def groove_frame(center, along, outward):
    """Orthonormal frame of a groove window: (centre, e_along, e_across,
    e_out). ``e_out`` is ``outward`` normalised (the visible side), ``e_along``
    is ``along`` without its outward component, ``e_across = e_out x e_along``.
    ValueError if ``along`` is parallel to ``outward``."""
    c = np.asarray(center, float)
    eo = np.asarray(outward, float)
    eo = eo / np.linalg.norm(eo)
    al = np.asarray(along, float)
    ea = al - (al @ eo) * eo
    if np.linalg.norm(ea) <= 1e-6 * np.linalg.norm(al):
        raise ValueError("along is parallel to outward")
    ea = ea / np.linalg.norm(ea)
    return c, ea, np.cross(eo, ea), eo


def _groove_coords(vertices, center, along, outward):
    c, ea, et, eo = groove_frame(center, along, outward)
    q = np.asarray(vertices, float) - c
    return q @ ea, q @ et, q @ eo


def groove_window(vertices, center, along, outward, half_extents) -> np.ndarray:
    """Mask of the points inside the window: the box ``|a| <= L``, ``|t| <=
    W``, ``|u| <= D`` about ``center`` in the ``groove_frame`` (``half_extents
    = (L, W, D)``)."""
    a, t, u = _groove_coords(vertices, center, along, outward)
    L, W, D = (float(x) for x in half_extents)
    return (np.abs(a) <= L) & (np.abs(t) <= W) & (np.abs(u) <= D)


def groove_profile(vertices, faces, center, along, outward, half_extents, step: float) -> dict:
    """Profile of a groove that runs along ``along`` across a part's face, seen
    from ``outward``, inside the window ``center`` +/- ``half_extents`` (see
    ``groove_window``; units of the mesh).

    Rays are cast along ``-e_out`` from just outside the window's outer face on
    a grid with spacing <= ``step`` over ``|a| <= L``, ``|t| <= W``. Per ray:
    ``u`` = outward coordinate of the first hit (NaN: no hit) and ``thickness``
    = length of solid along the ray in the stretches of solid entered in front
    of the window's inner face (``u >= -D``), to where each is left (exit minus
    entry distances): the part's section along the outward axis at that point,
    a lip the ray grazes included, other parts of the mesh further back not;
    NaN for an odd hit count. A column (one ``a``) is valid when every ray in it hits; its chord
    is the straight line between its two edge values (``t = -W``, ``t = +W``),
    i.e. the face beside the groove, and ``depth = chord - u``; the column depth
    is the largest. ``ends_clear``: no ray of the end columns (``a = +/-L``)
    hits, i.e. the window spans the part along the groove.

    Returns a dict with the grids (``a``, ``t``, ``u``, ``u_exit`` = outward
    coordinate where the first stretch of solid is left, ``thickness``,
    ``chord``, ``depth``), ``valid``, ``column_depth`` and
    ``column_floor_thickness`` (thickness at the column's deepest point) per
    column (NaN when invalid), ``ends_clear`` and, over valid columns,
    ``depth_median`` / ``depth_min`` / ``depth_max``, ``thickness_min`` and
    ``thickness_floor_median`` (None without a valid column)."""
    c, ea, et, eo = groove_frame(center, along, outward)
    L, W, D = (float(x) for x in half_extents)
    A = np.linspace(-L, L, int(np.ceil(2 * L / step)) + 1)
    T = np.linspace(-W, W, int(np.ceil(2 * W / step)) + 1)
    AA, TT = np.meshgrid(A, T, indexing="ij")
    start = D + step
    o = c + AA.reshape(-1, 1) * ea + TT.reshape(-1, 1) * et + start * eo
    d = np.tile(-eo, (len(o), 1))
    m = _ray_mesh(vertices, faces)
    loc, ri, _ = m.ray.intersects_location(o, d, multiple_hits=True)
    dist = np.einsum("ij,ij->i", loc - o[ri], d[ri])
    first = np.full(len(o), np.inf)
    np.minimum.at(first, ri, dist)
    # solid length along each ray: hits sorted per ray (hits on a shared edge, closer than tol, are one
    # crossing) alternate entry / exit; the exit distances minus the entry distances. An odd count
    # (a grazing ray) is not classified.
    tol = 1e-6 * (L + W + D)
    order = np.lexsort((dist, ri))
    ri_s, d_s = ri[order], dist[order]
    keep = np.r_[True, (ri_s[1:] != ri_s[:-1]) | (d_s[1:] - d_s[:-1] >= tol)]
    ri_s, d_s = ri_s[keep], d_s[keep]
    start_of = np.r_[True, ri_s[1:] != ri_s[:-1]]
    rank = np.arange(len(ri_s)) - np.maximum.accumulate(np.where(start_of, np.arange(len(ri_s)), 0))
    count = np.bincount(ri_s, minlength=len(o))
    entry = np.where(rank % 2 == 0, d_s, np.r_[0.0, d_s[:-1]])  # entry distance of each hit's solid segment
    inside = entry <= start + D + tol                               # segments entered in front of the inner face
    solid = np.zeros(len(o))
    np.add.at(solid, ri_s[inside], np.where(rank % 2 == 1, d_s, -d_s)[inside])
    TH = np.where((count > 0) & (count % 2 == 0), solid, np.nan).reshape(AA.shape)
    U = np.where(np.isfinite(first), start - first, np.nan).reshape(AA.shape)
    second = np.full(len(o), np.nan)                                # where the first stretch of solid is left
    second[ri_s[rank == 1]] = d_s[rank == 1]
    UX = np.where((count > 0) & (count % 2 == 0), start - second, np.nan).reshape(AA.shape)
    valid = np.isfinite(U).all(1)
    chord = U[:, :1] + (U[:, -1:] - U[:, :1]) * (T + W) / (2 * W)
    depth = chord - U
    cd = np.full(len(A), np.nan)
    cf = np.full(len(A), np.nan)
    if valid.any():
        deep = np.argmax(depth[valid], axis=1)
        cd[valid] = depth[valid][np.arange(len(deep)), deep]
        cf[valid] = TH[valid][np.arange(len(deep)), deep]
    ends_clear = bool(not np.isfinite(U[0]).any() and not np.isfinite(U[-1]).any())
    out = {"a": A, "t": T, "u": U, "u_exit": UX, "thickness": TH, "chord": chord, "depth": depth, "valid": valid,
           "column_depth": cd, "column_floor_thickness": cf, "ends_clear": ends_clear,
           "depth_median": None, "depth_min": None, "depth_max": None, "thickness_min": None,
           "thickness_floor_median": None}
    if valid.any():
        th = TH[valid]
        out.update(depth_median=float(np.median(cd[valid])), depth_min=float(cd[valid].min()),
                   depth_max=float(cd[valid].max()),
                   thickness_min=float(np.nanmin(th)) if np.isfinite(th).any() else None,
                   thickness_floor_median=float(np.nanmedian(cf[valid])) if np.isfinite(cf[valid]).any() else None)
    return out


def groove_fill(vertices, faces, center, along, outward, half_extents, depth: float, step: float):
    """Displacement along ``e_out`` (per vertex, mesh units, >= 0) that makes a
    groove ``depth`` deep: material is added on the visible side only.

    With the ``groove_profile`` columns (chord ``c(a, t)``, column depth
    ``d(a)``, interpolated along the groove and held at the last valid column
    beyond it) and ``f = 1 - depth / d`` (0 where the column is already at most
    ``depth`` deep), a point at outward coordinate ``u`` in the window's
    footprint moves by

    * ``f (c - u)`` above the column floor ``u_fl = c - d`` (the groove is
      scaled down in depth: lips stay, the floor rises to ``depth``),
    * ``f d (u + D) / (u_fl + D)`` between the window's inner face ``u = -D``
      and the floor (the wall behind the floor and the part's sides stretch),
    * 0 behind the inner face (the back of the part does not move),

    times a fade to 0 over the outer ``GROOVE_EDGE_FRACTION`` of the across
    half-width. The motion is monotone in ``u`` along each line, so it does
    not fold the surface.

    ValueError when: the part sticks out through the window's outer face, it
    continues past the window's ends along the groove (``ends_clear``), no
    column is complete, the groove floor lies behind the inner face, or the
    groove is already at most ``depth`` deep. Returns (displacement, info)."""
    v = np.asarray(vertices, float)
    _, _, _, eo = groove_frame(center, along, outward)
    L, W, D = (float(x) for x in half_extents)
    a, t, u = _groove_coords(v, center, along, outward)
    foot = (np.abs(a) <= L) & (np.abs(t) <= W)
    if (u[foot] > D).any():
        raise ValueError(f"the part sticks out through the window's outer face (u up to {u[foot].max():.4f} > {D:g})")
    pr = groove_profile(v, faces, center, along, outward, half_extents, step)
    if not pr["ends_clear"]:
        raise ValueError(f"the part continues beyond the window's ends along the groove (|a| = {L:g}); "
                         "the window must span the part")
    ok = pr["valid"]
    if not ok.any():
        raise ValueError("no complete column: the window's across edges must lie on the part's face beside the groove")
    if pr["depth_max"] <= depth:
        raise ValueError(f"the groove is already at most {depth:g} deep (deepest column {pr['depth_max']:.4f})")
    sel = foot & (u >= -D)
    A = pr["a"][ok]
    lo = np.interp(a[sel], A, pr["u"][ok, 0])
    hi = np.interp(a[sel], A, pr["u"][ok, -1])
    dc = np.interp(a[sel], A, pr["column_depth"][ok])
    ch = lo + (hi - lo) * (t[sel] + W) / (2 * W)
    fr = np.clip(1.0 - depth / dc, 0.0, 1.0)
    u_fl = ch - dc
    if (u_fl <= -D).any():
        raise ValueError(f"the groove floor lies behind the window's inner face (u down to {u_fl.min():.4f} <= {-D:g})")
    us = u[sel]
    g = np.where(us >= u_fl, fr * np.clip(ch - us, 0.0, None), fr * dc * (us + D) / (u_fl + D))
    g *= smoothstep((W - np.abs(t[sel])) / (GROOVE_EDGE_FRACTION * W))
    disp = np.zeros(len(v))
    disp[sel] = g
    cd = pr["column_depth"][ok]
    info = {"moved": int((disp > 0).sum()), "fill_max": float(disp.max(initial=0.0)), "columns": int(ok.sum()),
            "depth_before": {"median": float(np.median(cd)), "min": float(cd.min()), "max": float(cd.max())},
            "thickness_min_before": pr["thickness_min"], "depth_target": float(depth)}
    return disp, info


# --------------------------------------------------------------------------
# local outward thickening (same window and frame as the groove re-profile)
# --------------------------------------------------------------------------

FRONT_SLOPE = float(np.tan(np.radians(60.0)))  # a profile ray hits the part's front where |grad u| <= tan 60 deg


def front_rays(profile: dict, inner: float | None = None) -> np.ndarray:
    """Mask of the ``groove_profile`` rays that hit the part's front: the ray
    and its four grid neighbours hit (in front of ``inner``, the window's inner
    face ``-D``, when given: material behind it is not the front), and the
    outward coordinate of the hit changes by at most ``FRONT_SLOPE`` per unit
    along and across (the surface faces outward within 60 degrees). Rays along
    a side wall or a rounded edge seen at a grazing angle are not front rays."""
    U = profile["u"]
    if inner is not None:
        U = np.where(U >= inner, U, np.nan)
    out = np.zeros(U.shape, bool)
    if min(U.shape) < 3:
        return out
    da = profile["a"][1] - profile["a"][0]
    dt = profile["t"][1] - profile["t"][0]
    ga = (U[2:, 1:-1] - U[:-2, 1:-1]) / (2 * da)
    gt = (U[1:-1, 2:] - U[1:-1, :-2]) / (2 * dt)
    with np.errstate(invalid="ignore"):
        out[1:-1, 1:-1] = np.isfinite(ga) & np.isfinite(gt) & (np.hypot(ga, gt) <= FRONT_SLOPE)
    return out


def window_region(vertices, center, along, outward, half_extents) -> np.ndarray:
    """Mask of the points in the window's footprint (``|a| <= L``, ``|t| <=
    W``) in front of its inner face (``u >= -D``), with no outer bound: the
    region a thickening moves, before or after it moved."""
    a, t, u = _groove_coords(vertices, center, along, outward)
    L, W, D = (float(x) for x in half_extents)
    return (np.abs(a) <= L) & (np.abs(t) <= W) & (u >= -D)


def thicken_fill(vertices, faces, center, along, outward, half_extents, amount: float, blend: float, step: float):
    """Displacement along ``e_out`` (per vertex, mesh units, >= 0) that makes a
    part ``amount`` thicker on its visible side inside the window (see
    ``groove_window``): material is added in front, nothing behind the inner
    face moves.

    Along the window the amount ramps in with a smoothstep from 0 at its start
    (``a = -L``) to the full ``amount`` at ``a = -L + blend``, and stays full to
    its far end (``a = +L``), which must lie beyond the part, as must its sides
    (``|t| = W``): the full amount ends with the part, across its whole width.
    Across the outward axis, with ``u_s`` = the deepest front point of the part
    in the window (lowest ``u`` over the ``front_rays`` of ``groove_profile``),
    a point at ``u`` in the window's footprint moves by

    * the ramp's value at its ``a``, in front of ``u_s`` (the front keeps its
      section and is translated),
    * that times ``(u + D) / (u_s + D)`` between the window's inner face
      ``u = -D`` and ``u_s`` (the side walls stretch),
    * 0 behind the inner face.

    The motion is monotone in ``u`` and a smooth factor along ``a``, so it does
    not fold the surface.

    ValueError when: ``amount`` <= 0, ``blend`` <= 0 or longer than the
    window (``2 L``), the part sticks out through the window's outer face, it
    continues past the window's far end or reaches its sides in front of the
    inner face (material behind the inner face is ignored: it stays), no ray
    hits the part's front in front of the inner face, or the part's back face
    lies in front of the inner face (a front ray leaves the part before
    reaching it: the back would move). Returns (displacement, info)."""
    v = np.asarray(vertices, float)
    L, W, D = (float(x) for x in half_extents)
    if isinstance(amount, bool) or not np.isfinite(amount) or amount <= 0:
        raise ValueError(f"amount must be positive, got {amount!r}")
    if isinstance(blend, bool) or not np.isfinite(blend) or not 0 < blend <= 2 * L:
        raise ValueError(f"blend must be in (0, {2 * L:g}] (the window's length along), got {blend!r}")
    a, t, u = _groove_coords(v, center, along, outward)
    foot = (np.abs(a) <= L) & (np.abs(t) <= W)
    if (u[foot] > D).any():
        raise ValueError(f"the part sticks out through the window's outer face (u up to {u[foot].max():.4f} > {D:g})")
    pr = groove_profile(v, faces, center, along, outward, half_extents, step)
    U = np.where(pr["u"] >= -D, pr["u"], np.nan)  # the part in front of the inner face; what lies behind stays
    if np.isfinite(U[-1]).any():
        raise ValueError(f"the part continues past the window's far end (a = +{L:g}); the full amount must end with "
                         "the part")
    if np.isfinite(U[:, 0]).any() or np.isfinite(U[:, -1]).any():
        raise ValueError(f"the part reaches the window's sides (|t| = {W:g}); the window must span the part across")
    fr = front_rays(pr, -D)
    if not fr.any():
        raise ValueError("no ray hits the part's front in front of the window's inner face")
    us = float(U[fr].min())
    if us + D <= 1e-9 * (L + W + D):
        raise ValueError(f"the part's front lies on the window's inner face (u = {-D:g})")
    ux = pr["u_exit"][fr]
    if not np.isfinite(ux).all() or (ux >= -D).any():
        raise ValueError(f"the part's back face lies in front of the window's inner face (u = {-D:g}): it would move")
    sel = foot & (u >= -D)
    g = amount * smoothstep((a[sel] + L) / blend) * np.clip((u[sel] + D) / (us + D), 0.0, 1.0)
    disp = np.zeros(len(v))
    disp[sel] = g
    info = {"moved": int((disp > 0).sum()), "fill_max": float(disp.max(initial=0.0)), "stretch_from": us,
            "full_from": -L + blend, "front_rays": int(fr.sum()), "amount": float(amount)}
    return disp, info


def _sample_faces(vertices, faces, spacing: float, seed: int = 0) -> np.ndarray:
    """Vertices, centroids and area-uniform samples (about one per
    ``spacing``^2, seed fixed) of the given faces."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    tri = v[f]
    area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    rng = np.random.default_rng(seed)
    n = int(min(2_000_000, area.sum() / spacing**2))
    pts = [v[np.unique(f)], tri.mean(1)]
    if n > 0 and area.sum() > 0:
        fi = rng.choice(len(f), size=n, p=area / area.sum())
        r1, r2 = rng.random(n), rng.random(n)
        flip = r1 + r2 > 1
        r1[flip], r2[flip] = 1 - r1[flip], 1 - r2[flip]
        t = tri[fi]
        pts.append(t[:, 0] + r1[:, None] * (t[:, 1] - t[:, 0]) + r2[:, None] * (t[:, 2] - t[:, 0]))
    return np.vstack(pts)


def closest_on_triangles(p, a, b, c) -> np.ndarray:
    """Closest point to each ``p`` on the triangle (``a``, ``b``, ``c``) of the
    same row (all n x 3); exact (Voronoi regions of the vertices, edges and
    face)."""
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = (ab * ap).sum(1), (ac * ap).sum(1)
    bp = p - b
    d3, d4 = (ab * bp).sum(1), (ac * bp).sum(1)
    cp_ = p - c
    d5, d6 = (ab * cp_).sum(1), (ac * cp_).sum(1)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    with np.errstate(divide="ignore", invalid="ignore"):
        den = va + vb + vc
        v_in, w_in = vb / den, vc / den
        t_ab = d1 / (d1 - d3)
        t_ac = d2 / (d2 - d6)
        t_bc = (d4 - d3) / ((d4 - d3) + (d5 - d6))
    out = a + v_in[:, None] * ab + w_in[:, None] * ac                                   # inside the face
    rules = [((vc <= 0) & (d1 >= 0) & (d3 <= 0), a + t_ab[:, None] * ab),             # edge ab
             ((vb <= 0) & (d2 >= 0) & (d6 <= 0), a + t_ac[:, None] * ac),             # edge ac
             ((va <= 0) & (d4 - d3 >= 0) & (d5 - d6 >= 0), b + t_bc[:, None] * (c - b)),  # edge bc
             ((d6 >= 0) & (d5 <= d6), c), ((d3 >= 0) & (d4 <= d3), b), ((d1 <= 0) & (d2 <= 0), a)]
    for m, q in rules:  # later rules win: vertex regions over edge regions over the face
        out = np.where(m[:, None], q, out)
    return out


def winding_number(vertices, faces, pts) -> np.ndarray:
    """Generalised winding number of each point with respect to the mesh (sum
    of the signed solid angles of the triangles / 4 pi, Van Oosterom and
    Strackee): about 1 inside a closed outward mesh, 0 outside, whatever the
    triangulation (no ray, so no grazing hits). Sign follows the orientation."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    tri = v[f]
    out = np.zeros(len(pts))
    step = max(1, 4_000_000 // max(len(f), 1))
    for s0 in range(0, len(pts), step):
        p = np.asarray(pts[s0:s0 + step], float)
        a, b, c = (tri[None, :, k] - p[:, None, :] for k in range(3))
        la, lb, lc = (np.linalg.norm(x, axis=2) for x in (a, b, c))
        num = np.einsum("pfi,pfi->pf", a, np.cross(b, c))
        den = la * lb * lc + np.einsum("pfi,pfi->pf", a, b) * lc + np.einsum("pfi,pfi->pf", a, c) * lb \
            + np.einsum("pfi,pfi->pf", b, c) * la
        out[s0:s0 + step] = 2 * np.arctan2(num, den).sum(1) / (4 * np.pi)
    return out


WINDING_SAMPLES = 64    # samples nearest a neighbour tested for being inside it (window_clearance)


def segment_distances(p0, p1, q0, q1) -> np.ndarray:
    """Distance between segments p0-p1 and q0-q1, row by row (n x 3 each);
    closest points as in Ericson, Real-Time Collision Detection, 5.1.9."""
    d1, d2, r = p1 - p0, q1 - q0, p0 - q0
    a = np.einsum("ij,ij->i", d1, d1)
    e = np.einsum("ij,ij->i", d2, d2)
    f = np.einsum("ij,ij->i", d2, r)
    c = np.einsum("ij,ij->i", d1, r)
    b = np.einsum("ij,ij->i", d1, d2)
    eps = 1e-30
    den = a * e - b * b
    with np.errstate(divide="ignore", invalid="ignore"):
        s = np.where(den > eps * np.maximum(a * e, eps), np.clip((b * f - c * e) / den, 0, 1), 0.0)
        s = np.where(a <= eps, 0.0, s)
        t = np.where(e <= eps, 0.0, (b * s + f) / np.where(e <= eps, 1.0, e))
        s = np.where(t < 0, np.where(a <= eps, 0.0, np.clip(-c / np.where(a <= eps, 1.0, a), 0, 1)), s)
        s = np.where(t > 1, np.where(a <= eps, 0.0, np.clip((b - c) / np.where(a <= eps, 1.0, a), 0, 1)), s)
    t = np.clip(t, 0, 1)
    return np.linalg.norm((p0 + d1 * s[:, None]) - (q0 + d2 * t[:, None]), axis=1)


def triangle_distances(A, B) -> np.ndarray:
    """Distance between triangles A[i] and B[i] (n x 3 x 3 each) that do not
    cross: the smallest of the six vertex-triangle and nine edge-edge
    distances (0 is not detected for crossing triangles; see window_clearance)."""
    A, B = np.asarray(A, float), np.asarray(B, float)
    d = np.full(len(A), np.inf)
    for i in range(3):
        d = np.minimum(d, np.linalg.norm(A[:, i] - closest_on_triangles(A[:, i], B[:, 0], B[:, 1], B[:, 2]), axis=1))
        d = np.minimum(d, np.linalg.norm(B[:, i] - closest_on_triangles(B[:, i], A[:, 0], A[:, 1], A[:, 2]), axis=1))
    for i in range(3):
        for j in range(3):
            d = np.minimum(d, segment_distances(A[:, i], A[:, (i + 1) % 3], B[:, j], B[:, (j + 1) % 3]))
    return d


def window_clearance(vertices, faces, center, along, outward, half_extents, others: dict, spacing: float) -> dict:
    """Signed smallest distance from the part's surface in the window region
    (faces with a vertex in ``window_region``) to each mesh of ``others``
    ({name: (vertices, faces)}, closed meshes), exact: the smallest
    triangle-to-triangle distance (``triangle_distances``) over every pair
    that can be closer than an upper bound (the nearest vertex pair), pairs
    pruned by centroid distance minus both triangles' radii. The
    ``WINDING_SAMPLES`` points of the region (its vertices, centroids and
    samples every ``spacing``) nearest the neighbour are tested for being
    inside it (``winding_number`` > 0.5, the neighbour oriented outward by its
    signed volume): if any is, the parts intersect and the result is negative,
    minus the largest of their distances to the neighbour's vertices. Units of
    the meshes. Returns {name: distance}."""
    from scipy.spatial import cKDTree

    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    reg = window_region(v, center, along, outward, half_extents)
    ff = f[reg[f].any(1)]
    if not len(ff):
        raise ValueError("no surface of the part in the window")
    ta = v[ff]
    ca = ta.mean(1)
    ra = np.linalg.norm(ta - ca[:, None, :], axis=2).max(1)
    rv = np.unique(ff)
    pts = np.vstack([v[rv], ca, _sample_faces(v, ff, spacing)])
    out = {}
    for name, (ov, of) in others.items():
        ov, of = np.asarray(ov, float), np.asarray(of)
        vol = np.einsum("ij,ij->i", ov[of[:, 0]], np.cross(ov[of[:, 1]], ov[of[:, 2]])).sum()
        of = of if vol >= 0 else of[:, ::-1]
        dv, _ = cKDTree(ov).query(pts)
        test = np.argsort(dv, kind="stable")[:WINDING_SAMPLES]
        inside = winding_number(ov, of, pts[test]) > 0.5
        if inside.any():
            out[name] = -float(dv[test][inside].max())
            continue
        G = float(dv.min())                         # upper bound: a vertex pair
        tb = ov[of]
        cb = tb.mean(1)
        rb = np.linalg.norm(tb - cb[:, None, :], axis=2).max(1)
        best = G
        cls = np.floor(np.log2(np.maximum(rb, 1e-300))).astype(int)
        tree_a = cKDTree(ca)
        for c in np.unique(cls):
            fc = np.flatnonzero(cls == c)
            lists = cKDTree(cb[fc]).query_ball_tree(tree_a, best + float(rb[fc].max()) + float(ra.max()))
            cnt = np.fromiter((len(x) for x in lists), int, count=len(fc))
            if not cnt.sum():
                continue
            jb = np.repeat(fc, cnt)
            ia = np.fromiter((i for x in lists for i in x), int, count=int(cnt.sum()))
            keep = np.linalg.norm(ca[ia] - cb[jb], axis=1) <= best + ra[ia] + rb[jb]
            ia, jb = ia[keep], jb[keep]
            for s0 in range(0, len(ia), 200_000):
                best = min(best, float(triangle_distances(ta[ia[s0:s0 + 200_000]], tb[jb[s0:s0 + 200_000]]).min()))
        out[name] = best
    return out


GAP_WALL_COS = float(np.cos(np.radians(45.0)))  # gap_fill: a neighbour face, or a direction to it, is wall-like when
#                                                its angle to the window's along axis is above 45 deg
GAP_ROUNDS = 20                                 # gap_fill: passes that push faces still short of the target
GAP_MIN_COS = 0.2                               # gap_fill: a push turned off the line from the wall by more than
#                                                this cosine is lengthened at most 5 times
GAP_AIM = 1e-4                                  # gap_fill aims 0.01 % past the target, so the exact gap ends >= it
GAP_REACH = 0.5                                 # gap wall faces: centroid within target + this of the neighbour


def _closest_on_faces(points, tri, reach: float):
    """Closest point of the triangles ``tri`` (m x 3 x 3) to each point, among
    triangles that can be within ``reach``: (distance, closest point, face
    index); distance ``inf`` (face -1) where none is within reach."""
    from scipy.spatial import cKDTree

    p = np.asarray(points, float)
    cen = tri.mean(1)
    rad = np.linalg.norm(tri - cen[:, None, :], axis=2).max(1)
    best = np.full(len(p), np.inf)
    q = np.zeros_like(p)
    fi = np.full(len(p), -1)
    pis, fjs = [], []
    cls = np.floor(np.log2(np.maximum(rad, 1e-300))).astype(int)   # size classes: a large triangle does not
    tp = cKDTree(p)                                                 # widen the search of the small ones
    for k in np.unique(cls):
        fc = np.flatnonzero(cls == k)
        lists = cKDTree(cen[fc]).query_ball_tree(tp, reach + float(rad[fc].max()))
        cnt = np.fromiter((len(x) for x in lists), int, count=len(fc))
        if cnt.sum():
            fjs.append(np.repeat(fc, cnt))
            pis.append(np.fromiter((i for x in lists for i in x), int, count=int(cnt.sum())))
    if not pis:
        return best, q, fi
    pi, fj = np.concatenate(pis), np.concatenate(fjs)
    keep = np.linalg.norm(p[pi] - cen[fj], axis=1) <= reach + rad[fj]
    pi, fj = pi[keep], fj[keep]
    if not len(pi):
        return best, q, fi
    c = closest_on_triangles(p[pi], tri[fj, 0], tri[fj, 1], tri[fj, 2])
    d = np.linalg.norm(p[pi] - c, axis=1)
    order = np.lexsort((d, pi))
    first = order[np.r_[True, pi[order][1:] != pi[order][:-1]]]
    ok = d[first] <= reach
    best[pi[first][ok]] = d[first][ok]
    q[pi[first][ok]] = c[first][ok]
    fi[pi[first][ok]] = fj[first][ok]
    return best, q, fi


def _gap_wall(nb_vertices, nb_faces, center, along, outward, half_extents, reach: float):
    """The neighbour's wall in a gap window: its triangles (outward by signed
    volume) with a vertex in the window grown by ``reach`` and a normal at more
    than 45 deg from the along axis. Returns (triangles, normals)."""
    ov, of = np.asarray(nb_vertices, float), np.asarray(nb_faces)
    vol = np.einsum("ij,ij->i", ov[of[:, 0]], np.cross(ov[of[:, 1]], ov[of[:, 2]])).sum()
    of = of if vol >= 0 else of[:, ::-1]
    _, ea, _, _ = groove_frame(center, along, outward)
    grown = [float(x) + reach for x in half_extents]
    inwin = groove_window(ov, center, along, outward, grown)
    n, _ = face_normals(ov, of)
    keep = inwin[of].any(1) & (np.abs(n @ ea) < GAP_WALL_COS)
    return ov[of[keep]], n[keep]


def gap_fill(vertices, faces, center, along, outward, half_extents, nb_vertices, nb_faces, target: float,
             blend: float):
    """Displacement (n x 3) that keeps the part's surface in a window at least
    ``target`` from a neighbouring part's wall, removing material.

    Window: ``groove_window`` (``outward`` only orients the box). The
    neighbour's wall: ``_gap_wall``. Each vertex of the part in the window
    whose closest point on that wall is nearer than ``target``, in a direction
    at more than 45 deg from the along axis, moves away from it along that
    direction (perpendicular to the neighbour's face, so the wall follows the
    neighbour's taper and its rounded corners) by what it lacks (to
    ``target`` x (1 + ``GAP_AIM``)), times a fade
    ``smoothstep(distance to the window's nearer end along / blend)``. Then,
    in up to ``GAP_ROUNDS`` passes, the faces whose three vertices take the
    whole deficit and whose distance to the wall (on a barycentric grid of 91
    points) is still short of the target (a facet chord before a convex
    corner) move their nearest point out by the shortfall, along the line from
    the wall, spread over their vertices by barycentric weight (where the
    grid misses the exact nearest point, it is taken from the wall's vertices
    projected on the face, or the whole face moves; a vertex's
    push loses any part along its outward normal and is lengthened to keep
    its part along that line). The movable
    vertices of a face the
    displacement flips take the face's mean displacement scaled to its
    largest, without a part along their outward normal (``_gap_unflip``),
    and so do those of each new edge-triangle crossing (``_gap_uncross``: a
    pushed wall vertex through the next face of a lip), after the first pass
    and after each round; the rounds go on while a face is short or a
    crossing was found. Units of the meshes. Returns (disp,
    info: moved, disp_max, gap_before (smallest vertex distance in the window,
    wall-like), wall_faces (faces of the part that look at the neighbour,
    normal within 45 deg of the direction to it, with three wall-like vertices
    nearer than ``target`` + ``GAP_REACH``),
    rounds). ValueError on target <= 0, blend not in (0, half the window's
    length], no wall of the neighbour in the window, or a vertex of the part
    inside the neighbour."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    L = float(half_extents[0])
    if not target > 0:
        raise ValueError(f"target must be positive, got {target}")
    if not 0 < blend <= L:
        raise ValueError(f"blend must be in (0, {L:g}] (half the window's length), got {blend}")
    c, ea, _, _ = groove_frame(center, along, outward)
    tri, tn = _gap_wall(nb_vertices, nb_faces, center, along, outward, half_extents, target)
    if not len(tri):
        raise ValueError("no wall of the neighbour in the window")
    win = groove_window(v, center, along, outward, half_extents)
    idx = np.flatnonzero(win)
    reach = target + L
    d, q, fi = _closest_on_faces(v[idx], tri, reach)
    found = np.isfinite(d)
    w = np.zeros((len(idx), 3))
    w[found] = (v[idx][found] - q[found]) / np.maximum(d[found], 1e-300)[:, None]
    side = np.einsum("ij,ij->i", v[idx][found] - q[found], tn[fi[found]])
    if (side < -1e-9 * (1.0 + reach)).any():
        raise ValueError("a vertex of the part lies inside the neighbour")
    wall_like = found & (np.abs(w @ ea) < GAP_WALL_COS)
    a = (v[idx] - c) @ ea
    t = np.clip((L - np.abs(a)) / blend, 0.0, 1.0)
    fade = t * t * (3 - 2 * t)
    aim = target * (1.0 + GAP_AIM)
    sel = wall_like & (d < target)
    need = np.zeros(len(idx))
    need[sel] = (aim - d[sel]) * fade[sel]
    disp = np.zeros_like(v)
    disp[idx] = need[:, None] * w
    wl = np.zeros(len(v), bool)
    wl[idx[wall_like & (d < target + GAP_REACH)]] = True
    full = np.zeros(len(v), bool)
    full[idx[wall_like & (d < target + GAP_REACH) & (fade >= 1.0)]] = True
    movable = np.zeros(len(v), bool)
    movable[idx[fade > 0]] = True
    wdir = np.zeros_like(v)
    wdir[idx] = w
    vol = np.einsum("ij,ij->i", v[f[:, 0]], np.cross(v[f[:, 1]], v[f[:, 2]])).sum()
    fo = f if vol >= 0 else f[:, ::-1]
    fn, _ = face_normals(v, fo)
    vn = vertex_normals(v, fo)
    looks = np.einsum("ij,ij->i", fn, wdir[f].mean(1)) < -GAP_WALL_COS   # the face looks at the neighbour
    wall_faces = np.flatnonzero(wl[f].all(1) & looks)
    push = np.flatnonzero(full[f].all(1))
    rounds = 0
    G = len(_BARY)
    # crossings on the faces near the window only: the result must not depend on far geometry (the ray-casting
    # structure is built from the whole mesh it is given, and near-degenerate pairs depend on it)
    grown = [float(x) + 2 * target for x in half_extents]
    loc = groove_window(v, center, along, outward, grown)
    lf = np.flatnonzero(loc[f].any(1))
    lv = np.unique(f[lf])
    remap = np.full(len(v), -1)
    remap[lv] = np.arange(len(lv))
    sub = (v[lv], remap[fo[lf]], lv)
    edges = unique_edges(sub[1])
    base = edge_crossings(sub[0], sub[1], edges)
    from scipy.spatial import cKDTree
    wv = np.unique(tri.reshape(-1, 3), axis=0)
    wv_tree = cKDTree(wv)
    disp, flipped = _gap_unflip(v, f, disp, movable, vn)
    crossed = _gap_uncross(sub, edges, base, disp, movable, vn)
    for rounds in range(1, GAP_ROUNDS + 1):
        if not len(push):
            break
        T = (v + disp)[f[push]]
        pts = np.einsum("gk,pkj->pgj", _BARY, T).reshape(-1, 3)
        dg, qg, _ = _closest_on_faces(pts, tri, target)
        dg = dg.reshape(len(push), G)
        j = np.argmin(dg, axis=1)
        fg = dg[np.arange(len(push)), j]
        fd = np.minimum(_faces_to_wall(T, tri, target), fg)
        short = np.flatnonzero(fd < target)
        if not len(short) and not crossed:
            break
        # each short face's point nearest the wall moves out by the shortfall, along the line from the wall:
        # vertex i by shortfall x lambda_i / sum(lambda^2); a vertex of several faces takes the largest
        lam = _BARY[j[short]]
        k = short * G + j[short]
        gd = np.linalg.norm(pts[k] - qg[k], axis=1)
        dirn = (pts[k] - qg[k]) / np.maximum(gd, 1e-300)[:, None]
        # where the grid misses the exact nearest point (a face over an edge or a corner of the wall), the nearest
        # point is taken from the wall's vertices projected on the face (the whole face moves where that fails too)
        for r in np.flatnonzero(fg[short] > fd[short] * (1 + 1e-9)):
            t3 = T[short[r]]
            near = wv_tree.query_ball_point(t3.mean(0), float(np.linalg.norm(t3 - t3.mean(0), axis=1).max()) + target)
            if near:
                pw = wv[near]
                c = closest_on_triangles(pw, *(np.repeat(t3[i][None], len(pw), 0) for i in range(3)))
                dd = np.linalg.norm(pw - c, axis=1)
                i = int(np.argmin(dd))
                if dd[i] < fg[short[r]] and dd[i] > 0:
                    lam[r] = _barycentric(c[i], t3)
                    dirn[r] = (c[i] - pw[i]) / dd[i]
                    continue
            lam[r] = 1.0 / 3.0
        mag = (aim - fd[short])[:, None] * lam / np.einsum("ij,ij->i", lam, lam)[:, None]
        best = np.zeros(len(v))
        vec = np.zeros_like(v)
        for r, fi_ in enumerate(push[short]):
            for c in range(3):
                vi = f[fi_, c]
                # along the line from the wall, less any part along the vertex's outward normal (no material
                # added), lengthened so that its part along that line is the shortfall
                u = dirn[r] - max(float(dirn[r] @ vn[vi]), 0.0) * vn[vi]
                u /= max(float(np.linalg.norm(u)), 1e-300)
                step = mag[r, c] / max(float(u @ dirn[r]), GAP_MIN_COS)
                if step > best[vi]:
                    best[vi] = step
                    vec[vi] = u * step
        disp += vec
        disp, flipped = _gap_unflip(v, f, disp, movable, vn)
        crossed = _gap_uncross(sub, edges, base, disp, movable, vn)
    gb = d[wall_like]
    return disp, {"moved": int((np.linalg.norm(disp, axis=1) > 0).sum()),
                  "disp_max": float(np.linalg.norm(disp, axis=1).max(initial=0.0)),
                  "gap_before": float(gb.min()) if len(gb) else None, "wall_faces": wall_faces,
                  "rounds": rounds, "flipped": flipped,    # faces still flipped, and
                  "crossings": len(new_crossings(sub[0], sub[0] + disp[sub[2]], sub[1], edges, base))}  # left


def _barycentric(p, t3) -> np.ndarray:
    """Barycentric coordinates of a point of the triangle ``t3`` (3 x 3)."""
    e0, e1, e2 = t3[1] - t3[0], t3[2] - t3[0], p - t3[0]
    d00, d01, d11 = e0 @ e0, e0 @ e1, e1 @ e1
    d20, d21 = e2 @ e0, e2 @ e1
    den = d00 * d11 - d01 * d01
    if den <= 0:
        return np.full(3, 1.0 / 3.0)
    b1 = (d11 * d20 - d01 * d21) / den
    b2 = (d00 * d21 - d01 * d20) / den
    lam = np.clip(np.array([1.0 - b1 - b2, b1, b2]), 0.0, 1.0)
    return lam / lam.sum()


def _gap_uncross(sub, edges, base, disp, movable, vn) -> int:
    """New edge-triangle crossings of a gap displacement (a pushed wall vertex
    through the next face of a lip): the movable vertices of each crossing
    pair (the edge's two and the triangle's three) take the pair's mean
    displacement scaled to its largest, less any part along their outward
    normal ``vn`` (five vertices that share one displacement keep their
    relative position). ``sub`` = (vertices, faces, their indices in the
    mesh) of the faces near the window, ``edges`` / ``base`` its edges and
    crossings before the displacement. Changes ``disp`` in place; returns the
    number of crossings found (0: none was left)."""
    sv, sf, idx = sub
    cr = new_crossings(sv, sv + disp[idx], sf, edges, base)
    if not cr:
        return 0
    groups = idx[np.array([[*edges[ei], *sf[ti]] for ei, ti in sorted(cr)])]
    dv = disp[groups]
    m = np.linalg.norm(dv, axis=2).max(1)
    mean = dv.mean(1)
    mn = np.linalg.norm(mean, axis=1)
    vec = np.where(mn[:, None] > 0, mean * (m / np.maximum(mn, 1e-300))[:, None], 0.0)
    best = np.linalg.norm(disp, axis=1)
    for g, mm, vv in zip(groups, m, vec):
        for a in g:
            if movable[a] and mm > best[a]:
                best[a] = mm
                disp[a] = vv
    out = np.einsum("ij,ij->i", disp, vn)
    disp -= np.maximum(out, 0.0)[:, None] * vn
    return len(cr)


def _gap_unflip(v, f, disp, movable, vn, rounds: int = 60):
    """Flips a gap displacement makes, removed without giving back gap: the
    movable vertices of each flipped face take the face's mean displacement
    scaled to its largest (a face whose vertices share one displacement cannot
    flip), less any part along the vertex's outward normal ``vn`` (the wall
    only loses material). Returns (displacement, faces still flipped)."""
    disp = disp.copy()
    for _ in range(rounds):
        bad = flipped_faces(v, v + disp, f)
        if not bad.any():
            return disp, 0
        fb = f[bad]
        dv = disp[fb]
        m = np.linalg.norm(dv, axis=2).max(1)
        mean = dv.mean(1)
        mn = np.linalg.norm(mean, axis=1)
        vec = np.where(mn[:, None] > 0, mean * (m / np.maximum(mn, 1e-300))[:, None], 0.0)
        best = np.full(len(v), -1.0)
        new = disp.copy()
        for c in range(3):
            vi = fb[:, c]
            order = np.argsort(m)
            vi, mm, vv = vi[order], m[order], vec[order]
            keep = movable[vi]
            for a_, b_, c_ in zip(vi[keep], mm[keep], vv[keep]):
                if b_ > best[a_]:
                    best[a_] = b_
                    new[a_] = c_
        out = np.einsum("ij,ij->i", new, vn)
        new -= np.maximum(out, 0.0)[:, None] * vn
        if np.array_equal(new, disp):
            break
        disp = new
    return disp, int(flipped_faces(v, v + disp, f).sum())


_BARY = np.array([(i, j, 12 - i - j) for i in range(13) for j in range(13 - i)], float) / 12.0


def _faces_to_wall(T, tri, reach: float) -> np.ndarray:
    """Exact distance of each triangle of ``T`` (p x 3 x 3) to the nearest of
    ``tri`` that can be within ``reach``; ``inf`` where none."""
    from scipy.spatial import cKDTree

    cb = tri.mean(1)
    rb = np.linalg.norm(tri - cb[:, None, :], axis=2).max(1)
    ca = T.mean(1)
    ra = np.linalg.norm(T - ca[:, None, :], axis=2).max(1)
    out = np.full(len(T), np.inf)
    ta = cKDTree(ca)
    cls = np.floor(np.log2(np.maximum(rb, 1e-300))).astype(int)
    for k in np.unique(cls):
        fc = np.flatnonzero(cls == k)
        lists = cKDTree(cb[fc]).query_ball_tree(ta, reach + float(ra.max(initial=0.0)) + float(rb[fc].max()))
        cnt = np.fromiter((len(x) for x in lists), int, count=len(fc))
        if not cnt.sum():
            continue
        jb = np.repeat(fc, cnt)
        ia = np.fromiter((i for x in lists for i in x), int, count=int(cnt.sum()))
        keep = np.linalg.norm(ca[ia] - cb[jb], axis=1) <= reach + ra[ia] + rb[jb]
        ia, jb = ia[keep], jb[keep]
        for s0 in range(0, len(ia), 200_000):
            np.minimum.at(out, ia[s0:s0 + 200_000], triangle_distances(T[ia[s0:s0 + 200_000]], tri[jb[s0:s0 + 200_000]]))
    return out


def gap_ligament(vertices, faces, wall_faces, nb_vertices, nb_faces, along, return_all: bool = False):
    """Thinnest material behind a gap wall, across the window's along axis:
    from the centroid of each face in ``wall_faces``, a ray away from the
    neighbour (the direction from its closest point on the neighbour, made
    perpendicular to ``along``) to the part's next surface, counted where it
    ends on a side face it leaves the part through (normal more than 45 deg
    from ``along`` and along the ray: the part's edge; a ray that leaves
    through a top or bottom face measures the height of a rim, not the
    ligament, and one whose first hit enters the part started off into the
    air, tangent to a rounded edge); the smallest length (with ``return_all``:
    also the centroids and lengths, ``inf`` where not counted). Units of the
    mesh; ``inf`` when no ray counts."""
    from scipy.spatial import cKDTree

    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    wf = np.asarray(wall_faces, int)
    if not len(wf):
        return float("inf")
    ov, of = np.asarray(nb_vertices, float), np.asarray(nb_faces)
    cen = v[f[wf]].mean(1)
    # The nearest vertex bounds the distance to the nearest face, so this reach (plus rounding slack) misses no
    # closest point; one as long as the model pairs every wall face with every face of the neighbour.
    reach = float(cKDTree(ov[np.unique(of)]).query(cen)[0].max()) + 1e-9 * float(np.ptp(np.vstack([v, ov]), 0).max())
    d, q, _ = _closest_on_faces(cen, ov[of], reach)
    ea = np.asarray(along, float) / np.linalg.norm(along)
    dirs = cen - q
    dirs -= np.outer(dirs @ ea, ea)
    n = np.linalg.norm(dirs, axis=1)
    ok = np.isfinite(d) & (n > 1e-12)
    dirs = dirs[ok] / n[ok][:, None]
    eps = 1e-7 * (1.0 + float(np.ptp(v, 0).max()))
    o = cen[ok] + dirs * eps
    vol = np.einsum("ij,ij->i", v[f[:, 0]], np.cross(v[f[:, 1]], v[f[:, 2]])).sum()
    loc, ri, ti = _ray_mesh(v, f).ray.intersects_location(o, dirs, multiple_hits=False)
    hn, _ = face_normals(v, f[ti] if vol >= 0 else f[ti][:, ::-1])
    side = np.abs(hn @ ea) < GAP_WALL_COS      # a ray that leaves through a top or bottom face measures a rim
    side &= np.einsum("ij,ij->i", hn, dirs[ri]) > 0   # and one that enters the part ran through air first
    length = np.full(len(o), np.inf)
    length[ri[side]] = np.linalg.norm(loc[side] - o[ri[side]], axis=1) + eps
    lmin = float(length.min(initial=np.inf))
    return (lmin, cen[ok], length) if return_all else lmin


def gap_stats(vertices, faces, center, along, outward, half_extents, nb_vertices, nb_faces, target: float,
              blend: float, spacing: float) -> dict:
    """The gap a part's wall keeps from a neighbour's wall in a window (as
    ``gap_fill`` defines them), where ``gap_fill`` takes the whole deficit:
    the faces of the part in the window shortened by ``blend`` at both ends
    along its axis whose centroid is within ``target`` + ``GAP_REACH`` of the
    neighbour's wall in a direction more than 45 deg from the along axis
    (``near_faces``), and among them the wall faces, which look at the
    neighbour (normal within 45 deg of the direction to it). ``gap_min``: the
    exact smallest distance of a near face to the neighbour's wall (so a tight
    spot on a mouth or a chamfer counts); the 5th percentile, median and
    largest over samples every ``spacing`` of the wall faces; the ligament
    (``gap_ligament``) of the wall faces. Units of the meshes. ValueError without a
    neighbour wall or wall faces."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    _, ea, _, _ = groove_frame(center, along, outward)
    tri, _ = _gap_wall(nb_vertices, nb_faces, center, along, outward, half_extents, target)
    if not len(tri):
        raise ValueError("no wall of the neighbour in the window")
    vol = np.einsum("ij,ij->i", v[f[:, 0]], np.cross(v[f[:, 1]], v[f[:, 2]])).sum()
    fo = f if vol >= 0 else f[:, ::-1]
    core = [float(half_extents[0]) - blend] + [float(x) for x in half_extents[1:]]
    if not core[0] > 0:
        raise ValueError(f"blend {blend:g} leaves no core in a window of half-length {half_extents[0]:g}")
    win = groove_window(v, center, along, outward, core)
    cand = np.flatnonzero(win[f].all(1))
    cen = v[f[cand]].mean(1)
    d, q, _ = _closest_on_faces(cen, tri, target + GAP_REACH)
    ok = np.isfinite(d) & (d > 0)
    w = np.zeros_like(cen)
    w[ok] = (cen[ok] - q[ok]) / d[ok][:, None]
    fn, _ = face_normals(v, fo[cand])
    near = ok & (np.abs(w @ ea) < GAP_WALL_COS)
    looks = near & (np.einsum("ij,ij->i", fn, w) < -GAP_WALL_COS)
    nf_, wf = cand[near], cand[looks]
    if not len(wf):
        raise ValueError("no wall of the part near the neighbour in the window")
    exact = _faces_to_wall(v[f[nf_]], tri, target + GAP_REACH)
    ds, _, _ = _closest_on_faces(_sample_faces(v, f[wf], spacing), tri, target + GAP_REACH)
    ds = ds[np.isfinite(ds)]
    return {"gap_min": float(exact.min()), "gap_p5": float(np.percentile(ds, 5)), "gap_median": float(np.median(ds)),
            "gap_max": float(ds.max()), "near_faces": int(len(nf_)), "wall_faces": int(len(wf)),
            "ligament": gap_ligament(v, f, wf, nb_vertices, nb_faces, along), "faces": wf}


def face_overhang(vertices, faces, face_idx, layer: float, up=(0.0, 0.0, 1.0)) -> float:
    """Largest outward step from layer to layer of the given faces in print
    pose: for a face looking down (outward normal n, n . up < 0), a layer of
    height ``layer`` stands out over the one below by layer x tan(angle from
    vertical) = layer x |n.up| / sqrt(1 - (n.up)^2); 0 for faces looking up.
    The mesh is oriented outward by its signed volume. Units of the mesh."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces)
    vol = np.einsum("ij,ij->i", v[f[:, 0]], np.cross(v[f[:, 1]], v[f[:, 2]])).sum()
    fo = (f if vol >= 0 else f[:, ::-1])[np.asarray(face_idx, int)]
    if not len(fo):
        return 0.0
    n, _ = face_normals(v, fo)
    c = n @ (np.asarray(up, float) / np.linalg.norm(up))
    down = c < -1e-12
    if not down.any():
        return 0.0
    cd = np.clip(-c[down], 0, 1 - 1e-12)
    return float((layer * cd / np.sqrt(1 - cd * cd)).max())


OVERHANG_REACH = 0.5  # mesh units searched across for the layer below (overhang_steps); a step is at most this


def overhang_steps(vertices, faces, center, along, outward, half_extents, heights, step: float) -> dict:
    """Outward overhang from layer to layer of the part in the window region,
    in print pose (``+z`` up; the window given in that pose).

    At each height of ``heights`` (ascending; the slicing planes) rays are
    cast horizontally against the window's outward axis projected on the
    horizontal plane (``e_h``), every ``step`` across (``e_s``), from beyond the
    part; the first hit counts if it lies in ``window_region``. Each layer's
    front outline is the points (across, outward) of its hits, the solid lying
    behind them. A point of a layer overhangs by its distance to the solid of
    the layer below: 0 when it does not stand out beyond the layer below at its
    position, else the smallest distance to that layer's outline nearby (within
    ``OVERHANG_REACH``, which caps the value; a layer below with no hit in the
    region is the region's edge and is skipped); so a layer that grows sideways
    near a rounded edge counts its sideways growth, not the depth of the edge.
    Returns ``step_max`` (the largest, 0 if none; units of the mesh),
    ``at_height`` (the upper layer of that step) and ``pairs`` (points of a
    layer with a layer below in reach). ValueError if the outward axis is
    vertical."""
    v = np.asarray(vertices, float)
    c, ea, et, eo = groove_frame(center, along, outward)
    L, W, D = (float(x) for x in half_extents)
    eh = np.array([eo[0], eo[1], 0.0])
    if np.linalg.norm(eh) < 1e-6:
        raise ValueError("the outward axis is vertical in print pose")
    eh /= np.linalg.norm(eh)
    es = np.cross([0.0, 0.0, 1.0], eh)
    corners = np.array([c + i * L * ea + j * W * et + k * D * eo for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)])
    S = np.arange((corners @ es).min(), (corners @ es).max() + step / 2, step)
    start = max(float((corners @ eh).max()), float((v @ eh).max())) + step
    H = np.asarray(heights, float)
    HH, SS = np.meshgrid(H, S, indexing="ij")
    o = HH.reshape(-1, 1) * np.array([0, 0, 1.0]) + SS.reshape(-1, 1) * es + start * eh
    d = np.tile(-eh, (len(o), 1))
    m = _ray_mesh(v, faces)
    loc, ri, _ = m.ray.intersects_location(o, d, multiple_hits=True)
    dist = np.einsum("ij,ij->i", loc - o[ri], d[ri])
    first = np.full(len(o), np.inf)
    np.minimum.at(first, ri, dist)
    hit = np.flatnonzero(np.isfinite(first))
    p = o[hit] + first[hit, None] * d[hit]
    inreg = window_region(p, center, along, outward, half_extents)
    U = np.full(len(o), np.nan)
    U[hit[inreg]] = p[inreg] @ eh
    U = U.reshape(HH.shape)
    up, lo = U[1:], U[:-1]
    best = np.full(up.shape, np.inf)
    K = int(np.ceil(OVERHANG_REACH / step))
    for sh in range(-K, K + 1):
        below = np.full(lo.shape, np.nan)
        if sh >= 0:
            below[:, :lo.shape[1] - sh] = lo[:, sh:]
        else:
            below[:, -sh:] = lo[:, :sh]
        with np.errstate(invalid="ignore"):
            dd = np.hypot(sh * step, np.maximum(0.0, up - below))
        best = np.fmin(best, np.where(np.isfinite(below), dd, np.inf))
    rows = np.isfinite(lo).any(1)[:, None]  # a layer below with no hit in the region at all: the region's edge
    best = np.where(np.isinf(best), OVERHANG_REACH, best)  # nothing below within reach: at least the reach
    ok = np.isfinite(up) & rows
    if not ok.any():
        return {"step_max": 0.0, "at_height": None, "pairs": 0}
    i, j = np.unravel_index(np.argmax(np.where(ok, best, -np.inf)), best.shape)
    return {"step_max": float(best[i, j]), "at_height": float(H[i + 1]), "pairs": int(ok.sum())}


# --------------------------------------------------------------------------
# bounded solve
# --------------------------------------------------------------------------


def solve_deltas(keys, equations, delta_max: float, w: float, band: tuple[float, float],
                 fixed: dict | None = None):
    """Per-part retraction from joint equations ``delta_a + delta_b = rhs``.

    Minimises ``sum delta^2 + w * sum c(residual)`` with ``0 <= delta <= delta_max``
    over the free parts; parts in ``fixed`` keep their given value (moved to the
    right-hand side). ``equations`` = [(a, b, rhs)]. ``band = (lo, hi)``, with
    ``0 < lo <= hi``, is the accepted residual range ``[-lo, +hi]``: ``c(r) = r^2``
    for ``r >= 0`` and ``(hi / lo)^2 r^2`` for ``r < 0``, so ``-lo`` costs as much
    as ``+hi`` (``lo == hi`` is the plain symmetric penalty). Returns (deltas
    dict, residuals list in equation order, residual = delta_a + delta_b - rhs).

    The piecewise penalty is solved exactly as one bounded linear least-squares
    problem: with ``W = w (hi/lo)^2`` and a slack ``p_i >= 0`` per equation,
    ``min_p W ((r - p)^2 + g p^2)`` with ``g = rho / (1 - rho)``,
    ``rho = (lo/hi)^2``, equals ``W r^2`` for ``r <= 0`` and
    ``W rho r^2 = w r^2`` for ``r > 0``.
    """
    from scipy.optimize import lsq_linear

    lo, hi = (float(x) for x in band)
    if not (0 < lo <= hi):
        raise ValueError(f"solve_deltas: band must satisfy 0 < lo <= hi, got {band!r}")
    rho = (lo / hi) ** 2
    W = w / rho
    fixed = dict(fixed or {})
    free = [k for k in keys if k not in fixed]
    ix = {k: i for i, k in enumerate(free)}
    ns = len(equations) if rho < 1 else 0  # slack per equation; none for a symmetric band
    nf = len(free)
    rows, rhs = [], []
    for i, (a, b, r) in enumerate(equations):
        row = np.zeros(nf + ns)
        rr = r
        for k in (a, b):
            if k in ix:
                row[ix[k]] += 1
            else:
                rr -= fixed.get(k, 0.0)
        if ns:
            row[nf + i] = -1.0
        rows.append(row * np.sqrt(W))
        rhs.append(rr * np.sqrt(W))
    reg = np.zeros((nf + ns, nf + ns))
    reg[:nf, :nf] = np.eye(nf)
    if ns:
        reg[nf:, nf:] = np.eye(ns) * np.sqrt(W * rho / (1 - rho))
    A = np.vstack(rows + [reg])
    y = np.concatenate([rhs, np.zeros(nf + ns)])
    out = dict(fixed)
    if free:
        upper = np.r_[np.full(nf, float(delta_max)), np.full(ns, np.inf)]
        sol = lsq_linear(A, y, bounds=(np.zeros(nf + ns), upper), method="bvls", tol=1e-12)
        out.update({k: float(sol.x[ix[k]]) for k in free})
    res = [out.get(a, 0.0) + out.get(b, 0.0) - r for a, b, r in equations]
    return out, res
