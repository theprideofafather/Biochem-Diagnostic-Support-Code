"""What admins change at runtime: reference ranges, analysis thresholds, aliases and users
(FR-ADM-1 to FR-ADM-3, D-056). Every change passes the same checks as the seed files, and
ranges and thresholds are versioned, never edited in place (D-002): the old row is retired and a
new one added, so existing flags keep pointing at the values they used.

Each function raises ValueError with a reason the admin can act on; the caller rolls back.
"""

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.ingestion.reference_data import normalise_name
from app.models import AnalysisThreshold, Biomarker, BiomarkerAlias, ReferenceRange, Role, User
from app.models.base import Base
from app.services import login_limit
from app.services.analysis_settings import check_threshold_row
from app.services.reference import (
    _overlap,
    add_range,
    adult_gaps,
    check_range_row,
    load_reference_data_from_db,
)
from app.services.users import new_email, normalise_email, set_password


class NotFound(LookupError):
    pass


def replace_ranges(session: Session, rows: list[dict[str, str]], replaces: list[int], user: User) -> list[ReferenceRange]:
    """Add these ranges for one biomarker and retire the active ones they replace, as one change.

    Afterwards no two active ranges may overlap, and every adult of each sex must still have a
    range: a change can't leave a group of patients with no range by mistake. Splitting a range
    for both sexes into one for men and one for women is therefore a single change with two rows.
    Results already stored keep their status and the range they were compared with (D-002)."""
    if not rows and not replaces:
        raise ValueError("Nothing to change.")
    ref = load_reference_data_from_db(session)
    seeds = [check_range_row(row, ref, f"Range {number}") for number, row in enumerate(rows, start=1)]
    old = [session.get(ReferenceRange, range_id) for range_id in dict.fromkeys(replaces)]
    if None in old:
        raise NotFound("A range to replace does not exist.")
    codes = {s.biomarker_code for s in seeds} | {_code(session, r.biomarker_id) for r in old}
    if len(codes) != 1:
        raise ValueError("One change covers one biomarker.")
    # The biomarker row is locked, so two admins changing its ranges at once take turns and the
    # second sees the first's change when it checks for overlaps and gaps.
    biomarker = session.scalar(select(Biomarker).where(Biomarker.code == codes.pop()).with_for_update())
    for r in old:
        session.refresh(r)  # as it is now that the lock is held
        if r.retired_at is not None:
            raise ValueError(f"Range {r.id} was already retired.")
    for i, a in enumerate(seeds):
        for b in seeds[i + 1:]:
            if _overlap(a.sex, a.key[2:], b.sex, b.key[2:]):
                raise ValueError(f"The new ranges {a.describe()} and {b.describe()} overlap.")
    # A replacement left without the old range's limits in a conventional unit would quietly go back
    # to comparing mg/dL lipids converted, so it is refused (D-075; Gemini review 31, R31-01).
    for seed in seeds:
        for r in old:
            if r.conventional_unit and seed.conventional is None and _overlap(
                    r.sex, (r.age_min_years, r.age_max_years), seed.sex, seed.key[2:]):
                raise ValueError(f"{seed.describe()} replaces range {r.id}, which also has limits in "
                                 f"{r.conventional_unit}. Give the limits in {r.conventional_unit} too.")

    for r in old:
        r.retired_at = func.now()
    session.flush()
    added = [add_range(session, seed, biomarker.id, user) for seed in seeds]  # refuses any overlap left
    active = session.scalars(select(ReferenceRange).where(ReferenceRange.biomarker_id == biomarker.id,
                                                          ReferenceRange.retired_at.is_(None))).all()
    gaps = adult_gaps([(r.sex, r.age_min_years, r.age_max_years) for r in active])
    if gaps:
        raise ValueError("After this change, " + "; ".join(
            f"{'men' if sex == 'M' else 'women'} from age {start} would have no {biomarker.code} range"
            for sex, start in gaps) + ". Add the ranges that cover them in the same change.")
    return added


def _code(session: Session, biomarker_id: int) -> str:
    return session.scalar(select(Biomarker.code).where(Biomarker.id == biomarker_id))


def add_thresholds(session: Session, row: dict[str, str], user: User) -> tuple[AnalysisThreshold, AnalysisThreshold | None]:
    """Add a biomarker's delta and trend settings, retiring the active ones (every biomarker but
    random glucose always has exactly one active row). Returns the new row and the one it retired."""
    seed = check_threshold_row(row, load_reference_data_from_db(session), "Thresholds")
    # Locked as for ranges; the database also allows only one active row per biomarker.
    biomarker_id = session.scalar(select(Biomarker.id).where(Biomarker.code == seed.biomarker_code).with_for_update())
    old = session.scalar(select(AnalysisThreshold).where(AnalysisThreshold.biomarker_id == biomarker_id,
                                                         AnalysisThreshold.retired_at.is_(None)))
    if old is not None:
        old.retired_at = func.now()
        session.flush()
    new = AnalysisThreshold(
        biomarker_id=biomarker_id, delta_abs=seed.delta_abs, delta_pct=seed.delta_pct, delta_rule=seed.delta_rule,
        delta_max_days=seed.delta_max_days, trend_slope_per_30_days=seed.trend_slope_per_30_days,
        trend_window_n=seed.trend_window_n, trend_min_points=seed.trend_min_points,
        trend_min_span_days=seed.trend_min_span_days, trend_max_age_days=seed.trend_max_age_days,
        delta_source=seed.delta_source, trend_source=seed.trend_source, created_by=user.id)
    session.add(new)
    session.flush()
    return new, old


def add_alias(session: Session, biomarker: Biomarker, alias: str, measured_as: str) -> BiomarkerAlias:
    """Add a name a lab uses for this biomarker (FR-ADM-3). Matching stays exact (FR-NRM-1), so the
    alias is stored as the normaliser will look it up. Records already set aside are not re-read:
    they are rejected and the file uploaded again (Q11)."""
    name, measured_as = normalise_name(alias), measured_as.strip()  # as the seed file's cells are (R19-03)
    if not name or not measured_as:
        raise ValueError("The alias and what it measures can't be empty.")
    existing = session.scalar(select(BiomarkerAlias).where(BiomarkerAlias.alias == name))
    if existing is not None:
        raise ValueError(f"{name!r} is already an alias of {_code(session, existing.biomarker_id)}.")
    row = BiomarkerAlias(biomarker_id=biomarker.id, alias=name, measured_as=measured_as)
    session.add(row)
    session.flush()
    # The reference data is rebuilt and cross-checked exactly as the seed files are: an alias that
    # is also an out-of-scope name, or one with no accepted unit, is refused with the reason.
    load_reference_data_from_db(session)
    return row


def _user_columns():
    """Every column that points at a user, read from the models, so a table added later is never
    missed: who uploaded, reviewed, resolved or created a record, and who did each audited action."""
    return [fk.parent for table in Base.metadata.tables.values() for fk in table.foreign_keys
            if fk.column.table.name == User.__tablename__]


def has_activity(session: Session, user: User) -> bool:
    """Whether anything in the system was done by this user. Signing in is audited, so an account
    that has never signed in and done nothing has no rows at all (D-139)."""
    return any(session.scalar(select(exists().where(column == user.id))) for column in _user_columns())


def update_user(session: Session, target: User, full_name: str | None, role: Role | None,
                is_active: bool | None, password: str | None, email: str | None = None) -> str | None:
    """Change a user's name, role, active flag, password or email (FR-ADM-1). Users are never deleted.
    The last active admin can't be demoted or deactivated, or nobody could manage the system.
    The email can be corrected only while the account is unused (D-139): once it has history, a new
    address would hand that history to someone else, so the admin deactivates it and adds a new user.
    Returns the email as it was, if it was changed, read under the lock for the audit entry (R62-01)."""
    if full_name is not None and not full_name.strip():
        raise ValueError("A full name is required.")
    if role is not None or is_active is not None:
        # Before anything is read or changed: lock this user and every active admin, in id order
        # so two such changes can't deadlock, and re-read them as they are now. A role read before
        # the lock could be stale, e.g. this user made the only admin a moment ago (Gemini review
        # 19, R19-02).
        session.scalars(select(User).where((User.id == target.id) | ((User.role == Role.ADMIN) & User.is_active))
                        .order_by(User.id).with_for_update().execution_options(populate_existing=True)).all()
        losing_admin = target.role is Role.ADMIN and target.is_active and (
            (role is not None and role is not Role.ADMIN) or is_active is False)
        other_admins = session.scalars(select(User.id).where(User.role == Role.ADMIN, User.is_active,
                                                             User.id != target.id)).all()
        if losing_admin and not other_admins:
            raise ValueError("This is the last active admin; make another user an admin first.")
    previous_email = None
    if email is not None:
        # Lock the user first: a sign-in or upload by this user waits until the change is saved, so
        # none can slip in between the check and the change. The email is compared only after the
        # lock, as it is now: another admin may have just corrected it (R62-01).
        session.scalars(select(User).where(User.id == target.id).with_for_update()
                        .execution_options(populate_existing=True)).one()
        if normalise_email(email) == target.email:
            email = None  # unchanged, so nothing to check
        else:
            if has_activity(session, target):
                raise ValueError("This account has already been used, so its email can't be changed. "
                                 "Deactivate it and add a new user with the right email.")
            email = new_email(session, email)
    if full_name is not None:
        target.full_name = full_name.strip()
    if email is not None:
        previous_email, target.email = target.email, email
        login_limit.clear(session, email)  # tries before the fix mustn't keep the user out (D-083)
    if role is not None:
        target.role = role
    if is_active is not None:
        target.is_active = is_active
    if password is not None:
        set_password(target, password)
        login_limit.clear(session, target.email)  # the user may sign in with it at once (D-083)
    session.flush()
    return previous_email
