# dashboard/urls.py
from django.urls import path
from .views import analyze_shelf, analyze_live_stream
from .views_settings import site_config_view
from .views_alerts import alerts_view
from .views_layouts import shelf_layouts_view, shelf_layout_detail_view

urlpatterns = [
    path("analyse/", analyze_shelf),
    path("analyse/live/", analyze_live_stream),
    path("settings/", site_config_view),
    path("alerts/", alerts_view),
    path("shelf-layouts/", shelf_layouts_view),
    path("shelf-layouts/<int:layout_id>/", shelf_layout_detail_view),
]
