"""Deterministic (non-LLM) paper consistency checks (spec §57-60).

Bounded scope, documented in docs/phase-3-design.md §8/§15: catches
(1) dangling FIG-/TAB-/EXP-/H references and (2) numeric claims that don't
match any actually-uploaded result value for a metric name known to the
project. Free-text factual contradictions with no attached number are left
to the agent reviewer's judgment - genuinely out of reach for pattern
matching without over-claiming precision we don't have.
"""

import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Experiment, ExperimentResult, Figure, Hypothesis, PaperSection, Table

_REF_PATTERN = re.compile(r"\b(FIG-\d+|TAB-\d+|EXP-\d+|H\d+)\b")

# tolerance for a "claimed number roughly matches an actual value"
_ABS_TOLERANCE = 0.5
_REL_TOLERANCE = 0.01


async def _known_refs(db: AsyncSession, project_id: uuid.UUID) -> set[str]:
    refs: set[str] = set()
    for model in (Figure, Table, Experiment, Hypothesis):
        stmt = select(model.ref).where(model.project_id == project_id)
        refs.update((await db.execute(stmt)).scalars().all())
    return refs


async def _known_metric_values(db: AsyncSession, project_id: uuid.UUID) -> dict[str, list[float]]:
    """metric column name (lowercase) -> list of every numeric value actually
    present in a valid/valid_with_warnings uploaded result."""
    stmt = select(ExperimentResult).where(
        ExperimentResult.project_id == project_id, ExperimentResult.validation_status != "invalid"
    )
    results = (await db.execute(stmt)).scalars().all()
    values: dict[str, list[float]] = {}
    for result in results:
        for row in result.raw_data:
            for col, val in row.items():
                try:
                    num = float(val)
                except (TypeError, ValueError):
                    continue
                values.setdefault(col.lower(), []).append(num)
    return values


def _closest(values: list[float], target: float) -> float | None:
    if not values:
        return None
    return min(values, key=lambda v: abs(v - target))


async def run_consistency_checks(db: AsyncSession, project_id: uuid.UUID) -> list[dict]:
    """Returns a list of issue dicts (type/severity/description/affected_ref/
    recommended_action), ready to become ReviewIssue rows."""
    issues: list[dict] = []

    sections_stmt = select(PaperSection).where(
        PaperSection.project_id == project_id, PaperSection.latest_artifact_id.is_not(None)
    )
    sections = (await db.execute(sections_stmt)).scalars().all()
    if not sections:
        return issues

    known_refs = await _known_refs(db, project_id)
    metric_values = await _known_metric_values(db, project_id)

    from app.models import Artifact

    for section in sections:
        artifact = await db.get(Artifact, section.latest_artifact_id)
        if artifact is None:
            continue
        text = artifact.content

        for ref in sorted(set(_REF_PATTERN.findall(text))):
            if ref not in known_refs:
                issues.append(
                    {
                        "type": "reference_error",
                        "severity": "major",
                        "description": f"Section '{section.section_key}' references '{ref}', which does not exist in this project.",
                        "affected_ref": f"section:{section.section_key}",
                        "recommended_action": f"Remove the reference to '{ref}' or generate/create it before citing it.",
                    }
                )

        for metric_name, values in metric_values.items():
            if len(metric_name) < 2:
                continue
            pattern = re.compile(
                rf"{re.escape(metric_name)}\s*(?:=|:|of|is|was|reaches|achieves)?\s*([0-9]+\.?[0-9]*)", re.IGNORECASE
            )
            for match in pattern.finditer(text):
                try:
                    claimed = float(match.group(1))
                except ValueError:
                    continue
                nearest = _closest(values, claimed)
                if nearest is None:
                    continue
                tolerance = max(_ABS_TOLERANCE, _REL_TOLERANCE * abs(nearest))
                if abs(claimed - nearest) > tolerance:
                    issues.append(
                        {
                            "type": "result_mismatch",
                            "severity": "major",
                            "description": (
                                f"Section '{section.section_key}' states {metric_name}={claimed}, but the closest "
                                f"value actually present in an uploaded result is {nearest}."
                            ),
                            "affected_ref": f"section:{section.section_key}",
                            "recommended_action": "Correct the number to match the uploaded result, or re-check which result it should cite.",
                        }
                    )

    return issues


__all__ = ["run_consistency_checks"]
