"""Password hashing, tokens and rate limiting. Standard library only."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import deque

from .config import settings

# --- passwords ----------------------------------------------------------------

MIN_PASSWORD = 10
MAX_PASSWORD = 128
# Rejected outright; length does the rest (NIST SP 800-63B favours length over
# composition rules).
COMMON_PASSWORDS = {
    "password", "password1", "password12", "password123", "password1234", "1234567890",
    "12345678910", "123456789a", "qwertyuiop", "qwerty1234", "qwerty12345", "iloveyou12",
    "abcdefghij", "abc1234567", "letmein123", "welcome123", "admin12345", "changeme12",
    "1q2w3e4r5t", "0987654321", "1111111111", "aaaaaaaaaa", "passw0rd12", "football12",
}


def password_problem(password: str, email: str = "") -> str | None:
    """Why a password is unacceptable, or None when it is fine."""
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters"
    if len(password) > MAX_PASSWORD:
        return f"Use at most {MAX_PASSWORD} characters"
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS or len(set(password)) < 4:
        return "This password is too easy to guess"
    if email and lowered == email.lower():
        return "Don't use your email address as your password"
    return None


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    """scrypt with a per-password salt. Parameters travel with the hash."""
    n, r, p = settings.scrypt_n, 8, 1
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=128 * r * n * 2, dklen=32)
    return f"scrypt${n}${r}${p}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        n_, r_, p_ = int(n), int(r), int(p)
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=n_, r=r_, p=p_,
                                maxmem=128 * r_ * n_ * 2, dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


_DUMMY_HASH: str | None = None


def burn_password_check(password: str) -> None:
    """Spend the same time as a real check, so unknown emails can't be told apart by timing."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
    verify_password(password, _DUMMY_HASH)


# --- tokens ---------------------------------------------------------------------


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    """Tokens are stored only as SHA-256 digests; a database leak exposes no live token."""
    return hashlib.sha256(token.encode()).hexdigest()


# --- rate limiting ----------------------------------------------------------------


class RateLimiter:
    """Sliding-window counter kept in process memory.

    Good enough for a single server process. Behind several processes each keeps
    its own window, so limits are per process.
    """

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _window(self, key: str, seconds: int, now: float) -> deque[float]:
        q = self._hits.setdefault(key, deque())
        while q and q[0] <= now - seconds:
            q.popleft()
        return q

    def retry_after(self, key: str, limit: int, seconds: int) -> int:
        """Seconds to wait if the key is over its limit, else 0. Does not record a hit."""
        now = time.monotonic()
        with self._lock:
            q = self._window(key, seconds, now)
            if len(q) >= limit:
                return max(1, int(q[0] + seconds - now) + 1)
            return 0

    def hit(self, key: str, seconds: int) -> None:
        now = time.monotonic()
        with self._lock:
            self._window(key, seconds, now).append(now)
            if len(self._hits) > 50_000:  # bound memory under a flood of distinct keys
                for k in [k for k, v in self._hits.items() if not v][:25_000]:
                    del self._hits[k]

    def clear(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


limiter = RateLimiter()
