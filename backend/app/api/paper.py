import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import client as agent_client
from app.agent.client import AgentExecutionError
from app.database import get_db
from app.logging_config import get_logger
from app.models import PAPER_SECTION_KEYS
from app.schemas import (
    AgentRunResponse,
    ArtifactOut,
    ClaimOut,
    FigureOut,
    PaperSectionOut,
    ReReviewRequest,
    ReviewIssueOut,
    ReviewOut,
    ReviewRunRequest,
    RevisionTaskOut,
    RevisionTaskUpdate,
    TableOut,
)
from app.services.claims import get_claim_by_ref, list_claims
from app.services.figures import get_figure_by_ref, list_figures
from app.services.paper import (
    assemble_paper_draft,
    get_paper_section,
    get_section_history,
    list_paper_sections,
)
from app.services.review import get_review_by_ref, list_review_issues, list_reviews
from app.services.revision import create_tasks_from_review, list_revision_tasks, update_task_status
from app.services.tables import get_table_by_ref, list_tables

router = APIRouter(prefix="/api/projects/{project_id}", tags=["paper"])
logger = get_logger(__name__)


def _agent_error(project_id: uuid.UUID, exc: AgentExecutionError) -> HTTPException:
    logger.error("Agent execution failed for project %s: %s", project_id, exc)
    return HTTPException(status_code=502, detail=f"Research agent failed: {exc}")


# --- Figures ---


@router.post("/figures", response_model=AgentRunResponse)
async def generate_figure(project_id: uuid.UUID, experiment_ref: str | None = None) -> AgentRunResponse:
    try:
        result = await agent_client.run_figure_planning(project_id, experiment_ref)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.get("/figures", response_model=list[FigureOut])
async def list_project_figures(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await list_figures(db, project_id)


async def _get_figure_or_404(project_id: uuid.UUID, ref: str, db: AsyncSession):
    figure = await get_figure_by_ref(db, project_id, ref)
    if figure is None:
        raise HTTPException(status_code=404, detail="Figure not found")
    return figure


@router.get("/figures/{ref}", response_model=FigureOut)
async def get_figure(project_id: uuid.UUID, ref: str, db: AsyncSession = Depends(get_db)):
    return await _get_figure_or_404(project_id, ref, db)


@router.get("/figures/{ref}/image")
async def get_figure_image(
    project_id: uuid.UUID, ref: str, format: str = Query(default="png", pattern="^(png|pdf)$"), db: AsyncSession = Depends(get_db)
):
    figure = await _get_figure_or_404(project_id, ref, db)
    path = figure.png_path if format == "png" else figure.pdf_path
    if not path:
        raise HTTPException(status_code=404, detail=f"No {format} rendered for this figure")
    return FileResponse(path, media_type="image/png" if format == "png" else "application/pdf")


# --- Tables ---


@router.post("/tables", response_model=AgentRunResponse)
async def generate_table(project_id: uuid.UUID, table_type: str | None = None) -> AgentRunResponse:
    try:
        result = await agent_client.run_table_generation(project_id, table_type)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.get("/tables", response_model=list[TableOut])
async def list_project_tables(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await list_tables(db, project_id)


@router.get("/tables/{ref}", response_model=TableOut)
async def get_table(project_id: uuid.UUID, ref: str, db: AsyncSession = Depends(get_db)):
    table = await get_table_by_ref(db, project_id, ref)
    if table is None:
        raise HTTPException(status_code=404, detail="Table not found")
    return table


# --- Paper outline / sections / draft ---


@router.post("/paper/outline", response_model=AgentRunResponse)
async def generate_paper_outline(project_id: uuid.UUID) -> AgentRunResponse:
    try:
        result = await agent_client.run_paper_outline(project_id)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.get("/paper/sections", response_model=list[PaperSectionOut])
async def list_sections(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await list_paper_sections(db, project_id)


@router.post("/paper/sections/{section_key}", response_model=AgentRunResponse)
async def write_section(project_id: uuid.UUID, section_key: str, instruction: str | None = None) -> AgentRunResponse:
    if section_key not in PAPER_SECTION_KEYS:
        raise HTTPException(status_code=400, detail=f"Unknown section_key. Must be one of {PAPER_SECTION_KEYS}")
    try:
        result = await agent_client.run_paper_section(project_id, section_key, instruction)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.get("/paper/sections/{section_key}/history", response_model=list[ArtifactOut])
async def section_history(project_id: uuid.UUID, section_key: str, db: AsyncSession = Depends(get_db)):
    section = await get_paper_section(db, project_id, section_key)
    if section is None:
        raise HTTPException(status_code=404, detail="Section not found")
    return await get_section_history(db, project_id, section_key)


@router.post("/paper/sections/{section_key}/revise", response_model=AgentRunResponse)
async def revise_section(project_id: uuid.UUID, section_key: str, task_refs: list[str]) -> AgentRunResponse:
    if not task_refs:
        raise HTTPException(status_code=400, detail="task_refs is required")
    try:
        result = await agent_client.run_targeted_revision(project_id, section_key, task_refs)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.post("/paper/draft", response_model=ArtifactOut)
async def build_draft(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    artifact, warnings = await assemble_paper_draft(db, project_id)
    if warnings:
        logger.info("Paper draft assembly warnings for %s: %s", project_id, warnings)
    return artifact


@router.get("/paper/draft", response_model=ArtifactOut | None)
async def get_latest_draft(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select

    from app.models import Artifact

    stmt = (
        select(Artifact)
        .where(Artifact.project_id == project_id, Artifact.type == "paper_draft")
        .order_by(Artifact.created_at.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


# --- Claims ---


@router.post("/paper/claims", response_model=AgentRunResponse)
async def extract_claims(project_id: uuid.UUID, section_key: str) -> AgentRunResponse:
    try:
        result = await agent_client.run_claim_extraction(project_id, section_key)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.get("/claims", response_model=list[ClaimOut])
async def list_project_claims(project_id: uuid.UUID, section_key: str | None = None, db: AsyncSession = Depends(get_db)):
    return await list_claims(db, project_id, section_key)


@router.get("/claims/{ref}", response_model=ClaimOut)
async def get_claim(project_id: uuid.UUID, ref: str, db: AsyncSession = Depends(get_db)):
    claim = await get_claim_by_ref(db, project_id, ref)
    if claim is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    return claim


@router.post("/claims/{ref}/verify", response_model=AgentRunResponse)
async def verify_claim_endpoint(project_id: uuid.UUID, ref: str) -> AgentRunResponse:
    """Runs the independent Integrity Agent pass (research-integrity skill),
    which itself calls the deterministic verify_claim tool - not a plain
    endpoint, because judging whether evidence genuinely supports a claim
    is exactly the kind of thing that needs the agent's reading, not just
    an existence check."""
    try:
        result = await agent_client.run_claim_verification(project_id, ref)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


# --- Reviews / issues / revision tasks ---


@router.post("/reviews", response_model=AgentRunResponse)
async def run_review(project_id: uuid.UUID, payload: ReviewRunRequest) -> AgentRunResponse:
    try:
        result = await agent_client.run_paper_review(project_id, payload.reviewer_mode)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.get("/reviews", response_model=list[ReviewOut])
async def list_project_reviews(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await list_reviews(db, project_id)


async def _get_review_or_404(project_id: uuid.UUID, ref: str, db: AsyncSession):
    review = await get_review_by_ref(db, project_id, ref)
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found")
    return review


@router.get("/reviews/{ref}", response_model=ReviewOut)
async def get_review(project_id: uuid.UUID, ref: str, db: AsyncSession = Depends(get_db)):
    return await _get_review_or_404(project_id, ref, db)


@router.get("/reviews/{ref}/issues", response_model=list[ReviewIssueOut])
async def get_review_issues_endpoint(project_id: uuid.UUID, ref: str, db: AsyncSession = Depends(get_db)):
    await _get_review_or_404(project_id, ref, db)
    return await list_review_issues(db, project_id, ref)


@router.post("/reviews/{ref}/revision-tasks", response_model=list[RevisionTaskOut])
async def make_revision_tasks(project_id: uuid.UUID, ref: str, db: AsyncSession = Depends(get_db)):
    review = await _get_review_or_404(project_id, ref, db)
    return await create_tasks_from_review(db, project_id, review.id)


@router.post("/reviews/{ref}/re-review", response_model=AgentRunResponse)
async def re_review(project_id: uuid.UUID, ref: str, payload: ReReviewRequest, db: AsyncSession = Depends(get_db)) -> AgentRunResponse:
    await _get_review_or_404(project_id, ref, db)
    try:
        result = await agent_client.run_re_review(project_id, ref, payload.issue_refs)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.get("/revision-tasks", response_model=list[RevisionTaskOut])
async def list_project_revision_tasks(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await list_revision_tasks(db, project_id)


@router.patch("/revision-tasks/{ref}", response_model=RevisionTaskOut)
async def update_revision_task(project_id: uuid.UUID, ref: str, payload: RevisionTaskUpdate, db: AsyncSession = Depends(get_db)):
    task = await update_task_status(db, project_id, ref, payload.status)
    if task is None:
        raise HTTPException(status_code=404, detail="Revision task not found")
    return task
