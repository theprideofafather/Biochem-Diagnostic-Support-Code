"""Users of the system and the (anonymised) patients whose reports are stored."""

from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Index, Text, func, true
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, created_at_column, pg_enum


class Role(StrEnum):
    ADMIN = "admin"
    LAB_SCIENTIST = "lab_scientist"
    CLINICIAN = "clinician"


class Sex(StrEnum):
    M = "M"
    F = "F"


class User(IdMixin, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(btrim(email))", name="email_normalised"),)

    email: Mapped[str] = mapped_column(Text, unique=True)
    full_name: Mapped[str] = mapped_column(Text)
    role: Mapped[Role] = mapped_column(pg_enum(Role, "user_role"))
    password_hash: Mapped[str] = mapped_column(Text)  # Argon2 (D-006)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())  # deactivate, never delete
    created_at: Mapped[datetime] = created_at_column()


class Patient(IdMixin, Base):
    __tablename__ = "patients"

    anon_ref: Mapped[str] = mapped_column(Text, unique=True)  # anonymised reference only, no names
    sex: Mapped[Sex] = mapped_column(pg_enum(Sex, "sex"))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = created_at_column()


class LoginFailure(IdMixin, Base):
    """One failed sign-in, kept for a short while to limit guessing (D-083). Kept by email, not by
    user, so an email with no account is limited the same way and the limit reveals nothing."""

    __tablename__ = "login_failures"
    __table_args__ = (Index("ix_login_failures_email_at", "email", "at"),)

    email: Mapped[str] = mapped_column(Text)  # normalised, as typed; may match no user
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
