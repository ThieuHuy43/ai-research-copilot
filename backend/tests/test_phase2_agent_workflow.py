"""Live Claude Agent SDK integration tests for Phase 2 (hypothesis ->
methodology -> experiment plan -> result analysis). Same gating as
tests/test_agent_workflow.py: set RUN_AGENT_TESTS=1 to run these."""

import os
import uuid
from datetime import datetime, timezone

import pytest

from tests.conftest import FIXTURES_DIR
from tests.test_documents import _wait_processed

from app.services.experiments import upsert_experiment
from app.services.hypotheses import upsert_hypothesis
from app.services.research_state import get_or_create_research_state

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_AGENT_TESTS") != "1",
    reason="set RUN_AGENT_TESTS=1 to run live Claude Agent SDK integration tests",
)


async def _project_with_selected_idea(client, db_session, project):
    """Seed a project straight to 'idea selected' without paying for a full
    Phase 1 pipeline run - that flow is already covered by
    tests/test_agent_workflow.py and tests/test_e2e.py."""
    pdf_bytes = (FIXTURES_DIR / "sample_paper_a.pdf").read_bytes()
    resp = await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("sample_paper_a.pdf", pdf_bytes, "application/pdf")},
    )
    await _wait_processed(client, project["id"], resp.json()["id"])

    pid = uuid.UUID(project["id"])
    state = await get_or_create_research_state(db_session, pid)
    state.research_gaps = [{"id": "GAP-1", "title": "Untested beyond 32k tokens"}]
    state.selected_idea = {
        "id": "IDEA-1",
        "idea": "Long-context extrapolation study",
        "research_gap": "GAP-1",
        "proposed_approach": "Extend evaluation to 64k+ tokens.",
        "selected_by": "user",
        "selected_at": datetime.now(timezone.utc).isoformat(),
        "source_idea_id": "IDEA-1",
    }
    state.research_ideas = [state.selected_idea]
    state.current_stage = "idea_selected"
    await db_session.commit()


async def test_generate_hypotheses_creates_grounded_hypotheses(client, db_session, project):
    await _project_with_selected_idea(client, db_session, project)

    resp = await client.post(f"/api/projects/{project['id']}/hypotheses", timeout=180)
    assert resp.status_code == 200, resp.text

    hyps = (await client.get(f"/api/projects/{project['id']}/hypotheses")).json()
    assert len(hyps) >= 1
    assert hyps[0]["ref"] == "H1"
    assert hyps[0]["statement"]
    assert hyps[0]["status"] == "draft"


async def test_refine_hypothesis_does_not_touch_approved_status(client, db_session, project):
    await _project_with_selected_idea(client, db_session, project)
    await client.post(f"/api/projects/{project['id']}/hypotheses", timeout=180)

    hyps = (await client.get(f"/api/projects/{project['id']}/hypotheses")).json()
    ref = hyps[0]["ref"]
    await client.patch(f"/api/projects/{project['id']}/hypotheses/{ref}", json={"status": "approved"})

    resp = await client.post(
        f"/api/projects/{project['id']}/hypotheses/{ref}/refine",
        json={"feedback": "Make the expected outcome more specific."},
        timeout=180,
    )
    assert resp.status_code == 200

    refreshed = next(h for h in (await client.get(f"/api/projects/{project['id']}/hypotheses")).json() if h["ref"] == ref)
    assert refreshed["status"] == "approved"


async def test_generate_methodology_creates_artifact(client, db_session, project):
    await _project_with_selected_idea(client, db_session, project)
    await upsert_hypothesis(db_session, uuid.UUID(project["id"]), {"statement": "Sparse attention holds at 64k tokens."})

    resp = await client.post(f"/api/projects/{project['id']}/methodology", timeout=180)
    assert resp.status_code == 200, resp.text

    artifacts = (await client.get(f"/api/projects/{project['id']}/artifacts", params={"type": "methodology"})).json()
    assert len(artifacts) == 1
    assert len(artifacts[0]["content"]) > 0


async def test_generate_experiment_plan_links_hypotheses(client, db_session, project):
    await _project_with_selected_idea(client, db_session, project)
    hyp, _ = await upsert_hypothesis(
        db_session, uuid.UUID(project["id"]), {"statement": "Sparse attention holds at 64k tokens."}
    )

    resp = await client.post(f"/api/projects/{project['id']}/experiments", timeout=180)
    assert resp.status_code == 200, resp.text

    experiments = (await client.get(f"/api/projects/{project['id']}/experiments")).json()
    assert len(experiments) >= 1
    assert any(hyp.ref in e["hypothesis_refs"] for e in experiments)


async def test_run_analysis_assesses_hypothesis_from_uploaded_results(client, db_session, project):
    await _project_with_selected_idea(client, db_session, project)
    hyp, _ = await upsert_hypothesis(
        db_session,
        uuid.UUID(project["id"]),
        {"statement": "The proposed method achieves higher mIoU than the baseline on DatasetA and DatasetB."},
    )
    exp, _ = await upsert_experiment(
        db_session,
        uuid.UUID(project["id"]),
        {"title": "Main comparison", "hypothesis_refs": [hyp.ref], "metrics": ["mIoU"]},
    )
    csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
    await client.post(
        f"/api/projects/{project['id']}/experiments/{exp.ref}/results",
        files={"file": ("synthetic_demo_results.csv", csv_bytes, "text/csv")},
    )

    resp = await client.post(f"/api/projects/{project['id']}/analysis", timeout=180)
    assert resp.status_code == 200, resp.text

    analyses = (await client.get(f"/api/projects/{project['id']}/analysis")).json()
    assert len(analyses) == 1
    assert len(analyses[0]["hypothesis_assessments"]) >= 1
    assessed_status = analyses[0]["hypothesis_assessments"][0]["status"]
    assert assessed_status in (
        "supported",
        "partially_supported",
        "not_supported",
        "inconclusive",
        "insufficient_evidence",
    )

    hyps = (await client.get(f"/api/projects/{project['id']}/hypotheses")).json()
    updated_hyp = next(h for h in hyps if h["ref"] == hyp.ref)
    assert updated_hyp["status"] == assessed_status
