import logging
from typing import Any

from firebase_admin import messaging

from apps.accounts.firebase import get_firebase_app
from apps.accounts.models import Device

logger = logging.getLogger(__name__)

MAX_MULTICAST_BATCH = 500


def send_multicast(
    tokens: list[str],
    title: str,
    body: str,
    data: dict[str, Any] | None = None,
    *,
    android_channel: str = "general",
    priority: str = "normal",
) -> tuple[int, int]:
    """Send FCM multicast in batches of 500 and deactivate invalid tokens."""
    if not tokens:
        return 0, 0

    str_data = {str(k): str(v) for k, v in (data or {}).items()}
    app = get_firebase_app()

    android_priority = "high" if priority in ("critical", "high") else "normal"
    apns_headers = (
        {"apns-priority": "10"} if priority in ("critical", "high") else {"apns-priority": "5"}
    )
    apns_payload = messaging.APNSPayload(
        aps=messaging.Aps(
            sound="siren.caf" if android_channel == "critical_alerts" else "default",
        )
    )

    success_count = 0
    failure_count = 0
    invalid_tokens: list[str] = []

    for idx in range(0, len(tokens), MAX_MULTICAST_BATCH):
        batch = tokens[idx : idx + MAX_MULTICAST_BATCH]
        message = messaging.MulticastMessage(
            tokens=batch,
            notification=messaging.Notification(title=title, body=body),
            data=str_data,
            android=messaging.AndroidConfig(
                priority=android_priority,
                notification=messaging.AndroidNotification(
                    channel_id=android_channel,
                    sound="siren" if android_channel == "critical_alerts" else "default",
                ),
            ),
            apns=messaging.APNSConfig(headers=apns_headers, payload=apns_payload),
        )
        response = messaging.send_each_for_multicast(message, app=app)
        success_count += response.success_count
        failure_count += response.failure_count

        for tok, send_resp in zip(batch, response.responses, strict=False):
            if not send_resp.success and send_resp.exception is not None:
                code = getattr(send_resp.exception, "code", "") or str(send_resp.exception)
                if "UNREGISTERED" in code.upper() or "INVALID_ARGUMENT" in code.upper():
                    invalid_tokens.append(tok)

    if invalid_tokens:
        Device.objects.filter(fcm_token__in=invalid_tokens).update(is_active=False)
        logger.info("Deactivated %d invalid FCM tokens", len(invalid_tokens))

    return success_count, failure_count
