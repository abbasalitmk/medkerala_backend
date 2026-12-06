from django.urls import path

from apps.ambulances.views import (
    ActiveTripView,
    DriverLocationView,
    DriverMeView,
    DriverOfferAcceptView,
    DriverOfferRejectView,
    DriverStatusView,
    DriverTripCancelView,
    DriverTripHistoryView,
    DriverTripStatusView,
    NearbyAmbulancesView,
    TripCancelView,
    TripDetailView,
    TripListCreateView,
    TripRateView,
)

urlpatterns = [
    path("ambulances/nearby/", NearbyAmbulancesView.as_view(), name="ambulance-nearby"),
    path("ambulance-trips/", TripListCreateView.as_view(), name="ambulance-trip-list"),
    path("ambulance-trips/active/", ActiveTripView.as_view(), name="ambulance-trip-active"),
    path("ambulance-trips/<uuid:pk>/", TripDetailView.as_view(), name="ambulance-trip-detail"),
    path(
        "ambulance-trips/<uuid:pk>/cancel/",
        TripCancelView.as_view(),
        name="ambulance-trip-cancel",
    ),
    path(
        "ambulance-trips/<uuid:pk>/rate/",
        TripRateView.as_view(),
        name="ambulance-trip-rate",
    ),
    path("driver/me/", DriverMeView.as_view(), name="driver-me"),
    path("driver/status/", DriverStatusView.as_view(), name="driver-status"),
    path("driver/location/", DriverLocationView.as_view(), name="driver-location"),
    path(
        "driver/offers/<uuid:pk>/accept/",
        DriverOfferAcceptView.as_view(),
        name="driver-offer-accept",
    ),
    path(
        "driver/offers/<uuid:pk>/reject/",
        DriverOfferRejectView.as_view(),
        name="driver-offer-reject",
    ),
    path(
        "driver/trips/<uuid:pk>/status/",
        DriverTripStatusView.as_view(),
        name="driver-trip-status",
    ),
    path(
        "driver/trips/<uuid:pk>/cancel/",
        DriverTripCancelView.as_view(),
        name="driver-trip-cancel",
    ),
    path("driver/trips/", DriverTripHistoryView.as_view(), name="driver-trip-history"),
]
