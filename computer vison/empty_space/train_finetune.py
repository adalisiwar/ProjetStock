from ultralytics import YOLO
import multiprocessing

def main ():
  # === Load your previous trained model ===
  model = YOLO('/content/ProjetStock/computer vison/empty_space/results_void space in shelf.v2i.yolov11_yolo8/void_space_run3/weights/best.pt')
  results = model.train(
    data="/content/ProjetStock/computer vison/empty_space/void space in shelf/data.yaml",
    epochs=50,                 
    imgsz=640,
    batch=8,
    lr0=0.0005,                
    optimizer='AdamW',         
    cos_lr=True,               
    weight_decay=0.0005,
    patience=20,               
    warmup_epochs=3,

    # Augmentations (more realistic, moderate)
    hsv_h=0.015,
    hsv_s=0.6,
    hsv_v=0.3,
    degrees=5,
    scale=0.4,
    shear=1.0,
    flipud=0.1,
    fliplr=0.4,
    mosaic=0.8,
    mixup=0.2,
    copy_paste=0.3,
    dropout=0.05,              
    label_smoothing=0.1,      
    project="void_space_finetune",
    name="run2",               # new folder for results
 )
print("Training finished!")

if __name__ == '__main__':
    multiprocessing.freeze_support()
    main()
