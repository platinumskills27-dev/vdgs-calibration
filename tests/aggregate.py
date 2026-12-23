"""Summarise verified scene results. No thresholds or configuration selection in this step."""

import csv
import hashlib
import json
import sys

import numpy as np

from runtime.calibrate import fingerprint, write_json
from tests.paths import TEST_DIR


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def csv_rows(file, data):
    with file.open("w", encoding="utf-8-sig") as dest:
        out = csv.DictWriter(dest, fieldnames=data[0].keys())
        out.writeheader()
        out.writerows(data)


def build(n=30, full=True):
    path = TEST_DIR / "results"
    records = []
    stops = []
    matrices = {}
    stamp = fingerprint()
    replay = json.loads((path / "replay.json").read_text()) if full else None
    if full and (
        n != 30 or replay["algorithm_sha256"] != stamp or len(replay["scenes"]) != n
    ):
        raise ValueError("Incomplete batch or stale replay")
    for idx in range(1, n + 1):
        case = f"{idx:02d}"
        folder = path / case

        pose = json.loads((folder / "extrinsics.json").read_text())
        check = json.loads((folder / "validation.json").read_text())
        vid = json.loads((folder / "proof.json").read_text())
        repeat = json.loads((folder / "repeatability.json").read_text())
        if not (
            check["case"] == case
            and check["final_rgb"]
            and check["passed"]
            and check["pose_pass"]
            and check["holdout_pass"]
            and check["original_hash_checked"]
            and check["frames"] == 900
            and check["packets"] == 810000
            and check["stop_count"] == check["holdout_stop_count"] == 6
            and pose["stand"] == check["stand"]
            and check["algorithm_sha256"]
            == stamp
            == pose["algorithm_sha256"]
            == repeat["holdout"]["algorithm_sha256"]
        ):
            raise ValueError("Wrong build or failed check " + case)
        if not (
            vid["pose_sha256"] == sha(folder / "extrinsics.json")
            and vid["frames"] == 900
        ):
            raise ValueError("Stale evidence " + case)
        if full:
            assert (
                vid["sha256"] == sha(folder / vid["name"])
                and replay["scenes"][case]["max_matrix_difference"] <= 1.0e-10
            )
        with (folder / "stop_lines.csv").open(encoding="utf-8-sig") as f:
            data = list(csv.DictReader(f))
        assert len(data) == 12 and all(l["detected"] == "True" for l in data)
        for k in ["primary", "holdout"]:
            subset = [l for l in data if l["set"] == k]
            assert sorted(int(l["id"]) for l in subset) == list(range(1, 7))
        for l in data:
            stops.append(
                dict(case=case, stand=pose["stand"], model=check["model"], **l)
            )
        target = next(l["id"] for l in data if l["target"] == "True")
        t = pose["t_stand_from_lidar_m"]
        records.append(
            dict(
                case=case,
                stand=check["stand"],
                model=check["model"],
                target="S" + target,
                x_m=t[0],
                y_m=t[1],
                z_m=t[2],
                yaw_deg=pose["yaw_deg"],
                **{
                    k: v
                    for k, v in check.items()
                    if k
                    not in ("case", "stand", "model", "delta_m", "algorithm_sha256")
                },
                dx_m=check["delta_m"][0],
                dy_m=check["delta_m"][1],
                dz_m=check["delta_m"][2],
            )
        )
        matrices[case] = {
            "stand": check["stand"],
            "T_stand_from_lidar": pose["T_stand_from_lidar"],
            "T_lidar_from_stand": pose["T_lidar_from_stand"],
            "T_stand_from_camera": pose["T_stand_from_camera"],
        }

    def stats(a):
        v = np.abs(np.asarray(a, float))
        return {
            "mean": float(v.mean()),
            "median": float(np.median(v)),
            "p95": float(np.percentile(v, 95)),
            "maximum": float(np.max(v)),
        }

    summary = {
        k: stats([z[k] for z in records])
        for k in (
            "translation_error_m",
            "angle_deg",
            "repeat_position_m",
            "repeat_angle_deg",
            "origin_reprojection_px",
            "aircraft_hit_p95_m",
            "max_stop_endpoint_m",
            "fitted_mount_tilt_deg",
            "ground_median_abs_z_m",
            "cross_track_40m_m",
        )
    }
    for key in ["raw_dx_m", "fitted_dx_m", "max_endpoint_m"]:
        for kind in ["primary", "holdout"]:
            summary[kind + "_" + key] = stats(
                [line[key] for line in stops if line["set"] == kind]
            )
    summary.update(
        scenes=n,
        stands=len({z["stand"] for z in records}),
        algorithm_sha256=stamp,
        frames=sum(z["frames"] for z in records),
        packets=sum(z["packets"] for z in records),
        primary_stops=len(stops) // 2,
        holdout_stops=len(stops) // 2,
        verified_replay=full,
        controls=sum(z["matched_aircraft_rays"] for z in records),
        points=sum(z["valid_points"] for z in records),
    )
    dest = path if full else TEST_DIR / "diagnostics" / "draft"
    dest.mkdir(exist_ok=True, parents=True)
    csv_rows(dest / "Fleet30.csv", records)
    csv_rows(dest / "Stops.csv", stops)
    write_json(
        dest / "Fleet30.json",
        {
            "algorithm_sha256": stamp,
            "translation_unit": "m",
            "description": "p_stand = T_stand_from_lidar @ p_lidar",
            "scenes": matrices,
        },
    )
    write_json(dest / "summary.json", summary)
    print(
        n,
        "scenes verified",
        summary["primary_fitted_dx_m"],
        summary["translation_error_m"],
    )


if __name__ == "__main__":
    build() if len(sys.argv) == 1 else build(int(sys.argv[1]), False)
