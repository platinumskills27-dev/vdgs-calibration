"""Bundle verified code and tables, excluding videos, input data and communication logs."""

import hashlib
import json
from zipfile import ZIP_DEFLATED, ZipFile

from calibrate import ROOT, fingerprint

code = """README.md calibrate.py vision.py sensors.json fleet30.json stand_library.json
fleet30_stands.json requirements-lock.txt requirements.txt build_library.py test_calibration.py
limits.json evaluate.py decode.cpp build.sh decode.sh validate.py stability.py proof.py
run_case.py replay.py aggregate.py report.py design.py trace_methods.py package.py""".split()
case_files = """extrinsics.json validation.json repeatability.json pose_check.json stop_lines.csv sweeps.csv
aircraft_controls.csv proof.json""".split()
tables = """summary.json Fleet30.csv Fleet30.json Stops.csv Fleet30-report.pdf Fleet30-report.html replay.json method_trace.json Fleet30-design.pdf Fleet30-design.html""".split()


def release():
    d = ROOT / "dist"
    d.mkdir(exist_ok=True)
    summary = json.loads((ROOT / "results/summary.json").read_text())
    if not (
        summary["verified_replay"]
        and summary["scenes"] == 30
        and summary["algorithm_sha256"] == fingerprint()
    ):
        raise RuntimeError("Not a full release")
    path = d / "Fleet30-calibration.zip"
    files = (
        list(code)
        + ["results/" + n for n in tables]
        + [f"results/{i:02d}/" + n for i in range(1, 31) for n in case_files]
    )
    assert len(files) == len(set(files))
    with ZipFile(path, "w", compression=ZIP_DEFLATED, compresslevel=7) as zf:
        sums = []
        for name in files:
            contents = (ROOT / name).read_bytes()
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
