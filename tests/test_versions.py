"""The tool and slicer versions that made a 3MF: found, recorded per stage, reported.

Run: make test
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import bambu_job as B  # noqa: E402
import gate as G  # noqa: E402
import slice_3mf as S  # noqa: E402
from test_gate import _setup  # noqa: E402

STAGES = ("fit_plan.json", "fit_apply.json", "retarget.json", "slice/slice.json")


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def clone(tmp_path):
    d = tmp_path / "clone"
    (d / "tools").mkdir(parents=True)
    (d / "tools" / "x.py").write_text("1\n")
    git(d, "init", "-q")
    git(d, "add", ".")
    git(d, "commit", "-q", "-m", "c")
    return d


def test_version_of_a_clone_is_its_commit(clone):
    assert B.tool_version(clone) == git(clone, "rev-parse", "HEAD")[:12]


def test_version_of_a_modified_clone_says_so(clone):
    (clone / "tools" / "x.py").write_text("2\n")
    assert B.tool_version(clone) == git(clone, "rev-parse", "HEAD")[:12] + "-modified"


def test_version_of_an_installed_plugin_is_its_directory_name(tmp_path):
    d = tmp_path / "05709d2247db"
    d.mkdir()
    assert B.tool_version(d) == "05709d2247db"


def test_a_repository_around_the_plugin_is_not_its_version(clone):
    d = clone / "05709d2247db"
    d.mkdir()
    assert B.tool_version(d) == "05709d2247db"


def test_version_is_none_when_nothing_tells_it(tmp_path):
    d = tmp_path / "plugin"
    d.mkdir()
    assert B.tool_version(d) is None


def test_slicer_version_comes_from_the_gcode_header(tmp_path):
    g = tmp_path / "p.gcode"
    g.write_text("; HEADER_BLOCK_START\n; BambuStudio 02.09.02.65\n; HEADER_BLOCK_END\nG1 X1\n")
    assert S.slicer_version(g) == "BambuStudio 02.09.02.65"
    g.write_text("; HEADER_BLOCK_START\n; HEADER_BLOCK_END\n; BambuStudio 1\n")
    assert S.slicer_version(g) is None


def report_line(tmp_path, monkeypatch, versions, slicer="BambuStudio 02.09.02.65"):
    job, b = _setup(tmp_path, monkeypatch)
    mt = {n: (b / n).stat().st_mtime for n in ("fit_plan.json", "fit_apply.json")}
    for n, v in versions.items():
        p = b / n
        d = json.loads(p.read_text()) if p.is_file() else {}
        d["tool_version"] = v
        if n == "slice/slice.json":
            d["slicer_version"] = slicer
        p.write_text(json.dumps(d))
    for n, t in mt.items():
        os.utime(b / n, (t, t))
    assert G.main([str(job)]) == 0
    head = (tmp_path / "out/t/report.md").read_text().split("## ")[0]
    return next(l for l in head.splitlines() if l.startswith("- Versiones:"))


def test_report_names_the_versions_that_made_the_file(tmp_path, monkeypatch):
    line = report_line(tmp_path, monkeypatch, dict.fromkeys(STAGES, "05709d2247db"))
    assert line == "- Versiones: bambu-retarget `05709d2247db`; BambuStudio 02.09.02.65."


def test_report_names_each_stage_when_they_ran_with_different_tools(tmp_path, monkeypatch):
    v = dict.fromkeys(STAGES, "05709d2247db") | {"fit_plan.json": "d076af85335c"}
    line = report_line(tmp_path, monkeypatch, v)
    assert "fit_plan `d076af85335c`" in line and "slice `05709d2247db`" in line


def test_report_says_when_a_version_was_not_recorded(tmp_path, monkeypatch):
    line = report_line(tmp_path, monkeypatch, {})
    assert line == "- Versiones: bambu-retarget no registrada; laminador no registrado."
