"""End-to-end: Create Project -> Upload PDF -> Process -> Analyze -> Artifact -> Research State.

Live Claude Agent SDK call (the Analyze step), so gated the same way as
tests/test_agent_workflow.py: set RUN_AGENT_TESTS=1 to run it.
"""

import os

import pytest

from tests.conftest import FIXTURES_DIR
from tests.test_documents import _wait_processed

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_AGENT_TESTS") != "1",
    reason="set RUN_AGENT_TESTS=1 to run live Claude Agent SDK integration tests",
)


async def test_full_project_lifecycle(client):
    # 1. Create Project
    resp = await client.post(
        "/api/projects",
        json={
            "name": "E2E Test Project",
            "research_topic": "Efficient attention for long sequences",
            "description": "end-to-end smoke test",
        },
    )
    assert resp.status_code == 201
    project = resp.json()
    project_id = project["id"]

    try:
        # 2. Upload PDF
        pdf_bytes = (FIXTURES_DIR / "sample_paper_a.pdf").read_bytes()
        resp = await client.post(
            f"/api/projects/{project_id}/documents",
            files={"file": ("sample_paper_a.pdf", pdf_bytes, "application/pdf")},
        )
        assert resp.status_code == 201
        document = resp.json()

        # 3. Process PDF (background task; poll until done)
        document = await _wait_processed(client, project_id, document["id"])
        assert document["processing_status"] == "processed"
        assert document["extracted_metadata"]["char_count"] > 0

        # 4. Analyze (live Claude Agent SDK call)
        resp = await client.post(
            f"/api/projects/{project_id}/documents/{document['id']}/analyze", timeout=180
        )
        assert resp.status_code == 200, resp.text

        # 5. Create Artifact (the agent should have saved one via save_artifact)
        resp = await client.get(f"/api/projects/{project_id}/artifacts", params={"type": "paper_analysis"})
        assert resp.status_code == 200
        artifacts = resp.json()
        assert len(artifacts) == 1
        assert artifacts[0]["type"] == "paper_analysis"
        assert len(artifacts[0]["content"]) > 0

        # 6. Update Research State (current_stage should have moved off the initial default,
        #    or research_context should now be populated, or both)
        resp = await client.get(f"/api/projects/{project_id}/state")
        assert resp.status_code == 200
        state = resp.json()
        assert state["current_stage"] != "" and state["current_stage"] is not None

        # 7. Continue in a "later session": re-fetch the dashboard and confirm
        #    everything persisted is visible without re-running any step.
        resp = await client.get(f"/api/projects/{project_id}")
        assert resp.status_code == 200
        dashboard = resp.json()
        assert len(dashboard["documents"]) == 1
        assert len(dashboard["artifacts"]) == 1
        assert dashboard["research_state"]["current_stage"] == state["current_stage"]
    finally:
        await client.delete(f"/api/projects/{project_id}")
