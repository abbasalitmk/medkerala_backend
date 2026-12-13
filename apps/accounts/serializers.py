from rest_framework import serializers

from apps.accounts.models import Device, EmergencyContact, User
from apps.accounts.services import get_or_create_notification_preference
from apps.core.serializers import LocationField
from apps.core.validators import validate_in_phone
from apps.locations.models import District
from apps.locations.serializers import DistrictMiniSerializer
from apps.notifications.models import NotificationPreference


class NotificationPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = ("blood_requests", "broadcasts", "trip_updates")


class DriverSummarySerializer(serializers.Serializer):
    ambulance_id = serializers.UUIDField()
    registration_number = serializers.CharField()
    status = serializers.CharField()


class MeSerializer(serializers.ModelSerializer):
    district = DistrictMiniSerializer(read_only=True)
    avatar_url = serializers.SerializerMethodField()
    is_donor = serializers.BooleanField(read_only=True)
    donor_profile_id = serializers.SerializerMethodField()
    driver = serializers.SerializerMethodField()
    notification_preferences = serializers.SerializerMethodField()
    last_known_location = LocationField(read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "phone",
            "email",
            "full_name",
            "role",
            "is_guest",
            "device_id",
            "gender",
            "date_of_birth",
            "district",
            "preferred_language",
            "avatar_url",
            "is_profile_complete",
            "is_donor",
            "donor_profile_id",
            "driver",
            "notification_preferences",
            "last_known_location",
            "last_location_at",
        )

    def get_avatar_url(self, obj: User) -> str | None:
        if not obj.avatar:
            return None
        request = self.context.get("request")
        url = obj.avatar.url
        return request.build_absolute_uri(url) if request else url

    def get_donor_profile_id(self, obj: User) -> str | None:
        donor = getattr(obj, "donor_profile", None)
        if donor is None:
            return None
        return str(donor.id)

    def get_driver(self, obj: User) -> dict | None:
        ambulance = getattr(obj, "assigned_ambulance", None)
        if ambulance is None:
            return None
        return {
            "ambulance_id": str(ambulance.id),
            "registration_number": ambulance.registration_number,
            "status": ambulance.status,
        }

    def get_notification_preferences(self, obj: User) -> dict:
        prefs = getattr(obj, "notification_preference", None)
        if prefs is None:
            prefs = get_or_create_notification_preference(obj)
        return NotificationPreferenceSerializer(prefs).data


class MeUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=120, required=False, allow_blank=False)
    gender = serializers.ChoiceField(choices=User.Gender.choices, required=False)
    date_of_birth = serializers.DateField(required=False)
    district_id = serializers.PrimaryKeyRelatedField(
        source="district",
        queryset=District.objects.all(),
        required=False,
    )
    preferred_language = serializers.ChoiceField(choices=User.Language.choices, required=False)
    email = serializers.EmailField(required=False, allow_null=True, allow_blank=True)


class LocationUpdateSerializer(serializers.Serializer):
    location = LocationField()


class AvatarUploadSerializer(serializers.Serializer):
    avatar = serializers.ImageField()


class FirebaseLoginSerializer(serializers.Serializer):
    id_token = serializers.CharField()
    device_id = serializers.CharField(max_length=128, required=False, allow_blank=True)
    fcm_token = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    platform = serializers.ChoiceField(
        choices=Device.Platform.choices, default=Device.Platform.ANDROID, required=False
    )
    full_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=16, required=False, allow_blank=True)
    preferred_language = serializers.ChoiceField(
        choices=User.Language.choices, required=False, allow_blank=True
    )


class DevOtpRequestSerializer(serializers.Serializer):
    phone = serializers.CharField(validators=[validate_in_phone])


class DevOtpVerifySerializer(serializers.Serializer):
    phone = serializers.CharField(validators=[validate_in_phone])
    otp = serializers.CharField(max_length=12)


class PasswordLoginSerializer(serializers.Serializer):
    identifier = serializers.CharField(help_text="Phone (+91...) or email address")
    password = serializers.CharField(write_only=True)
    device_id = serializers.CharField(max_length=128, required=False, allow_blank=True)


class RegisterUserSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=120)
    phone = serializers.CharField(validators=[validate_in_phone])
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    password = serializers.CharField(min_length=8, write_only=True)
    district_code = serializers.CharField(max_length=8, required=False, allow_blank=True)
    preferred_language = serializers.ChoiceField(
        choices=User.Language.choices, default=User.Language.EN, required=False
    )
    device_id = serializers.CharField(max_length=128, required=False, allow_blank=True)


class GuestSessionSerializer(serializers.Serializer):
    device_id = serializers.CharField(max_length=128)
    firebase_uid = serializers.CharField(
        max_length=128, required=False, allow_blank=True, allow_null=True
    )
    fcm_token = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    platform = serializers.ChoiceField(
        choices=Device.Platform.choices, default=Device.Platform.ANDROID, required=False
    )
    app_version = serializers.CharField(max_length=20, required=False, allow_blank=True)
    device_model = serializers.CharField(max_length=80, required=False, allow_blank=True)
    location = LocationField(required=False, allow_null=True)
    preferred_language = serializers.ChoiceField(
        choices=User.Language.choices, required=False, allow_blank=True
    )


class AuthResponseSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()
    is_new_user = serializers.BooleanField()
    user = MeSerializer()


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(required=False, allow_blank=True)
    fcm_token = serializers.CharField(required=False, allow_blank=True)


class DeleteAccountSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)


class EmergencyContactSerializer(serializers.ModelSerializer):
    is_app_user = serializers.SerializerMethodField()

    class Meta:
        model = EmergencyContact
        fields = ("id", "name", "phone", "relation", "is_primary", "is_app_user")
        read_only_fields = ("id", "is_app_user")

    def get_is_app_user(self, obj: EmergencyContact) -> bool:
        app_phones = self.context.get("app_phones")
        if app_phones is not None:
            return obj.phone in app_phones
        return User.objects.filter(
            phone=obj.phone, is_active=True, deleted_at__isnull=True
        ).exists()


class DeviceRegisterSerializer(serializers.ModelSerializer):
    class Meta:
        model = Device
        fields = (
            "id",
            "fcm_token",
            "device_id",
            "platform",
            "app_version",
            "device_model",
            "is_active",
        )
        read_only_fields = ("id", "is_active")
        extra_kwargs = {
            "fcm_token": {"validators": []},
            "device_id": {"required": False, "allow_blank": True},
        }
