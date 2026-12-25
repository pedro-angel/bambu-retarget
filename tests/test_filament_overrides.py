"""Tests for per-filament-slot overrides: ``[printer.filament_overrides.<slot>]``.

Covers the job table (bambu_job.filament_overrides), the preset change
(bambu_job.effective_filament), the GUI declaration in the sliced project
(slice_3mf.declare_overrides), the verification (verify_gcode.undeclared_overrides)
and slice_3mf.slice_job wired to a fake CLI.
"""

import json
import zipfile
from pathlib import Path

import pytest

import bambu_job
import slice_3mf
import verify_gcode as vg
from bambu_job import Job, JobError

FIL = {"name": "F", "type": "filament", "from": "system", "instantiation": "true", "setting_id": "S1",
       "filament_id": "GF1", "compatible_printers": ["M"], "filament_settings_id": [""],
       "slow_down_layer_time": ["6"], "slow_down_min_speed": ["20"], "filament_extruder_variant": ["Direct Drive Standard"],
       "filament_idle_travel_cooling_enabled": "1",
       "filament_dev_ams_drying_temperature": ["45", "45"]}


def make_profiles(root: Path):
    for kind in ("machine", "process", "filament"):
        (root / kind).mkdir(parents=True)
    (root / "machine" / "M.json").write_text(json.dumps({"name": "M", "printer_model": "Test",
                                                         "extruder_clearance_height_to_rod": "25"}))
    (root / "process" / "P.json").write_text(json.dumps({"name": "P", "layer_height": "0.08"}))
    (root / "filament" / "base.json").write_text(json.dumps({k: v for k, v in FIL.items() if k != "name"} | {"name": "base"}))
    (root / "filament" / "F.json").write_text(json.dumps({"name": "F", "inherits": "base"}))


def make_job(tmp: Path, table: str = "", n: int = 2) -> Job:
    make_profiles(tmp / "profiles")
    src = tmp / "src.3mf"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("Metadata/project_settings.config", json.dumps({"different_settings_to_system": ["", "", "", ""]}))
    fil = ", ".join(['"F"'] * n)
    col = ", ".join(['"#FFFFFF"'] * n)
    (tmp / "job.toml").write_text(f'''
name = "t"
source = "{src}"
scale = 0.5
[output]
build_dir = "{tmp / 'build'}"
[filaments]
colours = [{col}]
[printer]
profiles_dir = "{tmp / 'profiles'}"
machine = "M"
process = "P"
filaments = [{fil}]
[printer.process_overrides]
print_sequence = "by object"
{table}
[expect]
layer_height = 0.08
''')
    return Job(tmp / "job.toml")


def raises_with(capsys, fn, *words):
    with pytest.raises(JobError) as e:
        fn()
    assert e.value.code == 1
    err = capsys.readouterr().err
    assert err.count("\n") == 1, err  # one line
    for w in words:
        assert w in err, err
    return err


# ------------------------------------------------------------------ job table

def test_no_table_means_no_overrides(tmp_path):
    assert bambu_job.filament_overrides(make_job(tmp_path)) == {}


def test_table_keyed_by_slot_values_as_strings(tmp_path):
    job = make_job(tmp_path, '[printer.filament_overrides.2]\nslow_down_layer_time = 12\nslow_down_min_speed = "10"\n')
    assert bambu_job.filament_overrides(job) == {2: {"slow_down_layer_time": "12", "slow_down_min_speed": "10"}}


@pytest.mark.parametrize("slot", ["0", "3", "x", "-1"])
def test_slot_that_does_not_exist_fails(tmp_path, capsys, slot):
    job = make_job(tmp_path, f'[printer.filament_overrides."{slot}"]\nslow_down_layer_time = "12"\n')
    raises_with(capsys, lambda: bambu_job.filament_overrides(job), "slot", slot)


@pytest.mark.parametrize("value", ["true", '["12"]', "{ a = 1 }"])
def test_value_that_is_not_string_or_number_fails(tmp_path, capsys, value):
    job = make_job(tmp_path, f'[printer.filament_overrides.1]\nslow_down_layer_time = {value}\n')
    raises_with(capsys, lambda: bambu_job.filament_overrides(job), "slow_down_layer_time")


def test_slot_that_is_not_a_table_fails(tmp_path, capsys):
    job = make_job(tmp_path, '[printer.filament_overrides]\n1 = "12"\n')
    raises_with(capsys, lambda: bambu_job.filament_overrides(job), "slot 1")


# ------------------------------------------------------------------ preset change

def test_effective_filament_without_overrides_is_the_flattened_preset(tmp_path):
    job = make_job(tmp_path)
    flat, applied = bambu_job.effective_filament(job, 1, {}, {})
    assert flat == bambu_job.flatten_preset(job.profiles_dir, "filament", "F") and applied == {}


def test_effective_filament_applies_vector_and_scalar_keys(tmp_path):
    job = make_job(tmp_path, '[printer.filament_overrides.2]\nslow_down_layer_time = 12\n'
                             'filament_idle_travel_cooling_enabled = "0"\n')
    flat, applied = bambu_job.effective_filament(job, 2, {}, {})
    assert flat["slow_down_layer_time"] == ["12"] and flat["filament_idle_travel_cooling_enabled"] == "0"
    assert flat["slow_down_min_speed"] == ["20"]
    assert applied == {"slow_down_layer_time": {"value": "12", "from": "job"},
                       "filament_idle_travel_cooling_enabled": {"value": "0", "from": "job"}}
    other, none = bambu_job.effective_filament(job, 1, {}, {})
    assert other["slow_down_layer_time"] == ["6"] and none == {}


def test_unknown_key_fails(tmp_path, capsys):
    job = make_job(tmp_path, '[printer.filament_overrides.1]\nslow_down_layer_tme = "12"\n')
    raises_with(capsys, lambda: bambu_job.effective_filament(job, 1, {"layer_height": "0.08"}, {}),
                "unknown", "slow_down_layer_tme")


@pytest.mark.parametrize("key,kind", [("layer_height", "process"), ("printer_model", "machine"),
                                      ("name", "identity"), ("compatible_printers", "identity")])
def test_key_that_is_not_a_filament_setting_fails(tmp_path, capsys, key, kind):
    job = make_job(tmp_path, f'[printer.filament_overrides.1]\n{key} = "x"\n')
    raises_with(capsys, lambda: bambu_job.effective_filament(job, 1, {"layer_height": "0.08"},
                                                             {"printer_model": "Test"}),
                "not a filament setting", key, kind)


def test_multi_valued_key_fails(tmp_path, capsys):
    job = make_job(tmp_path, '[printer.filament_overrides.1]\nfilament_dev_ams_drying_temperature = "50"\n')
    raises_with(capsys, lambda: bambu_job.effective_filament(job, 1, {}, {}),
                "filament_dev_ams_drying_temperature", "2 values")


# ------------------------------------------------------------------ project values and GUI declaration

def project(tmp, cfg) -> Path:
    p = tmp / "s.3mf"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("Metadata/project_settings.config", json.dumps(cfg))
        z.writestr("Metadata/plate_1.gcode", "G1 X1\n")
    return p


def read_cfg(p: Path) -> dict:
    with zipfile.ZipFile(p) as z:
        return json.loads(z.read("Metadata/project_settings.config"))


CFG = {"enable_support": "1", "filament_settings_id": ["F", "F", "F"],
       "slow_down_layer_time": ["6", "6", "12"], "slow_down_min_speed": ["20", "20", "10"],
       "different_settings_to_system": ["enable_prime_tower", "", "", "", "x"]}


def test_filament_slot_value_one_value_per_filament():
    assert bambu_job.filament_slot_value(CFG, "slow_down_layer_time", 3) == "12"
    assert bambu_job.filament_slot_value(CFG, "slow_down_layer_time", 4) is None
    assert bambu_job.filament_slot_value(dict(CFG, slow_down_layer_time=["6"] * 6), "slow_down_layer_time", 3) is None
    assert bambu_job.filament_slot_value(CFG, "enable_support", 1) is None


def test_declare_filament_overrides_in_the_slot_entry(tmp_path):
    p = project(tmp_path, CFG)
    listed = slice_3mf.declare_overrides(p, ["enable_support"],
                                         {3: {"slow_down_layer_time": "12", "slow_down_min_speed": "10"}})
    assert listed == ["enable_prime_tower", "enable_support"]
    out = read_cfg(p)
    # [process, filament 1, filament 2, filament 3, printer]
    assert out["different_settings_to_system"] == ["enable_prime_tower;enable_support", "", "",
                                                   "slow_down_layer_time;slow_down_min_speed", "x"]
    assert out["slow_down_layer_time"] == ["6", "6", "12"]


def test_declare_keeps_existing_filament_entry(tmp_path):
    p = project(tmp_path, dict(CFG, different_settings_to_system=["", "", "", "fan_max_speed", ""]))
    slice_3mf.declare_overrides(p, [], {3: {"slow_down_layer_time": "12"}})
    assert read_cfg(p)["different_settings_to_system"][3] == "fan_max_speed;slow_down_layer_time"


def test_declare_without_filament_overrides_leaves_filament_entries(tmp_path):
    p = project(tmp_path, CFG)
    slice_3mf.declare_overrides(p, ["enable_support"])
    assert read_cfg(p)["different_settings_to_system"] == ["enable_prime_tower;enable_support", "", "", "", "x"]


def test_declare_fails_when_the_cli_did_not_store_the_value(tmp_path, capsys):
    p = project(tmp_path, CFG)
    raises_with(capsys, lambda: slice_3mf.declare_overrides(p, [], {2: {"slow_down_layer_time": "12"}}),
                "filament 2", "slow_down_layer_time")


def test_declare_fails_on_unexpected_list_length(tmp_path, capsys):
    p = project(tmp_path, dict(CFG, different_settings_to_system=["", "", ""]))
    raises_with(capsys, lambda: slice_3mf.declare_overrides(p, [], {3: {"slow_down_layer_time": "12"}}),
                "different_settings_to_system")


# ------------------------------------------------------------------ verification

SUMMARY = {"process_overrides": {"enable_support": {"value": "1", "from": "author"}},
           "filament_overrides": {"3": {"slow_down_layer_time": {"value": "12", "from": "job"}}}}


def test_verify_declared_filament_override_passes():
    proj = dict(CFG, different_settings_to_system=["enable_support", "", "", "slow_down_layer_time", ""])
    assert vg.undeclared_overrides(proj, SUMMARY) == []


def test_verify_undeclared_filament_override_fails():
    proj = dict(CFG, different_settings_to_system=["enable_support", "", "slow_down_layer_time", "", ""])
    assert vg.undeclared_overrides(proj, SUMMARY) == ["filament 3: slow_down_layer_time"]


def test_verify_filament_override_value_not_in_project_fails():
    proj = dict(CFG, slow_down_layer_time=["6", "6", "6"],
                different_settings_to_system=["enable_support", "", "", "slow_down_layer_time", ""])
    assert vg.undeclared_overrides(proj, SUMMARY) == ["filament 3: slow_down_layer_time"]


def test_verify_filament_override_with_short_list_fails():
    proj = dict(CFG, different_settings_to_system=["enable_support", "", "", "slow_down_layer_time"])
    assert vg.undeclared_overrides(proj, SUMMARY) == ["filament 3: slow_down_layer_time"]


def test_verify_without_filament_overrides_as_before():
    s = {"process_overrides": SUMMARY["process_overrides"]}
    assert vg.undeclared_overrides(dict(CFG, different_settings_to_system=["enable_support"]), s) == []
    assert vg.undeclared_overrides(dict(CFG, different_settings_to_system=[""]), s) == ["enable_support"]
    assert vg.undeclared_overrides(CFG, None) is None


# ------------------------------------------------------------------ slice_job with a fake CLI

def fake_cli(cmd, stdout, stderr, timeout):
    """Builds the project the way the CLI does: one value per filament for each
    filament key, the list [process, filaments..., printer] with empty filament entries."""
    out = Path(cmd[cmd.index("--outputdir") + 1])
    fils = [json.loads(Path(p).read_text()) for p in cmd[cmd.index("--load-filaments") + 1].split(";")]
    cfg = {"filament_settings_id": [f["name"] for f in fils], "print_sequence": "by object"}
    for k in ("slow_down_layer_time", "slow_down_min_speed"):
        cfg[k] = [f[k][0] for f in fils]
    cfg["different_settings_to_system"] = ["enable_prime_tower"] + [""] * len(fils) + [""]
    with zipfile.ZipFile(out / cmd[cmd.index("--export-3mf") + 1], "w") as z:
        z.writestr("Metadata/project_settings.config", json.dumps(cfg))
    (out / "plate_1.gcode").write_text("; HEADER_BLOCK_START\n; BambuStudio 02.09.02.65\n; HEADER_BLOCK_END\n"
                                       "; CONFIG_BLOCK_START\n; layer_height = 0.08\n; CONFIG_BLOCK_END\n")
    (out / "result.json").write_text(json.dumps({"return_code": 0}))
    return type("R", (), {"returncode": 0})()


def sliced_job(tmp_path, monkeypatch, table=""):
    job = make_job(tmp_path, table)
    job.retargeted.parent.mkdir(parents=True)
    job.retargeted.write_bytes(b"3mf")
    monkeypatch.setattr(slice_3mf, "tool_version", lambda: "05709d2247db")  # it runs git, not the fake CLI
    monkeypatch.setattr(slice_3mf.subprocess, "run", fake_cli)
    return job, slice_3mf.slice_job(job)


def test_slice_job_applies_and_declares_filament_overrides(tmp_path, monkeypatch):
    job, s = sliced_job(tmp_path, monkeypatch, '[printer.filament_overrides.2]\nslow_down_layer_time = "12"\n')
    pre = job.slice_dir / "presets"
    assert json.loads((pre / "filament_2.json").read_text())["slow_down_layer_time"] == ["12"]
    assert json.loads((pre / "filament_1.json").read_text())["slow_down_layer_time"] == ["6"]
    cfg = read_cfg(job.slice_dir / "sliced.3mf")
    assert cfg["slow_down_layer_time"] == ["6", "12"]
    assert cfg["different_settings_to_system"] == ["enable_prime_tower;print_sequence", "", "slow_down_layer_time", ""]
    assert s["filament_overrides"] == {"2": {"slow_down_layer_time": {"value": "12", "from": "job"}}}
    assert s["declared_filament_overrides"] == {"2": ["slow_down_layer_time"]}
    assert vg.undeclared_overrides(cfg, json.loads((job.slice_dir / "slice.json").read_text())) == []


def test_slice_job_without_table_writes_what_it_wrote_before(tmp_path, monkeypatch):
    job, s = sliced_job(tmp_path, monkeypatch)
    assert "filament_overrides" not in s and "declared_filament_overrides" not in s
    flat = bambu_job.flatten_preset(job.profiles_dir, "filament", "F")
    for i in (1, 2):
        assert (job.slice_dir / "presets" / f"filament_{i}.json").read_text() == json.dumps(flat, indent=1) + "\n"
    assert read_cfg(job.slice_dir / "sliced.3mf")["different_settings_to_system"] == \
        ["enable_prime_tower;print_sequence", "", "", ""]


def test_slice_job_records_the_tool_and_slicer_versions(tmp_path, monkeypatch):
    job, _ = sliced_job(tmp_path, monkeypatch)
    s = json.loads((job.slice_dir / "slice.json").read_text())
    assert (s["tool_version"], s["slicer_version"]) == ("05709d2247db", "BambuStudio 02.09.02.65")


def test_slice_job_fails_before_the_cli_on_a_bad_key(tmp_path, monkeypatch, capsys):
    def no_cli(*a, **k):
        raise AssertionError("CLI must not run")
    job = make_job(tmp_path, '[printer.filament_overrides.1]\nlayer_height = "0.1"\n')
    job.retargeted.parent.mkdir(parents=True)
    job.retargeted.write_bytes(b"3mf")
    monkeypatch.setattr(slice_3mf.subprocess, "run", no_cli)
    raises_with(capsys, lambda: slice_3mf.slice_job(job), "not a filament setting", "layer_height")
