"""A limit on guessing passwords (NFR-6, D-083). After a few failed sign-ins for one email, that
email is refused for a while, even with the right password.

The limit is by email, whether or not an account has it, so being refused says nothing about
which emails have accounts. It ends by itself: once the oldest of the counted failures is older
than the window, one more try is allowed. So no one has to unlock an account, and someone who
guesses can hold a real user out for at most one window at a time. An admin who sets a new
password for the user also clears the count.
"""

import math
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy import text as sql
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import LoginFailure


def take_turn(session: Session, email: str) -> None:
    """Sign-ins for one email take turns until the transaction ends, so two at once can't both
    read the count before either adds to it. Other emails are not held up."""
    session.execute(sql("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"login:{email}"})


def seconds_to_wait(session: Session, email: str, settings: Settings) -> int:
    """0 if this email may try now; otherwise how long until it may, in whole seconds."""
    window = timedelta(minutes=settings.login_window_minutes)
    recent = (select(LoginFailure.at).where(LoginFailure.email == email, LoginFailure.at > func.now() - window)
              .order_by(LoginFailure.at.desc()).limit(settings.login_max_failures).subquery())
    count, oldest, now = session.execute(
        select(func.count(), func.min(recent.c.at), func.now()).select_from(recent)).one()
    if count < settings.login_max_failures:
        return 0
    return max(1, math.ceil((oldest + window - now).total_seconds()))


def record_failure(session: Session, email: str, settings: Settings) -> None:
    """Count one failed sign-in, and forget failures older than the window, for every email, so
    the table holds only what the limit still needs."""
    window = timedelta(minutes=settings.login_window_minutes)
    session.execute(delete(LoginFailure).where(LoginFailure.at <= func.now() - window))
    session.add(LoginFailure(email=email))
    session.flush()


def clear(session: Session, email: str) -> None:
    """Forget this email's failures: it signed in, or an admin set a new password."""
    session.execute(delete(LoginFailure).where(LoginFailure.email == email))
