"""Experiment result upload: parse + validate + persist.

Unlike document processing, this runs synchronously in the request (no
background task) - parsing a CSV/XLSX/JSON result file and running the
deterministic checks in app/services/result_validation.py is fast, with no
embedding step involved.
"""

import uuid
from pathlib import Path

import aiofiles
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.logging_config import get_logger
from app.models import Experiment, ExperimentResult
from app.services.audit_log import log_event
from app.services.result_validation import (
    ResultFileError,
    parse_result_file,
    validate_parsed_result,
    validate_upload,
)

logger = get_logger(__name__)


async def ingest_result_upload(
    db: AsyncSession,
    project_id: uuid.UUID,
    experiment: Experiment,
    filename: str,
    content: bytes,
) -> ExperimentResult:
    settings = get_settings()
    file_type = validate_upload(filename, len(content))

    parsed = parse_result_file(content, file_type)
    outcome = validate_parsed_result(parsed, expected_metrics=experiment.metrics)

    result_id = uuid.uuid4()
    project_dir = settings.storage_dir / str(project_id) / "results"
    project_dir.mkdir(parents=True, exist_ok=True)
    dest_path = project_dir / f"{result_id}{Path(filename).suffix.lower()}"
    async with aiofiles.open(dest_path, "wb") as f:
        await f.write(content)

    result = ExperimentResult(
        id=result_id,
        experiment_id=experiment.id,
        project_id=project_id,
        filename=filename,
        storage_path=str(dest_path),
        file_type=file_type,
        detected_schema=parsed.schema,
        raw_data=parsed.rows,
        validation_status=outcome.status,
        validation_messages=outcome.messages,
    )
    db.add(result)

    if experiment.status in ("planned", "awaiting_results"):
        experiment.status = "results_uploaded" if outcome.status != "invalid" else experiment.status

    await log_event(
        db, project_id, "experiment_result_uploaded",
        f"Uploaded '{filename}' for {experiment.ref} ({outcome.status}, {len(parsed.rows)} row(s))",
        ref=experiment.ref,
    )

    await db.commit()
    await db.refresh(result)
    logger.info(
        "Ingested result %s for experiment %s (%s, %d row(s))",
        result.id,
        experiment.ref,
        outcome.status,
        len(parsed.rows),
    )
    return result


__all__ = ["ingest_result_upload", "ResultFileError"]
