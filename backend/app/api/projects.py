import shutil
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.logging_config import get_logger
from app.models import Artifact, Document, Project
from app.schemas import ProjectCreate, ProjectDashboard, ProjectOut
from app.services.research_state import get_or_create_research_state

router = APIRouter(prefix="/api/projects", tags=["projects"])
logger = get_logger(__name__)


@router.post("", response_model=ProjectOut, status_code=201)
async def create_project(payload: ProjectCreate, db: AsyncSession = Depends(get_db)) -> Project:
    project = Project(
        name=payload.name,
        research_topic=payload.research_topic,
        description=payload.description,
        target_venue=payload.target_venue,
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)
    await get_or_create_research_state(db, project.id)
    logger.info("Created project %s (%s)", project.id, project.name)
    return project


@router.get("", response_model=list[ProjectOut])
async def list_projects(db: AsyncSession = Depends(get_db)) -> list[Project]:
    result = await db.execute(select(Project).order_by(Project.created_at.desc()))
    return list(result.scalars().all())


async def _get_project_or_404(project_id: uuid.UUID, db: AsyncSession) -> Project:
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.get("/{project_id}", response_model=ProjectDashboard)
async def get_project_dashboard(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> ProjectDashboard:
    project = await _get_project_or_404(project_id, db)
    state = await get_or_create_research_state(db, project_id)

    docs_result = await db.execute(
        select(Document).where(Document.project_id == project_id).order_by(Document.created_at)
    )
    artifacts_result = await db.execute(
        select(Artifact).where(Artifact.project_id == project_id).order_by(Artifact.created_at.desc())
    )

    return ProjectDashboard(
        project=ProjectOut.model_validate(project),
        documents=list(docs_result.scalars().all()),
        artifacts=list(artifacts_result.scalars().all()),
        research_state=state,
    )


@router.delete("/{project_id}", status_code=204)
async def delete_project(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> None:
    project = await _get_project_or_404(project_id, db)
    await db.delete(project)
    await db.commit()

    project_dir = get_settings().storage_dir / str(project_id)
    if project_dir.exists():
        shutil.rmtree(project_dir, ignore_errors=True)

    logger.info("Deleted project %s", project_id)
