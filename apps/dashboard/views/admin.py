import csv
import json
from datetime import timedelta

from django.contrib import messages
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from apps.accounts.models import User
from apps.ambulances.models import Ambulance, AmbulanceProvider, AmbulanceTrip, ProviderStaff
from apps.ambulances.services import cancel_trip
from apps.audit.models import AuditLog
from apps.audit.services import log_action
from apps.core.geo import point_from_latlng
from apps.core.models import AppSetting
from apps.core.serializers import BLOOD_GROUP_DB_TO_DISPLAY, BloodGroup
from apps.dashboard.mixins import AdminRequiredMixin, mask_phone
from apps.donors.models import BloodRequest, DonorProfile
from apps.donors.services import cancel_blood_request
from apps.emergencies.models import EmergencyRequest, EmergencyType, Helpline
from apps.emergencies.services import flag_sos_false, resolve_sos
from apps.hospitals.models import (
    BedAvailability,
    BloodStock,
    Facility,
    Hospital,
    HospitalFacility,
    HospitalStaff,
    Specialty,
)
from apps.hospitals.services import import_hospitals_from_csv
from apps.locations.models import District
from apps.notifications.models import Broadcast
from apps.notifications.services import execute_broadcast


class _Echo:
    def write(self, value):
        return value


class AdminOverviewView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/overview.html"
    active_nav = "overview"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        today_start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
        fresh_cutoff = timezone.now() - timedelta(minutes=10)

        ctx["kpis"] = {
            "active_sos": EmergencyRequest.objects.filter(
                status__in=EmergencyRequest.ACTIVE_STATUSES
            ).count(),
            "ambulances_online": Ambulance.objects.filter(
                status__in=[Ambulance.Status.AVAILABLE, Ambulance.Status.ON_TRIP],
                is_active=True,
            ).count(),
            "ambulances_fresh": Ambulance.objects.filter(
                status=Ambulance.Status.AVAILABLE,
                last_location_at__gte=fresh_cutoff,
            ).count(),
            "trips_today": AmbulanceTrip.objects.filter(created_at__gte=today_start).count(),
            "open_blood_requests": BloodRequest.objects.filter(
                status__in=BloodRequest.OPEN_STATUSES
            ).count(),
            "donors_total": DonorProfile.objects.filter(consent_given_at__isnull=False).count(),
            "hospitals_verified": Hospital.objects.filter(is_verified=True, is_active=True).count(),
            "hospitals_pending": Hospital.objects.filter(is_verified=False, is_active=True).count(),
            "users_total": User.objects.filter(is_active=True, deleted_at__isnull=True).count(),
            "providers_total": AmbulanceProvider.objects.filter(is_active=True).count(),
        }

        donors_by_group = list(
            DonorProfile.objects.filter(consent_given_at__isnull=False)
            .values("blood_group")
            .annotate(total=Count("id"))
            .order_by("blood_group")
        )
        ctx["donors_chart_json"] = json.dumps(
            {
                "labels": [
                    BLOOD_GROUP_DB_TO_DISPLAY.get(r["blood_group"], r["blood_group"])
                    for r in donors_by_group
                ],
                "values": [r["total"] for r in donors_by_group],
            }
        )

        hosp_by_district = list(
            District.objects.annotate(
                h_count=Count("hospitals", filter=Q(hospitals__is_verified=True))
            ).order_by("sort_order")
        )
        ctx["districts_chart_json"] = json.dumps(
            {
                "labels": [d.code for d in hosp_by_district],
                "values": [d.h_count for d in hosp_by_district],
            }
        )

        ctx["recent_sos"] = EmergencyRequest.objects.select_related(
            "emergency_type", "user", "district"
        ).order_by("-created_at")[:8]
        ctx["recent_audits"] = AuditLog.objects.select_related("actor").order_by("-created_at")[:12]
        return ctx


class AdminHospitalListView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/hospitals.html"
    active_nav = "hospitals"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        qs = Hospital.objects.select_related("district").order_by("-created_at")
        q = (self.request.GET.get("q") or "").strip()
        district = (self.request.GET.get("district") or "").strip()
        verified = (self.request.GET.get("verified") or "").strip()

        if q:
            qs = qs.filter(
                Q(name_en__icontains=q) | Q(locality__icontains=q) | Q(phone__icontains=q)
            )
        if district:
            qs = qs.filter(district__code=district)
        if verified == "1":
            qs = qs.filter(is_verified=True)
        elif verified == "0":
            qs = qs.filter(is_verified=False)

        page_obj = Paginator(qs, 25).get_page(self.request.GET.get("page"))
        ctx.update(
            {
                "page_obj": page_obj,
                "districts": District.objects.all(),
                "hospital_types": Hospital.HospitalType.choices,
                "ownerships": Hospital.Ownership.choices,
                "q": q,
                "selected_district": district,
                "selected_verified": verified,
            }
        )
        return ctx


class AdminHospitalCreateView(AdminRequiredMixin, View):
    def post(self, request):
        try:
            district = get_object_or_404(District, code=request.POST["district_code"])
            lat = float(request.POST["lat"])
            lng = float(request.POST["lng"])
            hosp = Hospital.objects.create(
                name_en=request.POST["name_en"].strip(),
                name_ml=(request.POST.get("name_ml") or "").strip(),
                hospital_type=request.POST.get("hospital_type", Hospital.HospitalType.GENERAL),
                ownership=request.POST.get("ownership", Hospital.Ownership.GOVERNMENT),
                address_line=request.POST.get("address_line", "").strip(),
                locality=request.POST.get("locality", "").strip(),
                district=district,
                pincode=request.POST.get("pincode", "").strip()[:6],
                location=point_from_latlng(lat, lng),
                phone=request.POST.get("phone", "").strip(),
                emergency_phone=request.POST.get("emergency_phone", "").strip(),
                is_24x7=request.POST.get("is_24x7") == "on",
                has_emergency_dept=request.POST.get("has_emergency_dept") == "on",
                is_verified=request.POST.get("is_verified") == "on",
                verified_by=request.user if request.POST.get("is_verified") == "on" else None,
                verified_at=timezone.now() if request.POST.get("is_verified") == "on" else None,
                source=Hospital.Source.ADMIN,
            )
            log_action(request.user, "hospital.create", hosp, request=request)
            messages.success(request, f"Hospital '{hosp.name_en}' created.")
        except Exception as exc:
            messages.error(request, f"Could not create hospital: {exc}")
        return redirect("/dashboard/admin/hospitals/")


class AdminHospitalDetailView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/hospital_detail.html"
    active_nav = "hospitals"

    def get_hospital(self):
        return get_object_or_404(
            Hospital.objects.select_related("district").prefetch_related(
                "specialties",
                "beds",
                "blood_stock",
                "facilities__facility",
                "staff__user",
            ),
            pk=self.kwargs["pk"],
        )

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        hosp = self.get_hospital()
        beds_by_type = {b.bed_type: b for b in hosp.beds.all()}
        bed_rows = [
            {
                "code": val,
                "label": lbl,
                "total": beds_by_type[val].total if val in beds_by_type else 0,
                "available": beds_by_type[val].available if val in beds_by_type else 0,
            }
            for val, lbl in BedAvailability.BedType.choices
        ]
        fac_by_code = {hf.facility.code: hf for hf in hosp.facilities.all()}
        facility_rows = [
            {
                "facility": fac,
                "is_available": fac_by_code[fac.code].is_available
                if fac.code in fac_by_code
                else False,
                "quantity": fac_by_code[fac.code].quantity
                if fac.code in fac_by_code and fac_by_code[fac.code].quantity is not None
                else "",
                "notes": fac_by_code[fac.code].notes if fac.code in fac_by_code else "",
            }
            for fac in Facility.objects.all()
        ]
        stock_by_bg = {
            s.blood_group: s.units
            for s in hosp.blood_stock.filter(component=BloodStock.Component.WHOLE_BLOOD)
        }
        blood_rows = [
            {
                "code": bg,
                "label": BLOOD_GROUP_DB_TO_DISPLAY.get(bg, bg),
                "units": stock_by_bg.get(bg, 0),
            }
            for bg in BloodGroup.values
        ]
        ctx.update(
            {
                "hospital": hosp,
                "lat": hosp.location.y if hosp.location else 9.9816,
                "lng": hosp.location.x if hosp.location else 76.2673,
                "districts": District.objects.all(),
                "hospital_types": Hospital.HospitalType.choices,
                "ownerships": Hospital.Ownership.choices,
                "specialties": Specialty.objects.filter(is_active=True),
                "selected_specialty_ids": set(hosp.specialties.values_list("id", flat=True)),
                "bed_rows": bed_rows,
                "facility_rows": facility_rows,
                "blood_rows": blood_rows,
                "staff_list": hosp.staff.select_related("user").all(),
                "staff_roles": HospitalStaff.StaffRole.choices,
                "recent_alerts": hosp.emergency_alerts.select_related(
                    "emergency__emergency_type"
                ).order_by("-created_at")[:10],
            }
        )
        return ctx

    def post(self, request, pk):
        hosp = get_object_or_404(Hospital, pk=pk)
        section = request.POST.get("section", "profile")

        if section == "profile":
            try:
                district = get_object_or_404(District, code=request.POST["district_code"])
                lat = float(request.POST["lat"])
                lng = float(request.POST["lng"])
                hosp.name_en = request.POST["name_en"].strip()
                hosp.name_ml = (request.POST.get("name_ml") or "").strip()
                hosp.hospital_type = request.POST.get("hospital_type", hosp.hospital_type)
                hosp.ownership = request.POST.get("ownership", hosp.ownership)
                hosp.district = district
                hosp.address_line = request.POST.get("address_line", "").strip()
                hosp.locality = request.POST.get("locality", "").strip()
                hosp.pincode = request.POST.get("pincode", "").strip()[:6]
                hosp.location = point_from_latlng(lat, lng)
                hosp.phone = request.POST.get("phone", "").strip()
                hosp.emergency_phone = request.POST.get("emergency_phone", "").strip()
                hosp.email = (request.POST.get("email") or "").strip()
                hosp.website = (request.POST.get("website") or "").strip()
                hosp.is_24x7 = request.POST.get("is_24x7") == "on"
                hosp.has_emergency_dept = request.POST.get("has_emergency_dept") == "on"
                was_verified = hosp.is_verified
                hosp.is_verified = request.POST.get("is_verified") == "on"
                if hosp.is_verified and not was_verified:
                    hosp.verified_by = request.user
                    hosp.verified_at = timezone.now()
                hosp.is_active = request.POST.get("is_active") == "on"
                hosp.data_updated_at = timezone.now()
                hosp.save()
                spec_ids = request.POST.getlist("specialties")
                hosp.specialties.set(Specialty.objects.filter(id__in=spec_ids))
                log_action(request.user, "hospital.update", hosp, request=request)
                messages.success(request, f"Updated hospital details for '{hosp.name_en}'.")
            except Exception as exc:
                messages.error(request, f"Could not update hospital: {exc}")

        elif section == "beds":
            for val, _ in BedAvailability.BedType.choices:
                total = max(0, int(request.POST.get(f"total_{val}", 0) or 0))
                avail = max(0, min(total, int(request.POST.get(f"avail_{val}", 0) or 0)))
                BedAvailability.objects.update_or_create(
                    hospital=hosp,
                    bed_type=val,
                    defaults={"total": total, "available": avail, "updated_by": request.user},
                )
            hosp.data_updated_at = timezone.now()
            hosp.save(update_fields=["data_updated_at", "updated_at"])
            log_action(request.user, "hospital.update_beds", hosp, request=request)
            messages.success(request, "Bed availability updated.")

        elif section == "facilities":
            for fac in Facility.objects.all():
                is_avail = request.POST.get(f"fac_avail_{fac.code}") == "on"
                qty_raw = (request.POST.get(f"fac_qty_{fac.code}") or "").strip()
                qty = int(qty_raw) if qty_raw.isdigit() else None
                notes = (request.POST.get(f"fac_notes_{fac.code}") or "").strip()
                HospitalFacility.objects.update_or_create(
                    hospital=hosp,
                    facility=fac,
                    defaults={
                        "is_available": is_avail,
                        "quantity": qty,
                        "notes": notes,
                        "updated_by": request.user,
                    },
                )
            hosp.data_updated_at = timezone.now()
            hosp.save(update_fields=["data_updated_at", "updated_at"])
            log_action(request.user, "hospital.update_facilities", hosp, request=request)
            messages.success(request, "Hospital facilities updated.")

        elif section == "blood_stock":
            for bg in BloodGroup.values:
                units = max(0, int(request.POST.get(f"units_{bg}", 0) or 0))
                BloodStock.objects.update_or_create(
                    hospital=hosp,
                    blood_group=bg,
                    component=BloodStock.Component.WHOLE_BLOOD,
                    defaults={"units": units, "updated_by": request.user},
                )
            hosp.data_updated_at = timezone.now()
            hosp.save(update_fields=["data_updated_at", "updated_at"])
            log_action(request.user, "hospital.update_blood_stock", hosp, request=request)
            messages.success(request, "Blood bank stock updated.")

        elif section == "add_staff":
            phone = (request.POST.get("staff_phone") or "").strip()
            email = (request.POST.get("staff_email") or "").strip() or None
            name = (request.POST.get("staff_name") or "").strip()
            password = (request.POST.get("staff_password") or "").strip() or "Hospital@123"
            staff_role = request.POST.get("staff_role", HospitalStaff.StaffRole.HOSPITAL_ADMIN)
            user = User.objects.filter(
                Q(phone=phone) | (Q(email=email) if email else Q(pk=None))
            ).first()
            if user is None:
                user = User.objects.create_user(
                    phone=phone or None,
                    email=email,
                    password=password,
                    full_name=name,
                    role=User.Role.HOSPITAL_STAFF,
                    is_phone_verified=True,
                )
            else:
                user.role = User.Role.HOSPITAL_STAFF
                if name:
                    user.full_name = name
                if password:
                    user.set_password(password)
                user.save()
            HospitalStaff.objects.update_or_create(
                user=user,
                defaults={"hospital": hosp, "staff_role": staff_role, "is_active": True},
            )
            log_action(
                request.user, "hospital.staff_assign", hosp, {"user_id": str(user.id)}, request
            )
            messages.success(request, f"Assigned staff {user} to {hosp.name_en}.")

        elif section == "toggle_staff":
            member = get_object_or_404(
                HospitalStaff, pk=request.POST.get("staff_id"), hospital=hosp
            )
            member.is_active = not member.is_active
            member.save(update_fields=["is_active", "updated_at"])
            log_action(request.user, "hospital.staff_toggle", hosp, request=request)
            messages.info(request, f"Updated staff status for {member.user}.")

        return redirect(f"/dashboard/admin/hospitals/{hosp.id}/")


class AdminHospitalActionView(AdminRequiredMixin, View):
    def post(self, request, pk):
        hosp = get_object_or_404(Hospital, pk=pk)
        action = request.POST.get("action")
        if action == "verify":
            hosp.is_verified = True
            hosp.verified_by = request.user
            hosp.verified_at = timezone.now()
            hosp.save(update_fields=["is_verified", "verified_by", "verified_at", "updated_at"])
            log_action(request.user, "hospital.verify", hosp, request=request)
            messages.success(request, f"Verified {hosp.name_en}.")
        elif action == "unverify":
            hosp.is_verified = False
            hosp.save(update_fields=["is_verified", "updated_at"])
            log_action(request.user, "hospital.unverify", hosp, request=request)
            messages.info(request, f"Unverified {hosp.name_en}.")
        elif action == "toggle_active":
            hosp.is_active = not hosp.is_active
            hosp.save(update_fields=["is_active", "updated_at"])
            log_action(
                request.user,
                "hospital.toggle_active",
                hosp,
                changes={"is_active": hosp.is_active},
                request=request,
            )
            messages.info(request, f"Updated active status for {hosp.name_en}.")
        elif action == "add_staff":
            phone = (request.POST.get("staff_phone") or "").strip()
            email = (request.POST.get("staff_email") or "").strip() or None
            name = (request.POST.get("staff_name") or "").strip()
            password = (request.POST.get("staff_password") or "").strip() or "Hospital@123"
            staff_role = request.POST.get("staff_role", HospitalStaff.StaffRole.HOSPITAL_ADMIN)
            user = User.objects.filter(
                Q(phone=phone) | (Q(email=email) if email else Q(pk=None))
            ).first()
            if user is None:
                user = User.objects.create_user(
                    phone=phone or None,
                    email=email,
                    password=password,
                    full_name=name,
                    role=User.Role.HOSPITAL_STAFF,
                    is_phone_verified=True,
                )
            else:
                user.role = User.Role.HOSPITAL_STAFF
                if password:
                    user.set_password(password)
                user.save()
            HospitalStaff.objects.update_or_create(
                user=user,
                defaults={"hospital": hosp, "staff_role": staff_role, "is_active": True},
            )
            log_action(
                request.user, "hospital.staff_assign", hosp, {"user_id": str(user.id)}, request
            )
            messages.success(request, f"Assigned hospital staff {user} to {hosp.name_en}.")
        return redirect("/dashboard/admin/hospitals/")


class AdminHospitalImportView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/hospitals_import.html"
    active_nav = "hospitals"

    def post(self, request):
        ctx = self.get_context_data()
        csv_file = request.FILES.get("csv_file")
        if csv_file is None:
            messages.error(request, "Please select a CSV file to upload.")
            return self.render_to_response(ctx)
        dry_run = request.POST.get("dry_run") == "1"
        verify = request.POST.get("verify") == "on"
        result = import_hospitals_from_csv(
            csv_file,
            actor=request.user,
            verify=verify,
            dry_run=dry_run,
            request=request,
        )
        ctx["result"] = result
        if not dry_run:
            messages.success(
                request,
                f"Imported CSV: created={result['created']}, updated={result['updated']}, "
                f"errors={len(result['errors'])}.",
            )
        return self.render_to_response(ctx)


class AdminProviderListView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/providers.html"
    active_nav = "providers"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["providers"] = (
            AmbulanceProvider.objects.select_related("district")
            .annotate(fleet_count=Count("ambulances"))
            .order_by("-created_at")
        )
        ctx["districts"] = District.objects.all()
        ctx["provider_types"] = AmbulanceProvider.ProviderType.choices
        return ctx

    def post(self, request):
        action = request.POST.get("action")
        if action == "create":
            district = get_object_or_404(District, code=request.POST["district_code"])
            prov = AmbulanceProvider.objects.create(
                name=request.POST["name"].strip(),
                provider_type=request.POST.get(
                    "provider_type", AmbulanceProvider.ProviderType.PRIVATE
                ),
                phone=request.POST["phone"].strip(),
                email=(request.POST.get("email") or "").strip(),
                district=district,
                address=request.POST.get("address", "").strip(),
                license_number=request.POST.get("license_number", "").strip(),
                is_verified=request.POST.get("is_verified") == "on",
                is_active=True,
            )
            log_action(request.user, "provider.create", prov, request=request)
            messages.success(request, f"Provider '{prov.name}' created.")
        elif action in ("verify", "toggle_active"):
            prov = get_object_or_404(AmbulanceProvider, pk=request.POST.get("provider_id"))
            if action == "verify":
                prov.is_verified = not prov.is_verified
                prov.save(update_fields=["is_verified", "updated_at"])
                log_action(
                    request.user,
                    "provider.verify",
                    prov,
                    {"is_verified": prov.is_verified},
                    request,
                )
            else:
                prov.is_active = not prov.is_active
                prov.save(update_fields=["is_active", "updated_at"])
                log_action(
                    request.user,
                    "provider.toggle_active",
                    prov,
                    {"is_active": prov.is_active},
                    request,
                )
            messages.success(request, f"Updated provider '{prov.name}'.")
        return redirect("/dashboard/admin/providers/")


class AdminProviderDetailView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/provider_detail.html"
    active_nav = "providers"

    def get_provider(self):
        return get_object_or_404(
            AmbulanceProvider.objects.select_related("district").prefetch_related(
                "ambulances__driver",
                "staff__user",
            ),
            pk=self.kwargs["pk"],
        )

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        prov = self.get_provider()
        ambulances = prov.ambulances.select_related("driver").order_by("registration_number")
        staff = prov.staff.select_related("user").order_by("-created_at")
        drivers = User.objects.filter(
            provider_membership__provider=prov,
            provider_membership__is_active=True,
        ).distinct()
        trips = (
            AmbulanceTrip.objects.filter(ambulance__provider=prov)
            .select_related("ambulance", "requester", "destination_hospital")
            .order_by("-created_at")[:25]
        )
        ctx.update(
            {
                "provider": prov,
                "districts": District.objects.all(),
                "provider_types": AmbulanceProvider.ProviderType.choices,
                "ambulances": ambulances,
                "vehicle_types": Ambulance.VehicleType.choices,
                "ambulance_statuses": Ambulance.Status.choices,
                "staff_list": staff,
                "staff_roles": ProviderStaff.StaffRole.choices,
                "drivers": drivers,
                "recent_trips": trips,
                "stats": {
                    "fleet_total": ambulances.count(),
                    "fleet_online": ambulances.filter(
                        status__in=[Ambulance.Status.AVAILABLE, Ambulance.Status.ON_TRIP],
                        is_active=True,
                    ).count(),
                    "staff_count": staff.filter(is_active=True).count(),
                    "trips_total": AmbulanceTrip.objects.filter(ambulance__provider=prov).count(),
                },
            }
        )
        return ctx

    def post(self, request, pk):
        prov = get_object_or_404(AmbulanceProvider, pk=pk)
        section = request.POST.get("section", "profile")

        if section == "profile":
            try:
                district = get_object_or_404(District, code=request.POST["district_code"])
                prov.name = request.POST["name"].strip()
                prov.provider_type = request.POST.get("provider_type", prov.provider_type)
                prov.district = district
                prov.phone = request.POST["phone"].strip()
                prov.email = (request.POST.get("email") or "").strip()
                prov.address = request.POST.get("address", "").strip()
                prov.license_number = request.POST.get("license_number", "").strip()
                prov.is_verified = request.POST.get("is_verified") == "on"
                prov.is_active = request.POST.get("is_active") == "on"
                prov.save()
                log_action(request.user, "provider.update", prov, request=request)
                messages.success(request, f"Updated provider '{prov.name}'.")
            except Exception as exc:
                messages.error(request, f"Could not update provider: {exc}")

        elif section == "add_ambulance":
            reg = request.POST.get("registration_number", "").strip().upper()
            vtype = request.POST.get("vehicle_type", Ambulance.VehicleType.BLS)
            driver_mode = request.POST.get("driver_mode", "existing")
            driver = None
            if driver_mode == "new":
                d_phone = (request.POST.get("new_driver_phone") or "").strip()
                d_email = (request.POST.get("new_driver_email") or "").strip() or None
                d_name = (request.POST.get("new_driver_name") or "").strip()
                d_pass = (request.POST.get("new_driver_password") or "").strip() or "Driver@123"
                if d_phone or d_email:
                    driver = User.objects.filter(
                        Q(phone=d_phone) | (Q(email=d_email) if d_email else Q(pk=None))
                    ).first()
                    if driver is None:
                        driver = User.objects.create_user(
                            phone=d_phone or None,
                            email=d_email,
                            password=d_pass,
                            full_name=d_name,
                            role=User.Role.AMBULANCE_DRIVER,
                            is_phone_verified=True,
                        )
                    else:
                        driver.role = User.Role.AMBULANCE_DRIVER
                        if d_name:
                            driver.full_name = d_name
                        if d_pass:
                            driver.set_password(d_pass)
                        driver.save()
                    ProviderStaff.objects.update_or_create(
                        user=driver,
                        defaults={
                            "provider": prov,
                            "staff_role": ProviderStaff.StaffRole.DRIVER,
                            "is_active": True,
                        },
                    )
            else:
                driver_id = request.POST.get("driver_id") or None
                driver = User.objects.filter(pk=driver_id).first() if driver_id else None

            if reg:
                Ambulance.objects.update_or_create(
                    registration_number=reg,
                    defaults={
                        "provider": prov,
                        "vehicle_type": vtype,
                        "driver": driver,
                        "status": Ambulance.Status.AVAILABLE,
                        "is_verified": prov.is_verified,
                        "is_active": True,
                    },
                )
                log_action(
                    request.user,
                    "ambulance.create",
                    prov,
                    {"reg": reg, "driver_id": str(driver.id) if driver else None},
                    request,
                )
                msg = f"Saved ambulance {reg}"
                if driver:
                    msg += f" with driver {driver.full_name or driver.phone}"
                messages.success(request, msg + ".")

        elif section == "update_ambulance":
            amb = get_object_or_404(Ambulance, pk=request.POST.get("ambulance_id"), provider=prov)
            amb.vehicle_type = request.POST.get("vehicle_type", amb.vehicle_type)
            amb.status = request.POST.get("status", amb.status)
            driver_id = request.POST.get("driver_id") or None
            amb.driver = User.objects.filter(pk=driver_id).first() if driver_id else None
            amb.is_verified = request.POST.get("is_verified") == "on"
            amb.is_active = request.POST.get("is_active") == "on"
            amb.save()
            log_action(request.user, "ambulance.update", amb, request=request)
            messages.success(request, f"Updated ambulance {amb.registration_number}.")

        elif section == "add_staff":
            phone = (request.POST.get("staff_phone") or "").strip()
            email = (request.POST.get("staff_email") or "").strip() or None
            name = (request.POST.get("staff_name") or "").strip()
            password = (request.POST.get("staff_password") or "").strip() or "Provider@123"
            staff_role = request.POST.get("staff_role", ProviderStaff.StaffRole.DRIVER)
            user_role = (
                User.Role.AMBULANCE_DRIVER
                if staff_role == ProviderStaff.StaffRole.DRIVER
                else User.Role.PROVIDER_STAFF
            )
            user = User.objects.filter(
                Q(phone=phone) | (Q(email=email) if email else Q(pk=None))
            ).first()
            if user is None:
                user = User.objects.create_user(
                    phone=phone or None,
                    email=email,
                    password=password,
                    full_name=name,
                    role=user_role,
                    is_phone_verified=True,
                )
            else:
                user.role = user_role
                if name:
                    user.full_name = name
                if password:
                    user.set_password(password)
                user.save()
            ProviderStaff.objects.update_or_create(
                user=user,
                defaults={"provider": prov, "staff_role": staff_role, "is_active": True},
            )
            log_action(
                request.user, "provider.staff_assign", prov, {"user_id": str(user.id)}, request
            )
            messages.success(request, f"Assigned {user} to {prov.name}.")

        elif section == "toggle_staff":
            member = get_object_or_404(
                ProviderStaff, pk=request.POST.get("staff_id"), provider=prov
            )
            member.is_active = not member.is_active
            member.save(update_fields=["is_active", "updated_at"])
            log_action(request.user, "provider.staff_toggle", prov, request=request)
            messages.info(request, f"Updated staff status for {member.user}.")

        return redirect(f"/dashboard/admin/providers/{prov.id}/")


class AdminUserListView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/users.html"
    active_nav = "users"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # Never display superadmins/admins here; Ambulance Drivers have their own sub-menu
        qs = (
            User.objects.select_related("district", "donor_profile", "donor_profile__district")
            .exclude(is_superuser=True)
            .exclude(role__in=[User.Role.ADMIN, User.Role.AMBULANCE_DRIVER])
            .order_by("-date_joined")
        )
        q = (self.request.GET.get("q") or "").strip()
        blood_group = (self.request.GET.get("blood_group") or "").strip()
        donor_only = (self.request.GET.get("donor_only") or "").strip()
        district = (self.request.GET.get("district") or "").strip()

        if q:
            qs = qs.filter(
                Q(full_name__icontains=q) | Q(phone__icontains=q) | Q(email__icontains=q)
            )
        if blood_group:
            qs = qs.filter(donor_profile__blood_group=blood_group)
        if donor_only == "1":
            qs = qs.filter(donor_profile__isnull=False)
        elif donor_only == "available":
            qs = qs.filter(donor_profile__is_available=True)
        if district:
            qs = qs.filter(Q(district__code=district) | Q(donor_profile__district__code=district))

        page_obj = Paginator(qs, 25).get_page(self.request.GET.get("page"))
        revealed_id = self.request.GET.get("reveal")
        rows = []
        for u in page_obj:
            is_revealed = revealed_id == str(u.id)
            if is_revealed:
                log_action(self.request.user, "user.reveal_phone", u, request=self.request)
            donor = getattr(u, "donor_profile", None)
            rows.append(
                {
                    "user": u,
                    "donor": donor,
                    "blood_group_display": BLOOD_GROUP_DB_TO_DISPLAY.get(
                        donor.blood_group, donor.blood_group
                    )
                    if donor
                    else "",
                    "display_phone": u.phone if is_revealed else mask_phone(u.phone),
                    "revealed": is_revealed,
                }
            )

        ctx.update(
            {
                "page_obj": page_obj,
                "user_rows": rows,
                "blood_groups": BloodGroup.choices,
                "districts": District.objects.all(),
                "q": q,
                "selected_blood_group": blood_group,
                "selected_donor_only": donor_only,
                "selected_district": district,
            }
        )
        return ctx

    def post(self, request):
        action = request.POST.get("action")
        if action == "create_user":
            phone = (request.POST.get("phone") or "").strip()
            email = (request.POST.get("email") or "").strip() or None
            full_name = (request.POST.get("full_name") or "").strip()
            password = (request.POST.get("password") or "").strip() or "MedKerala@123"
            district_code = (request.POST.get("district_code") or "").strip()
            district = (
                District.objects.filter(code=district_code).first() if district_code else None
            )
            blood_group = (request.POST.get("blood_group") or "").strip()
            weight_raw = (request.POST.get("weight_kg") or "60").strip()
            is_available = request.POST.get("is_available") == "on"
            user = User.objects.filter(
                Q(phone=phone) | (Q(email=email) if email else Q(pk=None))
            ).first()
            if user is None:
                user = User.objects.create_user(
                    phone=phone or None,
                    email=email,
                    password=password,
                    full_name=full_name,
                    district=district,
                    role=User.Role.CITIZEN,
                    is_phone_verified=True,
                )
            else:
                if full_name:
                    user.full_name = full_name
                if district:
                    user.district = district
                user.save()
            if blood_group in BloodGroup.values:
                DonorProfile.objects.update_or_create(
                    user=user,
                    defaults={
                        "blood_group": blood_group,
                        "weight_kg": float(weight_raw or 60),
                        "next_eligible_date": timezone.now().date(),
                        "is_available": is_available,
                        "district": district,
                        "is_verified": True,
                    },
                )
            log_action(request.user, "user.create", user, request=request)
            messages.success(request, f"Saved user {user.full_name or user.phone}.")
            return redirect("/dashboard/admin/users/")

        target = get_object_or_404(User, pk=request.POST.get("user_id"))
        if target.is_superuser or target.role == User.Role.ADMIN:
            return redirect("/dashboard/admin/users/")
        if action == "toggle_active" and target.id != request.user.id:
            target.is_active = not target.is_active
            target.save(update_fields=["is_active", "updated_at"])
            log_action(
                request.user, "user.toggle_active", target, {"is_active": target.is_active}, request
            )
            messages.info(request, f"Updated active flag for {target}.")
        elif action == "toggle_sos_block":
            target.is_sos_blocked = not target.is_sos_blocked
            target.save(update_fields=["is_sos_blocked", "updated_at"])
            log_action(
                request.user,
                "user.sos_block",
                target,
                {"is_sos_blocked": target.is_sos_blocked},
                request=request,
            )
            messages.info(request, f"Updated SOS block for {target}.")
        elif action == "verify_donor":
            donor = getattr(target, "donor_profile", None)
            if donor is not None:
                donor.is_verified = not donor.is_verified
                donor.save(update_fields=["is_verified", "updated_at"])
                log_action(
                    request.user, "donor.verify", donor, {"is_verified": donor.is_verified}, request
                )
                messages.success(request, f"Updated donor verification for {target}.")
        elif action == "toggle_donor_availability":
            donor = getattr(target, "donor_profile", None)
            if donor is not None:
                donor.is_available = not donor.is_available
                donor.save(update_fields=["is_available", "updated_at"])
                log_action(
                    request.user,
                    "donor.toggle_availability",
                    donor,
                    {"is_available": donor.is_available},
                    request,
                )
                messages.info(request, f"Updated donor availability for {target}.")
        return redirect("/dashboard/admin/users/")


class AdminDriverListView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/drivers.html"
    active_nav = "drivers"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        qs = (
            User.objects.filter(role=User.Role.AMBULANCE_DRIVER)
            .exclude(is_superuser=True)
            .select_related(
                "district",
                "provider_membership__provider",
                "assigned_ambulance__provider",
            )
            .order_by("-date_joined")
        )
        q = (self.request.GET.get("q") or "").strip()
        provider_id = (self.request.GET.get("provider") or "").strip()
        if q:
            qs = qs.filter(
                Q(full_name__icontains=q)
                | Q(phone__icontains=q)
                | Q(email__icontains=q)
                | Q(assigned_ambulance__registration_number__icontains=q)
            )
        if provider_id:
            qs = qs.filter(
                Q(provider_membership__provider_id=provider_id)
                | Q(assigned_ambulance__provider_id=provider_id)
            )

        page_obj = Paginator(qs, 25).get_page(self.request.GET.get("page"))
        revealed_id = self.request.GET.get("reveal")
        rows = []
        for u in page_obj:
            is_revealed = revealed_id == str(u.id)
            if is_revealed:
                log_action(self.request.user, "driver.reveal_phone", u, request=self.request)
            membership = getattr(u, "provider_membership", None)
            ambulance = getattr(u, "assigned_ambulance", None)
            provider = (
                ambulance.provider
                if ambulance is not None
                else (membership.provider if membership is not None else None)
            )
            rows.append(
                {
                    "driver": u,
                    "provider": provider,
                    "ambulance": ambulance,
                    "display_phone": u.phone if is_revealed else mask_phone(u.phone),
                    "revealed": is_revealed,
                }
            )

        ctx.update(
            {
                "page_obj": page_obj,
                "driver_rows": rows,
                "providers": AmbulanceProvider.objects.select_related("district").order_by("name"),
                "vehicle_types": Ambulance.VehicleType.choices,
                "q": q,
                "selected_provider": provider_id,
            }
        )
        return ctx

    def post(self, request):
        action = request.POST.get("action")
        if action == "create_driver":
            phone = (request.POST.get("phone") or "").strip()
            email = (request.POST.get("email") or "").strip() or None
            full_name = (request.POST.get("full_name") or "").strip()
            password = (request.POST.get("password") or "").strip() or "Driver@123"
            provider = get_object_or_404(AmbulanceProvider, pk=request.POST.get("provider_id"))
            reg = (request.POST.get("registration_number") or "").strip().upper()
            vtype = request.POST.get("vehicle_type", Ambulance.VehicleType.BLS)

            user = User.objects.filter(
                Q(phone=phone) | (Q(email=email) if email else Q(pk=None))
            ).first()
            if user is None:
                user = User.objects.create_user(
                    phone=phone or None,
                    email=email,
                    password=password,
                    full_name=full_name,
                    role=User.Role.AMBULANCE_DRIVER,
                    is_phone_verified=True,
                )
            else:
                user.role = User.Role.AMBULANCE_DRIVER
                if full_name:
                    user.full_name = full_name
                if password:
                    user.set_password(password)
                user.save()

            ProviderStaff.objects.update_or_create(
                user=user,
                defaults={
                    "provider": provider,
                    "staff_role": ProviderStaff.StaffRole.DRIVER,
                    "is_active": True,
                },
            )
            if reg:
                Ambulance.objects.update_or_create(
                    registration_number=reg,
                    defaults={
                        "provider": provider,
                        "vehicle_type": vtype,
                        "driver": user,
                        "status": Ambulance.Status.AVAILABLE,
                        "is_verified": provider.is_verified,
                        "is_active": True,
                    },
                )
            log_action(request.user, "driver.create", user, {"provider": str(provider.id)}, request)
            messages.success(
                request, f"Saved ambulance driver {user.full_name or user.phone} ({provider.name})."
            )
        elif action == "toggle_active":
            target = get_object_or_404(
                User, pk=request.POST.get("driver_id"), role=User.Role.AMBULANCE_DRIVER
            )
            target.is_active = not target.is_active
            target.save(update_fields=["is_active", "updated_at"])
            log_action(
                request.user,
                "driver.toggle_active",
                target,
                {"is_active": target.is_active},
                request,
            )
            messages.info(request, f"Updated active flag for driver {target}.")
        return redirect("/dashboard/admin/drivers/")


class AdminMasterDataView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/master_data.html"
    active_nav = "master"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["app_setting"] = AppSetting.get_solo()
        ctx["emergency_types"] = EmergencyType.objects.prefetch_related("required_facilities").all()
        ctx["helplines"] = Helpline.objects.select_related("district").all()
        ctx["specialties"] = Specialty.objects.all()
        ctx["facilities"] = Facility.objects.all()
        ctx["districts"] = District.objects.all()
        return ctx

    def post(self, request):
        section = request.POST.get("section")
        if section == "app_setting":
            cfg = AppSetting.get_solo()
            cfg.min_version_android = request.POST.get(
                "min_version_android", cfg.min_version_android
            ).strip()
            cfg.min_version_ios = request.POST.get("min_version_ios", cfg.min_version_ios).strip()
            cfg.latest_version_android = request.POST.get(
                "latest_version_android", cfg.latest_version_android
            ).strip()
            cfg.latest_version_ios = request.POST.get(
                "latest_version_ios", cfg.latest_version_ios
            ).strip()
            cfg.feature_sms_alerts = request.POST.get("feature_sms_alerts") == "on"
            cfg.feature_sos_photo = request.POST.get("feature_sos_photo") == "on"
            cfg.feature_fare_estimate = request.POST.get("feature_fare_estimate") == "on"
            cfg.support_phone = request.POST.get("support_phone", cfg.support_phone).strip()
            cfg.save()
            cache.delete("core:app_config")
            cache.delete("core:min_versions")
            log_action(request.user, "app_setting.update", cfg, request=request)
            messages.success(request, "App configuration updated.")
        elif section == "helpline_create":
            Helpline.objects.create(
                name_en=request.POST["name_en"].strip(),
                name_ml=request.POST.get("name_ml", "").strip() or request.POST["name_en"].strip(),
                number=request.POST["number"].strip(),
                category=request.POST.get("category", Helpline.Category.OTHER),
                priority=int(request.POST.get("priority") or 10),
                is_active=True,
            )
            messages.success(request, "Helpline added.")
        return redirect("/dashboard/admin/master/")


class AdminLiveMapView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/live_map.html"
    active_nav = "live"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        sos_list = [
            {
                "id": str(s.id),
                "code": s.emergency_type.code,
                "name": s.emergency_type.name_en,
                "status": s.status,
                "lat": round(s.location.y, 5),
                "lng": round(s.location.x, 5),
                "address": s.address,
            }
            for s in EmergencyRequest.objects.filter(
                status__in=EmergencyRequest.ACTIVE_STATUSES
            ).select_related("emergency_type")
        ]
        amb_list = [
            {
                "id": str(a.id),
                "reg": a.registration_number,
                "type": a.vehicle_type,
                "status": a.status,
                "lat": round(a.current_location.y, 5),
                "lng": round(a.current_location.x, 5),
            }
            for a in Ambulance.objects.filter(
                is_active=True,
                current_location__isnull=False,
            )
        ]
        hosp_list = [
            {
                "id": str(h.id),
                "name": h.name_en,
                "lat": round(h.location.y, 5),
                "lng": round(h.location.x, 5),
            }
            for h in Hospital.objects.filter(is_verified=True, is_active=True)[:200]
        ]
        ctx["map_data_json"] = json.dumps(
            {"sos": sos_list, "ambulances": amb_list, "hospitals": hosp_list}
        )
        return ctx


class AdminMonitorView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/monitor.html"
    active_nav = "monitor"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["emergencies"] = EmergencyRequest.objects.select_related(
            "emergency_type", "user", "district", "acknowledged_by_hospital"
        ).order_by("-created_at")[:50]
        ctx["trips"] = AmbulanceTrip.objects.select_related(
            "requester", "ambulance", "destination_hospital"
        ).order_by("-created_at")[:50]
        ctx["blood_requests"] = BloodRequest.objects.select_related(
            "requester", "district", "hospital"
        ).order_by("-created_at")[:50]
        return ctx

    def post(self, request):
        action = request.POST.get("action")
        target_id = request.POST.get("target_id")
        try:
            if action == "flag_sos_false":
                flag_sos_false(request.user, target_id, request=request)
                messages.warning(request, "SOS flagged as false.")
            elif action == "resolve_sos":
                resolve_sos(request.user, target_id)
                messages.success(request, "SOS marked resolved.")
            elif action == "cancel_trip":
                cancel_trip(request.user, target_id, reason="Cancelled by platform admin")
                messages.info(request, "Trip cancelled.")
            elif action == "cancel_blood":
                cancel_blood_request(request.user, target_id, reason="Closed by platform admin")
                messages.info(request, "Blood request closed.")
        except Exception as exc:
            messages.error(request, str(exc))
        return redirect("/dashboard/admin/monitor/")


class AdminBroadcastView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/broadcasts.html"
    active_nav = "broadcasts"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["broadcasts"] = Broadcast.objects.select_related("created_by", "district")[:30]
        ctx["audiences"] = Broadcast.Audience.choices
        ctx["districts"] = District.objects.all()
        ctx["blood_groups"] = BloodGroup.choices
        return ctx

    def post(self, request):
        district_code = (request.POST.get("district_code") or "").strip()
        district = District.objects.filter(code=district_code).first() if district_code else None
        bc = Broadcast.objects.create(
            created_by=request.user,
            title=request.POST["title"].strip(),
            body=request.POST["body"].strip(),
            title_ml=(request.POST.get("title_ml") or "").strip(),
            body_ml=(request.POST.get("body_ml") or "").strip(),
            audience=request.POST.get("audience", Broadcast.Audience.ALL),
            district=district,
            blood_group=(request.POST.get("blood_group") or "").strip(),
        )
        sent = execute_broadcast(bc)
        log_action(request.user, "broadcast.send", bc, {"sent_count": sent}, request=request)
        messages.success(request, f"Broadcast queued for {sent} recipients.")
        return redirect("/dashboard/admin/broadcasts/")


class AdminReportsView(AdminRequiredMixin, TemplateView):
    template_name = "dashboard/admin/reports.html"
    active_nav = "reports"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["sos_by_type"] = (
            EmergencyRequest.objects.values("emergency_type__name_en")
            .annotate(total=Count("id"))
            .order_by("-total")
        )
        ctx["trips_by_status"] = (
            AmbulanceTrip.objects.values("status").annotate(total=Count("id")).order_by("-total")
        )
        ctx["blood_by_status"] = (
            BloodRequest.objects.values("status").annotate(total=Count("id")).order_by("-total")
        )
        ctx["audit_logs"] = AuditLog.objects.select_related("actor").order_by("-created_at")[:100]
        return ctx


class AdminReportExportView(AdminRequiredMixin, View):
    def get(self, request, kind: str):
        pseudo_buffer = _Echo()
        writer = csv.writer(pseudo_buffer)

        if kind == "sos":
            header = [
                "id",
                "type",
                "status",
                "district",
                "address",
                "is_flagged_false",
                "created_at",
            ]
            rows = (
                [
                    str(s.id),
                    s.emergency_type.code,
                    s.status,
                    s.district.code if s.district else "",
                    s.address,
                    s.is_flagged_false,
                    s.created_at.isoformat(),
                ]
                for s in EmergencyRequest.objects.select_related(
                    "emergency_type", "district"
                ).iterator()
            )
        elif kind == "trips":
            header = ["id", "vehicle_type", "status", "pickup_address", "rating", "created_at"]
            rows = (
                [
                    str(t.id),
                    t.vehicle_type,
                    t.status,
                    t.pickup_address,
                    t.rating or "",
                    t.created_at.isoformat(),
                ]
                for t in AmbulanceTrip.objects.iterator()
            )
        elif kind == "blood":
            header = [
                "id",
                "blood_group",
                "units_needed",
                "units_fulfilled",
                "urgency",
                "status",
                "created_at",
            ]
            rows = (
                [
                    str(b.id),
                    BLOOD_GROUP_DB_TO_DISPLAY.get(b.blood_group, b.blood_group),
                    b.units_needed,
                    b.units_fulfilled,
                    b.urgency,
                    b.status,
                    b.created_at.isoformat(),
                ]
                for b in BloodRequest.objects.iterator()
            )
        else:
            return HttpResponse("Unknown report kind", status=400)

        def stream():
            yield writer.writerow(header)
            for row in rows:
                yield writer.writerow(row)

        response = StreamingHttpResponse(stream(), content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="medkerala_{kind}_report.csv"'
        return response
