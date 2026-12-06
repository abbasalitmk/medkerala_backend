from celery import shared_task

from apps.ambulances.services import (
    mark_stale_ambulances_offline,
    purge_old_location_logs,
    run_dispatch_round,
    run_expire_round,
)


@shared_task(name="ambulances.dispatch_round")
def dispatch_round(
    trip_id: str,
    round_no: int = 1,
    exclude_ambulance_ids: list[str] | None = None,
) -> int:
    return run_dispatch_round(trip_id, round_no, exclude_ambulance_ids=exclude_ambulance_ids)


@shared_task(name="ambulances.expire_round")
def expire_round(trip_id: str, round_no: int) -> None:
    run_expire_round(trip_id, round_no)


@shared_task(name="ambulances.purge_location_logs")
def purge_location_logs() -> int:
    return purge_old_location_logs(days=90)


@shared_task(name="ambulances.mark_stale_offline")
def mark_stale_offline() -> int:
    return mark_stale_ambulances_offline(minutes=10)
