"""Tests for the estimators of tools/verify_fit.py: socket statistics (eye lip,
interior / overhang clearance, snap undercut) and the thin-zone G-code sampler.

Run: make test
"""

import math
import sys
from pathlib import Path

import numpy as np
import pytest
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import verify_fit as V  # noqa: E402


# ------------------------------------------------------------------ sockets


def socket_mesh(r_in=5.2, r_ceiling=5.3, mouth_deg=60.0, axis=(1.0, 0, 0), subdiv=6):
    """Concave spherical socket around the origin: an inward-facing sphere of
    radius ``r_in`` with the cap within ``mouth_deg`` of ``axis`` removed (the
    mouth), and radius ``r_ceiling`` where the direction is within 40 deg of +z
    (a ceiling that overhangs by more than 50 deg in print pose = identity)."""
    s = trimesh.creation.icosphere(subdivisions=subdiv)
    v = np.asarray(s.vertices, float)
    ax = np.asarray(axis, float) / np.linalg.norm(axis)
    r = np.where(v[:, 2] > math.cos(math.radians(40)), r_ceiling, r_in)
    m = trimesh.Trimesh(v * r[:, None], np.asarray(s.faces)[:, ::-1], process=False)  # inward normals
    # exact mouth: keep the side of the plane a = r_in cos(mouth) away from the axis
    return m.slice_plane(ax * r_in * math.cos(math.radians(mouth_deg)), -ax)


def test_socket_stats_lip_interior_overhang():
    R = 5.0
    m = socket_mesh()
    st = V.socket_stats(m, [0, 0, 0], R, np.eye(3), axis=[1, 0, 0], rng=np.random.default_rng(1), spacing=0.05)
    # narrowest opening = r_in * sin(mouth angle) on most sectors (the ceiling widens ~4 of 24)
    assert abs(st["lip"] - (R - 5.2 * math.sin(math.radians(60)))) < 0.005
    assert abs(st["interior"] - 0.2) < 0.005
    assert abs(st["overhang"] - 0.3) < 0.01
    assert st["overhang_samples"] > 1000


def test_socket_stats_axis_estimated_and_print_rotation():
    R = 5.0
    m = socket_mesh(r_ceiling=5.2, axis=(0, 1.0, 0))
    st = V.socket_stats(m, [0, 0, 0], R, None, axis=None, rng=np.random.default_rng(2), spacing=0.05)
    assert abs(abs(st["axis"][1]) - 1) < 0.02
    assert abs(st["lip"] - (R - 5.2 * math.sin(math.radians(60)))) < 0.005
    # turned upside down in print pose: the "ceiling" region is the floor, and vice versa
    m2 = socket_mesh(r_ceiling=5.3, axis=(1.0, 0, 0))
    flip = np.diag([1.0, -1.0, -1.0])
    st2 = V.socket_stats(m2, [0, 0, 0], R, flip, axis=[1, 0, 0], rng=np.random.default_rng(3), spacing=0.05)
    assert abs(st2["overhang"] - 0.2) < 0.005


# ------------------------------------------------------------------ G-code sampler

GCODE = """\
; header
G90
M83
G1 X0 Y0 Z5 F3000
; CHANGE_LAYER
; Z_HEIGHT: 0.2
; LAYER_HEIGHT: 0.2
; start printing object, unique label id: 7
; FEATURE: Outer wall
G1 X0 Y0 F600
G1 X10 Y0 E.5
; FEATURE: Support
G1 X10 Y5
G1 X20 Y5 E.5
; FEATURE: Inner wall
G1 X20 Y20
G3 X10 Y20 I-5 J0 E.3
G1 X30 Y30
G1 X40 Y30 E-.8
; WIPE_START
G1 X50 Y30 E-.2
; stop printing object, unique label id: 7
; CHANGE_LAYER
; Z_HEIGHT: 0.28
; LAYER_HEIGHT: 0.08
; start printing object, unique label id: 7
; FEATURE: Sparse infill
G1 X0 Y10 F600
G2 X0 Y10 I1 J0 E1
G91
G1 X5 Y0 E.2
G90
; stop printing object, unique label id: 7
"""


def test_parse_extrusions_lines_arcs_features():
    ext = V.parse_extrusions(GCODE.splitlines())
    assert set(ext) == {7}
    l1, l2 = ext[7][0.2], ext[7][0.28]
    # layer 1: the outer wall line, the arc as chords; support, travel and negative-E wipes excluded
    assert np.allclose(l1[0], [0, 0, 10, 0])
    arc = l1[1:]
    ends = np.r_[arc[:, :2], arc[-1:, 2:]]
    assert np.allclose(ends[0], [20, 20]) and np.allclose(ends[-1], [10, 20])
    r = np.linalg.norm(ends - [15, 20], axis=1)
    assert np.allclose(r, 5, atol=1e-9)
    assert (ends[:, 1] >= 20 - 1e-9).all()  # G3 from (20,20) ccw about (15,20): the upper half circle
    assert not any(np.allclose(s, [10, 5, 20, 5]) for s in l1)
    # layer 2: a full circle (start == end) and a relative (G91) line
    circ = l2[:-1]
    pts = circ[:, :2]
    assert np.allclose(np.linalg.norm(pts - [1, 10], axis=1), 1, atol=1e-9) and np.ptp(pts[:, 0]) > 1.9
    assert np.allclose(l2[-1], [0, 10, 5, 10])


def test_coverage_per_layer_and_radius():
    ext = V.parse_extrusions(GCODE.splitlines())[7]
    pts = np.array([
        [5.0, 0.25, 0.10],   # 0.25 from the outer wall, layer 1: covered
        [5.0, 0.35, 0.10],   # 0.35 away: not covered
        [15.0, 5.0, 0.15],   # on the support line only: not covered
        [15.0, 25.2, 0.20],  # 0.2 outside the arc apex (15, 25), top of layer 1: covered
        [5.0, 0.0, 0.25],    # on the layer-1 wall but in layer 2: not covered
        [3.0, 10.1, 0.28],   # 0.1 from the layer-2 relative line: covered
        [2.0, 10.0, 0.40],   # above the last layer: not covered
    ])
    hit = V.coverage(pts, ext, radius=0.3)
    assert hit.tolist() == [True, False, False, True, False, True, False]


def test_thin_samples_select_thin_plate_only():
    # a 0.3 mm plate (thin) and a 2 mm block (thick), scaled by 0.5 in the plate transform
    thin = trimesh.creation.box(extents=(20, 20, 0.6))
    thick = trimesh.creation.box(extents=(20, 20, 4.0))
    thick.apply_translation((40, 0, 0))
    m = trimesh.util.concatenate([thin, thick])
    T = np.diag([0.5, 0.5, 0.5, 1.0])
    pts, tt, n = V.thin_samples(np.asarray(m.vertices), np.asarray(m.faces), T, rng=np.random.default_rng(0),
                                spacing=0.2)
    assert len(pts) > 0 and (pts[:, 0] < 10).all()  # all from the thin plate (x in -5..5 after scaling)
    assert np.allclose(np.median(tt), 0.3, atol=0.01)


def test_coverage_restricted_to_own_footprint():
    # part A: a 2 x 2 mm plate around the origin; a thin sample on its +x edge
    a = trimesh.creation.box(extents=(2, 2, 0.4))
    foot = V.part_footprint(np.asarray(a.vertices), np.asarray(a.faces), np.eye(4), rng=np.random.default_rng(0))
    pt = np.array([[1.0, 0.0, 0.1]])
    near_own = {0.2: np.array([[0.8, -0.5, 0.8, 0.5]])}             # A's own wall, 0.2 inside the edge
    neighbour = {0.2: np.array([[1.2, -5.0, 1.2, 5.0]])}            # a long line of another part, 0.2 away
    assert V.coverage(pt, near_own, foot=foot).tolist() == [True]
    assert V.coverage(pt, neighbour).tolist() == [True]             # unrestricted: the neighbour covers it
    assert V.coverage(pt, neighbour, foot=foot).tolist() == [False]  # restricted: it does not
    segs = np.array([[0, 0, 1.4, 0], [0, 0, 1.7, 0], [3, 3, 4, 4]])
    assert V.in_footprint(segs, foot).tolist() == [True, False, False]


def test_lip_target_from_plan():
    assert V.lip_target({"lip_target_final": 0.0658}, {}) == 0.0658
    assert V.lip_target({"joint": "x"}, {"lip_target_final": 0.05}) == 0.05
    import pytest
    with pytest.raises(SystemExit):
        V.lip_target({"joint": "x", "lip_target_final": "scaled"}, {})


def _two_plates():
    """Two 2 x 2 x 0.3 mm plates (A at x = 0, B at x = 6) on the bed, in plate coordinates."""
    a = trimesh.creation.box(extents=(2, 2, 0.3))
    a.apply_translation((0, 0, 0.15))
    b = a.copy()
    b.apply_translation((6, 0, 0))
    m = trimesh.util.concatenate([a.subdivide().subdivide(), b.subdivide().subdivide()])
    return np.asarray(m.vertices, float), np.asarray(m.faces)


def _raster(x0, x1, tops=(0.2, 0.28, 0.36)):
    ys = np.arange(-0.9, 0.91, 0.3)
    segs = np.array([[x0, y, x1, y] for y in ys])
    return {z: segs for z in tops}


def test_thin_coverage_population_fixed_on_source():
    v, f = _two_plates()
    # the fit thickens plate A to 0.6 mm (printable); B stays 0.3 mm
    out = v.copy()
    top_a = (out[:, 0] < 3) & (out[:, 2] > 0.2)
    out[top_a, 2] += 0.3
    gcode = _raster(-0.9, 0.9, tops=(0.2, 0.28, 0.36, 0.44, 0.52, 0.6))  # only A is printed, B is dropped
    I4 = np.eye(4)
    fit = V.thin_coverage(v, f, out, f, I4, I4, gcode, rng=np.random.default_rng(0))
    # old definition: A left the population, only the unprinted B remains -> 0; it hides that A is now printed
    assert fit["coverage_remaining_thin"] == 0.0
    # new definition: fixed population A + B (equal areas), A covered -> 0.5
    assert abs(fit["coverage"] - 0.5) < 0.03
    assert abs(fit["uncovered_surface_fraction"] - fit["thin_fraction"] * 0.5) < 0.03
    # invariance: without thickening and with the same G-code the new coverage is the same, the old one is not
    none = V.thin_coverage(v, f, v, f, I4, I4, gcode, rng=np.random.default_rng(0))
    assert abs(none["coverage"] - fit["coverage"]) < 0.02
    assert abs(none["coverage_remaining_thin"] - 0.5) < 0.03


# ------------------------------------------------------------------ groove re-profile


def test_groove_measure_before_and_after(strap):
    import meshops as MO

    v, f = strap()
    he = [3.4, 0.9, 0.8]
    disp, _ = MO.groove_fill(v, f, [0.0, -1.1, 0.0], [1.0, 0, 0], [0, -1.0, 0], he, 0.5, 0.02)
    out = v + disp[:, None] * np.array([0, -1.0, 0])
    s = 0.5  # the zone is in original mm; the measured meshes are at final scale
    zone = {"part": "B", "kind": "reprofile", "center": [0.0, -1.1, 0.0],
            "params": {"mode": "groove", "joint": "B groove", "along": [1.0, 0, 0], "outward": [0, -1.0, 0],
                       "half_extents_orig": he, "depth_target_final": 0.25}}
    g = V.groove_measure(zone, s, v * s, f, out * s, f)
    assert g["part"] == "B" and g["depth_target"] == 0.25
    assert g["depth_before"] == pytest.approx(1.15 * s, abs=0.005)
    assert g["depth"] == pytest.approx(0.5 * s, abs=0.005)
    assert g["depth_min"] <= g["depth"] <= g["depth_max"]
    assert g["thickness_min_before"] == pytest.approx(0.55 * s, abs=0.005)
    assert g["thickness_min"] == pytest.approx(1.2 * s, abs=0.005)
    assert g["thickness_floor_before"] == pytest.approx(0.55 * s, abs=0.005)
    assert g["thickness_floor"] == pytest.approx(1.2 * s, abs=0.005)
    assert g["columns"] > 100


def test_groove_displacement_against_the_retraction_alone(strap):
    import fit_apply as FAp
    import fit_plan as FP
    import trimesh

    v, f = strap()
    pose = np.eye(4)
    pose[:3, 3] = [1.0, 2.0, 3.0]                     # the zone is in the assembled pose
    asm = {"B": trimesh.Trimesh(trimesh.transform_points(v, pose), f, process=False)}
    decl = {"part": "B", "center_orig": [1.0, 0.9, 3.0], "along": [1.0, 0, 0], "outward": [0, -1.0, 0],
            "half_extents_orig": [3.4, 0.9, 0.8], "depth": 0.5}
    (z,) = FP.groove_zones([decl], asm, 1.0, {"B": 1.0}, {"B": 0.01})
    fit = {"thin_guard": 0.22, "thin_ramp": 0.05}
    out, _ = FAp.apply_part(v, f, 0.01, 1.0, fit, FAp.zones_raw([z], pose))
    k = 1.0                                           # final mm per mesh unit, as in apply_part above
    d = V.groove_displacement(z, v, f, out, 0.01, k, fit, [], pose)
    assert d["outside_disp_max"] == 0.0 and d["back_disp_max"] == 0.0
    assert d["n_outside"] > 0 and d["n_behind"] > 0
    assert d["fill_disp_max"] == pytest.approx(0.65 * k, abs=0.005)
    moved = out.copy()
    back = np.flatnonzero((v[:, 1] == 0) & (np.abs(v[:, 2]) < 0.5) & (np.abs(v[:, 0]) < 1.0))
    moved[back[0]] += [0.0, 0.002, 0.0]                # a back-face vertex behind the window
    assert V.groove_displacement(z, v, f, moved, 0.01, k, fit, [], pose)["back_disp_max"] == pytest.approx(0.002)
