import logging
from typing import Any

from django.db import transaction
from django.db.models import QuerySet

from apps.accounts.models import User
from apps.notifications.models import Broadcast, Notification

logger = logging.getLogger(__name__)


def _resolve_android_channel(notif_type: str, priority: str, data: dict[str, Any]) -> str:
    if notif_type == Notification.Type.TRIP_OFFER:
        return "critical_alerts"
    if notif_type == Notification.Type.BLOOD_REQUEST_MATCH and data.get("urgency") == "critical":
        return "critical_alerts"
    if notif_type in (
        Notification.Type.EMERGENCY_HOSPITAL_RESPONSE,
        Notification.Type.EMERGENCY_CONTACT_ALERT,
    ):
        return "critical_alerts"
    if priority == Notification.Priority.CRITICAL:
        return "critical_alerts"
    if notif_type in (
        Notification.Type.BLOOD_REQUEST_RESPONSE,
        Notification.Type.TRIP_STATUS,
        Notification.Type.EMERGENCY_STATUS,
    ):
        return "trip_updates"
    return "general"


def _publish_realtime_notification(user_id, notification: Notification) -> None:
    try:
        from apps.realtime.events import publish_event

        publish_event(
            f"user_{user_id}",
            "notification.new",
            {
                "id": str(notification.id),
                "type": notification.type,
                "title": notification.title,
                "body": notification.body,
                "data": notification.data,
                "priority": notification.priority,
                "is_read": notification.is_read,
                "created_at": notification.created_at.isoformat(),
            },
        )
    except Exception:
        logger.debug("Realtime notification publish skipped", exc_info=True)

    # Also mirror realtime notification to Cloud Firestore (`users/{uid}/notifications`)
    # when the user has a linked Firebase UID and Firebase Admin is configured.
    try:
        firebase_uid = getattr(notification.user, "firebase_uid", None)
        if not firebase_uid:
            return
        from apps.accounts.firebase import get_firestore_client

        fs_client = get_firestore_client()
        if fs_client is None:
            return
        (
            fs_client.collection("users")
            .document(firebase_uid)
            .collection("notifications")
            .document(str(notification.id))
            .set(
                {
                    "title": notification.title,
                    "body": notification.body,
                    "type": notification.type,
                    "priority": notification.priority,
                    "data": notification.data or {},
                    "isRead": notification.is_read,
                    "createdAt": notification.created_at,
                },
                merge=True,
            )
        )
    except Exception:
        logger.debug("Firestore notification mirror skipped", exc_info=True)


def notify(
    user_ids: list,
    notif_type: str,
    title: str,
    body: str,
    data: dict[str, Any] | None = None,
    *,
    priority: str = Notification.Priority.NORMAL,
    title_ml: str = "",
    body_ml: str = "",
) -> list[Notification]:
    """Create Notification rows and enqueue async FCM push on commit."""
    unique_ids = list(dict.fromkeys(user_ids))
    if not unique_ids:
        return []

    users = list(
        User.objects.filter(
            id__in=unique_ids, is_active=True, deleted_at__isnull=True
        ).select_related("notification_preference")
    )
    if not users:
        return []

    payload = {**(data or {}), "type": notif_type}
    android_channel = _resolve_android_channel(notif_type, priority, payload)
    payload["_channel"] = android_channel

    to_create: list[Notification] = []
    for user in users:
        prefs = getattr(user, "notification_preference", None)
        if prefs is not None:
            if (
                notif_type
                in (
                    Notification.Type.BLOOD_REQUEST_MATCH,
                    Notification.Type.BLOOD_REQUEST_RESPONSE,
                    Notification.Type.BLOOD_REQUEST_CLOSED,
                )
                and not prefs.blood_requests
            ):
                continue
            if notif_type == Notification.Type.BROADCAST and not prefs.broadcasts:
                continue
            if notif_type == Notification.Type.TRIP_STATUS and not prefs.trip_updates:
                continue

        loc_title = title_ml if user.preferred_language == "ml" and title_ml else title
        loc_body = body_ml if user.preferred_language == "ml" and body_ml else body

        to_create.append(
            Notification(
                user=user,
                type=notif_type,
                title=loc_title[:160],
                body=loc_body[:500],
                data=payload,
                priority=priority,
                push_status=Notification.PushStatus.PENDING,
            )
        )

    if not to_create:
        return []

    created = Notification.objects.bulk_create(to_create)
    created_ids = [str(n.id) for n in created]

    def _enqueue() -> None:
        from apps.notifications.tasks import send_push

        for n in created:
            _publish_realtime_notification(n.user_id, n)
        send_push.delay(created_ids)

    transaction.on_commit(_enqueue)
    return created


def broadcast_audience_queryset(broadcast: Broadcast) -> QuerySet[User]:
    """Resolve recipient users for a Broadcast campaign."""
    qs = User.objects.filter(is_active=True, deleted_at__isnull=True)
    if broadcast.audience == Broadcast.Audience.DISTRICT and broadcast.district_id:
        return qs.filter(district_id=broadcast.district_id)
    if broadcast.audience == Broadcast.Audience.DRIVERS:
        return qs.filter(role=User.Role.AMBULANCE_DRIVER)
    if broadcast.audience == Broadcast.Audience.HOSPITAL_STAFF:
        return qs.filter(role=User.Role.HOSPITAL_STAFF)
    if broadcast.audience == Broadcast.Audience.DONORS_GROUP:
        qs = qs.filter(donor_profile__isnull=False, donor_profile__is_available=True)
        if broadcast.blood_group:
            qs = qs.filter(donor_profile__blood_group=broadcast.blood_group)
        return qs
    return qs


def execute_broadcast(broadcast: Broadcast) -> int:
    """Send notifications for a Broadcast and update its sent_count/status."""
    user_ids = list(broadcast_audience_queryset(broadcast).values_list("id", flat=True))
    broadcast.status = Broadcast.Status.SENDING
    broadcast.save(update_fields=["status", "updated_at"])

    created = notify(
        user_ids,
        Notification.Type.BROADCAST,
        broadcast.title,
        broadcast.body,
        data={"id": str(broadcast.id), "route": "/notifications"},
        priority=Notification.Priority.NORMAL,
        title_ml=broadcast.title_ml,
        body_ml=broadcast.body_ml,
    )
    broadcast.sent_count = len(created)
    broadcast.status = Broadcast.Status.SENT
    broadcast.save(update_fields=["sent_count", "status", "updated_at"])
    return len(created)
