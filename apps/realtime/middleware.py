from urllib.parse import parse_qs

from channels.auth import AuthMiddlewareStack
from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.tokens import AccessToken


@database_sync_to_async
def _get_user_from_jwt(token_str: str):
    User = get_user_model()
    try:
        access = AccessToken(token_str)
        user_id = access["user_id"]
        user = User.objects.filter(
            pk=user_id,
            is_active=True,
            deleted_at__isnull=True,
        ).first()
        return user or AnonymousUser()
    except Exception:
        return AnonymousUser()


class JwtQueryAuthMiddleware:
    """Authenticate Channels WebSocket connections via ?token=<jwt> or fall back to session."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        qs = parse_qs(scope.get("query_string", b"").decode("utf-8"))
        token_list = qs.get("token")
        if token_list:
            scope["user"] = await _get_user_from_jwt(token_list[0])
        return await self.inner(scope, receive, send)


def JwtOrSessionAuthMiddleware(inner):
    return AuthMiddlewareStack(JwtQueryAuthMiddleware(inner))
