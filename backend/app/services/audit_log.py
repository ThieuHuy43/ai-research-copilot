"""Audit log: instrumented at the mutation points spec §46/§47 explicitly
name (idea selection, hypothesis review, result upload, review creation,
revision-task creation, venue selection, override creation, claim
verification) - not every database write. See docs/phase-4-design.md §17
for the exact list and why it's scoped this way. Summaries are short
human-readable lines, never raw content (spec §46).
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditEvent


async def log_event(db: AsyncSession, project_id: uuid.UUID, event_type: str, summary: str, *, ref: str = "", actor: str = "user") -> None:
    db.add(AuditEvent(project_id=project_id, event_type=event_type, summary=summary, ref=ref, actor=actor))
    # Caller controls the transaction/commit - this just stages the row so
    # it lands in the same commit as the action it's recording.


async def list_audit_log(db: AsyncSession, project_id: uuid.UUID, limit: int = 200) -> list[AuditEvent]:
    stmt = (
        select(AuditEvent)
        .where(AuditEvent.project_id == project_id)
        .order_by(AuditEvent.created_at.desc())
        .limit(limit)
    )
    return list((await db.execute(stmt)).scalars().all())


__all__ = ["log_event", "list_audit_log"]
