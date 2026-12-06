from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.views import View

from apps.accounts.models import User
from apps.dashboard.mixins import dashboard_home_url_for_user

LOGIN_MAX_ATTEMPTS = 5
LOGIN_LOCKOUT_SECONDS = 15 * 60


class DashboardHomeRedirectView(View):
    def get(self, request):
        if not request.user.is_authenticated:
            return redirect("/dashboard/login/")
        return redirect(dashboard_home_url_for_user(request.user))


class DashboardLoginView(View):
    template_name = "dashboard/auth/login.html"

    def _rate_key(self, request, identifier: str) -> str:
        ip = request.META.get("HTTP_X_FORWARDED_FOR", request.META.get("REMOTE_ADDR", "unknown"))
        ip = str(ip).split(",")[0].strip()
        return f"dash:login_fail:{ip}:{identifier.lower()}"

    def get(self, request):
        if request.user.is_authenticated:
            dest = dashboard_home_url_for_user(request.user)
            if dest != "/dashboard/login/":
                return redirect(dest)
        return render(request, self.template_name)

    def post(self, request):
        identifier = (request.POST.get("identifier") or "").strip()
        password = request.POST.get("password") or ""
        rate_key = self._rate_key(request, identifier or "empty")

        attempts = int(cache.get(rate_key, 0))
        if attempts >= LOGIN_MAX_ATTEMPTS:
            messages.error(request, "Too many failed login attempts. Try again in 15 minutes.")
            return render(request, self.template_name, {"identifier": identifier}, status=429)

        user = authenticate(request, username=identifier, password=password)
        if user is None:
            cache.set(rate_key, attempts + 1, timeout=LOGIN_LOCKOUT_SECONDS)
            messages.error(request, "Invalid email/phone or password.")
            return render(request, self.template_name, {"identifier": identifier}, status=401)

        allowed_roles = {User.Role.ADMIN, User.Role.HOSPITAL_STAFF, User.Role.PROVIDER_STAFF}
        if not (user.role in allowed_roles or user.is_superuser):
            messages.error(request, "No dashboard access for this account.")
            return render(request, self.template_name, {"identifier": identifier}, status=403)

        cache.delete(rate_key)
        login(request, user)
        request.session.set_expiry(12 * 3600)
        return redirect(dashboard_home_url_for_user(user))


class DashboardLogoutView(View):
    def post(self, request):
        logout(request)
        messages.info(request, "You have been signed out.")
        return redirect("/dashboard/login/")

    def get(self, request):
        logout(request)
        return redirect("/dashboard/login/")
