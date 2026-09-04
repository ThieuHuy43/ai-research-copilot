"""Scientific table CRUD (spec §14).

Two provenance modes, documented in docs/phase-3-design.md §5:
- result-backed (main_results/ablation/complexity): rows are extracted
  server-side from the cited ExperimentResults' stored raw_data - the
  agent never types in a number that ends up in the table.
- configuration-backed (dataset_stats/hyperparameter): the agent supplies
  rows sourced from Experiment.dataset/configuration; a best-effort
  substring provenance check flags (not blocks) values it can't find
  there.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models import Artifact, Table
from app.services.experiments import get_experiment_by_ref

logger = get_logger(__name__)

RESULT_BACKED_TYPES = {"main_results", "ablation", "complexity"}
CONFIGURATION_BACKED_TYPES = {"dataset_stats", "hyperparameter"}


class TableGenerationError(ValueError):
    pass


async def list_tables(db: AsyncSession, project_id: uuid.UUID) -> list[Table]:
    stmt = select(Table).where(Table.project_id == project_id).order_by(Table.created_at)
    return list((await db.execute(stmt)).scalars().all())


async def get_table_by_ref(db: AsyncSession, project_id: uuid.UUID, ref: str) -> Table | None:
    stmt = select(Table).where(Table.project_id == project_id, Table.ref == ref)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _next_ref(db: AsyncSession, project_id: uuid.UUID) -> str:
    existing = await list_tables(db, project_id)
    n = 1
    for t in existing:
        if t.ref.startswith("TAB-") and t.ref[4:].isdigit():
            n = max(n, int(t.ref[4:]) + 1)
    return f"TAB-{n:03d}"


def _render_markdown(title: str, columns: list[str], rows: list[dict]) -> str:
    lines = [f"# {title}", "", "| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(c, "")) for c in columns) + " |")
    return "\n".join(lines)


async def _extract_result_backed_rows(
    db: AsyncSession, project_id: uuid.UUID, experiment_refs: list[str], columns: list[str]
) -> tuple[list[dict], list[str]]:
    from app.services.experiments import list_results_for_experiment

    warnings: list[str] = []
    rows: list[dict] = []
    for ref in experiment_refs:
        exp = await get_experiment_by_ref(db, project_id, ref)
        if exp is None:
            warnings.append(f"Unknown experiment ref '{ref}' - skipped.")
            continue
        results = await list_results_for_experiment(db, exp.id)
        valid_results = [r for r in results if r.validation_status != "invalid"]
        if not valid_results:
            warnings.append(f"{ref} has no valid uploaded results - skipped.")
            continue
        result = valid_results[-1]
        available = set(result.detected_schema.get("columns", []))
        missing_cols = [c for c in columns if c not in available]
        if missing_cols:
            warnings.append(f"{ref}'s result is missing column(s) {missing_cols}; those cells left blank.")
        for raw_row in result.raw_data:
            rows.append({c: raw_row.get(c, "") for c in columns})
    return rows, warnings


def _check_provenance(rows: list[dict], experiment_config_text: str) -> list[str]:
    warnings: list[str] = []
    for row in rows:
        for key, value in row.items():
            text = str(value)
            if text and any(ch.isdigit() for ch in text) and text not in experiment_config_text:
                warnings.append(
                    f"Value '{value}' for column '{key}' was not found verbatim in the cited experiment's "
                    "dataset/configuration text - please double-check it against the source before trusting it."
                )
    return warnings


async def save_table(db: AsyncSession, project_id: uuid.UUID, data: dict) -> tuple[Table, list[str]]:
    warnings: list[str] = []
    table_type = data.get("table_type", "main_results")
    columns = data.get("columns", [])
    experiment_refs = data.get("source_experiment_refs", [])

    if table_type in RESULT_BACKED_TYPES:
        if not experiment_refs or not columns:
            raise TableGenerationError(
                f"table_type='{table_type}' requires source_experiment_refs and columns to extract from real data."
            )
        rows, extract_warnings = await _extract_result_backed_rows(db, project_id, experiment_refs, columns)
        warnings.extend(extract_warnings)
        if not rows:
            raise TableGenerationError("No rows could be extracted from the cited experiment results.")
    else:
        rows = data.get("rows", [])
        if not rows or not columns:
            raise TableGenerationError(f"table_type='{table_type}' requires columns and rows.")
        config_text = ""
        for ref in experiment_refs:
            exp = await get_experiment_by_ref(db, project_id, ref)
            if exp is not None:
                config_text += f" {exp.dataset} {exp.configuration}"
        warnings.extend(_check_provenance(rows, config_text))

    ref = await _next_ref(db, project_id)
    artifact = Artifact(
        project_id=project_id,
        type="table",
        title=data.get("title", ref),
        content=_render_markdown(data.get("title", ref), columns, rows),
        source_references=experiment_refs,
    )
    db.add(artifact)
    await db.flush()

    table = Table(
        project_id=project_id,
        ref=ref,
        title=data.get("title", ref),
        table_type=table_type,
        source_experiment_refs=experiment_refs,
        columns=columns,
        rows=rows,
        provenance_warnings=warnings,
        artifact_id=artifact.id,
    )
    db.add(table)
    await db.commit()
    await db.refresh(table)
    logger.info("Generated table %s (%s) for project %s", table.ref, table.table_type, project_id)
    return table, warnings


__all__ = ["save_table", "list_tables", "get_table_by_ref", "TableGenerationError"]
