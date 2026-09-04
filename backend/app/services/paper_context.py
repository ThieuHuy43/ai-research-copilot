"""Per-section context assembly for paper writing (spec §18).

The agent is never handed the entire project on every call - each section
gets only the artifacts/tables actually relevant to writing it. This is a
plain Python dispatch, not agent discretion, matching the rest of the
app's "retrieval is code, judgment is the agent" split.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Artifact, Experiment, Figure, Hypothesis, ResultAnalysis, Table


async def _artifacts_of_type(db: AsyncSession, project_id: uuid.UUID, types: list[str]) -> list[Artifact]:
    stmt = (
        select(Artifact)
        .where(Artifact.project_id == project_id, Artifact.type.in_(types))
        .order_by(Artifact.created_at.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


def _render_artifacts(artifacts: list[Artifact], limit: int = 3) -> str:
    if not artifacts:
        return "(none yet)"
    chunks = []
    for a in artifacts[:limit]:
        chunks.append(f"### {a.title} ({a.type})\n\n{a.content[:4000]}")
    return "\n\n".join(chunks)


async def build_section_context(db: AsyncSession, project_id: uuid.UUID, section_key: str) -> str:
    if section_key in ("related_work",):
        artifacts = await _artifacts_of_type(db, project_id, ["literature_survey", "paper_analysis", "research_gap"])
        return "## Related Work Context\n\n" + _render_artifacts(artifacts, limit=6)

    if section_key in ("introduction",):
        artifacts = await _artifacts_of_type(
            db, project_id, ["research_gap", "research_ideas", "selected_research_idea", "literature_survey"]
        )
        return "## Introduction Context\n\n" + _render_artifacts(artifacts, limit=4)

    if section_key in ("methodology",):
        artifacts = await _artifacts_of_type(db, project_id, ["selected_research_idea", "methodology"])
        hyp_result = await db.execute(select(Hypothesis).where(Hypothesis.project_id == project_id))
        hyps = hyp_result.scalars().all()
        hyp_lines = "\n".join(f"- {h.ref} [{h.status}]: {h.statement}" for h in hyps) or "(none yet)"
        return f"## Methodology Context\n\n{_render_artifacts(artifacts)}\n\n### Hypotheses\n{hyp_lines}"

    if section_key in ("experimental_setup", "results"):
        exp_result = await db.execute(select(Experiment).where(Experiment.project_id == project_id))
        exps = exp_result.scalars().all()
        exp_lines = (
            "\n".join(
                f"- {e.ref} [{e.status}] ({e.type}): {e.title} | dataset={e.dataset} | metrics={e.metrics} | "
                f"baselines={e.baselines}"
                for e in exps
            )
            or "(none yet)"
        )
        analysis_result = await db.execute(
            select(ResultAnalysis).where(ResultAnalysis.project_id == project_id).order_by(ResultAnalysis.created_at.desc())
        )
        analyses = analysis_result.scalars().all()
        analysis_artifacts = await _artifacts_of_type(db, project_id, ["result_analysis"])
        fig_result = await db.execute(select(Figure).where(Figure.project_id == project_id))
        figures = fig_result.scalars().all()
        fig_lines = "\n".join(f"- {f.ref}: {f.title} ({f.visualization_type})" for f in figures) or "(none yet)"
        tab_result = await db.execute(select(Table).where(Table.project_id == project_id))
        tables = tab_result.scalars().all()
        tab_lines = "\n".join(f"- {t.ref}: {t.title}" for t in tables) or "(none yet)"
        return (
            f"## Experiments/Results Context\n\n### Experiments\n{exp_lines}\n\n"
            f"### Result Analyses ({len(analyses)})\n{_render_artifacts(analysis_artifacts, limit=3)}\n\n"
            f"### Available Figures\n{fig_lines}\n\n### Available Tables\n{tab_lines}"
        )

    if section_key in ("discussion", "limitations", "conclusion"):
        analysis_artifacts = await _artifacts_of_type(db, project_id, ["result_analysis", "experiment_recommendation"])
        return "## Discussion/Limitations/Conclusion Context\n\n" + _render_artifacts(analysis_artifacts, limit=4)

    if section_key in ("abstract", "title"):
        analysis_artifacts = await _artifacts_of_type(
            db, project_id, ["selected_research_idea", "result_analysis"]
        )
        return "## Abstract/Title Context\n\n" + _render_artifacts(analysis_artifacts, limit=3)

    return "(no specific context builder for this section - use search_documents/get_experiments as needed)"


__all__ = ["build_section_context"]
