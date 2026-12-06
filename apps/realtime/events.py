from typing import Any

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone


def publish_event(group: str, event_type: str, data: dict[str, Any]) -> None:
    """Publish a standard WebSocket envelope to a Channels group."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    payload = {
        "type": event_type,
        "data": data,
        "ts": timezone.now().isoformat(),
    }
    async_to_sync(channel_layer.group_send)(
        group,
        {
            "type": "broadcast.event",
            "payload": payload,
        },
    )
