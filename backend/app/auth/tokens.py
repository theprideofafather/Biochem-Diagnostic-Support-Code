"""Login tokens (FR-SEC-2, D-055): short-lived JWTs signed with HS256 and a secret from .env.

A token says only who the user is and when it expires. The role and the active flag are read from
the database on every request, so deactivating a user or changing their role takes effect at once,
not when the token runs out.
"""

from datetime import UTC, datetime, timedelta

import jwt

from app.config import Settings

ALGORITHM = "HS256"
MIN_SECRET_LENGTH = 32  # characters; a short secret could be guessed offline from one token


class TokenError(ValueError):
    """The token is missing, malformed, wrongly signed or expired."""


def secret_ok(settings: Settings) -> bool:
    """Whether tokens can be signed at all: the health check reports a missing or short secret, so a
    hosted copy set up without one fails its health check instead of going live unable to sign
    anyone in (D-103)."""
    return len(settings.jwt_secret) >= MIN_SECRET_LENGTH


def _secret(settings: Settings) -> str:
    if not secret_ok(settings):
        raise RuntimeError(f"JWT_SECRET must be set in .env, at least {MIN_SECRET_LENGTH} characters (see .env.example)")
    return settings.jwt_secret


def issue(user_id: int, settings: Settings, now: datetime | None = None) -> tuple[str, datetime]:
    """A signed token for this user, and when it expires."""
    now = now or datetime.now(UTC)
    expires = now + timedelta(minutes=settings.jwt_lifetime_minutes)
    token = jwt.encode({"sub": str(user_id), "iat": now, "exp": expires}, _secret(settings), algorithm=ALGORITHM)
    return token, expires


def user_id_from(token: str, settings: Settings) -> int:
    """The user id a valid token was issued to, or TokenError. Only HS256 is accepted, so a token
    claiming "alg": "none" or another algorithm is refused."""
    try:
        claims = jwt.decode(token, _secret(settings), algorithms=[ALGORITHM], options={"require": ["sub", "exp", "iat"]})
        return int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as error:
        raise TokenError(str(error)) from None
