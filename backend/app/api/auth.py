"""Signing in (FR-SEC-1, FR-SEC-2). One message for a wrong email or password (WIREFRAMES §1), a
deactivated account told so once the password is right (D-162), and a limit on failed logins for
one email (D-083)."""

import logging

from fastapi import APIRouter

from app.api.deps import AnyUser, SessionDep, SettingsDep
from app.api.errors import ApiError
from app.auth import tokens
from app.schemas.auth import LoginRequest, TokenOut, UserOut
from app.services import audit, login_limit
from app.services.users import authenticate, normalise_email

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


def _minutes(seconds: int) -> str:
    minutes = -(-seconds // 60)
    return "1 minute" if minutes == 1 else f"{minutes} minutes"


@router.post("/login")
def login(body: LoginRequest, session: SessionDep, settings: SettingsDep) -> TokenOut:
    email = normalise_email(body.email)
    login_limit.take_turn(session, email)
    # Checked before the password, so a guess made while refused is never tested.
    wait = login_limit.seconds_to_wait(session, email, settings)
    if wait:
        log.warning("Sign-in refused for %r: too many failed sign-ins", email)
        raise ApiError(429, "too_many_attempts", f"Too many failed sign-ins for this email. Try again in "
                                                 f"{_minutes(wait)}.", headers={"Retry-After": str(wait)})
    user = authenticate(session, email, body.password)
    if user is None:
        login_limit.record_failure(session, email, settings)
        session.commit()
        log.warning("Failed sign-in for %r", email)  # the password is never logged
        raise ApiError(401, "login_failed", "Email or password is incorrect.")
    if not user.is_active:
        # The password was right, so only the account's owner sees this (D-162).
        log.warning("Sign-in refused for %r: account deactivated", email)
        raise ApiError(403, "account_deactivated",
                       "This account has been deactivated. Contact your administrator.")
    login_limit.clear(session, email)
    token, expires = tokens.issue(user.id, settings)
    audit.record(session, user, "login", "users", user.id)
    session.commit()
    return TokenOut(access_token=token, expires_at=expires, user=UserOut.model_validate(user))


@router.get("/me")
def me(user: AnyUser) -> UserOut:
    return UserOut.model_validate(user)
