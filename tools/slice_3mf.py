# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Slice the retargeted 3MF with the BambuStudio CLI using flattened system presets.

    uv run tools/slice_3mf.py models/<name>/job.toml

Reads ``build/<name>/retargeted.3mf`` (from retarget_3mf.py) and writes
``build/<name>/slice/{sliced.3mf, plate_1.gcode, result.json, log.txt}`` plus the
flattened presets under ``slice/presets/``.

* Presets: the job's machine, process and filament system presets are flattened
  along ``inherits`` and ``include`` (the CLI resolves neither).
* Process overrides: the author's own changes, taken from the SOURCE project
  (keys in ``different_settings_to_system[0]`` with their source values), then the
  job's ``[printer.process_overrides]`` (these win).
* Colours: the CLI keeps the project's ``filament_colour``; retarget_3mf.py writes
  the job colours there. Its log line "no filament colors found in projects" only
  means the flush matrix was not recomputed (BambuStudio.cpp: it is the else
  branch of "project colours present AND (CLI colours given OR no flush matrix OR
  extruder change)"). The colours are verified in the output project settings.
* Fails (exit 1, log tail printed) on a non-zero CLI exit, ``return_code != 0`` in
  result.json, or a G-code ``layer_height`` different from ``expect.layer_height``.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bambu_job import Job, JobError, effective_process, flatten_preset, machine_preset, write_json  # noqa: E402

CLI_TIMEOUT_S = 1800


def tail(path: Path, n: int = 25) -> str:
    try:
        return "\n".join(path.read_text(errors="replace").splitlines()[-n:])
    except OSError:
        return "(no log)"


def gcode_config_value(gcode: Path, key: str) -> str | None:
    pat = re.compile(rf"^; {re.escape(key)} = (.*)$")
    with gcode.open(errors="replace") as f:
        for line in f:
            m = pat.match(line.rstrip("\n"))
            if m:
                return m.group(1)
            if line.startswith("; CONFIG_BLOCK_END"):
                break
    return None


def declare_overrides(sliced: Path, keys: list[str]) -> list[str]:
    """List `keys` in the project's ``different_settings_to_system[0]``.

    The BambuStudio GUI loads the named system process preset and re-applies only
    the keys listed there; the CLI exports the values but not the list, so the GUI
    would drop every override (observed: enable_support shown off). Rewrites the
    archive in place and returns the list written.
    """
    name = "Metadata/project_settings.config"
    with zipfile.ZipFile(sliced) as z:
        entries = [(i, z.read(i.filename)) for i in z.infolist()]
    cfg = json.loads(dict((i.filename, d) for i, d in entries)[name])
    missing = [k for k in keys if k not in cfg]
    if missing:
        raise JobError(f"{sliced.name}: overridden keys absent from project settings: {missing}")
    diff = list(cfg.get("different_settings_to_system") or [""])
    listed = sorted(set(k for k in (diff[0] or "").split(";") if k) | set(keys))
    diff[0] = ";".join(listed)
    cfg["different_settings_to_system"] = diff
    tmp = sliced.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
        for i, d in entries:
            zo.writestr(i, json.dumps(cfg, indent=4).encode() if i.filename == name else d)
    tmp.replace(sliced)
    return listed


def slice_job(job: Job) -> dict:
    src3mf = job.retargeted
    if not src3mf.is_file():
        raise JobError(f"{src3mf} not found; run retarget_3mf.py first")
    out = job.slice_dir
    presets = out / "presets"
    presets.mkdir(parents=True, exist_ok=True)

    source_proj = json.loads(zipfile.ZipFile(job.source).read("Metadata/project_settings.config"))
    mach = machine_preset(job)
    proc, applied = effective_process(job, source_proj)
    fil_names = job.printer.get("filaments") or []
    if not fil_names:
        raise JobError("job [printer] lacks 'filaments'")
    n_colours = len(job.filaments.get("colours", fil_names))
    if len(fil_names) != n_colours:
        raise JobError(f"job lists {len(fil_names)} filament presets but {n_colours} colours")

    mpath, ppath = presets / "machine.json", presets / "process.json"
    write_json(mpath, mach)
    write_json(ppath, proc)
    fpaths = []
    for i, name in enumerate(fil_names, 1):
        p = presets / f"filament_{i}.json"
        write_json(p, flatten_preset(job.profiles_dir, "filament", name))
        fpaths.append(p)

    sliced = out / "sliced.3mf"
    log = out / "log.txt"
    for stale in (sliced, out / "plate_1.gcode", out / "result.json"):
        if stale.exists():
            stale.unlink()  # outputs of an earlier run of this tool
    cmd = [job.cli,
           "--debug", "2",  # warning level: the default level hides slicer warnings
           "--load-settings", f"{mpath.resolve()};{ppath.resolve()}",
           "--load-filaments", ";".join(str(p.resolve()) for p in fpaths),
           "--slice", "0",
           "--export-3mf", sliced.name,
           "--outputdir", str(out.resolve()),
           str(src3mf.resolve())]
    with log.open("w") as lf:
        lf.write("$ " + " ".join(f'"{c}"' if " " in c or ";" in c else c for c in cmd) + "\n")
        lf.flush()
        try:
            rc = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, timeout=CLI_TIMEOUT_S).returncode
        except subprocess.TimeoutExpired:
            raise JobError(f"BambuStudio CLI timed out after {CLI_TIMEOUT_S} s\n{tail(log)}")
    result_path = out / "result.json"
    result = json.loads(result_path.read_text()) if result_path.is_file() else {}
    if rc != 0 or result.get("return_code", -1) != 0:
        raise JobError(f"BambuStudio CLI exit {rc}, return_code {result.get('return_code')}, "
                       f"error_string {result.get('error_string')!r}\n--- log tail ---\n{tail(log)}")
    gcode = out / "plate_1.gcode"
    if not gcode.is_file() or not sliced.is_file():
        raise JobError(f"CLI succeeded but {gcode.name} or {sliced.name} is missing\n{tail(log)}")

    lh = gcode_config_value(gcode, "layer_height")
    exp = job.expect.get("layer_height")
    if exp is not None and (lh is None or abs(float(lh) - float(exp)) > 1e-6):
        raise JobError(f"G-code layer_height {lh} != expected {exp}")

    declared = declare_overrides(sliced, list(applied))

    summary = {"cmd": cmd, "declared_overrides": declared, "exit": rc, "return_code": result.get("return_code"),
               "layer_height": float(lh) if lh else None, "process_overrides": applied,
               "presets": {"machine": job.printer.get("machine"), "process": job.printer.get("process"),
                           "filaments": fil_names}}
    write_json(out / "slice.json", summary)
    return summary


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("job")
    a = ap.parse_args(argv)
    job = Job(a.job)
    s = slice_job(job)
    print(f"sliced {job.slice_dir / 'sliced.3mf'}  layer_height {s['layer_height']}")
    for k, v in s["process_overrides"].items():
        print(f"  override {k} = {v['value']!r} ({v['from']})")


if __name__ == "__main__":
    main()
