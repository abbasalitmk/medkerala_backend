from rest_framework.permissions import BasePermission


class _RolePermission(BasePermission):
    """Base permission checking authenticated user's role."""

    allowed_role: str = ""

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user and user.is_authenticated and getattr(user, "role", None) == self.allowed_role
        )


class IsCitizen(_RolePermission):
    """Allow access only to users with role='citizen'."""

    allowed_role = "citizen"


class IsDriver(_RolePermission):
    """Allow access only to users with role='ambulance_driver'."""

    allowed_role = "ambulance_driver"


class IsHospitalStaff(_RolePermission):
    """Allow access only to users with role='hospital_staff'."""

    allowed_role = "hospital_staff"


class IsProviderStaff(_RolePermission):
    """Allow access only to users with role='provider_staff'."""

    allowed_role = "provider_staff"


class IsPlatformAdmin(BasePermission):
    """Allow access only to platform admins or superusers."""

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (getattr(user, "role", None) == "admin" or user.is_superuser)
        )


class IsOwner(BasePermission):
    """Object-level permission allowing only the owning user."""

    def has_object_permission(self, request, view, obj) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if obj == user:
            return True
        return getattr(obj, "user_id", None) == user.id
