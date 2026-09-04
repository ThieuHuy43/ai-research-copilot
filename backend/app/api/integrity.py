import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import client as agent_client
from app.agent.client import AgentExecutionError
from app.database import get_db
from app.logging_config import get_logger
from app.schemas import (
    AgentRunResponse,
    ArtifactOut,
    ArtifactVersionCompareOut,
    AuditEventOut,
    CitationCreate,
    CitationOut,
    EvidenceGraphOut,
    IntegrityReportOut,
    RebuttalCommentCreate,
    RebuttalCommentOut,
    RebuttalStatusUpdate,
    StaleEntryOut,
    SubmissionCheckOut,
    SubmissionCheckRequest,
    UserOverrideCreate,
    UserOverrideOut,
    VenueOut,
    VenueSelectRequest,
)
from app.services.artifact_versions import compare_versions, get_version_history, restore_version
from app.services.audit_log import list_audit_log, log_event
from app.services.citations import list_citations, save_citation, verify_citation
from app.services.evidence_graph import build_evidence_graph, get_node_subtree
from app.services.overrides import create_override, list_overrides
from app.services.rebuttal import (
    get_rebuttal_comment_by_ref,
    import_comment,
    list_rebuttal_comments,
    update_status as update_rebuttal_status,
)
from app.services.staleness import compute_staleness
from app.services.submission_readiness import compute_snapshot, run_submission_check
from app.venue_registry import list_venues

router = APIRouter(prefix="/api/projects/{project_id}", tags=["integrity"])
logger = get_logger(__name__)


def _agent_error(project_id: uuid.UUID, exc: AgentExecutionError) -> HTTPException:
    logger.error("Agent execution failed for project %s: %s", project_id, exc)
    return HTTPException(status_code=502, detail=f"Research agent failed: {exc}")


async def _resolve_venue_param(db: AsyncSession, project_id: uuid.UUID, venue: str | None) -> str | None:
    """Callers may omit `venue` expecting the project's own target_venue to
    apply (that's what "select a venue" means) - only a real project.target_venue
    of None means "no venue" (never treated as CVPR by accident)."""
    if venue is not None:
        return venue
    from app.models import Project

    project = await db.get(Project, project_id)
    return project.target_venue if project else None


# --- Evidence graph ---


@router.get("/evidence", response_model=EvidenceGraphOut)
async def get_evidence_graph(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    graph = await build_evidence_graph(db, project_id)
    return EvidenceGraphOut(nodes=graph.nodes, edges=graph.edges)


@router.get("/evidence/{node_id}", response_model=EvidenceGraphOut)
async def get_evidence_node(project_id: uuid.UUID, node_id: str, hops: int = 2, db: AsyncSession = Depends(get_db)):
    graph = await get_node_subtree(db, project_id, node_id, hops=hops)
    if not graph.nodes:
        raise HTTPException(status_code=404, detail="No evidence graph node with that id")
    return EvidenceGraphOut(nodes=graph.nodes, edges=graph.edges)


# --- Artifact versions ---


@router.get("/artifacts/{artifact_id}/versions", response_model=list[ArtifactOut])
async def artifact_versions(project_id: uuid.UUID, artifact_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    history = await get_version_history(db, project_id, artifact_id)
    if not history:
        raise HTTPException(status_code=404, detail="Artifact not found")
    return history


@router.get("/artifacts/{artifact_id}/versions/compare", response_model=ArtifactVersionCompareOut)
async def compare_artifact_versions(project_id: uuid.UUID, artifact_id: uuid.UUID, a: uuid.UUID, b: uuid.UUID, db: AsyncSession = Depends(get_db)):
    history = await get_version_history(db, project_id, artifact_id)
    by_id = {art.id: art for art in history}
    if a not in by_id or b not in by_id:
        raise HTTPException(status_code=404, detail="One or both versions not found in this artifact's history")
    return compare_versions(by_id[a], by_id[b])


@router.post("/artifacts/{artifact_id}/versions/restore", response_model=ArtifactOut)
async def restore_artifact_version(project_id: uuid.UUID, artifact_id: uuid.UUID, target_version_artifact_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    try:
        return await restore_version(db, project_id, artifact_id, target_version_artifact_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- Staleness ---


@router.get("/staleness", response_model=list[StaleEntryOut])
async def get_staleness(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    entries = await compute_staleness(db, project_id)
    return [StaleEntryOut(ref=e.ref, type=e.type, status=e.status, stale_because=e.stale_because) for e in entries]


# --- Venues ---


@router.get("/venues", response_model=list[VenueOut])
async def get_venues(project_id: uuid.UUID):
    return [
        VenueOut(key=v.key, display_name=v.display_name, type=v.type, field=v.field, writing_skill=v.writing_skill, review_skill=v.review_skill, source=v.source)
        for v in list_venues()
    ]


@router.post("/venue")
async def select_venue(project_id: uuid.UUID, payload: VenueSelectRequest, db: AsyncSession = Depends(get_db)):
    from app.models import Project

    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    project.target_venue = payload.target_venue
    await log_event(db, project_id, "venue_selected", f"Target venue set to '{payload.target_venue or '(none)'}'", ref=payload.target_venue or "")
    await db.commit()
    from app.services.venue_router import venue_status

    return venue_status(payload.target_venue)


# --- Citations ---


@router.get("/citations", response_model=list[CitationOut])
async def get_citations(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await list_citations(db, project_id)


@router.post("/citations", response_model=CitationOut, status_code=201)
async def create_citation(project_id: uuid.UUID, payload: CitationCreate, db: AsyncSession = Depends(get_db)):
    return await save_citation(db, project_id, payload.model_dump(exclude_none=True))


@router.post("/citations/{ref}/verify", response_model=CitationOut)
async def verify_citation_endpoint(project_id: uuid.UUID, ref: str, db: AsyncSession = Depends(get_db)):
    """Deterministic - retrieves real passages from the linked document and
    checks for a match, no agent call needed (see docs/phase-4-design.md §9)."""
    citation, note = await verify_citation(db, project_id, ref)
    if citation is None:
        raise HTTPException(status_code=404, detail=note)
    logger.info("Citation %s verify: %s", ref, note)
    return citation


# --- Submission readiness / integrity report ---


@router.post("/submission-check", response_model=SubmissionCheckOut)
async def create_submission_check(project_id: uuid.UUID, payload: SubmissionCheckRequest, db: AsyncSession = Depends(get_db)):
    venue = await _resolve_venue_param(db, project_id, payload.venue)
    return await run_submission_check(db, project_id, venue)


@router.get("/submission-check", response_model=list[SubmissionCheckOut])
async def list_submission_checks(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select

    from app.models import SubmissionCheck

    stmt = select(SubmissionCheck).where(SubmissionCheck.project_id == project_id).order_by(SubmissionCheck.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())


@router.get("/integrity-report", response_model=IntegrityReportOut)
async def integrity_report(project_id: uuid.UUID, venue: str | None = None, db: AsyncSession = Depends(get_db)):
    venue = await _resolve_venue_param(db, project_id, venue)
    snapshot = await compute_snapshot(db, project_id, venue)
    return IntegrityReportOut(
        readiness_status=snapshot.readiness_status,
        blockers=snapshot.blockers,
        warnings=snapshot.warnings,
        scientific_integrity=snapshot.scientific_integrity,
        evidence_coverage=snapshot.evidence_coverage,
        citation_verification=snapshot.citation_verification,
        paper_consistency=snapshot.paper_consistency,
        review_resolution=snapshot.review_resolution,
        venue_compliance=snapshot.venue_compliance,
    )


# --- User overrides ---


@router.post("/overrides", response_model=UserOverrideOut, status_code=201)
async def create_override_endpoint(project_id: uuid.UUID, payload: UserOverrideCreate, db: AsyncSession = Depends(get_db)):
    return await create_override(db, project_id, payload.target_type, payload.target_ref, payload.reason)


@router.get("/overrides", response_model=list[UserOverrideOut])
async def get_overrides(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await list_overrides(db, project_id)


# --- Rebuttal ---


@router.get("/rebuttal-comments", response_model=list[RebuttalCommentOut])
async def get_rebuttal_comments(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await list_rebuttal_comments(db, project_id)


@router.post("/rebuttal-comments", response_model=RebuttalCommentOut, status_code=201)
async def create_rebuttal_comment(project_id: uuid.UUID, payload: RebuttalCommentCreate, db: AsyncSession = Depends(get_db)):
    return await import_comment(db, project_id, payload.model_dump())


@router.post("/rebuttal-comments/{ref}/draft", response_model=AgentRunResponse)
async def draft_rebuttal(project_id: uuid.UUID, ref: str, db: AsyncSession = Depends(get_db)):
    comment = await get_rebuttal_comment_by_ref(db, project_id, ref)
    if comment is None:
        raise HTTPException(status_code=404, detail="Rebuttal comment not found")
    try:
        result = await agent_client.run_rebuttal_draft(project_id, ref)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.patch("/rebuttal-comments/{ref}", response_model=RebuttalCommentOut)
async def update_rebuttal_comment_status(project_id: uuid.UUID, ref: str, payload: RebuttalStatusUpdate, db: AsyncSession = Depends(get_db)):
    comment = await update_rebuttal_status(db, project_id, ref, payload.status)
    if comment is None:
        raise HTTPException(status_code=404, detail="Rebuttal comment not found")
    return comment


# --- Audit log ---


@router.get("/audit-log", response_model=list[AuditEventOut])
async def get_audit_log(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await list_audit_log(db, project_id)
