"""Evaluate several checkpoints with the same code on the same fixed test split.

- Class-agnostic COCO mAP50-95 / mAP50 (pycocotools), box and, when both the
  ground truth and the model have masks, mask.
- CPU latency: median / p95 per image at the deployment confidence, 3 warm-up images.
- Visual control: a contact sheet of the first N test images per model.

Ground truth is read from YOLO labels (polygons or boxes); it is never modified.

Usage (project-root .venv):
    .venv/Scripts/python.exe audit/scripts/eval_models.py CONFIG.json OUT_DIR
CONFIG = {"task": "...", "images": "...", "labels": "...", "exclude": [...],
          "models": [{"name", "kind": "ultralytics"|"rfdetr", "weights"|"model_id",
                      "classes": [names] (optional), "deploy_conf": 0.25, "imgsz": 640}]}
"""
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("MODEL_CACHE_DIR", "C:/tmp/cache")
for flag in ("CORE_MODEL_SAM_ENABLED", "CORE_MODEL_SAM3_ENABLED", "CORE_MODEL_GAZE_ENABLED"):
    os.environ.setdefault(flag, "False")
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")  # CPU only, for latency and parity

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from pycocotools import mask as mask_utils  # noqa: E402
from pycocotools.coco import COCO  # noqa: E402
from pycocotools.cocoeval import COCOeval  # noqa: E402

EVAL_CONF = 0.01
IMAGE_EXT = {".jpg", ".jpeg", ".png"}


def load_ground_truth(images_dir: Path, labels_dir: Path, exclude):
    images, annotations = [], []
    has_masks = False
    for image_id, path in enumerate(sorted(p for p in images_dir.iterdir() if p.suffix.lower() in IMAGE_EXT), 1):
        if path.name in exclude:
            continue
        height, width = cv2.imread(str(path)).shape[:2]
        images.append({"id": image_id, "file_name": path.name, "width": width, "height": height, "path": str(path)})
        label = labels_dir / f"{path.stem}.txt"
        if not label.exists():
            continue
        for line in label.read_text(encoding="utf-8").splitlines():
            values = [float(v) for v in line.split()[1:]]
            if len(values) == 4:
                cx, cy, w, h = values
                x, y, bw, bh = (cx - w / 2) * width, (cy - h / 2) * height, w * width, h * height
                polygon = [x, y, x + bw, y, x + bw, y + bh, x, y + bh]
            elif len(values) >= 6:
                has_masks = True
                polygon = [v * (width if i % 2 == 0 else height) for i, v in enumerate(values)]
            else:
                continue
            rle = mask_utils.merge(mask_utils.frPyObjects([polygon], height, width))
            bbox = mask_utils.toBbox(rle).tolist()
            rle["counts"] = rle["counts"].decode("ascii")
            annotations.append({
                "id": len(annotations) + 1, "image_id": image_id, "category_id": 1,
                "bbox": bbox, "area": float(mask_utils.area(rle)), "segmentation": rle, "iscrowd": 0,
            })
    return images, annotations, has_masks


def coco_ap(gt_images, gt_annotations, results, iou_type):
    gt = COCO()
    gt.dataset = {"images": [{k: v for k, v in i.items() if k != "path"} for i in gt_images],
                  "annotations": gt_annotations, "categories": [{"id": 1, "name": "object"}]}
    gt.createIndex()
    if not results:
        return 0.0, 0.0
    dt = gt.loadRes(results)
    evaluator = COCOeval(gt, dt, iou_type)
    evaluator.params.maxDets = [1, 10, 1000]  # dense scenes (SKU-110K-like) exceed 100
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        evaluator.evaluate()
        evaluator.accumulate()
    # precision[T, R, K, A, M]: all IoU thresholds, area "all", maxDets=1000.
    precision = evaluator.eval["precision"][:, :, 0, 0, -1]

    def mean_valid(values):
        values = values[values > -1]
        return float(values.mean()) if values.size else 0.0

    return mean_valid(precision), mean_valid(precision[0])


class UltralyticsRunner:
    def __init__(self, spec):
        from ultralytics import YOLO
        self.model = YOLO(spec["weights"])
        names = self.model.names
        wanted = spec.get("classes")
        self.classes = None
        if wanted:
            self.classes = [int(i) for i, n in names.items() if n in wanted]
        self.imgsz = spec.get("imgsz", 640)
        self.task = self.model.task

    def __call__(self, image, conf):
        result = self.model.predict(image, conf=conf, classes=self.classes, imgsz=self.imgsz,
                                    device="cpu", verbose=False, max_det=1000)[0]
        out = []
        if result.boxes is None:
            return out
        boxes = result.boxes.xyxy.cpu().numpy()
        scores = result.boxes.conf.cpu().numpy()
        polygons = result.masks.xy if result.masks is not None else [None] * len(boxes)
        for (x1, y1, x2, y2), score, polygon in zip(boxes, scores, polygons):
            out.append((float(score), [float(x1), float(y1), float(x2 - x1), float(y2 - y1)],
                        None if polygon is None or len(polygon) < 3 else np.asarray(polygon).ravel().tolist()))
        return out


class RfdetrRunner:
    def __init__(self, spec):
        from inference import get_model
        api_key = (os.getenv("ROBOFLOW_API_KEY") or "").strip() or None
        self.model = get_model(model_id=spec["model_id"], api_key=api_key)

    def __call__(self, image, conf):
        result = self.model.infer(image, confidence=conf)[0]
        out = []
        for p in result.predictions:
            bbox = [p.x - p.width / 2, p.y - p.height / 2, p.width, p.height]
            polygon = [c for pt in p.points for c in (pt.x, pt.y)] if len(p.points) >= 3 else None
            out.append((float(p.confidence), bbox, polygon))
        return out


def contact_sheet(images, runner, conf, path, count=6, width=480):
    tiles = []
    for info in images[:count]:
        image = cv2.imread(info["path"])
        for score, (x, y, w, h), polygon in runner(image, conf):
            if polygon:
                pts = np.rint(np.asarray(polygon).reshape(-1, 2)).astype(np.int32)
                cv2.polylines(image, [pts], True, (0, 0, 255), max(2, image.shape[1] // 400))
            else:
                cv2.rectangle(image, (int(x), int(y)), (int(x + w), int(y + h)), (0, 200, 0), max(1, image.shape[1] // 600))
        scale = width / image.shape[1]
        tiles.append(cv2.resize(image, (width, int(image.shape[0] * scale))))
    height = max(t.shape[0] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, height - t.shape[0], 0, 4, cv2.BORDER_CONSTANT, value=(255, 255, 255)) for t in tiles]
    rows = [np.hstack(tiles[i:i + 3]) for i in range(0, len(tiles), 3)]
    rows = [cv2.copyMakeBorder(r, 0, 4, 0, rows[0].shape[1] - r.shape[1], cv2.BORDER_CONSTANT, value=(255, 255, 255)) for r in rows]
    cv2.imwrite(str(path), np.vstack(rows))


def main(config_path, out_dir):
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    gt_images, gt_annotations, gt_masks = load_ground_truth(
        Path(config["images"]), Path(config["labels"]), set(config.get("exclude", []))
    )
    rows = []
    for spec in config["models"]:
        runner = RfdetrRunner(spec) if spec["kind"] == "rfdetr" else UltralyticsRunner(spec)
        box_results, mask_results, model_has_masks = [], [], False
        for info in gt_images:
            image = cv2.imread(info["path"])
            for score, bbox, polygon in runner(image, EVAL_CONF):
                box_results.append({"image_id": info["id"], "category_id": 1, "bbox": bbox, "score": score})
                if polygon:
                    model_has_masks = True
                    rle = mask_utils.merge(mask_utils.frPyObjects([polygon], info["height"], info["width"]))
                    rle["counts"] = rle["counts"].decode("ascii")
                    mask_results.append({"image_id": info["id"], "category_id": 1, "segmentation": rle, "score": score})
        box_ap, box_ap50 = coco_ap(gt_images, gt_annotations, box_results, "bbox")
        mask_ap, mask_ap50 = (coco_ap(gt_images, gt_annotations, mask_results, "segm")
                              if gt_masks and model_has_masks else (None, None))

        latency_images = [cv2.imread(i["path"]) for i in gt_images[:30]]
        for image in latency_images[:3]:
            runner(image, spec["deploy_conf"])
        timings = []
        for image in latency_images:
            started = time.perf_counter()
            runner(image, spec["deploy_conf"])
            timings.append((time.perf_counter() - started) * 1000)
        contact_sheet(gt_images, runner, spec["deploy_conf"], out / f"visual_{spec['name']}.jpg")

        row = {
            "task": config["task"], "model": spec["name"],
            "weights": spec.get("weights") or spec.get("model_id"),
            "test_set": config["test_set_name"], "test_images": len(gt_images),
            "gt_instances": len(gt_annotations),
            "mAP50-95_box": round(box_ap, 4), "mAP50_box": round(box_ap50, 4),
            "mAP50-95_mask": None if mask_ap is None else round(mask_ap, 4),
            "mAP50_mask": None if mask_ap50 is None else round(mask_ap50, 4),
            "cpu_latency_median_ms": round(float(np.median(timings)), 1),
            "cpu_latency_p95_ms": round(float(np.percentile(timings, 95)), 1),
            "deploy_conf": spec["deploy_conf"],
        }
        rows.append(row)
        print(json.dumps(row), flush=True)
    (out / f"results_{config['task']}_{config['test_set_name']}.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
