from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import TemplateView

from apps.accounts.models import User
from apps.ambulances.models import AmbulanceTrip
from apps.core.serializers import BloodGroup
from apps.dashboard.mixins import HospitalStaffMixin
from apps.emergencies.models import EmergencyHospitalAlert
from apps.emergencies.services import mark_alert_seen, respond_hospital_alert
from apps.hospitals.models import (
    BedAvailability,
    BloodStock,
    Facility,
    HospitalFacility,
    HospitalStaff,
)
from apps.hospitals.services import set_beds, set_blood_stock, set_facilities


class HospitalOverviewView(HospitalStaffMixin, TemplateView):
    template_name = "dashboard/hospital/overview.html"
    active_nav = "overview"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["open_alerts"] = EmergencyHospitalAlert.objects.filter(
            hospital=self.hospital,
            status__in=[EmergencyHospitalAlert.Status.SENT, EmergencyHospitalAlert.Status.SEEN],
        ).count()
        icu = BedAvailability.objects.filter(
            hospital=self.hospital,
            bed_type=BedAvailability.BedType.ICU,
        ).first()
        ctx["icu_available"] = icu.available if icu else 0
        ctx["icu_total"] = icu.total if icu else 0
        ctx["incoming_count"] = AmbulanceTrip.objects.filter(
            destination_hospital=self.hospital,
            status__in=AmbulanceTrip.ACTIVE_STATUSES,
        ).count()
        ctx["recent_alerts"] = (
            EmergencyHospitalAlert.objects.filter(hospital=self.hospital)
            .select_related("emergency__emergency_type", "emergency__user")
            .order_by("-created_at")[:10]
        )
        return ctx


class HospitalBedsView(HospitalStaffMixin, TemplateView):
    template_name = "dashboard/hospital/beds.html"
    active_nav = "beds"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        existing = {b.bed_type: b for b in self.hospital.beds.all()}
        rows = []
        for code, label in BedAvailability.BedType.choices:
            obj = existing.get(code)
            rows.append(
                {
                    "bed_type": code,
                    "label": label,
                    "total": obj.total if obj else 0,
                    "available": obj.available if obj else 0,
                    "updated_at": obj.updated_at if obj else None,
                }
            )
        ctx["bed_rows"] = rows
        return ctx

    def post(self, request):
        beds_payload = []
        for code, _ in BedAvailability.BedType.choices:
            total = int(request.POST.get(f"total_{code}") or 0)
            available = int(request.POST.get(f"available_{code}") or 0)
            beds_payload.append({"bed_type": code, "total": total, "available": available})
        try:
            set_beds(self.hospital, request.user, beds_payload, request=request)
            messages.success(request, "Bed availability updated.")
        except Exception as exc:
            messages.error(request, str(exc))
        return redirect("/dashboard/hospital/beds/")


class HospitalFacilitiesView(HospitalStaffMixin, TemplateView):
    template_name = "dashboard/hospital/facilities.html"
    active_nav = "facilities"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        existing = {
            hf.facility.code: hf
            for hf in HospitalFacility.objects.filter(hospital=self.hospital).select_related(
                "facility"
            )
        }
        rows = []
        for fac in Facility.objects.all():
            hf = existing.get(fac.code)
            rows.append(
                {
                    "facility": fac,
                    "is_available": hf.is_available if hf else False,
                    "quantity": hf.quantity if hf else "",
                    "notes": hf.notes if hf else "",
                }
            )
        ctx["facility_rows"] = rows
        return ctx

    def post(self, request):
        payload = []
        for fac in Facility.objects.all():
            is_avail = request.POST.get(f"avail_{fac.code}") == "on"
            qty_raw = (request.POST.get(f"qty_{fac.code}") or "").strip()
            qty = int(qty_raw) if qty_raw.isdigit() else None
            notes = (request.POST.get(f"notes_{fac.code}") or "").strip()
            payload.append(
                {
                    "code": fac.code,
                    "is_available": is_avail,
                    "quantity": qty,
                    "notes": notes,
                }
            )
        set_facilities(self.hospital, request.user, payload, request=request)
        messages.success(request, "Hospital facilities and antidote stock updated.")
        return redirect("/dashboard/hospital/facilities/")


class HospitalBloodStockView(HospitalStaffMixin, TemplateView):
    template_name = "dashboard/hospital/blood_stock.html"
    active_nav = "blood_stock"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["has_blood_bank"] = HospitalFacility.objects.filter(
            hospital=self.hospital,
            facility__code="BLOOD_BANK",
            is_available=True,
        ).exists()
        stock_map = {(s.blood_group, s.component): s.units for s in self.hospital.blood_stock.all()}
        grid = []
        for bg_code, bg_label in BloodGroup.choices:
            grid.append(
                {
                    "code": bg_code,
                    "label": bg_label,
                    "whole_blood": stock_map.get((bg_code, BloodStock.Component.WHOLE_BLOOD), 0),
                    "prbc": stock_map.get((bg_code, BloodStock.Component.PRBC), 0),
                    "platelets": stock_map.get((bg_code, BloodStock.Component.PLATELETS), 0),
                    "ffp": stock_map.get((bg_code, BloodStock.Component.FFP), 0),
                }
            )
        ctx["stock_grid"] = grid
        return ctx

    def post(self, request):
        payload = []
        for bg_code, _ in BloodGroup.choices:
            for comp in ("whole_blood", "prbc", "platelets", "ffp"):
                units = int(request.POST.get(f"u_{bg_code}_{comp}") or 0)
                payload.append({"blood_group": bg_code, "component": comp, "units": units})
        try:
            set_blood_stock(self.hospital, request.user, payload, request=request)
            messages.success(request, "Blood stock updated.")
        except Exception as exc:
            messages.error(request, str(exc))
        return redirect("/dashboard/hospital/blood-stock/")


class HospitalAlertsView(HospitalStaffMixin, TemplateView):
    template_name = "dashboard/hospital/alerts.html"
    active_nav = "alerts"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["alerts"] = (
            EmergencyHospitalAlert.objects.filter(hospital=self.hospital)
            .select_related("emergency__emergency_type", "emergency__user", "responded_by")
            .order_by("-created_at")[:50]
        )
        return ctx

    def post(self, request):
        alert_id = request.POST.get("alert_id")
        action = request.POST.get("action")
        note = (request.POST.get("note") or "").strip()
        try:
            if action == "seen":
                mark_alert_seen(request.user, alert_id)
            elif action in ("accept", "decline"):
                respond_hospital_alert(request.user, alert_id, action, note=note)
                messages.success(request, f"SOS alert {action}ed.")
        except Exception as exc:
            messages.error(request, str(exc))
        return redirect("/dashboard/hospital/alerts/")


class HospitalIncomingView(HospitalStaffMixin, TemplateView):
    template_name = "dashboard/hospital/incoming.html"
    active_nav = "incoming"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["trips"] = (
            AmbulanceTrip.objects.filter(
                destination_hospital=self.hospital,
                status__in=AmbulanceTrip.ACTIVE_STATUSES,
            )
            .select_related("ambulance", "driver", "emergency__emergency_type")
            .order_by("-created_at")
        )
        return ctx


class HospitalStaffManageView(HospitalStaffMixin, TemplateView):
    template_name = "dashboard/hospital/staff.html"
    active_nav = "staff"

    def dispatch(self, request, *args, **kwargs):
        resp = super().dispatch(request, *args, **kwargs)
        if self.membership.staff_role != HospitalStaff.StaffRole.HOSPITAL_ADMIN:
            raise PermissionDenied("Only hospital admins can manage staff.")
        return resp

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["staff_list"] = HospitalStaff.objects.filter(hospital=self.hospital).select_related(
            "user"
        )
        return ctx

    def post(self, request):
        action = request.POST.get("action")
        if action == "add":
            phone = (request.POST.get("phone") or "").strip()
            email = (request.POST.get("email") or "").strip() or None
            full_name = (request.POST.get("full_name") or "").strip()
            password = (request.POST.get("password") or "").strip() or "Hospital@123"
            role = request.POST.get("staff_role", HospitalStaff.StaffRole.ER_STAFF)
            user, _ = User.objects.get_or_create(
                phone=phone or None,
                defaults={
                    "email": email,
                    "full_name": full_name,
                    "role": User.Role.HOSPITAL_STAFF,
                    "is_phone_verified": True,
                },
            )
            user.role = User.Role.HOSPITAL_STAFF
            user.set_password(password)
            user.save()
            HospitalStaff.objects.update_or_create(
                user=user,
                defaults={"hospital": self.hospital, "staff_role": role, "is_active": True},
            )
            messages.success(request, f"Added staff member {full_name or phone}.")
        elif action == "toggle":
            member = get_object_or_404(
                HospitalStaff,
                pk=request.POST.get("member_id"),
                hospital=self.hospital,
            )
            if (
                member.is_active
                and member.staff_role == HospitalStaff.StaffRole.HOSPITAL_ADMIN
                and HospitalStaff.objects.filter(
                    hospital=self.hospital,
                    staff_role=HospitalStaff.StaffRole.HOSPITAL_ADMIN,
                    is_active=True,
                ).count()
                <= 1
            ):
                messages.error(request, "Cannot deactivate the last active hospital admin.")
            else:
                member.is_active = not member.is_active
                member.save(update_fields=["is_active", "updated_at"])
                messages.info(request, "Updated staff status.")
        return redirect("/dashboard/hospital/staff/")
