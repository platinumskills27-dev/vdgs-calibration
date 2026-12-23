"""Disjoint video samples, for repeatability diagnostics only."""

import json
import sys

import numpy as np

from runtime.calibrate import estimate, write_json
from tests.paths import FLEET, TEST_DIR


def check(case):
    folder = TEST_DIR / "results" / case
    video = FLEET / case / "rgb.mp4"
    stand = json.loads((TEST_DIR / "fleet30_stands.json").read_text())[case]
    a = estimate(video, stand=stand)
    b = estimate(video, [37, 112, 187, 262, 337, 412, 487], stand=stand)
    assert not set(a["frames"]).intersection(b["frames"])

    def pose(d):
        return np.array(d["T_stand_from_lidar"])

    P, Q = pose(a), pose(b)
    angle = np.rad2deg(
        np.arccos(np.clip((np.trace(P[:3, :3].T @ Q[:3, :3]) - 1) / 2, -1.0, 1.0))
    )
    delta = np.linalg.norm(P[:3, 3] - Q[:3, 3])
    if not np.isfinite(delta + angle):
        raise ValueError("non-finite output")
    write_json(folder / "extrinsics.json", a)
    write_json(
        folder / "repeatability.json",
        {
            "delta_position_m": float(delta),
            "delta_angle_deg": float(angle),
            "holdout": b,
        },
    )
    print(case, "repeat", round(delta, 3), round(angle, 4), flush=True)


if __name__ == "__main__":
    for case in sys.argv[1:]:
        check(case)
