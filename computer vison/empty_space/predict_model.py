from ultralytics import YOLO
import multiprocessing
import os
import cv2

def run_model(model_path, image_path, save_dir):
    os.makedirs(save_dir, exist_ok=True)

    image_name = os.path.splitext(os.path.basename(image_path))[0]
    predict_name = f"predict_{image_name}"


    model = YOLO(model_path)
    results = model(image_path, save=True, project=save_dir, name=predict_name)
    results[0].show()
    return results

def main():


    image_path = r"C:\Users\ASUS\Downloads\test\i2.png"
    
    model6_path = r"C:\Users\ASUS\PycharmProjects\empt_shelf_yolo_seg\results_void space in shelf.v2i.yolov11_yolo8\void_space_run3\weights\best.pt"


    save_dir6 = r"C:\Users\ASUS\prediction_results\model6"


    print("🟢 Running Model 4 ...")
    run_model(model6_path, image_path, save_dir6)


if __name__ == '__main__':
    multiprocessing.freeze_support()
    main()
