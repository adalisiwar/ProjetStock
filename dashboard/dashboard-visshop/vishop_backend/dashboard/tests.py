from datetime import datetime, timedelta
import json
import os

from django.test import RequestFactory, TestCase
from django.utils import timezone
from django.conf import settings
from django.test import override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import cv2
import numpy as np
import requests

from dashboard.views import (
    _render_empty_space_overlay,
    _infer_empty_space,
    _predict_products,
    _send_n8n_whatsapp_webhook,
    _shelf_polygons_from_result,
    _should_send_notification,
    analyze_shelf,
    analyze_live_stream,
)
from dashboard.views_settings import _normalize_whatsapp_phone
from dashboard.models import Alert, ShelfLayout, SiteConfig
from dashboard.views_layouts import _source_key
from dashboard.alerts_telegram import _safe_caption
from dashboard.views import (
    _aggregate_video_result,
    _empty_area_status,
    _empty_percent_for_zone,
    _format_percent,
    _format_refill_alert_caption,
    _layout_shelf_metadata,
    _notification_shelves,
    _shelf_measurements,
    _shelf_zones_from_rows,
    _stable_video_result,
)
from shapely.geometry import GeometryCollection, LineString, MultiPolygon, Polygon, box


class NotificationCooldownTests(TestCase):
    def test_should_send_notification_only_after_cooldown(self):
        now = timezone.now()

        self.assertTrue(_should_send_notification(None, now, 60))
        self.assertFalse(_should_send_notification(now - timedelta(seconds=30), now, 60))
        self.assertTrue(_should_send_notification(now - timedelta(seconds=120), now, 60))

    def test_section_alerts_are_not_blocked_by_a_below_threshold_overall_average(self):
        shelves = [
            {"id": "1", "status": "Alert", "emptyPct": 20.0},
            {"id": "2", "status": "Alert", "emptyPct": 54.2},
            {"id": "3", "status": "OK", "emptyPct": 19.4},
        ]

        self.assertEqual(_notification_shelves(shelves), shelves[:2])

    def test_sections_use_a_single_twenty_percent_alert_threshold(self):
        # The threshold is applied to the rounded rate shown in the alert.
        self.assertEqual(_empty_area_status(19.49), "OK")
        self.assertEqual(_empty_area_status(19.5), "Alert")
        self.assertEqual(_empty_area_status(20), "Alert")
        self.assertEqual(_empty_area_status(54.2), "Alert")

    def test_telegram_caption_truncation_does_not_split_html_entities(self):
        escaped = _safe_caption("A&" * 300)

        self.assertLessEqual(len(escaped), 1024)
        self.assertTrue(escaped.endswith("A…"))
        self.assertEqual(escaped.count("&amp;"), 170)


class ShelfLayoutApiTests(TestCase):
    def setUp(self):
        self.zones = [{
            "id": "drinks",
            "name": "Drinks",
            "points": [
                {"x": 0.1, "y": 0.1},
                {"x": 0.9, "y": 0.1},
                {"x": 0.9, "y": 0.9},
                {"x": 0.1, "y": 0.9},
            ],
        }]

    def test_create_and_match_camera_layout_without_returning_source_url(self):
        camera_url = "rtsp://operator:secret@CAMERA.local:554/live/"
        response = self.client.post(
            "/api/shelf-layouts/",
            data=json.dumps({
                "name": "Aisle camera",
                "aisle_name": "Drinks aisle",
                "source_url": camera_url,
                "zones": self.zones,
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["aisle_name"], "Drinks aisle")
        self.assertNotIn(camera_url, response.content.decode())
        self.assertNotIn("source_key", response.json())
        layout = ShelfLayout.objects.get()
        self.assertEqual(len(layout.source_key), 64)
        self.assertNotIn("secret", layout.source_key)

        match = self.client.get(
            "/api/shelf-layouts/?source_url=rtsp%3A%2F%2Foperator%3Asecret%40camera.local%3A554%2Flive"
        )
        self.assertEqual(match.status_code, 200)
        self.assertEqual(match.json()["id"], layout.pk)
        self.assertEqual(match.json()["aisle_name"], "Drinks aisle")

    def test_source_key_normalizes_scheme_host_and_trailing_slash(self):
        self.assertEqual(
            _source_key("RTSP://camera.local:554/live/"),
            _source_key("rtsp://CAMERA.LOCAL:554/live"),
        )
        self.assertNotEqual(
            _source_key("rtsp://Operator:Secret@camera.local/live"),
            _source_key("rtsp://operator:secret@camera.local/live"),
        )

    def test_camera_url_can_only_be_linked_to_one_layout(self):
        camera_url = "rtsp://camera.local/live"
        payload = {
            "source_url": camera_url,
            "zones": self.zones,
        }
        first = self.client.post(
            "/api/shelf-layouts/",
            data=json.dumps({**payload, "name": "First"}),
            content_type="application/json",
        )
        second = self.client.post(
            "/api/shelf-layouts/",
            data=json.dumps({**payload, "name": "Second"}),
            content_type="application/json",
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)

    def test_invalid_polygon_is_rejected(self):
        response = self.client.post(
            "/api/shelf-layouts/",
            data=json.dumps({
                "name": "Invalid",
                "zones": [{
                    **self.zones[0],
                    "points": [
                        {"x": 0, "y": 0},
                        {"x": 1, "y": 1},
                        {"x": 0, "y": 1},
                        {"x": 1, "y": 0},
                    ],
                }],
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Zone 'Drinks' is invalid: Self-intersection", response.json()["detail"])

    def test_named_layout_zones_are_not_mislabeled_as_numbered_shelves(self):
        metadata = _layout_shelf_metadata(
            7,
            [(None, None, {"id": "wine", "name": "Wine"})],
        )

        self.assertEqual(metadata[0]["name"], "Wine")
        self.assertEqual(metadata[0]["displayName"], "Wine")
        self.assertNotIn("Rayon", metadata[0]["displayName"])

    def test_alert_caption_is_compact_and_does_not_repeat_sections(self):
        caption = _format_refill_alert_caption(
            "Visshop",
            [{
                "shelf_name": "Orange drinks",
                "empty_pct": 53.3,
                "detection_count": 1,
                "detection_confidence": 0.8,
            }],
            sent_at=timezone.make_aware(
                datetime(2026, 11, 14, 2, 27),
                timezone.get_default_timezone(),
            ),
            aisle_name="Drinks aisle",
            camera_name="Aisle camera",
        )

        self.assertEqual(
            caption,
            "⚠️ Restock needed\n"
            "Store: Visshop · Aisle: Drinks aisle · Camera: Aisle camera\n"
            "Section Orange drinks: 53% empty\n"
            "Time: 14/11/2026 02:27",
        )
        self.assertEqual(_format_percent(49.5), "50%")
        self.assertEqual(_format_percent(49.49), "49%")
        self.assertNotIn("~", caption)
        self.assertNotIn("model confidence", caption)
        self.assertNotIn("empty space", caption)
        self.assertNotIn("12 products", caption)
        self.assertNotIn("Warning", caption)

    def test_alert_caption_lists_only_six_sections_and_stays_within_telegram_limit(self):
        caption = _format_refill_alert_caption(
            "Visshop",
            [
                {
                    "shelf_name": f"Category {index}",
                    "empty_pct": 25,
                    "detection_count": 1,
                    "detection_confidence": 0.8,
                }
                for index in range(10)
            ],
        )

        self.assertIn("+ 4 more sections", caption)
        self.assertLessEqual(len(caption), 1024)
        self.assertEqual(caption.count("% empty"), 6)

    def test_caption_preserves_action_and_timestamp_with_escaped_user_labels(self):
        caption = _format_refill_alert_caption(
            "&" * 100,
            [{
                "shelf_name": "&" * 100,
                "empty_pct": 35,
                "detection_count": 1,
                "detection_confidence": 0.8,
            }],
            aisle_name="&" * 100,
            camera_name="&" * 100,
        )

        self.assertIn("Restock needed", caption)
        self.assertIn("Time:", caption)
        self.assertLessEqual(len(_safe_caption(caption)), 1024)


def _isolate_empty_model_env(test_case):
    """Ignore a ROBOFLOW_EMPTY_MODEL_ID override coming from the local .env."""
    patcher = patch.dict(os.environ)
    patcher.start()
    test_case.addCleanup(patcher.stop)
    os.environ.pop("ROBOFLOW_EMPTY_MODEL_ID", None)
    os.environ.pop("ROBOFLOW_INFERENCE_SERVER_URL", None)
    os.environ["EMPTY_DETECTOR"] = "roboflow"  # these tests cover the Roboflow path


@patch.dict(os.environ, {"ROBOFLOW_EMPTY_BACKEND": "http"})
class RoboflowEmptySpaceTests(TestCase):
    def setUp(self):
        _isolate_empty_model_env(self)

    @patch.dict(os.environ, {"ROBOFLOW_API_KEY": "test-key"})
    @patch("dashboard.views.requests.post")
    def test_inference_preserves_original_points_and_applies_confidence(self, post):
        response = Mock(ok=True, status_code=200)
        response.json.return_value = {
            "predictions": [
                {
                    "confidence": 0.8,
                    "points": [
                        {"x": 40.123456789, "y": 35.987654321},
                        {"x": 60.123456789, "y": 35.987654321},
                        {"x": 60.123456789, "y": 45.987654321},
                        {"x": 40.123456789, "y": 45.987654321},
                    ],
                },
                {
                    "confidence": 0.2,
                    "points": [
                        {"x": 5, "y": 5},
                        {"x": 15, "y": 5},
                        {"x": 10, "y": 15},
                    ],
                },
            ]
        }
        post.return_value = response

        polygons, info = _infer_empty_space(np.zeros((100, 100, 3), dtype=np.uint8), 0.4)

        self.assertEqual(len(polygons), 1)
        self.assertEqual(
            polygons[0][0],
            [
                {"x": 40.123456789, "y": 35.987654321},
                {"x": 60.123456789, "y": 35.987654321},
                {"x": 60.123456789, "y": 45.987654321},
                {"x": 40.123456789, "y": 45.987654321},
            ],
        )
        self.assertAlmostEqual(polygons[0][1].area, 200)
        self.assertEqual(polygons[0][2], 0.8)
        self.assertEqual(info["backend"], "http")
        self.assertEqual(info["below_confidence"], 1)
        request = post.call_args
        self.assertEqual(
            request.args[0],
            "https://detect.roboflow.com/crab-ceebx/empty_11-1-5-rfdetr-seg-medium-t1",
        )
        self.assertEqual(request.kwargs["params"]["confidence"], 40)
        self.assertEqual(request.kwargs["params"]["api_key"], "test-key")

    @patch.dict(os.environ, {"ROBOFLOW_API_KEY": "test-key"})
    @patch("dashboard.views.requests.post")
    def test_inference_repairs_invalid_geometry_without_changing_original_points(self, post):
        points = [
            {"x": 0, "y": 0},
            {"x": 10, "y": 10},
            {"x": 0, "y": 10},
            {"x": 10, "y": 0},
        ]
        response = Mock(ok=True, status_code=200)
        response.json.return_value = {
            "predictions": [{"confidence": 0.8, "points": points}]
        }
        post.return_value = response

        polygons, _ = _infer_empty_space(np.zeros((100, 100, 3), dtype=np.uint8), 0.4)

        self.assertEqual(polygons[0][0], points)
        self.assertTrue(polygons[0][1].is_valid)
        self.assertAlmostEqual(polygons[0][1].area, 50)
        self.assertEqual(polygons[0].mask_status, "repaired")

    @patch.dict(os.environ, {"ROBOFLOW_API_KEY": "test-key"})
    @patch("dashboard.views.requests.post")
    def test_confident_detection_without_mask_is_kept_as_box_and_reported(self, post):
        response = Mock(ok=True, status_code=200)
        response.json.return_value = {
            "predictions": [
                {"x": 50, "y": 50, "width": 20, "height": 20, "confidence": 0.8}
            ]
        }
        post.return_value = response

        with self.assertLogs("dashboard.views", level="WARNING") as logs:
            polygons, info = _infer_empty_space(np.zeros((100, 100, 3), dtype=np.uint8), 0.4)

        self.assertEqual(len(polygons), 1)
        self.assertEqual(polygons[0].mask_status, "bbox_fallback")
        self.assertEqual(polygons[0].geometry.bounds, (40.0, 40.0, 60.0, 60.0))
        self.assertEqual(len(polygons[0].points), 4)
        self.assertEqual(info["invalid_masks"][0]["kept_as"], "bbox")
        self.assertIn("invalid mask", logs.output[0])

    @patch.dict(os.environ, {"ROBOFLOW_API_KEY": ""})
    def test_inference_requires_api_key(self):
        with self.assertRaisesMessage(RuntimeError, "ROBOFLOW_API_KEY"):
            _infer_empty_space(np.zeros((10, 10, 3), dtype=np.uint8), 0.4)

    @patch.dict(os.environ, {"ROBOFLOW_API_KEY": "test-key"})
    @patch("dashboard.views.requests.post", side_effect=requests.Timeout)
    def test_inference_reports_timeout_without_exposing_request_details(self, _post):
        with self.assertRaisesMessage(RuntimeError, "timed out after 30 seconds"):
            _infer_empty_space(np.zeros((10, 10, 3), dtype=np.uint8), 0.4)

    @patch.dict(os.environ, {"ROBOFLOW_API_KEY": "test-key"})
    @patch("dashboard.views.requests.post", side_effect=requests.ConnectionError)
    def test_inference_reports_connection_failure(self, _post):
        with self.assertRaisesMessage(RuntimeError, "Could not connect to Roboflow"):
            _infer_empty_space(np.zeros((10, 10, 3), dtype=np.uint8), 0.4)

    @override_settings(DEBUG=True)
    @patch("dashboard.views._analyze_single_frame", side_effect=RuntimeError("Roboflow returned HTTP 401."))
    @patch("dashboard.views._read_image_from_request", return_value=(np.zeros((10, 10, 3)), None, None))
    def test_analysis_endpoint_returns_actionable_error(self, _read_image, _analyze):
        response = analyze_shelf(RequestFactory().post("/api/analyse/"))

        self.assertEqual(response.status_code, 500)
        self.assertEqual(json.loads(response.content), {"detail": "Roboflow returned HTTP 401."})


class DashboardDetectionModelTests(TestCase):
    def test_default_shelf_confidence_is_lowered_to_point_one(self):
        shelf_conf = SiteConfig._meta.get_field("shelf_conf")
        self.assertEqual(shelf_conf.default, 0.1)

    @patch("dashboard.views._get_product_model")
    def test_product_inference_selects_only_product_class(self, get_model):
        model = Mock()
        model.names = {0: "empty", 1: "product"}
        model.predict.return_value = ["product result"]
        get_model.return_value = model
        image = np.zeros((20, 20, 3), dtype=np.uint8)

        result = _predict_products(image, 0.35)

        self.assertEqual(result, "product result")
        model.predict.assert_called_once_with(image, conf=0.35, classes=[1])

    @patch("dashboard.views._load_yolo_model")
    def test_product_model_is_sku110k_yolov8m(self, load_model):
        from dashboard import views as dashboard_views
        dashboard_views._get_product_model.cache_clear()
        self.addCleanup(dashboard_views._get_product_model.cache_clear)

        dashboard_views._get_product_model()

        load_model.assert_called_once_with(
            r"computer_vison\product\sku110k_yolov8m_final\weights\best.pt", task="detect"
        )

    @patch("dashboard.views._load_yolo_model")
    def test_product_model_falls_back_to_legacy_checkpoint_with_warning(self, load_model):
        from dashboard import views as dashboard_views
        dashboard_views._get_product_model.cache_clear()
        self.addCleanup(dashboard_views._get_product_model.cache_clear)
        load_model.side_effect = [FileNotFoundError("missing"), "legacy model"]

        with self.assertLogs("dashboard.views", level="WARNING"):
            model = dashboard_views._get_product_model()

        self.assertEqual(model, "legacy model")
        self.assertEqual(
            load_model.call_args.args[0], r"computer_vison\3_models\detect_product_empty_space.pt"
        )

    @patch("dashboard.views._get_product_model")
    def test_product_inference_selects_the_single_sku110k_product_class(self, get_model):
        model = Mock()
        model.names = {0: "product"}
        model.predict.return_value = ["product result"]
        get_model.return_value = model
        image = np.zeros((20, 20, 3), dtype=np.uint8)

        _predict_products(image, 0.25)

        model.predict.assert_called_once_with(image, conf=0.25, classes=[0])

    @patch("dashboard.views._get_product_model")
    def test_product_inference_fails_if_checkpoint_has_no_product_class(self, get_model):
        model = Mock()
        model.names = {0: "empty"}
        get_model.return_value = model

        with self.assertRaisesMessage(RuntimeError, "does not expose a 'product' class"):
            _predict_products(np.zeros((20, 20, 3), dtype=np.uint8), 0.25)
        model.predict.assert_not_called()

    def test_shelf_segmentation_outputs_row_geometry_and_original_contour(self):
        points = np.array([[0.25, 0.5], [20.75, 0.5], [20.75, 10.25], [0.25, 10.25]])
        result = Mock()
        result.boxes = [Mock()]
        result.masks.xy = [points]

        rows = _shelf_polygons_from_result(result)

        self.assertEqual(len(rows), 1)
        np.testing.assert_array_equal(rows[0][0], points)
        self.assertAlmostEqual(rows[0][1].area, 199.875)

    @patch(
        "dashboard.views.make_valid",
        return_value=GeometryCollection([
            MultiPolygon([Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])]),
            LineString([(0, 0), (10, 10)]),
        ]),
    )
    def test_shelf_segmentation_accepts_nested_polygon_parts_from_repair(self, _make_valid):
        points = np.array([[0, 0], [10, 10], [0, 10], [10, 0]])
        result = Mock()
        result.boxes = [Mock()]
        result.masks.xy = [points]

        rows = _shelf_polygons_from_result(result)

        self.assertEqual(len(rows), 1)
        np.testing.assert_array_equal(rows[0][0], points)
        self.assertEqual(rows[0][1].area, 100)

    def test_shelf_segmentation_with_detections_but_without_masks_is_an_error(self):
        result = Mock()
        result.boxes = [Mock()]
        result.masks = None

        with self.assertRaisesMessage(RuntimeError, "without segmentation masks"):
            _shelf_polygons_from_result(result)


class N8nWebhookTests(TestCase):
    @patch.dict(os.environ, {
        "N8N_WEBHOOK_URL": "http://localhost:5678/webhook/whatsapp-alert",
        "WHATSAPP_MANAGER_PHONE": "+21600000000",
    })
    @patch("dashboard.views.logger.error")
    @patch("dashboard.views.requests.post", side_effect=requests.ConnectionError("connection refused"))
    def test_unavailable_n8n_does_not_fail_analysis_or_log_traceback(self, post, log_error):
        sent = _send_n8n_whatsapp_webhook({"event": "shelf_alert"})

        self.assertFalse(sent)
        post.assert_called_once()
        log_error.assert_called_once()
        self.assertIn("ConnectionError", log_error.call_args.args[1])


class WhatsAppPhoneTests(TestCase):
    def test_normalizes_local_tunisian_number(self):
        self.assertEqual(_normalize_whatsapp_phone("42 101 426"), "+21642101426")
        self.assertEqual(_normalize_whatsapp_phone("+21642101426"), "+21642101426")

    def test_rejects_invalid_phone(self):
        with self.assertRaises(ValueError):
            _normalize_whatsapp_phone("1234")


class ShelfMeasurementTests(TestCase):
    def test_alert_image_renders_empty_space_polygons_without_changing_source(self):
        source = np.zeros((40, 40, 3), dtype=np.uint8)
        points = [
            {"x": 10.0, "y": 10.0},
            {"x": 30.0, "y": 10.0},
            {"x": 30.0, "y": 30.0},
            {"x": 10.0, "y": 30.0},
        ]

        alert_image = _render_empty_space_overlay(
            source,
            [(points, Polygon([(10, 10), (30, 10), (30, 30), (10, 30)]))],
        )

        self.assertEqual(source[20, 20].tolist(), [0, 0, 0])
        self.assertGreater(alert_image[20, 20, 2], 0)
        self.assertGreater(alert_image[10, 20, 2], 0)
        self.assertEqual(alert_image[5, 5].tolist(), [0, 0, 0])

    def test_empty_space_overlay_does_not_draw_bounding_boxes_or_confidence_labels(self):
        source = np.zeros((100, 100, 3), dtype=np.uint8)
        detection = {
            "confidence": 0.87,
            "points": [
                {"x": 20, "y": 20},
                {"x": 80, "y": 20},
                {"x": 20, "y": 80},
            ],
        }

        rendered = _render_empty_space_overlay(source, [detection])

        self.assertGreater(rendered[30, 30, 2], 0)
        self.assertEqual(rendered[80, 80].tolist(), source[80, 80].tolist())
        self.assertEqual(rendered[5, 25].tolist(), source[5, 25].tolist())

    def test_empty_area_is_union_and_products_are_counted_once(self):
        shelf = box(0, 0, 100, 100)
        products = [box(10, 10, 20, 20), box(10, 10, 20, 20)]
        empty_boxes = [box(0, 0, 50, 50), box(25, 25, 75, 75)]

        product_count, gap_count, empty_area, confidence = _shelf_measurements(
            shelf,
            products,
            empty_boxes,
        )

        self.assertEqual(product_count, 2)
        self.assertEqual(gap_count, 2)
        self.assertEqual(empty_area, 4275)
        self.assertIsNone(confidence)

    def test_confidence_averages_only_empty_detections_contributing_to_zone_area(self):
        shelf = box(0, 0, 100, 100)
        covered_region = box(0, 0, 10, 10)
        visible_region = box(20, 20, 40, 40)

        product_count, gap_count, empty_area, confidence = _shelf_measurements(
            shelf,
            [covered_region],
            [
                ([], covered_region, 0.2),
                ([], visible_region, 0.8),
            ],
        )

        self.assertEqual(product_count, 1)
        self.assertEqual(gap_count, 1)
        self.assertEqual(empty_area, 400)
        self.assertEqual(confidence, 0.8)

    def test_product_overlap_is_excluded_from_empty_area_and_fully_covered_gap(self):
        shelf = box(0, 0, 100, 100)
        product = box(10, 10, 30, 30)
        empty_boxes = [
            box(0, 0, 50, 50),
            box(10, 10, 30, 30),
        ]

        product_count, gap_count, empty_area, _ = _shelf_measurements(
            shelf,
            [product],
            empty_boxes,
        )

        self.assertEqual(product_count, 1)
        self.assertEqual(gap_count, 1)
        self.assertEqual(empty_area, 2100)

    def test_empty_product_overlap_geometry_is_reported_without_mutating_source_polygons(self):
        from dashboard.views import _empty_product_overlaps

        original_points = [{"x": 0, "y": 0}, {"x": 50, "y": 0}, {"x": 50, "y": 50}, {"x": 0, "y": 50}]
        empty_polygon = box(0, 0, 50, 50)

        overlaps = _empty_product_overlaps(
            [(original_points, empty_polygon)],
            [box(10, 10, 30, 30)],
        )

        self.assertEqual(len(overlaps), 1)
        self.assertEqual(
            {(point["x"], point["y"]) for point in overlaps[0]["points"]},
            {(10.0, 10.0), (30.0, 10.0), (30.0, 30.0), (10.0, 30.0), (10.0, 10.0)},
        )
        self.assertEqual(original_points[0], {"x": 0, "y": 0})

    def test_shelf_rows_define_usable_zones_and_duplicate_edges_are_ignored(self):
        first_edge = box(0, 10, 100, 14)
        second_edge = box(0, 30, 100, 35)
        duplicate_edge = box(0, 31, 100, 35)
        rows = [
            ([], first_edge),
            ([], second_edge),
            ([], duplicate_edge),
        ]

        zones = _shelf_zones_from_rows(rows, image_width=100, image_height=50)

        self.assertEqual(len(zones), 2)
        self.assertEqual(zones[0].bounds, (0.0, 0.0, 100.0, 10.0))
        self.assertEqual(zones[1].bounds, (0.0, 14.0, 100.0, 30.0))

    def test_products_and_empty_polygons_are_measured_inside_shelf_zones(self):
        edge = box(0, 40, 100, 45)
        shelf_zone = _shelf_zones_from_rows(
            [([], edge)],
            image_width=100,
            image_height=100,
        )[0]
        product = box(10, 15, 20, 42)
        empty_space = box(30, 10, 50, 40)

        product_count, gap_count, empty_area, _ = _shelf_measurements(
            shelf_zone,
            [product],
            [empty_space],
        )

        self.assertEqual(product_count, 1)
        self.assertEqual(gap_count, 1)
        self.assertEqual(empty_area, 600)

    def test_polygon_area_is_clipped_to_shelf_without_using_its_bounding_box(self):
        shelf = box(0, 0, 100, 100)
        triangle = Polygon([(0, 0), (100, 0), (0, 100)])

        _, gap_count, empty_area, _ = _shelf_measurements(shelf, [], [triangle])

        self.assertEqual(gap_count, 1)
        self.assertEqual(empty_area, 5000)

    def test_empty_percent_uses_each_drawn_polygon_area(self):
        first_zone = box(0, 0, 100, 100)
        second_zone = Polygon([(100, 0), (200, 0), (100, 100)])
        empty_regions = [
            box(0, 0, 50, 100),
            box(100, 0, 150, 100),
        ]

        measured_percentages = []
        for zone, empty_region in zip((first_zone, second_zone), empty_regions):
            _, _, empty_area, _ = _shelf_measurements(zone, [], [empty_region])
            measured_percentages.append(_empty_percent_for_zone(empty_area, zone))

        self.assertEqual(measured_percentages, [50.0, 75.0])

    def test_video_result_uses_most_frequent_shelf_count(self):
        results = [
            {"shelves": [{"id": "1"}, {"id": "2"}, {"id": "3"}, {"id": "4"}]},
            {"shelves": [{"id": "1"}, {"id": "2"}, {"id": "3"}, {"id": "4"}, {"id": "5"}]},
            {"shelves": [{"id": "1"}, {"id": "2"}, {"id": "3"}, {"id": "4"}]},
        ]

        self.assertEqual(len(_stable_video_result(results)["shelves"]), 4)

    def test_video_result_keeps_earliest_count_when_counts_tie(self):
        results = [
            {"shelves": [{"id": str(index)} for index in range(4)]},
            {"shelves": [{"id": str(index)} for index in range(5)]},
        ]

        self.assertEqual(len(_stable_video_result(results)["shelves"]), 4)

    def test_video_metrics_are_aggregated_by_shelf_position(self):
        cfg = type("Config", (), {
            "alert_empty_pct": 50,
            "alert_min_products": 2,
            "warn_empty_pct": 30,
            "warn_min_products": 5,
        })()
        results = [
            {
                "shelves": [{"id": "1", "totalProducts": 10, "gaps": 1, "emptyPct": 10, "detectionConfidence": 0.6, "status": "OK", "box": [0, 0, 100, 100]}],
                "stats": {"totalShelves": 1, "totalProducts": 10, "emptyPct": 10, "fillPct": 90},
            },
            {
                "shelves": [{"id": "1", "totalProducts": 4, "gaps": 3, "emptyPct": 40, "detectionConfidence": 0.8, "status": "Warning", "box": [2, 1, 101, 100]}],
                "stats": {"totalShelves": 1, "totalProducts": 4, "emptyPct": 40, "fillPct": 60},
            },
        ]

        result = _aggregate_video_result(results, cfg)

        self.assertEqual(result["shelves"][0]["totalProducts"], 7)
        self.assertEqual(result["shelves"][0]["gaps"], 2)
        self.assertEqual(result["shelves"][0]["emptyPct"], 25)
        self.assertEqual(result["shelves"][0]["detectionConfidence"], 0.7)
        self.assertEqual(result["shelves"][0]["status"], "Alert")


@override_settings(DEBUG=True)
class CompleteVideoAnalysisTests(TestCase):
    def test_complete_video_analyzes_and_writes_every_decoded_frame(self):
        frame_count = 5
        frame_calls = []
        with TemporaryDirectory() as work_dir:
            input_path = Path(work_dir) / "source.mp4"
            source_writer = cv2.VideoWriter(
                str(input_path),
                cv2.VideoWriter_fourcc(*"mp4v"),
                8,
                (64, 48),
            )
            self.assertTrue(source_writer.isOpened())
            for value in (10, 50, 100, 150, 200):
                source_writer.write(np.full((48, 64, 3), value, dtype=np.uint8))
            source_writer.release()

            media_root = Path(work_dir) / "media"

            def analyze_frame(frame, request, source_url=None, persist_alerts=True, persist_media=True):
                self.assertFalse(persist_alerts)
                self.assertFalse(persist_media)
                frame_calls.append(frame.copy())
                return {
                    "image_url": None,
                    "source_url": source_url,
                    "source_type": "video",
                    "stats": {
                        "totalShelves": 0,
                        "totalProducts": 0,
                        "emptyPct": 0,
                        "fillPct": 100,
                    },
                    "location": {"aisle": "", "camera": ""},
                    "shelves": [],
                    "detections": {"emptySpaces": []},
                    "alerts": [],
                    "telegram_sent": False,
                    "notification_skipped_cooldown": [],
                    "frames_analyzed": 1,
                    "_output_path": None,
                    "_alert_path": None,
                    "_annotated_frame": frame.copy(),
                }

            with input_path.open("rb") as source_file:
                upload = SimpleUploadedFile(
                    "source.mp4",
                    source_file.read(),
                    content_type="video/mp4",
                )
            request = RequestFactory().post(
                "/api/analyse/live/",
                {"complete_video": "1", "source_type": "video", "file": upload},
            )
            with self.settings(MEDIA_ROOT=str(media_root)):
                with patch("dashboard.views._analyze_single_frame", side_effect=analyze_frame):
                    response = analyze_live_stream(request)

            self.assertEqual(response.status_code, 200, response.content.decode())
            data = json.loads(response.content)
            self.assertEqual(len(frame_calls), frame_count)
            self.assertEqual(data["frames_analyzed"], frame_count)
            self.assertEqual(data["video_fps"], 8)
            self.assertEqual(
                [float(frame.mean()) for frame in frame_calls],
                sorted(float(frame.mean()) for frame in frame_calls),
            )

            processed_dir = media_root / "processed"
            output_path = processed_dir / data["annotated_video_url"].rsplit("/", 1)[-1]
            self.assertTrue(output_path.is_file())
            preview_path = processed_dir / data["image_url"].rsplit("/", 1)[-1]
            self.assertTrue(preview_path.is_file())
            self.assertEqual(len(list(processed_dir.glob("shelf_*.jpg"))), 1)
            output_capture = cv2.VideoCapture(str(output_path))
            self.assertTrue(output_capture.isOpened())
            output_means = []
            while True:
                ok, output_frame = output_capture.read()
                if not ok:
                    break
                output_means.append(float(output_frame.mean()))
            output_capture.release()

            self.assertEqual(len(output_means), frame_count)
            self.assertEqual(output_means, sorted(output_means))


@override_settings(MEDIA_ROOT="test_media")
class ClearAlertsTests(TestCase):
    def test_delete_clears_alerts_and_processed_images(self):
        from dashboard.views_alerts import _delete_processed_images

        with TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                processed_dir = Path(settings.MEDIA_ROOT) / "processed"
                processed_dir.mkdir(parents=True, exist_ok=True)
                (processed_dir / "shelf_test_pred.jpg").write_bytes(b"test")
                (processed_dir / "shelf_test_clean.jpg").write_bytes(b"test")
                Alert.objects.create(severity="alert", shelf_id="1", image_url="")

                response = self.client.delete("/api/alerts/")

                self.assertEqual(response.status_code, 200)
                self.assertEqual(Alert.objects.count(), 0)
                self.assertEqual(_delete_processed_images(), 0)


# ---------------------------------------------------------------------------
# Non-regression: reference empty-space model (B) and section alerts (D).
# ---------------------------------------------------------------------------
from dashboard import views as dashboard_views  # noqa: E402
from dashboard.views import (  # noqa: E402
    EMPTY_DEPLOY_CONFIDENCE,
    EMPTY_MODEL_ID,
    _empty_detections_from_predictions,
    _rounded_pct,
    _section_severity,
)

TEST_DATA = Path(__file__).resolve().parent / "test_data"


def _square(x, y, size, confidence):
    return {
        "x": x + size / 2,
        "y": y + size / 2,
        "width": size,
        "height": size,
        "confidence": confidence,
        "points": [
            {"x": x, "y": y},
            {"x": x + size, "y": y},
            {"x": x + size, "y": y + size},
            {"x": x, "y": y + size},
        ],
    }


class ReferenceEmptyModelTests(TestCase):
    def setUp(self):
        _isolate_empty_model_env(self)
        dashboard_views._get_local_empty_model.cache_clear()

    def test_reference_model_and_deployment_settings(self):
        self.assertEqual(EMPTY_MODEL_ID, "crab-ceebx/empty_11-1-5-rfdetr-seg-medium-t1")
        self.assertEqual(EMPTY_DEPLOY_CONFIDENCE, 0.5)
        self.assertEqual(SiteConfig._meta.get_field("empty_conf").default, 0.5)

    def test_regression_dashboard_image_gives_one_polygon_per_gap(self):
        """Historical 11-1-3 output fixture tests polygon post-processing, not model selection."""
        fixture = json.loads(
            (TEST_DATA / "empty_962ebf89_11-1-3_conf0.10.json").read_text(encoding="utf-8")
        )
        shape = (fixture["image"]["height"], fixture["image"]["width"], 3)

        detections, report = _empty_detections_from_predictions(
            fixture["predictions"], EMPTY_DEPLOY_CONFIDENCE, shape
        )

        self.assertEqual(len(detections), 16)
        self.assertEqual(report["below_confidence"], 5)
        self.assertEqual(report["invalid_masks"], [])
        min_area = dashboard_views.EMPTY_MIN_AREA_RATIO * shape[0] * shape[1]
        for detection in detections:
            self.assertGreaterEqual(detection.confidence, 0.5)
            self.assertGreaterEqual(detection.geometry.area, min_area)
            # One closed ring per detection, never split into several drawn parts.
            self.assertIsInstance(detection.points, list)
            self.assertIsInstance(detection.points[0], dict)
            self.assertGreaterEqual(len(detection.points), 3)
        raw_vertices = sum(
            len(p["points"]) for p in fixture["predictions"] if p["confidence"] >= 0.5
        )
        self.assertLess(sum(len(d.points) for d in detections), raw_vertices / 2)

    def test_small_detections_are_removed(self):
        detections, report = _empty_detections_from_predictions(
            [_square(10, 10, 2, 0.9), _square(40, 40, 30, 0.9)], 0.5, (100, 100, 3)
        )

        self.assertEqual(len(detections), 1)
        self.assertEqual(report["small"], 1)

    def test_duplicates_keep_only_the_most_confident_detection(self):
        detections, report = _empty_detections_from_predictions(
            [_square(10, 10, 40, 0.7), _square(11, 11, 40, 0.95), _square(60, 60, 30, 0.8)],
            0.5,
            (100, 100, 3),
        )

        self.assertEqual([d.confidence for d in detections], [0.95, 0.8])
        self.assertEqual(report["duplicates"], 1)

    def test_detection_spanning_two_shelf_zones_stays_one_polygon(self):
        detections, _ = _empty_detections_from_predictions(
            [_square(10, 10, 60, 0.9)], 0.5, (100, 100, 3)
        )
        zones = [box(0, 0, 100, 40), box(0, 40, 100, 100)]

        self.assertEqual(len(detections), 1)
        _, gaps_top, area_top, _ = _shelf_measurements(zones[0], [], detections)
        _, gaps_bottom, area_bottom, _ = _shelf_measurements(zones[1], [], detections)
        self.assertEqual((gaps_top, gaps_bottom), (1, 1))
        self.assertAlmostEqual(area_top + area_bottom, 3600)

    def test_unusable_mask_and_box_is_reported_not_silently_dropped(self):
        prediction = {"confidence": 0.9, "points": [{"x": 1, "y": 1}, {"x": 2, "y": 2}, {"x": 3, "y": 3}]}

        with self.assertLogs("dashboard.views", level="WARNING"):
            detections, report = _empty_detections_from_predictions([prediction], 0.5, (100, 100, 3))

        self.assertEqual(detections, [])
        self.assertEqual(report["invalid_masks"][0]["kept_as"], "unusable")
        self.assertEqual(report["invalid_masks"][0]["reason"], "polygon has no area")

    def test_collinear_mask_with_valid_box_uses_the_box(self):
        prediction = {
            **_square(20, 20, 30, 0.9),
            "points": [{"x": 20, "y": 20}, {"x": 35, "y": 35}, {"x": 50, "y": 50}],
        }

        with self.assertLogs("dashboard.views", level="WARNING"):
            detections, report = _empty_detections_from_predictions([prediction], 0.5, (100, 100, 3))

        self.assertEqual(detections[0].mask_status, "bbox_fallback")
        self.assertAlmostEqual(detections[0].geometry.area, 900)
        self.assertEqual(report["invalid_masks"][0]["kept_as"], "bbox")

    @patch.dict(os.environ, {"ROBOFLOW_EMPTY_BACKEND": "auto"})
    @patch("dashboard.views.requests.post")
    @patch("dashboard.views._get_local_empty_model")
    def test_local_inference_is_used_first_with_reference_model(self, get_model, post):
        result = Mock()
        result.model_dump.return_value = {"predictions": [_square(10, 10, 30, 0.9)]}
        get_model.return_value.infer.return_value = [result]

        detections, info = dashboard_views._infer_empty_space(np.zeros((100, 100, 3), dtype=np.uint8))

        get_model.assert_called_once_with(EMPTY_MODEL_ID)
        self.assertEqual(get_model.return_value.infer.call_args.kwargs["confidence"], 0.5)
        post.assert_not_called()
        self.assertEqual(info["backend"], "local")
        self.assertEqual(len(detections), 1)

    @patch.dict(os.environ, {"ROBOFLOW_EMPTY_BACKEND": "local"})
    @patch("dashboard.views._get_local_empty_model", side_effect=ImportError)
    def test_local_backend_without_inference_package_is_an_explicit_error(self, _get_model):
        with self.assertRaisesMessage(RuntimeError, "'inference' package"):
            dashboard_views._infer_empty_space(np.zeros((10, 10, 3), dtype=np.uint8))

    @patch.dict(os.environ, {"ROBOFLOW_EMPTY_BACKEND": "auto", "ROBOFLOW_API_KEY": "test-key"})
    @patch("dashboard.views.requests.post")
    @patch("dashboard.views._get_local_empty_model", side_effect=ImportError)
    def test_auto_backend_falls_back_to_hosted_api_with_same_model(self, _get_model, post):
        response = Mock(ok=True, status_code=200)
        response.json.return_value = {"predictions": []}
        post.return_value = response

        with self.assertLogs("dashboard.views", level="WARNING"):
            _, info = dashboard_views._infer_empty_space(np.zeros((10, 10, 3), dtype=np.uint8))

        self.assertEqual(info["backend"], "http")
        self.assertTrue(post.call_args.args[0].endswith(EMPTY_MODEL_ID))

    @patch.dict(os.environ, {"ROBOFLOW_EMPTY_BACKEND": "server", "ROBOFLOW_API_KEY": "test-key"})
    @patch("dashboard.views.requests.post")
    def test_inference_server_receives_reference_model_and_threshold(self, post):
        response = Mock(ok=True, status_code=200)
        response.json.return_value = {"predictions": [_square(10, 10, 30, 0.9)]}
        post.return_value = response

        detections, info = dashboard_views._infer_empty_space(np.zeros((100, 100, 3), dtype=np.uint8))

        self.assertEqual(post.call_args.args[0], "http://localhost:9001/infer/instance_segmentation")
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["model_id"], EMPTY_MODEL_ID)
        self.assertEqual(body["confidence"], 0.5)
        self.assertEqual(body["image"]["type"], "base64")
        self.assertEqual(info["backend"], "server")
        self.assertEqual(len(detections), 1)

    @patch.dict(os.environ, {"ROBOFLOW_EMPTY_BACKEND": "auto",
                             "ROBOFLOW_INFERENCE_SERVER_URL": "http://inference.local:9001/"})
    @patch("dashboard.views.requests.post")
    @patch("dashboard.views._get_local_empty_model", side_effect=ImportError)
    def test_auto_backend_uses_configured_server_before_hosted_api(self, _get_model, post):
        response = Mock(ok=True, status_code=200)
        response.json.return_value = {"predictions": []}
        post.return_value = response

        _, info = dashboard_views._infer_empty_space(np.zeros((10, 10, 3), dtype=np.uint8))

        self.assertEqual(post.call_args.args[0], "http://inference.local:9001/infer/instance_segmentation")
        self.assertEqual(info["backend"], "server")

    @patch.dict(os.environ, {"ROBOFLOW_EMPTY_BACKEND": "server"})
    @patch("dashboard.views.requests.post", side_effect=requests.ConnectionError)
    def test_stopped_inference_server_gives_actionable_error(self, _post):
        with self.assertRaisesMessage(RuntimeError, "inference server start"):
            dashboard_views._infer_empty_space(np.zeros((10, 10, 3), dtype=np.uint8))


def _fake_yolo_result(rows, shape=(100, 100)):
    """Ultralytics-like result: rows of (x, y, width, height, confidence, polygons).

    Each row's mask is the union of its polygons (several polygons = several pieces).
    """
    boxes = Mock()
    boxes.__len__ = Mock(return_value=len(rows))
    boxes.xywh.tolist.return_value = [list(row[:4]) for row in rows]
    boxes.conf.tolist.return_value = [row[4] for row in rows]
    masks = np.zeros((len(rows), *shape), dtype=np.float32)
    for index, row in enumerate(rows):
        for polygon in row[5]:
            cv2.fillPoly(masks[index], [np.asarray(polygon, dtype=np.int32)], 1.0)
    result = Mock(boxes=boxes)
    result.masks.data.cpu.return_value.numpy.return_value = masks
    return result


class LocalYoloEmptyDetectorTests(TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("EMPTY_DETECTOR", None)
        dashboard_views._get_empty_yolo_model.cache_clear()

    @patch("dashboard.views.requests.post")
    @patch("dashboard.views._get_local_empty_model")
    @patch("dashboard.views._get_empty_yolo_model")
    def test_local_yolo_is_the_default_and_uses_the_shared_filters(self, get_yolo, get_rf, post):
        square = [(10, 10), (40, 10), (40, 40), (10, 40)]
        get_yolo.return_value.predict.return_value = [_fake_yolo_result([
            (25, 25, 30, 30, 0.9, [square]),
            (26, 26, 30, 30, 0.8, [square]),        # duplicate of the first gap
            (75, 75, 20, 20, 0.7, []),              # no usable mask -> its box
            (3, 86, 2, 2, 0.95, [[(2, 85), (4, 85), (4, 87), (2, 87)]]),  # below the minimum area
        ])]

        detections, info = dashboard_views._infer_empty_space(np.zeros((100, 100, 3), dtype=np.uint8))

        kwargs = get_yolo.return_value.predict.call_args.kwargs
        self.assertEqual(kwargs["conf"], EMPTY_DEPLOY_CONFIDENCE)
        self.assertEqual(kwargs["imgsz"], 640)
        self.assertTrue(kwargs["retina_masks"])
        get_rf.assert_not_called()
        post.assert_not_called()
        self.assertEqual(info["backend"], "yolo")
        self.assertEqual(info["modelId"], "empty_yolo11s-seg_640_v7.pt")
        self.assertEqual((info["duplicates"], info["small"], info["kept"]), (1, 1, 2))
        self.assertEqual([d.mask_status for d in detections], ["ok", "bbox_fallback"])
        self.assertAlmostEqual(detections[0].geometry.area, 900)

    @patch("dashboard.views._get_empty_yolo_model")
    def test_mask_in_several_pieces_gives_one_gap_per_piece(self, get_yolo):
        left = [(5, 20), (35, 20), (35, 60), (5, 60)]
        right = [(60, 20), (95, 20), (95, 60), (60, 60)]
        speck = [(50, 90), (51, 90), (51, 91)]  # mask noise, below the piece floor
        get_yolo.return_value.predict.return_value = [_fake_yolo_result([
            (50, 40, 90, 40, 0.9, [left, right, speck]),
        ])]

        detections, info = dashboard_views._infer_empty_space(np.zeros((100, 100, 3), dtype=np.uint8))

        self.assertEqual(info["received"], 2)
        self.assertEqual(len(detections), 2)
        self.assertEqual({d.mask_status for d in detections}, {"ok"})
        self.assertEqual(sorted(round(d.geometry.area) for d in detections), [1200, 1400])

    @patch("dashboard.views._get_empty_yolo_model")
    def test_jagged_contour_is_limited_to_twelve_points(self, get_yolo):
        angles = np.linspace(0, 2 * np.pi, 200, endpoint=False)
        radius = 150 + 6 * np.sin(angles * 37)  # jagged circle, ~200 vertices
        blob = np.stack([200 + radius * np.cos(angles), 200 + radius * np.sin(angles)], axis=1)
        get_yolo.return_value.predict.return_value = [_fake_yolo_result(
            [(200, 200, 300, 300, 0.9, [blob])], shape=(400, 400),
        )]

        detections, _ = dashboard_views._infer_empty_space(np.zeros((400, 400, 3), dtype=np.uint8))

        self.assertEqual(len(detections), 1)
        self.assertLessEqual(len(detections[0].points), dashboard_views.EMPTY_MAX_POLYGON_POINTS)
        self.assertGreaterEqual(len(detections[0].points), 3)
        reference = Polygon(blob).area
        self.assertLess(abs(detections[0].geometry.area - reference) / reference, 0.05)

    @patch("dashboard.views._get_empty_yolo_model")
    def test_no_detection_gives_an_empty_list(self, get_yolo):
        get_yolo.return_value.predict.return_value = [_fake_yolo_result([])]
        detections, info = dashboard_views._infer_empty_space(np.zeros((50, 50, 3), dtype=np.uint8))
        self.assertEqual(detections, [])
        self.assertEqual(info["received"], 0)

    def test_unknown_detector_is_an_explicit_error(self):
        os.environ["EMPTY_DETECTOR"] = "sam"
        with self.assertRaisesMessage(RuntimeError, "EMPTY_DETECTOR"):
            dashboard_views._infer_empty_space(np.zeros((10, 10, 3), dtype=np.uint8))

    def test_real_weights_load_and_run(self):
        weights = Path(__file__).resolve().parents[4] / dashboard_views.EMPTY_YOLO_MODEL_PATH.replace("\\", "/")
        if not weights.exists():
            self.skipTest("YOLO empty-space weights are not versioned; copy them to run this test.")
        image = np.full((480, 640, 3), 200, dtype=np.uint8)
        detections, info = dashboard_views._infer_empty_space(image)
        self.assertEqual(info["backend"], "yolo")
        self.assertIsInstance(detections, list)


class SectionAlertRuleTests(TestCase):
    # Per-section rates measured on the 14/11 drinks image with the saved layout.
    DRINKS_SECTIONS = [
        ("Orangina", 51.17), ("Lemon juice", 51.79), ("Pure leaf", 0.0),
        ("Apple juice", 0.0), ("Lipton", 15.01), ("La croix", 1.92),
        ("Blue drinks", 13.36), ("shelf 1", 51.87),
    ]

    def test_rounding_is_half_up(self):
        self.assertEqual([_rounded_pct(v) for v in (19.49, 19.5, 20.5, 53.3)], [19, 20, 21, 53])

    def test_severity_follows_the_twenty_percent_rule(self):
        self.assertIsNone(_section_severity(19.4))
        self.assertEqual(_section_severity(19.5), "alert")
        self.assertEqual(_section_severity(80), "alert")

    def test_caption_lists_only_sections_above_threshold_with_store_aisle_and_section(self):
        shelves = [
            {"id": str(i), "displayName": name, "emptyPct": pct, "status": _empty_area_status(pct)}
            for i, (name, pct) in enumerate(self.DRINKS_SECTIONS)
        ]
        alerted = _notification_shelves(shelves)
        caption = _format_refill_alert_caption(
            "Visshop",
            [{"shelf_name": s["displayName"], "empty_pct": s["emptyPct"]} for s in alerted],
            sent_at=timezone.make_aware(datetime(2026, 11, 14, 1, 36), timezone.get_default_timezone()),
            aisle_name="Drinks aisle",
        )

        self.assertEqual(
            caption,
            "⚠️ Restock needed\n"
            "Store: Visshop · Aisle: Drinks aisle\n"
            "Section Orangina: 51% empty\n"
            "Section Lemon juice: 52% empty\n"
            "Section shelf 1: 52% empty\n"
            "Time: 14/11/2026 01:36",
        )
        section_lines = caption.splitlines()[2:-1]
        for forbidden in ("Warning", "products", "gap", "Lipton", "Blue drinks", "."):
            self.assertFalse(any(forbidden in line for line in section_lines), forbidden)

    def test_caption_always_names_the_aisle(self):
        caption = _format_refill_alert_caption("Visshop", [{"shelf_name": "Shelf 1", "empty_pct": 23.06}])

        self.assertIn("Store: Visshop · Aisle: not set", caption)
        self.assertIn("Section Shelf 1: 23% empty", caption)
