# train.py
import multiprocessing

from click.core import batch
from ultralytics import YOLO


def main():
    # 1. حمل الموديل المسبق التدريب
    model = YOLO('yolov8s-seg.pt')

    # تحسين التدريب في YOLOv8
    results = model.train(
        data="void space in shelf.v2i.yolov11/data.yaml",
        epochs=100,
        imgsz=640,
        batch=8,
        lr0=0.001,
        weight_decay=0.001,
        patience=30,
        optimizer='Adam',
        warmup_epochs=5,
        hsv_h=0.015,
        hsv_s=0.7,
        hsv_v=0.4,
        degrees=10,
        scale=0.5,
        shear=2.0,
        flipud=0.2,
        fliplr=0.5,
        mosaic=1.0,
        mixup=0.1,
        copy_paste=0.2,
       


    )

    print("✅ Training completed.")

if __name__ == '__main__':
    multiprocessing.freeze_support()
    main()
