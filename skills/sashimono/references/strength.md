# How the strength is calculated

## Contents

- Axes and loads
- Method
- Material values
- What is assumed
- How far it agrees with other calculations
- Reading the result
- Improving it with a print

## Axes and loads

Splices: `a` on the -x side and `b` on the +x side, width `w` along y, height `h` along z. The other joints: see the drawing. One part is held (`a`, except in `through-dovetail` and `hidden-dovetail`, where it is `b`), the other is loaded.

| Name | Load on the loaded part |
| --- | --- |
| `pull`, `push` | Force along it, away from the joint or into it |
| `up`, `down` | Force along z |
| `side+`, `side-` | Force across it, in the plane |
| `bend down`, `bend up`, `bend side±` | Moment that moves its far end that way |
| `twist±` | Moment about its own axis |

A weight at a distance is both `down` and `bend down`: use `strength --weight KG --arm MM`, which applies them together. `--force`, `--moment` and `--at` take any combination, in the joint's axes.

## Method

1. The parts are rigid. The faces they share are a bed of springs that push and never pull, without friction. That gives the pressure on every face from equilibrium.
2. Every part is cut by planes across x, y and z. The material that a cut separates from the rest of its member is loaded by the pressures on it, and the cut face carries them: pull over area, bending over section modulus, 1.5 times shear over area, torsion by the thickness of the section, combined as a square sum.
3. The first cut to reach the strength of the plastic, or the first face to be crushed, gives the load. If a thin edge gives way first, it is taken out and the rest is loaded again: `breaks` is the strongest state on that way, but never more than 1.5 times the load of the first damage. So the advised third is at most half of that load.
4. A shear force across the layers also shears one layer off the other, so it is held against the lower strength between layers. Torsion too.

A linear program over all rigid motions of all parts decides whether the shape holds a load. If any part of it, however small, points along an open way, the load is `not held`; alone, such a motion shows as `free`. The faces are compared without play, so the printed parts are also moved through each other: with four times the play they still have to stop each other. If only a turn gets through, as with a thin plate that twists out, that turn counts as `free`.

## Material values

Bambu Lab technical data sheets V3.0, mean minus the stated deviation, MPa. XY: along the layers. Z: across them.

| | Tensile XY | Tensile Z | Bending XY | Bending Z | Soft from (0.45 MPa) |
| --- | --- | --- | --- | --- | --- |
| [PLA Basic](https://store.bblcdn.com/s6/default/998fb7f07b4a42cd8b1291385043f4c0/Bambu_PLA_Basic_Technical_Data_Sheet_bf3411ce-be39-4db7-9669-1b4671d2196b.pdf) | 35 - 4 = 31 | 31 - 3 = 28 | 76 - 5 = 71 | 59 - 6 = 53 | 57 °C |
| [PETG Basic](https://store.bblcdn.com/s7/default/696ec1d873084d049c735f3defc4610c/Bambu_PETG_Basic_Technical_Data_Sheet.pdf) | 51 - 1 = 50 | 35 - 6 = 29 | 75 - 3 = 72 | 56 - 4 = 52 | 71 °C |

Bending in a cut is held against the lower tensile value, not the bending one. Between XY and Z the strength follows Hankinson's formula. The specimens were solid; those of PLA Basic were annealed first, so a print that was not may be weaker.

## What is assumed

| Assumption | Basis |
| --- | --- |
| Shear strength 0.577 of the tensile one | von Mises. One published measurement of shear between layers of printed PLA gives 25.7 MPa, above the 16 used here |
| Faces crush at the bending strength | No value in the data sheets |
| Advised share: a third for minutes, a sixth for months | Chosen. Bambu Lab publishes no creep values, and plastic under constant load gives way below its short-term strength. The third also covers the stress peak at inner corners (below) |
| Friction 0.2 is enough to keep a key in | Chosen, on the low side |
| No play, no friction in the load path | Play lets a joint turn a little before it carries |

## How far it agrees with other calculations

- **By hand**: a T-shaped tongue pulled out, four sets of proportions. Tool 2972, 1000, 457 and 1278 N; by hand 3000, 1008, 459 and 1313 N.
- **Elastic model** (finite elements in the plane, contact that only pushes), PETG Basic, section 30 x 20 mm:

| Joint | Tool | Elastic model without friction | With friction 0.2 |
| --- | --- | --- | --- |
| `dovetail-splice`, neck 10.8, head 19.2, length 10.8 | 587 N | 1134 N | 1555 N |
| `gooseneck-splice`, neck 9.6, head 18.6, tip 16.2, necks 8.4 and 9.6 | 1705 N | 2244 N | 2337 N |

  The tool is on the safe side by 1.3 to 1.9 times. The stress peak at the inner corners alone, if the plastic did not yield, would allow 293 and 718 N; a third of the tool's value (196 and 568 N) stays below that.
- **By print**: none yet.

## Reading the result

- `bending of b`: the neck or the prongs of b's socket. Make the tongue shorter and the walls beside it wider.
- `..., between layers`: turn the part on the plate, or choose a joint whose neck lies along the layers.
- "does not hold this load" although the main load is held: a small part of the load points along the open way, such as the weight of a bar that is pulled. Turn the joint, or take one that is closed there.
- `crushing`: more bearing area: a longer key, a larger step.
- `key must not slide out`: the load pushes the key out. Glue it, stop it or turn it.

For one shape at k times the size, forces grow with k² and moments with k³. For other proportions run `table`.

`--between` calculates a bar with the same joint at both ends and the load F in its middle, for a free length L: once with ends that cannot turn (each joint gets F/2 and F·L/8), once with ends that can (the middle of the bar gets F·L/4). The worse one counts.

## Improving it with a print

Print the joint at the size of the real one, clamp `a`, hang weight on `b` in steps, and note load, arm, direction, plastic and where it broke. Compare with `strength`. With a few of these the advised shares in `ADVICE` (`tools/joinery_strength.py`) can rest on measurements.
