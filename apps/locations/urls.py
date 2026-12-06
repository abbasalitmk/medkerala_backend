from django.urls import path

from apps.locations.views import DistrictListView, ReverseGeocodeView

urlpatterns = [
    path("districts/", DistrictListView.as_view(), name="district-list"),
    path("geocode/reverse/", ReverseGeocodeView.as_view(), name="reverse-geocode"),
]
