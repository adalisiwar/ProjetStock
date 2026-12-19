import sys
from pathlib import Path

from ultralytics import YOLO

# Same weights as the backend: computer_vison/3_models/detect_products_sku110k_yolov8m.pt
MODEL_PATH = Path(__file__).resolve().parents[1] / "3_models" / "detect_products_sku110k_yolov8m.pt"

# Usage: python predict.py <image>
if len(sys.argv) != 2:
    sys.exit("Usage: python predict.py <image>")

model = YOLO(str(MODEL_PATH))
image_path = sys.argv[1]


results = model.predict(
    source=image_path,
    conf=0.25,
    imgsz=640,
    save=True,
    save_txt=False,
    save_crop=False,
    show=True
)


boxes = results[0].boxes
print(f"nombre de produits : {len(boxes)}")
