from django.conf import settings
from django.http import JsonResponse


def _parse_semver(raw: str) -> tuple[int, int, int] | None:
    """Parse '1.2.3+45' or '1.2.3' into a (major, minor, patch) integer tuple."""
    version_part = raw.strip().split("+", 1)[0].split("-", 1)[0]
    parts = version_part.split(".")
    if len(parts) < 2 or len(parts) > 3:
        return None
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2])


class AppVersionMiddleware:
    """Reject API requests from mobile clients below min_supported_version with HTTP 426."""

    EXEMPT_PREFIXES = (
        "/api/v1/health/",
        "/api/v1/app-config/",
        "/api/schema/",
        "/api/docs/",
    )

    def __init__(self, get_response) -> None:
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith("/api/") and not request.path.startswith(self.EXEMPT_PREFIXES):
            app_version = request.headers.get("X-App-Version", "").strip()
            if app_version:
                platform = request.headers.get("X-Platform", "android").strip().lower()
                if platform not in ("android", "ios"):
                    platform = "android"
                min_supported = getattr(settings, "MIN_SUPPORTED_VERSION", {}).get(
                    platform,
                    "1.0.0",
                )
                client_tuple = _parse_semver(app_version)
                min_tuple = _parse_semver(min_supported)
                if client_tuple is not None and min_tuple is not None and client_tuple < min_tuple:
                    return JsonResponse(
                        {
                            "error": {
                                "code": "UPGRADE_REQUIRED",
                                "message": "Please update the Med Kerala app to continue.",
                                "details": {
                                    "platform": platform,
                                    "min_supported_version": min_supported,
                                },
                            }
                        },
                        status=426,
                    )

        return self.get_response(request)
