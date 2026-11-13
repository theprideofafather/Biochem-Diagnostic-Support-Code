"""The last-admin rule when two admins act at nearly the same time (Gemini review 19, R19-02).

These tests need committed rows seen by two separate sessions, so unlike the other database tests
they commit, and put everything back afterwards."""

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import AuditEntry, Role, User
from app.services import admin as admin_service
from app.services.admin import update_user
from app.services.users import create_user
from tests.conftest import SEED_USER

EMAILS = ("race-admin@example.org", "race-user@example.org")
FIXED = "race-fixed@example.org"


@pytest.fixture
def people(db_engine):
    """A second admin and a clinician, committed. The seed admin is restored afterwards."""
    with Session(db_engine) as s, s.begin():
        admin = create_user(s, EMAILS[0], "Race Admin", Role.ADMIN, "a long test password")
        user = create_user(s, EMAILS[1], "Race User", Role.CLINICIAN, "a long test password")
        ids = admin.id, user.id
    yield ids
    with Session(db_engine) as s, s.begin():
        s.execute(delete(AuditEntry).where(AuditEntry.user_id.in_(ids)))  # a sign-in a failed run let in
        s.execute(delete(User).where(User.id.in_(ids)))
        s.execute(update(User).where(User.email == SEED_USER).values(is_active=True, role=Role.ADMIN))


def test_a_role_read_before_another_change_cannot_remove_the_last_admin(db_engine, people):
    admin_id, user_id = people
    # As in a request: the route reads the user, then changes it, in one transaction.
    with Session(db_engine, expire_on_commit=False) as second:
        stale = second.get(User, user_id)  # read while the user is still a clinician
        assert stale.role is Role.CLINICIAN

        # Meanwhile, before the change is made, the user becomes the only active admin.
        with Session(db_engine) as first, first.begin():
            first.get(User, user_id).role = Role.ADMIN
            first.get(User, admin_id).is_active = False
            first.scalar(select(User).where(User.email == SEED_USER)).is_active = False

        with pytest.raises(ValueError, match="last active admin"):
            update_user(second, stale, None, None, False, None)
        second.rollback()

    with Session(db_engine) as check:
        assert check.scalars(select(User.id).where(User.role == Role.ADMIN, User.is_active)).all() == [user_id]



def test_a_sign_in_cannot_slip_in_between_the_check_and_the_email_change(db_engine, people, monkeypatch):
    # D-139: the email is changed only if the account is unused. A sign-in (an audit row naming the
    # user) arriving just after the check must wait for the change, not make a used account look
    # unused. The sign-in is tried at exactly that moment, from a second connection.
    _, user_id = people
    check = admin_service.has_activity
    slipped_in = []

    def check_then_sign_in(session, user):
        used = check(session, user)
        with Session(db_engine) as signing_in:
            signing_in.execute(text("SET LOCAL lock_timeout = '500ms'"))
            signing_in.add(AuditEntry(user_id=user_id, action="login", entity_type="users", entity_id=user_id))
            try:
                signing_in.commit()
                slipped_in.append(True)
            except OperationalError:  # it waited on the lock: the change goes first
                signing_in.rollback()
        return used

    monkeypatch.setattr(admin_service, "has_activity", check_then_sign_in)
    with Session(db_engine) as fixing, fixing.begin():
        update_user(fixing, fixing.get(User, user_id), None, None, None, None, FIXED)

    assert not slipped_in
    with Session(db_engine) as after:
        assert after.get(User, user_id).email == FIXED


@pytest.mark.parametrize(("second_types", "returns", "ends_as"), [
    ("race-b@example.org", FIXED, "race-b@example.org"),  # a change from the first admin's email
    (FIXED, None, FIXED),                                  # the same email: no change, not "already exists"
])
def test_an_email_corrected_by_two_admins_at_once_is_compared_as_it_is_now(db_engine, people, second_types,
                                                                           returns, ends_as):
    # R62-01: the second admin read the user before the first admin's correction was saved. The
    # email is compared, and returned for the audit entry's "from", only after the lock.
    _, user_id = people
    with Session(db_engine, expire_on_commit=False) as second:
        stale = second.get(User, user_id)  # still race-user@example.org
        with Session(db_engine) as first, first.begin():
            update_user(first, first.get(User, user_id), None, None, None, None, FIXED)

        assert update_user(second, stale, None, None, None, None, second_types) == returns
        second.commit()

    with Session(db_engine) as after:
        assert after.get(User, user_id).email == ends_as
