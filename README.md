# bambu-retarget

Claude Code plugin. It turns a multi-part, multi-plate Bambu Studio 3MF into a sliced single-plate project for a Bambu Lab A1 with AMS: printing by object (one filament change per colour boundary, no prime tower), another layer height, a target assembled height, and joint clearances restored after scaling.

## Contents

| Path | What |
| --- | --- |
| `agents/3mf-inspector.md` | Measures the 3MF, rebuilds an incoherent assembly, drafts `joints.toml` |
| `agents/fit-engineer.md` | Turns the report and a target height into `fit.toml` / `joints.toml`; reads fit tables |
| `agents/bambu-slicer.md` | Adapts `job.toml`, retargets, slices, verifies the G-code |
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

## Versions

The manifest declares no version: Claude Code uses the commit as the version, so every merge to `main` is an update. Machines with auto-update enabled for the marketplace receive it on their own; otherwise run `claude plugin marketplace update pedro-angel` and `claude plugin update bambu-retarget@pedro-angel`.

Each stage records the commit it ran with (`tool_version`), and `slice` the slicer's version (`slicer_version`), in its JSON under `build/<name>/`. The report's `Versiones` line names them, because another tool or slicer version can give a slightly different 3MF for the same job.

## Development

`make test` (unit tests), `make validate` (manifest), `make test-e2e E2E_JOB=<project>/models/<name>/job.toml` (retarget, slice and verify a real job; needs BambuStudio).

## Scope and limits

- Target system: Bambu Lab A1 with AMS and BambuStudio. Run so far with the 0.4 mm nozzle only.
- Fit policy values come from one figure and have not been validated by a print.
- The BambuStudio GUI view of the output is not machine-verified; the slicer agent lists the settings to confirm on opening.
