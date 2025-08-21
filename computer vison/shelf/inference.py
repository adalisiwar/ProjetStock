from ultralytics import YOLO

IMAGE_PATH = r"C:\Users\ASUS\Desktop\procut-detect\SKU110K_cleaned\images\test\test_709.jpg"
MODEL_PATH = r"C:\Users\ASUS\Documents\shelf-segmentation\runs\segment\train\weights\best.pt"
CONFIDENCE_THRESHOLD = 0.70

# Load model
model = YOLO(MODEL_PATH)

# Run inference and save annotated image
results = model.predict(
    source=IMAGE_PATH,
    conf=CONFIDENCE_THRESHOLD,
    imgsz=640,
    save=True,
)

# Print number of detections
for result in results:
    print(f"Detected shelves: {len(result.boxes)}")
