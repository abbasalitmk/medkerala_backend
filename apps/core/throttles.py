from rest_framework.throttling import SimpleRateThrottle


class _UserOrIPScopedThrottle(SimpleRateThrottle):
    """Rate throttle keyed by user ID when authenticated, else client IP."""

    def get_cache_key(self, request, view) -> str | None:
        if request.user and request.user.is_authenticated:
            ident = str(request.user.pk)
        else:
            ident = self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


class AuthThrottle(SimpleRateThrottle):
    """IP-based throttle for authentication endpoints (10/min)."""

    scope = "auth"

    def get_cache_key(self, request, view) -> str:
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class DevOtpThrottle(SimpleRateThrottle):
    """IP-based throttle for dev OTP endpoints (5/min)."""

    scope = "dev_otp"

    def get_cache_key(self, request, view) -> str:
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class SosThrottle(_UserOrIPScopedThrottle):
    """User-based throttle for SOS creation (3/hour)."""

    scope = "sos"


class BloodRequestCreateThrottle(_UserOrIPScopedThrottle):
    """User-based throttle for blood request creation (5/day)."""

    scope = "blood_request_create"


class DonorSearchThrottle(_UserOrIPScopedThrottle):
    """User-based throttle for privacy-safe donor search (30/hour)."""

    scope = "donor_search"


class DriverLocationThrottle(_UserOrIPScopedThrottle):
    """User-based throttle for driver location REST updates (40/min)."""

    scope = "driver_location"
