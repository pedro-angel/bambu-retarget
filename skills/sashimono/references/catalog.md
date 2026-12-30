# The joints

![All joints](../blueprints/overview.svg)

Written by `bambu-retarget sashimono docs`; change the tools, not this file.

Parts, axes and load names: [strength.md](strength.md).

## dovetail-splice

Dovetail splice (splice). Two bars or plates end to end, dropped in from above. The simplest.

- Japanese name: ari-tsugi
- Drawing: [dovetail-splice.svg](../blueprints/dovetail-splice.svg)
- Open: Lifts out along z, both ways: only friction holds it there.
- Assembly: a stays; b moves down, -z
- Sizes, default: `w=30`, `h=20`, `r=1`, `neck=7.8`, `head=14.4`, `length=6.6`
- Sources: denmoku-198

## gooseneck-splice

Gooseneck splice (splice). Two bars end to end where the pull is the main load.

- Japanese name: kama-tsugi
- Drawing: [gooseneck-splice.svg](../blueprints/gooseneck-splice.svg)
- Open: Lifts out along z, both ways: only friction holds it there.
- Assembly: a stays; b moves down, -z
- Sizes, default: `w=30`, `h=20`, `r=1`, `neck=10.8`, `head=16.8`, `tip=13.8`, `neck_l=5.4`, `head_l=6.6`
- Sources: bigsand; seike; diy-ie

## seated-dovetail-splice

Seated dovetail splice (splice). Bars end to end that also carry weight across the joint: b's seat holds a up.

- Japanese name: koshikake-ari-tsugi
- Drawing: [seated-dovetail-splice.svg](../blueprints/seated-dovetail-splice.svg)
- Open: Lifts out along z one way.
- Assembly: b stays; a moves down, -z
- Sizes, default: `w=30`, `h=20`, `r=1`, `neck=7.8`, `head=14.4`, `length=6.6`, `seat=10`
- Note: `a` lies on the seat of `b`: put the support under b, so that the weight closes the joint
- Sources: denmoku-198; diy-ie

## seated-gooseneck-splice

Seated gooseneck splice (splice). As the gooseneck, and b's seat holds a up.

- Japanese name: koshikake-kama-tsugi
- Drawing: [seated-gooseneck-splice.svg](../blueprints/seated-gooseneck-splice.svg)
- Open: Lifts out along z one way.
- Assembly: b stays; a moves down, -z
- Sizes, default: `w=30`, `h=20`, `r=1`, `neck=10.8`, `head=16.8`, `tip=13.8`, `neck_l=5.4`, `head_l=6.6`, `seat=10`
- Note: `a` lies on the seat of `b`: put the support under b, so that the weight closes the joint
- Sources: diy-ie; bigsand

## keyed-tongue-splice

Tongue splice with draw keys (splice). Bars end to end that slide straight together and come apart again; two tapered keys pull the shoulders tight.

- Japanese name: sao-shachi-tsugi
- Drawing: [keyed-tongue-splice.svg](../blueprints/keyed-tongue-splice.svg)
- Open: Nothing while the keys stay; the keys come out along z.
- Assembly: a stays; b moves towards -x; key2 moves down, -z; key1 moves down, -z
- Sizes, default: `w=30`, `h=20`, `taper=0.05`, `play=0.1`, `tongue=16.2`, `length=24`, `key=9.6`, `behind=7.2`
- Note: keys from above, thin end first, the sloping side away from a. They start 4.0 mm proud and tighten as they go down to flush; push them out from below
- Sources: marusei; kyomachiya

## pinned-scarf

Tabled scarf with pins (splice). The strong long splice for bars: dropped together from above, then two pins across.

- Japanese name: okkake-daisen-tsugi
- Drawing: [pinned-scarf.svg](../blueprints/pinned-scarf.svg)
- Open: Nothing while the pins stay; without them it lifts out along z.
- Assembly: a stays; b moves down, -z; pin2 moves towards -y; pin1 moves towards -y
- Sizes, default: `w=30`, `h=30`, `length=75`, `step=4.8`, `nose=3`, `pin=7.5`
- Sources: denmoku-195; tenkaizulab-okkake; rinsan

## keyed-scarf

Tabled scarf with a centre key (splice). Two equal halves that one key locks in every direction, and that come apart when it is pushed out.

- Japanese name: kanawa-tsugi
- Drawing: [keyed-scarf.svg](../blueprints/keyed-scarf.svg)
- Open: Nothing while the key stays; the key comes out along z.
- Assembly: a stays; b moves towards -y, then towards -x; key moves down, -z
- Sizes, default: `w=30`, `h=30`, `length=90`, `step=4.8`, `key=7.8`, `nose=4.2`
- Sources: tenkaizulab-kanawa; denmoku-194; kirakunat

## butterfly-key

Butterfly key (splice). Two boards edge to edge or end to end, held by a loose key from above; also closes a crack.

- Japanese name: chigiri
- Drawing: [butterfly-key.svg](../blueprints/butterfly-key.svg)
- Open: The key lifts out along z; the boards can shift up and down.
- Assembly: a stays; b moves towards -x; key moves down, -z
- Sizes, default: `w=40`, `h=10`, `r=0.8`, `neck=16.8`, `head=28.8`, `length=36`, `depth=6`
- Sources: sf-terra; kagu-diy

## sliding-dovetail

Sliding dovetail batten (tee). A rib or foot across a board that keeps it flat, or a shelf in an upright. a: the board, lying in x-y; b: the batten, along y.

- Japanese name: suitsuki-zan
- Drawing: [sliding-dovetail.svg](../blueprints/sliding-dovetail.svg)
- Open: Slides out along y, one way because of the taper.
- Assembly: a stays; b moves towards -y
- Sizes, default: `w=60`, `t=10`, `batten=14`, `batten_h=12`, `taper=0.01`, `neck=8.4`, `depth=4.5`
- Note: slide b in from the wide end; the taper stops it
- Sources: haburikobo-21; kagusi

## housed-dovetail

Housed dovetail tee (tee). A cross bar dropped into the side of a rail, level with it. a: the rail, along y; b: the cross bar, on +x.

- Japanese name: oire-ari-kake
- Drawing: [housed-dovetail.svg](../blueprints/housed-dovetail.svg)
- Open: Lifts out along z, upwards only.
- Assembly: a stays; b moves down, -z
- Sizes, default: `w=30`, `h=30`, `r=1`, `neck=10.8`, `head=21.6`, `housing=3.75`, `floor=10.5`
- Sources: jsa-25-661; takumi

## wedged-tenon

Half-dovetail through rail with a wedge (tee). A rail through a post that a wedge locks in every direction and that comes apart again. a: the post, along z; b: the rail, on +x.

- Japanese name: sage-kama
- Drawing: [wedged-tenon.svg](../blueprints/wedged-tenon.svg)
- Open: Nothing while the wedge stays; it comes out along -x.
- Assembly: a stays; b moves towards -x, then down, -z; wedge moves towards +x
- Sizes, default: `w=30`, `d=30`, `h=30`, `taper=0.06`, `tenon=14.4`, `drop=4.2`, `wedge=6`
- Note: put b in raised by `drop`, let it down, then the wedge from the far side, thin end first
- Sources: shimoyama; green-arch

## pinned-tenon

Pinned tenon (tee). A rail in a post, held by a pin across. a: the post, along z; b: the rail, on +x.

- Japanese name: komisen-hozo
- Drawing: [pinned-tenon.svg](../blueprints/pinned-tenon.svg)
- Open: Nothing while the pin stays; it comes out along y.
- Assembly: a stays; b moves towards -x; pin moves towards -y
- Sizes, default: `w=30`, `d=30`, `h=30`, `tenon=21`, `depth=30`, `pin=9`
- Sources: kyomachiya; denmoku-195

## cross-lap

Cross lap (cross). Two bars crossing in one plane. a: along x; b: along y.

- Japanese name: ai-gaki
- Drawing: [cross-lap.svg](../blueprints/cross-lap.svg)
- Open: Lifts out along z, upwards only.
- Assembly: a stays; b moves down, -z
- Sizes, default: `w=20`, `h=20`, `half=10`
- Sources: sf-terra; tenkaizulab-list

## lattice-lap

Three-way lattice lap (lattice). Three strips crossing at 60 degrees in one plane: the node of lattices. a: 0, b: 60, c: 120 degrees.

- Japanese name: mitsu-kude
- Drawing: [lattice-lap.svg](../blueprints/lattice-lap.svg)
- Open: c lifts out along z, then b.
- Assembly: a stays; b moves down, -z; c moves down, -z
- Sizes, default: `w=4`, `h=12`, `third=4`
- Note: `down` and the bends count on a and c being held at their ends, as in a lattice
- Sources: ibaraki-14; moritatategu

## box-joint

Box joint (corner). The corner of a box or drawer with many straight fingers. `n` sets how many.

- Japanese name: ishidatami-gumi
- Drawing: [box-joint.svg](../blueprints/box-joint.svg)
- Open: Slides apart along x or y.
- Assembly: a stays; b moves towards -x
- Sizes, default: `t=8`, `h=60`, `finger=6.667`
- Sources: asahi-net; fuchukagu

## through-dovetail

Through dovetail (corner). The strong corner of a box or drawer. a has the tails: it is the side that gets pulled.

- Japanese name: ari-gumi
- Drawing: [through-dovetail.svg](../blueprints/through-dovetail.svg)
- Open: Slides apart one way, along y.
- Assembly: b stays; a moves towards -y
- Sizes, default: `t=8`, `h=60`, `slope=0.25`, `pitch=18.13`, `edge=2.8`
- Sources: haburikobo-33; kagusi

## hidden-dovetail

Hidden mitred dovetail (corner). A box corner that shows only the mitre line. a has the tails.

- Japanese name: kakushi-ari
- Drawing: [hidden-dovetail.svg](../blueprints/hidden-dovetail.svg)
- Open: Slides apart one way, along y.
- Assembly: b stays; a moves towards -y
- Sizes, default: `t=8`, `h=60`, `slope=0.25`, `pitch=13.4`, `skin=1.76`, `edge=3.2`
- Sources: haburikobo-8; jaanus-3434

## mitred-lap

Mitred half lap with a pin (corner). The corner of a frame: a mitre on the face, a lap behind, a pin through both. a along -x, b along -y, face up.

- Japanese name: tome-aikaki
- Drawing: [mitred-lap.svg](../blueprints/mitred-lap.svg)
- Open: Lifts apart along z when the pin is out; the pin comes out along z.
- Assembly: a stays; b moves down, -z; pin2 moves down, -z; pin1 moves down, -z
- Sizes, default: `w=30`, `h=12`, `pins=2`, `half=6`
- Sources: sf-terra; ichimura

## three-way-mitre

Three-way mitre (corner). The corner of a cabinet or table frame: three bars, a mitre on every face, the tenon of the leg hidden inside. a: the leg, along -z; b: along -x; c: along -y.

- Japanese name: sanpo-dome
- Drawing: [three-way-mitre.svg](../blueprints/three-way-mitre.svg)
- Open: Lifts off the leg, b and c together or one after the other.
- Assembly: a stays; b moves towards +x; b and c move down, -z
- Sizes, default: `w=30`, `tenon=11.88`, `skin=4.2`
- Sources: koubou-yuh; diy-ie-18
