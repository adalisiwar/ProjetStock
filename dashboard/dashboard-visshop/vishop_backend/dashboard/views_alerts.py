# dashboard/views_alerts.py
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse, HttpResponseNotAllowed
from django.db.models import QuerySet
from django.conf import settings
from .models import Alert
import json
import os
from pathlib import Path

"""
Module: dashboard.views_alerts
Purpose: Minimal JSON endpoints for listing and managing alert records.
Notes:
- Backward compatibility is preserved for legacy frontend field names.
"""


def _serialize_alert(a: Alert) -> dict:
    """Serialize an Alert instance with keys compatible across old/new frontends."""
    # Some legacy schemas used `sent_telegram`; prefer `sent_to_telegram` when present.
    sent_flag = getattr(a, "sent_telegram", None)
    if sent_flag is None:
        sent_flag = getattr(a, "sent_to_telegram", False)

    # Legacy schemas may include these numeric fields.
    empty_pct = getattr(a, "empty_pct", None)
    gaps = getattr(a, "gaps", None)
    products = getattr(a, "products", None)

    return {
        "id": a.id,
        "createdAt": a.created_at.isoformat(),
        "severity": a.severity,
        "shelfId": a.shelf_id,
        "shelfName": getattr(a, "shelf_name", "") or "",
        "emptyPct": empty_pct,   # May be None in newer schemas
        "gaps": gaps,            # Ditto
        "products": products,    # Ditto
        "message": a.message,
        "imageUrl": a.image_url or "",
        "sentTelegram": bool(sent_flag),
        "read": bool(a.read),
    }


def _delete_processed_images():
    """Remove generated shelf result images while preserving unrelated media."""
    processed_dir = Path(settings.MEDIA_ROOT) / "processed"
    if not processed_dir.exists():
        return 0

    deleted = 0
    for image_path in processed_dir.glob("shelf_*.jpg"):
        try:
            image_path.unlink()
            deleted += 1
        except OSError:
            continue
    return deleted


@csrf_exempt
def alerts_view(request):
    """
    Alerts API:
      GET   /api/alerts/?limit=200        → Return recent alerts (newest first)
      PATCH /api/alerts/                  → Update a single alert (read flag)
          Body: {"id": <int>, "read": true}
      POST  /api/alerts/                  → Bulk actions
          Body: {"action": "mark_all_read"}
              | {"action": "clear"}
              | {"action": "delete_one", "id": <int>}
    """
    if request.method == "GET":
        try:
            limit = int(request.GET.get("limit", "200"))
        except Exception:
            limit = 200
        qs: QuerySet[Alert] = Alert.objects.order_by("-created_at")[: max(1, min(limit, 1000))]
        data = [_serialize_alert(a) for a in qs]
        return JsonResponse(data, safe=False)

    if request.method == "PATCH":
        try:
            body = json.loads(request.body.decode("utf-8"))
            alert_id = int(body["id"])
            a = Alert.objects.get(pk=alert_id)
            if "read" in body:
                a.read = bool(body["read"])
                a.save(update_fields=["read"])
            return JsonResponse({"ok": True})
        except Exception:
            return JsonResponse({"detail": "bad request"}, status=400)

    if request.method == "DELETE":
        Alert.objects.all().delete()
        deleted_images = _delete_processed_images()
        return JsonResponse({"ok": True, "deleted_images": deleted_images})

    if request.method == "POST":
        try:
            body = json.loads(request.body.decode("utf-8"))
            action = body.get("action")

            if action == "mark_all_read":
                Alert.objects.filter(read=False).update(read=True)
                return JsonResponse({"ok": True})

            if action == "clear":
                Alert.objects.all().delete()
                deleted_images = _delete_processed_images()
                return JsonResponse({"ok": True, "deleted_images": deleted_images})

            if action == "delete_one":
                alert_id = int(body["id"])
                Alert.objects.filter(id=alert_id).delete()
                return JsonResponse({"ok": True})

            return JsonResponse({"detail": "unknown action"}, status=400)
        except Exception:
            return JsonResponse({"detail": "bad request"}, status=400)

    return HttpResponseNotAllowed(["GET", "PATCH", "POST", "DELETE"])
