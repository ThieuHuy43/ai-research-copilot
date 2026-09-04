import uuid
from pathlib import Path

import aiofiles
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.logging_config import get_logger
from app.models import Document, Project
from app.schemas import DocumentOut
from app.services.document_processor import DocumentValidationError, process_document, validate_upload

router = APIRouter(prefix="/api/projects/{project_id}/documents", tags=["documents"])
logger = get_logger(__name__)


async def _get_project_or_404(project_id: uuid.UUID, db: AsyncSession) -> Project:
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.post("", response_model=DocumentOut, status_code=201)
async def upload_document(
    project_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
) -> Document:
    await _get_project_or_404(project_id, db)
    settings = get_settings()

    contents = await file.read()
    try:
        file_type = validate_upload(file.filename or "upload", len(contents))
    except DocumentValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    project_dir = settings.storage_dir / str(project_id)
    project_dir.mkdir(parents=True, exist_ok=True)
    doc_id = uuid.uuid4()
    dest_path = project_dir / f"{doc_id}{Path(file.filename or '').suffix.lower()}"

    async with aiofiles.open(dest_path, "wb") as f:
        await f.write(contents)

    document = Document(
        id=doc_id,
        project_id=project_id,
        filename=file.filename or f"{doc_id}",
        file_type=file_type,
        storage_path=str(dest_path),
        processing_status="uploaded",
    )
    db.add(document)
    await db.commit()
    await db.refresh(document)

    logger.info("Uploaded document %s for project %s (%s)", document.id, project_id, document.filename)
    background_tasks.add_task(process_document, document.id)
    return document


@router.get("", response_model=list[DocumentOut])
async def list_documents(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[Document]:
    await _get_project_or_404(project_id, db)
    result = await db.execute(
        select(Document).where(Document.project_id == project_id).order_by(Document.created_at)
    )
    return list(result.scalars().all())


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(project_id: uuid.UUID, document_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Document:
    document = await db.get(Document, document_id)
    if document is None or document.project_id != project_id:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.post("/{document_id}/reprocess", response_model=DocumentOut)
async def reprocess_document(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> Document:
    document = await db.get(Document, document_id)
    if document is None or document.project_id != project_id:
        raise HTTPException(status_code=404, detail="Document not found")
    document.processing_status = "uploaded"
    document.error_message = None
    await db.commit()
    await db.refresh(document)
    background_tasks.add_task(process_document, document.id)
    return document
