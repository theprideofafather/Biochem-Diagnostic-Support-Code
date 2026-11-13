"""The AI assistant's conversations (D-144): what was sent about the patient, each question and
each answer, kept so every suggestion can be traced. AI answers are never stored as comments
(insights), because a comment must carry a clinical source and an AI answer can't guarantee one."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, created_at_column, pg_enum


class Speaker(StrEnum):
    CLINICIAN = "clinician"
    ASSISTANT = "assistant"


class AiConversation(IdMixin, Base):
    __tablename__ = "ai_conversations"
    __table_args__ = (CheckConstraint("length(context) > 0 AND length(model) > 0", name="context_and_model"),)

    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    started_by: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    model: Mapped[str] = mapped_column(Text)  # the AI model that answered, e.g. as set in .env
    # Exactly what was sent about the patient: no name, reference or date of birth (D-144).
    context: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class AiMessage(IdMixin, Base):
    __tablename__ = "ai_messages"
    __table_args__ = (
        CheckConstraint("length(text) > 0", name="text_not_empty"),
        Index("ix_ai_messages_conversation", "conversation_id", "id"),
    )

    conversation_id: Mapped[int] = mapped_column(ForeignKey("ai_conversations.id"))
    speaker: Mapped[Speaker] = mapped_column(pg_enum(Speaker, "ai_speaker"))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
