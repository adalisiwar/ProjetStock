"""Train/test leakage check for a YOLO-format dataset (read-only).

Two signals per test image:
  - source name: the part of the Roboflow file name before `_<ext>.rf.` (case-insensitive)
    also present in train;
  - pHash: minimum Hamming distance to any train image, over the test image's
    4 rotations x horizontal flip (Roboflow augmentations rotate/flip copies).

Usage:
    .venv/Scripts/python.exe audit/scripts/leak_check.py DATASET_DIR OUT_CSV [--threshold 8]
"""
import argparse
import csv
import re
from pathlib import Path

import imagehash
from PIL import Image, ImageOps

SOURCE_RE = re.compile(r"^(.*?)_(?:jpe?g|png|bmp|webp)\.rf\.[0-9a-f]+$", re.IGNORECASE)
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def source_name(path: Path) -> str:
    match = SOURCE_RE.match(path.stem)
    return (match.group(1) if match else path.stem).lower()


def variants(image):
    for angle in (0, 90, 180, 270):
        rotated = image.rotate(angle, expand=True)
        yield rotated
        yield ImageOps.mirror(rotated)


def split_dir(dataset: Path, name: str):
    for candidate in (dataset / name / "images", dataset / "images" / name):
        if candidate.is_dir():
            return candidate
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset")
    parser.add_argument("out_csv")
    parser.add_argument("--threshold", type=int, default=8)
    args = parser.parse_args()
    dataset = Path(args.dataset)

    train_dirs = [d for d in (split_dir(dataset, "train"),) if d]
    test_dir = split_dir(dataset, "test")
    if not train_dirs or test_dir is None:
        raise SystemExit("train/test image folders not found")

    train = []
    for directory in train_dirs:
        for path in sorted(directory.iterdir()):
            if path.suffix.lower() in IMAGE_EXT:
                with Image.open(path) as image:
                    train.append((path, imagehash.phash(image.convert("RGB"))))
    train_sources = {}
    for path, _ in train:
        train_sources.setdefault(source_name(path), []).append(path.name)

    rows = []
    for path in sorted(test_dir.iterdir()):
        if path.suffix.lower() not in IMAGE_EXT:
            continue
        with Image.open(path) as image:
            hashes = [imagehash.phash(v) for v in variants(image.convert("RGB"))]
        best_distance, best_train = min(
            ((min(h - t for h in hashes), tp.name) for tp, t in train),
            default=(99, ""),
        )
        source = source_name(path)
        rows.append({
            "test_image": path.name,
            "source": source,
            "source_in_train": bool(train_sources.get(source)),
            "min_phash_distance": best_distance,
            "closest_train_image": best_train,
            "phash_leak": best_distance <= args.threshold,
        })

    out = Path(args.out_csv)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    leaks = [r for r in rows if r["source_in_train"] or r["phash_leak"]]
    print(f"{dataset.name}: {len(train)} train, {len(rows)} test, "
          f"{sum(r['source_in_train'] for r in rows)} source-name leaks, "
          f"{sum(r['phash_leak'] for r in rows)} pHash leaks (<= {args.threshold})")
    for row in leaks:
        print("  LEAK", row["test_image"][:60], "| d =", row["min_phash_distance"], "|", row["closest_train_image"][:60])


if __name__ == "__main__":
    main()
