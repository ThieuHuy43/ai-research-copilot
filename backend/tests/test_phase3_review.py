import uuid

from tests.conftest import FIXTURES_DIR

from app.services.consistency_check import run_consistency_checks
from app.services.experiments import upsert_experiment
from app.services.paper import save_paper_section
from app.services.review import apply_re_review, get_issue_by_ref, list_review_issues, save_review
from app.services.revision import create_tasks_from_review, list_revision_tasks


async def _upload_synthetic_result(client, project_id: str, experiment_ref: str) -> None:
    csv_bytes = (FIXTURES_DIR / "synthetic_demo_results.csv").read_bytes()
    resp = await client.post(
        f"/api/projects/{project_id}/experiments/{experiment_ref}/results",
        files={"file": ("synthetic_demo_results.csv", csv_bytes, "text/csv")},
    )
    assert resp.status_code == 201, resp.text


async def test_consistency_check_flags_dangling_reference(db_session, project):
    pid = uuid.UUID(project["id"])
    await save_paper_section(db_session, pid, "results", "As shown in FIG-999, our method wins.")

    issues = await run_consistency_checks(db_session, pid)
    assert any(i["type"] == "reference_error" and "FIG-999" in i["description"] for i in issues)


async def test_consistency_check_flags_numeric_mismatch(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison", "metrics": ["mIoU"]})
    await _upload_synthetic_result(client, project["id"], exp.ref)

    await save_paper_section(db_session, pid, "results", "Our method achieves mIoU=99.9 on DatasetA.")

    issues = await run_consistency_checks(db_session, pid)
    assert any(i["type"] == "result_mismatch" and "99.9" in i["description"] for i in issues)


async def test_consistency_check_passes_matching_number(client, db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison", "metrics": ["mIoU"]})
    await _upload_synthetic_result(client, project["id"], exp.ref)

    await save_paper_section(db_session, pid, "results", "Our method achieves mIoU=75.6 on DatasetA.")

    issues = await run_consistency_checks(db_session, pid)
    assert not any(i["type"] == "result_mismatch" for i in issues)


async def test_save_review_merges_consistency_issues_with_agent_issues(db_session, project):
    pid = uuid.UUID(project["id"])
    await save_paper_section(db_session, pid, "results", "As shown in TAB-999, we win everywhere.")

    review, issues = await save_review(
        db_session, pid,
        {
            "reviewer_mode": "conference",
            "summary": "Solid but needs efficiency evidence.",
            "strengths": ["Clear motivation"],
            "issues": [
                {
                    "type": "unsupported_claim", "severity": "major",
                    "description": "No FLOPs/latency comparison provided.",
                    "affected_ref": "section:results", "recommended_action": "Add an efficiency experiment.",
                }
            ],
            "overall_assessment": "Needs one more revision cycle.",
        },
    )
    assert review.ref == "REVIEW-001"
    types = {i.type for i in issues}
    assert "unsupported_claim" in types
    assert "reference_error" in types  # from the deterministic consistency pre-pass
    assert all(i.status == "open" for i in issues)


async def test_create_tasks_from_review_routes_by_issue_type(db_session, project):
    pid = uuid.UUID(project["id"])
    review, issues = await save_review(
        db_session, pid,
        {
            "reviewer_mode": "strict",
            "summary": "s", "strengths": [],
            "issues": [
                {"type": "missing_experiment", "severity": "major", "description": "No ablation.", "affected_ref": "section:results", "recommended_action": "Run an ablation."},
                {"type": "writing_problem", "severity": "minor", "description": "Unclear sentence.", "affected_ref": "section:introduction", "recommended_action": "Rewrite it."},
            ],
            "overall_assessment": "",
        },
    )
    tasks = await create_tasks_from_review(db_session, pid, review.id)
    assert len(tasks) == 2
    routing = {t.review_issue_ref: t.routed_to for t in tasks}
    by_type = {i.ref: i.type for i in issues}
    for issue_ref, task_route in routing.items():
        if by_type[issue_ref] == "missing_experiment":
            assert task_route == "experiment_planning"
        else:
            assert task_route == "writing"

    # Issues that got a task should now be "accepted", not still "open".
    refreshed = await list_review_issues(db_session, pid, review.ref)
    assert all(i.status == "accepted" for i in refreshed)

    all_tasks = await list_revision_tasks(db_session, pid)
    assert len(all_tasks) == 2


async def test_apply_re_review_only_changes_status_on_explicit_call(db_session, project):
    pid = uuid.UUID(project["id"])
    review, issues = await save_review(
        db_session, pid,
        {"reviewer_mode": "conference", "summary": "s", "strengths": [], "issues": [
            {"type": "unsupported_claim", "severity": "major", "description": "d", "affected_ref": "section:results", "recommended_action": "a"},
        ], "overall_assessment": ""},
    )
    issue_ref = issues[0].ref

    # Editing a section does NOT itself resolve anything.
    await save_paper_section(db_session, pid, "results", "Revised text with an efficiency claim now.")
    still_open = await get_issue_by_ref(db_session, pid, issue_ref)
    assert still_open.status == "open"

    # Only the explicit re-review assessment call changes status.
    warnings = await apply_re_review(db_session, pid, [{"issue_ref": issue_ref, "resolved": True, "notes": "Added FLOPs table."}])
    assert warnings == []
    resolved = await get_issue_by_ref(db_session, pid, issue_ref)
    assert resolved.status == "resolved"


async def test_apply_re_review_unknown_ref_warns(db_session, project):
    pid = uuid.UUID(project["id"])
    warnings = await apply_re_review(db_session, pid, [{"issue_ref": "REV-999", "resolved": True}])
    assert len(warnings) == 1
    assert "REV-999" in warnings[0]
