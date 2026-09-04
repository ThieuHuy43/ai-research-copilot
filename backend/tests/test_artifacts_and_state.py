import uuid

from app.models import Artifact


async def test_create_and_list_artifact(project, db_session, client):
    artifact = Artifact(
        project_id=uuid.UUID(project["id"]),
        type="paper_analysis",
        title="Efficient Attention Mechanisms",
        content="## Paper Analysis\n\nResearch Problem: ...",
        source_references=["sample_paper_a.pdf"],
    )
    db_session.add(artifact)
    await db_session.commit()
    await db_session.refresh(artifact)

    resp = await client.get(f"/api/projects/{project['id']}/artifacts")
    assert resp.status_code == 200
    artifacts = resp.json()
    assert len(artifacts) == 1
    assert artifacts[0]["title"] == "Efficient Attention Mechanisms"
    assert artifacts[0]["source_references"] == ["sample_paper_a.pdf"]

    resp = await client.get(f"/api/projects/{project['id']}/artifacts/{artifact.id}")
    assert resp.status_code == 200
    assert resp.json()["type"] == "paper_analysis"


async def test_filter_artifacts_by_type(client, db_session, project):
    for t, title in [("paper_analysis", "A"), ("research_gap", "B"), ("research_gap", "C")]:
        db_session.add(Artifact(project_id=uuid.UUID(project["id"]), type=t, title=title, content="x"))
    await db_session.commit()

    resp = await client.get(f"/api/projects/{project['id']}/artifacts", params={"type": "research_gap"})
    assert resp.status_code == 200
    titles = {a["title"] for a in resp.json()}
    assert titles == {"B", "C"}


async def test_artifact_not_found(client, project):
    resp = await client.get(f"/api/projects/{project['id']}/artifacts/{uuid.uuid4()}")
    assert resp.status_code == 404


async def test_research_state_defaults(client, project):
    resp = await client.get(f"/api/projects/{project['id']}/state")
    assert resp.status_code == 200
    state = resp.json()
    assert state["current_stage"] == "document_analysis"
    assert state["research_gaps"] == []
    assert state["research_ideas"] == []
    assert state["selected_idea"] is None


async def test_select_idea_updates_state(client, db_session, project):
    from app.services.research_state import get_or_create_research_state

    state = await get_or_create_research_state(db_session, uuid.UUID(project["id"]))
    state.research_ideas = [
        {"idea": "Idea One", "motivation": "m1"},
        {"idea": "Idea Two", "motivation": "m2"},
    ]
    await db_session.commit()

    resp = await client.post(f"/api/projects/{project['id']}/ideas/select", json={"idea_index": 1})
    assert resp.status_code == 200
    body = resp.json()
    assert body["selected_idea"]["idea"] == "Idea Two"
    assert body["current_stage"] == "idea_selected"


async def test_select_idea_out_of_range_rejected(client, project):
    resp = await client.post(f"/api/projects/{project['id']}/ideas/select", json={"idea_index": 0})
    assert resp.status_code == 400


async def test_context_brief_reflects_state(db_session, project):
    from app.services.research_state import build_context_brief, get_or_create_research_state

    state = await get_or_create_research_state(db_session, uuid.UUID(project["id"]))
    state.current_stage = "literature_survey"
    state.selected_idea = {"idea": "Chosen Direction"}
    await db_session.commit()

    brief = await build_context_brief(db_session, uuid.UUID(project["id"]))
    assert "literature_survey" in brief
    assert "Chosen Direction" in brief
    assert project["name"] in brief
