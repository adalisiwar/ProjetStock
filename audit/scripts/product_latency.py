"""CPU latency and detection counts of product detectors on shelf images without product labels.

Usage: .venv/Scripts/python.exe audit/scripts/product_latency.py IMAGES_DIR OUT_JSON
"""
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from ultralytics import YOLO  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MODELS = {
    "detect_product_empty_space_yolo11n": ("computer_vison/3_models/detect_product_empty_space.pt", ["product"]),
    "sku110k_yolov8m": ("computer_vison/product/sku110k_yolov8m_final/weights/best.pt", None),
}


def main(images_dir, out_json):
    paths = sorted(p for p in Path(images_dir).iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    images = [cv2.imread(str(p)) for p in paths]
    summary = {}
    for name, (weights, classes) in MODELS.items():
        model = YOLO(str(ROOT / weights))
        ids = [i for i, n in model.names.items() if n in classes] if classes else None
        run = lambda img: model.predict(img, conf=0.25, classes=ids, device="cpu", verbose=False, max_det=1000)[0]
        for img in images[:3]:
            run(img)
        timings, counts = [], []
        for img in images:
            started = time.perf_counter()
            result = run(img)
            timings.append((time.perf_counter() - started) * 1000)
            counts.append(0 if result.boxes is None else len(result.boxes))
        summary[name] = {
            "images": len(images),
            "cpu_latency_median_ms": round(float(np.median(timings)), 1),
            "cpu_latency_p95_ms": round(float(np.percentile(timings, 95)), 1),
            "detections_median": float(np.median(counts)),
            "detections_total": int(sum(counts)),
            "images_with_zero": int(sum(c == 0 for c in counts)),
        }
        print(name, summary[name], flush=True)
    Path(out_json).write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
