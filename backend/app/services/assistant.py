"""The AI assistant's conversations (D-144): gathering what is sent about a patient, asking the AI
service, and keeping every question and answer.

The service is called before anything is stored, so a failed call leaves no half conversation.
The history sent with a follow-up question is rebuilt from the database, never taken from the
browser, so what the model saw is always what the log shows."""

from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy import text as sql
from sqlalchemy.orm import Session

from app.assistant.client import AssistantClient
from app.assistant.context import NoteFact, RangeFact, ResultFact, build_context, comment_text
from app.assistant.prompt import FIRST_QUESTION, SYSTEM_INSTRUCTION
from app.models import AiConversation, AiMessage, Flag, FlagType, LabReport, Speaker, User
from app.services import clinical

MAX_QUESTIONS = 20  # per conversation, the first one included; a new conversation starts afresh
MAX_QUESTION_CHARS = 2000


class NothingToSend(ValueError):
    """The patient has no results."""


class NotYours(PermissionError):
    """Only the person who started a conversation may continue it; others can read it."""


class TooManyQuestions(ValueError):
    pass


@dataclass
class Conversation:
    record: AiConversation
    messages: list[AiMessage]
    started_by_name: str


def patient_context(session: Session, patient_id: int, lab_timezone: str) -> str:
    """The text sent about the patient: no name, reference, date of birth or calendar date."""
    patient = clinical.get_patient(session, patient_id)
    of_patient = LabReport.patient_id == patient_id
    tz = ZoneInfo(lab_timezone)
    results = [ResultFact(
        collected_on=r.collected_at.astimezone(tz).date(), test=r.biomarker.name, value=r.value,
        comparator=r.comparator.value, unit=r.unit, status=r.range_status, status_certain=r.range_status_certain,
        range_used=None if r.range_used is None else RangeFact(
            r.range_used.low, r.range_used.high, r.range_used.high_is_cutoff, r.range_used.critical_low,
            r.range_used.critical_high),
        answer=r.answer,
    ) for r in clinical.results(session, of_patient)]
    if patient is None or not results:
        raise NothingToSend("This patient has no results to send.")
    flags = [NoteFact(f.collected_at.astimezone(tz).date(), f.reason)
             for f in clinical.flags(session, clinical.flag_query().where(of_patient, Flag.flag_type != FlagType.RANGE))]
    comments = [NoteFact(i.collected_at.astimezone(tz).date(), comment_text(i.rule_name, i.message, i.review_basis))
                for i in clinical.insights(session, of_patient)]
    flags.sort(key=lambda n: n.collected_on)
    comments.sort(key=lambda n: n.collected_on)
    return build_context(patient.sex, patient.age_at_last_report, results, flags, comments)


def _turns(conversation: AiConversation, messages: list[AiMessage]) -> list[tuple[Speaker, str]]:
    """The whole conversation as the model sees it: the patient's data goes with the first question."""
    turns = [(m.speaker, m.text) for m in messages]
    first_speaker, first_text = turns[0]
    turns[0] = (first_speaker, f"{conversation.context}\n\n{first_text}")
    return turns


def start(session: Session, patient_id: int, user: User, client: AssistantClient, lab_timezone: str) -> AiConversation:
    """Send the patient's data with the first question, and keep both and the answer."""
    context = patient_context(session, patient_id, lab_timezone)
    answer = client.reply(SYSTEM_INSTRUCTION, [(Speaker.CLINICIAN, f"{context}\n\n{FIRST_QUESTION}")])
    conversation = AiConversation(patient_id=patient_id, started_by=user.id, model=client.model, context=context)
    session.add(conversation)
    session.flush()
    session.add_all([AiMessage(conversation_id=conversation.id, speaker=Speaker.CLINICIAN, text=FIRST_QUESTION),
                     AiMessage(conversation_id=conversation.id, speaker=Speaker.ASSISTANT, text=answer)])
    session.flush()
    return conversation


def messages_of(session: Session, conversation_id: int) -> list[AiMessage]:
    return list(session.scalars(select(AiMessage).where(AiMessage.conversation_id == conversation_id)
                                .order_by(AiMessage.id)))


def take_turn(session: Session, conversation_id: int) -> None:
    """Questions in one conversation take turns until the transaction ends, so two sent at once (from
    two tabs) can't both read the history before either adds to it: that would pass the question
    limit and store two diverging branches (Gemini review 67, R67-02). The wait covers the call to
    the AI service; other conversations are not held up. As for sign-ins (D-083)."""
    session.execute(sql("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                    {"key": f"assistant:{conversation_id}"})


def ask(session: Session, conversation: AiConversation, user: User, question: str,
        client: AssistantClient) -> None:
    """A follow-up question in the same conversation, with everything said so far."""
    if conversation.started_by != user.id:
        raise NotYours("Only the person who started this conversation can ask in it. Start a new one.")
    take_turn(session, conversation.id)
    messages = messages_of(session, conversation.id)
    if sum(m.speaker is Speaker.CLINICIAN for m in messages) >= MAX_QUESTIONS:
        raise TooManyQuestions(f"A conversation holds {MAX_QUESTIONS} questions. Start a new one.")
    answer = client.reply(SYSTEM_INSTRUCTION, _turns(conversation, messages) + [(Speaker.CLINICIAN, question)])
    session.add_all([AiMessage(conversation_id=conversation.id, speaker=Speaker.CLINICIAN, text=question),
                     AiMessage(conversation_id=conversation.id, speaker=Speaker.ASSISTANT, text=answer)])
    session.flush()


def conversations(session: Session, patient_id: int) -> list[Conversation]:
    """The patient's conversations, newest first, with their messages."""
    rows = session.execute(select(AiConversation, User.full_name).join(User, AiConversation.started_by == User.id)
                           .where(AiConversation.patient_id == patient_id)
                           .order_by(AiConversation.id.desc())).all()
    by_id: dict[int, list[AiMessage]] = {c.id: [] for c, _ in rows}
    if by_id:
        for m in session.scalars(select(AiMessage).where(AiMessage.conversation_id.in_(by_id))
                                 .order_by(AiMessage.id)):
            by_id[m.conversation_id].append(m)
    return [Conversation(c, by_id[c.id], name) for c, name in rows]
