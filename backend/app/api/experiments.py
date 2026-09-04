import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.logging_config import get_logger
from app.models import Experiment, ExperimentResult, Hypothesis, ResultAnalysis
from app.schemas import (
    ExperimentOut,
    ExperimentResultOut,
    HypothesisOut,
    HypothesisUpdate,
    ResultAnalysisOut,
)
from app.services.audit_log import log_event
from app.services.experiment_results import ResultFileError, ingest_result_upload
from app.services.experiments import get_experiment_by_ref, list_experiments, list_results_for_experiment
from app.services.hypotheses import get_hypothesis_by_ref, list_hypotheses

router = APIRouter(prefix="/api/projects/{project_id}", tags=["experiments"])
logger = get_logger(__name__)


@router.get("/hypotheses", response_model=list[HypothesisOut])
async def list_project_hypotheses(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[Hypothesis]:
    return await list_hypotheses(db, project_id)


@router.patch("/hypotheses/{hypothesis_ref}", response_model=HypothesisOut)
async def review_hypothesis(
    project_id: uuid.UUID, hypothesis_ref: str, payload: HypothesisUpdate, db: AsyncSession = Depends(get_db)
) -> Hypothesis:
    hyp = await get_hypothesis_by_ref(db, project_id, hypothesis_ref)
    if hyp is None:
        raise HTTPException(status_code=404, detail="Hypothesis not found")
    for field in ("status", "statement", "motivation", "expected_outcome"):
        value = getattr(payload, field)
        if value is not None:
            setattr(hyp, field, value)
    event_type = {"approved": "hypothesis_approved", "rejected": "hypothesis_rejected"}.get(payload.status, "hypothesis_reviewed")
    await log_event(db, project_id, event_type, f"Hypothesis {hyp.ref} -> status={hyp.status}", ref=hyp.ref)
    await db.commit()
    await db.refresh(hyp)
    logger.info("Hypothesis %s (%s) reviewed by user -> status=%s", hyp.ref, project_id, hyp.status)
    return hyp


@router.get("/experiments", response_model=list[ExperimentOut])
async def list_project_experiments(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[Experiment]:
    return await list_experiments(db, project_id)


async def _get_project_experiment_or_404(project_id: uuid.UUID, experiment_ref: str, db: AsyncSession) -> Experiment:
    experiment = await get_experiment_by_ref(db, project_id, experiment_ref)
    if experiment is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    return experiment


@router.post("/experiments/{experiment_ref}/results", response_model=ExperimentResultOut, status_code=201)
async def upload_experiment_result(
    project_id: uuid.UUID, experiment_ref: str, file: UploadFile, db: AsyncSession = Depends(get_db)
) -> ExperimentResult:
    experiment = await _get_project_experiment_or_404(project_id, experiment_ref, db)
    content = await file.read()
    try:
        result = await ingest_result_upload(db, project_id, experiment, file.filename or "upload", content)
    except ResultFileError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@router.get("/results", response_model=list[ExperimentResultOut])
async def list_project_results(
    project_id: uuid.UUID, experiment_ref: str | None = None, db: AsyncSession = Depends(get_db)
) -> list[ExperimentResult]:
    if experiment_ref:
        experiment = await _get_project_experiment_or_404(project_id, experiment_ref, db)
        return await list_results_for_experiment(db, experiment.id)
    stmt = select(ExperimentResult).where(ExperimentResult.project_id == project_id).order_by(ExperimentResult.created_at)
    return list((await db.execute(stmt)).scalars().all())


@router.get("/results/{result_id}", response_model=ExperimentResultOut)
async def get_result(project_id: uuid.UUID, result_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> ExperimentResult:
    result = await db.get(ExperimentResult, result_id)
    if result is None or result.project_id != project_id:
        raise HTTPException(status_code=404, detail="Result not found")
    return result


@router.post("/results/{result_id}/validate", response_model=ExperimentResultOut)
async def revalidate_result(
    project_id: uuid.UUID, result_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> ExperimentResult:
    """Re-run the deterministic validation checks (app/services/result_validation.py)
    against the already-stored raw_data, e.g. after the experiment's declared
    metrics changed."""
    from app.services.result_validation import ParsedResult, validate_parsed_result

    result = await db.get(ExperimentResult, result_id)
    if result is None or result.project_id != project_id:
        raise HTTPException(status_code=404, detail="Result not found")
    experiment = await db.get(Experiment, result.experiment_id)
    parsed = ParsedResult(schema=result.detected_schema, rows=result.raw_data)
    outcome = validate_parsed_result(parsed, expected_metrics=experiment.metrics if experiment else None)
    result.validation_status = outcome.status
    result.validation_messages = outcome.messages
    await db.commit()
    await db.refresh(result)
    return result


@router.get("/analysis", response_model=list[ResultAnalysisOut])
async def list_project_analyses(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[ResultAnalysis]:
    stmt = select(ResultAnalysis).where(ResultAnalysis.project_id == project_id).order_by(ResultAnalysis.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())
