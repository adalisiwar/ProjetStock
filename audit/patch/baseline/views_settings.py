# dashboard/views_settings.py
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse
from django.utils.timezone import now
from django.conf import settings
import json
import os
import threading
from .models import SiteConfig

def _get_cfg():
    cfg, _ = SiteConfig.objects.get_or_create(singleton_id=1)
    return cfg

def _num(v, default):
    """Parse float; accepts strings like '0,3'. Keeps default on failure/None."""
    try:
        if v is None:
            return default
        if isinstance(v, str):
            v = v.replace(',', '.')
        return float(v)
    except Exception:
        return default

def _int(v, default):
    try:
        if v is None:
            return default
        return int(v)
    except Exception:
        return default

def _bool(v, default):
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.lower() in {"1", "true", "yes", "on"}
    return bool(v)


def _normalize_whatsapp_phone(value):
    """Accept a Tunisian local number and store it in international format."""
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if digits.startswith("216"):
        digits = digits[3:]
    if len(digits) != 8 or not digits.startswith(("2", "4", "5", "7", "9")):
        raise ValueError("WhatsApp manager phone must contain a valid Tunisian 8-digit number")
    return f"+216{digits}"


def _persist_env_value(key, value):
    """Update one environment entry without changing the other secrets."""
    env_path = os.path.join(settings.BASE_DIR, ".env")
    lines = []
    found = False
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as env_file:
            lines = env_file.read().splitlines()

    for index, line in enumerate(lines):
        if line.startswith(f"{key}="):
            lines[index] = f"{key}={value}"
            found = True
            break
    if not found:
        lines.append(f"{key}={value}")

    with open(env_path, "w", encoding="utf-8") as env_file:
        env_file.write("\n".join(lines) + "\n")


def _set_env_value_after_response(key, value):
    """Update the process now and persist after the HTTP response can finish."""
    os.environ[key] = value
    writer = threading.Timer(0.25, _persist_env_value, args=(key, value))
    writer.daemon = True
    writer.start()

@csrf_exempt
def site_config_view(request):
    cfg = _get_cfg()

    if request.method == "GET":
        return JsonResponse({
            "id": cfg.id,
            "singleton_id": cfg.singleton_id,

            # Alerts
            "alerts_enabled": cfg.alerts_enabled,
            "save_alerts": getattr(cfg, "save_alerts", cfg.alerts_enabled),
            "retention_days": getattr(cfg, "retention_days", 0),
            "telegram_chat_id": cfg.telegram_chat_id or "",
            "manager_id": getattr(cfg, "manager_id", "") or "",
            "n8n_webhook_url": getattr(cfg, "n8n_webhook_url", "") or os.getenv("N8N_WEBHOOK_URL", ""),
            "whatsapp_manager_phone": os.getenv("WHATSAPP_MANAGER_PHONE", ""),
            "notification_cooldown_seconds": getattr(cfg, "notification_cooldown_seconds", 90) or 90,

            # Thresholds (floats for percentages)
            "warn_empty_pct": cfg.warn_empty_pct,
            "warn_min_products": cfg.warn_min_products,
            "alert_empty_pct": cfg.alert_empty_pct,
            "alert_min_products": cfg.alert_min_products,

            # Detection confidences
            "empty_conf": cfg.empty_conf,
            "product_conf": cfg.product_conf,
            "shelf_conf": cfg.shelf_conf,

            # Drawing flags (granular + legacy)
            "draw_boxes": cfg.draw_boxes,
            "draw_shelf_boxes": getattr(cfg, "draw_shelf_boxes", True),
            "draw_empty_boxes": getattr(cfg, "draw_empty_boxes", True),

            # General
            "store_name": cfg.store_name,
            "timezone": cfg.timezone,

            "updated_at": now().isoformat(),
        })

    if request.method in ("PUT", "PATCH"):
        try:
            data = json.loads(request.body.decode("utf-8"))
        except Exception:
            return JsonResponse({"detail": "invalid json"}, status=400)

        # Alerts
        cfg.alerts_enabled   = _bool(data.get("alerts_enabled"), cfg.alerts_enabled)
        if "save_alerts" in data and hasattr(cfg, "save_alerts"):
            cfg.save_alerts = _bool(data.get("save_alerts"), getattr(cfg, "save_alerts", True))
        if "retention_days" in data and hasattr(cfg, "retention_days"):
            cfg.retention_days = max(0, _int(data.get("retention_days"), getattr(cfg, "retention_days", 0) or 0))
        cfg.telegram_chat_id = str(data.get("telegram_chat_id", cfg.telegram_chat_id or "") or "").strip()
        cfg.manager_id = data.get("manager_id", getattr(cfg, "manager_id", "") or "")
        if "n8n_webhook_url" in data and hasattr(cfg, "n8n_webhook_url"):
            cfg.n8n_webhook_url = str(data.get("n8n_webhook_url") or "").strip()
        if "whatsapp_manager_phone" in data:
            try:
                normalized_phone = _normalize_whatsapp_phone(data.get("whatsapp_manager_phone"))
                _set_env_value_after_response("WHATSAPP_MANAGER_PHONE", normalized_phone)
            except ValueError as exc:
                return JsonResponse({"detail": str(exc)}, status=400)
        cfg.notification_cooldown_seconds = _int(data.get("notification_cooldown_seconds"), getattr(cfg, "notification_cooldown_seconds", 90) or 90)

        # Thresholds (floats for pct + ints for counts)
        cfg.warn_empty_pct     = _num(data.get("warn_empty_pct"), cfg.warn_empty_pct)
        cfg.warn_min_products  = _int(data.get("warn_min_products"), cfg.warn_min_products)
        cfg.alert_empty_pct    = _num(data.get("alert_empty_pct"), cfg.alert_empty_pct)
        cfg.alert_min_products = _int(data.get("alert_min_products"), cfg.alert_min_products)

        # Detection confidences
        cfg.empty_conf   = _num(data.get("empty_conf"), cfg.empty_conf)
        cfg.product_conf = _num(data.get("product_conf"), cfg.product_conf)
        cfg.shelf_conf   = _num(data.get("shelf_conf"), cfg.shelf_conf)

        # Drawing flags
        cfg.draw_boxes       = _bool(data.get("draw_boxes"), cfg.draw_boxes)
        # new granular flags (present in models after migration)
        if hasattr(cfg, "draw_shelf_boxes"):
            cfg.draw_shelf_boxes = _bool(data.get("draw_shelf_boxes"), getattr(cfg, "draw_shelf_boxes", True))
        if hasattr(cfg, "draw_empty_boxes"):
            cfg.draw_empty_boxes = _bool(data.get("draw_empty_boxes"), getattr(cfg, "draw_empty_boxes", True))

        # General
        cfg.store_name = data.get("store_name", cfg.store_name)
        cfg.timezone   = data.get("timezone", cfg.timezone)

        cfg.save()

        # return full snapshot so frontend can refresh state
        return JsonResponse({
            "ok": True,
            "config": {
                "alerts_enabled": cfg.alerts_enabled,
                "save_alerts": getattr(cfg, "save_alerts", cfg.alerts_enabled),
                "retention_days": getattr(cfg, "retention_days", 0),
                "telegram_chat_id": cfg.telegram_chat_id or "",
                "manager_id": getattr(cfg, "manager_id", "") or "",
                "n8n_webhook_url": getattr(cfg, "n8n_webhook_url", "") or "",
                "whatsapp_manager_phone": os.getenv("WHATSAPP_MANAGER_PHONE", ""),
                "notification_cooldown_seconds": getattr(cfg, "notification_cooldown_seconds", 90) or 90,
                "warn_empty_pct": cfg.warn_empty_pct,
                "warn_min_products": cfg.warn_min_products,
                "alert_empty_pct": cfg.alert_empty_pct,
                "alert_min_products": cfg.alert_min_products,
                "empty_conf": cfg.empty_conf,
                "product_conf": cfg.product_conf,
                "shelf_conf": cfg.shelf_conf,
                "draw_boxes": cfg.draw_boxes,
                "draw_shelf_boxes": getattr(cfg, "draw_shelf_boxes", True),
                "draw_empty_boxes": getattr(cfg, "draw_empty_boxes", True),
                "store_name": cfg.store_name,
                "timezone": cfg.timezone,
                "updated_at": now().isoformat(),
            }
        })

    return JsonResponse({"detail": "method not allowed"}, status=405)
