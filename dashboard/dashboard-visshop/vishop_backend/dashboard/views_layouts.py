import json
import hashlib
import math
import uuid
from urllib.parse import urlsplit, urlunsplit

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from shapely.geometry import Polygon
from shapely.validation import explain_validity

from .models import ShelfLayout


def _source_key(source_url):
    source_url = str(source_url or "").strip()
    if not source_url:
        return ""
    parsed = urlsplit(source_url)
    auth, separator, host = parsed.netloc.rpartition("@")
    normalized_netloc = f"{auth}@{host.lower()}" if separator else parsed.netloc.lower()
    normalized = urlunsplit((
        parsed.scheme.lower(),
        normalized_netloc,
        parsed.path.rstrip("/"),
        parsed.query,
        "",
    ))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _validate_layout(data):
    name = str(data.get("name") or "").strip()
    if not name or len(name) > 100:
        raise ValueError("Layout name is required and must be at most 100 characters.")

    zones = data.get("zones")
    if not isinstance(zones, list) or not zones or len(zones) > 50:
        raise ValueError("A layout must contain between 1 and 50 zones.")

    validated = []
    seen_ids = set()
    for zone in zones:
        if not isinstance(zone, dict):
            raise ValueError("Each zone must be an object.")
        zone_id = str(zone.get("id") or "").strip()
        if not zone_id:
            zone_id = uuid.uuid4().hex
        if len(zone_id) > 64 or zone_id in seen_ids:
            raise ValueError("Zone IDs must be unique and at most 64 characters.")
        seen_ids.add(zone_id)

        zone_name = str(zone.get("name") or "").strip()
        if not zone_name or len(zone_name) > 100:
            raise ValueError("Each zone needs a category name of at most 100 characters.")

        points = zone.get("points")
        if not isinstance(points, list) or not 3 <= len(points) <= 500:
            raise ValueError("Each zone must contain between 3 and 500 polygon points.")

        normalized_points = []
        for point in points:
            if not isinstance(point, dict):
                raise ValueError("Polygon points must contain x and y values.")
            try:
                x = float(point["x"])
                y = float(point["y"])
            except (KeyError, TypeError, ValueError):
                raise ValueError("Polygon coordinates must be numbers.") from None
            if not math.isfinite(x) or not math.isfinite(y) or not 0 <= x <= 1 or not 0 <= y <= 1:
                raise ValueError("Polygon coordinates must be normalized between 0 and 1.")
            normalized_points.append({"x": x, "y": y})

        polygon = Polygon([(point["x"], point["y"]) for point in normalized_points])
        if polygon.is_empty:
            reason = "the polygon is empty"
        elif not polygon.is_valid:
            reason = explain_validity(polygon)
        elif polygon.area <= 0:
            reason = "the polygon has zero area"
        else:
            reason = None
        if reason:
            raise ValueError(f"Zone '{zone_name}' is invalid: {reason}.")

        validated.append({
            "id": zone_id,
            "name": zone_name,
            "points": normalized_points,
        })

    return name, validated


def _layout_response(layout):
    return {
        "id": layout.pk,
        "name": layout.name,
        "aisle_name": layout.aisle_name,
        "zones": layout.zones,
        "updated_at": layout.updated_at.isoformat(),
    }


@csrf_exempt
def shelf_layouts_view(request):
    if request.method == "GET":
        source_url = request.GET.get("source_url")
        if source_url:
            layout = ShelfLayout.objects.filter(source_key=_source_key(source_url)).first()
            if layout is None:
                return JsonResponse(None, safe=False)
            return JsonResponse(_layout_response(layout))
        return JsonResponse([
            _layout_response(layout)
            for layout in ShelfLayout.objects.all()
        ], safe=False)

    if request.method not in ("POST", "PUT"):
        return JsonResponse({"detail": "GET, POST, or PUT required"}, status=405)

    try:
        data = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"detail": "Invalid JSON."}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({"detail": "The request body must be an object."}, status=400)

    try:
        name, zones = _validate_layout(data)
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)

    layout_id = data.get("id")
    aisle_name = str(data.get("aisle_name") or "").strip()
    if len(aisle_name) > 100:
        return JsonResponse({"detail": "Aisle name must be at most 100 characters."}, status=400)
    source_key = _source_key(data.get("source_url"))
    if source_key:
        matching_layouts = ShelfLayout.objects.filter(source_key=source_key)
        if layout_id is not None:
            matching_layouts = matching_layouts.exclude(pk=layout_id)
        if matching_layouts.exists():
            return JsonResponse({"detail": "A layout is already linked to this camera URL."}, status=409)

    if layout_id is None:
        if request.method == "PUT":
            return JsonResponse({"detail": "Layout ID is required for updates."}, status=400)
        if ShelfLayout.objects.filter(name=name).exists():
            return JsonResponse({"detail": "A layout with this name already exists."}, status=409)
        layout = ShelfLayout.objects.create(
            name=name,
            aisle_name=aisle_name,
            zones=zones,
            source_key=source_key,
        )
    else:
        try:
            layout = ShelfLayout.objects.get(pk=int(layout_id))
        except (ShelfLayout.DoesNotExist, TypeError, ValueError):
            return JsonResponse({"detail": "Layout not found."}, status=404)
        if ShelfLayout.objects.exclude(pk=layout.pk).filter(name=name).exists():
            return JsonResponse({"detail": "A layout with this name already exists."}, status=409)
        layout.name = name
        layout.zones = zones
        update_fields = ["name", "zones", "updated_at"]
        if "aisle_name" in data:
            layout.aisle_name = aisle_name
            update_fields.append("aisle_name")
        if "source_url" in data:
            layout.source_key = source_key
            update_fields.append("source_key")
        layout.save(update_fields=update_fields)

    return JsonResponse(_layout_response(layout), status=201 if layout_id is None else 200)


@csrf_exempt
def shelf_layout_detail_view(request, layout_id):
    if request.method != "DELETE":
        return JsonResponse({"detail": "DELETE required"}, status=405)
    deleted, _ = ShelfLayout.objects.filter(pk=layout_id).delete()
    if not deleted:
        return JsonResponse({"detail": "Layout not found."}, status=404)
    return JsonResponse({"ok": True})
