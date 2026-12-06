from django.urls import path

from apps.hospitals.views import (
    BloodBankListView,
    FacilityListView,
    HospitalBedsUpdateView,
    HospitalBloodStockUpdateView,
    HospitalDetailView,
    HospitalFacilitiesUpdateView,
    HospitalListView,
    HospitalRegisterView,
    SpecialtyListView,
)

urlpatterns = [
    path("specialties/", SpecialtyListView.as_view(), name="specialty-list"),
    path("facilities/", FacilityListView.as_view(), name="facility-list"),
    path("hospitals/", HospitalListView.as_view(), name="hospital-list"),
    path("hospitals/register/", HospitalRegisterView.as_view(), name="hospital-register"),
    path("hospitals/<uuid:pk>/", HospitalDetailView.as_view(), name="hospital-detail"),
    path(
        "hospitals/<uuid:pk>/beds/",
        HospitalBedsUpdateView.as_view(),
        name="hospital-beds-update",
    ),
    path(
        "hospitals/<uuid:pk>/facilities/",
        HospitalFacilitiesUpdateView.as_view(),
        name="hospital-facilities-update",
    ),
    path(
        "hospitals/<uuid:pk>/blood-stock/",
        HospitalBloodStockUpdateView.as_view(),
        name="hospital-blood-stock-update",
    ),
    path("blood-banks/", BloodBankListView.as_view(), name="blood-bank-list"),
]
