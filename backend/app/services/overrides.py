"""User overrides (spec §32). User-only - there is no agent tool to create
one; accepting risk on a blocker/warning is a human decision, recorded
with its reason. Applied inside submission_readiness.compute_snapshot().
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models import UserOverride
from app.services.audit_log import log_event

logger = get_logger(__name__)


async def create_override(db: AsyncSession, project_id: uuid.UUID, target_type: str, target_ref: str, reason: str) -> UserOverride:
    override = UserOverride(project_id=project_id, target_type=target_type, target_ref=target_ref, reason=reason)
    db.add(override)
    await log_event(db, project_id, "override_created", f"Risk accepted for {target_ref}: {reason[:120]}", ref=target_ref)
    await db.commit()
    await db.refresh(override)
    logger.info("Override created for %s in project %s", target_ref, project_id)
    return override


async def list_overrides(db: AsyncSession, project_id: uuid.UUID) -> list[UserOverride]:
    stmt = select(UserOverride).where(UserOverride.project_id == project_id).order_by(UserOverride.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())


__all__ = ["create_override", "list_overrides"]
