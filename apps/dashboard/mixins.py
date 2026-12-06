from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied

from apps.accounts.models import User


def mask_phone(phone: str | None) -> str:
    """Mask phone number for admin list views unless explicitly revealed."""
    if not phone:
        return "—"
    if len(phone) <= 6:
        return "••••••"
    return f"{phone[:5]}•••••{phone[-3:]}"


def dashboard_home_url_for_user(user: User) -> str:
    """Return the portal root URL for an authenticated dashboard user."""
    if user.is_platform_admin:
        return "/dashboard/admin/"
    if user.role == User.Role.HOSPITAL_STAFF and hasattr(user, "hospital_membership"):
        return "/dashboard/hospital/"
    if user.role == User.Role.PROVIDER_STAFF and hasattr(user, "provider_membership"):
        return "/dashboard/provider/"
    return "/dashboard/login/"


class DashboardRoleMixin(LoginRequiredMixin):
    """Base mixin enforcing dashboard login and allowed user roles."""

    login_url = "/dashboard/login/"
    allowed_roles: tuple[str, ...] = ()
    active_nav: str = ""
    portal_name: str = "admin"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        user = request.user
        if self.allowed_roles:
            is_allowed = user.role in self.allowed_roles or (
                User.Role.ADMIN in self.allowed_roles and user.is_superuser
            )
            if not is_allowed:
                raise PermissionDenied("You do not have permission to access this portal.")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["active_nav"] = self.active_nav
        ctx["portal_name"] = self.portal_name
        ctx["map_tile_url"] = getattr(
            settings,
            "MAP_TILE_URL",
            "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
        )
        ctx["map_tile_attribution"] = getattr(
            settings,
            "MAP_TILE_ATTRIBUTION",
            "Tiles &copy; Esri &mdash; OpenStreetMap contributors",
        )
        return ctx


class AdminRequiredMixin(DashboardRoleMixin):
    allowed_roles = (User.Role.ADMIN,)
    portal_name = "admin"


class HospitalStaffMixin(DashboardRoleMixin):
    allowed_roles = (User.Role.HOSPITAL_STAFF,)
    portal_name = "hospital"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        membership = getattr(request.user, "hospital_membership", None)
        if membership is None or not membership.is_active:
            raise PermissionDenied("No active hospital membership found.")
        self.membership = membership
        self.hospital = membership.hospital
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["hospital"] = self.hospital
        ctx["membership"] = self.membership
        return ctx


class ProviderStaffMixin(DashboardRoleMixin):
    allowed_roles = (User.Role.PROVIDER_STAFF,)
    portal_name = "provider"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        membership = getattr(request.user, "provider_membership", None)
        if membership is None or not membership.is_active:
            raise PermissionDenied("No active provider membership found.")
        self.membership = membership
        self.provider = membership.provider
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["provider"] = self.provider
        ctx["membership"] = self.membership
        return ctx
