"""Geometry of printed joints: play, contact, locking, assembly, printing.

A joint is a set of parts that touch without play (`nominal`). Everything
else is derived from that by the same code for every joint:

* `fitted`: each part is cut back by its neighbours grown by the play, so
  the play is the same on every face, sloped or not;
* `contacts`: the faces two parts share, as polygons;
* `freedom`: which motions those faces leave open. It is a linear program
  over all rigid motions of all parts at once, so it also finds two parts
  that can only move together. First order, no friction, no play;
* `walk`: the parts taken apart along the declared path, in small steps;
* `printing`: overhangs, bridges and slivers of each part as it lies on the
  plate.

Units: mm.
"""
from dataclasses import dataclass, field

import numpy as np
from manifold3d import CrossSection, JoinType, Manifold, OpType, triangulate
from scipy.optimize import linprog
from scipy.spatial import HalfspaceIntersection

X, Y, Z = np.eye(3)
EPS = 1e-6


# ---------- building blocks ----------

def box(x0, x1, y0, y1, z0, z1):
    if min(x1 - x0, y1 - y0, z1 - z0) <= 0:
        raise ValueError(f"empty box {x0, x1, y0, y1, z0, z1}")
    return Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def polygon(points):
    p = np.asarray(points, float)
    q = np.roll(p, -1, 0)
    if np.sum(p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]) < 0:
        p = p[::-1]
    return CrossSection([p])


def prism(shape, lo, hi, axis="z"):
    """Extrude a plan along an axis. Plan axes: z -> (x, y); y -> (x, z);
    x -> (y, z)."""
    if not isinstance(shape, CrossSection):
        shape = polygon(shape)
    m = shape.extrude(hi - lo).translate((0, 0, lo))
    if axis == "z":
        return m
    if axis == "y":                     # (x, z, y): a mirror, then a turn
        return m.transform(np.array([[1, 0, 0, 0], [0, 0, 1, 0],
                                     [0, 1, 0, 0]], float))
    if axis == "x":
        return m.transform(np.array([[0, 0, 1, 0], [1, 0, 0, 0],
                                     [0, 1, 0, 0]], float))
    raise ValueError(axis)


def soften(shape, r, segments=24):
    """Round the corners of a plan, inner and outer, to radius r."""
    if r <= 0:
        return shape
    j = JoinType.Round
    return shape.offset(-r, j, 2, segments).offset(2 * r, j, 2, segments) \
        .offset(-r, j, 2, segments)


@dataclass
class Part:
    name: str
    solid: Manifold
    up: np.ndarray                      # this direction points up when printed
    # towards the rest of the member; None: a key, or a bar held at both ends
    end: np.ndarray | None = None
    held: np.ndarray | None = None      # a key: the way out only friction shuts
    body: Manifold | None = None        # the room it takes, if more than itself


@dataclass
class Joint:
    """Parts in male order: a part is cut by those before it."""
    parts: list
    ground: str | tuple                 # the member or members held still
    load: str                           # the member that is loaded
    away: np.ndarray                    # from the joint along `load`
    up: np.ndarray                      # "up" of the load cases
    # taking it apart: [(names, [(dx, dy, dz), ...]), ...], first step first
    apart: list
    params: dict = field(default_factory=dict)
    section: tuple = (0.0, 0.0)         # width, height of the loaded member
    dims: list = field(default_factory=list)    # (label, p, q) to draw
    proud: dict = field(default_factory=dict)   # key: how far it sinks to tighten
    note: str = ""

    def __getitem__(self, name):
        return next(p for p in self.parts if p.name == name)

    @property
    def names(self):
        return [p.name for p in self.parts]


def grounds(joint):
    """Which parts are held still, as places in the list of parts."""
    g = joint.ground
    return [joint.names.index(k) for k in ((g,) if isinstance(g, str)
                                           else g)]


# ---------- mesh helpers ----------

def triangles(solid):
    m = solid.to_mesh64()
    v = np.asarray(m.vert_properties)[:, :3]
    return v[np.asarray(m.tri_verts)]


def normals(tri):
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    size = np.linalg.norm(n, axis=1)
    ok = size > 1e-9
    return n[ok] / size[ok, None], tri[ok], size[ok] / 2


def facets(solid):
    """Coplanar triangles together: [(normal, offset, triangles)]."""
    n, tri, area = normals(triangles(solid))
    d = np.einsum("ij,ij->i", n, tri[:, 0])
    out = []
    left = np.argsort(-area)
    while len(left):
        i = left[0]
        same = (n[left] @ n[i] > 1 - 1e-7) & (np.abs(d[left] - d[i]) < 2e-3)
        out.append((n[i], d[i], tri[left[same]]))
        left = left[~same]
    return out


def plane_axes(n):
    a = X if abs(n[0]) < 0.9 else Y
    e1 = np.cross(n, a)
    e1 /= np.linalg.norm(e1)
    return e1, np.cross(n, e1)


# ---------- play ----------

def grower(solid, play, play_up, up):
    """A convex body whose Minkowski sum moves every face of `solid` out by
    the play: exactly `play` for faces along `up`, `play_up` for faces that
    look up or down on the plate, in between for slopes."""
    n, _, _ = normals(triangles(solid))
    base = [s * a for a in (X, Y, Z) for s in (1, -1)]
    base += [np.array(v, float) / np.linalg.norm(v)
             for v in np.ndindex(3, 3, 3) for v in [np.array(v) - 1]
             if np.any(v)]
    n = np.unique(np.round(np.vstack([n, -n, base]), 5), axis=0)
    n /= np.linalg.norm(n, axis=1)[:, None]
    along = n @ up
    reach = np.sqrt(play ** 2 * (1 - along ** 2) + (play_up * along) ** 2)
    pts = HalfspaceIntersection(np.hstack([n, -reach[:, None]]),
                                np.zeros(3)).intersections
    return Manifold.hull_points(np.unique(np.round(pts, 7), axis=0))


TO_Z = {0: np.array([[0, 1, 0], [0, 0, 1], [1, 0, 0]], float),
        1: np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]], float),
        2: np.eye(3)}


def _apply(solid, M):
    return solid.transform(np.hstack([M, np.zeros((3, 1))]))


def grown(solid, play, play_up, up):
    """`solid` with every face moved out by the play. A stack of straight
    layers along x, y or z is done in the plan, which is exact and quick;
    any other shape by a Minkowski sum."""
    n, tri, _ = normals(triangles(solid))
    u = int(np.argmax(np.abs(up)))
    for axis in (u, (u + 1) % 3, (u + 2) % 3):
        c = np.abs(n[:, axis])
        if abs(up[u]) > 1 - 1e-9 \
                and not np.any((c > 1e-6) & (c < 1 - 1e-6)):
            break
    else:
        return solid.minkowski_sum(grower(solid, play, play_up, up))
    M = TO_Z[axis]
    s = _apply(solid, M)
    along = play_up if axis == u else play
    # in the plan, the direction of `up` gets its own play: squeeze, grow
    # evenly, stretch back
    squeeze = np.ones(2)
    if axis != u:
        squeeze[int(np.argmax(np.abs(M @ up)[:2]))] = play / play_up
    zs = np.unique(np.round(tri[..., axis][c > 0.5], 5))
    out = []
    for z0, z1 in zip(zs[:-1], zs[1:]):
        plan = s.slice((z0 + z1) / 2).scale(tuple(squeeze)) \
            .offset(play, JoinType.Miter, 2.0).scale(tuple(1 / squeeze))
        if not plan.is_empty():
            out.append(plan.extrude(z1 - z0 + 2 * along)
                       .translate((0, 0, z0 - along)))
    return _apply(Manifold.batch_boolean(out, OpType.Add), M.T)


def fitted(joint, play=0.10, play_up=0.20):
    """The joint's parts with play. A part keeps its shape against those
    after it and is cut back by those before it."""
    out = {}
    for i, p in enumerate(joint.parts):
        s = p.solid
        for q in joint.parts[:i]:
            if play > 0:
                s = s - grown(q.body or q.solid, play, play_up, p.up)
            else:
                s = s - q.solid
        out[p.name] = s
    return out


# ---------- contact ----------

def _flat(tri, o, e1, e2):
    p = np.stack([(tri - o) @ e1, (tri - o) @ e2], -1)
    return CrossSection(list(p))


def contacts(joint):
    """[(i, j, normal from i to j, triangles)] where parts touch."""
    fac = [facets(p.solid) for p in joint.parts]
    out = []
    for i in range(len(fac)):
        for j in range(i + 1, len(fac)):
            nj = np.array([f[0] for f in fac[j]])
            dj = np.array([f[1] for f in fac[j]])
            for n, d, ti in fac[i]:
                for k in np.flatnonzero((nj @ n < -1 + 1e-6)
                                        & (np.abs(dj + d) < 5e-3)):
                    e1, e2 = plane_axes(n)
                    o = n * d
                    both = _flat(ti, o, e1, e2) \
                        ^ _flat(fac[j][k][2][:, ::-1], o, e1, e2)
                    if both.area() < 1e-2:
                        continue
                    polys = [np.asarray(q) for q in both.to_polygons()]
                    p = np.vstack(polys)
                    t = np.asarray(triangulate(polys))
                    out.append((i, j, n, o + p[t][..., :1] * e1
                                + p[t][..., 1:] * e2))
    return out


def sample(patches, size):
    """Contact as points: position, normal, area, part i, part j."""
    P, N, A, I, J = [], [], [], [], []
    for i, j, n, tri in patches:
        while len(tri):
            edge = np.linalg.norm(tri - np.roll(tri, -1, 1), axis=2)
            big = edge.max(1) > size
            t = tri[~big]
            a = np.linalg.norm(np.cross(t[:, 1] - t[:, 0],
                                        t[:, 2] - t[:, 0]), axis=1) / 2
            P.append(t.mean(1))
            A.append(a)
            N.append(np.tile(n, (len(t), 1)))
            I.append(np.full(len(t), i))
            J.append(np.full(len(t), j))
            t, e = tri[big], edge[big]
            k = e.argmax(1)
            r = np.arange(len(t))
            a0, b0, c0 = t[r, k], t[r, (k + 1) % 3], t[r, (k + 2) % 3]
            m = (a0 + b0) / 2
            tri = np.concatenate([np.stack([a0, m, c0], 1),
                                  np.stack([m, b0, c0], 1)])
    if not P:
        raise ValueError("the parts do not touch")
    return tuple(np.concatenate(v) for v in (P, N, A, I, J))


# ---------- freedom ----------

def cases(joint):
    """Unit motions or loads of the loaded member: name -> (force, moment)."""
    a, u = joint.away, joint.up
    s = np.cross(u, a)
    o = np.zeros(3)
    return {
        "pull": (a, o), "push": (-a, o),
        "up": (u, o), "down": (-u, o),
        "side+": (s, o), "side-": (-s, o),
        # the far end of the member is pressed down, up, or sideways
        "bend down": (o, s), "bend up": (o, -s),
        "bend side+": (o, u), "bend side-": (o, -u),
        "twist+": (o, a), "twist-": (o, -a)}


class Freedom:
    """Linear program over the motions the contact faces allow."""

    def __init__(self, joint, patches=None, keys_stay=True):
        self.joint = joint
        patches = contacts(joint) if patches is None else patches
        pts = np.vstack([t.reshape(-1, 3) for *_, t in patches])
        self.o = (pts.min(0) + pts.max(0)) / 2
        self.size = max(np.ptp(pts, axis=0).max() / 2, EPS)
        rows = []
        n = len(joint.parts)
        for i, j, nrm, tri in patches:
            for p in np.unique(np.round(tri.reshape(-1, 3), 4), axis=0):
                r = np.zeros(6 * n)
                w = np.concatenate([nrm, np.cross((p - self.o) / self.size,
                                                  nrm)])
                r[6 * j:6 * j + 6] = -w         # gap may not close
                r[6 * i:6 * i + 6] = w
                rows.append(r)
        self.A = np.unique(np.round(rows, 9), axis=0)
        self.n = n
        fixed = [6 * g + k for g in grounds(joint) for k in range(6)]
        self.stay = []
        for k, p in enumerate(joint.parts):
            if p.held is not None and keys_stay:
                r = np.zeros(6 * n)
                r[6 * k:6 * k + 3] = p.held
                self.stay.append((p.name, p.held, r))
        self.bounds = [(0, 0) if k in fixed else (-1, 1)
                       for k in range(6 * n)]

    def moves(self, part, force, moment):
        """How far `part` can go along a motion, 0 (held) to about 1."""
        c = np.zeros(6 * self.n)
        k = self.joint.names.index(part)
        c[6 * k:6 * k + 3] = force
        c[6 * k + 3:6 * k + 6] = moment
        # friction is not counted on against a load that pushes a key out
        eq = [r for name, d, r in self.stay
              if name != part or abs(np.dot(d, force)) < 1e-9]
        # standing still is always allowed, so "infeasible" is the solver's
        # rounding: ask another one
        for how, more in (("highs", {}), ("highs-ds", {"presolve": False}),
                          ("highs-ipm", {}), ("highs-ipm",
                                              {"presolve": False})):
            r = linprog(-c, self.A, np.full(len(self.A), 1e-9), eq or None,
                        np.zeros(len(eq)) if eq else None,
                        self.bounds, method=how, options=more)
            if r.status == 0:
                break
        else:
            raise RuntimeError(f"freedom: {r.message}")
        return -r.fun

    def holds(self, force, moment, at):
        """Does the shape hold this load on the loaded member? No way out
        may follow the load, however small that part of it is."""
        force = np.asarray(force, float)
        m = np.asarray(moment, float) + np.cross(np.asarray(at) - self.o,
                                                 force)
        size = np.linalg.norm(np.concatenate([force, m / self.size]))
        # a small force next to a large moment counts too
        return (self.moves(self.joint.load, force / size,
                           m / self.size / size) < 1e-6)

    def held(self):
        """Load cases that the shape alone holds, keys staying in place."""
        return [k for k, (f, m) in cases(self.joint).items()
                if self.moves(self.joint.load, f, m) < 1e-5]


def slips(joint, play, play_up, margin=4.0):
    """Held motions that the printed parts would no longer stop.

    The faces are compared without play. A tongue only a little wider than
    its neck then holds on paper and slips through its socket in the hand.
    So the loaded part is moved through the others with `margin` times the
    play: it has to run into them."""
    if play <= 0:
        return []
    s = fitted(joint, margin * play, margin * play_up)
    if any(v.is_empty() for v in s.values()):
        return ["everything: the play eats a part"]
    pts = np.vstack([t.reshape(-1, 3) for *_, t in contacts(joint)])
    o, reach = (pts.min(0) + pts.max(0)) / 2, np.ptp(pts, axis=0).max()
    turns = int(np.clip(np.radians(40) * reach / 0.5, 40, 200))

    def split(names):
        return [Manifold.batch_boolean([v for k, v in s.items()
                                        if (k in names) == b], OpType.Add)
                for b in (True, False)]
    still = {joint.names[i] for i in grounds(joint)}
    # the loaded part alone, and with the keys going along
    alone, block = split({joint.load}), split(set(joint.names) - still)
    held = Freedom(joint).held()
    also = Freedom(joint, keys_stay=False).held() if len(s) > 2 else []
    out = []
    for k, mine, rest in [(k, *alone) for k in held] \
            + [(k, *block) for k in also]:
        f, m = cases(joint)[k]
        far = np.ptp(pts @ f) + margin * (play + play_up)
        n = max(40, int(far / 0.25)) if np.any(f) else turns
        for t in np.linspace(0, 1, n + 1)[1:]:
            if np.any(f):
                moved = mine.translate(f * t * far)
            else:                       # turned about the middle, up to 40°
                a = np.radians(40 * t)
                K = np.cross(np.eye(3), -m)
                R = np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * K @ K
                moved = mine.transform(np.hstack([R, (o - R @ o)[:, None]]))
            if (moved ^ rest).volume() > 0.02:
                break
        else:
            if k not in out:
                out.append(k)
    return out


def turns_only(motions):
    """A joint that its play lets turn a little farther still holds every
    force; one that a force pulls apart is no joint."""
    return all(k.startswith(("bend", "twist")) for k in motions)


# ---------- assembly ----------

def _goes_on(one, other, way, limit):
    """Out of the joint, but within the outline of a wide part: does it get
    away if it goes on the same way?"""
    way = np.asarray(way, float) / np.linalg.norm(way)
    a, b = (np.array(s.bounding_box()) for s in (one, other))
    far = np.ptp([a[:3], a[3:], b[:3], b[3:]], axis=0) @ np.abs(way)
    return all((one.translate(way * t) ^ other).volume() <= limit
               for t in np.arange(0, far + 1, 1.0))


def walk(joint, solids, step=0.25, limit=0.02):
    """Take the parts out along `joint.apart`. Returns a list of problems.
    Straight moves in steps: a clash thinner than `step` along the way can
    be missed."""
    at = {k: np.zeros(3) for k in joint.names}
    out, problems = set(), []
    for names, path in joint.apart:
        still = [k for k in joint.names if k not in names and k not in out]
        for leg in path:
            leg = np.asarray(leg, float)
            n = max(1, int(np.ceil(np.linalg.norm(leg) / step)))
            for t in range(1, n + 1):
                for k in names:
                    mv = solids[k].translate(at[k] + leg * t / n)
                    for q in still:
                        v = (mv ^ solids[q].translate(at[q])).volume()
                        if v > limit:
                            problems.append(
                                f"{k} hits {q} after "
                                f"{np.linalg.norm(leg) * t / n:.2f} mm of "
                                f"{np.round(leg, 1).tolist()}: {v:.2f} mm3")
                            break
                    if problems:
                        return problems
            for k in names:
                at[k] = at[k] + leg
        for k in names:
            a = np.array(solids[k].translate(at[k]).bounding_box())
            for q in still:
                b = np.array(solids[q].translate(at[q]).bounding_box())
                if np.all(a[:3] < b[3:]) and np.all(b[:3] < a[3:]) \
                        and not _goes_on(solids[k].translate(at[k]),
                                         solids[q].translate(at[q]),
                                         path[-1], limit):
                    problems.append(f"{k} is not clear of {q} at the end")
        out |= set(names)
    if len(joint.names) - len(out) != 1:
        problems.append("the path does not take every part out")
    return problems


# ---------- printing ----------

def turn(up):
    """Rotation that brings `up` to +z (rows of a matrix)."""
    up = np.asarray(up, float) / np.linalg.norm(up)
    if up[2] > 1 - 1e-9:
        return np.eye(3)
    if up[2] < -1 + 1e-9:
        return np.diag([1.0, -1.0, -1.0])
    v = np.cross(up, Z)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1 + up[2])


def on_plate(solid, up):
    s = solid.transform(np.hstack([turn(up), np.zeros((3, 1))]))
    b = s.bounding_box()
    return s.translate((-(b[0] + b[3]) / 2, -(b[1] + b[4]) / 2, -b[2]))


def printing(solid, up, layer=0.2, line=0.42, steepest=45.0, bridge=25.0):
    """Printed as it lies: does it need supports, and what gets lost?

    A region of a layer that lies beyond the layer below (plus what a wall
    leaning `steepest` degrees may step out) is a bridge when the material
    around it encloses it, up to `bridge` mm; else it hangs in the air.
    `lost`: a wall thinner than two lines that stays so for 1.2 mm of
    height, over 1 mm2; a mitre's sharp edge is not one.
    """
    s = on_plate(solid, up)
    top = s.bounding_box()[5]
    out = {"height": top, "span": 0.0, "hanging": 0.0, "lost": 0.0,
           "foot": s.slice(1e-3).area()}
    step = layer * np.tan(np.radians(steepest)) + 1e-3
    below, thins = None, []
    for z in np.arange(layer / 2, top, layer):
        here = s.slice(float(z))
        if below is not None:
            for r in (here - below.offset(step, JoinType.Miter, 2.0)) \
                    .decompose():
                if r.area() < 0.05:
                    continue
                near = r.offset(2 * step, JoinType.Miter, 2.0) ^ below
                rest = r - near.hull().offset(0.05, JoinType.Miter, 2.0)
                if near.is_empty() or rest.area() > 0.1 * r.area():
                    out["hanging"] = max(out["hanging"], r.area())
                    continue
                lo, hi = 0.0, 100.0         # widest circle in the region
                while hi - lo > 0.1:
                    mid = (lo + hi) / 2
                    lo, hi = (lo, mid) if r.offset(-mid).is_empty() \
                        else (mid, hi)
                out["span"] = max(out["span"], 2 * hi)
        thin = here - here.offset(-line, JoinType.Miter, 2.0) \
            .offset(line * 1.05, JoinType.Miter, 4.0)
        thins = (thins + [thin])[-max(2, round(1.2 / layer)):]
        if len(thins) == max(2, round(1.2 / layer)):
            for r in CrossSection.batch_boolean(
                    thins, OpType.Intersect).decompose():
                if r.area() > 1.0:
                    out["lost"] = max(out["lost"], r.area())
        below = here
    out["ok"] = (out["hanging"] == 0 and out["span"] <= bridge
                 and out["lost"] == 0)
    return out


# ---------- several joints in one design ----------

def place(origin, x=X, y=Y, z=Z):
    """Where a joint goes in a design: its origin and where its axes point.
    A left-handed set gives the mirrored joint, for the opposite corner."""
    M = np.column_stack([x, y, z, origin]).astype(float)
    if not np.allclose(M[:, :3].T @ M[:, :3], np.eye(3), atol=1e-9):
        raise ValueError("the axes of a joint are three unit vectors at "
                         "right angles")
    return M


def compose(bars, placed, ground, load, away, up, apart, play=0.10,
            play_up=0.20):
    """Joints cut into the bars of a design: (joint, parts with play).

    bars: Parts in their place, overlapping where a joint comes. placed:
    [(joint, place(...), {part of the joint: name of the bar})]; its keys
    become parts of the design, called key_1, key_2 and so on after the
    number of the joint. The result takes the same checks and the same
    strength calculation as a single joint."""
    names = [b.name for b in bars]
    drawn = {b.name: b.solid for b in bars}
    real = dict(drawn)
    keys, loose = [], set()
    for n, (j, M, who) in enumerate(placed, 1):
        fit = fitted(j, play, play_up)
        lost = slips(j, play, play_up)
        loose |= {f"{k} at joint {n}" for k in lost if turns_only([k])}
        if not turns_only(lost):
            raise ValueError(f"joint {n} is too small for its play: "
                             f"{', '.join(lost)}")
        room = Manifold.batch_boolean([p.body or p.solid for p in j.parts],
                                      OpType.Add).transform(M)
        for p in j.parts:
            nominal, made = p.solid.transform(M), fit[p.name].transform(M)
            turned = M[:, :3] @ p.up
            if p.end is None:
                k = Part(f"{p.name}_{n}", nominal, turned,
                         held=M[:, :3] @ p.held)
                keys.append(k)
                real[k.name] = made
                continue
            if who.get(p.name) not in drawn:
                raise ValueError(f"joint {n}: which bar is its part "
                                 f"{p.name}? {names}")
            bar = bars[names.index(who[p.name])]
            if abs(turned @ bar.up) < 1 - 1e-6:
                raise ValueError(
                    f"joint {n}: {bar.name} prints with {bar.up} up, its "
                    f"end {p.name} with {np.round(turned, 3) + 0.0}")
            drawn[bar.name] = drawn[bar.name] - room + nominal
            real[bar.name] = real[bar.name] - room + made
    parts = keys + [Part(b.name, drawn[b.name], b.up, end=b.end)
                    for b in bars]
    return Joint(parts, ground, load, np.asarray(away, float),
                 np.asarray(up, float), apart,
                 params={"composed": True, "loose": sorted(loose)}), real
