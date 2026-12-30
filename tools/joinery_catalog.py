"""The joints: each function builds one from its dimensions.

Every function returns a `Joint` whose parts touch without play; the play,
the checks, the strength and the drawing come from the other modules. The
frame is the same for each kind:

* splice: member `a` on -x, member `b` on +x, width along y,
  height along z, joint around x = 0;
* corner, tee, cross, lattice: see each function.

`w`, `h` (width, height) or `t` (board thickness) are the sizes of the
wood; every other default follows from them, so a joint scales by giving
only those. A default marked "tuned" was chosen with the strength
calculator for printed plastic, not taken from the wood tradition;
references/sources.md in the skill has where the proportions come from.

Shapes are drawn so that parts print without supports as `up` says.
"""
import inspect

import numpy as np
from manifold3d import Manifold

from joinery_core import Joint, Part, X, Y, Z, box, polygon, prism, soften

JOINTS = {}


def joint(japanese, english, kind, use, holds, free, source):
    """Register a joint. `japanese`: its name in Japanese, in Latin letters;
    commands accept it too. `holds`: load cases the shape alone holds; the
    tests compare it with what the geometry says."""
    def register(f):
        name = f.__name__.replace("_", "-")
        JOINTS[name] = dict(name=name, japanese=japanese, english=english,
                            kind=kind, use=use, holds=set(holds.split(", ")),
                            free=free, source=source, build=f)
        return f
    return register


ALL = ("pull, push, up, down, side+, side-, bend down, bend up, bend side+, "
       "bend side-, twist+, twist-")


def key(name):
    """The joint's own name, from that or from the Japanese one."""
    for n, j in JOINTS.items():
        if name in (n, j["japanese"]):
            return n
    return name


def label(name):
    return name.replace("-", " ").capitalize()


def title(name):
    english = JOINTS[name]["english"]
    if english == name.replace("-", " "):
        return label(name)
    return f"{label(name)}: {english}"


def build(name, **given):
    if name not in JOINTS:
        raise KeyError(f"no joint '{name}'; there are: {', '.join(JOINTS)}")
    f = JOINTS[name]["build"]
    known = inspect.signature(f).parameters
    wrong = set(given) - set(known)
    if wrong:
        raise KeyError(f"{name} has no {', '.join(sorted(wrong))}; it has: "
                       f"{', '.join(known)}")
    return f(**given)


def need(ok, message):
    if not ok:
        raise ValueError(message)


def _tail(points, w, r, sign=1):
    """Plan of a tongue growing out of the face x = 0 towards sign * x, its
    corners rounded, the root ones too."""
    top = [(x, y) for x, y in points]
    body = polygon([(-20 * r - 5, -5 * w), (0, -5 * w), (0, 5 * w),
                    (-20 * r - 5, 5 * w)])
    s = soften(body + polygon(top + [(-1, top[-1][1]), (-1, top[0][1])]), r)
    s = s ^ polygon([(-1, -w / 2), (10 * w, -w / 2), (10 * w, w / 2),
                     (-1, w / 2)])
    return s if sign > 0 else s.mirror((1, 0))


def _octagon(cx, cy, d):
    a = np.radians(22.5 + 45 * np.arange(8))
    r = d / 2 / np.cos(np.radians(22.5))
    return [(cx + r * np.cos(v), cy + r * np.sin(v)) for v in a]


# ---------- splices: end to end ----------

def _dovetail_plan(w, neck, head, length, r):
    need(0 < neck < head < w, "need 0 < neck < head < w")
    return _tail([(0, -neck / 2), (length, -head / 2), (length, head / 2),
                  (0, neck / 2)], w, r)


@joint("ari-tsugi", "dovetail splice", "splice",
       "Two bars or plates end to end, dropped in from above. The simplest.",
       "pull, push, side+, side-, bend side+, bend side-, bend down, "
       "bend up, twist+, twist-",
       "Lifts out along z, both ways: only friction holds it there.",
       "denmoku-198")
def dovetail_splice(w=30.0, h=20.0, neck=None, head=None, length=None, r=1.0,
                    stub=None):
    neck = neck or 0.26 * w                                   # tuned
    head = head or 0.48 * w
    length = length or 0.22 * w
    stub = stub or w
    plan = _dovetail_plan(w, neck, head, length, r)
    a = box(-stub, 0, -w / 2, w / 2, 0, h) + prism(plan, 0, h)
    b = box(0, stub + length, -w / 2, w / 2, 0, h) - a
    return Joint([Part("a", a, Z, end=-X), Part("b", b, Z, end=X)],
                 "a", "b", X, Z, [(["b"], [(0, 0, h + 5)])],
                 section=(w, h),
                 dims=[("neck", (0, -neck / 2, h), (0, neck / 2, h)),
                       ("head", (length, -head / 2, h),
                        (length, head / 2, h)),
                       ("length", (0, head / 2, h), (length, head / 2, h))])


def _gooseneck_plan(w, neck, head, tip, neck_l, head_l, r):
    need(0 < neck < tip <= head < w, "need 0 < neck < tip <= head < w")
    a, b = neck_l, neck_l + head_l
    return _tail([(0, -neck / 2), (a, -neck / 2), (a, -head / 2),
                  (b, -tip / 2), (b, tip / 2), (a, head / 2), (a, neck / 2),
                  (0, neck / 2)], w, r)


def _gooseneck_dims(w, neck, head, tip, neck_l, head_l):
    return dict(neck=neck or 0.36 * w, head=head or 0.56 * w,  # tuned
                tip=tip or 0.46 * w, neck_l=neck_l or 0.18 * w,
                head_l=head_l or 0.22 * w)


def _gooseneck_labels(d, z):
    a, b = d["neck_l"], d["neck_l"] + d["head_l"]
    return [("neck", (a / 2, -d["neck"] / 2, z), (a / 2, d["neck"] / 2, z)),
            ("head", (a, -d["head"] / 2, z), (a, d["head"] / 2, z)),
            ("tip", (b, -d["tip"] / 2, z), (b, d["tip"] / 2, z)),
            ("neck_l", (0, d["head"] / 2, z), (a, d["head"] / 2, z)),
            ("head_l", (a, d["head"] / 2, z), (b, d["head"] / 2, z))]


@joint("kama-tsugi", "gooseneck splice", "splice",
       "Two bars end to end where the pull is the main load.",
       "pull, push, side+, side-, bend side+, bend side-, bend down, "
       "bend up, twist+, twist-",
       "Lifts out along z, both ways: only friction holds it there.",
       "bigsand; seike; diy-ie")
def gooseneck_splice(w=30.0, h=20.0, neck=None, head=None, tip=None,
                     neck_l=None, head_l=None, r=1.0, stub=None):
    d = _gooseneck_dims(w, neck, head, tip, neck_l, head_l)
    stub = stub or w
    n = d["neck_l"] + d["head_l"]
    a = box(-stub, 0, -w / 2, w / 2, 0, h) \
        + prism(_gooseneck_plan(w, r=r, **d), 0, h)
    b = box(0, stub + n, -w / 2, w / 2, 0, h) - a
    return Joint([Part("a", a, Z, end=-X), Part("b", b, Z, end=X)],
                 "a", "b", X, Z, [(["b"], [(0, 0, h + 5)])], section=(w, h),
                 dims=_gooseneck_labels(d, h))


def _seated(plan, n, w, h, seat, stub, labels):
    """Koshikake: the tongue in the upper half, the other member's seat
    under it. `a` is on top."""
    a = box(-stub, -seat, -w / 2, w / 2, 0, h) \
        + box(-seat - 1, 0, -w / 2, w / 2, h / 2, h) + prism(plan, h / 2, h)
    b = box(-seat, stub + n, -w / 2, w / 2, 0, h) - a
    return Joint([Part("a", a, -Z, end=-X), Part("b", b, Z, end=X)],
                 "a", "b", X, Z, [(["a"], [(0, 0, h + 5)])], section=(w, h),
                 dims=labels + [("seat", (-seat, -w / 2, h / 2),
                                 (0, -w / 2, h / 2))],
                 note="`a` lies on the seat of `b`: put the support under b, "
                      "so that the weight closes the joint")


@joint("koshikake-ari-tsugi", "seated dovetail splice", "splice",
       "Bars end to end that also carry weight across the joint: b's seat "
       "holds a up.",
       "pull, push, up, side+, side-, bend side+, bend side-, bend down, "
       "bend up, twist+, twist-",
       "Lifts out along z one way.", "denmoku-198; diy-ie")
def seated_dovetail_splice(w=30.0, h=20.0, neck=None, head=None, length=None,
                           seat=None, r=1.0, stub=None):
    neck = neck or 0.26 * w                                   # tuned
    head = head or 0.48 * w
    length = length or 0.22 * w
    seat = seat or h / 2
    return _seated(_dovetail_plan(w, neck, head, length, r), length, w, h,
                   seat,
                   stub or w + seat,
                   [("neck", (0, -neck / 2, h), (0, neck / 2, h)),
                    ("head", (length, -head / 2, h), (length, head / 2, h)),
                    ("length", (0, head / 2, h), (length, head / 2, h))])


@joint("koshikake-kama-tsugi", "seated gooseneck splice", "splice",
       "As the gooseneck, and b's seat holds a up.",
       "pull, push, up, side+, side-, bend side+, bend side-, bend down, "
       "bend up, twist+, twist-",
       "Lifts out along z one way.", "diy-ie; bigsand")
def seated_gooseneck_splice(w=30.0, h=20.0, neck=None, head=None, tip=None,
                            neck_l=None, head_l=None, seat=None, r=1.0,
                            stub=None):
    d = _gooseneck_dims(w, neck, head, tip, neck_l, head_l)
    seat = seat or h / 2
    return _seated(_gooseneck_plan(w, r=r, **d), d["neck_l"] + d["head_l"],
                   w, h, seat, stub or w + seat, _gooseneck_labels(d, h))


@joint("sao-shachi-tsugi", "tongue splice with draw keys", "splice",
       "Bars end to end that slide straight together and come apart again; "
       "two tapered keys pull the shoulders tight.",
       ALL, "Nothing while the keys stay; the keys come out along z.",
       "marusei; kyomachiya")
def keyed_tongue_splice(w=30.0, h=20.0, tongue=None, tongue_h=None,
                        length=None, key=None, key_w=None, behind=None,
                        taper=0.05, play=0.10, stub=None):
    tongue = tongue or 0.54 * w                    # at the top; tuned
    tongue_h = tongue_h or 0.70 * h
    key = key or 0.32 * w                                     # along x
    key_w = key_w or 0.20 * w                                 # along y
    behind = behind or 0.24 * w          # tongue left beyond the key
    length = length or key + 2 * behind
    stub = stub or w
    foot = tongue - 0.08 * w            # wider above: b cannot lift
    need(tongue + key_w < 0.9 * w, "tongue + key_w leave no wall in b")
    need(foot > key_w, "the keys cut the tongue in two")
    a = box(-stub, 0, -w / 2, w / 2, 0, h) + prism(
        [(-foot / 2, 0), (foot / 2, 0), (tongue / 2, tongue_h),
         (-tongue / 2, tongue_h)], -1, length, "x")
    sink = 2 * play / taper              # a key tightens this much deeper
    x0 = length - behind - key
    keys = []
    for s in (1, -1):
        y0, y1 = sorted((s * (tongue - key_w) / 2, s * (tongue + key_w) / 2))
        lo = key - taper * (h / 2 - sink)
        hi = key + taper * (h / 2 + sink)
        keys.append(prism([(x0, sink), (x0 + lo, sink),
                           (x0 + hi, h + sink), (x0, h + sink)],
                          y0, y1, "y"))
    b = box(0, stub + length, -w / 2, w / 2, 0, h) - a
    # the slots run through, so that the keys can sink and be pushed out
    slots = [prism([(x0, -1), (x0 + key - taper * (h / 2 + 1), -1),
                    (x0 + key + taper * (h / 2 + 1), h + 1), (x0, h + 1)],
                   *sorted((s * (tongue - key_w) / 2,
                            s * (tongue + key_w) / 2)), "y")
             for s in (1, -1)]
    body = a
    a = a - slots[0] - slots[1]
    b = b - slots[0] - slots[1]
    ks = [Part(f"key{i + 1}", k, Y, held=Z) for i, k in enumerate(keys)]
    return Joint(ks + [Part("a", a, Z, end=-X, body=body),
                       Part("b", b, -Z, end=X)],
                 "a", "b", X, Z,
                 [(["key1"], [(0, 0, h + 5)]), (["key2"], [(0, 0, h + 5)]),
                  (["b"], [(length + 5, 0, 0)])], section=(w, h),
                 dims=[("tongue", (0, -tongue / 2, tongue_h),
                        (0, tongue / 2, tongue_h)),
                       ("length", (0, 0, tongue_h), (length, 0, tongue_h)),
                       ("key", (x0, tongue / 2, h), (x0 + key, tongue / 2, h)),
                       ("behind", (x0 + key, 0, h), (length, 0, h))],
                 proud={"key1": sink, "key2": sink},
                 note="keys from above, thin end first, the sloping side away "
                      f"from a. They start {sink:.1f} mm proud and tighten as "
                      "they go down to flush; push them out from below")


def _scarf(w, length, step, nose, gap, stub):
    """Plan of a tabled scarf: the member below the zigzag, x from -length/2
    to length/2. Turned half a turn about z it is the other member. `gap`:
    room for a key between the two steps. `nose`: the tongues at the ends,
    in the lower half (keyed) or the whole height (pinned)."""
    e, c, g = step / 2, length / 2, gap / 2
    plan = polygon([(-c - stub, -w / 2), (c, -w / 2), (c, -e), (g, e),
                    (g, -e), (-g, -e), (-c, e), (-c, w / 2),
                    (-c - stub, w / 2)])
    # tongue on the tip of the member, next to the scarf face
    t = (w / 2 - e) * 0.45
    tip = polygon([(c - 1, -e - t), (c + nose, -e - t), (c + nose, -e),
                   (c - 1, -e)])
    return plan, tip


def _scarf_pair(w, h, length, step, nose, gap, lip, stub):
    plan, tip = _scarf(w, length, step, nose, gap, stub)
    cut = box(-length / 2 - stub, length, -w / 2, w / 2, 0, h)
    a = prism(plan, 0, h) ^ cut
    a = a - prism(tip.rotate(180), -1, lip) + prism(tip, 0, lip)
    return a, a.rotate((0, 0, 180))


@joint("okkake-daisen-tsugi", "tabled scarf with pins", "splice",
       "The strong long splice for bars: dropped together from above, then "
       "two pins across.",
       ALL, "Nothing while the pins stay; without them it lifts out along z.",
       "denmoku-195; tenkaizulab-okkake; rinsan")
def pinned_scarf(w=30.0, h=30.0, length=None, step=None, nose=None, pin=None,
                 stub=None):
    length = length or 2.5 * w
    step = step or 0.16 * w                                   # tuned
    nose = nose or 0.10 * w
    pin = pin or 0.25 * w
    stub = stub or w
    a, b = _scarf_pair(w, h, length, step, nose, 0, h, stub)
    pins = [Part(f"pin{i + 1}",
                 prism(_octagon(s * length / 4, h / 2, pin), -w / 2, w / 2,
                       "y"), X, held=Y)
            for i, s in enumerate((-1, 1))]
    body = a
    a = a - pins[0].solid - pins[1].solid
    b = b - pins[0].solid - pins[1].solid
    return Joint(pins + [Part("a", a, Z, end=-X, body=body),
                         Part("b", b, Z, end=X)],
                 "a", "b", X, Z,
                 [(["pin1"], [(0, w + 5, 0)]), (["pin2"], [(0, w + 5, 0)]),
                  (["b"], [(0, 0, h + 5)])], section=(w, h),
                 dims=[("length", (-length / 2, -w / 2, h),
                        (length / 2, -w / 2, h)),
                       ("step", (0, -step / 2, h), (0, step / 2, h)),
                       ("nose", (length / 2, -w / 4, h),
                        (length / 2 + nose, -w / 4, h)),
                       ("pin", (length / 4, -w / 2, h / 2 - pin / 2),
                        (length / 4, -w / 2, h / 2 + pin / 2))])


@joint("kanawa-tsugi", "tabled scarf with a centre key", "splice",
       "Two equal halves that one key locks in every direction, and that "
       "come apart when it is pushed out.",
       ALL, "Nothing while the key stays; the key comes out along z.",
       "tenkaizulab-kanawa; denmoku-194; kirakunat")
def keyed_scarf(w=30.0, h=30.0, length=None, step=None, nose=None, key=None,
                stub=None):
    length = length or 3.0 * w
    step = step or 0.16 * w                                   # tuned
    key = key or 0.26 * w
    nose = nose or 0.14 * w
    stub = stub or w
    need(nose < key, "nose must be shorter than key, or it does not go in")
    lip = h / 2
    a, b = _scarf_pair(w, h, length, step, nose, key, lip, stub)
    k = box(-key / 2, key / 2, -step / 2, step / 2, 0, h)
    return Joint([Part("key", k, Y, held=Z), Part("a", a, Z, end=-X),
                  Part("b", b, Z, end=X)],
                 "a", "b", X, Z,
                 [(["key"], [(0, 0, h + 5)]),
                  (["b"], [(key, 0, 0), (0, w + 5, 0)])], section=(w, h),
                 dims=[("length", (-length / 2, -w / 2, h),
                        (length / 2, -w / 2, h)),
                       ("step", (key / 2, -step / 2, h),
                        (key / 2, step / 2, h)),
                       ("key", (-key / 2, step / 2, h),
                        (key / 2, step / 2, h)),
                       ("nose", (length / 2, -w / 4, h / 2),
                        (length / 2 + nose, -w / 4, h / 2))])


@joint("chigiri", "butterfly key", "splice",
       "Two boards edge to edge or end to end, held by a loose key from "
       "above; also closes a crack.",
       "pull, push, up, side+, side-, bend side+, bend side-, bend down, "
       "bend up, twist+, twist-",
       "The key lifts out along z; the boards can shift up and down.",
       "sf-terra; kagu-diy")
def butterfly_key(w=40.0, h=10.0, neck=None, head=None, length=None,
                  depth=None, r=0.8, stub=None):
    neck = neck or 0.42 * w                                   # tuned
    head = head or 0.72 * w
    length = length or 0.90 * w
    depth = depth or 0.6 * h
    stub = stub or length / 2 + 0.4 * w
    c = length / 2
    plan = soften(polygon([(-c, -head / 2), (0, -neck / 2), (c, -head / 2),
                           (c, head / 2), (0, neck / 2), (-c, head / 2)]), r)
    k = prism(plan, h - depth, h)
    a = box(-stub, 0, -w / 2, w / 2, 0, h) - k
    b = box(0, stub, -w / 2, w / 2, 0, h) - k
    return Joint([Part("key", k, Z, held=Z), Part("a", a, Z, end=-X),
                  Part("b", b, Z, end=X)], "a", "b", X, Z,
                 [(["key"], [(0, 0, h + 5)]), (["b"], [(length, 0, 0)])],
                 section=(w, h),
                 dims=[("neck", (0, -neck / 2, h), (0, neck / 2, h)),
                       ("head", (c, -head / 2, h), (c, head / 2, h)),
                       ("length", (-c, head / 2, h), (c, head / 2, h)),
                       ("depth", (0, -w / 2, h - depth), (0, -w / 2, h))])


# ---------- tees and crosses ----------

@joint("suitsuki-zan", "sliding dovetail batten", "tee",
       "A rib or foot across a board that keeps it flat, or a shelf in an "
       "upright. a: the board, lying in x-y; b: the batten, along y.",
       "pull, push, side+, side-, bend down, bend up, bend side+, "
       "bend side-, twist+, twist-, down",
       "Slides out along y, one way because of the taper.",
       "haburikobo-21; kagusi")
def sliding_dovetail(w=60.0, t=10.0, batten=14.0, batten_h=12.0, depth=None,
                     neck=None, flare=None, taper=0.01, stub=None):
    depth = depth or 0.45 * t
    neck = neck or 0.6 * batten
    flare = flare or 0.4 * depth                              # per side
    stub = stub or 1.2 * batten
    need(neck + 2 * flare < batten, "the tail is wider than the batten")

    def tail(over=0.0):
        ends = []
        for y in (-w / 2 - over, w / 2 + over):
            n = neck / 2 + taper * y
            ends += [(s * v, y, z) for s in (1, -1)
                     for v, z in ((n, 0), (n + flare, -depth))]
        return Manifold.hull_points(np.array(ends))
    b = box(-batten / 2, batten / 2, -w / 2, w / 2, 0, batten_h) + tail()
    a = box(-stub, stub, -w / 2, w / 2, -t, 0) - tail(1.0)
    return Joint([Part("b", b, -Z, end=Z, held=Y),
                  Part("a", a, Z, end=-X)],
                 "a", "b", Z, Y, [(["b"], [(0, w + 5, 0)])],
                 section=(batten, w),
                 dims=[("neck", (-neck / 2, w / 2, 0), (neck / 2, w / 2, 0)),
                       ("depth", (batten / 2, w / 2, -depth),
                        (batten / 2, w / 2, 0)),
                       ("batten", (-batten / 2, w / 2, batten_h),
                        (batten / 2, w / 2, batten_h))],
                 note="slide b in from the wide end; the taper stops it")


@joint("oire-ari-kake", "housed dovetail tee", "tee",
       "A cross bar dropped into the side of a rail, level with it. a: the "
       "rail, along y; b: the cross bar, on +x.",
       "pull, push, down, side+, side-, bend side+, bend side-, bend down, "
       "bend up, twist+, twist-",
       "Lifts out along z, upwards only.", "jsa-25-661; takumi")
def housed_dovetail(w=30.0, h=30.0, rail=None, neck=None, head=None,
                    length=None, housing=None, floor=None, r=1.0, stub=None):
    rail = rail or w
    neck = neck or 0.36 * w                                   # tuned
    head = head or 0.72 * w
    length = length or 0.38 * w
    housing = housing or w / 8
    floor = floor or 0.35 * h            # rail left under the tail
    stub = stub or w
    need(housing + length < 0.75 * rail, "the socket cuts the rail through")
    plan = _tail([(0, -neck / 2), (length, -head / 2), (length, head / 2),
                  (0, neck / 2)], w, r, -1).translate((-housing, 0))
    b = box(0, stub, -w / 2, w / 2, 0, h) \
        + box(-housing, 1, -w / 2, w / 2, floor, h) + prism(plan, floor, h)
    a = box(-rail, 0, -w / 2 - stub, w / 2 + stub / 2, 0, h) - b
    return Joint([Part("b", b, -Z, end=X), Part("a", a, Z, end=-Y)],
                 "a", "b", X, Z, [(["b"], [(0, 0, h + 5)])], section=(w, h),
                 dims=[("neck", (-housing, -neck / 2, h),
                        (-housing, neck / 2, h)),
                       ("head", (-housing - length, -head / 2, h),
                        (-housing - length, head / 2, h)),
                       ("housing", (-housing, w / 2, h), (0, w / 2, h)),
                       ("floor", (0, -w / 2, 0), (0, -w / 2, floor))])


@joint("sage-kama", "half-dovetail through rail with a wedge", "tee",
       "A rail through a post that a wedge locks in every direction and "
       "that comes apart again. a: the post, along z; b: the rail, on +x.",
       ALL, "Nothing while the wedge stays; it comes out along -x.",
       "shimoyama; green-arch")
def wedged_tenon(w=30.0, d=30.0, h=30.0, rail=None, tenon=None, drop=None,
                 taper=0.06, stub=None):
    """w, d: the post along y and x. h, rail: the rail's height and
    thickness; the whole thickness goes through the post."""
    rail = rail or 0.4 * w
    tenon = tenon or 0.48 * h                                 # tuned
    drop = drop or 0.14 * h
    stub = stub or w
    c = d / 2
    top = tenon + drop                  # of the mortise, at the rail's side
    lo = -(h - top) / 2
    b = box(c, c + stub, 0, rail, lo, lo + h) \
        + prism([(c + 1, 0), (c, 0), (-c, -drop), (-c, tenon),
                 (c + 1, tenon)], 0, rail, "y")
    # 1 mm short of the rail's shoulder, which would push it out
    wedge = prism([(c - 1, tenon), (c - 1, top + taper),
                   (-c, top + taper * d), (-c, tenon)], 0, rail, "y")
    hole = prism([(c, tenon), (c, top), (-c, top + taper * d), (-c, tenon)],
                 0, rail, "y")
    side = (w - rail) / 2
    a = box(-c, c, -side, rail + side, lo - stub, lo + h + stub / 2) \
        - hole - prism([(c, 0), (-c, -drop), (-c, tenon), (c, tenon)],
                        0, rail, "y")
    return Joint([Part("wedge", wedge, Y, held=-X, body=hole), Part("b", b, Y, end=X),
                  Part("a", a, Y, end=-Z)], "a", "b", X, Z,
                 [(["wedge"], [(-d - 5, 0, 0)]),
                  (["b"], [(0, 0, drop), (d + 5, 0, 0)])],
                 section=(rail, h),
                 dims=[("tenon", (c, rail, 0), (c, rail, tenon)),
                       ("drop", (-c, rail, -drop), (-c, rail, 0)),
                       ("wedge", (-c, rail, tenon),
                        (-c, rail, top + taper * d))],
                 note="put b in raised by `drop`, let it down, then the "
                      "wedge from the far side, thin end first")


@joint("komisen-hozo", "pinned tenon", "tee",
       "A rail in a post, held by a pin across. a: the post, along z; b: "
       "the rail, on +x.",
       ALL, "Nothing while the pin stays; it comes out along y.",
       "kyomachiya; denmoku-195")
def pinned_tenon(w=30.0, d=30.0, h=30.0, rail=None, tenon=None, pin=None,
                 depth=None, stub=None):
    rail = rail or 0.4 * w
    tenon = tenon or 0.7 * h                                 # tuned
    depth = depth or d                                        # through
    pin = pin or 0.3 * d
    stub = stub or w
    c = d / 2
    lo = -(h - tenon) / 2
    side = (w - rail) / 2
    p = prism(_octagon(c - 0.4 * depth, tenon / 2, pin), -side, rail + side,
              "y")
    t = box(c - depth, c + 1, 0, rail, 0, tenon)
    b = box(c, c + stub, 0, rail, lo, lo + h) + t - p
    a = box(-c, c, -side, rail + side, lo - stub, lo + h + stub / 2) - t - p
    return Joint([Part("pin", p, X, held=Y), Part("b", b, Y, end=X),
                  Part("a", a, Y, end=-Z)], "a", "b", X, Z,
                 [(["pin"], [(0, w + 5, 0)]), (["b"], [(depth + 5, 0, 0)])],
                 section=(rail, h),
                 dims=[("tenon", (c, rail, 0), (c, rail, tenon)),
                       ("depth", (c - depth, rail, 0), (c, rail, 0)),
                       ("pin", (c - 0.4 * depth, rail, tenon / 2 - pin / 2),
                        (c - 0.4 * depth, rail, tenon / 2 + pin / 2))])


@joint("ai-gaki", "cross lap", "cross",
       "Two bars crossing in one plane. a: along x; b: along y.",
       "pull, push, down, side+, side-, bend side+, bend side-, bend up, "
       "bend down, twist+, twist-",
       "Lifts out along z, upwards only.", "sf-terra; tenkaizulab-list")
def cross_lap(w=20.0, h=20.0, stub=None):
    stub = stub or 1.2 * w
    c = w / 2
    a = box(-c - stub, c + stub, -c, c, 0, h) \
        - box(-c, c, -c, c, h / 2, h + 1)
    b = box(-c, c, -c - stub, c + stub, 0, h) - a
    return Joint([Part("a", a, Z, end=-X), Part("b", b, -Z, end=Y)],
                 "a", "b", Y, Z, [(["b"], [(0, 0, h + 5)])], section=(w, h),
                 dims=[("half", (-c, -c, 0), (-c, -c, h / 2))])


@joint("mitsu-kude", "three-way lattice lap", "lattice",
       "Three strips crossing at 60 degrees in one plane: the node of "
       "lattices. a: 0, b: 60, c: 120 degrees.",
       "pull, push, down, side+, side-, bend side+, bend side-, bend up, "
       "bend down, twist+, twist-",
       "c lifts out along z, then b.", "ibaraki-14; moritatategu")
def lattice_lap(w=4.0, h=12.0, stub=None):
    stub = stub or 5 * w

    def strip(deg, z0, z1, over=0):
        return box(-stub - over, stub + over, -w / 2, w / 2, z0, z1) \
            .rotate((0, 0, deg))
    t = h / 3
    a = strip(0, 0, h) - strip(60, t, h + 1, 1) - strip(120, 2 * t, h + 1, 1)
    c = strip(120, 0, h) - strip(0, -1, 2 * t, 1) - strip(60, -1, 2 * t, 1)
    b = strip(60, 0, h) - strip(0, -1, t, 1) - strip(120, 2 * t, h + 1, 1)
    d60 = np.array([0.5, np.sqrt(0.75), 0])
    d120 = np.array([-0.5, np.sqrt(0.75), 0])
    return Joint([Part("a", a, Z, end=-X), Part("b", b, Z, end=d60),
                  Part("c", c, -Z, end=d120)], "a", "b", d60, Z,
                 [(["c"], [(0, 0, h + 5)]), (["b"], [(0, 0, h + 5)])],
                 section=(w, h),
                 dims=[("third", (w, -w / 2, 0), (w, -w / 2, t))],
                 note="`down` and the bends count on a and c being held at "
                      "their ends, as in a lattice")


# ---------- corners ----------
# Boards: a along -x, its outer face y = t; b along -y, its outer face
# x = t; the height of the box along z.

def _fingers(h, n):
    edges = np.linspace(0, h, n + 1)
    return list(zip(edges[:-1], edges[1:]))


@joint("ishidatami-gumi", "box joint", "corner",
       "The corner of a box or drawer with many straight fingers. "
       "`n` sets how many.",
       "push, up, down, side-, bend down, bend up, twist+, twist-",
       "Slides apart along x or y.", "asahi-net; fuchukagu")
def box_joint(t=8.0, h=60.0, n=None, stub=None):
    n = n or 2 * max(1, round(h / t / 2)) + 1
    need(n % 2, "n must be odd")
    stub = stub or 3 * t
    a = box(-stub, 0, 0, t, 0, h)
    b = box(0, t, -stub, 0, 0, h)
    for i, (z0, z1) in enumerate(_fingers(h, n)):
        c = box(-0.5, t, 0, t, z0, z1), box(0, t, -0.5, t, z0, z1)
        a, b = (a + c[0], b) if i % 2 == 0 else (a, b + c[1])
    return Joint([Part("a", a, -Y, end=-X), Part("b", b, -X, end=-Y)],
                 "a", "b", -Y, Z, [(["b"], [(t + 5, 0, 0)])], section=(t, h),
                 dims=[("finger", (t, t, 0), (t, t, h / n)),
                       ("t", (-stub, 0, h), (-stub, t, h))])


def _dovetails(h, n, slope, length, edge, axis_lo, axis_hi):
    """Solids of n tails; at mid length a tail is as wide as a pin."""
    pitch = (h - 2 * edge) / n
    f = slope * length
    root = pitch / 2 - f / 2                 # half a pitch at mid length
    need(root > 1.6, f"tails only {root:.1f} mm wide at the root: fewer (n) "
                     "or a smaller slope")
    out = None
    for i in range(n):
        c = edge + pitch * (i + 0.5)
        p = prism([(-0.5, c - root / 2), (0, c - root / 2),
                   (length, c - root / 2 - f), (length, c + root / 2 + f),
                   (0, c + root / 2), (-0.5, c + root / 2)],
                  axis_lo, axis_hi, "y")
        out = p if out is None else out + p
    return out, pitch, root


@joint("ari-gumi", "through dovetail", "corner",
       "The strong corner of a box or drawer. a has the tails: it is the "
       "side that gets pulled.",
       "pull, push, up, down, side+, bend down, bend up, bend side+, "
       "bend side-, twist+, twist-",
       "Slides apart one way, along y.", "haburikobo-33; kagusi")
def through_dovetail(t=8.0, h=60.0, n=None, slope=0.25, edge=None, stub=None):
    # a wide pin at each edge: a narrow one splits off first
    edge = 0.35 * t if edge is None else edge
    n = n or max(1, round((h - 2 * edge) / (2.2 * t)))
    stub = stub or 3 * t
    tails, pitch, root = _dovetails(h, n, slope, t, edge, 0, t)
    a = box(-stub, 0, 0, t, 0, h) + tails
    b = box(0, t, -stub, t, 0, h) - a
    return Joint([Part("a", a, -Y, end=-X), Part("b", b, -X, end=-Y)],
                 "b", "a", -X, Z, [(["a"], [(0, t + 5, 0)])], section=(t, h),
                 dims=[("pitch", (t, t, edge), (t, t, edge + pitch)),
                       ("edge", (0, t, 0), (0, t, edge)),
                       ("t", (-stub, 0, h), (-stub, t, h))])


@joint("kakushi-ari", "hidden mitred dovetail", "corner",
       "A box corner that shows only the mitre line. a has the tails.",
       "pull, push, up, down, side+, bend down, bend up, bend side+, "
       "bend side-, twist+, twist-",
       "Slides apart one way, along y.", "haburikobo-8; jaanus-3434")
def hidden_dovetail(t=8.0, h=60.0, n=None, slope=0.25, skin=None, edge=None,
                    stub=None):
    skin = skin or max(1.6, 0.22 * t)
    edge = edge or max(3.0, 0.4 * t)
    k = t - skin
    n = n or max(1, round((h - 2 * edge) / (2.4 * k)))
    stub = stub or 3 * t
    tails, pitch, root = _dovetails(h, n, slope, k, edge, 0, k)
    mitre = prism([(0, 0), (t, t), (0, t)], 0, h)
    core = box(0, k, 0, k, edge, h - edge)
    a = box(-stub, 0, 0, t, 0, h) + (mitre - core) + tails
    b = box(0, t, -stub, t, 0, h) - a
    return Joint([Part("a", a, -Y, end=-X), Part("b", b, -X, end=-Y)],
                 "b", "a", -X, Z, [(["a"], [(0, t + 5, 0)])], section=(t, h),
                 dims=[("pitch", (k, k, edge), (k, k, edge + pitch)),
                       ("skin", (-stub, k, h), (-stub, t, h)),
                       ("edge", (0, t, 0), (0, t, edge)),
                       ("t", (-stub, 0, 0), (-stub, t, 0))])


@joint("tome-aikaki", "mitred half lap with a pin", "corner",
       "The corner of a frame: a mitre on the face, a lap behind, a pin "
       "through both. a along -x, b along -y, face up.",
       "pull, push, side+, side-, bend side+, bend side-, twist+, twist-, "
       "bend down, bend up, down",
       "Lifts apart along z when the pin is out; the pin comes out along z.",
       "sf-terra; ichimura")
def mitred_lap(w=30.0, h=12.0, pin=None, pins=2, stub=None):
    pin = pin or 0.22 * w                                    # tuned
    stub = stub or 1.5 * w
    m = h / 2
    at = [(0.30 * w, 0.70 * w), (0.70 * w, 0.30 * w)][:pins]
    ps = [Part(f"pin{i + 1}", prism(_octagon(x, y, pin), 0, h), X, held=Z)
          for i, (x, y) in enumerate(at)]
    face = prism([(0, 0), (w, w), (0, w)], m, h)
    a = box(-stub, 0, 0, w, 0, h) + box(-0.5, w, 0, w, 0, m) + face
    b = box(0, w, -stub, w, 0, h) - a
    for p in ps:
        a, b = a - p.solid, b - p.solid
    return Joint(ps + [Part("a", a, Z, end=-X), Part("b", b, -Z, end=-Y)],
                 "a", "b", -Y, Z,
                 [([p.name], [(0, 0, h + 5)]) for p in ps]
                 + [(["b"], [(0, 0, h + 5)])], section=(w, h),
                 dims=[("w", (-stub, 0, h), (-stub, w, h)),
                       ("half", (-stub, 0, 0), (-stub, 0, m))])


@joint("sanpo-dome", "three-way mitre", "corner",
       "The corner of a cabinet or table frame: three bars, a mitre on every "
       "face, the tenon of the leg hidden inside. a: the leg, along -z; b: "
       "along -x; c: along -y.",
       "pull, push, down, side+, side-, bend side+, bend side-, bend down, "
       "bend up, twist+, twist-",
       "Lifts off the leg, b and c together or one after the other.",
       "koubou-yuh; diy-ie-18")
def three_way_mitre(w=30.0, skin=None, tenon=None, stub=None):
    skin = skin or max(2.0, 0.14 * w)
    stub = stub or 1.2 * w
    k = w - skin
    inner = k - skin
    tenon = tenon or 0.55 * inner
    c0 = skin + (inner - tenon) / 2
    # layers of the core: c's tongue under b's
    z0 = skin + 0.30 * inner
    zm = z0 + 0.35 * inner

    def corner(i):
        """The part of the cube nearest to face i: a mitre on two sides."""
        s = box(0, w, 0, w, 0, w)
        for j in range(3):
            if j != i:
                n = np.zeros(3)
                n[j], n[i] = 1, -1
                s = s.trim_by_plane(n, 0)
        return s
    post = box(c0, c0 + tenon, c0, c0 + tenon, 0, k)
    tb = box(0, k, skin, k, zm, k)
    tc = box(skin, k, 0, k, z0, zm)
    b_arm = box(-stub, 0, 0, w, 0, w)
    c_arm = box(0, w, -stub, 0, 0, w)
    leg = box(0, w, 0, w, -stub, 0)
    a = leg + (corner(2) - tb - tc) + post
    b = b_arm + (corner(0) - tc) + tb - post
    c = c_arm + (corner(1) - tb) + tc - post
    return Joint([Part("a", a, Z, end=-Z), Part("b", b, X, end=-X),
                  Part("c", c, Y, end=-Y)], "a", "b", -X, Z,
                 [(["b", "c"], [(0, 0, w + 5)]), (["b"], [(-w - 5, 0, 0)])],
                 section=(w, w),
                 dims=[("tenon", (c0, c0, k), (c0 + tenon, c0, k)),
                       ("skin", (0, k, w), (0, w, w))])
