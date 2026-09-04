"""Review orchestration: deterministic consistency pre-pass + the agent's
qualitative pass, merged into one Review + its ReviewIssue rows.

Independence from the writer (spec §62) is structural, not just a prompt
instruction: this runs as its own skill invocation
(app/agent/client.py::run_paper_review), never a continuation of the
session that wrote the draft - see docs/phase-3-design.md §8.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models import Artifact, Review, ReviewIssue
from app.services.audit_log import log_event
from app.services.consistency_check import run_consistency_checks
from app.services.research_state import get_or_create_research_state

logger = get_logger(__name__)


async def list_reviews(db: AsyncSession, project_id: uuid.UUID) -> list[Review]:
    stmt = select(Review).where(Review.project_id == project_id).order_by(Review.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())


async def get_review_by_ref(db: AsyncSession, project_id: uuid.UUID, ref: str) -> Review | None:
    stmt = select(Review).where(Review.project_id == project_id, Review.ref == ref)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _next_review_ref(db: AsyncSession, project_id: uuid.UUID) -> str:
    existing = await list_reviews(db, project_id)
    n = 1
    for r in existing:
        if r.ref.startswith("REVIEW-") and r.ref[7:].isdigit():
            n = max(n, int(r.ref[7:]) + 1)
    return f"REVIEW-{n:03d}"


async def list_review_issues(db: AsyncSession, project_id: uuid.UUID, review_ref: str | None = None) -> list[ReviewIssue]:
    stmt = select(ReviewIssue).where(ReviewIssue.project_id == project_id)
    if review_ref:
        review = await get_review_by_ref(db, project_id, review_ref)
        if review is None:
            return []
        stmt = stmt.where(ReviewIssue.review_id == review.id)
    stmt = stmt.order_by(ReviewIssue.created_at)
    return list((await db.execute(stmt)).scalars().all())


async def get_issue_by_ref(db: AsyncSession, project_id: uuid.UUID, ref: str) -> ReviewIssue | None:
    stmt = select(ReviewIssue).where(ReviewIssue.project_id == project_id, ReviewIssue.ref == ref)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _next_issue_ref(db: AsyncSession, project_id: uuid.UUID) -> str:
    stmt = select(ReviewIssue.ref).where(ReviewIssue.project_id == project_id)
    existing = (await db.execute(stmt)).scalars().all()
    n = 1
    for ref in existing:
        if ref.startswith("REV-") and ref[4:].isdigit():
            n = max(n, int(ref[4:]) + 1)
    return f"REV-{n:03d}"


def _render_report_markdown(data: dict, consistency_issues: list[dict]) -> str:
    lines = [f"# Review Report", "", f"**Mode:** {data.get('reviewer_mode', 'conference')}", ""]
    if data.get("summary"):
        lines += ["## Summary", "", data["summary"], ""]
    if data.get("strengths"):
        lines += ["## Strengths", "", *[f"- {s}" for s in data["strengths"]], ""]
    all_issues = [*consistency_issues, *data.get("issues", [])]
    by_severity: dict[str, list[dict]] = {}
    for issue in all_issues:
        by_severity.setdefault(issue.get("severity", "minor"), []).append(issue)
    for sev in ("critical", "major", "moderate", "minor", "suggestion"):
        if sev not in by_severity:
            continue
        lines += [f"## {sev.title()} Issues", ""]
        for issue in by_severity[sev]:
            lines.append(f"- **[{issue.get('type', 'other')}]** {issue.get('description', '')}")
            if issue.get("recommended_action"):
                lines.append(f"  - Recommended: {issue['recommended_action']}")
        lines.append("")
    if data.get("overall_assessment"):
        lines += ["## Overall Assessment", "", data["overall_assessment"], ""]
    return "\n".join(lines)


async def save_review(db: AsyncSession, project_id: uuid.UUID, data: dict) -> tuple[Review, list[ReviewIssue]]:
    """data from the agent: reviewer_mode, summary, strengths, issues
    ([{type, severity, description, affected_ref, recommended_action}]),
    overall_assessment. The deterministic consistency pre-pass runs first
    and its findings are merged in as issues the agent didn't have to
    (re-)discover."""
    consistency_issues = await run_consistency_checks(db, project_id)

    ref = await _next_review_ref(db, project_id)
    artifact = Artifact(
        project_id=project_id,
        type="review",
        title=f"Review {ref} ({data.get('reviewer_mode', 'conference')})",
        content=_render_report_markdown(data, consistency_issues),
        source_references=[],
    )
    db.add(artifact)
    await db.flush()

    review = Review(
        project_id=project_id,
        ref=ref,
        reviewer_mode=data.get("reviewer_mode", "conference"),
        summary=data.get("summary", ""),
        strengths=data.get("strengths", []),
        overall_assessment=data.get("overall_assessment", ""),
        artifact_id=artifact.id,
    )
    db.add(review)
    await db.flush()

    issues: list[ReviewIssue] = []
    for issue_data in [*consistency_issues, *data.get("issues", [])]:
        issue = ReviewIssue(
            project_id=project_id,
            ref=await _next_issue_ref(db, project_id),
            review_id=review.id,
            type=issue_data.get("type", "other"),
            severity=issue_data.get("severity", "minor"),
            description=issue_data.get("description", ""),
            affected_ref=issue_data.get("affected_ref", ""),
            recommended_action=issue_data.get("recommended_action", ""),
        )
        db.add(issue)
        await db.flush()
        issues.append(issue)

    state = await get_or_create_research_state(db, project_id)
    critical_or_major_open = any(i.severity in ("critical", "major") for i in issues)
    state.paper = {
        **(state.paper or {}),
        "review_status": "needs_major_revision" if critical_or_major_open else "reviewed",
    }
    if state.current_stage in ("figures", "writing"):
        state.current_stage = "review"

    await log_event(db, project_id, "review_created", f"Review {review.ref} ({review.reviewer_mode}): {len(issues)} issue(s)", ref=review.ref, actor="agent")

    await db.commit()
    await db.refresh(review)
    logger.info(
        "Saved review %s for project %s (%d issue(s), %d from consistency pre-pass)",
        review.ref, project_id, len(issues), len(consistency_issues),
    )
    return review, issues


async def apply_re_review(db: AsyncSession, project_id: uuid.UUID, assessments: list[dict]) -> list[str]:
    """assessments: [{issue_ref, resolved: bool, notes}]. Never auto-resolves
    an issue just because a section changed - only this explicit call, with
    the agent's explicit resolved/unresolved judgment per issue, changes
    status (spec §35)."""
    warnings: list[str] = []
    for item in assessments:
        issue = await get_issue_by_ref(db, project_id, item.get("issue_ref", ""))
        if issue is None:
            warnings.append(f"Unknown issue ref '{item.get('issue_ref')}' - skipped.")
            continue
        issue.status = "resolved" if item.get("resolved") else "open"
    await db.commit()
    return warnings


__all__ = [
    "save_review",
    "list_reviews",
    "get_review_by_ref",
    "list_review_issues",
    "get_issue_by_ref",
    "apply_re_review",
]
