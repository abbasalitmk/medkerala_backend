import logging

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.db.models import Max
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.models import AppSetting
from apps.emergencies.models import EmergencyType

logger = logging.getLogger(__name__)

APP_CONFIG_CACHE_KEY = "core:app_config"
APP_CONFIG_CACHE_TTL = 300


class HealthResponseSerializer(serializers.Serializer):
    status = serializers.CharField()
    db = serializers.CharField()
    redis = serializers.CharField()
    version = serializers.CharField()


class HealthCheckView(APIView):
    """Public health check verifying database and cache/Redis connectivity."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    @extend_schema(
        tags=["System"],
        summary="Health check",
        responses={
            200: HealthResponseSerializer,
            503: OpenApiResponse(response=HealthResponseSerializer, description="Degraded"),
        },
    )
    def get(self, request):
        db_status = "ok"
        redis_status = "ok"

        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except Exception:
            logger.exception("Health check DB probe failed")
            db_status = "error"

        try:
            cache.set("healthcheck:ping", "1", timeout=5)
            if cache.get("healthcheck:ping") != "1":
                redis_status = "error"
        except Exception:
            logger.exception("Health check cache/Redis probe failed")
            redis_status = "error"

        overall_ok = db_status == "ok" and redis_status == "ok"
        payload = {
            "status": "ok" if overall_ok else "degraded",
            "db": db_status,
            "redis": redis_status,
            "version": getattr(settings, "APP_VERSION", "1.0.0"),
        }
        http_status = status.HTTP_200_OK if overall_ok else status.HTTP_503_SERVICE_UNAVAILABLE
        return Response(payload, status=http_status)


class AppConfigView(APIView):
    """Public mobile bootstrap configuration (min versions, flags, helplines)."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "anon"

    @extend_schema(tags=["Master Data"], summary="Get mobile app configuration")
    def get(self, request):
        cached = cache.get(APP_CONFIG_CACHE_KEY)
        if cached is not None:
            return Response(cached)

        cfg = AppSetting.get_solo()
        max_ver = EmergencyType.objects.aggregate(v=Max("content_version"))["v"] or 1
        payload = {
            "min_supported_version": {
                "android": cfg.min_version_android,
                "ios": cfg.min_version_ios,
            },
            "latest_version": {
                "android": cfg.latest_version_android,
                "ios": cfg.latest_version_ios,
            },
            "features": {
                "sms_alerts": cfg.feature_sms_alerts,
                "sos_photo": cfg.feature_sos_photo,
                "fare_estimate": cfg.feature_fare_estimate,
            },
            "emergency_numbers": {"ambulance": "108", "emergency": "112"},
            "first_aid_content_version": max_ver,
            "support_phone": cfg.support_phone,
            "privacy_policy_url": cfg.privacy_policy_url,
            "terms_url": cfg.terms_url,
        }
        cache.set(APP_CONFIG_CACHE_KEY, payload, timeout=APP_CONFIG_CACHE_TTL)
        return Response(payload)
