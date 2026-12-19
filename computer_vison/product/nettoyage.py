import os
import cv2
import numpy as np
from glob import glob
import shutil
from concurrent.futures import ThreadPoolExecutor

# Parameters
base_input = r"C:\Users\ASUS\yolov8-project\SKU110K_cleaned"
base_output = "SKU110K_cleaned"
splits = ["train", "val", "test"]
max_workers = 20

# Thresholds
BLUR_THRESHOLD = 110
BRIGHTNESS_THRESHOLD = 110


def is_blurry(img, threshold=BLUR_THRESHOLD):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return cv2.Laplacian(gray, cv2.CV_64F).var() < threshold


def is_dark(img, threshold=BRIGHTNESS_THRESHOLD):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return np.mean(gray) < threshold


def is_valid_size(img, min_width=200, min_height=200):
    h, w = img.shape[:2]
    return w >= min_width and h >= min_height


def process_image(task):
    """Process a single image task."""
    path, label_path, output_img_dir, output_lbl_dir, split = task
    filename = os.path.basename(path)
    name, _ = os.path.splitext(filename)

    # Ensure label exists before processing
    if not os.path.exists(label_path):
        return f"[IGNORÉ] Annotation manquante : {filename}"

    img = cv2.imread(path)
    if img is None:
        return f"[IGNORÉ] Illisible : {filename}"
    if not is_valid_size(img):
        return f"[IGNORÉ] Trop petite : {filename}"
    if is_blurry(img):
        return f"[IGNORÉ] Floue : {filename}"
    if is_dark(img):
        return f"[IGNORÉ] Sombre : {filename}"

    # Copy only if label exists
    shutil.copy(path, os.path.join(output_img_dir, filename))
    shutil.copy(label_path, os.path.join(output_lbl_dir, name + ".txt"))
    return f"[OK] Conservée : {split}/{filename}"


# Process each split (train/val/test)
for split in splits:
    input_img_dir = os.path.join(base_input, "images", split)
    input_lbl_dir = os.path.join(base_input, "labels", split)

    output_img_dir = os.path.join(base_output, "images", split)
    output_lbl_dir = os.path.join(base_output, "labels", split)

    os.makedirs(output_img_dir, exist_ok=True)
    os.makedirs(output_lbl_dir, exist_ok=True)

    img_paths = glob(os.path.join(input_img_dir, "*.jpg"))
    tasks = []

    for path in img_paths:
        filename = os.path.basename(path)
        name, _ = os.path.splitext(filename)
        label_path = os.path.join(input_lbl_dir, name + ".txt")
        tasks.append((path, label_path, output_img_dir, output_lbl_dir, split))

    # Parallel processing
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        for result in executor.map(process_image, tasks):
            print(result)

    # Remove orphan label files
    label_files = glob(os.path.join(output_lbl_dir, "*.txt"))
    img_filenames = {os.path.splitext(os.path.basename(p))[0] for p in glob(os.path.join(output_img_dir, "*.jpg"))}

    removed = 0
    for lbl_path in label_files:
        name, _ = os.path.splitext(os.path.basename(lbl_path))
        if name not in img_filenames:
            os.remove(lbl_path)
            removed += 1
            print(f"[SUPPRIMÉ] Annotation orpheline supprimée : {name}.txt")

    print(f" {removed} fichiers .txt supprimés (sans image correspondante) dans {split}")
