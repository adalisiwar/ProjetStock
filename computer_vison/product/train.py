from django.db.models.expressions import result
from ultralytics import YOLO

def main():

   model = YOLO('yolov8m.pt')

   result_train=model.train(
       data = "SKU110K_cleaned/data.yaml" ,
       imgsz = 640,
       batch = 12 ,
       epochs = 100,
       lr0 = 0.0005 ,
       device=0,

       name='sku110k_yolov8m_final',
       project='sku110k_training'





















    )


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
