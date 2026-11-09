"""Shared base for the tables. DESIGN §3: bigint identity keys, timestamptz, NUMERIC for values."""

from datetime import datetime
from enum import Enum

from sqlalchemy import BigInteger, DateTime, Identity, MetaData, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Fixed constraint names, so every migration names the same constraint the same way.
NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class IdMixin:
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)


def created_at_column() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def pg_enum(enum: type[Enum], name: str) -> SAEnum:
    """A PostgreSQL enum that stores each member's value ("=", "needs_review"), not its name."""
    return SAEnum(enum, name=name, values_callable=lambda members: [m.value for m in members])
