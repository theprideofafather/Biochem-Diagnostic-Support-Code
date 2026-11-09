"""Shapes shared by the routes. Lab values are Decimals and reach JSON as strings ("6.9"), so no
value is ever rounded on the way to the screen. Times are given in the lab's time zone (D-040)."""

from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, BaseModel

from app.config import get_settings

DISCLAIMER = "Decision support. Not a diagnosis."  # FR-INS-4


def _no_nul(value: str) -> str:
    # PostgreSQL text can't hold a NUL character, so a query or insert with one would fail with a
    # server error; it is refused as a bad request instead (Gemini review 18, R18-01).
    if "\x00" in value:
        raise ValueError("must not contain a NUL character")
    return value


Text = Annotated[str, AfterValidator(_no_nul)]  # every string a client sends


def _lab_time(value: datetime) -> datetime:
    return value.astimezone(ZoneInfo(get_settings().lab_timezone))


LabTime = Annotated[datetime, AfterValidator(_lab_time)]


class Page[T](BaseModel):
    items: list[T]
    total: int  # matching rows in all pages
    limit: int
    offset: int
