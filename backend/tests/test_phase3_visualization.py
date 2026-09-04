import uuid
from pathlib import Path

from tests.conftest import FIXTURES_DIR

from app.services.experiments import upsert_experiment
from app.services.figures import FigureGenerationError, list_figures, save_figure
from app.services.tables import TableGenerationError, save_table


async def _upload_synthetic_result(client, project_id: str, experiment_ref: str) -> None:
    csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
    resp = await client.post(
        f"/api/projects/{project_id}/experiments/{experiment_ref}/results",
        files={"file": ("synthetic_demo_results.csv", csv_bytes, "text/csv")},
    )
    assert resp.status_code == 201, resp.text


async def test_save_figure_renders_files_and_metadata(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison", "metrics": ["mIoU"]})
    await _upload_synthetic_result(client, project["id"], exp.ref)

    figure, warnings = await save_figure(
        db_session,
        pid,
        {
            "title": "mIoU by dataset",
            "source_experiment_ref": exp.ref,
            "visualization_type": "bar_chart",
            "x_field": "dataset",
            "y_field": "mIoU",
            "series_field": "method",
            "caption": "Figure compares mIoU across datasets.",
            "interpretation": {"observation": "Ours is higher on both datasets.", "interpretation": "", "limitations": "", "potential_conclusion": ""},
        },
    )

    assert figure.ref == "FIG-001"
    assert figure.status == "current"
    assert warnings == []
    assert Path(figure.png_path).exists()
    assert Path(figure.pdf_path).exists()
    assert figure.code_artifact_id is not None
    assert figure.caption_artifact_id is not None
    assert figure.interpretation_artifact_id is not None


async def test_save_figure_rejects_unknown_field(db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    # No results uploaded yet at all.
    try:
        await save_figure(
            db_session, pid,
            {"title": "X", "source_experiment_ref": exp.ref, "visualization_type": "bar_chart", "x_field": "dataset", "y_field": "mIoU"},
        )
        assert False, "expected FigureGenerationError"
    except FigureGenerationError as exc:
        assert "No results uploaded" in str(exc)


async def test_save_figure_rejects_field_not_in_schema(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    await _upload_synthetic_result(client, project["id"], exp.ref)

    try:
        await save_figure(
            db_session, pid,
            {"title": "X", "source_experiment_ref": exp.ref, "visualization_type": "bar_chart", "x_field": "not_a_column", "y_field": "mIoU"},
        )
        assert False, "expected FigureGenerationError"
    except FigureGenerationError as exc:
        assert "not_a_column" in str(exc)


async def test_figure_marked_needs_update_when_newer_result_uploaded(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    await _upload_synthetic_result(client, project["id"], exp.ref)

    figure, _ = await save_figure(
        db_session, pid,
        {"title": "X", "source_experiment_ref": exp.ref, "visualization_type": "bar_chart", "x_field": "dataset", "y_field": "mIoU"},
    )
    assert figure.status == "current"

    # A newer result lands for the same experiment.
    await _upload_synthetic_result(client, project["id"], exp.ref)

    figures = await list_figures(db_session, pid)
    assert figures[0].status == "needs_update"


async def test_save_table_extracts_real_rows_no_fabrication(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    await _upload_synthetic_result(client, project["id"], exp.ref)

    table, warnings = await save_table(
        db_session, pid,
        {
            "title": "Main Results",
            "table_type": "main_results",
            "source_experiment_refs": [exp.ref],
            "columns": ["method", "dataset", "mIoU"],
        },
    )
    assert table.ref == "TAB-001"
    assert len(table.rows) == 4
    # Every value in every row must be traceable to the actual uploaded CSV -
    # spot check one row exactly matches the fixture data.
    assert {"method": "Baseline", "dataset": "DatasetA", "mIoU": "72.1"} in table.rows
    assert warnings == []


async def test_save_table_requires_columns_for_result_backed_type(db_session, project):
    pid = uuid.UUID(project["id"])
    try:
        await save_table(db_session, pid, {"title": "X", "table_type": "main_results", "source_experiment_refs": [], "columns": []})
        assert False, "expected TableGenerationError"
    except TableGenerationError:
        pass


async def test_save_table_configuration_backed_flags_unverifiable_values(db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Setup", "dataset": "500 training images"})

    table, warnings = await save_table(
        db_session, pid,
        {
            "title": "Dataset Stats",
            "table_type": "dataset_stats",
            "source_experiment_refs": [exp.ref],
            "columns": ["split", "count"],
            "rows": [{"split": "train", "count": "9999"}],
        },
    )
    assert table.rows == [{"split": "train", "count": "9999"}]
    assert any("9999" in w for w in warnings)
