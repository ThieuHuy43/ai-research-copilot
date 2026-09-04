"""Experiment CRUD, shared by the API and the agent tools."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models import Experiment, ExperimentResult
from app.services.hypotheses import get_hypothesis_by_ref

logger = get_logger(__name__)

EXPERIMENT_FIELDS = (
    "title",
    "objective",
    "hypothesis_refs",
    "type",
    "dataset",
    "baselines",
    "variables",
    "controlled_variables",
    "metrics",
    "configuration",
    "expected_observation",
    "quality_check_notes",
    "status",
)


async def list_experiments(db: AsyncSession, project_id: uuid.UUID) -> list[Experiment]:
    stmt = select(Experiment).where(Experiment.project_id == project_id).order_by(Experiment.created_at)
    return list((await db.execute(stmt)).scalars().all())


async def get_experiment_by_ref(db: AsyncSession, project_id: uuid.UUID, ref: str) -> Experiment | None:
    stmt = select(Experiment).where(Experiment.project_id == project_id, Experiment.ref == ref)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _next_ref(db: AsyncSession, project_id: uuid.UUID) -> str:
    existing = await list_experiments(db, project_id)
    n = 1
    for e in existing:
        if e.ref.startswith("EXP-") and e.ref[4:].isdigit():
            n = max(n, int(e.ref[4:]) + 1)
    return f"EXP-{n:03d}"


async def upsert_experiment(db: AsyncSession, project_id: uuid.UUID, data: dict) -> tuple[Experiment, list[str]]:
    """Create or update-by-ref. Returns (experiment, warnings) - warnings
    note any hypothesis_refs that don't exist yet (dropped, not hard-failed,
    so one bad ref doesn't block saving the rest of the plan).
    """
    warnings: list[str] = []
    hypothesis_refs = data.get("hypothesis_refs") or []
    valid_refs = []
    for ref in hypothesis_refs:
        if await get_hypothesis_by_ref(db, project_id, ref) is not None:
            valid_refs.append(ref)
        else:
            warnings.append(f"hypothesis_refs contained unknown ref '{ref}' - dropped.")
    data = {**data, "hypothesis_refs": valid_refs}

    ref = data.get("ref") or data.get("id")
    existing = await get_experiment_by_ref(db, project_id, ref) if ref else None

    if existing is None:
        new_ref = ref or await _next_ref(db, project_id)
        exp = Experiment(project_id=project_id, ref=new_ref, title=data.get("title", new_ref))
        for field in EXPERIMENT_FIELDS:
            if field in data and data[field] is not None:
                setattr(exp, field, data[field])
        db.add(exp)
        await db.commit()
        await db.refresh(exp)
        return exp, warnings

    for field in EXPERIMENT_FIELDS:
        if field in data and data[field] is not None:
            setattr(existing, field, data[field])
    await db.commit()
    await db.refresh(existing)
    return existing, warnings


async def list_results_for_experiment(db: AsyncSession, experiment_id: uuid.UUID) -> list[ExperimentResult]:
    stmt = (
        select(ExperimentResult)
        .where(ExperimentResult.experiment_id == experiment_id)
        .order_by(ExperimentResult.created_at)
    )
    return list((await db.execute(stmt)).scalars().all())
