"""Only the evaluator uses the labeled PCAP/Blender references. Never feed them into vision."""

import csv
import hashlib
import json
import struct
import sys

import numpy as np

from tests.evaluate import LIMITS, compare, reference
from tests.paths import FLEET, TEST_DIR, WORKSPACE

DT = np.dtype(
    [("xyz", "<f4", (3,)), ("ray", "<u2"), ("power", "u1"), ("changed", "u1")]
)


def apply(points, M):
    return points @ M[:3, :3].T + M[:3, 3]


def records(case):
    with open(TEST_DIR / "cache" / case / "frames.bin", "rb") as f:
        for k in range(900):
            ts, n, h = struct.unpack("<dII", f.read(16))
            if abs(ts - (1797897600.0 + k * 0.1 + 0.099944)) > 1e-5 or not (
                0 < h <= n <= 230400
            ):
                raise RuntimeError("Invalid sweep header")
            cloud = np.frombuffer(f.read(h * 16), dtype=DT)
            if len(cloud) != h:
                raise RuntimeError("Incomplete sweep")
            yield k, ts, n, cloud
        if f.read(1):
            raise RuntimeError("Unexpected trailing data")


def aircraft_checks(case, meta, M, G):
    # Compare sampled real returns to the original independent Blender triangle hits.
    # Use the beam table + packet range, not the rendered aircraft pose, to form each return.
    folder = FLEET / case
    rays = WORKSPACE / "07_QA/Fleet30" / case / "rays.csv"
    angles = np.loadtxt(folder / "angles.csv", delimiter=",", skiprows=1)
    fire = np.loadtxt(folder / "fire.csv", delimiter=",", skiprows=2, usecols=(5, 6))
    rows = []
    with (folder / "OT128.pcap").open("rb") as buf, rays.open() as f:
        for row in csv.DictReader(f):
            if row["expected"] != meta["source"] or row["blender"] != meta["source"]:
                continue
            k, i = int(row["frame"]), int(row["beam"])
            h, c = divmod(i, 128)
            addr = 24 + (k * 900 + h // 2) * 880 + 72 + (h % 2) * 386 + c * 3
            buf.seek(addr)
            dist = struct.unpack("<H", buf.read(2))[0] * 0.004
            assert abs(dist - float(row["decoded_m"])) < 0.0001 and dist > 0
            az = np.deg2rad(0.2 * h + angles[c, 2] + fire[c, h % 2] * 0.0036)
            el = np.deg2rad(angles[c, 1])
            ray = np.array(
                [np.sin(az) * np.cos(el), np.cos(az) * np.cos(el), np.sin(el)]
            )
            point = apply(ray * dist, M)
            exact = apply(ray * float(row["blender_m"]), G)
            rows.append(
                [k, i, dist, float(row["blender_m"]), np.linalg.norm(point - exact)]
            )
    return rows


def plane_check(samples):
    """Fit the static apron without using height or tilt inputs. Never correct the visual result."""
    X = np.concatenate(samples)
    A = np.column_stack([X[:, :2], np.ones(len(X))])
    # Seed with 3-point plane hypotheses. Ordinary least squares can tilt
    # towards high-leverage stationary structures such as a boarding bridge.
    rng = np.random.default_rng(20261222)
    sampled = rng.integers(0, len(X), size=(192, 3))
    good = sampled[np.abs(np.linalg.det(A[sampled])) > 2.0]
    if not len(good):
        raise RuntimeError("Degenerate plane samples")
    planes = np.linalg.solve(A[good], X[good, 2, None])[:, :, 0]
    residual = np.abs(X[:, 2, None] - A @ planes.T)
    keep = residual[:, np.argmax(np.sum(residual < 0.035, axis=0))] < 0.035
    for _ in range(3):
        if keep.mean() < 0.5:
            raise RuntimeError("No dominant static ground surface")
        coeff = np.linalg.lstsq(A[keep], X[keep, 2], rcond=None)[0]
        keep = np.abs(X[:, 2] - A @ coeff) < 0.035
    d = np.linalg.norm(coeff[:2])
    return {
        "fitted_mount_height_m": float(-coeff[2] / np.hypot(1, d)),
        "fitted_mount_tilt_deg": float(np.rad2deg(np.arctan(d))),
        "plane_inlier_fraction": float(keep.mean()),
    }


def check_stops(meta, pose):
    measured = {line["id"]: line for line in pose["stop_lines"]}
    segments = {line["id"]: line["ends"] for line in pose["markings"]}
    M = np.array(pose["T_stand_from_lidar"])
    if pose["stand"] != meta["stand"]:
        raise ValueError("Wrong stand template")
    rows = []
    for gt in meta["stop_lines"]:
        idx = gt["id"]
        line = measured[idx]
        if line["aircraft"] != gt["labels"]:
            raise ValueError("Wrong aircraft assignment")
        reference_xyz = apply(np.array(gt["ends"]), M)
        mid = reference_xyz.mean(0)
        hit = line["detected"] and idx in segments
        fit = line["x_m"]
        raw = line["measured_x_m"]
        rows.append(
            {
                "id": idx,
                "aircraft": gt["labels"],
                "target": gt["target"],
                "detected": hit,
                "ground_truth_x_m": float(mid[0]),
                "raw_peak_x_m": raw,
                "fitted_x_m": fit,
                "score": line["score"],
                "positive_fraction": line["positive_fraction"],
                "raw_dx_m": float(raw - mid[0]) if hit else None,
                "fitted_dx_m": float(fit - mid[0]) if hit else None,
                "max_endpoint_m": float(
                    np.max(
                        np.linalg.norm(
                            reference_xyz - np.asarray(segments[idx]), axis=1
                        )
                    )
                )
                if hit
                else None,
            }
        )
    return rows


def verify(case):
    path = TEST_DIR / "results" / case
    est = json.loads((path / "extrinsics.json").read_text())
    meta = json.loads((FLEET / case / "gt.json").read_text())
    M = np.array(est["T_stand_from_lidar"])
    G = reference(meta)
    z = compare(meta, M)
    repeat = json.loads((path / "repeatability.json").read_text())
    independent = compare(meta, np.array(repeat["holdout"]["T_stand_from_lidar"]))
    z.update(
        repeat_position_m=repeat["delta_position_m"],
        repeat_angle_deg=repeat["delta_angle_deg"],
        holdout_position_m=independent["translation_error_m"],
        holdout_angle_deg=independent["angle_deg"],
        holdout_pass=independent["pose_pass"],
    )
    lines = check_stops(meta, est)
    hold = check_stops(meta, repeat["holdout"])
    with (path / "stop_lines.csv").open("w", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["set", *lines[0].keys()])
        w.writeheader()
        for name, values in [("primary", lines), ("holdout", hold)]:
            for row in values:
                w.writerow(dict(set=name, **row))
    z.update(
        stop_count=sum(int(x["detected"]) for x in lines),
        holdout_stop_count=sum(int(x["detected"]) for x in hold),
        max_stop_dx_m=max(abs(x["fitted_dx_m"]) for x in lines if x["detected"]),
        max_raw_stop_dx_m=max(abs(x["raw_dx_m"]) for x in lines if x["detected"]),
        max_stop_endpoint_m=max(
            x["max_endpoint_m"] for x in lines + hold if x["detected"]
        ),
    )
    checks = aircraft_checks(case, meta, M, G)
    if not checks:
        raise RuntimeError("No decoded aircraft controls")
    with (path / "aircraft_controls.csv").open("w") as f:
        w = csv.writer(f)
        w.writerow(["frame", "beam", "measured_m", "blender_m", "alignment_error_m"])
        w.writerows(checks)
    p95 = float(np.percentile([p[-1] for p in checks], 95))
    samples = []
    counts = []
    ground = []
    active = []
    distances = []
    with (path / "sweeps.csv").open("w") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "frame",
                "end_seconds",
                "valid_returns",
                "ground_samples",
                "ground_abs_z_median_m",
                "moving_returns",
                "alignment_p95_m",
            ]
        )
        for k, stamp, n, cloud in records(case):
            xyz = apply(cloud["xyz"], M)
            x, y, h = xyz.T
            # Compute ground level from static returns only. Do not gate on residual Z.
            static = (cloud["changed"] == 0) & (x > 0) & (x < 45) & (np.abs(y) < 7)
            if k % 50 == 0:
                samples.append(cloud["xyz"][static])
            g = h[static]
            if len(g) < 10:
                raise RuntimeError("Insufficient ground coverage " + case)
            median = float(np.median(np.abs(g)))
            counts.append(n)
            ground.append(median)
            fg = (
                (cloud["changed"] > 0)
                & (x > -12)
                & (x < 225)
                & (np.abs(y) < 125)
                & (h > 0.10)
                & (h < 29)
            )
            active.append(int(fg.sum()))
            err = None
            if active[-1]:
                d = np.linalg.norm(xyz[fg] - apply(cloud["xyz"][fg], G), axis=1)
                distances.append(d)
                err = round(float(np.percentile(d, 95)), 5)
            w.writerow(
                [k, f"{stamp:.6f}", n, len(g), round(median, 5), active[-1], err]
            )
    z.update(plane_check(samples))
    raw = TEST_DIR / "cache" / case
    info = (raw / "decode.log").read_text().strip().splitlines()[-1].split()
    totals = dict(zip(info[::2], map(int, info[1::2])))
    assert totals["points"] == sum(counts) and totals["frames"] == len(counts)
    checksums = {
        ln.split()[1]: ln.split()[0] for ln in (raw / "hash").read_text().splitlines()
    }
    official = FLEET / case / "SHA256SUMS"
    checked = False
    if official.exists():
        signed = {
            ln.split()[1]: ln.split()[0] for ln in official.read_text().splitlines()
        }
        assert all(
            checksums[key] == signed[key]
            for key in ("OT128.pcap", "angles.csv", "fire.csv")
        )
        for name in ["rgb.mp4", "gt.json"]:
            assert (
                hashlib.sha256((FLEET / case / name).read_bytes()).hexdigest()
                == signed[name]
            )
        checked = True
    z.update(
        algorithm_sha256=est["algorithm_sha256"],
        case=case,
        stand=meta["stand"],
        model=meta["model"],
        source=est["source"],
        frames=len(counts),
        packets=totals["packets"],
        valid_points=sum(counts),
        matched_aircraft_rays=len(checks),
        aircraft_hit_p95_m=p95,
        centerline_span_m=est["support_m"],
        ground_median_abs_z_m=float(np.median(ground)),
        moving_frames=int(np.sum(np.asarray(active) > 0)),
        moving_alignment_p95_m=float(np.percentile(np.concatenate(distances), 95)),
        pcap_sha256=checksums["OT128.pcap"],
        original_hash_checked=checked,
    )
    z["passed"] = bool(
        z["pose_pass"]
        and z["holdout_pass"]
        and z["stop_count"] == z["holdout_stop_count"] == LIMITS["required_stops"]
        and z["max_stop_endpoint_m"] <= LIMITS["max_stop_endpoint_m"]
        and z["frames"] == LIMITS["required_frames"]
        and z["packets"] == LIMITS["required_packets"]
        and z["moving_frames"] >= LIMITS["min_dynamic_frames"]
        and z["centerline_span_m"] >= LIMITS["min_line_span_m"]
        and z["ground_median_abs_z_m"] <= LIMITS["max_ground_median_abs_z_m"]
        and max(z["aircraft_hit_p95_m"], z["moving_alignment_p95_m"])
        <= LIMITS["max_aircraft_point_alignment_p95_m"]
    )
    z["final_rgb"] = z["passed"] and est["source"] == "rgb.mp4" and checked
    (path / "pose_check.json").write_text(json.dumps(compare(meta, M), indent=2))
    (path / "validation.json").write_text(json.dumps(z, indent=2, allow_nan=False))
    print(
        case,
        z["source"],
        z["passed"],
        z["matched_aircraft_rays"],
        z["moving_frames"],
        np.round(
            [
                z["translation_error_m"],
                z["aircraft_hit_p95_m"],
                z["ground_median_abs_z_m"],
            ],
            4,
        ),
        flush=True,
    )
    return z


if __name__ == "__main__":
    for case in sys.argv[1:]:
        verify(case)
