# /// script
# requires-python = ">=3.13"
# dependencies = ["defusedxml==0.7.1"]
# ///
"""Machine-decidable gate over the sliced output of a job (exit 0 = GO, 1 = NO-GO).

    uv run tools/verify_gcode.py models/<name>/job.toml [--no-reload]

Reads ``build/<name>/slice/{plate_1.gcode, result.json, log.txt, sliced.3mf}``,
``build/<name>/retarget.json`` and the flattened machine preset; writes
``build/<name>/verify_gcode.json``::

    {"go", "checks": [{"name", "ok", "measured", "expected"}], "order": [...],
     "time_s", "grams": {filament: g}, "filaments": [{"id", "colour"}], "plates",
     "reload_ok", "warnings": [{"text", "critical"}]}

What is counted:

* Filament changes = ``M620 S<n>A`` lines (n != 255) AFTER the first
  ``; start printing object`` line. The A1 start G-code loads the first filament
  with its own ``M620 S<initial>A`` before any object (the initial load, not a
  change); the end G-code unloads with ``M620 S255`` (not a change either). Every
  other ``M620 S<n>A`` is one AMS swap, so changes must equal colours - 1.
* Current filament = n of the last ``M620 S<n>A`` (+1 for the 1-based id).
  Extrusion = G1/G2/G3 with E > 0 (Bambu G-code uses relative E).
* Object blocks: ``; start printing object, unique label id: L`` ...
  ``; stop printing object``; label L maps to an object through ``identify_id``
  of the sliced 3MF's model_settings.config. Object height = highest Z of an
  extrusion inside its blocks; XY extents = extrusions inside object blocks.
* Print order: first appearance of each label. It is pinned by the build item
  order written by retarget_3mf.py (see that tool's docstring); the check
  compares it with retarget.json's order.
* Height limit of every object but the last: the limit the slicer's by-object
  rule gives it for the placement written by retarget_3mf.py
  (``retarget.json`` rule.vertical: ``extruder_clearance_height_to_rod`` when a
  later object lies in its Y band, the gantry passing over it, else
  ``extruder_clearance_height_to_lid``). An object with no recorded limit gets
  ``extruder_clearance_height_to_rod`` from the G-code config block.
* Filament colours: the sliced project's ``filament_colour`` equals the job's
  ``[filaments] colours`` and the SOURCE 3MF's ``filament_colour``.
* Reload: the sliced and the retargeted 3MF are loaded by the CLI and re-exported
  (``--info --export-3mf``, no slicing); the re-exported project must have one
  plate and the expected number of filaments.
* Overrides declared for the GUI: every key of ``slice.json`` ``process_overrides``
  is listed in ``different_settings_to_system[0]`` with its value in the project;
  every key of ``filament_overrides`` (per slot) is listed in entry ``slot`` of
  that list ([process, filament 1 .. N, printer]) with its value at the slot's
  position of the per-filament vector. Measured = the keys that are not.
* Slicer warnings: result.json ``warning_message`` and ``[warning]``/``[error]``
  log lines; critical = error level or text about collision, too close/tall,
  empty layer, floating, outside the plate.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import defusedxml.ElementTree as DET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bambu_job import Job, JobError, filament_slot_value, sliced_object_ids, write_json  # noqa: E402

M620 = re.compile(r"^M620 S(\d+)A\b")
START = re.compile(r"^; start printing object, unique label id: (\d+)")
STOP = re.compile(r"^; stop printing object")
MOVE = re.compile(r"^G[0-3]\b")
PARAM = re.compile(r"([XYZE])(-?\d*\.?\d+)")
CRITICAL = re.compile(r"collision|too close|too tall|empty layer|floating|outside|out of", re.I)


def analyse(lines) -> dict:
    """Single pass over G-code lines -> facts used by the checks."""
    header, config = {}, {}
    block = None
    tool = None
    in_obj = None
    first_obj_seen = False
    initial_loads, changes = [], []
    labels_seq = []             # label per object block, in order
    obj_tools = {}              # label -> set of tools extruding
    obj_maxz = {}
    tool_seq = []               # collapsed sequence of tools that extruded
    x = y = z = 0.0
    ext = None                  # [xmin, xmax, ymin, ymax] over object extrusions
    for raw in lines:
        line = raw.rstrip("\n")
        if line.startswith("; HEADER_BLOCK_START"):
            block = "h"; continue
        if line.startswith("; CONFIG_BLOCK_START"):
            block = "c"; continue
        if line.startswith("; HEADER_BLOCK_END") or line.startswith("; CONFIG_BLOCK_END"):
            block = None; continue
        if block == "h":
            if ":" in line:
                k, v = line[2:].split(":", 1)
                header[k.strip()] = v.strip()
            continue
        if block == "c":
            if " = " in line:
                k, v = line[2:].split(" = ", 1)
                config[k.strip()] = v
            continue
        m = M620.match(line)
        if m:
            n = int(m.group(1))
            if n != 255:
                (changes if first_obj_seen else initial_loads).append(n + 1)
                tool = n + 1
            continue
        m = START.match(line)
        if m:
            in_obj = int(m.group(1))
            first_obj_seen = True
            if not labels_seq or labels_seq[-1] != in_obj:
                labels_seq.append(in_obj)
            continue
        if STOP.match(line):
            in_obj = None
            continue
        if MOVE.match(line):
            code = line.split(";", 1)[0]
            p = dict(PARAM.findall(code[2:]))
            x = float(p.get("X", x)); y = float(p.get("Y", y)); z = float(p.get("Z", z))
            e = float(p.get("E", 0))
            if e > 0 and tool is not None:
                if not tool_seq or tool_seq[-1] != tool:
                    tool_seq.append(tool)
                if in_obj is not None:
                    obj_tools.setdefault(in_obj, set()).add(tool)
                    obj_maxz[in_obj] = max(obj_maxz.get(in_obj, 0.0), z)
                    if ext is None:
                        ext = [x, x, y, y]
                    else:
                        ext = [min(ext[0], x), max(ext[1], x), min(ext[2], y), max(ext[3], y)]
    return {"header": header, "config": config, "initial_loads": initial_loads, "changes": changes,
            "labels_seq": labels_seq, "obj_tools": {k: sorted(v) for k, v in obj_tools.items()},
            "obj_maxz": obj_maxz, "tool_seq": tool_seq, "extents": ext}


def _chk(name, ok, measured, expected):
    return {"name": name, "ok": bool(ok), "measured": measured, "expected": expected}


def checks_from(a: dict, ctx: dict) -> list[dict]:
    """ctx: printer_model, layer_height, filaments (expected ids), label_to_object,
    expected_order (object ids), height_limits ({object id: mm}, optional),
    predicted_max_height, start_marker (optional),
    plate (w, h) fallback."""
    cfg, out = a["config"], []
    out.append(_chk("printer_model", cfg.get("printer_model") == ctx["printer_model"],
                    cfg.get("printer_model"), ctx["printer_model"]))
    lh = float(cfg.get("layer_height", "nan"))
    out.append(_chk("layer_height", abs(lh - ctx["layer_height"]) < 1e-6, lh, ctx["layer_height"]))
    if ctx.get("start_marker"):
        out.append(_chk("machine_start_gcode_from_preset", ctx["start_marker"] in ctx.get("gcode_text_head", ""),
                        "present" if ctx["start_marker"] in ctx.get("gcode_text_head", "") else "absent",
                        ctx["start_marker"]))
    used = sorted({t for ts in a["obj_tools"].values() for t in ts})
    exp_f = sorted(ctx["filaments"])
    out.append(_chk("filaments_used", used == exp_f, used, exp_f))
    out.append(_chk("filament_changes", len(a["changes"]) == len(exp_f) - 1,
                    {"count": len(a["changes"]), "sequence": a["changes"], "initial_load": a["initial_loads"]},
                    len(exp_f) - 1))
    ts = a["tool_seq"]
    out.append(_chk("filament_blocks_contiguous", len(ts) == len(set(ts)), ts, "each filament once"))
    ls = a["labels_seq"]
    out.append(_chk("objects_contiguous", len(ls) == len(set(ls)), ls, "each object once"))
    multi = {k: v for k, v in a["obj_tools"].items() if len(v) != 1}
    out.append(_chk("object_filament_constant", not multi, a["obj_tools"], "one filament per object"))
    l2o = ctx["label_to_object"]
    order = [l2o.get(l, f"label {l}") for l in ls]
    out.append(_chk("print_order_pinned", order == ctx["expected_order"], order, ctx["expected_order"]))
    heights = [a["obj_maxz"].get(l, 0.0) for l in ls]
    tallest_last = bool(heights) and heights[-1] >= max(heights)
    out.append(_chk("tallest_last", tallest_last, [round(h, 3) for h in heights], "last is the maximum"))
    rod = float(cfg.get("extruder_clearance_height_to_rod", "nan"))
    hl = ctx.get("height_limits", {})
    early = [{"object": o, "height": round(h, 3), "limit": float(hl.get(o, rod))} for o, h in zip(order[:-1], heights[:-1])]
    out.append(_chk("earlier_objects_below_height_limit", all(e["height"] <= e["limit"] + 1e-9 for e in early), early,
                    "height <= limit (rod height if a later object is in its Y band, else lid height)"))
    mz = float(a["header"].get("max_z_height", "nan"))
    pred = ctx["predicted_max_height"]
    out.append(_chk("max_z_matches_tallest", abs(mz - pred) <= ctx["layer_height"] + 1e-6,
                    mz, f"{pred:.3f} +/- {ctx['layer_height']}"))
    area = cfg.get("printable_area")
    if area:
        pts = [tuple(float(c) for c in p.split("x")) for p in area.split(",")]
        w, h = max(p[0] for p in pts), max(p[1] for p in pts)
    else:
        w, h = ctx["plate"]
    e = a["extents"]
    inside = e is not None and e[0] >= 0 and e[2] >= 0 and e[1] <= w and e[3] <= h
    out.append(_chk("xy_inside_plate", inside, [round(v, 3) for v in e] if e else None, f"[0,{w}] x [0,{h}]"))
    return out


def warnings_from(result: dict, log_text: str) -> list[dict]:
    ws = []
    for p in result.get("sliced_plates", []):
        if p.get("warning_message"):
            ws.append({"text": p["warning_message"], "critical": bool(CRITICAL.search(p["warning_message"]))})
    for line in log_text.splitlines():
        m = re.search(r"\[(warning|error)\]\s*(.*)$", line)
        if m:
            ws.append({"text": m.group(2).strip(), "critical": m.group(1) == "error" or bool(CRITICAL.search(m.group(2)))})
    return ws


def project_counts(path: Path) -> dict:
    """Plates (``<plate>`` in model_settings.config) and filaments
    (``filament_colour`` in project_settings.config) of a project 3MF."""
    with zipfile.ZipFile(path) as z:
        ms = DET.fromstring(z.read("Metadata/model_settings.config"))
        proj = json.loads(z.read("Metadata/project_settings.config"))
    return {"plates": len(ms.findall("plate")), "filaments": len(proj.get("filament_colour", []))}


def reload_3mf(cli: str, path: Path, outdir: Path, n_filaments: int) -> dict:
    """Load ``path`` with the CLI and re-export it (``--export-3mf``, no slicing);
    the CLI's ``--info`` output only lists per-object mesh statistics, so the plate
    and filament counts are read from the re-exported project. OK = exit 0,
    return_code 0, one plate, ``n_filaments`` filaments."""
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / "reloaded.3mf"
    for stale in (out, outdir / "result.json"):
        if stale.exists():
            stale.unlink()  # outputs of an earlier run of this function
    with (outdir / "log.txt").open("w") as lf:
        rc = subprocess.run([cli, "--info", "--export-3mf", out.name, "--outputdir", str(outdir.resolve()),
                             str(path.resolve())], stdout=lf, stderr=subprocess.STDOUT, timeout=600).returncode
    try:
        code = json.loads((outdir / "result.json").read_text()).get("return_code")
    except (OSError, json.JSONDecodeError):
        code = None
    counts = {"plates": None, "filaments": None}
    if out.is_file():
        try:
            counts = project_counts(out)
        except (KeyError, zipfile.BadZipFile, json.JSONDecodeError):
            pass
    ok = rc == 0 and code == 0 and counts["plates"] == 1 and counts["filaments"] == n_filaments
    return {"file": str(path), "exit": rc, "return_code": code, **counts, "expected_filaments": n_filaments, "ok": ok}


def undeclared_overrides(proj: dict, summary: dict | None) -> list[str] | None:
    """Overrides of ``slice.json`` (``summary``) that the GUI would drop: a process
    key not listed in ``different_settings_to_system[0]`` or whose project value
    differs; a filament key (``"filament <slot>: <key>"``) not listed in entry
    ``slot`` of that list ([process, filament 1 .. N, printer]) or whose value for
    the slot differs. None without a summary."""
    if summary is None:
        return None
    diff = proj.get("different_settings_to_system") or [""]
    listed = set((diff[0] or "").split(";"))
    out = sorted(k for k, v in summary.get("process_overrides", {}).items()
                 if k not in listed or proj.get(k) != v["value"])
    n = len(proj.get("filament_settings_id") or [])
    for slot, kv in summary.get("filament_overrides", {}).items():
        s = int(slot)
        fl = set((diff[s] or "").split(";")) if len(diff) == n + 2 and 1 <= s <= n else set()
        out += [f"filament {s}: {k}" for k, v in kv.items()
                if k not in fl or filament_slot_value(proj, k, s) != v["value"]]
    return out


def verify(job: Job, reload: bool = True) -> dict:
    sd = job.slice_dir
    gcode, sliced, res_p = sd / "plate_1.gcode", sd / "sliced.3mf", sd / "result.json"
    for p in (gcode, sliced, res_p, job.retarget_report):
        if not p.is_file():
            raise JobError(f"{p} not found; run retarget and slice first")
    rt = json.loads(job.retarget_report.read_text())
    result = json.loads(res_p.read_text())
    z = zipfile.ZipFile(sliced)
    ms = DET.fromstring(z.read("Metadata/model_settings.config"))
    plates = ms.findall("plate")
    to_source = sliced_object_ids(sliced, rt["order"])  # the slicer renumbers objects on export
    l2o = {}
    for mi in ms.iter("model_instance"):
        md = {m.get("key"): m.get("value") for m in mi.findall("metadata")}
        if int(md["object_id"]) not in to_source:
            raise JobError(f"{sliced}: model_instance of object {md['object_id']} has no build item")
        l2o[int(md["identify_id"])] = to_source[int(md["object_id"])]
    proj = json.loads(z.read("Metadata/project_settings.config"))
    start_marker = None
    mpath = sd / "presets" / "machine.json"
    if mpath.is_file():
        sg = json.loads(mpath.read_text()).get("machine_start_gcode", "")
        start_marker = next((l for l in sg.splitlines() if l.strip()), None)
    with gcode.open(errors="replace") as f:
        a = analyse(f)
    with gcode.open(errors="replace") as f:
        head = "".join(line for _, line in zip(range(4000), f) if not line.startswith("; machine_start_gcode ="))
    ctx = {"printer_model": job.expect.get("printer_model"), "layer_height": float(job.expect["layer_height"]),
           "filaments": job.expect.get("filaments") or sorted({o["filament"] for o in rt["objects"]}),
           "label_to_object": l2o, "expected_order": rt["order"],
           "height_limits": {v["id"]: v["limit"] for v in rt["rule"]["vertical"]},
           "predicted_max_height": max(o["height"] for o in rt["objects"]),
           "start_marker": start_marker, "gcode_text_head": head, "plate": rt["plate"]["size"]}
    checks = checks_from(a, ctx)
    colours = proj.get("filament_colour", [])
    exp_col = job.filaments.get("colours", [])
    checks.append(_chk("filament_colours", [c.upper() for c in colours] == [c.upper() for c in exp_col], colours, exp_col))
    with zipfile.ZipFile(job.source) as zs:
        src_col = json.loads(zs.read("Metadata/project_settings.config")).get("filament_colour", [])
    checks.append(_chk("filament_colours_source", [c.upper() for c in colours] == [c.upper() for c in src_col],
                       colours, src_col))
    checks.append(_chk("one_plate", len(plates) == 1, len(plates), 1))
    ps = None
    if plates:
        ps = next((m.get("value") for m in plates[0].findall("metadata") if m.get("key") == "print_sequence"), None)
    checks.append(_chk("print_sequence", proj.get("print_sequence") == "by object",
                       {"project": proj.get("print_sequence"), "plate": ps}, "by object"))
    sj = sd / "slice.json"
    summary = json.loads(sj.read_text()) if sj.is_file() else None
    applied = None if summary is None else summary.get("process_overrides", {})
    undeclared = undeclared_overrides(proj, summary)
    checks.append(_chk("overrides_declared_for_gui", undeclared == [] and bool(applied), undeclared, []))
    checks.append(_chk("slicer_return_code", result.get("return_code") == 0, result.get("return_code"), 0))
    log_text = (sd / "log.txt").read_text(errors="replace") if (sd / "log.txt").is_file() else ""
    warns = warnings_from(result, log_text)
    checks.append(_chk("no_critical_warnings", not any(w["critical"] for w in warns),
                       [w["text"] for w in warns if w["critical"]], []))
    reload_ok = None
    reloads = []
    if reload:
        n_fil = len(exp_col) or len(ctx["filaments"])
        reloads = [reload_3mf(job.cli, sliced, job.build_dir / "reload" / "sliced", n_fil),
                   reload_3mf(job.cli, job.retargeted, job.build_dir / "reload" / "retargeted", n_fil)]
        reload_ok = all(r["ok"] for r in reloads)
        checks.append(_chk("reload_ok", reload_ok, reloads,
                           f"both reload and re-export: exit 0, return_code 0, 1 plate, {n_fil} filaments"))
    plate = (result.get("sliced_plates") or [{}])[0]
    grams = {str(f["id"]): round(f["total_used_g"], 3) for f in plate.get("filaments", [])}
    order = []
    for l in a["labels_seq"]:
        oid = l2o.get(l)
        fil = (a["obj_tools"].get(l) or [None])[0]
        order.append({"label": l, "object_id": oid, "filament": fil,
                      "colour": colours[fil - 1] if fil and fil <= len(colours) else None,
                      "height": round(a["obj_maxz"].get(l, 0.0), 3)})
    report = {"go": all(c["ok"] for c in checks), "checks": checks, "order": order,
              "time_s": plate.get("total_predication"), "time_header": a["header"].get("model printing time"),
              "grams": grams, "filaments": [{"id": i + 1, "colour": c} for i, c in enumerate(colours)],
              "plates": len(plates), "reload_ok": reload_ok, "warnings": warns,
              "filament_change_times_result_json": plate.get("filament_change_times")}
    write_json(job.verify_report, report)
    return report


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("job")
    ap.add_argument("--no-reload", action="store_true", help="skip the CLI reload of both 3MFs")
    a = ap.parse_args(argv)
    job = Job(a.job)
    r = verify(job, reload=not a.no_reload)
    print(f"{'check':34} {'ok':4} measured / expected")
    for c in r["checks"]:
        m = json.dumps(c["measured"], ensure_ascii=False)
        if len(m) > 90:
            m = m[:87] + "..."
        print(f"{c['name']:34} {'yes' if c['ok'] else 'NO':4} {m} / {c['expected']}")
    print("order:", " -> ".join(f"obj {o['object_id']} (fil {o['filament']} {o['colour']}, {o['height']} mm)" for o in r["order"]))
    t = r["time_s"]
    print(f"time: {t:.0f} s ({t / 3600:.2f} h)" if t else "time: n/a", "| grams:", r["grams"])
    for w in r["warnings"]:
        print(f"warning [{'critical' if w['critical'] else 'non-critical'}]: {w['text']}")
    print("GO" if r["go"] else "NO-GO")
    return 0 if r["go"] else 1


if __name__ == "__main__":
    sys.exit(main())
