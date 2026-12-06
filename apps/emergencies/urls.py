from django.urls import path

from apps.emergencies.views import (
    ActiveEmergencyView,
    EmergencyCancelView,
    EmergencyDetailView,
    EmergencyListCreateView,
    EmergencyPhotoView,
    EmergencyResolveView,
    EmergencyTypeHospitalsView,
    EmergencyTypeListView,
    HelplineListView,
    HospitalAlertListView,
    HospitalAlertRespondView,
    HospitalAlertSeenView,
)

urlpatterns = [
    path("emergency-types/", EmergencyTypeListView.as_view(), name="emergency-type-list"),
    path(
        "emergency-types/<str:code>/hospitals/",
        EmergencyTypeHospitalsView.as_view(),
        name="emergency-type-hospitals",
    ),
    path("helplines/", HelplineListView.as_view(), name="helpline-list"),
    path("emergencies/", EmergencyListCreateView.as_view(), name="emergency-list-create"),
    path("emergencies/active/", ActiveEmergencyView.as_view(), name="emergency-active"),
    path("emergencies/<uuid:pk>/", EmergencyDetailView.as_view(), name="emergency-detail"),
    path("emergencies/<uuid:pk>/cancel/", EmergencyCancelView.as_view(), name="emergency-cancel"),
    path(
        "emergencies/<uuid:pk>/resolve/",
        EmergencyResolveView.as_view(),
        name="emergency-resolve",
    ),
    path("emergencies/<uuid:pk>/photo/", EmergencyPhotoView.as_view(), name="emergency-photo"),
    path("hospital/alerts/", HospitalAlertListView.as_view(), name="hospital-alert-list"),
    path(
        "hospital/alerts/<uuid:pk>/seen/",
        HospitalAlertSeenView.as_view(),
        name="hospital-alert-seen",
    ),
    path(
        "hospital/alerts/<uuid:pk>/respond/",
        HospitalAlertRespondView.as_view(),
        name="hospital-alert-respond",
    ),
]
