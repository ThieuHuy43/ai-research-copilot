"""Semantic retrieval over a project's indexed document chunks (pgvector)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document, DocumentChunk
from app.services.embeddings import embed_query


async def search_project_chunks(
    db: AsyncSession,
    project_id: uuid.UUID,
    query: str,
    top_k: int = 8,
    document_id: uuid.UUID | None = None,
) -> list[dict]:
    query_vector = await embed_query(query)

    stmt = (
        select(
            DocumentChunk,
            Document.filename,
            DocumentChunk.embedding.cosine_distance(query_vector).label("distance"),
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(DocumentChunk.project_id == project_id)
        .where(Document.processing_status == "processed")
    )
    if document_id is not None:
        stmt = stmt.where(DocumentChunk.document_id == document_id)
    stmt = stmt.order_by("distance").limit(top_k)

    rows = (await db.execute(stmt)).all()
    return [
        {
            "document_id": str(chunk.document_id),
            "filename": filename,
            "page_number": chunk.page_number,
            "section": chunk.section,
            "text": chunk.text,
            "relevance": round(1 - float(distance), 4),
        }
        for chunk, filename, distance in rows
    ]


async def list_project_documents(db: AsyncSession, project_id: uuid.UUID) -> list[Document]:
    stmt = select(Document).where(Document.project_id == project_id).order_by(Document.created_at)
    return list((await db.execute(stmt)).scalars().all())


async def get_document_full_text(db: AsyncSession, document_id: uuid.UUID) -> str:
    stmt = (
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index)
    )
    chunks = (await db.execute(stmt)).scalars().all()
    return "\n\n".join(c.text for c in chunks)
