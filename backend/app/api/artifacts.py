import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import ARTIFACT_TYPES, Artifact
from app.schemas import ArtifactOut

router = APIRouter(prefix="/api/projects/{project_id}/artifacts", tags=["artifacts"])


@router.get("", response_model=list[ArtifactOut])
async def list_artifacts(
    project_id: uuid.UUID,
    type: str | None = Query(default=None, description="Filter by artifact type"),
    db: AsyncSession = Depends(get_db),
) -> list[Artifact]:
    if type is not None and type not in ARTIFACT_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid type. Must be one of {ARTIFACT_TYPES}")
    stmt = select(Artifact).where(Artifact.project_id == project_id)
    if type:
        stmt = stmt.where(Artifact.type == type)
    stmt = stmt.order_by(Artifact.created_at.desc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.get("/{artifact_id}", response_model=ArtifactOut)
async def get_artifact(project_id: uuid.UUID, artifact_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Artifact:
    artifact = await db.get(Artifact, artifact_id)
    if artifact is None or artifact.project_id != project_id:
        raise HTTPException(status_code=404, detail="Artifact not found")
    return artifact
