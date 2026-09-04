"""Submission readiness + the live Integrity Dashboard share one
computation (compute_snapshot) - a persisted point-in-time record vs. an
always-fresh read of the same formulas, so "what counts as a blocker"
never drifts between the two views (docs/phase-4-design.md §13).

Every ratio ships with its numerator/denominator/formula string - spec
§62/§63's explicit "avoid arbitrary AI quality scores... explain how
calculated."
"""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models import Citation, Claim, PaperSection, ReviewIssue, SubmissionCheck, UserOverride
from app.services.audit_log import log_event
from app.services.consistency_check import run_consistency_checks
from app.services.venue_router import venue_status

logger = get_logger(__name__)

_BLOCKER_CLAIM_STATUSES = {"unsupported", "contradicted"}
_BLOCKER_ISSUE_SEVERITIES = {"critical", "major"}


def _ratio(numerator: int, denominator: int, formula: str) -> dict:
    value = round(numerator / denominator, 4) if denominator else None
    return {"value": value, "numerator": numerator, "denominator": denominator, "formula": formula}


@dataclass
class Snapshot:
    readiness_status: str
    blockers: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    scientific_integrity: dict = field(default_factory=dict)
    evidence_coverage: dict = field(default_factory=dict)
    citation_verification: dict = field(default_factory=dict)
    paper_consistency: dict = field(default_factory=dict)
    review_resolution: dict = field(default_factory=dict)
    venue_compliance: dict = field(default_factory=dict)


async def _get_overridden_refs(db: AsyncSession, project_id: uuid.UUID) -> set[str]:
    stmt = select(UserOverride.target_ref).where(UserOverride.project_id == project_id)
    return set((await db.execute(stmt)).scalars().all())


async def compute_snapshot(db: AsyncSession, project_id: uuid.UUID, venue: str | None = None) -> Snapshot:
    overridden = await _get_overridden_refs(db, project_id)
    blockers: list[dict] = []
    warnings: list[dict] = []

    # --- Claims / scientific integrity ---
    claims = list((await db.execute(select(Claim).where(Claim.project_id == project_id))).scalars().all())
    status_counts: dict[str, int] = {}
    for c in claims:
        status_counts[c.status] = status_counts.get(c.status, 0) + 1
        if c.status in _BLOCKER_CLAIM_STATUSES:
            entry = {"type": "unsupported_claim", "ref": c.ref, "description": f"Claim {c.ref} ('{c.text[:80]}') is {c.status} with no valid evidence."}
            (blockers if c.ref not in overridden else warnings).append(entry)
        elif c.status == "needs_evidence":
            warnings.append({"type": "needs_evidence", "ref": c.ref, "description": f"Claim {c.ref} needs evidence."})
        if c.overstated and c.ref not in overridden:
            warnings.append({"type": "overstated_claim", "ref": c.ref, "description": f"Claim {c.ref}: {c.overstatement_notes}"})

    evidence_backed = sum(1 for c in claims if c.provenance_quality in ("verified", "partially_verified"))
    evidence_coverage = _ratio(evidence_backed, len(claims), "claims with >=1 resolvable evidence link / total claims")

    scientific_integrity = {"claims_total": len(claims), "by_status": status_counts}

    # --- Citations ---
    citations = list((await db.execute(select(Citation).where(Citation.project_id == project_id))).scalars().all())
    verified_citations = sum(1 for c in citations if c.verification_status == "verified")
    for c in citations:
        if c.verification_status in ("unverified", "missing") and c.ref not in overridden:
            warnings.append({"type": "citation_unverified", "ref": c.ref, "description": f"Citation {c.ref} ('{c.paper}') is {c.verification_status}."})
    citation_verification = _ratio(verified_citations, len(citations), "citations with verification_status=verified / total citations")

    # --- Paper consistency (deterministic pre-pass, same engine as review) ---
    consistency_issues = await run_consistency_checks(db, project_id)
    sections = list((await db.execute(select(PaperSection).where(PaperSection.project_id == project_id))).scalars().all())
    sections_with_content = [s for s in sections if s.latest_artifact_id is not None]
    sections_with_issues = {i["affected_ref"].removeprefix("section:") for i in consistency_issues}
    for issue in consistency_issues:
        entry = {"type": issue["type"], "ref": issue["affected_ref"], "description": issue["description"]}
        (blockers if issue["severity"] in _BLOCKER_ISSUE_SEVERITIES and issue["affected_ref"] not in overridden else warnings).append(entry)
    paper_consistency = _ratio(
        max(len(sections_with_content) - len(sections_with_issues), 0),
        len(sections_with_content),
        "sections with content and zero consistency issues / sections with content",
    )

    # --- Review issues (most recent review's issues) ---
    latest_review_issues_stmt = (
        select(ReviewIssue).where(ReviewIssue.project_id == project_id).order_by(ReviewIssue.created_at.desc())
    )
    all_issues = list((await db.execute(latest_review_issues_stmt)).scalars().all())
    open_issues = [i for i in all_issues if i.status in ("open", "reopened")]
    resolved_issues = [i for i in all_issues if i.status == "resolved"]
    for issue in open_issues:
        entry = {"type": issue.type, "ref": issue.ref, "description": issue.description}
        if issue.severity in _BLOCKER_ISSUE_SEVERITIES and issue.ref not in overridden:
            blockers.append(entry)
        else:
            warnings.append(entry)
    review_resolution = _ratio(len(resolved_issues), len(all_issues), "resolved review issues / total review issues")

    # --- Venue compliance (open venue_compliance-type issues are already
    # counted as blockers/warnings above via the open_issues loop) ---
    v_status = venue_status(venue)
    venue_issues = [i for i in open_issues if i.type == "venue_compliance"]
    venue_compliance = {**v_status, "open_venue_issues": len(venue_issues)}

    # --- Overall status ---
    if not claims and not sections_with_content:
        readiness_status = "not_ready"
    elif blockers:
        readiness_status = "needs_revision"
    elif warnings:
        readiness_status = "review_ready"
    else:
        readiness_status = "submission_ready"

    return Snapshot(
        readiness_status=readiness_status,
        blockers=blockers,
        warnings=warnings,
        scientific_integrity=scientific_integrity,
        evidence_coverage=evidence_coverage,
        citation_verification=citation_verification,
        paper_consistency=paper_consistency,
        review_resolution=review_resolution,
        venue_compliance=venue_compliance,
    )


async def run_submission_check(db: AsyncSession, project_id: uuid.UUID, venue: str | None = None) -> SubmissionCheck:
    snapshot = await compute_snapshot(db, project_id, venue)

    existing_refs_stmt = select(SubmissionCheck.ref).where(SubmissionCheck.project_id == project_id)
    existing_refs = (await db.execute(existing_refs_stmt)).scalars().all()
    n = 1
    for r in existing_refs:
        if r.startswith("SUB-") and r[4:].isdigit():
            n = max(n, int(r[4:]) + 1)
    ref = f"SUB-{n:03d}"

    check = SubmissionCheck(
        project_id=project_id,
        ref=ref,
        venue=venue or "",
        readiness_status=snapshot.readiness_status,
        blockers=snapshot.blockers,
        warnings=snapshot.warnings,
        scientific_integrity=snapshot.scientific_integrity,
        evidence_coverage=snapshot.evidence_coverage,
        paper_consistency=snapshot.paper_consistency,
        venue_compliance=snapshot.venue_compliance,
    )
    db.add(check)
    await log_event(
        db, project_id, "submission_check_run",
        f"Submission check {ref}: {snapshot.readiness_status} ({len(snapshot.blockers)} blocker(s), {len(snapshot.warnings)} warning(s))",
        ref=ref,
    )
    await db.commit()
    await db.refresh(check)
    logger.info("Submission check %s for project %s: %s", ref, project_id, snapshot.readiness_status)
    return check


__all__ = ["Snapshot", "compute_snapshot", "run_submission_check"]
