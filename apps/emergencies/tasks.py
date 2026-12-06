from celery import shared_task

from apps.emergencies.services import (
    auto_close_stale_sos,
    run_notify_contacts,
    run_notify_hospitals,
)


@shared_task(name="emergencies.notify_hospitals")
def notify_hospitals(sos_id: str) -> int:
    return run_notify_hospitals(sos_id)


@shared_task(name="emergencies.notify_contacts")
def notify_contacts(sos_id: str) -> int:
    return run_notify_contacts(sos_id)


@shared_task(name="emergencies.auto_close_sos")
def auto_close_sos() -> int:
    return auto_close_stale_sos(hours=6)
