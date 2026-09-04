import uuid

from app.models import Hypothesis
from app.services.hypotheses import list_hypotheses, upsert_hypothesis


async def test_create_hypothesis_auto_assigns_ref(db_session, project):
    hyp, warnings = await upsert_hypothesis(
        db_session, uuid.UUID(project["id"]), {"statement": "Module X improves accuracy."}
    )
    assert hyp.ref == "H1"
    assert hyp.status == "draft"
    assert warnings == []


async def test_create_hypothesis_refs_increment(db_session, project):
    pid = uuid.UUID(project["id"])
    h1, _ = await upsert_hypothesis(db_session, pid, {"statement": "First"})
    h2, _ = await upsert_hypothesis(db_session, pid, {"statement": "Second"})
    assert h1.ref == "H1"
    assert h2.ref == "H2"


async def test_update_hypothesis_by_ref(db_session, project):
    pid = uuid.UUID(project["id"])
    hyp, _ = await upsert_hypothesis(db_session, pid, {"statement": "Original"})
    updated, warnings = await upsert_hypothesis(db_session, pid, {"ref": hyp.ref, "statement": "Revised"})
    assert updated.id == hyp.id
    assert updated.statement == "Revised"
    assert warnings == []


async def test_agent_cannot_silently_overwrite_approved_hypothesis(client, db_session, project):
    pid = uuid.UUID(project["id"])
    hyp, _ = await upsert_hypothesis(db_session, pid, {"statement": "Original claim"})

    resp = await client.patch(f"/api/projects/{project['id']}/hypotheses/{hyp.ref}", json={"status": "approved"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"

    # PATCH went through a different AsyncSession (the ASGI app's own
    # get_db()); refresh db_session's cached copy so it sees that commit
    # (plain expire_all() + implicit lazy-load fails under async SQLAlchemy
    # with MissingGreenlet - refresh() is the supported async-safe way).
    await db_session.refresh(hyp)
    updated, warnings = await upsert_hypothesis(
        db_session, pid, {"ref": hyp.ref, "statement": "Agent tries to change this"}, actor="agent"
    )
    assert updated.statement == "Original claim"
    assert len(warnings) == 1
    assert hyp.ref in warnings[0]


async def test_agent_can_still_update_testability_notes_on_approved_hypothesis(client, db_session, project):
    pid = uuid.UUID(project["id"])
    hyp, _ = await upsert_hypothesis(db_session, pid, {"statement": "Claim"})
    await client.patch(f"/api/projects/{project['id']}/hypotheses/{hyp.ref}", json={"status": "approved"})
    await db_session.refresh(hyp)

    updated, warnings = await upsert_hypothesis(
        db_session, pid, {"ref": hyp.ref, "testability_notes": "Evidence from EXP-001 supports this."}, actor="agent"
    )
    assert updated.testability_notes == "Evidence from EXP-001 supports this."
    assert warnings == []


async def test_list_hypotheses_empty(db_session, project):
    hyps = await list_hypotheses(db_session, uuid.UUID(project["id"]))
    assert hyps == []


async def test_list_hypotheses_via_api(client, db_session, project):
    await upsert_hypothesis(db_session, uuid.UUID(project["id"]), {"statement": "A claim"})
    resp = await client.get(f"/api/projects/{project['id']}/hypotheses")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["statement"] == "A claim"


async def test_patch_missing_hypothesis_404(client, project):
    resp = await client.patch(f"/api/projects/{project['id']}/hypotheses/H99", json={"status": "approved"})
    assert resp.status_code == 404


async def test_hypothesis_stable_ref_unique_per_project(db_session, project):
    pid = uuid.UUID(project["id"])
    hyp, _ = await upsert_hypothesis(db_session, pid, {"statement": "Claim"})
    fetched = await db_session.get(Hypothesis, hyp.id)
    assert fetched.ref == "H1"
    assert fetched.project_id == pid
