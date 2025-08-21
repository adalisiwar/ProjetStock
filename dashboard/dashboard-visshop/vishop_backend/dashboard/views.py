# dashboard/views.py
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

# --- Load models once at import time (paths are yours) ---
shelf_model   = YOLO("runs\segment\train\weights\best.pt")
product_model = YOLO("sku110k_training\sku110k_yolov8m_final\weights\best.pt")
empty_model   = YOLO("results_void space in shelf.v2i.yolov11_fine_tuning\results_void space in shelf.v2i.yolov11_yolo8\void_space_run3\weights\best.pt")


def _get_cfg() -> SiteConfig:
    """Fetch the single SiteConfig row (dynamic settings)."""
    return SiteConfig.get()


@csrf_exempt
def analyze_shelf(request):
    # 1) Validate & persist upload
    f = request.FILES.get("file") or request.FILES.get("image")
    if request.method != "POST" or f is None:
        return JsonResponse({"detail": "file required"}, status=400)

    in_rel = default_storage.save(f"uploads/{f.name}", ContentFile(f.read()))
    in_abs = os.path.join(settings.MEDIA_ROOT, in_rel)

    # 2) Read image
    image = cv2.imread(in_abs)
    if image is None:
        return JsonResponse({"detail": "invalid image"}, status=400)
    output_image = image.copy()

    # 3) Read dynamic config (thresholds, confidences, drawing…)
    cfg = _get_cfg()

    # 4) Inference with dynamic confidences
    shelf_res   = shelf_model.predict(image,   conf=float(cfg.shelf_conf))[0]
    product_res = product_model.predict(image, conf=float(cfg.product_conf))[0]
    empty_res   = empty_model.predict(image,   conf=float(cfg.empty_conf))[0]

    shelves_xyxy  = shelf_res.boxes.xyxy.cpu().numpy()   if shelf_res.boxes  is not None else np.empty((0, 4))
    shelves_xyxy  = sorted(shelves_xyxy, key=lambda x: x[1])  # sort top-to-bottom
    products_xyxy = product_res.boxes.xyxy.cpu().numpy() if product_res.boxes is not None else np.empty((0, 4))
    empties_xyxy  = empty_res.boxes.xyxy.cpu().numpy()   if empty_res.boxes   is not None else np.empty((0, 4))

    shelf_boxes   = [box(*s) for s in shelves_xyxy]
    product_boxes = [box(*p) for p in products_xyxy]

    counts = [0] * len(shelf_boxes)              # product count per shelf
    empty_pct_per_shelf = [0.0] * len(shelf_boxes)
    empty_gaps_per_shelf = [0] * len(shelf_boxes)

    total_products = 0
    total_empty_area = 0
    total_shelf_area = 0

    # 5) Per-shelf metrics
    for i, sbox in enumerate(shelf_boxes):
        x1, y1, x2, y2 = map(int, shelves_xyxy[i])

        # Count products intersecting this shelf
        for pbox in product_boxes:
            if sbox.intersection(pbox).area / (pbox.area + 1e-9) > 0.3:
                counts[i] += 1
        total_products += counts[i]

        # Accumulate empty areas and (optionally) draw red boxes
        shelf_area = max((x2 - x1), 0) * max((y2 - y1), 0)
        empty_area = 0

        for eb in empties_xyxy:
            ex1, ey1, ex2, ey2 = map(int, eb)
            ebox = box(ex1, ey1, ex2, ey2)

            if sbox.intersection(ebox).area / (ebox.area + 1e-9) > 0.3:
                if getattr(cfg, "draw_empty_boxes", True):
                    # Red rectangles for empty spaces
                    cv2.rectangle(output_image, (ex1, ey1), (ex2, ey2), (0, 0, 255), 2)
                empty_area += max((ex2 - ex1), 0) * max((ey2 - ey1), 0)
                empty_gaps_per_shelf[i] += 1

        empty_pct = round((empty_area / (shelf_area + 1e-9)) * 100, 2) if shelf_area > 0 else 0.0
        empty_pct_per_shelf[i] = float(empty_pct)
        total_empty_area += empty_area
        total_shelf_area += shelf_area

        # Blue rectangles for shelf boundaries if enabled
        if getattr(cfg, "draw_shelf_boxes", True):
            cv2.rectangle(output_image, (x1, y1), (x2, y2), (255, 0, 0), 2)

    # 6) Build rows for the table + collect lines for alerts/telegram
    shelves_out: list[dict] = []
    empty_lines: list[str] = []
    seuil_lines: list[str] = []
    total_gaps = int(sum(empty_gaps_per_shelf))

    for idx, (cnt, ep, ng) in enumerate(zip(counts, empty_pct_per_shelf, empty_gaps_per_shelf), start=1):
        # Dynamic status using thresholds from Settings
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

    # 7) Global stats
    empty_pct_global = round((total_empty_area / (total_shelf_area + 1e-9)) * 100, 2) if total_shelf_area > 0 else 0.0
    fill_pct = round(max(0.0, 100.0 - empty_pct_global), 2) if total_shelf_area > 0 else 0.0

    stats = {
        "totalShelves": len(shelf_boxes),
        "totalProducts": int(total_products),
        "fillPct": float(fill_pct),
        "emptyPct": float(empty_pct_global),
    }

    # 8) Save processed image
    uid = uuid.uuid4().hex[:8]
    out_name = f"shelf_{uid}_pred.jpg"
    out_dir = os.path.join(settings.MEDIA_ROOT, "processed")
    os.makedirs(out_dir, exist_ok=True)
    out_abs = os.path.join(out_dir, out_name)
    cv2.imwrite(out_abs, output_image)

    image_url = request.build_absolute_uri(os.path.join(settings.MEDIA_URL, "processed", out_name))

    # 9) Persist alerts to DB + send Telegram (single source of truth)
    alerts_payload: list[dict] = []
    now_iso = datetime.datetime.now().isoformat(timespec="seconds")

    # Build a unified caption for Telegram once
    caption = None
    if cfg.alerts_enabled and (empty_lines or seuil_lines):
        now_str = datetime.datetime.now().strftime("%d-%m-%Y, %H:%M:%S")
        sections = []
        if empty_lines:
            sections.append("Empty Spaces Detected:\n" + "\n".join(empty_lines) + f"\nTotal gaps: {total_gaps}")
        if seuil_lines:
            sections.append("\nSeuil Alerts:\n" + "\n".join(seuil_lines))
        sections.append(f"\n{now_str}")
        caption = "\n".join(sections)

    # Create per-shelf alerts (DB + payload) only when severity applies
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

        # Save in DB (shows in Alerts page/history)
        Alert.objects.create(
            severity=severity,
            shelf_id=str(idx),
            empty_pct=float(ep),
            gaps=int(ng),
            products=int(cnt),
            message=msg,
            image_url=image_url,
            sent_to_telegram=bool(caption),   # true if we sent a telegram message below
        )

        # Include in this response so Alerts panel can show immediately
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

    # Send Telegram once (with the processed image + compiled caption)
    if caption:
        try:
            # If your helper supports overriding chat_id:
            # send_telegram_photo_local(out_abs, caption, chat_id=cfg.telegram_chat_id)
            send_telegram_photo_local(out_abs, caption)
        except Exception:
            # Do not fail the HTTP response if Telegram fails
            pass

    # 10) Cleanup original upload (keep processed)
    try:
        os.remove(in_abs)
    except Exception:
        pass

    # 11) Response for frontend
    return JsonResponse({
        "image_url": image_url,
        "stats": stats,
        "shelves": shelves_out,
        "alerts": alerts_payload,  # so UI can open Alerts panel immediately
    })
