from celery import shared_task

from apps.donors.services import expire_overdue_blood_requests, match_donors_and_notify


@shared_task(name="donors.match_and_notify")
def match_and_notify(blood_request_id: str) -> list[str]:
    """Async donor matching and push fan-out for a newly created BloodRequest."""
    return match_donors_and_notify(blood_request_id)


@shared_task(name="donors.expire_blood_requests")
def expire_blood_requests() -> int:
    """Beat job expiring overdue blood requests every 15 minutes."""
    return expire_overdue_blood_requests()
