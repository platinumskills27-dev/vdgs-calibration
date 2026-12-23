"""Render decoded returns in the visually estimated stand frame. Evaluation only."""

import hashlib
import json
import os
import subprocess
import sys
from functools import lru_cache

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from tests.paths import FLEET, TEST_DIR, WORKSPACE
from tests.validate import apply, records

cv.setNumThreads(1)
W, H = 1600, 900
INK = (229, 240, 248)
GRAY = (151, 177, 196)
BLUE = (113, 183, 245)
OBS = (43, 226, 196)
GT = (255, 176, 78)
GRID = (31, 54, 72)
TAG = (183, 166, 245)
AX = [(249, 113, 115), (107, 219, 150), (102, 171, 255)]


@lru_cache(None)
def font(size, bold=False, mono=False):
    if mono:
        return ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", size
        )
    name = "Bold" if bold else "Regular"
    return ImageFont.truetype(
        "/usr/share/fonts/opentype/noto/NotoSansCJK-" + name + ".ttc", size, index=2
    )


def text(draw, x, y, s, n=19, c=INK, bold=False, mono=False, anchor="lm"):
    draw.text((x, y), str(s), c, font=font(n, bold, mono), anchor=anchor)


def xy(p):
    return tuple(np.rint(p).astype(int).tolist())


def line(canvas, p, q, c, w=1, dashed=False):
    if not dashed:
        cv.line(canvas, xy(p), xy(q), c, w, cv.LINE_AA)
        return
    v = q - p
    l = max(0.1, np.linalg.norm(v))
    for k in np.arange(0, l, 15.0):
        cv.line(
            canvas, xy(p + k / l * v), xy(p + min(k + 8, l) / l * v), c, w, cv.LINE_AA
        )


def arrows(canvas, origin, R, proj, length):
    for j in range(3):
        vec = proj @ R[:, j]
        end = origin + length * vec
        cv.arrowedLine(
            canvas, xy(origin), xy(end), AX[j], 2, cv.LINE_AA, tipLength=0.14
        )
        cv.putText(
            canvas,
            "XYZ"[j],
            xy(end + vec * 12 + [-5, 5]),
            cv.FONT_HERSHEY_SIMPLEX,
            0.47,
            AX[j],
            1,
            cv.LINE_AA,
        )
    cv.circle(canvas, xy(origin), 4, INK, -1, cv.LINE_AA)


def paint_mapping(canvas, obs, gt, fn, roi, zoom=False):
    sub = canvas[roi[1] : roi[3], roi[0] : roi[2]]
    for marks, color, dots in ((obs, OBS, False), (gt, GT, True)):
        for endpoints in marks:
            p, q = fn(endpoints) - np.array(roi[:2])
            line(
                sub,
                p,
                q,
                color,
                (2 if dots else 4) if zoom else (1 if dots else 3),
                dots,
            )


def project_axes(az, el):
    a, e = np.radians([az, el])
    return np.array(
        [
            [np.cos(a), np.sin(a), 0.0],
            [np.sin(a) * np.sin(e), -np.cos(a) * np.sin(e), -np.cos(e)],
        ]
    )


def background(case, meta, est, info, M):
    # Only the viewing direction depends on the turn side. No model or truth point is rendered as a return.
    sgn = 1 if meta["frames"][0]["stand_pose"][1] >= 0 else -1
    A = project_axes(sgn * 22, 34) * 5.92
    shift = np.array([405, 385 - 30 * sgn])

    def world(p):
        return np.asarray(p) @ A.T + shift

    def zoom(p):
        return np.asarray(p)[..., :2] * [35.0, -35.0] + [630, 768]

    rgb = np.zeros((H, W, 3), np.uint8)
    rgb[:] = (10, 20, 32)
    rgb[94:617] = np.linspace([11, 24, 38], [17, 35, 50], 523).astype("u1")[:, None]
    sub = rgb[94:617]
    for x in range(-80, 281, 10):
        line(
            sub,
            world([x, -150, 0]) - [0, 94],
            world([x, 150, 0]) - [0, 94],
            GRID if x % 50 else (43, 68, 84),
        )
    for y in range(-140, 141, 10):
        line(sub, world([-140, y, 0]) - [0, 94], world([300, y, 0]) - [0, 94], GRID)
    gt = [
        apply(np.array(ends), M)
        for ends in [meta["centerline"]] + [l["ends"] for l in meta["stop_lines"]]
    ]
    obs = [np.asarray(m["ends"]) for m in est["markings"]]
    paint_mapping(rgb, obs, gt, world, [0, 94, W, 617])
    line(rgb, world([0, 0, 0]), world([0, 0, 3]), INK, 1)
    cv.circle(rgb, xy(shift), 7, INK, 2, cv.LINE_AA)
    camera = np.asarray(est["T_stand_from_camera"])
    C = camera[:3, 3]
    L = M[:3, 3]
    line(rgb, world(L), world([*L[:2], 0]), GRAY, 2)
    for s in [-1, 1]:
        ray = camera[:3, :3] @ np.array([s * 12.0, 3.0, 20.0])
        line(rgb, world(C), world(C + ray), TAG, 1)
    cv.circle(rgb, xy(world(L)), 6, BLUE, -1, cv.LINE_AA)
    line(rgb, world(C), world(C + camera[:3, 2] * 14), TAG, 2)
    for x in (20, 40, 60, 80, 100, 120, 140, 160):
        p = world([x, -5, 0])
        cv.putText(rgb, str(x) + "m", xy(p + [-9, 13]), 0, 0.4, GRAY, 1, cv.LINE_AA)
    im = Image.fromarray(rgb)
    dr = ImageDraw.Draw(im)
    text(dr, 36, 42, "VDGS", 32, OBS, True)
    text(dr, 171, 43, "机位自标定验证", 27, INK, True)
    text(
        dr,
        418,
        44,
        case + "   /   " + meta["stand"] + "   /   " + meta["model"],
        24,
        INK,
        mono=True,
    )
    text(dr, 1062, 44, "OT128    10 Hz", 19, GRAY, mono=True)
    text(dr, 35, 122, "固定三维视角", 20, INK, True)
    text(dr, 35, 151, "网格间距 10 m", 16, GRAY)
    text(dr, *xy(world(L) + [-40, -29]), "相机 / 雷达", 17, TAG, True)
    text(dr, *xy(shift + [-23, 31]), "原点 O", 17, INK, True)
    for x, c, s in [
        (948, OBS, "视觉拟合"),
        (1108, GT, "机位真值"),
        (1270, (132, 214, 255), "动态点云"),
        (1426, GRAY, "静态抽样"),
    ]:
        if c == GT:
            for i in range(3):
                dr.line((x + 12 * i, 123, x + 12 * i + 7, 123), c, 3)
        else:
            dr.line((x, 123, x + 32, 123), c, 3)
        text(dr, x + 43, 122, s, 17, INK)
    for x in [555, 1148]:
        dr.line((x, 647, x, 863), (51, 70, 88), 1)
    text(dr, 34, 656, "传感器位姿", 22, INK, True)
    text(dr, 191, 657, "机位系坐标  ·  m", 16, GRAY)
    for j, (name, T, col) in enumerate([("广角相机", camera, TAG), ("OT128", M, BLUE)]):
        yy = 721 + j * 105
        text(dr, 172, yy - 10, name, 18, col, True)
        text(
            dr,
            172,
            yy + 20,
            "  ".join(f"{p:+.3f}" for p in T[:3, 3]),
            19,
            INK,
            mono=True,
        )
    text(dr, 589, 656, "停位区俯视", 22, INK, True)
    target = next(r["id"] for r in meta["stop_lines"] if r["target"])
    text(dr, 750, 657, f"本机 S{target}    ·    六条停止线整体匹配", 16, GRAY)
    for bar in est["stop_lines"]:
        if bar["detected"]:
            x = 630 + 35 * bar["x_m"]
            text(
                dr,
                x,
                691,
                f"S{bar['id']}",
                16,
                INK if bar["id"] != target else GT,
                True,
                anchor="mm",
            )
    for x in [0, 3, 6, 9, 12]:
        xx = 630 + x * 35
        dr.line((xx, 697, xx, 832), GRID, 1)
        text(dr, xx, 851, str(x) + " m", 15, GRAY, anchor="mm")
    text(dr, 1182, 656, "独立误差检查", 22, INK, True)
    for idx, (title, key, unit) in enumerate(
        [
            ("雷达位置", "translation_error_m", "m"),
            ("航向角", "angle_deg", "°"),
            ("原点重投影", "origin_reprojection_px", "px"),
            ("停止线最大纵差", "max_stop_dx_m", "m"),
        ]
    ):
        text(dr, 1182, 709 + idx * 44, title, 18, GRAY)
        text(
            dr,
            1550,
            709 + idx * 44,
            f"{info[key]:.3f} {unit}",
            21,
            INK,
            mono=True,
            anchor="rm",
        )
    rgb = np.array(im).copy()
    paint_mapping(rgb, obs, gt, zoom, [580, 690, 1124, 835], True)
    cv.circle(rgb, xy(zoom([0, 0, 0])), 6, INK, 1, cv.LINE_AA)
    arrows(rgb, np.array([94, 723]), camera[:3, :3], project_axes(-32, 35), 39)
    arrows(rgb, np.array([94, 839]), M[:3, :3], project_axes(-32, 35), 39)
    return rgb, A.astype("f"), shift.astype("f")


def render(case, preview=False):
    out = TEST_DIR / "results" / case
    info = json.loads((out / "validation.json").read_text())
    assert info["final_rgb"]
    meta = json.loads((FLEET / case / "gt.json").read_text())
    est = json.loads((out / "extrinsics.json").read_text())
    M = np.array(est["T_stand_from_lidar"])
    bg, A, shift = background(case, meta, est, info, M)
    if not preview:
        binaries = WORKSPACE / "02_Tools/vdpk/imageio_ffmpeg/binaries"
        ffmpeg = next(binaries.glob("ffmpeg-linux*"), None)
        if ffmpeg is None:
            raise FileNotFoundError(f"Missing FFmpeg in {binaries}")
        dst = out / f"{case}_{meta['stand']}_calibration.mp4"
        tmp = dst.with_suffix(".work.mp4")
        args = [
            str(ffmpeg),
            "-loglevel",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "1600x900",
            "-r",
            "10",
            "-i",
            "-",
            "-threads",
            "3",
            "-c:v",
            "libx264",
            "-crf",
            "17",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(tmp),
        ]
        proc = subprocess.Popen(args, stdin=subprocess.PIPE)
    output = []
    rot = M[:3, :3].astype("f")
    tr = M[:3, 3].astype("f")
    saved = 0
    for k, ts, n, cloud in records(case):
        if preview and k not in [0, 400, 785, 899]:
            continue
        data = cloud["xyz"] @ rot.T + tr
        x, y, z = data.T
        uv = np.rint(data @ A.T + shift).astype("i")
        u, v = uv.T
        valid = (
            (v > 153)
            & (v < 610)
            & (u > 5)
            & (u < W - 5)
            & (x > -24)
            & (x < 230)
            & (np.abs(y) < 125)
            & (z > -0.55)
            & (z < 40)
        )
        dyn = valid & (cloud["changed"] != 0) & (z > 0.06)
        still = valid & ~dyn
        frame = bg.copy()
        ss = still & (np.abs(y) < 47) & (np.abs(z) > 0.06)
        frame[v[ss], u[ss]] = (70, 97, 119)
        pts = np.nonzero(dyn)[0]
        if len(pts):
            pts = pts[np.argsort(z[pts])]
            zz = np.clip(z[pts, None] / 14, 0, 1)
            cols = (
                (1 - zz) * np.array([55, 166, 255]) + zz * np.array([238, 253, 249])
            ).astype("uint8")
            for dx, dy in [(0, 1), (1, 0), (0, -1), (-1, 0), (0, 0)]:
                frame[v[pts] + dy, u[pts] + dx] = (
                    cols if dx == dy else (cols * 0.83).astype("uint8")
                )
        output.append(len(pts))
        cv.putText(
            frame,
            f"{(ts - 1797897600.0 - 0.099944):05.1f} s".replace("-00.0", "000.0"),
            (1288, 53),
            0,
            0.8,
            INK,
            2,
            cv.LINE_AA,
        )
        cv.putText(
            frame, f"{k + 1:03d} / 900", (1430, 53), 0, 0.68, GRAY, 1, cv.LINE_AA
        )
        frame[87:91, :] = (36, 57, 72)
        frame[87:91, : round(W * (k + 1) / 900)] = OBS
        if preview or k == 620:
            fn = f"preview_{k}.jpg" if preview else "cover.jpg"
            cv.imwrite(
                str(out / fn),
                cv.cvtColor(frame, cv.COLOR_RGB2BGR),
                [cv.IMWRITE_JPEG_QUALITY, 95],
            )
        if not preview:
            proc.stdin.write(frame)
            saved += 1
    if preview:
        return
    proc.stdin.close()
    if proc.wait() != 0 or saved != 900:
        raise RuntimeError("Encode failed")
    check = subprocess.run(
        [
            str(ffmpeg),
            "-v",
            "error",
            "-xerror",
            "-threads",
            "2",
            "-i",
            str(tmp),
            "-progress",
            "pipe:1",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    assert b"frame=900\n" in check.stdout and b"out_time_us=90000000" in check.stdout
    tmp.replace(dst)
    manifest = {
        "name": dst.name,
        "sha256": hashlib.sha256(dst.read_bytes()).hexdigest(),
        "frames": saved,
        "pose_sha256": hashlib.sha256(
            (out / "extrinsics.json").read_bytes()
        ).hexdigest(),
        "bytes": dst.stat().st_size,
        "frames_with_motion": int(np.count_nonzero(output)),
    }
    (out / "proof.json").write_text(json.dumps(manifest, indent=2))
    print(case, manifest["bytes"], manifest["frames_with_motion"], flush=True)


if __name__ == "__main__":
    for case in sys.argv[1:]:
        render(case, os.environ.get("PREVIEW") == "1")
