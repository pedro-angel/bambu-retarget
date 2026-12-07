import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: end-to-end run on the real file (set E2E_JOB=<job.toml>)")
