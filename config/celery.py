import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("medkerala")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

app.conf.beat_schedule = {
    "anonymise-deleted-users-daily": {
        "task": "accounts.anonymise_deleted_users",
        "schedule": crontab(hour=3, minute=0),
    },
    "expire-blood-requests-every-15m": {
        "task": "donors.expire_blood_requests",
        "schedule": crontab(minute="*/15"),
    },
    "auto-close-sos-every-15m": {
        "task": "emergencies.auto_close_sos",
        "schedule": crontab(minute="*/15"),
    },
    "purge-location-logs-daily": {
        "task": "ambulances.purge_location_logs",
        "schedule": crontab(hour=2, minute=0),
    },
    "mark-stale-ambulances-offline-every-5m": {
        "task": "ambulances.mark_stale_offline",
        "schedule": crontab(minute="*/5"),
    },
    "purge-old-notifications-weekly": {
        "task": "notifications.purge_old",
        "schedule": crontab(hour=4, minute=0, day_of_week=0),
    },
}
