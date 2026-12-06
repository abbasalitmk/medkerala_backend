import time
from typing import Any

from channels.db import database_sync_to_async

from apps.ambulances.services import update_ambulance_location
from apps.core.geo import point_from_latlng
from apps.realtime.consumers.base import BaseConsumer


class DriverConsumer(BaseConsumer):
    """Realtime driver consumer for receiving trip offers and streaming GPS updates."""

    _last_location_ts: float = 0.0

    @database_sync_to_async
    def _has_assigned_ambulance(self, user) -> bool:
        return bool(
            getattr(user, "role", None) == "ambulance_driver"
            and getattr(user, "assigned_ambulance", None) is not None
        )

    @database_sync_to_async
    def _save_location(self, user, lat: float, lng: float, heading, speed_kmh) -> None:
        pt = point_from_latlng(lat, lng, check_bounds=False)
        update_ambulance_location(user, pt, heading=heading, speed_kmh=speed_kmh)

    async def authorize_and_prepare(self) -> int | None:
        user = self.scope["user"]
        if not await self._has_assigned_ambulance(user):
            return 4403
        self.group_names = [f"driver_{user.id}"]
        self._last_location_ts = 0.0
        return None

    async def handle_client_message(self, content: dict[str, Any]) -> None:
        if content.get("type") != "location.update":
            return
        data = content.get("data") or {}
        accuracy = data.get("accuracy_m")
        if accuracy is not None and float(accuracy) > 100.0:
            return

        now_mono = time.monotonic()
        if now_mono - self._last_location_ts < 2.0:
            return
        self._last_location_ts = now_mono

        try:
            lat = float(data["lat"])
            lng = float(data["lng"])
            heading = int(data["heading"]) if data.get("heading") is not None else None
            speed = float(data["speed_kmh"]) if data.get("speed_kmh") is not None else None
        except (KeyError, TypeError, ValueError):
            return

        await self._save_location(self.scope["user"], lat, lng, heading, speed)
