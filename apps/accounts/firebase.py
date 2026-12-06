import logging
from pathlib import Path

import firebase_admin
from django.conf import settings
from firebase_admin import auth, credentials

logger = logging.getLogger(__name__)

_firebase_app = None


def get_firebase_app():
    """Lazily initialize and return the singleton Firebase Admin app."""
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    if firebase_admin._apps:
        _firebase_app = firebase_admin.get_app()
        return _firebase_app

    cred_path = getattr(settings, "FIREBASE_CREDENTIALS_PATH", "")
    if cred_path and Path(cred_path).exists():
        cred = credentials.Certificate(cred_path)
        _firebase_app = firebase_admin.initialize_app(cred)
    else:
        _firebase_app = firebase_admin.initialize_app()
    return _firebase_app


def verify_id_token(id_token: str) -> dict:
    """Verify a Firebase ID token and return decoded claims."""
    app = get_firebase_app()
    return auth.verify_id_token(id_token, app=app, check_revoked=True)
