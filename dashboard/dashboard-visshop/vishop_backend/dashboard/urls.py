# dashboard/urls.py
from django.urls import path
from .views import analyze_shelf  
from .views_settings import site_config_view
from .views_alerts import alerts_view

urlpatterns = [
    path("analyse/", analyze_shelf),  
    path("settings/", site_config_view), 
    path("alerts/", alerts_view),
]
