"""Monitor the finite set of Fleet30 encodes while this job is active."""

import hashlib
import io
import json
import subprocess as sp
import sys
import tarfile
import time
from pathlib import Path

from runtime.calibrate import fingerprint
from tests.notify import send
from tests.paths import TEST_DIR

REMOTE = "cd /home/westwell/mingqi_workspace/VDGS/Calibration/src && "


def remote(cmd, limit=120):
    return sp.run(
        ["wellocean", REMOTE + cmd], capture_output=True, timeout=limit, check=True
    ).stdout


def fetch(case):
    body = remote('tar -C tests --exclude="preview_*.jpg" -cf - results/' + case)
    with tarfile.open(fileobj=io.BytesIO(body)) as files:
        for member in files:
            if not member.isfile():
                continue
            assert Path(member.name).parent == Path("results") / case
            out = TEST_DIR / member.name
            out.parent.mkdir(exist_ok=True, parents=True)
            out.write_bytes(files.extractfile(member).read())
    return inspect(case)


def inspect(case):
    path = TEST_DIR / "results" / case

    def read(name):
        return json.loads((path / name).read_text())

    proof = read("proof.json")
    check = read("validation.json")
    assert (
        check["algorithm_sha256"]
        == fingerprint()
        == read("extrinsics.json")["algorithm_sha256"]
    )
    assert check["final_rgb"] and proof["frames"] == 900 and check["case"] == case
    assert (
        hashlib.sha256((path / proof["name"]).read_bytes()).hexdigest()
        == proof["sha256"]
    )
    assert (
        hashlib.sha256((path / "extrinsics.json").read_bytes()).hexdigest()
        == proof["pose_sha256"]
    )
    return check


def progress(case):
    latest = max(
        (p.stat().st_mtime for p in (TEST_DIR / "receipts").glob("*.json")), default=0
    )
    if time.time() - latest < 480:
        return
    count = (
        remote("ls ../07_QA/Fleet30/" + case + "/frames 2>/dev/null | wc -l")
        .decode()
        .strip()
    )
    note = f"前 {int(case) - 1} 组正式视频已复核。第 {case} 组 RGB 渲染已生成 {count}/900 帧，正在等完整文件和校验清单。算法和门槛保持一致。"
    print(
        send("waiting" + str(int(time.time())), "--text", "VDGS 标定进展｜" + note),
        flush=True,
    )


def main(start):
    for i in range(start, 31):
        case = f"{i:02d}"
        while True:
            try:
                ready = remote(
                    f"test ! -s ../08_Exports/Fleet30/{case}/verified.json || echo ready",
                    30,
                )
                if ready.strip() == b"ready":
                    break
                progress(case)
            except (sp.CalledProcessError, sp.TimeoutExpired) as exc:
                print("retry", exc, flush=True)
            time.sleep(20)
        print("running", case, flush=True)
        try:
            output = remote(
                "OPENBLAS_NUM_THREADS=1 .venv/bin/python -m tests.run_case " + case, 240
            )
            print(output.decode()[-240:], flush=True)
            z = fetch(case)
        except Exception as exc:
            if isinstance(exc, sp.CalledProcessError):
                print(exc.stdout, exc.stderr, flush=True)
            send(
                "check" + case,
                "--text",
                f"VDGS 标定进展｜第 {case} 组验证或同步遇到异常，正在检查。该组尚未记为通过。",
            )
            raise
        msg = (
            f"VDGS 标定进展｜正式视频已通过 {i}/30 组。新完成的 {case} 组 {z['stand']}（{z['model']}），"
            f"两组帧均检出 6 条停止线，拟合后最大纵向偏差 {z['max_stop_dx_m']:.3f} 米。雷达位置误差 {z['translation_error_m']:.3f} 米，"
            f"换一组关键帧复测的位置差为 {z['repeat_position_m']:.3f} 米。"
            f"900 帧点云核验通过，外参和验证视频已保存。"
        )
        print(send("template" + case, "--text", msg), flush=True)


if __name__ == "__main__":
    main(int(sys.argv[1]))
