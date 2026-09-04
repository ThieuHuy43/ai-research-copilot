import uuid

from app.services.claims import save_claims
from app.services.overrides import create_override
from app.services.review import save_review
from app.services.submission_readiness import compute_snapshot
from app.services.venue_router import venue_status
from app.venue_registry import resolve_venue


def test_venue_registry_resolves_cvpr_case_insensitive():
    info = resolve_venue("cvpr")
    assert info is not None
    assert info.display_name == "CVPR"
    assert info.writing_skill == "venue-cvpr"

    info_upper = resolve_venue("CVPR")
    assert info_upper is not None and info_upper.key == "cvpr"


def test_venue_registry_unknown_venue_returns_none():
    assert resolve_venue("SomeMadeUpVenueXYZ") is None


def test_venue_status_no_venue_selected():
    status = venue_status(None)
    assert status["status"] == "no_venue_selected"


def test_venue_status_unrecognized_venue_says_so_honestly():
    status = venue_status("NotARealVenue")
    assert status["status"] == "unrecognized_venue"
    assert "not available" in status["message"].lower()


def test_venue_status_recognized_but_no_skill_reports_unavailable():
    status = venue_status("ECCV")
    assert status["recognized"] is True
    assert status["status"] == "skill_unavailable"
    assert "unavailable" in status["message"].lower()


def test_venue_status_loaded_for_cvpr():
    status = venue_status("cvpr")
    assert status["status"] == "loaded"
    assert status["writing_skill"] == "venue-cvpr"


async def test_submission_readiness_not_ready_when_project_empty(db_session, project):
    pid = uuid.UUID(project["id"])
    snapshot = await compute_snapshot(db_session, pid)
    assert snapshot.readiness_status == "not_ready"
    assert snapshot.evidence_coverage["denominator"] == 0


async def test_submission_readiness_needs_revision_on_unsupported_claim(db_session, project):
    pid = uuid.UUID(project["id"])
    from app.services.paper import save_paper_section

    await save_paper_section(db_session, pid, "results", "Some text.")
    await save_claims(
        db_session, pid, "results",
        [{"text": "An unsupported claim.", "claim_type": "experimental_claim", "status": "unsupported", "evidence": []}],
    )
    snapshot = await compute_snapshot(db_session, pid)
    assert snapshot.readiness_status == "needs_revision"
    assert any(b["type"] == "unsupported_claim" for b in snapshot.blockers)


async def test_submission_readiness_override_suppresses_blocker(db_session, project):
    pid = uuid.UUID(project["id"])
    from app.services.paper import save_paper_section

    await save_paper_section(db_session, pid, "results", "Some text.")
    claims, _ = await save_claims(
        db_session, pid, "results",
        [{"text": "An unsupported claim.", "claim_type": "experimental_claim", "status": "unsupported", "evidence": []}],
    )
    ref = claims[0].ref

    await create_override(db_session, pid, "blocker", ref, "Accepted risk - will revise later")

    snapshot = await compute_snapshot(db_session, pid)
    assert not any(b["ref"] == ref for b in snapshot.blockers)
    assert any(w["ref"] == ref for w in snapshot.warnings)


async def test_submission_readiness_blocks_on_open_major_review_issue(db_session, project):
    pid = uuid.UUID(project["id"])
    from app.services.paper import save_paper_section

    await save_paper_section(db_session, pid, "results", "Clean text with no dangling refs.")
    review, issues = await save_review(
        db_session, pid,
        {
            "reviewer_mode": "strict", "summary": "s", "strengths": [],
            "issues": [{"type": "unsupported_claim", "severity": "major", "description": "d", "affected_ref": "section:results", "recommended_action": "a"}],
            "overall_assessment": "",
        },
    )
    snapshot = await compute_snapshot(db_session, pid)
    assert snapshot.readiness_status == "needs_revision"
    assert any(b["ref"] == issues[0].ref for b in snapshot.blockers)
