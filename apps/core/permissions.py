"""Reusable role and object-level DRF permissions for Med Kerala.

Usage:
- Role permissions (`IsCitizen`, `IsDriver`, `IsHospitalStaff`, `IsProviderStaff`,
  `IsPlatformAdmin`) check `request.user.role`.
- `IsOwner` allows access when `obj == request.user` or `obj.user_id == request.user.id`.
- `HospitalStaffObjectPermission` allows hospital staff belonging to the target hospital.
- `ProviderStaffObjectPermission` allows provider staff belonging to the target provider.
- `IsTripParticipant` allows the trip's requester, assigned driver, provider staff, or
  destination hospital staff.
"""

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


class HospitalStaffObjectPermission(BasePermission):
    """Object-level permission for staff belonging to the target Hospital."""

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        membership = getattr(user, "hospital_membership", None)
        return bool(
            getattr(user, "role", None) == "hospital_staff"
            and membership is not None
            and membership.is_active
        )

    def has_object_permission(self, request, view, obj) -> bool:
        membership = getattr(request.user, "hospital_membership", None)
        if membership is None or not membership.is_active:
            return False
        hospital_id = getattr(obj, "hospital_id", None) or getattr(obj, "id", None)
        return membership.hospital_id == hospital_id


class ProviderStaffObjectPermission(BasePermission):
    """Object-level permission for staff belonging to the target AmbulanceProvider."""

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        membership = getattr(user, "provider_membership", None)
        return bool(
            getattr(user, "role", None) == "provider_staff"
            and membership is not None
            and membership.is_active
        )

    def has_object_permission(self, request, view, obj) -> bool:
        membership = getattr(request.user, "provider_membership", None)
        if membership is None or not membership.is_active:
            return False
        provider_id = getattr(obj, "provider_id", None) or getattr(obj, "id", None)
        return membership.provider_id == provider_id


class IsTripParticipant(BasePermission):
    """Allow trip requester, assigned driver, provider staff, or destination hospital staff."""

    def has_object_permission(self, request, view, obj) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if getattr(obj, "requester_id", None) == user.id:
            return True
        if getattr(obj, "driver_id", None) == user.id:
            return True
        provider_membership = getattr(user, "provider_membership", None)
        ambulance = getattr(obj, "ambulance", None)
        if (
            provider_membership is not None
            and provider_membership.is_active
            and ambulance is not None
            and ambulance.provider_id == provider_membership.provider_id
        ):
            return True
        hospital_membership = getattr(user, "hospital_membership", None)
        if (
            hospital_membership is not None
            and hospital_membership.is_active
            and getattr(obj, "destination_hospital_id", None) == hospital_membership.hospital_id
        ):
            return True
        return False
