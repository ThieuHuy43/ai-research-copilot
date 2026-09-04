"""Rebuttal comment CRUD (spec §35-38). Importing a comment is plain text
entry - no parsing magic, the researcher pastes what the reviewer wrote.
Drafting a response is the one agent-touched step (see the
rebuttal-assistant skill), and even then only response_strategy/
response_draft/evidence/paper_change_required are agent-writable - the
comment text itself is never rewritten.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models import RebuttalComment

logger = get_logger(__name__)


async def list_rebuttal_comments(db: AsyncSession, project_id: uuid.UUID) -> list[RebuttalComment]:
    stmt = select(RebuttalComment).where(RebuttalComment.project_id == project_id).order_by(RebuttalComment.created_at)
    return list((await db.execute(stmt)).scalars().all())


async def get_rebuttal_comment_by_ref(db: AsyncSession, project_id: uuid.UUID, ref: str) -> RebuttalComment | None:
    stmt = select(RebuttalComment).where(RebuttalComment.project_id == project_id, RebuttalComment.ref == ref)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _next_ref(db: AsyncSession, project_id: uuid.UUID) -> str:
    existing = await list_rebuttal_comments(db, project_id)
    n = 1
    for c in existing:
        if c.ref.startswith("RB-") and c.ref[3:].isdigit():
            n = max(n, int(c.ref[3:]) + 1)
    return f"RB-{n:03d}"


async def import_comment(db: AsyncSession, project_id: uuid.UUID, data: dict) -> RebuttalComment:
    comment = RebuttalComment(
        project_id=project_id,
        ref=await _next_ref(db, project_id),
        reviewer_label=data.get("reviewer_label", ""),
        comment_id=data.get("comment_id", ""),
        comment_text=data["comment_text"],
        linked_review_issue_ref=data.get("linked_review_issue_ref", ""),
        status="draft",
    )
    db.add(comment)
    await db.commit()
    await db.refresh(comment)
    logger.info("Imported rebuttal comment %s for project %s", comment.ref, project_id)
    return comment


async def save_response(db: AsyncSession, project_id: uuid.UUID, ref: str, data: dict) -> RebuttalComment | None:
    comment = await get_rebuttal_comment_by_ref(db, project_id, ref)
    if comment is None:
        return None
    for field in ("response_strategy", "response_draft", "evidence", "paper_change_required"):
        if field in data and data[field] is not None:
            setattr(comment, field, data[field])
    comment.status = "reviewed"
    await db.commit()
    await db.refresh(comment)
    return comment


async def update_status(db: AsyncSession, project_id: uuid.UUID, ref: str, status: str) -> RebuttalComment | None:
    comment = await get_rebuttal_comment_by_ref(db, project_id, ref)
    if comment is None:
        return None
    comment.status = status
    await db.commit()
    await db.refresh(comment)
    return comment


__all__ = ["list_rebuttal_comments", "get_rebuttal_comment_by_ref", "import_comment", "save_response", "update_status"]
