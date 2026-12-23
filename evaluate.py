"""Evaluation only. Do not import this file into the image pipeline."""

import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
LIMITS = json.loads((ROOT / "limits.json").read_text())


def reference(meta):
    # Fleet30 stores both endpoints in lidar coordinates. Translate to the terminal endpoint,
    # even when the internal simulator stand origin is a model-specific stop, not the datum.
    a, b = np.asarray(meta["centerline"])
    x = (b - a) / np.linalg.norm(b - a)
    yz = np.asarray(meta["stop_lines"][0]["ends"])
    z = np.cross(x, yz[1] - yz[0])
    z /= np.linalg.norm(z)
    y = np.cross(z, x)
    G = np.eye(4)
    G[:3, :3] = [x, y, z]
    G[:3, 3] = -G[:3, :3] @ a
    return G


def compare(meta, T):
    G = reference(meta)
    error = T @ np.linalg.inv(G)
    R = error[:3, :3]
    t = T[:3, 3] - G[:3, 3]
    q = np.asarray(meta["centerline"][0])
    p = np.linalg.inv(T)[:3, 3]
    c = np.array(meta["K"]) @ np.array(meta["lidar_to_camera"])[:3]
    uv = lambda a: (c @ np.r_[a, 1])[:2] / (c @ np.r_[a, 1])[2]
    angle = float(np.rad2deg(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1))))
    pix = float(np.linalg.norm(uv(p) - uv(q)))
    cross = float(abs((error @ np.array([40, 0, 0, 1]))[1]))
    passed = bool(
        np.all(np.abs(t) <= LIMITS["max_abs_xyz_m"])
        and angle <= LIMITS["max_angle_deg"]
        and pix <= LIMITS["max_origin_reprojection_px"]
        and cross <= LIMITS["max_centerline_cross_track_at_40m_m"]
    )
    return dict(
        delta_m=t.tolist(),
        translation_error_m=float(np.linalg.norm(t)),
        angle_deg=angle,
        origin_reprojection_px=pix,
        cross_track_40m_m=cross,
        pose_pass=passed,
    )


if __name__ == "__main__":
    import sys

    data = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "08_Exports/Fleet30"
    )
    ok = 0
    for z in sorted((ROOT / "results").glob("??/extrinsics.json")):
        out = json.loads(z.read_text())
        meta = json.loads((data / z.parent.name / "gt.json").read_text())
        e = compare(meta, np.array(out["T_stand_from_lidar"]))
        ok += int(e["pose_pass"])
        (z.parent / "pose_check.json").write_text(json.dumps(e, indent=2))
        print(
            z.parent.name,
            "ok" if e["pose_pass"] else "FAIL",
            np.round(
                [
                    *e["delta_m"][:2],
                    e["angle_deg"],
                    e["origin_reprojection_px"],
                    e["cross_track_40m_m"],
                ],
                3,
            ),
        )
    print("Passed", ok)
