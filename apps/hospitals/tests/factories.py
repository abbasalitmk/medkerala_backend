import factory
from django.contrib.gis.geos import Point
from django.utils import timezone

from apps.accounts.tests.factories import DistrictFactory
from apps.hospitals.models import Facility, Hospital, Specialty


class SpecialtyFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Specialty
        django_get_or_create = ("slug",)

    name_en = "Cardiology"
    name_ml = "ഹൃദ്രോഗ ചികിത്സ"
    slug = "cardiology"


class FacilityFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Facility
        django_get_or_create = ("code",)

    code = "EMERGENCY_DEPT"
    name_en = "Emergency Department"
    name_ml = "അത്യാഹിത വിഭാഗം"
    category = Facility.Category.EMERGENCY


class HospitalFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Hospital

    name_en = factory.Sequence(lambda n: f"Hospital {n}")
    name_ml = factory.Sequence(lambda n: f"ആശുപത്രി {n}")
    hospital_type = Hospital.HospitalType.GENERAL
    ownership = Hospital.Ownership.GOVERNMENT
    address_line = "MG Road"
    locality = "Ernakulam"
    district = factory.SubFactory(DistrictFactory)
    pincode = "682011"
    location = factory.LazyFunction(lambda: Point(76.2673, 9.9816, srid=4326))
    phone = "+914842361251"
    is_24x7 = True
    has_emergency_dept = True
    is_verified = True
    is_active = True
    verified_at = factory.LazyFunction(timezone.now)
