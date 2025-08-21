from ultralytics import YOLO
import cv2
import os


model = YOLO(r"C:\Users\ASUS\Desktop\procut-detect\sku110k_training\sku110k_yolov8m_final\weights\best.pt")


image_path = r"C:\Users\ASUS\Downloads\test2\n.jpg"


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
