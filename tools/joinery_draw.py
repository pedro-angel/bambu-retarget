"""Drawings of a joint, as SVG: what is seen is computed, not sketched.

A flat face is hidden exactly where the solid on the viewer's side of its
plane covers it, so every visible region is a boolean of plans and the
drawing is the same on every run. The sheet: the joint closed, taken apart,
three views with hidden edges dashed and the main sizes, and each part as it
lies on the plate.
"""
from html import escape

import numpy as np
from manifold3d import CrossSection, Manifold, OpType

import joinery_core as c

MEMBERS = [(222, 184, 135), (143, 178, 205), (168, 198, 142),
           (214, 170, 190), (201, 199, 128), (176, 166, 205)]
KEY = (205, 112, 92)
ISO = np.array([-1.0, -1.35, 1.0])          # from where the solid is seen
INK = "#2b2b2b"


def view(towards, up=c.Z):
    """Rows: right, up, towards the viewer."""
    n = np.asarray(towards, float) / np.linalg.norm(towards)
    r = np.cross(up, n)
    r /= np.linalg.norm(r)
    return np.array([r, np.cross(n, r), n])


VIEWS = {"front": view(-c.Y), "top": np.eye(3), "side": view(c.X)}


def is_key(part):
    return part.end is None and part.held is not None


def colours(joint):
    """Members in order of name, keys in red."""
    names = sorted(p.name for p in joint.parts if not is_key(p))
    return {p.name: MEMBERS[names.index(p.name) % len(MEMBERS)]
            if not is_key(p) else KEY for p in joint.parts}


def _shade(base, n):
    base = np.array(base, float)
    light = np.array([-0.35, 0.55, 0.76])
    k = 0.62 + 0.45 * max(0.0, float(n @ light))
    return "#%02x%02x%02x" % tuple(np.clip(base * k, 0, 255).astype(int))


def _smooth(fac):
    """Facets that meet at less than 20 degrees belong together: a rounded
    corner is drawn without lines inside it."""
    n = np.array([f[0] for f in fac])
    pts = [set(map(tuple, np.round(f[2].reshape(-1, 3), 3))) for f in fac]
    own = list(range(len(fac)))

    def root(i):
        while own[i] != i:
            i = own[i]
        return i
    for i, j in np.argwhere(np.triu(n @ n.T > np.cos(np.radians(20)), 1)):
        if len(pts[i] & pts[j]) > 1:
            own[root(j)] = root(i)
    return [root(i) for i in range(len(fac))]


def scene(solids, R):
    """[(part, normal, visible region, group)] and the outlines of every
    face, also of the hidden ones, seen along R."""
    turned = {k: c._apply(s, R) for k, s in solids.items()}
    all_ = Manifold.batch_boolean(list(turned.values()), OpType.Add)
    seen, edges = [], []
    for k, s in turned.items():
        fac = c.facets(s)
        grp = _smooth(fac)
        flat = {}
        for (n, d, tri), g in zip(fac, grp):
            if abs(n[2]) < 1e-4:
                continue
            t = tri[..., :2] if n[2] > 0 else tri[:, ::-1, :2]
            plan = CrossSection(list(t))
            flat.setdefault((g, n[2] > 0), []).append(plan)
            if n[2] > 0:
                vis = plan - all_.trim_by_plane(tuple(n), d + 2e-3).project()
                vis = vis.offset(-0.004).offset(0.004)
                if vis.area() > 1e-3:
                    seen.append((k, n, vis, (k, g)))
        edges += [CrossSection.batch_boolean(v, OpType.Add)
                  for v in flat.values()]
    return seen, edges


class Sheet:
    def __init__(self):
        self.out, self.w, self.h = [], 0.0, 0.0

    def path(self, plan, at, k, **style):
        d = []
        for p in plan.to_polygons():
            q = np.round(np.asarray(p) * [k, -k] + at, 1)
            d.append("M" + "L".join(f"{x:g} {y:g}" for x, y in q) + "Z")
        if d:
            s = "".join(f' {a.replace("_", "-")}="{v}"'
                        for a, v in style.items())
            self.out.append(f'<path d="{"".join(d)}"{s}/>')

    def line(self, p, q, **style):
        s = "".join(f' {a.replace("_", "-")}="{v}"' for a, v in style.items())
        self.out.append(f'<path d="M{p[0]:.1f} {p[1]:.1f}L{q[0]:.1f} '
                        f'{q[1]:.1f}" fill="none"{s}/>')

    def text(self, x, y, s, size=11, anchor="start", turn=None, bold=False,
             ink=INK):
        t = f' transform="rotate({turn} {x:.1f} {y:.1f})"' if turn else ""
        t += ' font-weight="600"' if bold else ""
        self.out.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{ink}" '
            f'text-anchor="{anchor}"{t}>{escape(s)}</text>')

    def svg(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 '
                f'{self.w:.0f} {self.h:.0f}" font-family="Helvetica, Arial, '
                f'Noto Sans CJK JP, sans-serif"><rect width="100%" '
                f'height="100%" fill="#fff"/>\n' + "\n".join(self.out)
                + "\n</svg>\n")


def bounds(solids, R):
    p = np.vstack([c.triangles(c._apply(s, R)).reshape(-1, 3)
                   for s in solids.values()])
    return p[:, :2].min(0), p[:, :2].max(0)


def draw(sheet, solids, R, at, k, tint, hidden=False):
    """Draw at `at` (sheet position of the scene's origin), k units per mm."""
    seen, edges = scene(solids, R)
    groups = {}
    for part, n, vis, g in seen:
        col = _shade(tint[part], n)
        sheet.path(vis, at, k, fill=col, stroke=col, stroke_width=0.6)
        groups.setdefault(g, []).append(vis)
    if hidden:
        for e in edges:
            sheet.path(e, at, k, fill="none", stroke="#555",
                       stroke_width=0.7, stroke_dasharray="4 3")
    for v in groups.values():
        sheet.path(CrossSection.batch_boolean(v, OpType.Add)
                   .offset(0.01).offset(-0.01), at, k, fill="none",
                   stroke=INK, stroke_width=1.2, stroke_linejoin="round")


def exploded(joint, solids):
    """The parts moved out along their way."""
    where = {k: s for k, s in solids.items()}

    def clash(a, b):
        p, q = (np.array(where[k].bounding_box()) for k in (a, b))
        return np.all(p[:3] < q[3:]) and np.all(q[:3] < p[3:])
    way = {}
    for names, path in joint.apart:
        for k in names:
            way[k] = way.get(k, 0) + np.sum(np.asarray(path, float), 0)
    done = [k for k in joint.names if k not in way]
    for names, _ in joint.apart[::-1]:
        for k in names:
            if k in done:
                continue
            for f in np.arange(1, 4.1, 0.25):
                where[k] = solids[k].translate(way[k] * f)
                if not any(clash(k, q) for q in done):
                    break
            done.append(k)
    return where


def _place(dim):
    """Which view shows a size: heights in the front view, the rest from
    above, unless the joint says so."""
    if len(dim) > 3:
        return dim[3]
    p, q = np.asarray(dim[1], float), np.asarray(dim[2], float)
    return "front" if abs((q - p)[2]) > 1e-6 else "top"


def dimensions(sheet, dims, R, at, k, lo, hi):
    """Dimension lines, stacked outside the view. Returns room used on the
    right and above."""
    used = {"h": [], "v": []}
    for label, p, q, *_ in dims:
        a, b = ((R @ np.asarray(v, float))[:2] * [k, -k] + at
                for v in (p, q))
        size = float(np.linalg.norm(np.asarray(q, float) - p))
        flat = abs(a[0] - b[0]) >= abs(a[1] - b[1])
        way = "h" if flat else "v"
        i = 0 if flat else 1
        s, e = sorted((a[i], b[i]))
        text = f"{label} {size:.4g}"
        half = max((e - s) / 2, 3.1 * len(text)) + 5
        mid = (s + e) / 2
        lane = next(n for n in range(99) if all(
            abs(mid - m) >= half + g for m, g, l in used[way] if l == n))
        used[way].append((mid, half, lane))
        st = dict(stroke="#0b5cad", stroke_width=0.8)
        if flat:
            y = at[1] - hi[1] * k - 14 - 17 * lane
            for v in (a, b):
                sheet.line((v[0], v[1]), (v[0], y - 3), stroke="#0b5cad",
                           stroke_width=0.4)
            sheet.line((s, y), (e, y), **st)
            for x in (s, e):
                sheet.line((x - 2.5, y + 2.5), (x + 2.5, y - 2.5), **st)
            sheet.text(mid, y - 3, text, 10, "middle", ink="#0b5cad")
        else:
            x = at[0] + hi[0] * k + 14 + 17 * lane
            for v in (a, b):
                sheet.line((v[0], v[1]), (x + 3, v[1]), stroke="#0b5cad",
                           stroke_width=0.4)
            sheet.line((x, s), (x, e), **st)
            for y in (s, e):
                sheet.line((x - 2.5, y + 2.5), (x + 2.5, y - 2.5), **st)
            sheet.text(x - 3, mid, text, 10, "middle", -90, ink="#0b5cad")


def lanes(dims, name):
    return sum(1 for d in dims if _place(d) == name)


WORDS = {(1, 0, 0): "towards +x", (-1, 0, 0): "towards -x",
         (0, 1, 0): "towards +y", (0, -1, 0): "towards -y",
         (0, 0, 1): "up, +z", (0, 0, -1): "down, -z"}


def order(joint):
    """Assembly in words, first step first."""
    still = next(k for k in joint.names
                 if not any(k in names for names, _ in joint.apart))
    out = [f"{still} stays"]
    for names, path in joint.apart[::-1]:
        legs = []
        for leg in path[::-1]:
            leg = -np.asarray(leg, float)
            size = np.linalg.norm(leg)
            word = WORDS.get(tuple(int(round(v)) for v in leg / size),
                             str(np.round(leg / size, 2).tolist()))
            legs.append(word)
        out.append(f"{' and '.join(names)} "
                   f"{'move' if len(names) > 1 else 'moves'} "
                   f"{', then '.join(legs)}")
    return out


def blueprint(joint, solids, title, lines=()):
    """The sheet as SVG text. `solids`: the parts with play or without."""
    nominal = {p.name: p.solid for p in joint.parts}
    tint = colours(joint)
    sh = Sheet()
    margin, width = 24, 1000
    iso = view(ISO)
    sh.text(margin, 38, title, 20, bold=True)
    y = 62
    # 1. closed and apart
    apart = exploded(joint, nominal)
    b0, b1 = bounds(nominal, iso), bounds(apart, iso)
    s0, s1 = b0[1] - b0[0], b1[1] - b1[0]
    k = min((width - 3 * margin) / (s0[0] + s1[0]), 400 / max(s0[1], s1[1]))
    high = max(s0[1], s1[1]) * k
    x = margin
    for solid, (lo, hi), name in ((nominal, b0, "closed"),
                                  (apart, b1, "taken apart")):
        sh.text(x, y, name, 12, ink="#666")
        at = np.array([x - lo[0] * k,
                       y + 12 + (high + (hi - lo)[1] * k) / 2 + lo[1] * k])
        draw(sh, solid, iso, at, k, tint)
        x += (hi - lo)[0] * k + margin
    # the axes, small, in the corner at the top right
    for a, n in ((c.X, "x"), (c.Y, "y"), (c.Z, "z")):
        o = np.array([width - 62, 58])
        t = o + (iso @ a)[:2] * [30, -30]
        sh.line(o, t, stroke=INK, stroke_width=1.4)
        e = o + (iso @ a)[:2] * [40, -40]
        sh.text(e[0], e[1] + 4, n, 13, "middle", bold=True)
    y += high + 44
    # 2. three views
    box = {n: bounds(nominal, R) for n, R in VIEWS.items()}
    size = {n: hi - lo for n, (lo, hi) in box.items()}
    room = {n: 17 * lanes(joint.dims, n) + 22 for n in VIEWS}
    k = min((width - 2 * margin - sum(room.values()))
            / sum(s[0] for s in size.values()),
            260 / max(s[1] for s in size.values()))
    high = max(size[n][1] * k + room[n] for n in VIEWS)
    x = margin
    for n, R in VIEWS.items():
        lo, hi = box[n]
        sh.text(x, y, {"front": "front (x, z)",
                       "top": "above (x, y)",
                       "side": "end (y, z)"}[n], 12, ink="#666")
        at = np.array([x - lo[0] * k, y + 14 + high + lo[1] * k])
        draw(sh, nominal, R, at, k, tint, hidden=True)
        dimensions(sh, [d for d in joint.dims if _place(d) == n], R, at, k,
                   lo, hi)
        x += max(size[n][0] * k + room[n], 80)
    y += high + 46
    # 3. on the plate
    lying = {p.name: c.on_plate(solids[p.name], p.up) for p in joint.parts}
    bb = {n: bounds({n: s}, iso) for n, s in lying.items()}
    k = min((width - margin * (len(bb) + 1))
            / sum((hi - lo)[0] for lo, hi in bb.values()),
            230 / max((hi - lo)[1] for lo, hi in bb.values()))
    high = max((hi - lo)[1] for lo, hi in bb.values()) * k
    x = margin
    sh.text(x, y, "as printed, no supports", 12, ink="#666")
    for n, (lo, hi) in bb.items():
        draw(sh, {n: lying[n]}, iso,
             np.array([x - lo[0] * k, y + 12 + high + lo[1] * k]), k,
             tint)
        sh.text(x + (hi - lo)[0] * k / 2, y + high + 28, n, 13, "middle",
                bold=True)
        x += (hi - lo)[0] * k + margin
    y += high + 54
    for s in lines:
        sh.text(margin, y, s, 13)
        y += 19
    sh.w, sh.h = width, y + 6
    return sh.svg()


def overview(items, columns=4, cell=240):
    """All joints taken apart on one sheet. items: [(name, kanji, joint)]."""
    sh = Sheet()
    iso = view(ISO)
    for i, (name, kanji, joint) in enumerate(items):
        x, y = (i % columns) * cell, (i // columns) * (cell + 26)
        apart = exploded(joint, {p.name: p.solid for p in joint.parts})
        lo, hi = bounds(apart, iso)
        k = (cell - 34) / max(hi - lo)
        mid = (lo + hi) / 2
        draw(sh, apart, iso, np.array([x + cell / 2 - mid[0] * k,
                                       y + cell / 2 + mid[1] * k]), k,
             colours(joint))
        sh.text(x + cell / 2, y + cell + 8, f"{kanji}  {name}", 12, "middle")
    sh.w = columns * cell
    sh.h = -(-len(items) // columns) * (cell + 26)
    return sh.svg()
