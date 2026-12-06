import uuid

from django.db import models


class TimeStampedModel(models.Model):
    """Abstract base model with UUID primary key and creation timestamp."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True


class BaseModel(TimeStampedModel):
    """Abstract base model with UUID primary key, created_at, and updated_at."""

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class AppSetting(BaseModel):
    """Singleton-style platform configuration for mobile version gate & feature flags."""

    min_version_android = models.CharField(max_length=20, default="1.0.0")
    min_version_ios = models.CharField(max_length=20, default="1.0.0")
    latest_version_android = models.CharField(max_length=20, default="1.0.0")
    latest_version_ios = models.CharField(max_length=20, default="1.0.0")
    feature_sms_alerts = models.BooleanField(default=False)
    feature_sos_photo = models.BooleanField(default=False)
    feature_fare_estimate = models.BooleanField(default=False)
    support_phone = models.CharField(max_length=20, default="+914712552056")
    privacy_policy_url = models.URLField(default="https://medkerala.abbasali.cloud/privacy")
    terms_url = models.URLField(default="https://medkerala.abbasali.cloud/terms")

    class Meta:
        verbose_name = "App setting"
        verbose_name_plural = "App settings"

    def __str__(self) -> str:
        return f"AppSetting (android>={self.min_version_android}, ios>={self.min_version_ios})"

    @classmethod
    def get_solo(cls) -> "AppSetting":
        obj = cls.objects.first()
        if obj is None:
            obj = cls.objects.create()
        return obj
