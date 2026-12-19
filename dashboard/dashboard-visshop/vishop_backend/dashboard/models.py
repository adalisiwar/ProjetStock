# dashboard/models.py
from django.db import models

"""
Module: dashboard.models
Purpose: Persistent configuration (singleton) and alert records for the dashboard.
"""

class SiteConfig(models.Model):
    # Singleton row guard; always enforced to 1 on save.
    singleton_id = models.IntegerField(default=1, unique=True, editable=False)

    # Alert settings
    alerts_enabled = models.BooleanField(default=True)
    telegram_chat_id = models.CharField(max_length=32, blank=True)
    manager_id = models.CharField(max_length=64, blank=True, default="")
    n8n_webhook_url = models.URLField(blank=True, default="")
    notification_cooldown_seconds = models.PositiveIntegerField(default=90)

    # Legacy thresholds retained for settings/API compatibility.
    warn_empty_pct = models.FloatField(default=30.0)
    warn_min_products = models.PositiveIntegerField(default=5)
    alert_empty_pct = models.FloatField(default=50.0)
    alert_min_products = models.PositiveIntegerField(default=2)

    # Detection confidence thresholds
    # Deployment threshold of the reference RF-DETR empty-space model.
    empty_conf = models.FloatField(default=0.5)
    product_conf = models.FloatField(default=0.25)
    shelf_conf = models.FloatField(default=0.1)

    # Drawing flags
    # Legacy toggle kept for backward compatibility
    draw_boxes = models.BooleanField(default=True)
    # Granular toggles aligned with App.tsx rendering options
    draw_shelf_boxes = models.BooleanField(default=True)
    draw_empty_boxes = models.BooleanField(default=True)

    # Persistence & retention
    save_alerts = models.BooleanField(default=True)  # Store generated alerts in the dashboard
    retention_days = models.PositiveIntegerField(default=0)

    # General metadata
    store_name = models.CharField(max_length=64, default="visshopAI")
    timezone = models.CharField(max_length=64, default="Africa/Tunis")

    def save(self, *a, **kw):
        # Enforce singleton behavior
        self.singleton_id = 1
        super().save(*a, **kw)

    @classmethod
    def get(cls):
        # Retrieve or initialize the singleton configuration row
        obj, _ = cls.objects.get_or_create(singleton_id=1)
        return obj


class ShelfLayout(models.Model):
    name = models.CharField(max_length=100, unique=True)
    aisle_name = models.CharField(max_length=100, blank=True, default="")
    source_key = models.CharField(max_length=64, blank=True, default="")
    zones = models.JSONField(default=list)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Alert(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    severity = models.CharField(max_length=10, choices=[("warning", "warning"), ("alert", "alert")])
    shelf_id = models.CharField(max_length=64, blank=True)
    shelf_name = models.CharField(max_length=100, blank=True)
    empty_pct = models.FloatField(default=0)
    gaps = models.IntegerField(default=0)
    products = models.IntegerField(default=0)
    message = models.TextField(blank=True)
    image_url = models.URLField(blank=True)
    sent_to_telegram = models.BooleanField(default=False)
    read = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
