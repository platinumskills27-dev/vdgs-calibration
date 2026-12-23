"""Run the frozen estimator, verification and proof rendering in order on wellocean."""

import hashlib
import json
import subprocess
import sys

from runtime.calibrate import fingerprint
from tests.paths import FLEET, TEST_DIR
from tests.proof import render
from tests.stability import check
from tests.validate import verify


def run(case):
    if len(case) != 2 or not case.isdigit():
        raise ValueError(case)
    if not (FLEET / case / "verified.json").exists():
        raise RuntimeError("Awaiting completed RGB: " + case)
    output = TEST_DIR / "results" / case
    check(case)
    subprocess.run(["bash", str(TEST_DIR / "decode.sh"), case], check=True)
    quality = verify(case)
    if not quality["final_rgb"]:
        raise RuntimeError("Failed: " + case)
    render(case)
    manifest = json.loads((output / "proof.json").read_text())
    assert quality["algorithm_sha256"] == fingerprint()
    assert (
        hashlib.sha256((output / "extrinsics.json").read_bytes()).hexdigest()
        == manifest["pose_sha256"]
    )
    assert manifest["frames"] == 900
    print("verified", case, flush=True)


if __name__ == "__main__":
    for case in sys.argv[1:]:
        run(case)
