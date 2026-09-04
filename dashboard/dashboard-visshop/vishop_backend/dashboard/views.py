# dashboard/views.py
from pathlib import Path

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from django.conf import settings

import os
import uuid
import json
import cv2
import numpy as np
import datetime
import requests
from copy import deepcopy
from statistics import median
from django.utils import timezone
from ultralytics import YOLO
from shapely.geometry import Point, box
from shapely.ops import unary_union

from .models import SiteConfig, Alert
from .alerts_telegram import send_telegram_photo_local  # uses BOT_TOKEN / default CHAT_ID from env


def _should_send_notification(last_alert_at, now=None, cooldown_seconds=90):
    """Skip duplicate shelf notifications during a short cooldown window."""
    if now is None:
        now = timezone.now()
    if last_alert_at is None:
        return True
    return (now - last_alert_at).total_seconds() >= max(0, cooldown_seconds)


def _send_n8n_whatsapp_webhook(payload, image_path=None):
    """Send alert fields and an optional JPEG directly to n8n."""
    webhook_url = (os.getenv("N8N_WEBHOOK_URL") or "").strip()
    if not webhook_url:
        return False
    if not (os.getenv("WHATSAPP_MANAGER_PHONE") or "").strip():
        return False

    try:
        webhook_secret = (os.getenv("N8N_WEBHOOK_SECRET") or "").strip()
        headers = {}
        if webhook_secret:
            headers["X-N8N-Webhook-Secret"] = webhook_secret

        form_data = {
            key: json.dumps(value) if isinstance(value, (dict, list)) else str(value)
            for key, value in payload.items()
        }
        files = None
        image_file = None
        if image_path and os.path.exists(image_path):
            image_file = open(image_path, "rb")
            files = {"image": (os.path.basename(image_path), image_file, "image/jpeg")}

        try:
            response = requests.post(
                webhook_url,
                data=form_data,
                files=files,
                headers=headers,
                timeout=15,
            )
            return response.status_code in (200, 201, 202)
        finally:
            if image_file:
                image_file.close()
    except Exception:
        return False


def _shelf_measurements(shelf_polygon, product_boxes, empty_boxes):
    """Return product count, unique empty-gap count, and non-overlapping empty area."""
    product_count = sum(
        1 for product_polygon in product_boxes
        if shelf_polygon.contains(product_polygon.centroid)
    )
    clipped_empty = [
        shelf_polygon.intersection(empty_polygon)
        for empty_polygon in empty_boxes
        if shelf_polygon.intersects(empty_polygon)
    ]
    clipped_empty = [geometry for geometry in clipped_empty if not geometry.is_empty]
    empty_union = unary_union(clipped_empty) if clipped_empty else None
    empty_area = empty_union.area if empty_union else 0
    return product_count, len(clipped_empty), empty_area


def _stable_video_result(results):
    """Choose a representative frame using the most frequently detected shelf count."""
    if not results:
        return None
    shelf_counts = {}
    for result in results:
        count = len(result.get("shelves", []))
        shelf_counts[count] = shelf_counts.get(count, 0) + 1
    stable_count = max(
        shelf_counts,
        key=lambda count: (shelf_counts[count], -next(
            index for index, result in enumerate(results)
            if len(result.get("shelves", [])) == count
        )),
    )
    matching = [result for result in results if len(result.get("shelves", [])) == stable_count]
    return matching[0]


def _box_iou(first, second):
    first_box = box(*first)
    second_box = box(*second)
    union_area = first_box.union(second_box).area
    return first_box.intersection(second_box).area / union_area if union_area else 0.0


def _aggregate_video_result(results, cfg):
    """Track shelves by box overlap and aggregate their metrics across video frames."""
    representative = _stable_video_result(results)
    if representative is None:
        return None

    reference_boxes = [shelf.get("box") for shelf in representative.get("shelves", [])]
    reference_boxes = [candidate for candidate in reference_boxes if candidate]
    if not reference_boxes:
        return representative

    grouped = [[] for _ in reference_boxes]
    for result in results:
        available = list(enumerate(result.get("shelves", [])))
        matches = []
        for reference_index, reference_box in enumerate(reference_boxes):
            for shelf_index, shelf in available:
                shelf_box = shelf.get("box")
                if shelf_box:
                    matches.append((_box_iou(reference_box, shelf_box), reference_index, shelf_index))
        used_references = set()
        used_shelves = set()
        for overlap, reference_index, shelf_index in sorted(matches, reverse=True):
            if overlap < 0.25 or reference_index in used_references or shelf_index in used_shelves:
                continue
            grouped[reference_index].append(result["shelves"][shelf_index])
            used_references.add(reference_index)
            used_shelves.add(shelf_index)

    aggregated = deepcopy(representative)
    aggregated_shelves = []
    for reference_index, samples in enumerate(grouped, start=1):
        if not samples:
            continue
        empty_pct = round(float(median(sample["emptyPct"] for sample in samples)), 2)
        products = round(float(median(sample["totalProducts"] for sample in samples)))
        gaps = round(float(median(sample.get("gaps", 0) for sample in samples)))
        if empty_pct >= float(cfg.alert_empty_pct) or products <= int(cfg.alert_min_products):
            status = "Alert"
        elif empty_pct >= float(cfg.warn_empty_pct) or products <= int(cfg.warn_min_products):
            status = "Warning"
        else:
            status = "OK"
        aggregated_shelves.append({
            "id": str(reference_index),
            "totalProducts": int(products),
            "gaps": int(gaps),
            "emptyPct": empty_pct,
            "status": status,
            "box": reference_boxes[reference_index - 1],
        })

    aggregated["shelves"] = aggregated_shelves
    aggregated["stats"] = {
        **representative.get("stats", {}),
        "totalShelves": len(aggregated_shelves),
        "totalProducts": int(sum(shelf["totalProducts"] for shelf in aggregated_shelves)),
        "emptyPct": round(float(median(result["stats"]["emptyPct"] for result in results)), 2),
        "fillPct": round(100.0 - float(median(result["stats"]["emptyPct"] for result in results)), 2),
    }
    return aggregated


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
    if not source_url and request.FILES.get("file") is None:
        raise ValueError("source_url required")

    cap, temp_path = _video_capture_from_request(request, source_url)
    if not cap.isOpened():
        if temp_path:
            os.remove(temp_path)
        raise ValueError("unable to open video or camera stream")

    try:
        timestamp_ms = request.POST.get("timestamp_ms")
        if timestamp_ms:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0, float(timestamp_ms)))
        ok, image = cap.read()
    finally:
        cap.release()
        if temp_path:
            os.remove(temp_path)
    if not ok or image is None:
        raise ValueError("unable to read frame from stream")

    return image, None, source_url


def _video_capture_from_request(request, source_url):
    uploaded_video = request.FILES.get("file")
    if uploaded_video is None:
        return cv2.VideoCapture(source_url), None

    temp_dir = os.path.join(settings.MEDIA_ROOT, "video_temp")
    os.makedirs(temp_dir, exist_ok=True)
    temp_path = os.path.join(temp_dir, f"{uuid.uuid4().hex}_{Path(uploaded_video.name).name}")
    with open(temp_path, "wb") as destination:
        for chunk in uploaded_video.chunks():
            destination.write(chunk)
    return cv2.VideoCapture(temp_path), temp_path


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
        counts[i], empty_gaps_per_shelf[i], empty_area = _shelf_measurements(
            sbox,
            product_boxes,
            [box(*eb) for eb in empties_xyxy],
        )
        total_products += counts[i]

        shelf_area = max((x2 - x1), 0) * max((y2 - y1), 0)

        for eb in empties_xyxy:
            ex1, ey1, ex2, ey2 = map(int, eb)
            ebox = box(ex1, ey1, ex2, ey2)
            if sbox.intersects(ebox):
                if getattr(cfg, "draw_empty_boxes", True):
                    cv2.rectangle(output_image, (ex1, ey1), (ex2, ey2), (0, 0, 255), 2)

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
            "gaps": int(ng),
            "emptyPct": float(ep),
            "status": status,
            "box": [float(value) for value in shelves_xyxy[idx - 1]],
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

    detections = {
        "shelves": [{"x1": float(x1), "y1": float(y1), "x2": float(x2), "y2": float(y2)} for x1, y1, x2, y2 in shelves_xyxy],
        "products": [{"x1": float(x1), "y1": float(y1), "x2": float(x2), "y2": float(y2)} for x1, y1, x2, y2 in products_xyxy],
        "emptySpaces": [{"x1": float(x1), "y1": float(y1), "x2": float(x2), "y2": float(y2)} for x1, y1, x2, y2 in empties_xyxy],
    }

    uid = uuid.uuid4().hex[:8]
    out_name = f"shelf_{uid}_pred.jpg"
    out_dir = os.path.join(settings.MEDIA_ROOT, "processed")
    os.makedirs(out_dir, exist_ok=True)
    out_abs = os.path.join(out_dir, out_name)
    cv2.imwrite(out_abs, output_image)
    
    # Save clean image for Telegram (without bounding boxes)
    clean_name = f"shelf_{uid}_clean.jpg"
    clean_abs = os.path.join(out_dir, clean_name)
    cv2.imwrite(clean_abs, image)

    media_path = f"{settings.MEDIA_URL.rstrip('/')}/processed/{out_name}"
    public_media_base_url = (os.getenv("PUBLIC_MEDIA_BASE_URL") or "").rstrip("/")
    image_url = (
        f"{public_media_base_url}{media_path}"
        if public_media_base_url
        else request.build_absolute_uri(media_path)
    )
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
        cooldown_seconds = int(getattr(cfg, "notification_cooldown_seconds", 90) or 90)
        now = timezone.now()
        pending_shelves = []

        for idx, (cnt, ep, ng) in enumerate(zip(counts, empty_pct_per_shelf, empty_gaps_per_shelf), start=1):
            if ep >= float(cfg.alert_empty_pct) or cnt <= int(cfg.alert_min_products):
                severity = "alert"
            elif ep >= float(cfg.warn_empty_pct) or cnt <= int(cfg.warn_min_products):
                severity = "warning"
            else:
                severity = None

            if not severity:
                continue

            shelf_id = str(idx)
            latest_alert = Alert.objects.filter(shelf_id=shelf_id).order_by("-created_at").first()
            if not _should_send_notification(
                getattr(latest_alert, "created_at", None),
                now,
                cooldown_seconds,
            ):
                continue

            msg = f"Shelf {idx}: empty {ep:.1f}% | {ng} gap(s) | products {cnt}"
            alert = Alert.objects.create(
                severity=severity,
                shelf_id=shelf_id,
                empty_pct=float(ep),
                gaps=int(ng),
                products=int(cnt),
                message=msg,
                image_url=image_url,
                sent_to_telegram=bool(caption),
            )
            pending_shelves.append({
                "id": alert.pk,
                "severity": severity,
                "shelf_id": shelf_id,
                "empty_pct": float(ep),
                "gaps": int(ng),
                "products": int(cnt),
                "message": msg,
                "image_url": image_url,
            })
            alerts_payload.append({
                "id": f"{now_iso}-{idx}",
                "createdAt": now_iso,
                "severity": severity,
                "shelfId": shelf_id,
                "emptyPct": float(ep),
                "gaps": int(ng),
                "products": int(cnt),
                "message": msg,
                "imageUrl": image_url,
                "sentToTelegram": bool(caption),
                "read": False,
            })

        if caption and pending_shelves:
            try:
                send_telegram_photo_local(clean_abs, caption)
            except Exception:
                pass

            _send_n8n_whatsapp_webhook({
                "event": "shelf_alert",
                "store_name": getattr(cfg, "store_name", "visshopAI"),
                "manager_phone": os.getenv("WHATSAPP_MANAGER_PHONE", "").strip(),
                "alert_count": len(pending_shelves),
                "shelves": pending_shelves,
                "caption": caption,
                "image_filename": os.path.basename(clean_abs),
                "source_type": (request.POST.get("source_type") or "image").strip().lower(),
                "sent_at": now.isoformat(),
            }, image_path=clean_abs)

    return {
        "image_url": image_url,
        "source_url": source_url,
        "source_type": (request.POST.get("source_type") or "image").strip().lower(),
        "stats": stats,
        "shelves": shelves_out,
        "detections": detections,
        "alerts": alerts_payload,
        "frames_analyzed": 1,
        "_output_path": out_abs,
        "_clean_path": clean_abs,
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
    if not source_url and request.FILES.get("file") is None:
        return JsonResponse({"detail": "source_url required"}, status=400)

    complete_video = request.POST.get("complete_video") == "1"
    max_frames = max(1, min(12, int(request.POST.get("max_frames") or 5)))

    cap, temp_path = _video_capture_from_request(request, source_url)
    if not cap.isOpened():
        if temp_path:
            os.remove(temp_path)
        return JsonResponse({"detail": "unable to open video or camera stream"}, status=400)

    latest_result = None
    analyzed = 0
    analyzed_results = []
    try:
        timestamp_ms = request.POST.get("timestamp_ms")
        if timestamp_ms and not complete_video:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0, float(timestamp_ms)))
        if complete_video:
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            sample_every = max(1, int(fps * 10))
            frame_index = 0
            while True:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                if frame_index % sample_every == 0:
                    result = _analyze_single_frame(frame, request, source_url=source_url, persist_alerts=False)
                    analyzed_results.append(result)
                    latest_result = result
                frame_index += 1
        else:
            for _ in range(max_frames):
                ok, frame = cap.read()
                if not ok or frame is None:
                    break

                latest_result = _analyze_single_frame(frame, request, source_url=source_url, persist_alerts=False)
                analyzed += 1
    finally:
        cap.release()
        if temp_path:
            os.remove(temp_path)

    if complete_video:
        latest_result = _aggregate_video_result(analyzed_results, _get_cfg())

    if latest_result is None:
        return JsonResponse({"detail": "unable to read frame from stream"}, status=400)

    if complete_video:
        # Aggregate shelf alerts from all frames to avoid spam
        alert_frames = [latest_result] if any(
            shelf["status"] in ("Warning", "Alert") for shelf in latest_result["shelves"]
        ) else []
        
        notified = 0
        cfg = _get_cfg()
        
        if alert_frames and cfg.alerts_enabled:
            # Collect all shelf alerts across all frames, then dedupe by shelf and cooldown window.
            shelf_alerts = {}  # shelf_id -> list of (status, empty_pct, products)
            for result in alert_frames:
                for shelf in result["shelves"]:
                    if shelf["status"] in ("Warning", "Alert"):
                        shelf_id = shelf["id"]
                        if shelf_id not in shelf_alerts:
                            shelf_alerts[shelf_id] = []
                        shelf_alerts[shelf_id].append({
                            "status": shelf["status"],
                            "emptyPct": shelf["emptyPct"],
                            "totalProducts": shelf["totalProducts"]
                        })

            if shelf_alerts:
                cooldown_seconds = int(getattr(cfg, "notification_cooldown_seconds", 90) or 90)
                now = timezone.now()
                eligible_shelves = {}

                for shelf_id, alerts in shelf_alerts.items():
                    latest_alert = Alert.objects.filter(shelf_id=shelf_id).order_by("-created_at").first()
                    if not _should_send_notification(
                        getattr(latest_alert, "created_at", None),
                        now,
                        cooldown_seconds,
                    ):
                        continue
                    eligible_shelves[shelf_id] = max(alerts, key=lambda x: x["emptyPct"])

                if eligible_shelves:
                    message_lines = [f"{cfg.store_name}: Shelf Refill Alert Detected"]
                    message_lines.append(f"Analyzed {len(analyzed_results)} frames from video")
                    message_lines.append("")

                    for shelf_id in sorted(eligible_shelves.keys(), key=int):
                        worst = eligible_shelves[shelf_id]
                        message_lines.append(f"Shelf {shelf_id}: {worst['status']} - Empty: {worst['emptyPct']}%, Products: {worst['totalProducts']}")

                    message_lines.append("")
                    message_lines.append(f"Total shelves with alerts: {len(eligible_shelves)}")

                    caption = "\n".join(message_lines)
                    for shelf_id in sorted(eligible_shelves.keys(), key=int):
                        worst = eligible_shelves[shelf_id]
                        severity = "alert" if worst["status"] == "Alert" else "warning"
                        Alert.objects.create(
                            severity=severity,
                            shelf_id=str(shelf_id),
                            empty_pct=float(worst["emptyPct"]),
                            gaps=0,
                            products=int(worst["totalProducts"]),
                            message=f"Shelf {shelf_id}: {worst['status']} - Empty: {worst['emptyPct']}%, Products: {worst['totalProducts']}",
                            image_url=alert_frames[0]["image_url"],
                            sent_to_telegram=True,
                        )

                    if send_telegram_photo_local(alert_frames[0]["_clean_path"], caption):
                        notified = 1

                    _send_n8n_whatsapp_webhook({
                        "event": "shelf_alert_summary",
                        "store_name": getattr(cfg, "store_name", "visshopAI"),
                        "manager_phone": os.getenv("WHATSAPP_MANAGER_PHONE", "").strip(),
                        "alert_count": len(eligible_shelves),
                        "image_url": alert_frames[0]["image_url"],
                        "shelves": [{
                            "shelf_id": str(shelf_id),
                            "severity": "alert" if eligible_shelves[shelf_id]["status"] == "Alert" else "warning",
                            "empty_pct": eligible_shelves[shelf_id]["emptyPct"],
                            "total_products": eligible_shelves[shelf_id]["totalProducts"],
                        } for shelf_id in sorted(eligible_shelves.keys(), key=int)],
                        "caption": caption,
                        "image_filename": os.path.basename(alert_frames[0]["_clean_path"]),
                        "source_type": (request.POST.get("source_type") or "video").strip().lower(),
                        "sent_at": now.isoformat(),
                    }, image_path=alert_frames[0]["_clean_path"])

        analyzed = len(analyzed_results)

    response_result = {key: value for key, value in latest_result.items() if key != "_output_path"}
    return JsonResponse({
        **response_result,
        "live": True,
        "frames_analyzed": analyzed,
        "source_url": source_url,
        "telegram_frames_sent": notified if complete_video else 0,
    })
