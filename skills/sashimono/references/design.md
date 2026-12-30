# Joints in a design

## One joint in a model that exists

`cut` works on a closed mesh in mm (STL or 3MF; repair it first with `bambu-retarget mesh-repair`). The section must stay the same along the joint. `--axis` is the direction of the bar, `--up` the side that looks up on the plate, `--at` the place in the model's own coordinates. Width and height come from the model; the joint's other sizes can be given. The strength printed is that of the real section, not of a full rectangle.

A model that hangs in the air as it lies is refused; `--supports` accepts it. Keep supports away from the faces of the joint.

## Several joints

Copy [../examples/box.py](../examples/box.py). The steps:

1. Draw the bars as `Part(name, solid, up, end=...)` in their place. They overlap where a joint comes. `up` is the side that looks up on the plate, `end` the direction towards the rest of the bar.
2. Build each joint with the size of the bars: `build("through-dovetail", t=6, h=40)`.
3. Say where it goes: `place(origin, x=, y=, z=)` gives the joint's origin and the directions of its axes in the design. A mirrored set is allowed: that is the opposite corner. Read the joint's axes from its drawing.
4. `compose(...)` cuts them in. `apart` is the way the design comes apart, first step first: a list of `(names, [moves])`. Keys are called after the number of their joint: `pin1_2` is `pin1` of the second one.
   Two things to know:
   - The joint's ends replace the bars there. Give the joint a `stub` that stays inside its bars, or it adds material.
   - `ground` may name several bars, for example both posts of a frame. A bar that is held at both ends gets no `end=`; then it is calculated along its whole length for a load in its middle.
5. `sashimono.checks(...)`, then `Strength(...).under(force, moment, plastic, at)` in N, N mm and mm, then `sashimono.write_all(...)`.

`compose` refuses a joint whose part would be printed on another side than its bar: turn the joint or choose another one.

**Order of assembly comes first.** Four corners that each slide another way cannot be closed. Give the tails to two opposite boards, so that each of them goes on in one move, or use keys for the last joint.

## A new joint

Add a function to `tools/joinery_catalog.py` with the `@joint` line. Rules:

- The parts touch without play. The tool makes the play.
- The order of the parts is the order of cutting: keys first, then the part with the tongue, then the socket.
- `up` so that it prints without supports, with the layers along the neck.
- `holds` is what you expect; the test compares it with the calculation.
- `apart` is the way out, first step first.
- Defaults follow from `w`, `h` or `t`.

Then `make NEW`, look at the drawing, run `make test` in the plugin, and write the catalog again: `bambu-retarget sashimono docs <plugin>/skills/sashimono`.
