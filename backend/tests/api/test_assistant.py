"""The AI assistant's routes (D-144), with a fake AI client: nothing is sent to Google in the tests."""

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.api.assistant import get_assistant_client
from app.assistant.client import AssistantError
from app.assistant.prompt import FIRST_QUESTION, SYSTEM_INSTRUCTION
from app.main import app
from app.models import AiConversation, AiMessage, AuditEntry, Role, Speaker
from app.config import Settings
from app.services import assistant as assistant_service
from app.services.assistant import MAX_QUESTIONS
from tests.api.conftest import HEADER


class FakeClient:
    model = "fake-model"

    def __init__(self, fail: str | None = None):
        self.calls: list[tuple[str, list[tuple[Speaker, str]]]] = []
        self.fail = fail

    def reply(self, system, turns):
        self.calls.append((system, list(turns)))
        if self.fail:
            raise AssistantError(self.fail)
        return f"Answer {len(self.calls)}"


@pytest.fixture
def fake(client):
    fake = FakeClient()
    app.dependency_overrides[get_assistant_client] = lambda: fake
    return fake


@pytest.fixture
def patient_id(client, send, as_lab):
    response = send(HEADER + "PT-0901,F,1971-04-02,,2026-10-01 09:00,ALT,88,U/L,\n"
                             "PT-0901,F,1971-04-02,,2026-10-01 09:00,AST,70,U/L,\n"
                             "PT-0901,F,1971-04-02,,2026-10-29 09:00,CRP,142,mg/L,\n")
    assert response.status_code in (200, 201), response.text
    found = client.get("/api/v1/patients", params={"q": "PT-0901"}, headers=as_lab).json()
    return found["items"][0]["id"]


def _start(client, headers, patient_id):
    return client.post(f"/api/v1/patients/{patient_id}/assistant/conversations", headers=headers)


def test_without_a_key_the_assistant_says_it_is_not_set_up_and_sends_nothing(client, as_lab, patient_id, db):
    assert client.get("/api/v1/assistant/status", headers=as_lab).json() == {"available": False, "model": None}

    response = _start(client, as_lab, patient_id)

    assert (response.status_code, response.json()["error"]["code"]) == (503, "assistant_not_set_up")
    assert db.scalar(select(func.count()).select_from(AiConversation)) == 0


def test_the_instructions_keep_the_proposals_limits_and_set_the_layout():
    """An edit to the instructions must not drop a safety rule (D-144); the layout rules are D-161."""
    for limit in ("Use only the data given", "Never invent results, symptoms or history",
                  "Never recommend a treatment, drug, dose or procedure",
                  "treatment decisions belong to the clinician", "not a diagnosis"):
        assert limit in SYSTEM_INSTRUCTION
    for label in ("**Supporting results:**", "**Results against:**", "**To confirm or rule out:**"):
        assert label in SYSTEM_INSTRUCTION
    assert "blank line before and after every bold line" in SYSTEM_INSTRUCTION  # else the panel joins them
    assert "never as LaTeX" in SYSTEM_INSTRUCTION
    rules = [line.split(".", 1)[0] for line in SYSTEM_INSTRUCTION.splitlines() if line[:1].isdigit()]
    assert rules == [str(n) for n in range(1, 10)]  # rules 1 to 7 keep their numbers


def test_starting_sends_the_patient_without_identifiers_and_keeps_the_answer(client, as_lab, patient_id, fake):
    response = _start(client, as_lab, patient_id)

    assert response.status_code == 201, response.text
    body = response.json()
    assert [(m["speaker"], m["text"]) for m in body["messages"]] == [("clinician", FIRST_QUESTION),
                                                                   ("assistant", "Answer 1")]
    assert (body["model"], body["label"], body["can_ask"]) == ("fake-model", "AI suggestion. Not a diagnosis.", True)
    (system, turns), = fake.calls
    assert system == SYSTEM_INSTRUCTION
    sent = turns[0][1]
    assert sent == f"{body['context']}\n\n{FIRST_QUESTION}"  # the log shows exactly what was sent
    assert "Patient: female" in sent and "Day 0:" in sent and "Day 28:" in sent
    assert "Alanine aminotransferase: 88 U/L, high" in sent
    assert "C-reactive protein: 142 mg/L, high (reference below 5.0 mg/L)" in sent
    assert "CRP above 100 mg/L" in sent and "checked against published guidance" in sent
    for identifier in ("PT-0901", "1971", "2026-10-01", "2026-10-29"):
        assert identifier not in sent


def test_a_follow_up_carries_the_whole_conversation_from_the_database(client, as_lab, patient_id, fake):
    started = _start(client, as_lab, patient_id).json()

    response = client.post(f"/api/v1/assistant/conversations/{started['id']}/messages", headers=as_lab,
                           json={"question": "  Could this be drug-induced liver injury?  "})

    assert response.status_code == 200, response.text
    assert [m["text"] for m in response.json()["messages"]] == [
        FIRST_QUESTION, "Answer 1", "Could this be drug-induced liver injury?", "Answer 2"]
    _, turns = fake.calls[1]
    assert [s for s, _ in turns] == [Speaker.CLINICIAN, Speaker.ASSISTANT, Speaker.CLINICIAN]
    assert turns[0][1].startswith("Patient: female")


def test_only_the_person_who_started_a_conversation_can_continue_it(client, as_lab, login, patient_id, fake):
    started = _start(client, as_lab, patient_id).json()
    as_clinician = login(Role.CLINICIAN)

    listed = client.get(f"/api/v1/patients/{patient_id}/assistant/conversations", headers=as_clinician).json()
    response = client.post(f"/api/v1/assistant/conversations/{started['id']}/messages", headers=as_clinician,
                           json={"question": "Anything else?"})

    assert [(c["id"], c["can_ask"]) for c in listed] == [(started["id"], False)]  # read, but not continued
    assert (response.status_code, response.json()["error"]["code"]) == (403, "not_your_conversation")


def test_admins_cannot_use_the_assistant(client, login, patient_id, fake):
    as_admin = login(Role.ADMIN)

    assert _start(client, as_admin, patient_id).status_code == 403
    assert client.get("/api/v1/assistant/status", headers=as_admin).status_code == 403


def test_a_failed_call_stores_nothing_and_says_why(client, as_lab, patient_id, db):
    failing = FakeClient(fail="The AI service could not be reached. Check the internet connection.")
    app.dependency_overrides[get_assistant_client] = lambda: failing

    response = _start(client, as_lab, patient_id)

    assert (response.status_code, response.json()["error"]["code"]) == (502, "assistant_failed")
    assert "could not be reached" in response.json()["error"]["message"]
    assert db.scalar(select(func.count()).select_from(AiConversation)) == 0


def test_every_use_is_audited(client, as_lab, patient_id, fake, db):
    started = _start(client, as_lab, patient_id).json()
    client.post(f"/api/v1/assistant/conversations/{started['id']}/messages", headers=as_lab, json={"question": "Why?"})
    client.get(f"/api/v1/patients/{patient_id}/assistant/conversations", headers=as_lab)

    actions = db.scalars(select(AuditEntry.action).where(AuditEntry.action.like("%assistant%"))
                         .order_by(AuditEntry.id)).all()
    assert actions == ["start_assistant_conversation", "ask_assistant", "view_assistant_conversations"]


def test_a_conversation_holds_a_limited_number_of_questions(client, as_lab, patient_id, fake, db):
    started = _start(client, as_lab, patient_id).json()
    for n in range(MAX_QUESTIONS - 1):
        db.add_all([AiMessage(conversation_id=started["id"], speaker=Speaker.CLINICIAN, text=f"Q{n}"),
                    AiMessage(conversation_id=started["id"], speaker=Speaker.ASSISTANT, text=f"A{n}")])
    db.flush()

    response = client.post(f"/api/v1/assistant/conversations/{started['id']}/messages", headers=as_lab,
                           json={"question": "One more?"})

    assert (response.status_code, response.json()["error"]["code"]) == (409, "conversation_full")


@pytest.mark.parametrize(("question", "status"), [("   ", 400), ("", 422), ("x" * 2001, 422)])
def test_an_empty_or_overlong_question_is_refused(client, as_lab, patient_id, fake, question, status):
    started = _start(client, as_lab, patient_id).json()

    response = client.post(f"/api/v1/assistant/conversations/{started['id']}/messages", headers=as_lab,
                           json={"question": question})

    assert response.status_code == status
    assert len(fake.calls) == 1  # only the first question was ever sent


def test_an_unknown_patient_or_conversation_is_not_found(client, as_lab, fake):
    assert _start(client, as_lab, 999999).status_code == 404
    assert client.post("/api/v1/assistant/conversations/999999/messages", headers=as_lab,
                       json={"question": "Hello?"}).status_code == 404


def test_a_question_waits_while_another_in_the_same_conversation_is_running(client, as_lab, patient_id, fake, db,
                                                                            db_engine):
    # Gemini review 67, R67-02: two follow-ups at once must take turns, or both would read the same
    # history. Another request holds this conversation's turn; this one gives up after a short wait.
    started = _start(client, as_lab, patient_id).json()
    db.execute(text("SET LOCAL lock_timeout = '200ms'"))
    with Session(db_engine) as other:
        assistant_service.take_turn(other, started["id"])

        with pytest.raises(OperationalError, match="lock timeout"):
            client.post(f"/api/v1/assistant/conversations/{started['id']}/messages", headers=as_lab,
                        json={"question": "Sent at the same time?"})

    assert len(fake.calls) == 1  # the second question never reached the AI service


def test_a_model_written_with_googles_models_prefix_still_works():
    # Gemini review 67, R67-03: "models/gemini-3.6-flash" is how Google's pages write the name.
    settings = Settings(gemini_api_key="k", gemini_model=" models/gemini-3.6-flash ")

    assert get_assistant_client(settings).model == "gemini-3.6-flash"
