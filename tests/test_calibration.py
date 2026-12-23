"""Synthetic geometry regressions. No Fleet30 ground truth and no LiDAR measurements."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import cv2 as cv
import numpy as np

from runtime import vision
from runtime.calibrate import ROOT, estimate, lookup
from tests.paths import FLEET

MODEL = json.loads((ROOT / "fleet30.json").read_text())
MODEL.update(lookup())
MODEL.update(source="synthetic", indices=[], hashes=[])


def fixture(tx, ty, yaw, omit=None):
    """Rasterize the known painted pattern using the forward camera model, independently of IPM."""
    a = np.deg2rad(yaw)
    R = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    p = np.array([tx, ty, 5.98])
    scale = 6
    xy = np.asarray(MODEL["origin_px"])
    w, h = MODEL["roi_size"]
    roi = np.full((h * scale, w * scale, 3), 95, np.uint8)

    def paint(x0, x1, y0, y1):
        pts = np.array([[x0, y0, 0], [x0, y1, 0], [x1, y1, 0], [x1, y0, 0]])
        local = (pts - p) @ R
        cam = local @ vision.T[:3, :3].T + vision.T[:3, 3]
        pixels = cam @ np.array(MODEL["K"]).T
        uv = (pixels[:, :2] / pixels[:, 2:] - xy) * scale - 0.5
        cv.fillConvexPoly(roi, np.rint(uv).astype("int32"), (22, 200, 230), cv.LINE_AA)

    paint(0, 95, -0.10, 0.10)
    for i, x in enumerate(MODEL["stations_m"]):
        if i + 1 == omit:
            continue
        paint(x - 0.10, x + 0.10, -1.52 if not i else 0, 1.52)
    roi = cv.resize(roi, (w, h), interpolation=cv.INTER_AREA)
    return roi, R, p


class TestCalibration(unittest.TestCase):
    def test_projection(self):
        for tx, ty, yaw in [
            (-46, 1.0, 88.6),
            (-54, -2.0, 92.4),
            (-58, 3.0, 86.3),
            (-49, 0.0, 90.0),
        ]:
            with self.subTest(x=tx, y=ty):
                im, R, p = fixture(tx, ty, yaw)
                a = vision.solve(MODEL, im)
                M = np.array(a["T_stand_from_lidar"])
                C = np.array(a["T_stand_from_camera"])
                np.testing.assert_allclose(C @ vision.T, M, atol=1e-8)
                np.testing.assert_allclose(
                    M[:3, :3].T @ M[:3, :3], np.eye(3), atol=1e-7
                )
                self.assertLess(abs(a["yaw_deg"] - yaw), 0.3)
                self.assertLess(np.linalg.norm(M[:3, 3] - p), 0.75)
                self.assertLess(np.linalg.norm(M[:3, :3] - R), 0.01)

    def test_unknown_stand_is_rejected(self):
        with self.assertRaises(ValueError):
            lookup("G000")

    def test_stand_lookup(self):
        self.assertEqual(lookup("336"), lookup("G336"))
        self.assertEqual(
            lookup("G336")["stop_lines"][2]["aircraft"], "B777-200 B787-8 MD11"
        )

    def test_missing_stop_not_copied_from_library(self):
        for slot in range(2, 7):
            with self.subTest(omitted=slot):
                im, _, _ = fixture(-49, 0.0, 90.0, omit=slot)
                res = vision.solve(MODEL, im)
                self.assertFalse(res["stop_lines"][slot - 1]["detected"])
                self.assertIsNone(res["stop_lines"][slot - 1]["x_m"])
                self.assertNotIn(slot, [z["id"] for z in res["markings"]])

    def test_blank(self):
        with self.assertRaises(ValueError):
            vision.solve(MODEL, np.full((258, 540, 3), 100, dtype="uint8"))

    def test_bad_mount(self):
        with self.assertRaises(ValueError):
            vision.plane(dict(MODEL, level_mount=False))

    def test_nonzero_distortion(self):
        with self.assertRaises(ValueError):
            vision.plane(dict(MODEL, distortion=[0.1, 0, 0, 0]))

    def test_frame_failure(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            self.assertRaisesRegex(ValueError, "Cannot open"),
        ):
            estimate(Path(temp) / "missing.mp4")

    def test_same_frames_are_not_replicates(self):
        with self.assertRaises(ValueError):
            estimate(Path("unused"), [1, 1, 1])

    def test_optional_video_without_annotations(self):
        path = FLEET / "01" / "rgb.mp4"
        if not path.exists():
            self.skipTest("Local RGB sample not present")
        with tempfile.TemporaryDirectory() as tmp:
            clean = Path(tmp) / "anonymous.mp4"
            shutil.copyfile(path, clean)
            assert list(Path(tmp).iterdir()) == [clean]
            a = estimate(clean)
            self.assertEqual(a["source"], "anonymous.mp4")
            np.testing.assert_allclose(
                np.array(a["T_stand_from_lidar"]) @ np.array(a["T_lidar_from_stand"]),
                np.eye(4),
                atol=1e-8,
            )


if __name__ == "__main__":
    unittest.main()
