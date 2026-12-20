"""
AccessRoute Security, RBAC Authentication, Rate Limiting & Log Sanitization Module
Uses bcrypt password hashing, HS256 JWT tokens backed by .env secrets,
per-endpoint sliding-window rate limiting, and role-based access control.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Deque, Dict, Iterable, Optional, Tuple

import bcrypt
import jwt
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=False)

VALID_ROLES = ("wheelchair_user", "facility_staff", "admin")
_RUNTIME_FALLBACK_SECRET = secrets.token_hex(32)

SENSITIVE_KEYS = frozenset({
    "password",
    "password_hash",
    "token",
    "access_token",
    "jwt",
    "secret",
    "authorization",
    "cookie",
    "securitykey",
    "security_key",
    "x-security-key",
})


def get_jwt_secret() -> str:
    env_secret = (os.environ.get("ACCESSROUTE_JWT_SECRET") or "").strip()
    if env_secret:
        return env_secret
    return _RUNTIME_FALLBACK_SECRET


def get_map_security_key() -> str:
    """Read the Map Editor Security Key strictly from .env / environment variables."""
    env_key = (os.environ.get("ACCESSROUTE_MAP_SECURITY_KEY") or "").strip()
    if env_key:
        return env_key
    return ""


def verify_map_security_key(provided_key: Optional[str]) -> bool:
    expected = get_map_security_key()
    if not expected or not provided_key or not isinstance(provided_key, str):
        return False
    return hmac.compare_digest(provided_key.strip().encode("utf-8"), expected.encode("utf-8"))


def extract_security_key(headers: Any) -> Optional[str]:
    if not headers:
        return None
    val = headers.get("x-security-key") or headers.get("X-Security-Key") or ""
    return val.strip() if isinstance(val, str) and val.strip() else None


def create_key_session_token() -> str:
    """Issue a signed JWT after verifying the Map Security Key."""
    now = datetime.now(timezone.utc)
    ttl = min(get_token_ttl_minutes(), 240)
    payload = {
        "sub": "security-key",
        "username": "security-key",
        "role": "facility_staff",
        "displayName": "Security Key Unlock",
        "authMethod": "security_key",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm="HS256")


def get_token_ttl_minutes() -> int:
    try:
        return max(5, int(os.environ.get("ACCESSROUTE_TOKEN_TTL_MINUTES", "720")))
    except ValueError:
        return 720


def hash_password(plain_password: str) -> str:
    if not isinstance(plain_password, str) or len(plain_password) < 6:
        raise ValueError("Password must be at least 6 characters.")
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    if not plain_password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_access_token(user: Dict[str, Any]) -> str:
    now = datetime.now(timezone.utc)
    ttl = get_token_ttl_minutes()
    payload = {
        "sub": str(user["id"]),
        "username": user["username"],
        "role": user["role"],
        "displayName": user.get("display_name") or user["username"],
        "authMethod": "password",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm="HS256")


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    if not token or not isinstance(token, str):
        return None
    try:
        payload = jwt.decode(token.strip(), get_jwt_secret(), algorithms=["HS256"])
        if payload.get("role") not in VALID_ROLES:
            return None
        return payload
    except jwt.PyJWTError:
        return None


def mask_ip(raw_ip: Optional[str]) -> str:
    """Hash raw client IP so location/network identifiers are never leaked cleanly in logs."""
    if not raw_ip:
        return "ip-unknown"
    digest = hashlib.sha256(f"{get_jwt_secret()}:{raw_ip}".encode("utf-8")).hexdigest()
    return f"ip-{digest[:12]}"


def sanitize_for_log(data: Any) -> Any:
    """Strip secrets, password hashes, tokens, and raw base64 blobs before auditing."""
    if isinstance(data, dict):
        cleaned: Dict[str, Any] = {}
        for k, v in data.items():
            kl = str(k).lower()
            if kl in SENSITIVE_KEYS or "password" in kl or "secret" in kl or "token" in kl:
                cleaned[k] = "[REDACTED]"
            elif kl in ("imagedataurl", "image_data_url") and isinstance(v, str) and len(v) > 80:
                cleaned[k] = f"[IMAGE_DATA_URL {len(v)} chars]"
            else:
                cleaned[k] = sanitize_for_log(v)
        return cleaned
    if isinstance(data, list):
        return [sanitize_for_log(x) for x in data[:25]]
    if isinstance(data, str) and len(data) > 400:
        return data[:397] + "..."
    return data


def public_user_view(user_row: Dict[str, Any]) -> Dict[str, Any]:
    """Never expose password_hash or internal secret metadata in API responses."""
    return {
        "id": user_row["id"],
        "username": user_row["username"],
        "role": user_row["role"],
        "displayName": user_row.get("display_name") or user_row["username"],
        "mustChangePassword": bool(user_row.get("must_change_password")),
        "authMethod": "password",
    }


def extract_bearer_token(headers: Any, query_params: Any = None, cookies: Any = None) -> Optional[str]:
    auth_header = headers.get("authorization") or headers.get("Authorization") or ""
    if isinstance(auth_header, str) and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    if cookies and "accessroute_token" in cookies:
        return cookies.get("accessroute_token")
    if query_params and "token" in query_params:
        return query_params.get("token")
    return None


def is_role_allowed(user: Optional[Dict[str, Any]], allowed_roles: Iterable[str]) -> Tuple[bool, int, str]:
    if not user:
        return False, 401, "Authentication required. Please sign in first."
    role = user.get("role")
    allowed = tuple(allowed_roles)
    if role not in allowed:
        return False, 403, f"Access denied for role '{role}'. Required role: {', '.join(allowed)}."
    return True, 200, ""


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-key sliding-window rate limiter returning HTTP 429 metadata."""

    def __init__(self, window_seconds: int = 60):
        self.window_seconds = window_seconds
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def get_limit(self, category: str) -> int:
        if category == "auth":
            raw = os.environ.get("ACCESSROUTE_AUTH_RATE_LIMIT_PER_MIN", "30")
        else:
            raw = os.environ.get("ACCESSROUTE_RATE_LIMIT_PER_MIN", "120")
        try:
            return max(1, int(raw))
        except ValueError:
            return 120

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def check(self, key: str, category: str = "api", limit_override: Optional[int] = None) -> Tuple[bool, int, int]:
        limit = limit_override if limit_override is not None else self.get_limit(category)
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket_key = f"{category}:{key}"
        with self._lock:
            q = self._buckets[bucket_key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(self.window_seconds - (now - q[0])) + 1)
                return False, 0, retry_after
            q.append(now)
            remaining = max(0, limit - len(q))
            return True, remaining, 0
