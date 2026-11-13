"""The AI assistant on a patient's record (D-144): start a conversation, ask follow-up questions,
read earlier ones. Lab scientists and clinicians only, like all patient data; every use is in the
audit log. With no key or model set, the routes say the assistant is not set up and send nothing."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import ClinicalUser, SessionDep, SettingsDep
from app.api.errors import ApiError
from app.assistant.client import AssistantClient, AssistantError, GeminiClient
from app.config import Settings, get_settings
from app.models import AiConversation, Speaker, User
from app.schemas.assistant import AssistantStatus, ConversationOut, MessageOut, QuestionIn
from app.services import assistant, audit, clinical

router = APIRouter(tags=["assistant"])


def get_assistant_client(settings: Annotated[Settings, Depends(get_settings)]) -> AssistantClient | None:
    """The client for the configured service, or None when no key or model is set. Tests replace it."""
    # "models/gemini-3.6-flash", as Google's pages write it, is the same model (Gemini review 67, R67-03).
    key, model = settings.gemini_api_key.strip(), settings.gemini_model.strip().removeprefix("models/")
    if not key or not model:
        return None
    return GeminiClient(key, model, settings.gemini_timeout_seconds)


ClientDep = Annotated[AssistantClient | None, Depends(get_assistant_client)]


def _client(client: AssistantClient | None) -> AssistantClient:
    if client is None:
        raise ApiError(503, "assistant_not_set_up",
                       "The AI assistant is not set up: GEMINI_API_KEY and GEMINI_MODEL are needed in .env.")
    return client


def _out(c: assistant.Conversation, user: User) -> ConversationOut:
    questions = sum(m.speaker is Speaker.CLINICIAN for m in c.messages)
    return ConversationOut(
        id=c.record.id, patient_id=c.record.patient_id, started_by_name=c.started_by_name,
        can_ask=c.record.started_by == user.id and questions < assistant.MAX_QUESTIONS,
        model=c.record.model, context=c.record.context, created_at=c.record.created_at,
        messages=[MessageOut(id=m.id, speaker=m.speaker, text=m.text, created_at=m.created_at) for m in c.messages])


def _one(session: Session, conversation_id: int, user: User) -> ConversationOut:
    record = session.get(AiConversation, conversation_id)
    return next(_out(c, user) for c in assistant.conversations(session, record.patient_id) if c.record.id == conversation_id)


def _patient_or_404(session: Session, patient_id: int) -> None:
    if clinical.get_patient(session, patient_id) is None:
        raise ApiError(404, "not_found", f"There is no patient {patient_id}.")


@router.get("/assistant/status")
def assistant_status(user: ClinicalUser, client: ClientDep) -> AssistantStatus:
    return AssistantStatus(available=client is not None, model=None if client is None else client.model)


@router.get("/patients/{patient_id}/assistant/conversations")
def list_conversations(patient_id: int, user: ClinicalUser, session: SessionDep) -> list[ConversationOut]:
    _patient_or_404(session, patient_id)
    found = [_out(c, user) for c in assistant.conversations(session, patient_id)]
    audit.record(session, user, "view_assistant_conversations", "patients", patient_id)
    session.commit()
    return found


@router.post("/patients/{patient_id}/assistant/conversations", status_code=201)
def start_conversation(patient_id: int, user: ClinicalUser, session: SessionDep, settings: SettingsDep,
                       client: ClientDep) -> ConversationOut:
    _patient_or_404(session, patient_id)
    try:
        conversation = assistant.start(session, patient_id, user, _client(client), settings.lab_timezone)
    except assistant.NothingToSend as error:
        raise ApiError(409, "no_results", str(error)) from None
    except AssistantError as error:
        raise ApiError(502, "assistant_failed", str(error)) from None
    audit.record(session, user, "start_assistant_conversation", "patients", patient_id,
                 {"conversation_id": conversation.id, "model": conversation.model})
    session.commit()
    return _one(session, conversation.id, user)


@router.post("/assistant/conversations/{conversation_id}/messages")
def ask_question(conversation_id: int, body: QuestionIn, user: ClinicalUser, session: SessionDep,
                 client: ClientDep) -> ConversationOut:
    record = session.get(AiConversation, conversation_id)
    if record is None:
        raise ApiError(404, "not_found", f"There is no conversation {conversation_id}.")
    question = body.question.strip()
    if not question:
        raise ApiError(400, "empty_question", "Type a question first.")
    try:
        assistant.ask(session, record, user, question, _client(client))
    except assistant.NotYours as error:
        raise ApiError(403, "not_your_conversation", str(error)) from None
    except assistant.TooManyQuestions as error:
        raise ApiError(409, "conversation_full", str(error)) from None
    except AssistantError as error:
        raise ApiError(502, "assistant_failed", str(error)) from None
    audit.record(session, user, "ask_assistant", "patients", record.patient_id, {"conversation_id": conversation_id})
    session.commit()
    return _one(session, conversation_id, user)
