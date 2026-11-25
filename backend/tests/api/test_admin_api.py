"""Administration through the API (FR-ADM-1 to FR-ADM-5, D-056): users, versioned ranges and
thresholds, aliases and the audit log."""

import pytest
from sqlalchemy import select

from app.models import AuditEntry, Role, TestResult, User
from tests.api.conftest import HEADER, PASSWORD
from tests.conftest import SEED_USER

SOURCE = "Test source for an admin change"


@pytest.fixture
def as_admin(login):
    return login(Role.ADMIN)


def _active(client, headers, code):
    return client.get(f"/api/v1/reference-ranges?biomarker={code}", headers=headers).json()["items"]


def _range(code="K", sex="any", **limits):
    return {"biomarker_code": code, "sex": sex, "source": SOURCE} | limits


# --- users ----------------------------------------------------------------------------------------

def test_an_admin_creates_a_user_who_can_then_sign_in(client, as_admin, db):
    response = client.post("/api/v1/users", headers=as_admin, json={
        "email": "New.Scientist@example.org", "full_name": "New Scientist", "role": "lab_scientist",
        "password": "another long password"})

    assert response.status_code == 201, response.text
    assert (response.json()["email"], response.json()["is_active"]) == ("new.scientist@example.org", True)
    assert "password_hash" not in response.json()
    login = client.post("/api/v1/auth/login", json={"email": "new.scientist@example.org",
                                                    "password": "another long password"})
    assert login.status_code == 200
    assert db.scalar(select(AuditEntry.action).where(AuditEntry.entity_id == response.json()["id"],
                                                     AuditEntry.entity_type == "users")) == "create_user"


@pytest.mark.parametrize(("email", "password", "message"), [
    ("clinician@example.org", "another long password", "already exists"),
    ("someone@example.org", "short", "at least 12"),
    ("not-an-email", "another long password", "not an email"),
])
def test_a_user_with_bad_details_is_refused(client, as_admin, email, password, message):
    response = client.post("/api/v1/users", headers=as_admin, json={
        "email": email, "full_name": "X", "role": "clinician", "password": password})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "change_refused" and message in response.json()["error"]["message"]


def test_a_deactivated_user_can_no_longer_sign_in(client, as_admin, users):
    response = client.patch(f"/api/v1/users/{users[Role.CLINICIAN].id}", headers=as_admin, json={"is_active": False})

    assert response.json()["is_active"] is False
    login = client.post("/api/v1/auth/login", json={"email": "clinician@example.org", "password": PASSWORD})
    assert (login.status_code, login.json()["error"]["code"]) == (403, "account_deactivated")  # D-162


def test_a_password_reset_works_and_the_audit_log_never_holds_it(client, as_admin, users, db):
    target = users[Role.CLINICIAN]

    client.patch(f"/api/v1/users/{target.id}", headers=as_admin, json={"password": "a brand new password"})

    assert client.post("/api/v1/auth/login", json={"email": target.email, "password": "a brand new password"}
                       ).status_code == 200
    details = db.scalar(select(AuditEntry.details).where(AuditEntry.action == "update_user",
                                                         AuditEntry.entity_id == target.id))
    assert details == {"password": "changed"}


def test_the_last_active_admin_cannot_be_removed(client, as_admin, users, db):
    db.scalar(select(User).where(User.email == SEED_USER)).is_active = False  # the test database's other admin
    db.commit()  # kept when a refused request rolls back; the test's transaction still undoes it
    me = users[Role.ADMIN].id

    demote = client.patch(f"/api/v1/users/{me}", headers=as_admin, json={"role": "clinician"})
    deactivate = client.patch(f"/api/v1/users/{me}", headers=as_admin, json={"is_active": False})

    assert (demote.status_code, deactivate.status_code) == (422, 422)
    assert "last active admin" in demote.json()["error"]["message"]
    assert db.get(User, me).role is Role.ADMIN and db.get(User, me).is_active


def test_an_admin_may_step_down_while_another_admin_remains(client, as_admin, users):
    response = client.patch(f"/api/v1/users/{users[Role.ADMIN].id}", headers=as_admin, json={"role": "clinician"})

    assert response.json()["role"] == "clinician"


@pytest.mark.parametrize("path", ["/api/v1/users", "/api/v1/reference-ranges", "/api/v1/analysis-thresholds",
                                  "/api/v1/audit-log"])
@pytest.mark.parametrize("role", [Role.LAB_SCIENTIST, Role.CLINICIAN])
def test_only_admins_reach_the_admin_screens(client, login, path, role):
    assert client.get(path, headers=login(role)).status_code == 403


# --- reference ranges -----------------------------------------------------------------------------

def test_replacing_a_range_retires_the_old_one_and_stored_results_keep_theirs(client, as_admin, send, db):
    send(HEADER + "PT-0301,F,,50,2026-09-01 09:00,K,5.3,mmol/L,\n")  # high against 3.5–5.1
    stored = db.scalar(select(TestResult).where(TestResult.raw_value == "5.3"))
    old = _active(client, as_admin, "K")

    response = client.post("/api/v1/reference-ranges", headers=as_admin, json={
        "ranges": [_range(low="3.5", high="5.3", critical_low="2.5", critical_high="6.5")],
        "replaces": [r["id"] for r in old]})

    assert response.status_code == 201, response.text
    new = response.json()
    assert [(r["low"], r["high"], r["retired_at"]) for r in new] == [("3.5", "5.3", None)]
    assert [r["id"] for r in _active(client, as_admin, "K")] == [new[0]["id"]]
    retired = client.get("/api/v1/reference-ranges?biomarker=K&include_retired=true", headers=as_admin).json()
    assert any(r["id"] == old[0]["id"] and r["retired_at"] for r in retired["items"])
    db.refresh(stored)
    assert (stored.reference_range_id, stored.range_status) == (old[0]["id"], "high")  # D-002


def test_a_new_upload_is_checked_against_the_new_range(client, as_admin, send, db):
    old = _active(client, as_admin, "K")
    client.post("/api/v1/reference-ranges", headers=as_admin, json={
        "ranges": [_range(low="3.5", high="5.3", critical_low="2.5", critical_high="6.5")],
        "replaces": [r["id"] for r in old]})

    send(HEADER + "PT-0302,F,,50,2026-09-01 09:00,K,5.3,mmol/L,\n")

    assert db.scalar(select(TestResult.range_status).where(TestResult.raw_value == "5.3")) == "normal"


def test_a_range_overlapping_an_active_one_is_refused(client, as_admin):
    response = client.post("/api/v1/reference-ranges", headers=as_admin, json={
        "ranges": [_range(sex="M", low="3.6", high="5.0")]})

    assert response.status_code == 422 and "overlaps" in response.json()["error"]["message"]


def test_a_change_that_leaves_adults_without_a_range_is_refused_and_changes_nothing(client, as_admin):
    old = _active(client, as_admin, "NA")

    split_half = client.post("/api/v1/reference-ranges", headers=as_admin, json={
        "ranges": [_range("NA", "M", low="135", high="145")], "replaces": [r["id"] for r in old]})
    retire = client.post(f"/api/v1/reference-ranges/{old[0]['id']}/retire", headers=as_admin)

    assert split_half.status_code == 422 and "women from age 18 would have no NA range" in split_half.json()["error"]["message"]
    assert retire.status_code == 422
    assert [r["id"] for r in _active(client, as_admin, "NA")] == [old[0]["id"]]


def test_a_range_is_split_by_sex_in_one_change(client, as_admin):
    old = _active(client, as_admin, "NA")

    response = client.post("/api/v1/reference-ranges", headers=as_admin, json={
        "ranges": [_range("NA", "M", low="136", high="145"), _range("NA", "F", low="135", high="145")],
        "replaces": [r["id"] for r in old]})

    assert response.status_code == 201, response.text
    assert sorted(r["sex"] for r in _active(client, as_admin, "NA")) == ["F", "M"]


def test_a_range_keeps_its_limits_in_a_conventional_unit(client, as_admin, send, db):
    old = _active(client, as_admin, "TG")
    assert (old[0]["conventional_unit"], old[0]["conventional_high"]) == ("mg/dL", "150")  # from the seeds (D-075)

    response = client.post("/api/v1/reference-ranges", headers=as_admin, json={
        "ranges": [_range("TG", high="1.80", high_is_cutoff=True, critical_high="11.30", conventional_unit="mg/dl",
                          conventional_high="160", conventional_critical_high="1000")],
        "replaces": [r["id"] for r in old]})
    send(HEADER + "PT-0303,F,,50,2026-09-01 09:00,TG,159,mg/dL,\n")

    assert response.status_code == 201, response.text
    assert [(r["conventional_unit"], r["conventional_high"]) for r in response.json()] == [("mg/dL", "160")]
    assert db.scalar(select(TestResult.range_status).where(TestResult.raw_value == "159")) == "normal"


def test_replacing_a_range_without_its_conventional_limits_is_refused(client, as_admin):
    # Otherwise mg/dL lipids would quietly go back to being compared converted (Gemini review 31, R31-01).
    old = _active(client, as_admin, "TG")

    response = client.post("/api/v1/reference-ranges", headers=as_admin, json={
        "ranges": [_range("TG", "M", high="1.70", high_is_cutoff=True, critical_high="11.30"),
                   _range("TG", "F", high="1.70", high_is_cutoff=True, critical_high="11.30", conventional_unit="mg/dL",
                          conventional_high="150", conventional_critical_high="1000")],
        "replaces": [r["id"] for r in old]})

    assert response.status_code == 422
    assert "which also has limits in mg/dL. Give the limits in mg/dL too" in response.json()["error"]["message"]
    assert [r["id"] for r in _active(client, as_admin, "TG")] == [r["id"] for r in old]


@pytest.mark.parametrize(("change", "message"), [
    ({"ranges": [_range(low="5.1", high="3.5")]}, "low must be below high"),
    ({"ranges": [_range("TG", high="1.70", conventional_unit="mg/dL", conventional_high="15")]}, "not within 2%"),
    ({"ranges": [_range(low="3.5", high="5.1") | {"source": "  "}]}, "needs a source"),
    ({"ranges": [_range(low="3.55", high="5.1")]}, "decimal places"),  # K is printed to 1 place
    ({"ranges": [_range(high="99")]}, "plausible range"),
    ({"ranges": [_range("XYZ", low="1", high="2")]}, "unknown biomarker"),
    ({"ranges": [_range("NA", "M", age_min_years=18, age_max_years=50, low="135", high="145"),
                 _range("NA", "M", age_min_years=40, age_max_years=131, low="135", high="145")]}, "overlap"),
    ({"ranges": [], "replaces": []}, "Nothing to change"),
])
def test_a_bad_range_is_refused_with_the_reason(client, as_admin, change, message):
    response = client.post("/api/v1/reference-ranges", headers=as_admin, json=change)

    assert response.status_code == 422
    assert message in response.json()["error"]["message"]


def test_one_change_covers_one_biomarker(client, as_admin):
    na = _active(client, as_admin, "NA")

    response = client.post("/api/v1/reference-ranges", headers=as_admin, json={
        "ranges": [_range(low="3.5", high="5.1")], "replaces": [r["id"] for r in na]})

    assert response.status_code == 422 and "one biomarker" in response.json()["error"]["message"]


def test_replacing_a_missing_or_retired_range(client, as_admin):
    old = _active(client, as_admin, "K")
    client.post("/api/v1/reference-ranges", headers=as_admin, json={
        "ranges": [_range(low="3.5", high="5.2")], "replaces": [old[0]["id"]]})

    missing = client.post("/api/v1/reference-ranges", headers=as_admin, json={
        "ranges": [_range(low="3.5", high="5.0")], "replaces": [99_999_999]})
    retired = client.post("/api/v1/reference-ranges", headers=as_admin, json={
        "ranges": [_range(low="3.5", high="5.0")], "replaces": [old[0]["id"]]})

    assert missing.status_code == 404
    assert retired.status_code == 422 and "already retired" in retired.json()["error"]["message"]


# --- analysis thresholds --------------------------------------------------------------------------

K_THRESHOLDS = {"biomarker_code": "K", "delta_abs": "0.9", "delta_pct": "20", "delta_rule": "either",
                "delta_max_days": 14, "trend_slope_per_30_days": "0.25", "trend_window_n": 5, "trend_min_points": 3,
                "trend_min_span_days": 14, "trend_max_age_days": 730, "delta_source": SOURCE, "trend_source": SOURCE}


def test_new_thresholds_retire_the_old_ones(client, as_admin):
    old = client.get("/api/v1/analysis-thresholds?biomarker=K", headers=as_admin).json()["items"]

    response = client.post("/api/v1/analysis-thresholds", headers=as_admin, json=K_THRESHOLDS)

    assert response.status_code == 201, response.text
    active = client.get("/api/v1/analysis-thresholds?biomarker=K", headers=as_admin).json()["items"]
    assert [(t["id"], t["delta_abs"]) for t in active] == [(response.json()["id"], "0.9")]
    assert old[0]["id"] != response.json()["id"]


@pytest.mark.parametrize(("changes", "message"), [
    ({"biomarker_code": "GLU_R"}, "no delta or trend check"),
    ({"trend_min_points": 6}, "trend_min_points <= trend_window_n"),
    ({"delta_abs": "0"}, "above zero"),
    ({"delta_source": ""}, "needs a delta source"),
])
def test_bad_thresholds_are_refused(client, as_admin, changes, message):
    response = client.post("/api/v1/analysis-thresholds", headers=as_admin, json=K_THRESHOLDS | changes)

    assert response.status_code == 422 and message in response.json()["error"]["message"]


# --- aliases --------------------------------------------------------------------------------------

def _biomarker_id(client, headers, code):
    return next(b["id"] for b in client.get("/api/v1/biomarkers", headers=headers).json() if b["code"] == code)


def test_a_new_alias_lets_the_next_upload_through(client, as_admin, send, db):
    k = _biomarker_id(client, as_admin, "K")

    response = client.post(f"/api/v1/biomarkers/{k}/aliases", headers=as_admin, json={"alias": "  Serum   Kalium "})

    assert response.status_code == 201, response.text
    assert response.json()["alias"] == "serum kalium"
    assert "serum kalium" in [a["alias"] for a in client.get(f"/api/v1/biomarkers/{k}/aliases", headers=as_admin).json()]
    upload = send(HEADER + "PT-0303,F,,50,2026-09-01 09:00,Serum Kalium,4.2,mmol/L,\n").json()
    assert upload["accepted_count"] == 1


@pytest.mark.parametrize(("code", "body", "message"), [
    ("K", {"alias": "potassium"}, "already an alias"),
    ("K", {"alias": "Direct bilirubin"}, "both an alias and out of scope"),
    ("K", {"alias": "kalium", "measured_as": "urea_nitrogen"}, "no unit conversion"),
    ("K", {"alias": "   "}, "empty"),
])
def test_a_bad_alias_is_refused(client, as_admin, code, body, message):
    response = client.post(f"/api/v1/biomarkers/{_biomarker_id(client, as_admin, code)}/aliases",
                           headers=as_admin, json=body)

    assert response.status_code == 422 and message in response.json()["error"]["message"]


@pytest.mark.parametrize(("path", "body"), [
    ("/api/v1/users", {"email": "x@example.org", "full_name": "A\u0000B", "role": "clinician",
                       "password": "another long password"}),
    ("/api/v1/reference-ranges", {"ranges": [_range(low="3.5", high="5.1") | {"source": "a\u0000"}]}),
    ("/api/v1/analysis-thresholds", K_THRESHOLDS | {"trend_source": "a\u0000"}),
])
def test_a_nul_character_in_an_admin_form_is_a_bad_request(client, as_admin, path, body):
    # As for the clinical routes (Gemini review 18, R18-01).
    response = client.post(path, headers=as_admin, json=body)

    assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_request")


# --- audit log ------------------------------------------------------------------------------------

def test_the_audit_log_is_filtered_by_action_and_user(client, as_admin, login, users):
    client.get("/api/v1/flags", headers=login(Role.CLINICIAN))

    page = client.get(f"/api/v1/audit-log?action=view_flag_queue&user_id={users[Role.CLINICIAN].id}",
                      headers=as_admin).json()

    assert page["total"] >= 1
    assert {(e["action"], e["user_email"]) for e in page["items"]} == {("view_flag_queue", "clinician@example.org")}


def test_the_audit_log_is_filtered_by_date(client, as_admin):
    assert client.get("/api/v1/audit-log?to=2001-01-01", headers=as_admin).json()["total"] == 0
    assert client.get("/api/v1/audit-log?action=login", headers=as_admin).json()["total"] >= 1


def test_the_audit_log_refuses_from_after_to(client, as_admin):
    # Gemini review 19, R19-04.
    response = client.get("/api/v1/audit-log?from=2026-10-20&to=2026-10-01", headers=as_admin)

    assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_request")


# --- Gemini review 19 -----------------------------------------------------------------------------

@pytest.mark.parametrize(("path", "body"), [
    ("/api/v1/analysis-thresholds", K_THRESHOLDS | {"trend_max_age_days": 40000}),
    ("/api/v1/reference-ranges", {"ranges": [_range(sex="M", low="3.5", high="5.1", age_min_years=131,
                                                    age_max_years=40000)]}),
])
def test_a_number_too_large_for_the_database_is_refused(client, as_admin, path, body):
    # R19-01: these reached PostgreSQL and failed there with a server error.
    response = client.post(path, headers=as_admin, json=body)

    assert (response.status_code, response.json()["error"]["code"]) == (422, "change_refused")


def test_a_user_saved_at_the_same_moment_is_refused_not_a_server_error(client, as_admin, monkeypatch):
    # R19-03: two admins add the same email at once; both pass the "already exists" check, and the
    # database's unique key refuses the second. Simulated by skipping the check.
    from app.services import users as user_service
    monkeypatch.setattr(user_service, "find_user", lambda session, email: None)

    response = client.post("/api/v1/users", headers=as_admin, json={
        "email": "clinician@example.org", "full_name": "Twin", "role": "clinician", "password": "another long password"})

    assert (response.status_code, response.json()["error"]["code"]) == (422, "change_refused")
    assert "just saved by another change" in response.json()["error"]["message"]


def test_what_an_alias_measures_is_trimmed_like_the_seed_file(client, as_admin):
    # R19-03.
    k = _biomarker_id(client, as_admin, "K")

    response = client.post(f"/api/v1/biomarkers/{k}/aliases", headers=as_admin,
                           json={"alias": "kalium", "measured_as": " standard "})

    assert (response.status_code, response.json()["measured_as"]) == (201, "standard")


def test_a_field_sent_as_null_is_not_logged_as_changed(client, as_admin, users, db):
    # R19-04: {"password": null} changes nothing, so the log mustn't say it did.
    target = users[Role.CLINICIAN].id

    client.patch(f"/api/v1/users/{target}", headers=as_admin, json={"password": None, "full_name": "Renamed"})

    details = db.scalar(select(AuditEntry.details).where(AuditEntry.action == "update_user",
                                                         AuditEntry.entity_id == target))
    assert details == {"full_name": "Renamed"}


# --- correcting a mistyped email (D-139) ---------------------------------------------------------

def test_an_unused_accounts_email_is_corrected_and_logged_as_it_was_and_is(client, as_admin, users, db):
    target = users[Role.CLINICIAN]

    response = client.patch(f"/api/v1/users/{target.id}", headers=as_admin, json={"email": " Right@Example.org "})

    assert (response.status_code, response.json()["email"]) == (200, "right@example.org")
    details = db.scalar(select(AuditEntry.details).where(AuditEntry.action == "update_user",
                                                         AuditEntry.entity_id == target.id))
    assert details == {"email": {"from": "clinician@example.org", "to": "right@example.org"}}
    signed_in = client.post("/api/v1/auth/login", json={"email": "right@example.org", "password": PASSWORD})
    old = client.post("/api/v1/auth/login", json={"email": "clinician@example.org", "password": PASSWORD})
    assert (signed_in.status_code, old.status_code) == (200, 401)


def test_a_used_accounts_email_cannot_be_changed(client, as_admin, login, users, db):
    login(Role.CLINICIAN)  # signing in is audited, so the account now has history
    target = users[Role.CLINICIAN]

    response = client.patch(f"/api/v1/users/{target.id}", headers=as_admin,
                            json={"email": "someone-else@example.org", "full_name": "Renamed"})

    assert response.status_code == 422 and "already been used" in response.json()["error"]["message"]
    db.expire_all()
    assert (db.get(User, target.id).email, db.get(User, target.id).full_name) == ("clinician@example.org",
                                                                                  "Test clinician")


@pytest.mark.parametrize(("email", "message"), [("lab_scientist@example.org", "already exists"),
                                                ("not-an-email", "not an email")])
def test_a_corrected_email_is_checked_like_a_new_one(client, as_admin, users, email, message):
    response = client.patch(f"/api/v1/users/{users[Role.CLINICIAN].id}", headers=as_admin, json={"email": email})

    assert response.status_code == 422 and message in response.json()["error"]["message"]


def test_the_same_email_in_other_capitals_is_no_change(client, as_admin, login, users, db):
    login(Role.CLINICIAN)  # even a used account: nothing is changing, so nothing is refused
    target = users[Role.CLINICIAN].id

    response = client.patch(f"/api/v1/users/{target}", headers=as_admin,
                            json={"email": "Clinician@Example.org", "full_name": "Renamed"})

    assert response.status_code == 200
    details = db.scalar(select(AuditEntry.details).where(AuditEntry.action == "update_user",
                                                         AuditEntry.entity_id == target))
    assert details == {"full_name": "Renamed"}


def test_every_column_that_points_at_a_user_counts_as_use():
    # If a table gains a column naming a user, this list grows by itself; the test shows which.
    from app.services.admin import _user_columns

    assert sorted(f"{c.table.name}.{c.name}" for c in _user_columns()) == [
        "ai_conversations.started_by", "analysis_thresholds.created_by", "audit_log.user_id", "flags.reviewed_by", "insights.reviewed_by",
        "quarantined_records.resolved_by", "reference_ranges.created_by", "uploads.uploaded_by"]


def test_the_biomarker_list_says_which_tests_are_coded(client, as_admin):
    # D-145: the thresholds screen leaves coded tests out, as the API refuses thresholds for them.
    listed = {b["code"]: b["coded"] for b in client.get("/api/v1/biomarkers", headers=as_admin).json()}

    assert {code for code, coded in listed.items() if coded} == {"XPERT", "AFB"}
