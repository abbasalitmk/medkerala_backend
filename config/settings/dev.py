import getpass
import os
import sys

_default_db_user = getpass.getuser() if sys.platform == "darwin" else "postgres"
os.environ.setdefault("SECRET_KEY", "dev-insecure-secret-key-change-before-production")
os.environ.setdefault("DATABASE_URL", f"postgis://{_default_db_user}@localhost:5432/medkerala")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")

from .base import *  # noqa: E402, F403
from .base import env  # noqa: E402

DEBUG = env.bool("DEBUG", default=True)
ALLOWED_HOSTS = env.list(
    "ALLOWED_HOSTS",
    default=["localhost", "127.0.0.1", "0.0.0.0", "10.0.2.2"],
)
ENABLE_DEV_OTP = env.bool("ENABLE_DEV_OTP", default=True)
CORS_ALLOW_ALL_ORIGINS = env.bool("CORS_ALLOW_ALL_ORIGINS", default=True)
PUBLIC_API_DOCS = env.bool("PUBLIC_API_DOCS", default=True)
