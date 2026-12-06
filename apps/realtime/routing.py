from django.urls import path

from apps.realtime.consumers.dashboard import (
    AdminDashboardConsumer,
    EmergencyConsumer,
    HospitalDashboardConsumer,
    NotificationConsumer,
    ProviderDashboardConsumer,
)
from apps.realtime.consumers.driver import DriverConsumer
from apps.realtime.consumers.trips import TripConsumer

websocket_urlpatterns = [
    path("ws/v1/trips/<uuid:trip_id>/", TripConsumer.as_asgi()),
    path("ws/v1/driver/", DriverConsumer.as_asgi()),
    path("ws/v1/emergencies/<uuid:sos_id>/", EmergencyConsumer.as_asgi()),
    path("ws/v1/notifications/", NotificationConsumer.as_asgi()),
    path("ws/v1/dashboard/hospital/", HospitalDashboardConsumer.as_asgi()),
    path("ws/v1/dashboard/provider/", ProviderDashboardConsumer.as_asgi()),
    path("ws/v1/dashboard/admin/", AdminDashboardConsumer.as_asgi()),
]
