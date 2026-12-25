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
    [printer.filament_overrides.<slot>]   # per filament slot (1-based index into [printer] filaments)
    slow_down_layer_time = "12"           # string or number, applied over that slot's filament preset
    [expect]     printer_model, layer_height, filaments = [...]

Filament overrides: one table per slot, e.g. ``[printer.filament_overrides.3]``. A
key must be a setting of that slot's flattened filament preset holding one value
(preset identity keys such as ``name`` or ``compatible_printers`` are not
settings); a process or machine key, an unknown key, a slot outside
``1..len(filaments)`` or a value that is not a string or a number exits 1. The
sliced project stores one value per filament (``filament_settings_id`` order) and
lists the keys in ``different_settings_to_system[slot]``; that list is
``[process, filament 1 .. filament N, printer]`` (BambuStudio.cpp, PresetBundle.cpp).
"""

from __future__ import annotations

import json
import re
import subprocess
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


# Keys of a flattened filament preset that name or select the preset rather than set it.
FILAMENT_IDENTITY_KEYS = frozenset({
    "name", "type", "from", "instantiation", "setting_id", "filament_id", "inherits", "include",
    "filament_settings_id", "compatible_printers", "compatible_printers_condition",
    "compatible_prints", "compatible_prints_condition",
})


def filament_overrides(job: Job) -> dict[int, dict[str, str]]:
    """``[printer.filament_overrides.<slot>]`` validated: {slot (1-based): {key: string value}}."""
    raw = job.printer.get("filament_overrides", {})
    n = len(job.printer.get("filaments") or [])
    if not isinstance(raw, dict):
        raise JobError(f"[printer.filament_overrides] must be a table of slot tables, got {raw!r}")
    out = {}
    for s, table in raw.items():
        if not (s.isdigit() and 1 <= int(s) <= n):
            raise JobError(f"[printer.filament_overrides.{s}]: no filament slot {s}; "
                           f"[printer] filaments has slots 1..{n}")
        if not isinstance(table, dict):
            raise JobError(f"[printer.filament_overrides]: slot {s} must be a table of keys, got {table!r}")
        vals = {}
        for k, v in table.items():
            if isinstance(v, bool) or not isinstance(v, (str, int, float)):
                raise JobError(f"[printer.filament_overrides.{s}] {k}: value must be a string or a number, got {v!r}")
            vals[k] = v if isinstance(v, str) else str(v)
        out[int(s)] = vals
    return dict(sorted(out.items()))


def effective_filament(job: Job, slot: int, process: dict, machine: dict) -> tuple[dict, dict]:
    """Flattened filament preset of ``slot`` + the job's overrides for that slot.

    ``process`` and ``machine`` (flattened presets) only name the kind of a key
    that is not a filament setting. Returns (preset, applied) where applied maps
    every overridden key to {"value", "from": "job"}; a vector key gets a
    one-element list, as in the preset.
    """
    names = job.printer.get("filaments") or []
    name = names[slot - 1]
    flat = flatten_preset(job.profiles_dir, "filament", name)
    applied = {}
    for k, v in filament_overrides(job).get(slot, {}).items():
        where = f"[printer.filament_overrides.{slot}] {k}"
        if k in FILAMENT_IDENTITY_KEYS:
            raise JobError(f"{where}: not a filament setting (preset identity key)")
        if k not in flat:
            kind = "process" if k in process else "machine" if k in machine else None
            if kind:
                raise JobError(f"{where}: not a filament setting ({kind} key)")
            raise JobError(f"{where}: unknown filament key (not in flattened preset {name!r})")
        cur = flat[k]
        if isinstance(cur, list):
            if len(cur) != 1:
                raise JobError(f"{where}: preset {name!r} holds {len(cur)} values; only single-valued keys can be overridden")
            flat[k] = [v]
        else:
            flat[k] = v
        applied[k] = {"value": v, "from": "job"}
    return flat, applied


def filament_slot_value(project_settings: dict, key: str, slot: int):
    """Value of a per-filament ``key`` for 1-based ``slot`` in a sliced project's
    settings, or None unless the project holds one value per filament (the
    length of ``filament_settings_id``), as the CLI writes for single-variant
    filament presets."""
    n = len(project_settings.get("filament_settings_id") or [])
    v = project_settings.get(key)
    if not isinstance(v, list) or len(v) != n or not 1 <= slot <= n:
        return None
    return v[slot - 1]


def num(v) -> float:
    """Preset scalar -> float ('35%' -> 35.0, ['0.4'] -> 0.4)."""
    if isinstance(v, list):
        v = v[0]
    return float(str(v).rstrip("%"))


def tool_version(root: Path = Path(__file__).resolve().parents[1]) -> str | None:
    """Commit (12 digits) of the plugin at ``root``: of its clone, with "-modified"
    when tracked files differ from the commit, else the name of its install
    directory (Claude Code names it after the commit). None if neither tells it."""
    if (root / ".git").exists():
        def git(*args):
            return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout.strip()
        try:
            commit = git("rev-parse", "HEAD")[:12]
            return commit + ("-modified" if git("status", "--porcelain", "--untracked-files=no") else "")
        except (OSError, subprocess.CalledProcessError):
            return None
    return root.name if re.fullmatch(r"[0-9a-f]{12}", root.name) else None


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")
