import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from apps.accounts.models import Device
from apps.notifications.fcm import send_multicast
from apps.notifications.models import Notification

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, name="notifications.send_push")
def send_push(self, notification_ids: list[str]) -> int:
    """Send FCM push notifications for queued Notification IDs."""
    notifications = list(
        Notification.objects.filter(id__in=notification_ids).select_related("user")
    )
    if not notifications:
        return 0

    user_ids = [n.user_id for n in notifications]
    devices = Device.objects.filter(user_id__in=user_ids, is_active=True)
    tokens_by_user: dict = {}
    for d in devices:
        tokens_by_user.setdefault(d.user_id, []).append(d.fcm_token)

    sent_total = 0
    for notif in notifications:
        tokens = tokens_by_user.get(notif.user_id, [])
        if not tokens:
            notif.push_status = Notification.PushStatus.SKIPPED
            notif.save(update_fields=["push_status", "updated_at"])
            continue

        data = dict(notif.data or {})
        channel = str(data.pop("_channel", "general"))
        try:
            ok, _ = send_multicast(
                tokens,
                notif.title,
                notif.body,
                data=data,
                android_channel=channel,
                priority=notif.priority,
            )
            notif.push_status = (
                Notification.PushStatus.SENT if ok > 0 else Notification.PushStatus.FAILED
            )
            notif.save(update_fields=["push_status", "updated_at"])
            sent_total += ok
        except Exception as exc:
            logger.warning("Push delivery failed for notification %s: %s", notif.id, exc)
            if self.request.retries < self.max_retries:
                raise self.retry(exc=exc, countdown=2**self.request.retries) from exc
            notif.push_status = Notification.PushStatus.FAILED
            notif.save(update_fields=["push_status", "updated_at"])

    return sent_total


@shared_task(name="notifications.purge_old")
def purge_old_notifications(days: int = 180) -> int:
    """Weekly retention task deleting read notifications older than 180 days."""
    cutoff = timezone.now() - timedelta(days=days)
    deleted, _ = Notification.objects.filter(is_read=True, created_at__lt=cutoff).delete()
    return deleted
