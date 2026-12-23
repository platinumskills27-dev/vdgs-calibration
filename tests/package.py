"""Bundle verified code and tables, excluding videos, input data and communication logs."""

import hashlib
import json
from zipfile import ZIP_DEFLATED, ZipFile

from runtime.calibrate import RUNTIME_FILES, fingerprint
from tests.paths import TEST_DIR

# Ship only the runtime and offline verification files, never notification scripts.
code = [
    "README.md",
    "requirements-lock.txt",
    "requirements.txt",
    *("runtime/" + name for name in RUNTIME_FILES),
    "tests/__init__.py",
    "tests/paths.py",
    "tests/fleet30_stands.json",
    "tests/build_library.py",
    "tests/test_calibration.py",
    "tests/test_deployment.py",
    "tests/limits.json",
    "tests/evaluate.py",
    "tests/decode.cpp",
    "tests/build.sh",
    "tests/decode.sh",
    "tests/validate.py",
    "tests/stability.py",
    "tests/proof.py",
    "tests/run_case.py",
    "tests/replay.py",
    "tests/aggregate.py",
    "tests/report.py",
    "tests/design.py",
    "tests/trace_methods.py",
    "tests/package.py",
]
case_files = [
    "extrinsics.json",
    "validation.json",
    "repeatability.json",
    "pose_check.json",
    "stop_lines.csv",
    "sweeps.csv",
    "aircraft_controls.csv",
    "proof.json",
]
tables = [
    "summary.json",
    "Fleet30.csv",
    "Fleet30.json",
    "Stops.csv",
    "Fleet30-report.pdf",
    "Fleet30-report.html",
    "replay.json",
    "method_trace.json",
    "Fleet30-design.pdf",
    "Fleet30-design.html",
]


def release():
    d = TEST_DIR / "dist"
    d.mkdir(exist_ok=True)
    summary = json.loads((TEST_DIR / "results/summary.json").read_text())
    if not (
        summary["verified_replay"]
        and summary["scenes"] == 30
        and summary["algorithm_sha256"] == fingerprint()
    ):
        raise RuntimeError("Not a full release")
    path = d / "Fleet30-calibration.zip"
    files = (
        list(code)
        + ["tests/results/" + n for n in tables]
        + [f"tests/results/{i:02d}/" + n for i in range(1, 31) for n in case_files]
    )
    assert len(files) == len(set(files))
    with ZipFile(path, "w", compression=ZIP_DEFLATED, compresslevel=7) as zf:
        sums = []
        for name in files:
            contents = (TEST_DIR.parent / name).read_bytes()
            assert contents
            sums.append(hashlib.sha256(contents).hexdigest() + "  " + name)
            zf.writestr("calibration/" + name, contents)
        zf.writestr("calibration/SHA256SUMS", "\n".join(sums) + "\n")
    with ZipFile(path, "r") as zf:
        assert zf.testzip() is None
        print(
            len(zf.namelist()),
            path.stat().st_size,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )


if __name__ == "__main__":
    release()
