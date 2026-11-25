"""Creating, finding and signing in users (FR-SEC-1, D-055), and checking an email before a user is
given it (D-139)."""

from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Role, User

MIN_PASSWORD_LENGTH = 12
_hasher = PasswordHash.recommended()  # Argon2 (D-006)
# Checked when the email is unknown, so a wrong email takes as long as a wrong password and the
# timing doesn't reveal which emails have accounts.
_NOBODY_HASH = _hasher.hash("no account has this password")


def normalise_email(email: str) -> str:
    return email.strip().lower()


def find_user(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == normalise_email(email)))


def new_email(session: Session, email: str) -> str:
    """The email normalised, if it is an address and no user has it yet; else ValueError. Used when
    a user is added and when an unused account's email is corrected (D-139)."""
    email = normalise_email(email)
    if "@" not in email:
        raise ValueError(f"{email!r} is not an email address")
    if find_user(session, email) is not None:
        raise ValueError(f"A user with email {email} already exists")
    return email


def create_user(session: Session, email: str, full_name: str, role: Role, password: str) -> User:
    email = new_email(session, email)
    if not full_name.strip():
        raise ValueError("A full name is required")
    _check_password(password)
    user = User(email=email, full_name=full_name.strip(), role=role, password_hash=_hasher.hash(password))
    session.add(user)
    session.flush()
    return user


def _check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"The password must have at least {MIN_PASSWORD_LENGTH} characters")


def set_password(user: User, password: str) -> None:
    """A new password, e.g. set by an admin for a user who forgot theirs (D-056)."""
    _check_password(password)
    user.password_hash = _hasher.hash(password)


def password_matches(user: User, password: str) -> bool:
    return _hasher.verify(password, user.password_hash)


def authenticate(session: Session, email: str, password: str) -> User | None:
    """The user with this email and password, or None. Unknown email and wrong password both give
    None, so the caller shows one message for both. A deactivated user with the right password is
    returned, and the caller tells them the account is deactivated (D-162): only someone who knows
    the password learns that."""
    user = find_user(session, email)
    if user is None:
        _hasher.verify(password, _NOBODY_HASH)
        return None
    if not password_matches(user, password):
        return None
    return user
