"""What the AI assistant's routes send and receive (D-144)."""

from pydantic import BaseModel, Field

from app.models import Speaker
from app.schemas.common import LabTime, Text

AI_LABEL = "AI suggestion. Not a diagnosis."


class AssistantStatus(BaseModel):
    available: bool  # a key and a model are set
    model: str | None


class MessageOut(BaseModel):
    id: int
    speaker: Speaker
    text: str
    created_at: LabTime


class ConversationOut(BaseModel):
    id: int
    patient_id: int
    started_by_name: str
    can_ask: bool  # the person asking started it, and it has room for another question
    model: str
    context: str  # exactly what was sent about the patient
    label: str = AI_LABEL
    created_at: LabTime
    messages: list[MessageOut]


class QuestionIn(BaseModel):
    question: Text = Field(min_length=1, max_length=2000)
