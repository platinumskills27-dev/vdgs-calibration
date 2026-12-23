"""Fleet30 image-only calibration entry point. No annotations or LiDAR input required."""

import argparse
import hashlib
import json
from pathlib import Path

import cv2 as cv
import numpy as np

if __package__:
    from . import vision
else:
    import vision

ROOT = Path(__file__).resolve().parent
RUNTIME_FILES = (
    "calibrate.py",
    "vision.py",
    "sensors.json",
    "fleet30.json",
    "stand_library.json",
)


def fingerprint():
    return hashlib.sha256(
        b"".join((ROOT / name).read_bytes() for name in RUNTIME_FILES)
    ).hexdigest()


def read_video(path, model, indices):
    cap = cv.VideoCapture(str(path))
    frames, hashes = [], []
    x, y = model["origin_px"]
    w, h = model["roi_size"]
    try:
        if not cap.isOpened():
            raise ValueError(f"Cannot open {path}")
        for k in indices:
            if not cap.set(cv.CAP_PROP_POS_FRAMES, int(k)):
                raise ValueError(f"Cannot seek to frame {k}")
            ok, frame = cap.read()
            if not ok or int(cap.get(cv.CAP_PROP_POS_FRAMES)) != k + 1:
                raise ValueError(f"Frame {k} missing")
            if list(frame.shape[:2][::-1]) != model["image_size"]:
                raise ValueError("Video size does not match intrinsic calibration")
            hashes.append(hashlib.sha256(frame).hexdigest())
            frames.append(frame[y : y + h, x : x + w].copy())
    finally:
        cap.release()
    return np.stack(frames), hashes


def lookup(stand=None):
    """A gate number selects local paint geometry, never the sensor transformation."""
    library = json.loads((ROOT / "stand_library.json").read_text())
    if library["unit"] != "m":
        raise ValueError("Expected a metric stand library")
    if stand is not None:
        stand = str(stand).strip().upper()
        if stand.isdigit():
            stand = "G" + stand
        if stand not in library["stands"]:
            raise ValueError("Stand not in library: " + stand)
        key = library["stands"][stand]["layout_id"]
    elif len(library["layouts"]) == 1:
        key = next(iter(library["layouts"]))
    else:
        raise ValueError("A stand ID is required for multiple templates")
    lines = library["layouts"][key]["stop_lines"]
    if len(lines) != 6 or any(r["id"] != j + 1 for j, r in enumerate(lines)):
        raise ValueError("Expected the Fleet30 six-bar layout")
    return {
        "stand": stand,
        "layout_id": key,
        "stop_lines": lines,
        "stations_m": [r["x_m"] for r in lines],
        "widths_m": [r["y_range_m"][1] - r["y_range_m"][0] for r in lines],
    }


def estimate(video, indices=None, *, stand=None):
    model = json.loads((ROOT / "fleet30.json").read_text())
    model.update(lookup(stand))
    keys = model["frame_indices"] if indices is None else list(indices)
    if len(set(keys)) < 3:
        raise ValueError("At least 3 distinct keyframes required")
    frames, hashes = read_video(video, model, keys)
    model.update(indices=keys, hashes=hashes, source=Path(video).name)
    # A bright gate sign can win the Hough vote on the temporal median. Test
    # independent photometric summaries when the *image* lacks a complete pattern.
    candidates, failures = [], []
    for label, render in [
        ("median", lambda: np.median(frames, axis=0)),
        ("mean", lambda: np.mean(frames, axis=0)),
        ("later_median", lambda: np.median(frames[len(frames) // 2 :], axis=0)),
        ("earlier_median", lambda: np.median(frames[: (len(frames) + 1) // 2], axis=0)),
    ]:
        try:
            measured = vision.solve(model, render().astype("f"))
        except ValueError as error:
            failures.append({"method": label, "reason": str(error)})
            continue
        measured["image_aggregation"] = label
        candidates.append(measured)
        if measured["detected_count"] == len(model["stop_lines"]):
            break
        failures.append(
            {
                "method": label,
                "reason": "incomplete layout",
                "count": measured["detected_count"],
            }
        )
    if not candidates:
        raise ValueError(f"No supported stop layout: {failures}")
    result = max(candidates, key=lambda item: item["detected_count"])
    result["alternatives"] = failures
    result.update(
        stand=model["stand"],
        layout_id=model["layout_id"],
        algorithm_sha256=fingerprint(),
        opencv=cv.__version__,
        numpy=np.__version__,
        T_camera_from_lidar=vision.T.tolist(),
        T_lidar_from_stand=np.linalg.inv(result["T_stand_from_lidar"]).tolist(),
    )
    return result


def write_json(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    tmp.replace(p)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--video", type=Path, help="Single video. Output is a JSON file."
    )
    group.add_argument(
        "--fleet", type=Path, help="Fleet folder. Output is a directory."
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stand", help="Stand number, e.g. G336 or 336")
    parser.add_argument(
        "--stand-map",
        type=Path,
        help="JSON file mapping input folder names to stand numbers",
    )
    args = parser.parse_args()
    if args.stand and args.stand_map:
        parser.error("Provide one stand or a stand map")
    mapping = json.loads(args.stand_map.read_text()) if args.stand_map else None
    if args.video and mapping is not None:
        parser.error("Use --stand for a single video")
    if args.video:
        if args.output.resolve() == args.video.resolve():
            raise SystemExit("Output cannot replace input video")
        write_json(args.output, estimate(args.video, stand=args.stand))
        return
    dirs = sorted(p for p in args.fleet.iterdir() if p.is_dir())
    if not dirs:
        raise SystemExit("No scene folders")
    if (
        args.output.resolve() == args.fleet.resolve()
        or args.fleet.resolve() in args.output.resolve().parents
    ):
        raise SystemExit("Use an output path outside the input fleet")
    errors = {}
    for folder in dirs:
        out = args.output / folder.name
        try:
            if mapping is not None and folder.name not in mapping:
                raise ValueError("Missing stand number")
            value = estimate(
                folder / "rgb.mp4",
                stand=mapping[folder.name] if mapping is not None else args.stand,
            )
            write_json(out / "extrinsics.json", value)
            print(folder.name, "estimated", flush=True)
        except (OSError, ValueError, cv.error) as err:
            errors[folder.name] = str(err)
    write_json(
        args.output / "run.json",
        {"algorithm_sha256": fingerprint(), "total": len(dirs), "errors": errors},
    )
    if errors:
        raise SystemExit(str(errors))


if __name__ == "__main__":
    run()
