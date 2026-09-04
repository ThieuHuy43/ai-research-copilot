"""Citation CRUD + retrieval-based verification (spec §19-20).

Verification never uses title-similarity guessing - it retrieves actual
passages from the linked document via the same pgvector search Phase 1
chat/analysis already uses, and requires a real passage match. A citation
to literature not uploaded to the project has nothing to check against and
stays honestly `unverified` - no external bibliographic API call is made
in this phase (see docs/phase-4-design.md §9/§21).
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.services.retrieval import search_project_chunks

logger = get_logger(__name__)

# Cosine-similarity thresholds for classifying a retrieved passage's match
# to the cited text - empirically calibrated against this app's actual
# fastembed/bge-small setup (see tests/test_phase4_rebuttal_citations_audit.py):
# a genuine near-verbatim passage from the source document scored ~0.87-0.94,
# while unrelated gibberish text still scored ~0.57-0.60 against the same
# document's chunks (query/passage embedding asymmetry inflates the floor -
# there is no near-zero baseline to rely on). Thresholds sit clearly between
# those two empirical clusters, not picked from a generic prior.
_VERIFIED_THRESHOLD = 0.8
_PARTIAL_THRESHOLD = 0.65


async def list_citations(db: AsyncSession, project_id: uuid.UUID):
    from app.models import Citation

    stmt = select(Citation).where(Citation.project_id == project_id).order_by(Citation.created_at)
    return list((await db.execute(stmt)).scalars().all())


async def get_citation_by_ref(db: AsyncSession, project_id: uuid.UUID, ref: str):
    from app.models import Citation

    stmt = select(Citation).where(Citation.project_id == project_id, Citation.ref == ref)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _next_ref(db: AsyncSession, project_id: uuid.UUID) -> str:
    existing = await list_citations(db, project_id)
    n = 1
    for c in existing:
        if c.ref.startswith("CIT-") and c.ref[4:].isdigit():
            n = max(n, int(c.ref[4:]) + 1)
    return f"CIT-{n:03d}"


async def save_citation(db: AsyncSession, project_id: uuid.UUID, data: dict):
    from app.models import Citation

    ref = data.get("ref")
    existing = await get_citation_by_ref(db, project_id, ref) if ref else None
    if existing is not None:
        for field in ("paper", "authors", "year", "source_identifier", "relevant_passage", "source_document_id"):
            if field in data and data[field] is not None:
                setattr(existing, field, data[field])
        citation = existing
    else:
        citation = Citation(
            project_id=project_id,
            ref=ref or await _next_ref(db, project_id),
            paper=data.get("paper", ""),
            authors=data.get("authors", []),
            year=data.get("year"),
            source_identifier=data.get("source_identifier", ""),
            relevant_passage=data.get("relevant_passage", ""),
            source_document_id=data.get("source_document_id"),
        )
        db.add(citation)
        await db.flush()
    await db.commit()
    await db.refresh(citation)
    return citation


async def verify_citation(db: AsyncSession, project_id: uuid.UUID, ref: str):
    citation = await get_citation_by_ref(db, project_id, ref)
    if citation is None:
        return None, f"No citation with ref '{ref}'."

    if citation.source_document_id is None:
        citation.verification_status = "unverified"
        await db.commit()
        await db.refresh(citation)
        return citation, "No linked uploaded document - cannot verify against project content; left as unverified."

    query = citation.relevant_passage or citation.paper
    results = await search_project_chunks(db, project_id, query, top_k=3, document_id=citation.source_document_id)
    if not results:
        citation.verification_status = "missing"
        note = "No passages found in the linked document matching this citation."
    else:
        best = results[0]
        if best["relevance"] >= _VERIFIED_THRESHOLD:
            citation.verification_status = "verified"
            note = f"Matched passage (relevance {best['relevance']}) on page {best.get('page_number')}."
        elif best["relevance"] >= _PARTIAL_THRESHOLD:
            citation.verification_status = "partially_verified"
            note = f"Weak passage match (relevance {best['relevance']}) - review manually."
        else:
            citation.verification_status = "unverified"
            note = f"Best match too weak (relevance {best['relevance']}) to confirm."

    await db.commit()
    await db.refresh(citation)
    logger.info("Verified citation %s for project %s -> %s", ref, project_id, citation.verification_status)
    return citation, note


__all__ = ["list_citations", "get_citation_by_ref", "save_citation", "verify_citation"]
