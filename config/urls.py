from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny, IsAdminUser

_docs_permissions = [AllowAny] if settings.PUBLIC_API_DOCS else [IsAdminUser]

urlpatterns = [
    path("", RedirectView.as_view(url="/dashboard/", permanent=False), name="root-redirect"),
    path("admin/", admin.site.urls),
    path("dashboard/", include("apps.dashboard.urls")),
    path("api/v1/", include("config.api_urls")),
    path(
        "api/schema/",
        SpectacularAPIView.as_view(permission_classes=_docs_permissions),
        name="schema",
    ),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(
            url_name="schema",
            permission_classes=_docs_permissions,
        ),
        name="swagger-ui",
    ),
]
