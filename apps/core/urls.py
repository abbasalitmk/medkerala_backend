from django.urls import path

from apps.core.views import AppConfigView, HealthCheckView

urlpatterns = [
    path("health/", HealthCheckView.as_view(), name="health-check"),
    path("app-config/", AppConfigView.as_view(), name="app-config"),
]
