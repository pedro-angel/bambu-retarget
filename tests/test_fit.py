"""Tests for tools/meshops.py and the pure parts of tools/fit_plan.py.

Run: uv run --with pytest --with numpy --with scipy --with trimesh --with embreex \
         --with matplotlib pytest tests/test_fit.py
"""

import sys
from pathlib import Path

import numpy as np
import pytest
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fit_plan as FP  # noqa: E402
import meshops as MO  # noqa: E402


def box(extents, subdiv=0):
    m = trimesh.creation.box(extents=extents)
    for _ in range(subdiv):
        m = m.subdivide()
    return np.asarray(m.vertices, float), np.asarray(m.faces)


def test_cube_retract_every_face_including_edges():
    v, f = box((1, 1, 1), subdiv=3)
    out, info = MO.retract(v, f, 0.05, return_info=True)
    # every vertex lies on the surface of the cube of half-size 0.45
    cheb = np.abs(out).max(1)
    assert np.all(np.abs(cheb - 0.45) <= 0.002)
    # vertices on each original face moved inwards by 0.05 along that face normal
    for ax in range(3):
        for sgn in (1, -1):
            on = np.isclose(v[:, ax], 0.5 * sgn)
            assert np.allclose(out[on, ax], 0.45 * sgn, atol=0.002)
    assert info["flipped"] == 0
    assert np.linalg.norm(out - v, axis=1).max() <= 2 * 0.05 + 1e-12


def test_sphere_retract():
    m = trimesh.creation.icosphere(subdivisions=4, radius=5.0)
    v, f = np.asarray(m.vertices), np.asarray(m.faces)
    out, info = MO.retract(v, f, 0.05, return_info=True)
    r = np.linalg.norm(out, axis=1)
    assert abs(r.mean() - 4.95) <= 0.002
    assert np.all(np.abs(r - 4.95) <= 0.002)
    assert info["flipped"] == 0


def test_socket_reprofile_keeps_mouth_band_and_sets_interior():
    R = 5.0
    m = trimesh.creation.icosphere(subdivisions=5, radius=R)
    v = np.asarray(m.vertices)
    axis = np.array([0, 0, 1.0])  # mouth towards +z
    rim, band, blend = 76.0, 12.0, 6.0
    fn = lambda x: MO.socket_target_radius(x, np.zeros(3), axis, rim, band, blend, R + 0.20)
    out = MO.reprofile_socket(v, np.zeros(3), fn)
    th = MO.polar_angle_deg(v, np.zeros(3), axis)
    r = np.linalg.norm(out, axis=1)
    in_band = (th >= rim) & (th <= rim + band)
    assert in_band.sum() > 50
    assert np.all(np.abs(r[in_band] - R) <= 0.005)  # mouth band as scaled
    assert np.allclose(out[th < rim], v[th < rim])  # outside the socket untouched
    interior = th >= rim + band + blend
    assert np.allclose(r[interior], R + 0.20, atol=1e-9)
    # the blend is monotone between band and interior
    mid = (th > rim + band) & (th < rim + band + blend)
    assert np.all((r[mid] >= R - 1e-9) & (r[mid] <= R + 0.20 + 1e-9))


def test_overhang_extra_only_where_normal_points_down_more_than_45deg():
    R = 5.0
    m = trimesh.creation.icosphere(subdivisions=5, radius=R)
    v = np.asarray(m.vertices)
    axis = np.array([1.0, 0, 0])  # mouth facing +x, so the socket has a ceiling (+z side)
    down = np.array([0, 0, -1.0])
    tgt = MO.socket_target_radius(v, np.zeros(3), axis, 76.0, 12.0, 6.0, R + 0.2, overhang_extra=0.1,
                                  down_dir=down, overhang_deg=45.0, overhang_ramp_deg=5.0)
    th = MO.polar_angle_deg(v, np.zeros(3), axis)
    interior = th >= 76 + 12 + 6
    u = v / np.linalg.norm(v, axis=1)[:, None]
    below = np.degrees(np.arcsin(np.clip((-u) @ down, -1, 1)))  # socket-normal angle below horizontal
    assert np.allclose(tgt[interior & (below <= 45)], R + 0.2)
    assert np.allclose(tgt[interior & (below >= 50)], R + 0.3)
    assert (interior & (below >= 50)).sum() > 20


def test_thin_plate_untouched_by_guard():
    v, f = box((10, 10, 0.3), subdiv=2)
    th = MO.local_thickness(v, f)
    w = MO.thickness_guard_weight(th, 0.05, thin_guard=0.40)
    # the plate faces read 0.3; only the 0.3 mm side walls read more
    assert np.median(th[np.isfinite(th)]) == pytest.approx(0.3, abs=0.002)
    out = MO.retract(v, f, 0.05 * w)
    big = np.abs(v[:, 2]) > 0.1  # top and bottom faces
    assert np.allclose(out[big], v[big])
    assert MO.flipped_faces(v, out, f).sum() == 0


def test_protected_zone_has_zero_displacement():
    m = trimesh.creation.icosphere(subdivisions=4, radius=5.0)
    v, f = np.asarray(m.vertices), np.asarray(m.faces)
    c = np.array([0, 0, 5.0])  # zone on the north pole
    mask = MO.sphere_zone_mask(v, c, 2.0, tol=0.1, falloff=1.0)
    out = MO.retract(v, f, 0.05 * (1 - mask))
    inside = np.linalg.norm(v - c, axis=1) <= 2.1
    assert inside.sum() > 10
    assert np.allclose(out[inside], v[inside])
    far = np.linalg.norm(v - c, axis=1) >= 3.1
    assert np.allclose(np.linalg.norm(out[far], axis=1), 4.95, atol=0.002)
    assert MO.flipped_faces(v, out, f).sum() == 0


def test_fix_flips_removes_inversions():
    v, f = box((10, 10, 0.3), subdiv=1)
    out, info = MO.retract(v, f, 0.2, return_info=True)  # more than half the thickness: would invert walls
    assert info["flipped"] == 0
    assert MO.flipped_faces(v, out, f).sum() == 0


def test_bounded_solve_three_joint_chain():
    keys = ["A", "B", "C", "D"]
    eqs = [("A", "B", 0.09), ("B", "C", 0.30), ("C", "D", 0.15)]  # the middle one is infeasible (> 2 delta_max)
    d, res = MO.solve_deltas(keys, eqs, delta_max=0.10, w=100.0, band=(0.02, 0.05))
    assert all(0 <= d[k] <= 0.10 + 1e-12 for k in keys)
    assert len(res) == 3
    assert abs(res[0]) < 0.02 and abs(res[2]) < 0.02
    assert res[1] < -0.02  # reported, not hidden
    for (a, b, r), rr in zip(eqs, res):
        assert rr == pytest.approx(d[a] + d[b] - r)


# One free part shared by five joints whose other sides are pinned: four joints need nothing, one
# needs 0.035 (the shape of the lid of Present #1).
SHARED = [("L", "P1", 0.0), ("L", "P2", 0.0), ("L", "P3", 0.0), ("L", "P4", 0.0), ("L", "P5", 0.035)]
PINNED = {k: 0.0 for k in ("P1", "P2", "P3", "P4", "P5")}


def test_solve_symmetric_band_is_plain_least_squares():
    # lo == hi: sum d^2 + w sum res^2; one free part: d = w sum(rhs) / (1 + n w)
    d, res = MO.solve_deltas(["L"], SHARED, delta_max=0.05, w=100.0, fixed=PINNED, band=(0.05, 0.05))
    assert d["L"] == pytest.approx(100 * 0.035 / (1 + 5 * 100), abs=1e-9)
    assert res[4] < -0.02  # the symmetric penalty leaves the tight joint below the gate band


def test_solve_asymmetric_band_tight_side_costs_hi_over_lo_squared():
    # band (0.02, 0.05): a negative residual costs (0.05 / 0.02)^2 = 6.25 times a positive one of the
    # same size, so -0.02 costs as much as +0.05. Here the four zero-rhs residuals are positive and
    # the fifth negative: d = w * 6.25 * 0.035 / (1 + 4 w + 6.25 w)
    d, res = MO.solve_deltas(["L"], SHARED, delta_max=0.05, w=100.0, fixed=PINNED, band=(0.02, 0.05))
    assert d["L"] == pytest.approx(100 * 6.25 * 0.035 / (1 + 4 * 100 + 6.25 * 100), abs=1e-9)
    assert res[4] < 0 < res[0]
    assert all(-0.02 <= r <= 0.05 for r in res)
    for (a, b, r), rr in zip(SHARED, res):
        assert rr == pytest.approx(d.get(a, 0.0) + d.get(b, 0.0) - r)


def test_solve_keeps_bounds_and_rejects_bad_band():
    one = {"P": 0.0}
    d, _ = MO.solve_deltas(["L"], [("L", "P", 0.5)], delta_max=0.05, w=100.0, fixed=one, band=(0.02, 0.05))
    assert d["L"] == pytest.approx(0.05)
    d, _ = MO.solve_deltas(["L"], [("L", "P", -0.5)], delta_max=0.05, w=100.0, fixed=one, band=(0.02, 0.05))
    assert d["L"] == 0.0
    for band in ((0.0, 0.05), (0.02, -0.05), (0.05, 0.02)):
        with pytest.raises(ValueError):
            MO.solve_deltas(["L"], SHARED, delta_max=0.05, w=100.0, fixed=PINNED, band=band)


def test_plan_solves_with_the_gate_band(monkeypatch):
    import gate as G

    parts = {"L": {}, **{f"P{i}": {"pin": True} for i in range(1, 6)}}
    joints = [{"a": "L", "b": f"P{i}", "type": "clearance", "status": "verified"} for i in range(1, 6)]
    # cap 0.1, s 0.5: gap 0.3 scales to 0.15 >= target (rhs 0); gap 0.13 scales to 0.065 (rhs 0.035)
    gaps = {0: 0.3, 1: 0.3, 2: 0.3, 3: 0.3, 4: 0.13}
    pol = dict(POLICY, clearance_cap=0.1, delta_max=0.05)
    out, rows = FP.plan_deltas(parts, joints, gaps, {}, pol, s=0.5)
    assert [round(r["rhs"], 9) for r in rows] == [0.0, 0.0, 0.0, 0.0, 0.035]
    k = (G.JOINT_HI / G.JOINT_LO) ** 2
    assert out["L"]["delta"] == pytest.approx(100 * k * 0.035 / (1 + 4 * 100 + k * 100), abs=1e-9)
    # one definition: the plan follows the gate's band
    monkeypatch.setattr(G, "JOINT_LO", G.JOINT_HI)
    out2, _ = FP.plan_deltas(parts, joints, gaps, {}, pol, s=0.5)
    assert out2["L"]["delta"] == pytest.approx(100 * 0.035 / (1 + 5 * 100), abs=1e-9)


POLICY = {"clearance_cap": 0.20, "press_target": 0.04, "default_delta": 0.03, "delta_max": 0.10,
          "thin_guard": 0.40, "w": 100.0, "bias": 0.0}


def test_plan_inherited_pinned_and_default():
    parts = {"post": {}, "coat": {}, "arm": {}, "arm2": {"inherit": "arm"}, "cuff": {}, "hat": {},
             "eye": {}, "head": {}}
    joints = [{"a": "post", "b": "coat", "type": "clearance", "status": "verified"},
              {"a": "arm", "b": "coat", "type": "clearance", "status": "verified"},
              {"a": "eye", "b": "head", "type": "eye_socket", "status": "verified"},
              {"a": "cuff", "b": "arm", "type": "clearance", "status": "unverified"},
              {"a": "hat", "b": "head", "type": "clearance", "status": "approx"}]
    gaps = {0: 0.16, 1: 0.11}
    thick = {"cuff": 0.7, "post": 2.0, "coat": 2.0, "arm": 2.0, "arm2": 2.0, "hat": 2.0, "eye": 20, "head": 2}
    out, rows = FP.plan_deltas(parts, joints, gaps, thick, POLICY, s=0.43)
    assert out["arm2"]["delta"] == out["arm"]["delta"] and out["arm2"]["source"] == "inherited"
    assert out["cuff"] == {"delta": 0.0, "source": "pinned", "why": out["cuff"]["why"]}  # 0.7*0.43 < 0.40
    assert out["eye"]["delta"] == 0.0 and out["eye"]["source"] == "pinned"
    assert out["hat"]["delta"] == 0.03 and out["hat"]["source"] == "default"
    assert out["head"]["source"] == "default"
    r0 = rows[0]
    assert r0["target"] == pytest.approx(0.16)
    assert out["post"]["delta"] + out["coat"]["delta"] == pytest.approx(0.16 - 0.43 * 0.16, abs=0.002)


def test_plan_never_negative_rhs():
    parts = {"a": {}, "b": {}}
    joints = [{"a": "a", "b": "b", "type": "clearance", "status": "verified"}]
    out, rows = FP.plan_deltas(parts, joints, {0: 0.5}, {}, POLICY, s=0.9)  # 0.2 - 0.45 < 0
    assert rows[0]["rhs"] == 0.0
    assert out["a"]["delta"] == 0.0 and out["b"]["delta"] == 0.0


def test_unknown_part_key_exits_naming_it():
    doc = {"parts": {"1:0": {}}, "joint": [{"a": "1:0", "b": "9:9", "type": "press", "status": "verified"}]}
    with pytest.raises(SystemExit) as e:
        FP.validate_joints(doc, {"1:0": "normal_part"})
    assert "9:9" in str(e.value.code)


def test_modifier_part_rejected():
    doc = {"parts": {"1:0": {}, "1:1": {}}, "joint": []}
    with pytest.raises(SystemExit) as e:
        FP.validate_joints(doc, {"1:0": "normal_part", "1:1": "modifier_part"})
    assert "1:1" in str(e.value.code)


def test_height_scale_rule():
    assert FP.height_scale(50.0, 116.495, 0.03, 0.04) == pytest.approx(50.07 / 116.495)


def test_merge_and_write_back_order():
    v, f = box((1, 1, 1))
    # duplicate every vertex: faces use the copies for half the faces
    v2 = np.vstack([v, v])
    f2 = f.copy()
    f2[::2] += len(v)
    vm, fm, inv = MO.merge_vertices(v2, f2)
    assert len(vm) == len(v)
    assert np.allclose(vm[inv], v2)
    out = MO.retract(vm, fm, 0.05)[inv]
    assert out.shape == v2.shape
    assert np.allclose(out[: len(v)], out[len(v):])


def test_extreme_delta_follows_thickness_guard():
    h = np.array([10.0, 10.0, 5.0])  # two vertices at the extreme
    thick = np.array([5.0, 5.0, 5.0])
    assert FP.extreme_delta(h, thick, 0.04, 1.0, POLICY | {"thin_ramp": 0.1}) == pytest.approx(0.04)
    thick = np.array([5.0, 0.3, 5.0])  # one extreme vertex is thin: it does not move
    assert FP.extreme_delta(h, thick, 0.04, 1.0, POLICY | {"thin_ramp": 0.1}) == pytest.approx(0.0)


# ---- thickening of parts pinned as thin


def test_thicken_thin_plate_reaches_target():
    v, f = box((6, 6, 0.25), subdiv=4)
    out, info = MO.thicken_thin(v, f, 0.45, 0.13, return_info=True)
    top = v[:, 2] > 0
    mid = (np.abs(v[:, 0]) < 2) & (np.abs(v[:, 1]) < 2)  # away from the side walls
    th = out[mid & top, 2].min() - out[mid & ~top, 2].max()
    assert th == pytest.approx(0.45, abs=0.01)
    assert info["flipped"] == 0 and MO.flipped_faces(v, out, f).sum() == 0


def test_thicken_leaves_thick_plate_untouched():
    v, f = box((6, 6, 0.6), subdiv=2)
    out = MO.thicken_thin(v, f, 0.45, 0.13)
    assert np.allclose(out, v)


def wedge(length=4.0, height=0.6, width=3.0, n=40):
    """Closed wedge prism: thickness tapers linearly from `height` at x=0 to 0 at x=length."""
    xs = np.linspace(0, length, n)
    ys = np.array([-width / 2, width / 2])
    top = [(x, y, height * (1 - x / length) / 2) for x in xs for y in ys]
    bot = [(x, y, -height * (1 - x / length) / 2) for x in xs for y in ys]
    v = np.array(top + bot)
    nt = len(top)
    idx = lambda i, j: 2 * i + j
    f = []
    for i in range(n - 1):
        a, b, c, d = idx(i, 0), idx(i, 1), idx(i + 1, 0), idx(i + 1, 1)
        f += [[a, c, b], [b, c, d]]  # top (normal +z)
        f += [[a + nt, b + nt, c + nt], [b + nt, d + nt, c + nt]]  # bottom
        f += [[a, a + nt, c], [c, a + nt, c + nt]]  # side y = -w/2
        f += [[b, d, b + nt], [d, d + nt, b + nt]]  # side y = +w/2
    f += [[0, 1, nt], [1, nt + 1, nt]]  # back face x = 0
    m = trimesh.Trimesh(v, np.array(f), process=False)
    if m.volume < 0:
        m.invert()
    # weld the knife edge (top and bottom rows coincide at x = length)
    vm, fm, _ = MO.merge_vertices(np.asarray(m.vertices), np.asarray(m.faces))
    keep = (fm[:, 0] != fm[:, 1]) & (fm[:, 1] != fm[:, 2]) & (fm[:, 0] != fm[:, 2])
    return vm, fm[keep]


def test_thicken_wedge_capped_and_no_flips():
    v, f = wedge()
    out, info = MO.thicken_thin(v, f, 0.45, 0.13, return_info=True)
    d = np.linalg.norm(out - v, axis=1)
    assert d.max() <= 0.13 + 1e-9
    assert d.max() > 0.1  # it did grow near the tip
    assert MO.flipped_faces(v, out, f).sum() == 0
    # no surface passes through another
    assert len(MO.new_crossings(v, out, f)) == 0
    assert MO.overlap_samples(out, f, reference=v)[0] == 0


def test_only_parts_pinned_thin_get_thicken():
    parts = {"cuff": {}, "eye": {}, "arm": {}}
    joints = [{"a": "eye", "b": "arm", "type": "eye_socket", "status": "verified"}]
    pol = POLICY | {"thin_thicken_to": 0.45, "thin_thicken_max": 0.13}
    out, _ = FP.plan_deltas(parts, joints, {}, {"cuff": 0.7, "eye": 20.0, "arm": 2.0}, pol, s=0.43)
    # plan_deltas only pins; the thicken mark is added by mark_thicken
    FP.mark_thicken(out, pol)
    assert out["cuff"]["thicken"] == {"to": 0.45, "max": 0.13, "side": "both"}
    assert "thicken" not in out["eye"] and "thicken" not in out["arm"]
    out2, _ = FP.plan_deltas(parts, joints, {}, {"cuff": 0.7}, pol | {"thin_thicken_to": 0.0}, s=0.43)
    FP.mark_thicken(out2, pol | {"thin_thicken_to": 0.0})
    assert "thicken" not in out2["cuff"]


def c_ring(r_in=5.0, height=3.0, n_phi=160, n_z=6, gap_deg=60.0):
    """Closed C-shaped ring around +z: inner radius r_in; wall 1.0 mm in the
    middle tapering to 0.25 mm over the last 40 deg at both tips."""
    phis = np.radians(np.linspace(gap_deg / 2, 360 - gap_deg / 2, n_phi))
    span = phis[-1] - phis[0]
    dist_tip = np.minimum(phis - phis[0], phis[-1] - phis)
    wall = 0.25 + 0.75 * np.clip(dist_tip / np.radians(40), 0, 1)
    zs = np.linspace(-height / 2, height / 2, n_z)
    def grid(radius):
        return np.array([[r * np.cos(p), r * np.sin(p), z] for z in zs for p, r in zip(phis, radius)])
    inner = grid(np.full(n_phi, r_in))
    outer = grid(r_in + wall)
    v = np.vstack([inner, outer])
    N = n_phi * n_z
    I_ = lambda iz, ip: iz * n_phi + ip
    f = []
    for iz in range(n_z - 1):
        for ip in range(n_phi - 1):
            a, b, c, d = I_(iz, ip), I_(iz, ip + 1), I_(iz + 1, ip), I_(iz + 1, ip + 1)
            f += [[a, c, b], [b, c, d]]                      # inner wall
            f += [[a + N, b + N, c + N], [b + N, d + N, c + N]]  # outer wall
    for ip in range(n_phi - 1):
        for iz, flip in ((0, False), (n_z - 1, True)):
            a, b = I_(iz, ip), I_(iz, ip + 1)
            q = [[a, b, a + N], [b, b + N, a + N]]
            f += [t[::-1] for t in q] if flip else q
    for ip, flip in ((0, False), (n_phi - 1, True)):
        for iz in range(n_z - 1):
            a, c = I_(iz, ip), I_(iz + 1, ip)
            q = [[a, a + N, c], [c, a + N, c + N]]
            f += [t[::-1] for t in q] if flip else q
    m = trimesh.Trimesh(v, np.array(f), process=False)
    assert m.is_watertight
    if m.volume < 0:
        m.invert()
    return np.asarray(m.vertices), np.asarray(m.faces), r_in, wall, n_phi, n_z


def test_c_ring_outer_side_only():
    v, f, r_in, wall, n_phi, n_z = c_ring()
    out, info = MO.thicken_thin(v, f, 0.45, 0.20, side="outer", return_info=True)
    N = n_phi * n_z
    rad = lambda x: np.linalg.norm(x[:, :2], axis=1)
    assert np.all(np.abs(rad(out[:N]) - r_in) <= 0.005)  # bore unchanged
    assert info["bore_side_max_disp"] <= 0.005
    assert abs(np.dot(info["bore_axis"], [0, 0, 1])) > 0.99
    # mid-height outer vertices in the thin tip zones reach the target; the end
    # column (on the edge with the tangential end face) may follow its
    # neighbours outwards but never inwards
    iz = n_z // 2
    tips = np.where((wall < 0.45) & (np.arange(n_phi) > 0) & (np.arange(n_phi) < n_phi - 1))[0]
    assert len(tips) >= 4
    new_wall = rad(out[N + iz * n_phi + tips]) - r_in
    assert np.all(np.abs(new_wall - 0.45) <= 0.02)
    end = rad(out[N + iz * n_phi + np.array([0, n_phi - 1])]) - r_in  # outer edge of the tip end face
    assert np.all((end >= 0.25 - 0.002) & (end <= 0.45 + 0.02))
    assert info["folded_vertices"] == 0 and MO.flipped_faces(v, out, f).sum() == 0
    assert MO.overlap_samples(out, f, reference=v)[0] == 0
    assert len(MO.new_crossings(v, out, f)) == 0


def test_folds_resolved_to_zero():
    """Two thin plates 0.1 apart: growth without the clearance cap and without
    the fold check makes them overlap; with the fold check (cap still off, so
    only the fold loop can stop it) the result has zero overlaps."""
    a = trimesh.creation.box(extents=(6, 6, 0.25))
    a.apply_translation((0, 0, 0.175))
    b = trimesh.creation.box(extents=(5, 5.5, 0.25))  # not coplanar with a
    b.apply_translation((0, 0, -0.175))
    m = trimesh.util.concatenate([a.subdivide().subdivide().subdivide(), b.subdivide().subdivide().subdivide()])
    v, f = np.asarray(m.vertices), np.asarray(m.faces)
    assert MO.overlap_samples(v, f)[0] == 0  # the input is clean
    naive = MO.thicken_thin(v, f, 0.45, 0.2, smooth_iter=0, fold_check=False, clearance=False)
    assert MO.overlap_samples(naive, f)[0] > 0  # naive growth overlaps
    out, info = MO.thicken_thin(v, f, 0.45, 0.2, clearance=False, return_info=True)
    assert info["fold_rounds"] > 0 and info["folded_vertices"] == 0
    assert MO.overlap_samples(out, f, seed=99)[0] == 0
    assert MO.flipped_faces(v, out, f).sum() == 0
    # with the clearance cap the plates stop short of each other at once
    out2, info2 = MO.thicken_thin(v, f, 0.45, 0.2, return_info=True)
    assert MO.overlap_samples(out2, f, seed=99)[0] == 0


def test_numeric_lip_band_radius():
    R = 5.0
    m = trimesh.creation.icosphere(subdivisions=5, radius=R)
    v = np.asarray(m.vertices)
    axis = np.array([0, 0, 1.0])
    rim, band, blend = 76.0, 12.0, 6.0
    r_ball, lip = 4.9, 0.06
    r_band = (r_ball - lip) / np.sin(np.radians(rim))
    tgt = MO.socket_target_radius(v, np.zeros(3), axis, rim, band, blend, r_ball + 0.2, r_band=r_band)
    th = MO.polar_angle_deg(v, np.zeros(3), axis)
    in_band = (th >= rim) & (th <= rim + band)
    assert np.allclose(tgt[in_band], r_band)
    # opening radius at the rim = r_ball - lip
    assert r_band * np.sin(np.radians(rim)) == pytest.approx(r_ball - lip)
    assert FP.lip_target(0.06, 0.15, 0.43) == 0.06
    assert FP.lip_target("scaled", 0.15, 0.43) == pytest.approx(0.0645)
    with pytest.raises(SystemExit):
        FP.lip_target("wide", 0.15, 0.43)


def test_component_scale_must_be_one():
    FP.check_component_scale("1:0", np.eye(4))
    m = np.diag([0.5, 0.5, 0.5, 1.0])
    with pytest.raises(SystemExit) as e:
        FP.check_component_scale("1:2", m)
    assert "1:2" in str(e.value.code) and "0.5" in str(e.value.code)


def test_many_ray_meshes_do_not_crash():
    """Regression: every ray query used to build a new embree scene; embreex
    scenes are freed only by the cyclic GC and a few hundred of them crashed
    the process (exit 139). Run in a child process so a crash fails the test
    instead of killing pytest."""
    import subprocess
    code = (
        "import sys, numpy as np, trimesh; sys.path.insert(0, %r)\n"
        "import meshops as MO\n"
        "m = trimesh.creation.icosphere(3); v = np.asarray(m.vertices); f = np.asarray(m.faces)\n"
        "o = np.zeros((8, 3)); d = np.tile([1.0, 0, 0], (8, 1))\n"
        "for i in range(1500):\n"
        "    t, _ = MO._ray_first(v * (1 + 1e-6 * i), f, o, d)\n"
        "    assert np.isfinite(t).all()\n"
        "    MO.overlap_rays(v * (1 - 1e-6 * i), f, o, d)\n"
        "print('ok')\n" % str(Path(__file__).resolve().parents[1] / "tools"))
    import shutil
    runs = [[sys.executable, "-c", code]]
    if shutil.which("uv"):  # the tools' PEP-723 runs resolve to Python 3.14, where the crash was seen
        runs.append(["uv", "run", "-q", "--python", "3.14", "--with", "numpy==2.5.5", "--with", "scipy==1.18.1",
                     "--with", "trimesh==5.2.2", "--with", "embreex==4.4.0.post1", "python", "-c", code])
    for cmd in runs:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        assert r.returncode == 0 and r.stdout.strip() == "ok", (cmd[:5], r.returncode, r.stderr[-500:])


def test_bad_rays_and_mesh_fail_cleanly():
    v, f = box((1, 1, 1), 1)
    o = np.array([[0.0, 0, 0], [np.nan, 0, 0], [0.0, 0, 0]])
    d = np.array([[1.0, 0, 0], [1.0, 0, 0], [0, 0, 0]])
    t, tri = MO._ray_first(v, f, o, d)
    assert np.isfinite(t[0]) and np.isinf(t[1]) and np.isinf(t[2])
    vb = v.copy()
    vb[0] = np.nan
    with pytest.raises(ValueError):
        MO._ray_first(vb, f, o[:1], d[:1])


# ------------------------------------------------------------------ socket selection


def relief_socket(r_ball=10.0, r_socket=10.2, relief=0.75, relief_deg=(70.0, 85.0), axis=(0, 0, 1.0)):
    """Solid with a closed spherical cavity (the socket, normals towards the centre) inside an outer
    ball of radius 3 r_ball. Cavity vertices whose polar angle from ``axis`` lies in ``relief_deg``
    are pushed out radially by ``relief``: a relief ring, inward-facing and inside the socket window
    but off the socket sphere. Returns (vertices, faces, ring mask, polar angle)."""
    inner = trimesh.creation.icosphere(subdivisions=4)
    vi = np.asarray(inner.vertices, float) * r_socket
    th = MO.polar_angle_deg(vi, np.zeros(3), np.asarray(axis, float))
    ring = (th >= relief_deg[0]) & (th <= relief_deg[1])
    vi[ring] *= (r_socket + relief) / r_socket
    outer = trimesh.creation.icosphere(subdivisions=2, radius=3 * r_ball)
    v = np.vstack([vi, outer.vertices])
    f = np.vstack([np.asarray(inner.faces)[:, ::-1], np.asarray(outer.faces) + len(vi)])
    n = len(vi)
    return v, f, np.r_[ring, np.zeros(len(outer.vertices), bool)], np.r_[th, np.full(len(outer.vertices), np.nan)], n


def test_socket_vertices_on_sphere_excludes_relief_ring():
    v, f, ring, th, n = relief_socket()
    nrm = MO.vertex_normals(v, f)
    window = MO.socket_vertices(v, nrm, np.zeros(3), 10.0)
    assert window[ring].all()  # the ring lies inside the candidate window
    on = MO.socket_vertices(v, nrm, np.zeros(3), 10.0, r_socket=10.2)
    assert not on[ring].any()
    assert on[:n][~ring[:n]].all() and not on[n:].any()
    assert MO.socket_window(10.0) == pytest.approx((8.5, 11.0))


def test_reprofile_moves_only_the_socket_sphere():
    import fit_apply as FAp

    r_ball, r_socket, k = 10.0, 10.2, 0.5  # mesh units are original mm; final = mesh * k
    v, f, ring, th, n = relief_socket(r_ball, r_socket)
    rim, band, blend = 40.0, 10.0, 5.0
    r_int_final = r_ball * k + 0.11
    zone = {"kind": "reprofile", "center": np.zeros(3), "radius": r_ball, "axis": np.array([0, 0, 1.0]),
            "down_dir": np.array([0, 0, -1.0]),
            "params": {"tol_final": 0.3, "falloff_final": 1.0, "theta_rim_deg": rim, "band_deg": band,
                       "blend_deg": blend, "r_interior_final": r_int_final, "overhang_extra_final": 0.0,
                       "overhang_deg": 45.0, "r_band_final": None, "socket_r_interior_orig": r_socket,
                       "r_window_orig": [0.85 * r_ball, 1.10 * r_ball]}}
    out, st = FAp.apply_part(v, f, 0.0, k, {"thin_guard": 0.22, "thin_ramp": 0.05}, [zone])
    # the ring would be pulled (10.95 - 10.22) * 0.5 = 0.365 final, beyond the 0.35 limit
    assert np.array_equal(out[ring], v[ring])
    interior = np.zeros(len(v), bool)
    interior[:n] = (th[:n] >= rim + band + blend) & ~ring[:n]
    assert np.allclose(np.linalg.norm(out[interior], axis=1), r_int_final / k, atol=1e-9)
    beyond_band = np.zeros(len(v), bool)  # blend and interior move; the mouth band keeps its radius
    beyond_band[:n] = (th[:n] > rim + band) & ~ring[:n]
    assert st["socket_vertices_moved"] == int(beyond_band.sum())
    assert st["limit_ok"] and st["flipped"] == 0
    assert st["max_disp_reprofile"] == pytest.approx((r_int_final / k - r_socket) * k, abs=1e-5)


def test_plan_apply_verify_share_one_socket_selection(monkeypatch):
    import verify_fit as V

    calls = []
    real = MO.socket_vertices

    def spy(*a, **kw):
        calls.append(kw.get("r_socket"))
        return real(*a, **kw)

    monkeypatch.setattr(MO, "socket_vertices", spy)
    s = trimesh.creation.icosphere(subdivisions=4, radius=10.2)
    m = trimesh.Trimesh(s.vertices, np.asarray(s.faces)[:, ::-1], process=False)
    for call in (lambda: FP.mouth_opening(m.vertices, m.vertex_normals, np.zeros(3), [0, 0, 1.0], 10.0),
                 lambda: FP.socket_profile(m, np.zeros(3), 10.0),
                 lambda: V.socket_stats(m, np.zeros(3), 10.0, rng=np.random.default_rng(0), spacing=0.2)):
        calls.clear()
        call()
        assert calls  # every measurement of a socket goes through meshops.socket_vertices


# ------------------------------------------------------------------ snap-ball bias: socket enlargement


def revolve(profile, n_phi=96):
    """Closed solid of revolution about z from a (rho, z) profile that starts and ends on the axis
    (rho = 0); outward faces. Returns (vertices, faces, ring index of each vertex)."""
    verts, rings, ring_of = [], [], []
    for i, (rho, z) in enumerate(profile):
        if rho == 0:
            rings.append([len(verts)])
            verts.append((0.0, 0.0, z))
            ring_of.append(i)
        else:
            phi = np.arange(n_phi) * 2 * np.pi / n_phi
            rings.append(list(range(len(verts), len(verts) + n_phi)))
            verts += [(rho * np.cos(p), rho * np.sin(p), z) for p in phi]
            ring_of += [i] * n_phi
    faces = []
    for r0, r1 in zip(rings[:-1], rings[1:]):
        for k in range(n_phi):
            k1 = (k + 1) % n_phi
            if len(r0) == 1:
                faces.append((r0[0], r1[k], r1[k1]))
            elif len(r1) == 1:
                faces.append((r0[k], r1[0], r0[k1]))
            else:
                faces += [(r0[k], r1[k], r1[k1]), (r0[k], r1[k1], r0[k1])]
    v, f = np.array(verts, float), np.array(faces)
    vol = np.einsum("ij,ij->i", v[f[:, 0]], np.cross(v[f[:, 1]], v[f[:, 2]])).sum()
    return v, (f if vol > 0 else f[:, ::-1]), np.array(ring_of)


def snap_socket(R=10.0, rho_m=8.5, bore_to=-7.5, chamfer=1.0, n_chamfer=10, n_sphere=40):
    """Socket part of a snap joint, mouth towards -z, socket centre at the origin: a spherical cavity
    of radius R, entered through a cylindrical bore of radius rho_m (narrower than R: the undercut),
    whose two vertex rings are at the sphere junction and at z = bore_to (outside the socket
    window, like the bow of Present #1), then a 45 deg entry chamfer (n_chamfer rings), a flat
    bottom face, an outer wall and a top. Returns (vertices, faces, ring, named ring indices)."""
    zj = -np.sqrt(R**2 - rho_m**2)
    bot = bore_to - chamfer
    prof = [(0.0, 13.0), (14.0, 13.0), (14.0, bot)]
    i_bottom_face = 2
    prof += [(rho_m + chamfer * (1 - t), bot + chamfer * t) for t in np.linspace(0, 1, n_chamfer + 1)]
    i_chamfer_out, i_bore_low = i_bottom_face + 1, len(prof) - 1
    th_j = np.arccos(zj / R)  # polar angle from +z of the junction
    prof += [(R * np.sin(t), R * np.cos(t)) for t in np.linspace(th_j, 0, n_sphere + 1)]
    i_junction = i_bore_low + 1
    prof[-1] = (0.0, R)
    v, f, ring = revolve(prof)
    return v, f, ring, {"bottom_face": i_bottom_face, "chamfer_out": i_chamfer_out, "bore_low": i_bore_low,
                        "junction": i_junction, "sphere_end": len(prof) - 1}


def test_socket_surface_grows_from_sphere_through_the_mouth_bore():
    v, f, ring, ix = snap_socket()
    c = np.zeros(3)
    window = MO.socket_vertices(v, MO.vertex_normals(v, f), c, 10.0)
    assert not window[ring == ix["bore_low"]].any()  # the window misses the bore's lower ring
    surf, cut = MO.socket_surface(v, f, c, 10.0, r_max=15.0)
    assert cut == 0
    assert surf[(ring >= ix["junction"])].all()  # the whole sphere
    assert surf[ring == ix["bore_low"]].all()  # both bore rings: the narrowest opening moves as a whole
    assert not surf[ring <= ix["bore_low"] - 1].any()  # chamfer, bottom face, outer wall, top
    surf2, cut2 = MO.socket_surface(v, f, c, 10.0, r_max=11.0)  # bound inside the bore: reported, not hidden
    assert cut2 > 0 and not surf2[ring == ix["bore_low"]].any()


def test_socket_enlarge_target_moves_the_surface_and_blends_along_the_chamfer():
    v, f, ring, ix = snap_socket()
    c = np.zeros(3)
    r = np.linalg.norm(v, axis=1)
    e = 0.1
    tgt, info = MO.socket_enlarge_target(v, f, c, 10.0, e, r_max=15.0)
    surf, _ = MO.socket_surface(v, f, c, 10.0, r_max=15.0)
    assert np.allclose(tgt[surf], r[surf] + e, atol=1e-12)
    assert info["surface"] == int(surf.sum()) and info["cut"] == 0
    blend = np.isfinite(tgt) & ~surf
    assert info["blend"] == int(blend.sum()) > 0
    assert set(ring[blend]) <= set(range(ix["chamfer_out"], ix["bore_low"]))  # blend only on the chamfer
    assert np.all((tgt[blend] > r[blend]) & (tgt[blend] < r[blend] + e))
    # the blend decays with the edge-path distance from the surface and ends within BLEND x e
    d_ring = (ix["bore_low"] - ring[blend]) * np.sqrt(2) * 1.0 / 10
    assert d_ring.max() < MO.SOCKET_ENLARGE_BLEND * e
    order = np.argsort(d_ring)
    assert np.all(np.diff((tgt[blend] - r[blend])[order]) <= 1e-12)
    untouched = ring <= ix["chamfer_out"]
    assert np.isnan(tgt[untouched]).all()
    out = MO.reprofile_socket(v, c, lambda x: tgt)
    assert MO.flipped_faces(v, out, f).sum() == 0


def snap_zone(e_final, k, tol=0.3, fall=1.0, R=10.0):
    return {"part": "B", "kind": "reprofile", "center": np.zeros(3), "radius": R,
            "params": {"joint": "A-B", "mode": "enlarge", "bias_final": e_final, "tol_final": tol,
                       "falloff_final": fall, "surface_r_max_orig": R + (tol + fall) / k,
                       "max_disp_final": FP.REPROFILE_MAX_DISP}}


def test_apply_snap_enlarge_moves_socket_and_mouth_radially_by_the_bias():
    import fit_apply as FAp

    v, f, ring, ix = snap_socket()
    k, e = 0.5, 0.05  # final mm per mesh unit; bias 0.05 final = 0.1 mesh units
    out, st = FAp.apply_part(v, f, 0.0, k, {"thin_guard": 0.22, "thin_ramp": 0.05}, [snap_zone(e, k)])
    r0, r1 = np.linalg.norm(v, axis=1), np.linalg.norm(out, axis=1)
    surf = ring >= ix["bore_low"]
    assert np.allclose(r1[surf] - r0[surf], e / k, atol=1e-9)
    u0, u1 = v[surf] / r0[surf, None], out[surf] / r1[surf, None]
    assert np.allclose(u0, u1, atol=1e-12)  # radial about the socket centre
    assert np.array_equal(out[ring <= ix["chamfer_out"]], v[ring <= ix["chamfer_out"]])
    assert st["flipped"] == 0 and st["limit_ok"]
    assert st["max_disp_reprofile"] == pytest.approx(e, abs=1e-6)
    assert st["socket_vertices_moved"] == int(np.isfinite(
        MO.socket_enlarge_target(v, f, np.zeros(3), 10.0, e / k, r_max=10.0 + 1.3 / k)[0]).sum())
    # the mouth opening (what the undercut is measured on) widens
    n0, n1 = MO.vertex_normals(v, f), MO.vertex_normals(out, f)
    rho0, _ = FP.mouth_opening(v, n0, np.zeros(3), [0, 0, -1.0], 10.0)
    rho1, _ = FP.mouth_opening(out, n1, np.zeros(3), [0, 0, -1.0], 10.0)
    assert rho1 - rho0 == pytest.approx(e / k * 8.5 / 10.0, abs=1e-3)  # the junction ring, at sin(theta) = 0.85


def test_apply_snap_enlarge_cut_surface_fails_loudly():
    import fit_apply as FAp

    v, f, ring, ix = snap_socket()
    z = snap_zone(0.05, 0.5)
    z["params"]["surface_r_max_orig"] = 11.0  # the bore continues beyond it
    with pytest.raises(SystemExit) as ex:
        FAp.apply_part(v, f, 0.0, 0.5, {"thin_guard": 0.22, "thin_ramp": 0.05}, [z])
    assert "A-B" in str(ex.value.code)


def test_snap_bias_is_global_plus_joint_and_never_negative():
    j = {"a": "A", "b": "B", "type": "snap_ball", "status": "verified"}
    assert FP.snap_bias(j, {"bias": 0.0}) == 0.0
    assert FP.snap_bias(j, {}) == 0.0
    assert FP.snap_bias(j | {"bias": 0.02}, {"bias": 0.0}) == pytest.approx(0.02)
    assert FP.snap_bias(j | {"bias": 0.01}, {"bias": 0.01}) == pytest.approx(0.02)
    for jb, gb in ((-0.01, 0.0), (0.0, -0.01), (0.01, -0.02)):
        with pytest.raises(SystemExit) as ex:
            FP.snap_bias(j | {"bias": jb}, {"bias": gb})
        assert "A-B" in str(ex.value.code) and "negative" in str(ex.value.code)
    with pytest.raises(SystemExit) as ex:
        FP.snap_bias(j | {"bias": FP.REPROFILE_MAX_DISP + 0.01}, {"bias": 0.0})
    assert "A-B" in str(ex.value.code) and str(FP.REPROFILE_MAX_DISP) in str(ex.value.code)
    with pytest.raises(SystemExit):
        FP.snap_bias(j | {"bias": "0.02"}, {"bias": 0.0})


def snap_plan_inputs():
    v, f, ring, ix = snap_socket()
    mesh = trimesh.Trimesh(v, f, process=False)
    c, R = np.zeros(3), 10.0
    prof = FP.socket_profile(mesh, c, R)
    sock = {"center": np.zeros(3), "radius": 10.0}
    return mesh, c, R, prof, sock


def test_snap_zones_without_bias_are_the_two_protect_zones():
    mesh, c, R, prof, sock = snap_plan_inputs()
    fit = {"zone_tol": 0.3, "zone_falloff": 1.0, "bias": 0.0}
    j = {"a": "A", "b": "B", "type": "snap_ball", "status": "verified"}
    s = 0.5
    undercut = R - prof["rho_mouth_orig"]
    zones, extra = FP.snap_zones("A", "B", c, R, sock, prof, s, s, fit, j, mesh)
    expect = [{"part": part, "kind": "protect", "center": I_r3(cc), "radius": round(rad, 4),
               "params": {"joint": "A-B", "tol_final": 0.3, "falloff_final": 1.0,
                          "undercut_orig": round(undercut, 4), "undercut_target_final": round(undercut * s, 4)}}
              for part, cc, rad in (("A", c, R), ("B", sock["center"], sock["radius"]))]
    assert zones == expect and extra == {}


def I_r3(a):
    return [round(float(x), 4) for x in np.asarray(a).ravel()]


def test_snap_zones_with_bias_enlarge_the_socket_and_predict_the_undercut():
    mesh, c, R, prof, sock = snap_plan_inputs()
    fit = {"zone_tol": 0.3, "zone_falloff": 1.0, "bias": 0.0}
    j = {"a": "A", "b": "B", "type": "snap_ball", "status": "verified", "bias": 0.05}
    s = 0.5
    zones, extra = FP.snap_zones("A", "B", c, R, sock, prof, s, s, fit, j, mesh)
    assert [z["kind"] for z in zones] == ["protect", "reprofile"]
    assert zones[0]["part"] == "A"  # the ball is not changed
    p = zones[1]["params"]
    assert zones[1]["part"] == "B" and p["mode"] == "enlarge" and p["bias_final"] == 0.05
    assert p["max_disp_final"] == FP.REPROFILE_MAX_DISP
    assert p["surface_r_max_orig"] == pytest.approx(10.0 + 1.3 / s, abs=1e-4)
    scaled = round((R - prof["rho_mouth_orig"]) * s, 4)
    assert p["undercut_scaled_final"] == scaled
    # the junction ring moves out by 0.1 x sin(theta) = 0.085 mesh units: undercut -0.0425 final
    assert p["undercut_target_final"] == pytest.approx(scaled - 0.05 * 0.85, abs=5e-4)
    assert extra == {"bias_final": 0.05, "undercut_scaled_final": scaled, "undercut_predicted_final": p["undercut_target_final"]}
    assert p["n_vertices_surface"] > 0


def test_snap_zones_fail_loudly_when_the_bias_does_not_reach_the_mouth(monkeypatch):
    mesh, c, R, prof, sock = snap_plan_inputs()
    fit = {"zone_tol": 0.3, "zone_falloff": 1.0, "bias": 0.0}
    j = {"a": "A", "b": "B", "type": "snap_ball", "status": "verified", "bias": 0.05}
    real = MO.socket_surface

    def sphere_only(v, f, center, r_socket, r_max, min_inward=0.5):
        surf, cut = real(v, f, center, r_socket, r_max, min_inward)
        return surf & (v[:, 2] > -5.0), cut  # drop the bore

    monkeypatch.setattr(MO, "socket_surface", sphere_only)
    with pytest.raises(SystemExit) as ex:
        FP.snap_zones("A", "B", c, R, sock, prof, 0.5, 0.5, fit, j, mesh)
    assert "A-B" in str(ex.value.code) and "mouth" in str(ex.value.code)


# ------------------------------------------------------------------ groove re-profile

GROOVE = dict(center=[0.0, -1.1, 0.0], along=[1.0, 0, 0], outward=[0, -1.0, 0], half_extents=[3.4, 0.9, 0.8])
OUT = np.array([0, -1.0, 0])


def test_groove_profile_depth_and_thickness(strap):
    v, f = strap(tilt=0.1)
    pr = MO.groove_profile(v, f, step=0.02, **GROOVE)
    assert pr["ends_clear"] and pr["valid"].sum() > 100
    # depth is measured from the chord between the window's across edges, so the tilted front does not count
    assert np.allclose(pr["column_depth"][pr["valid"]], 1.15, atol=0.005)
    assert pr["depth_median"] == pytest.approx(1.15, abs=0.005)
    # wall thickness along the outward axis, first to second hit: the floor at z = -0.15 is the thinnest
    assert pr["thickness_min"] == pytest.approx(0.55 - 0.1 * 0.15, abs=0.005)


def test_groove_fill_sets_the_depth_and_moves_only_the_front(strap):
    v, f = strap()
    disp, info = MO.groove_fill(v, f, depth=0.5, step=0.02, **GROOVE)
    v1 = v + disp[:, None] * OUT
    assert MO.flipped_faces(v, v1, f).sum() == 0
    assert MO.new_crossings(v, v1, f) == set()
    win = MO.groove_window(v, **GROOVE)
    assert not disp[~win].any()                       # nothing outside the window moves
    assert not disp[v[:, 1] == 0].any()               # the back face stays
    lips = (np.abs(np.abs(v[:, 2]) - 0.6) < 1e-9) & (v[:, 1] < 0)
    assert np.abs(disp[lips]).max() < 1e-9            # lips stay: same position and width at the face
    assert (disp >= 0).all()                          # material is only added, along the outward axis
    pr = MO.groove_profile(v1, f, step=0.02, **GROOVE)
    assert np.allclose(pr["column_depth"][pr["valid"]], 0.5, atol=0.005)
    assert pr["thickness_min"] == pytest.approx(1.2, abs=0.005)
    assert info["fill_max"] == pytest.approx(0.65, abs=0.005)
    assert info["depth_before"]["median"] == pytest.approx(1.15, abs=0.005)
    assert info["moved"] == int((disp > 0).sum())


@pytest.mark.parametrize("change, depth, match", [
    (dict(half_extents=[2.0, 0.9, 0.8]), 0.5, "beyond"),          # the part (and its groove) continues past the window
    ({}, 1.2, "already"),                                          # nothing to fill
    (dict(center=[0.0, -1.3, 0.0], half_extents=[3.4, 0.9, 0.5]), 0.5, "inner face"),  # floor behind the fixed plane
    (dict(center=[0.0, -0.8, 0.0]), 0.5, "outer face"),            # the front sticks out of the window
    (dict(half_extents=[3.4, 2.5, 0.8]), 0.5, "no complete column"),  # the across edges are off the part
])
def test_groove_fill_fails_loudly(strap, change, depth, match):
    v, f = strap()
    with pytest.raises(ValueError, match=match):
        MO.groove_fill(v, f, depth=depth, step=0.02, **(GROOVE | change))


def groove_decl(**kw):
    d = {"part": "B", "center_orig": [0.0, -1.1, 0.0], "along": [1.0, 0, 0], "outward": [0, -1.0, 0],
         "half_extents_orig": [3.4, 0.9, 0.8], "depth": 0.9}
    d.update(kw)
    return d


def test_groove_zone_from_declaration(strap):
    v, f = strap()
    asm = {"B": trimesh.Trimesh(v, f, process=False)}
    (z,) = FP.groove_zones([groove_decl()], asm, 1.0, {"B": 1.0}, {"B": 0.0})
    assert z["part"] == "B" and z["kind"] == "reprofile" and "radius" not in z
    assert z["center"] == [0.0, -1.1, 0.0]
    p = z["params"]
    assert p["mode"] == "groove" and p["joint"] == "B groove"
    assert p["along"] == [1.0, 0.0, 0.0] and p["outward"] == [0.0, -1.0, 0.0]
    assert p["half_extents_orig"] == [3.4, 0.9, 0.8] and p["depth_target_final"] == 0.9
    # the groove's own bound (owner decision 2026-12-13): the floor moves out by at most its deepest column's
    # depth minus the target; the window's displacement bound adds the part's retraction limit max(2 delta, 0.01)
    assert p["fill_bound_final"] == pytest.approx(1.15 - 0.9, abs=0.005)
    assert p["max_disp_final"] == pytest.approx(p["fill_bound_final"] + 0.01, abs=1e-9)
    assert p["depth_scaled_final"]["median"] == pytest.approx(1.15, abs=0.005)
    assert p["thickness_min_scaled_final"] == pytest.approx(0.55, abs=0.005)
    assert p["fill_max_final"] == pytest.approx(0.25, abs=0.005)
    # lengths of the declaration are original mm; depth and fill are final mm
    p2 = FP.groove_zones([groove_decl(depth=0.4)], asm, 0.5, {"B": 1.0}, {"B": 0.02})[0]["params"]
    assert p2["depth_scaled_final"]["median"] == pytest.approx(0.575, abs=0.003)
    assert p2["fill_max_final"] == pytest.approx(0.175, abs=0.003)
    assert p2["fill_bound_final"] == pytest.approx(0.175, abs=0.003)
    assert p2["max_disp_final"] == pytest.approx(p2["fill_bound_final"] + 0.04, abs=1e-9)


def test_groove_zone_is_not_held_to_the_socket_limit(strap):
    # a fill of 1.15 - 0.5 = 0.65 exceeds the 0.35 re-profile limit of eye and snap sockets; a groove zone is
    # bounded by its own depth minus the target instead
    v, f = strap()
    asm = {"B": trimesh.Trimesh(v, f, process=False)}
    (z,) = FP.groove_zones([groove_decl(depth=0.5)], asm, 1.0, {"B": 1.0}, {"B": 0.0})
    p = z["params"]
    assert p["fill_max_final"] == pytest.approx(0.65, abs=0.005) and p["fill_max_final"] > FP.REPROFILE_MAX_DISP
    assert p["fill_max_final"] <= p["fill_bound_final"] + 1e-9
    assert p["fill_bound_final"] == pytest.approx(0.65, abs=0.005)


@pytest.mark.parametrize("decl, match", [
    (groove_decl(radius=1.0), "unknown key"),
    ({k: v for k, v in groove_decl().items() if k != "depth"}, "missing"),
    (groove_decl(part="C"), "no assembled pose"),
    (groove_decl(along=[0, 1.0, 0]), "parallel"),
    (groove_decl(half_extents_orig=[3.4, 0.0, 0.8]), "half_extents_orig"),
    (groove_decl(depth="0.5"), "depth"),
    (groove_decl(center_orig=[0.0, 1.0]), "center_orig"),
    (groove_decl(half_extents_orig=[2.0, 0.9, 0.8]), "beyond"),
    (groove_decl(depth=-0.1), "depth must be a positive"),  # past flush: the fill would stand out of the face
    (groove_decl(depth=0.0), "depth must be a positive"),   # flush: no groove left
    (groove_decl(depth=1.2), "already at most 1.2 deep"),   # deeper than the groove: nothing to fill
    (groove_decl(depth=1.15 + 1e-6), "already"),             # as deep as its deepest column
])
def test_groove_zone_rejects(strap, decl, match):
    v, f = strap()
    asm = {"B": trimesh.Trimesh(v, f, process=False)}
    with pytest.raises(SystemExit) as ex:
        FP.groove_zones([decl], asm, 1.0, {"B": 1.0}, {"B": 0.0})
    msg = str(ex.value.code)
    assert msg.startswith("fit_plan: ") and "\n" not in msg
    assert __import__("re").search(match, msg), msg


def test_apply_part_groove_adds_to_the_retraction_and_nothing_else(strap):
    import fit_apply as FAp

    v, f = strap()
    rot = trimesh.transformations.rotation_matrix(0.7, [0.3, 0.2, 1.0])
    rot[:3, 3] = [5.0, -2.0, 1.0]
    asm_v = trimesh.transform_points(v, rot)          # the declaration and the plan's zone are in the assembled pose
    decl = groove_decl(center_orig=trimesh.transform_points([GROOVE["center"]], rot)[0].tolist(),
                       along=(rot[:3, :3] @ GROOVE["along"]).tolist(), outward=(rot[:3, :3] @ OUT).tolist())
    (z,) = FP.groove_zones([decl], {"B": trimesh.Trimesh(asm_v, f, process=False)}, 1.0, {"B": 1.0}, {"B": 0.01})
    zr = FAp.zones_raw([z], rot)
    assert np.allclose(zr[0]["center"], [0.0, -1.1, 0.0]) and np.allclose(zr[0]["outward"], OUT)
    fit = {"thin_guard": 0.22, "thin_ramp": 0.05}
    ref, _ = FAp.apply_part(v, f, 0.01, 1.0, fit, [])
    out, st = FAp.apply_part(v, f, 0.01, 1.0, fit, zr)
    win = MO.groove_window(v, **GROOVE)
    assert np.array_equal(out[~win], ref[~win])        # outside the window: the retraction alone
    pr = MO.groove_profile(out, f, step=0.02, **GROOVE)
    assert pr["depth_median"] == pytest.approx(0.9, abs=0.005)
    assert st["flipped"] == 0 and st["limit_ok"]
    assert 0.24 - 0.002 <= st["max_disp_reprofile"] <= 0.25  # fill 0.25 out, the floor's retraction 0.01 in
    assert st["max_disp_outside_reprofile"] <= 0.02 + 1e-9
    g = st["groove"]["B groove"]
    assert g["moved"] > 0 and g["new_crossings"] == 0
    assert g["fill_max"] == pytest.approx(0.25, abs=0.005)


def test_apply_part_groove_fill_above_the_socket_limit_within_its_own_bound(strap):
    import fit_apply as FAp

    v, f = strap()
    (z,) = FP.groove_zones([groove_decl(depth=0.5)], {"B": trimesh.Trimesh(v, f, process=False)}, 1.0, {"B": 1.0},
                           {"B": 0.01})
    fit = {"thin_guard": 0.22, "thin_ramp": 0.05}
    out, st = FAp.apply_part(v, f, 0.01, 1.0, fit, FAp.zones_raw([z], np.eye(4)))
    assert st["flipped"] == 0 and st["groove"]["B groove"]["new_crossings"] == 0
    assert st["max_disp_reprofile"] > FP.REPROFILE_MAX_DISP and st["limit_ok"]
    assert st["limit_reprofile"] == z["params"]["max_disp_final"]
    pr = MO.groove_profile(out, f, step=0.02, **GROOVE)
    assert pr["depth_median"] == pytest.approx(0.5, abs=0.005)


def test_apply_part_holds_each_zone_to_its_own_bound(strap):
    import fit_apply as FAp

    v, f = strap()
    (z,) = FP.groove_zones([groove_decl(depth=0.5)], {"B": trimesh.Trimesh(v, f, process=False)}, 1.0, {"B": 1.0},
                           {"B": 0.01})
    z["params"]["max_disp_final"] = 0.6         # below the fill of 0.65
    fit = {"thin_guard": 0.22, "thin_ramp": 0.05}
    _, st = FAp.apply_part(v, f, 0.01, 1.0, fit, FAp.zones_raw([z], np.eye(4)))
    assert not st["limit_ok"] and st["limit_reprofile"] == 0.6


def test_apply_part_reprofile_limit_without_zones_is_the_socket_limit(strap):
    import fit_apply as FAp

    v, f = strap()
    _, st = FAp.apply_part(v, f, 0.01, 1.0, {"thin_guard": 0.22, "thin_ramp": 0.05}, [])
    assert st["limit_reprofile"] == FP.REPROFILE_MAX_DISP


# ------------------------------------------------------------------ local outward thickening

# A slab 6 x 1.7 x 4 (x along, y outward through the front at y = -1.7, z across), back face y = 0, side walls
# subdivided so that they carry vertices between the back and the front. The window covers x -1.0 .. 3.4 (past
# the slab's end at x = 3, which the full amount reaches), z -2.3 .. 2.3 (the whole width) and y -2.2 .. -0.3
# (inner face 0.3 in front of the back face); the ramp runs from x = -1.0 (0) to x = 0.5 (full).
THICK = dict(center=[1.2, -1.25, 0.0], along=[1.0, 0, 0], outward=[0, -1.0, 0], half_extents=[2.2, 2.3, 0.95])


def slab(subdiv=3):
    v, f = box((6.0, 1.7, 4.0), subdiv=subdiv)
    v[:, 1] -= 0.85
    return v, f


def ramp(x, amount=0.5, blend=1.5):
    return amount * MO.smoothstep((x - 1.2 + 2.2) / blend)


def test_thicken_fill_moves_the_front_by_the_amount_and_stretches_the_walls():
    v, f = slab()
    disp, info = MO.thicken_fill(v, f, amount=0.5, blend=1.5, step=0.02, **THICK)
    win = MO.groove_window(v, **THICK)
    assert not disp[~win].any()                                  # nothing outside the window moves
    assert not disp[v[:, 1] > -0.3].any()                        # nothing behind the inner face (the back face)
    assert (disp >= 0).all()
    front = v[:, 1] == -1.7
    assert np.allclose(disp[front & win], ramp(v[front & win, 0]), atol=1e-12)   # the front: the ramp along x
    assert np.allclose(disp[front & (v[:, 0] >= 0.5)], 0.5)                      # full amount past the blend
    # side-wall vertices between the inner face (u = -0.95) and the front (u = 0.45) stretch linearly
    wall = win & ~front & (v[:, 1] < -0.3)
    assert wall.any()
    u = -(v[wall, 1] + 1.25)
    assert np.allclose(disp[wall], ramp(v[wall, 0]) * (u + 0.95) / (0.45 + 0.95), atol=1e-12)
    v1 = v + disp[:, None] * OUT
    assert MO.flipped_faces(v, v1, f).sum() == 0 and MO.new_crossings(v, v1, f) == set()
    assert info["fill_max"] == pytest.approx(0.5) and info["moved"] == int((disp > 0).sum())
    assert info["stretch_from"] == pytest.approx(0.45, abs=1e-6)       # u of the deepest front-facing point
    assert info["full_from"] == pytest.approx(-2.2 + 1.5)               # a from which the full amount applies


def test_thicken_fill_keeps_a_rounded_front_by_translating_it():
    # a tilted front (u 0.25 .. 0.65 across the width): every front vertex moves by the full amount, so the
    # section keeps its shape; only the walls behind the deepest front point stretch
    v, f = slab()
    front = v[:, 1] == -1.7
    v[front, 1] -= 0.1 * v[front, 2]                              # front y = -1.7 - 0.1 z
    disp, info = MO.thicken_fill(v, f, amount=0.5, blend=1.5, step=0.02, **THICK)
    win = MO.groove_window(v, **THICK)
    inner = front & win & (np.abs(v[:, 2]) < 1.9)
    assert np.allclose(disp[inner], ramp(v[inner, 0]), atol=1e-12)
    # the edge of the front lies just behind the deepest front ray (rays reach 0.02 from the edge): within 1 %
    assert np.allclose(disp[front & win], ramp(v[front & win, 0]), rtol=0.01)
    assert info["stretch_from"] == pytest.approx(0.45 - 0.2, abs=0.005)


def test_thicken_fill_ignores_the_part_behind_the_inner_face():
    # a plate behind the slab, wider than the window and longer than it: the window's sides and far end are only
    # checked in front of its inner face, and the plate does not move
    v, f = slab()
    pv, pf = box((9.0, 1.0, 7.0))
    pv = pv + [0.0, 1.0, 0.0]                                       # y 0.5 .. 1.5, behind the back face
    vv, ff = np.vstack([v, pv]), np.vstack([f, pf + len(v)])
    disp, info = MO.thicken_fill(vv, ff, amount=0.5, blend=1.5, step=0.02, **THICK)
    ref, _ = MO.thicken_fill(v, f, amount=0.5, blend=1.5, step=0.02, **THICK)
    assert np.array_equal(disp[:len(v)], ref) and not disp[len(v):].any()
    assert info["stretch_from"] == pytest.approx(0.45, abs=1e-6)


@pytest.mark.parametrize("change, kw, match", [
    (dict(center=[1.2, -0.6, 0.0]), {}, "outer face"),                           # the front sticks out of the window
    (dict(center=[0.0, -1.25, 0.0]), {}, "far end"),                             # the part continues past a = +L
    (dict(half_extents=[2.2, 1.5, 0.95]), {}, "sides"),                          # the window does not span the width
    (dict(center=[1.2, -1.0, 0.0], half_extents=[2.2, 2.3, 1.2]), {}, "back face"),  # inner face behind the back
    ({}, dict(blend=0.0), "blend"),
    ({}, dict(blend=4.5), "blend"),                                              # longer than the window
    ({}, dict(amount=0.0), "amount"),
])
def test_thicken_fill_fails_loudly(change, kw, match):
    v, f = slab()
    args = dict(amount=0.5, blend=1.5, step=0.02) | kw
    with pytest.raises(ValueError, match=match):
        MO.thicken_fill(v, f, **args, **(THICK | change))


def test_window_clearance_signed_minimum_to_each_neighbour():
    v, f = slab()
    nb_v, nb_f = box((1.0, 1.0, 1.0))
    nb_v = nb_v + [1.5, -1.7 - 0.9 - 0.5, 0.0]                    # a cube 0.9 in front of the slab's face
    inside_v = nb_v + [0.0, 0.0, 0.0]
    inside_v[:, 1] += 0.9 + 0.3                                    # the same cube sunk 0.3 into the slab
    far_v = nb_v + [20.0, 0, 0]
    got = MO.window_clearance(v, f, others={"near": (nb_v, nb_f), "in": (inside_v, nb_f), "far": (far_v, nb_f)},
                              spacing=0.02, **THICK)
    assert got["near"] == pytest.approx(0.9, abs=1e-6)
    assert got["in"] < 0                                           # the surfaces cross: negative
    assert got["far"] > 15.0


def test_window_clearance_is_exact_whatever_the_sampling():
    # a cube turned 45 deg about z whose vertical edge stands 0.3 in front of the slab's face, off every vertex
    # and centroid of the face's triangles: the clearance is the exact 0.3 even with a coarse spacing
    v, f = slab()
    nb_v, nb_f = box((1.0, 1.0, 1.0))
    rot = trimesh.transformations.rotation_matrix(np.pi / 4, [0, 0, 1.0])[:3, :3]
    nb_v = nb_v @ rot.T
    nb_v = nb_v + [1.33, -1.7 - 0.3 - np.sqrt(0.5), 0.27]
    for spacing in (0.02, 0.5, 2.0):
        got = MO.window_clearance(v, f, others={"edge": (nb_v, nb_f)}, spacing=spacing, **THICK)
        assert got["edge"] == pytest.approx(0.3, abs=1e-9)


def test_segment_distances_and_triangle_pairs():
    p0, p1 = np.array([[0.0, 0, 0], [0, 0, 0]]), np.array([[1.0, 0, 0], [1.0, 0, 0]])
    q0, q1 = np.array([[0.5, 1.0, -1.0], [2.0, 1.0, 0]]), np.array([[0.5, 1.0, 1.0], [3.0, 1.0, 0]])
    assert np.allclose(MO.segment_distances(p0, p1, q0, q1), [1.0, np.sqrt(2.0)])
    a = np.array([[[0.0, 0, 0], [1.0, 0, 0], [0, 1.0, 0]]])
    b = np.array([[[0.2, 0.2, 0.5], [0.3, 0.2, 2.0], [0.2, 0.3, 2.0]]])   # a vertex 0.5 above the inside
    assert MO.triangle_distances(a, b)[0] == pytest.approx(0.5)
    c = np.array([[[2.0, -1.0, 0.4], [2.0, 2.0, 0.4], [3.0, 0.5, 0.4]]])  # edge-to-edge, parallel planes apart
    assert MO.triangle_distances(a, c)[0] == pytest.approx(float(np.hypot(1.0, 0.4)))  # a's vertex to c's edge


def test_overhang_steps_of_a_thickened_front_in_print_pose():
    # print pose = this frame, up = +z: layers 0.06 apart across the slab; with the ramp along x there is no
    # outward step from layer to layer, with the ramp along z (up) the step is the ramp's slope times the layer
    v, f = slab(subdiv=4)
    heights = np.arange(-1.97, 1.98, 0.06)
    flat = MO.overhang_steps(v, f, heights=heights, step=0.02, **THICK)
    assert flat["step_max"] == pytest.approx(0.0, abs=1e-9) and flat["pairs"] > 100
    up = dict(center=[0.0, -1.25, -0.25], along=[0, 0, 1.0], outward=[0, -1.0, 0], half_extents=[2.3, 3.4, 0.95])
    disp, _ = MO.thicken_fill(v, f, amount=0.5, blend=2.0, step=0.02, **up)
    out = v + disp[:, None] * OUT
    st = MO.overhang_steps(out, f, heights=heights, step=0.02, **up)
    slope = 0.5 * 1.5 / 2.0                                        # smoothstep slope at its middle
    assert slope * 0.06 * 0.9 <= st["step_max"] <= slope * 0.06 * 1.6
    down = dict(up, along=[0, 0, -1.0], center=[0.0, -1.25, 0.25])  # ramp growing downwards: steps go inward
    disp, _ = MO.thicken_fill(v, f, amount=0.5, blend=2.0, step=0.02, **down)
    st = MO.overhang_steps(v + disp[:, None] * OUT, f, heights=heights, step=0.02, **down)
    assert st["step_max"] <= 1e-9


def rounded_strap(widen=0.3, r=0.5, n_z=81):
    """Strap standing on z (print pose), back face y = 0, flat front y = -1.7 with front corners rounded by ``r``,
    half-width 2 at z = -2 growing by ``widen`` x 2 to z = 2 (the side edges lean out going up)."""
    th = np.linspace(0, np.pi / 2, 9)
    zs = np.linspace(-2.0, 2.0, n_z)
    loops = []
    for z in zs:
        w = 2.0 * (1 + widen * (z + 2) / 4)
        pts = [(-w, 0.0), (w, 0.0)]
        pts += [(w - r + r * np.cos(a), -1.7 + r - r * np.sin(a)) for a in th]
        pts += [(-w + r - r * np.sin(a), -1.7 + r - r * np.cos(a)) for a in th]
        loops.append([(x, y, z) for x, y in pts])
    L = np.array(loops)
    n = L.shape[1]
    v = L.reshape(-1, 3)
    f = []
    for i in range(n_z - 1):
        for j in range(n):
            a, b = i * n + j, i * n + (j + 1) % n
            f += [[a, b, b + n], [a, b + n, a + n]]
    for i, sgn in ((0, -1), (n_z - 1, 1)):
        c = len(v)
        v = np.vstack([v, L[i].mean(0)])
        for j in range(n):
            f.append([c, i * n + j, i * n + (j + 1) % n])
    return v, np.array(f)


def test_overhang_steps_measure_the_distance_to_the_layer_below():
    # a strap that widens upwards with rounded front corners and a flat vertical front: the outward overhang of a
    # layer is its sideways growth near the corners (0.3 x 2 / 4 x 0.06 = 0.009 per layer), not the depth of the
    # rounded corner seen at the same position across
    v, f = rounded_strap()
    win = dict(center=[0.0, -1.25, 0.0], along=[0, 0, 1.0], outward=[0, -1.0, 0], half_extents=[2.5, 3.5, 0.95])
    st = MO.overhang_steps(v, f, heights=np.arange(-1.97, 1.98, 0.06), step=0.005, **win)
    assert st["step_max"] <= 0.012 and st["pairs"] > 100
    narrow = MO.overhang_steps(*rounded_strap(widen=0.0), heights=np.arange(-1.97, 1.98, 0.06), step=0.005, **win)
    assert narrow["step_max"] == pytest.approx(0.0, abs=1e-9)


def thicken_decl(**kw):
    d = {"part": "B", "center_orig": [1.2, -1.25, 0.0], "along": [1.0, 0, 0], "outward": [0, -1.0, 0],
         "half_extents_orig": [2.2, 2.3, 0.95], "amount": 0.5, "blend": 1.5, "min_clearance": {"N": 0.3},
         "max_overhang_step": 0.11}
    d.update(kw)
    return d


def thicken_asm():
    v, f = slab()
    nb_v, nb_f = box((1.0, 1.0, 1.0))
    return {"B": trimesh.Trimesh(v, f, process=False),
            "N": trimesh.Trimesh(nb_v + [1.5, -1.7 - 0.9 - 0.5, 0.0], nb_f, process=False)}


def test_thicken_zone_from_declaration():
    (z,) = FP.thicken_zones([thicken_decl()], thicken_asm(), 1.0, {"B": 1.0, "N": 1.0}, {"B": 0.01, "N": 0.0})
    assert z["part"] == "B" and z["kind"] == "reprofile" and "radius" not in z
    p = z["params"]
    assert p["mode"] == "thicken" and p["joint"] == "B thicken"
    assert p["along"] == [1.0, 0.0, 0.0] and p["outward"] == [0.0, -1.0, 0.0]
    assert p["amount_final"] == 0.5 and p["blend_final"] == 1.5 and p["max_overhang_step"] == 0.11
    assert p["min_clearance"] == {"N": 0.3}
    # the zone's bound: the amount itself; the window's displacement bound adds the retraction limit
    assert p["fill_bound_final"] == 0.5 and p["max_disp_final"] == pytest.approx(0.52)
    assert p["fill_max_final"] == pytest.approx(0.5)
    assert p["clearance_before_final"]["N"] == pytest.approx(0.9, abs=1e-4)
    assert p["clearance_predicted_final"]["N"] == pytest.approx(0.4, abs=1e-4)
    # lengths of the window are original mm; amount, blend and clearances are final mm
    p2 = FP.thicken_zones([thicken_decl(amount=0.25, blend=0.75, min_clearance={"N": 0.1})], thicken_asm(), 0.5,
                          {"B": 1.0, "N": 1.0},
                          {"B": 0.0, "N": 0.0})[0]["params"]
    assert p2["clearance_before_final"]["N"] == pytest.approx(0.45, abs=1e-4)
    assert p2["clearance_predicted_final"]["N"] == pytest.approx(0.2, abs=1e-4)
    assert p2["fill_max_final"] == pytest.approx(0.25)


@pytest.mark.parametrize("decl, match", [
    (thicken_decl(depth=1.0), "unknown key"),
    ({k: v for k, v in thicken_decl().items() if k != "blend"}, "missing"),
    (thicken_decl(part="C"), "no assembled pose"),
    (thicken_decl(along=[0, 1.0, 0]), "parallel"),
    (thicken_decl(amount=0.0), "amount must be a positive"),
    (thicken_decl(amount="0.5"), "amount must be a positive"),
    (thicken_decl(blend=-1.0), "blend must be a positive"),
    (thicken_decl(max_overhang_step=0), "max_overhang_step must be a positive"),
    (thicken_decl(min_clearance={"X": 0.1}), "no assembled pose"),
    (thicken_decl(min_clearance={"B": 0.1}), "itself"),
    (thicken_decl(min_clearance={"N": -0.1}), "min_clearance"),
    (thicken_decl(min_clearance=[0.1]), "min_clearance"),
    (thicken_decl(half_extents_orig=[2.2, 1.5, 0.95]), "sides"),
    (thicken_decl(amount=1.0), "intersects N"),                   # the front would pass through the cube
])
def test_thicken_zone_rejects(decl, match):
    with pytest.raises(SystemExit) as ex:
        FP.thicken_zones([decl], thicken_asm(), 1.0, {"B": 1.0, "N": 1.0}, {"B": 0.0, "N": 0.0})
    msg = str(ex.value.code)
    assert msg.startswith("fit_plan: ") and "\n" not in msg
    assert __import__("re").search(match, msg), msg


def test_thicken_zone_leaves_the_minimum_clearance_to_the_final_check():
    # the scaled source comes before the retraction, so its clearances are not the final ones: the plan predicts
    # (0.9 -> 0.4 here, below the declared 0.45) and refuses only an intersection; fit_apply.thicken_clearance
    # decides the minimum on the final geometry
    (z,) = FP.thicken_zones([thicken_decl(min_clearance={"N": 0.45})], thicken_asm(), 1.0, {"B": 1.0, "N": 1.0},
                            {"B": 0.0, "N": 0.0})
    p = z["params"]
    assert p["clearance_before_final"]["N"] == pytest.approx(0.9, abs=1e-4)
    assert p["clearance_predicted_final"]["N"] == pytest.approx(0.4, abs=1e-4)


def test_final_thicken_clearance_measures_and_refuses():
    import fit_apply as FAp

    asm = thicken_asm()
    (z,) = FP.thicken_zones([thicken_decl()], asm, 1.0, {"B": 1.0, "N": 1.0}, {"B": 0.0, "N": 0.0})
    v, f = asm["B"].vertices, asm["B"].faces
    zr = FAp.zones_raw([z], np.eye(4))
    out, _ = FAp.apply_part(v, f, 0.0, 1.0, {"thin_guard": 0.22, "thin_ramp": 0.05}, zr)
    nb = {"N": (asm["N"].vertices, asm["N"].faces)}
    got = FAp.thicken_clearance(z, 1.0, out, f, nb)
    assert got["N"] == pytest.approx(0.4, abs=1e-4)
    # the neighbour moved 0.15 towards the part: 0.25 left, below the declared 0.3
    near = {"N": (asm["N"].vertices + [0.0, 0.15, 0.0], asm["N"].faces)}
    with pytest.raises(SystemExit, match=r"N.*0\.25.*below its declared minimum clearance 0\.3"):
        FAp.thicken_clearance(z, 1.0, out, f, near)
    into = {"N": (asm["N"].vertices + [0.0, 0.6, 0.0], asm["N"].faces)}
    with pytest.raises(SystemExit, match="intersects N"):
        FAp.thicken_clearance(z, 1.0, out, f, into)


def test_apply_part_thicken_adds_to_the_retraction_and_nothing_else():
    import fit_apply as FAp

    v, f = slab()
    rot = trimesh.transformations.rotation_matrix(0.7, [0.3, 0.2, 1.0])
    rot[:3, 3] = [5.0, -2.0, 1.0]
    asm = {"B": trimesh.Trimesh(trimesh.transform_points(v, rot), f, process=False),
           "N": trimesh.Trimesh(trimesh.transform_points(thicken_asm()["N"].vertices, rot), thicken_asm()["N"].faces,
                                process=False)}
    decl = thicken_decl(center_orig=trimesh.transform_points([THICK["center"]], rot)[0].tolist(),
                        along=(rot[:3, :3] @ THICK["along"]).tolist(), outward=(rot[:3, :3] @ OUT).tolist())
    (z,) = FP.thicken_zones([decl], asm, 1.0, {"B": 1.0, "N": 1.0}, {"B": 0.01, "N": 0.0})
    zr = FAp.zones_raw([z], rot)
    fit = {"thin_guard": 0.22, "thin_ramp": 0.05}
    ref, _ = FAp.apply_part(v, f, 0.01, 1.0, fit, [])
    out, st = FAp.apply_part(v, f, 0.01, 1.0, fit, zr)
    win = MO.groove_window(v, **THICK)
    assert np.array_equal(out[~win], ref[~win])                   # outside the window: the retraction alone
    front = (v[:, 1] == -1.7) & (v[:, 0] >= 0.5)
    assert np.allclose((out - ref)[front] @ OUT, 0.5, atol=1e-9)  # the front of the full region: the amount
    assert st["flipped"] == 0 and st["limit_ok"]
    assert st["limit_reprofile"] == z["params"]["max_disp_final"]
    t = st["thicken"]["B thicken"]
    assert t["moved"] > 0 and t["new_crossings"] == 0 and t["fill_max"] == pytest.approx(0.5)
    assert "groove" not in st


def test_apply_part_groove_and_thicken_on_one_part(strap):
    import fit_apply as FAp

    v, f = strap()
    asm = {"B": trimesh.Trimesh(v, f, process=False)}
    (g,) = FP.groove_zones([groove_decl(depth=0.5)], asm, 1.0, {"B": 1.0}, {"B": 0.01})
    # the strap: x -3..3, front y -1.7, groove across z -0.6..0.6; thicken z 0.9..2.0 (+ margin), along +z
    t_decl = {"part": "B", "center_orig": [0.0, -1.25, 1.75], "along": [0, 0, 1.0], "outward": [0, -1.0, 0],
              "half_extents_orig": [0.85, 3.4, 0.95], "amount": 0.3, "blend": 0.6, "min_clearance": {},
              "max_overhang_step": 0.11}
    (t,) = FP.thicken_zones([t_decl], asm, 1.0, {"B": 1.0}, {"B": 0.01})
    fit = {"thin_guard": 0.22, "thin_ramp": 0.05}
    out, st = FAp.apply_part(v, f, 0.01, 1.0, fit, FAp.zones_raw([g, t], np.eye(4)))
    only_g, _ = FAp.apply_part(v, f, 0.01, 1.0, fit, FAp.zones_raw([g], np.eye(4)))
    tw = MO.groove_window(v, t["center"], [0, 0, 1.0], [0, -1.0, 0], t["params"]["half_extents_orig"])
    assert np.array_equal(out[~tw], only_g[~tw])                  # outside the thickened window: as the groove alone
    assert st["flipped"] == 0 and st["limit_ok"]
    assert st["groove"]["B groove"]["depth_after"] == pytest.approx(0.5, abs=0.005)
    assert st["thicken"]["B thicken"]["fill_max"] == pytest.approx(0.3)


# ---- [[fit.gap]]: a part's wall kept a target distance from a neighbour's surface


def square_tube(inner=1.0, outer=2.0, z0=0.0, z1=0.6, n=6, taper=0.0):
    """A plate (z0..z1) with a square hole of half-size ``inner`` (half-size + taper x (z - z0) at height z),
    outer half-size ``outer``; quads split in triangles, ``n`` divisions per side, 3 rows in z."""
    zs = np.linspace(z0, z1, 4)
    def ring(h, z):
        t = np.linspace(-h, h, n + 1)[:-1]
        return np.vstack([np.c_[t, np.full(n, -h)], np.c_[np.full(n, h), t], np.c_[-t, np.full(n, h)],
                          np.c_[np.full(n, -h), -t]]), z
    loops_in = [np.c_[ring(inner + taper * (z - z0), z)[0], np.full(4 * n, z)] for z in zs]
    loops_out = [np.c_[ring(outer, z)[0], np.full(4 * n, z)] for z in zs]
    m = 4 * n
    v = np.vstack(loops_in + loops_out)
    f = []
    def band(a, b, flip):
        for j in range(m):
            q = [a + j, a + (j + 1) % m, b + (j + 1) % m, b + j]
            f.extend([[q[0], q[2], q[1]], [q[0], q[3], q[2]]] if flip else [[q[0], q[1], q[2]], [q[0], q[2], q[3]]])
    for i in range(3):
        band(i * m, (i + 1) * m, True)                  # inner wall, faces the hole
        band(4 * m + i * m, 4 * m + (i + 1) * m, False)  # outer wall
    band(0, 4 * m, False)                               # bottom ring
    band(3 * m, 7 * m, True)                            # top ring
    tm = trimesh.Trimesh(v, np.array(f), process=False)
    if tm.volume < 0:
        tm.invert()
    return np.asarray(tm.vertices), np.asarray(tm.faces)


def frustum(h0=0.95, h1=0.8, z0=-1.0, z1=2.0, subdiv=2):
    """A square stem tapering upward: half-size h0 at z0, h1 at z1."""
    v, f = box((2.0, 2.0, z1 - z0), subdiv=subdiv)
    v[:, 2] = (v[:, 2] + (z1 - z0) / 2) + z0
    h = h0 + (h1 - h0) * (v[:, 2] - z0) / (z1 - z0)
    v[:, :2] *= h[:, None]
    return v, f


GAP = dict(center=[0.0, 0.0, 0.3], along=[0, 0, 1.0], outward=[0, -1.0, 0], half_extents=[0.5, 2.5, 2.5])


def test_gap_fill_moves_the_wall_to_the_target_along_the_taper():
    v, f = square_tube(inner=1.0, outer=2.0)
    nv, nf = frustum(h0=0.95, h1=0.80, z0=-1.0, z1=2.0)       # gap 0.05 at z -1 growing upward
    disp, info = MO.gap_fill(v, f, nb_vertices=nv, nb_faces=nf, target=0.2, blend=0.05, **GAP)
    out = v + disp
    # every wall vertex ends at least 0.2 from the stem, measured perpendicular to the stem's tapered face
    g = MO.window_clearance(out, f, others={"stem": (nv, nf)}, spacing=0.02, **GAP)["stem"]
    assert 0.2 <= g < 0.2 * (1 + 2e-4)          # exact face distances; gap_fill aims 0.01 % past the target
    # the wall moved perpendicular to the stem's face: its direction has the taper's z component
    wall = np.linalg.norm(disp, axis=1) > 0
    slope = (0.95 - 0.80) / 3.0
    # the middle of each side (next to the sharp corners the facets must also clear the stem's sharp edges)
    flat = wall & (np.abs(v[:, :2]).min(1) < 0.34)
    d = disp[flat] / np.linalg.norm(disp[flat], axis=1)[:, None]
    assert np.allclose(np.abs(d[:, 2]) / np.linalg.norm(d[:, :2], axis=1), slope, atol=1e-9)
    # the lowest flats lack most: perpendicular gap (1.0 - 0.9) / sqrt(1 + slope^2) at z 0
    assert info["moved"] == int(wall.sum())
    aim = 0.2 * (1 + MO.GAP_AIM)
    assert np.linalg.norm(disp[flat], axis=1).max() == pytest.approx(aim - 0.1 / np.sqrt(1 + slope ** 2), abs=1e-9)
    # the outer wall and everything farther than the target stays
    outer = np.abs(v[:, :2]).max(1) > 1.5
    assert np.all(disp[outer] == 0)


def test_gap_fill_fades_at_the_window_ends():
    v, f = square_tube(inner=1.0, outer=2.0, z0=0.0, z1=0.6)  # hole wall rows at z 0, 0.2, 0.4, 0.6
    nv, nf = frustum(h0=0.95, h1=0.95)
    win = dict(GAP, center=[0.0, 0.0, 0.3], half_extents=[0.3, 2.5, 2.5])
    inner = np.abs(v[:, :2]).max(1) < 1.5
    flat = inner & (np.abs(v[:, :2]).min(1) < 0.34)            # middle of each side
    rim = inner & ((v[:, 2] == 0.0) | (v[:, 2] == 0.6))
    row = flat & (np.abs(v[:, 2] - 0.2) < 1e-9)
    lack = 0.2 * (1 + MO.GAP_AIM) - 0.05
    for blend, fade in ((0.1, 1.0), (0.3, (2 / 3) ** 2 * (3 - 4 / 3))):  # 0.2 from the end: smoothstep(0.2 / blend)
        disp, _ = MO.gap_fill(v, f, nb_vertices=nv, nb_faces=nf, target=0.2, blend=blend, **win)
        mag = np.linalg.norm(disp, axis=1)
        assert rim.any() and np.allclose(mag[rim], 0.0)        # at the window's ends: nothing
        assert row.sum() == 12 and np.allclose(mag[row], lack * fade, atol=1e-12)


@pytest.mark.parametrize("kw, match", [
    (dict(target=0.0), "target"),
    (dict(blend=0.0), "blend"),
    (dict(blend=0.6), "blend"),
    (dict(nb_shift=[5.0, 0, 0]), "no wall of the neighbour"),
    (dict(nb_grow=0.3), "inside the neighbour"),
])
def test_gap_fill_fails_loudly(kw, match):
    v, f = square_tube()
    nv, nf = frustum(h0=0.95 + kw.pop("nb_grow", 0.0), h1=0.80 + 0.0)
    nv = nv + np.array(kw.pop("nb_shift", [0, 0, 0.0]))
    args = dict(target=0.2, blend=0.05)
    args.update(kw)
    with pytest.raises(ValueError, match=match):
        MO.gap_fill(v, f, nb_vertices=nv, nb_faces=nf, **args, **GAP)


def test_ligament_along_the_displacement():
    v, f = square_tube(inner=1.0, outer=2.0)
    nv, nf = frustum(h0=0.95, h1=0.95)
    disp, info = MO.gap_fill(v, f, nb_vertices=nv, nb_faces=nf, target=0.2, blend=0.05, **GAP)
    out = v + disp
    mid = [i for i in info["wall_faces"] if np.abs(out[f[i]][:, :2]).min(1).max() < 0.34]
    lig = MO.gap_ligament(out, f, mid, nv, nf, along=[0, 0, 1.0])
    assert lig == pytest.approx(2.0 - 0.95 - 0.2 * (1 + MO.GAP_AIM), abs=1e-9)   # outer half-size minus the new hole
    assert MO.gap_ligament(out, f, info["wall_faces"], nv, nf, along=[0, 0, 1.0]) <= lig


def test_ligament_does_not_pair_the_wall_with_the_far_side_of_the_neighbour(monkeypatch):
    v, f = square_tube(inner=1.0, outer=2.0)
    nv, nf = frustum(h0=0.95, h1=0.95)
    disp, info = MO.gap_fill(v, f, nb_vertices=nv, nb_faces=nf, target=0.2, blend=0.05, **GAP)
    out, wf = v + disp, info["wall_faces"]
    alone = MO.gap_ligament(out, f, wf, nv, nf, along=[0, 0, 1.0], return_all=True)
    far = trimesh.creation.icosphere(subdivisions=4, radius=1.0)       # 5,120 faces of the neighbour, 10 away
    fv, ff = np.vstack([nv, far.vertices + [0, 0, 10.0]]), np.vstack([nf, far.faces + len(nv)])
    pairs, real = [], MO.closest_on_triangles
    monkeypatch.setattr(MO, "closest_on_triangles", lambda p, a, b, c: pairs.append(len(p)) or real(p, a, b, c))
    both = MO.gap_ligament(out, f, wf, fv, ff, along=[0, 0, 1.0], return_all=True)
    assert all(np.array_equal(x, y) for x, y in zip(alone, both, strict=True))
    assert sum(pairs) <= len(wf) * len(nf)


def test_gap_stats_and_face_overhang():
    v, f = square_tube(inner=1.0, outer=2.0)
    nv, nf = frustum(h0=0.95, h1=0.95)
    disp, info = MO.gap_fill(v, f, nb_vertices=nv, nb_faces=nf, target=0.2, blend=0.05, **GAP)
    st = MO.gap_stats(v + disp, f, nb_vertices=nv, nb_faces=nf, target=0.2, blend=0.05, spacing=0.02, **GAP)
    assert 0.2 <= st["gap_min"] < 0.2 * (1 + 2e-4) and st["gap_median"] >= 0.2
    assert st["wall_faces"] > 0 and 0.8 < st["ligament"] <= 0.85 + 1e-6
    before = MO.gap_stats(v, f, nb_vertices=nv, nb_faces=nf, target=0.2, blend=0.05, spacing=0.02, **GAP)
    assert before["gap_min"] == pytest.approx(0.05, abs=1e-6)
    # a hole narrowing upward (taper -0.1 per unit height): its wall looks down, each 0.06 layer stands 0.006 out
    tv, tf = square_tube(inner=1.0, outer=2.0, taper=-0.1)
    wall = [i for i in range(len(tf)) if np.abs(tv[tf[i]][:, :2]).max() < 1.5 and np.ptp(tv[tf[i]][:, 2]) > 0]
    assert MO.face_overhang(tv, tf, wall, 0.06) == pytest.approx(0.006, rel=1e-6)
    assert MO.face_overhang(tv, tf, wall, 0.06, up=(0, 0, -1.0)) == 0.0


def gap_decl(**kw):
    d = {"part": "P", "neighbour": "S", "center_orig": [0.0, 0.0, 0.3], "along": [0, 0, 1.0], "outward": [0, -1.0, 0],
         "half_extents_orig": [0.5, 2.5, 2.5], "target": 0.2, "blend": 0.05, "min_ligament": 0.5, "max_disp": 0.2,
         "max_overhang_step": 0.11}
    d.update(kw)
    return d


def gap_asm():
    v, f = square_tube(inner=1.0, outer=2.0)
    nv, nf = frustum(h0=0.95, h1=0.80)
    return {"P": trimesh.Trimesh(v, f, process=False), "S": trimesh.Trimesh(nv, nf, process=False)}


def test_gap_zone_from_declaration():
    (z,) = FP.gap_zones([gap_decl()], gap_asm(), 1.0, {"P": 1.0, "S": 1.0}, {"P": 0.01, "S": 0.0})
    p = z["params"]
    assert z["part"] == "P" and z["kind"] == "reprofile" and p["mode"] == "gap" and p["joint"] == "P gap S"
    assert p["neighbour"] == "S" and p["target_final"] == 0.2 and p["blend_final"] == 0.05
    assert p["min_ligament"] == 0.5 and p["fill_bound_final"] == 0.2 and p["max_disp_final"] == pytest.approx(0.22)
    assert p["gap_before_final"] == pytest.approx(0.1 / np.sqrt(1 + 0.05 ** 2), abs=1e-6)
    # the stem's sharp edges: the hole's corners move most, the flats 0.2 - 0.1 / sqrt(1 + 0.05^2)
    assert 0.10 < p["disp_predicted_final"] <= 0.2 and p["max_overhang_step"] == 0.11
    assert 0.86 < p["ligament_predicted_final"] < 2.0 - 1.09   # outer 2.0 minus the stem half 0.925..0.895 + ~0.2


@pytest.mark.parametrize("decl, match", [
    (gap_decl(depth=1.0), "unknown key"),
    (gap_decl(neighbour="X"), "neighbour 'X' has no assembled pose"),
    (gap_decl(neighbour="P"), "neighbour is the part itself"),
    (gap_decl(target=0), "target must be a positive"),
    (gap_decl(min_ligament=-1), "min_ligament must be a positive"),
    (gap_decl(max_disp=0.05), "above its max_disp 0.05"),
    (gap_decl(min_ligament=0.95), "ligament .* below its min_ligament 0.95"),
])
def test_gap_zone_rejects(decl, match):
    with pytest.raises(SystemExit) as ex:
        FP.gap_zones([decl], gap_asm(), 1.0, {"P": 1.0, "S": 1.0}, {"P": 0.0, "S": 0.0})
    msg = str(ex.value.code)
    assert msg.startswith("fit_plan: ") and "\n" not in msg
    assert __import__("re").search(match, msg), msg


def test_apply_part_gap_on_the_retracted_wall_against_the_neighbour_output():
    import fit_apply as FAp

    asm = gap_asm()
    (z,) = FP.gap_zones([gap_decl()], asm, 1.0, {"P": 1.0, "S": 1.0}, {"P": 0.01, "S": 0.0})
    v, f = asm["P"].vertices, asm["P"].faces
    zr = FAp.zones_raw([z], np.eye(4))
    nb = {z["params"]["joint"]: (asm["S"].vertices, asm["S"].faces)}
    fit = {"thin_guard": 0.22, "thin_ramp": 0.05}
    out, st = FAp.apply_part(v, f, 0.01, 1.0, fit, zr, nb)
    g = st["gap"]["P gap S"]
    assert 0.2 <= g["gap_min"] < 0.2 * (1 + 2e-4) and g["gap_p5"] >= 0.2
    assert g["gap_before"] == pytest.approx(0.1 / np.sqrt(1 + 0.05 ** 2) + 0.01, abs=1e-3)  # retraction counted
    assert 0.08 < g["disp_max"] <= g["max_disp"] == 0.2 and g["new_crossings"] == 0 and st["flipped"] == 0
    assert 0.84 < g["ligament"] < 0.90 and g["min_ligament"] == 0.5     # the outer wall retracts 0.01 too
    # the outer wall keeps the retraction alone
    ref, _ = FAp.apply_part(v, f, 0.01, 1.0, fit, [])
    outer = np.abs(v[:, :2]).max(1) > 1.5
    assert np.allclose(out[outer], ref[outer], atol=1e-12)
    # the neighbour's output decides: a neighbour 0.05 wider needs more
    wide = {"P gap S": (asm["S"].vertices * [1.05, 1.05, 1.0], asm["S"].faces)}
    _, st2 = FAp.apply_part(v, f, 0.01, 1.0, fit, zr, wide)
    assert st2["gap"]["P gap S"]["gap_min"] >= 0.2 and st2["gap"]["P gap S"]["disp_max"] > g["disp_max"]
    with pytest.raises(SystemExit, match="no neighbour mesh"):
        FAp.apply_part(v, f, 0.01, 1.0, fit, zr)


def test_gap_measure_before_and_after_in_final_mm():
    import fit_apply as FAp
    import verify_fit as V

    asm = gap_asm()
    (z,) = FP.gap_zones([gap_decl()], asm, 1.0, {"P": 1.0, "S": 1.0}, {"P": 0.0, "S": 0.0})
    v, f = asm["P"].vertices, asm["P"].faces
    nb = (asm["S"].vertices, asm["S"].faces)
    out, _ = FAp.apply_part(v, f, 0.0, 1.0, {"thin_guard": 0.22, "thin_ramp": 0.05}, FAp.zones_raw([z], np.eye(4)),
                            {"P gap S": nb})
    # the zone is at original scale; at s = 1 the final frame is the same
    g = V.gap_measure(z, 1.0, v, f, out, f, nb, nb)
    assert g["gap_min_before"] == pytest.approx(0.1 / np.sqrt(1 + 0.05 ** 2), abs=1e-4)
    assert 0.2 <= g["gap_min"] < 0.2002 and g["gap_p5"] >= 0.2 and g["target"] == 0.2
    assert g["ligament"] < g["ligament_before"] and len(g["faces"]) == g["wall_faces"] > 0
