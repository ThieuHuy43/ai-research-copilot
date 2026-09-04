import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import client as agent_client
from app.agent.client import AgentExecutionError
from app.database import get_db
from app.logging_config import get_logger
from app.models import Artifact, Document
from app.schemas import AgentRunResponse, HypothesisRefineRequest, ResearchStateOut, SelectIdeaRequest
from app.services.audit_log import log_event
from app.services.research_state import ensure_stable_ids, get_or_create_research_state

router = APIRouter(prefix="/api/projects/{project_id}", tags=["research"])
logger = get_logger(__name__)


def _agent_error(project_id: uuid.UUID, exc: AgentExecutionError) -> HTTPException:
    logger.error("Agent execution failed for project %s: %s", project_id, exc)
    return HTTPException(status_code=502, detail=f"Research agent failed: {exc}")


@router.get("/state", response_model=ResearchStateOut)
async def get_state(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> ResearchStateOut:
    state = await get_or_create_research_state(db, project_id)
    return ResearchStateOut.model_validate(state)


@router.post("/documents/{document_id}/analyze", response_model=AgentRunResponse)
async def analyze_document(
    project_id: uuid.UUID, document_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> AgentRunResponse:
    document = await db.get(Document, document_id)
    if document is None or document.project_id != project_id:
        raise HTTPException(status_code=404, detail="Document not found")
    if document.processing_status != "processed":
        raise HTTPException(
            status_code=409, detail=f"Document is not processed yet (status={document.processing_status})"
        )
    try:
        result = await agent_client.analyze_document(project_id, document_id)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.post("/literature-survey", response_model=AgentRunResponse)
async def literature_survey(project_id: uuid.UUID) -> AgentRunResponse:
    try:
        result = await agent_client.run_literature_survey(project_id)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.post("/research-gaps", response_model=AgentRunResponse)
async def research_gaps(project_id: uuid.UUID) -> AgentRunResponse:
    try:
        result = await agent_client.run_research_gap_analysis(project_id)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.post("/ideas", response_model=AgentRunResponse)
async def generate_ideas(project_id: uuid.UUID) -> AgentRunResponse:
    try:
        result = await agent_client.run_idea_generation(project_id)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.post("/ideas/select", response_model=ResearchStateOut)
async def select_idea(
    project_id: uuid.UUID, payload: SelectIdeaRequest, db: AsyncSession = Depends(get_db)
) -> ResearchStateOut:
    state = await get_or_create_research_state(db, project_id)
    # Defensive: ideas saved before ids existed (or by an older agent run) may lack one.
    ideas = ensure_stable_ids(state.research_ideas, "IDEA")
    if not (0 <= payload.idea_index < len(ideas)):
        raise HTTPException(status_code=400, detail="idea_index out of range")

    idea = ideas[payload.idea_index]
    state.research_ideas = ideas
    state.selected_idea = {
        **idea,
        "selected_by": "user",
        "selected_at": datetime.now(timezone.utc).isoformat(),
        "source_idea_id": idea.get("id"),
    }
    state.current_stage = "idea_selected"

    db.add(
        Artifact(
            project_id=project_id,
            type="selected_research_idea",
            title=f"Selected Idea: {idea.get('idea', 'Untitled')}",
            content=idea.get("proposed_approach") or idea.get("idea", ""),
            source_references=[idea.get("id")] if idea.get("id") else [],
            created_by="user",
        )
    )
    await log_event(db, project_id, "idea_selected", f"Selected idea {idea.get('id', '?')}: {idea.get('idea', 'Untitled')[:100]}", ref=idea.get("id", ""))

    await db.commit()
    await db.refresh(state)
    return ResearchStateOut.model_validate(state)


@router.post("/hypotheses", response_model=AgentRunResponse)
async def generate_hypotheses(project_id: uuid.UUID) -> AgentRunResponse:
    try:
        result = await agent_client.run_hypothesis_generation(project_id)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.post("/hypotheses/{hypothesis_ref}/refine", response_model=AgentRunResponse)
async def refine_hypothesis(project_id: uuid.UUID, hypothesis_ref: str, payload: HypothesisRefineRequest) -> AgentRunResponse:
    try:
        result = await agent_client.refine_hypothesis(project_id, hypothesis_ref, payload.feedback)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.post("/methodology", response_model=AgentRunResponse)
async def generate_methodology(project_id: uuid.UUID) -> AgentRunResponse:
    try:
        result = await agent_client.run_methodology_design(project_id)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.post("/experiments", response_model=AgentRunResponse)
async def generate_experiment_plan(project_id: uuid.UUID) -> AgentRunResponse:
    try:
        result = await agent_client.run_experiment_planning(project_id)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)


@router.post("/analysis", response_model=AgentRunResponse)
async def run_analysis(project_id: uuid.UUID) -> AgentRunResponse:
    try:
        result = await agent_client.run_result_analysis(project_id)
    except AgentExecutionError as exc:
        raise _agent_error(project_id, exc) from exc
    return AgentRunResponse(response=result.text)
