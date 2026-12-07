# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.5", "scipy==1.18.1", "trimesh==5.2.2", "matplotlib==3.11.2"]
# ///
"""Geometry inspection for multi-part Bambu Studio 3MF projects.

Reads a Bambu Studio project 3MF (treated as untrusted data: it is only read
with ``zipfile`` and parsed as XML/text, nothing in it is executed) and reports,
for every object and part:

* print pose  - each part as placed on its plate, in plate-local coordinates
  (bbox, Z height, whether it touches the bed, triangle count, watertightness,
  volume);
* assembled pose - the pose stored in ``Metadata/model_settings.config``
  ``<assemble>`` (Bambu Studio "assembly view"), the up axis of the assembled
  figure, overall bbox and height of the normal parts;
* mating interfaces - for every pair of normal parts whose assembled bboxes come
  within ``--pair-margin`` mm: mating area, signed gap distribution,
  interpenetration depth, mating-normal orientation mapped back to each part's
  print pose (vertical walls vs horizontal faces), and a joint-shape guess;
* small features - minimum bbox dimension and a ray-based local-thickness
  distribution per part (print pose);
* optionally a point-splat render of the assembled pose (4 views) and a
  per-part gallery in print pose.

The stored assembly is checked for coherence (normal parts isolated from all
others are listed and a warning is raised). When it is missing or wrong, pass
``--poses`` with poses reconstructed by ``fit_assembly.py``.

Transform semantics (verified against BambuStudio src/libslic3r/Format/bbs_3mf.cpp
and src/libslic3r/Model.cpp):

* 3MF ``transform`` strings are 4x3 row-major with row vectors
  ``[x y z 1] . M``; ``<assemble_item>`` transforms are written column by column
  of the 3x4 column-vector matrix, which is the same 12-number layout.
* Print pose of a part:      ``Build_item . Component . v``.
* Assembled pose of a part:  ``InstanceAssemble . VolumeAssemble . (v - c)``
  where ``c`` is the bbox centre of the part's raw vertices (Bambu centres each
  volume mesh on load, ``ModelVolume::center_geometry_after_creation``), and
  ``volume_id`` indexes the object's volumes in ``<components>`` order.
* Plate ``i`` (0-based) has its origin at ``(col*W*1.2, -row*D*1.2)`` with
  ``cols = ceil(sqrt(n_plates))`` and W, D the printable-area size
  (``LOGICAL_PART_PLATE_GAP = 1/5`` in PartPlate.hpp).

Example::

    uv run tools/inspect_3mf.py model.3mf --json out.json --render out.png \
        --target-height 50
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

import numpy as np
import trimesh
from scipy.spatial import cKDTree

NS = {
    "m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
    "p": "http://schemas.microsoft.com/3dmanufacturing/production/2015/06",
}
P_PATH = "{%s}path" % NS["p"]
PLATE_GAP = 1.0 / 5.0  # BambuStudio LOGICAL_PART_PLATE_GAP
BED_TOL = 0.05  # mm, "touches the bed" tolerance

# --------------------------------------------------------------------------
# Transform helpers
# --------------------------------------------------------------------------


def parse_3mf_transform(s: str | None) -> np.ndarray:
    """3MF 12-number row-vector transform -> 4x4 column-vector matrix."""
    m = np.eye(4)
    if not s:
        return m
    v = [float(x) for x in s.split()]
    if len(v) != 12:
        raise ValueError(f"bad 3MF transform: {s!r}")
    m[:3, :3] = np.array(v[:9]).reshape(3, 3).T
    m[:3, 3] = v[9:12]
    return m


def parse_4x4_rowmajor(s: str) -> np.ndarray:
    """Bambu config 'matrix' metadata (16 numbers, row-major column-vector)."""
    return np.array([float(x) for x in s.split()]).reshape(4, 4)


def apply(m: np.ndarray, pts: np.ndarray) -> np.ndarray:
    return pts @ m[:3, :3].T + m[:3, 3]


def normal_matrix(m: np.ndarray) -> np.ndarray:
    """Matrix that maps normals (inverse transpose of the linear part)."""
    return np.linalg.inv(m[:3, :3]).T


def unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n == 0, 1, n)


# --------------------------------------------------------------------------
# Data model
# --------------------------------------------------------------------------


@dataclass
class Part:
    object_id: int  # top-level object id in 3dmodel.model
    volume_index: int  # index among the object's components (= Bambu volume_id)
    part_id: int  # sub-object id (objectid of the component)
    name: str
    subtype: str
    mesh_path: str
    comp_tf: np.ndarray
    verts: np.ndarray | None = None  # raw vertices (file coordinates)
    faces: np.ndarray | None = None
    print_tf: np.ndarray | None = None  # raw -> plate-local print pose
    asm_tf: np.ndarray | None = None  # raw -> assembled pose
    asm_known: bool = False
    info: dict = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.object_id}:{self.volume_index}"

    @property
    def label(self) -> str:
        return f"obj{self.object_id}/v{self.volume_index} {self.name}"


@dataclass
class Obj:
    id: int
    name: str
    build_tf: np.ndarray
    plate: int | None
    parts: list[Part]
    inst_asm_tf: np.ndarray | None = None


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------

VERT_RE = re.compile(rb'<vertex\s+x="([^"]+)"\s+y="([^"]+)"\s+z="([^"]+)"')
TRI_RE = re.compile(rb'<triangle\s+v1="(\d+)"\s+v2="(\d+)"\s+v3="(\d+)"')
OBJ_RE = re.compile(rb'<object\s[^>]*?\bid="(\d+)"')
VERT_TAG = re.compile(rb"<vertex[\s/>]")
TRI_TAG = re.compile(rb"<triangle[\s/>]")


def parse_mesh_file(data: bytes) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """Return {object id: (vertices Nx3, faces Mx3)} for every mesh object.

    Uses a regex fast path (Bambu writes ``x y z`` / ``v1 v2 v3`` first) and
    falls back to ElementTree when the counts do not match.
    """
    out: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    starts = [(m.start(), int(m.group(1))) for m in OBJ_RE.finditer(data)]
    for i, (pos, oid) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(data)
        chunk = data[pos:end]
        if b"<mesh" not in chunk:
            continue
        vs = VERT_RE.findall(chunk)
        ts = TRI_RE.findall(chunk)
        if len(vs) != len(VERT_TAG.findall(chunk)) or len(ts) != len(TRI_TAG.findall(chunk)):
            out[oid] = _parse_mesh_et(chunk)
            continue
        v = np.array(vs, dtype=np.float64).reshape(-1, 3)
        f = np.array(ts, dtype=np.int64).reshape(-1, 3)
        out[oid] = (v, f)
    return out


def _parse_mesh_et(chunk: bytes) -> tuple[np.ndarray, np.ndarray]:
    end = chunk.find(b"</object>")
    xml = chunk[: end + len(b"</object>")] if end >= 0 else chunk
    el = ET.fromstring(xml.replace(b"<object", b'<object xmlns="%s" xmlns:p="%s"' % (NS["m"].encode(), NS["p"].encode()), 1))
    v = [[float(x.get(k)) for k in "xyz"] for x in el.iter("{%s}vertex" % NS["m"])]
    f = [[int(x.get(k)) for k in ("v1", "v2", "v3")] for x in el.iter("{%s}triangle" % NS["m"])]
    return np.array(v, float).reshape(-1, 3), np.array(f, np.int64).reshape(-1, 3)


def load_project(path: str) -> tuple[list[Obj], dict]:
    """Parse the 3MF into objects/parts with print and assembled transforms."""
    meta: dict = {"warnings": []}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        root = ET.fromstring(z.read("3D/3dmodel.model"))
        for md in root.findall("m:metadata", NS):
            if md.get("name") in ("Application", "BambuStudio:3mfVersion", "Title", "Designer"):
                meta[md.get("name")] = (md.text or "").strip()
        cfg = ET.fromstring(z.read("Metadata/model_settings.config")) if "Metadata/model_settings.config" in names else None
        proj = json.loads(z.read("Metadata/project_settings.config")) if "Metadata/project_settings.config" in names else {}

        # --- part metadata from model_settings.config
        part_meta: dict[tuple[int, int], dict] = {}
        obj_names: dict[int, str] = {}
        plates: dict[int, int] = {}
        inst_asm: dict[int, np.ndarray] = {}
        vol_asm: dict[tuple[int, int], np.ndarray] = {}
        n_plates = 0
        if cfg is not None:
            for o in cfg.findall("object"):
                oid = int(o.get("id"))
                for md in o.findall("metadata"):
                    if md.get("key") == "name":
                        obj_names[oid] = md.get("value")
                for p in o.findall("part"):
                    d = {"subtype": p.get("subtype", "normal_part")}
                    for md in p.findall("metadata"):
                        if md.get("key") == "name":
                            d["name"] = md.get("value")
                        elif md.get("key") == "matrix":
                            d["matrix"] = parse_4x4_rowmajor(md.get("value"))
                    part_meta[(oid, int(p.get("id")))] = d
            for pl in cfg.findall("plate"):
                n_plates += 1
                pid = None
                for md in pl.findall("metadata"):
                    if md.get("key") == "plater_id":
                        pid = int(md.get("value"))
                for mi in pl.findall("model_instance"):
                    for md in mi.findall("metadata"):
                        if md.get("key") == "object_id":
                            plates[int(md.get("value"))] = pid
            asm = cfg.find("assemble")
            if asm is not None:
                for it in asm.findall("assemble_item"):
                    oid = int(it.get("object_id"))
                    tf = parse_3mf_transform(it.get("transform"))
                    if it.get("volume_id") is not None:
                        vol_asm[(oid, int(it.get("volume_id")))] = tf
                    elif int(it.get("instance_id", "0")) == 0:
                        inst_asm[oid] = tf

        # --- bed geometry
        area = proj.get("printable_area") or ["0x0", "256x0", "256x256", "0x256"]
        pts = np.array([[float(c) for c in a.split("x")] for a in area])
        bed_w, bed_d = np.ptp(pts[:, 0]), np.ptp(pts[:, 1])
        cols = max(1, math.ceil(math.sqrt(max(n_plates, 1))))
        meta.update(bed_size=[bed_w, bed_d], plate_count=n_plates, plate_cols=cols,
                    plate_pitch=[bed_w * (1 + PLATE_GAP), bed_d * (1 + PLATE_GAP)],
                    bed_min=pts.min(0).tolist())

        def plate_origin(plate_id: int | None) -> np.ndarray:
            if plate_id is None:
                return np.zeros(3)
            i = plate_id - 1
            r, c = divmod(i, cols)
            return np.array([c * bed_w * (1 + PLATE_GAP), -r * bed_d * (1 + PLATE_GAP), 0.0])

        # --- objects, components, build
        build = {}
        for it in root.findall("m:build/m:item", NS):
            build.setdefault(int(it.get("objectid")), parse_3mf_transform(it.get("transform")))
        objs: list[Obj] = []
        mesh_cache: dict[str, dict] = {}
        for o in root.findall("m:resources/m:object", NS):
            oid = int(o.get("id"))
            if oid not in build:
                continue
            comps = o.findall("m:components/m:component", NS)
            parts: list[Part] = []
            if not comps and o.find("m:mesh", NS) is not None:
                comps = [None]
            for vi, c in enumerate(comps):
                if c is None:
                    mpath, sub_id, ctf = "3D/3dmodel.model", oid, np.eye(4)
                else:
                    mpath = (c.get(P_PATH) or "/3D/3dmodel.model").lstrip("/")
                    sub_id = int(c.get("objectid"))
                    ctf = parse_3mf_transform(c.get("transform"))
                pm = part_meta.get((oid, sub_id), {})
                part = Part(oid, vi, sub_id, pm.get("name", f"part{sub_id}"),
                            pm.get("subtype", "normal_part"), mpath, ctf)
                if mpath not in mesh_cache:
                    mesh_cache[mpath] = parse_mesh_file(z.read(mpath))
                part.verts, part.faces = mesh_cache[mpath][sub_id]
                po = plate_origin(plates.get(oid))
                t = np.eye(4)
                t[:3, 3] = -po
                part.print_tf = t @ build[oid] @ ctf
                if oid in inst_asm and (oid, vi) in vol_asm:
                    c0 = (part.verts.min(0) + part.verts.max(0)) / 2
                    tc = np.eye(4)
                    tc[:3, 3] = -c0
                    part.asm_tf = inst_asm[oid] @ vol_asm[(oid, vi)] @ tc
                    part.asm_known = True
                parts.append(part)
            objs.append(Obj(oid, obj_names.get(oid, f"object{oid}"), build[oid], plates.get(oid), parts,
                            inst_asm.get(oid)))
    return objs, meta


# --------------------------------------------------------------------------
# Mesh utilities
# --------------------------------------------------------------------------


def make_mesh(part: Part, tf: np.ndarray) -> trimesh.Trimesh:
    m = trimesh.Trimesh(apply(tf, part.verts), part.faces, process=True)
    if m.is_watertight and m.volume < 0:
        m.invert()
    return m


def bbox_dict(v: np.ndarray) -> dict:
    lo, hi = v.min(0), v.max(0)
    return {"min": r3(lo), "max": r3(hi), "size": r3(hi - lo)}


def r3(a, nd=3):
    return [round(float(x), nd) for x in np.asarray(a).ravel()]


def sample_surface(mesh: trimesh.Trimesh, n: int, rng) -> tuple[np.ndarray, np.ndarray]:
    """Area-weighted surface samples (points, face index)."""
    areas = mesh.area_faces
    fi = rng.choice(len(areas), size=n, p=areas / areas.sum())
    tri = mesh.triangles[fi]
    u, v = rng.random(n), rng.random(n)
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    pts = tri[:, 0] + u[:, None] * (tri[:, 1] - tri[:, 0]) + v[:, None] * (tri[:, 2] - tri[:, 0])
    return pts, fi


class SurfaceIndex:
    """Closest-point queries on a triangle mesh.

    Candidate triangles come from a KD-tree over dense surface samples (every
    face contributes at least its centroid); the exact point-triangle distance
    is then computed for the candidates. The sign is positive outside the mesh,
    negative inside, from a distance-weighted vote of the nearest samples'
    face half-spaces (needs consistently oriented normals).
    """

    def __init__(self, mesh: trimesh.Trimesh, spacing: float = 0.25, seed: int = 0):
        self.mesh = mesh
        rng = np.random.default_rng(seed)
        n = int(min(2_000_000, max(10_000, mesh.area / spacing**2)))
        pts, fi = sample_surface(mesh, n, rng)
        self.pts = np.vstack([mesh.triangles_center, pts])
        self.fid = np.concatenate([np.arange(len(mesh.faces)), fi])
        self.tree = cKDTree(self.pts)

    def query(self, p: np.ndarray, k: int = 12, chunk: int = 50_000):
        """Return (signed distance, closest point, face index) for points p."""
        out_d = np.empty(len(p))
        out_c = np.empty((len(p), 3))
        out_f = np.empty(len(p), np.int64)
        tris, fn = self.mesh.triangles, self.mesh.face_normals
        for s in range(0, len(p), chunk):
            q = p[s : s + chunk]
            _, idx = self.tree.query(q, k=k)
            cand = self.fid[idx]  # (m, k)
            m = len(q)
            qq = np.repeat(q, k, axis=0)
            cp = trimesh.triangles.closest_point(tris[cand.ravel()], qq).reshape(m, k, 3)
            d = np.linalg.norm(cp - q[:, None], axis=2)
            j = d.argmin(1)
            dmin = d[np.arange(m), j]
            # Sign: distance-weighted vote of the k nearest samples' half-spaces. A
            # single closest-face normal is unreliable where the closest point lies
            # on an edge or vertex (points just outside convex edges read as inside).
            sp = self.pts[idx]
            dd = np.linalg.norm(q[:, None] - sp, axis=2)
            side = np.einsum("mkc,mkc->mk", q[:, None] - sp, fn[cand])
            sgn = np.where((np.sign(side) / (dd + 0.05)).sum(1) >= 0, 1.0, -1.0)
            out_d[s : s + chunk] = sgn * dmin
            out_c[s : s + chunk] = cp[np.arange(m), j]
            out_f[s : s + chunk] = cand[np.arange(m), j]
        return out_d, out_c, out_f


# --------------------------------------------------------------------------
# Analyses
# --------------------------------------------------------------------------


def local_thickness(mesh: trimesh.Trimesh, n_rays: int, rng, max_t: float = 50.0) -> np.ndarray:
    """Ray-based local thickness (shape-diameter style), area-weighted samples.

    From each surface sample a ray is cast along the inward normal and
    sphere-traced (exact unsigned distance) until it reaches the opposite
    surface. Returns the hit distance per ray (NaN if no hit within max_t).
    """
    idx = SurfaceIndex(mesh, spacing=0.3, seed=1)
    p, fi = sample_surface(mesh, n_rays, rng)
    d = -mesh.face_normals[fi]
    t = np.full(len(p), 0.02)
    res = np.full(len(p), np.nan)
    active = np.arange(len(p))
    for _ in range(200):
        if active.size == 0:
            break
        x = p[active] + t[active, None] * d[active]
        dist = np.abs(idx.query(x, k=8)[0])
        hit = (dist < 0.004) & (t[active] > 0.03)
        res[active[hit]] = t[active[hit]]
        t[active] += np.maximum(dist * 0.95, 0.002)
        keep = (~hit) & (t[active] < max_t)
        active = active[keep]
    return res


def find_up_axis(meshes: list[trimesh.Trimesh]) -> dict:
    """Pick the 'down' direction as the one with the largest flat face area lying
    at the extreme of the assembled figure (the base it stands on), and check that
    the centre of mass projects inside that support footprint."""
    verts = np.vstack([m.vertices for m in meshes])
    cents = np.vstack([m.triangles_center for m in meshes])
    norms = np.vstack([m.face_normals for m in meshes])
    areas = np.concatenate([m.area_faces for m in meshes])
    vols = np.array([abs(m.volume) if m.is_watertight else 0 for m in meshes])
    coms = np.array([m.center_mass if m.is_watertight else m.centroid for m in meshes])
    com = (coms * vols[:, None]).sum(0) / max(vols.sum(), 1e-9)
    res = {}
    names = ["+X", "-X", "+Y", "-Y", "+Z", "-Z"]
    for i, nm in enumerate(names):
        dvec = np.zeros(3)
        dvec[i // 2] = 1 if i % 2 == 0 else -1
        ext = (verts @ dvec).max()
        sel = (norms @ dvec > 0.97) & (cents @ dvec > ext - 0.3)
        a = float(areas[sel].sum())
        inside = None
        if a > 0:
            other = [j for j in range(3) if j != i // 2]
            fp = cents[sel][:, other]
            try:
                from scipy.spatial import Delaunay

                inside = bool(Delaunay(fp).find_simplex(com[other]) >= 0)
            except Exception:
                inside = None
        res[nm] = {"flat_area_at_extreme_mm2": round(a, 2), "com_over_footprint": inside}
    down = max(res, key=lambda k: (res[k]["com_over_footprint"] is True, res[k]["flat_area_at_extreme_mm2"]))
    up = ("-" if down[0] == "+" else "+") + down[1]
    return {"up": up, "down": down, "per_direction": res, "center_of_mass": r3(com)}


def classify_joint(pts: np.ndarray, nrm: np.ndarray, w: np.ndarray) -> dict:
    """Heuristic joint-shape classification from one side's mating samples."""
    if len(pts) < 20:
        return {"shape": "undetermined (too few samples)"}
    W = w / w.sum()
    cov = (nrm * W[:, None]).T @ nrm
    ev, evec = np.linalg.eigh(cov)  # ascending
    l3, l2, l1 = ev
    c = (pts * W[:, None]).sum(0)
    # sphere fit (algebraic)
    A = np.c_[2 * pts, np.ones(len(pts))]
    b = (pts**2).sum(1)
    sol, *_ = np.linalg.lstsq(A * np.sqrt(W)[:, None], b * np.sqrt(W), rcond=None)
    sc = sol[:3]
    rad = math.sqrt(max(sol[3] + sc @ sc, 0))
    rr = np.linalg.norm(pts - sc, axis=1)
    sph_res = float(np.sqrt((W * (rr - rad) ** 2).sum()))
    radial = float((W * np.einsum("ij,ij->i", nrm, unit(pts - sc))).sum())
    out = {"normal_eigenvalues": r3(ev[::-1]), "sphere_fit": {"center": r3(sc), "radius": round(rad, 3),
                                                              "rms_residual": round(sph_res, 3),
                                                              "mean_normal_radiality": round(radial, 3)}}
    if l1 > 0.8:
        out.update(shape="flat contact", axis=r3(evec[:, 2]))
    elif rad > 0 and sph_res < 0.05 * rad and abs(radial) > 0.85 and l3 > 0.1:
        out.update(shape="ball-in-socket", role="ball (convex)" if radial > 0 else "socket (concave)")
    elif l3 < 0.1:
        a = evec[:, 0]
        rv = (pts - c) - np.outer((pts - c) @ a, a)
        conv = float((W * np.einsum("ij,ij->i", nrm, unit(rv))).sum())
        out.update(shape="peg-in-hole / prismatic", axis=r3(a),
                   role="peg (convex)" if conv > 0 else "hole (concave)", convexity=round(conv, 3))
    else:
        out.update(shape="mixed / complex")
    return out


def orientation_fractions(n_print: np.ndarray, w: np.ndarray) -> dict:
    nz = np.abs(unit(n_print)[:, 2])
    W = w / w.sum()
    return {"vertical_wall_frac": round(float(W[nz < 0.3].sum()), 3),
            "horizontal_face_frac": round(float(W[nz > 0.9].sum()), 3),
            "sloped_frac": round(float(W[(nz >= 0.3) & (nz <= 0.9)].sum()), 3),
            "horizontal_up_frac": round(float(W[(unit(n_print)[:, 2] > 0.9)].sum()), 3),
            "horizontal_down_frac": round(float(W[(unit(n_print)[:, 2] < -0.9)].sum()), 3)}


def analyse_pair(a: Part, b: Part, ma: trimesh.Trimesh, mb: trimesh.Trimesh, ia: SurfaceIndex,
                 ib: SurfaceIndex, rng, contact: float, spacing: float) -> dict:
    """Gap analysis between two parts in the assembled pose (both directions)."""
    out: dict = {"a": a.label, "b": b.label}
    sides = {}
    for tag, (P, M, Q, IQ) in {"a_side": (a, ma, b, ib), "b_side": (b, mb, a, ia)}.items():
        lo, hi = IQ.mesh.bounds
        n = int(min(1_500_000, max(20_000, M.area / spacing**2)))
        pts, fi = sample_surface(M, n, rng)
        wper = M.area / n
        sel = np.all((pts > lo - contact - 1) & (pts < hi + contact + 1), axis=1)
        pts, fi = pts[sel], fi[sel]
        if len(pts) == 0:
            sides[tag] = None
            continue
        d, _, _ = IQ.query(pts)
        mate = np.abs(d) <= contact
        inside = d < -0.01
        s = {"mating_area_mm2": round(float(mate.sum() * wper), 2),
             "penetrating_area_mm2": round(float(inside.sum() * wper), 2),
             "penetration_depth_mm": round(float(max(0.0, -d.min())), 3),
             "min_signed_gap_mm": round(float(d.min()), 3)}
        if mate.sum() >= 10:
            dm = d[mate]
            s.update({f"gap_p{q}_mm": round(float(np.percentile(dm, q)), 3) for q in (5, 25, 50, 75)})
            nrm_asm = M.face_normals[fi[mate]]
            # assembled -> part raw -> print pose (normals)
            n_raw = nrm_asm @ np.linalg.inv(normal_matrix(P.asm_tf)).T
            n_print = unit(n_raw @ normal_matrix(P.print_tf).T)
            w = np.full(len(dm), wper)
            s["print_pose_orientation"] = orientation_fractions(n_print, w)
            s["joint"] = classify_joint(pts[mate], nrm_asm, w)
            s["mating_centroid_asm"] = r3(pts[mate].mean(0))
        sides[tag] = s
    out.update(sides)
    sa, sb = sides.get("a_side"), sides.get("b_side")
    if sa and sb:
        out["mating_area_mm2"] = round((sa["mating_area_mm2"] + sb["mating_area_mm2"]) / 2, 2)
        out["penetration_depth_mm"] = max(sa["penetration_depth_mm"], sb["penetration_depth_mm"])
    return out


# --------------------------------------------------------------------------
# Rendering (point splatting with a z-buffer; no OpenGL needed)
# --------------------------------------------------------------------------

PALETTE = ["#2e7d32", "#c62828", "#f5f5f5", "#212121", "#1565c0", "#f9a825", "#6a1b9a", "#00838f"]


def _splat_cloud(meshes_colors, px: int, rng):
    """Dense surface samples (points, normals, rgb) for a list of (mesh, colour)."""
    import matplotlib.colors as mcolors

    allv = np.vstack([m.vertices for m, _ in meshes_colors])
    span = np.ptp(allv, 0).max()
    dens = (px / span) ** 2 * 2.5
    pts, nrm, col = [], [], []
    for m, c in meshes_colors:
        n = int(min(3_000_000, max(2000, m.area * dens)))
        s, fi = sample_surface(m, n, rng)
        pts.append(s)
        nrm.append(m.face_normals[fi])
        col.append(np.tile(0.12 + 0.88 * np.array(mcolors.to_rgb(c)), (n, 1)))  # lift black
    return np.vstack(pts), np.vstack(nrm), np.vstack(col), allv


def splat(pts, nrm, col, center, span, vdir, upv, px: int) -> np.ndarray:
    """Orthographic z-buffered point-splat image (px x px x 3) seen along vdir."""
    vdir = unit(np.asarray(vdir, float))
    alt = np.roll(upv, 1)
    right = unit(np.cross(vdir, upv)) if abs(vdir @ upv) < 0.99 else unit(np.cross(vdir, alt))
    upp = np.cross(right, vdir)
    q = pts - center
    x, y, depth = q @ right, q @ upp, q @ vdir
    scale = px / (span * 1.08)
    ix = np.clip((x * scale + px / 2).astype(int), 0, px - 1)
    iy = np.clip((px / 2 - y * scale).astype(int), 0, px - 1)
    pix = iy * px + ix
    order = np.lexsort((depth, pix))
    first = order[np.r_[True, pix[order][1:] != pix[order][:-1]]]
    light = unit(-vdir + upp * 0.6 + right * 0.3)
    shade = np.clip(np.abs(nrm[first] @ light), 0, 1) * 0.75 + 0.25
    img = np.ones((px * px, 3)) * 0.85
    img[pix[first]] = np.clip(col[first] * shade[:, None], 0, 1)
    return img.reshape(px, px, 3)


def axis_vec(name: str) -> np.ndarray:
    v = np.zeros(3)
    v["XYZ".index(name[1])] = 1.0 if name[0] == "+" else -1.0
    return v


def render(meshes_colors, legend: dict[str, str], up: str, out: str, title: str, px: int = 700) -> None:
    """Three views (front, side, 3/4) of the given meshes, up axis vertical."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    pts, nrm, col, allv = _splat_cloud(meshes_colors, px, np.random.default_rng(3))
    upv = axis_vec(up)
    ui = int(np.argmax(np.abs(upv)))
    h1 = np.zeros(3)
    h1[(ui + 1) % 3] = 1
    h2 = np.cross(upv, h1)
    lab = lambda v: ("+" if v.sum() > 0 else "-") + "XYZ"[int(np.argmax(np.abs(v)))]
    views = [(f"looking along {lab(h2)}", h2), (f"looking along {lab(-h1)}", -h1),
             ("3/4 view", unit(h2 - h1 * 0.8 - upv * 0.35)), (f"looking along {lab(-h2)}", -h2)]
    fig, axs = plt.subplots(1, len(views), figsize=(5 * len(views), 6))
    c0 = (allv.min(0) + allv.max(0)) / 2
    span = np.ptp(allv, 0).max()
    for ax, (nm, vdir) in zip(axs, views):
        ax.imshow(splat(pts, nrm, col, c0, span, vdir, upv, px))
        ax.set_title(nm)
        ax.axis("off")
    handles = [plt.Line2D([], [], marker="s", ls="", color=c, markeredgecolor="k", label=k)
               for k, c in legend.items()]
    fig.legend(handles=handles, loc="lower center", ncol=min(len(handles), 6))
    fig.suptitle(title)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(out, dpi=80)
    plt.close(fig)


def render_gallery(items, out: str, px: int = 360) -> None:
    """One tile per part (mesh, colour, label), print pose, seen from the front-top."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    n = len(items)
    cols = min(4, n)
    rows = math.ceil(n / cols)
    fig, axs = plt.subplots(rows, cols, figsize=(4 * cols, 4 * rows), squeeze=False)
    rng = np.random.default_rng(4)
    for ax in axs.ravel():
        ax.axis("off")
    for ax, (m, c, label) in zip(axs.ravel(), items):
        pts, nrm, col, allv = _splat_cloud([(m, c)], px, rng)
        ax.imshow(splat(pts, nrm, col, (allv.min(0) + allv.max(0)) / 2, np.ptp(allv, 0).max(),
                        unit(np.array([0.35, 1.0, -0.6])), np.array([0, 0, 1.0]), px))
        ax.set_title(label, fontsize=8)
    fig.tight_layout()
    fig.savefig(out, dpi=80)
    plt.close(fig)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------


def run(args) -> dict:
    rng = np.random.default_rng(args.seed)
    objs, meta = load_project(args.file)
    report: dict = {"file": args.file, "meta": meta, "conventions": {
        "units": "mm", "print_pose": "plate-local coordinates, Z up, bed at z=0",
        "assembled_pose": "InstanceAssemble @ VolumeAssemble @ (v - raw_bbox_centre)",
        "gap_sign": "positive = clearance (outside the other part), negative = interpenetration"}}
    parts = [p for o in objs for p in o.parts]
    report["assembled_pose_source"] = "file <assemble> block"
    if args.poses:
        # Override: poses map raw mesh coordinates -> assembled pose (e.g. from fit_assembly.py).
        override = json.loads(open(args.poses).read())["poses"]
        report["assembled_pose_source"] = f"override {args.poses} (parts not listed are excluded)"
        report["conventions"]["assembled_pose"] = "override matrix @ raw mesh vertices"
        for p in parts:
            p.asm_known = p.key in override
            p.asm_tf = np.array(override[p.key]) if p.asm_known else None
    print_meshes: dict[str, trimesh.Trimesh] = {}
    asm_meshes: dict[str, trimesh.Trimesh] = {}
    for p in parts:
        mp = make_mesh(p, p.print_tf)
        print_meshes[p.key] = mp
        v = mp.vertices
        p.info = {"part_id": p.part_id, "volume_index": p.volume_index, "name": p.name, "subtype": p.subtype,
                  "triangles": int(len(p.faces)), "watertight": bool(mp.is_watertight),
                  "volume_mm3": round(float(abs(mp.volume)), 2) if mp.is_watertight else None,
                  "area_mm2": round(float(mp.area), 2),
                  "print": {**bbox_dict(v), "z_height": round(float(np.ptp(v[:, 2])), 3),
                            "touches_bed": bool(abs(v[:, 2].min()) <= BED_TOL)}}
        bed_lo = np.array(meta["bed_min"])
        bed_hi = bed_lo + np.array(meta["bed_size"])
        if (v[:, :2].min(0) < bed_lo - 1).any() or (v[:, :2].max(0) > bed_hi + 1).any():
            meta["warnings"].append(f"{p.label}: outside the printable area of its plate (plate origin may be wrong)")
        if p.asm_known:
            ma = make_mesh(p, p.asm_tf)
            asm_meshes[p.key] = ma
            p.info["assembled"] = bbox_dict(ma.vertices)
        else:
            meta["warnings"].append(f"{p.label}: no assemble transform")

    normals_asm = [p for p in parts if p.subtype == "normal_part" and p.key in asm_meshes]
    up = find_up_axis([asm_meshes[p.key] for p in normals_asm])
    ui = "XYZ".index(up["up"][1])
    allv = np.vstack([asm_meshes[p.key].vertices for p in normals_asm])
    height = float(np.ptp(allv[:, ui]))
    # Coherence check: a normal part whose bbox is farther than pair_margin from every
    # other normal part is "isolated" (not assembled onto anything).
    isolated = []
    for p in normals_asm:
        lo, hi = asm_meshes[p.key].bounds
        gaps = [np.maximum(0, np.maximum(asm_meshes[q.key].bounds[0] - hi, lo - asm_meshes[q.key].bounds[1])).max()
                for q in normals_asm if q is not p]
        if not gaps or min(gaps) > args.pair_margin:
            isolated.append({"part": p.label, "nearest_bbox_gap_mm": round(float(min(gaps)), 2) if gaps else None})
    report["assembled"] = {"up_axis": up, "bbox": bbox_dict(allv), "height_mm": round(height, 3),
                           "parts_counted": [p.label for p in normals_asm], "isolated_parts": isolated,
                           "coherent": not isolated}
    if isolated:
        meta["warnings"].append(f"assembled pose is incoherent: {len(isolated)} normal part(s) isolated; "
                                "height/joints are not meaningful (see assembled.isolated_parts)")
    scale = None
    if args.target_height:
        scale = args.target_height / height
        report["assembled"]["target_height_mm"] = args.target_height
        report["assembled"]["scale_factor"] = round(scale, 6)

    # small features (print pose)
    if not args.skip_thickness:
        for p in parts:
            if p.subtype != "normal_part":
                continue
            mp = print_meshes[p.key]
            th = local_thickness(mp, args.rays, rng)
            ok = th[~np.isnan(th)]
            sf = {"min_bbox_dim_mm": round(float(np.ptp(mp.vertices, 0).min()), 3), "rays": int(len(th)),
                  "rays_hit": int(len(ok))}
            if len(ok):
                for q in (1, 5, 25, 50):
                    sf[f"thickness_p{q}_mm"] = round(float(np.percentile(ok, q)), 3)
                sf["thickness_min_mm"] = round(float(ok.min()), 3)
                if scale:
                    sf["scaled"] = {k: round(v * scale, 3) for k, v in sf.items() if k.endswith("_mm")}
                    sf["scaled"]["frac_area_below_0.8mm_scaled"] = round(float((ok * scale < 0.8).mean()), 4)
            p.info["small_features"] = sf
            print(f"  thickness {p.label}: {sf}", file=sys.stderr)

    # mating interfaces
    joints = []
    if not args.skip_joints:
        idx_cache: dict[str, SurfaceIndex] = {}

        def idx(p):
            if p.key not in idx_cache:
                idx_cache[p.key] = SurfaceIndex(asm_meshes[p.key], spacing=0.2)
            return idx_cache[p.key]

        for i, a in enumerate(normals_asm):
            for b in normals_asm[i + 1 :]:
                la, ha = asm_meshes[a.key].bounds
                lb, hb = asm_meshes[b.key].bounds
                gap = np.maximum(0, np.maximum(lb - ha, la - hb)).max()
                if gap > args.pair_margin:
                    continue
                j = analyse_pair(a, b, asm_meshes[a.key], asm_meshes[b.key], idx(a), idx(b), rng,
                                 args.contact, args.spacing)
                j["bbox_gap_mm"] = round(float(gap), 3)
                joints.append(j)
                print(f"  pair {a.label} <-> {b.label}: area {j.get('mating_area_mm2')}", file=sys.stderr)
    report["joints"] = joints

    report["objects"] = [{"id": o.id, "name": o.name, "plate": o.plate,
                          "parts": [p.info for p in o.parts]} for o in objs]

    colors = {}
    user = dict(c.split("=", 1) for c in args.color)
    for k, o in enumerate(objs):
        colors[o.id] = user.get(str(o.id), PALETTE[k % len(PALETTE)])
    if args.render:
        legend = {f"object {o.id} ({o.name})": colors[o.id] for o in objs}
        render([(asm_meshes[p.key], colors[p.object_id]) for p in normals_asm], legend, up["up"], args.render,
               f"{args.file.rsplit('/', 1)[-1]} - assembled pose (normal parts), height {height:.2f} mm")
    if args.gallery:
        render_gallery([(print_meshes[p.key], colors[p.object_id], f"{p.label} [{p.subtype}]")
                        for p in parts], args.gallery)
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="Bambu Studio project .3mf")
    ap.add_argument("--json", required=True, help="output JSON report path")
    ap.add_argument("--render", help="output PNG of the assembled pose")
    ap.add_argument("--gallery", help="output PNG with one tile per part in print pose")
    ap.add_argument("--poses", help="JSON {'poses': {'objid:volidx': 4x4}} overriding the assembled pose "
                    "(raw mesh -> assembled), e.g. produced by fit_assembly.py")
    ap.add_argument("--color", action="append", default=[], metavar="OBJID=COLOR",
                    help="render colour for a top-level object (matplotlib colour), repeatable")
    ap.add_argument("--target-height", type=float, help="report the scale factor (and scaled thicknesses) "
                    "that makes the assembled height equal to this many mm")
    ap.add_argument("--pair-margin", type=float, default=2.0, help="bbox proximity for pair analysis (mm)")
    ap.add_argument("--contact", type=float, default=1.0, help="distance defining the mating surface (mm)")
    ap.add_argument("--spacing", type=float, default=0.2, help="surface sample spacing for pairs (mm)")
    ap.add_argument("--rays", type=int, default=6000, help="thickness rays per part")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--skip-joints", action="store_true")
    ap.add_argument("--skip-thickness", action="store_true")
    args = ap.parse_args(argv)
    rep = run(args)
    with open(args.json, "w") as f:
        json.dump(rep, f, indent=1)
    print(f"wrote {args.json}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
