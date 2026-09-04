"""Hypothesis CRUD, shared by the API (app/api/experiments.py, human review)
and the agent tools (app/agent/tools.py, generation/refinement)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models import HYPOTHESIS_USER_LOCKED_STATUSES, Hypothesis

logger = get_logger(__name__)

HYPOTHESIS_FIELDS = (
    "statement",
    "motivation",
    "assumptions",
    "independent_variables",
    "dependent_variables",
    "conditions",
    "expected_outcome",
    "potential_failure_scenario",
    "status",
    "testability_notes",
    "source",
)

# Fields a human-locked hypothesis (approved/rejected) still allows an agent
# to update without it counting as "silently overwriting a user decision" -
# notes and evidence-derived status are the point of the analysis stage;
# the statement/motivation/etc a user approved/rejected are not.
LOCKED_HYPOTHESIS_AGENT_WRITABLE_FIELDS = {"testability_notes", "status"}


async def list_hypotheses(db: AsyncSession, project_id: uuid.UUID) -> list[Hypothesis]:
    stmt = select(Hypothesis).where(Hypothesis.project_id == project_id).order_by(Hypothesis.created_at)
    return list((await db.execute(stmt)).scalars().all())


async def get_hypothesis_by_ref(db: AsyncSession, project_id: uuid.UUID, ref: str) -> Hypothesis | None:
    stmt = select(Hypothesis).where(Hypothesis.project_id == project_id, Hypothesis.ref == ref)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _next_ref(db: AsyncSession, project_id: uuid.UUID) -> str:
    existing = await list_hypotheses(db, project_id)
    n = 1
    for h in existing:
        if h.ref.startswith("H") and h.ref[1:].isdigit():
            n = max(n, int(h.ref[1:]) + 1)
    return f"H{n}"


async def upsert_hypothesis(
    db: AsyncSession, project_id: uuid.UUID, data: dict, *, actor: str = "agent"
) -> tuple[Hypothesis, list[str]]:
    """Create or update-by-ref. Returns (hypothesis, warnings) - warnings
    note any field the caller tried to change but was blocked from (locked
    status, agent-authored).
    """
    warnings: list[str] = []
    ref = data.get("ref") or data.get("id")
    existing = await get_hypothesis_by_ref(db, project_id, ref) if ref else None

    if existing is None:
        new_ref = ref or await _next_ref(db, project_id)
        hyp = Hypothesis(project_id=project_id, ref=new_ref, statement=data.get("statement", ""))
        for field in HYPOTHESIS_FIELDS:
            if field in data and data[field] is not None:
                setattr(hyp, field, data[field])
        db.add(hyp)
        await db.commit()
        await db.refresh(hyp)
        return hyp, warnings

    locked = actor == "agent" and existing.status in HYPOTHESIS_USER_LOCKED_STATUSES
    for field in HYPOTHESIS_FIELDS:
        if field not in data or data[field] is None:
            continue
        if locked and field not in LOCKED_HYPOTHESIS_AGENT_WRITABLE_FIELDS:
            warnings.append(
                f"{existing.ref} is user-{existing.status}; left '{field}' unchanged "
                "(ask the user explicitly to revise an approved/rejected hypothesis)."
            )
            continue
        setattr(existing, field, data[field])
    await db.commit()
    await db.refresh(existing)
    return existing, warnings
