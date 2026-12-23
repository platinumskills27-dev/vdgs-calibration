"""Offline conversion: store only distances in a local marking frame, keyed by stand."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def template(meta):
    a, b = np.array(meta["centerline"], float)
    x = (b - a) / np.linalg.norm(b - a)
    stops = sorted(meta["stop_lines"], key=lambda z: z["id"])
    cross = np.diff(stops[0]["ends"], axis=0).ravel()
    y = cross - x * (cross @ x)
    y /= np.linalg.norm(y)
    lines = []
    for row in stops:
        coords = ((np.array(row["ends"]) - a) @ np.stack([x, y]).T).round(5)
        coords[abs(coords) < 1e-6] = 0
        if abs(coords[0, 0] - coords[1, 0]) > 0.001:
            raise ValueError("Not a transverse stop bar")
        lines.append(
            {
                "id": row["id"],
                "aircraft": row["labels"],
                "x_m": float(coords[0, 0]),
                "y_range_m": sorted(coords[:, 1].tolist()),
            }
        )
    if not lines or abs(lines[0]["x_m"]) > 0.01:
        raise ValueError("Terminal endpoint not found")
    return {
        "centerline_start_m": [0, 0],
        "centerline_direction": [1, 0],
        "stop_lines": lines,
    }, round(float(np.linalg.norm(b - a)), 5)


def build(fleet):
    library = {"version": 1, "unit": "m", "layouts": {}, "stands": {}}
    index = {}
    for folder in sorted(p for p in fleet.iterdir() if p.is_dir()):
        meta = json.loads((folder / "gt.json").read_text())
        stand = meta["stand"].strip().upper()
        layout, length = template(meta)
        code = (
            "layout_"
            + hashlib.sha256(json.dumps(layout, sort_keys=True).encode()).hexdigest()[
                :10
            ]
        )
        library["layouts"][code] = layout
        entry = library["stands"].setdefault(
            stand, {"layout_id": code, "observed_extents_m": []}
        )
        if entry["layout_id"] != code:
            raise ValueError("Inconsistent stop geometry for " + stand)
        entry["observed_extents_m"] = sorted(
            set(entry["observed_extents_m"] + [length])
        )
        index[folder.name] = stand
    return library, index


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("fleet", type=Path)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    lib, index = build(args.fleet)
    args.output.mkdir(exist_ok=True, parents=True)
    for name, data in [("stand_library", lib), ("fleet30_stands", index)]:
        (args.output / (name + ".json")).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        )
    print(
        len(index),
        "videos",
        len(lib["stands"]),
        "stands",
        len(lib["layouts"]),
        "distinct stop patterns",
    )
