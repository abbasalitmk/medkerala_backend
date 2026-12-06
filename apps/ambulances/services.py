import logging
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.contrib.gis.geos import Point
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from rest_framework import status

from apps.ambulances.models import Ambulance, AmbulanceTrip, TripLocationLog, TripOffer
from apps.ambulances.selectors import find_nearby_ambulances
from apps.core.exceptions import DomainError
from apps.core.maps import compute_route
from apps.notifications.models import Notification
from apps.notifications.services import notify

logger = logging.getLogger(__name__)

OFFER_EXPIRY_SECONDS = 45
DISPATCH_RADII_KM = {1: 10, 2: 25}
MAX_OFFERS_PER_ROUND = 5
DB_LOCATION_THROTTLE_SECONDS = 15


def _publish(group: str, event_type: str, data: dict[str, Any]) -> None:
    try:
        from apps.realtime.events import publish_event

        publish_event(group, event_type, data)
    except Exception:
        logger.debug("Realtime event publish skipped", exc_info=True)


def create_trip(user, data: dict[str, Any], *, emergency=None) -> AmbulanceTrip:
    """Book a new ambulance trip and enqueue dispatch round 1 on commit."""
    if emergency is None:
        has_active = AmbulanceTrip.objects.filter(
            requester=user,
            status__in=AmbulanceTrip.ACTIVE_STATUSES,
        ).exists()
        if has_active:
            raise DomainError(
                "ACTIVE_TRIP_EXISTS",
                "You already have an active ambulance trip.",
                status.HTTP_409_CONFLICT,
            )

    pickup_location: Point = data["pickup_location"]
    dest_hospital = data.get("destination_hospital")
    dest_location = data.get("destination_location") or (
        dest_hospital.location if dest_hospital else None
    )
    dest_address = data.get("destination_address") or (
        dest_hospital.name_en if dest_hospital else ""
    )

    distance_km = None
    eta_seconds = None
    if dest_location is not None:
        route = compute_route(pickup_location, dest_location)
        distance_km = Decimal(str(round(route.distance_km, 2)))
        eta_seconds = route.duration_s

    with transaction.atomic():
        trip = AmbulanceTrip.objects.create(
            requester=user,
            emergency=emergency,
            vehicle_type=data.get("vehicle_type", AmbulanceTrip.VehicleRequestType.ANY),
            pickup_location=pickup_location,
            pickup_address=data.get("pickup_address", ""),
            destination_hospital=dest_hospital,
            destination_location=dest_location,
            destination_address=dest_address,
            patient_name=data.get("patient_name", ""),
            patient_phone=data.get("patient_phone") or (user.phone or ""),
            patient_condition=data.get("patient_condition", ""),
            status=AmbulanceTrip.Status.SEARCHING,
            dispatch_round=0,
            distance_km=distance_km,
            eta_seconds=eta_seconds,
        )

        def _enqueue() -> None:
            from apps.ambulances.tasks import dispatch_round

            dispatch_round.delay(str(trip.id), 1)

        transaction.on_commit(_enqueue)

    return trip


def run_dispatch_round(
    trip_id: str,
    round_no: int,
    *,
    exclude_ambulance_ids: list[str] | None = None,
) -> int:
    """Send offers to up to 5 nearest available ambulances for round 1 or 2."""
    trip = (
        AmbulanceTrip.objects.filter(pk=trip_id)
        .select_related("destination_hospital", "emergency__emergency_type")
        .first()
    )
    if trip is None or trip.status != AmbulanceTrip.Status.SEARCHING:
        return 0

    radius_km = DISPATCH_RADII_KM.get(round_no)
    if radius_km is None:
        mark_no_ambulance_found(trip)
        return 0

    already_offered = list(
        TripOffer.objects.filter(trip=trip).values_list("ambulance_id", flat=True)
    )
    excluded = list(already_offered) + list(exclude_ambulance_ids or [])

    candidates = list(
        find_nearby_ambulances(
            trip.pickup_location,
            radius_km=radius_km,
            vehicle_type=trip.vehicle_type,
            exclude_with_pending_offer=True,
            exclude_ambulance_ids=excluded,
            limit=MAX_OFFERS_PER_ROUND,
        )
    )

    if not candidates:
        next_round = round_no + 1
        if next_round in DISPATCH_RADII_KM:
            return run_dispatch_round(
                trip_id,
                next_round,
                exclude_ambulance_ids=exclude_ambulance_ids,
            )
        mark_no_ambulance_found(trip)
        return 0

    expires_at = timezone.now() + timedelta(seconds=OFFER_EXPIRY_SECONDS)
    offers_created: list[TripOffer] = []
    with transaction.atomic():
        trip.dispatch_round = round_no
        trip.save(update_fields=["dispatch_round", "updated_at"])
        for amb in candidates:
            dist_obj = getattr(amb, "distance", None)
            dist_km = Decimal(str(round(float(dist_obj.km), 2))) if dist_obj else Decimal("0.00")
            offer, created = TripOffer.objects.get_or_create(
                trip=trip,
                ambulance=amb,
                defaults={
                    "round_no": round_no,
                    "distance_km": dist_km,
                    "status": TripOffer.Status.PENDING,
                    "expires_at": expires_at,
                },
            )
            if created:
                offers_created.append(offer)

        def _post_commit() -> None:
            from apps.ambulances.tasks import expire_round

            emergency_code = (
                trip.emergency.emergency_type.code if trip.emergency_id and trip.emergency else None
            )
            for offer in offers_created:
                driver_id = offer.ambulance.driver_id
                if driver_id:
                    offer_payload = {
                        "id": str(offer.id),
                        "trip_id": str(trip.id),
                        "pickup_location": {
                            "lat": round(trip.pickup_location.y, 6),
                            "lng": round(trip.pickup_location.x, 6),
                        },
                        "pickup_address": trip.pickup_address,
                        "patient_condition": trip.patient_condition,
                        "vehicle_type": trip.vehicle_type,
                        "distance_km": float(offer.distance_km),
                        "expires_at": offer.expires_at.isoformat(),
                        "emergency_type": emergency_code,
                    }
                    _publish(f"driver_{driver_id}", "trip.offer", offer_payload)
                    notify(
                        [driver_id],
                        Notification.Type.TRIP_OFFER,
                        "New ambulance trip offer",
                        f"Pickup {offer.distance_km} km away: {trip.pickup_address or 'Nearby'}",
                        data={
                            "offer_id": str(offer.id),
                            "trip_id": str(trip.id),
                            "expires_at": offer.expires_at.isoformat(),
                            "route": f"/driver/offer/{offer.id}",
                        },
                        priority=Notification.Priority.CRITICAL,
                    )

            expire_round.apply_async((str(trip.id), round_no), countdown=OFFER_EXPIRY_SECONDS)

        transaction.on_commit(_post_commit)

    return len(offers_created)


def mark_no_ambulance_found(trip: AmbulanceTrip) -> None:
    """Transition trip to no_ambulance_found and alert user with 108 fallback."""
    if trip.status != AmbulanceTrip.Status.SEARCHING:
        return
    trip.status = AmbulanceTrip.Status.NO_AMBULANCE_FOUND
    trip.save(update_fields=["status", "updated_at"])
    _publish(f"trip_{trip.id}", "trip.status", {"status": trip.status, "eta_seconds": None})
    notify(
        [trip.requester_id],
        Notification.Type.TRIP_STATUS,
        "No ambulance available nearby",
        "No ambulances responded right now. Please call 108 or 112 immediately.",
        data={
            "id": str(trip.id),
            "status": trip.status,
            "route": f"/ambulance/trips/{trip.id}",
        },
        priority=Notification.Priority.CRITICAL,
        title_ml="സമീപത്ത് ആംബുലൻസ് ലഭ്യമല്ല",
        body_ml="ഇപ്പോൾ ആംബുലൻസ് ലഭ്യമല്ല. ദയവായി ഉടൻ 108 അല്ലെങ്കിൽ 112 വിളിക്കുക.",
    )


def run_expire_round(trip_id: str, round_no: int) -> None:
    """Expire pending offers for a round and escalate or fail the trip."""
    with transaction.atomic():
        trip = AmbulanceTrip.objects.select_for_update().filter(pk=trip_id).first()
        if trip is None or trip.status != AmbulanceTrip.Status.SEARCHING:
            return
        if trip.dispatch_round != round_no:
            return

        TripOffer.objects.filter(
            trip=trip,
            round_no=round_no,
            status=TripOffer.Status.PENDING,
        ).update(status=TripOffer.Status.EXPIRED)

    next_round = round_no + 1
    if next_round in DISPATCH_RADII_KM:
        run_dispatch_round(trip_id, next_round)
    else:
        trip.refresh_from_db()
        mark_no_ambulance_found(trip)


def accept_offer(driver, offer_id) -> AmbulanceTrip:
    """Atomically accept a pending trip offer, closing all competing offers."""
    ambulance = getattr(driver, "assigned_ambulance", None)
    if ambulance is None:
        raise DomainError(
            "PERMISSION_DENIED",
            "No ambulance assigned to this driver.",
            status.HTTP_403_FORBIDDEN,
        )

    with transaction.atomic():
        offer = (
            TripOffer.objects.select_for_update()
            .select_related("trip", "ambulance")
            .filter(pk=offer_id, ambulance=ambulance)
            .first()
        )
        if offer is None:
            raise DomainError("NOT_FOUND", "Offer not found.", status.HTTP_404_NOT_FOUND)

        trip = AmbulanceTrip.objects.select_for_update().get(pk=offer.trip_id)
        now = timezone.now()
        if (
            offer.status != TripOffer.Status.PENDING
            or offer.expires_at < now
            or trip.status != AmbulanceTrip.Status.SEARCHING
        ):
            raise DomainError(
                "OFFER_CLOSED",
                "This trip offer is no longer available.",
                status.HTTP_409_CONFLICT,
            )

        offer.status = TripOffer.Status.ACCEPTED
        offer.responded_at = now
        offer.save(update_fields=["status", "responded_at", "updated_at"])

        other_offers = list(
            TripOffer.objects.select_related("ambulance")
            .filter(trip=trip, status=TripOffer.Status.PENDING)
            .exclude(pk=offer.pk)
        )
        TripOffer.objects.filter(id__in=[o.id for o in other_offers]).update(
            status=TripOffer.Status.SUPERSEDED
        )

        eta_seconds = trip.eta_seconds
        if ambulance.current_location is not None:
            route = compute_route(ambulance.current_location, trip.pickup_location)
            eta_seconds = route.duration_s

        trip.ambulance = ambulance
        trip.driver = driver
        trip.status = AmbulanceTrip.Status.ACCEPTED
        trip.accepted_at = now
        trip.eta_seconds = eta_seconds
        trip.save(
            update_fields=[
                "ambulance",
                "driver",
                "status",
                "accepted_at",
                "eta_seconds",
                "updated_at",
            ]
        )

        ambulance.status = Ambulance.Status.ON_TRIP
        ambulance.save(update_fields=["status", "updated_at"])

        def _post_commit() -> None:
            for other in other_offers:
                if other.ambulance.driver_id:
                    _publish(
                        f"driver_{other.ambulance.driver_id}",
                        "trip.offer_closed",
                        {"offer_id": str(other.id)},
                    )
            _publish(
                f"trip_{trip.id}",
                "trip.status",
                {"status": trip.status, "eta_seconds": trip.eta_seconds},
            )
            _publish(
                f"dashboard_provider_{ambulance.provider_id}",
                "trip.status",
                {"trip_id": str(trip.id), "status": trip.status},
            )
            if trip.destination_hospital_id:
                _publish(
                    f"dashboard_hospital_{trip.destination_hospital_id}",
                    "ambulance.incoming",
                    {
                        "trip_id": str(trip.id),
                        "registration_number": ambulance.registration_number,
                        "eta_seconds": trip.eta_seconds,
                    },
                )
            if trip.emergency_id:
                _publish(
                    f"emergency_{trip.emergency_id}",
                    "emergency.trip_assigned",
                    {"trip_id": str(trip.id), "status": trip.status},
                )
            notify(
                [trip.requester_id],
                Notification.Type.TRIP_STATUS,
                "Ambulance on the way",
                f"{ambulance.registration_number} accepted your request.",
                data={
                    "id": str(trip.id),
                    "status": trip.status,
                    "route": f"/ambulance/trips/{trip.id}",
                },
                priority=Notification.Priority.HIGH,
            )

        transaction.on_commit(_post_commit)

    return trip


def reject_offer(driver, offer_id, reason: str = "") -> None:
    """Mark a pending offer as rejected by the driver."""
    ambulance = getattr(driver, "assigned_ambulance", None)
    if ambulance is None:
        raise DomainError("PERMISSION_DENIED", "No ambulance assigned.", status.HTTP_403_FORBIDDEN)
    offer = TripOffer.objects.filter(
        pk=offer_id,
        ambulance=ambulance,
        status=TripOffer.Status.PENDING,
    ).first()
    if offer is None:
        raise DomainError("NOT_FOUND", "Pending offer not found.", status.HTTP_404_NOT_FOUND)
    offer.status = TripOffer.Status.REJECTED
    offer.responded_at = timezone.now()
    offer.save(update_fields=["status", "responded_at", "updated_at"])


def set_driver_status(driver, new_status: str, location: Point | None = None) -> Ambulance:
    """Toggle driver's ambulance between available and offline."""
    ambulance = getattr(driver, "assigned_ambulance", None)
    if ambulance is None or not ambulance.is_active:
        raise DomainError(
            "PERMISSION_DENIED",
            "No active ambulance assigned to this driver.",
            status.HTTP_403_FORBIDDEN,
        )
    if ambulance.status == Ambulance.Status.ON_TRIP and new_status == Ambulance.Status.OFFLINE:
        raise DomainError(
            "INVALID_STATE_TRANSITION",
            "Cannot go offline during an active trip.",
            status.HTTP_400_BAD_REQUEST,
        )

    ambulance.status = new_status
    update_fields = ["status", "updated_at"]
    if location is not None:
        ambulance.current_location = location
        ambulance.last_location_at = timezone.now()
        update_fields.extend(["current_location", "last_location_at"])
    ambulance.save(update_fields=update_fields)
    return ambulance


def update_ambulance_location(
    driver,
    location: Point,
    *,
    heading: int | None = None,
    speed_kmh: float | None = None,
    recorded_at=None,
) -> None:
    """Broadcast live ambulance coordinates and throttle DB/log writes to 15s."""
    ambulance = getattr(driver, "assigned_ambulance", None)
    if ambulance is None:
        return

    now = timezone.now()
    rec_time = recorded_at or now

    active_trip = (
        AmbulanceTrip.objects.filter(
            ambulance=ambulance,
            status__in=[
                AmbulanceTrip.Status.ACCEPTED,
                AmbulanceTrip.Status.EN_ROUTE_PICKUP,
                AmbulanceTrip.Status.ARRIVED_PICKUP,
                AmbulanceTrip.Status.EN_ROUTE_DESTINATION,
            ],
        )
        .order_by("-created_at")
        .first()
    )

    throttle_key = f"amb:db_loc:{ambulance.id}"
    should_write_db = cache.get(throttle_key) is None
    if should_write_db:
        ambulance.current_location = location
        ambulance.heading = heading
        ambulance.last_location_at = now
        ambulance.save(
            update_fields=["current_location", "heading", "last_location_at", "updated_at"]
        )
        if active_trip is not None:
            TripLocationLog.objects.create(
                trip=active_trip,
                location=location,
                speed_kmh=Decimal(str(round(speed_kmh, 1))) if speed_kmh is not None else None,
                heading=heading,
                recorded_at=rec_time,
            )
        cache.set(throttle_key, "1", timeout=DB_LOCATION_THROTTLE_SECONDS)

    if active_trip is not None:
        _publish(
            f"trip_{active_trip.id}",
            "ambulance.location",
            {
                "lat": round(location.y, 6),
                "lng": round(location.x, 6),
                "heading": heading,
                "speed_kmh": speed_kmh,
                "eta_seconds": active_trip.eta_seconds,
            },
        )

    admin_throttle_key = f"amb:ops_loc:{ambulance.id}"
    if cache.get(admin_throttle_key) is None:
        payload = {
            "ambulance_id": str(ambulance.id),
            "registration_number": ambulance.registration_number,
            "status": ambulance.status,
            "lat": round(location.y, 6),
            "lng": round(location.x, 6),
            "heading": heading,
        }
        _publish(f"dashboard_provider_{ambulance.provider_id}", "fleet.location", payload)
        _publish("dashboard_admin", "ops.ambulance.location", payload)
        cache.set(admin_throttle_key, "1", timeout=10)


def update_trip_status_by_driver(
    driver,
    trip_id,
    new_status: str,
    *,
    destination_hospital=None,
) -> AmbulanceTrip:
    """Advance an accepted trip along the strict driver state machine."""
    with transaction.atomic():
        trip = (
            AmbulanceTrip.objects.select_for_update(of=("self",))
            .select_related("ambulance")
            .filter(pk=trip_id)
            .first()
        )
        if trip is None:
            raise DomainError("NOT_FOUND", "Trip not found.", status.HTTP_404_NOT_FOUND)
        if trip.driver_id != driver.id:
            raise DomainError(
                "PERMISSION_DENIED",
                "Only the assigned driver can update this trip.",
                status.HTTP_403_FORBIDDEN,
            )
        allowed = AmbulanceTrip.DRIVER_TRANSITIONS.get(trip.status, set())
        if new_status not in allowed:
            raise DomainError(
                "INVALID_STATE_TRANSITION",
                f"Cannot transition trip from {trip.status} to {new_status}.",
                status.HTTP_400_BAD_REQUEST,
            )

        now = timezone.now()
        trip.status = new_status
        if new_status == AmbulanceTrip.Status.EN_ROUTE_PICKUP:
            if trip.ambulance and trip.ambulance.current_location:
                route = compute_route(trip.ambulance.current_location, trip.pickup_location)
                trip.eta_seconds = route.duration_s
        elif new_status == AmbulanceTrip.Status.ARRIVED_PICKUP:
            trip.arrived_pickup_at = now
            trip.eta_seconds = 0
        elif new_status == AmbulanceTrip.Status.EN_ROUTE_DESTINATION:
            trip.picked_up_at = now
            if destination_hospital is not None:
                trip.destination_hospital = destination_hospital
                trip.destination_location = destination_hospital.location
                trip.destination_address = destination_hospital.name_en
        elif new_status == AmbulanceTrip.Status.COMPLETED:
            trip.completed_at = now
            if trip.ambulance is not None:
                trip.ambulance.status = Ambulance.Status.AVAILABLE
                trip.ambulance.save(update_fields=["status", "updated_at"])

        trip.save()

        def _post_commit() -> None:
            _publish(
                f"trip_{trip.id}",
                "trip.status",
                {"status": trip.status, "eta_seconds": trip.eta_seconds},
            )
            notify(
                [trip.requester_id],
                Notification.Type.TRIP_STATUS,
                f"Trip status: {trip.get_status_display()}",
                f"Your ambulance trip is now {trip.get_status_display().lower()}.",
                data={
                    "id": str(trip.id),
                    "status": trip.status,
                    "route": f"/ambulance/trips/{trip.id}",
                },
                priority=Notification.Priority.HIGH,
            )

        transaction.on_commit(_post_commit)
    return trip


def cancel_trip(user, trip_id, reason: str = "", *, by_driver: bool = False) -> AmbulanceTrip:
    """Cancel trip by requester/admin, or re-dispatch if cancelled by driver before pickup."""
    with transaction.atomic():
        trip = (
            AmbulanceTrip.objects.select_for_update(of=("self",))
            .select_related("ambulance")
            .filter(pk=trip_id)
            .first()
        )
        if trip is None:
            raise DomainError("NOT_FOUND", "Trip not found.", status.HTTP_404_NOT_FOUND)

        if by_driver:
            if trip.driver_id != user.id:
                raise DomainError(
                    "PERMISSION_DENIED",
                    "Not assigned driver.",
                    status.HTTP_403_FORBIDDEN,
                )
            if trip.status not in (
                AmbulanceTrip.Status.ACCEPTED,
                AmbulanceTrip.Status.EN_ROUTE_PICKUP,
                AmbulanceTrip.Status.ARRIVED_PICKUP,
            ):
                raise DomainError(
                    "INVALID_STATE_TRANSITION",
                    "Driver cannot cancel after pickup.",
                    status.HTTP_400_BAD_REQUEST,
                )
            old_ambulance = trip.ambulance
            if old_ambulance is not None:
                old_ambulance.status = Ambulance.Status.AVAILABLE
                old_ambulance.save(update_fields=["status", "updated_at"])
            trip.ambulance = None
            trip.driver = None
            trip.status = AmbulanceTrip.Status.SEARCHING
            trip.cancel_reason = reason
            trip.save(
                update_fields=["ambulance", "driver", "status", "cancel_reason", "updated_at"]
            )

            def _redispatch() -> None:
                from apps.ambulances.tasks import dispatch_round

                excl = [str(old_ambulance.id)] if old_ambulance else []
                dispatch_round.delay(str(trip.id), 1, exclude_ambulance_ids=excl)

            transaction.on_commit(_redispatch)
            return trip

        is_admin = getattr(user, "is_platform_admin", False)
        if trip.requester_id != user.id and not is_admin:
            raise DomainError(
                "PERMISSION_DENIED",
                "Only the requester can cancel this trip.",
                status.HTTP_403_FORBIDDEN,
            )
        if not trip.can_transition_to(AmbulanceTrip.Status.CANCELLED):
            raise DomainError(
                "INVALID_STATE_TRANSITION",
                f"Cannot cancel trip in state {trip.status}.",
                status.HTTP_400_BAD_REQUEST,
            )

        driver_id = trip.driver_id
        if trip.ambulance is not None:
            trip.ambulance.status = Ambulance.Status.AVAILABLE
            trip.ambulance.save(update_fields=["status", "updated_at"])

        trip.status = AmbulanceTrip.Status.CANCELLED
        trip.cancelled_at = timezone.now()
        trip.cancelled_by = (
            AmbulanceTrip.CancelledBy.ADMIN if is_admin else AmbulanceTrip.CancelledBy.REQUESTER
        )
        trip.cancel_reason = reason
        trip.save(
            update_fields=[
                "status",
                "cancelled_at",
                "cancelled_by",
                "cancel_reason",
                "updated_at",
            ]
        )
        TripOffer.objects.filter(trip=trip, status=TripOffer.Status.PENDING).update(
            status=TripOffer.Status.SUPERSEDED
        )

        def _notify_cancel() -> None:
            _publish(f"trip_{trip.id}", "trip.status", {"status": trip.status})
            if driver_id:
                _publish(
                    f"driver_{driver_id}",
                    "trip.cancelled",
                    {"trip_id": str(trip.id), "reason": reason},
                )
                notify(
                    [driver_id],
                    Notification.Type.TRIP_STATUS,
                    "Trip cancelled",
                    f"The requester cancelled the trip. {reason}".strip(),
                    data={"id": str(trip.id), "status": trip.status, "route": "/driver"},
                    priority=Notification.Priority.HIGH,
                )

        transaction.on_commit(_notify_cancel)
    return trip


def rate_trip(user, trip_id, rating: int, comment: str = "") -> AmbulanceTrip:
    """Rate a completed trip once."""
    with transaction.atomic():
        trip = AmbulanceTrip.objects.select_for_update().filter(pk=trip_id).first()
        if trip is None:
            raise DomainError("NOT_FOUND", "Trip not found.", status.HTTP_404_NOT_FOUND)
        if trip.requester_id != user.id:
            raise DomainError("PERMISSION_DENIED", "Not your trip.", status.HTTP_403_FORBIDDEN)
        if trip.status != AmbulanceTrip.Status.COMPLETED:
            raise DomainError(
                "INVALID_STATE_TRANSITION",
                "Only completed trips can be rated.",
                status.HTTP_400_BAD_REQUEST,
            )
        if trip.rating is not None:
            raise DomainError(
                "ALREADY_RESPONDED",
                "Trip has already been rated.",
                status.HTTP_409_CONFLICT,
            )
        trip.rating = rating
        trip.rating_comment = comment
        trip.save(update_fields=["rating", "rating_comment", "updated_at"])
    return trip


def purge_old_location_logs(days: int = 90) -> int:
    cutoff = timezone.now() - timedelta(days=days)
    deleted, _ = TripLocationLog.objects.filter(recorded_at__lt=cutoff).delete()
    return deleted


def mark_stale_ambulances_offline(minutes: int = 10) -> int:
    cutoff = timezone.now() - timedelta(minutes=minutes)
    return Ambulance.objects.filter(
        status=Ambulance.Status.AVAILABLE,
        last_location_at__lt=cutoff,
    ).update(status=Ambulance.Status.OFFLINE)
