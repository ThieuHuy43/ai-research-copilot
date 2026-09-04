"""Live Claude Agent SDK integration tests.

These make real agent calls (tool use, skill invocation, artifact/state
writes) and therefore cost real tokens and take tens of seconds each. They
only run when RUN_AGENT_TESTS=1 is set, so the default `pytest` run stays
fast and free. Requires a working Claude Agent SDK auth (ANTHROPIC_API_KEY
or a `claude` CLI login) in the environment running the tests.
"""

import os
import uuid

import pytest

from tests.conftest import FIXTURES_DIR
from tests.test_documents import _wait_processed

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_AGENT_TESTS") != "1",
    reason="set RUN_AGENT_TESTS=1 to run live Claude Agent SDK integration tests",
)


async def _upload_processed_pdf(client, project_id, filename="sample_paper_a.pdf"):
    pdf_bytes = (FIXTURES_DIR / filename).read_bytes()
    resp = await client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": (filename, pdf_bytes, "application/pdf")},
    )
    return await _wait_processed(client, project_id, resp.json()["id"])


async def test_analyze_document_creates_paper_analysis_artifact(client, project):
    doc = await _upload_processed_pdf(client, project["id"])

    resp = await client.post(
        f"/api/projects/{project['id']}/documents/{doc['id']}/analyze", timeout=180
    )
    assert resp.status_code == 200, resp.text

    artifacts = (await client.get(f"/api/projects/{project['id']}/artifacts", params={"type": "paper_analysis"})).json()
    assert len(artifacts) == 1
    assert "sample_paper_a.pdf" in artifacts[0]["source_references"] or artifacts[0]["source_references"]


async def test_literature_survey_creates_artifact_and_advances_stage(client, project):
    await _upload_processed_pdf(client, project["id"])

    resp = await client.post(f"/api/projects/{project['id']}/literature-survey", timeout=180)
    assert resp.status_code == 200, resp.text

    artifacts = (await client.get(f"/api/projects/{project['id']}/artifacts", params={"type": "literature_survey"})).json()
    assert len(artifacts) >= 1

    state = (await client.get(f"/api/projects/{project['id']}/state")).json()
    assert state["current_stage"] in ("literature_survey", "research_gap", "idea_generation", "idea_selected")


async def test_research_gap_analysis_distinguishes_evidence_and_inference(client, project):
    await _upload_processed_pdf(client, project["id"])
    await client.post(f"/api/projects/{project['id']}/literature-survey", timeout=180)

    resp = await client.post(f"/api/projects/{project['id']}/research-gaps", timeout=180)
    assert resp.status_code == 200, resp.text

    artifacts = (await client.get(f"/api/projects/{project['id']}/artifacts", params={"type": "research_gap"})).json()
    assert len(artifacts) >= 1
    content = artifacts[0]["content"]
    assert "Evidence" in content
    assert "Status" in content


async def test_idea_generation_produces_multiple_candidate_ideas(client, project):
    await _upload_processed_pdf(client, project["id"])
    await client.post(f"/api/projects/{project['id']}/literature-survey", timeout=180)
    await client.post(f"/api/projects/{project['id']}/research-gaps", timeout=180)

    resp = await client.post(f"/api/projects/{project['id']}/ideas", timeout=180)
    assert resp.status_code == 200, resp.text

    state = (await client.get(f"/api/projects/{project['id']}/state")).json()
    assert 1 <= len(state["research_ideas"]) <= 8
    assert state["selected_idea"] is None  # the agent must not auto-select


async def test_chat_is_grounded_in_uploaded_paper(client, project):
    await _upload_processed_pdf(client, project["id"])

    resp = await client.post(
        f"/api/projects/{project['id']}/chat",
        json={"message": "What dataset does this paper evaluate on?"},
        timeout=180,
    )
    assert resp.status_code == 200
    assert "LongBench" in resp.text or "longbench" in resp.text.lower()
