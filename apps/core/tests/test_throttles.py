from types import SimpleNamespace

from rest_framework.test import APIRequestFactory

from apps.core.throttles import (
    AuthThrottle,
    BloodRequestCreateThrottle,
    DevOtpThrottle,
    DonorSearchThrottle,
    DriverLocationThrottle,
    SosThrottle,
)


def test_throttle_cache_keys():
    rf = APIRequestFactory()
    view = object()

    anon_req = rf.get("/", REMOTE_ADDR="127.0.0.1")
    anon_req.user = SimpleNamespace(is_authenticated=False)

    auth_req = rf.get("/", REMOTE_ADDR="127.0.0.1")
    auth_req.user = SimpleNamespace(is_authenticated=True, pk="user-123")

    assert "127.0.0.1" in AuthThrottle().get_cache_key(anon_req, view)
    assert "127.0.0.1" in DevOtpThrottle().get_cache_key(anon_req, view)
    assert "user-123" in SosThrottle().get_cache_key(auth_req, view)
    assert "127.0.0.1" in SosThrottle().get_cache_key(anon_req, view)
    assert "user-123" in BloodRequestCreateThrottle().get_cache_key(auth_req, view)
    assert "user-123" in DonorSearchThrottle().get_cache_key(auth_req, view)
    assert "user-123" in DriverLocationThrottle().get_cache_key(auth_req, view)
