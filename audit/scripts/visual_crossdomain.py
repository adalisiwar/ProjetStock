"""Visual control of shelf / product models on the empty-space test images (no labels).

Usage: .venv/Scripts/python.exe audit/scripts/visual_crossdomain.py OUT_DIR
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from ultralytics import YOLO  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TEST = ROOT / "computer_vison/empty_space/void space in shelf v2/test/images"
IMAGES = [
    "962ebf89a614173023274d822ed2154e_jpg.rf.5314efc308abcdf5f3c13b64e8a7f974.jpg",
    "Rayon-de-sodas-en-supermarche_png.rf.cb6a1a90085dba7ce9e685c4c976dafb.jpg",
    "Vue-CCTV-du-rayon-produits-laitiers_-_png.rf.fe8d551a7237bc682ada152c846cdefd.jpg",
    "IMG_20261107_103502_jpg.rf.2a13fbd9fe1924b90151911b57f7f9f8.jpg",
    "1584641570150262822_jpg.rf.6005ee0f33589717dcee45d08a41ec52.jpg",
]
EXTRA = ROOT / "dashboard/dashboard-visshop/vishop_backend/media/processed/shelf_d08833cc_pred.jpg"
MODELS = {
    "shelf_rows_yolo11n": ("computer_vison/3_models/segment_shelf_rows.pt", 0.1, None),
    "shelf_runs_yolov8n": ("computer_vison/shelf/runs/segment/train/weights/best.pt", 0.25, None),
    "product_yolo11n_3models": ("computer_vison/3_models/detect_product_empty_space.pt", 0.25, ["product"]),
    "product_sku110k_yolov8m": ("computer_vison/product/sku110k_yolov8m_final/weights/best.pt", 0.25, None),
}


def main(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = [TEST / name for name in IMAGES] + ([EXTRA] if EXTRA.exists() else [])
    for name, (weights, conf, classes) in MODELS.items():
        model = YOLO(str(ROOT / weights))
        class_ids = [i for i, n in model.names.items() if n in classes] if classes else None
        tiles = []
        for path in paths:
            image = cv2.imread(str(path))
            result = model.predict(image, conf=conf, classes=class_ids, device="cpu", verbose=False, max_det=1000)[0]
            thickness = max(2, image.shape[1] // 300)
            count = 0 if result.boxes is None else len(result.boxes)
            if result.masks is not None:
                for polygon in result.masks.xy:
                    if len(polygon) >= 3:
                        cv2.polylines(image, [np.rint(polygon).astype(np.int32)], True, (0, 0, 255), thickness)
            elif result.boxes is not None:
                for x1, y1, x2, y2 in result.boxes.xyxy.cpu().numpy().astype(int):
                    cv2.rectangle(image, (x1, y1), (x2, y2), (0, 200, 0), max(1, thickness // 2))
            scale = 480 / image.shape[1]
            tile = cv2.resize(image, (480, int(image.shape[0] * scale)))
            cv2.putText(tile, f"{count}", (8, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 0), 3)
            tiles.append(tile)
        height = max(t.shape[0] for t in tiles)
        tiles = [cv2.copyMakeBorder(t, 0, height - t.shape[0], 0, 4, cv2.BORDER_CONSTANT, value=(255, 255, 255)) for t in tiles]
        rows = [np.hstack(tiles[i:i + 3]) for i in range(0, len(tiles), 3)]
        cv2.imwrite(str(out / f"crossdomain_{name}.jpg"), np.vstack(rows))
        print(name, "done")


if __name__ == "__main__":
    main(sys.argv[1])
