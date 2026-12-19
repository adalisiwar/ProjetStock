"""Audit YOLO-seg empty polygons and write overlay previews + a stats CSV."""
from __future__ import annotations

import csv
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(r"C:\Users\siwar\Desktop\ProjetStock\computer_vison\empty_space\void space in shelf")
OUT = Path(r"C:\Users\siwar\Desktop\ProjetStock\computer_vison\empty_space\annotation_review")
SPLITS = ("train", "valid", "test")
MIN_AREA_REVIEW = 0.004  # 0.4 % of image: smaller holes are often residual gaps
MAX_AREA_REVIEW = 0.25


def parse_polys(label_path: Path):
    text = label_path.read_text(encoding="utf-8").strip() if label_path.exists() else ""
    if not text:
        return []
    polys = []
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) < 7:
            continue
        coords = np.array([float(x) for x in parts[1:]], dtype=np.float64)
        if coords.size % 2:
            continue
        polys.append(coords.reshape(-1, 2))
    return polys


def poly_area_norm(xy: np.ndarray) -> float:
    if len(xy) < 3:
        return 0.0
    x, y = xy[:, 0], xy[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2.0)


def flags_for(xy: np.ndarray, area: float):
    flags = []
    n = len(xy)
    if area < 0.0015:
        flags.append("tiny")
    elif area < MIN_AREA_REVIEW:
        flags.append("small")
    if area > MAX_AREA_REVIEW:
        flags.append("huge")
    if n <= 6:
        flags.append("boxy")
    if xy[:, 1].max() > 0.97:
        flags.append("touches_bottom")
    if xy[:, 0].min() < 0.01 or xy[:, 0].max() > 0.99:
        flags.append("touches_side")
    xs, ys = xy[:, 0], xy[:, 1]
    bw, bh = xs.max() - xs.min(), ys.max() - ys.min()
    if bw > 1e-6 and bh > 1e-6:
        fill = area / (bw * bh)
        if fill < 0.25:
            flags.append("sparse_fill")
        if bw / bh > 8 or bh / bw > 8:
            flags.append("sliver")
    return flags


def draw_overlay(img, polys, color=(0, 165, 255)):
    vis = img.copy()
    h, w = vis.shape[:2]
    overlay = vis.copy()
    for xy in polys:
        pts = np.stack([xy[:, 0] * w, xy[:, 1] * h], axis=1).astype(np.int32)
        cv2.fillPoly(overlay, [pts], color)
        cv2.polylines(vis, [pts], True, (0, 255, 255), 2, cv2.LINE_AA)
    return cv2.addWeighted(overlay, 0.35, vis, 0.65, 0)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for split in SPLITS:
        images_dir = ROOT / split / "images"
        labels_dir = ROOT / split / "labels"
        split_out = OUT / split
        split_out.mkdir(exist_ok=True)
        for img_path in sorted(images_dir.glob("*")):
            if img_path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue
            label_path = labels_dir / (img_path.stem + ".txt")
            polys = parse_polys(label_path)
            img = cv2.imread(str(img_path))
            if img is None:
                continue
            areas = [poly_area_norm(p) for p in polys]
            inst_flags = [flags_for(p, a) for p, a in zip(polys, areas)]
            flat_flags = sorted({f for fs in inst_flags for f in fs})
            rows.append(
                {
                    "split": split,
                    "file": img_path.name,
                    "n": len(polys),
                    "area_sum": round(sum(areas), 5),
                    "area_min": round(min(areas), 5) if areas else 0.0,
                    "area_max": round(max(areas), 5) if areas else 0.0,
                    "flags": "|".join(flat_flags),
                    "label_path": str(label_path),
                    "image_path": str(img_path),
                }
            )
            if polys:
                vis = draw_overlay(img, polys)
                tag = ("_" + "_".join(flat_flags)) if flat_flags else ""
                cv2.imwrite(str(split_out / f"{img_path.stem}{tag}.jpg"), vis, [int(cv2.IMWRITE_JPEG_QUALITY), 70])

    csv_path = OUT / "annotation_stats.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    flagged = [r for r in rows if r["flags"]]
    print(f"images={len(rows)} flagged={len(flagged)} overlays={OUT}")
    from collections import Counter

    c = Counter()
    for r in flagged:
        for fl in r["flags"].split("|"):
            c[fl] += 1
    print("flag counts:", dict(c))
    tiny = [r for r in rows if "tiny" in r["flags"] or "small" in r["flags"]]
    print(f"small/tiny images={len(tiny)}")


if __name__ == "__main__":
    main()
