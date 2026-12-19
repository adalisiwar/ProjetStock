# dashboard/views.py
from pathlib import Path

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from django.conf import settings

import base64
import os
import uuid
import json
import html
import logging
import math
from functools import lru_cache
from typing import NamedTuple
import cv2
import numpy as np
import datetime
import requests
from copy import deepcopy
from statistics import median
from django.utils import timezone
from ultralytics import YOLO
from shapely.geometry import Point, Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.validation import make_valid

from .models import SiteConfig, Alert, ShelfLayout
from .alerts_telegram import send_telegram_photo_local  # uses BOT_TOKEN / CHAT_ID from env or explicit chat_id
from .views_layouts import _source_key

logger = logging.getLogger(__name__)

# Business rule: a shelf section needs restocking from 20 % missing.
MIN_EMPTY_PCT_FOR_NOTIFICATION = 20


def _rounded_pct(value) -> int:
    """Empty rate rounded half-up to a whole percent (19.5 -> 20, 20.5 -> 21)."""
    return int(math.floor(float(value) + 0.5))


def _should_send_notification(last_alert_at, now=None, cooldown_seconds=90):
    """Skip duplicate shelf notifications during a short cooldown window."""
    if now is None:
        now = timezone.now()
    if last_alert_at is None:
        return True
    return (now - last_alert_at).total_seconds() >= max(0, cooldown_seconds)


def _section_severity(empty_pct):
    """Severity of one section: 'alert' from 20 % (rounded) empty, otherwise None."""
    return "alert" if _rounded_pct(empty_pct) >= MIN_EMPTY_PCT_FOR_NOTIFICATION else None


def _notification_shelves(shelves) -> list[dict]:
    return [shelf for shelf in shelves if _section_severity(shelf["emptyPct"])]


def _empty_area_status(empty_pct):
    return "Alert" if _section_severity(empty_pct) else "OK"


def _format_percent(value):
    return f"{_rounded_pct(value)}%"


def _format_section_alert_line(name, empty_pct):
    return f"Section {name}: {_format_percent(empty_pct)} empty"


def _format_refill_alert_caption(
    store_name,
    shelves,
    sent_at=None,
    aisle_name="",
    camera_name="",
):
    sent_at = sent_at or timezone.now()
    if timezone.is_naive(sent_at):
        sent_at = timezone.make_aware(sent_at, timezone.get_default_timezone())
    sent_at = timezone.localtime(sent_at)
    affected_count = len(shelves)

    def build_caption(label_limit, visible_count):
        lines = [
            "⚠️ Restock needed",
        ]
        location = [
            f"Store: {str(store_name)[:label_limit]}",
            f"Aisle: {str(aisle_name or 'not set')[:label_limit]}",
        ]
        if camera_name:
            location.append(f"Camera: {str(camera_name)[:label_limit]}")
        lines.append(" · ".join(location))
        for shelf in shelves[:visible_count]:
            name = shelf.get("shelf_name") or shelf.get("displayName") or shelf.get("name") or "Shelf"
            name = str(name)[:label_limit]
            empty_pct = float(shelf.get("empty_pct", shelf.get("emptyPct", 0)))
            lines.append(_format_section_alert_line(name, empty_pct))
        if affected_count > visible_count:
            lines.append(f"+ {affected_count - visible_count} more sections")
        lines.append(f"Time: {sent_at.strftime('%d/%m/%Y %H:%M')}")
        return "\n".join(lines)

    for label_limit in range(36, -1, -4):
        for visible_count in range(min(6, affected_count), -1, -1):
            caption = build_caption(label_limit, visible_count)
            if len(html.escape(caption, quote=False)) <= 1000:
                return caption
    return caption


def _get_n8n_config(cfg=None):
    """Resolve n8n webhook settings: DB (SiteConfig.n8n_webhook_url) wins, env is fallback."""
    webhook_url = ""
    if cfg is not None:
        webhook_url = (getattr(cfg, "n8n_webhook_url", "") or "").strip()
    if not webhook_url:
        webhook_url = (os.getenv("N8N_WEBHOOK_URL") or "").strip()
    manager_phone = (os.getenv("WHATSAPP_MANAGER_PHONE") or "").strip()
    webhook_secret = (os.getenv("N8N_WEBHOOK_SECRET") or "").strip()
    return webhook_url, manager_phone, webhook_secret


def _resolve_telegram_chat_id(cfg=None):
    """Settings UI (SiteConfig.telegram_chat_id) wins, env TELEGRAM_CHAT_ID is fallback."""
    if cfg is not None and (getattr(cfg, "telegram_chat_id", "") or "").strip():
        return getattr(cfg, "telegram_chat_id").strip()
    return (os.getenv("TELEGRAM_CHAT_ID") or "").strip()


def _send_n8n_whatsapp_webhook(payload, image_path=None, cfg=None):
    """Send alert fields and an optional JPEG directly to n8n.

    Returns True on 2xx, False otherwise (with a log line explaining why).
    Expects production URL like http://localhost:5678/webhook/whatsapp-alert,
    NOT /webhook-test/... which only works while n8n listens in test mode.
    """
    webhook_url, manager_phone, webhook_secret = _get_n8n_config(cfg)
    if not webhook_url:
        logger.warning("n8n skipped: N8N_WEBHOOK_URL / SiteConfig.n8n_webhook_url empty")
        return False
    if "/webhook-test/" in webhook_url:
        logger.warning("n8n URL uses /webhook-test/ (test mode only); use /webhook/ for production: %s", webhook_url)
    if not manager_phone:
        logger.warning("n8n skipped: WHATSAPP_MANAGER_PHONE empty")
        return False

    # n8n IF node does $json.body.alert_count.toNumber() > 0 -> always send an int.
    data = dict(payload)
    try:
        data["alert_count"] = int(data.get("alert_count", 0))
    except Exception:
        data["alert_count"] = 0
    data.setdefault("manager_phone", manager_phone)

    try:
        headers = {}
        if webhook_secret:
            headers["X-N8N-Webhook-Secret"] = webhook_secret

        form_data = {
            key: json.dumps(value) if isinstance(value, (dict, list)) else str(value)
            for key, value in data.items()
        }
        files = None
        image_file = None
        if image_path and os.path.exists(image_path):
            image_file = open(image_path, "rb")
            files = {"image": (os.path.basename(image_path), image_file, "image/jpeg")}
        else:
            logger.warning("n8n: image missing at %s, sending fields only", image_path)

        try:
            response = requests.post(
                webhook_url,
                data=form_data,
                files=files,
                headers=headers,
                timeout=15,
            )
            if response.status_code not in (200, 201, 202):
                logger.warning("n8n webhook failed: %s %s", response.status_code, response.text[:500])
                return False
            return True
        finally:
            if image_file:
                image_file.close()
    except Exception as exc:
        logger.error("n8n webhook request failed (%s): %s", type(exc).__name__, exc)
        return False


def _empty_detection_parts(detection):
    if isinstance(detection, tuple) and len(detection) >= 2:
        return detection[1], detection[2] if len(detection) > 2 else None
    return detection, None


def _shelf_measurements(shelf_polygon, product_boxes, empty_boxes):
    """Return counts, area, and mean score of contributing empty-space detections."""
    product_count = sum(
        1 for product_polygon in product_boxes
        if shelf_polygon.contains(product_polygon.centroid)
    )
    product_area = unary_union(
        [
            shelf_polygon.intersection(product_polygon)
            for product_polygon in product_boxes
            if shelf_polygon.intersects(product_polygon)
        ]
    ) if product_boxes else None
    clipped_empty = []
    contributing_confidences = []
    for detection in empty_boxes:
        empty_polygon, confidence = _empty_detection_parts(detection)
        if not shelf_polygon.intersects(empty_polygon):
            continue
        visible_empty = shelf_polygon.intersection(empty_polygon)
        if product_area is not None and not visible_empty.is_empty:
            visible_empty = visible_empty.difference(product_area)
        if not visible_empty.is_empty and visible_empty.area > 0:
            clipped_empty.append(visible_empty)
            if confidence is not None:
                contributing_confidences.append(float(confidence))
    empty_union = unary_union(clipped_empty) if clipped_empty else None
    empty_area = empty_union.area if empty_union else 0
    mean_confidence = (
        float(np.mean(contributing_confidences))
        if contributing_confidences
        else None
    )
    return product_count, len(clipped_empty), empty_area, mean_confidence


def _empty_percent_for_zone(empty_area, zone):
    if zone.area <= 0:
        return 0.0
    return round((float(empty_area) / zone.area) * 100, 2)


def _empty_product_overlaps(empty_polygons, product_boxes):
    if not product_boxes:
        return []

    product_union = unary_union(product_boxes)
    overlaps = []
    for detection in empty_polygons:
        empty_polygon, _ = _empty_detection_parts(detection)
        intersection = empty_polygon.intersection(product_union)
        for component in _polygonal_components(intersection):
            overlaps.append({
                "points": [
                    {"x": float(x), "y": float(y)}
                    for x, y in component.exterior.coords
                ]
            })
    return overlaps


def _render_empty_space_overlay(image, empty_polygons):
    """Render Roboflow empty-space segmentation polygons."""
    rendered = image.copy()
    overlay = image.copy()
    contours = []
    fallback_contours = []
    for detection in empty_polygons:
        if isinstance(detection, dict):
            points = detection.get("points", [])
            mask_status = detection.get("maskStatus", "ok")
        else:
            points = detection[0] if isinstance(detection, tuple) and len(detection) >= 2 else []
            mask_status = getattr(detection, "mask_status", "ok")
        coordinates = np.rint(
            [(point["x"], point["y"]) for point in points]
        ).astype(np.int32)
        if len(coordinates) < 3:
            continue
        contour = coordinates.reshape((-1, 1, 2))
        # Box fallbacks (confident detection, unusable mask) are drawn in yellow.
        if mask_status == "bbox_fallback":
            fallback_contours.append(contour)
            cv2.fillPoly(overlay, [contour], color=(0, 215, 255))
        else:
            contours.append(contour)
            cv2.fillPoly(overlay, [contour], color=(0, 0, 255))

    if contours or fallback_contours:
        rendered = cv2.addWeighted(overlay, 0.2, rendered, 0.8, 0)
    for drawn, color in ((contours, (0, 0, 255)), (fallback_contours, (0, 215, 255))):
        if drawn:
            cv2.polylines(
                rendered,
                drawn,
                isClosed=True,
                color=color,
                thickness=2,
                lineType=cv2.LINE_AA,
            )
    return rendered


def _media_url(request, media_path):
    public_media_base_url = (os.getenv("PUBLIC_MEDIA_BASE_URL") or "").rstrip("/")
    return (
        f"{public_media_base_url}{media_path}"
        if public_media_base_url
        else request.build_absolute_uri(media_path)
    )


def _shelf_zones_from_rows(shelf_rows, image_width: int, image_height: int):
    """Build usable shelf areas between the narrow row-edge masks."""
    boundaries = []
    for _, geometry in sorted(shelf_rows, key=lambda item: item[1].bounds[1]):
        duplicate_index = next(
            (
                index
                for index, existing in enumerate(boundaries)
                if geometry.intersection(existing).area / min(geometry.area, existing.area) >= 0.8
            ),
            None,
        )
        if duplicate_index is None:
            boundaries.append(geometry)
        elif geometry.area > boundaries[duplicate_index].area:
            boundaries[duplicate_index] = geometry

    boundaries.sort(key=lambda geometry: geometry.bounds[1])
    zones = []
    previous_bottom = 0.0
    for boundary in boundaries:
        top = max(0.0, min(float(image_height), boundary.bounds[1]))
        bottom = max(top, min(float(image_height), boundary.bounds[3]))
        if top > previous_bottom:
            zones.append(box(0, previous_bottom, image_width, top))
        previous_bottom = max(previous_bottom, bottom)
    return zones


def _shelf_zones_from_layout(layout, image_width: int, image_height: int):
    zones = []
    for zone in layout.zones:
        points = np.asarray([
            (point["x"] * image_width, point["y"] * image_height)
            for point in zone["points"]
        ], dtype=np.float64)
        geometry = Polygon(points)
        if geometry.is_empty or not geometry.is_valid or geometry.area <= 0:
            raise ValueError(f"Saved zone '{zone['name']}' is invalid for this image.")
        zones.append((points, geometry, zone))
    return zones


def _layout_shelf_metadata(layout_id, layout_zones):
    return [
        {
            "id": f"{layout_id}:{zone['id']}",
            "name": zone["name"],
            "displayName": zone["name"],
            "order": index,
        }
        for index, (_, _, zone) in enumerate(layout_zones)
    ]


def _shelf_order(shelf_id, shelves=None):
    if shelves:
        for shelf in shelves:
            if shelf["id"] == shelf_id:
                return (0, int(shelf.get("order", 0)))
    try:
        return (0, int(shelf_id))
    except (TypeError, ValueError):
        return (1, str(shelf_id))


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
        confidence_samples = [
            float(sample["detectionConfidence"])
            for sample in samples
            if sample.get("detectionConfidence") is not None
        ]
        detection_confidence = (
            float(median(confidence_samples))
            if confidence_samples
            else None
        )
        status = _empty_area_status(empty_pct)
        aggregated_shelves.append({
            "id": samples[0].get("id", str(reference_index)),
            "name": samples[0].get("name", f"Shelf {reference_index}"),
            "displayName": samples[0].get("displayName", f"Shelf {reference_index}"),
            "order": samples[0].get("order", reference_index - 1),
            "totalProducts": int(products),
            "gaps": int(gaps),
            "detectionConfidence": detection_confidence,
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


# Every model file the app needs lives in this one folder (see its README.md). Relative
# paths are resolved from the project root; VISSHOP_MODELS_DIR in .env points the backend
# to a copy of the folder placed elsewhere (absolute path).
MODELS_DIR = (os.getenv("VISSHOP_MODELS_DIR") or "").strip() or "computer_vison/3_models"


def _model_path(filename: str) -> str:
    return f"{MODELS_DIR.rstrip('/')}/{filename}"


def _load_yolo_model(*relative_candidates: str, task: str) -> YOLO:
    """Load the first existing model path from a list of project-relative candidates."""
    backend_root = Path(__file__).resolve().parents[1]
    project_root = Path(__file__).resolve().parents[4]

    for candidate in relative_candidates:
        for base in (backend_root, project_root):
            model_path = (base / candidate).resolve()
            if model_path.exists():
                return YOLO(str(model_path), task=task)

    searched_paths = [str((base / candidate).resolve()) for candidate in relative_candidates for base in (backend_root, project_root)]
    raise FileNotFoundError(
        "Unable to locate a YOLO model file. Searched: " + ", ".join(searched_paths)
    )


def _polygonal_components(geometry: BaseGeometry) -> list[Polygon]:
    if geometry.geom_type == "Polygon":
        return [geometry] if not geometry.is_empty and geometry.area > 0 else []
    return [
        component
        for child in getattr(geometry, "geoms", ())
        for component in _polygonal_components(child)
    ]


def _valid_polygonal_geometry(points, description: str):
    coordinates = np.asarray(points, dtype=np.float64)
    if coordinates.ndim != 2 or coordinates.shape[1] != 2 or len(coordinates) < 3:
        raise RuntimeError(f"{description} has an invalid segmentation polygon.")
    if not np.isfinite(coordinates).all():
        raise RuntimeError(f"{description} has an invalid segmentation polygon.")

    geometry = Polygon(coordinates)
    if not geometry.is_valid:
        geometry = make_valid(geometry)
    components = _polygonal_components(geometry)
    if not components:
        raise RuntimeError(f"{description} has an invalid segmentation polygon.")
    return unary_union(components)


# Default empty-space model (RF-DETR-Seg-Medium, Roboflow version 11-1-5).
EMPTY_MODEL_ID = "crab-ceebx/empty_11-1-5-rfdetr-seg-medium-t1"
EMPTY_DEPLOY_CONFIDENCE = 0.5
# Gaps smaller than this share of the image are ignored. 0.0005 (was 0.002, which dropped
# 30 % of the annotated gaps): F1 71 % -> 80 % on the v7 clean test set, alert rates unchanged.
EMPTY_MIN_AREA_RATIO = 0.0005
# Two detections whose polygons overlap more than this are the same gap.
EMPTY_DUPLICATE_IOU = 0.7

# Default empty-space detector: YOLO11s-seg trained locally on dataset v7
# (computer_vison/empty_space/training_v3, metrics in the .json next to the weights).
# EMPTY_DETECTOR=roboflow switches back to the Roboflow RF-DETR model above
# (EMPTY_MODEL_ID, run as set by ROBOFLOW_EMPTY_BACKEND).
EMPTY_DETECTORS = {"yolo", "roboflow"}
EMPTY_YOLO_MODEL_PATH = _model_path("empty_yolo11s-seg_640_v7.pt")
EMPTY_YOLO_IMGSZ = 640
# Each separate piece of a YOLO mask becomes its own gap, drawn with at most this many
# vertices (straight edges; no accuracy loss on the v7 test set at 12 points).
EMPTY_MAX_POLYGON_POINTS = 12
# Pieces smaller than this share of the image are mask noise, not gaps.
EMPTY_YOLO_MIN_PIECE_RATIO = 0.0002


class EmptyDetection(NamedTuple):
    """One empty-space detection: one display polygon, one measurement geometry."""

    points: list
    geometry: BaseGeometry
    confidence: float
    mask_status: str  # "ok" | "repaired" | "bbox_fallback"


def _empty_model_id() -> str:
    model_id = (os.getenv("ROBOFLOW_EMPTY_MODEL_ID") or EMPTY_MODEL_ID).strip()
    if not model_id:
        raise RuntimeError("ROBOFLOW_EMPTY_MODEL_ID must not be empty.")
    if model_id != EMPTY_MODEL_ID:
        _warn_non_reference_empty_model(model_id)
    return model_id


@lru_cache(maxsize=4)
def _warn_non_reference_empty_model(model_id: str) -> None:
    logger.warning(
        "ROBOFLOW_EMPTY_MODEL_ID=%s overrides the reference empty-space model %s.",
        model_id,
        EMPTY_MODEL_ID,
    )


def _empty_detector() -> str:
    """Which empty-space model runs: the local YOLO-seg (default) or the Roboflow RF-DETR."""
    detector = (os.getenv("EMPTY_DETECTOR") or "yolo").strip().lower()
    if detector not in EMPTY_DETECTORS:
        raise RuntimeError("EMPTY_DETECTOR must be 'yolo' or 'roboflow'.")
    return detector


@lru_cache(maxsize=1)
def _get_empty_yolo_model() -> YOLO:
    return _load_yolo_model(EMPTY_YOLO_MODEL_PATH, task="segment")


def _limit_polygon_points(contour, max_points: int = EMPTY_MAX_POLYGON_POINTS):
    """Douglas-Peucker with a growing tolerance until the contour has <= max_points vertices."""
    perimeter = cv2.arcLength(contour, True)
    approx = contour
    for factor in np.geomspace(0.002, 0.08, 30):
        approx = cv2.approxPolyDP(contour, factor * perimeter, True)
        if len(approx) <= max_points:
            break
    if len(approx) < 3:  # very thin piece: keep its rotated rectangle
        approx = cv2.boxPoints(cv2.minAreaRect(contour))
    return np.asarray(approx, dtype=np.float64).reshape(-1, 2)


def _empty_predictions_yolo(image, confidence: float) -> list:
    """Run the local YOLO-seg model and return predictions in the Roboflow format.

    Each separate piece of a mask becomes one prediction (one gap) with at most
    EMPTY_MAX_POLYGON_POINTS vertices; a detection without a usable mask keeps its
    box. Same shape as the Roboflow response (center x/y, width, height,
    confidence, points), so the same filtering, bbox fallback and deduplication apply.
    """
    result = _get_empty_yolo_model().predict(
        image,
        conf=confidence,
        imgsz=EMPTY_YOLO_IMGSZ,
        retina_masks=True,  # masks at the image resolution
        max_det=300,
        verbose=False,
    )[0]
    boxes = result.boxes
    if boxes is None or len(boxes) == 0:
        return []
    masks = (
        result.masks.data.cpu().numpy() > 0.5
        if result.masks is not None
        else [None] * len(boxes)
    )
    min_piece_area = EMPTY_YOLO_MIN_PIECE_RATIO * image.shape[0] * image.shape[1]
    predictions = []
    for (x, y, width, height), score, mask in zip(boxes.xywh.tolist(), boxes.conf.tolist(), masks):
        contours = []
        if mask is not None:
            contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        pieces = [c for c in contours if cv2.contourArea(c) >= min_piece_area]
        if not pieces:  # no usable mask: keep the box (reported as bbox_fallback downstream)
            predictions.append({
                "x": float(x), "y": float(y), "width": float(width), "height": float(height),
                "confidence": float(score), "class": "empty", "points": [],
            })
            continue
        for contour in pieces:
            polygon = _limit_polygon_points(contour)
            x_min, y_min = polygon.min(axis=0)
            x_max, y_max = polygon.max(axis=0)
            predictions.append({
                "x": float((x_min + x_max) / 2),
                "y": float((y_min + y_max) / 2),
                "width": float(x_max - x_min),
                "height": float(y_max - y_min),
                "confidence": float(score),
                "class": "empty",
                "points": [{"x": float(px), "y": float(py)} for px, py in polygon],
            })
    return predictions


def _empty_backend() -> str:
    """How the Roboflow empty-space model runs (EMPTY_DETECTOR=roboflow only).

    - local:  `inference` package inside this process (weights from MODEL_CACHE_DIR);
    - server: a Roboflow Inference Server (Docker, default http://localhost:9001);
    - http:   the Roboflow hosted API (ROBOFLOW_API_URL, default detect.roboflow.com);
    - auto:   local if `inference` is installed, else server if
              ROBOFLOW_INFERENCE_SERVER_URL is set, else http.
    """
    backend = (os.getenv("ROBOFLOW_EMPTY_BACKEND") or "auto").strip().lower()
    if backend not in {"auto", "local", "server", "http"}:
        raise RuntimeError("ROBOFLOW_EMPTY_BACKEND must be 'auto', 'local', 'server' or 'http'.")
    return backend


def _inference_server_url() -> str:
    return (os.getenv("ROBOFLOW_INFERENCE_SERVER_URL") or "").strip().rstrip("/")


def _empty_min_area_ratio() -> float:
    try:
        return max(0.0, float(os.getenv("EMPTY_MIN_AREA_RATIO", EMPTY_MIN_AREA_RATIO)))
    except ValueError:
        return EMPTY_MIN_AREA_RATIO


@lru_cache(maxsize=2)
def _get_local_empty_model(model_id: str):
    """Load the RF-DETR model with `inference` (weights come from MODEL_CACHE_DIR)."""
    for flag in ("CORE_MODEL_SAM_ENABLED", "CORE_MODEL_SAM3_ENABLED", "CORE_MODEL_GAZE_ENABLED"):
        os.environ.setdefault(flag, "False")
    try:
        from inference import get_model
    except ImportError as exc:
        raise ImportError(
            "The 'inference' package is required for local empty-space inference."
        ) from exc
    # The key is only needed to download weights that are not cached yet.
    api_key = (os.getenv("ROBOFLOW_API_KEY") or "").strip() or None
    return get_model(model_id=model_id, api_key=api_key)


def _empty_predictions_local(image, confidence: float, model_id: str) -> list:
    result = _get_local_empty_model(model_id).infer(image, confidence=confidence)
    if isinstance(result, list):
        result = result[0]
    if hasattr(result, "model_dump"):
        result = result.model_dump(exclude_none=True, by_alias=True)
    return result.get("predictions") if isinstance(result, dict) else None


def _empty_bbox_geometry(prediction):
    """Bounding box of a Roboflow prediction (center x/y, width, height), or None."""
    try:
        x, y = float(prediction["x"]), float(prediction["y"])
        width, height = float(prediction["width"]), float(prediction["height"])
    except (KeyError, TypeError, ValueError):
        return None
    if not all(np.isfinite([x, y, width, height])) or width <= 0 or height <= 0:
        return None
    return box(x - width / 2, y - height / 2, x + width / 2, y + height / 2)


def _empty_mask_geometry(points):
    """Return (geometry, status, reason) for a Roboflow polygon; geometry is None if unusable."""
    if not isinstance(points, list) or len(points) < 3:
        return None, None, "missing or degenerate segmentation polygon"
    try:
        coordinates = np.asarray(
            [(float(point["x"]), float(point["y"])) for point in points],
            dtype=np.float64,
        )
    except (KeyError, TypeError, ValueError):
        return None, None, "malformed polygon coordinates"
    if not np.isfinite(coordinates).all():
        return None, None, "non-finite polygon coordinates"

    polygon = Polygon(coordinates)
    status = "ok"
    if not polygon.is_valid:
        polygon = make_valid(polygon)
        status = "repaired"
    components = _polygonal_components(polygon)
    if not components:
        return None, None, "polygon has no area"
    return unary_union(components), status, None


def _display_points(points, geometry, image_shape):
    """Lightly simplify a mask contour for display (about one model-mask pixel).

    A repaired contour is simplified only when the repair gave a single polygon;
    otherwise the original ring is kept as is (never split into several parts).
    """
    if geometry.geom_type == "Polygon":
        polygon = geometry
    else:
        polygon = Polygon([(float(point["x"]), float(point["y"])) for point in points])
        if not polygon.is_valid:
            return points
    tolerance = max(image_shape[0], image_shape[1]) / 432.0
    simplified = polygon.simplify(tolerance, preserve_topology=True)
    if (
        simplified.geom_type != "Polygon"
        or simplified.is_empty
        or len(simplified.exterior.coords) < 4
        or abs(simplified.area - geometry.area) > 0.05 * geometry.area
    ):
        return points
    return [{"x": float(x), "y": float(y)} for x, y in simplified.exterior.coords[:-1]]


def _empty_detections_from_predictions(predictions, confidence: float, image_shape):
    """Turn raw Roboflow predictions into one clean polygon per empty-space detection.

    - predictions below `confidence` are ignored;
    - a confident prediction whose mask is missing or unusable is kept with its
      bounding box (mask_status="bbox_fallback") and reported, never dropped silently;
    - detections smaller than the minimum area ratio are removed;
    - duplicates (polygon IoU >= EMPTY_DUPLICATE_IOU) keep only the most confident one.
    """
    if not isinstance(predictions, list):
        logger.error("Roboflow empty-space response did not contain a predictions list.")
        raise RuntimeError("Roboflow returned an invalid empty-space response.")

    image_area = float(image_shape[0] * image_shape[1])
    min_area = _empty_min_area_ratio() * image_area
    report = {
        "received": len(predictions),
        "below_confidence": 0,
        "small": 0,
        "duplicates": 0,
        "invalid_masks": [],
    }
    candidates = []
    for prediction in predictions:
        if not isinstance(prediction, dict):
            raise RuntimeError("Roboflow returned an invalid empty-space prediction.")
        try:
            prediction_confidence = float(prediction["confidence"])
        except (KeyError, TypeError, ValueError):
            raise RuntimeError("Roboflow returned an invalid empty-space prediction.") from None
        if not np.isfinite(prediction_confidence):
            raise RuntimeError("Roboflow returned an invalid empty-space prediction.")
        if prediction_confidence < confidence:
            report["below_confidence"] += 1
            continue

        points = prediction.get("points")
        geometry, status, reason = _empty_mask_geometry(points)
        if geometry is None:
            geometry = _empty_bbox_geometry(prediction)
            issue = {
                "confidence": round(prediction_confidence, 4),
                "reason": reason,
                "kept_as": "bbox" if geometry is not None else "unusable",
            }
            report["invalid_masks"].append(issue)
            logger.warning(
                "Empty-space detection (confidence %.2f) has an invalid mask (%s); %s.",
                prediction_confidence,
                reason,
                "using its bounding box" if geometry is not None else "no usable box either",
            )
            if geometry is None:
                continue
            status = "bbox_fallback"
            points = [{"x": float(x), "y": float(y)} for x, y in geometry.exterior.coords[:-1]]

        if geometry.area < min_area:
            report["small"] += 1
            continue
        if status in {"ok", "repaired"}:
            points = _display_points(points, geometry, image_shape)
        candidates.append(EmptyDetection(points, geometry, prediction_confidence, status))

    kept: list[EmptyDetection] = []
    for candidate in sorted(candidates, key=lambda detection: detection.confidence, reverse=True):
        duplicate = False
        for existing in kept:
            union = candidate.geometry.union(existing.geometry).area
            if union > 0 and candidate.geometry.intersection(existing.geometry).area / union >= EMPTY_DUPLICATE_IOU:
                duplicate = True
                break
        if duplicate:
            report["duplicates"] += 1
        else:
            kept.append(candidate)
    report["kept"] = len(kept)
    return kept, report


def _infer_empty_space(image, confidence: float = EMPTY_DEPLOY_CONFIDENCE):
    """Detect empty spaces with the local YOLO-seg model (default) or the Roboflow RF-DETR.

    Returns (detections, info): one EmptyDetection per gap and a dict that says which
    model/backend ran and what was filtered (low confidence, small, duplicates,
    invalid masks).
    """
    if _empty_detector() == "yolo":
        predictions = _empty_predictions_yolo(image, confidence)
        detections, report = _empty_detections_from_predictions(predictions, confidence, image.shape)
        info = {
            "modelId": Path(EMPTY_YOLO_MODEL_PATH).name,
            "backend": "yolo",
            "confidence": float(confidence),
            "minAreaRatio": _empty_min_area_ratio(),
            **report,
        }
        return detections, info

    model_id = _empty_model_id()
    backend = _empty_backend()
    predictions = None
    used_backend = backend
    if backend in {"auto", "local"}:
        try:
            predictions = _empty_predictions_local(image, confidence, model_id)
            used_backend = "local"
        except ImportError:
            if backend == "local":
                raise RuntimeError(
                    "Local empty-space inference needs the 'inference' package in the backend environment."
                ) from None
            if not _inference_server_url():
                logger.warning(
                    "'inference' is not installed; using the Roboflow hosted API for %s.", model_id
                )
    if predictions is None and (backend == "server" or (backend == "auto" and _inference_server_url())):
        predictions = _empty_predictions_server(image, confidence, model_id)
        used_backend = "server"
    if predictions is None:
        predictions = _empty_predictions_http(image, confidence, model_id)
        used_backend = "http"

    detections, report = _empty_detections_from_predictions(predictions, confidence, image.shape)
    info = {
        "modelId": model_id,
        "backend": used_backend,
        "confidence": float(confidence),
        "minAreaRatio": _empty_min_area_ratio(),
        **report,
    }
    return detections, info


def _empty_predictions_server(image, confidence: float, model_id: str):
    """Call a Roboflow Inference Server (v1 API, same endpoint as inference_sdk.infer).

    Start it with `inference server start` (Docker). The server keeps the model in
    memory, so only the first request loads the weights.
    """
    server_url = _inference_server_url() or "http://localhost:9001"
    encoded, image_data = cv2.imencode(".jpg", image)
    if not encoded:
        raise ValueError("Unable to encode image for empty-space inference.")
    body = {
        "model_id": model_id,
        "image": {"type": "base64", "value": base64.b64encode(image_data.tobytes()).decode("ascii")},
        "confidence": float(confidence),
    }
    api_key = (os.getenv("ROBOFLOW_API_KEY") or "").strip()
    if api_key:
        body["api_key"] = api_key  # only needed to download weights not cached yet

    try:
        response = requests.post(f"{server_url}/infer/instance_segmentation", json=body, timeout=120)
    except requests.Timeout:
        raise RuntimeError(
            f"The local inference server at {server_url} did not answer within 120 seconds."
        ) from None
    except requests.RequestException as exc:
        logger.error("Inference server request failed (%s).", type(exc).__name__)
        raise RuntimeError(
            f"Could not reach the local inference server at {server_url}. "
            "Start it (inference server start) or change ROBOFLOW_EMPTY_BACKEND."
        ) from None
    if not response.ok:
        logger.error("Inference server returned HTTP %s.", response.status_code)
        raise RuntimeError(f"The local inference server returned HTTP {response.status_code}.")
    try:
        payload = response.json()
    except ValueError:
        raise RuntimeError("The local inference server returned an invalid response.") from None
    if isinstance(payload, list):
        payload = payload[0] if payload else {}
    return payload.get("predictions") if isinstance(payload, dict) else None


def _empty_predictions_http(image, confidence: float, model_id: str):
    """Call the Roboflow hosted API; returns the raw predictions list."""
    api_key = (os.getenv("ROBOFLOW_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("ROBOFLOW_API_KEY must be configured to detect empty spaces.")

    api_url = (os.getenv("ROBOFLOW_API_URL") or "https://detect.roboflow.com").rstrip("/")
    encoded, image_data = cv2.imencode(".jpg", image)
    if not encoded:
        raise ValueError("Unable to encode image for Roboflow inference.")

    try:
        response = requests.post(
            f"{api_url}/{model_id}",
            params={
                "api_key": api_key,
                "confidence": round(float(confidence) * 100),
            },
            files={"file": ("image.jpg", image_data.tobytes(), "image/jpeg")},
            timeout=30,
        )
    except requests.RequestException as exc:
        logger.error("Roboflow empty-space request failed (%s).", type(exc).__name__)
        if isinstance(exc, requests.Timeout):
            message = (
                "Roboflow empty-space inference timed out after 30 seconds. "
                "Check the connection and try again."
            )
        elif isinstance(exc, requests.exceptions.SSLError):
            message = (
                "Roboflow empty-space inference failed during TLS verification. "
                "Check the system certificates or HTTPS proxy."
            )
        elif isinstance(exc, requests.exceptions.ProxyError):
            message = (
                "Roboflow empty-space inference could not use the configured proxy. "
                "Check the proxy settings."
            )
        elif isinstance(exc, requests.ConnectionError):
            message = (
                "Could not connect to Roboflow for empty-space inference. "
                "Check internet access, DNS, firewall, or proxy settings."
            )
        else:
            message = (
                f"Roboflow empty-space inference request failed "
                f"({type(exc).__name__})."
            )
        raise RuntimeError(message) from None

    if not response.ok:
        logger.error("Roboflow empty-space request returned HTTP %s.", response.status_code)
        raise RuntimeError(
            f"Roboflow empty-space inference returned HTTP {response.status_code}."
        )

    try:
        payload = response.json()
    except ValueError:
        logger.error("Roboflow empty-space response was not valid JSON.")
        raise RuntimeError("Roboflow returned an invalid empty-space response.") from None

    return payload.get("predictions") if isinstance(payload, dict) else None


SHELF_MODEL_PATH = _model_path("segment_shelf_rows.pt")


@lru_cache(maxsize=1)
def _get_shelf_model() -> YOLO:
    return _load_yolo_model(SHELF_MODEL_PATH, task="segment")


# Product detector: SKU-110K YOLOv8m (better recall on sparse and dense shelves than
# the older YOLO11n, see audit/MODEL_SELECTION.md). The older model stays as a
# fallback if the SKU weights are missing (weights are not versioned in git).
PRODUCT_MODEL_PATH = _model_path("detect_products_sku110k_yolov8m.pt")
LEGACY_PRODUCT_MODEL_PATH = _model_path("detect_product_empty_space.pt")


@lru_cache(maxsize=1)
def _get_product_model() -> YOLO:
    try:
        return _load_yolo_model(PRODUCT_MODEL_PATH, task="detect")
    except FileNotFoundError:
        logger.warning(
            "SKU-110K product model not found (%s); falling back to %s.",
            PRODUCT_MODEL_PATH,
            LEGACY_PRODUCT_MODEL_PATH,
        )
        return _load_yolo_model(LEGACY_PRODUCT_MODEL_PATH, task="detect")


def _predict_products(image, confidence: float):
    model = _get_product_model()
    names = model.names
    product_classes = [
        int(class_id)
        for class_id, name in (names.items() if isinstance(names, dict) else enumerate(names))
        if str(name).strip().casefold() == "product"
    ]
    if not product_classes:
        raise RuntimeError(
            "The product detection model does not expose a 'product' class."
        )
    return model.predict(
        image,
        conf=confidence,
        classes=product_classes,
    )[0]


def _shelf_polygons_from_result(result) -> list[tuple[np.ndarray, BaseGeometry]]:
    if result.boxes is None or len(result.boxes) == 0:
        return []
    if result.masks is None:
        raise RuntimeError("Shelf row model returned detections without segmentation masks.")

    polygons = []
    for points in result.masks.xy:
        geometry = _valid_polygonal_geometry(points, "Shelf row detection")
        polygons.append((np.asarray(points, dtype=np.float64), geometry))
    return polygons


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


def _analyze_single_frame(
    image,
    request,
    source_url=None,
    persist_alerts=True,
    persist_media=True,
):
    if persist_alerts and not persist_media:
        raise ValueError("Alert persistence requires a saved frame image.")

    output_image = image.copy()
    cfg = _get_cfg()
    layout_id = (request.POST.get("shelf_layout_id") or "").strip()
    layout = None
    if layout_id:
        try:
            layout = ShelfLayout.objects.get(pk=int(layout_id))
        except (ShelfLayout.DoesNotExist, TypeError, ValueError):
            raise ValueError("Selected shelf layout was not found.") from None
    elif source_url:
        source_key = _source_key(source_url)
        if source_key:
            layout = ShelfLayout.objects.filter(source_key=source_key).first()

    if layout:
        layout_zones = _shelf_zones_from_layout(layout, image.shape[1], image.shape[0])
        shelf_polygons = [(points, geometry) for points, geometry, _ in layout_zones]
        shelf_zones = [geometry for _, geometry, _ in layout_zones]
        shelf_metadata = _layout_shelf_metadata(layout.pk, layout_zones)
    else:
        shelf_res = _get_shelf_model().predict(image, conf=float(cfg.shelf_conf))[0]
        shelf_polygons = _shelf_polygons_from_result(shelf_res)
        shelf_zones = _shelf_zones_from_rows(
            shelf_polygons,
            image_width=image.shape[1],
            image_height=image.shape[0],
        )
        shelf_metadata = [
            {
                "id": str(index),
                "name": f"Shelf {index}",
                "displayName": f"Shelf {index}",
                "order": index - 1,
            }
            for index in range(1, len(shelf_zones) + 1)
        ]

    product_res = _predict_products(image, float(cfg.product_conf))
    empty_polygons, empty_info = _infer_empty_space(image, float(cfg.empty_conf))
    shelves_xyxy = np.asarray(
        [zone.bounds for zone in shelf_zones],
        dtype=np.float32,
    ).reshape(-1, 4)
    products_xyxy = product_res.boxes.xyxy.cpu().numpy() if product_res.boxes is not None else np.empty((0, 4))

    shelf_boxes   = shelf_zones
    product_boxes = [box(*p) for p in products_xyxy]

    counts = [0] * len(shelf_boxes)
    empty_pct_per_shelf = [0.0] * len(shelf_boxes)
    empty_gaps_per_shelf = [0] * len(shelf_boxes)
    empty_confidence_per_shelf = [None] * len(shelf_boxes)

    total_products = 0
    total_empty_area = 0
    total_shelf_area = 0

    for i, sbox in enumerate(shelf_boxes):
        x1, y1, x2, y2 = map(int, shelves_xyxy[i])
        (
            counts[i],
            empty_gaps_per_shelf[i],
            empty_area,
            empty_confidence_per_shelf[i],
        ) = _shelf_measurements(
            sbox,
            product_boxes,
            empty_polygons,
        )
        total_products += counts[i]

        shelf_area = sbox.area

        empty_pct = _empty_percent_for_zone(empty_area, sbox)
        empty_pct_per_shelf[i] = float(empty_pct)
        total_empty_area += empty_area
        total_shelf_area += shelf_area

    shelves_out: list[dict] = []
    for idx, (cnt, ep, ng) in enumerate(zip(counts, empty_pct_per_shelf, empty_gaps_per_shelf), start=1):
        shelf_info = shelf_metadata[idx - 1]
        status = _empty_area_status(ep)

        shelves_out.append({
            **shelf_info,
            "totalProducts": int(cnt),
            "gaps": int(ng),
            "detectionConfidence": empty_confidence_per_shelf[idx - 1],
            "emptyPct": float(ep),
            "status": status,
            "box": [float(value) for value in shelves_xyxy[idx - 1]],
        })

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
        "shelfRows": [
            {
                "points": [
                    {"x": float(x), "y": float(y)}
                    for x, y in points
                ],
                "name": (
                    shelf_metadata[index]["displayName"]
                    if layout and index < len(shelf_metadata)
                    else "Shelf row"
                ),
            }
            for index, (points, _) in enumerate(shelf_polygons)
        ],
        "products": [{"x1": float(x1), "y1": float(y1), "x2": float(x2), "y2": float(y2)} for x1, y1, x2, y2 in products_xyxy],
        "emptySpaces": [
            {
                "points": detection.points,
                "confidence": detection.confidence,
                "maskStatus": detection.mask_status,
            }
            for detection in empty_polygons
        ],
        "emptyProductOverlaps": _empty_product_overlaps(empty_polygons, product_boxes),
        "emptyModel": empty_info,
    }

    alert_image = _render_empty_space_overlay(image, empty_polygons)
    out_abs = None
    alert_abs = None
    image_url = None
    if persist_media:
        uid = uuid.uuid4().hex[:8]
        out_name = f"shelf_{uid}_pred.jpg"
        alert_name = f"shelf_{uid}_alert.jpg"
        out_dir = os.path.join(settings.MEDIA_ROOT, "processed")
        os.makedirs(out_dir, exist_ok=True)
        out_abs = os.path.join(out_dir, out_name)
        alert_abs = os.path.join(out_dir, alert_name)
        if not cv2.imwrite(out_abs, output_image):
            raise RuntimeError("Unable to save the processed frame image.")
        if not cv2.imwrite(alert_abs, alert_image):
            raise RuntimeError("Unable to save the alert image with empty-space segmentation.")
        media_path = f"{settings.MEDIA_URL.rstrip('/')}/processed/{out_name}"
        image_url = _media_url(request, media_path)
    alerts_payload: list[dict] = []
    now_iso = datetime.datetime.now().isoformat(timespec="seconds")

    cooldown_skipped = []
    telegram_ok = False
    if persist_alerts:
        cooldown_seconds = int(getattr(cfg, "notification_cooldown_seconds", 90) or 90)
        now = timezone.now()
        pending_shelves = []

        for idx, (cnt, ep, ng) in enumerate(zip(counts, empty_pct_per_shelf, empty_gaps_per_shelf), start=1):
            severity = _section_severity(ep)
            if not severity:
                continue

            shelf_info = shelf_metadata[idx - 1]
            shelf_id = shelf_info["id"]
            latest_alert = Alert.objects.filter(shelf_id=shelf_id).order_by("-created_at").first()
            if not _should_send_notification(
                getattr(latest_alert, "created_at", None),
                now,
                cooldown_seconds,
            ):
                cooldown_skipped.append(shelf_id)
                continue

            msg = _format_section_alert_line(shelf_info["displayName"], ep)
            detection_confidence = empty_confidence_per_shelf[idx - 1]
            alert = Alert.objects.create(
                severity=severity,
                shelf_id=shelf_id,
                shelf_name=shelf_info["displayName"],
                empty_pct=float(ep),
                gaps=int(ng),
                products=int(cnt),
                message=msg,
                image_url=image_url,
                sent_to_telegram=False,  # updated after real send attempt below
            )
            pending_shelves.append({
                "id": alert.pk,
                "severity": severity,
                "shelf_id": shelf_id,
                "shelf_name": shelf_info["displayName"],
                "shelf_order": shelf_info["order"],
                "empty_pct": float(ep),
                "gaps": int(ng),
                "detection_count": int(ng),
                "detection_confidence": detection_confidence,
                "products": int(cnt),
                "message": msg,
                "image_url": image_url,
            })
            alerts_payload.append({
                "id": f"{now_iso}-{idx}",
                "createdAt": now_iso,
                "severity": severity,
                "shelfId": shelf_id,
                "shelfName": shelf_info["displayName"],
                "shelfOrder": shelf_info["order"],
                "emptyPct": float(ep),
                "gaps": int(ng),
                "products": int(cnt),
                "detectionConfidence": empty_confidence_per_shelf[idx - 1],
                "message": msg,
                "imageUrl": image_url,
                "sentToTelegram": False,  # set True only after a real successful send below
                "read": False,
            })

        if cfg.alerts_enabled and pending_shelves:
            location = {
                "aisle_name": layout.aisle_name if layout else "",
                "camera_name": layout.name if layout else "",
            }
            caption = _format_refill_alert_caption(
                getattr(cfg, "store_name", "visshopAI"),
                pending_shelves,
                **location,
            )
            chat_target = _resolve_telegram_chat_id(cfg)
            if not chat_target:
                logger.warning("Telegram skipped: no chat ID (SiteConfig.telegram_chat_id nor TELEGRAM_CHAT_ID)")
            telegram_ok = send_telegram_photo_local(
                alert_abs, caption, chat_id=chat_target
            )
            if not telegram_ok:
                logger.warning("Telegram alert failed (image path); alert kept in DB")

            _, _manager_phone, _ = _get_n8n_config(cfg)
            whatsapp_ok = _send_n8n_whatsapp_webhook({
                "event": "shelf_alert",
                "store_name": getattr(cfg, "store_name", "visshopAI"),
                "manager_phone": _manager_phone,
                "alert_count": len(pending_shelves),
                "shelves": pending_shelves,
                "caption": caption,
                "image_filename": os.path.basename(alert_abs),
                "source_type": (request.POST.get("source_type") or "image").strip().lower(),
                "sent_at": now.isoformat(),
            }, image_path=alert_abs, cfg=cfg)
            if not whatsapp_ok:
                logger.warning("n8n WhatsApp alert failed (image path)")

            # Reflect the real Telegram outcome on both DB rows and API payload.
            if telegram_ok:
                Alert.objects.filter(
                    pk__in=[s["id"] for s in pending_shelves]
                ).update(sent_to_telegram=True)
            for entry in alerts_payload:
                entry["sentToTelegram"] = bool(telegram_ok)
        elif persist_alerts and cooldown_skipped and not pending_shelves:
            logger.info(
                "Telegram suppressed by cooldown (%ss) for shelves %s",
                cooldown_seconds, ",".join(cooldown_skipped),
            )

    result = {
        "image_url": image_url,
        "source_url": source_url,
        "source_type": (request.POST.get("source_type") or "image").strip().lower(),
        "stats": stats,
        "location": {
            "aisle": layout.aisle_name if layout else "",
            "camera": layout.name if layout else "",
        },
        "shelves": shelves_out,
        "detections": detections,
        "alerts": alerts_payload,
        "telegram_sent": bool(telegram_ok),
        "notification_skipped_cooldown": cooldown_skipped,
        "frames_analyzed": 1,
        "_output_path": out_abs,
        "_alert_path": alert_abs,
    }
    if not persist_media:
        result["_annotated_frame"] = alert_image
    return result


@csrf_exempt
def analyze_shelf(request):
    if request.method != "POST":
        return JsonResponse({"detail": "POST required"}, status=405)

    try:
        image, in_abs, source_url = _read_image_from_request(request)
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)

    try:
        result = _analyze_single_frame(image, request, source_url=source_url, persist_alerts=True)
    except Exception as exc:
        logger.exception("Shelf image analysis failed")
        detail = str(exc) if settings.DEBUG else "Analysis failed. Check the backend logs."
        return JsonResponse({"detail": detail}, status=500)
    finally:
        if in_abs:
            try:
                os.remove(in_abs)
            except FileNotFoundError:
                pass
            except OSError:
                logger.warning("Could not remove uploaded image %s", in_abs, exc_info=True)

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
    annotated_video_path = None
    annotated_video_url = None
    video_fps = None
    video_writer = None
    last_frame_result = None
    last_annotated_frame = None
    preview_path = None
    analysis_failed = False
    try:
        timestamp_ms = request.POST.get("timestamp_ms")
        if timestamp_ms and not complete_video:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0, float(timestamp_ms)))
        if complete_video:
            video_fps = cap.get(cv2.CAP_PROP_FPS)
            if not math.isfinite(video_fps) or video_fps <= 0:
                video_fps = 30.0
            while True:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break

                height, width = frame.shape[:2]
                if video_writer is None:
                    output_dir = os.path.join(settings.MEDIA_ROOT, "processed")
                    os.makedirs(output_dir, exist_ok=True)
                    for codec, extension in (("VP80", "webm"), ("avc1", "mp4")):
                        candidate_name = f"video_{uuid.uuid4().hex}_annotated.{extension}"
                        candidate_path = os.path.join(output_dir, candidate_name)
                        candidate = cv2.VideoWriter(
                            candidate_path,
                            cv2.VideoWriter_fourcc(*codec),
                            video_fps,
                            (width, height),
                        )
                        if candidate.isOpened():
                            video_writer = candidate
                            annotated_video_path = candidate_path
                            video_name = candidate_name
                            break
                        candidate.release()
                        if os.path.exists(candidate_path):
                            os.remove(candidate_path)
                    if video_writer is None:
                        raise RuntimeError("Unable to create a browser-compatible annotated video.")

                result = _analyze_single_frame(
                    frame,
                    request,
                    source_url=source_url,
                    persist_alerts=False,
                    persist_media=False,
                )
                annotated_frame = result.pop("_annotated_frame")
                if annotated_frame.shape[:2] != (height, width):
                    annotated_frame = cv2.resize(annotated_frame, (width, height))
                video_writer.write(annotated_frame)
                last_frame_result = result
                last_annotated_frame = annotated_frame
                result_for_aggregation = {
                    key: value for key, value in result.items() if key != "detections"
                }
                analyzed_results.append(result_for_aggregation)
                latest_result = result_for_aggregation
                analyzed += 1

            if video_writer is not None:
                video_writer.release()
                video_writer = None
                preview_name = f"shelf_{uuid.uuid4().hex[:8]}_pred.jpg"
                preview_path = os.path.join(output_dir, preview_name)
                if last_annotated_frame is None or not cv2.imwrite(
                    preview_path, last_annotated_frame
                ):
                    raise RuntimeError("Unable to save the final annotated video frame.")
                media_path = f"{settings.MEDIA_URL.rstrip('/')}/processed/{video_name}"
                annotated_video_url = _media_url(request, media_path)
        else:
            for _ in range(max_frames):
                ok, frame = cap.read()
                if not ok or frame is None:
                    break

                latest_result = _analyze_single_frame(frame, request, source_url=source_url, persist_alerts=False)
                analyzed_results.append(latest_result)
                analyzed += 1
    except Exception as exc:
        analysis_failed = True
        logger.exception("Live stream analysis failed")
        detail = str(exc) if settings.DEBUG else "Analysis failed. Check the backend logs."
        return JsonResponse({"detail": detail}, status=500)
    finally:
        if video_writer is not None:
            video_writer.release()
        cap.release()
        if temp_path:
            os.remove(temp_path)
        if analysis_failed:
            for path in (annotated_video_path, preview_path):
                if path and os.path.exists(path):
                    try:
                        os.remove(path)
                    except OSError:
                        logger.warning("Could not remove incomplete video output %s", path, exc_info=True)

    cfg = _get_cfg()
    if analyzed_results:
        if complete_video or len(analyzed_results) > 1:
            try:
                latest_result = _aggregate_video_result(analyzed_results, cfg) or latest_result
            except Exception:
                logger.exception("Video aggregation failed; using last frame")
        else:
            latest_result = analyzed_results[-1]

    if latest_result is None:
        return JsonResponse({"detail": "unable to read frame from stream"}, status=400)

    if complete_video and last_frame_result is not None:
        media_path = f"{settings.MEDIA_URL.rstrip('/')}/processed/{os.path.basename(preview_path)}"
        latest_result["detections"] = last_frame_result["detections"]
        latest_result["image_url"] = _media_url(request, media_path)
        latest_result["_output_path"] = preview_path
        latest_result["_alert_path"] = preview_path
        latest_result["annotated_video_url"] = annotated_video_url
        latest_result["video_fps"] = video_fps
        latest_result["video_duration_seconds"] = analyzed / video_fps

    # Single summary notification for both live-sampled and complete-video modes
    if True:
        # Aggregate shelf alerts from all frames to avoid spam
        alert_frames = [latest_result] if _notification_shelves(
            latest_result.get("shelves", [])
        ) else []

        notified = 0
        telegram_ok_live = False
        cooldown_skipped_live = []
        
        if alert_frames and cfg.alerts_enabled:
            # Collect all shelf alerts across all frames, then dedupe by shelf and cooldown window.
            shelf_alerts = {}  # shelf_id -> list of (status, empty_pct, products)
            for result in alert_frames:
                candidates = _notification_shelves(result["shelves"])
                for shelf in candidates:
                    shelf_id = shelf["id"]
                    if shelf_id not in shelf_alerts:
                        shelf_alerts[shelf_id] = []
                    shelf_alerts[shelf_id].append({
                        "status": shelf["status"],
                        "emptyPct": shelf["emptyPct"],
                        "totalProducts": shelf["totalProducts"],
                        "gaps": shelf.get("gaps", 0),
                        "detectionConfidence": shelf.get("detectionConfidence"),
                        "name": shelf.get("name", shelf.get("displayName", f"Shelf {shelf_id}")),
                        "displayName": shelf.get("displayName", f"Shelf {shelf_id}"),
                        "order": shelf.get("order", 0),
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
                        cooldown_skipped_live.append(str(shelf_id))
                        continue
                    eligible_shelves[shelf_id] = max(alerts, key=lambda x: x["emptyPct"])

                if eligible_shelves:
                    ordered_shelf_ids = sorted(
                        eligible_shelves,
                        key=lambda key: _shelf_order(key, latest_result.get("shelves", [])),
                    )
                    caption = _format_refill_alert_caption(
                        getattr(cfg, "store_name", "visshopAI"),
                        [
                            {
                                "shelf_name": eligible_shelves[shelf_id]["displayName"],
                                "empty_pct": eligible_shelves[shelf_id]["emptyPct"],
                                "detection_count": eligible_shelves[shelf_id]["gaps"],
                                "detection_confidence": eligible_shelves[shelf_id]["detectionConfidence"],
                            }
                            for shelf_id in ordered_shelf_ids
                        ],
                        sent_at=now,
                        aisle_name=latest_result.get("location", {}).get("aisle", ""),
                        camera_name=latest_result.get("location", {}).get("camera", ""),
                    )
                    created_ids = []
                    for shelf_id in ordered_shelf_ids:
                        worst = eligible_shelves[shelf_id]
                        severity = _section_severity(worst["emptyPct"])
                        row = Alert.objects.create(
                            severity=severity,
                            shelf_id=str(shelf_id),
                            shelf_name=worst["displayName"],
                            empty_pct=float(worst["emptyPct"]),
                            gaps=int(worst["gaps"]),
                            products=int(worst["totalProducts"]),
                            message=_format_section_alert_line(
                                worst["displayName"],
                                worst["emptyPct"],
                            ),
                            image_url=alert_frames[0]["image_url"],
                            sent_to_telegram=False,
                        )
                        created_ids.append(row.pk)

                    telegram_ok = send_telegram_photo_local(
                        alert_frames[0]["_alert_path"], caption,
                        chat_id=_resolve_telegram_chat_id(cfg),
                    )
                    telegram_ok_live = bool(telegram_ok)
                    if telegram_ok:
                        notified = 1
                        Alert.objects.filter(pk__in=created_ids).update(sent_to_telegram=True)
                    else:
                        logger.warning("Telegram alert failed (video path)")

                    _, _manager_phone, _ = _get_n8n_config(cfg)
                    whatsapp_ok = _send_n8n_whatsapp_webhook({
                        "event": "shelf_alert_summary",
                        "store_name": getattr(cfg, "store_name", "visshopAI"),
                        "manager_phone": _manager_phone,
                        "alert_count": len(eligible_shelves),
                        "image_url": alert_frames[0]["image_url"],
                        "shelves": [{
                            "shelf_id": str(shelf_id),
                            "severity": _section_severity(eligible_shelves[shelf_id]["emptyPct"]),
                            "empty_pct": eligible_shelves[shelf_id]["emptyPct"],
                            "total_products": eligible_shelves[shelf_id]["totalProducts"],
                            "detection_confidence": eligible_shelves[shelf_id]["detectionConfidence"],
                            "shelf_name": eligible_shelves[shelf_id]["displayName"],
                        } for shelf_id in sorted(
                            eligible_shelves,
                            key=lambda key: _shelf_order(key, latest_result.get("shelves", [])),
                        )],
                        "caption": caption,
                        "image_filename": os.path.basename(alert_frames[0]["_alert_path"]),
                        "source_type": (request.POST.get("source_type") or "video").strip().lower(),
                        "sent_at": now.isoformat(),
                    }, image_path=alert_frames[0]["_alert_path"], cfg=cfg)
                    if not whatsapp_ok:
                        logger.warning("n8n WhatsApp alert failed (video path)")
                elif cooldown_skipped_live:
                    logger.info(
                        "Telegram (video) suppressed by cooldown (%ss) for shelves %s",
                        cooldown_seconds, ",".join(cooldown_skipped_live),
                    )

        analyzed = len(analyzed_results) if analyzed_results else analyzed

    response_result = {
        key: value
        for key, value in latest_result.items()
        if key not in {"_output_path", "_alert_path", "_annotated_frame"}
    }
    return JsonResponse({
        **response_result,
        "live": True,
        "frames_analyzed": analyzed,
        "source_url": source_url,
        "telegram_frames_sent": notified,
        "telegram_sent": bool(telegram_ok_live),
        "notification_skipped_cooldown": cooldown_skipped_live,
    })
