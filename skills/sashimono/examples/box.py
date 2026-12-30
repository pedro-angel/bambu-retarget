# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.5", "scipy==1.18.1", "manifold3d==4.0.0"]
# ///
"""A box of four boards with dovetailed corners: several joints in one design.

    uv run box.py OUT_FOLDER

Copy it and change the boards and the joints; the checks stay the same.
"""
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve()
root = here.parents[3] if (here.parents[3] / "tools").is_dir() else Path(
    subprocess.check_output(["bambu-retarget", "root"], text=True).strip())
sys.path.insert(0, str(root / "tools"))

import joinery_core as c                                    # noqa: E402
import joinery_strength as strength                         # noqa: E402
import sashimono                                            # noqa: E402
from joinery_catalog import build                           # noqa: E402

WIDTH, DEPTH, HEIGHT, BOARD = 120.0, 80.0, 40.0, 6.0        # outside, mm
PLAY, PLAY_UP = 0.10, 0.20


def design():
    w, d, t = WIDTH / 2, DEPTH / 2, BOARD
    # every board lies on its outer face when printed; no `end=`, because
    # each one is held at both ends
    bars = [
        c.Part("back", c.box(-w, w, d - t, d, 0, HEIGHT), -c.Y),
        c.Part("front", c.box(-w, w, -d, t - d, 0, HEIGHT), c.Y),
        c.Part("right", c.box(w - t, w, -d, d, 0, HEIGHT), -c.X),
        c.Part("left", c.box(-w, t - w, -d, d, 0, HEIGHT), c.X)]
    corner = build("through-dovetail", t=t, h=HEIGHT)
    placed = [(corner, c.place((sx * (w - t), sy * (d - t), 0),
                               x=sx * c.X, y=sy * c.Y),
               {"a": "back" if sy > 0 else "front",
                "b": "right" if sx > 0 else "left"})
              for sx in (1, -1) for sy in (1, -1)]
    return c.compose(
        bars, placed, ground=("back", "front"), load="left", away=-c.X, up=c.Z,
        apart=[(["back"], [(0, t + 5, 0)]), (["front"], [(0, -t - 5, 0)]),
               (["left"], [(-10, 0, 0)])], play=PLAY, play_up=PLAY_UP)


def main(folder):
    box, parts = design()
    if not sashimono.tell(sashimono.checks(box, parts, PLAY, PLAY_UP)):
        return 1
    s = strength.Strength(box, solids=parts, cell=0.8)
    for plastic in strength.PLASTICS:
        # force in N, moment in N mm, and where the force acts
        r = s.under(c.X * -100, c.X * 0, plastic, (-WIDTH / 2, 0, HEIGHT / 2))
        breaks = 100 / r["use"]
        print(f"      {plastic}: the left board, pulled outwards in its "
              f"middle, breaks at {breaks:.0f} N ({sashimono.why(r)}); "
              f"lasting: {breaks * strength.ADVICE['lasting']:.0f} N")
    sashimono.write_all(folder, "box", box, parts, "Box with through-dovetail "
                        "corners", {"basis": sashimono.ESTIMATE}, [])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
