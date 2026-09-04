from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from django.conf import settings
from django.test import override_settings
from pathlib import Path
from tempfile import TemporaryDirectory

from dashboard.views import _should_send_notification
from dashboard.views_settings import _normalize_whatsapp_phone
from dashboard.models import Alert
from dashboard.views import _aggregate_video_result, _shelf_measurements, _stable_video_result
from shapely.geometry import box


class NotificationCooldownTests(TestCase):
    def test_should_send_notification_only_after_cooldown(self):
        now = timezone.now()

        self.assertTrue(_should_send_notification(None, now, 60))
        self.assertFalse(_should_send_notification(now - timedelta(seconds=30), now, 60))
        self.assertTrue(_should_send_notification(now - timedelta(seconds=120), now, 60))


class WhatsAppPhoneTests(TestCase):
    def test_normalizes_local_tunisian_number(self):
        self.assertEqual(_normalize_whatsapp_phone("55 720 370"), "+21655720370")
        self.assertEqual(_normalize_whatsapp_phone("+21655720370"), "+21655720370")

    def test_rejects_invalid_phone(self):
        with self.assertRaises(ValueError):
            _normalize_whatsapp_phone("1234")


class ShelfMeasurementTests(TestCase):
    def test_empty_area_is_union_and_products_are_counted_once(self):
        shelf = box(0, 0, 100, 100)
        products = [box(10, 10, 20, 20), box(10, 10, 20, 20)]
        empty_boxes = [box(0, 0, 50, 50), box(25, 25, 75, 75)]

        product_count, gap_count, empty_area = _shelf_measurements(shelf, products, empty_boxes)

        self.assertEqual(product_count, 2)
        self.assertEqual(gap_count, 2)
        self.assertEqual(empty_area, 4375)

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
                "shelves": [{"id": "1", "totalProducts": 10, "gaps": 1, "emptyPct": 10, "status": "OK", "box": [0, 0, 100, 100]}],
                "stats": {"totalShelves": 1, "totalProducts": 10, "emptyPct": 10, "fillPct": 90},
            },
            {
                "shelves": [{"id": "1", "totalProducts": 4, "gaps": 3, "emptyPct": 40, "status": "Warning", "box": [2, 1, 101, 100]}],
                "stats": {"totalShelves": 1, "totalProducts": 4, "emptyPct": 40, "fillPct": 60},
            },
        ]

        result = _aggregate_video_result(results, cfg)

        self.assertEqual(result["shelves"][0]["totalProducts"], 7)
        self.assertEqual(result["shelves"][0]["gaps"], 2)
        self.assertEqual(result["shelves"][0]["emptyPct"], 25)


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
