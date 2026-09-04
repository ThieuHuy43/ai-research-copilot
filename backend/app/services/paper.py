"""Paper outline/section/draft assembly.

Section content history is "free" versioning: save_paper_section always
INSERTs a new paper_section Artifact (never edits one in place, matching
the existing append-only convention everywhere else in this app), and
PaperSection.latest_artifact_id just points at the newest one. Draft
assembly is a deterministic concatenation - no agent call - so the draft
can never diverge from what the section artifacts actually say.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models import PAPER_SECTION_KEYS, Artifact, PaperSection
from app.services.artifact_versions import get_version_history, link_new_version
from app.services.research_state import get_or_create_research_state

logger = get_logger(__name__)

DEFAULT_SECTION_TITLES = {
    "title": "Title",
    "abstract": "Abstract",
    "introduction": "1. Introduction",
    "related_work": "2. Related Work",
    "methodology": "3. Methodology",
    "experimental_setup": "4. Experimental Setup",
    "results": "5. Results",
    "discussion": "6. Discussion",
    "limitations": "7. Limitations",
    "conclusion": "8. Conclusion",
}


async def list_paper_sections(db: AsyncSession, project_id: uuid.UUID) -> list[PaperSection]:
    stmt = select(PaperSection).where(PaperSection.project_id == project_id).order_by(PaperSection.order_index)
    return list((await db.execute(stmt)).scalars().all())


async def get_paper_section(db: AsyncSession, project_id: uuid.UUID, section_key: str) -> PaperSection | None:
    stmt = select(PaperSection).where(PaperSection.project_id == project_id, PaperSection.section_key == section_key)
    return (await db.execute(stmt)).scalar_one_or_none()


async def save_paper_outline(db: AsyncSession, project_id: uuid.UUID, data: dict) -> tuple[Artifact, list[str]]:
    """data: {"markdown": "...", "sections": [{"section_key", "title"}], "title_candidates": [...]}"""
    warnings: list[str] = []
    sections_input = data.get("sections") or [
        {"section_key": k, "title": DEFAULT_SECTION_TITLES[k]} for k in PAPER_SECTION_KEYS
    ]

    content = data.get("markdown", "")
    if data.get("title_candidates"):
        content = "## Candidate Titles\n\n" + "\n".join(f"- {t}" for t in data["title_candidates"]) + "\n\n" + content

    artifact = Artifact(
        project_id=project_id,
        type="paper_outline",
        title="Paper Outline",
        content=content,
        source_references=[],
    )
    db.add(artifact)
    await db.flush()

    existing = {s.section_key: s for s in await list_paper_sections(db, project_id)}
    for i, item in enumerate(sections_input):
        key = item.get("section_key")
        if not key:
            warnings.append(f"Skipped outline entry with no section_key: {item}")
            continue
        if key in existing:
            existing[key].title = item.get("title", existing[key].title)
            existing[key].order_index = i
        else:
            db.add(
                PaperSection(
                    project_id=project_id,
                    section_key=key,
                    title=item.get("title", key.replace("_", " ").title()),
                    order_index=i,
                    status="not_started",
                )
            )
    await db.commit()
    await db.refresh(artifact)
    logger.info("Saved paper outline for project %s (%d sections)", project_id, len(sections_input))
    return artifact, warnings


async def save_paper_section(
    db: AsyncSession, project_id: uuid.UUID, section_key: str, content: str, *,
    figure_refs: list[str] | None = None, table_refs: list[str] | None = None,
) -> tuple[Artifact, PaperSection]:
    section = await get_paper_section(db, project_id, section_key)
    title = section.title if section else DEFAULT_SECTION_TITLES.get(section_key, section_key.replace("_", " ").title())

    artifact = Artifact(
        project_id=project_id,
        type="paper_section",
        title=title,
        content=content,
        source_references=[*(figure_refs or []), *(table_refs or [])],
    )
    await link_new_version(db, artifact, change_reason=f"Section '{section_key}' rewritten")
    db.add(artifact)
    await db.flush()

    if section is None:
        section = PaperSection(
            project_id=project_id,
            section_key=section_key,
            title=title,
            order_index=PAPER_SECTION_KEYS.index(section_key) if section_key in PAPER_SECTION_KEYS else 999,
        )
        db.add(section)

    was_drafted_before = section.status in ("drafted", "reviewed", "revised")
    section.latest_artifact_id = artifact.id
    section.status = "revised" if was_drafted_before else "drafted"
    if figure_refs is not None:
        section.figure_refs = figure_refs
    if table_refs is not None:
        section.table_refs = table_refs

    await db.commit()
    await db.refresh(artifact)
    await db.refresh(section)
    logger.info("Saved paper section '%s' (%s) for project %s", section_key, section.status, project_id)
    return artifact, section


async def get_section_history(db: AsyncSession, project_id: uuid.UUID, section_key: str) -> list[Artifact]:
    """Newest first (existing API contract - callers index [0] for "current")."""
    section = await get_paper_section(db, project_id, section_key)
    if section is None or section.latest_artifact_id is None:
        return []
    chain = await get_version_history(db, project_id, section.latest_artifact_id)
    return list(reversed(chain))


async def assemble_paper_draft(db: AsyncSession, project_id: uuid.UUID) -> tuple[Artifact, list[str]]:
    sections = await list_paper_sections(db, project_id)
    warnings: list[str] = []
    parts: list[str] = []

    for section in sections:
        if section.latest_artifact_id is None:
            warnings.append(f"Section '{section.section_key}' has no content yet - omitted from the draft.")
            continue
        artifact = await db.get(Artifact, section.latest_artifact_id)
        if artifact is None:
            continue
        if section.section_key in ("title", "abstract"):
            parts.append(artifact.content.strip())
        else:
            parts.append(f"## {section.title}\n\n{artifact.content.strip()}")

    if not parts:
        warnings.append("No sections have content yet; draft is empty.")

    content = "\n\n---\n\n".join(parts)
    artifact = Artifact(
        project_id=project_id,
        type="paper_draft",
        title="Paper Draft",
        content=content,
        source_references=[s.section_key for s in sections if s.latest_artifact_id],
    )
    db.add(artifact)

    state = await get_or_create_research_state(db, project_id)
    complete = all(s.latest_artifact_id is not None for s in sections) if sections else False
    state.paper = {
        **(state.paper or {}),
        "draft_status": "complete" if complete else "partial",
    }

    await db.commit()
    await db.refresh(artifact)
    logger.info("Assembled paper draft for project %s (%d section(s))", project_id, len(parts))
    return artifact, warnings


__all__ = [
    "list_paper_sections",
    "get_paper_section",
    "save_paper_outline",
    "save_paper_section",
    "get_section_history",
    "assemble_paper_draft",
]
