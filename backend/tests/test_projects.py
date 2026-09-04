async def test_create_project(client):
    resp = await client.post(
        "/api/projects",
        json={
            "name": "Sparse Attention Survey",
            "research_topic": "Efficient long-context transformers",
            "description": "Investigating sparse attention methods",
            "target_venue": "NeurIPS",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "Sparse Attention Survey"
    assert data["target_venue"] == "NeurIPS"
    assert "id" in data

    await client.delete(f"/api/projects/{data['id']}")


async def test_list_projects(client, project):
    resp = await client.get("/api/projects")
    assert resp.status_code == 200
    ids = [p["id"] for p in resp.json()]
    assert project["id"] in ids


async def test_get_project_dashboard_includes_research_state(client, project):
    resp = await client.get(f"/api/projects/{project['id']}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["project"]["id"] == project["id"]
    assert data["documents"] == []
    assert data["artifacts"] == []
    assert data["research_state"]["current_stage"] == "document_analysis"
    assert data["research_state"]["research_topic"] == project["research_topic"]


async def test_get_missing_project_404(client):
    resp = await client.get("/api/projects/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404


async def test_create_project_requires_name(client):
    resp = await client.post("/api/projects", json={"name": "", "research_topic": "x", "description": ""})
    assert resp.status_code == 422


async def test_delete_project_removes_storage_dir(client, project):
    from app.config import get_settings

    resp = await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("notes.txt", b"Some content about attention.", "text/plain")},
    )
    assert resp.status_code == 201
    project_dir = get_settings().storage_dir / project["id"]
    assert project_dir.exists()

    resp = await client.delete(f"/api/projects/{project['id']}")
    assert resp.status_code == 204
    assert not project_dir.exists()
