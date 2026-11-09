"""Uploading through the API, and the review queue (FR-ING, FR-DSH-6, FR-DSH-7)."""

import threading

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api import uploads as uploads_api
from app.api.errors import ApiError
from app.models import AuditEntry, QuarantinedRecord, Role, Upload
from app.schemas.uploads import RejectSameReasonIn
from app.services.uploads import save_upload
from app.services.users import find_user
from tests.api.conftest import HEADER
from tests.conftest import SEED_USER

FILE = HEADER + (
    "PT-0101,F,,54,2026-09-01 09:00,K,4.0,mmol/L,3.5-5.1\n"
    "PT-0101,F,,54,2026-09-01 09:00,Creatinin,98,umol/L,\n"  # misspelt: needs review
    "PT-0101,F,,54,2026-09-01 09:00,Calcium,2.3,mmol/L,\n"  # out of scope
)


def test_an_upload_returns_its_summary(send, db):
    response = send(FILE)

    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["status"], body["layout"], body["format"]) == ("partial", "L1", "csv")
    assert (body["accepted_count"], body["quarantined_count"], body["out_of_scope_count"]) == (1, 1, 1)
    assert db.get(Upload, body["id"]).filename == "report.csv"


def test_the_same_file_twice_is_refused_and_nothing_more_is_stored(send, db):
    send(FILE)
    uploads = db.scalar(select(func.count(Upload.id)))

    response = send(FILE, filename="renamed.csv")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate_file"
    assert db.scalar(select(func.count(Upload.id))) == uploads


def test_a_file_of_the_wrong_type_is_refused_with_the_reason(send):
    response = send("TEST..... 5", filename="printout.docx")

    assert response.status_code == 400
    assert response.json()["error"] == {"code": "upload_rejected", "message": response.json()["error"]["message"]}
    assert "Only CSV (layouts L1 and L2), PDF (L3) and plain text (L4)" in response.json()["error"]["message"]


def test_a_file_over_the_size_limit_is_refused(send, settings):
    settings.max_upload_bytes = 100

    response = send(FILE)

    assert response.status_code == 400
    assert "larger than" in response.json()["error"]["message"]


def test_a_file_matching_no_layout_is_kept_as_failed(send):
    response = send("name,score\nA,1\n")

    assert response.status_code == 201
    assert response.json()["status"] == "failed"
    assert response.json()["error"]


def test_the_upload_history_is_newest_first(client, send, as_lab):
    first = send(FILE).json()["id"]
    second = send(FILE.replace("PT-0101", "PT-0102")).json()["id"]

    page = client.get("/api/v1/uploads?limit=1", headers=as_lab).json()

    assert ([u["id"] for u in page["items"]], page["limit"]) == ([second], 1)
    assert page["total"] >= 2 and first != second


def test_an_uploads_out_of_scope_records_can_be_listed(client, send, as_lab):
    upload_id = send(FILE).json()["id"]

    page = client.get(f"/api/v1/uploads/{upload_id}/records?kind=out_of_scope", headers=as_lab).json()

    assert page["total"] == 1
    record = page["items"][0]
    assert (record["kind"], record["status"], record["raw_record"]["test_name"]) == ("out_of_scope", "closed", "Calcium")


def test_the_review_queue_holds_only_records_needing_review(client, send, as_lab):
    send(FILE)

    page = client.get("/api/v1/quarantine?limit=200", headers=as_lab).json()

    mine = [r for r in page["items"] if r["raw_record"]["patient_ref"] == "PT-0101"]
    assert [(r["raw_record"]["test_name"], r["kind"], r["filename"]) for r in mine] == [
        ("Creatinin", "needs_review", "report.csv")]
    assert "Creatinin" in mine[0]["reason"]


def test_a_record_in_review_that_could_be_critical_heads_the_queue(client, send, as_lab):
    # Both go to review. The urea row's printed range ends at 20 mg/dL, so it may be BUN, and as
    # BUN 100 mg/dL is urea 35.7 mmol/L: critical (D-078). It was read second but is listed first.
    send(HEADER + "PT-0111,F,,50,2026-09-01 09:00,Creatinin,90,umol/L,\n"
                  "PT-0112,F,,50,2026-09-01 09:00,Urea,100,mg/dL,7-20\n")

    queue = client.get("/api/v1/quarantine?limit=200", headers=as_lab).json()["items"]

    mine = [r for r in queue if r["raw_record"]["patient_ref"] in ("PT-0111", "PT-0112")]
    assert [r["raw_record"]["test_name"] for r in mine] == ["Urea", "Creatinin"]
    assert "Possibly BUN" in mine[0]["reason"] and "of urea nitrogen" in mine[0]["critical_reason"]
    assert mine[1]["critical_reason"] is None
    assert queue[0]["critical_reason"]  # ahead of every record that couldn't be critical


def test_rejecting_a_record_records_who_and_when(client, send, as_lab, users, db):
    send(FILE)
    record = next(r for r in client.get("/api/v1/quarantine?limit=200", headers=as_lab).json()["items"]
                  if r["raw_record"]["patient_ref"] == "PT-0101")

    response = client.post(f"/api/v1/quarantine/{record['id']}/reject", headers=as_lab)

    assert response.status_code == 200
    assert (response.json()["status"], response.json()["resolved_by"]) == ("rejected", users[Role.LAB_SCIENTIST].id)
    assert response.json()["resolved_at"] is not None
    queue = client.get("/api/v1/quarantine?limit=200", headers=as_lab).json()["items"]
    assert record["id"] not in [r["id"] for r in queue]
    assert db.scalar(select(AuditEntry.action).where(AuditEntry.entity_id == record["id"],
                                                     AuditEntry.action == "reject_record")) == "reject_record"


def test_a_record_is_rejected_only_once(client, send, as_lab):
    send(FILE)
    record = next(r for r in client.get("/api/v1/quarantine?limit=200", headers=as_lab).json()["items"]
                  if r["raw_record"]["patient_ref"] == "PT-0101")
    client.post(f"/api/v1/quarantine/{record['id']}/reject", headers=as_lab)

    again = client.post(f"/api/v1/quarantine/{record['id']}/reject", headers=as_lab)

    assert (again.status_code, again.json()["error"]["code"]) == (409, "already_resolved")


def test_an_out_of_scope_record_cannot_be_rejected(client, send, as_lab, db):
    upload_id = send(FILE).json()["id"]
    closed = db.scalar(select(QuarantinedRecord.id).where(QuarantinedRecord.upload_id == upload_id,
                                                          QuarantinedRecord.kind == "out_of_scope"))

    response = client.post(f"/api/v1/quarantine/{closed}/reject", headers=as_lab)

    assert response.status_code == 404


SAME_REASON = HEADER + (
    "PT-0121,F,,50,2026-09-01 09:00,Kreatininn,90,umol/L,\n"
    "PT-0122,M,,61,2026-09-01 09:00,Kreatininn,95,umol/L,\n"
    "PT-0123,F,,47,2026-09-01 09:00,Kreatininn,80,umol/L,\n"
    "PT-0123,F,,47,2026-09-01 09:00,Ureaa,5,mmol/L,\n"  # a different reason
    "PT-0124,F,,50,2026-09-01 09:00,Urea,100,mg/dL,7-20\n"  # could be critical (D-078)
    "PT-0125,M,,52,2026-09-01 09:00,Urea,110,mg/dL,7-20\n"
)


def _queued(client, as_lab, test_name):
    queue = client.get("/api/v1/quarantine?limit=200", headers=as_lab).json()["items"]
    return [r for r in queue if r["raw_record"]["test_name"] == test_name
            and r["raw_record"]["patient_ref"].startswith("PT-012")]


def test_the_queue_says_how_many_records_share_each_reason(client, send, as_lab):
    send(SAME_REASON)

    kreatininn, ureaa, urea = (_queued(client, as_lab, name) for name in ("Kreatininn", "Ureaa", "Urea"))

    assert [(r["same_reason_count"], r["same_reason_critical"]) for r in kreatininn] == [(3, 0)] * 3
    assert [(r["same_reason_count"], r["same_reason_critical"]) for r in ureaa] == [(1, 0)]
    assert [(r["same_reason_count"], r["same_reason_critical"]) for r in urea] == [(2, 2)] * 2
    assert {r["same_reason_last_id"] for r in kreatininn} == {max(r["id"] for r in kreatininn)}


def _group(record):
    """What the dialog sends: the group as the person was shown it."""
    return {"expected": record["same_reason_count"], "last_id": record["same_reason_last_id"]}


def test_every_record_with_the_same_reason_is_rejected_at_once(client, send, as_lab, users, db):
    send(SAME_REASON)
    chosen, *others = _queued(client, as_lab, "Kreatininn")

    response = client.post(f"/api/v1/quarantine/{chosen['id']}/reject-same-reason", headers=as_lab,
                           json=_group(chosen))

    assert response.status_code == 200, response.text
    assert response.json() == {"rejected": 3}
    assert _queued(client, as_lab, "Kreatininn") == []
    assert len(_queued(client, as_lab, "Ureaa")) == 1  # a different reason is left alone
    for record in [chosen, *others]:
        stored = db.get(QuarantinedRecord, record["id"])
        assert (stored.status, stored.resolved_by) == ("rejected", users[Role.LAB_SCIENTIST].id)
        entry = db.scalar(select(AuditEntry).where(AuditEntry.entity_id == record["id"],
                                                   AuditEntry.action == "reject_record"))
        assert entry.details == {"same_reason_as": chosen["id"]}


def test_nothing_is_rejected_if_the_queue_changed_since_it_was_shown(client, send, as_lab):
    send(SAME_REASON)
    chosen = _queued(client, as_lab, "Kreatininn")[0]

    response = client.post(f"/api/v1/quarantine/{chosen['id']}/reject-same-reason", headers=as_lab,
                           json=_group(chosen) | {"expected": 2})  # a third arrived after the person looked

    assert (response.status_code, response.json()["error"]["code"]) == (409, "queue_changed")
    assert len(_queued(client, as_lab, "Kreatininn")) == 3


def test_a_new_record_is_not_rejected_unseen_even_when_the_count_still_matches(client, send, as_lab):
    send(SAME_REASON)
    first, second, third = _queued(client, as_lab, "Kreatininn")
    shown = _group(first)
    client.post(f"/api/v1/quarantine/{third['id']}/reject", headers=as_lab)  # a colleague rejects one,
    send(HEADER + "PT-0126,F,,50,2026-09-01 09:00,Kreatininn,85,umol/L,\n")  # and a new one arrives

    response = client.post(f"/api/v1/quarantine/{first['id']}/reject-same-reason", headers=as_lab, json=shown)

    assert (response.status_code, response.json()["error"]["code"]) == (409, "queue_changed")
    assert "arrived after the queue was shown" in response.json()["error"]["message"]
    assert [r["id"] for r in _queued(client, as_lab, "Kreatininn")][:2] == [first["id"], second["id"]]


def test_rejecting_by_reason_needs_a_record_still_waiting(client, send, as_lab):
    send(SAME_REASON)
    chosen = _queued(client, as_lab, "Ureaa")[0]
    client.post(f"/api/v1/quarantine/{chosen['id']}/reject", headers=as_lab)

    again = client.post(f"/api/v1/quarantine/{chosen['id']}/reject-same-reason", headers=as_lab, json=_group(chosen))
    zero = client.post(f"/api/v1/quarantine/{chosen['id']}/reject-same-reason", headers=as_lab,
                       json=_group(chosen) | {"expected": 0})

    assert (again.status_code, again.json()["error"]["code"]) == (409, "already_resolved")
    assert zero.status_code == 422


def test_two_people_rejecting_by_the_same_reason_at_once_do_not_deadlock(db_engine, settings, monkeypatch):
    """Two requests from different records of one group, each paused after its first step: one
    rejects the group, the other is told it was already done (Gemini review 46, R46-01). Needs
    committed rows and two connections, so it cleans up after itself."""
    with Session(db_engine) as session:
        first_audit = session.scalar(select(func.coalesce(func.max(AuditEntry.id), 0)))
        upload = save_upload(session, "concurrent.csv", (HEADER + (
            "PT-0131,F,,50,2026-09-01 09:00,Kreatininnn,90,umol/L,\n"
            "PT-0132,M,,61,2026-09-01 09:00,Kreatininnn,95,umol/L,\n")).encode(), find_user(session, SEED_USER),
            settings=settings)
        session.commit()
        upload_id = upload.id
        low, high = session.scalars(select(QuarantinedRecord.id).where(QuarantinedRecord.upload_id == upload_id)
                                    .order_by(QuarantinedRecord.id)).all()

    both_started = threading.Barrier(2, timeout=10)
    pending_review = uploads_api._pending_review

    def after_first_step():
        both_started.wait()  # each request has done its first step before either locks the group
        return pending_review()

    monkeypatch.setattr(uploads_api, "_pending_review", after_first_step)
    outcomes = {}

    def reject(record_id):
        with Session(db_engine) as session:
            try:
                outcomes[record_id] = uploads_api.reject_same_reason(
                    record_id, RejectSameReasonIn(expected=2, last_id=high), find_user(session, SEED_USER), session).rejected
            except ApiError as error:
                outcomes[record_id] = error.code
            except Exception as error:  # noqa: BLE001 - a deadlock is what this test looks for
                outcomes[record_id] = repr(error)

    try:
        threads = [threading.Thread(target=reject, args=(record_id,)) for record_id in (high, low)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

        assert sorted(map(str, outcomes.values())) == ["2", "already_resolved"]
    finally:
        with Session(db_engine) as session, session.begin():
            session.execute(delete(AuditEntry).where(AuditEntry.id > first_audit))
            session.execute(delete(QuarantinedRecord).where(QuarantinedRecord.upload_id == upload_id))
            session.execute(delete(Upload).where(Upload.id == upload_id))
