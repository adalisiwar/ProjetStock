from ultralytics import YOLO



def main():

    model = YOLO('yolov8n-seg.pt')

    results = model.train(data='shelf segmentation.v1i.yolov8/data.yaml' ,
                          epochs= 100,
                          batch=16,
                          device=0,
                          imgsz=640,





     )
















if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
