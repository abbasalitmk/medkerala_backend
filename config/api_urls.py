from django.urls import include, path

urlpatterns = [
    path("", include("apps.core.urls")),
    path("", include("apps.locations.urls")),
    path("", include("apps.accounts.urls")),
    path("", include("apps.hospitals.urls")),
    path("", include("apps.donors.urls")),
    path("", include("apps.ambulances.urls")),
    path("", include("apps.emergencies.urls")),
    path("", include("apps.notifications.urls")),
]
