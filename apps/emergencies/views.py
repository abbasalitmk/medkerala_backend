from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.core.geo import parse_location_query
from apps.core.models import AppSetting
from apps.core.permissions import IsHospitalStaff
from apps.core.throttles import SosThrottle
from apps.emergencies import selectors, services
from apps.emergencies.models import (
    EmergencyHospitalAlert,
    EmergencyRequest,
    EmergencyType,
    Helpline,
)
from apps.emergencies.serializers import (
    AlertRespondSerializer,
    EmergencyCancelSerializer,
    EmergencyCreateSerializer,
    EmergencyDetailSerializer,
    EmergencyHospitalAlertSerializer,
    EmergencyPhotoSerializer,
    EmergencyTypeSerializer,
    HelplineSerializer,
    SuitableHospitalSerializer,
)


class EmergencyTypeListView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "anon"

    @extend_schema(
        tags=["Emergencies"],
        summary="List emergency types with bilingual first-aid guidance",
        responses={200: EmergencyTypeSerializer(many=True)},
    )
    def get(self, request):
        qs = EmergencyType.objects.filter(is_active=True).prefetch_related("required_facilities")
        return Response(EmergencyTypeSerializer(qs, many=True, context={"request": request}).data)


class EmergencyTypeHospitalsView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "anon"

    @extend_schema(
        tags=["Emergencies"],
        summary="Find hospitals suitable for an emergency type",
        responses={200: SuitableHospitalSerializer(many=True)},
    )
    def get(self, request, code: str):
        em_type = get_object_or_404(EmergencyType, code=code.upper(), is_active=True)
        point = parse_location_query(request, required=True)
        hospitals, is_partial = selectors.suitable_hospitals(em_type, point)
        data = SuitableHospitalSerializer(
            hospitals,
            many=True,
            context={"request": request},
        ).data
        resp = Response(data)
        if is_partial:
            resp["X-Partial-Match"] = "true"
        return resp


class HelplineListView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "anon"

    @extend_schema(
        tags=["Master Data"],
        summary="List statewide and district emergency helplines",
        responses={200: HelplineSerializer(many=True)},
    )
    def get(self, request):
        qs = Helpline.objects.filter(is_active=True).select_related("district")
        dist = request.query_params.get("district")
        if dist:
            qs = qs.filter(Q(district__isnull=True) | Q(district__code__iexact=dist))
        point = parse_location_query(request, required=False)
        if point is not None:
            from django.contrib.gis.db.models.functions import Distance
            from django.db.models import Case, IntegerField, Value, When

            qs = qs.annotate(
                is_district_specific=Case(
                    When(district__isnull=True, then=Value(0)),
                    default=Value(1),
                    output_field=IntegerField(),
                ),
                district_distance=Distance("district__centroid", point),
            ).order_by("is_district_specific", "district_distance", "priority", "name_en")
        return Response(HelplineSerializer(qs, many=True).data)


class EmergencyListCreateView(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = EmergencyDetailSerializer

    def get_throttles(self):
        if self.request.method == "POST":
            return [SosThrottle()]
        return super().get_throttles()

    def get_queryset(self):
        return (
            EmergencyRequest.objects.filter(user=self.request.user)
            .select_related("emergency_type")
            .prefetch_related("alerts__hospital", "trips")
        )

    @extend_schema(tags=["Emergencies"], summary="List my SOS history")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        tags=["Emergencies"],
        summary="Trigger one-tap SOS emergency alert",
        request=EmergencyCreateSerializer,
        responses={201: EmergencyDetailSerializer},
    )
    def post(self, request):
        serializer = EmergencyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sos, _ = services.create_sos(request.user, serializer.validated_data)
        sos = (
            EmergencyRequest.objects.select_related("emergency_type")
            .prefetch_related("alerts__hospital", "trips")
            .get(pk=sos.pk)
        )
        return Response(EmergencyDetailSerializer(sos).data, status=status.HTTP_201_CREATED)


class ActiveEmergencyView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Emergencies"],
        summary="Get user's active SOS or 204",
        responses={200: EmergencyDetailSerializer, 204: None},
    )
    def get(self, request):
        sos = (
            EmergencyRequest.objects.filter(
                user=request.user,
                status__in=EmergencyRequest.ACTIVE_STATUSES,
            )
            .select_related("emergency_type")
            .prefetch_related("alerts__hospital", "trips")
            .first()
        )
        if sos is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(EmergencyDetailSerializer(sos).data)


class EmergencyDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Emergencies"],
        summary="Get SOS detail",
        responses={200: EmergencyDetailSerializer},
    )
    def get(self, request, pk):
        sos = get_object_or_404(
            EmergencyRequest.objects.select_related("emergency_type").prefetch_related(
                "alerts__hospital", "trips"
            ),
            pk=pk,
        )
        is_owner = sos.user_id == request.user.id
        membership = getattr(request.user, "hospital_membership", None)
        is_alerted_staff = bool(
            membership
            and membership.is_active
            and sos.alerts.filter(hospital_id=membership.hospital_id).exists()
        )
        if not (is_owner or is_alerted_staff or request.user.is_platform_admin):
            raise DomainError("PERMISSION_DENIED", "Access denied.", status.HTTP_403_FORBIDDEN)
        return Response(EmergencyDetailSerializer(sos).data)


class EmergencyCancelView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Emergencies"],
        summary="Cancel active SOS",
        request=EmergencyCancelSerializer,
        responses={200: EmergencyDetailSerializer},
    )
    def post(self, request, pk):
        serializer = EmergencyCancelSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        sos = services.cancel_sos(
            request.user,
            pk,
            reason=serializer.validated_data.get("reason", ""),
        )
        return Response(EmergencyDetailSerializer(sos).data)


class EmergencyResolveView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Emergencies"],
        summary="Mark active SOS resolved (I am safe now)",
        responses={200: EmergencyDetailSerializer},
    )
    def post(self, request, pk):
        sos = services.resolve_sos(request.user, pk)
        return Response(EmergencyDetailSerializer(sos).data)


class EmergencyPhotoView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Emergencies"],
        summary="Upload optional SOS scene photo (feature-flagged)",
        request=EmergencyPhotoSerializer,
    )
    def post(self, request, pk):
        if not AppSetting.get_solo().feature_sos_photo:
            raise DomainError(
                "PERMISSION_DENIED",
                "SOS photo uploads are currently disabled.",
                status.HTTP_403_FORBIDDEN,
            )
        sos = get_object_or_404(EmergencyRequest, pk=pk, user=request.user)
        serializer = EmergencyPhotoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sos.photo = serializer.validated_data["photo"]
        sos.save(update_fields=["photo", "updated_at"])
        return Response({"photo_url": request.build_absolute_uri(sos.photo.url)})


class HospitalAlertListView(ListAPIView):
    permission_classes = [IsHospitalStaff]
    serializer_class = EmergencyHospitalAlertSerializer

    def get_queryset(self):
        membership = getattr(self.request.user, "hospital_membership", None)
        if membership is None or not membership.is_active:
            return EmergencyHospitalAlert.objects.none()
        qs = EmergencyHospitalAlert.objects.filter(
            hospital_id=membership.hospital_id
        ).select_related("hospital", "emergency__emergency_type", "emergency__user")
        statuses = self.request.query_params.get("status")
        if statuses:
            qs = qs.filter(status__in=[s.strip() for s in statuses.split(",") if s.strip()])
        return qs.order_by("-created_at")

    @extend_schema(tags=["Hospital Alerts"], summary="List SOS alerts for staff hospital")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class HospitalAlertSeenView(APIView):
    permission_classes = [IsHospitalStaff]

    @extend_schema(
        tags=["Hospital Alerts"],
        summary="Mark hospital SOS alert as seen",
        responses={200: EmergencyHospitalAlertSerializer},
    )
    def post(self, request, pk):
        alert = services.mark_alert_seen(request.user, pk)
        return Response(EmergencyHospitalAlertSerializer(alert).data)


class HospitalAlertRespondView(APIView):
    permission_classes = [IsHospitalStaff]

    @extend_schema(
        tags=["Hospital Alerts"],
        summary="Accept or decline hospital SOS alert",
        request=AlertRespondSerializer,
        responses={200: EmergencyHospitalAlertSerializer},
    )
    def post(self, request, pk):
        serializer = AlertRespondSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        alert = services.respond_hospital_alert(
            request.user,
            pk,
            serializer.validated_data["action"],
            note=serializer.validated_data.get("note", ""),
        )
        return Response(EmergencyHospitalAlertSerializer(alert).data)
