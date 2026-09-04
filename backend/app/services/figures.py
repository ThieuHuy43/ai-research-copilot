"""Figure CRUD + generation orchestration.

save_figure() is the seam between the agent's structured planning decision
(FigureSpec fields) and the deterministic renderer in figure_rendering.py -
see docs/phase-3-design.md §3-4. The agent never sees or writes plotting
code.
"""

import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.logging_config import get_logger
from app.models import Artifact, ExperimentResult, Figure
from app.services.experiments import get_experiment_by_ref, list_results_for_experiment
from app.services.figure_rendering import (
    FigureRenderError,
    FigureSpec,
    render_figure,
    render_reproduction_script,
    validate_figure_spec,
)

logger = get_logger(__name__)


class FigureGenerationError(ValueError):
    pass


async def list_figures(db: AsyncSession, project_id: uuid.UUID) -> list[Figure]:
    stmt = select(Figure).where(Figure.project_id == project_id).order_by(Figure.created_at)
    figures = list((await db.execute(stmt)).scalars().all())
    changed = False
    for fig in figures:
        if await _is_stale(db, fig) and fig.status != "needs_update":
            fig.status = "needs_update"
            changed = True
    if changed:
        await db.commit()
    return figures


async def _is_stale(db: AsyncSession, fig: Figure) -> bool:
    if not fig.source_experiment_ref or fig.source_result_created_at is None:
        return False
    exp = await get_experiment_by_ref(db, fig.project_id, fig.source_experiment_ref)
    if exp is None:
        return False
    results = await list_results_for_experiment(db, exp.id)
    return any(r.created_at > fig.source_result_created_at for r in results)


async def get_figure_by_ref(db: AsyncSession, project_id: uuid.UUID, ref: str) -> Figure | None:
    stmt = select(Figure).where(Figure.project_id == project_id, Figure.ref == ref)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _next_ref(db: AsyncSession, project_id: uuid.UUID) -> str:
    existing = await list_figures(db, project_id)
    n = 1
    for f in existing:
        if f.ref.startswith("FIG-") and f.ref[4:].isdigit():
            n = max(n, int(f.ref[4:]) + 1)
    return f"FIG-{n:03d}"


async def save_figure(db: AsyncSession, project_id: uuid.UUID, data: dict) -> tuple[Figure, list[str]]:
    warnings: list[str] = []
    settings = get_settings()

    experiment_ref = data.get("source_experiment_ref", "")
    experiment = await get_experiment_by_ref(db, project_id, experiment_ref) if experiment_ref else None
    if experiment is None:
        raise FigureGenerationError(f"No experiment with ref '{experiment_ref}'.")

    results = await list_results_for_experiment(db, experiment.id)
    if not results:
        raise FigureGenerationError(f"No results uploaded yet for {experiment.ref}.")

    result_id = data.get("source_result_id")
    result: ExperimentResult | None = None
    if result_id:
        result = next((r for r in results if str(r.id) == str(result_id)), None)
    if result is None:
        result = results[-1]  # most recently uploaded, if not specified
        if result_id:
            warnings.append(f"source_result_id '{result_id}' not found; used the latest result instead.")

    if result.validation_status == "invalid":
        raise FigureGenerationError(
            f"Result {result.id} for {experiment.ref} is invalid ({'; '.join(result.validation_messages)}); "
            "cannot generate a figure from it."
        )

    spec = FigureSpec(
        visualization_type=data["visualization_type"],
        title=data["title"],
        x_field=data.get("x_field", ""),
        y_field=data.get("y_field", ""),
        series_field=data.get("series_field", ""),
        dataset_field=data.get("dataset_field", ""),
        x_label=data.get("x_label", ""),
        y_label=data.get("y_label", ""),
    )
    outcome = validate_figure_spec(spec, result.detected_schema.get("columns", []), len(result.raw_data))
    if not outcome.ok:
        raise FigureGenerationError("Figure spec failed data validation: " + "; ".join(outcome.messages))

    ref = await _next_ref(db, project_id)
    fig_dir = settings.storage_dir / str(project_id) / "figures"
    png_path = fig_dir / f"{ref}.png"
    pdf_path = fig_dir / f"{ref}.pdf"
    try:
        render_figure(spec, result.raw_data, png_path, pdf_path)
    except FigureRenderError as exc:
        raise FigureGenerationError(str(exc)) from exc

    code_artifact = Artifact(
        project_id=project_id,
        type="figure_code",
        title=f"{ref} - Reproduction Script",
        content=render_reproduction_script(spec, result.raw_data),
        source_references=[experiment.ref, str(result.id)],
    )
    db.add(code_artifact)

    caption_artifact = None
    if data.get("caption"):
        caption_artifact = Artifact(
            project_id=project_id,
            type="figure_caption",
            title=f"{ref} - Caption",
            content=data["caption"],
            source_references=[experiment.ref],
        )
        db.add(caption_artifact)

    interpretation_artifact = None
    if data.get("interpretation"):
        interp = data["interpretation"]
        interp_md = (
            f"## Observation\n\n{interp.get('observation', '')}\n\n"
            f"## Interpretation\n\n{interp.get('interpretation', '')}\n\n"
            f"## Limitations\n\n{interp.get('limitations', '')}\n\n"
            f"## Potential Conclusion\n\n{interp.get('potential_conclusion', '')}\n"
        )
        interpretation_artifact = Artifact(
            project_id=project_id,
            type="figure_interpretation",
            title=f"{ref} - Interpretation",
            content=interp_md,
            source_references=[experiment.ref],
        )
        db.add(interpretation_artifact)

    await db.flush()

    figure = Figure(
        project_id=project_id,
        ref=ref,
        title=spec.title,
        purpose=data.get("purpose", ""),
        research_question=data.get("research_question", ""),
        source_experiment_ref=experiment.ref,
        source_result_id=result.id,
        source_result_created_at=result.created_at,
        visualization_type=spec.visualization_type,
        x_field=spec.x_field,
        y_field=spec.y_field,
        series_field=spec.series_field,
        dataset_field=spec.dataset_field,
        png_path=str(png_path),
        pdf_path=str(pdf_path),
        code_artifact_id=code_artifact.id,
        caption_artifact_id=caption_artifact.id if caption_artifact else None,
        interpretation_artifact_id=interpretation_artifact.id if interpretation_artifact else None,
        status="current",
        notes=data.get("notes", ""),
    )
    db.add(figure)
    await db.commit()
    await db.refresh(figure)
    logger.info("Generated figure %s (%s) for project %s", figure.ref, figure.visualization_type, project_id)
    return figure, warnings


__all__ = ["save_figure", "list_figures", "get_figure_by_ref", "FigureGenerationError"]
