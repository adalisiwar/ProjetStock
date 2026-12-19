from datetime import datetime, timedelta
import json
import os

from django.test import RequestFactory, TestCase
from django.utils import timezone
from django.conf import settings
from django.test import override_settings
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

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
            {"id": "3", "status": "OK", "emptyPct": 19.9},
        ]

        self.assertEqual(_notification_shelves(shelves), shelves[:2])

    def test_sections_use_a_single_twenty_percent_alert_threshold(self):
        self.assertEqual(_empty_area_status(19.99), "OK")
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
            "Orange drinks: 53.30% empty\n"
            "Time: 14/11/2026 02:27",
        )
        self.assertEqual(
            _format_percent(49.5),
            "49.50%",
        )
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


class RoboflowEmptySpaceTests(TestCase):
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

        polygons = _infer_empty_space(np.zeros((100, 100, 3), dtype=np.uint8), 0.4)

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
        request = post.call_args
        self.assertEqual(
            request.args[0],
            "https://detect.roboflow.com/crab-ceebx/empty_11-1-2-rfdetr-seg-medium-t1",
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

        polygons = _infer_empty_space(np.zeros((100, 100, 3), dtype=np.uint8), 0.4)

        self.assertEqual(polygons[0][0], points)
        self.assertTrue(polygons[0][1].is_valid)
        self.assertAlmostEqual(polygons[0][1].area, 50)

    @patch.dict(os.environ, {"ROBOFLOW_API_KEY": "test-key"})
    @patch("dashboard.views.requests.post")
    def test_inference_rejects_missing_segmentation_polygon(self, post):
        response = Mock(ok=True, status_code=200)
        response.json.return_value = {
            "predictions": [
                {"x": 50, "y": 50, "width": 20, "height": 20, "confidence": 0.8}
            ]
        }
        post.return_value = response

        with self.assertRaisesMessage(RuntimeError, "without a segmentation polygon"):
            _infer_empty_space(np.zeros((100, 100, 3), dtype=np.uint8), 0.4)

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
