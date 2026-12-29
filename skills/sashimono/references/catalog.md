# The joints

![All joints](../blueprints/overview.svg)

Written by `bambu-retarget sashimono docs`; change the tools, not this file.

Parts, axes and load names: [strength.md](strength.md).

## ari-tsugi 蟻継ぎ

dovetail splice (splice). Two bars or plates end to end, dropped in from above. The simplest.

- Drawing: [ari-tsugi.svg](../blueprints/ari-tsugi.svg)
- Open: Lifts out along z, both ways: only friction holds it there.
- Assembly: a stays; b moves down, -z
- Sizes, default: `w=30`, `h=20`, `r=1`, `neck=7.8`, `head=14.4`, `length=6.6`
- Sources: denmoku-198

## kama-tsugi 鎌継ぎ

gooseneck splice (splice). Two bars end to end where the pull is the main load.

- Drawing: [kama-tsugi.svg](../blueprints/kama-tsugi.svg)
- Open: Lifts out along z, both ways: only friction holds it there.
- Assembly: a stays; b moves down, -z
- Sizes, default: `w=30`, `h=20`, `r=1`, `neck=10.8`, `head=16.8`, `tip=13.8`, `neck_l=5.4`, `head_l=6.6`
- Sources: bigsand; seike; diy-ie

## koshikake-ari-tsugi 腰掛け蟻継ぎ

seated dovetail splice (splice). Bars end to end that also carry weight across the joint: b's seat holds a up.

- Drawing: [koshikake-ari-tsugi.svg](../blueprints/koshikake-ari-tsugi.svg)
- Open: Lifts out along z one way.
- Assembly: b stays; a moves down, -z
- Sizes, default: `w=30`, `h=20`, `r=1`, `neck=7.8`, `head=14.4`, `length=6.6`, `seat=10`
- Note: `a` lies on the seat of `b`: put the support under b, so that the weight closes the joint
- Sources: denmoku-198; diy-ie

## koshikake-kama-tsugi 腰掛け鎌継ぎ

seated gooseneck splice (splice). As the gooseneck, and b's seat holds a up.

- Drawing: [koshikake-kama-tsugi.svg](../blueprints/koshikake-kama-tsugi.svg)
- Open: Lifts out along z one way.
- Assembly: b stays; a moves down, -z
- Sizes, default: `w=30`, `h=20`, `r=1`, `neck=10.8`, `head=16.8`, `tip=13.8`, `neck_l=5.4`, `head_l=6.6`, `seat=10`
- Note: `a` lies on the seat of `b`: put the support under b, so that the weight closes the joint
- Sources: diy-ie; bigsand

## sao-shachi-tsugi 竿車知継ぎ

tongue splice with draw keys (splice). Bars end to end that slide straight together and come apart again; two tapered keys pull the shoulders tight.

- Drawing: [sao-shachi-tsugi.svg](../blueprints/sao-shachi-tsugi.svg)
- Open: Nothing while the keys stay; the keys come out along z.
- Assembly: a stays; b moves towards -x; key2 moves down, -z; key1 moves down, -z
- Sizes, default: `w=30`, `h=20`, `taper=0.05`, `play=0.1`, `tongue=16.2`, `length=24`, `key=9.6`, `behind=7.2`
- Note: keys from above, thin end first, the sloping side away from a. They start 4.0 mm proud and tighten as they go down to flush; push them out from below
- Sources: marusei; kyomachiya

## okkake-daisen-tsugi 追掛け大栓継ぎ

tabled scarf with pins (splice). The strong long splice for bars: dropped together from above, then two pins across.

- Drawing: [okkake-daisen-tsugi.svg](../blueprints/okkake-daisen-tsugi.svg)
- Open: Nothing while the pins stay; without them it lifts out along z.
- Assembly: a stays; b moves down, -z; pin2 moves towards -y; pin1 moves towards -y
- Sizes, default: `w=30`, `h=30`, `length=75`, `step=4.8`, `nose=3`, `pin=7.5`
- Sources: denmoku-195; tenkaizulab-okkake; rinsan

## kanawa-tsugi 金輪継ぎ

tabled scarf with a centre key (splice). Two equal halves that one key locks in every direction, and that come apart when it is pushed out.

- Drawing: [kanawa-tsugi.svg](../blueprints/kanawa-tsugi.svg)
- Open: Nothing while the key stays; the key comes out along z.
- Assembly: a stays; b moves towards -y, then towards -x; key moves down, -z
- Sizes, default: `w=30`, `h=30`, `length=90`, `step=4.8`, `key=7.8`, `nose=4.2`
- Sources: tenkaizulab-kanawa; denmoku-194; kirakunat

## chigiri 千切り継ぎ

butterfly key (splice). Two boards edge to edge or end to end, held by a loose key from above; also closes a crack.

- Drawing: [chigiri.svg](../blueprints/chigiri.svg)
- Open: The key lifts out along z; the boards can shift up and down.
- Assembly: a stays; b moves towards -x; key moves down, -z
- Sizes, default: `w=40`, `h=10`, `r=0.8`, `neck=16.8`, `head=28.8`, `length=36`, `depth=6`
- Sources: sf-terra; kagu-diy

## suitsuki-zan 吸付き桟

sliding dovetail batten (tee). A rib or foot across a board that keeps it flat, or a shelf in an upright. a: the board, lying in x-y; b: the batten, along y.

- Drawing: [suitsuki-zan.svg](../blueprints/suitsuki-zan.svg)
- Open: Slides out along y, one way because of the taper.
- Assembly: a stays; b moves towards -y
- Sizes, default: `w=60`, `t=10`, `batten=14`, `batten_h=12`, `taper=0.01`, `neck=8.4`, `depth=4.5`
- Note: slide b in from the wide end; the taper stops it
- Sources: haburikobo-21; kagusi

## oire-ari-kake 大入れ蟻掛け

housed dovetail tee (tee). A cross bar dropped into the side of a rail, level with it. a: the rail, along y; b: the cross bar, on +x.

- Drawing: [oire-ari-kake.svg](../blueprints/oire-ari-kake.svg)
- Open: Lifts out along z, upwards only.
- Assembly: a stays; b moves down, -z
- Sizes, default: `w=30`, `h=30`, `r=1`, `neck=10.8`, `head=21.6`, `housing=3.75`, `floor=10.5`
- Sources: jsa-25-661; takumi

## sage-kama 下げ鎌

half-dovetail through rail with a wedge (tee). A rail through a post that a wedge locks in every direction and that comes apart again. a: the post, along z; b: the rail, on +x.

- Drawing: [sage-kama.svg](../blueprints/sage-kama.svg)
- Open: Nothing while the wedge stays; it comes out along -x.
- Assembly: a stays; b moves towards -x, then down, -z; wedge moves towards +x
- Sizes, default: `w=30`, `d=30`, `h=30`, `taper=0.06`, `tenon=14.4`, `drop=4.2`, `wedge=6`
- Note: put b in raised by `drop`, let it down, then the wedge from the far side, thin end first
- Sources: shimoyama; green-arch

## komisen-hozo 込み栓

pinned tenon (tee). A rail in a post, held by a pin across. a: the post, along z; b: the rail, on +x.

- Drawing: [komisen-hozo.svg](../blueprints/komisen-hozo.svg)
- Open: Nothing while the pin stays; it comes out along y.
- Assembly: a stays; b moves towards -x; pin moves towards -y
- Sizes, default: `w=30`, `d=30`, `h=30`, `tenon=21`, `depth=30`, `pin=9`
- Sources: kyomachiya; denmoku-195

## ai-gaki 相欠き

cross lap (cross). Two bars crossing in one plane. a: along x; b: along y.

- Drawing: [ai-gaki.svg](../blueprints/ai-gaki.svg)
- Open: Lifts out along z, upwards only.
- Assembly: a stays; b moves down, -z
- Sizes, default: `w=20`, `h=20`, `half=10`
- Sources: sf-terra; tenkaizulab-list

## mitsu-kude 三つ組手

three-way lattice lap (lattice). Three strips crossing at 60 degrees in one plane: the node of kumiko lattices. a: 0, b: 60, c: 120 degrees.

- Drawing: [mitsu-kude.svg](../blueprints/mitsu-kude.svg)
- Open: c lifts out along z, then b.
- Assembly: a stays; b moves down, -z; c moves down, -z
- Sizes, default: `w=4`, `h=12`, `third=4`
- Note: `down` and the bends count on a and c being held at their ends, as in a lattice
- Sources: ibaraki-14; moritatategu

## ishidatami-gumi 石畳組み接ぎ

box joint (corner). The corner of a box or drawer with many straight fingers. With 3 fingers it is 三枚組み (sanmai-gumi), with 5 五枚組み.

- Drawing: [ishidatami-gumi.svg](../blueprints/ishidatami-gumi.svg)
- Open: Slides apart along x or y.
- Assembly: a stays; b moves towards -x
- Sizes, default: `t=8`, `h=60`, `finger=6.667`
- Sources: asahi-net; fuchukagu

## ari-gumi 蟻組み接ぎ

through dovetail (corner). The strong corner of a box or drawer. a has the tails: it is the side that gets pulled.

- Drawing: [ari-gumi.svg](../blueprints/ari-gumi.svg)
- Open: Slides apart one way, along y.
- Assembly: b stays; a moves towards -y
- Sizes, default: `t=8`, `h=60`, `slope=0.25`, `pitch=18.13`, `edge=2.8`
- Sources: haburikobo-33; kagusi

## kakushi-ari 留形隠し蟻組み接ぎ

hidden mitred dovetail (corner). A box corner that shows only the mitre line. a has the tails.

- Drawing: [kakushi-ari.svg](../blueprints/kakushi-ari.svg)
- Open: Slides apart one way, along y.
- Assembly: b stays; a moves towards -y
- Sizes, default: `t=8`, `h=60`, `slope=0.25`, `pitch=13.4`, `skin=1.76`, `edge=3.2`
- Sources: haburikobo-8; jaanus-3434

## tome-aikaki 留形相欠き接ぎ

mitred half lap with a pin (corner). The corner of a frame: a mitre on the face, a lap behind, a pin through both. a along -x, b along -y, face up.

- Drawing: [tome-aikaki.svg](../blueprints/tome-aikaki.svg)
- Open: Lifts apart along z when the pin is out; the pin comes out along z.
- Assembly: a stays; b moves down, -z; pin2 moves down, -z; pin1 moves down, -z
- Sizes, default: `w=30`, `h=12`, `pins=2`, `half=6`
- Sources: sf-terra; ichimura

## sanpo-dome 三方留め

three-way mitre (corner). The corner of a cabinet or table frame: three bars, a mitre on every face, the tenon of the leg hidden inside. a: the leg, along -z; b: along -x; c: along -y.

- Drawing: [sanpo-dome.svg](../blueprints/sanpo-dome.svg)
- Open: Lifts off the leg, b and c together or one after the other.
- Assembly: a stays; b moves towards +x; b and c move down, -z
- Sizes, default: `w=30`, `tenon=11.88`, `skin=4.2`
- Sources: koubou-yuh; diy-ie-18
