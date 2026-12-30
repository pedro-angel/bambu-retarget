---
name: sashimono
description: Use when printed parts must join without screws, nails or glue - Japanese joinery (sashimono, tsugite, shiguchi, kumiko), dovetails, finger joints, mortise and tenon, scarf joints, keys and wedges - or when a model must be split because it does not fit the plate, a printed joint is loose, tight or broke, or someone asks how much weight, pull, bending or torsion a printed joint holds.
---

# Sashimono

Joints that hold by their shape, for parts printed on a Bambu Lab A1 in PLA Basic or PETG Basic. A tool builds, checks, calculates and draws them, the same way on every run. Your part is to choose the joint, its place and its direction, and to say what is not known.

**Every dimension, gap and load figure in your answer comes from a run of the tool.** The only exception is a number the user gave you.

## Run it

`bambu-retarget sashimono <command>` (fallback: `bash ${CLAUDE_PLUGIN_ROOT}/bin/bambu-retarget sashimono <command>`; needs `uv`). `--help` works on every command.

| You need | Command |
| --- | --- |
| The catalog, one line each | `list` (commands also take the Japanese names, such as `kama-tsugi`) |
| Sizes, order of assembly, what stays open | `show JOINT` |
| Check a joint; write it | `make JOINT w=30 h=20 [--out FOLDER --name NAME]` |
| Split a model that exists | `cut MODEL.stl JOINT --axis x --up z --at 120 [--out FOLDER]` |
| Does it hold this load? | `strength JOINT w=30 h=20 --weight 5 --arm 150 --time lasting` |
| A bar with a joint at each end, load in its middle | `strength JOINT w=24 h=30 --weight 4 --between 126` |
| A force at any angle | `angles JOINT --from pull --to down` |
| Compare widths, heights, sizes | `table JOINT w=20,30,40 h=10,20` |
| Find the play for a printer | `coupon JOINT w=24 h=10 --out FOLDER` |

The parts of `make` are the joint with short ends. Give the length of the members beyond the joint with `stub=`, a bar with the splice in its middle with `--total 300`, or build the whole design with `compose` (step 5).

`make` and `cut` write nothing if a check fails, and exit 1. The checks: one closed body per part, no overlap, the play on every face, held in every direction the catalog says, also with four times the play (a joint too small for its play slips apart), goes together without collision, prints without supports.

## Method

1. **Write down the job**: which parts, their section, each load with its direction and its arm, how long it lasts, whether it must come apart, which faces show. Then the object around it: does it stand without tipping under that load, and does what it carries fit? Ask only for what you cannot assume and say; the load and whether it comes apart change the choice most.
2. **Choose** with the table below, then read the joint's page in [references/catalog.md](references/catalog.md) and look at its drawing in `blueprints/`.
3. **Turn it** so that the main load does not push along the open direction, and so that layers do not lie across the necks. A joint that is open one way needs gravity, a neighbour or a key to close that way.
4. **Size it** with `strength` for each load, both plastics. If it fails, first use a joint with more bearing, then a larger section. The output names a size that is enough, built and calculated again.
5. **Make it** with `make`, `cut`, or, for several joints in one design, a script like [examples/box.py](examples/box.py). [references/design.md](references/design.md) explains it.
6. **Look at the drawing** that was written, before you show it: open the SVG in a browser and take a screenshot.
7. **Hand over** as described below.

## Choose

| Case | First choice | Also |
| --- | --- | --- |
| Bar end to end, light, quick | `dovetail-splice` | `gooseneck-splice`: longer neck, for pull; the version with keys is `keyed-tongue-splice` |
| Bar end to end, lies on supports, carries weight | `seated-gooseneck-splice`, support under `b` | `seated-dovetail-splice` |
| Bar end to end, bending or any direction | `pinned-scarf` | `keyed-scarf`: comes apart again |
| Bar end to end, slid together along its axis | `keyed-tongue-splice` | |
| Plates edge to edge | `butterfly-key` | `dovetail-splice` with a small `h` |
| Cross bar into the side of a rail | `housed-dovetail` | |
| Rail into a post | `pinned-tenon` | `wedged-tenon`: a wedge from the far side instead of a pin across. Both come apart |
| Rib, foot or batten on a plate | `sliding-dovetail` | |
| Two bars that cross | `cross-lap` | |
| Lattice | `lattice-lap` | |
| Box corner, one side is pulled | `through-dovetail`, tails on the pulled side | `box-joint`: simpler, open two ways |
| Box corner, joint must not show | `hidden-dovetail` | |
| Frame corner, flat | `mitred-lap` | |
| Corner of three bars | `three-way-mitre` | |

## Strength

The tool gives where the joint **breaks**, and two advised loads: a third of that for a load of minutes (`short`), a sixth for one that stays (`lasting`). Give the user the advised load for their case first, then the breaking one. `pull` is along the loaded member, `bend down` presses its far end down. If they did not say how long, take `lasting`. If they named no load, give the lasting value of the one load the object will most likely see, and say which.

- It is a calculation from Bambu Lab's data sheets, not a measurement. No joint here has been loaded until it broke. Say so with every figure.
- `free` means that only friction holds that motion. Never count on it.
- "must not slide out" means that the load pushes a key out: glue it, stop it, or turn the joint.
- Solid parts only: 100 % infill with the `zig-zag` pattern, or enough wall loops to fill every neck.
- PETG for warm places and for parts that must give before they break. PLA gets soft from about 57 °C and PETG from about 71 °C.
- The bar beyond the joint is calculated only with `--between`. How far it sags, screws, walls and the object tipping over are not: work them out or say so.

Method, assumptions and how far it agrees with other calculations: [references/strength.md](references/strength.md). All joints at their default size: [references/strength-tables.md](references/strength-tables.md).

## Fit

The default play is 0.10 mm per face, and 0.20 mm on faces that look up or down on the plate. It printed well on one A1 with a 0.4 mm nozzle and PETG Basic. For another plastic, nozzle or printer, print a `coupon` first: `--play` takes the value found. A key that is too tight or too loose is changed with the play, never with the scale. Printing advice, and what to change after a test print: [references/printing.md](references/printing.md).

## Hand over

Name the joint in plain English. Add the Japanese name only if they ask.

Keep it short, in this order:

1. The joint, its name and why this one, in one sentence; the drawing.
2. The files: `*_parts.3mf` to print, one STL per part, `*_assembled.stl` to look at.
3. How it goes together, in the user's words: the assembly line and the note, without x, y, z. Which way stays open.
4. What it holds for their load, per plastic, as an estimate.
5. What only a print can tell: the fit, and the strength if someone depends on it. Offer the `coupon` before a large print.

## Common mistakes

| Mistake | Instead |
| --- | --- |
| Strength or clearance from memory | `strength`, `coupon` |
| Proportions of wood kept as they are | The defaults are tuned for plastic; the wood values are in [references/sources.md](references/sources.md) |
| Scaling a finished joint in the slicer | The play scales too: `make` it at the new size |
| A joint with an open way called "locked" | Say what closes it: gravity, a neighbour, a key |
| Hand-written geometry for a joint of the catalog | `make`, `cut` or `compose` |
| A new joint without checks | Add it to `tools/joinery_catalog.py`; the tests then cover it ([references/design.md](references/design.md)) |
