"""What every route needs: a database session, the signed-in user, and the role check
(FR-SEC-3, REQUIREMENTS §2)."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import db
from app.api.errors import ApiError
from app.auth.tokens import TokenError, user_id_from
from app.config import Settings, get_settings
from app.models import Role, User

_bearer = HTTPBearer(auto_error=False)  # a missing token gets our error shape, not FastAPI's


def get_session() -> Iterator[Session]:
    """One session per request. Routes that change data commit it themselves; anything not
    committed is rolled back when the request ends."""
    with db.new_session() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def _unauthenticated(message: str) -> ApiError:
    return ApiError(401, "not_authenticated", message, headers={"WWW-Authenticate": "Bearer"})


def current_user(session: SessionDep, settings: SettingsDep,
                 credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> User:
    if credentials is None:
        raise _unauthenticated("Sign in first.")
    try:
        user_id = user_id_from(credentials.credentials, settings)
    except TokenError:
        raise _unauthenticated("Your session is not valid or has expired. Sign in again.") from None
    user = session.get(User, user_id)
    if user is None or not user.is_active:  # deactivated since the token was issued
        raise _unauthenticated("Your session is not valid or has expired. Sign in again.")
    return user


def require(*roles: Role):
    """A dependency that lets in only these roles: Depends(require(Role.LAB_SCIENTIST))."""
    def check(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role not in roles:
            raise ApiError(403, "forbidden", "Your role does not allow this.")
        return user
    return check


AnyUser = Annotated[User, Depends(current_user)]
LabScientist = Annotated[User, Depends(require(Role.LAB_SCIENTIST))]
# Patient data is for lab scientists and clinicians; admins manage the system without seeing it (Q9).
ClinicalUser = Annotated[User, Depends(require(Role.LAB_SCIENTIST, Role.CLINICIAN))]
Admin = Annotated[User, Depends(require(Role.ADMIN))]
