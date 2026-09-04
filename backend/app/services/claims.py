"""Claim CRUD (spec §20-25).

The one server-side integrity guard: a claim reported as
supported/partially_supported with no evidence attached is mechanically
inconsistent, so it's downgraded regardless of what the agent says -
mirroring the hypothesis-lock guard's "narrow, mechanical check" pattern.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models import CLAIM_STATUSES_REQUIRING_EVIDENCE, Claim
from app.services.audit_log import log_event
from app.services.integrity import check_claim_overstatement, compute_provenance_quality

logger = get_logger(__name__)


async def list_claims(db: AsyncSession, project_id: uuid.UUID, section_key: str | None = None) -> list[Claim]:
    stmt = select(Claim).where(Claim.project_id == project_id)
    if section_key:
        stmt = stmt.where(Claim.paper_section_key == section_key)
    stmt = stmt.order_by(Claim.created_at)
    return list((await db.execute(stmt)).scalars().all())


async def get_claim_by_ref(db: AsyncSession, project_id: uuid.UUID, ref: str) -> Claim | None:
    stmt = select(Claim).where(Claim.project_id == project_id, Claim.ref == ref)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _next_ref(db: AsyncSession, project_id: uuid.UUID) -> str:
    existing = await list_claims(db, project_id)
    n = 1
    for c in existing:
        if c.ref.startswith("C") and c.ref[1:].isdigit():
            n = max(n, int(c.ref[1:]) + 1)
    return f"C{n:03d}"


def _enforce_evidence_guard(status: str, evidence: list) -> tuple[str, str | None]:
    if status in CLAIM_STATUSES_REQUIRING_EVIDENCE and not evidence:
        return "needs_evidence", (
            f"Claim reported as '{status}' with no evidence attached - downgraded to 'needs_evidence'. "
            "A claim cannot be (partially) supported with zero cited evidence."
        )
    return status, None


async def save_claims(db: AsyncSession, project_id: uuid.UUID, section_key: str, items: list[dict]) -> tuple[list[Claim], list[str]]:
    saved: list[Claim] = []
    warnings: list[str] = []
    for item in items:
        evidence = item.get("evidence") or []
        status, warning = _enforce_evidence_guard(item.get("status", "needs_evidence"), evidence)
        if warning:
            warnings.append(warning)

        text = item.get("text", "")
        overstated, overstatement_notes = await check_claim_overstatement(db, project_id, text, evidence)

        ref = item.get("ref")
        existing = await get_claim_by_ref(db, project_id, ref) if ref else None
        if existing is not None:
            existing.text = text or existing.text
            existing.claim_type = item.get("claim_type", existing.claim_type)
            existing.status = status
            existing.evidence = evidence
            existing.reasoning = item.get("reasoning", existing.reasoning)
            existing.created_by = item.get("created_by", existing.created_by)
            existing.overstated = overstated
            existing.overstatement_notes = overstatement_notes
            claim = existing
        else:
            claim = Claim(
                project_id=project_id,
                ref=ref or await _next_ref(db, project_id),
                paper_section_key=section_key,
                text=text,
                claim_type=item.get("claim_type", "method_claim"),
                status=status,
                evidence=evidence,
                reasoning=item.get("reasoning", ""),
                created_by=item.get("created_by", "agent_generated"),
                overstated=overstated,
                overstatement_notes=overstatement_notes,
            )
            db.add(claim)
            await db.flush()
        claim.provenance_quality = await compute_provenance_quality(db, project_id, evidence)
        if overstated:
            warnings.append(f"{claim.ref}: {overstatement_notes}")
        saved.append(claim)

    await db.commit()
    for c in saved:
        await db.refresh(c)
    logger.info("Saved %d claim(s) for section '%s' in project %s", len(saved), section_key, project_id)
    return saved, warnings


async def verify_claim(db: AsyncSession, project_id: uuid.UUID, ref: str, *, judged_status: str | None = None, judged_reasoning: str = "") -> tuple[Claim | None, list[str]]:
    """Recompute the deterministic checks (provenance quality,
    overstatement) for one claim, and optionally apply an Integrity Agent's
    judged status (e.g. contradicted/outdated) - still routed through the
    same empty-evidence guard so a judged status can't bypass it."""
    claim = await get_claim_by_ref(db, project_id, ref)
    if claim is None:
        return None, [f"No claim with ref '{ref}'."]

    # Only assign fields whose recomputed value actually differs from what's
    # stored. A routine re-verify that reaches the same conclusion must not
    # bump `updated_at` - otherwise every downstream paper section that
    # mentions this claim gets flagged stale on every idempotent "Verify All
    # Claims" click, exactly the false-positive class fixed for the
    # `produces` edge (see docs/phase-4-design.md).
    warnings: list[str] = []
    new_provenance = await compute_provenance_quality(db, project_id, claim.evidence)
    if new_provenance != claim.provenance_quality:
        claim.provenance_quality = new_provenance
    overstated, notes = await check_claim_overstatement(db, project_id, claim.text, claim.evidence)
    if overstated != claim.overstated or notes != claim.overstatement_notes:
        claim.overstated = overstated
        claim.overstatement_notes = notes
    if overstated:
        warnings.append(notes)

    if judged_status:
        status, warning = _enforce_evidence_guard(judged_status, claim.evidence)
        if warning:
            warnings.append(warning)
        if status != claim.status:
            claim.status = status
        if judged_reasoning and judged_reasoning != claim.reasoning:
            claim.reasoning = judged_reasoning

    await log_event(db, project_id, "claim_verified", f"Claim {ref} -> provenance={claim.provenance_quality}, status={claim.status}", ref=ref, actor="agent")

    await db.commit()
    await db.refresh(claim)
    logger.info("Verified claim %s for project %s (provenance=%s, overstated=%s)", ref, project_id, claim.provenance_quality, overstated)
    return claim, warnings


__all__ = ["list_claims", "get_claim_by_ref", "save_claims", "verify_claim"]
