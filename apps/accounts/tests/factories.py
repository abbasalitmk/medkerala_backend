import factory
from django.contrib.gis.geos import Point

from apps.accounts.models import User
from apps.locations.models import District


class DistrictFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = District
        django_get_or_create = ("code",)

    code = "EKM"
    name_en = "Ernakulam"
    name_ml = "എറണാകുളം"
    centroid = factory.LazyFunction(lambda: Point(76.2673, 9.9816, srid=4326))
    sort_order = 7


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User

    phone = factory.Sequence(lambda n: f"+9198470{n:05d}")
    full_name = factory.Sequence(lambda n: f"User {n}")
    role = User.Role.CITIZEN
    is_phone_verified = True
    is_active = True

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        password = kwargs.pop("password", None)
        user = model_class.objects.create_user(*args, password=password, **kwargs)
        return user
