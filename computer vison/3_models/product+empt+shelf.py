from ultralytics import YOLO
import cv2
from shapely.geometry import box
import numpy as np

# Load models
shelf_model = YOLO(r"C:\Users\ASUS\Documents\shelf-segmentation\runs\segment\train\weights\best.pt")
product_model = YOLO(r"C:\Users\ASUS\Desktop\procut-detect\sku110k_training\sku110k_yolov8m_final\weights\best.pt")
empty_model = YOLO(r"C:\Users\ASUS\PycharmProjects\empt_shelf_yolo_seg\results_void space in shelf.v2i.yolov11_fine_tuning\results_void space in shelf.v2i.yolov11_yolo8\void_space_run3\weights\best.pt")  # Model empty space

# Read image
image = cv2.imread(r"C:\Users\ASUS\Downloads\test2\n.jpg")
output_image = image.copy()

# Detect shelves
shelf_results = shelf_model.predict(image, conf=0.25)[0]
shelves = shelf_results.boxes.xyxy.cpu().numpy()
shelves = sorted(shelves, key=lambda x: x[1])  # sort by top y

# Detect products
product_results = product_model.predict(image, conf=0.25)[0]
products = product_results.boxes.xyxy.cpu().numpy()

# Detect empty spaces
empty_results = empty_model.predict(image, conf=0.1)[0]
empty_masks = empty_results.masks.data.cpu().numpy()  # [N, H, W]

# Assign boxes
shelf_boxes = [box(*shelf) for shelf in shelves]
product_boxes = [box(*product) for product in products]

# Count + stats
counts = [0] * len(shelves)
empty_percentages = [0.0] * len(shelves)
colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
font = cv2.FONT_HERSHEY_SIMPLEX

# ---- Step 1: Draw all product boxes
#for p in products:
    #x1, y1, x2, y2 = map(int, p)
    #cv2.rectangle(output_image, (x1, y1), (x2, y2), (0, 255, 255), 2)

# ---- Step 2: Empty masks drawing + percentage calculation per shelf
for i, shelf_box in enumerate(shelf_boxes):
    x1, y1, x2, y2 = map(int, shelves[i])

    # Count products in shelf
    for j, product_box in enumerate(product_boxes):
        if shelf_box.intersection(product_box).area / product_box.area > 0.3:
            counts[i] += 1

    # Prepare mask_empty for this shelf
    mask_empty = np.zeros(image.shape[:2], dtype=np.uint8)

    for em in empty_masks:
        em_resized = cv2.resize((em * 255).astype(np.uint8), (image.shape[1], image.shape[0]))


        shelf_mask = np.zeros_like(em_resized)
        shelf_mask[y1:y2, x1:x2] = em_resized[y1:y2, x1:x2]


        mask_empty = cv2.bitwise_or(mask_empty, shelf_mask)


        red_overlay = output_image.copy()
        red_overlay[shelf_mask > 0] = (0, 0, 255)
        output_image = cv2.addWeighted(red_overlay, 0.3, output_image, 0.7, 0)

        contours, _ = cv2.findContours(shelf_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in contours:
            bx, by, bw, bh = cv2.boundingRect(cnt)
            cv2.rectangle(output_image, (bx, by), (bx + bw, by + bh), (0, 0, 255), 2)


    total_area = (x2 - x1) * (y2 - y1)
    empty_area = np.count_nonzero(mask_empty[y1:y2, x1:x2])
    empty_pct = round((empty_area / total_area) * 100, 2) if total_area > 0 else 0.0
    empty_percentages[i] = empty_pct


    color = colors[i % len(colors)]
    cv2.rectangle(output_image, (x1, y1), (x2, y2), color, 3)
    text = f"Shelf {i+1}: {counts[i]} products | {empty_pct}% empty"
    cv2.putText(output_image, text, (x1, y1 - 10), font, 0.7, color, 2)

# Save image
cv2.imwrite("shelf_result_n.jpg", output_image)
print("✅ Résultat enregistré dans shelf_result_n.jpg")
