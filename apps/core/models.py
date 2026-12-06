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
