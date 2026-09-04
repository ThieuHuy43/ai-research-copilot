import uuid

from app.services.claims import save_claims, verify_claim
from app.services.experiments import upsert_experiment
from app.services.integrity import check_claim_overstatement, compute_provenance_quality
from app.services.tables import save_table


async def _upload_synthetic_result(client, project_id: str, experiment_ref: str) -> None:
    from tests.conftest import FIXTURES_DIR

    csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
    resp = await client.post(
        f"/api/projects/{project_id}/experiments/{experiment_ref}/results",
        files={"file": ("synthetic_demo_results.csv", csv_bytes, "text/csv")},
    )
    assert resp.status_code == 201, resp.text


async def test_provenance_quality_verified_when_evidence_resolves(db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    quality = await compute_provenance_quality(db_session, pid, [{"type": "experiment", "ref": exp.ref}])
    assert quality == "verified"


async def test_provenance_quality_unverified_when_ref_missing(db_session, project):
    pid = uuid.UUID(project["id"])
    quality = await compute_provenance_quality(db_session, pid, [{"type": "experiment", "ref": "EXP-999"}])
    assert quality == "unverified"


async def test_provenance_quality_insufficient_when_no_evidence(db_session, project):
    pid = uuid.UUID(project["id"])
    quality = await compute_provenance_quality(db_session, pid, [])
    assert quality == "insufficient_provenance"


async def test_provenance_quality_partially_verified_mixed(db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    quality = await compute_provenance_quality(
        db_session, pid, [{"type": "experiment", "ref": exp.ref}, {"type": "experiment", "ref": "EXP-999"}]
    )
    assert quality == "partially_verified"


async def test_keyword_overstatement_detected(db_session, project):
    pid = uuid.UUID(project["id"])
    overstated, notes = await check_claim_overstatement(db_session, pid, "Our method is universally superior.", [])
    assert overstated
    assert "universally" in notes.lower()


async def test_normal_claim_not_overstated(db_session, project):
    pid = uuid.UUID(project["id"])
    overstated, notes = await check_claim_overstatement(
        db_session, pid, "Our method achieves higher mIoU under the evaluated setting.", []
    )
    assert not overstated
    assert notes == ""


async def test_detect_table_overstatement_none_when_table_actually_supports_claim(client, db_session, project):
    """spec §18's own example, the 'not mismatched' side: the underlying
    table genuinely shows the claimed method winning every row, so the
    table-vs-claim check specifically should find nothing wrong (tested in
    isolation from the separate absolute-language keyword check, which
    fires on "outperforms all" regardless of whether it's currently true -
    see test_keyword_overstatement_detected)."""
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    await _upload_synthetic_result(client, project["id"], exp.ref)
    table, _ = await save_table(
        db_session, pid,
        {"title": "Main Results", "table_type": "main_results", "source_experiment_refs": [exp.ref], "columns": ["method", "dataset", "mIoU"]},
    )

    from app.services.integrity import detect_table_overstatement

    note = await detect_table_overstatement(
        db_session, pid, "Our method outperforms all baselines.", [{"type": "table", "ref": table.ref}]
    )
    assert note is None


async def test_detect_table_overstatement_flags_when_table_contradicts_claim(db_session, project):
    """A table where the claimed method does NOT actually win every row -
    the check must catch this, quoting the contradicting value."""
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    csv_bytes = b"method,mIoU\nOurs,72.0\nBaseline,80.0\n"

    from app.database import async_session_factory
    from app.services.experiment_results import ingest_result_upload

    async with async_session_factory() as fresh_db:
        fresh_exp = await fresh_db.get(type(exp), exp.id)
        await ingest_result_upload(fresh_db, pid, fresh_exp, "adversarial.csv", csv_bytes)

    table, _ = await save_table(
        db_session, pid,
        {"title": "Main Results", "table_type": "main_results", "source_experiment_refs": [exp.ref], "columns": ["method", "mIoU"]},
    )

    from app.services.integrity import detect_table_overstatement

    note = await detect_table_overstatement(
        db_session, pid, "Our method outperforms all baselines.", [{"type": "table", "ref": table.ref}]
    )
    assert note is not None
    assert "80.0" in note


async def test_save_claims_computes_provenance_and_overstatement(db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    claims, warnings = await save_claims(
        db_session, pid, "results",
        [{
            "text": "Our method is universally superior to all baselines.",
            "claim_type": "experimental_claim", "status": "supported",
            "evidence": [{"type": "experiment", "ref": exp.ref}],
        }],
    )
    assert claims[0].provenance_quality == "verified"
    assert claims[0].overstated is True
    assert any("universally" in w.lower() for w in warnings)


async def test_verify_claim_recomputes_deterministic_flags(db_session, project):
    pid = uuid.UUID(project["id"])
    claims, _ = await save_claims(
        db_session, pid, "results",
        [{"text": "A modest claim.", "claim_type": "method_claim", "status": "needs_evidence", "evidence": []}],
    )
    ref = claims[0].ref

    claim, warnings = await verify_claim(db_session, pid, ref)
    assert claim.provenance_quality == "insufficient_provenance"
    assert warnings == []


async def test_verify_claim_with_judged_status_respects_evidence_guard(db_session, project):
    pid = uuid.UUID(project["id"])
    claims, _ = await save_claims(
        db_session, pid, "results",
        [{"text": "An unproven claim.", "claim_type": "method_claim", "status": "needs_evidence", "evidence": []}],
    )
    ref = claims[0].ref

    # Agent tries to judge it "supported" with no evidence attached - guard downgrades it.
    claim, warnings = await verify_claim(db_session, pid, ref, judged_status="supported", judged_reasoning="looks right")
    assert claim.status == "needs_evidence"
    assert any("downgraded" in w for w in warnings)


async def test_verify_claim_unknown_ref(db_session, project):
    pid = uuid.UUID(project["id"])
    claim, warnings = await verify_claim(db_session, pid, "C999")
    assert claim is None
    assert "C999" in warnings[0]


async def test_verify_claim_idempotent_call_does_not_advance_updated_at(db_session, project):
    """A routine re-verify that reaches the same conclusion must not bump
    updated_at, or every paper section mentioning the claim would be
    flagged stale on every idempotent 'Verify All Claims' click - the same
    false-positive class fixed for the `produces` staleness edge."""
    pid = uuid.UUID(project["id"])
    claims, _ = await save_claims(
        db_session, pid, "results",
        [{"text": "A modest claim.", "claim_type": "method_claim", "status": "needs_evidence", "evidence": []}],
    )
    ref = claims[0].ref

    first, _ = await verify_claim(db_session, pid, ref)
    first_updated_at = first.updated_at

    second, _ = await verify_claim(db_session, pid, ref)
    assert second.updated_at == first_updated_at
