"""Revision task creation/routing (spec §31-32).

User-triggered, not agent-automatic: the Review Agent identifies problems
via save_review; converting open issues into actionable tasks is a plain
endpoint the user calls (mirrors the existing idea-selection precedent of
keeping "what to act on" a human decision).
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models import REVISION_TASK_ROUTING, ReviewIssue, RevisionTask
from app.services.audit_log import log_event
from app.services.research_state import get_or_create_research_state

logger = get_logger(__name__)

_SEVERITY_TO_PRIORITY = {
    "critical": "critical",
    "major": "high",
    "moderate": "medium",
    "minor": "low",
    "suggestion": "low",
}


async def list_revision_tasks(db: AsyncSession, project_id: uuid.UUID) -> list[RevisionTask]:
    stmt = select(RevisionTask).where(RevisionTask.project_id == project_id).order_by(RevisionTask.created_at)
    return list((await db.execute(stmt)).scalars().all())


async def get_task_by_ref(db: AsyncSession, project_id: uuid.UUID, ref: str) -> RevisionTask | None:
    stmt = select(RevisionTask).where(RevisionTask.project_id == project_id, RevisionTask.ref == ref)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _next_task_ref(db: AsyncSession, project_id: uuid.UUID) -> str:
    existing = await list_revision_tasks(db, project_id)
    n = 1
    for t in existing:
        if t.ref.startswith("TASK-") and t.ref[5:].isdigit():
            n = max(n, int(t.ref[5:]) + 1)
    return f"TASK-{n:03d}"


async def create_tasks_from_review(db: AsyncSession, project_id: uuid.UUID, review_id: uuid.UUID) -> list[RevisionTask]:
    stmt = select(ReviewIssue).where(ReviewIssue.review_id == review_id, ReviewIssue.status == "open")
    issues = (await db.execute(stmt)).scalars().all()

    created: list[RevisionTask] = []
    for issue in issues:
        task = RevisionTask(
            project_id=project_id,
            ref=await _next_task_ref(db, project_id),
            review_issue_ref=issue.ref,
            affected_ref=issue.affected_ref,
            recommended_action=issue.recommended_action or issue.description,
            priority=_SEVERITY_TO_PRIORITY.get(issue.severity, "medium"),
            routed_to=REVISION_TASK_ROUTING.get(issue.type, "writing"),
        )
        db.add(task)
        issue.status = "accepted"
        await db.flush()
        created.append(task)

    if created:
        state = await get_or_create_research_state(db, project_id)
        state.current_stage = "revision"
        await log_event(db, project_id, "revision_tasks_created", f"Created {len(created)} revision task(s) from review issues", ref=", ".join(t.ref for t in created))

    await db.commit()
    for t in created:
        await db.refresh(t)
    logger.info("Created %d revision task(s) for project %s", len(created), project_id)
    return created


async def update_task_status(db: AsyncSession, project_id: uuid.UUID, ref: str, status: str) -> RevisionTask | None:
    task = await get_task_by_ref(db, project_id, ref)
    if task is None:
        return None
    task.status = status
    await db.commit()
    await db.refresh(task)
    return task


__all__ = ["list_revision_tasks", "get_task_by_ref", "create_tasks_from_review", "update_task_status"]
