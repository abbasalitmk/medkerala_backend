from typing import Any

from apps.audit.models import AuditLog


def _extract_client_ip(request) -> str | None:
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_action(
    actor,
    action: str,
    target,
    changes: dict[str, Any] | None = None,
    request=None,
) -> AuditLog:
    """Create an AuditLog entry for a staff/admin mutation."""
    target_type = f"{target._meta.app_label}.{target._meta.model_name}"
    user_agent = ""
    if request is not None:
        user_agent = str(request.META.get("HTTP_USER_AGENT", ""))[:255]

    return AuditLog.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        target_type=target_type,
        target_id=str(target.pk),
        changes=changes or {},
        ip_address=_extract_client_ip(request),
        user_agent=user_agent,
    )
