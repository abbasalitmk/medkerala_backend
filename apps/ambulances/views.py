from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ambulances import selectors, services
from apps.ambulances.models import AmbulanceTrip, TripOffer
from apps.ambulances.serializers import (
    AmbulanceMiniSerializer,
    DriverLocationSerializer,
    DriverStatusSerializer,
    DriverTripStatusSerializer,
    NearbyAmbulanceSerializer,
    TripCancelSerializer,
    TripCreateSerializer,
    TripDetailSerializer,
    TripOfferSerializer,
    TripRateSerializer,
)
from apps.core.exceptions import DomainError
from apps.core.geo import parse_location_query
from apps.core.permissions import IsDriver, IsTripParticipant
from apps.core.throttles import DriverLocationThrottle


class NearbyAmbulancesView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Ambulances"],
        summary="List nearby available ambulances",
        responses={200: NearbyAmbulanceSerializer(many=True)},
    )
    def get(self, request):
        point = parse_location_query(request, required=True)
        radius_km = int(request.query_params.get("radius_km") or 15)
        vehicle_type = request.query_params.get("vehicle_type")
        qs = selectors.find_nearby_ambulances(
            point,
            radius_km=radius_km,
            vehicle_type=vehicle_type,
            limit=30,
        )
        return Response(NearbyAmbulanceSerializer(qs, many=True).data)


class TripListCreateView(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TripDetailSerializer

    def get_queryset(self):
        return AmbulanceTrip.objects.filter(requester=self.request.user).select_related(
            "ambulance__provider",
            "ambulance__driver",
            "destination_hospital",
        )

    @extend_schema(tags=["Ambulances"], summary="List my ambulance trips")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        tags=["Ambulances"],
        summary="Book an ambulance",
        request=TripCreateSerializer,
        responses={201: TripDetailSerializer},
    )
    def post(self, request):
        serializer = TripCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        trip = services.create_trip(request.user, serializer.validated_data)
        return Response(TripDetailSerializer(trip).data, status=status.HTTP_201_CREATED)


class ActiveTripView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Ambulances"],
        summary="Get current active ambulance trip",
        responses={200: TripDetailSerializer, 204: None},
    )
    def get(self, request):
        trip = (
            AmbulanceTrip.objects.filter(
                requester=request.user,
                status__in=AmbulanceTrip.ACTIVE_STATUSES,
            )
            .select_related("ambulance__provider", "ambulance__driver", "destination_hospital")
            .first()
        )
        if trip is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(TripDetailSerializer(trip).data)


class TripDetailView(APIView):
    permission_classes = [IsAuthenticated, IsTripParticipant]

    @extend_schema(
        tags=["Ambulances"],
        summary="Get ambulance trip detail",
        responses={200: TripDetailSerializer},
    )
    def get(self, request, pk):
        trip = get_object_or_404(
            AmbulanceTrip.objects.select_related(
                "ambulance__provider",
                "ambulance__driver",
                "destination_hospital",
            ),
            pk=pk,
        )
        if not request.user.is_platform_admin:
            self.check_object_permissions(request, trip)
        return Response(TripDetailSerializer(trip).data)


class TripCancelView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Ambulances"],
        summary="Cancel an ambulance trip",
        request=TripCancelSerializer,
        responses={200: TripDetailSerializer},
    )
    def post(self, request, pk):
        serializer = TripCancelSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        trip = services.cancel_trip(
            request.user,
            pk,
            reason=serializer.validated_data.get("reason", ""),
        )
        return Response(TripDetailSerializer(trip).data)


class TripRateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Ambulances"],
        summary="Rate a completed ambulance trip",
        request=TripRateSerializer,
        responses={200: TripDetailSerializer},
    )
    def post(self, request, pk):
        serializer = TripRateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        trip = services.rate_trip(
            request.user,
            pk,
            serializer.validated_data["rating"],
            serializer.validated_data.get("comment", ""),
        )
        return Response(TripDetailSerializer(trip).data)


class DriverMeView(APIView):
    permission_classes = [IsDriver]

    @extend_schema(tags=["Driver"], summary="Get driver status, assigned ambulance, active trip")
    def get(self, request):
        ambulance = getattr(request.user, "assigned_ambulance", None)
        if ambulance is None:
            raise DomainError(
                "NOT_FOUND",
                "No ambulance assigned to this driver.",
                status.HTTP_404_NOT_FOUND,
            )
        active_trip = (
            AmbulanceTrip.objects.filter(
                ambulance=ambulance,
                status__in=AmbulanceTrip.ACTIVE_STATUSES,
            )
            .select_related("ambulance__provider", "ambulance__driver", "destination_hospital")
            .first()
        )
        pending_offer = (
            TripOffer.objects.filter(
                ambulance=ambulance,
                status=TripOffer.Status.PENDING,
                expires_at__gt=timezone.now(),
            )
            .select_related("trip__destination_hospital", "trip__emergency__emergency_type")
            .first()
        )
        return Response(
            {
                "ambulance": AmbulanceMiniSerializer(ambulance).data,
                "status": ambulance.status,
                "active_trip": TripDetailSerializer(active_trip).data if active_trip else None,
                "pending_offer": TripOfferSerializer(pending_offer).data if pending_offer else None,
            }
        )


class DriverStatusView(APIView):
    permission_classes = [IsDriver]

    @extend_schema(
        tags=["Driver"],
        summary="Set driver online (available) or offline",
        request=DriverStatusSerializer,
    )
    def post(self, request):
        serializer = DriverStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ambulance = services.set_driver_status(
            request.user,
            serializer.validated_data["status"],
            location=serializer.validated_data.get("location"),
        )
        return Response({"status": ambulance.status})


class DriverLocationView(APIView):
    permission_classes = [IsDriver]
    throttle_classes = [DriverLocationThrottle]

    @extend_schema(
        tags=["Driver"],
        summary="Update driver location (HTTP fallback)",
        request=DriverLocationSerializer,
        responses={204: None},
    )
    def post(self, request):
        serializer = DriverLocationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.update_ambulance_location(
            request.user,
            serializer.validated_data["location"],
            heading=serializer.validated_data.get("heading"),
            speed_kmh=serializer.validated_data.get("speed_kmh"),
            recorded_at=serializer.validated_data.get("recorded_at"),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class DriverOfferAcceptView(APIView):
    permission_classes = [IsDriver]

    @extend_schema(
        tags=["Driver"],
        summary="Accept a trip offer",
        responses={200: TripDetailSerializer},
    )
    def post(self, request, pk):
        trip = services.accept_offer(request.user, pk)
        return Response(TripDetailSerializer(trip).data)


class DriverOfferRejectView(APIView):
    permission_classes = [IsDriver]

    @extend_schema(tags=["Driver"], summary="Reject a trip offer", responses={204: None})
    def post(self, request, pk):
        serializer = TripCancelSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        services.reject_offer(request.user, pk, reason=serializer.validated_data.get("reason", ""))
        return Response(status=status.HTTP_204_NO_CONTENT)


class DriverTripStatusView(APIView):
    permission_classes = [IsDriver]

    @extend_schema(
        tags=["Driver"],
        summary="Advance assigned trip status",
        request=DriverTripStatusSerializer,
        responses={200: TripDetailSerializer},
    )
    def post(self, request, pk):
        serializer = DriverTripStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        trip = services.update_trip_status_by_driver(
            request.user,
            pk,
            serializer.validated_data["status"],
            destination_hospital=serializer.validated_data.get("destination_hospital"),
        )
        return Response(TripDetailSerializer(trip).data)


class DriverTripCancelView(APIView):
    permission_classes = [IsDriver]

    @extend_schema(
        tags=["Driver"],
        summary="Driver cancel before pickup (triggers re-dispatch)",
        request=TripCancelSerializer,
        responses={200: TripDetailSerializer},
    )
    def post(self, request, pk):
        serializer = TripCancelSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        trip = services.cancel_trip(
            request.user,
            pk,
            reason=serializer.validated_data.get("reason", ""),
            by_driver=True,
        )
        return Response(TripDetailSerializer(trip).data)


class DriverTripHistoryView(ListAPIView):
    permission_classes = [IsDriver]
    serializer_class = TripDetailSerializer

    def get_queryset(self):
        return AmbulanceTrip.objects.filter(driver=self.request.user).select_related(
            "ambulance__provider",
            "ambulance__driver",
            "destination_hospital",
        )

    @extend_schema(tags=["Driver"], summary="List driver trip history")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)
