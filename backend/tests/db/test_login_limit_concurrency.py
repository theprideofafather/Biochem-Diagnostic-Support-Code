"""Two sign-ins for one email at the same moment take turns (D-083). Otherwise both could read four
failures, both test a password, and the limit would let through more guesses than it says.

Uses two separate sessions, as two requests would; nothing is committed."""

from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.services.login_limit import take_turn


def _waits(session: Session, email: str) -> bool:
    """Whether taking a turn for this email has to wait for another session."""
    session.execute(text("SET LOCAL lock_timeout = '200ms'"))
    try:
        take_turn(session, email)
    except OperationalError:
        session.rollback()
        return True
    return False


def test_sign_ins_for_one_email_take_turns_and_other_emails_do_not_wait(db_engine):
    with Session(db_engine) as first, Session(db_engine) as second:
        take_turn(first, "clinician@example.org")

        assert _waits(second, "clinician@example.org")
        assert not _waits(second, "admin@example.org")

        first.rollback()  # the first request ends
        second.rollback()
        assert not _waits(second, "clinician@example.org")


def test_a_turn_ends_when_the_request_commits(db_engine):
    with Session(db_engine) as first, Session(db_engine) as second:
        take_turn(first, "clinician@example.org")
        first.commit()

        assert not _waits(second, "clinician@example.org")
