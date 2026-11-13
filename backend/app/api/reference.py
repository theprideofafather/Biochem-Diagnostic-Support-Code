"""Reference lists every signed-in user may read: the biomarkers and the comment rules (FR-ADM-4,
Q12: rules are loaded from the reviewed seed file and are read-only here)."""

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import AnyUser, SessionDep
from app.models import Biomarker, CodedAnswer, InsightRule
from app.schemas.clinical import BiomarkerOut, InsightRuleOut
from app.services.clinical import biomarker_out

router = APIRouter(tags=["reference"])


@router.get("/biomarkers")
def list_biomarkers(user: AnyUser, session: SessionDep) -> list[BiomarkerOut]:
    """All the biomarkers in their usual order; a fixed, short list, so not paginated. Each says
    whether it is coded (D-145), so a screen can leave coded tests out where only numbers apply."""
    coded = set(session.scalars(select(CodedAnswer.biomarker_id).distinct()))
    return [biomarker_out(b).model_copy(update={"coded": b.id in coded})
            for b in session.scalars(select(Biomarker).order_by(Biomarker.display_order))]


@router.get("/insight-rules")
def list_insight_rules(user: AnyUser, session: SessionDep, include_retired: bool = False) -> list[InsightRuleOut]:
    """The current version of each rule; with include_retired, the versions it replaced too (D-111)."""
    query = select(InsightRule).order_by(InsightRule.code, InsightRule.version.desc())
    if not include_retired:
        query = query.where(InsightRule.retired_at.is_(None))
    return [InsightRuleOut.model_validate(r, from_attributes=True) for r in session.scalars(query)]
