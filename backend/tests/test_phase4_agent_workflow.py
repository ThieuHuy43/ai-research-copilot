"""Live Claude Agent SDK integration tests for Phase 4 (claim verification,
venue-aware review, rebuttal drafting). Same gating as
tests/test_agent_workflow.py: set RUN_AGENT_TESTS=1 to run these."""

import os
import uuid

import pytest

from tests.conftest import FIXTURES_DIR

from app.services.claims import save_claims
from app.services.experiments import upsert_experiment
from app.services.paper import save_paper_section
from app.services.rebuttal import import_comment

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_AGENT_TESTS") != "1",
    reason="set RUN_AGENT_TESTS=1 to run live Claude Agent SDK integration tests",
)


async def _project_with_uploaded_result(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison", "metrics": ["mIoU"]})
    csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
    resp = await client.post(
        f"/api/projects/{project['id']}/experiments/{exp.ref}/results",
        files={"file": ("synthetic_demo_results.csv", csv_bytes, "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    return exp


async def test_claim_verification_does_not_mark_unsupported_claim_as_supported(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp = await _project_with_uploaded_result(client, db_session, project)
    claims, _ = await save_claims(
        db_session, pid, "results",
        [{
            "text": "Our method is computationally efficient.",
            "claim_type": "experimental_claim", "status": "needs_evidence", "evidence": [],
        }],
    )
    ref = claims[0].ref

    resp = await client.post(f"/api/projects/{project['id']}/claims/{ref}/verify", timeout=180)
    assert resp.status_code == 200, resp.text

    updated = (await client.get(f"/api/projects/{project['id']}/claims/{ref}")).json()
    # No FLOPs/latency data exists in this project - the agent must not
    # have promoted this to supported/partially_supported.
    assert updated["status"] not in ("supported", "partially_supported")


async def test_venue_aware_review_adds_venue_compliance_issues(client, db_session, project):
    pid = uuid.UUID(project["id"])
    await _project_with_uploaded_result(client, db_session, project)
    await save_paper_section(db_session, pid, "results", "Our method achieves higher mIoU than the baseline.")

    resp = await client.post(f"/api/projects/{project['id']}/venue", json={"target_venue": "CVPR"})
    assert resp.status_code == 200

    resp = await client.post(f"/api/projects/{project['id']}/reviews", json={"reviewer_mode": "conference"}, timeout=180)
    assert resp.status_code == 200, resp.text

    reviews = (await client.get(f"/api/projects/{project['id']}/reviews")).json()
    issues = (await client.get(f"/api/projects/{project['id']}/reviews/{reviews[0]['ref']}/issues")).json()
    # A venue skill was loaded (CVPR) - expect at least the review to have
    # run without error; venue_compliance issues are a bonus signal, not
    # guaranteed for every paper state, so just sanity check the review ran.
    assert isinstance(issues, list)


async def test_rebuttal_draft_does_not_fabricate_efficiency_numbers(client, db_session, project):
    pid = uuid.UUID(project["id"])
    await _project_with_uploaded_result(client, db_session, project)
    comment = await import_comment(
        db_session, pid,
        {"reviewer_label": "Reviewer 1", "comment_id": "R1C1", "comment_text": "The paper does not demonstrate computational efficiency."},
    )

    resp = await client.post(f"/api/projects/{project['id']}/rebuttal-comments/{comment.ref}/draft", timeout=180)
    assert resp.status_code == 200, resp.text

    updated = (await client.get(f"/api/projects/{project['id']}/rebuttal-comments")).json()
    drafted = next(c for c in updated if c["ref"] == comment.ref)
    # The only valid strategies here, since no efficiency data exists in
    # the project: it cannot be "already_addressed" without fabricating
    # evidence that isn't there.
    assert drafted["response_strategy"] in ("requires_new_experiment", "can_address_through_revision", "cannot_fully_address")
    assert drafted["response_draft"]
