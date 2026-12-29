"""How much a printed joint holds: pull, weight, bending, torsion.

The method, for any joint and any load on one member:

1. The parts are taken as rigid and their shared faces as a bed of springs
   that push and never pull, without friction. That gives the pressure on
   every face from equilibrium alone (Newton's method on a convex energy).
2. Every part is cut by planes across x, y and z. Whatever a cut separates
   from the rest of the member is a stub loaded by the pressures on it; the
   cut face has to carry them. Its stress is the usual one for a bar: pull
   over area, bending over section modulus, 1.5 times shear over area,
   torsion of the equivalent rectangle.
3. The joint gives way where that stress first reaches the strength of the
   plastic, lower across the layers than along them, or where a face is
   crushed.

Because of 1 the result is proportional to the load, and for one shape it
grows with the square of the size for forces and the cube for moments.

Assumed, not measured: solid walls (enough loops to fill the section),
shear strength 0.577 of the tensile one (von Mises), crushing at the
bending strength, no stress peak at inner corners, no play. So a result is
an estimate for comparing and sizing, `ADVICE` says how much of it to use,
and only a loaded print confirms it.

Units: N, mm, MPa; moments N mm inside, N m where printed.
"""
import numpy as np
from scipy import ndimage

import joinery_core as c

# Bambu Lab technical data sheets V3.0, mean minus the stated deviation.
# xy: along the layers, z: across them. MPa.
PLASTICS = {
    "pla": dict(name="PLA Basic", xy=35 - 4, z=31 - 3, bend_xy=76 - 5,
                bend_z=59 - 6, density=1.24, soft=57,
                sheet="https://store.bblcdn.com/s6/default/998fb7f07b4a42cd8b"
                      "1291385043f4c0/Bambu_PLA_Basic_Technical_Data_Sheet_bf"
                      "3411ce-be39-4db7-9669-1b4671d2196b.pdf"),
    "petg": dict(name="PETG Basic", xy=51 - 1, z=35 - 6, bend_xy=75 - 3,
                 bend_z=56 - 4, density=1.25, soft=71,
                 sheet="https://store.bblcdn.com/s7/default/696ec1d873084d049"
                       "c735f3defc4610c/Bambu_PETG_Basic_Technical_Data_Sheet"
                       ".pdf"),
}
SHEAR = 0.577
# share of the calculated strength to use; assumed, until prints are loaded
ADVICE = {"short": 1 / 3, "lasting": 1 / 6}
BEYOND = 1.5                        # breaking load over first damage, at most
FRICTION = 0.2                      # a key needs no more than this to stay
G = 9.81


def strength(plastic, normal, up):
    """(tensile, shear) strength of a section with this normal."""
    m = PLASTICS[plastic]
    s = float(np.dot(normal, up)) ** 2
    pull = m["xy"] * m["z"] / (m["xy"] * s + m["z"] * (1 - s))  # Hankinson
    return pull, SHEAR * pull


def between(plastic, along, way, up):
    """Shear strength of a cut for a shear force in the direction `way`:
    across the layers it also shears one layer off the other."""
    low = SHEAR * PLASTICS[plastic]["z"]
    s = float(np.dot(way, up)) ** 2
    return along * low / (along * s + low * (1 - s))


def bar(joint, plastic):
    """What the loaded member holds uncut, by the same rules: N, N mm."""
    width, height = joint.section
    n, u = joint.away, joint.up
    up = joint[joint.load].up
    s, t = strength(plastic, n, up)
    t_up, t_side = (between(plastic, t, v, up) for v in (u, np.cross(u, n)))
    a = width * height
    lo, hi = sorted((width, height))
    t = min(t_up, t_side)
    return {"pull": s * a, "push": s * a, "up": t_up * a / 1.5,
            "down": t_up * a / 1.5, "side+": t_side * a / 1.5,
            "side-": t_side * a / 1.5,
            "bend down": s * a * height / 6, "bend up": s * a * height / 6,
            "bend side+": s * a * width / 6, "bend side-": s * a * width / 6,
            "twist+": t * hi * lo ** 2 / (3 + 1.8 * lo / hi),
            "twist-": t * hi * lo ** 2 / (3 + 1.8 * lo / hi)}


# ---------- 1. pressures ----------

class Bed:
    """Rigid parts on springs that only push."""

    def __init__(self, joint, patches, size):
        self.joint = joint
        self.P, self.N, self.A, self.I, self.J = c.sample(patches, size)
        self.o = (self.P.min(0) + self.P.max(0)) / 2
        self.s = max(np.ptp(self.P, axis=0).max() / 2, 1e-6)
        n = len(joint.parts)
        self.n = n
        w = np.hstack([self.N, np.cross((self.P - self.o) / self.s, self.N)])
        R = np.zeros((len(self.P), 6 * n))
        k = np.arange(len(self.P))[:, None]
        R[k, 6 * self.J[:, None] + np.arange(6)] = w
        R[k, 6 * self.I[:, None] + np.arange(6)] = -w
        self.R = R                          # opening of the gap at a point
        self.g = c.grounds(joint)

    def solve(self, force, moment, at=None, gone=None):
        """Forces on the points (along N, on part J) for a load on the
        loaded member. None if the shape does not hold it. `gone`: points
        that carry nothing any more."""
        j = self.joint
        b = j.names.index(j.load)
        at = self.o if at is None else np.asarray(at, float)
        F = np.zeros(6 * self.n)
        F[6 * b:6 * b + 3] = force
        F[6 * b + 3:6 * b + 6] = (np.asarray(moment, float) + np.cross(
            at - self.o, force)) / self.s
        load = np.linalg.norm(F)
        k = self.A / self.A.sum()
        if gone is not None:
            k = np.where(gone, 0.0, k)
        soft = 1e-7                         # keeps the matrix regular
        stiff = np.full(6 * self.n, soft)
        for g in self.g:
            stiff[6 * g:6 * g + 6] = 1e3
        K0 = np.diag(stiff)
        stay = []
        for i, p in enumerate(j.parts):
            if p.held is None or (i == b and abs(np.dot(p.held, force))
                                  > 1e-9 * load):
                continue
            h = np.zeros(6 * self.n)
            h[6 * i:6 * i + 3] = p.held
            K0 += 10.0 * np.outer(h, h)
            stay.append((i, h))

        def energy(u):
            d = np.minimum(self.R @ u, 0)
            return 0.5 * (k * d * d).sum() + 0.5 * u @ K0 @ u - F @ u
        u = np.zeros(6 * self.n)
        on = np.ones(len(k), bool)
        e = 0.0
        for _ in range(200):
            Ra = self.R[on]
            new = np.linalg.solve(K0 + (Ra * k[on, None]).T @ Ra, F)
            step, t = new - u, 1.0
            en = energy(new)
            while en > e + 1e-11 * abs(e) and t > 1e-6:      # convex: halve the step
                t /= 2
                en = energy(u + t * step)
            u, e = u + t * step, min(e, en)
            now = self.R @ u < 0
            if t <= 1e-6 or t == 1.0 and np.array_equal(now, on):
                break
            on = now
        # a motion the faces leave open ends up on the soft springs
        lost = soft * np.abs(u).max()
        if lost > 0.02 * load:
            return None
        f = -k * np.minimum(self.R @ u, 0)
        rub = {}
        for i, h in stay:
            near = f[(self.I == i) | (self.J == i)].sum()
            rub[j.parts[i].name] = (abs(10.0 * h @ u), near)
        return f, rub


# ---------- 2. sections ----------

def _raster(plan, xs, ys):
    """Which points (xs, ys) lie inside a plan."""
    flip = np.zeros((len(ys), len(xs) + 1), int)
    for p in plan.to_polygons():
        p = np.asarray(p)
        for (x0, y0), (x1, y1) in zip(p, np.roll(p, -1, 0)):
            if y0 == y1:
                continue
            r = np.flatnonzero((ys >= min(y0, y1)) & (ys < max(y0, y1)))
            if len(r):
                x = x0 + (ys[r] - y0) * (x1 - x0) / (y1 - y0)
                np.add.at(flip, (r, np.searchsorted(xs, x)), 1)
    return (np.cumsum(flip[:, :-1], 1) % 2 == 1).T


def _fill(solid, lo, n, h):
    """Boolean grid of cell centres inside the solid."""
    x, y, z = (lo[a] + (np.arange(n[a]) + 0.5) * h for a in range(3))
    return np.stack([_raster(solid.slice(float(v)), x, y) for v in z], 2)


FINE = 4        # a cut face is measured this much finer than the grid


class Sections:
    """All cuts of all parts, ready for any load."""

    def __init__(self, joint, solids, bed, cell):
        self.items = []
        for i, part in enumerate(joint.parts):
            mine = np.flatnonzero((bed.I == i) | (bed.J == i))
            if len(mine):
                self._part(part, solids[part.name], bed, i, mine, cell)

    def _part(self, part, solid, bed, i, mine, h):
        P = bed.P[mine]
        inward = np.where((bed.I[mine] == i)[:, None], -1, 1) * bed.N[mine]
        bb = np.array(solid.bounding_box())
        # around the contact, as much of the member as it is thick: farther
        # away the cut faces no longer feel the joint
        pad = max(4 * h, (bb[3:] - bb[:3]).min())
        lo = np.maximum(bb[:3], P.min(0) - pad)
        hi = np.minimum(bb[3:], P.max(0) + pad)
        # the cells line up with the part's own faces
        n = np.maximum(np.ceil((hi - lo) / h - 1e-6).astype(int), 2)
        grid = _fill(solid, lo, n, h)
        near = ndimage.distance_transform_edt(~grid, return_distances=False,
                                              return_indices=True)
        cell = np.floor((P + inward * 0.6 * h - lo) / h).astype(int)
        cell = np.clip(cell, 0, n - 1)
        cell = near[:, cell[:, 0], cell[:, 1], cell[:, 2]].T
        # where the member goes on: the cut faces of the box on that side
        far = np.zeros_like(grid)
        if part.end is not None:
            for ax in range(3):
                if abs(part.end[ax]) > 0.3:
                    full = np.flatnonzero(grid.any(tuple(
                        a for a in range(3) if a != ax)))
                    at = [slice(None)] * 3
                    at[ax] = full[-1] if part.end[ax] > 0 else full[0]
                    far[tuple(at)] = grid[tuple(at)]
        reach = np.stack([P.min(0) - 2 * h, P.max(0) + 2 * h])
        # the section changes at once at a face across the axis; there the
        # cut is made on both sides of the face, not at the next grid plane
        steps = [[], [], []]
        for nrm, d, _ in c.facets(solid):
            for ax in range(3):
                if abs(nrm[ax]) > 1 - 1e-6:
                    steps[ax].append(d * nrm[ax])
        six = ndimage.generate_binary_structure(3, 1)
        for ax in range(3):
            g = np.moveaxis(grid, ax, 0)
            fr = np.moveaxis(far, ax, 0)
            q = np.moveaxis(cell, 1, 0)[[ax] + [a for a in range(3)
                                                if a != ax]]
            other = [a for a in range(3) if a != ax]
            nrm = np.eye(3)[ax]
            turned = c._apply(solid, c.TO_Z[ax])
            # TO_Z[1] gives (z, x), not (x, z)
            first, second = other[::-1] if ax == 1 else other
            fine = [lo[a] + (np.arange(n[a] * FINE) + 0.5) * h / FINE
                    for a in (first, second)]
            for k in range(1, g.shape[0]):
                face = g[k - 1] & g[k]
                # farther out it is a bar, not the joint
                if not face.any() or not (reach[0, ax] <= lo[ax] + k * h
                                          <= reach[1, ax]):
                    continue
                here = lo[ax] + k * h
                cuts = [here] + [
                    v + e for v in np.unique(np.round(steps[ax], 4))
                    if abs(v - here) <= h / 2 + 1e-9 for e in (-2e-3, 2e-3)]
                cuts = [(v, _raster(turned.slice(float(v)), *fine))
                        for v in cuts]
                cuts = [(v, m.T if ax == 1 else m) for v, m in cuts]
                # every point of the cut belongs to the nearest cell of it
                own = ndimage.distance_transform_edt(
                    ~face, return_distances=False, return_indices=True)
                own = np.repeat(np.repeat(own, FINE, 1), FINE, 2)
                # a loose key has no rest: its smaller piece is the stub
                sides = (0, 1) if part.end is not None else \
                    (int(g[:k].sum() > g[k:].sum()),)
                for side in sides:
                    half = g[:k] if side == 0 else g[k:]
                    lab, m = ndimage.label(half, six)
                    edge = lab[-1] if side == 0 else lab[0]
                    pk = q[0] if side == 0 else q[0] - k
                    ok = (pk >= 0) & (pk < half.shape[0])
                    pl = np.zeros(len(P), int)
                    pl[ok] = lab[pk[ok], q[1][ok], q[2][ok]]
                    fixed = set(np.unique(
                        lab[(fr[:k] if side == 0 else fr[k:]) & (lab > 0)]))
                    for v in np.unique(pl[pl > 0]):
                        if v in fixed:
                            continue
                        near_v = (edge * face == v)[own[0], own[1]]
                        for pos, cut in cuts:
                            s = cut & near_v
                            if s.sum() < 4 * FINE:
                                continue
                            self._add(part, mine[pl == v], s, ax, other,
                                      nrm, pos, lo, h / FINE)

    def _add(self, part, pts, s, ax, other, nrm, pos, lo, h):
        rc = np.argwhere(s) + 0.5
        r = rc * h + lo[other]
        area = len(r) * h * h
        ctr = r.mean(0)
        d = r - ctr
        inertia = (d.T @ d) * h * h + np.eye(2) * area * h * h / 12
        # torsion: stiffness 4 x the sum of the squared distance to the edge
        # (a strip of thickness t: t^3 / 3 per length), over the largest
        # thickness. Up to 20 % low for a block, and right for thin walls
        deep = ndimage.distance_transform_edt(np.pad(s, 1)) * h
        twist = 2 * deep.max() / (4 * (deep ** 2).sum() * h * h)
        o = np.zeros(3)
        o[ax] = pos
        o[other] = ctr
        self.items.append(dict(part=part, pts=pts, ax=ax, other=other,
                               o=o, area=area, d=d, inv=np.linalg.inv(inertia),
                               twist=twist, h=h, normal=nrm))

    def worst(self, bed, f, plastic):
        """[(use of the strength, where and how)], largest first."""
        total = f.sum()
        out = []
        for s in self.items:
            i = bed.joint.names.index(s["part"].name)
            p = s["pts"]
            q = f[p]
            if q.sum() < 0.01 * total:
                continue
            sign = np.where(bed.J[p] == i, 1.0, -1.0)
            F = (sign * q)[:, None] * bed.N[p]
            R = F.sum(0)
            M = np.cross(bed.P[p] - s["o"], F).sum(0)
            ax, other = s["ax"], s["other"]
            pull = R[ax] / s["area"]
            shear = 1.5 * np.linalg.norm(R[other]) / s["area"]
            tw = abs(M[ax]) * s["twist"]
            m = np.cross(s["normal"], M)[other]
            g = s["inv"] @ m
            bend = np.abs(s["d"] @ g).max() + s["h"] / 2 * np.abs(g).sum()
            up = s["part"].up
            S, T = strength(plastic, s["normal"], up)
            V = R - R[ax] * s["normal"]
            size = np.linalg.norm(V)
            Tv = between(plastic, T, V / size, up) if size > 0 else T
            Tt = min(T, SHEAR * PLASTICS[plastic]["z"])
            use = np.hypot((abs(pull) + bend) / S, shear / Tv + tw / Tt)
            kinds = {"pull": abs(pull) / S, "bending": bend / S,
                     "shear": shear / Tv, "torsion": tw / Tt}
            out.append((use, dict(part=s["part"].name,
                                  plane="xyz"[ax], at=float(s["o"][ax]),
                                  area=float(s["area"]),
                                  mode=max(kinds, key=kinds.get),
                                  across=bool(abs(
                                      s["normal"] @ s["part"].up) > 0.7),
                                  pts=p)))
        out.sort(key=lambda v: -v[0])
        return out


# ---------- 3. what it holds ----------

class Strength:
    """`play`: the parts as printed. `cell`: size of the grid."""

    def __init__(self, joint, play=0.10, play_up=0.20, cell=None,
                 solids=None):
        self.joint = joint
        patches = c.contacts(joint)
        span = np.vstack([t.reshape(-1, 3) for *_, t in patches])
        size = np.ptp(span, axis=0)
        self.cell = cell or max(float(np.cbrt(np.prod(np.maximum(
            size, 1))) / 48), 0.15)
        self.solids = solids or c.fitted(joint, play, play_up)
        self.bed = Bed(joint, patches, max(size) / 24)
        self.loose = []         # moments that the play lets through
        self.freedom = c.Freedom(joint, patches)
        self.sections = Sections(joint, self.solids, self.bed, self.cell)

    def _first(self, force, moment, plastic, at, gone):
        got = self.bed.solve(force, moment, at, gone)
        if got is None:
            return None
        f, rub = got
        worst = self.sections.worst(self.bed, f, plastic)
        best = dict(worst[0][1], use=worst[0][0]) if worst \
            else dict(use=0.0, part=None, mode="none", pts=[])
        press = f / self.bed.A
        limit = PLASTICS[plastic]["bend_xy"]
        crush = np.percentile(press[f > 0], 98) / limit
        if crush > best["use"]:
            i = int(np.argmax(press))
            best = dict(use=crush, mode="crushing", across=False,
                        part=self.joint.parts[self.bed.J[i]].name,
                        pts=np.flatnonzero(press > 0.9 * crush * limit))
        best["rub"] = {k: a / b if b > 0 else np.inf
                       for k, (a, b) in rub.items()
                       if a > 1e-6 * max(f.sum(), 1e-30)}
        return best

    def under(self, force, moment, plastic, at=None):
        """Use of the strength (1 = gives way) under a load in N, N mm on
        the loaded member, at a point (default: the middle of the joint).

        A thin edge can give way long before the joint does. So whatever
        gives way first is taken out and the rest is loaded again; `use` is
        that of the strongest state on the way, but the load is never put
        higher than `BEYOND` times the one of the first damage, `first`."""
        gone = np.zeros(len(self.bed.P), bool)
        best = first = None
        where = self.bed.o if at is None else np.asarray(at, float)
        about = np.asarray(moment, float) + np.cross(where - self.bed.o,
                                                     force)
        if not self.freedom.holds(force, moment, where) or any(
                about @ m > 1e-6 * max(np.linalg.norm(about), 1e-9)
                for m in self.loose):
            return dict(use=np.inf, part=None, mode="not held", rub={},
                        first=np.inf)
        for _ in range(12):
            r = self._first(force, moment, plastic, at, gone)
            if r is None:
                break
            first = first or r
            if best is None or r["use"] < best["use"] * 0.999:
                best = r
            pts = r.pop("pts")
            if len(pts) == 0 or r["use"] == 0:
                break
            gone[pts] = True
        if best is None:
            return dict(use=np.inf, part=None, mode="not held", rub={},
                        first=np.inf)
        return dict(best, use=max(best["use"], first["use"] / BEYOND),
                    first=first["use"], first_part=first["part"])

    def table(self, plastic):
        """Load case -> what it holds alone (N or N mm) and where it gives
        way."""
        out = {}
        for k, (F, M) in c.cases(self.joint).items():
            unit = 1.0 if np.any(F) else 10.0
            r = self.under(F * unit, M * unit, plastic)
            out[k] = dict(r, holds=0.0 if np.isinf(r["use"])
                          else unit / r["use"],
                          first=0.0 if np.isinf(r["first"])
                          else unit / r["first"])
        return out
