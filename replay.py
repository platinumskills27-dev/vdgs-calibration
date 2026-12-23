"""Re-run every MP4 using an isolated 5-file estimator. Demand identical numerical results."""

import hashlib
import json
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from calibrate import ROOT, fingerprint, write_json


def replay(cases):
    random.Random(321).shuffle(cases)
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        folder = Path(tmp)
        for file in (
            "vision.py",
            "calibrate.py",
            "sensors.json",
            "fleet30.json",
            "stand_library.json",
        ):
            shutil.copyfile(ROOT / file, folder / file)
        for k, case in enumerate(cases):
            clean = folder / "anonymous" / f"video_{k:03d}"
            clean.mkdir(parents=True)
            src = ROOT.parent / "08_Exports/Fleet30" / case / "rgb.mp4"
            shutil.copyfile(src, clean / "rgb.mp4")
        subprocess.run(
            [sys.executable, "calibrate.py", "--fleet", "anonymous", "--output", "out"],
            cwd=tmp,
            check=True,
        )
        report = {}
        for k, case in enumerate(cases):
            isolated = json.loads(
                (folder / "out" / f"video_{k:03d}" / "extrinsics.json").read_text()
            )
            expected = json.loads(
                (ROOT / "results" / case / "extrinsics.json").read_text()
            )
            if (
                isolated["algorithm_sha256"] != fingerprint()
                or isolated["frame_sha256"] != expected["frame_sha256"]
            ):
                raise RuntimeError(f"Source changed {case}")
            diff = np.max(
                np.abs(
                    np.array(isolated["T_stand_from_lidar"])
                    - np.array(expected["T_stand_from_lidar"])
                )
            )
            if diff > 1e-10 or not np.isfinite(diff):
                raise ValueError(f"{case} mismatch {diff}")
            sha = hashlib.sha256(
                (folder / "anonymous" / f"video_{k:03d}" / "rgb.mp4").read_bytes()
            ).hexdigest()
            report[case] = dict(
                anonymous_index=k, max_matrix_difference=float(diff), video_sha256=sha
            )
        write_json(
            ROOT / "results" / "replay.json",
            dict(algorithm_sha256=fingerprint(), scenes=report),
        )
        print(f"{len(cases)} identical results in a shuffled RGB-only replay")


if __name__ == "__main__":
    replay(sys.argv[1:] or [f"{i:02d}" for i in range(1, 31)])
