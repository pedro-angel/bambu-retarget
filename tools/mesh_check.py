# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.5", "scipy==1.18.1", "trimesh==5.2.2", "embreex==4.4.0.post1", "manifold3d==4.0.0", "matplotlib==3.11.2"]
# ///
"""Mesh check and repair for a 3MF project or an STL.

    mesh_check.py check  <file.3mf|file.stl> [--scale S] [--json out.json]
    mesh_check.py repair <file.3mf|file.stl> --out <repaired.3mf> [--max-hole MM]

``check`` reports, per part:

* whether the mesh is closed: open edges (one triangle), non-manifold edges
  (more than two), edges whose two triangles disagree on which side is out,
  and closed bodies that are inside out;
* whether it has more triangles than its shape needs: the same shape is
  simplified within the slicer's own resolution (0.012 mm) and the counts are
  compared. ``--scale`` measures it at the printed size of a model that will be
  scaled, where fewer triangles are needed.

``repair`` closes the mesh and changes nothing else: every triangle that is not
itself a defect keeps its place, its order and its paint, and every other entry
of the 3MF is copied as it is. In this order:

1. repeated and collapsed triangles, and small loose flaps on an edge, go;
2. open edges closer than 0.01 mm are joined;
3. triangles are turned to agree with their neighbours, and an inside-out body
   is turned (a body inside another one is a cavity and stays);
4. bodies that share an edge or a vertex get their own copy of it (no shape
   change);
5. remaining holes up to ``--max-hole`` are closed with the smallest surface.

The result is checked again; if a part is still not closed, or a patch cuts
through the part, the tool says why, writes nothing and exits 1. The output is
always a 3MF: an STL cannot store two separate vertices at one place, so step 4
would be lost in it.

Exit status: 0 closed (or repaired), 1 not closed (or not repairable), 2 input
error. Too many triangles is a remark, not a failure.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

import inspect_3mf as I
import meshops as O

RESOLUTION = 0.012       # mm, BambuStudio's default "resolution": finer detail is dropped when slicing
HEAVY_RATIO = 10.0       # triangles / triangles needed above which a part is called heavy (a judgement:
HEAVY_COUNT = 1_000_000  # models that sliced and printed without trouble measured 1.0 to 5.3)
WELD = 0.01              # mm
MAX_HOLE = 5.0           # mm, largest extent of a hole that is closed unasked
MAX_LOOP = 800           # edges of one hole (the cost of closing it grows with the cube)
FLAP_AREA = 0.1          # a loose flap is at most this fraction of the part's area


def die(msg: str):
    print(f"mesh_check: {msg}", file=sys.stderr)
    raise SystemExit(2)


# ------------------------------------------------------------------ topology


def edge_table(faces):
    """Undirected edges of the faces: (edges E x 2, edge index of the half edges
    (3 F, face by face), +1 where the half edge runs low -> high, count per edge)."""
    f = np.asarray(faces, np.int64)
    h = f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    e, inv, cnt = np.unique(np.sort(h, 1), axis=0, return_inverse=True, return_counts=True)
    return e, inv.ravel(), np.where(h[:, 0] < h[:, 1], 1, -1), cnt


def _pairs(inv, cnt):
    """Half-edge index pairs of the edges with exactly two triangles."""
    order = np.argsort(inv, kind="stable")
    first = np.r_[0, np.cumsum(cnt)[:-1]][cnt == 2]
    return order[first], order[first + 1]


def _components(n: int, a, b) -> np.ndarray:
    return connected_components(coo_matrix((np.ones(len(a), bool), (a, b)), shape=(n, n)), directed=False)[1]


def _areas(v, f):
    return np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2


def _volumes(v, f, label, n):
    o = v.mean(0)
    a, b, c = (v[f[:, k]] - o for k in range(3))
    return np.bincount(label, np.einsum("ij,ij->i", a, np.cross(b, c)) / 6, n)


def inside_out(v, f) -> list[np.ndarray]:
    """Face indices of each closed body whose faces point inwards and that does
    not lie inside another body (there it is a cavity)."""
    if len(f) == 0:
        return []
    _, inv, _, cnt = edge_table(f)
    a, b = _pairs(inv, cnt)
    lab = _components(len(f), a // 3, b // 3)
    n = lab.max() + 1
    closed = np.bincount(lab, (cnt[inv].reshape(-1, 3) == 1).any(1), n) == 0
    vol = _volumes(v, f, lab, n)
    out = []
    for c in np.where(closed & (vol < 0))[0]:
        fc = np.where(lab == c)[0]
        others = f[(lab != c) & (vol[lab] > 0)]
        if len(others) and abs(O.winding_number(v, others, v[f[fc[0]]].mean(0)[None])[0]) > 0.5:
            continue
        out.append(fc)
    return out


def defects(v, f) -> dict:
    """Counts of what keeps a mesh from being closed (all zero: closed)."""
    _, inv, sgn, cnt = edge_table(f)
    a, b = _pairs(inv, cnt)
    d = {"open_edges": int((cnt == 1).sum()), "non_manifold_edges": int((cnt > 2).sum()),
         "disagreeing_edges": int((sgn[a] == sgn[b]).sum()),
         "collapsed_triangles": int(((f[:, 0] == f[:, 1]) | (f[:, 1] == f[:, 2]) | (f[:, 2] == f[:, 0])).sum())}
    d["inside_out_bodies"] = len(inside_out(v, f)) if not d["disagreeing_edges"] else 0
    return d


def triangles_needed(v, f, tol: float) -> int | None:
    """Triangles left when the shape is simplified within ``tol``; None for a
    mesh that is not closed."""
    import manifold3d as M

    try:
        return M.Manifold(M.Mesh64(np.asarray(v, np.float64), np.asarray(f, np.uint64))).simplify(tol).num_tri()
    except M.ManifoldError:
        return None


# ------------------------------------------------------------------ repair


class Unrepairable(Exception):
    pass


def _drop_repeats(f, src):
    """Without collapsed triangles; of triangles on the same three vertices one
    stays when the surface around needs it, none when it is a loose double sheet."""
    keep = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])
    f, src = f[keep], src[keep]
    _, inv, cnt = np.unique(np.sort(f, 1), axis=0, return_inverse=True, return_counts=True)
    inv = inv.ravel()
    if (cnt == 1).all():
        return f, src
    _, einv, _, ecnt = edge_table(f)
    ecnt = ecnt[einv].reshape(-1, 3)
    keep = np.ones(len(f), bool)
    for g in np.where(cnt > 1)[0]:
        same = np.where(inv == g)[0]
        others = ecnt[same[0]] - len(same)
        keep[same] = False
        if (others % 2 == 1).sum() >= 2:
            keep[same[0]] = True
    return f[keep], src[keep]


def _drop_flaps(v, f, src):
    """Without the small sheets that hang from an edge which already has its two
    triangles (they have open edges of their own)."""
    while True:
        _, inv, _, cnt = edge_table(f)
        c3 = cnt[inv].reshape(-1, 3)
        if not (c3 > 2).any():
            return f, src
        a, b = _pairs(inv, cnt)
        lab = _components(len(f), a // 3, b // 3)
        n = lab.max() + 1
        area = np.bincount(lab, _areas(v, f), n)
        hangs = (np.bincount(lab, (c3 == 1).any(1), n) > 0) & (np.bincount(lab, ((c3 > 2) & (c3 % 2 == 1)).any(1), n) > 0)
        cand = np.where(hangs & (area <= FLAP_AREA * area.sum()))[0]
        if len(cand) == 0:
            return f, src
        keep = lab != cand[np.argmin(area[cand])]
        f, src = f[keep], src[keep]


def _weld(v, f, tol: float):
    """Faces with the vertices on open edges joined where closer than tol (the
    lowest vertex index stands for the group; no coordinate changes)."""
    e, _, _, cnt = edge_table(f)
    b = np.unique(e[cnt == 1])
    if len(b) == 0:
        return f
    p = cKDTree(v[b]).query_pairs(tol, output_type="ndarray")
    if len(p) == 0:
        return f
    lab = _components(len(b), p[:, 0], p[:, 1])
    low = np.full(lab.max() + 1, len(v))
    np.minimum.at(low, lab, b)
    to = np.arange(len(v))
    to[b] = low[lab]
    return to[f]


def _orient(v, f):
    """Faces turned so that the two triangles of every edge agree; in each sheet
    the side with more area keeps its orientation. (faces, turned mask)"""
    _, inv, sgn, cnt = edge_table(f)
    a, b = _pairs(inv, cnt)
    n = len(f)
    fa, fb, agree = a // 3, b // 3, sgn[a] != sgn[b]
    # node i: face i as it is; node i + n: face i turned
    lab = _components(2 * n, np.r_[fa, fa + n], np.r_[np.where(agree, fb, fb + n), np.where(agree, fb + n, fb)])
    keep, turn = lab[:n], lab[n:]
    if (keep == turn).any():
        raise Unrepairable("a surface with only one side (no inside can be told)")
    area = np.bincount(keep, _areas(v, f), lab.max() + 1)
    turned = area[turn] > area[keep]
    tie = area[turn] == area[keep]
    turned[tie] = turn[tie] < keep[tie]
    f = f.copy()
    f[turned] = f[turned][:, [0, 2, 1]]
    return f, turned


def _split(v, f):
    """(vertex source, faces) with a copy of each vertex for every separate fan
    of triangles around it. At an edge with more than two triangles, each two
    that enclose material between them stay joined."""
    e, inv, sgn, cnt = edge_table(f)
    a, b = _pairs(inv, cnt)
    pa, pb = [a], [b]
    order = np.argsort(inv, kind="stable")
    first = np.r_[0, np.cumsum(cnt)[:-1]]
    for i in np.where(cnt > 2)[0]:
        hs = order[first[i]:first[i] + cnt[i]]
        d = v[e[i, 1]] - v[e[i, 0]]
        w = v[f[hs // 3, (hs % 3 + 2) % 3]] - v[e[i, 0]]
        w = w - np.outer(w @ d, d) / max(d @ d, 1e-300)
        u = w[np.argmax(np.linalg.norm(w, axis=1))]
        ang = np.arctan2(np.cross(np.broadcast_to(u, w.shape), w) @ d / max(np.linalg.norm(d), 1e-300), w @ u)
        ring = [int(h) for h in hs[np.argsort(ang, kind="stable")]]
        # material lies from a high -> low triangle on to the next low -> high one, turning about the edge
        found = True
        while found and len(ring) > 1:
            found = False
            for k in range(len(ring)):
                x, y = ring[k], ring[(k + 1) % len(ring)]
                if sgn[x] < 0 < sgn[y]:
                    pa.append([x]), pb.append([y])
                    ring = [h for h in ring if h not in (x, y)]
                    found = True
                    break
    a, b = np.concatenate(pa).astype(int), np.concatenate(pb).astype(int)
    # half edge h of a face runs from corner h to the next corner of that face
    nxt = lambda h: h // 3 * 3 + (h % 3 + 1) % 3  # noqa: E731
    same = sgn[a] == sgn[b]
    ca = np.r_[a, nxt(a)]
    cb = np.r_[np.where(same, b, nxt(b)), np.where(same, nxt(b), b)]
    fan = _components(3 * len(f), ca, cb)
    corner_v = f.ravel()
    lead = np.unique(fan, return_index=True)[1]      # one corner per fan
    fan_v = corner_v[lead]
    # the first fan of a vertex keeps its index, the others get new ones at the end
    order = np.lexsort((lead, fan_v))
    is_first = np.r_[True, fan_v[order][1:] != fan_v[order][:-1]]
    new = np.empty(len(lead), int)
    new[order[is_first]] = fan_v[order[is_first]]
    extra = order[~is_first]
    new[extra] = len(v) + np.arange(len(extra))
    return np.r_[np.arange(len(v)), fan_v[extra]], new[fan].reshape(-1, 3)


def _rejoin_open(v_source, f):
    """Faces with the open copies of a vertex joined again: two holes that touch
    at a corner are two loops through one vertex, not one loop through copies."""
    e, _, _, cnt = edge_table(f)
    b = np.unique(e[cnt == 1])
    to = np.arange(len(v_source))
    _, first, inv = np.unique(v_source[b], return_index=True, return_inverse=True)
    to[b] = b[first[inv.ravel()]]
    return to[f]


def hole_loops(f) -> list[np.ndarray]:
    """Vertex loops of the open edges, each through a vertex once, in the
    direction a patch must run."""
    _, inv, _, cnt = edge_table(f)
    f = np.asarray(f)
    nxt: dict[int, list] = {}
    for h in np.where(cnt[inv] == 1)[0]:
        nxt.setdefault(int(f[h // 3, (h % 3 + 1) % 3]), []).append(int(f[h // 3, h % 3]))
    loops = []
    while nxt:
        path = [next(iter(nxt))]
        while path:
            out = nxt.get(path[-1])
            if not out:
                raise Unrepairable("open edges that do not form a loop")
            t = out.pop()
            if not out:
                del nxt[path[-1]]
            if t in path:
                k = path.index(t)
                loops.append(np.array(path[k:]))
                path = path[:k + 1] if k else []
            else:
                path.append(t)
    return loops


def patch(p) -> np.ndarray:
    """Triangles (indices into the closed loop p) of the smallest surface that
    spans it; of equal surfaces, the one with the shortest edges."""
    n = len(p)
    p = p - p.mean(0)
    size = float(np.ptp(p, 0).max()) or 1.0
    p = p / size
    d2 = ((p[:, None] - p[None]) ** 2).sum(-1)
    cost, pick = np.zeros((n, n)), np.zeros((n, n), int)
    for gap in range(2, n):
        for i in range(n - gap):
            j = i + gap
            k = np.arange(i + 1, j)
            area = np.linalg.norm(np.cross(p[k] - p[i], p[j] - p[i]), axis=1) / 2
            c = cost[i, k] + cost[k, j] + area + 1e-6 * (d2[i, k] + d2[k, j])
            m = int(np.argmin(c))
            cost[i, j], pick[i, j] = c[m], k[m]
    out, todo = [], [(0, n - 1)]
    while todo:
        i, j = todo.pop()
        if j - i > 1:
            k = int(pick[i, j])
            out.append((i, k, j))
            todo += [(i, k), (k, j)]
    return np.array(out, int).reshape(-1, 3)


def repair(vertices, faces, scale: float = 1.0, max_hole: float = MAX_HOLE) -> dict:
    """Closed version of a mesh. ``scale`` is final millimetres per mesh unit.

    Returns ``vertex_source`` (index of the input vertex each output vertex
    copies), ``faces``, ``face_source`` (input triangle, or -1 - t for a patch
    triangle beside input triangle t), ``turned`` (mask) and ``done`` (counts).
    Raises Unrepairable with the reason."""
    v = np.asarray(vertices, float)
    f = np.asarray(faces, np.int64)
    src = np.arange(len(f))
    n_in = len(f)

    open_before = defects(v, f)
    f, src = _drop_repeats(f, src)
    f, src = _drop_flaps(v, f, src)
    f = _weld(v, f, WELD / scale)
    f, src = _drop_repeats(f, src)
    f, src = _drop_flaps(v, f, src)
    if len(f) == 0:
        raise Unrepairable("nothing is left once loose sheets are removed")
    removed = n_in - len(f)
    f, turned = _orient(v, f)

    vsrc, f = _split(v, f)
    v = v[vsrc]
    f = _rejoin_open(vsrc, f)

    # the triangle on each open edge, by the edge's end vertex, gives its paint to the patch
    _, inv, _, cnt = edge_table(f)
    h = np.where(cnt[inv] == 1)[0]
    beside = dict(zip(f[h // 3, (h % 3 + 1) % 3].tolist(), src[h // 3].tolist()))
    new_f, new_src, sizes, starts = [], [], [], []
    for loop in hole_loops(f):
        if len(loop) > MAX_LOOP:
            raise Unrepairable(f"a hole with {len(loop)} edges (limit {MAX_LOOP})")
        t = loop[patch(v[loop])]
        sizes.append(float(np.linalg.norm(np.ptp(v[loop], 0))) * scale)
        starts.append(len(f) + sum(map(len, new_f)))
        new_f.append(t)
        new_src += [-1 - beside[int(x)] for x in t[:, 0]]
    if new_f:
        f = np.vstack([f, *new_f])
        src = np.r_[src, new_src]
        turned = np.r_[turned, np.zeros(len(new_src), bool)]
        again, f = _split(v, f)
        v, vsrc = v[again], vsrc[again]

    # a loose sheet closed on itself encloses nothing: it goes, and its outline was no hole
    _, inv, _, cnt = edge_table(f)
    a, b = _pairs(inv, cnt)
    lab = _components(len(f), a // 3, b // 3)
    area = np.bincount(lab, _areas(v, f))
    vol = _volumes(v, f, lab, len(area))
    solid = np.abs(vol) > 1e-6 * area ** 1.5
    if not solid.any():
        raise Unrepairable("it encloses no volume")
    k = solid[lab]
    holes = [size for size, i in zip(sizes, starts) if k[i]]
    if holes and max(holes) > max_hole:
        raise Unrepairable(f"a hole of {max(holes):.1f} mm, above --max-hole {max_hole:g}; closing it would guess the "
                           f"missing shape, so look at it first, then pass a larger --max-hole")
    removed += int((~k & (src >= 0)).sum())
    f, src, turned = f[k], src[k], turned[k]

    bodies = inside_out(v, f)
    for fc in bodies:
        f[fc] = f[fc][:, [0, 2, 1]]
        turned[fc] = ~turned[fc]

    left = {k: n for k, n in defects(v, f).items() if n}
    if left:
        raise Unrepairable("still not closed after the repair: " + ", ".join(f"{n} {k}" for k, n in left.items()))
    fresh = src < 0
    if fresh.any():
        # separated copies at one place count as one vertex here: they touch, they do not cross
        at, same = np.unique(v, axis=0, return_inverse=True)
        g = same.ravel()[f]
        old_edges = {tuple(x) for x in O.unique_edges(g[~fresh]).tolist()}
        edges = O.unique_edges(g)
        bad = [1 for e, t in O.edge_crossings(at, g, edges) if fresh[t] or tuple(edges[e].tolist()) not in old_edges]
        if bad:
            raise Unrepairable("the patch over a hole would cut through the part")

    used = np.zeros(len(v), bool)
    used[f] = True
    renum = np.cumsum(used) - 1
    f, vsrc = renum[f], vsrc[used]
    copies = len(vsrc) - len(np.unique(vsrc))
    return {"vertex_source": vsrc, "faces": f, "face_source": src, "turned": turned,
            "done": {"before": open_before, "removed_triangles": int(removed), "copied_vertices": int(copies),
                     "turned_triangles": int(turned.sum()), "holes_closed_mm": sorted((round(x, 3) for x in holes), reverse=True),
                     "added_triangles": int((src < 0).sum())}}


# ------------------------------------------------------------------ files


class Item:
    """A mesh and the parts that use it."""

    def __init__(self, path, mid, keys, name, v, f, scale):
        self.path, self.id, self.keys, self.name = path, mid, keys, name
        self.v, self.f, self.scale = v, f, scale


def read_items(path: Path) -> list[Item]:
    if not path.is_file():
        die(f"file not found: {path}")
    if path.suffix.lower() == ".stl":
        import trimesh

        try:
            m = trimesh.load_mesh(path, process=False)
        except Exception as e:
            die(f"{path.name}: not a readable STL ({e})")
        if len(m.faces) == 0:
            die(f"{path.name}: no triangles")
        # an STL repeats every vertex per triangle: equal coordinates are one vertex
        v, inv = np.unique(np.asarray(m.vertices, float), axis=0, return_inverse=True)
        return [Item("", 1, ["1:0"], path.stem, v, inv.ravel()[np.asarray(m.faces)], 1.0)]
    if path.suffix.lower() != ".3mf":
        die(f"{path.name}: only .3mf and .stl are read")
    try:
        objs, _ = I.load_project(str(path))
    except (zipfile.BadZipFile, KeyError, ValueError) as e:
        die(f"{path.name}: not a readable 3MF ({e})")
    items: dict[tuple, Item] = {}
    for o in objs:
        for p in o.parts:
            scale = abs(float(np.linalg.det(p.print_tf[:3, :3]))) ** (1 / 3)
            it = items.get((p.mesh_path, p.part_id))
            if it is None:
                if len(p.faces) == 0:
                    die(f"part {p.key} has no triangles")
                items[(p.mesh_path, p.part_id)] = Item(p.mesh_path, p.part_id, [p.key], p.name, p.verts, p.faces, scale)
            else:
                it.keys.append(p.key)
                it.scale = max(it.scale, scale)
    if not items:
        die(f"{path.name}: no parts on any plate")
    return list(items.values())


VERT_ROW = re.compile(r"<vertex\b[^>]*/>")
TRI_ROW = re.compile(r"<triangle\b[^>]*/>")
V_ATTR = re.compile(r'\s*\bv([123])="\d+"')
PAINT = re.compile(r'\bpaint_color="([^"]*)"')


def rewrite_mesh(block: str, res: dict, what: str) -> str:
    """The <object> text with the repaired mesh; rows keep their own text."""
    def section(tag):
        a, b = block.find(f"<{tag}"), block.find(f"</{tag}>")
        if min(a, b) < 0:
            die(f"{what}: no <{tag}> section")
        return block.index(">", a) + 1, b

    (v0, v1), (t0, t1) = section("vertices"), section("triangles")
    vrows, trows = VERT_ROW.findall(block, v0, v1), TRI_ROW.findall(block, t0, t1)
    if len(vrows) <= res["vertex_source"].max() or len(trows) <= res["face_source"].max():
        die(f"{what}: the mesh is written in a form this tool does not rewrite")

    def extra(t):  # attributes other than the vertices, as written
        return V_ATTR.sub("", trows[t])[len("<triangle"):-2].strip()

    out = []
    for (a, b, c), s in zip(res["faces"].tolist(), res["face_source"].tolist()):
        if s >= 0:
            x = extra(s)
        else:
            m = PAINT.search(trows[-1 - s])  # a longer code paints part of a triangle: it does not carry over
            x = m.group(0) if m and len(m.group(1)) <= 2 else ""
        out.append(f'<triangle v1="{a}" v2="{b}" v3="{c}"{" " + x if x else ""}/>')
    vs = "\n".join(vrows[i] for i in res["vertex_source"].tolist())
    return block[:v0] + "\n" + vs + "\n" + block[v1:t0] + "\n" + "\n".join(out) + "\n" + block[t1:]


OBJECT = re.compile(r'<object\s[^>]*?\bid="(\d+)".*?</object>', re.S)


def write_3mf(src: Path, out: Path, repaired: dict[tuple, dict]) -> None:
    with zipfile.ZipFile(src) as zin:
        texts = {}
        for path in {p for p, _ in repaired}:
            done = set()

            def sub(m, path=path, done=done):
                key = (path, int(m.group(1)))
                if key not in repaired or "<mesh" not in m.group(0):
                    return m.group(0)
                done.add(key)
                return rewrite_mesh(m.group(0), repaired[key], f"mesh {key[1]} in {path}")

            texts[path] = OBJECT.sub(sub, zin.read(path).decode("utf-8"))
            missing = {k for k in repaired if k[0] == path} - done
            if missing:
                die(f"mesh {sorted(missing)[0][1]} not found in {path}")
        tmp = out.with_name(out.name + ".tmp")
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
                for i in zin.infolist():
                    zout.writestr(i, texts[i.filename].encode() if i.filename in texts else zin.read(i),
                                  compress_type=i.compress_type)
            tmp.replace(out)
        finally:
            tmp.unlink(missing_ok=True)


CONTENT_TYPES = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                 '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                 '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                 '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
RELS = ('<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel-1" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')


def write_plain_3mf(out: Path, v, f) -> None:
    rows = "\n".join(f'<vertex x="{x!r}" y="{y!r}" z="{z!r}"/>' for x, y, z in v.tolist())
    tris = "\n".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in f.tolist())
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("3D/3dmodel.model",
                   '<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xmlns="%s"><resources>'
                   '<object id="1" type="model"><mesh><vertices>\n%s\n</vertices><triangles>\n%s\n</triangles></mesh>'
                   '</object></resources><build><item objectid="1"/></build></model>' % (I.NS["m"], rows, tris))


# ------------------------------------------------------------------ commands


def measure(it: Item, extra_scale: float = 1.0) -> dict:
    d = defects(it.v, it.f)
    n = len(it.f)
    need = triangles_needed(it.v, it.f, RESOLUTION / (it.scale * extra_scale))
    ratio = n / need if need else None
    return {"parts": it.keys, "name": it.name, "triangles": n, "closed": not any(d.values()), "defects": d,
            "triangles_needed": need, "ratio": round(ratio, 2) if ratio else None,
            "heavy": n > HEAVY_COUNT or bool(ratio and ratio >= HEAVY_RATIO)}


def cmd_check(args) -> int:
    rows = [measure(it, args.scale) for it in read_items(args.file)]
    print(f"{'part':<14}{'triangles':>10}{'needed':>10}{'ratio':>7}  mesh")
    for r in rows:
        bad = ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in r["defects"].items() if n)
        ratio = "-" if r["ratio"] is None else f"{r['ratio']:.1f}"
        print(f"{'+'.join(r['parts']):<14}{r['triangles']:>10}{r['triangles_needed'] or '-':>10}{ratio:>7}  "
              f"{'closed' if r['closed'] else 'NOT CLOSED: ' + bad}{'; MANY TRIANGLES' if r['heavy'] else ''}  ({r['name']})")
    bad = [r for r in rows if not r["closed"]]
    print(f"{len(rows)} meshes, {sum(r['triangles'] for r in rows)} triangles; {len(bad)} not closed; "
          f"{sum(r['heavy'] for r in rows)} with many more triangles than the shape needs at {RESOLUTION} mm")
    if args.json:
        args.json.write_text(json.dumps({"file": args.file.name, "scale": args.scale, "meshes": rows}, indent=1) + "\n")
    return 1 if bad else 0


def cmd_repair(args) -> int:
    if args.out.suffix.lower() != ".3mf":
        die("--out must be a .3mf (an STL cannot store the separated vertices)")
    if args.out.exists():
        die(f"{args.out} already exists")
    items = read_items(args.file)
    stl = args.file.suffix.lower() == ".stl"
    if not stl:
        with zipfile.ZipFile(args.file) as z:
            if any(n.endswith(".gcode") for n in z.namelist()):
                die("the 3MF holds G-code sliced from the unrepaired mesh; repair the project it was sliced from")
    repaired, failed = {}, 0
    for it in items:
        if not any(defects(it.v, it.f).values()):
            continue
        key = "+".join(it.keys)
        try:
            res = repair(it.v, it.f, it.scale, args.max_hole)
        except Unrepairable as e:
            print(f"{key} ({it.name}): NOT REPAIRED: {e}")
            failed += 1
            continue
        repaired[(it.path, it.id)] = res
        d = res["done"]
        print(f"{key} ({it.name}): {d['removed_triangles']} triangles removed, {d['added_triangles']} added in "
              f"{len(d['holes_closed_mm'])} holes{' (largest %.2f mm)' % d['holes_closed_mm'][0] if d['holes_closed_mm'] else ''}, "
              f"{d['turned_triangles']} turned, {d['copied_vertices']} shared vertices separated")
        nv = it.v[res["vertex_source"]]
        shift = np.abs((nv.min(0) + nv.max(0) - it.v.min(0) - it.v.max(0)) / 2).max() * it.scale
        if shift > 0.001:
            print(f"  note: the part's centre moved {shift:.3f} mm, so the assembly view shows it that much off")
    if failed:
        print(f"{failed} of {len(items)} meshes could not be repaired; nothing written")
        return 1
    if not repaired and not stl:
        print("every mesh is already closed; nothing written")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if stl:
        res = repaired.get(("", 1))
        it = items[0]
        write_plain_3mf(args.out, it.v[res["vertex_source"]] if res else it.v, res["faces"] if res else it.f)
    else:
        write_3mf(args.file, args.out, repaired)
    # the file as written, read again
    bad = [it for it in read_items(args.out) if any(defects(it.v, it.f).values())]
    if bad:
        args.out.unlink()
        die(f"the written file does not read back closed (mesh {bad[0].id}); removed")
    print(f"wrote {args.out}: all {len(items)} meshes closed")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("check", help="report open meshes and needless triangles")
    c.add_argument("file", type=Path)
    c.add_argument("--scale", type=float, default=1.0, help="factor the model will be printed at (default 1)")
    c.add_argument("--json", type=Path)
    r = sp.add_parser("repair", help="write a 3MF with closed meshes")
    r.add_argument("file", type=Path)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--max-hole", type=float, default=MAX_HOLE, help="largest hole to close, mm (default %(default)s)")
    args = ap.parse_args(argv)
    if args.cmd == "check":
        if not args.scale > 0:
            die("--scale must be above 0")
        return cmd_check(args)
    return cmd_repair(args)


if __name__ == "__main__":
    sys.exit(main())
