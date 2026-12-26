# bambu-cli — Lessons

## What we set out to learn
Whether BambuStudio's CLI can produce, headless, a single-plate, by-object, 4-filament, fine-layer slice of a scaled multi-part 3MF, and how fit compensation behaves.

## What we observed
- The CLI slices a 3MF and re-targets the machine in about 10 s.
- System presets must be flattened along `inherits` before `--load-settings`; a flattened process preset replaces the project's own overrides, which must be re-applied.
- Scaling works when written into each build `<item>` transform (3x3 diagonal and z translation multiplied by the factor) and all `model_instance` entries are moved to plate 1.
- `print_sequence = by object` prints each Bambu object with all its parts as a unit: 4 objects, 3 filament changes, no prime tower, tallest object last.
- By-object validation rejects objects that are close together (`return_code -63`); objects at the four plate edges pass.
- Per-object `xy_contour_compensation` / `xy_hole_compensation` in `model_settings.config` work and are per side.

## Surprises (predicted != observed)
- `inherits` is not resolved by the CLI; the leaf preset alone left `layer_height` at 0.2.
- `--scale` leaves multi-part objects floating above the bed and slicing fails.
- `--load-filament-ids` is per input file, not per object.
- XY compensation is silently skipped for objects whose triangles carry `paint_color`; three of the four objects in the source file do. Stripping the uniform paint and assigning `extruder` per object restores it and keeps the colours.

## Graduation decision
keep — every finding feeds the design in `docs/superpowers/specs/2026-12-06-retarget-multipart-3mf-design.md`.

## Findings to embed in the brief/spec
- Edit the 3MF directly; use the CLI only to slice and export.
- Flatten presets; re-apply the author's overrides.
- Strip uniform paint; assign filament by object and part.
- Place by-object objects at the plate perimeter; keep every object but the last at or below 25 mm on the A1.

## GUI load differs from CLI load (2026-12-07, observed by the owner in the GUI)

The CLI-exported `sliced.3mf` stored `enable_support = 1` and its G-code contained supports, but `different_settings_to_system[0]` listed only `enable_prime_tower`. The GUI showed "Enable support" unchecked and warned about floating regions: it applies the named system preset plus only the listed keys. Consequence: every process override must be listed there (`slice_3mf.py` `declare_overrides`; gate check `overrides_declared_for_gui`). The CLI reload check cannot detect this.

## Mesh statistics of `--info` (2026-12-26, BambuStudio 02.09.02.65)

Observed on meshes broken on purpose, written once as 3MF and once as STL:

- `manifold = no` counts only edges with more than two triangles (`non_manifold_edges`). A mesh with a hole reads `manifold = yes` and has an `open_edges` line; read both.
- A 3MF is read by vertex index: two bodies that share an edge are non-manifold, and the same bodies with their own copy of the edge's vertices are manifold. An STL is joined by position on load, and the loader drops repeated triangles and fins and turns wrong-facing ones by itself; from a 3MF it does none of that.
- Wrong-facing triangles in a 3MF are not reported as an error; they show as a `number_of_parts` above the real one.
