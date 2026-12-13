import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: end-to-end run on the real file (set E2E_JOB=<job.toml>)")


def notched_strap(half_len=3.0, half_h=2.0, thick=1.7, depth=1.15, floor_hw=0.15, lip_hw=0.6, tilt=0.0,
                  n_a=21, t_step=0.05):
    """Closed strap with a groove across its front, like the ribbon strap of a figure.

    Frame: x = along the groove (|x| <= half_len), z = across it (|z| <= half_h),
    the visible front faces -y. The back face is the plane y = 0; the front is
    y = -(thick + tilt * z - notch(z)), where notch is a trapezoid of depth
    ``depth``: flat floor |z| <= floor_hw, straight walls up to the lips at
    |z| = lip_hw. Faces are outward oriented. Returns (vertices, faces)."""
    t = np.unique(np.round(np.r_[np.arange(-half_h, half_h + 1e-9, t_step), -lip_hw, -floor_hw, floor_hw, lip_hw], 9))
    notch = depth * np.clip((lip_hw - np.abs(t)) / (lip_hw - floor_hw), 0.0, 1.0)
    front = thick + tilt * t - notch
    a = np.linspace(-half_len, half_len, n_a)
    n = len(t)
    v = np.zeros((n_a, 2, n, 3))
    v[:, :, :, 0] = a[:, None, None]
    v[:, :, :, 2] = t[None, None, :]
    v[:, 1, :, 1] = -front[None, :]
    vid = np.arange(n_a * 2 * n).reshape(n_a, 2, n)
    faces, want = [], []

    def quad(p, q, r, s, out):
        faces.extend([[p, q, r], [p, r, s]])
        want.extend([out, out])

    for j in range(n_a - 1):
        for i in range(n - 1):
            quad(vid[j, 0, i], vid[j, 0, i + 1], vid[j + 1, 0, i + 1], vid[j + 1, 0, i], (0, 1.0, 0))
            dt, du = t[i + 1] - t[i], front[i + 1] - front[i]
            quad(vid[j, 1, i], vid[j, 1, i + 1], vid[j + 1, 1, i + 1], vid[j + 1, 1, i], (0, -dt, -du))
        for i, sgn in ((0, -1.0), (n - 1, 1.0)):
            quad(vid[j, 0, i], vid[j, 1, i], vid[j + 1, 1, i], vid[j + 1, 0, i], (0, 0, sgn))
    for j, sgn in ((0, -1.0), (n_a - 1, 1.0)):
        for i in range(n - 1):
            quad(vid[j, 0, i], vid[j, 0, i + 1], vid[j, 1, i + 1], vid[j, 1, i], (sgn, 0, 0))
    vv = v.reshape(-1, 3)
    f = np.array(faces)
    tri = vv[f]
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    flip = (nrm * np.array(want)).sum(1) < 0
    f[flip] = f[flip][:, ::-1]
    return vv, f


@pytest.fixture
def strap():
    return notched_strap
