from django.urls import path

from apps.donors.views import (
    BloodRequestCancelView,
    BloodRequestDetailView,
    BloodRequestFulfilView,
    BloodRequestListCreateView,
    BloodRequestRespondView,
    BloodRequestResponsesView,
    DonorDonationsView,
    DonorEligibilityView,
    DonorMeView,
    NearbyBloodRequestsView,
    PublicDonorSearchView,
)

urlpatterns = [
    path("donors/me/", DonorMeView.as_view(), name="donor-me"),
    path("donors/me/eligibility/", DonorEligibilityView.as_view(), name="donor-eligibility"),
    path("donors/me/donations/", DonorDonationsView.as_view(), name="donor-donations"),
    path("donors/search/", PublicDonorSearchView.as_view(), name="donor-search"),
    path("blood-requests/", BloodRequestListCreateView.as_view(), name="blood-request-list"),
    path(
        "blood-requests/nearby/",
        NearbyBloodRequestsView.as_view(),
        name="blood-request-nearby",
    ),
    path(
        "blood-requests/<uuid:pk>/",
        BloodRequestDetailView.as_view(),
        name="blood-request-detail",
    ),
    path(
        "blood-requests/<uuid:pk>/cancel/",
        BloodRequestCancelView.as_view(),
        name="blood-request-cancel",
    ),
    path(
        "blood-requests/<uuid:pk>/fulfil/",
        BloodRequestFulfilView.as_view(),
        name="blood-request-fulfil",
    ),
    path(
        "blood-requests/<uuid:pk>/respond/",
        BloodRequestRespondView.as_view(),
        name="blood-request-respond",
    ),
    path(
        "blood-requests/<uuid:pk>/responses/",
        BloodRequestResponsesView.as_view(),
        name="blood-request-responses",
    ),
]
