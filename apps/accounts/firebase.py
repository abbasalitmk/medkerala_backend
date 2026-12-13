import base64
import json
import logging
from pathlib import Path
from typing import Any

import firebase_admin
from django.conf import settings
from firebase_admin import auth, credentials

logger = logging.getLogger(__name__)

_firebase_app = None
_firestore_client = None


def _load_credentials_from_env() -> dict[str, Any] | None:
    """Build a Firebase service-account dict from environment variables.

    Supported production setups (Hostinger / Docker / Coolify / systemd) without
    ever committing a Firebase JSON file to Git:
      1. `FIREBASE_CREDENTIALS_JSON` — raw JSON string OR base64-encoded JSON.
      2. `FIREBASE_PROJECT_ID` + `FIREBASE_CLIENT_EMAIL` + `FIREBASE_PRIVATE_KEY`
         (literal `\\n` sequences in the private key are converted automatically).
    """
    raw_json = (getattr(settings, "FIREBASE_CREDENTIALS_JSON", "") or "").strip()
    if raw_json:
        try:
            if raw_json.startswith("{"):
                return json.loads(raw_json)
            decoded = base64.b64decode(raw_json).decode("utf-8")
            return json.loads(decoded)
        except Exception:
            logger.exception("Invalid FIREBASE_CREDENTIALS_JSON environment value")
            return None

    project_id = (getattr(settings, "FIREBASE_PROJECT_ID", "") or "").strip()
    client_email = (getattr(settings, "FIREBASE_CLIENT_EMAIL", "") or "").strip()
    private_key = (getattr(settings, "FIREBASE_PRIVATE_KEY", "") or "").strip()
    if project_id and client_email and private_key:
        normalized_key = private_key.replace("\\n", "\n")
        return {
            "type": "service_account",
            "project_id": project_id,
            "client_email": client_email,
            "private_key": normalized_key,
            "token_uri": "https://oauth2.googleapis.com/token",
        }

    return None


def is_firebase_configured() -> bool:
    """Return True if Firebase Admin credentials are available via env or file."""
    if _firebase_app is not None or firebase_admin._apps:
        return True
    if _load_credentials_from_env() is not None:
        return True
    cred_path = (getattr(settings, "FIREBASE_CREDENTIALS_PATH", "") or "").strip()
    return bool(cred_path and Path(cred_path).exists())


def get_firebase_app():
    """Lazily initialize and return the singleton Firebase Admin app."""
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    if firebase_admin._apps:
        _firebase_app = firebase_admin.get_app()
        return _firebase_app

    env_cert = _load_credentials_from_env()
    if env_cert is not None:
        cred = credentials.Certificate(env_cert)
        _firebase_app = firebase_admin.initialize_app(cred)
        return _firebase_app

    cred_path = (getattr(settings, "FIREBASE_CREDENTIALS_PATH", "") or "").strip()
    if cred_path and Path(cred_path).exists():
        cred = credentials.Certificate(cred_path)
        _firebase_app = firebase_admin.initialize_app(cred)
        return _firebase_app

    _firebase_app = firebase_admin.initialize_app()
    return _firebase_app


def get_firestore_client():
    """Return a lazily initialized Cloud Firestore client, or None if unavailable."""
    global _firestore_client
    if _firestore_client is not None:
        return _firestore_client
    if not is_firebase_configured():
        return None
    try:
        from firebase_admin import firestore

        app = get_firebase_app()
        _firestore_client = firestore.client(app=app)
        return _firestore_client
    except Exception:
        logger.debug("Firestore Admin client unavailable", exc_info=True)
        return None


def verify_id_token(id_token: str) -> dict:
    """Verify a Firebase ID token (Google, Email/Password, or Phone) and return claims."""
    app = get_firebase_app()
    return auth.verify_id_token(id_token, app=app, check_revoked=True)
