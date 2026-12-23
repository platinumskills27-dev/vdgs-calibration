"""Check the portable five-file estimator outside the repository."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from runtime.calibrate import ROOT, RUNTIME_FILES, fingerprint
from tests import package
from tests.paths import FLEET, TEST_DIR


class DeploymentTests(unittest.TestCase):
    def test_release_paths(self):
        for name in package.code:
            with self.subTest(file=name):
                self.assertTrue((TEST_DIR.parent / name).is_file())
        self.assertEqual(
            {name for name in package.code if name.startswith("runtime/")},
            {f"runtime/{name}" for name in RUNTIME_FILES},
        )

    def test_standalone_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            app = work / "standalone"
            app.mkdir()
            for name in RUNTIME_FILES:
                shutil.copyfile(ROOT / name, app / name)

            # Exercise both the portable CLI and its error report without any test assets.
            (work / "videos" / "missing").mkdir(parents=True)
            command = [
                sys.executable,
                "-E",
                "-B",
                str(app / "calibrate.py"),
                "--fleet",
                "videos",
                "--output",
                "out",
            ]
            proc = subprocess.run(
                command, cwd=work, capture_output=True, text=True, check=False
            )
            self.assertEqual(proc.returncode, 1, proc.stderr)
            report = json.loads((work / "out/run.json").read_text())
            self.assertEqual(report["algorithm_sha256"], fingerprint())
            self.assertEqual(report["total"], 1)
            self.assertEqual(list(report["errors"]), ["missing"])
            self.assertIn("Cannot open", report["errors"]["missing"])
            self.assertFalse((work / "out/missing/extrinsics.json").exists())

    def test_standalone_video(self):
        sample = FLEET / "01/rgb.mp4"
        if not sample.is_file():
            self.skipTest("Local RGB sample not present")
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for name in RUNTIME_FILES:
                shutil.copyfile(ROOT / name, work / name)
            subprocess.run(
                [
                    sys.executable,
                    "-E",
                    "-B",
                    str(work / "calibrate.py"),
                    "--video",
                    str(sample),
                    "--stand",
                    "G336",
                    "--output",
                    "pose.json",
                ],
                cwd=work,
                capture_output=True,
                text=True,
                check=True,
            )
            pose = json.loads((work / "pose.json").read_text())
            self.assertEqual(pose["algorithm_sha256"], fingerprint())
            self.assertEqual(pose["stand"], "G336")
            self.assertEqual(pose["detected_count"], 6)
