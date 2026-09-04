import uuid

from tests.conftest import FIXTURES_DIR

from app.services.experiments import list_experiments, upsert_experiment
from app.services.hypotheses import upsert_hypothesis


async def test_create_experiment_auto_assigns_ref(db_session, project):
    pid = uuid.UUID(project["id"])
    hyp, _ = await upsert_hypothesis(db_session, pid, {"statement": "A claim"})
    exp, warnings = await upsert_experiment(
        db_session, pid, {"title": "Main comparison", "hypothesis_refs": [hyp.ref]}
    )
    assert exp.ref == "EXP-001"
    assert exp.hypothesis_refs == [hyp.ref]
    assert exp.status == "planned"
    assert warnings == []


async def test_create_experiment_drops_unknown_hypothesis_ref(db_session, project):
    pid = uuid.UUID(project["id"])
    exp, warnings = await upsert_experiment(db_session, pid, {"title": "Ablation", "hypothesis_refs": ["H99"]})
    assert exp.hypothesis_refs == []
    assert len(warnings) == 1
    assert "H99" in warnings[0]


async def test_experiment_refs_increment_zero_padded(db_session, project):
    pid = uuid.UUID(project["id"])
    e1, _ = await upsert_experiment(db_session, pid, {"title": "First"})
    e2, _ = await upsert_experiment(db_session, pid, {"title": "Second"})
    assert e1.ref == "EXP-001"
    assert e2.ref == "EXP-002"


async def test_list_experiments_via_api(client, db_session, project):
    await upsert_experiment(db_session, uuid.UUID(project["id"]), {"title": "Main comparison"})
    resp = await client.get(f"/api/projects/{project['id']}/experiments")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


async def test_upload_result_and_validate_clean_data(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(
        db_session, pid, {"title": "Main comparison", "metrics": ["mIoU", "accuracy"]}
    )
    csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
    resp = await client.post(
        f"/api/projects/{project['id']}/experiments/{exp.ref}/results",
        files={"file": ("synthetic_demo_results.csv", csv_bytes, "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["validation_status"] == "valid"
    assert body["validation_messages"] == []
    assert len(body["raw_data"]) == 4
    assert body["detected_schema"]["columns"] == ["method", "dataset", "mIoU", "accuracy", "params", "flops"]


async def test_upload_result_flags_missing_declared_metric(client, db_session, project):
    """Regression test for the exact scenario in the Phase 2 spec's example:
    an experiment declares a metric the uploaded file doesn't have."""
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(
        db_session, pid, {"title": "Main comparison", "metrics": ["latency_ms"]}
    )
    csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
    resp = await client.post(
        f"/api/projects/{project['id']}/experiments/{exp.ref}/results",
        files={"file": ("synthetic_demo_results.csv", csv_bytes, "text/csv")},
    )
    body = resp.json()
    assert body["validation_status"] == "valid_with_warnings"
    assert any("latency_ms" in m for m in body["validation_messages"])


async def test_upload_result_flags_duplicate_and_missing_values(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    csv_bytes = b"method,dataset,mIoU\nA,X,10\nA,X,10\nB,X,\n"
    resp = await client.post(
        f"/api/projects/{project['id']}/experiments/{exp.ref}/results",
        files={"file": ("dup.csv", csv_bytes, "text/csv")},
    )
    body = resp.json()
    assert body["validation_status"] == "valid_with_warnings"
    joined = " ".join(body["validation_messages"])
    assert "duplicate" in joined.lower()
    assert "missing value" in joined.lower()


async def test_upload_result_rejects_unsupported_extension(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    resp = await client.post(
        f"/api/projects/{project['id']}/experiments/{exp.ref}/results",
        files={"file": ("data.pdf", b"%PDF fake", "application/pdf")},
    )
    assert resp.status_code == 400


async def test_upload_result_to_unknown_experiment_404(client, project):
    resp = await client.post(
        f"/api/projects/{project['id']}/experiments/EXP-999/results",
        files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert resp.status_code == 404


async def test_revalidate_result_endpoint(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison", "metrics": []})
    csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
    upload_resp = await client.post(
        f"/api/projects/{project['id']}/experiments/{exp.ref}/results",
        files={"file": ("synthetic_demo_results.csv", csv_bytes, "text/csv")},
    )
    result_id = upload_resp.json()["id"]
    assert upload_resp.json()["validation_status"] == "valid"

    # Declare a metric that isn't in the file, then re-validate without re-uploading.
    from app.models import Experiment

    experiment_row = await db_session.get(Experiment, exp.id)
    experiment_row.metrics = ["latency_ms"]
    await db_session.commit()

    resp = await client.post(f"/api/projects/{project['id']}/results/{result_id}/validate")
    assert resp.status_code == 200
    assert resp.json()["validation_status"] == "valid_with_warnings"


async def test_list_results_scoped_by_experiment(client, db_session, project):
    pid = uuid.UUID(project["id"])
    e1, _ = await upsert_experiment(db_session, pid, {"title": "First"})
    e2, _ = await upsert_experiment(db_session, pid, {"title": "Second"})
    csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
    for exp in (e1, e2):
        await client.post(
            f"/api/projects/{project['id']}/experiments/{exp.ref}/results",
            files={"file": ("r.csv", csv_bytes, "text/csv")},
        )

    resp = await client.get(f"/api/projects/{project['id']}/results", params={"experiment_ref": e1.ref})
    assert resp.status_code == 200
    assert len(resp.json()) == 1

    resp_all = await client.get(f"/api/projects/{project['id']}/results")
    assert len(resp_all.json()) == 2


async def test_experiment_status_advances_on_result_upload(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    assert exp.status == "planned"
    csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
    await client.post(
        f"/api/projects/{project['id']}/experiments/{exp.ref}/results",
        files={"file": ("r.csv", csv_bytes, "text/csv")},
    )
    # The upload happened through a different AsyncSession (the ASGI app's
    # own get_db() dependency); refresh so db_session sees that commit.
    await db_session.refresh(exp)
    experiments = await list_experiments(db_session, pid)
    assert experiments[0].status == "results_uploaded"
