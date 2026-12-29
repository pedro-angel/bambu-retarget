# Printing the joints

Written for a Bambu Lab A1. What has a source or a measurement says so; the rest is advice to be confirmed by a print.

## Settings

| Setting | Value | Why |
| --- | --- | --- |
| Orientation | As it lies in the files | The layers run along the necks; no supports. Do not auto-orient |
| Supports | Off | Every part passes the overhang check: 45° and bridges up to 25 mm. The data sheets allow about 30 mm |
| Infill | 100 %, pattern `zig-zag` | The calculation is for solid parts. Bambu Studio refuses 100 % with its default `grid` pattern |
| Process | A `Strength` profile (6 wall loops at 0.20 mm) | In narrow necks the walls fill the section |
| Contour and hole compensation | 0 | The play is in the model already |
| Elephant foot compensation | The profile's own (0.075 mm on the A1) | The first layer spreads into the play |
| Size in the slicer | 100 % | Scaling scales the play too |

All joints at their default size were sliced this way with Bambu Studio 02.09.02.65 for the A1, 0.4 mm nozzle, PETG Basic: no supports, no warnings about the parts. The tool itself does not slice: say so if you did not.

## Play

`--play` is the gap per face, so a tongue is twice that narrower than its socket. `--play-up` is the gap of faces that look up or down on the plate, where layers make steps and bridges sag.

- 0.10 mm per face: measured on one A1 with a 0.4 mm nozzle and PETG Basic; loose dovetail keys fitted without glue.
- 0.20 mm for faces that look up or down: assumed.
- Published guides for other printers give 0.2 to 0.5 mm per face. Use them only if the coupon says so.

`coupon` prints the joint with four plays; the number of small holes in a part says which one. Take the smallest play that closes by hand. A full plate stays hot longer than a small test, and its parts can come out slightly larger: leave the next larger play for a long print if two fit.

## After a test print

| Symptom | Change |
| --- | --- |
| Does not go in, all faces rub | `--play` + 0.05 |
| Rubs only near the plate | Elephant foot: clean the edge, raise its compensation |
| Rubs only on faces that looked down | `--play-up` + 0.05 |
| Loose in all directions | `--play` - 0.05; or a joint with a tapered key |
| Key falls out | Key only: `--play` - 0.05, or longer taper |
| Tongue broke across the layers | Wrong orientation on the plate |
| Prongs of the socket broke | Larger section, or a shorter tongue |

Put keys in by hand and press them. A hammer splits the layers.
