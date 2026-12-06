from django.core.cache import cache
from django.shortcuts import get_object_or_404
from django.utils.translation import get_language
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.core.geo import parse_location_query
from apps.core.permissions import HospitalStaffObjectPermission
from apps.hospitals import selectors, services
from apps.hospitals.models import Facility, Hospital, HospitalStaff, Specialty
from apps.hospitals.serializers import (
    BedAvailabilitySerializer,
    BedInputSerializer,
    BloodBankListSerializer,
    BloodStockInputSerializer,
    BloodStockSerializer,
    FacilityInputSerializer,
    FacilitySerializer,
    HospitalDetailSerializer,
    HospitalFacilityReadSerializer,
    HospitalListSerializer,
    HospitalUpdateSerializer,
    SpecialtySerializer,
)

MASTER_CACHE_TTL = 60 * 60 * 6


class SpecialtyListView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "anon"

    @extend_schema(
        tags=["Master Data"],
        summary="List medical specialties",
        responses={200: SpecialtySerializer(many=True)},
    )
    def get(self, request):
        lang = (get_language() or "en")[:2]
        cache_key = f"specialties:list:{lang}"
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached)
        data = SpecialtySerializer(Specialty.objects.filter(is_active=True), many=True).data
        cache.set(cache_key, data, timeout=MASTER_CACHE_TTL)
        return Response(data)


class FacilityListView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "anon"

    @extend_schema(
        tags=["Master Data"],
        summary="List hospital facilities",
        responses={200: FacilitySerializer(many=True)},
    )
    def get(self, request):
        lang = (get_language() or "en")[:2]
        cache_key = f"facilities:list:{lang}"
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached)
        data = FacilitySerializer(Facility.objects.all(), many=True).data
        cache.set(cache_key, data, timeout=MASTER_CACHE_TTL)
        return Response(data)


class HospitalListView(ListAPIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "anon"
    serializer_class = HospitalListSerializer

    def get_queryset(self):
        point = parse_location_query(self.request, required=False)
        district = self.request.query_params.get("district")
        if point is None and not district:
            raise DomainError(
                "VALIDATION_ERROR",
                "Either lat/lng or district is required.",
                status.HTTP_400_BAD_REQUEST,
                {"location": ["Provide lat and lng query params, or a district code."]},
            )
        return selectors.search_hospitals(self.request.query_params, point=point)

    @extend_schema(tags=["Hospitals"], summary="Search nearby or district hospitals")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class HospitalDetailView(APIView):
    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [HospitalStaffObjectPermission()]

    @extend_schema(
        tags=["Hospitals"],
        summary="Get hospital detail",
        responses={200: HospitalDetailSerializer},
    )
    def get(self, request, pk):
        point = parse_location_query(request, required=False)
        hospital = get_object_or_404(selectors.get_hospital_detail_queryset(point=point), pk=pk)
        return Response(HospitalDetailSerializer(hospital, context={"request": request}).data)

    @extend_schema(
        tags=["Hospitals"],
        summary="Update hospital profile (hospital_admin only)",
        request=HospitalUpdateSerializer,
        responses={200: HospitalDetailSerializer},
    )
    def patch(self, request, pk):
        hospital = get_object_or_404(Hospital, pk=pk)
        self.check_object_permissions(request, hospital)
        membership = getattr(request.user, "hospital_membership", None)
        if membership is None or membership.staff_role != HospitalStaff.StaffRole.HOSPITAL_ADMIN:
            raise DomainError(
                "PERMISSION_DENIED",
                "Only hospital admins can update hospital profile.",
                status.HTTP_403_FORBIDDEN,
            )

        serializer = HospitalUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = services.update_hospital_profile(
            hospital,
            request.user,
            serializer.validated_data,
            request=request,
        )
        detail = selectors.get_hospital_detail_queryset().get(pk=updated.pk)
        return Response(HospitalDetailSerializer(detail, context={"request": request}).data)


class HospitalBedsUpdateView(APIView):
    permission_classes = [HospitalStaffObjectPermission]

    @extend_schema(
        tags=["Hospitals"],
        summary="Update hospital bed availability",
        request=BedInputSerializer(many=True),
        responses={200: BedAvailabilitySerializer(many=True)},
    )
    def put(self, request, pk):
        hospital = get_object_or_404(Hospital, pk=pk)
        self.check_object_permissions(request, hospital)
        serializer = BedInputSerializer(data=request.data, many=True)
        serializer.is_valid(raise_exception=True)
        beds = services.set_beds(hospital, request.user, serializer.validated_data, request=request)
        return Response(BedAvailabilitySerializer(beds, many=True).data)


class HospitalFacilitiesUpdateView(APIView):
    permission_classes = [HospitalStaffObjectPermission]

    @extend_schema(
        tags=["Hospitals"],
        summary="Update hospital facilities and antidote stock",
        request=FacilityInputSerializer(many=True),
        responses={200: HospitalFacilityReadSerializer(many=True)},
    )
    def put(self, request, pk):
        hospital = get_object_or_404(Hospital, pk=pk)
        self.check_object_permissions(request, hospital)
        serializer = FacilityInputSerializer(data=request.data, many=True)
        serializer.is_valid(raise_exception=True)
        items = services.set_facilities(
            hospital,
            request.user,
            serializer.validated_data,
            request=request,
        )
        return Response(HospitalFacilityReadSerializer(items, many=True).data)


class HospitalBloodStockUpdateView(APIView):
    permission_classes = [HospitalStaffObjectPermission]

    @extend_schema(
        tags=["Hospitals"],
        summary="Update hospital blood bank stock",
        request=BloodStockInputSerializer(many=True),
        responses={200: BloodStockSerializer(many=True)},
    )
    def put(self, request, pk):
        hospital = get_object_or_404(Hospital, pk=pk)
        self.check_object_permissions(request, hospital)
        serializer = BloodStockInputSerializer(data=request.data, many=True)
        serializer.is_valid(raise_exception=True)
        stock = services.set_blood_stock(
            hospital,
            request.user,
            serializer.validated_data,
            request=request,
        )
        return Response(BloodStockSerializer(stock, many=True).data)


class BloodBankListView(ListAPIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "anon"
    serializer_class = BloodBankListSerializer

    def get_queryset(self):
        point = parse_location_query(self.request, required=False)
        return selectors.search_blood_banks(self.request.query_params, point=point)

    @extend_schema(tags=["Hospitals"], summary="List blood banks and stock")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)
