"""Replay dumped Roboflow payloads through the real backend `_analyze_single_frame`.

Run with the backend venv. The Roboflow HTTP call is replaced by the JSON dumped by
rfdetr_dump.py, MEDIA_ROOT points to a temporary directory and persist_alerts=False,
so nothing is sent (Telegram/n8n) and no Alert row is written.

Usage:
    vishop_backend/venv/Scripts/python.exe audit/scripts/replay_backend.py IMAGE DUMP_DIR OUT_DIR
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "dashboard" / "dashboard-visshop" / "vishop_backend"
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "stock_backend.settings")

import django  # noqa: E402

django.setup()

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from django.test import RequestFactory, override_settings  # noqa: E402
from shapely.geometry import Polygon  # noqa: E402

from dashboard import views  # noqa: E402


def polygon_stats(points_list):
    vertices, invalid, tiny = [], 0, 0
    for points in points_list:
        coords = [(p["x"], p["y"]) for p in points]
        vertices.append(len(coords))
        if len(coords) >= 3:
            poly = Polygon(coords)
            if not poly.is_valid:
                invalid += 1
    return {
        "count": len(points_list),
        "vertices_median": float(np.median(vertices)) if vertices else 0,
        "vertices_max": int(max(vertices)) if vertices else 0,
        "invalid_polygons": invalid,
    }


def draw(image, result, path):
    canvas = image.copy()
    overlay = image.copy()
    det = result["detections"]
    for row in det["shelfRows"]:
        pts = np.rint([(p["x"], p["y"]) for p in row["points"]]).astype(np.int32)
        cv2.polylines(canvas, [pts], True, (235, 99, 37), 2)
    for zone in det["shelves"]:
        cv2.rectangle(canvas, (int(zone["x1"]), int(zone["y1"])), (int(zone["x2"]), int(zone["y2"])), (255, 0, 255), 2)
    for prod in det["products"]:
        cv2.rectangle(canvas, (int(prod["x1"]), int(prod["y1"])), (int(prod["x2"]), int(prod["y2"])), (74, 163, 22), 1)
    for empty in det["emptySpaces"]:
        pts = np.rint([(p["x"], p["y"]) for p in empty["points"]]).astype(np.int32)
        cv2.fillPoly(overlay, [pts], (0, 0, 255))
        cv2.polylines(canvas, [pts], True, (38, 38, 220), 2)
    for ov in det["emptyProductOverlaps"]:
        pts = np.rint([(p["x"], p["y"]) for p in ov["points"]]).astype(np.int32)
        cv2.polylines(canvas, [pts], True, (9, 83, 180), 1)
    canvas = cv2.addWeighted(overlay, 0.15, canvas, 0.85, 0)
    cv2.imwrite(str(path), canvas)


def main(image_path, dump_dir, out_dir, layout_id=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    image = cv2.imread(image_path)
    cfg = views._get_cfg()
    summary = {
        "site_config": {
            "empty_conf": cfg.empty_conf,
            "product_conf": cfg.product_conf,
            "shelf_conf": cfg.shelf_conf,
        },
        "runs": {},
    }
    factory = RequestFactory()
    for dump in sorted(Path(dump_dir).glob("*.json")):
        payload = json.loads(dump.read_text(encoding="utf-8"))
        meta = payload.pop("_meta")
        response = Mock(ok=True, status_code=200)
        response.json.return_value = payload
        form = {"source_type": "image"}
        if layout_id:
            form["shelf_layout_id"] = layout_id
        request = factory.post("/api/analyse/", form)
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media), \
                patch.object(views.requests, "post", return_value=response), \
                patch.dict(os.environ, {"ROBOFLOW_API_KEY": "replay-not-a-key"}), \
                patch.object(cfg, "empty_conf", meta["confidence"]), \
                patch.object(views, "_get_cfg", return_value=cfg):
            result = views._analyze_single_frame(image, request, persist_alerts=False)
        det = result["detections"]
        summary["runs"][dump.stem] = {
            "model_id": meta["model_id"],
            "confidence": meta["confidence"],
            "roboflow_predictions": len(payload["predictions"]),
            "empty_spaces_drawn": polygon_stats([e["points"] for e in det["emptySpaces"]]),
            "empty_product_overlaps_drawn": len(det["emptyProductOverlaps"]),
            "shelf_rows_drawn": len(det["shelfRows"]),
            "shelf_zones": len(det["shelves"]),
            "products": len(det["products"]),
            "shelves": [
                {k: s[k] for k in ("displayName", "emptyPct", "gaps", "totalProducts", "status")}
                for s in result["shelves"]
            ],
            "stats": result["stats"],
            "small_empty_lt_0.002": sum(
                1 for e in det["emptySpaces"]
                if Polygon([(p["x"], p["y"]) for p in e["points"]]).area
                < 0.002 * image.shape[0] * image.shape[1]
            ),
        }
        draw(image, result, out / f"{dump.stem}.jpg")
    (out / "replay_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:5])
