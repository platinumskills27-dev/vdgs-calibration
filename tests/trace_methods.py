"""Audit the installed OpenCV calls on selected real videos, without changing their outputs."""

import json
import platform
import sys
from collections import Counter
from contextlib import ExitStack
from unittest.mock import patch

import cv2 as cv
import numpy as np

from runtime.calibrate import estimate, fingerprint, write_json
from tests.paths import FLEET, TEST_DIR


def trace(case):
    folder = TEST_DIR / "results" / case
    ref = json.loads((folder / "extrinsics.json").read_text())
    path = FLEET / case / "rgb.mp4"
    calls = []

    def watcher(key):
        original = getattr(cv, key)

        def wrapped(*a, **kw):
            line = sys._getframe(1).f_lineno
            label = key
            if key == "fitLine":
                label += " " + {cv.DIST_HUBER: "HUBER", cv.DIST_WELSCH: "WELSCH"}[a[1]]
            if key == "remap":
                label += (
                    " "
                    + {cv.INTER_LINEAR: "LINEAR", cv.INTER_LANCZOS4: "LANCZOS4"}[a[3]]
                )
            if key == "matchTemplate":
                assert a[2] == cv.TM_CCOEFF
                label += " TM_CCOEFF"
            res = original(*a, **kw)
            calls.append(
                {
                    "name": label,
                    "line": line,
                    "input_shape": list(a[0].shape),
                    "result_shape": None if res is None else list(res.shape),
                }
            )
            return res

        return wrapped

    with ExitStack() as ctx:
        for name in [
            "remap",
            "perspectiveTransform",
            "GaussianBlur",
            "fitLine",
            "HoughLinesP",
            "matchTemplate",
        ]:
            ctx.enter_context(patch.object(cv, name, watcher(name)))
        result = estimate(path, stand=ref["stand"])
    error = float(
        np.max(
            np.abs(np.asarray(ref["T_stand_from_lidar"]) - result["T_stand_from_lidar"])
        )
    )
    assert error <= 1.0e-10
    return {
        "stand": ref["stand"],
        "aggregation": result["image_aggregation"],
        "difference": error,
        "counts": dict(Counter(c["name"] for c in calls)),
        "calls": calls,
    }


if __name__ == "__main__":
    cases = {s: trace(s) for s in (sys.argv[1:] or ["01", "13", "24", "28"])}
    write_json(
        TEST_DIR / "results" / "method_trace.json",
        {
            "algorithm_sha256": fingerprint(),
            "opencv": cv.__version__,
            "numpy": np.__version__,
            "python": platform.python_version(),
            "cases": cases,
        },
    )
    for case, v in cases.items():
        print(case, v["counts"])
