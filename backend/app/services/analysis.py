"""Persisting a result analysis: the structured record (for the UI's tables/
badges) plus narrative Artifact(s) (for the Artifacts panel, same pattern as
every Phase 1 stage), plus propagating hypothesis-assessment outcomes onto
the Hypothesis rows themselves (respecting the user-locked-status guard)."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models import Artifact, ResultAnalysis
from app.services.experiments import get_experiment_by_ref
from app.services.hypotheses import upsert_hypothesis

logger = get_logger(__name__)


def _render_analysis_markdown(data: dict) -> str:
    lines = ["# Result Analysis", ""]
    if data.get("observations"):
        lines += ["## Observations (directly supported by data)", ""]
        lines += [f"- {o}" for o in data["observations"]]
        lines.append("")
    if data.get("interpretations"):
        lines += ["## Interpretations (reasonable explanation, not yet established)", ""]
        lines += [f"- {i}" for i in data["interpretations"]]
        lines.append("")
    if data.get("hypothesis_assessments"):
        lines += ["## Hypothesis Assessment", "", "| Hypothesis | Status | Evidence | Reasoning |", "|---|---|---|---|"]
        for a in data["hypothesis_assessments"]:
            evidence = ", ".join(a.get("evidence_experiment_refs", []))
            lines.append(
                f"| {a.get('hypothesis_ref', '?')} | {a.get('status', '?')} | {evidence} | {a.get('reasoning', '')} |"
            )
        lines.append("")
    if data.get("supported_claims"):
        lines += ["## Supported Claims", ""]
        lines += [f"- {c}" for c in data["supported_claims"]]
        lines.append("")
    if data.get("unsupported_claims"):
        lines += ["## Unsupported / Insufficiently Evidenced Claims", ""]
        lines += [f"- {c}" for c in data["unsupported_claims"]]
        lines.append("")
    return "\n".join(lines)


def _render_recommendations_markdown(recommendations: list[dict]) -> str:
    lines = ["# Recommended Additional Experiments", ""]
    for r in recommendations:
        lines.append(f"## {r.get('title', 'Untitled')}")
        lines.append("")
        if r.get("purpose"):
            lines.append(f"**Purpose:** {r['purpose']}")
        if r.get("metrics"):
            lines.append(f"**Metrics:** {', '.join(r['metrics'])}")
        lines.append("")
    return "\n".join(lines)


async def save_result_analysis(db: AsyncSession, project_id: uuid.UUID, data: dict) -> tuple[ResultAnalysis, list[str]]:
    warnings: list[str] = []

    artifact = Artifact(
        project_id=project_id,
        type="result_analysis",
        title=f"Result Analysis ({', '.join(data.get('experiment_refs', [])) or 'project'})",
        content=_render_analysis_markdown(data),
        source_references=data.get("experiment_refs", []),
    )
    db.add(artifact)
    await db.flush()

    analysis = ResultAnalysis(
        project_id=project_id,
        experiment_refs=data.get("experiment_refs", []),
        hypothesis_assessments=data.get("hypothesis_assessments", []),
        observations=data.get("observations", []),
        interpretations=data.get("interpretations", []),
        supported_claims=data.get("supported_claims", []),
        unsupported_claims=data.get("unsupported_claims", []),
        recommended_experiments=data.get("recommended_experiments", []),
        artifact_id=artifact.id,
    )
    db.add(analysis)

    for assessment in data.get("hypothesis_assessments", []):
        ref = assessment.get("hypothesis_ref")
        status = assessment.get("status")
        if not ref or not status:
            continue
        _, hyp_warnings = await upsert_hypothesis(
            db, project_id, {"ref": ref, "status": status, "testability_notes": assessment.get("reasoning", "")},
            actor="agent",
        )
        warnings.extend(hyp_warnings)

    for ref in data.get("experiment_refs", []):
        exp = await get_experiment_by_ref(db, project_id, ref)
        if exp is not None and exp.status not in ("archived",):
            exp.status = "analyzed"

    if data.get("recommended_experiments"):
        rec_artifact = Artifact(
            project_id=project_id,
            type="experiment_recommendation",
            title="Recommended Additional Experiments",
            content=_render_recommendations_markdown(data["recommended_experiments"]),
            source_references=data.get("experiment_refs", []),
        )
        db.add(rec_artifact)

    await db.commit()
    await db.refresh(analysis)
    logger.info("Saved result analysis %s for project %s", analysis.id, project_id)
    return analysis, warnings
