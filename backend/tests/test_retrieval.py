import uuid

from tests.conftest import FIXTURES_DIR
from tests.test_documents import _wait_processed


async def test_search_project_chunks_finds_relevant_passage(client, db_session, project):
    pdf_bytes = (FIXTURES_DIR / "sample_paper_a.pdf").read_bytes()
    resp = await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("sample_paper_a.pdf", pdf_bytes, "application/pdf")},
    )
    doc = await _wait_processed(client, project["id"], resp.json()["id"])
    assert doc["processing_status"] == "processed"

    from app.services.retrieval import list_project_documents, search_project_chunks

    results = await search_project_chunks(db_session, uuid.UUID(project["id"]), "sparse attention efficiency")
    assert len(results) > 0
    assert results[0]["filename"] == "sample_paper_a.pdf"
    assert results[0]["relevance"] > 0
    assert "text" in results[0]

    docs = await list_project_documents(db_session, uuid.UUID(project["id"]))
    assert len(docs) == 1


async def test_search_scoped_to_project_returns_empty_for_other_project(client, db_session, project):
    from app.services.retrieval import search_project_chunks

    other_project_id = uuid.uuid4()
    results = await search_project_chunks(db_session, other_project_id, "anything")
    assert results == []
