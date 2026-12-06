from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from rest_framework import status

from apps.core.exceptions import DomainError
from apps.core.serializers import BLOOD_GROUP_DB_TO_DISPLAY
from apps.donors.eligibility import check_eligibility, compute_next_eligible_date
from apps.donors.models import BloodRequest, Donation, DonorProfile, DonorResponse
from apps.donors.selectors import find_matching_donors
from apps.locations.models import District
from apps.notifications.models import Notification
from apps.notifications.services import notify

MAX_OPEN_BLOOD_REQUESTS = 3
DAILY_DONOR_NOTIF_CAP = 3
MATCH_RADIUS_LADDER_KM = (10, 25, 50)
MATCH_MIN_CANDIDATES = 10
MATCH_MAX_DONORS = 50


def _coarse_point(point: Point | None) -> Point | None:
    if point is None:
        return None
    return Point(x=round(point.x, 3), y=round(point.y, 3), srid=4326)


def register_donor(user, data: dict[str, Any]) -> DonorProfile:
    """Register or reactivate the user's blood donor profile."""
    if not data.get("consent"):
        raise DomainError(
            "VALIDATION_ERROR",
            "Donor consent is required.",
            status.HTTP_400_BAD_REQUEST,
            {"consent": ["You must consent to register as a blood donor."]},
        )

    elig = check_eligibility(
        user,
        weight_kg=data["weight_kg"],
        last_donation_date=data.get("last_donation_date"),
    )
    blocking_reasons = [r for r in elig.reasons if r != "recent_donation"]
    if blocking_reasons:
        raise DomainError(
            "NOT_ELIGIBLE",
            "You do not meet the donor eligibility criteria.",
            status.HTTP_400_BAD_REQUEST,
            {"reasons": blocking_reasons},
        )

    loc = _coarse_point(data.get("location") or user.last_known_location)
    donor, _ = DonorProfile.objects.update_or_create(
        user=user,
        defaults={
            "blood_group": data["blood_group"],
            "weight_kg": data["weight_kg"],
            "last_donation_date": data.get("last_donation_date"),
            "next_eligible_date": elig.next_eligible_date,
            "is_available": True,
            "location": loc,
            "district": user.district,
            "consent_given_at": timezone.now(),
        },
    )
    return donor


def update_donor_profile(donor: DonorProfile, data: dict[str, Any]) -> DonorProfile:
    """Update donor availability, weight, last donation date, or coarse location."""
    if "weight_kg" in data:
        elig = check_eligibility(
            donor.user,
            weight_kg=data["weight_kg"],
            last_donation_date=data.get("last_donation_date", donor.last_donation_date),
        )
        blocking = [r for r in elig.reasons if r != "recent_donation"]
        if blocking:
            raise DomainError(
                "NOT_ELIGIBLE",
                "Weight or age does not meet donor eligibility criteria.",
                status.HTTP_400_BAD_REQUEST,
                {"reasons": blocking},
            )
        donor.weight_kg = data["weight_kg"]

    if "last_donation_date" in data:
        donor.last_donation_date = data["last_donation_date"]
        donor.next_eligible_date = compute_next_eligible_date(
            donor.user.gender,
            donor.last_donation_date,
        )

    if "is_available" in data:
        donor.is_available = data["is_available"]
    if "availability_note" in data:
        donor.availability_note = data["availability_note"]
    if "location" in data:
        donor.location = _coarse_point(data["location"])

    donor.save()
    return donor


def unregister_donor(donor: DonorProfile) -> None:
    """Soft-withdraw donor consent while preserving donation history."""
    donor.is_available = False
    donor.consent_given_at = None
    donor.save(update_fields=["is_available", "consent_given_at", "updated_at"])


def log_donation(donor: DonorProfile, data: dict[str, Any]) -> Donation:
    """Record a blood donation and update donor counters atomically."""
    donated_on = data["donated_on"]
    if donated_on > timezone.localdate():
        raise DomainError(
            "VALIDATION_ERROR",
            "Donation date cannot be in the future.",
            status.HTTP_400_BAD_REQUEST,
            {"donated_on": ["Donation date cannot be in the future."]},
        )

    with transaction.atomic():
        donation = Donation.objects.create(
            donor=donor,
            donated_on=donated_on,
            hospital=data.get("hospital"),
            hospital_name=data.get("hospital_name", ""),
            units=data.get("units", 1),
        )
        if donor.last_donation_date is None or donated_on >= donor.last_donation_date:
            donor.last_donation_date = donated_on
            donor.next_eligible_date = compute_next_eligible_date(
                donor.user.gender,
                donated_on,
            )
        donor.total_donations = donor.total_donations + 1
        donor.save(
            update_fields=[
                "last_donation_date",
                "next_eligible_date",
                "total_donations",
                "updated_at",
            ]
        )
    return donation


def _infer_district(point: Point) -> District:
    district = District.objects.annotate(dist=Distance("centroid", point)).order_by("dist").first()
    if district is None:
        raise DomainError(
            "VALIDATION_ERROR",
            "No districts configured.",
            status.HTTP_400_BAD_REQUEST,
        )
    return district


def create_blood_request(user, data: dict[str, Any]) -> BloodRequest:
    """Create a blood request and enqueue async donor matching on commit."""
    open_count = BloodRequest.objects.filter(
        requester=user,
        status__in=BloodRequest.OPEN_STATUSES,
    ).count()
    if open_count >= MAX_OPEN_BLOOD_REQUESTS:
        raise DomainError(
            "DUPLICATE",
            f"You already have {MAX_OPEN_BLOOD_REQUESTS} open blood requests.",
            status.HTTP_409_CONFLICT,
        )

    hospital = data.get("hospital")
    location = data.get("location") or (hospital.location if hospital else None)
    if location is None:
        raise DomainError(
            "VALIDATION_ERROR",
            "Location or hospital is required.",
            status.HTTP_400_BAD_REQUEST,
            {"location": ["Provide location coordinates or select a hospital."]},
        )

    district = data.get("district") or (
        hospital.district if hospital else _infer_district(location)
    )
    address = data.get("address") or (hospital.address_line if hospital else "")
    hospital_name = data.get("hospital_name") or (hospital.name_en if hospital else "")

    needed_by = data.get("needed_by")
    expires_at = (
        needed_by + timedelta(hours=6)
        if needed_by is not None
        else timezone.now() + timedelta(hours=72)
    )

    with transaction.atomic():
        blood_req = BloodRequest.objects.create(
            requester=user,
            patient_name=data["patient_name"],
            patient_age=data.get("patient_age"),
            blood_group=data["blood_group"],
            component=data.get("component", BloodRequest.Component.WHOLE_BLOOD),
            units_needed=data["units_needed"],
            urgency=data.get("urgency", BloodRequest.Urgency.URGENT),
            hospital=hospital,
            hospital_name=hospital_name,
            location=location,
            address=address,
            district=district,
            contact_name=data["contact_name"],
            contact_phone=data["contact_phone"],
            needed_by=needed_by,
            notes=data.get("notes", ""),
            expires_at=expires_at,
        )

        def _enqueue() -> None:
            from apps.donors.tasks import match_and_notify

            match_and_notify.delay(str(blood_req.id))

        transaction.on_commit(_enqueue)

    return blood_req


def match_donors_and_notify(blood_request_id: str) -> list[str]:
    """Match compatible donors across expanding radii and notify via FCM/in-app."""
    blood_req = (
        BloodRequest.objects.filter(pk=blood_request_id)
        .select_related("hospital", "district")
        .first()
    )
    if blood_req is None or blood_req.status not in BloodRequest.OPEN_STATUSES:
        return []

    today_str = timezone.localdate().strftime("%Y%m%d")
    selected_donors: list[DonorProfile] = []
    used_radius = MATCH_RADIUS_LADDER_KM[0]

    for radius_km in MATCH_RADIUS_LADDER_KM:
        used_radius = radius_km
        candidates = list(find_matching_donors(blood_req, radius_km, limit=MATCH_MAX_DONORS * 2))
        eligible_today = []
        for donor in candidates:
            prefs = getattr(donor.user, "notification_preference", None)
            if prefs is not None and not prefs.blood_requests:
                continue
            cap_key = f"donor:notif:{donor.id}:{today_str}"
            if int(cache.get(cap_key, 0)) >= DAILY_DONOR_NOTIF_CAP:
                continue
            eligible_today.append(donor)
            if len(eligible_today) >= MATCH_MAX_DONORS:
                break

        selected_donors = eligible_today
        if len(selected_donors) >= MATCH_MIN_CANDIDATES:
            break

    if not selected_donors:
        blood_req.search_radius_km = used_radius
        blood_req.save(update_fields=["search_radius_km", "updated_at"])
        return []

    responses = []
    now = timezone.now()
    for donor in selected_donors:
        dist_obj = getattr(donor, "distance", None)
        dist_km = Decimal(str(round(float(dist_obj.km), 2))) if dist_obj else Decimal("0.00")
        responses.append(
            DonorResponse(
                blood_request=blood_req,
                donor=donor,
                status=DonorResponse.Status.NOTIFIED,
                distance_km=dist_km,
            )
        )

    with transaction.atomic():
        DonorResponse.objects.bulk_create(responses, ignore_conflicts=True)
        donor_ids = [d.id for d in selected_donors]
        DonorProfile.objects.filter(id__in=donor_ids).update(last_notified_at=now)

        total_notified = DonorResponse.objects.filter(blood_request=blood_req).count()
        blood_req.notified_count = total_notified
        blood_req.search_radius_km = used_radius
        blood_req.save(update_fields=["notified_count", "search_radius_km", "updated_at"])

    for donor in selected_donors:
        cap_key = f"donor:notif:{donor.id}:{today_str}"
        current = int(cache.get(cap_key, 0))
        cache.set(cap_key, current + 1, timeout=48 * 3600)

    group_label = BLOOD_GROUP_DB_TO_DISPLAY.get(blood_req.blood_group, blood_req.blood_group)
    priority = (
        Notification.Priority.CRITICAL
        if blood_req.urgency == BloodRequest.Urgency.CRITICAL
        else Notification.Priority.HIGH
    )
    place = blood_req.hospital_name or blood_req.address or blood_req.district.name_en
    notify(
        [d.user_id for d in selected_donors],
        Notification.Type.BLOOD_REQUEST_MATCH,
        f"Urgent {group_label} blood needed",
        f"{blood_req.units_needed} unit(s) needed at {place}. Tap to respond.",
        data={
            "id": str(blood_req.id),
            "blood_group": group_label,
            "urgency": blood_req.urgency,
            "route": f"/blood/requests/{blood_req.id}",
        },
        priority=priority,
        title_ml=f"{group_label} രക്തം അടിയന്തരമായി ആവശ്യമാണ്",
        body_ml=f"{place}-ൽ {blood_req.units_needed} യൂണിറ്റ് ആവശ്യമാണ്. പ്രതികരിക്കുക.",
    )
    return [str(d.user_id) for d in selected_donors]


def respond_to_blood_request(
    user,
    request_id,
    action: str,
    reason: str = "",
) -> DonorResponse:
    """Allow an eligible donor to accept or decline a blood request."""
    donor = getattr(user, "donor_profile", None)
    if donor is None or donor.consent_given_at is None:
        raise DomainError(
            "NOT_ELIGIBLE",
            "Register as a blood donor before responding.",
            status.HTTP_400_BAD_REQUEST,
            {"reasons": ["not_registered_donor"]},
        )

    with transaction.atomic():
        blood_req = BloodRequest.objects.select_for_update().filter(pk=request_id).first()
        if blood_req is None:
            raise DomainError("NOT_FOUND", "Blood request not found.", status.HTTP_404_NOT_FOUND)
        if blood_req.requester_id == user.id:
            raise DomainError(
                "PERMISSION_DENIED",
                "You cannot respond to your own blood request.",
                status.HTTP_403_FORBIDDEN,
            )
        if blood_req.status not in BloodRequest.OPEN_STATUSES:
            raise DomainError(
                "INVALID_STATE_TRANSITION",
                "This blood request is already closed.",
                status.HTTP_400_BAD_REQUEST,
            )

        existing = (
            DonorResponse.objects.select_for_update()
            .filter(blood_request=blood_req, donor=donor)
            .first()
        )
        if existing is not None and existing.status in (
            DonorResponse.Status.ACCEPTED,
            DonorResponse.Status.DECLINED,
            DonorResponse.Status.DONATED,
        ):
            raise DomainError(
                "ALREADY_RESPONDED",
                "You have already responded to this blood request.",
                status.HTTP_409_CONFLICT,
            )

        if action == "accept":
            elig = check_eligibility(
                user,
                weight_kg=donor.weight_kg,
                last_donation_date=donor.last_donation_date,
            )
            if not elig.is_eligible:
                raise DomainError(
                    "NOT_ELIGIBLE",
                    "You are currently not eligible to donate.",
                    status.HTTP_400_BAD_REQUEST,
                    {"reasons": elig.reasons},
                )
            new_status = DonorResponse.Status.ACCEPTED
        else:
            new_status = DonorResponse.Status.DECLINED

        if existing is None:
            response_obj = DonorResponse.objects.create(
                blood_request=blood_req,
                donor=donor,
                status=new_status,
                responded_at=timezone.now(),
                decline_reason=reason if action == "decline" else "",
            )
        else:
            existing.status = new_status
            existing.responded_at = timezone.now()
            if action == "decline":
                existing.decline_reason = reason
            existing.save(update_fields=["status", "responded_at", "decline_reason", "updated_at"])
            response_obj = existing

        if new_status == DonorResponse.Status.ACCEPTED:
            donor_name = user.full_name or "A donor"
            notify(
                [blood_req.requester_id],
                Notification.Type.BLOOD_REQUEST_RESPONSE,
                "Donor accepted your blood request",
                f"{donor_name} accepted your request for {blood_req.patient_name}.",
                data={
                    "id": str(blood_req.id),
                    "response_id": str(response_obj.id),
                    "route": f"/blood/my-requests/{blood_req.id}",
                },
                priority=Notification.Priority.HIGH,
                title_ml="രക്തദാതാവ് സമ്മതിച്ചു",
                body_ml=f"{blood_req.patient_name} എന്നയാൾക്കുള്ള രക്താഭ്യർത്ഥന {donor_name} സ്വീകരിച്ചു.",
            )

    return response_obj


def cancel_blood_request(user, request_id, reason: str = "") -> BloodRequest:
    """Cancel an open/partially fulfilled blood request owned by user."""
    with transaction.atomic():
        blood_req = BloodRequest.objects.select_for_update().filter(pk=request_id).first()
        if blood_req is None:
            raise DomainError("NOT_FOUND", "Blood request not found.", status.HTTP_404_NOT_FOUND)
        if blood_req.requester_id != user.id and not getattr(user, "is_platform_admin", False):
            raise DomainError(
                "PERMISSION_DENIED",
                "Only the requester can cancel this blood request.",
                status.HTTP_403_FORBIDDEN,
            )
        if not blood_req.can_transition_to(BloodRequest.Status.CANCELLED):
            raise DomainError(
                "INVALID_STATE_TRANSITION",
                f"Cannot cancel a {blood_req.status} blood request.",
                status.HTTP_400_BAD_REQUEST,
            )

        blood_req.status = BloodRequest.Status.CANCELLED
        blood_req.closed_at = timezone.now()
        if reason:
            blood_req.notes = f"{blood_req.notes}\nCancel reason: {reason}".strip()
        blood_req.save(update_fields=["status", "closed_at", "notes", "updated_at"])
        DonorResponse.objects.filter(
            blood_request=blood_req,
            status__in=[DonorResponse.Status.NOTIFIED, DonorResponse.Status.VIEWED],
        ).update(status=DonorResponse.Status.CANCELLED)
    return blood_req


def fulfil_blood_request(
    user,
    request_id,
    units_fulfilled: int,
    donor_response_ids: list | None = None,
) -> BloodRequest:
    """Mark blood request fulfilled/partially fulfilled and log donations for selected donors."""
    with transaction.atomic():
        blood_req = BloodRequest.objects.select_for_update().filter(pk=request_id).first()
        if blood_req is None:
            raise DomainError("NOT_FOUND", "Blood request not found.", status.HTTP_404_NOT_FOUND)
        if blood_req.requester_id != user.id and not getattr(user, "is_platform_admin", False):
            raise DomainError(
                "PERMISSION_DENIED",
                "Only the requester can mark this blood request fulfilled.",
                status.HTTP_403_FORBIDDEN,
            )
        target_status = (
            BloodRequest.Status.FULFILLED
            if units_fulfilled >= blood_req.units_needed
            else BloodRequest.Status.PARTIALLY_FULFILLED
        )
        if not blood_req.can_transition_to(target_status):
            raise DomainError(
                "INVALID_STATE_TRANSITION",
                f"Cannot fulfil a {blood_req.status} blood request.",
                status.HTTP_400_BAD_REQUEST,
            )

        blood_req.units_fulfilled = min(units_fulfilled, blood_req.units_needed)
        blood_req.status = target_status
        if target_status == BloodRequest.Status.FULFILLED:
            blood_req.closed_at = timezone.now()
        blood_req.save(update_fields=["units_fulfilled", "status", "closed_at", "updated_at"])

        if donor_response_ids:
            today = timezone.localdate()
            responses = list(
                DonorResponse.objects.select_for_update()
                .select_related("donor", "donor__user")
                .filter(blood_request=blood_req, id__in=donor_response_ids)
            )
            for resp in responses:
                if resp.status == DonorResponse.Status.DONATED:
                    continue
                resp.status = DonorResponse.Status.DONATED
                resp.responded_at = resp.responded_at or timezone.now()
                resp.save(update_fields=["status", "responded_at", "updated_at"])
                Donation.objects.create(
                    donor=resp.donor,
                    donated_on=today,
                    hospital=blood_req.hospital,
                    hospital_name=blood_req.hospital_name,
                    blood_request=blood_req,
                    units=1,
                )
                donor = resp.donor
                donor.last_donation_date = today
                donor.next_eligible_date = compute_next_eligible_date(donor.user.gender, today)
                donor.total_donations += 1
                donor.save(
                    update_fields=[
                        "last_donation_date",
                        "next_eligible_date",
                        "total_donations",
                        "updated_at",
                    ]
                )
    return blood_req


def expire_overdue_blood_requests() -> int:
    """Expire open/partially fulfilled blood requests past expires_at."""
    now = timezone.now()
    overdue = list(
        BloodRequest.objects.filter(
            status__in=BloodRequest.OPEN_STATUSES,
            expires_at__lte=now,
        )
    )
    if not overdue:
        return 0

    req_ids = [r.id for r in overdue]
    with transaction.atomic():
        BloodRequest.objects.filter(id__in=req_ids).update(
            status=BloodRequest.Status.EXPIRED,
            closed_at=now,
        )
        DonorResponse.objects.filter(
            blood_request_id__in=req_ids,
            status__in=[DonorResponse.Status.NOTIFIED, DonorResponse.Status.VIEWED],
        ).update(status=DonorResponse.Status.CANCELLED)

    for r in overdue:
        notify(
            [r.requester_id],
            Notification.Type.BLOOD_REQUEST_CLOSED,
            "Blood request expired",
            f"Your blood request for {r.patient_name} has expired.",
            data={"id": str(r.id), "route": f"/blood/requests/{r.id}"},
            priority=Notification.Priority.NORMAL,
        )
    return len(overdue)
