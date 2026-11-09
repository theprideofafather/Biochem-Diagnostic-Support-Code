"""Administration (FR-ADM-1 to FR-ADM-5): users, reference ranges, analysis thresholds, aliases and
the audit log. Admins only; none of it shows patient data (REQUIREMENTS §2, Q9). Every change is
written to the audit log (FR-SEC-4)."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import Admin, SessionDep, SettingsDep
from app.api.errors import ApiError
from app.api.pagination import PageDep, count
from app.models import AnalysisThreshold, AuditEntry, Biomarker, BiomarkerAlias, ReferenceRange, User
from app.schemas.admin import (
    AliasIn,
    AliasOut,
    AuditOut,
    RangeAdminOut,
    RangeChange,
    ThresholdIn,
    ThresholdOut,
    UserAdminOut,
    UserCreate,
    UserUpdate,
)
from app.schemas.common import Page, Text
from app.services import admin, audit
from app.services.admin import NotFound
from app.services.clinical import day_window
from app.services.users import create_user

router = APIRouter(tags=["admin"])


def _refused(session, error: Exception) -> ApiError:
    """Nothing of a refused change is kept; the admin sees why."""
    session.rollback()
    if isinstance(error, NotFound):
        return ApiError(404, "not_found", str(error))
    if isinstance(error, IntegrityError):
        # The checks passed, but another admin saved the same email or alias a moment earlier and
        # the database's unique key refused this one (Gemini review 19, R19-03).
        return ApiError(422, "change_refused", "The same record was just saved by another change. Nothing was "
                                               "saved; reload and try again.")
    return ApiError(422, "change_refused", str(error))


# --- users ----------------------------------------------------------------------------------------

@router.get("/users")
def list_users(user: Admin, session: SessionDep, page: PageDep) -> Page[UserAdminOut]:
    query = select(User).order_by(User.email)
    rows = session.scalars(query.limit(page.limit).offset(page.offset)).all()
    return Page(items=[UserAdminOut.model_validate(r) for r in rows], total=count(session, query), **page.model_dump())


@router.post("/users", status_code=201)
def add_user(body: UserCreate, user: Admin, session: SessionDep) -> UserAdminOut:
    try:
        created = create_user(session, body.email, body.full_name, body.role, body.password)
    except (ValueError, IntegrityError) as error:
        raise _refused(session, error) from None
    audit.record(session, user, "create_user", "users", created.id, {"email": created.email, "role": created.role.value})
    session.commit()
    session.refresh(created)
    return UserAdminOut.model_validate(created)


@router.patch("/users/{user_id}")
def change_user(user_id: int, body: UserUpdate, user: Admin, session: SessionDep) -> UserAdminOut:
    target = session.get(User, user_id)
    if target is None:
        raise ApiError(404, "not_found", f"There is no user {user_id}.")
    try:
        previous_email = admin.update_user(session, target, body.full_name, body.role, body.is_active,
                                           body.password, body.email)
    except (ValueError, IntegrityError) as error:
        raise _refused(session, error) from None
    # What changed, never the password itself; a field sent as null changes nothing (R19-04).
    changes = body.model_dump(exclude_unset=True, exclude_none=True, mode="json")
    if "password" in changes:
        changes["password"] = "changed"
    # A corrected email is logged as it was and as it is now, so the log shows the mistake and the
    # fix. "As it was" is read under the lock, so a correction just saved by another admin is the
    # "from" here (R62-01).
    changes.pop("email", None)
    if previous_email is not None:
        changes["email"] = {"from": previous_email, "to": target.email}
    audit.record(session, user, "update_user", "users", user_id, changes)
    session.commit()
    session.refresh(target)
    return UserAdminOut.model_validate(target)


# --- reference ranges -----------------------------------------------------------------------------

def _range_out(r: ReferenceRange, code: str) -> RangeAdminOut:
    return RangeAdminOut(id=r.id, biomarker_code=code, sex=r.sex, age_min_years=r.age_min_years,
                         age_max_years=r.age_max_years, low=r.low, high=r.high, high_is_cutoff=r.high_is_cutoff,
                         critical_low=r.critical_low, critical_high=r.critical_high,
                         conventional_unit=r.conventional_unit, conventional_low=r.conventional_low,
                         conventional_high=r.conventional_high, conventional_critical_low=r.conventional_critical_low,
                         conventional_critical_high=r.conventional_critical_high, source=r.source,
                         valid_from=r.valid_from, retired_at=r.retired_at, created_by=r.created_by)


@router.get("/reference-ranges")
def list_ranges(user: Admin, session: SessionDep, page: PageDep,
                biomarker: Annotated[Text | None, Query(max_length=20)] = None,
                include_retired: bool = False) -> Page[RangeAdminOut]:
    query = select(ReferenceRange, Biomarker.code).join(Biomarker, ReferenceRange.biomarker_id == Biomarker.id)
    if biomarker:
        query = query.where(Biomarker.code == biomarker)
    if not include_retired:
        query = query.where(ReferenceRange.retired_at.is_(None))
    query = query.order_by(Biomarker.display_order, ReferenceRange.sex, ReferenceRange.age_min_years,
                           ReferenceRange.valid_from.desc())
    rows = session.execute(query.limit(page.limit).offset(page.offset)).all()
    return Page(items=[_range_out(r, code) for r, code in rows], total=count(session, query), **page.model_dump())


def _change_ranges(session, user: User, rows: list[dict[str, str]], replaces: list[int], action: str,
                   entity_id: int | None) -> list[ReferenceRange]:
    try:
        added = admin.replace_ranges(session, rows, replaces, user)
    except (ValueError, NotFound, IntegrityError) as error:
        raise _refused(session, error) from None
    audit.record(session, user, action, "reference_ranges", entity_id,
                 {"added": [r.id for r in added], "retired": replaces})
    session.commit()
    return added


@router.post("/reference-ranges", status_code=201)
def add_ranges(body: RangeChange, user: Admin, session: SessionDep) -> list[RangeAdminOut]:
    """Add ranges and retire the ones they replace, as one change. A change is refused if it would
    leave two active ranges overlapping, or any adult of either sex with no range."""
    added = _change_ranges(session, user, [r.as_row() for r in body.ranges], body.replaces, "add_ranges",
                           None)
    for r in added:
        session.refresh(r)
    return [_range_out(r, body.ranges[0].biomarker_code) for r in added]


@router.post("/reference-ranges/{range_id}/retire")
def retire_range(range_id: int, user: Admin, session: SessionDep) -> RangeAdminOut:
    """Retire a range on its own. Allowed only if every adult still has another range; to change
    a range, add the new one with `replaces` instead."""
    _change_ranges(session, user, [], [range_id], "retire_range", range_id)
    r = session.get(ReferenceRange, range_id)
    session.refresh(r)
    return _range_out(r, session.scalar(select(Biomarker.code).where(Biomarker.id == r.biomarker_id)))


# --- analysis thresholds --------------------------------------------------------------------------

def _threshold_out(t: AnalysisThreshold, code: str) -> ThresholdOut:
    return ThresholdOut(
        id=t.id, biomarker_code=code, delta_abs=t.delta_abs, delta_pct=t.delta_pct, delta_rule=t.delta_rule,
        delta_max_days=t.delta_max_days, trend_slope_per_30_days=t.trend_slope_per_30_days,
        trend_window_n=t.trend_window_n, trend_min_points=t.trend_min_points, trend_min_span_days=t.trend_min_span_days,
        trend_max_age_days=t.trend_max_age_days, delta_source=t.delta_source, trend_source=t.trend_source,
        valid_from=t.valid_from, retired_at=t.retired_at, created_by=t.created_by)


@router.get("/analysis-thresholds")
def list_thresholds(user: Admin, session: SessionDep, page: PageDep,
                    biomarker: Annotated[Text | None, Query(max_length=20)] = None,
                    include_retired: bool = False) -> Page[ThresholdOut]:
    query = select(AnalysisThreshold, Biomarker.code).join(Biomarker, AnalysisThreshold.biomarker_id == Biomarker.id)
    if biomarker:
        query = query.where(Biomarker.code == biomarker)
    if not include_retired:
        query = query.where(AnalysisThreshold.retired_at.is_(None))
    query = query.order_by(Biomarker.display_order, AnalysisThreshold.valid_from.desc())
    rows = session.execute(query.limit(page.limit).offset(page.offset)).all()
    return Page(items=[_threshold_out(t, code) for t, code in rows], total=count(session, query), **page.model_dump())


@router.post("/analysis-thresholds", status_code=201)
def add_thresholds(body: ThresholdIn, user: Admin, session: SessionDep) -> ThresholdOut:
    """New delta and trend settings for one biomarker; its active settings are retired. Flags
    already raised keep pointing at the settings they used. There is no separate retire: every
    biomarker but random glucose always has one active row."""
    try:
        new, old = admin.add_thresholds(session, body.as_row(), user)
    except (ValueError, IntegrityError) as error:
        raise _refused(session, error) from None
    audit.record(session, user, "add_thresholds", "analysis_thresholds", new.id,
                 {"biomarker": body.biomarker_code, "retired": old and old.id})
    session.commit()
    session.refresh(new)
    return _threshold_out(new, body.biomarker_code)


# --- aliases --------------------------------------------------------------------------------------

def _biomarker(session, biomarker_id: int) -> Biomarker:
    biomarker = session.get(Biomarker, biomarker_id)
    if biomarker is None:
        raise ApiError(404, "not_found", f"There is no biomarker {biomarker_id}.")
    return biomarker


@router.get("/biomarkers/{biomarker_id}/aliases")
def list_aliases(biomarker_id: int, user: Admin, session: SessionDep) -> list[AliasOut]:
    _biomarker(session, biomarker_id)
    return [AliasOut.model_validate(a) for a in session.scalars(
        select(BiomarkerAlias).where(BiomarkerAlias.biomarker_id == biomarker_id).order_by(BiomarkerAlias.alias))]


@router.post("/biomarkers/{biomarker_id}/aliases", status_code=201)
def add_alias(biomarker_id: int, body: AliasIn, user: Admin, session: SessionDep) -> AliasOut:
    biomarker = _biomarker(session, biomarker_id)
    try:
        alias = admin.add_alias(session, biomarker, body.alias, body.measured_as)
    except (ValueError, IntegrityError) as error:
        raise _refused(session, error) from None
    audit.record(session, user, "add_alias", "biomarker_aliases", alias.id,
                 {"biomarker": biomarker.code, "alias": alias.alias, "measured_as": alias.measured_as})
    session.commit()
    return AliasOut.model_validate(alias)


# --- audit log ------------------------------------------------------------------------------------

@router.get("/audit-log")
def audit_log(user: Admin, session: SessionDep, settings: SettingsDep, page: PageDep,
              user_id: int | None = None, action: Annotated[Text | None, Query(max_length=50)] = None,
              start: Annotated[date | None, Query(alias="from")] = None,
              end: Annotated[date | None, Query(alias="to")] = None) -> Page[AuditOut]:
    """The audit log, newest first, filtered by user, action and dates in the lab's time zone
    (FR-ADM-5). Where a record belongs to a patient, the entry names the patient's anonymised
    reference, never results (D-056). Reading it is not itself logged: it holds no patient data."""
    if start and end and start > end:  # as for the chart (Gemini review 19, R19-04)
        raise ApiError(422, "invalid_request", "'from' is after 'to'.")
    query = select(AuditEntry, User.email).join(User, AuditEntry.user_id == User.id)
    if user_id is not None:
        query = query.where(AuditEntry.user_id == user_id)
    if action:
        query = query.where(AuditEntry.action == action)
    query = query.where(*day_window(AuditEntry.at, start, end, settings.lab_timezone))
    query = query.order_by(AuditEntry.at.desc(), AuditEntry.id.desc())
    rows = session.execute(query.limit(page.limit).offset(page.offset)).all()
    refs = audit.patient_refs(session, (e for e, _ in rows))
    return Page(items=[AuditOut(id=e.id, at=e.at, user_id=e.user_id, user_email=email, action=e.action,
                                entity_type=e.entity_type, entity_id=e.entity_id,
                                patient_ref=refs.get((e.entity_type, e.entity_id)), details=e.details)
                       for e, email in rows], total=count(session, query), **page.model_dump())
