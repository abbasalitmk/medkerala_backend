from django.contrib.gis.db import models

from apps.core.models import BaseModel


class District(BaseModel):
    """Kerala administrative district master data."""

    code = models.CharField(max_length=3, unique=True)
    name_en = models.CharField(max_length=64)
    name_ml = models.CharField(max_length=64)
    centroid = models.PointField(geography=True, srid=4326)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name_en"]

    def __str__(self) -> str:
        return f"{self.name_en} ({self.code})"

    def localized_name(self, language: str = "en") -> str:
        if language == "ml" and self.name_ml:
            return self.name_ml
        return self.name_en
