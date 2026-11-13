"""Every list is paginated (DESIGN §5): ?limit=50&offset=0, at most 200 rows a page."""

from typing import Annotated

from fastapi import Depends, Query
from pydantic import BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

MAX_LIMIT = 200


class PageParams(BaseModel):
    limit: int
    offset: int


def _page_params(limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
                 offset: Annotated[int, Query(ge=0)] = 0) -> PageParams:
    return PageParams(limit=limit, offset=offset)


PageDep = Annotated[PageParams, Depends(_page_params)]


def count(session: Session, query: Select) -> int:
    """How many rows the query gives across every page."""
    return session.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
