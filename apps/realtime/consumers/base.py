from typing import Any

from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.utils import timezone


class BaseConsumer(AsyncJsonWebsocketConsumer):
    """Base authenticated WebSocket consumer with standard envelope and ping/pong."""

    group_names: list[str]

    async def connect(self) -> None:
        self.group_names = []
        user = self.scope.get("user")
        if user is None or not user.is_authenticated:
            await self.close(code=4401)
            return

        close_code = await self.authorize_and_prepare()
        if close_code is not None:
            await self.close(code=close_code)
            return

        for group in self.group_names:
            await self.channel_layer.group_add(group, self.channel_name)

        await self.accept()
        await self.on_connected()

    async def authorize_and_prepare(self) -> int | None:
        """Override to populate self.group_names or return a close code (4403/4404)."""
        return None

    async def on_connected(self) -> None:
        """Override to push an initial snapshot right after accept()."""

    async def disconnect(self, close_code: int) -> None:
        for group in getattr(self, "group_names", []):
            await self.channel_layer.group_discard(group, self.channel_name)

    async def receive_json(self, content: dict[str, Any], **kwargs) -> None:
        if not isinstance(content, dict):
            return
        if content.get("type") == "ping":
            await self.send_envelope("pong", {})
            return
        await self.handle_client_message(content)

    async def handle_client_message(self, content: dict[str, Any]) -> None:
        """Override to process client-to-server WS messages."""

    async def send_envelope(self, event_type: str, data: dict[str, Any]) -> None:
        await self.send_json(
            {
                "type": event_type,
                "data": data,
                "ts": timezone.now().isoformat(),
            }
        )

    async def broadcast_event(self, event: dict[str, Any]) -> None:
        await self.send_json(event["payload"])
