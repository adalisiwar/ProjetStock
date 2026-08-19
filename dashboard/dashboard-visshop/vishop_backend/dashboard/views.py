# dashboard/views.py
from pathlib import Path

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from django.conf import settings

import os
import uuid
import cv2
import numpy as np
import datetime
from ultralytics import YOLO
from shapely.geometry import box

from .models import SiteConfig, Alert
from .alerts_telegram import send_telegram_photo_local  # uses BOT_TOKEN / default CHAT_ID from env


def _load_yolo_model(*relative_candidates: str) -> YOLO:
    """Load the first existing model path from a list of project-relative candidates."""
    backend_root = Path(__file__).resolve().parents[1]
    project_root = Path(__file__).resolve().parents[4]

    for candidate in relative_candidates:
        for base in (backend_root, project_root):
            model_path = (base / candidate).resolve()
            if model_path.exists():
                return YOLO(str(model_path))

    searched_paths = [str((base / candidate).resolve()) for candidate in relative_candidates for base in (backend_root, project_root)]
    raise FileNotFoundError(
        "Unable to locate a YOLO model file. Searched: " + ", ".join(searched_paths)
    )


# --- Load models once at import time ---
shelf_model = _load_yolo_model(
    r"models\Shelf_seg.pt",
    r"computer vison\shelf\runs\segment\train\weights\best.pt",
)
product_model = _load_yolo_model(
    r"models\product-detection.pt",
    r"computer vison\product\sku110k_yolov8m_final\weights\best.pt",
)
empty_model = _load_yolo_model(
    r"models\YOLO26_Final.pt",
    r"computer vison\empty_space\results_void space in shelf.v2i.yolov11_yolo8\void_space_run3\weights\best.pt",
)


def _get_cfg() -> SiteConfig:
    """Fetch the single SiteConfig row (dynamic settings)."""
    return SiteConfig.get()


def _read_image_from_request(request):
    """Accept an uploaded image or a stream/video URL and return a single frame + optional local upload path."""
    source_type = (request.POST.get("source_type") or "image").strip().lower()

    if source_type == "image" or source_type == "file":
        f = request.FILES.get("file") or request.FILES.get("image")
        if f is None:
            raise ValueError("file required")

        in_rel = default_storage.save(f"uploads/{f.name}", ContentFile(f.read()))
        in_abs = os.path.join(settings.MEDIA_ROOT, in_rel)
        image = cv2.imread(in_abs)
        if image is None:
            raise ValueError("invalid image")
        return image, in_abs, None

    source_url = (
        request.POST.get("source_url")
        or request.POST.get("video_url")
        or request.POST.get("camera_url")
        or ""
    ).strip()
    if not source_url:
        raise ValueError("source_url required")

    cap = cv2.VideoCapture(source_url)
    if not cap.isOpened():
        raise ValueError("unable to open video or camera stream")

    ok, image = cap.read()
    cap.release()
    if not ok or image is None:
        raise ValueError("unable to read frame from stream")

    return image, None, source_url


def _analyze_single_frame(image, request, source_url=None, persist_alerts=True):
    output_image = image.copy()
    cfg = _get_cfg()

    shelf_res   = shelf_model.predict(image,   conf=float(cfg.shelf_conf))[0]
    product_res = product_model.predict(image, conf=float(cfg.product_conf))[0]
    empty_res   = empty_model.predict(image,   conf=float(cfg.empty_conf))[0]

    shelves_xyxy  = shelf_res.boxes.xyxy.cpu().numpy()   if shelf_res.boxes  is not None else np.empty((0, 4))
    shelves_xyxy  = sorted(shelves_xyxy, key=lambda x: x[1])
    products_xyxy = product_res.boxes.xyxy.cpu().numpy() if product_res.boxes is not None else np.empty((0, 4))
    empties_xyxy  = empty_res.boxes.xyxy.cpu().numpy()   if empty_res.boxes   is not None else np.empty((0, 4))

    shelf_boxes   = [box(*s) for s in shelves_xyxy]
    product_boxes = [box(*p) for p in products_xyxy]

    counts = [0] * len(shelf_boxes)
    empty_pct_per_shelf = [0.0] * len(shelf_boxes)
    empty_gaps_per_shelf = [0] * len(shelf_boxes)

    total_products = 0
    total_empty_area = 0
    total_shelf_area = 0

    for i, sbox in enumerate(shelf_boxes):
        x1, y1, x2, y2 = map(int, shelves_xyxy[i])
        for pbox in product_boxes:
            if sbox.intersection(pbox).area / (pbox.area + 1e-9) > 0.3:
                counts[i] += 1
        total_products += counts[i]

        shelf_area = max((x2 - x1), 0) * max((y2 - y1), 0)
        empty_area = 0

        for eb in empties_xyxy:
            ex1, ey1, ex2, ey2 = map(int, eb)
            ebox = box(ex1, ey1, ex2, ey2)
            if sbox.intersection(ebox).area / (ebox.area + 1e-9) > 0.3:
                if getattr(cfg, "draw_empty_boxes", True):
                    cv2.rectangle(output_image, (ex1, ey1), (ex2, ey2), (0, 0, 255), 2)
                empty_area += max((ex2 - ex1), 0) * max((ey2 - ey1), 0)
                empty_gaps_per_shelf[i] += 1

        empty_pct = round((empty_area / (shelf_area + 1e-9)) * 100, 2) if shelf_area > 0 else 0.0
        empty_pct_per_shelf[i] = float(empty_pct)
        total_empty_area += empty_area
        total_shelf_area += shelf_area

        if getattr(cfg, "draw_shelf_boxes", True):
            cv2.rectangle(output_image, (x1, y1), (x2, y2), (255, 0, 0), 2)

    shelves_out: list[dict] = []
    empty_lines: list[str] = []
    seuil_lines: list[str] = []
    total_gaps = int(sum(empty_gaps_per_shelf))

    for idx, (cnt, ep, ng) in enumerate(zip(counts, empty_pct_per_shelf, empty_gaps_per_shelf), start=1):
        if ep >= float(cfg.alert_empty_pct) or cnt <= int(cfg.alert_min_products):
            status = "Alert"
        elif ep >= float(cfg.warn_empty_pct) or cnt <= int(cfg.warn_min_products):
            status = "Warning"
        else:
            status = "OK"

        shelves_out.append({
            "id": str(idx),
            "totalProducts": int(cnt),
            "emptyPct": float(ep),
            "status": status,
        })

        if ep > 0 or ng > 0:
            empty_lines.append(f"Shelf {idx}: empty {ep:.1f}% | {ng} gap(s)")
        if status in ("Alert", "Warning"):
            seuil_lines.append(f"Shelf {idx}: {status} (empty {ep:.1f}%, products {cnt})")

    empty_pct_global = round((total_empty_area / (total_shelf_area + 1e-9)) * 100, 2) if total_shelf_area > 0 else 0.0
    fill_pct = round(max(0.0, 100.0 - empty_pct_global), 2) if total_shelf_area > 0 else 0.0

    stats = {
        "totalShelves": len(shelf_boxes),
        "totalProducts": int(total_products),
        "fillPct": float(fill_pct),
        "emptyPct": float(empty_pct_global),
    }

    uid = uuid.uuid4().hex[:8]
    out_name = f"shelf_{uid}_pred.jpg"
    out_dir = os.path.join(settings.MEDIA_ROOT, "processed")
    os.makedirs(out_dir, exist_ok=True)
    out_abs = os.path.join(out_dir, out_name)
    cv2.imwrite(out_abs, output_image)

    image_url = request.build_absolute_uri(os.path.join(settings.MEDIA_URL, "processed", out_name))
    alerts_payload: list[dict] = []
    now_iso = datetime.datetime.now().isoformat(timespec="seconds")

    caption = None
    if cfg.alerts_enabled and persist_alerts and (empty_lines or seuil_lines):
        now_str = datetime.datetime.now().strftime("%d-%m-%Y, %H:%M:%S")
        sections = []
        if empty_lines:
            sections.append("Empty Spaces Detected:\n" + "\n".join(empty_lines) + f"\nTotal gaps: {total_gaps}")
        if seuil_lines:
            sections.append("\nSeuil Alerts:\n" + "\n".join(seuil_lines))
        sections.append(f"\n{now_str}")
        caption = "\n".join(sections)

    if persist_alerts:
        for idx, (cnt, ep, ng) in enumerate(zip(counts, empty_pct_per_shelf, empty_gaps_per_shelf), start=1):
            if ep >= float(cfg.alert_empty_pct) or cnt <= int(cfg.alert_min_products):
                severity = "alert"
            elif ep >= float(cfg.warn_empty_pct) or cnt <= int(cfg.warn_min_products):
                severity = "warning"
            else:
                severity = None

            if not severity:
                continue

            msg = f"Shelf {idx}: empty {ep:.1f}% | {ng} gap(s) | products {cnt}"
            Alert.objects.create(
                severity=severity,
                shelf_id=str(idx),
                empty_pct=float(ep),
                gaps=int(ng),
                products=int(cnt),
                message=msg,
                image_url=image_url,
                sent_to_telegram=bool(caption),
            )
            alerts_payload.append({
                "id": f"{now_iso}-{idx}",
                "createdAt": now_iso,
                "severity": severity,
                "shelfId": str(idx),
                "emptyPct": float(ep),
                "gaps": int(ng),
                "products": int(cnt),
                "message": msg,
                "imageUrl": image_url,
                "sentToTelegram": bool(caption),
                "read": False,
            })

        if caption:
            try:
                send_telegram_photo_local(out_abs, caption)
            except Exception:
                pass

    return {
        "image_url": image_url,
        "source_url": source_url,
        "source_type": (request.POST.get("source_type") or "image").strip().lower(),
        "stats": stats,
        "shelves": shelves_out,
        "alerts": alerts_payload,
        "frames_analyzed": 1,
    }


@csrf_exempt
def analyze_shelf(request):
    if request.method != "POST":
        return JsonResponse({"detail": "POST required"}, status=405)

    try:
        image, in_abs, source_url = _read_image_from_request(request)
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)

    result = _analyze_single_frame(image, request, source_url=source_url, persist_alerts=True)

    try:
        if in_abs:
            os.remove(in_abs)
    except Exception:
        pass

    return JsonResponse(result)


@csrf_exempt
def analyze_live_stream(request):
    if request.method != "POST":
        return JsonResponse({"detail": "POST required"}, status=405)

    source_url = (
        request.POST.get("source_url")
        or request.POST.get("video_url")
        or request.POST.get("camera_url")
        or ""
    ).strip()
    if not source_url:
        return JsonResponse({"detail": "source_url required"}, status=400)

    max_frames = max(1, min(12, int(request.POST.get("max_frames") or 5)))

    cap = cv2.VideoCapture(source_url)
    if not cap.isOpened():
        return JsonResponse({"detail": "unable to open video or camera stream"}, status=400)

    latest_result = None
    analyzed = 0
    try:
        for _ in range(max_frames):
            ok, frame = cap.read()
            if not ok or frame is None:
                break

            latest_result = _analyze_single_frame(frame, request, source_url=source_url, persist_alerts=False)
            analyzed += 1
    finally:
        cap.release()

    if latest_result is None:
        return JsonResponse({"detail": "unable to read frame from stream"}, status=400)

    return JsonResponse({
        **latest_result,
        "live": True,
        "frames_analyzed": analyzed,
        "source_url": source_url,
    })
