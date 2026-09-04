"""End-to-end: Select Idea -> Generate Hypothesis -> Create Methodology ->
Create Experiment -> Upload CSV -> Validate Result -> Analyze Result ->
Update Research State. Live Claude Agent SDK calls throughout, gated the
same way as tests/test_phase2_agent_workflow.py: set RUN_AGENT_TESTS=1.

Uses clearly-labeled synthetic_demo_results.csv (never presented as real
research evidence - see docs/phase-2-design.md and the result-analysis
skill's synthetic-data rule).
"""

import os

import pytest

from tests.conftest import FIXTURES_DIR
from tests.test_documents import _wait_processed

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_AGENT_TESTS") != "1",
    reason="set RUN_AGENT_TESTS=1 to run live Claude Agent SDK integration tests",
)


async def test_full_hypothesis_to_analysis_lifecycle(client):
    # Setup: a project with a processed document and a generated+selected idea
    # (reuses Phase 1's pipeline, already covered end-to-end by test_e2e.py -
    # kept short here since Phase 2's own loop is what's under test).
    resp = await client.post(
        "/api/projects",
        json={
            "name": "Phase 2 E2E Test Project",
            "research_topic": "Efficient attention for long sequences",
            "description": "phase 2 end-to-end test",
        },
    )
    project = resp.json()
    project_id = project["id"]

    try:
        pdf_bytes = (FIXTURES_DIR / "sample_paper_a.pdf").read_bytes()
        resp = await client.post(
            f"/api/projects/{project_id}/documents",
            files={"file": ("sample_paper_a.pdf", pdf_bytes, "application/pdf")},
        )
        document = await _wait_processed(client, project_id, resp.json()["id"])
        assert document["processing_status"] == "processed"

        await client.post(f"/api/projects/{project_id}/literature-survey", timeout=180)
        await client.post(f"/api/projects/{project_id}/research-gaps", timeout=180)
        await client.post(f"/api/projects/{project_id}/ideas", timeout=180)

        # 1. Select Idea
        resp = await client.post(f"/api/projects/{project_id}/ideas/select", json={"idea_index": 0})
        assert resp.status_code == 200
        state = resp.json()
        assert state["selected_idea"] is not None
        assert state["selected_idea"]["selected_by"] == "user"
        assert state["current_stage"] == "idea_selected"

        artifacts = (await client.get(f"/api/projects/{project_id}/artifacts")).json()
        assert any(a["type"] == "selected_research_idea" for a in artifacts)

        # 2. Generate Hypothesis
        resp = await client.post(f"/api/projects/{project_id}/hypotheses", timeout=180)
        assert resp.status_code == 200, resp.text
        hyps = (await client.get(f"/api/projects/{project_id}/hypotheses")).json()
        assert len(hyps) >= 1
        hyp_ref = hyps[0]["ref"]

        resp = await client.patch(f"/api/projects/{project_id}/hypotheses/{hyp_ref}", json={"status": "approved"})
        assert resp.status_code == 200

        # 3. Create Methodology
        resp = await client.post(f"/api/projects/{project_id}/methodology", timeout=180)
        assert resp.status_code == 200, resp.text
        methodology_artifacts = (
            await client.get(f"/api/projects/{project_id}/artifacts", params={"type": "methodology"})
        ).json()
        assert len(methodology_artifacts) == 1

        # 4. Create Experiment
        resp = await client.post(f"/api/projects/{project_id}/experiments", timeout=180)
        assert resp.status_code == 200, resp.text
        experiments = (await client.get(f"/api/projects/{project_id}/experiments")).json()
        assert len(experiments) >= 1
        exp_ref = experiments[0]["ref"]

        # 5. Upload CSV (synthetic demo data, clearly labeled)
        csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
        resp = await client.post(
            f"/api/projects/{project_id}/experiments/{exp_ref}/results",
            files={"file": ("synthetic_demo_results.csv", csv_bytes, "text/csv")},
        )
        assert resp.status_code == 201, resp.text
        result = resp.json()
        result_id = result["id"]

        # 6. Validate Result (already ran on upload; re-run explicitly too)
        assert result["validation_status"] in ("valid", "valid_with_warnings")
        resp = await client.post(f"/api/projects/{project_id}/results/{result_id}/validate")
        assert resp.status_code == 200
        assert resp.json()["validation_status"] in ("valid", "valid_with_warnings")

        # 7. Analyze Result
        resp = await client.post(f"/api/projects/{project_id}/analysis", timeout=180)
        assert resp.status_code == 200, resp.text
        analyses = (await client.get(f"/api/projects/{project_id}/analysis")).json()
        assert len(analyses) == 1
        assert len(analyses[0]["observations"]) >= 1

        analysis_artifacts = (
            await client.get(f"/api/projects/{project_id}/artifacts", params={"type": "result_analysis"})
        ).json()
        assert len(analysis_artifacts) == 1

        # 8. Update Research State
        resp = await client.get(f"/api/projects/{project_id}/state")
        assert resp.status_code == 200
        final_state = resp.json()
        assert final_state["current_stage"] == "analysis"

        # 9. "Close and reopen": the dashboard reflects everything without
        #    re-running any step.
        dashboard = (await client.get(f"/api/projects/{project_id}")).json()
        assert dashboard["research_state"]["current_stage"] == "analysis"
        assert len(dashboard["artifacts"]) >= 4  # selected_idea, methodology, experiment_plan, result_analysis (+more)
    finally:
        await client.delete(f"/api/projects/{project_id}")
