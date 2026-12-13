from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import services
from apps.accounts.models import EmergencyContact, User
from apps.accounts.serializers import (
    AuthResponseSerializer,
    AvatarUploadSerializer,
    DeleteAccountSerializer,
    DeviceRegisterSerializer,
    DevOtpRequestSerializer,
    DevOtpVerifySerializer,
    EmergencyContactSerializer,
    FirebaseLoginSerializer,
    GuestSessionSerializer,
    LocationUpdateSerializer,
    LogoutSerializer,
    MeSerializer,
    MeUpdateSerializer,
    NotificationPreferenceSerializer,
    PasswordLoginSerializer,
    RegisterUserSerializer,
)
from apps.core.throttles import AuthThrottle, DevOtpThrottle


class FirebaseLoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthThrottle]

    @extend_schema(
        tags=["Auth"],
        summary="Authenticate with Firebase ID token (Google, Email, Phone) & upgrade guest",
        request=FirebaseLoginSerializer,
        responses={200: AuthResponseSerializer},
    )
    def post(self, request):
        serializer = FirebaseLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, is_new_user, tokens = services.authenticate_firebase(
            serializer.validated_data["id_token"],
            device_id=serializer.validated_data.get("device_id"),
            fcm_token=serializer.validated_data.get("fcm_token"),
            platform=serializer.validated_data.get("platform") or "android",
            full_name=serializer.validated_data.get("full_name"),
            phone=serializer.validated_data.get("phone"),
            preferred_language=serializer.validated_data.get("preferred_language"),
        )
        return Response(
            {
                **tokens,
                "is_new_user": is_new_user,
                "user": MeSerializer(user, context={"request": request}).data,
            }
        )


class DevOtpRequestView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [DevOtpThrottle]

    @extend_schema(
        tags=["Auth"],
        summary="Request dev OTP (non-production only)",
        request=DevOtpRequestSerializer,
    )
    def post(self, request):
        serializer = DevOtpRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = services.request_dev_otp(serializer.validated_data["phone"])
        return Response(payload)


class DevOtpVerifyView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [DevOtpThrottle]

    @extend_schema(
        tags=["Auth"],
        summary="Verify dev OTP and obtain JWT (non-production only)",
        request=DevOtpVerifySerializer,
        responses={200: AuthResponseSerializer},
    )
    def post(self, request):
        serializer = DevOtpVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, is_new_user, tokens = services.verify_dev_otp(
            serializer.validated_data["phone"],
            serializer.validated_data["otp"],
        )
        return Response(
            {
                **tokens,
                "is_new_user": is_new_user,
                "user": MeSerializer(user, context={"request": request}).data,
            }
        )


class PasswordLoginView(APIView):
    """SimpleJWT password authentication (email or phone + password)."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthThrottle]

    @extend_schema(
        tags=["Auth"],
        summary="Authenticate with phone/email and password (SimpleJWT)",
        request=PasswordLoginSerializer,
        responses={200: AuthResponseSerializer},
    )
    def post(self, request):
        serializer = PasswordLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, tokens = services.authenticate_password(
            serializer.validated_data["identifier"],
            serializer.validated_data["password"],
            device_id=serializer.validated_data.get("device_id"),
        )
        return Response(
            {
                **tokens,
                "is_new_user": False,
                "user": MeSerializer(user, context={"request": request}).data,
            }
        )


class RegisterUserView(APIView):
    """Self-registration endpoint for citizens (SimpleJWT)."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthThrottle]

    @extend_schema(
        tags=["Auth"],
        summary="Register a new citizen user account (SimpleJWT)",
        request=RegisterUserSerializer,
        responses={201: AuthResponseSerializer},
    )
    def post(self, request):
        serializer = RegisterUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, tokens = services.register_user(serializer.validated_data)
        return Response(
            {
                **tokens,
                "is_new_user": True,
                "user": MeSerializer(user, context={"request": request}).data,
            },
            status=status.HTTP_201_CREATED,
        )


class GuestAuthView(APIView):
    """Create or resume a guest session bound to device_id with location and FCM token."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthThrottle]

    @extend_schema(
        tags=["Auth"],
        summary="Create or update device-based guest user session with location and FCM token",
        request=GuestSessionSerializer,
        responses={200: AuthResponseSerializer},
    )
    def post(self, request):
        serializer = GuestSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, is_new_user, tokens = services.authenticate_guest(serializer.validated_data)
        return Response(
            {
                **tokens,
                "is_new_user": is_new_user,
                "user": MeSerializer(user, context={"request": request}).data,
            }
        )


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Auth"],
        summary="Logout, blacklist refresh token, and deactivate FCM device",
        request=LogoutSerializer,
        responses={204: None},
    )
    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.logout_user(
            request.user,
            serializer.validated_data.get("refresh"),
            serializer.validated_data.get("fcm_token"),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Me"], summary="Get current user profile", responses={200: MeSerializer})
    def get(self, request):
        return Response(MeSerializer(request.user, context={"request": request}).data)

    @extend_schema(
        tags=["Me"],
        summary="Update current user profile",
        request=MeUpdateSerializer,
        responses={200: MeSerializer},
    )
    def patch(self, request):
        serializer = MeUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.update_profile(request.user, serializer.validated_data)
        return Response(MeSerializer(user, context={"request": request}).data)

    @extend_schema(
        tags=["Me"],
        summary="Soft-delete current user account",
        request=DeleteAccountSerializer,
        responses={204: None},
    )
    def delete(self, request):
        serializer = DeleteAccountSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        services.delete_account(request.user, serializer.validated_data.get("reason", ""))
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeAvatarView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Me"],
        summary="Upload profile avatar",
        request=AvatarUploadSerializer,
    )
    def post(self, request):
        serializer = AvatarUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.upload_avatar(request.user, serializer.validated_data["avatar"])
        avatar_url = request.build_absolute_uri(user.avatar.url) if user.avatar else None
        return Response({"avatar_url": avatar_url})


class MeLocationView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Me"],
        summary="Update last known user location",
        request=LocationUpdateSerializer,
        responses={204: None},
    )
    def patch(self, request):
        serializer = LocationUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.update_user_location(request.user, serializer.validated_data["location"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeNotificationPreferenceView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Me"],
        summary="Update notification preferences",
        request=NotificationPreferenceSerializer,
        responses={200: NotificationPreferenceSerializer},
    )
    def patch(self, request):
        prefs = services.get_or_create_notification_preference(request.user)
        serializer = NotificationPreferenceSerializer(prefs, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class EmergencyContactViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = EmergencyContactSerializer
    pagination_class = None

    def get_queryset(self):
        return EmergencyContact.objects.filter(user=self.request.user)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if self.action == "list":
            phones = list(self.get_queryset().values_list("phone", flat=True))
            app_phones = set(
                User.objects.filter(
                    phone__in=phones,
                    is_active=True,
                    deleted_at__isnull=True,
                ).values_list("phone", flat=True)
            )
            context["app_phones"] = app_phones
        return context

    def perform_create(self, serializer):
        serializer.instance = services.upsert_emergency_contact(
            self.request.user,
            serializer.validated_data,
        )

    def perform_update(self, serializer):
        serializer.instance = services.upsert_emergency_contact(
            self.request.user,
            serializer.validated_data,
            instance=serializer.instance,
        )


class DeviceRegisterView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Me"],
        summary="Register or reassign FCM device token",
        request=DeviceRegisterSerializer,
        responses={201: DeviceRegisterSerializer},
    )
    def post(self, request):
        serializer = DeviceRegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        device = services.register_device(request.user, serializer.validated_data)
        return Response(
            DeviceRegisterSerializer(device).data,
            status=status.HTTP_201_CREATED,
        )


class DeviceDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Me"],
        summary="Deactivate FCM device token",
        responses={204: None},
    )
    def delete(self, request, fcm_token: str):
        services.deactivate_device(request.user, fcm_token)
        return Response(status=status.HTTP_204_NO_CONTENT)
