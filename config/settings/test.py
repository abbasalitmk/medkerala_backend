import getpass
import os
import sys

_default_db_user = getpass.getuser() if sys.platform == "darwin" else "postgres"
os.environ.setdefault(
    "SECRET_KEY",
    "test-secret-key-not-for-production-only-for-pytest-suite-123456",
)
os.environ.setdefault("DATABASE_URL", f"postgis://{_default_db_user}@localhost:5432/medkerala_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/1")

from .base import *  # noqa: E402, F403

DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}

ENABLE_DEV_OTP = True
ENFORCE_KERALA_BOUNDS = True
