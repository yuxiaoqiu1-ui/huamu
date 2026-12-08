"""Authentication helpers: password hashing, signed sessions and login throttling.

Everything here is dependency-free (standard library only) so the demo stays
easy to run. Passwords are never stored in plain text.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import secrets
import threading
import time
from pathlib import Path

import config

SESSION_COOKIE = "hm_session"
DEFAULT_TTL = 12 * 60 * 60  # 12 hours
REMEMBER_TTL = 7 * 24 * 60 * 60  # 7 days
PBKDF2_ITERATIONS = 210_000

DEFAULT_ADMIN_USERNAME = config.ADMIN_USERNAME
DEFAULT_ADMIN_PASSWORD = config.ADMIN_PASSWORD
DEFAULT_CLIENT_USERNAME = config.CLIENT_USERNAME
DEFAULT_CLIENT_PASSWORD = config.CLIENT_PASSWORD
DEFAULT_CLIENT_DISPLAY_NAME = config.CLIENT_DISPLAY_NAME


# ---------------------------------------------------------------------------
# Session signing secret
# ---------------------------------------------------------------------------

def _load_secret() -> bytes:
    """Read SESSION_SECRET, or persist a generated one next to this file."""
    from_env = config.SESSION_SECRET
    if from_env:
        return from_env.encode("utf-8")

    secret_path = Path(__file__).with_name(".session_secret")
    try:
        if secret_path.is_file():
            value = secret_path.read_bytes().strip()
            if len(value) >= 32:
                return value
        value = secrets.token_hex(32).encode("ascii")
        secret_path.write_bytes(value)
        secret_path.chmod(0o600)
        return value
    except OSError:
        # Read-only filesystem: sessions simply reset on restart.
        return secrets.token_hex(32).encode("ascii")


_SECRET = _load_secret()


# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return (
        f"pbkdf2_sha256${PBKDF2_ITERATIONS}"
        f"${_b64encode(salt)}${_b64encode(digest)}"
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_b64, digest_b64 = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            _b64decode(salt_b64),
            int(iterations),
        )
        return hmac.compare_digest(candidate, _b64decode(digest_b64))
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

def _build_users() -> dict[str, dict[str, str]]:
    admin_name = config.ADMIN_USERNAME
    admin_password = config.ADMIN_PASSWORD
    admin_display = config.ADMIN_DISPLAY_NAME

    client_name = config.CLIENT_USERNAME
    client_password = config.CLIENT_PASSWORD
    client_display = config.CLIENT_DISPLAY_NAME

    users: dict[str, dict[str, str]] = {
        admin_name: {
            "username": admin_name,
            "display_name": admin_display,
            "password_hash": hash_password(admin_password),
            "role": "admin",
        }
    }
    if client_name and client_name != admin_name:
        users[client_name] = {
            "username": client_name,
            "display_name": client_display,
            "password_hash": hash_password(client_password),
            "role": "client",
        }
    return users


USERS = _build_users()
_DUMMY_HASH = hash_password(secrets.token_urlsafe(24))


def authenticate(username: str, password: str) -> dict[str, str] | None:
    """Return the public user record on success, otherwise ``None``."""
    user = USERS.get(username.strip().lower())
    if user is None:
        # Burn roughly the same time as a real check to avoid user enumeration.
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, user["password_hash"]):
        return None
    return {
        "username": user["username"],
        "display_name": user["display_name"],
        "role": user["role"],
    }


def get_user(username: str) -> dict[str, str] | None:
    user = USERS.get(username)
    if user is None:
        return None
    return {
        "username": user["username"],
        "display_name": user["display_name"],
        "role": user["role"],
    }


def primary_user() -> dict[str, str] | None:
    """The configured admin account, used by the opt-in quick-login demo."""
    for user in USERS.values():
        if user["role"] == "admin":
            return {
                "username": user["username"],
                "display_name": user["display_name"],
                "role": user["role"],
            }
    return None


# ---------------------------------------------------------------------------
# Signed session tokens (stateless, HMAC-SHA256)
# ---------------------------------------------------------------------------

def _sign(body: str) -> str:
    return _b64encode(hmac.new(_SECRET, body.encode("ascii"), hashlib.sha256).digest())


def issue_token(username: str, ttl: int) -> str:
    now = int(time.time())
    payload = {
        "sub": username,
        "iat": now,
        "exp": now + ttl,
        "jti": secrets.token_urlsafe(8),
    }
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    body = _b64encode(raw)
    return f"{body}.{_sign(body)}"


def decode_token(token: str | None) -> dict | None:
    if not token or token.count(".") != 1:
        return None
    body, signature = token.split(".")
    if not hmac.compare_digest(signature, _sign(body)):
        return None
    try:
        payload = json.loads(_b64decode(body))
    except (ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    if not isinstance(payload.get("exp"), (int, float)) or payload["exp"] <= time.time():
        return None
    if not isinstance(payload.get("sub"), str) or get_user(payload["sub"]) is None:
        return None
    return payload


# ---------------------------------------------------------------------------
# Login throttling (in-memory, per process)
# ---------------------------------------------------------------------------

class LoginThrottle:
    """Simple sliding-window brute-force guard."""

    def __init__(self, max_attempts: int = 5, window: int = 300) -> None:
        self.max_attempts = max_attempts
        self.window = window
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> list[float]:
        recent = [stamp for stamp in self._failures.get(key, []) if stamp > now - self.window]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)
        return recent

    def retry_after(self, key: str) -> int:
        with self._lock:
            recent = self._prune(key, time.time())
        if len(recent) < self.max_attempts:
            return 0
        return max(1, math.ceil(recent[0] + self.window - time.time()))

    def record_failure(self, key: str) -> None:
        with self._lock:
            now = time.time()
            recent = self._prune(key, now)
            recent.append(now)
            # Keep memory bounded on a busy endpoint.
            if len(self._failures) > 10_000:
                self._failures.clear()
            self._failures[key] = recent

    def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


THROTTLE = LoginThrottle()
