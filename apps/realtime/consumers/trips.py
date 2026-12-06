from channels.db import database_sync_to_async

from apps.ambulances.models import AmbulanceTrip
from apps.realtime.consumers.base import BaseConsumer


class TripConsumer(BaseConsumer):
    """Realtime trip tracking consumer at ws/v1/trips/<trip_id>/."""

    trip_snapshot: dict | None = None

    @database_sync_to_async
    def _load_and_authorize(self, user, trip_id: str) -> tuple[int | None, dict | None]:
        trip = (
            AmbulanceTrip.objects.filter(pk=trip_id)
            .select_related("ambulance__provider", "ambulance__driver")
            .first()
        )
        if trip is None:
            return 4404, None

        allowed = (
            trip.requester_id == user.id
            or trip.driver_id == user.id
            or getattr(user, "is_platform_admin", False)
        )
        if not allowed:
            pm = getattr(user, "provider_membership", None)
            if (
                pm
                and pm.is_active
                and trip.ambulance
                and trip.ambulance.provider_id == pm.provider_id
            ):
                allowed = True
            hm = getattr(user, "hospital_membership", None)
            if hm and hm.is_active and trip.destination_hospital_id == hm.hospital_id:
                allowed = True

        if not allowed:
            return 4403, None

        return None, {
            "status": trip.status,
            "eta_seconds": trip.eta_seconds,
            "ambulance_id": str(trip.ambulance_id) if trip.ambulance_id else None,
        }

    async def authorize_and_prepare(self) -> int | None:
        trip_id = str(self.scope["url_route"]["kwargs"]["trip_id"])
        err, snapshot = await self._load_and_authorize(self.scope["user"], trip_id)
        if err is not None:
            return err
        self.trip_snapshot = snapshot
        self.group_names = [f"trip_{trip_id}"]
        return None

    async def on_connected(self) -> None:
        if self.trip_snapshot is not None:
            await self.send_envelope("trip.status", self.trip_snapshot)
