from celery import shared_task

from apps.accounts.services import run_anonymise_deleted_users


@shared_task(name="accounts.anonymise_deleted_users")
def anonymise_deleted_users() -> int:
    """Daily retention task to anonymise deleted accounts older than 30 days."""
    return run_anonymise_deleted_users(retention_days=30)
