"""Refine YOLO-seg empty-space polygons so they hug empty shelf holes.

Writes a one-time backup of labels, then overwrites train/valid/test labels.
"""
from __future__ import annotations

import csv
import shutil
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(r"C:\Users\siwar\Desktop\ProjetStock\computer_vison\empty_space\void space in shelf")
REVIEW = Path(r"C:\Users\siwar\Desktop\ProjetStock\computer_vison\empty_space\annotation_review")
SPLITS = ("train", "valid", "test")
CLASS_ID = 0

MIN_AREA_KEEP = 0.00045
MIN_PIXELS = 90
LARGE_AREA = 0.012
EDGE_PRODUCT_DENSITY = 0.11
SLIVER_ASPECT = 8.5
SPARSE_FILL = 0.16
APPROX_EPS = 0.01
PRODUCT_DIST = 2.15
STRONG_PRODUCT_DIST = 3.2
KEEP_SHRINK_RATIO = 0.55


def parse_polys(label_path: Path) -> list[np.ndarray]:
    if not label_path.exists():
        return []
    text = label_path.read_text(encoding="utf-8").strip()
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


def write_polys(label_path: Path, polys: list[np.ndarray]) -> None:
    lines = []
    for xy in polys:
        if len(xy) < 3:
            continue
        xy = np.clip(xy, 0.0, 1.0)
        coords = " ".join(f"{v:.6f}" for v in xy.reshape(-1))
        lines.append(f"{CLASS_ID} {coords}")
    label_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def poly_area_norm(xy: np.ndarray) -> float:
    if len(xy) < 3:
        return 0.0
    x, y = xy[:, 0], xy[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2.0)


def rasterize(xy: np.ndarray, h: int, w: int) -> np.ndarray:
    mask = np.zeros((h, w), dtype=np.uint8)
    pts = np.stack([xy[:, 0] * w, xy[:, 1] * h], axis=1).astype(np.int32)
    if len(pts) >= 3:
        cv2.fillPoly(mask, [pts], 1)
    return mask


def mask_to_polys(mask: np.ndarray) -> list[np.ndarray]:
    h, w = mask.shape
    m = (mask > 0).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    out = []
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < MIN_PIXELS:
            continue
        comp = (labels == i).astype(np.uint8)
        contours, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            continue
        cnt = max(contours, key=cv2.contourArea)
        peri = cv2.arcLength(cnt, True)
        eps = max(1.0, APPROX_EPS * peri)
        approx = cv2.approxPolyDP(cnt, eps, True)
        if len(approx) < 3:
            approx = cnt
        xy = approx.reshape(-1, 2).astype(np.float64)
        xy[:, 0] /= w
        xy[:, 1] /= h
        if poly_area_norm(xy) < MIN_AREA_KEEP:
            continue
        out.append(xy)
    return out


def bbox_of(mask: np.ndarray, pad: int) -> tuple[int, int, int, int]:
    ys, xs = np.where(mask > 0)
    h, w = mask.shape
    if len(xs) == 0:
        return 0, 0, w, h
    x1 = max(0, int(xs.min()) - pad)
    y1 = max(0, int(ys.min()) - pad)
    x2 = min(w, int(xs.max()) + 1 + pad)
    y2 = min(h, int(ys.max()) + 1 + pad)
    return x1, y1, x2, y2


def interior_stats(img_lab: np.ndarray, mask: np.ndarray):
    erode = cv2.erode(mask, np.ones((5, 5), np.uint8), iterations=1)
    use = erode if erode.sum() >= 40 else mask
    pix = img_lab[use > 0]
    if len(pix) == 0:
        return None
    med = np.median(pix, axis=0)
    mad = np.median(np.abs(pix - med), axis=0) + 1e-3
    return med, mad, pix


def edge_density(gray: np.ndarray, mask: np.ndarray) -> float:
    edges = cv2.Canny(gray, 60, 160)
    m = mask > 0
    if m.sum() == 0:
        return 0.0
    return float(edges[m].mean() / 255.0)


def is_sliver(xy: np.ndarray, area: float) -> bool:
    xs, ys = xy[:, 0], xy[:, 1]
    bw, bh = xs.max() - xs.min(), ys.max() - ys.min()
    if bw < 1e-6 or bh < 1e-6:
        return True
    if bw / bh > SLIVER_ASPECT or bh / bw > SLIVER_ASPECT:
        return True
    if area / (bw * bh) < SPARSE_FILL and area < 0.01:
        return True
    return False


def empty_color_model(img_lab: np.ndarray, gray: np.ndarray, mask: np.ndarray):
    """Median color of the least-textured interior pixels (true empty, not packaging)."""
    edges = cv2.Canny(gray, 50, 140)
    erode = cv2.erode(mask, np.ones((5, 5), np.uint8), iterations=1)
    low = ((erode if erode.sum() >= 50 else mask) > 0) & (edges == 0)
    if low.sum() < 30:
        low = mask > 0
    pix = img_lab[low]
    if len(pix) == 0:
        return None
    med = np.median(pix, axis=0)
    mad = np.median(np.abs(pix - med), axis=0) + 1.0
    return med, mad


def refine_one(img_bgr: np.ndarray, xy: np.ndarray) -> list[np.ndarray]:
    h, w = img_bgr.shape[:2]
    orig = rasterize(xy, h, w)
    orig_area = float(orig.sum()) / (h * w)
    if orig_area < MIN_AREA_KEEP or orig.sum() < MIN_PIXELS:
        return []
    if is_sliver(xy, orig_area):
        return []

    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    dens = edge_density(gray, orig)

    # Whole polygon is packaging / shelf-lip texture, not an empty hole.
    if dens > EDGE_PRODUCT_DENSITY and orig_area < 0.03:
        return []

    model = empty_color_model(lab, gray, orig)
    if model is None:
        return [xy] if orig_area >= LARGE_AREA else []
    med, mad = model

    pad = 4
    x1, y1, x2, y2 = bbox_of(orig, pad)
    crop_lab = lab[y1:y2, x1:x2]
    crop_gray = gray[y1:y2, x1:x2]
    crop_mask = orig[y1:y2, x1:x2]
    dist = np.sqrt((((crop_lab - med) / (mad * 3.2)) ** 2).sum(axis=2))
    local_edge = cv2.Canny(crop_gray, 70, 180)
    local_std = cv2.blur((crop_gray.astype(np.float32) - cv2.blur(crop_gray.astype(np.float32), (7, 7))) ** 2, (7, 7))
    textured = (local_edge > 0) | (local_std > 140)

    # Start from the human polygon and only peel product-like pixels.
    product = (dist > PRODUCT_DIST) & textured
    product |= dist > STRONG_PRODUCT_DIST
    keep = ((crop_mask > 0) & (~product)).astype(np.uint8)
    keep = cv2.morphologyEx(keep, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    keep = cv2.morphologyEx(keep, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))

    n, labels, _, _ = cv2.connectedComponentsWithStats(keep, 8)
    cleaned = np.zeros_like(keep)
    for i in range(1, n):
        comp = labels == i
        if comp.sum() >= MIN_PIXELS and (comp & (crop_mask > 0)).sum() >= 20:
            cleaned[comp] = 1

    full = np.zeros_like(orig)
    full[y1:y2, x1:x2] = cleaned
    new_area = float(full.sum()) / (h * w)

    if new_area < MIN_AREA_KEEP:
        return [xy] if orig_area >= LARGE_AREA else []
    if orig_area >= LARGE_AREA and new_area < orig_area * KEEP_SHRINK_RATIO:
        return [xy]

    polys = mask_to_polys(full)
    out = []
    for p in polys:
        a = poly_area_norm(p)
        if a < MIN_AREA_KEEP or is_sliver(p, a):
            continue
        out.append(p)
    if not out and orig_area >= LARGE_AREA:
        return [xy]
    return out


def iou_masks(a: np.ndarray, b: np.ndarray) -> float:
    inter = np.logical_and(a, b).sum()
    union = np.logical_or(a, b).sum()
    return float(inter) / float(union) if union else 0.0


def merge_polys(polys: list[np.ndarray], h: int, w: int) -> list[np.ndarray]:
    if len(polys) <= 1:
        return polys
    masks = [rasterize(p, h, w) for p in polys]
    used = [False] * len(polys)
    out = []
    for i in range(len(polys)):
        if used[i]:
            continue
        acc = masks[i].copy()
        used[i] = True
        changed = True
        while changed:
            changed = False
            for j in range(len(polys)):
                if used[j]:
                    continue
                if iou_masks(acc > 0, masks[j] > 0) >= 0.25 or (
                    np.logical_and(cv2.dilate(acc, np.ones((5, 5), np.uint8)), masks[j]).sum() > 40
                    and poly_area_norm(polys[j]) < 0.01
                ):
                    acc = np.maximum(acc, masks[j])
                    used[j] = True
                    changed = True
        out.extend(mask_to_polys(acc))
    # drop remaining slivers
    final = []
    for p in out:
        a = poly_area_norm(p)
        if a >= MIN_AREA_KEEP and not is_sliver(p, a):
            final.append(p)
    return final


def draw_overlay(img, polys, color=(0, 165, 255)):
    vis = img.copy()
    h, w = vis.shape[:2]
    overlay = vis.copy()
    for xy in polys:
        pts = np.stack([xy[:, 0] * w, xy[:, 1] * h], axis=1).astype(np.int32)
        cv2.fillPoly(overlay, [pts], color)
        cv2.polylines(vis, [pts], True, (0, 255, 255), 2, cv2.LINE_AA)
    return cv2.addWeighted(overlay, 0.35, vis, 0.65, 0)


def backup_labels() -> Path:
    bak = ROOT / "labels_backup_original"
    if bak.exists():
        return bak
    for split in SPLITS:
        src = ROOT / split / "labels"
        dst = bak / split
        dst.mkdir(parents=True, exist_ok=True)
        for f in src.glob("*.txt"):
            shutil.copy2(f, dst / f.name)
    return bak


def process_image(img_path: Path, label_path: Path, write: bool) -> dict:
    img = cv2.imread(str(img_path))
    if img is None:
        return {"file": img_path.name, "status": "unreadable"}
    h, w = img.shape[:2]
    orig = parse_polys(label_path)
    refined: list[np.ndarray] = []
    dropped = 0
    for xy in orig:
        got = refine_one(img, xy)
        if not got:
            dropped += 1
        refined.extend(got)
    refined = merge_polys(refined, h, w)
    if write:
        write_polys(label_path, refined)
    return {
        "file": img_path.name,
        "n_before": len(orig),
        "n_after": len(refined),
        "dropped": dropped,
        "area_before": round(sum(poly_area_norm(p) for p in orig), 5),
        "area_after": round(sum(poly_area_norm(p) for p in refined), 5),
        "changed": len(orig) != len(refined)
        or abs(sum(poly_area_norm(p) for p in orig) - sum(poly_area_norm(p) for p in refined)) > 1e-4,
        "orig": orig,
        "refined": refined,
        "img": img,
    }


def run_samples():
    samples = [
        ("train", "007_jpg.rf.bdb34cfae58d4cb788824a456a70ca05.jpg"),
        ("train", "010_jpg.rf.bc47ccb53a04bc898daec87cbf11b20a.jpg"),
        ("train", "024_jpg.rf.0ec4129f3b0c2461ec820c4069dcb8ef.jpg"),
        ("train", "033jpg_jpg.rf.3dfbf13ce0cc12697a6832f22d7953ca.jpg"),
        ("train", "33jpg_jpg.rf.3dfbf13ce0cc12697a6832f22d7953ca.jpg"),
        ("train", "057_jpg.rf.4f1d4ef869b7d6608fb8fac718bf726e.jpg"),
        ("train", "070_jpg.rf.2e6b5a123752b3b754f1359c3f59df33.jpg"),
        ("train", "073_jpg.rf.b91274f5a195e5f17b33ab22f2b5ad19.jpg"),
        ("train", "079_jpg.rf.9eda73213804128716b6669ba1065b97.jpg"),
        ("train", "089_jpg.rf.cb2c042e4c62855eb89a67abca1db531.jpg"),
        ("train", "135_jpg.rf.a1c50b087e68f3967ecccc78d3bb1564.jpg"),
        ("train", "168_jpg.rf.324057ffbc75cf9bbd5dea2f39df6096.jpg"),
        ("train", "1753483296033_jpg.rf.9117b3f19cd163c486a2e20d322d9470.jpg"),
        ("train", "im134_png_jpg.rf.4fb8307cffee0b11e32e4da98fdacd34.jpg"),
        ("train", "im283_png_jpg.rf.847948b24afdf701ae167b88130adad2.jpg"),
        ("train", "1bc0b8b9-10d1-4f43-83fc-cb9dd811ad7a_jpg.rf.e8d0ec1ec40d576909b5f14bb4ee7756.jpg"),
    ]
    out = REVIEW / "samples_corrected"
    out.mkdir(parents=True, exist_ok=True)
    for split, name in samples:
        img_path = ROOT / split / "images" / name
        if not img_path.exists():
            print("missing", name)
            continue
        lab = ROOT / split / "labels" / (Path(name).stem + ".txt")
        info = process_image(img_path, lab, write=False)
        vis = draw_overlay(info["img"], info["refined"], color=(0, 220, 0))
        cv2.imwrite(str(out / name), vis, [int(cv2.IMWRITE_JPEG_QUALITY), 78])
        print(
            f"{name}: {info['n_before']}->{info['n_after']} "
            f"area {info['area_before']}->{info['area_after']} dropped={info['dropped']}"
        )


def main():
    bak = backup_labels()
    print("backup", bak)
    rows = []
    n_changed = 0
    for split in SPLITS:
        images_dir = ROOT / split / "images"
        labels_dir = ROOT / split / "labels"
        after_dir = REVIEW / "after" / split
        after_dir.mkdir(parents=True, exist_ok=True)
        for img_path in sorted(images_dir.glob("*")):
            if img_path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue
            lab = labels_dir / (img_path.stem + ".txt")
            info = process_image(img_path, lab, write=True)
            row = {k: info[k] for k in ("file", "n_before", "n_after", "dropped", "area_before", "area_after", "changed")}
            row["split"] = split
            rows.append(row)
            if info["changed"]:
                n_changed += 1
            if info["refined"] or info["changed"]:
                vis = draw_overlay(info["img"], info["refined"], color=(0, 200, 0))
                cv2.imwrite(str(after_dir / img_path.name), vis, [int(cv2.IMWRITE_JPEG_QUALITY), 68])
    csv_path = REVIEW / "correction_log.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"images={len(rows)} changed={n_changed} log={csv_path}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "samples":
        run_samples()
    else:
        main()
