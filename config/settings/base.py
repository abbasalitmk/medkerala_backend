from datetime import timedelta
from pathlib import Path

import environ
from corsheaders.defaults import default_headers

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
_env_file = BASE_DIR / ".env"
if _env_file.exists():
    environ.Env.read_env(_env_file)

# Core security & host configuration
SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])


def _resolve_geo_lib(env_var: str, homebrew_path: str) -> str | None:
    """Return a loadable GDAL/GEOS shared library path if configured or on Homebrew."""
    import ctypes

    configured = env.str(env_var, default="")
    if configured and Path(configured).exists():
        try:
            ctypes.CDLL(configured)
            return configured
        except OSError:
            pass
    if Path(homebrew_path).exists():
        return homebrew_path
    return configured or None


_gdal_lib = _resolve_geo_lib("GDAL_LIBRARY_PATH", "/opt/homebrew/opt/gdal/lib/libgdal.dylib")
if _gdal_lib:
    GDAL_LIBRARY_PATH = _gdal_lib

_geos_lib = _resolve_geo_lib("GEOS_LIBRARY_PATH", "/opt/homebrew/opt/geos/lib/libgeos_c.dylib")
if _geos_lib:
    GEOS_LIBRARY_PATH = _geos_lib

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.gis",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "django_filters",
    "corsheaders",
    "channels",
    "django_celery_beat",
    "django_htmx",
]

LOCAL_APPS = [
    "apps.core",
    "apps.accounts",
    "apps.locations",
    "apps.hospitals",
    "apps.donors",
    "apps.ambulances",
    "apps.emergencies",
    "apps.notifications",
    "apps.realtime",
    "apps.dashboard",
    "apps.audit",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "apps.core.middleware.AppVersionMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# Database (PostgreSQL + PostGIS)
DATABASES = {
    "default": env.db("DATABASE_URL"),
}
DATABASES["default"]["ENGINE"] = "django.contrib.gis.db.backends.postgis"
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)

# Redis, Cache & Channels
REDIS_URL = env("REDIS_URL")

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [REDIS_URL],
        },
    }
}

# Celery
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = "Asia/Kolkata"
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Internationalization & timezone
LANGUAGE_CODE = "en"
LANGUAGES = [
    ("en", "English"),
    ("ml", "Malayalam"),
]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

# Static & media
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

FIXTURE_DIRS = [BASE_DIR / "fixtures"]

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = [
    "apps.accounts.backends.EmailOrPhoneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# CORS & CSRF
CORS_ALLOW_ALL_ORIGINS = env.bool("CORS_ALLOW_ALL_ORIGINS", default=True)
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOWED_ORIGIN_REGEXES = env.list(
    "CORS_ALLOWED_ORIGIN_REGEXES",
    default=[
        r"^https://.*\.app\.github\.dev$",
        r"^https://.*\.abbasali\.cloud$",
        r"^http://localhost(:\d+)?$",
        r"^http://127\.0\.0\.1(:\d+)?$",
    ],
)
CORS_ALLOW_HEADERS = [
    *default_headers,
    "x-platform",
    "x-app-version",
    "accept-language",
]
CORS_ALLOW_METHODS = [
    "DELETE",
    "GET",
    "OPTIONS",
    "PATCH",
    "POST",
    "PUT",
]
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# DRF & OpenAPI
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "apps.core.exceptions.custom_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.OrderingFilter",
    ),
    "DEFAULT_THROTTLE_CLASSES": ("rest_framework.throttling.ScopedRateThrottle",),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "30/min",
        "user": "120/min",
        "auth": "10/min",
        "dev_otp": "5/min",
        "sos": "3/hour",
        "blood_request_create": "5/day",
        "donor_search": "30/hour",
        "driver_location": "40/min",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": False,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Med Kerala API",
    "DESCRIPTION": "Emergency healthcare assistance platform for Kerala.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}
PUBLIC_API_DOCS = env.bool("PUBLIC_API_DOCS", default=False)

# Integrations & feature flags
# Prefer env-var Firebase credentials in production (Hostinger) so no JSON file is committed.
FIREBASE_CREDENTIALS_JSON = env.str("FIREBASE_CREDENTIALS_JSON", default="")
FIREBASE_PROJECT_ID = env.str("FIREBASE_PROJECT_ID", default="")
FIREBASE_CLIENT_EMAIL = env.str("FIREBASE_CLIENT_EMAIL", default="")
FIREBASE_PRIVATE_KEY = env.str("FIREBASE_PRIVATE_KEY", default="")
FIREBASE_CREDENTIALS_PATH = env.str("FIREBASE_CREDENTIALS_PATH", default="")
GOOGLE_MAPS_SERVER_KEY = env.str("GOOGLE_MAPS_SERVER_KEY", default="")
MAP_TILE_URL = env.str(
    "MAP_TILE_URL",
    default="https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
)
MAP_TILE_ATTRIBUTION = env.str(
    "MAP_TILE_ATTRIBUTION",
    default="Tiles &copy; Esri &mdash; OpenStreetMap contributors",
)
SENTRY_DSN = env.str("SENTRY_DSN", default="")

ENABLE_DEV_OTP = env.bool("ENABLE_DEV_OTP", default=False)
DEV_OTP_CODE = env.str("DEV_OTP_CODE", default="123456")
FEATURE_SMS = env.bool("FEATURE_SMS", default=False)

ENFORCE_KERALA_BOUNDS = env.bool("ENFORCE_KERALA_BOUNDS", default=True)
APP_VERSION = env.str("APP_VERSION", default="1.0.0")
MIN_SUPPORTED_VERSION = {
    "android": env.str("MIN_VERSION_ANDROID", default="1.0.0"),
    "ios": env.str("MIN_VERSION_IOS", default="1.0.0"),
}
LATEST_VERSION = {
    "android": env.str("LATEST_VERSION_ANDROID", default="1.0.0"),
    "ios": env.str("LATEST_VERSION_IOS", default="1.0.0"),
}

DONOR_RULES = {
    "MIN_AGE": 18,
    "MAX_AGE": 65,
    "MIN_WEIGHT_KG": 45.0,
    "MALE_INTERVAL_DAYS": 90,
    "DEFAULT_INTERVAL_DAYS": 120,
}
