"""Dump RF-DETR-Seg predictions in the Roboflow HTTP API JSON format.

Run with the project-root .venv (it has `inference`). The model weights are read
from the local Roboflow cache (MODEL_CACHE_DIR, default C:/tmp/cache). If the
model is not cached yet, ROBOFLOW_API_KEY is read from the environment; it is
never printed or written.

Usage:
    .venv/Scripts/python.exe audit/scripts/rfdetr_dump.py IMAGE OUT_DIR
"""
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("MODEL_CACHE_DIR", "C:/tmp/cache")
for flag in ("CORE_MODEL_SAM_ENABLED", "CORE_MODEL_SAM3_ENABLED", "CORE_MODEL_GAZE_ENABLED"):
    os.environ.setdefault(flag, "False")

import cv2  # noqa: E402
from inference import get_model  # noqa: E402

CONFIGS = [
    # (label, model_id, confidence)
    ("current_backend_11-1-2_conf0.10", "crab-ceebx/empty_11-1-2-rfdetr-seg-medium-t1", 0.10),
    ("model_11-1-2_conf0.50", "crab-ceebx/empty_11-1-2-rfdetr-seg-medium-t1", 0.50),
    ("model_11-1-3_conf0.10", "crab-ceebx/empty_11-1-3-rfdetr-seg-medium-t1", 0.10),
    ("reference_11-1-3_conf0.50", "crab-ceebx/empty_11-1-3-rfdetr-seg-medium-t1", 0.50),
]


def main(image_path: str, out_dir: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    image = cv2.imread(image_path)
    if image is None:
        raise SystemExit(f"Unreadable image: {image_path}")
    api_key = (os.getenv("ROBOFLOW_API_KEY") or "").strip() or None
    models = {}
    for label, model_id, confidence in CONFIGS:
        if model_id not in models:
            models[model_id] = get_model(model_id=model_id, api_key=api_key)
        started = time.perf_counter()
        result = models[model_id].infer(image, confidence=confidence)[0]
        elapsed = (time.perf_counter() - started) * 1000
        payload = result.model_dump(exclude_none=True, by_alias=True)
        payload["_meta"] = {"model_id": model_id, "confidence": confidence, "latency_ms": elapsed}
        (out / f"{label}.json").write_text(json.dumps(payload), encoding="utf-8")
        print(f"{label}: {len(payload['predictions'])} predictions ({elapsed:.0f} ms)")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
