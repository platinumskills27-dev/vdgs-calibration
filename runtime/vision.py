"""Visual stand alignment. No PCAP, gt.json or per-case pose is accessible via the model API."""

import json
from pathlib import Path

import cv2 as cv
import numpy as np

HERE = Path(__file__).resolve().parent
cv.setNumThreads(1)


# Nominal level mount at 6 m above apron. The painted datum is 20 mm above apron.
def mount(model):
    if model.get("level_mount") is not True:
        raise ValueError("Level mount required")
    return float(model["nominal_height_m"]) - float(model["marking_height_m"])


def sensor():
    spec = json.loads((HERE / "sensors.json").read_text())
    T = np.array(spec["T_camera_from_lidar"], float)
    R = T[:3, :3]
    if not (
        spec["translation_unit"] == "m"
        and spec["reference"] == "lidar"
        and np.allclose(spec["T_lidar_from_lidar"], np.eye(4))
        and T.shape == (4, 4)
        and np.isfinite(T).all()
        and np.allclose(T[3], [0, 0, 0, 1])
        and np.allclose(R.T @ R, np.eye(3), atol=1e-7)
        and np.linalg.det(R) > 0
    ):
        raise ValueError("Incorrect sensor transformation")
    return T


T = sensor()
# Virtual leveled horizontal camera coordinates: forward, left, up.
B = np.array([[0, -1, 0, 0], [1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1.0]], float)


def plane(model):
    K = np.array(model["K"], float)
    if np.any(model["distortion"]):
        raise ValueError("Undistort before using the pinhole model")
    # Blender uses pixel edges as integer boundaries. OpenCV uses pixel centres.
    K[:2, 2] -= np.array(model["origin_px"]) + 0.5
    return (
        K
        @ T[:3]
        @ B.T
        @ np.array([[1, 0, 0], [0, 1, 0], [0, 0, -mount(model)], [0, 0, 1]])
    )


def sample(im, H, forward, left):
    x, y = np.broadcast_arrays(forward, left)
    uv = cv.perspectiveTransform(np.stack([x, y], axis=-1).astype("f"), H)
    return cv.remap(im, uv, None, cv.INTER_LINEAR)


def evidence(im):
    b, g, r = cv.split(im)
    # Signed yellow chroma and luminance. Use lateral contrast to suppress asphalt.
    color = (r + g) * 0.5 - b
    lum = 0.65 * r + 0.35 * g
    return cv.merge([color, lum])


def locate(im, H):
    # Rectify to a metric plane before Hough voting. Grid samples 10 cm x 5 cm.
    x = np.arange(20, 120, 0.1)[:, None]
    y = np.arange(-7, 7, 0.05)[None, :]
    roi = sample(im, H, x, y)
    color, lum = cv.split(roi)

    def hp(a):
        return cv.GaussianBlur(a, (3, 5), 1) - cv.GaussianBlur(a, (23, 5), 4)

    score = np.minimum(hp(color) * 1.5 + hp(lum) * 0.52, 55)
    score *= np.clip((color - 6.0) / 12.0, 0.0, 1.0)
    score[lum > 210] = 0
    mask = np.uint8((color > 6) & (score > 10)) * 255
    seg = cv.HoughLinesP(mask, 1, np.pi / 720, 65, minLineLength=133, maxLineGap=42)
    if seg is None:
        raise ValueError("Centreline not visible")
    best = None
    for u, v, w, h in seg.reshape(-1, 4):
        if abs(h - v) < 115 or abs(w - u) > 0.29 * abs(h - v):
            continue
        j = np.round(u + (w - u) / (h - v) * np.arange(-v, len(score) - v)).astype(int)
        weight = np.clip(score[np.arange(len(j)), np.clip(j, 0, len(y[0]) - 1)], 0, 38)
        weight[(j < 4) | (j > len(y[0]) - 5)] = 0
        # Prefer long strokes close to the rig's forward axis. Offset at
        # grid row 370 corresponds to 57 m ahead, prior width 4 m.
        value = weight.sum() / (1 + (abs(j[370] - 140) / 80) ** 2)
        if best is None or value > best[0]:
            best = value, j
    if best is None:
        raise ValueError("Insufficient longitudinal support")
    j = best[1]
    for radius in (8, 5, 4):
        u = np.clip(
            np.rint(j[:, None]).astype(int) + np.arange(-radius, radius + 1),
            0,
            score.shape[1] - 1,
        )
        a = score[np.arange(len(j))[:, None], u]
        keep = (a.max(1) > 9) & (j > 6) & (j < len(y[0]) - 7)
        wt = np.maximum(a, 0) ** 2
        centers = (u * wt).sum(1) / (wt.sum(1) + 1e-8)
        points = np.c_[x.ravel(), centers * 0.05 - 7]
        if keep.sum() < 115:
            raise ValueError("Insufficient line evidence")
        vx, vy, cx, cy = cv.fitLine(
            points[keep].astype("f"), cv.DIST_WELSCH, 0, 0.001, 0.00001
        ).ravel()
        if abs(vx) < 0.9:
            raise ValueError("Invalid line orientation")
        m = float(vy / vx)
        intercept = float(cy - cx * m)
        j = (m * x.ravel() + intercept + 7) / 0.05
    return m, intercept, points[keep]


def stripe(im, H, m, b):
    q = np.arange(20, 95, 0.05)[:, None]
    t = np.arange(-2, 2.01, 0.05)[None, :]
    v = sample(im, H, q - t * m, b + q * m + t)
    amp = v[:, :, 0] + 0.5 * v[:, :, 1]
    edge = amp[:, 38:43].mean(1) - 0.5 * (amp[:, 30:34] + amp[:, 47:51]).mean(1)
    edge = cv.GaussianBlur(edge[:, None], (1, 31), sigmaX=5).ravel()
    # edge matched filter at the first crossbar.
    a = np.clip(edge, 0, 60).astype("f")
    corr = cv.matchTemplate(
        a[:, None], np.r_[np.zeros(60), np.ones(60)].astype("f")[:, None], cv.TM_CCOEFF
    ).ravel()
    k = int(np.argmax(corr)) + 60
    return q[k, 0], v


def refine_axis(image, H, m, b, d):
    # Recenter on the native luminance ridge. Colour subsampling shifts thin strokes.
    q = np.arange(d + 1, d + 46, 0.25)[:, None]
    t = np.linspace(-0.25, 0.25, 31)[None, :]
    uv = cv.perspectiveTransform(
        np.stack([q - t * m, b + m * q + t], axis=-1).astype("f"), H
    )
    y = cv.remap(image, uv, None, cv.INTER_LANCZOS4)
    lum = (y[:, :, 1] + y[:, :, 2]) * 0.5
    amp = (
        lum
        - (lum[:, :3].mean(1, keepdims=True) + lum[:, -3:].mean(1, keepdims=True)) / 2
    )
    weight = np.maximum(amp, 0) ** 2
    center = (t * weight).sum(1) / (weight.sum(1) + 1e-7)
    pts = np.c_[q[:, 0] - m * center, b + m * q[:, 0] + center]
    ok = (np.abs(center) < 0.13) & (amp.max(1) > 7)
    if ok.sum() < 35:
        return m, b
    vx, vy, cx, cy = cv.fitLine(
        pts[ok].astype("f"), cv.DIST_HUBER, 0.025, 0.0001, 0.00001
    ).ravel()
    return float(vy / vx), float(cy - cx * vy / vx)


def match_layout(model, image, H, m, b, seed):
    """Detect transverse ridges, then robustly align the stand's ordered stop pattern."""
    cs = 1.0 / np.hypot(1, m)
    x = np.arange(-4.0, model["stations_m"][-1] + 4.0, 0.025)
    y = np.arange(-1.9, 1.91, 0.05)
    u, v = np.meshgrid(x, y)
    forward = seed + (u - v * m) * cs
    left = b + seed * m + (u * m + v) * cs
    uv = cv.perspectiveTransform(np.stack([forward, left], axis=-1).astype("f"), H)
    data = cv.remap(image, uv, None, cv.INTER_LANCZOS4)
    lum = 0.5 * (data[:, :, 1] + data[:, :, 2])

    # Remove broad illumination gradients along the approach axis.
    def ridge(sigma, outer):
        return cv.GaussianBlur(lum, (0, 1), sigmaX=sigma / 0.025) - cv.GaussianBlur(
            lum, (0, 1), sigmaX=outer / 0.025
        )

    response = 0.5 * ridge(0.15, 0.75) + 0.5 * ridge(0.22, 1.0)
    native = cv.remap(image, uv, None, cv.INTER_LINEAR)
    linear = 0.5 * (native[:, :, 1] + native[:, :, 2])
    native_response = linear - cv.GaussianBlur(linear, (0, 1), sigmaX=0.8 / 0.025)
    stations = np.array(model["stations_m"])

    def search(index, expected, radius):
        lo, hi = model["stop_lines"][index]["y_range_m"]
        band = (y >= lo) & (y <= hi) & (abs(y) > 0.23)
        p = response[band].mean(0)
        sl = np.flatnonzero(np.abs(x - expected) < radius)
        j = sl[np.argmax(p[sl])]
        curv = 2 * p[j] - p[j - 1] - p[j + 1]
        dx = 0.5 * (p[j + 1] - p[j - 1]) / max(float(curv), 1e-6)
        centre = float(x[j] + np.clip(dx, -0.5, 0.5) * 0.025)
        # No bar is synthesized from its slot. Keep the measured location and support.
        strength = float(p[j])
        fraction = float((response[band, j] > 0).mean())
        # Confirm on non-ringing linear interpolation too: a Lanczos side lobe alone
        # next to a strong stripe is not evidence of another stop line.
        linear_peak = float(np.max(native_response[band, j - 10 : j + 11].mean(0)))
        support = bool(
            strength > 0.18
            and fraction >= 0.35
            and linear_peak > 0.1
            and j not in (sl[0], sl[-1])
        )
        return centre, strength, fraction, support

    first = search(0, 0.0, 0.85)
    if not first[3]:
        raise ValueError("No visual support at terminal crossbar")
    detected = [first] + [
        search(j, first[0] + s, 0.72) for j, s in enumerate(stations) if j
    ]
    shift = np.asarray([r[0] for r in detected]) - stations
    strength = np.asarray([r[1] for r in detected])
    ok = np.asarray([r[3] for r in detected])
    if ok.sum() < 3:
        raise ValueError("Insufficient crossbar evidence")
    # The wide, near bar has two arms and sets the origin. Farther strokes have
    # poorer ground sampling. Huber weights suppress specular and shadow outliers.
    resolution = (seed + stations) ** 2 / (model["K"][1][1] * mount(model))
    weights = ok * np.sqrt(np.clip(strength, 0.1, 20)) / resolution**2
    weights[0] *= 4.0
    weights *= np.minimum(1.0, 0.18 / (np.abs(shift - shift[0]) + 1.0e-7))
    offset = float(np.average(shift, weights=weights))
    # Fuse subpixel observations with the rigid spacing constraint. Assume 5 cm
    # spacing uncertainty and 0.25-pixel longitudinal image uncertainty.
    gain = 0.05**2 / (0.05**2 + (0.25 * resolution) ** 2)
    matches = []
    for j, (u0, amplitude, fraction, found) in enumerate(detected):
        template = model["stop_lines"][j]
        raw = u0 - offset
        fitted = stations[j] + gain[j] * (raw - stations[j]) if j else 0.0
        matches.append(
            {
                "id": j + 1,
                "aircraft": template["aircraft"],
                "measured_x_m": raw,
                "detected": found,
                "score": amplitude,
                "positive_fraction": fraction,
                "x_m": float(fitted) if found else None,
                "template_x_m": float(stations[j]),
                "source": "image_and_layout" if found else "no_observation",
                "y_range_m": template["y_range_m"],
            }
        )
    return seed + offset * cs, matches


def solve(model, image):
    """Fit T_stand_from_lidar from a fixed camera median BGR image (ROI in model)."""
    image = np.asarray(image, dtype=np.float32)
    if image.ndim != 3 or image.shape[2] != 3 or not np.isfinite(image).all():
        raise ValueError("Invalid BGR input")
    f = evidence(image)
    H = plane(model)
    m, b, points = locate(f, H)
    coarse, v = stripe(f, H, m, b)
    # The through-bar extends on BOTH sides of the centreline. Side profiles reject a
    # false end where the centre stroke is dimmed by a shadow or chroma subsampling.
    u = np.arange(-2.0, 2.01, 0.05)
    q = np.arange(20, 95, 0.05)
    half = model["widths_m"][0] * 0.5
    band = (np.abs(u) > 0.35) & (np.abs(u) < 0.93 * half)
    value = v[:, :, 0] + 0.7 * v[:, :, 1]

    def peak(profile, lo, hi):
        a = cv.GaussianBlur(profile[:, None], (1, 0), sigmaX=6).ravel()
        a -= cv.GaussianBlur(profile[:, None], (1, 0), sigmaX=23).ravel()
        sel = np.flatnonzero((q > lo) & (q < hi))
        if not sel.size:
            raise ValueError("Missing near crossbar")
        j = sel[np.argmax(a[sel])]
        if j == 0 or j == len(a) - 1:
            raise ValueError("Crossbar outside view")
        curvature = a[j + 1] + a[j - 1] - 2 * a[j]
        shift = 0.5 * (a[j - 1] - a[j + 1]) / curvature if curvature < 0 else 0
        return float(q[j] + 0.05 * np.clip(shift, -0.5, 0.5)), float(a[j])

    d, strength = peak(value[:, band].mean(1), coarse - 2.75, coarse + 1.15)
    if not np.isfinite(strength) or not np.isfinite(m):
        raise ValueError("Invalid measurement")
    m, b = refine_axis(image, H, m, b, d)
    d, stops = match_layout(model, image, H, m, b, d)
    a = np.arctan(m)
    cs, sn = np.cos(a), np.sin(a)
    O = np.array([d, b + m * d, -mount(model)])
    rect = np.eye(4)
    rect[:2, :2] = [[cs, sn], [-sn, cs]]
    rect[:3, 3] = -rect[:3, :3] @ O
    # rect maps the level, forward-left-up plane to the visually detected stand.
    # The optical centre and the OT128 origin are physically distinct.
    camera = rect @ B @ np.linalg.inv(T)
    lidar = camera @ T
    # Preserve image measurements for independent inspection. Only report observed
    # segments. Template extents specify the search area, not the measured station.
    inlier = (np.abs(points[:, 1] - m * points[:, 0] - b) < 0.15) & (points[:, 0] > d)
    if inlier.sum() < 115:
        raise ValueError("Not enough inliers")
    far = float(np.percentile(points[inlier, 0], 98))
    supporting = (points[inlier, 0] - d) / cs
    span = float((far - d) / cs)
    if span < 15 or len(supporting) < 115 or strength < 0.40:
        raise ValueError("Weak marking support")

    def transform(x, y):
        return [float((x - d) / cs), float(y / cs), 0.0]

    marks = [{"id": 0, "ends": [transform(d, 0), transform(far, 0)]}]
    for stop in stops:
        if stop["detected"]:
            marks.append(
                {
                    "id": stop["id"],
                    "ends": [[stop["x_m"], y, 0.0] for y in stop["y_range_m"]],
                    "source": stop["source"],
                }
            )
    boundary = O[:2] + np.array([cs, sn]) * span
    uv = cv.perspectiveTransform(np.array([[O[:2], boundary]], dtype="f"), H).reshape(
        -1, 2
    )
    return {
        "estimated_dof": ["x_m", "y_m", "yaw_deg"],
        "yaw_deg": float(np.rad2deg(np.arctan2(lidar[1, 0], lidar[0, 0]))),
        "line_support_samples": int(inlier.sum()),
        "line_fit_median_abs_m": float(
            np.median(abs(points[inlier, 1] - m * points[inlier, 0] - b)) * cs
        ),
        "T_stand_from_lidar": lidar.tolist(),
        "R_stand_from_lidar": lidar[:3, :3].tolist(),
        "t_stand_from_lidar_m": lidar[:3, 3].tolist(),
        "T_stand_from_camera": camera.tolist(),
        "convention": "column vectors, metres. +X away from terminal, +Y left, +Z up",
        "constraints": {
            "level_mount": True,
            "nominal_height_m": model["nominal_height_m"],
            "marking_height_m": model["marking_height_m"],
            "visual_dof": ["longitudinal", "lateral", "yaw"],
        },
        "centerline_uv": (uv + model["origin_px"]).tolist(),
        "markings": marks,
        "stop_lines": stops,
        "detected_count": sum(line["detected"] for line in stops),
        "support_m": span,
        "coarse_forward_m": float(coarse),
        "refined_forward_m": d,
        "source": model["source"],
        "frames": model["indices"],
        "frame_sha256": model["hashes"],
    }
