"""Document ingestion pipeline: validate -> extract text -> chunk -> embed -> index.

Runs as a FastAPI BackgroundTask per uploaded document. A failure on one
document only marks that document 'failed' and never takes down the request
or other documents (see `process_document`).
"""

import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import delete

from app.config import get_settings
from app.database import async_session_factory
from app.logging_config import get_logger
from app.models import Document, DocumentChunk
from app.services.embeddings import embed_texts

logger = get_logger(__name__)

ALLOWED_EXTENSIONS = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".md": "md"}

SECTION_HEADING_RE = re.compile(
    r"^\s*(?:\d{1,2}[.\)]\s*)?"
    r"(abstract|introduction|related work|background|method(?:ology)?|approach|"
    r"experiments?|results?|discussion|conclusion|limitations?|future work|"
    r"references|acknowledgh?ments?|dataset|evaluation)\s*$",
    re.IGNORECASE,
)


class DocumentValidationError(Exception):
    pass


@dataclass
class PageText:
    page_number: int | None
    text: str


def validate_upload(filename: str, size_bytes: int) -> str:
    settings = get_settings()
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentValidationError(
            f"Unsupported file type '{ext}'. Allowed: {', '.join(ALLOWED_EXTENSIONS)}"
        )
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if size_bytes > max_bytes:
        raise DocumentValidationError(
            f"File exceeds max upload size of {settings.max_upload_size_mb}MB"
        )
    if size_bytes == 0:
        raise DocumentValidationError("File is empty")
    return ALLOWED_EXTENSIONS[ext]


def _sanitize_text(text: str) -> str:
    """Strip characters Postgres' text type can't store.

    PDF extraction (pypdf) occasionally emits NUL bytes and other C0 control
    characters from malformed embedded fonts/streams; Postgres rejects NUL
    outright (CharacterNotInRepertoireError) and the rest are just noise.
    Keeps common whitespace (\\n \\t \\r).
    """
    return "".join(ch for ch in text if ch in "\n\t\r" or ch >= " ")


def extract_pages(path: Path, file_type: str) -> list[PageText]:
    if file_type == "pdf":
        pages = _extract_pdf(path)
    elif file_type == "docx":
        pages = _extract_docx(path)
    else:
        pages = _extract_plain(path)
    return [PageText(page_number=p.page_number, text=_sanitize_text(p.text)) for p in pages]


def _extract_pdf(path: Path) -> list[PageText]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:  # noqa: BLE001
            raise DocumentValidationError("PDF is password-protected") from exc
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append(PageText(page_number=i, text=text))
    if not pages:
        raise DocumentValidationError("No extractable text found in PDF (scanned image PDFs are not supported)")
    return pages


def _extract_docx(path: Path) -> list[PageText]:
    from docx import Document as DocxDocument

    doc = DocxDocument(str(path))
    text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    if not text.strip():
        raise DocumentValidationError("No extractable text found in DOCX")
    return [PageText(page_number=None, text=text)]


def _extract_plain(path: Path) -> list[PageText]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    if not text.strip():
        raise DocumentValidationError("File is empty or unreadable")
    return [PageText(page_number=None, text=text)]


def extract_metadata(pages: list[PageText], filename: str) -> dict:
    full_text = "\n".join(p.text for p in pages)
    first_lines = [line.strip() for line in pages[0].text.splitlines() if line.strip()]
    title_guess = first_lines[0][:300] if first_lines else Path(filename).stem
    return {
        "title_guess": title_guess,
        "page_count": len({p.page_number for p in pages if p.page_number is not None}) or None,
        "char_count": len(full_text),
    }


def chunk_pages(pages: list[PageText], chunk_size: int, overlap: int) -> list[dict]:
    chunks: list[dict] = []
    current_section: str | None = None
    chunk_index = 0

    for page in pages:
        lines = page.text.splitlines()
        buffer = ""
        for line in lines:
            heading = SECTION_HEADING_RE.match(line.strip())
            if heading:
                current_section = heading.group(1).title()
            buffer += line + "\n"
            if len(buffer) >= chunk_size:
                chunks.append(
                    {
                        "chunk_index": chunk_index,
                        "page_number": page.page_number,
                        "section": current_section,
                        "text": buffer.strip(),
                    }
                )
                chunk_index += 1
                buffer = buffer[-overlap:]
        if buffer.strip():
            chunks.append(
                {
                    "chunk_index": chunk_index,
                    "page_number": page.page_number,
                    "section": current_section,
                    "text": buffer.strip(),
                }
            )
            chunk_index += 1
    return chunks


async def process_document(document_id: uuid.UUID) -> None:
    """Background task entry point. Never raises: failures are persisted on the row."""
    settings = get_settings()
    async with async_session_factory() as db:
        doc = await db.get(Document, document_id)
        if doc is None:
            logger.warning("process_document: document %s no longer exists", document_id)
            return
        try:
            doc.processing_status = "processing"
            await db.commit()

            path = Path(doc.storage_path)
            pages = extract_pages(path, doc.file_type)
            metadata = extract_metadata(pages, doc.filename)
            raw_chunks = chunk_pages(pages, settings.chunk_size_chars, settings.chunk_overlap_chars)
            if not raw_chunks:
                raise DocumentValidationError("Document produced no chunks after extraction")

            embeddings = await embed_texts([c["text"] for c in raw_chunks])

            await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
            for c, vector in zip(raw_chunks, embeddings, strict=True):
                db.add(
                    DocumentChunk(
                        document_id=document_id,
                        project_id=doc.project_id,
                        chunk_index=c["chunk_index"],
                        page_number=c["page_number"],
                        section=c["section"],
                        text=c["text"],
                        embedding=vector,
                    )
                )

            doc.extracted_metadata = metadata
            doc.processing_status = "processed"
            doc.error_message = None
            await db.commit()
            logger.info("Processed document %s (%d chunks)", document_id, len(raw_chunks))
        except Exception as exc:  # noqa: BLE001
            logger.exception("Failed to process document %s", document_id)
            await db.rollback()
            doc = await db.get(Document, document_id)
            if doc is not None:
                doc.processing_status = "failed"
                doc.error_message = _short_error_message(exc)
                await db.commit()


def _short_error_message(exc: Exception) -> str:
    """A user-facing message, not a full SQL/param dump (SQLAlchemy's str()
    on a DBAPIError includes the statement and every bound parameter)."""
    original = getattr(exc, "orig", None)
    message = str(original) if original is not None else str(exc)
    message = message.splitlines()[0] if message else exc.__class__.__name__
    return message[:500]
