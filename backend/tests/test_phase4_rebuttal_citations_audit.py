import uuid

from tests.test_documents import _wait_processed

from app.services.audit_log import list_audit_log
from app.services.citations import save_citation, verify_citation
from app.services.rebuttal import get_rebuttal_comment_by_ref, import_comment, save_response, update_status


async def test_import_rebuttal_comment_and_draft_response(db_session, project):
    pid = uuid.UUID(project["id"])
    comment = await import_comment(db_session, pid, {"reviewer_label": "Reviewer 2", "comment_id": "R2C1", "comment_text": "No efficiency evidence."})
    assert comment.ref == "RB-001"
    assert comment.status == "draft"

    updated = await save_response(
        db_session, pid, comment.ref,
        {"response_strategy": "requires_new_experiment", "response_draft": "We agree.", "evidence": [], "paper_change_required": "Add a latency table."},
    )
    assert updated.status == "reviewed"
    assert updated.response_strategy == "requires_new_experiment"

    fetched = await get_rebuttal_comment_by_ref(db_session, pid, comment.ref)
    assert fetched.response_draft == "We agree."


async def test_rebuttal_status_transitions(db_session, project):
    pid = uuid.UUID(project["id"])
    comment = await import_comment(db_session, pid, {"comment_text": "A concern."})
    updated = await update_status(db_session, pid, comment.ref, "approved")
    assert updated.status == "approved"


async def test_rebuttal_unknown_ref_returns_none(db_session, project):
    pid = uuid.UUID(project["id"])
    assert await save_response(db_session, pid, "RB-999", {"response_strategy": "already_addressed"}) is None
    assert await update_status(db_session, pid, "RB-999", "approved") is None


async def test_citation_without_document_stays_unverified(db_session, project):
    pid = uuid.UUID(project["id"])
    citation = await save_citation(db_session, pid, {"paper": "Some External Paper", "authors": ["Smith"], "year": 2023})
    assert citation.verification_status == "missing"  # default before any verify call

    verified, note = await verify_citation(db_session, pid, citation.ref)
    assert verified.verification_status == "unverified"
    assert "no linked" in note.lower()


async def test_citation_verified_against_real_uploaded_document(client, db_session, project):
    from tests.conftest import FIXTURES_DIR

    pid = uuid.UUID(project["id"])
    pdf_bytes = (FIXTURES_DIR / "sample_paper_a.pdf").read_bytes()
    resp = await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("sample_paper_a.pdf", pdf_bytes, "application/pdf")},
    )
    doc = await _wait_processed(client, project["id"], resp.json()["id"])
    assert doc["processing_status"] == "processed"

    from app.services.retrieval import get_document_full_text

    full_text = await get_document_full_text(db_session, uuid.UUID(doc["id"]))
    assert full_text, "expected extracted text from the fixture PDF"
    # Use a real early sentence-ish snippet from the doc as the "relevant passage" to verify against itself.
    snippet = full_text[:200]

    citation = await save_citation(
        db_session, pid, {"paper": doc["filename"], "relevant_passage": snippet, "source_document_id": uuid.UUID(doc["id"])}
    )
    verified, note = await verify_citation(db_session, pid, citation.ref)
    assert verified.verification_status in ("verified", "partially_verified")


async def test_citation_no_passage_match_flags_missing(client, db_session, project):
    from tests.conftest import FIXTURES_DIR

    pid = uuid.UUID(project["id"])
    pdf_bytes = (FIXTURES_DIR / "sample_paper_a.pdf").read_bytes()
    resp = await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("sample_paper_a.pdf", pdf_bytes, "application/pdf")},
    )
    doc = await _wait_processed(client, project["id"], resp.json()["id"])

    citation = await save_citation(
        db_session, pid,
        {"paper": "Unrelated", "relevant_passage": "kumquat marmalade spreadsheet quantum toaster", "source_document_id": uuid.UUID(doc["id"])},
    )
    verified, note = await verify_citation(db_session, pid, citation.ref)
    assert verified.verification_status in ("unverified", "missing")


async def test_audit_log_records_idea_selection(client, db_session, project):
    pid = uuid.UUID(project["id"])
    from app.services.research_state import get_or_create_research_state

    state = await get_or_create_research_state(db_session, pid)
    state.research_ideas = [{"id": "IDEA-1", "idea": "Test idea"}]
    await db_session.commit()

    resp = await client.post(f"/api/projects/{project['id']}/ideas/select", json={"idea_index": 0})
    assert resp.status_code == 200

    events = await list_audit_log(db_session, pid)
    assert any(e.event_type == "idea_selected" for e in events)


async def test_audit_log_records_hypothesis_approval(client, db_session, project):
    pid = uuid.UUID(project["id"])
    from app.services.hypotheses import upsert_hypothesis

    hyp, _ = await upsert_hypothesis(db_session, pid, {"statement": "A claim"})
    resp = await client.patch(f"/api/projects/{project['id']}/hypotheses/{hyp.ref}", json={"status": "approved"})
    assert resp.status_code == 200

    events = await list_audit_log(db_session, pid)
    assert any(e.event_type == "hypothesis_approved" and e.ref == hyp.ref for e in events)


async def test_audit_log_records_result_upload(client, db_session, project):
    from tests.conftest import FIXTURES_DIR

    pid = uuid.UUID(project["id"])
    from app.services.experiments import upsert_experiment

    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})
    csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
    resp = await client.post(
        f"/api/projects/{project['id']}/experiments/{exp.ref}/results",
        files={"file": ("synthetic_demo_results.csv", csv_bytes, "text/csv")},
    )
    assert resp.status_code == 201

    events = await list_audit_log(db_session, pid)
    assert any(e.event_type == "experiment_result_uploaded" for e in events)


# --- API-layer smoke tests for the new integrity router ---


async def test_evidence_graph_api_endpoint(client, db_session, project):
    from app.services.hypotheses import upsert_hypothesis

    await upsert_hypothesis(db_session, uuid.UUID(project["id"]), {"statement": "A claim"})
    resp = await client.get(f"/api/projects/{project['id']}/evidence")
    assert resp.status_code == 200
    body = resp.json()
    assert any(n["type"] == "hypothesis" for n in body["nodes"])


async def test_venues_api_endpoint(client, project):
    resp = await client.get(f"/api/projects/{project['id']}/venues")
    assert resp.status_code == 200
    keys = {v["key"] for v in resp.json()}
    assert "cvpr" in keys


async def test_select_venue_api_endpoint(client, project):
    resp = await client.post(f"/api/projects/{project['id']}/venue", json={"target_venue": "CVPR"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "loaded"

    dashboard = await client.get(f"/api/projects/{project['id']}")
    assert dashboard.json()["project"]["target_venue"] == "CVPR"


async def test_integrity_report_defaults_to_project_target_venue(client, project):
    """Regression: found live - the frontend calls GET /integrity-report with
    no venue query param, expecting "whatever venue this project has
    selected" rather than always "no venue"."""
    resp = await client.post(f"/api/projects/{project['id']}/venue", json={"target_venue": "CVPR"})
    assert resp.status_code == 200

    report = await client.get(f"/api/projects/{project['id']}/integrity-report")
    assert report.status_code == 200
    assert report.json()["venue_compliance"]["status"] == "loaded"
    assert report.json()["venue_compliance"]["venue"] == "CVPR"


async def test_submission_check_api_endpoint(client, project):
    resp = await client.post(f"/api/projects/{project['id']}/submission-check", json={"venue": None})
    assert resp.status_code == 200
    assert resp.json()["readiness_status"] == "not_ready"

    history = await client.get(f"/api/projects/{project['id']}/submission-check")
    assert len(history.json()) == 1


async def test_overrides_api_endpoint(client, project):
    resp = await client.post(
        f"/api/projects/{project['id']}/overrides",
        json={"target_type": "warning", "target_ref": "C001", "reason": "Will revise later"},
    )
    assert resp.status_code == 201
    listed = await client.get(f"/api/projects/{project['id']}/overrides")
    assert len(listed.json()) == 1
