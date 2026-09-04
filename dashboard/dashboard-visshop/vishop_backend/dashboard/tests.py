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
