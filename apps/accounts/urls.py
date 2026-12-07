from django.conf import settings
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from apps.accounts.views import (
    DeviceDeleteView,
    DeviceRegisterView,
    DevOtpRequestView,
    DevOtpVerifyView,
    EmergencyContactViewSet,
    FirebaseLoginView,
    GuestAuthView,
    LogoutView,
    MeAvatarView,
    MeLocationView,
    MeNotificationPreferenceView,
    MeView,
    PasswordLoginView,
    RegisterUserView,
)

router = DefaultRouter()
router.register("me/emergency-contacts", EmergencyContactViewSet, basename="emergency-contact")

urlpatterns = [
    path("auth/firebase/", FirebaseLoginView.as_view(), name="auth-firebase"),
    path("auth/login/", PasswordLoginView.as_view(), name="auth-password-login"),
    path("auth/register/", RegisterUserView.as_view(), name="auth-register"),
    path("auth/guest/", GuestAuthView.as_view(), name="auth-guest"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="auth-token-refresh"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", MeView.as_view(), name="me"),
    path("me/avatar/", MeAvatarView.as_view(), name="me-avatar"),
    path("me/location/", MeLocationView.as_view(), name="me-location"),
    path(
        "me/notification-preferences/",
        MeNotificationPreferenceView.as_view(),
        name="me-notification-preferences",
    ),
    path("me/devices/", DeviceRegisterView.as_view(), name="me-devices-register"),
    path("me/devices/<str:fcm_token>/", DeviceDeleteView.as_view(), name="me-devices-delete"),
    path("", include(router.urls)),
]

if getattr(settings, "ENABLE_DEV_OTP", False):
    urlpatterns += [
        path("auth/dev-otp/request/", DevOtpRequestView.as_view(), name="auth-dev-otp-request"),
        path("auth/dev-otp/verify/", DevOtpVerifyView.as_view(), name="auth-dev-otp-verify"),
    ]
