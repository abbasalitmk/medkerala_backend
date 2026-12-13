import hashlib
import io
import logging
from datetime import date, timedelta
from typing import Any

from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from PIL import Image, UnidentifiedImageError
from rest_framework import status
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.firebase import verify_id_token
from apps.accounts.models import Device, EmergencyContact, User
from apps.core.exceptions import DomainError
from apps.core.validators import validate_in_phone
from apps.notifications.models import NotificationPreference

logger = logging.getLogger(__name__)

MAX_AVATAR_BYTES = 3 * 1024 * 1024
MAX_EMERGENCY_CONTACTS = 5


def issue_jwt_pair(user: User) -> dict[str, str]:
    """Create access & refresh JWT tokens carrying the user's role claim."""
    refresh = RefreshToken.for_user(user)
    refresh["role"] = user.role
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
    }


def get_or_create_notification_preference(user: User) -> NotificationPreference:
    """Return user's NotificationPreference row, creating defaults if missing."""
    prefs, _ = NotificationPreference.objects.get_or_create(user=user)
    return prefs


def _complete_login_for_phone(
    phone: str,
    *,
    firebase_uid: str | None = None,
) -> tuple[User, bool, dict[str, str]]:
    with transaction.atomic():
        user = User.objects.filter(phone=phone).first()
        is_new_user = False

        if user is not None:
            if not user.is_active or user.deleted_at is not None:
                raise DomainError(
                    "ACCOUNT_DISABLED",
                    "This account has been disabled.",
                    status.HTTP_403_FORBIDDEN,
                )
            update_fields = ["is_phone_verified", "last_login", "updated_at"]
            user.is_phone_verified = True
            user.last_login = timezone.now()
            if firebase_uid and user.firebase_uid != firebase_uid:
                user.firebase_uid = firebase_uid
                update_fields.append("firebase_uid")
            user.save(update_fields=update_fields)
        else:
            user = User.objects.create_user(
                phone=phone,
                firebase_uid=firebase_uid,
                is_phone_verified=True,
                last_login=timezone.now(),
            )
            is_new_user = True

        get_or_create_notification_preference(user)
        tokens = issue_jwt_pair(user)
    return user, is_new_user, tokens


def authenticate_firebase(
    id_token: str,
    *,
    device_id: str | None = None,
    fcm_token: str | None = None,
    platform: str = Device.Platform.ANDROID,
    full_name: str | None = None,
    phone: str | None = None,
    preferred_language: str | None = None,
) -> tuple[User, bool, dict[str, str]]:
    """Verify Firebase ID token (Google, Email/Password, or Phone), upgrade any
    device-bound guest user, bind FCM token, and issue Med Kerala JWTs."""
    try:
        claims = verify_id_token(id_token)
    except Exception as exc:
        logger.info("Firebase token verification failed: %s", exc)
        raise DomainError(
            "FIREBASE_TOKEN_INVALID",
            "Firebase ID token is invalid or expired.",
            status.HTTP_401_UNAUTHORIZED,
        ) from exc

    uid = (claims.get("uid") or claims.get("sub") or "").strip()
    token_phone = (claims.get("phone_number") or "").strip() or None
    token_email = (claims.get("email") or "").strip().lower() or None
    token_name = (claims.get("name") or "").strip()
    sign_in_provider = (claims.get("firebase") or {}).get("sign_in_provider", "")

    if not uid:
        raise DomainError(
            "FIREBASE_TOKEN_INVALID",
            "Firebase token is missing a valid user ID.",
            status.HTTP_401_UNAUTHORIZED,
        )
    if sign_in_provider == "anonymous" or (not token_phone and not token_email):
        raise DomainError(
            "FIREBASE_TOKEN_INVALID",
            "Firebase token must belong to a verified Email, Google, or Phone account.",
            status.HTTP_401_UNAUTHORIZED,
        )

    clean_phone = token_phone or ((phone or "").strip() or None)
    clean_name = (full_name or token_name or "").strip()
    clean_did = (device_id or "").strip() or None
    clean_fcm = (fcm_token or "").strip() or None
    now = timezone.now()

    with transaction.atomic():
        user = User.objects.filter(firebase_uid=uid).first()
        if user is None and token_email:
            user = User.objects.filter(email__iexact=token_email).first()
        if user is None and clean_phone:
            user = User.objects.filter(phone=clean_phone).first()

        is_new_user = False

        if user is not None:
            if not user.is_active or user.deleted_at is not None:
                raise DomainError(
                    "ACCOUNT_DISABLED",
                    "This account has been disabled.",
                    status.HTTP_403_FORBIDDEN,
                )
            update_fields = ["last_login", "updated_at"]
            user.last_login = now
            if user.is_guest:
                user.is_guest = False
                update_fields.append("is_guest")
            if user.firebase_uid != uid:
                user.firebase_uid = uid
                update_fields.append("firebase_uid")
            if token_email and not user.email:
                user.email = token_email
                update_fields.append("email")
            if clean_phone and not user.phone:
                if not User.objects.filter(phone=clean_phone).exclude(pk=user.pk).exists():
                    user.phone = clean_phone
                    update_fields.append("phone")
            if token_phone and not user.is_phone_verified:
                user.is_phone_verified = True
                update_fields.append("is_phone_verified")
            if clean_name and (not user.full_name or user.full_name == "Guest"):
                user.full_name = clean_name[:120]
                update_fields.append("full_name")
            if preferred_language in User.Language.values:
                user.preferred_language = preferred_language
                update_fields.append("preferred_language")
            user.save(update_fields=list(dict.fromkeys(update_fields)))
            _transfer_guest_devices(user, clean_did)
        else:
            # Upgrade an existing device-bound guest user in-place when available.
            guest = (
                User.objects.filter(device_id=clean_did, is_guest=True).first()
                if clean_did
                else None
            )
            if guest is not None and guest.is_active and guest.deleted_at is None:
                user = guest
                user.is_guest = False
                user.firebase_uid = uid
                if token_email:
                    user.email = token_email
                if clean_phone and not User.objects.filter(phone=clean_phone).exists():
                    user.phone = clean_phone
                user.is_phone_verified = bool(token_phone)
                user.full_name = (
                    clean_name[:120]
                    if clean_name
                    else (token_email.split("@")[0][:120] if token_email else "")
                )
                if preferred_language in User.Language.values:
                    user.preferred_language = preferred_language
                user.last_login = now
                user.save()
                is_new_user = True
            else:
                safe_phone = (
                    clean_phone
                    if (clean_phone and not User.objects.filter(phone=clean_phone).exists())
                    else None
                )
                user = User.objects.create_user(
                    phone=safe_phone,
                    email=token_email,
                    firebase_uid=uid,
                    full_name=clean_name[:120]
                    if clean_name
                    else (token_email.split("@")[0][:120] if token_email else ""),
                    preferred_language=(
                        preferred_language
                        if preferred_language in User.Language.values
                        else User.Language.EN
                    ),
                    is_guest=False,
                    is_phone_verified=bool(token_phone),
                    last_login=now,
                )
                _transfer_guest_devices(user, clean_did)
                is_new_user = True

        if clean_fcm:
            Device.objects.update_or_create(
                fcm_token=clean_fcm,
                defaults={
                    "user": user,
                    "device_id": clean_did or user.device_id or "",
                    "platform": platform or Device.Platform.ANDROID,
                    "is_active": True,
                },
            )

        get_or_create_notification_preference(user)
        tokens = issue_jwt_pair(user)
    return user, is_new_user, tokens


def request_dev_otp(phone: str) -> dict[str, str]:
    """Validate phone and return dev OTP hint (non-production only)."""
    validate_in_phone(phone)
    return {
        "detail": "OTP sent",
        "dev_hint": getattr(settings, "DEV_OTP_CODE", "123456"),
    }


def verify_dev_otp(phone: str, otp: str) -> tuple[User, bool, dict[str, str]]:
    """Verify dev OTP code and issue JWTs (non-production only)."""
    expected = getattr(settings, "DEV_OTP_CODE", "123456")
    if otp != expected:
        raise DomainError(
            "FIREBASE_TOKEN_INVALID",
            "Invalid OTP code.",
            status.HTTP_401_UNAUTHORIZED,
        )
    return _complete_login_for_phone(phone)


def _transfer_guest_devices(user: User, device_id: str | None) -> None:
    """Re-assign FCM devices from a guest session to an authenticated real user."""
    clean_did = (device_id or "").strip()
    if not clean_did:
        return
    Device.objects.filter(device_id=clean_did).update(user=user, is_active=True)
    guest = User.objects.filter(device_id=clean_did, is_guest=True).exclude(pk=user.pk).first()
    if guest is not None:
        Device.objects.filter(user=guest).update(user=user, is_active=True)
        if user.last_known_location is None and guest.last_known_location is not None:
            user.last_known_location = guest.last_known_location
            user.last_location_at = guest.last_location_at
            user.save(update_fields=["last_known_location", "last_location_at", "updated_at"])


def _detect_nearest_district(location: Point):
    """Return the nearest Kerala District for a PostGIS point, or None."""
    from django.contrib.gis.db.models.functions import Distance

    from apps.locations.models import District

    return (
        District.objects.filter(centroid__isnull=False)
        .annotate(dist=Distance("centroid", location))
        .order_by("dist")
        .first()
    )


def authenticate_guest(validated_data: dict) -> tuple[User, bool, dict[str, str]]:
    """Create or resume a device-bound guest user with location and FCM token."""
    device_id = validated_data["device_id"].strip()
    firebase_uid = (validated_data.get("firebase_uid") or "").strip() or None
    fcm_token = (validated_data.get("fcm_token") or "").strip()
    platform = validated_data.get("platform") or Device.Platform.ANDROID
    app_version = (validated_data.get("app_version") or "").strip()
    device_model = (validated_data.get("device_model") or "").strip()
    location = validated_data.get("location")
    preferred_language = (validated_data.get("preferred_language") or "").strip()

    now = timezone.now()
    with transaction.atomic():
        user = User.objects.filter(device_id=device_id).first()
        is_new_user = False
        if user is None:
            user = User.objects.create_user(
                device_id=device_id,
                full_name="Guest",
                role=User.Role.CITIZEN,
                is_guest=True,
                is_active=True,
                preferred_language=preferred_language or User.Language.EN,
                last_login=now,
            )
            is_new_user = True
        else:
            if not user.is_active or user.deleted_at is not None:
                raise DomainError(
                    "ACCOUNT_DISABLED",
                    "This account has been deactivated.",
                    status.HTTP_403_FORBIDDEN,
                )
            user.last_login = now

        update_fields = ["last_login", "updated_at"]
        if (
            firebase_uid
            and user.firebase_uid != firebase_uid
            and not User.objects.filter(firebase_uid=firebase_uid).exclude(pk=user.pk).exists()
        ):
            user.firebase_uid = firebase_uid
            update_fields.append("firebase_uid")
        if (
            preferred_language in User.Language.values
            and user.preferred_language != preferred_language
        ):
            user.preferred_language = preferred_language
            update_fields.append("preferred_language")

        if location is not None:
            user.last_known_location = location
            user.last_location_at = now
            update_fields.extend(["last_known_location", "last_location_at"])
            if user.is_guest or user.district_id is None:
                nearest = _detect_nearest_district(location)
                if nearest is not None:
                    user.district = nearest
                    update_fields.append("district")

        user.save(update_fields=list(dict.fromkeys(update_fields)))

        if fcm_token:
            Device.objects.update_or_create(
                fcm_token=fcm_token,
                defaults={
                    "user": user,
                    "device_id": device_id,
                    "platform": platform,
                    "app_version": app_version,
                    "device_model": device_model,
                    "is_active": True,
                },
            )

        get_or_create_notification_preference(user)
        tokens = issue_jwt_pair(user)
    return user, is_new_user, tokens


def authenticate_password(
    identifier: str, password: str, *, device_id: str | None = None
) -> tuple[User, dict[str, str]]:
    """Authenticate by email or phone + password and issue SimpleJWT tokens."""
    clean = identifier.strip()
    user = (
        User.objects.filter(phone=clean).first() or User.objects.filter(email__iexact=clean).first()
    )
    if user is None or not user.check_password(password):
        raise DomainError(
            "TOKEN_INVALID",
            "Invalid credentials.",
            status.HTTP_401_UNAUTHORIZED,
        )
    if not user.is_active or user.deleted_at is not None:
        raise DomainError(
            "ACCOUNT_DISABLED",
            "This account has been disabled.",
            status.HTTP_403_FORBIDDEN,
        )
    user.last_login = timezone.now()
    user.save(update_fields=["last_login", "updated_at"])
    _transfer_guest_devices(user, device_id)
    get_or_create_notification_preference(user)
    return user, issue_jwt_pair(user)


def register_user(validated_data: dict) -> tuple[User, dict[str, str]]:
    """Register a new citizen account with phone/email + password and issue SimpleJWT tokens."""
    from apps.locations.models import District

    phone = validated_data["phone"].strip()
    email = (validated_data.get("email") or "").strip() or None
    if User.objects.filter(phone=phone).exists():
        raise DomainError(
            "DUPLICATE",
            "An account with this phone number already exists.",
            status.HTTP_409_CONFLICT,
            {"phone": ["Phone number already registered."]},
        )
    if email and User.objects.filter(email__iexact=email).exists():
        raise DomainError(
            "DUPLICATE",
            "An account with this email already exists.",
            status.HTTP_409_CONFLICT,
            {"email": ["Email already registered."]},
        )

    district = None
    district_code = (validated_data.get("district_code") or "").strip().upper()
    if district_code:
        district = District.objects.filter(code=district_code).first()

    clean_did = (validated_data.get("device_id") or "").strip() or None
    now = timezone.now()

    with transaction.atomic():
        guest = (
            User.objects.filter(device_id=clean_did, is_guest=True).first()
            if clean_did
            else None
        )
        if guest is not None and guest.is_active and guest.deleted_at is None:
            user = guest
            user.is_guest = False
            user.phone = phone
            user.email = email
            user.full_name = validated_data["full_name"].strip()
            if district is not None:
                user.district = district
            user.preferred_language = validated_data.get("preferred_language", User.Language.EN)
            user.role = User.Role.CITIZEN
            user.is_phone_verified = True
            user.last_login = now
            user.set_password(validated_data["password"])
            user.save()
        else:
            user = User.objects.create_user(
                phone=phone,
                email=email,
                password=validated_data["password"],
                full_name=validated_data["full_name"].strip(),
                district=district,
                preferred_language=validated_data.get("preferred_language", User.Language.EN),
                role=User.Role.CITIZEN,
                is_phone_verified=True,
                last_login=now,
            )
            _transfer_guest_devices(user, clean_did)
        get_or_create_notification_preference(user)
        tokens = issue_jwt_pair(user)
    return user, tokens


def logout_user(user: User, refresh_token: str | None, fcm_token: str | None = None) -> None:
    """Blacklist refresh token and deactivate associated FCM device token."""
    if refresh_token:
        try:
            token = RefreshToken(refresh_token)
            token.blacklist()
        except TokenError:
            pass
    if fcm_token:
        Device.objects.filter(user=user, fcm_token=fcm_token).update(is_active=False)


def _compute_age(dob: date, today: date) -> int:
    years = today.year - dob.year
    if (today.month, today.day) < (dob.month, dob.day):
        years -= 1
    return years


def update_profile(user: User, data: dict[str, Any]) -> User:
    """Update profile fields and recompute is_profile_complete."""
    dob = data.get("date_of_birth", user.date_of_birth)
    if dob is not None:
        today = timezone.localdate()
        if dob > today:
            raise DomainError(
                "VALIDATION_ERROR",
                "Some fields are invalid.",
                status.HTTP_400_BAD_REQUEST,
                {"date_of_birth": ["Date of birth cannot be in the future."]},
            )
        if _compute_age(dob, today) < 13:
            raise DomainError(
                "VALIDATION_ERROR",
                "Some fields are invalid.",
                status.HTTP_400_BAD_REQUEST,
                {"date_of_birth": ["You must be at least 13 years old."]},
            )

    for field in (
        "full_name",
        "gender",
        "date_of_birth",
        "district",
        "preferred_language",
        "email",
    ):
        if field in data:
            val = data[field]
            if field == "email" and isinstance(val, str):
                val = val.strip() or None
            setattr(user, field, val)

    user.is_profile_complete = bool(
        user.full_name and user.gender and user.date_of_birth and user.district_id
    )
    user.save()
    return user


def upload_avatar(user: User, uploaded_file) -> User:
    """Validate image type/size (<=3 MB), resize to <=512px, and store avatar."""
    if uploaded_file.size > MAX_AVATAR_BYTES:
        raise DomainError(
            "VALIDATION_ERROR",
            "Avatar image is too large.",
            status.HTTP_400_BAD_REQUEST,
            {"avatar": ["Maximum avatar size is 3 MB."]},
        )

    try:
        image = Image.open(uploaded_file)
        image_format = (image.format or "").upper()
        if image_format not in ("JPEG", "JPG", "PNG"):
            raise DomainError(
                "VALIDATION_ERROR",
                "Unsupported image format.",
                status.HTTP_400_BAD_REQUEST,
                {"avatar": ["Only JPG and PNG images are supported."]},
            )
        image.thumbnail((512, 512))
        if image_format in ("JPEG", "JPG") and image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        buffer = io.BytesIO()
        save_format = "PNG" if image_format == "PNG" else "JPEG"
        image.save(buffer, format=save_format, optimize=True)
    except UnidentifiedImageError as exc:
        raise DomainError(
            "VALIDATION_ERROR",
            "Invalid image file.",
            status.HTTP_400_BAD_REQUEST,
            {"avatar": ["Uploaded file is not a valid image."]},
        ) from exc

    ext = "png" if save_format == "PNG" else "jpg"
    filename = f"avatar_{user.id}.{ext}"
    user.avatar.save(filename, ContentFile(buffer.getvalue()), save=True)
    return user


def update_user_location(user: User, point: Point) -> None:
    """Update user's coarse location, auto-detect district if needed, and sync donor location."""
    now = timezone.now()
    with transaction.atomic():
        update_fields = ["last_known_location", "last_location_at", "updated_at"]
        user.last_known_location = point
        user.last_location_at = now
        if user.is_guest or user.district_id is None:
            nearest = _detect_nearest_district(point)
            if nearest is not None:
                user.district = nearest
                update_fields.append("district")
        user.save(update_fields=update_fields)

        donor = getattr(user, "donor_profile", None)
        if donor is not None:
            donor.location = Point(x=round(point.x, 3), y=round(point.y, 3), srid=4326)
            donor.save(update_fields=["location", "updated_at"])


def upsert_emergency_contact(
    user: User,
    data: dict[str, Any],
    *,
    instance: EmergencyContact | None = None,
) -> EmergencyContact:
    """Create or update an emergency contact enforcing max 5 and single primary."""
    with transaction.atomic():
        if instance is None:
            existing_count = EmergencyContact.objects.filter(user=user).count()
            if existing_count >= MAX_EMERGENCY_CONTACTS:
                raise DomainError(
                    "VALIDATION_ERROR",
                    "Maximum emergency contacts reached.",
                    status.HTTP_400_BAD_REQUEST,
                    {"non_field_errors": ["You can save at most 5 emergency contacts."]},
                )

        is_primary = data.get("is_primary", instance.is_primary if instance else False)
        if is_primary:
            qs = EmergencyContact.objects.filter(user=user, is_primary=True)
            if instance is not None:
                qs = qs.exclude(pk=instance.pk)
            qs.update(is_primary=False)

        if instance is None:
            return EmergencyContact.objects.create(user=user, **data)

        for field, value in data.items():
            setattr(instance, field, value)
        instance.save()
        return instance


def register_device(user: User, data: dict[str, Any]) -> Device:
    """Upsert FCM device token and assign ownership to the current user."""
    fcm_token = data["fcm_token"]
    defaults = {
        "user": user,
        "device_id": data.get("device_id") or user.device_id or "",
        "platform": data["platform"],
        "app_version": data.get("app_version", ""),
        "device_model": data.get("device_model", ""),
        "is_active": True,
    }
    device, _ = Device.objects.update_or_create(fcm_token=fcm_token, defaults=defaults)
    return device


def deactivate_device(user: User, fcm_token: str) -> None:
    """Deactivate a registered FCM token owned by the user."""
    Device.objects.filter(user=user, fcm_token=fcm_token).update(is_active=False)


def delete_account(user: User, reason: str = "") -> None:
    """Soft-delete account, deactivate devices, blacklist tokens, pause donor availability."""
    with transaction.atomic():
        user.deleted_at = timezone.now()
        user.is_active = False
        user.save(update_fields=["deleted_at", "is_active", "updated_at"])

        Device.objects.filter(user=user).update(is_active=False)

        donor = getattr(user, "donor_profile", None)
        if donor is not None:
            donor.is_available = False
            donor.save(update_fields=["is_available", "updated_at"])

        for outstanding in OutstandingToken.objects.filter(user=user):
            BlacklistedToken.objects.get_or_create(token=outstanding)


def anonymise_user_pii(user: User) -> None:
    """Anonymise a soft-deleted user's PII after retention window."""
    digest = hashlib.sha256(str(user.id).encode("utf-8")).hexdigest()[:12]
    with transaction.atomic():
        user.full_name = "Deleted user"
        user.phone = f"+000{digest}"
        user.email = None
        user.date_of_birth = None
        user.gender = None
        user.firebase_uid = None
        user.last_known_location = None
        user.last_location_at = None
        if user.avatar:
            user.avatar.delete(save=False)
        user.avatar = None
        user.set_unusable_password()
        user.save()
        EmergencyContact.objects.filter(user=user).delete()


def run_anonymise_deleted_users(retention_days: int = 30) -> int:
    """Anonymise all deleted accounts older than retention_days."""
    cutoff = timezone.now() - timedelta(days=retention_days)
    users = User.objects.filter(deleted_at__isnull=False, deleted_at__lte=cutoff).exclude(
        full_name="Deleted user"
    )
    count = 0
    for user in users:
        anonymise_user_pii(user)
        count += 1
    return count
