from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.core.geo import parse_location_query
from apps.core.serializers import BLOOD_GROUP_DISPLAY_TO_DB
from apps.core.throttles import BloodRequestCreateThrottle, DonorSearchThrottle
from apps.donors import selectors, services
from apps.donors.eligibility import check_eligibility
from apps.donors.models import BloodRequest, Donation, DonorProfile, DonorResponse
from apps.donors.serializers import (
    BloodRequestCancelSerializer,
    BloodRequestCreateSerializer,
    BloodRequestDetailSerializer,
    BloodRequestFulfilSerializer,
    BloodRequestRespondSerializer,
    DonationSerializer,
    DonorProfileSerializer,
    DonorRegisterSerializer,
    DonorResponseItemSerializer,
    DonorUpdateSerializer,
    PublicDonorSearchSerializer,
)
from apps.hospitals.serializers import HospitalMiniSerializer


def _get_donor_or_404(user) -> DonorProfile:
    donor = getattr(user, "donor_profile", None)
    if donor is None or donor.consent_given_at is None:
        raise DomainError("NOT_FOUND", "Donor profile not found.", status.HTTP_404_NOT_FOUND)
    return donor


class DonorMeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Donors"],
        summary="Get my donor profile",
        responses={200: DonorProfileSerializer},
    )
    def get(self, request):
        donor = _get_donor_or_404(request.user)
        return Response(DonorProfileSerializer(donor).data)

    @extend_schema(
        tags=["Donors"],
        summary="Register as a blood donor",
        request=DonorRegisterSerializer,
        responses={201: DonorProfileSerializer},
    )
    def post(self, request):
        if getattr(request.user, "is_guest", False):
            raise DomainError(
                "NOT_AUTHENTICATED",
                "Please sign in or create an account to register as a blood donor.",
                status.HTTP_401_UNAUTHORIZED,
            )
        serializer = DonorRegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        donor = services.register_donor(request.user, serializer.validated_data)
        return Response(DonorProfileSerializer(donor).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        tags=["Donors"],
        summary="Update my donor profile",
        request=DonorUpdateSerializer,
        responses={200: DonorProfileSerializer},
    )
    def patch(self, request):
        donor = _get_donor_or_404(request.user)
        serializer = DonorUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = services.update_donor_profile(donor, serializer.validated_data)
        return Response(DonorProfileSerializer(updated).data)

    @extend_schema(tags=["Donors"], summary="Unregister as blood donor", responses={204: None})
    def delete(self, request):
        donor = _get_donor_or_404(request.user)
        services.unregister_donor(donor)
        return Response(status=status.HTTP_204_NO_CONTENT)


class DonorEligibilityView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Donors"], summary="Check blood donation eligibility")
    def get(self, request):
        donor = getattr(request.user, "donor_profile", None)
        elig = check_eligibility(
            request.user,
            weight_kg=donor.weight_kg if donor else None,
            last_donation_date=donor.last_donation_date if donor else None,
        )
        return Response(
            {
                "is_eligible": elig.is_eligible,
                "next_eligible_date": elig.next_eligible_date.isoformat(),
                "reasons": elig.reasons,
            }
        )


class DonorDonationsView(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DonationSerializer

    def get_queryset(self):
        donor = _get_donor_or_404(self.request.user)
        return Donation.objects.filter(donor=donor)

    @extend_schema(tags=["Donors"], summary="List my blood donations")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        tags=["Donors"],
        summary="Log a blood donation",
        request=DonationSerializer,
        responses={201: DonationSerializer},
    )
    def post(self, request):
        donor = _get_donor_or_404(request.user)
        serializer = DonationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        donation = services.log_donation(donor, serializer.validated_data)
        return Response(DonationSerializer(donation).data, status=status.HTTP_201_CREATED)


class PublicDonorSearchView(ListAPIView):
    permission_classes = [AllowAny]
    throttle_classes = [DonorSearchThrottle]
    serializer_class = PublicDonorSearchSerializer

    def get_queryset(self):
        raw_group = (self.request.query_params.get("blood_group") or "").strip().upper()
        db_group = BLOOD_GROUP_DISPLAY_TO_DB.get(raw_group, raw_group)
        if db_group not in BLOOD_GROUP_DISPLAY_TO_DB.values():
            raise DomainError(
                "VALIDATION_ERROR",
                "Valid blood_group query parameter is required.",
                status.HTTP_400_BAD_REQUEST,
                {"blood_group": ["Specify a valid blood group (e.g. O+, AB-)."]},
            )
        point = parse_location_query(self.request, required=True)
        radius_km = int(self.request.query_params.get("radius_km") or 10)
        return selectors.search_public_donors(db_group, point, radius_km=radius_km)

    @extend_schema(tags=["Donors"], summary="Privacy-safe donor availability search")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class BloodRequestListCreateView(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = BloodRequestDetailSerializer

    def get_throttles(self):
        if self.request.method == "POST":
            return [BloodRequestCreateThrottle()]
        return super().get_throttles()

    def get_queryset(self):
        qs = (
            BloodRequest.objects.filter(requester=self.request.user)
            .select_related("hospital", "district")
            .annotate(
                accepted_count_annotated=Count(
                    "responses",
                    filter=Q(
                        responses__status__in=[
                            DonorResponse.Status.ACCEPTED,
                            DonorResponse.Status.DONATED,
                        ]
                    ),
                )
            )
        )
        req_status = self.request.query_params.get("status")
        if req_status:
            qs = qs.filter(status=req_status)
        return qs

    @extend_schema(tags=["Blood Requests"], summary="List my blood requests")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        tags=["Blood Requests"],
        summary="Create a blood request and notify compatible donors",
        request=BloodRequestCreateSerializer,
        responses={201: BloodRequestDetailSerializer},
    )
    def post(self, request):
        serializer = BloodRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        blood_req = services.create_blood_request(request.user, serializer.validated_data)
        return Response(
            BloodRequestDetailSerializer(blood_req, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class NearbyBloodRequestsView(ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = BloodRequestDetailSerializer

    def get_queryset(self):
        user = self.request.user
        donor = getattr(user, "donor_profile", None) if user and user.is_authenticated else None
        point = parse_location_query(self.request, required=False) or (
            donor.location if donor is not None else None
        )
        if donor is not None and donor.consent_given_at is not None and point is not None:
            return selectors.nearby_blood_requests_for_donor(donor, point)
        qs = BloodRequest.objects.filter(status=BloodRequest.Status.OPEN).select_related(
            "hospital", "district"
        )
        if point is not None:
            from django.contrib.gis.db.models.functions import Distance
            from django.contrib.gis.measure import D

            qs = (
                qs.filter(location__dwithin=(point, D(km=50)))
                .annotate(distance=Distance("location", point))
                .order_by("distance")
            )
        else:
            qs = qs.order_by("-created_at")
        return qs[:30]

    @extend_schema(
        tags=["Blood Requests"],
        summary="List nearby compatible blood requests for donor",
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class BloodRequestDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Blood Requests"],
        summary="Get blood request detail",
        responses={200: BloodRequestDetailSerializer},
    )
    def get(self, request, pk):
        blood_req = get_object_or_404(
            BloodRequest.objects.select_related("hospital", "district"),
            pk=pk,
        )
        return Response(BloodRequestDetailSerializer(blood_req, context={"request": request}).data)


class BloodRequestCancelView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Blood Requests"],
        summary="Cancel a blood request",
        request=BloodRequestCancelSerializer,
        responses={200: BloodRequestDetailSerializer},
    )
    def post(self, request, pk):
        serializer = BloodRequestCancelSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        blood_req = services.cancel_blood_request(
            request.user,
            pk,
            reason=serializer.validated_data.get("reason", ""),
        )
        return Response(BloodRequestDetailSerializer(blood_req, context={"request": request}).data)


class BloodRequestFulfilView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Blood Requests"],
        summary="Mark blood request fulfilled or partially fulfilled",
        request=BloodRequestFulfilSerializer,
        responses={200: BloodRequestDetailSerializer},
    )
    def post(self, request, pk):
        serializer = BloodRequestFulfilSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        blood_req = services.fulfil_blood_request(
            request.user,
            pk,
            serializer.validated_data["units_fulfilled"],
            serializer.validated_data.get("donor_response_ids"),
        )
        return Response(BloodRequestDetailSerializer(blood_req, context={"request": request}).data)


class BloodRequestRespondView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Blood Requests"],
        summary="Donor accept or decline blood request",
        request=BloodRequestRespondSerializer,
    )
    def post(self, request, pk):
        serializer = BloodRequestRespondSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        resp = services.respond_to_blood_request(
            request.user,
            pk,
            serializer.validated_data["action"],
            reason=serializer.validated_data.get("reason", ""),
        )
        blood_req = resp.blood_request
        payload = {"status": resp.status}
        if resp.status == DonorResponse.Status.ACCEPTED:
            payload.update(
                {
                    "contact_name": blood_req.contact_name,
                    "contact_phone": blood_req.contact_phone,
                    "hospital": (
                        HospitalMiniSerializer(blood_req.hospital).data
                        if blood_req.hospital
                        else None
                    ),
                    "location": {
                        "lat": round(blood_req.location.y, 6),
                        "lng": round(blood_req.location.x, 6),
                    },
                }
            )
        return Response(payload)


class BloodRequestResponsesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Blood Requests"],
        summary="List donor responses for requester's blood request",
        responses={200: DonorResponseItemSerializer(many=True)},
    )
    def get(self, request, pk):
        blood_req = get_object_or_404(BloodRequest, pk=pk)
        if blood_req.requester_id != request.user.id and not request.user.is_platform_admin:
            raise DomainError(
                "PERMISSION_DENIED",
                "Only the requester can view donor responses.",
                status.HTTP_403_FORBIDDEN,
            )
        responses = blood_req.responses.select_related("donor", "donor__user").all()
        return Response(DonorResponseItemSerializer(responses, many=True).data)
