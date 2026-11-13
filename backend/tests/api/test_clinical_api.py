"""The clinical screens' endpoints: flag queue, patients, summary, chart series, report detail and
acknowledgements (FR-DSH-1 to FR-DSH-8)."""

import pytest
from sqlalchemy import func, select, update

from app.models import AuditEntry, Biomarker, InsightRule, Patient, ReferenceRange, Role, Sex
from tests.api.conftest import HEADER

# PT-0201, a woman: ALT and AST high in September (hepatocellular comment D1), then in October
# potassium critical high and ALT back to normal. PT-0202 has one normal potassium.
FILE = HEADER + (
    "PT-0201,F,,54,2026-09-01 09:00,ALT,88,U/L,7-56\n"
    "PT-0201,F,,54,2026-09-01 09:00,AST,70,U/L,8-48\n"
    "PT-0201,F,,54,2026-09-01 09:00,K,4.0,mmol/L,3.5-5.1\n"
    "PT-0201,F,,54,2026-10-01 09:00,ALT,30,U/L,7-56\n"
    "PT-0201,F,,54,2026-10-01 09:00,K,6.9,mmol/L,3.5-5.1\n"
    "PT-0202,M,,40,2026-10-02 10:00,K,4.5,mmol/L,3.5-5.1\n"
)


@pytest.fixture
def stored(send):
    response = send(FILE)
    assert response.status_code == 201 and response.json()["accepted_count"] == 6, response.text


@pytest.fixture
def as_clinician(login):
    return login(Role.CLINICIAN)


def _patient_id(client, headers, ref="PT-0201"):
    return next(p["id"] for p in client.get(f"/api/v1/patients?q={ref}", headers=headers).json()["items"]
                if p["anon_ref"] == ref)


def _mine(items, ref="PT-0201"):
    return [i for i in items if i["patient_ref"] == ref]


def test_the_flag_queue_puts_critical_first_with_reason_and_source(client, stored, as_clinician):
    page = client.get("/api/v1/flags?limit=200", headers=as_clinician).json()

    mine = _mine(page["items"])
    assert [(f["biomarker_code"], f["category"], f["severity"]) for f in mine if f["flag_type"] == "range"] == [
        ("K", "critical_high", "critical"), ("ALT", "high", "abnormal"), ("AST", "high", "abnormal")]
    critical = mine[0]
    assert (critical["value"], critical["unit"], critical["comparator"]) == ("6.9", "mmol/L", "=")
    assert "critical" in critical["reason"].lower()
    assert "RCPath" in critical["source"]  # the range row's clinical source
    assert critical["collected_at"] == "2026-10-01T09:00:00+01:00"  # the lab's local time


def test_the_flag_queue_filters_by_severity_and_type(client, stored, as_clinician):
    critical = client.get("/api/v1/flags?severity=critical&limit=200", headers=as_clinician).json()["items"]
    ranges = client.get("/api/v1/flags?type=range&limit=200", headers=as_clinician).json()["items"]

    assert {f["severity"] for f in critical} == {"critical"}
    assert {f["flag_type"] for f in ranges} == {"range"}


def test_every_delta_or_trend_flag_has_its_threshold_source(client, stored, as_clinician):
    flags = client.get("/api/v1/flags?status=all&limit=200", headers=as_clinician).json()["items"]

    assert all(f["source"] for f in flags)


def test_patients_are_found_by_part_of_their_reference(client, stored, as_clinician):
    found = client.get("/api/v1/patients?q=t-020", headers=as_clinician).json()

    rows = {p["anon_ref"]: p for p in found["items"]}
    assert {"PT-0201", "PT-0202"} <= set(rows)
    assert (rows["PT-0201"]["report_count"], rows["PT-0201"]["age_at_last_report"], rows["PT-0201"]["sex"]) == (2, 54, "F")
    assert rows["PT-0201"]["open_flag_count"] >= 3
    assert rows["PT-0201"]["last_collected_at"] == "2026-10-01T09:00:00+01:00"


@pytest.mark.parametrize("q", ["%", "_T-0201", "PT-02%1"])
def test_a_search_wildcard_is_matched_as_plain_text(client, stored, as_clinician, q):
    assert client.get("/api/v1/patients", params={"q": q}, headers=as_clinician).json()["total"] == 0


def test_the_summary_has_the_latest_result_of_each_test_and_what_is_open(client, stored, as_clinician):
    summary = client.get(f"/api/v1/patients/{_patient_id(client, as_clinician)}/summary", headers=as_clinician).json()

    latest = {r["biomarker"]["code"]: r for r in summary["latest_results"]}
    assert {code: (r["value"], r["range_status"]) for code, r in latest.items()} == {
        "ALT": ("30", "normal"), "AST": ("70", "high"), "K": ("6.9", "critical_high")}
    # A normal result shows the range it was compared with too (D-055).
    assert (latest["ALT"]["range_used"]["low"], latest["ALT"]["range_used"]["high"]) == ("0", "33")
    assert latest["ALT"]["range_used"]["band"] == "women" and latest["ALT"]["range_used"]["source"]
    assert {f["status"] for f in summary["open_flags"]} == {"open"}
    assert [i["rule_code"] for i in summary["open_insights"]] == ["D1_HEPATOCELLULAR"]
    assert summary["open_insights"][0]["disclaimer"] == "Decision support. Not a diagnosis."


def test_the_summary_shows_the_20_most_serious_open_flags_and_the_rest_are_a_request_away(client, send, as_clinician):
    # 30 daily potassium results, all high, two of them critical: more open flags than the overview
    # draws (D-084). The summary keeps the full count and the most serious first.
    rows = [f"PT-0301,F,,50,2024-{1 + i // 28:02d}-{1 + i % 28:02d} 09:00,K,{'6.6' if i in (3, 17) else '5.6'},mmol/L,"
            for i in range(30)]
    assert send(HEADER + "\n".join(rows) + "\n").status_code == 201
    patient = _patient_id(client, as_clinician, "PT-0301")

    summary = client.get(f"/api/v1/patients/{patient}/summary", headers=as_clinician).json()
    pages = [client.get(f"/api/v1/patients/{patient}/flags?limit={limit}&offset={offset}", headers=as_clinician).json()
             for limit, offset in ((15, 0), (15, 15), (200, 30))]

    total = summary["patient"]["open_flag_count"]
    assert total > 20 and len(summary["open_flags"]) == 20
    every = [f for page in pages for f in page["items"]]
    assert [page["total"] for page in pages] == [total] * 3 and len(every) == total
    assert [f["id"] for f in every[:20]] == [f["id"] for f in summary["open_flags"]]  # the same order
    assert [f["severity"] for f in every[:2]] == ["critical", "critical"]
    assert {f["status"] for f in every} == {"open"}


def test_a_patients_flags_are_for_clinical_users_only(client, send, login):
    assert send(HEADER + "PT-0302,F,,50,2026-10-01 09:00,K,5.6,mmol/L,\n").status_code == 201
    patient = _patient_id(client, login(Role.CLINICIAN), "PT-0302")

    assert client.get(f"/api/v1/patients/{patient}/flags", headers=login(Role.ADMIN)).status_code == 403
    assert client.get(f"/api/v1/patients/{patient}/flags", headers=login(Role.LAB_SCIENTIST)).status_code == 200
    assert client.get("/api/v1/patients/99999999/flags", headers=login(Role.CLINICIAN)).status_code == 404


def test_the_series_gives_each_point_its_range_and_flags(client, stored, as_clinician):
    patient = _patient_id(client, as_clinician)

    series = client.get(f"/api/v1/patients/{patient}/series?biomarker=K", headers=as_clinician).json()

    points = series["points"]
    assert [p["result"]["value"] for p in points] == ["4.0", "6.9"]  # oldest first
    assert [p["result"]["range_used"]["critical_high"] for p in points] == ["6.5", "6.5"]
    assert points[0]["flags"] == []
    assert "critical_high" in [f["category"] for f in points[1]["flags"]]


def test_a_result_compared_as_printed_shows_the_limits_used(client, send, as_clinician):
    # Triglycerides 150 mg/dL are 1.69 mmol/L, under 1.70, but High against NCEP's 150 mg/dL. The
    # screen must show the 150 mg/dL it was compared with, not 1.70 (D-075; Gemini review 31).
    send(HEADER + "PT-0203,F,,54,2026-10-01 09:00,TG,150,mg/dL,\nPT-0203,F,,54,2026-10-02 09:00,TG,1.69,mmol/L,\n")

    series = client.get(f"/api/v1/patients/{_patient_id(client, as_clinician, 'PT-0203')}/series?biomarker=TG",
                        headers=as_clinician).json()

    printed, native = (p["result"] for p in series["points"])
    assert (printed["value"], printed["range_status"], printed["range_used"]["high"]) == ("1.69", "high", "1.70")
    assert printed["range_used"]["as_printed"] == {"unit": "mg/dL", "low": None, "high": "150", "critical_low": None,
                                                    "critical_high": "1000"}
    assert (native["range_status"], native["range_used"]["as_printed"]) == ("normal", None)
    # Its flag gives value and limits in the same unit, so the strip and the reason agree.
    [flag] = [f for p in series["points"] for f in p["flags"] if f["flag_type"] == "range"]
    assert (flag["value"], flag["unit"], flag["evidence"]["high"]) == ("150", "mg/dL", "150")


def test_the_series_can_be_limited_to_dates(client, stored, as_clinician):
    patient = _patient_id(client, as_clinician)

    one = client.get(f"/api/v1/patients/{patient}/series", params={"biomarker": "K", "from": "2026-09-15",
                                                                    "to": "2026-10-01"}, headers=as_clinician).json()

    assert [p["result"]["value"] for p in one["points"]] == ["6.9"]  # "to" includes its whole day


def test_without_a_test_the_series_is_of_the_most_serious_latest_result(client, stored, as_clinician):
    # PT-0201's latest: ALT normal, AST high, K critical. The page asks for the chart this way, at
    # the same time as the summary (D-088).
    series = client.get(f"/api/v1/patients/{_patient_id(client, as_clinician)}/series", headers=as_clinician).json()

    assert series["biomarker"]["code"] == "K"
    assert [p["result"]["value"] for p in series["points"]] == ["4.0", "6.9"]


def test_between_equally_serious_results_the_chart_opens_on_the_first_panel(client, send, as_clinician):
    # Potassium and ALT both high: liver comes before electrolytes on the page.
    send(HEADER + "PT-0204,F,,54,2026-10-01 09:00,K,5.6,mmol/L,\nPT-0204,F,,54,2026-10-01 09:00,ALT,90,U/L,\n")
    patient = _patient_id(client, as_clinician, "PT-0204")

    assert client.get(f"/api/v1/patients/{patient}/series", headers=as_clinician).json()["biomarker"]["code"] == "ALT"


def test_a_normal_result_comes_before_one_with_no_range(client, db, send, as_clinician):
    # With ALT's ranges retired (rolled back after the test), ALT has nothing to be compared with.
    db.execute(update(ReferenceRange).where(ReferenceRange.biomarker_id == select(Biomarker.id).where(
        Biomarker.code == "ALT").scalar_subquery()).values(retired_at=func.now()))
    send(HEADER + "PT-0205,F,,54,2026-10-01 09:00,K,4.0,mmol/L,\nPT-0205,F,,54,2026-10-01 09:00,ALT,30,U/L,\n")
    patient = _patient_id(client, as_clinician, "PT-0205")

    series = client.get(f"/api/v1/patients/{patient}/series", headers=as_clinician).json()
    summary = client.get(f"/api/v1/patients/{patient}/summary", headers=as_clinician).json()

    assert {r["biomarker"]["code"]: r["range_status"] for r in summary["latest_results"]} == {"ALT": "no_range", "K": "normal"}
    assert series["biomarker"]["code"] == "K"


def test_a_large_answer_goes_compressed_with_its_security_headers(client, stored, as_clinician):
    url = f"/api/v1/patients/{_patient_id(client, as_clinician)}/summary"

    compressed = client.get(url, headers=as_clinician | {"Accept-Encoding": "gzip"})
    plain = client.get(url, headers=as_clinician | {"Accept-Encoding": "identity"})

    assert compressed.headers["Content-Encoding"] == "gzip" and "Content-Encoding" not in plain.headers
    assert compressed.json() == plain.json()  # the client undoes it; nothing else changes (D-088)
    assert (compressed.headers["Cache-Control"], compressed.headers["X-Content-Type-Options"]) == ("no-store", "nosniff")


def test_a_patient_with_no_results_has_nothing_to_chart(client, db, as_clinician):
    patient = Patient(anon_ref="PT-0206", sex=Sex.F)
    db.add(patient)
    db.flush()

    response = client.get(f"/api/v1/patients/{patient.id}/series", headers=as_clinician)

    assert response.status_code == 404 and response.json()["error"]["code"] == "not_found"


def test_an_unknown_biomarker_or_patient_is_not_found(client, stored, as_clinician):
    patient = _patient_id(client, as_clinician)

    assert client.get(f"/api/v1/patients/{patient}/series?biomarker=XYZ", headers=as_clinician).status_code == 404
    assert client.get("/api/v1/patients/99999999/summary", headers=as_clinician).status_code == 404
    assert client.get("/api/v1/reports/99999999", headers=as_clinician).status_code == 404


def test_report_history_and_detail(client, stored, as_clinician):
    patient = _patient_id(client, as_clinician)

    reports = client.get(f"/api/v1/patients/{patient}/reports", headers=as_clinician).json()
    september = client.get(f"/api/v1/reports/{reports[1]['id']}", headers=as_clinician).json()

    assert [(r["collected_at"][:10], r["result_count"], r["filename"]) for r in reports] == [
        ("2026-10-01", 2, "report.csv"), ("2026-09-01", 3, "report.csv")]
    assert [(r["biomarker"]["code"], r["raw_value"], r["printed_range_text"]) for r in september["results"]] == [
        ("ALT", "88", "7-56"), ("AST", "70", "8-48"), ("K", "4.0", "3.5-5.1")]
    assert september["results"][0]["conversion"]["multiplier"] == "1"
    assert {f["biomarker_code"] for f in september["flags"]} == {"ALT", "AST"}
    assert [i["rule_code"] for i in september["insights"]] == ["D1_HEPATOCELLULAR"]
    assert september["patient"]["anon_ref"] == "PT-0201"


def test_acknowledging_a_flag_records_who_with_the_note(client, stored, as_clinician, users):
    flag = _mine(client.get("/api/v1/flags?limit=200", headers=as_clinician).json()["items"])[0]

    response = client.post(f"/api/v1/flags/{flag['id']}/acknowledge", json={"note": "  Phoned the ward.  "},
                           headers=as_clinician)

    body = response.json()
    assert (body["status"], body["reviewed_by"], body["review_note"]) == (
        "acknowledged", users[Role.CLINICIAN].id, "Phoned the ward.")
    assert body["reviewed_at"] is not None
    still_open = client.get("/api/v1/flags?limit=200", headers=as_clinician).json()["items"]
    assert flag["id"] not in [f["id"] for f in still_open]


def test_everyone_sees_who_acknowledged_a_flag_or_comment(client, stored, as_clinician, as_lab, users):
    flag = _mine(client.get("/api/v1/flags?limit=200", headers=as_clinician).json()["items"])[0]
    assert flag["reviewed_by_name"] is None
    patient = _patient_id(client, as_clinician)
    insight = client.get(f"/api/v1/patients/{patient}/summary", headers=as_clinician).json()["open_insights"][0]

    acknowledged = client.post(f"/api/v1/flags/{flag['id']}/acknowledge", json={}, headers=as_clinician).json()
    client.post(f"/api/v1/insights/{insight['id']}/acknowledge", json={}, headers=as_clinician)

    name = users[Role.CLINICIAN].full_name
    assert acknowledged["reviewed_by_name"] == name
    seen_by_lab = client.get("/api/v1/flags?status=acknowledged&limit=200", headers=as_lab).json()["items"]
    assert [f["reviewed_by_name"] for f in seen_by_lab if f["id"] == flag["id"]] == [name]
    report = client.get(f"/api/v1/reports/{insight['report_id']}", headers=as_lab).json()
    assert [i["reviewed_by_name"] for i in report["insights"] if i["id"] == insight["id"]] == [name]


def test_a_flag_is_acknowledged_only_once_and_a_blank_note_is_no_note(client, stored, as_clinician, as_lab):
    flag = _mine(client.get("/api/v1/flags?limit=200", headers=as_clinician).json()["items"])[0]

    first = client.post(f"/api/v1/flags/{flag['id']}/acknowledge", json={"note": "   "}, headers=as_lab)
    second = client.post(f"/api/v1/flags/{flag['id']}/acknowledge", json={}, headers=as_clinician)

    assert first.json()["review_note"] is None
    assert (second.status_code, second.json()["error"]["code"]) == (409, "already_acknowledged")


def test_a_note_has_a_length_limit(client, stored, as_clinician):
    flag = _mine(client.get("/api/v1/flags?limit=200", headers=as_clinician).json()["items"])[0]

    response = client.post(f"/api/v1/flags/{flag['id']}/acknowledge", json={"note": "x" * 2001}, headers=as_clinician)

    assert response.status_code == 422


def test_acknowledging_a_comment(client, stored, as_clinician):
    patient = _patient_id(client, as_clinician)
    insight = client.get(f"/api/v1/patients/{patient}/summary", headers=as_clinician).json()["open_insights"][0]

    response = client.post(f"/api/v1/insights/{insight['id']}/acknowledge", json={}, headers=as_clinician)

    assert response.json()["status"] == "acknowledged"
    summary = client.get(f"/api/v1/patients/{patient}/summary", headers=as_clinician).json()
    assert summary["open_insights"] == []


def test_reading_patient_data_is_audited(client, stored, as_clinician, users, db):
    patient = _patient_id(client, as_clinician)

    client.get(f"/api/v1/patients/{patient}/summary", headers=as_clinician)

    actions = db.scalars(select(AuditEntry.action).where(AuditEntry.user_id == users[Role.CLINICIAN].id,
                                                         AuditEntry.entity_id == patient)).all()
    assert "view_patient_summary" in actions


def test_the_audit_log_names_the_patient_behind_each_record(client, stored, as_clinician, login, users):
    # D-121: the admin sees "PT-0201", not only a database id; the reference, never results (D-056).
    patient = _patient_id(client, as_clinician)
    report = client.get(f"/api/v1/patients/{patient}/reports", headers=as_clinician).json()[0]
    client.get(f"/api/v1/reports/{report['id']}", headers=as_clinician)
    flag = _mine(client.get("/api/v1/flags?limit=200", headers=as_clinician).json()["items"])[0]
    client.post(f"/api/v1/flags/{flag['id']}/acknowledge", json={}, headers=as_clinician)
    insight = client.get(f"/api/v1/patients/{patient}/summary", headers=as_clinician).json()["open_insights"][0]
    client.post(f"/api/v1/insights/{insight['id']}/acknowledge", json={}, headers=as_clinician)

    log = client.get(f"/api/v1/audit-log?user_id={users[Role.CLINICIAN].id}&limit=200",
                     headers=login(Role.ADMIN)).json()["items"]

    assert {e["action"]: e["patient_ref"] for e in log} == {
        "login": None, "search_patients": None, "view_flag_queue": None,
        "view_patient_reports": "PT-0201", "view_report": "PT-0201", "acknowledge_flag": "PT-0201",
        "view_patient_summary": "PT-0201", "acknowledge_insight": "PT-0201"}
    assert {e["entity_id"] for e in log if e["action"] == "view_patient_summary"} == {patient}


def test_the_rule_list_is_readable_by_every_role(client, login):
    rules = client.get("/api/v1/insight-rules", headers=login(Role.ADMIN)).json()

    assert "D1_HEPATOCELLULAR" in [r["code"] for r in rules]
    assert all(r["source_reference"] for r in rules)


def test_the_rule_list_shows_replaced_versions_only_when_asked(client, login, db):
    # D-111: a replaced version stays stored, retired, under the same code.
    v1 = db.scalar(select(InsightRule).where(InsightRule.code == "D1_HEPATOCELLULAR"))
    v1.is_active, v1.retired_at = False, func.now()
    db.flush()
    db.add(InsightRule(code=v1.code, name=v1.name, condition=v1.condition, message="Reworded.", version=2,
                       source_reference=v1.source_reference, expert_reviewed_by=v1.expert_reviewed_by,
                       expert_reviewed_at=v1.expert_reviewed_at, is_active=True))
    db.flush()
    headers = login(Role.LAB_SCIENTIST)

    current = client.get("/api/v1/insight-rules", headers=headers).json()
    every = client.get("/api/v1/insight-rules?include_retired=true", headers=headers).json()

    assert [(r["version"], r["retired_at"]) for r in current if r["code"] == "D1_HEPATOCELLULAR"] == [(2, None)]
    d1 = [r for r in every if r["code"] == "D1_HEPATOCELLULAR"]
    assert [(r["version"], r["is_active"], r["retired_at"] is not None) for r in d1] == [(2, True, False), (1, False, True)]


@pytest.mark.parametrize("request_", [
    ("get", "/api/v1/patients?q=PT%00", None),
    ("get", "/api/v1/patients/{patient}/series?biomarker=K%00", None),
    ("post", "/api/v1/flags/{flag}/acknowledge", {"note": "ok\u0000"}),
])
def test_a_nul_character_is_a_bad_request_not_a_server_error(client, stored, as_clinician, request_):
    # Gemini review 18, R18-01: PostgreSQL text can't hold NUL, so the query itself would fail.
    method, path, body = request_
    flag = _mine(client.get("/api/v1/flags?limit=200", headers=as_clinician).json()["items"])[0]["id"]
    path = path.format(patient=_patient_id(client, as_clinician), flag=flag)

    response = client.request(method, path, json=body, headers=as_clinician)

    assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_request")


def test_the_last_possible_date_can_be_asked_for(client, stored, as_clinician):
    # Gemini review 18, R18-02: the day after 9999-12-31 can't be written.
    patient = _patient_id(client, as_clinician)

    response = client.get(f"/api/v1/patients/{patient}/series?biomarker=K&from=0001-01-01&to=9999-12-31",
                          headers=as_clinician)

    assert [p["result"]["value"] for p in response.json()["points"]] == ["4.0", "6.9"]
