import asyncio
import uuid

from tests.conftest import FIXTURES_DIR


async def _wait_processed(client, project_id, document_id, timeout=30):
    for _ in range(timeout):
        resp = await client.get(f"/api/projects/{project_id}/documents/{document_id}")
        doc = resp.json()
        if doc["processing_status"] in ("processed", "failed"):
            return doc
        await asyncio.sleep(1)
    raise TimeoutError("document did not finish processing in time")


async def test_upload_and_process_pdf(client, project):
    pdf_bytes = (FIXTURES_DIR / "sample_paper_a.pdf").read_bytes()
    resp = await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("sample_paper_a.pdf", pdf_bytes, "application/pdf")},
    )
    assert resp.status_code == 201, resp.text
    doc = resp.json()
    assert doc["filename"] == "sample_paper_a.pdf"
    assert doc["processing_status"] in ("uploaded", "processing", "processed")

    doc = await _wait_processed(client, project["id"], doc["id"])
    assert doc["processing_status"] == "processed", doc.get("error_message")
    assert doc["extracted_metadata"]["page_count"] >= 1
    assert doc["extracted_metadata"]["char_count"] > 0


async def test_upload_txt(client, project):
    resp = await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("notes.txt", b"Abstract\nThis is a plain text research note about attention.", "text/plain")},
    )
    assert resp.status_code == 201
    doc = await _wait_processed(client, project["id"], resp.json()["id"])
    assert doc["processing_status"] == "processed"


async def test_reject_unsupported_file_type(client, project):
    resp = await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("data.csv", b"a,b,c\n1,2,3", "text/csv")},
    )
    assert resp.status_code == 400


async def test_reject_empty_file(client, project):
    resp = await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("empty.txt", b"", "text/plain")},
    )
    assert resp.status_code == 400


async def test_list_documents(client, project):
    await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("notes.txt", b"Some content about long-context transformers.", "text/plain")},
    )
    resp = await client.get(f"/api/projects/{project['id']}/documents")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


async def test_null_bytes_in_extracted_text_are_stripped(client, db_session, project):
    """Postgres' text type rejects NUL bytes outright (asyncpg
    CharacterNotInRepertoireError); pypdf occasionally emits them from
    malformed embedded fonts/streams. Regression test for that failure mode
    using a .txt file (goes through the same sanitization path) since it's
    simpler than constructing a malformed PDF.
    """
    resp = await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("has_null.txt", b"Before\x00After: attention is all you need.", "text/plain")},
    )
    doc = await _wait_processed(client, project["id"], resp.json()["id"])
    assert doc["processing_status"] == "processed", doc.get("error_message")

    from app.services.retrieval import get_document_full_text

    text = await get_document_full_text(db_session, uuid.UUID(doc["id"]))
    assert "\x00" not in text
    assert "BeforeAfter" in text


async def test_corrupt_pdf_fails_without_crashing(client, project):
    resp = await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("broken.pdf", b"%PDF-1.4 not a real pdf", "application/pdf")},
    )
    assert resp.status_code == 201
    doc = await _wait_processed(client, project["id"], resp.json()["id"])
    assert doc["processing_status"] == "failed"
    assert doc["error_message"]

    # The API itself must still be healthy after a failed document.
    health = await client.get("/api/health")
    assert health.status_code == 200
