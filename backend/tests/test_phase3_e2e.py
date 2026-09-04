"""End-to-end: Result Analysis -> Generate Figure -> Generate Caption ->
Create Paper Outline -> Write Results Section -> Extract Claims -> Run
Review -> Detect Unsupported Claim -> Create Revision Task -> Revise
Section -> Re-review. This is the exact demo narrative from the Phase 3
spec's §69, run against the synthetic demo data (clearly labeled, never
presented as real evidence - same rule as Phase 2).

Live Claude Agent SDK calls throughout: set RUN_AGENT_TESTS=1.
"""

import os

import pytest

from tests.conftest import FIXTURES_DIR

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_AGENT_TESTS") != "1",
    reason="set RUN_AGENT_TESTS=1 to run live Claude Agent SDK integration tests",
)


async def test_full_analysis_to_revised_paper_lifecycle(client):
    resp = await client.post(
        "/api/projects",
        json={
            "name": "Phase 3 E2E Test Project (SYNTHETIC DEMO DATA)",
            "research_topic": "Efficient segmentation methods",
            "description": "phase 3 end-to-end test - synthetic demo data only",
        },
    )
    project = resp.json()
    project_id = project["id"]

    try:
        # --- Seed straight to "results uploaded" (Phase 1/2 pipeline already
        # covered end-to-end by test_e2e.py / test_phase2_e2e.py). ---
        resp = await client.post(f"/api/projects/{project_id}/hypotheses", timeout=180)
        # No selected idea yet is fine - hypothesis generation still runs
        # (grounded in whatever context exists) for this seed step; what
        # matters for this test is the Phase 3 loop below.
        hyps = (await client.get(f"/api/projects/{project_id}/hypotheses")).json()
        hyp_ref = hyps[0]["ref"] if hyps else None

        resp = await client.post(f"/api/projects/{project_id}/experiments", timeout=180)
        experiments = (await client.get(f"/api/projects/{project_id}/experiments")).json()
        if not experiments:
            # Fall back to a directly-created experiment if the agent didn't
            # propose one without a methodology/hypothesis in place.
            from app.database import async_session_factory
            from app.services.experiments import upsert_experiment
            import uuid as uuid_module

            async with async_session_factory() as db:
                exp, _ = await upsert_experiment(
                    db, uuid_module.UUID(project_id),
                    {"title": "Main comparison", "hypothesis_refs": [hyp_ref] if hyp_ref else [], "metrics": ["mIoU"]},
                )
                exp_ref = exp.ref
        else:
            exp_ref = experiments[0]["ref"]

        csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
        resp = await client.post(
            f"/api/projects/{project_id}/experiments/{exp_ref}/results",
            files={"file": ("synthetic_demo_results.csv", csv_bytes, "text/csv")},
        )
        assert resp.status_code == 201, resp.text

        # 1. Result Analysis
        resp = await client.post(f"/api/projects/{project_id}/analysis", timeout=180)
        assert resp.status_code == 200, resp.text

        # 2. Generate Figure
        resp = await client.post(f"/api/projects/{project_id}/figures", params={"experiment_ref": exp_ref}, timeout=180)
        assert resp.status_code == 200, resp.text
        figures = (await client.get(f"/api/projects/{project_id}/figures")).json()

        # 3. Create Paper Outline
        resp = await client.post(f"/api/projects/{project_id}/paper/outline", timeout=180)
        assert resp.status_code == 200, resp.text
        sections = (await client.get(f"/api/projects/{project_id}/paper/sections")).json()
        assert len(sections) >= 1

        # 4. Write Results Section
        resp = await client.post(f"/api/projects/{project_id}/paper/sections/results", timeout=180)
        assert resp.status_code == 200, resp.text
        sections = (await client.get(f"/api/projects/{project_id}/paper/sections")).json()
        results_section = next(s for s in sections if s["section_key"] == "results")
        assert results_section["latest_artifact_id"] is not None

        # 5. Extract Claims
        resp = await client.post(f"/api/projects/{project_id}/paper/claims", params={"section_key": "results"}, timeout=180)
        assert resp.status_code == 200, resp.text
        claims = (await client.get(f"/api/projects/{project_id}/claims")).json()
        assert len(claims) >= 1

        # 6. Run Review -> Detect Unsupported Claim(s)
        resp = await client.post(f"/api/projects/{project_id}/reviews", json={"reviewer_mode": "conference"}, timeout=180)
        assert resp.status_code == 200, resp.text
        reviews = (await client.get(f"/api/projects/{project_id}/reviews")).json()
        assert len(reviews) == 1
        review_ref = reviews[0]["ref"]
        issues = (await client.get(f"/api/projects/{project_id}/reviews/{review_ref}/issues")).json()
        assert len(issues) >= 1  # dataset is tiny/synthetic - always something to flag

        # 7. Create Revision Task(s) from the review
        resp = await client.post(f"/api/projects/{project_id}/reviews/{review_ref}/revision-tasks")
        assert resp.status_code == 200, resp.text
        tasks = resp.json()
        assert len(tasks) >= 1
        task_ref = tasks[0]["ref"]

        # 8. Revise Section
        resp = await client.post(
            f"/api/projects/{project_id}/paper/sections/results/revise", json=[task_ref], timeout=180
        )
        assert resp.status_code == 200, resp.text
        # The previous version must still exist (nothing destroyed).
        history = (await client.get(f"/api/projects/{project_id}/paper/sections/results/history")).json()
        assert len(history) >= 2

        # 9. Re-review
        resp = await client.post(
            f"/api/projects/{project_id}/reviews/{review_ref}/re-review",
            json={"issue_refs": [issues[0]["ref"]]}, timeout=180,
        )
        assert resp.status_code == 200, resp.text

        # 10. "Close and reopen": everything is queryable from persisted state.
        dashboard = (await client.get(f"/api/projects/{project_id}")).json()
        assert dashboard["research_state"]["current_stage"] in (
            "analysis", "figures", "writing", "review", "revision",
        )
    finally:
        await client.delete(f"/api/projects/{project_id}")
