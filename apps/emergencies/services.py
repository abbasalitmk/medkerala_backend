import logging
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.contrib.gis.db.models.functions import Distance
from django.db import transaction
from django.utils import timezone
from rest_framework import status

from apps.accounts.models import EmergencyContact, User
from apps.ambulances.models import AmbulanceTrip
from apps.ambulances.services import cancel_trip, create_trip
from apps.audit.services import log_action
from apps.core.exceptions import DomainError
from apps.core.maps import reverse_geocode
from apps.emergencies.models import EmergencyHospitalAlert, EmergencyRequest, EmergencyType
from apps.emergencies.selectors import suitable_hospitals
from apps.hospitals.models import HospitalStaff
from apps.locations.models import District
from apps.notifications.models import Notification
from apps.notifications.services import notify

logger = logging.getLogger(__name__)

MAX_HOSPITALS_ALERTED = 5
FALSE_SOS_BLOCK_THRESHOLD = 3


def _publish(group: str, event_type: str, data: dict[str, Any]) -> None:
    try:
        from apps.realtime.events import publish_event

        publish_event(group, event_type, data)
    except Exception:
        logger.debug("Realtime publish skipped", exc_info=True)


def create_sos(user: User, data: dict[str, Any]) -> tuple[EmergencyRequest, AmbulanceTrip | None]:
    """Create SOS, alert up to 5 suitable hospitals, optionally book ambulance, enqueue fan-out."""
    if user.is_sos_blocked:
        raise DomainError(
            "SOS_BLOCKED",
            "SOS is temporarily blocked on this account. Call 108 or 112 immediately.",
            status.HTTP_403_FORBIDDEN,
        )

    existing_active = EmergencyRequest.objects.filter(
        user=user,
        status__in=EmergencyRequest.ACTIVE_STATUSES,
    ).first()
    if existing_active is not None:
        raise DomainError(
            "ACTIVE_SOS_EXISTS",
            "You already have an active SOS request.",
            status.HTTP_409_CONFLICT,
            {"emergency_id": str(existing_active.id)},
        )

    em_code = data["emergency_type"].strip().upper()
    em_type = EmergencyType.objects.filter(code=em_code, is_active=True).first()
    if em_type is None:
        raise DomainError(
            "VALIDATION_ERROR",
            f"Unknown emergency type '{em_code}'.",
            status.HTTP_400_BAD_REQUEST,
            {"emergency_type": ["Select a valid emergency type code."]},
        )

    location = data["location"]
    address = (data.get("address") or "").strip()
    district = (
        District.objects.annotate(dist=Distance("centroid", location)).order_by("dist").first()
    )
    if not address:
        try:
            geo = reverse_geocode(location.y, location.x)
            address = geo.get("address", "")
        except Exception:
            address = ""

    hospitals, _ = suitable_hospitals(em_type, location, radius_km=25, limit=MAX_HOSPITALS_ALERTED)

    with transaction.atomic():
        sos = EmergencyRequest.objects.create(
            user=user,
            emergency_type=em_type,
            location=location,
            address=address,
            district=district,
            description=data.get("description", ""),
            for_self=data.get("for_self", True),
            patient_name=data.get("patient_name", ""),
            patient_count=data.get("patient_count", 1),
            request_ambulance=data.get("request_ambulance", True),
            notify_contacts=data.get("notify_contacts", True),
            status=EmergencyRequest.Status.ACTIVE,
        )

        alerts = []
        for hosp in hospitals:
            dist_obj = getattr(hosp, "distance", None)
            dist_km = Decimal(str(round(float(dist_obj.km), 2))) if dist_obj else Decimal("0.00")
            alerts.append(
                EmergencyHospitalAlert(
                    emergency=sos,
                    hospital=hosp,
                    distance_km=dist_km,
                    status=EmergencyHospitalAlert.Status.SENT,
                )
            )
        if alerts:
            EmergencyHospitalAlert.objects.bulk_create(alerts)

        trip = None
        if sos.request_ambulance:
            trip = create_trip(
                user,
                {
                    "pickup_location": location,
                    "pickup_address": address,
                    "vehicle_type": em_type.recommended_vehicle_type,
                    "destination_hospital": hospitals[0] if hospitals else None,
                    "patient_name": sos.patient_name or user.full_name,
                    "patient_phone": user.phone or "",
                    "patient_condition": f"SOS: {em_type.name_en}. {sos.description}".strip(),
                },
                emergency=sos,
            )

        def _post_commit() -> None:
            from apps.emergencies.tasks import notify_contacts, notify_hospitals

            notify_hospitals.delay(str(sos.id))
            if sos.notify_contacts:
                notify_contacts.delay(str(sos.id))
            _publish(
                "dashboard_admin",
                "ops.emergency",
                {
                    "id": str(sos.id),
                    "code": em_type.code,
                    "status": sos.status,
                    "lat": round(location.y, 6),
                    "lng": round(location.x, 6),
                },
            )

        transaction.on_commit(_post_commit)

    return sos, trip


def run_notify_hospitals(sos_id: str) -> int:
    """Alert hospital staff devices and hospital dashboard WebSockets for an SOS."""
    sos = (
        EmergencyRequest.objects.filter(pk=sos_id)
        .select_related("emergency_type", "user")
        .prefetch_related("alerts__hospital")
        .first()
    )
    if sos is None:
        return 0

    notified = 0
    for alert in sos.alerts.all():
        payload = {
            "alert_id": str(alert.id),
            "emergency_id": str(sos.id),
            "emergency_type": sos.emergency_type.code,
            "emergency_name": sos.emergency_type.name_en,
            "distance_km": float(alert.distance_km),
            "patient_name": sos.patient_name or sos.user.full_name,
            "status": alert.status,
            "lat": round(sos.location.y, 6),
            "lng": round(sos.location.x, 6),
        }
        _publish(f"dashboard_hospital_{alert.hospital_id}", "emergency.alert.new", payload)

        staff_user_ids = list(
            HospitalStaff.objects.filter(
                hospital_id=alert.hospital_id,
                is_active=True,
                receives_sos_alerts=True,
            ).values_list("user_id", flat=True)
        )
        if staff_user_ids:
            notify(
                staff_user_ids,
                Notification.Type.EMERGENCY_STATUS,
                f"SOS Alert: {sos.emergency_type.name_en}",
                f"{alert.distance_km} km away – {sos.address or 'Incoming emergency'}",
                data={
                    "id": str(sos.id),
                    "alert_id": str(alert.id),
                    "route": "/dashboard/hospital/alerts/",
                },
                priority=Notification.Priority.CRITICAL,
            )
            notified += len(staff_user_ids)
    return notified


def run_notify_contacts(sos_id: str) -> int:
    """Notify user's emergency contacts who are Med Kerala app users (SMS gated by FEATURE_SMS)."""
    sos = (
        EmergencyRequest.objects.filter(pk=sos_id).select_related("user", "emergency_type").first()
    )
    if sos is None:
        return 0

    phones = list(EmergencyContact.objects.filter(user=sos.user).values_list("phone", flat=True))
    if not phones:
        return 0

    contact_users = list(
        User.objects.filter(phone__in=phones, is_active=True, deleted_at__isnull=True).values_list(
            "id", flat=True
        )
    )
    if contact_users:
        sender_name = sos.user.full_name or sos.user.phone or "Someone you know"
        notify(
            contact_users,
            Notification.Type.EMERGENCY_CONTACT_ALERT,
            f"Emergency SOS from {sender_name}",
            f"{sender_name} triggered a {sos.emergency_type.name_en} SOS alert. "
            "Tap to view location.",
            data={
                "id": str(sos.id),
                "user_name": sender_name,
                "lat": str(round(sos.location.y, 6)),
                "lng": str(round(sos.location.x, 6)),
                "route": f"/emergency/contact-alert/{sos.id}",
            },
            priority=Notification.Priority.CRITICAL,
        )
    return len(contact_users)


def cancel_sos(user: User, sos_id, reason: str = "") -> EmergencyRequest:
    """Cancel an active SOS and cancel any linked searching ambulance trip."""
    with transaction.atomic():
        sos = EmergencyRequest.objects.select_for_update().filter(pk=sos_id).first()
        if sos is None:
            raise DomainError("NOT_FOUND", "Emergency not found.", status.HTTP_404_NOT_FOUND)
        if sos.user_id != user.id and not user.is_platform_admin:
            raise DomainError("PERMISSION_DENIED", "Not your SOS.", status.HTTP_403_FORBIDDEN)
        if not sos.can_transition_to(EmergencyRequest.Status.CANCELLED):
            raise DomainError(
                "INVALID_STATE_TRANSITION",
                f"Cannot cancel SOS in state {sos.status}.",
                status.HTTP_400_BAD_REQUEST,
            )

        sos.status = EmergencyRequest.Status.CANCELLED
        sos.cancel_reason = reason
        sos.resolved_at = timezone.now()
        sos.save(update_fields=["status", "cancel_reason", "resolved_at", "updated_at"])

        linked_trip = sos.trips.filter(status=AmbulanceTrip.Status.SEARCHING).first()
        if linked_trip is not None:
            cancel_trip(user, linked_trip.id, reason="Linked SOS cancelled")

        transaction.on_commit(
            lambda: _publish(f"emergency_{sos.id}", "emergency.status", {"status": sos.status})
        )
    return sos


def resolve_sos(user: User, sos_id) -> EmergencyRequest:
    """Mark an active/acknowledged SOS as resolved."""
    with transaction.atomic():
        sos = EmergencyRequest.objects.select_for_update().filter(pk=sos_id).first()
        if sos is None:
            raise DomainError("NOT_FOUND", "Emergency not found.", status.HTTP_404_NOT_FOUND)
        if sos.user_id != user.id and not user.is_platform_admin:
            raise DomainError("PERMISSION_DENIED", "Not your SOS.", status.HTTP_403_FORBIDDEN)
        if not sos.can_transition_to(EmergencyRequest.Status.RESOLVED):
            raise DomainError(
                "INVALID_STATE_TRANSITION",
                f"Cannot resolve SOS in state {sos.status}.",
                status.HTTP_400_BAD_REQUEST,
            )

        sos.status = EmergencyRequest.Status.RESOLVED
        sos.resolved_at = timezone.now()
        sos.save(update_fields=["status", "resolved_at", "updated_at"])
        transaction.on_commit(
            lambda: _publish(f"emergency_{sos.id}", "emergency.status", {"status": sos.status})
        )
    return sos


def mark_alert_seen(staff_user: User, alert_id) -> EmergencyHospitalAlert:
    """Mark a hospital SOS alert as seen by staff of that hospital."""
    membership = getattr(staff_user, "hospital_membership", None)
    if membership is None or not membership.is_active:
        raise DomainError("PERMISSION_DENIED", "Hospital staff only.", status.HTTP_403_FORBIDDEN)

    alert = EmergencyHospitalAlert.objects.filter(
        pk=alert_id,
        hospital_id=membership.hospital_id,
    ).first()
    if alert is None:
        raise DomainError("NOT_FOUND", "Alert not found.", status.HTTP_404_NOT_FOUND)

    if alert.status == EmergencyHospitalAlert.Status.SENT:
        alert.status = EmergencyHospitalAlert.Status.SEEN
        alert.seen_at = timezone.now()
        alert.save(update_fields=["status", "seen_at", "updated_at"])
    return alert


def respond_hospital_alert(
    staff_user: User,
    alert_id,
    action: str,
    note: str = "",
) -> EmergencyHospitalAlert:
    """Accept or decline an SOS hospital alert; first accept acknowledges the SOS."""
    membership = getattr(staff_user, "hospital_membership", None)
    if membership is None or not membership.is_active:
        raise DomainError("PERMISSION_DENIED", "Hospital staff only.", status.HTTP_403_FORBIDDEN)

    with transaction.atomic():
        alert = (
            EmergencyHospitalAlert.objects.select_for_update()
            .select_related("emergency", "hospital")
            .filter(pk=alert_id, hospital_id=membership.hospital_id)
            .first()
        )
        if alert is None:
            raise DomainError("NOT_FOUND", "Alert not found.", status.HTTP_404_NOT_FOUND)

        sos = EmergencyRequest.objects.select_for_update().get(pk=alert.emergency_id)
        now = timezone.now()
        alert.status = (
            EmergencyHospitalAlert.Status.ACCEPTED
            if action == "accept"
            else EmergencyHospitalAlert.Status.DECLINED
        )
        alert.responded_by = staff_user
        alert.response_note = note
        alert.responded_at = now
        if alert.seen_at is None:
            alert.seen_at = now
        alert.save(
            update_fields=[
                "status",
                "responded_by",
                "response_note",
                "responded_at",
                "seen_at",
                "updated_at",
            ]
        )

        if action == "accept" and sos.acknowledged_by_hospital_id is None:
            sos.acknowledged_by_hospital = alert.hospital
            if sos.status == EmergencyRequest.Status.ACTIVE:
                sos.status = EmergencyRequest.Status.ACKNOWLEDGED
            sos.save(update_fields=["acknowledged_by_hospital", "status", "updated_at"])

            linked_trip = sos.trips.filter(
                status__in=AmbulanceTrip.ACTIVE_STATUSES,
                destination_hospital__isnull=True,
            ).first()
            if linked_trip is not None:
                linked_trip.destination_hospital = alert.hospital
                linked_trip.destination_location = alert.hospital.location
                linked_trip.destination_address = alert.hospital.name_en
                linked_trip.save(
                    update_fields=[
                        "destination_hospital",
                        "destination_location",
                        "destination_address",
                        "updated_at",
                    ]
                )

        all_hospital_ids = list(
            EmergencyHospitalAlert.objects.filter(emergency=sos).values_list(
                "hospital_id", flat=True
            )
        )

        def _post_commit() -> None:
            _publish(
                f"emergency_{sos.id}",
                "emergency.hospital_response",
                {
                    "alert_id": str(alert.id),
                    "hospital_id": str(alert.hospital_id),
                    "hospital_name": alert.hospital.name_en,
                    "action": action,
                    "note": note,
                },
            )
            for hid in all_hospital_ids:
                _publish(
                    f"dashboard_hospital_{hid}",
                    "emergency.alert.updated",
                    {
                        "alert_id": str(alert.id),
                        "emergency_id": str(sos.id),
                        "status": alert.status,
                        "acknowledged_by_hospital_id": (
                            str(sos.acknowledged_by_hospital_id)
                            if sos.acknowledged_by_hospital_id
                            else None
                        ),
                    },
                )
            if action == "accept":
                notify(
                    [sos.user_id],
                    Notification.Type.EMERGENCY_HOSPITAL_RESPONSE,
                    f"{alert.hospital.name_en} accepted your SOS",
                    note or "Hospital emergency department is ready for your arrival.",
                    data={
                        "id": str(sos.id),
                        "alert_id": str(alert.id),
                        "action": action,
                        "route": f"/emergency/sos/{sos.id}",
                    },
                    priority=Notification.Priority.CRITICAL,
                )

        transaction.on_commit(_post_commit)
    return alert


def flag_sos_false(admin_user: User, sos_id, request=None) -> EmergencyRequest:
    """Flag an SOS as false; auto-block user if 3+ flags occur within 30 days (BE-7.1)."""
    with transaction.atomic():
        sos = EmergencyRequest.objects.select_for_update().select_related("user").get(pk=sos_id)
        sos.is_flagged_false = True
        if sos.status in EmergencyRequest.ACTIVE_STATUSES:
            sos.status = EmergencyRequest.Status.CANCELLED
            sos.resolved_at = timezone.now()
        sos.save(update_fields=["is_flagged_false", "status", "resolved_at", "updated_at"])
        log_action(admin_user, "sos.flag_false", sos, request=request)

        cutoff = timezone.now() - timedelta(days=30)
        recent_flags = EmergencyRequest.objects.filter(
            user=sos.user,
            is_flagged_false=True,
            created_at__gte=cutoff,
        ).count()
        if recent_flags >= FALSE_SOS_BLOCK_THRESHOLD and not sos.user.is_sos_blocked:
            sos.user.is_sos_blocked = True
            sos.user.save(update_fields=["is_sos_blocked", "updated_at"])
            log_action(
                admin_user,
                "user.sos_block_auto",
                sos.user,
                changes={"recent_false_sos": recent_flags},
                request=request,
            )
            notify(
                [sos.user_id],
                Notification.Type.SYSTEM,
                "SOS access restricted",
                "Multiple false SOS alerts were flagged. Call 108 or 112 in real emergencies.",
                data={"id": str(sos.id), "route": "/notifications"},
                priority=Notification.Priority.HIGH,
            )
    return sos


def auto_close_stale_sos(hours: int = 6) -> int:
    """Auto-close active/acknowledged SOS older than 6 hours."""
    cutoff = timezone.now() - timedelta(hours=hours)
    return EmergencyRequest.objects.filter(
        status__in=EmergencyRequest.ACTIVE_STATUSES,
        created_at__lt=cutoff,
    ).update(status=EmergencyRequest.Status.AUTO_CLOSED, resolved_at=timezone.now())
