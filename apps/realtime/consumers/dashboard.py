from channels.db import database_sync_to_async

from apps.emergencies.models import EmergencyRequest
from apps.notifications.models import Notification
from apps.realtime.consumers.base import BaseConsumer


class EmergencyConsumer(BaseConsumer):
    """Realtime SOS updates for the SOS owner at ws/v1/emergencies/<sos_id>/."""

    sos_status: str = ""

    @database_sync_to_async
    def _load_sos(self, user, sos_id: str) -> tuple[int | None, str]:
        sos = EmergencyRequest.objects.filter(pk=sos_id).first()
        if sos is None:
            return 4404, ""
        if sos.user_id != user.id and not getattr(user, "is_platform_admin", False):
            return 4403, ""
        return None, sos.status

    async def authorize_and_prepare(self) -> int | None:
        sos_id = str(self.scope["url_route"]["kwargs"]["sos_id"])
        err, status_val = await self._load_sos(self.scope["user"], sos_id)
        if err is not None:
            return err
        self.sos_status = status_val
        self.group_names = [f"emergency_{sos_id}"]
        return None

    async def on_connected(self) -> None:
        await self.send_envelope("emergency.status", {"status": self.sos_status})


class NotificationConsumer(BaseConsumer):
    """Per-user realtime notification stream at ws/v1/notifications/."""

    @database_sync_to_async
    def _unread_count(self, user) -> int:
        return Notification.objects.filter(user=user, is_read=False).count()

    async def authorize_and_prepare(self) -> int | None:
        self.group_names = [f"user_{self.scope['user'].id}"]
        return None

    async def on_connected(self) -> None:
        count = await self._unread_count(self.scope["user"])
        await self.send_envelope("unread.count", {"count": count})


class HospitalDashboardConsumer(BaseConsumer):
    """Hospital staff realtime SOS & incoming ambulance dashboard channel."""

    @database_sync_to_async
    def _hospital_id(self, user):
        hm = getattr(user, "hospital_membership", None)
        if hm and hm.is_active:
            return hm.hospital_id
        return None

    async def authorize_and_prepare(self) -> int | None:
        hid = await self._hospital_id(self.scope["user"])
        if hid is None:
            return 4403
        self.group_names = [f"dashboard_hospital_{hid}"]
        return None


class ProviderDashboardConsumer(BaseConsumer):
    """Provider staff realtime fleet map & trip dashboard channel."""

    @database_sync_to_async
    def _provider_id(self, user):
        pm = getattr(user, "provider_membership", None)
        if pm and pm.is_active:
            return pm.provider_id
        return None

    async def authorize_and_prepare(self) -> int | None:
        pid = await self._provider_id(self.scope["user"])
        if pid is None:
            return 4403
        self.group_names = [f"dashboard_provider_{pid}"]
        return None


class AdminDashboardConsumer(BaseConsumer):
    """Platform admin live operations channel."""

    async def authorize_and_prepare(self) -> int | None:
        user = self.scope["user"]
        if not getattr(user, "is_platform_admin", False):
            return 4403
        self.group_names = ["dashboard_admin"]
        return None
