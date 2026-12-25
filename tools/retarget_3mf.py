# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.5", "scipy==1.18.1", "defusedxml==0.7.1"]
# ///
"""Re-target a multi-part, multi-plate Bambu Studio project 3MF to one by-object plate.

    uv run tools/retarget_3mf.py models/<name>/job.toml

Writes ``build/<name>/retargeted.3mf`` (an UNSLICED project), ``retarget.json``
(report) and ``part_map.json``. The source 3MF is untrusted data: it is read with
``zipfile`` only, XML parsed with defusedxml or plain regular expressions.

Steps, in order:

a. Paint: every mesh's ``paint_color`` must be absent or identical on all
   triangles (else exit 1 naming the mesh and the codes); it is stripped. Filament
   per object = the job table, or ``auto``: the decoded uniform paint of its normal
   parts, else the object's ``extruder`` metadata. All normal parts of an object
   must agree. The object and its normal parts get ``extruder``; a modifier or
   support blocker only has an existing ``extruder`` key set to the object's.
b. Vertex overrides (``vertex_overrides = true``): ``<mesh_id>.npy`` replaces the
   mesh's vertex coordinates (count checked; normal parts only).
c. Seat: a normal part whose lowest point (component transform and item rotation
   applied) was within 0.05 mm of the object's lowest point is moved in z to the
   object's lowest point after the overrides.
d. Scale: each build item's 3x3 is multiplied by ``scale`` (and rotated about z by
   ``plate.rotate_z[id]`` degrees if given); item z puts the lowest point at z = 0.
e. One plate: all ``model_instance`` entries go to the first plate, which gets
   ``print_sequence = by object`` (per-plate key read by bbs_3mf.cpp,
   PRINT_SEQUENCE_ATTR); other plates and their images are dropped.
f. Placement on the plate perimeter (mid-points of the four sides, ``plate.margin``
   from the edge), choosing the side assignment that passes the A1 rule below with
   the most pairs with the earlier object in front (lower Y) of the later one and,
   among those, the largest minimum hull distance; build items are written in
   print order.
   ``plate.placement = "compact"`` then moves the objects towards the plate centre
   as far as the rule passes with the same height limits and ``plate.compact_extra``
   (default 10 mm) of hull distance above the required one.
g. ``<assemble>`` is deleted (the stored assembly view is incoherent in the case
   that motivated this tool, and scaling it would not fix it).
h. Auxiliaries, designer metadata, rels and content types are copied untouched.
   ``project_settings.config`` gets the job colours (``filament_colour``),
   ``print_sequence = by object`` and the target machine's four
   ``extruder_clearance_*`` values -- when those differ from the project's on a
   by-object plate, the CLI re-arranges the plate before slicing (BambuStudio.cpp,
   "need arrange!" branch), which would discard this placement.

By-object rule, read from BambuStudio v02.09.02.62 source
(src/libslic3r/Print.cpp, ``Print::sequential_print_clearance_valid``; order in
src/libslic3r/GCode.cpp ``sort_object_instances_by_model_order``):

* Footprint: convex hull of the object's MODEL PARTS only (Model.cpp
  ``ModelObject::convex_hull_2d`` skips modifiers and blockers), offset with round
  joins by ``obj_distance = 0.5*extruder_clearance_max_radius - 0.1`` (A1: 36.4 mm;
  ``0.5*4 - 0.1`` if every object is lower than ``nozzle_height``), plus a skirt
  term when ``skirt_per_object`` and skirt loops > 0. Two offset hulls must not
  intersect: raw hull distance must exceed ``2*obj_distance`` (A1: 72.8 mm).
* Order: instances sorted by object index in the model (the arrange-score sort is
  compiled out, ``#if 0``); ``arrange_order = k+1`` is then used for the G-code.
  On load, model objects are created in ``<build><item>`` order (bbs_3mf.cpp
  ``_handle_start_item`` -> ``_create_object_instance``), so the build item order
  pins the print order. This tool writes items by ascending height (tallest last)
  unless ``plate.order`` lists object ids.
* Height: each object's bbox of its hull grown by ``dist_to_rod/2`` (A1: 28.25 mm
  each side). For every object k but the last, the limit is
  ``extruder_clearance_height_to_rod`` (A1: 25) if its grown bbox overlaps in Y any
  LATER object's grown bbox, otherwise ``extruder_clearance_height_to_lid`` (A1:
  256); the last object's limit is ``printable_height``. The height compared is
  ``PrintObject::max_z()`` = top of the model parts' instance bbox
  (Model.cpp ``instance_bounding_box`` skips modifiers), so a modifier reaching
  higher than the printable parts does not count.
* The first design added a stricter rule (every object but the last <=
  height_to_rod); its margin is still reported (``design_rule_margin``). The
  slicer's rule decides here and in verify_gcode.py.
"""

from __future__ import annotations

import itertools
import json
import math
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path
import xml.etree.ElementTree as ET

import defusedxml.ElementTree as DET
import numpy as np
from scipy.spatial import ConvexHull

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bambu_job import CLEARANCE_KEYS, Job, JobError, effective_process, machine_preset, num, tool_version, write_json  # noqa: E402

ROOT_MODEL = "3D/3dmodel.model"
CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PROD = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
SEAT_TOL = 0.05
MAX_OUTER_NOZZLE_RADIUS = 4.0  # Print.hpp


# ------------------------------------------------------------------ transforms

def parse_tf(s: str) -> tuple[np.ndarray, np.ndarray]:
    """3MF 'm00 m01 m02 m10 ... m32' (row vectors) -> column-vector (A, t)."""
    v = [float(x) for x in s.split()]
    if len(v) != 12:
        raise JobError(f"bad transform '{s}'")
    return np.array(v[:9]).reshape(3, 3).T, np.array(v[9:])


def fmt_tf(A: np.ndarray, t: np.ndarray) -> str:
    return " ".join(f"{x:.10g}" for x in [*A.T.reshape(-1), *t])


def uniform_scale(A: np.ndarray) -> float | None:
    g = A.T @ A
    k2 = np.trace(g) / 3
    return math.sqrt(k2) if np.allclose(g, np.eye(3) * k2, atol=1e-6 * max(k2, 1)) else None


def rot_z(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


# ------------------------------------------------------------------ paint

def decode_paint(code: str) -> int:
    """Uniform (unsplit) TriangleSelector state -> filament number (1-based).

    The string is hex nibbles, least significant first read from the end: low two
    bits of the first nibble = split info (must be 0), high two bits = state, 3 =
    extended: next nibble + 3. '4'->1, '8'->2, '0C'->3, '1C'->4, ..., 'EC'->17.
    """
    try:
        nib = [int(c, 16) for c in reversed(code)]
    except ValueError:
        raise JobError(f"unreadable paint_color code '{code}'")
    if not nib or nib[0] & 3:
        raise JobError(f"paint_color '{code}' is a split triangle, not a uniform colour")
    state = nib[0] >> 2
    if state < 3:
        if len(nib) != 1:
            raise JobError(f"unsupported paint_color code '{code}'")
        return state
    if len(nib) != 2 or nib[1] == 15:
        raise JobError(f"unsupported paint_color code '{code}'")
    return nib[1] + 3


# ------------------------------------------------------------------ mesh files

OBJ_RE = re.compile(r'<object id="(\d+)"[^>]*>.*?</object>', re.S)
VERT_RE = re.compile(r'<vertex x="([^"]*)" y="([^"]*)" z="([^"]*)"\s*/>')
VERT_ANY = re.compile(r"<vertex\b([^>]*)/>")
ATTR_RE = re.compile(r'(\w+)="([^"]*)"')
PAINT_RE = re.compile(r'<triangle\b[^>]*?\spaint_color="([^"]*)"')


class Mesh:
    def __init__(self, file: str, mid: int, block: str):
        self.file, self.id = file, mid
        v0, v1 = block.find("<vertices>"), block.find("</vertices>")
        t0, t1 = block.find("<triangles>"), block.find("</triangles>")
        if min(v0, v1, t0, t1) < 0:
            raise JobError(f"mesh {mid} in {file} has no <vertices>/<triangles>")
        vsec = block[v0:v1]
        rows = VERT_RE.findall(vsec)
        if len(rows) != vsec.count("<vertex"):
            rows = []
            for m in VERT_ANY.finditer(vsec):
                a = dict(ATTR_RE.findall(m.group(1)))
                rows.append((a["x"], a["y"], a["z"]))
        self.vertices = np.array(rows, dtype=float).reshape(-1, 3)
        tsec = block[t0:t1]
        self.n_tri = tsec.count("<triangle ")
        self.paint = Counter(PAINT_RE.findall(tsec))
        self.block = block
        self.changed_vertices = False

    def uniform_paint(self) -> int | None:
        if not self.paint:
            return None
        painted = sum(self.paint.values())
        if len(self.paint) > 1 or painted != self.n_tri:
            raise JobError(
                f"mesh {self.id} ({self.file}) has mixed paint_color: codes "
                f"{dict(self.paint)} on {painted}/{self.n_tri} triangles")
        return decode_paint(next(iter(self.paint))) or None

    def render(self) -> str:
        b = self.block
        if self.changed_vertices:
            v0, v1 = b.find("<vertices>"), b.find("</vertices>")
            # full float64 precision: rounding to 1e-6 inverted a 1e-7 mm^2 sliver of the Grinch base
            rows = "".join(f'     <vertex x="{x:.17g}" y="{y:.17g}" z="{z:.17g}"/>\n' for x, y, z in self.vertices)
            b = b[:v0] + "<vertices>\n" + rows + "    " + b[v1:]
        if self.paint:
            t0, t1 = b.find("<triangles>"), b.find("</triangles>")
            b = b[:t0] + re.sub(r' paint_color="[^"]*"', "", b[t0:t1]) + b[t1:]
        return b


# ------------------------------------------------------------------ polygons

def hull_xy(pts: np.ndarray) -> np.ndarray:
    xy = np.unique(np.round(pts[:, :2], 6), axis=0)
    if len(xy) < 3:
        return xy
    h = ConvexHull(xy)
    return xy[h.vertices]  # counter-clockwise


def _seg_dist(P: np.ndarray, Q: np.ndarray) -> float:
    """Min distance from points P to the closed polygon edges of Q."""
    a, b = Q, np.roll(Q, -1, axis=0)
    ab = b - a
    L = np.maximum((ab ** 2).sum(1), 1e-18)
    ap = P[:, None, :] - a[None]
    t = np.clip((ap * ab[None]).sum(2) / L[None], 0, 1)
    d = ap - t[..., None] * ab[None]
    return float(np.sqrt((d ** 2).sum(2)).min())


def _separated(P: np.ndarray, Q: np.ndarray) -> bool:
    for poly in (P, Q):
        e = np.roll(poly, -1, axis=0) - poly
        for n in np.stack([-e[:, 1], e[:, 0]], 1):
            p, q = P @ n, Q @ n
            if p.max() < q.min() or q.max() < p.min():
                return True
    return False


def poly_dist(P: np.ndarray, Q: np.ndarray) -> float:
    if not _separated(P, Q):
        return 0.0
    return min(_seg_dist(P, Q), _seg_dist(Q, P))


# ------------------------------------------------------------------ model

class Part:
    def __init__(self, obj_id, index, mesh_id, path, A, t):
        self.obj_id, self.index, self.mesh_id, self.path = obj_id, index, mesh_id, path
        self.A, self.t = A, t
        self.subtype = "normal_part"
        self.name = ""
        self.mesh: Mesh | None = None

    @property
    def key(self):
        return f"{self.obj_id}:{self.index}"

    def local(self) -> np.ndarray:
        return self.mesh.vertices @ self.A.T + self.t


def read_root(text: str):
    root = DET.fromstring(text)
    objects = {}
    for o in root.iter(f"{{{CORE}}}object"):
        oid = int(o.get("id"))
        comps = o.find(f"{{{CORE}}}components")
        if o.find(f"{{{CORE}}}mesh") is not None:
            if comps is not None:
                raise JobError(f"root object {oid} carries both a mesh and components")
            continue  # a mesh stored in the root model; a component without p:path refers to it
        if comps is None:
            continue
        parts = []
        for i, c in enumerate(comps.findall(f"{{{CORE}}}component")):
            A, t = parse_tf(c.get("transform", "1 0 0 0 1 0 0 0 1 0 0 0"))
            if uniform_scale(A) is None:
                raise JobError(f"part {oid}:{i} has a non-uniform scale transform")
            parts.append(Part(oid, i, int(c.get("objectid")), c.get(f"{{{PROD}}}path"), A, t))
        objects[oid] = parts
    items = []
    for it in root.iter(f"{{{CORE}}}item"):
        A, t = parse_tf(it.get("transform", "1 0 0 0 1 0 0 0 1 0 0 0"))
        if uniform_scale(A) is None:
            raise JobError(f"build item {it.get('objectid')} has a non-uniform scale transform")
        oid = int(it.get("objectid"))
        if oid not in objects:
            raise JobError(f"build item {oid} is not a component object; only Bambu component objects are supported")
        items.append((oid, A, t))
    return objects, items


def meta(el, key):
    for m in el.findall("metadata"):
        if m.get("key") == key:
            return m
    return None


def set_meta(el, key, value, create=True, after=None):
    m = meta(el, key)
    if m is None:
        if not create:
            return
        m = ET.Element("metadata", {"key": key, "value": str(value)})
        kids = list(el)
        pos = 0
        for i, k in enumerate(kids):
            if k.tag == "metadata":
                pos = i + 1
                if after and k.get("key") == after:
                    break
        el.insert(pos, m)
    m.set("value", str(value))


# ------------------------------------------------------------------ placement / rule

def rule_check(objs: list[dict], mach: dict, proc: dict) -> dict:
    """Apply the by-object rule of Print::sequential_print_clearance_valid to placed objects."""
    max_r = num(mach["extruder_clearance_max_radius"])
    rod, lid = num(mach["extruder_clearance_height_to_rod"]), num(mach["extruder_clearance_height_to_lid"])
    dist_rod = num(mach["extruder_clearance_dist_to_rod"])
    ph = num(mach["printable_height"])
    nozzle_h = num(mach.get("nozzle_height", 0))
    all_short = all(o["height"] < nozzle_h for o in objs)
    obj_distance = 0.5 * MAX_OUTER_NOZZLE_RADIUS - 0.1 if all_short else 0.5 * max_r - 0.1
    loops = int(num(proc.get("skirt_loops", 0)))
    if str(proc.get("draft_shield", "disabled")) != "disabled" and loops == 0:
        loops = 1
    skirt = 0.0
    if str(proc.get("skirt_per_object", "0")) in ("1", "true") and loops > 0:
        w = 0.42  # approximation of the skirt flow width/spacing (0.4 nozzle)
        skirt = num(proc.get("skirt_distance", 0)) + loops * w
        obj_distance = max(obj_distance + 0.5 * skirt, skirt)
    need = 2 * obj_distance
    pairs = []
    for a, b in itertools.combinations(range(len(objs)), 2):
        d = poly_dist(objs[a]["hull_placed"], objs[b]["hull_placed"])
        pairs.append({"a": objs[a]["id"], "b": objs[b]["id"], "hull_distance": round(d, 3),
                      "required": round(need, 3), "margin": round(d - need, 3), "ok": d > need})
    vert = []
    n = len(objs)
    for k, o in enumerate(objs):
        y0, y1 = o["hull_placed"][:, 1].min() - dist_rod / 2, o["hull_placed"][:, 1].max() + dist_rod / 2
        if k == n - 1:
            limit, why = ph, "last object: printable_height"
        else:
            limit, why = lid, "no later object in its Y band: height_to_lid"
            for later in objs[k + 1:]:
                ly0 = later["hull_placed"][:, 1].min() - dist_rod / 2
                ly1 = later["hull_placed"][:, 1].max() + dist_rod / 2
                if min(y1, ly1) - max(y0, ly0) > 0:
                    limit, why = rod, f"Y band overlaps later object {later['id']}: height_to_rod"
                    break
        vert.append({"id": o["id"], "order": k + 1, "height": round(o["height"], 3), "limit": limit,
                     "why": why, "margin": round(limit - o["height"], 3), "ok": o["height"] <= limit,
                     "design_rule_margin": None if k == n - 1 else round(rod - o["height"], 3)})
    return {"obj_distance": round(obj_distance, 3), "skirt_extra": skirt, "pairs": pairs, "vertical": vert,
            "ok": all(p["ok"] for p in pairs) and all(v["ok"] for v in vert)}


def place(objs: list[dict], plate_w: float, plate_h: float, margin: float, mach: dict, proc: dict,
          compact_extra: float | None = None) -> dict:
    """Perimeter layout that passes the by-object rule. With ``compact_extra`` (mm) the
    objects are then moved towards the plate centre, all by the same fraction of their
    way, as far as the rule still passes with the same height limit per object and every
    hull distance at least ``compact_extra`` above the required one."""
    sides = ["front", "back", "left", "right"]
    if len(objs) > 4:
        raise JobError(f"perimeter placement supports at most 4 objects, job has {len(objs)}")
    best = None
    for perm in itertools.permutations(sides, len(objs)):
        inside = True
        for o, side in zip(objs, perm):
            h = o["hull"]
            x0, x1, y0, y1 = h[:, 0].min(), h[:, 0].max(), h[:, 1].min(), h[:, 1].max()
            if side in ("front", "back"):
                tx = plate_w / 2 - (x0 + x1) / 2
                ty = margin - y0 if side == "front" else plate_h - margin - y1
            else:
                ty = plate_h / 2 - (y0 + y1) / 2
                tx = margin - x0 if side == "left" else plate_w - margin - x1
            o["side"], o["txy"] = side, np.array([tx, ty])
            o["hull_placed"] = h + o["txy"]
            hp = o["hull_placed"]
            if hp[:, 0].min() < margin - 1e-6 or hp[:, 1].min() < margin - 1e-6 or \
               hp[:, 0].max() > plate_w - margin + 1e-6 or hp[:, 1].max() > plate_h - margin + 1e-6:
                inside = False
        rc = rule_check(objs, mach, proc)
        score = min((p["hull_distance"] for p in rc["pairs"]), default=math.inf)
        # Among layouts that pass the rule, prefer earlier objects in front (lower Y) of later
        # ones, then the largest minimum distance. The slicer's rule is symmetric in Y, but on the
        # A1 the X beam and most of the toolhead are behind the nozzle, so a finished object is
        # safer in front of the next.
        yc = [(o["hull_placed"][:, 1].min() + o["hull_placed"][:, 1].max()) / 2 for o in objs]
        front_first = sum(yc[i] <= yc[j] + 1e-6 for i, j in itertools.combinations(range(len(objs)), 2))
        cand = (inside and rc["ok"], front_first, score)
        if best is None or cand > best[0]:
            best = (cand, perm, {o["id"]: (o["txy"].copy(), o["side"]) for o in objs}, rc, inside)
    (ok, _, _), perm, pos, rc, inside = best
    for o in objs:
        o["txy"], o["side"] = pos[o["id"]]
        o["hull_placed"] = o["hull"] + o["txy"]
    rc["inside_plate"] = inside
    if not ok:
        why = []
        if not inside:
            why.append(f"an object leaves the plate with a {margin} mm margin")
        why += [f"objects {p['a']} and {p['b']} hull distance {p['hull_distance']} <= {p['required']}"
                for p in rc["pairs"] if not p["ok"]]
        why += [f"object {v['id']} height {v['height']} > limit {v['limit']} ({v['why']})"
                for v in rc["vertical"] if not v["ok"]]
        raise JobError("no perimeter layout passes the by-object rule: " + "; ".join(why))
    if compact_extra is not None:
        limits = [v["limit"] for v in rc["vertical"]]
        centre = np.array([plate_w / 2, plate_h / 2])
        outer = {o["id"]: o["txy"].copy() for o in objs}
        inner = {o["id"]: centre - (o["hull"].min(0) + o["hull"].max(0)) / 2 for o in objs}

        def at(f):
            for o in objs:
                o["txy"] = inner[o["id"]] + f * (outer[o["id"]] - inner[o["id"]])
                o["hull_placed"] = o["hull"] + o["txy"]
            r = rule_check(objs, mach, proc)
            good = (r["ok"] and [v["limit"] for v in r["vertical"]] == limits
                    and all(p["margin"] >= compact_extra for p in r["pairs"]))
            return good, r

        lo, hi = 0.0, 1.0  # hi = the perimeter layout, which passes the rule
        if at(1.0)[0]:     # else the perimeter layout itself has less than compact_extra: keep it
            for _ in range(40):
                mid = (lo + hi) / 2
                lo, hi = (lo, mid) if at(mid)[0] else (mid, hi)
        _, rc = at(hi)
        rc["inside_plate"] = True
        rc["compact"] = {"extra": compact_extra, "fraction_of_way_to_perimeter": round(hi, 4)}
    return rc


# ------------------------------------------------------------------ main

def retarget(job: Job) -> dict:
    src = job.source
    if not src.is_file():
        raise JobError(f"source 3MF not found: {src}")
    scale = job.scale
    mach = machine_preset(job)
    zin = zipfile.ZipFile(src)
    names = zin.namelist()
    proj = json.loads(zin.read("Metadata/project_settings.config"))
    proc, _ = effective_process(job, proj)

    objects, items = read_root(zin.read(ROOT_MODEL).decode("utf-8"))
    item_by_obj = {oid: (A, t) for oid, A, t in items}
    if len(item_by_obj) != len(items):
        raise JobError("an object has more than one build item; multiple instances are not supported")

    # meshes
    mesh_files = {}
    meshes: dict[int, Mesh] = {}
    for parts in objects.values():
        for p in parts:
            f = (p.path or ROOT_MODEL).lstrip("/")  # no p:path: the mesh is an object of the root model
            if f not in mesh_files:
                if f not in names:
                    raise JobError(f"part {p.key} references mesh file {f}, which is not in the 3MF")
                text = zin.read(f).decode("utf-8")
                mesh_files[f] = text
                for m in OBJ_RE.finditer(text):
                    if "<mesh>" not in m.group(0):
                        continue  # a component object of the root model
                    mid = int(m.group(1))
                    if mid in meshes:
                        raise JobError(f"mesh id {mid} appears in two mesh files")
                    meshes[mid] = Mesh(f, mid, m.group(0))
            if p.mesh_id not in meshes:
                raise JobError(f"part {p.key} references missing mesh {p.mesh_id} in {f}")
            p.mesh = meshes[p.mesh_id]

    settings = DET.fromstring(zin.read("Metadata/model_settings.config"))
    cfg_obj = {int(o.get("id")): o for o in settings.findall("object")}
    for oid, parts in objects.items():
        o = cfg_obj.get(oid)
        cfg_parts = {int(p.get("id")): p for p in o.findall("part")} if o is not None else {}
        for p in parts:
            cp = cfg_parts.get(p.mesh_id)
            if cp is not None:
                p.subtype = cp.get("subtype", "normal_part")
                n = meta(cp, "name")
                p.name = n.get("value") if n is not None else ""
    build_ids = [oid for oid, _, _ in items]

    # (a) paint -> filament
    colours = job.filaments.get("colours", [])
    assign = job.filaments.get("assignment", "auto")
    obj_fil = {}
    paint_report = {}
    for oid in build_ids:
        parts = objects[oid]
        states = {}
        for p in parts:
            st = p.mesh.uniform_paint()  # raises on mixed paint
            if p.mesh.paint:
                paint_report[p.mesh_id] = {"codes": dict(p.mesh.paint), "filament": st}
            if p.subtype == "normal_part":
                states[p.key] = st
        if assign == "auto":
            m = meta(cfg_obj[oid], "extruder") if oid in cfg_obj else None
            fallback = int(m.get("value")) if m is not None else 1
            fils = {st if st else fallback for st in states.values()}
            if len(fils) != 1:
                raise JobError(f"object {oid}: normal parts resolve to different filaments {sorted(fils)}")
            obj_fil[oid] = fils.pop()
        elif isinstance(assign, dict):
            if str(oid) not in assign:
                raise JobError(f"filaments.assignment lacks object {oid}")
            obj_fil[oid] = int(assign[str(oid)])
        else:
            raise JobError(f"filaments.assignment must be \"auto\" or a table, got {assign!r}")
        if colours and not (1 <= obj_fil[oid] <= len(colours)):
            raise JobError(f"object {oid} uses filament {obj_fil[oid]} but the job lists {len(colours)} colours")

    # (b) vertex overrides
    over_dir = job.vertex_overrides_dir
    overrides = []
    orig_vertices = {mid: m.vertices.copy() for mid, m in meshes.items()}
    if over_dir is not None:
        if not over_dir.is_dir():
            raise JobError(f"vertex_overrides = true but {over_dir} does not exist")
        part_by_mesh = {p.mesh_id: p for ps in objects.values() for p in ps}
        for f in sorted(over_dir.glob("*.npy")):
            try:
                mid = int(f.stem)
            except ValueError:
                raise JobError(f"override file {f.name} is not <mesh_id>.npy")
            if mid not in part_by_mesh:
                raise JobError(f"override {f.name}: no part uses mesh {mid}")
            p = part_by_mesh[mid]
            if p.subtype != "normal_part":
                raise JobError(f"override {f.name}: part {p.key} is a {p.subtype}, which is never displaced")
            v = np.load(f, allow_pickle=False)
            if v.ndim != 2 or v.shape[1] != 3 or len(v) != len(meshes[mid].vertices):
                raise JobError(f"override for part {p.key} (mesh {mid}) has {v.shape[0] if v.ndim else 0} vertices, "
                               f"mesh has {len(meshes[mid].vertices)}")
            meshes[mid].vertices = v.astype(float)
            meshes[mid].changed_vertices = True
            overrides.append({"mesh_id": mid, "part": p.key,
                              "max_disp_orig": float(np.linalg.norm(v - orig_vertices[mid], axis=1).max())})

    # (c) seat
    seat = []
    for oid in build_ids:
        Ai, _ = item_by_obj[oid]
        normal = [p for p in objects[oid] if p.subtype == "normal_part"]
        if not normal:
            raise JobError(f"object {oid} has no normal part")
        def minz(p, verts):
            return float(((verts @ p.A.T + p.t) @ Ai.T)[:, 2].min())
        before = {p.key: minz(p, orig_vertices[p.mesh_id]) for p in normal}
        obj_min0 = min(before.values())
        after = {p.key: minz(p, p.mesh.vertices) for p in normal}
        target = min(after.values())
        for p in normal:
            if before[p.key] - obj_min0 <= SEAT_TOL:
                dz = target - after[p.key]
                if abs(dz) > 1e-6:  # below 1 um is float noise of the source file
                    p.t = p.t + np.linalg.solve(Ai, np.array([0, 0, dz]))
                    seat.append({"part": p.key, "dz_orig": dz})

    # (d) scale, rotation, footprint
    rot = {str(k): float(v) for k, v in job.plate.get("rotate_z", {}).items()}
    objs = []
    for oid in build_ids:
        Ai, _ = item_by_obj[oid]
        Anew = rot_z(rot.get(str(oid), 0.0)) @ (scale * Ai)
        pts = np.concatenate([p.local() @ Anew.T for p in objects[oid] if p.subtype == "normal_part"])
        z0 = float(pts[:, 2].min())
        objs.append({"id": oid, "A": Anew, "tz": -z0, "height": float(pts[:, 2].max() - z0),
                     "hull": hull_xy(pts), "filament": obj_fil[oid]})

    # print order
    order = job.plate.get("order", "height")
    if order == "height":
        objs.sort(key=lambda o: o["height"])
    else:
        ids = [int(x) for x in order]
        if sorted(ids) != sorted(build_ids):
            raise JobError(f"plate.order {ids} must list exactly the objects {sorted(build_ids)}")
        objs.sort(key=lambda o: ids.index(o["id"]))

    # (f) placement + rule
    placement = job.plate.get("placement", "perimeter")
    if placement not in ("perimeter", "compact"):
        raise JobError("plate.placement must be \"perimeter\" or \"compact\"")
    W, H = [float(x) for x in job.plate.get("size", [256, 256])]
    area = mach.get("printable_area")
    if area:
        pw = max(float(p.split("x")[0]) for p in area)
        ph_ = max(float(p.split("x")[1]) for p in area)
        if W > pw + 1e-6 or H > ph_ + 1e-6:
            raise JobError(f"plate.size {W}x{H} exceeds the machine printable area {pw}x{ph_}")
    margin = float(job.plate.get("margin", 3.0))
    rc = place(objs, W, H, margin, mach, proc,
               float(job.plate.get("compact_extra", 10.0)) if placement == "compact" else None)

    # ---------------------------------------------------------------- write
    out = job.retargeted
    out.parent.mkdir(parents=True, exist_ok=True)

    changed_mesh_files = {}
    for f, text in mesh_files.items():
        blocks = [m for m in meshes.values() if m.file == f]
        if any(m.changed_vertices or m.paint for m in blocks):
            for m in blocks:
                if m.changed_vertices or m.paint:
                    text = text.replace(m.block, m.render(), 1)
            changed_mesh_files[f] = text

    # meshes stored in the root model are rewritten there, before the component and build edits
    root_text = changed_mesh_files.pop(ROOT_MODEL, None) or zin.read(ROOT_MODEL).decode("utf-8")
    # component transforms (seat)
    seated = {s["part"] for s in seat}
    for oid, parts in objects.items():
        m = re.search(rf'<object id="{oid}"[^>]*>.*?</object>', root_text, re.S)
        blk = m.group(0)
        comps = list(re.finditer(r"<component\b[^>]*/>", blk))
        new = blk
        for p, c in zip(parts, comps):
            if p.key in seated:
                tag = c.group(0)
                new = new.replace(tag, re.sub(r'transform="[^"]*"', f'transform="{fmt_tf(p.A, p.t)}"', tag), 1)
        root_text = root_text.replace(blk, new, 1)
    # build items in print order
    bm = re.search(r"(<build\b[^>]*>)(.*?)(\s*</build>)", root_text, re.S)
    item_tags = {int(re.search(r'objectid="(\d+)"', t).group(1)): t for t in re.findall(r"<item\b[^>]*/>", bm.group(2))}
    new_items = []
    for o in objs:
        t = np.array([o["txy"][0], o["txy"][1], o["tz"]])
        o["t"] = t
        tag = item_tags[o["id"]]
        tf = f'transform="{fmt_tf(o["A"], t)}"'
        tag = re.sub(r'transform="[^"]*"', tf, tag) if "transform=" in tag else tag.replace("<item ", f"<item {tf} ", 1)
        new_items.append("\n  " + tag)
    root_text = root_text[:bm.start(2)] + "".join(new_items) + root_text[bm.end(2):]

    # model_settings
    for oid in build_ids:
        o = cfg_obj.get(oid)
        if o is None:
            o = ET.SubElement(settings, "object", {"id": str(oid)})
            cfg_obj[oid] = o
        set_meta(o, "extruder", obj_fil[oid], after="name")
        cfg_parts = {int(p.get("id")): p for p in o.findall("part")}
        for p in objects[oid]:
            cp = cfg_parts.get(p.mesh_id)
            if cp is None:
                continue
            set_meta(cp, "extruder", obj_fil[oid], create=(p.subtype == "normal_part"))
    plates = settings.findall("plate")
    if not plates:
        raise JobError("model_settings.config has no <plate>")
    first = plates[0]
    keep_id = meta(first, "plater_id").get("value") if meta(first, "plater_id") is not None else "1"
    insts = {}
    for pl in plates:
        for mi in pl.findall("model_instance"):
            pl.remove(mi)
            insts[int(meta(mi, "object_id").get("value"))] = mi
    for o in objs:
        if o["id"] not in insts:
            raise JobError(f"object {o['id']} has no model_instance in any plate")
        first.append(insts[o["id"]])
    set_meta(first, "print_sequence", "by object", after="locked")
    dropped = set()
    for pl in plates[1:]:
        for m in pl.findall("metadata"):
            v = m.get("value", "")
            if v.startswith("Metadata/"):
                dropped.add(v)
        settings.remove(pl)
    for a in settings.findall("assemble"):
        settings.remove(a)
    plate_file = re.compile(r"Metadata/(plate|plate_no_light|top|pick)_(\d+)(_small)?\.png$")
    for n in names:
        m = plate_file.match(n)
        if m and m.group(2) != keep_id:
            dropped.add(n)
    ET.indent(settings, space="  ")
    settings_text = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(settings, encoding="unicode") + "\n"

    # project settings
    if colours:
        n_fil = len(proj.get("filament_colour", []))
        if len(colours) != n_fil:
            raise JobError(f"job lists {len(colours)} colours, project has {n_fil} filaments")
        proj["filament_colour"] = list(colours)
    proj["print_sequence"] = "by object"
    for k in CLEARANCE_KEYS:
        proj[k] = mach[k]
    proj_text = json.dumps(proj, indent=4, ensure_ascii=False) + "\n"

    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w") as zout:
        for info in zin.infolist():
            n = info.filename
            if n in dropped:
                continue
            if n == ROOT_MODEL:
                data = root_text.encode()
            elif n == "Metadata/model_settings.config":
                data = settings_text.encode()
            elif n == "Metadata/project_settings.config":
                data = proj_text.encode()
            elif n == "Metadata/filament_sequence.json":
                fs = json.loads(zin.read(n))
                data = json.dumps({k: v for k, v in fs.items() if k == f"plate_{keep_id}"}).encode()
            elif n in changed_mesh_files:
                data = changed_mesh_files[n].encode()
            else:
                data = zin.read(n)
            zi = zipfile.ZipInfo(n, date_time=info.date_time)
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            zout.writestr(zi, data)
    tmp.replace(out)

    # reports
    part_map = {}
    for oid in build_ids:
        for p in objects[oid]:
            part_map[p.key] = {"mesh_id": p.mesh_id, "mesh_file": p.mesh.file, "subtype": p.subtype,
                               "name": p.name, "object_id": oid, "filament": obj_fil[oid]}
    write_json(job.part_map, part_map)
    report = {
        "source": str(src), "output": str(out), "tool_version": tool_version(), "scale": scale,
        "order": [o["id"] for o in objs],
        "objects": [{
            "id": o["id"], "order": i + 1, "filament": o["filament"],
            "colour": colours[o["filament"] - 1] if colours else None,
            "height": round(o["height"], 4), "side": o["side"],
            "translation": [round(float(x), 4) for x in o["t"]],
            "footprint_bbox": [round(float(o["hull_placed"][:, 0].min()), 3), round(float(o["hull_placed"][:, 1].min()), 3),
                               round(float(o["hull_placed"][:, 0].max()), 3), round(float(o["hull_placed"][:, 1].max()), 3)],
        } for i, o in enumerate(objs)],
        "rule": rc,
        "paint_stripped": paint_report,
        "vertex_overrides": overrides,
        "seat": seat,
        "assemble": "deleted",
        "dropped_files": sorted(dropped),
        "plate": {"size": [W, H], "margin": margin, "kept_plate_id": keep_id},
        "machine": {k: mach.get(k) for k in (*CLEARANCE_KEYS, "printable_height", "nozzle_height", "printer_model")},
    }
    write_json(job.retarget_report, report)
    return report


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("job")
    a = ap.parse_args(argv)
    r = retarget(Job(a.job))
    print(f"wrote {r['output']}  scale {r['scale']}  order {r['order']}  assemble {r['assemble']}")
    print(f"{'ord':>3} {'obj':>4} {'fil':>3} {'colour':8} {'height':>7} {'limit':>6} {'margin':>7}  side")
    for o, v in zip(r["objects"], r["rule"]["vertical"]):
        print(f"{o['order']:>3} {o['id']:>4} {o['filament']:>3} {o['colour'] or '':8} {o['height']:7.3f} "
              f"{v['limit']:6.1f} {v['margin']:7.3f}  {o['side']}  ({v['why']})")
    for p in r["rule"]["pairs"]:
        print(f"  hull distance {p['a']}-{p['b']}: {p['hull_distance']:.2f} mm (required > {p['required']}, margin {p['margin']:.2f})")
    print(f"  seated parts: {len(r['seat'])}; overrides: {len(r['vertex_overrides'])}")


if __name__ == "__main__":
    main()
