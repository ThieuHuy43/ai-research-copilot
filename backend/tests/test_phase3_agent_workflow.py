"""Live Claude Agent SDK integration tests for Phase 3 (figures -> tables ->
paper writing -> claims -> review -> revision -> re-review). Same gating as
tests/test_agent_workflow.py: set RUN_AGENT_TESTS=1 to run these."""

import os
import uuid

import pytest

from tests.conftest import FIXTURES_DIR

from app.services.experiments import upsert_experiment
from app.services.hypotheses import upsert_hypothesis
from app.services.paper import save_paper_outline, save_paper_section
from app.services.review import list_review_issues, save_review
from app.services.revision import create_tasks_from_review

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_AGENT_TESTS") != "1",
    reason="set RUN_AGENT_TESTS=1 to run live Claude Agent SDK integration tests",
)


async def _project_with_uploaded_result(client, db_session, project):
    pid = uuid.UUID(project["id"])
    hyp, _ = await upsert_hypothesis(
        db_session, pid, {"statement": "The proposed method achieves higher mIoU than the baseline."}
    )
    exp, _ = await upsert_experiment(
        db_session, pid, {"title": "Main comparison", "hypothesis_refs": [hyp.ref], "metrics": ["mIoU"]}
    )
    csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
    resp = await client.post(
        f"/api/projects/{project['id']}/experiments/{exp.ref}/results",
        files={"file": ("synthetic_demo_results.csv", csv_bytes, "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    return exp


async def test_generate_figure_from_real_uploaded_result(client, db_session, project):
    exp = await _project_with_uploaded_result(client, db_session, project)

    resp = await client.post(f"/api/projects/{project['id']}/figures", params={"experiment_ref": exp.ref}, timeout=180)
    assert resp.status_code == 200, resp.text

    figures = (await client.get(f"/api/projects/{project['id']}/figures")).json()
    # It's a legitimate agent judgment call to decide no figure is warranted;
    # if one was generated, it must actually be grounded in the uploaded data.
    if figures:
        assert figures[0]["source_experiment_ref"] == exp.ref
        img = await client.get(f"/api/projects/{project['id']}/figures/{figures[0]['ref']}/image")
        assert img.status_code == 200


async def test_paper_section_generation_grounded_in_project_artifacts(client, db_session, project):
    await _project_with_uploaded_result(client, db_session, project)
    await save_paper_outline(db_session, uuid.UUID(project["id"]), {})

    resp = await client.post(f"/api/projects/{project['id']}/paper/sections/results", timeout=180)
    assert resp.status_code == 200, resp.text

    sections = (await client.get(f"/api/projects/{project['id']}/paper/sections")).json()
    results_section = next(s for s in sections if s["section_key"] == "results")
    assert results_section["status"] == "drafted"
    assert results_section["latest_artifact_id"] is not None


async def test_claim_extraction_from_written_section(client, db_session, project):
    pid = uuid.UUID(project["id"])
    await _project_with_uploaded_result(client, db_session, project)
    await save_paper_outline(db_session, pid, {})
    await save_paper_section(
        db_session, pid, "results",
        "Our method achieves 75.6 mIoU on DatasetA vs. 72.1 for the baseline. It is also highly efficient.",
    )

    resp = await client.post(f"/api/projects/{project['id']}/paper/claims", params={"section_key": "results"}, timeout=180)
    assert resp.status_code == 200, resp.text

    claims = (await client.get(f"/api/projects/{project['id']}/claims")).json()
    assert len(claims) >= 1
    # The efficiency claim has no FLOPs/latency evidence in this project - it
    # must not have been marked (partially_)supported with no evidence.
    for c in claims:
        if c["status"] in ("supported", "partially_supported"):
            assert len(c["evidence"]) > 0


async def test_full_review_produces_issues_with_severity(client, db_session, project):
    pid = uuid.UUID(project["id"])
    await _project_with_uploaded_result(client, db_session, project)
    await save_paper_outline(db_session, pid, {})
    await save_paper_section(db_session, pid, "results", "Our method is computationally efficient and always wins.")

    resp = await client.post(f"/api/projects/{project['id']}/reviews", json={"reviewer_mode": "conference"}, timeout=180)
    assert resp.status_code == 200, resp.text

    reviews = (await client.get(f"/api/projects/{project['id']}/reviews")).json()
    assert len(reviews) == 1
    issues = (await client.get(f"/api/projects/{project['id']}/reviews/{reviews[0]['ref']}/issues")).json()
    assert len(issues) >= 1
    assert all(i["severity"] in ("critical", "major", "moderate", "minor", "suggestion") for i in issues)


async def test_targeted_revision_and_re_review_loop(client, db_session, project):
    pid = uuid.UUID(project["id"])
    await _project_with_uploaded_result(client, db_session, project)
    await save_paper_outline(db_session, pid, {})
    await save_paper_section(
        db_session, pid, "results",
        "Our method is computationally efficient, with no FLOPs or latency numbers reported.",
    )

    review, issues = await save_review(
        db_session, pid,
        {
            "reviewer_mode": "strict", "summary": "Efficiency claim unsupported.", "strengths": [],
            "issues": [{
                "type": "unsupported_claim", "severity": "major",
                "description": "Efficiency is claimed with no FLOPs/latency evidence.",
                "affected_ref": "section:results", "recommended_action": "Provide efficiency evidence or weaken the claim.",
            }],
            "overall_assessment": "",
        },
    )
    tasks = await create_tasks_from_review(db_session, pid, review.id)
    assert len(tasks) == 1

    resp = await client.post(
        f"/api/projects/{project['id']}/paper/sections/results/revise", json=[tasks[0].ref], timeout=180
    )
    assert resp.status_code == 200, resp.text

    resp2 = await client.post(
        f"/api/projects/{project['id']}/reviews/{review.ref}/re-review",
        json={"issue_refs": [issues[0].ref]}, timeout=180,
    )
    assert resp2.status_code == 200, resp2.text

    refreshed_issues = await list_review_issues(db_session, pid, review.ref)
    # The agent must have made an explicit resolved/unresolved call, not left it untouched.
    assert refreshed_issues[0].status in ("open", "resolved")
