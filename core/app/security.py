import time
from collections.abc import Callable

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException
from itsdangerous import BadSignature, URLSafeTimedSerializer

from .config import settings

_hasher = PasswordHasher()
COOKIE = "jarvis_session"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(hashed: str, password: str) -> bool:
    try:
        return _hasher.verify(hashed, password)
    except VerificationError:
        return False


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.secret_key, salt="session")


def make_session(user_id: int) -> str:
    return _serializer().dumps({"uid": user_id})


def read_session(token: str) -> int | None:
    try:
        return _serializer().loads(token, max_age=settings.session_hours * 3600)["uid"]
    except (BadSignature, KeyError):
        return None


class LoginLimiter:
    """In-memory brute-force guard: 5 failures lock a key for 15 minutes."""

    MAX_FAILS = 5
    LOCK_SECONDS = 15 * 60

    def __init__(self) -> None:
        self._fails: dict[str, tuple[int, float]] = {}

    def locked(self, key: str) -> bool:
        count, ts = self._fails.get(key, (0, 0.0))
        if count >= self.MAX_FAILS:
            if time.monotonic() - ts < self.LOCK_SECONDS:
                return True
            self._fails.pop(key, None)
        return False

    def fail(self, key: str) -> None:
        count, _ = self._fails.get(key, (0, 0.0))
        self._fails[key] = (count + 1, time.monotonic())

    def reset(self, key: str) -> None:
        self._fails.pop(key, None)


limiter = LoginLimiter()


def second_factor_kind(user) -> str:
    """What the user must type for a sensitive action: a TOTP code, or the account password while 2FA is off."""
    return "totp" if user.totp_enabled else "password"


def second_factor_error(user) -> str:
    return "invalid_totp" if user.totp_enabled else "invalid_credentials"


def verify_second_factor(user, code: str, *, scope: str, on_fail: Callable[[], None] | None = None) -> None:
    """The one check behind every "fresh 2FA" prompt (settings, backups, AI keys, SSH). Failures are counted per `scope` and
    lock after a few (429); a wrong code calls `on_fail` (audit) and raises 401. Returns when the code is right."""
    key = f"{scope}:{user.id}"
    if limiter.locked(key):
        raise HTTPException(429, "too_many_attempts")
    ok = (pyotp.TOTP(user.totp_secret).verify(code.strip(), valid_window=1) if user.totp_enabled
          else verify_password(user.password_hash, code))
    if not ok:
        limiter.fail(key)
        if on_fail:
            on_fail()
        raise HTTPException(401, second_factor_error(user))
    limiter.reset(key)
