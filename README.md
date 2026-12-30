# bambu-retarget

Claude Code plugin with two uses. It turns a multi-part, multi-plate Bambu Studio 3MF into a sliced single-plate project for a Bambu Lab A1 with AMS: printing by object (one filament change per colour boundary, no prime tower), another layer height, a target assembled height, and joint clearances restored after scaling. And it designs Japanese joints that hold printed parts together without screws or glue.

## Contents

| Path | What |
| --- | --- |
| `agents/3mf-inspector.md` | Measures the 3MF, rebuilds an incoherent assembly, drafts `joints.toml` |
| `agents/fit-engineer.md` | Turns the report and a target height into `fit.toml` / `joints.toml`; reads fit tables |
| `agents/bambu-slicer.md` | Adapts `job.toml`, retargets, slices, verifies the G-code |
| `skills/sashimono/` | Joints without screws or glue: how to choose, size, make and print them; catalog of 19 with a drawing and a strength table each |
| `bin/bambu-retarget` | Launcher on the Bash `PATH`; `bambu-retarget help` |
| `tools/` | Python scripts (PEP 723, run with `uv`) |
| `templates/` | Example `job.toml`, `fit.toml`, `joints.toml` |
| `reference/` | Observed behaviour of the BambuStudio CLI |

## Requirements

- `uv` and Python 3.13 or later.
- BambuStudio at `/Applications/BambuStudio.app` (other path: `cli` and `profiles_dir` in `[printer]` of `job.toml`).

## Install

```
claude plugin marketplace add pedro-angel/claude-plugins
claude plugin install bambu-retarget@pedro-angel
```

## Use in a project

```
bambu-retarget init <name>          # models/<name>/ from templates
# agents: bambu-retarget:3mf-inspector, bambu-retarget:fit-engineer, bambu-retarget:bambu-slicer
bambu-retarget all models/<name>/job.toml
```

Inputs live in the project under `models/<name>/`; outputs go to `build/<name>/` and `out/<name>/`. Paths in `job.toml` are relative to the project directory.

## Open meshes and needless triangles

```
bambu-retarget mesh-check <model.3mf|part.stl>                        # exit 1 = a mesh is not closed
bambu-retarget mesh-repair <model.3mf|part.stl> --out <repaired.3mf>
```

BambuStudio asks to repair a model with non-manifold or open edges in another program where it has no repair of its own. `mesh-check` finds those edges, triangles that face the wrong way and bodies that are inside out, per part. It also says how many triangles each part has and how many the same shape needs within the slicer's resolution (0.012 mm); it marks a part from 10 times as many, or above 1,000,000. `--scale 0.4` measures that at the size a model will be printed.

`mesh-repair` changes only the defects. Paint, names, plates and settings stay. Holes up to 5 mm are closed; a larger one is refused until `--max-hole` allows it, because closing it guesses the missing shape. When a part cannot be closed, the tool says why and writes nothing. Use the repaired 3MF as `source` in `job.toml`. The rules and limits are in the header of `tools/mesh_check.py`.

It does not measure wall thickness and does not judge bodies that pass through each other: the slicer joins those.

## Joints without screws or glue

```
bambu-retarget sashimono list                                          # 19 Japanese joints
bambu-retarget sashimono make gooseneck-splice w=30 h=20 --out parts         # checked STL, 3MF, drawing, report
bambu-retarget sashimono cut bar.stl keyed-scarf --axis x --up z --at 120 --out parts
bambu-retarget sashimono strength housed-dovetail --weight 5 --arm 150   # kg, mm
```

![The catalog: 19 joints taken apart](skills/sashimono/blueprints/overview.svg)

In Claude Code, ask for a joint and the `sashimono` skill does the rest. A joint is written only if every part is closed, the play is right on every face, the shape holds what the catalog says, the parts go together without collision and print without supports.

The strength (pull, weight, bending, torsion, at any angle, for PLA Basic and PETG Basic) is calculated from Bambu Lab's data sheets. It agrees with hand calculations within 3 % and lies below an elastic model; no joint has been loaded until it broke yet. The method and its assumptions are in `skills/sashimono/references/strength.md`.

## Versions

The manifest declares no version: Claude Code uses the commit as the version, so every merge to `main` is an update. Machines with auto-update enabled for the marketplace receive it on their own; otherwise run `claude plugin marketplace update pedro-angel` and `claude plugin update bambu-retarget@pedro-angel`.

Each stage records the commit it ran with (`tool_version`), and `slice` the slicer's version (`slicer_version`), in its JSON under `build/<name>/`. The report's `Versiones` line names them, because another tool or slicer version can give a slightly different 3MF for the same job.

## Development

`make test` (unit tests, about seven minutes), `make validate` (manifest), `make test-e2e E2E_JOB=<project>/models/<name>/job.toml` (retarget, slice and verify a real job; needs BambuStudio).

## Scope and limits

- Target system: Bambu Lab A1 with AMS and BambuStudio. Run so far with the 0.4 mm nozzle only.
- Fit policy values come from one figure and have not been validated by a print.
- The BambuStudio GUI view of the output is not machine-verified; the slicer agent lists the settings to confirm on opening.
