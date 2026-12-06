import csv
import io
from typing import Any

from django.db import transaction
from django.utils import timezone
from rest_framework import status

from apps.audit.services import log_action
from apps.core.exceptions import DomainError
from apps.core.geo import point_from_latlng
from apps.hospitals.models import (
    BedAvailability,
    BloodStock,
    Facility,
    Hospital,
    HospitalFacility,
    Specialty,
)
from apps.locations.models import District


def update_hospital_profile(
    hospital: Hospital,
    actor,
    data: dict[str, Any],
    request=None,
) -> Hospital:
    """Update hospital contact/24x7/specialties and write audit log."""
    with transaction.atomic():
        changes: dict[str, Any] = {}
        for field in ("phone", "emergency_phone", "alt_phones", "email", "website", "is_24x7"):
            if field in data:
                old_val = getattr(hospital, field)
                new_val = data[field]
                if old_val != new_val:
                    changes[field] = [old_val, new_val]
                    setattr(hospital, field, new_val)

        if "specialty_slugs" in data:
            slugs = data["specialty_slugs"]
            specialties = list(Specialty.objects.filter(slug__in=slugs, is_active=True))
            found_slugs = {s.slug for s in specialties}
            missing = set(slugs) - found_slugs
            if missing:
                raise DomainError(
                    "VALIDATION_ERROR",
                    "Invalid specialty slugs.",
                    status.HTTP_400_BAD_REQUEST,
                    {"specialty_slugs": [f"Unknown specialties: {', '.join(sorted(missing))}"]},
                )
            old_slugs = list(hospital.specialties.values_list("slug", flat=True))
            hospital.specialties.set(specialties)
            changes["specialties"] = [sorted(old_slugs), sorted(slugs)]

        hospital.data_updated_at = timezone.now()
        hospital.save()
        log_action(actor, "hospital.update", hospital, changes=changes, request=request)
    return hospital


def set_beds(
    hospital: Hospital,
    actor,
    beds_data: list[dict[str, Any]],
    request=None,
) -> list[BedAvailability]:
    """Replace/upsert bed availability counts for a hospital."""
    with transaction.atomic():
        updated_items: list[BedAvailability] = []
        for item in beds_data:
            total = item["total"]
            available = item["available"]
            if available > total:
                raise DomainError(
                    "VALIDATION_ERROR",
                    "Available beds cannot exceed total beds.",
                    status.HTTP_400_BAD_REQUEST,
                    {"available": [f"For {item['bed_type']}, available ({available}) > {total}."]},
                )
            obj, _ = BedAvailability.objects.update_or_create(
                hospital=hospital,
                bed_type=item["bed_type"],
                defaults={
                    "total": total,
                    "available": available,
                    "updated_by": actor if getattr(actor, "is_authenticated", False) else None,
                },
            )
            updated_items.append(obj)

        hospital.data_updated_at = timezone.now()
        hospital.save(update_fields=["data_updated_at", "updated_at"])
        log_action(
            actor,
            "beds.update",
            hospital,
            changes={"beds_count": len(updated_items)},
            request=request,
        )
    return list(hospital.beds.all())


def set_facilities(
    hospital: Hospital,
    actor,
    facilities_data: list[dict[str, Any]],
    request=None,
) -> list[HospitalFacility]:
    """Upsert hospital facilities and sync has_emergency_dept."""
    codes = [item["code"].strip().upper() for item in facilities_data]
    facilities_by_code = {f.code: f for f in Facility.objects.filter(code__in=codes)}
    missing = set(codes) - set(facilities_by_code.keys())
    if missing:
        raise DomainError(
            "VALIDATION_ERROR",
            "Unknown facility codes.",
            status.HTTP_400_BAD_REQUEST,
            {"facilities": [f"Unknown facility codes: {', '.join(sorted(missing))}"]},
        )

    with transaction.atomic():
        for item in facilities_data:
            code = item["code"].strip().upper()
            facility = facilities_by_code[code]
            HospitalFacility.objects.update_or_create(
                hospital=hospital,
                facility=facility,
                defaults={
                    "is_available": item["is_available"],
                    "quantity": item.get("quantity"),
                    "notes": item.get("notes", ""),
                    "updated_by": actor if getattr(actor, "is_authenticated", False) else None,
                },
            )

        hospital.has_emergency_dept = HospitalFacility.objects.filter(
            hospital=hospital,
            facility__code="EMERGENCY_DEPT",
            is_available=True,
        ).exists()
        hospital.data_updated_at = timezone.now()
        hospital.save(update_fields=["has_emergency_dept", "data_updated_at", "updated_at"])
        log_action(
            actor,
            "facilities.update",
            hospital,
            changes={"codes": codes},
            request=request,
        )
    return list(hospital.facilities.select_related("facility").all())


def set_blood_stock(
    hospital: Hospital,
    actor,
    stock_data: list[dict[str, Any]],
    request=None,
) -> list[BloodStock]:
    """Upsert blood bank stock for hospitals with BLOOD_BANK facility."""
    has_blood_bank = HospitalFacility.objects.filter(
        hospital=hospital,
        facility__code="BLOOD_BANK",
        is_available=True,
    ).exists()
    if not has_blood_bank:
        raise DomainError(
            "VALIDATION_ERROR",
            "This hospital does not have an active blood bank facility.",
            status.HTTP_400_BAD_REQUEST,
            {"non_field_errors": ["Enable BLOOD_BANK facility before updating blood stock."]},
        )

    with transaction.atomic():
        for item in stock_data:
            BloodStock.objects.update_or_create(
                hospital=hospital,
                blood_group=item["blood_group"],
                component=item["component"],
                defaults={
                    "units": item["units"],
                    "updated_by": actor if getattr(actor, "is_authenticated", False) else None,
                },
            )

        hospital.data_updated_at = timezone.now()
        hospital.save(update_fields=["data_updated_at", "updated_at"])
        log_action(
            actor,
            "blood_stock.update",
            hospital,
            changes={"entries": len(stock_data)},
            request=request,
        )
    return list(hospital.blood_stock.all())


def import_hospitals_from_csv(
    file_obj,
    *,
    actor=None,
    verify: bool = False,
    dry_run: bool = False,
    request=None,
) -> dict[str, Any]:
    """Import or update hospitals from a CSV stream/file."""
    raw = file_obj.read()
    text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw
    reader = csv.DictReader(io.StringIO(text))

    districts_by_code = {d.code.upper(): d for d in District.objects.all()}
    facilities_by_code = {f.code.upper(): f for f in Facility.objects.all()}
    specialties_by_slug = {s.slug: s for s in Specialty.objects.all()}

    created_count = 0
    updated_count = 0
    errors: list[dict[str, Any]] = []
    preview_rows: list[dict[str, Any]] = []

    with transaction.atomic():
        for row_num, row in enumerate(reader, start=2):
            try:
                name_en = (row.get("name_en") or "").strip()
                district_code = (row.get("district_code") or "").strip().upper()
                if not name_en:
                    raise ValueError("Missing name_en")
                district = districts_by_code.get(district_code)
                if district is None:
                    raise ValueError(f"Unknown district_code '{district_code}'")

                lat = float(row["lat"])
                lng = float(row["lng"])
                location = point_from_latlng(lat, lng)

                hospital_type = (row.get("hospital_type") or "other").strip()
                ownership = (row.get("ownership") or "government").strip()
                if hospital_type not in Hospital.HospitalType.values:
                    raise ValueError(f"Invalid hospital_type '{hospital_type}'")
                if ownership not in Hospital.Ownership.values:
                    raise ValueError(f"Invalid ownership '{ownership}'")

                is_24x7 = str(row.get("is_24x7", "true")).strip().lower() in (
                    "true",
                    "1",
                    "yes",
                )

                defaults = {
                    "name_ml": (row.get("name_ml") or "").strip(),
                    "hospital_type": hospital_type,
                    "ownership": ownership,
                    "address_line": (row.get("address_line") or "").strip(),
                    "locality": (row.get("locality") or "").strip(),
                    "pincode": (row.get("pincode") or "").strip()[:6],
                    "location": location,
                    "phone": (row.get("phone") or "").strip(),
                    "emergency_phone": (row.get("emergency_phone") or "").strip(),
                    "email": (row.get("email") or "").strip(),
                    "website": (row.get("website") or "").strip(),
                    "is_24x7": is_24x7,
                    "source": Hospital.Source.CSV_IMPORT,
                }
                if verify:
                    defaults["is_verified"] = True
                    defaults["verified_at"] = timezone.now()
                    if actor is not None and getattr(actor, "is_authenticated", False):
                        defaults["verified_by"] = actor

                hospital, was_created = Hospital.objects.update_or_create(
                    name_en=name_en,
                    district=district,
                    defaults=defaults,
                )

                fac_codes = [
                    c.strip().upper() for c in (row.get("facilities") or "").split(";") if c.strip()
                ]
                for code in fac_codes:
                    fac = facilities_by_code.get(code)
                    if fac is None:
                        raise ValueError(f"Unknown facility code '{code}'")
                    HospitalFacility.objects.update_or_create(
                        hospital=hospital,
                        facility=fac,
                        defaults={"is_available": True},
                    )

                hospital.has_emergency_dept = "EMERGENCY_DEPT" in fac_codes or (
                    HospitalFacility.objects.filter(
                        hospital=hospital,
                        facility__code="EMERGENCY_DEPT",
                        is_available=True,
                    ).exists()
                )
                hospital.save(update_fields=["has_emergency_dept", "updated_at"])

                spec_slugs = [
                    s.strip() for s in (row.get("specialties") or "").split(";") if s.strip()
                ]
                spec_objs = []
                for slug in spec_slugs:
                    spec = specialties_by_slug.get(slug)
                    if spec is None:
                        raise ValueError(f"Unknown specialty slug '{slug}'")
                    spec_objs.append(spec)
                if spec_objs:
                    hospital.specialties.set(spec_objs)

                if was_created:
                    created_count += 1
                else:
                    updated_count += 1
                preview_rows.append(
                    {
                        "row": row_num,
                        "name_en": name_en,
                        "district_code": district_code,
                        "action": "create" if was_created else "update",
                    }
                )
            except Exception as exc:
                errors.append({"row": row_num, "error": str(exc)})

        if dry_run:
            transaction.set_rollback(True)
        elif actor is not None and getattr(actor, "is_authenticated", False):
            log_action(
                actor,
                "hospital.csv_import",
                actor,
                changes={"created": created_count, "updated": updated_count, "errors": len(errors)},
                request=request,
            )

    return {
        "created": created_count,
        "updated": updated_count,
        "errors": errors,
        "preview": preview_rows[:50],
        "dry_run": dry_run,
    }
