"""Rule-v2 re-annotation helper for the empty-space dataset (see CONVENTIONS.md).

Usage (run from anywhere, with the project .venv):
  python annotate_v2.py show <split> <start> <count>   review views -> _review/v_<idx>.jpg (grid + original labels)
  python annotate_v2.py zoom <split> <idx> x1 y1 x2 y2    full-res crop -> _review/zoom.jpg
  python annotate_v2.py decide < lines.txt              record decisions, run SAM2, write labels, render check sheets
  python annotate_v2.py status                          progress + negative ratio per split
  python annotate_v2.py dedupe [max_dist] [apply]       val/test near-duplicates of train (apply = drop them)
  python annotate_v2.py build                          assemble "void space in shelf v2" (images, labels, data.yaml)

Decision line:  <split> <idx> <pos|neg|exc> [zone] [zone] ...  # note
  zone = [x1,y1,x2,y2]                 box in normalized image coords, SAM2 refines inside it
       | [x1,y1,x2,y2|px,py;px,py]     + positive points inside the void
       | [x1,y1,x2,y2|px,py|nx,ny]     + negative points (on products to exclude)
       | [!x1,y1,x2,y2]                use the box itself (rectangular void, SAM unusable)
       | [oN]                          keep original polygon N unchanged (already rule-compliant)
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
EMPTY_SPACE = HERE.parent
SRC = EMPTY_SPACE / "void space in shelf"
ORIG_LABELS = SRC / "labels_backup_original"
DST = EMPTY_SPACE / "void space in shelf v2"
LABELS = HERE / "labels"
REVIEW = HERE / "_review"
LEDGER = HERE / "decisions.jsonl"
SAM_WEIGHTS = EMPTY_SPACE.parents[1] / "weights" / "sam2.1_b.pt"
SPLITS = ("train", "valid", "test")
IMG_EXT = {".jpg", ".jpeg", ".png"}


def images(split: str) -> list[str]:
    return sorted(p.name for p in (SRC / split / "images").iterdir() if p.suffix.lower() in IMG_EXT)


def read_polys(path: Path) -> list[np.ndarray]:
    out = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            v = line.split()
            if len(v) >= 7 and len(v) % 2 == 1:
                out.append(np.array(v[1:], float).reshape(-1, 2))
    return out


def ledger() -> dict[tuple[str, str], dict]:
    out = {}
    if LEDGER.exists():
        for line in LEDGER.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                out[(d["split"], d["name"])] = d
    return out


def draw_grid(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    for k in range(1, 10):
        x, y = int(w * k / 10), int(h * k / 10)
        cv2.line(img, (x, 0), (x, h), (255, 255, 0), 1)
        cv2.line(img, (0, y), (w, y), (255, 255, 0), 1)
        for px, py in ((x + 2, 12), (2, y - 3)):
            cv2.putText(img, f".{k}", (px, py), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 3)
            cv2.putText(img, f".{k}", (px, py), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 0), 1)
    return img


def draw_polys(img: np.ndarray, polys, color, fill=0.0) -> np.ndarray:
    h, w = img.shape[:2]
    if fill:
        overlay = img.copy()
        for xy in polys:
            cv2.fillPoly(overlay, [(xy * [w, h]).astype(np.int32)], color)
        img = cv2.addWeighted(overlay, fill, img, 1 - fill, 0)
    for i, xy in enumerate(polys):
        pts = (xy * [w, h]).astype(np.int32)
        cv2.polylines(img, [pts], True, color, 2 if fill else 1, cv2.LINE_AA)
        c = tuple(pts.mean(0).astype(int))
        cv2.putText(img, str(i), c, cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 3)
        cv2.putText(img, str(i), c, cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)
    return img


def fit(img: np.ndarray, max_w: int, max_h: int) -> np.ndarray:
    s = min(max_w / img.shape[1], max_h / img.shape[0])
    return cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)


def cmd_show(split: str, start: str, count: str) -> None:
    REVIEW.mkdir(exist_ok=True)
    for old in REVIEW.glob("v_*.jpg"):
        old.unlink()
    names = images(split)
    done = ledger()
    for idx in range(int(start), min(len(names), int(start) + int(count))):
        name = names[idx]
        img = cv2.imread(str(SRC / split / "images" / name))
        h, w = img.shape[:2]
        small = fit(img, 820, 820)
        small = draw_polys(small, read_polys(ORIG_LABELS / split / f"{Path(name).stem}.txt"), (0, 0, 255))
        small = draw_grid(small)
        cv2.putText(small, f"{split} #{idx}", (small.shape[1] - 120, small.shape[0] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
        cv2.imwrite(str(REVIEW / f"v_{idx}.jpg"), small, [cv2.IMWRITE_JPEG_QUALITY, 88])
        mark = f" [decided: {done[(split, name)]['status']}]" if (split, name) in done else ""
        print(f"{idx}\t{w}x{h}\t{name}{mark}")


def cmd_zoom(split: str, idx: str, x1: str, y1: str, x2: str, y2: str) -> None:
    """Crop a region at full resolution; grid labels stay in whole-image coordinates."""
    REVIEW.mkdir(exist_ok=True)
    name = images(split)[int(idx)]
    img = cv2.imread(str(SRC / split / "images" / name))
    img = draw_polys(img, read_polys(ORIG_LABELS / split / f"{Path(name).stem}.txt"), (0, 0, 255))
    h, w = img.shape[:2]
    bx = np.array([float(x1), float(y1), float(x2), float(y2)])
    a, b, c, d = (bx * [w, h, w, h]).astype(int)
    crop = img[b:d, a:c].copy()
    s = min(820 / crop.shape[1], 820 / crop.shape[0])
    crop = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    ch, cw = crop.shape[:2]
    for t in np.arange(0, 1.0001, 0.02):
        if bx[0] < t < bx[2]:
            x = int((t - bx[0]) / (bx[2] - bx[0]) * cw)
            cv2.line(crop, (x, 0), (x, ch), (255, 255, 0), 1)
            cv2.putText(crop, f"{t:.2f}", (x + 2, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (255, 255, 0), 1)
        if bx[1] < t < bx[3]:
            y = int((t - bx[1]) / (bx[3] - bx[1]) * ch)
            cv2.line(crop, (0, y), (cw, y), (255, 255, 0), 1)
            cv2.putText(crop, f"{t:.2f}", (2, y - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (255, 255, 0), 1)
    cv2.imwrite(str(REVIEW / "zoom.jpg"), crop, [cv2.IMWRITE_JPEG_QUALITY, 90])


_SAM = None


def sam():
    global _SAM
    if _SAM is None:
        from ultralytics import SAM

        _SAM = SAM(str(SAM_WEIGHTS))
    return _SAM


def parse_zone(text: str) -> dict:
    if text.startswith("o"):
        return {"orig": int(text[1:])}
    raw = text.startswith("!")
    parts = text.lstrip("!").split("|")
    pts = lambda s: [[float(a) for a in p.split(",")] for p in s.split(";") if p.strip()]
    return {
        "box": [float(v) for v in parts[0].split(",")],
        "pts": pts(parts[1]) if len(parts) > 1 else [],
        "neg_pts": pts(parts[2]) if len(parts) > 2 else [],
        "raw": raw,
    }


def segment(img: np.ndarray, zone: dict) -> tuple[np.ndarray | None, bool]:
    h, w = img.shape[:2]
    x1, y1, x2, y2 = (np.clip(zone["box"], 0, 1) * [w, h, w, h]).round().astype(int)
    box_mask = np.zeros((h, w), np.uint8)
    box_mask[y1:y2, x1:x2] = 1
    fallback = zone["raw"]
    if zone["raw"]:
        mask = box_mask
    else:
        pos = [[x * w, y * h] for x, y in zone["pts"]]
        neg = [[x * w, y * h] for x, y in zone["neg_pts"]]
        kwargs = {"bboxes": [[x1, y1, x2, y2]]}
        if pos or neg:
            kwargs.update(points=[pos + neg], labels=[[1] * len(pos) + [0] * len(neg)])
        result = sam()(img, verbose=False, **kwargs)[0]
        if result.masks is None:
            mask, fallback = box_mask, True
        else:
            mask = cv2.resize(result.masks.data[0].cpu().numpy().astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
            mask &= box_mask
            # SAM latched onto a product or a sliver instead of the void.
            if mask.sum() < 0.35 * box_mask.sum():
                mask, fallback = box_mask, True
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None, fallback
    c = max(contours, key=cv2.contourArea)
    c = cv2.approxPolyDP(c, max(1.0, 0.003 * cv2.arcLength(c, True)), True).reshape(-1, 2)
    return (c / [w, h] if len(c) >= 3 else None), fallback


def write_label(split: str, name: str, polys) -> None:
    out = LABELS / split
    out.mkdir(parents=True, exist_ok=True)
    lines = ["0 " + " ".join(f"{v:.6f}" for v in np.clip(p, 0, 1).ravel()) for p in polys]
    (out / f"{Path(name).stem}.txt").write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def cmd_decide() -> None:
    REVIEW.mkdir(exist_ok=True)
    for old in REVIEW.glob("c_*.jpg"):
        old.unlink()
    tiles = []
    entries = []
    for line in sys.stdin.read().splitlines():
        body, _, note = line.partition("#")
        tokens = body.split(None, 3)
        if len(tokens) < 3:
            continue
        split, idx, status = tokens[0], int(tokens[1]), {"pos": "pos", "neg": "neg", "exc": "exclude"}[tokens[2]]
        zones = [parse_zone(z) for z in re.findall(r"\[([^\]]+)\]", tokens[3] if len(tokens) > 3 else "")]
        name = images(split)[idx]
        polys, fallbacks = [], 0
        if status == "pos":
            img = cv2.imread(str(SRC / split / "images" / name))
            originals = read_polys(ORIG_LABELS / split / f"{Path(name).stem}.txt")
            for zone in zones:
                if "orig" in zone:
                    polys.append(originals[zone["orig"]])
                    continue
                poly, fb = segment(img, zone)
                fallbacks += fb
                if poly is not None:
                    polys.append(poly)
            if not polys:
                status = "neg"
        if status != "exclude":
            write_label(split, name, polys)
        else:
            (LABELS / split / f"{Path(name).stem}.txt").unlink(missing_ok=True)
        entries.append({"split": split, "name": name, "idx": idx, "status": status, "zones": zones, "n_polys": len(polys), "note": note.strip()})
        print(f"{split} #{idx} {status} polys={len(polys)}{' box-fallback=' + str(fallbacks) if fallbacks else ''}")
        if status == "pos":
            img = fit(cv2.imread(str(SRC / split / "images" / name)), 480, 480)
            img = draw_polys(img, polys, (0, 220, 0), fill=0.3)
            cv2.putText(img, f"{split} #{idx}", (5, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
            tiles.append(img)
    with LEDGER.open("a", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    for k in range(0, len(tiles), 4):
        group = [cv2.copyMakeBorder(t, 0, 480 - t.shape[0], 0, 480 - t.shape[1], cv2.BORDER_CONSTANT) for t in tiles[k:k + 4]]
        group += [np.zeros((480, 480, 3), np.uint8)] * (4 - len(group))
        sheet = np.vstack([np.hstack(group[:2]), np.hstack(group[2:])])
        cv2.imwrite(str(REVIEW / f"c_{k // 4}.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])


def cmd_status() -> None:
    done = ledger()
    for split in SPLITS:
        names = images(split)
        ds = [done[(split, n)] for n in names if (split, n) in done]
        dropped = sum(bool(d.get("drop")) and d["status"] != "exclude" for d in ds)
        kept = [d for d in ds if d["status"] != "exclude" and not d.get("drop")]
        neg = sum(d["status"] == "neg" for d in kept)
        print(
            f"{split:5} reviewed {len(ds)}/{len(names)}  pos={len(kept) - neg} neg={neg} "
            f"exclude={len(ds) - len(kept) - dropped} dup_dropped={dropped} polys={sum(d['n_polys'] for d in kept)} "
            f"neg_ratio={neg / max(1, len(kept)):.0%}"
        )


def dhash(path: Path) -> np.ndarray:
    g = cv2.resize(cv2.imread(str(path), cv2.IMREAD_GRAYSCALE), (17, 16), interpolation=cv2.INTER_AREA)
    return (g[:, 1:] > g[:, :-1]).ravel()


def cmd_dedupe(max_dist: str = "40", apply: str = "") -> None:
    """List val/test images that near-duplicate a train image; with 'apply', mark the eval copy as dropped."""
    done = ledger()
    train = {n: dhash(SRC / "train" / "images" / n) for n in images("train")}
    hits = []
    for split in ("valid", "test"):
        for name in images(split):
            h = dhash(SRC / split / "images" / name)
            match, dist = min(((t, int((h != th).sum())) for t, th in train.items()), key=lambda x: x[1])
            if dist <= int(max_dist):
                hits.append((split, name, match, dist))
                print(f"{dist:3}  {split}/{name}  ~  train/{match}")
    if apply == "apply":
        with LEDGER.open("a", encoding="utf-8") as f:
            for split, name, match, dist in hits:
                d = dict(done.get((split, name), {"split": split, "name": name, "status": "exclude", "zones": [], "n_polys": 0}))
                d.update(drop=True, note=f"near-duplicate of train/{match} (dhash {dist})")
                f.write(json.dumps(d, ensure_ascii=False) + "\n")
        print(f"dropped {len(hits)}")


def cmd_build() -> None:
    done = ledger()
    if DST.exists():
        shutil.rmtree(DST)
    for split in SPLITS:
        (DST / split / "images").mkdir(parents=True)
        (DST / split / "labels").mkdir(parents=True)
        for name in images(split):
            d = done.get((split, name))
            if d is None or d["status"] == "exclude" or d.get("drop"):
                continue
            shutil.copy2(SRC / split / "images" / name, DST / split / "images" / name)
            shutil.copy2(LABELS / split / f"{Path(name).stem}.txt", DST / split / "labels" / f"{Path(name).stem}.txt")
    (DST / "data.yaml").write_text(
        "train: train/images\nval: valid/images\ntest: test/images\n\nnc: 1\nnames: [\"empty\"]\n"
        "# Re-annotated with rule v2 (see computer_vison/empty_space/annotation_v2/CONVENTIONS.md)\n",
        encoding="utf-8",
    )
    cmd_status()
    print("built", DST)


if __name__ == "__main__":
    {"show": cmd_show, "zoom": cmd_zoom, "decide": cmd_decide, "status": cmd_status, "dedupe": cmd_dedupe, "build": cmd_build}[sys.argv[1]](*sys.argv[2:])
