import json

from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import TemplateView

from apps.accounts.models import User
from apps.ambulances.models import Ambulance, AmbulanceTrip, ProviderStaff
from apps.dashboard.mixins import ProviderStaffMixin


class ProviderOverviewFleetView(ProviderStaffMixin, TemplateView):
    template_name = "dashboard/provider/fleet.html"
    active_nav = "fleet"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        fleet = Ambulance.objects.filter(provider=self.provider).select_related("driver")
        ctx["fleet"] = fleet
        ctx["available_count"] = fleet.filter(status=Ambulance.Status.AVAILABLE).count()
        ctx["on_trip_count"] = fleet.filter(status=Ambulance.Status.ON_TRIP).count()
        ctx["vehicle_types"] = Ambulance.VehicleType.choices
        ctx["drivers"] = ProviderStaff.objects.filter(
            provider=self.provider,
            staff_role=ProviderStaff.StaffRole.DRIVER,
            is_active=True,
        ).select_related("user")
        return ctx

    def post(self, request):
        action = request.POST.get("action")
        if action == "create_ambulance":
            reg = request.POST["registration_number"].strip().upper()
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
                            "provider": self.provider,
                            "staff_role": ProviderStaff.StaffRole.DRIVER,
                            "is_active": True,
                        },
                    )
            else:
                driver_id = request.POST.get("driver_id") or None
                driver = User.objects.filter(pk=driver_id).first() if driver_id else None

            Ambulance.objects.update_or_create(
                registration_number=reg,
                defaults={
                    "provider": self.provider,
                    "vehicle_type": vtype,
                    "driver": driver,
                    "is_active": True,
                    "is_verified": self.provider.is_verified,
                },
            )
            messages.success(request, f"Ambulance {reg} added to fleet.")
        elif action == "set_maintenance":
            amb = get_object_or_404(
                Ambulance, pk=request.POST.get("ambulance_id"), provider=self.provider
            )
            amb.status = (
                Ambulance.Status.OFFLINE
                if amb.status == Ambulance.Status.MAINTENANCE
                else Ambulance.Status.MAINTENANCE
            )
            amb.save(update_fields=["status", "updated_at"])
            messages.info(request, f"Updated status for {amb.registration_number}.")
        return redirect("/dashboard/provider/")


class ProviderDriversView(ProviderStaffMixin, TemplateView):
    template_name = "dashboard/provider/drivers.html"
    active_nav = "drivers"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["drivers"] = (
            ProviderStaff.objects.filter(
                provider=self.provider,
                staff_role=ProviderStaff.StaffRole.DRIVER,
            )
            .select_related("user", "user__assigned_ambulance")
            .order_by("-created_at")
        )
        return ctx

    def post(self, request):
        action = request.POST.get("action")
        if action == "add_driver":
            phone = request.POST["phone"].strip()
            full_name = request.POST["full_name"].strip()
            user, _ = User.objects.get_or_create(
                phone=phone,
                defaults={
                    "full_name": full_name,
                    "role": User.Role.AMBULANCE_DRIVER,
                    "is_phone_verified": True,
                },
            )
            user.role = User.Role.AMBULANCE_DRIVER
            user.full_name = full_name or user.full_name
            user.save()
            ProviderStaff.objects.update_or_create(
                user=user,
                defaults={
                    "provider": self.provider,
                    "staff_role": ProviderStaff.StaffRole.DRIVER,
                    "is_active": True,
                },
            )
            messages.success(request, f"Driver {full_name} ({phone}) onboarded.")
        elif action == "toggle":
            member = get_object_or_404(
                ProviderStaff,
                pk=request.POST.get("member_id"),
                provider=self.provider,
            )
            member.is_active = not member.is_active
            member.save(update_fields=["is_active", "updated_at"])
            if not member.is_active:
                Ambulance.objects.filter(driver=member.user).update(
                    driver=None,
                    status=Ambulance.Status.OFFLINE,
                )
            messages.info(request, "Updated driver status.")
        return redirect("/dashboard/provider/drivers/")


class ProviderLiveMapView(ProviderStaffMixin, TemplateView):
    template_name = "dashboard/provider/live_map.html"
    active_nav = "live"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ambulances = [
            {
                "id": str(a.id),
                "reg": a.registration_number,
                "status": a.status,
                "lat": round(a.current_location.y, 5),
                "lng": round(a.current_location.x, 5),
            }
            for a in Ambulance.objects.filter(
                provider=self.provider,
                current_location__isnull=False,
            )
        ]
        ctx["fleet_json"] = json.dumps(ambulances)
        return ctx


class ProviderTripsView(ProviderStaffMixin, TemplateView):
    template_name = "dashboard/provider/trips.html"
    active_nav = "trips"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["trips"] = (
            AmbulanceTrip.objects.filter(ambulance__provider=self.provider)
            .select_related("ambulance", "driver", "destination_hospital")
            .order_by("-created_at")[:50]
        )
        return ctx
