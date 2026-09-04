"""Artifact versioning: one mechanism, applied everywhere (spec §14, docs/
phase-4-design.md §7). Artifacts are still never edited or deleted in
place (the existing append-only convention from Phase 1-3) - versioning
just makes the "this new one supersedes that old one" relationship
explicit via parent_artifact_id/version instead of leaving it implicit in
matching titles.
"""

import difflib
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models import Artifact
from app.services.audit_log import log_event

logger = get_logger(__name__)


async def find_latest_of_same_type(db: AsyncSession, project_id: uuid.UUID, type_: str, title: str) -> Artifact | None:
    stmt = (
        select(Artifact)
        .where(Artifact.project_id == project_id, Artifact.type == type_, Artifact.title == title)
        .order_by(Artifact.version.desc(), Artifact.created_at.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def link_new_version(db: AsyncSession, artifact: Artifact, *, change_reason: str = "") -> Artifact:
    """Call after constructing (but before committing) a new Artifact -
    finds the most recent existing artifact of the same (project, type,
    title) and chains onto it. Safe to call even if none exists (version
    stays 1). Does not commit - caller controls the transaction."""
    parent = await find_latest_of_same_type(db, artifact.project_id, artifact.type, artifact.title)
    if parent is not None:
        artifact.parent_artifact_id = parent.id
        artifact.version = parent.version + 1
        artifact.change_reason = change_reason
    else:
        # Explicit rather than relying on the mapped_column default, which
        # SQLAlchemy only applies at flush/INSERT time - callers may read
        # .version before that (and did, in tests).
        artifact.version = 1
    return artifact


async def get_root(db: AsyncSession, artifact: Artifact) -> Artifact:
    current = artifact
    while current.parent_artifact_id is not None:
        parent = await db.get(Artifact, current.parent_artifact_id)
        if parent is None:
            break
        current = parent
    return current


async def get_version_history(db: AsyncSession, project_id: uuid.UUID, artifact_id: uuid.UUID) -> list[Artifact]:
    """Full chain, oldest to newest, regardless of which version id was asked for."""
    artifact = await db.get(Artifact, artifact_id)
    if artifact is None or artifact.project_id != project_id:
        return []
    root = await get_root(db, artifact)
    chain = [root]
    current = root
    while True:
        stmt = select(Artifact).where(Artifact.parent_artifact_id == current.id)
        child = (await db.execute(stmt)).scalar_one_or_none()
        if child is None:
            break
        chain.append(child)
        current = child
    return chain


def compare_versions(a: Artifact, b: Artifact) -> dict:
    """Plain textual/list diffing - not an LLM summary of "what changed",
    so it can never misdescribe a change (docs/phase-4-design.md §7)."""
    diff_lines = list(
        difflib.unified_diff(
            a.content.splitlines(keepends=True),
            b.content.splitlines(keepends=True),
            fromfile=f"v{a.version}",
            tofile=f"v{b.version}",
        )
    )
    added_refs = sorted(set(b.source_references) - set(a.source_references))
    removed_refs = sorted(set(a.source_references) - set(b.source_references))
    return {
        "from_version": a.version,
        "to_version": b.version,
        "content_diff": "".join(diff_lines),
        "source_references_added": added_refs,
        "source_references_removed": removed_refs,
        "unchanged": a.content == b.content,
    }


async def restore_version(
    db: AsyncSession, project_id: uuid.UUID, artifact_id: uuid.UUID, target_version_artifact_id: uuid.UUID
) -> Artifact:
    """Creates a NEW artifact copying the target version's content - never
    edits or deletes anything, same immutability convention as everywhere
    else in this app."""
    target = await db.get(Artifact, target_version_artifact_id)
    if target is None or target.project_id != project_id:
        raise ValueError("Target version not found")
    history = await get_version_history(db, project_id, artifact_id)
    if not history or target.id not in {a.id for a in history}:
        raise ValueError("Target version does not belong to this artifact's history")
    latest = history[-1]

    restored = Artifact(
        project_id=project_id,
        type=target.type,
        title=target.title,
        content=target.content,
        source_references=target.source_references,
        created_by="user",
        parent_artifact_id=latest.id,
        version=latest.version + 1,
        change_reason=f"Restored from v{target.version}",
    )
    db.add(restored)
    await db.flush()
    await log_event(db, project_id, "artifact_restored", f"Restored '{restored.title}' to v{target.version} (new v{restored.version})", ref=str(restored.id))
    await db.commit()
    await db.refresh(restored)
    logger.info("Restored artifact %s to v%s (new v%s) for project %s", artifact_id, target.version, restored.version, project_id)
    return restored


__all__ = [
    "find_latest_of_same_type",
    "link_new_version",
    "get_version_history",
    "compare_versions",
    "restore_version",
]
