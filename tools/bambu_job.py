"""Shared helpers for the retarget / slice / verify tools: job file, presets, errors.

Imported by ``retarget_3mf.py``, ``slice_3mf.py`` and ``verify_gcode.py`` (same
directory, so ``uv run tools/<tool>.py`` finds it on ``sys.path``). Standard
library only.

Job file (TOML) keys used here -- unknown tables and keys are ignored so other
tools can add their own (e.g. ``[fit]``)::

    name = "grinch"                       # build dir is build/<name>/
    source = "Grinch.3mf"                 # relative to the working directory
    scale = 0.4292                        # number, or "fit_plan" -> build/<name>/fit_plan.json["scale"]
    vertex_overrides = false              # true -> build/<name>/vertex_overrides/<mesh_id>.npy

    [output]                              # optional build_dir override (tests)
    [filaments]  colours = [...], assignment = "auto" | {"<object_id>" = filament}
    [plate]      size, margin, placement = "perimeter", order = "height" | [ids], rotate_z = {}
    [printer]    machine, process, filaments = [...], profiles_dir, cli
    [printer.process_overrides]           # string values, applied over the process preset
    [expect]     printer_model, layer_height, filaments = [...]
"""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

DEFAULT_PROFILES = "/Applications/BambuStudio.app/Contents/Resources/profiles/BBL"
DEFAULT_CLI = "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"

# Keys BambuStudio's CLI compares between the project and the new machine; when any
# differs on a by-object plate the CLI re-arranges the plate (BambuStudio.cpp, "need
# arrange!" branch before slicing), which would discard our placement.
CLEARANCE_KEYS = (
    "extruder_clearance_height_to_rod",
    "extruder_clearance_height_to_lid",
    "extruder_clearance_max_radius",
    "extruder_clearance_dist_to_rod",
)


class JobError(SystemExit):
    """Violated precondition: exit 1 with a one-line reason."""

    def __init__(self, msg: str):
        print(f"error: {msg}", file=sys.stderr)
        super().__init__(1)


class Job:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        try:
            self.data = tomllib.loads(self.path.read_text())
        except (OSError, tomllib.TOMLDecodeError) as e:
            raise JobError(f"cannot read job {path}: {e}")
        d = self.data
        for k in ("name", "source", "scale"):
            if k not in d:
                raise JobError(f"job {path} lacks key '{k}'")
        self.name: str = d["name"]
        self.source = Path(d["source"])
        out = d.get("output", {})
        self.build_dir = Path(out.get("build_dir", f"build/{self.name}"))
        self.retargeted = self.build_dir / "retargeted.3mf"
        self.retarget_report = self.build_dir / "retarget.json"
        self.part_map = self.build_dir / "part_map.json"
        self.slice_dir = self.build_dir / "slice"
        self.verify_report = self.build_dir / "verify_gcode.json"
        self.printer = d.get("printer", {})
        self.profiles_dir = Path(self.printer.get("profiles_dir", DEFAULT_PROFILES))
        self.cli = self.printer.get("cli", DEFAULT_CLI)
        self.plate = d.get("plate", {})
        self.filaments = d.get("filaments", {})
        self.expect = d.get("expect", {})

    @property
    def scale(self) -> float:
        s = self.data["scale"]
        if s == "fit_plan":
            p = self.build_dir / "fit_plan.json"
            try:
                s = json.loads(p.read_text())["scale"]
            except (OSError, KeyError, json.JSONDecodeError) as e:
                raise JobError(f"scale = \"fit_plan\" but {p} has no usable 'scale': {e}")
        if not isinstance(s, (int, float)) or not (0 < s < 100):
            raise JobError(f"scale must be a positive number or \"fit_plan\", got {s!r}")
        return float(s)

    @property
    def vertex_overrides_dir(self) -> Path | None:
        v = self.data.get("vertex_overrides", False)
        if v is True:
            return self.build_dir / "vertex_overrides"
        if v is False:
            return None
        raise JobError(f"vertex_overrides must be true or false, got {v!r}")


def sliced_object_ids(sliced: Path, order: list[int]) -> dict[int, int]:
    """{object id in the sliced 3MF: object id in the source and retargeted 3MF}.

    BambuStudio renumbers objects and meshes on export, in build-item order (each
    object's parts first, then the object). The ids only survive when the source
    numbering already follows the retargeted build order. The build-item order and
    the component order inside an object do survive, so the k-th build item of the
    sliced file is ``order[k]`` (``retarget.json["order"]``)."""
    import re
    import zipfile

    with zipfile.ZipFile(sliced) as z:
        text = z.read("3D/3dmodel.model").decode("utf-8")
    ids = [int(x) for x in re.findall(r'<item\b[^>]*?\bobjectid="(\d+)"', text[text.rfind("<build"):])]
    if len(ids) != len(order) or len(set(ids)) != len(ids):
        raise JobError(f"{sliced} has build items {ids}; the retarget order is {order}")
    return dict(zip(ids, order))


# ---------------------------------------------------------------- presets

def _read_preset(root: Path, kind: str, name: str) -> dict:
    p = root / kind / f"{name}.json"
    try:
        return json.loads(p.read_text())
    except OSError:
        raise JobError(f"system preset not found: {p}")


def flatten_preset(root: Path, kind: str, name: str, _seen: tuple = ()) -> dict:
    """Resolve a system preset the way PresetBundle.cpp does: parent (``inherits``)
    first, then each ``include`` template in order, then the preset's own keys.

    The BambuStudio CLI resolves neither ``inherits`` nor ``include`` when a preset
    is given with ``--load-settings``; ignoring ``include`` silently leaves the
    generic start/end/change-filament G-code of the common parent in place.
    """
    if name in _seen:
        raise JobError(f"cyclic inherits/include at preset {name}")
    own = _read_preset(root, kind, name)
    parent = own.get("inherits")
    flat = flatten_preset(root, kind, parent, _seen + (name,)) if parent else {}
    inc = own.get("include") or []
    if isinstance(inc, str):
        inc = [inc]
    for t in inc:
        tmpl = flatten_preset(root, kind, t, _seen + (name,))
        flat.update({k: v for k, v in tmpl.items() if k not in ("name", "instantiation", "type", "from", "setting_id")})
    flat.update(own)
    flat.pop("inherits", None)
    flat.pop("include", None)
    return flat


def machine_preset(job: Job) -> dict:
    name = job.printer.get("machine")
    if not name:
        raise JobError("job [printer] lacks 'machine'")
    return flatten_preset(job.profiles_dir, "machine", name)


def source_author_overrides(project_settings: dict) -> dict:
    """Process keys the author changed against the system preset, with their values.

    ``different_settings_to_system[0]`` is the print (process) entry, a ';'-list.
    """
    diff = project_settings.get("different_settings_to_system") or [""]
    keys = [k for k in (diff[0] or "").split(";") if k]
    return {k: project_settings[k] for k in keys if k in project_settings}


def effective_process(job: Job, project_settings: dict) -> tuple[dict, dict]:
    """Flattened process preset + author overrides from the source + job overrides.

    Returns (process, applied) where applied maps every overridden key to
    {"value", "from": "author"|"job"}.
    """
    name = job.printer.get("process")
    if not name:
        raise JobError("job [printer] lacks 'process'")
    proc = flatten_preset(job.profiles_dir, "process", name)
    applied = {}
    job_over = job.printer.get("process_overrides", {})
    for k, v in source_author_overrides(project_settings).items():
        if k in job_over:
            continue
        proc[k] = v
        applied[k] = {"value": v, "from": "author"}
    for k, v in job_over.items():
        proc[k] = v if isinstance(v, (str, list)) else str(v)
        applied[k] = {"value": proc[k], "from": "job"}
    return proc, applied


def num(v) -> float:
    """Preset scalar -> float ('35%' -> 35.0, ['0.4'] -> 0.4)."""
    if isinstance(v, list):
        v = v[0]
    return float(str(v).rstrip("%"))


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")
