import hashlib
from pathlib import Path
import re
from typing import Any
import uuid
import pymupdf
from sqlalchemy.orm import Session

from app.core.config import DOCUMENTS_DIR, settings
from app.models.document import DocumentChunk, DocumentPage, PolicyDocument
from app.schemas.document import (
    DocumentChunkResponse,
    DocumentPageResponse,
    PolicyDocumentDetailResponse,
    PolicyDocumentSummary,
)

MAX_PDF_BYTES = 50 * 1024 * 1024  # 50 MB

_SECTION_HEADING_RE = re.compile(
    r"^(?:Chapter\s+[IVXLCDM\d]+\s*[-–:]\s*.+|[A-Z]\.\s+[A-Z][A-Za-z0-9 ,\-–()/]{2,80}|Annex(?:ure)?\s*[-–]?\s*[IVXLCDM\d]+.*)$"
)
_CLAUSE_REF_RE = re.compile(r"^\s*(\d+(?:\.\d+)?\.|\(\d+\)|\([a-z]{1,3}\))(?:\s+|$)")


class DocumentServiceError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def sanitize_filename(filename: str) -> str:
    """Return a safe basename preserving the original filename without path traversal."""
    base = Path(filename or "").name.replace("\x00", "").strip()
    if not base:
        raise DocumentServiceError("Filename is required.", status_code=400)
    return base[:255]


def validate_pdf_upload(filename: str, content: bytes) -> str:
    safe_name = sanitize_filename(filename)
    if not safe_name.lower().endswith(".pdf"):
        raise DocumentServiceError("Only .pdf files are supported.", status_code=400)
    if not content:
        raise DocumentServiceError("Uploaded PDF file is empty.", status_code=400)
    if len(content) > MAX_PDF_BYTES:
        raise DocumentServiceError(
            f"PDF exceeds maximum allowed size of {MAX_PDF_BYTES // (1024 * 1024)} MB.",
            status_code=413,
        )
    if not content.lstrip()[:8].startswith(b"%PDF-"):
        raise DocumentServiceError("Invalid PDF file: missing %PDF- header.", status_code=400)
    return safe_name


def _normalize_page_text(raw: str) -> str:
    lines = [line.rstrip() for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    # Collapse runs of 3+ empty lines to 2
    cleaned: list[str] = []
    empty_run = 0
    for line in lines:
        if line.strip():
            empty_run = 0
            cleaned.append(line)
        else:
            empty_run += 1
            if empty_run <= 1:
                cleaned.append("")
    return "\n".join(cleaned).strip()


def _build_toc_section_map(toc: list[list[Any]], page_count: int) -> dict[int, str]:
    """Map 1-indexed page numbers to the active section title from embedded PDF TOC."""
    toc_by_page: dict[int, str] = {}
    for entry in toc:
        if len(entry) >= 3:
            title = str(entry[1]).strip()
            page_num = int(entry[2])
            if title and 1 <= page_num <= page_count:
                toc_by_page[page_num] = title[:255]

    resolved: dict[int, str] = {}
    current_section: str | None = None
    for p in range(1, page_count + 1):
        if p in toc_by_page:
            current_section = toc_by_page[p]
        if current_section:
            resolved[p] = current_section
    return resolved


def _detect_heading_in_text(text: str) -> str | None:
    for line in text.split("\n")[:12]:
        stripped = line.strip()
        if _SECTION_HEADING_RE.match(stripped):
            return stripped[:255]
    return None


def _chunk_page_text(
    page_number: int,
    text: str,
    section_heading: str | None,
    max_chars: int = 1200,
    overlap_chars: int = 150,
) -> list[dict[str, Any]]:
    """Split a single page's text into page-aware chunks without crossing page boundaries."""
    if not text.strip():
        return []

    # Split on blank lines or before top-level numbered clauses like "4." or "12."
    paragraphs = [
        p.strip()
        for p in re.split(r"\n\s*\n|\n(?=\s*\d+(?:\.\d+)?\.\s*(?:\n|\(|\w))", text)
        if p.strip()
    ]
    if not paragraphs:
        paragraphs = [text.strip()]

    chunks: list[dict[str, Any]] = []
    buf: list[str] = []
    buf_len = 0
    current_clause: str | None = None
    chunk_clause: str | None = None

    def _flush() -> None:
        nonlocal buf, buf_len, chunk_clause
        if not buf:
            return
        chunk_text = "\n\n".join(buf).strip()
        if chunk_text:
            chunks.append(
                {
                    "page_number": page_number,
                    "section_heading": section_heading,
                    "clause_ref": chunk_clause,
                    "text": chunk_text,
                    "char_count": len(chunk_text),
                }
            )
        buf = []
        buf_len = 0
        chunk_clause = current_clause

    for para in paragraphs:
        first_line = para.split("\n", 1)[0]
        m = _CLAUSE_REF_RE.match(first_line)
        if m:
            current_clause = m.group(1).strip()[:120]
            if not buf:
                chunk_clause = current_clause

        # If a single paragraph exceeds max_chars, split it with overlap
        if len(para) > max_chars:
            _flush()
            start = 0
            while start < len(para):
                end = min(len(para), start + max_chars)
                piece = para[start:end].strip()
                if piece:
                    chunks.append(
                        {
                            "page_number": page_number,
                            "section_heading": section_heading,
                            "clause_ref": current_clause,
                            "text": piece,
                            "char_count": len(piece),
                        }
                    )
                if end >= len(para):
                    break
                start = max(start + 1, end - overlap_chars)
            continue

        if buf_len + len(para) + 2 > max_chars and buf:
            _flush()

        if not buf or chunk_clause is None:
            chunk_clause = current_clause
        buf.append(para)
        buf_len += len(para) + 2

    _flush()
    return chunks


def _doc_to_summary(doc: PolicyDocument, duplicate_of: str | None = None) -> PolicyDocumentSummary:
    return PolicyDocumentSummary(
        id=doc.id,
        filename=doc.filename,
        content_sha256=doc.content_sha256,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        chunk_count=doc.chunk_count,
        extraction_status=doc.extraction_status,
        extraction_error=doc.extraction_error,
        extractor_used=doc.extractor_used,
        uploaded_by=doc.uploaded_by,
        created_at=doc.created_at,
        duplicate_of_document_id=duplicate_of,
    )


def ingest_pdf_bytes(
    db: Session,
    filename: str,
    content: bytes,
    actor: str | None = None,
    storage_dir: Path | None = None,
) -> PolicyDocumentSummary:
    """Validate, store, extract page-wise text, and create page-aware chunks for a PDF."""
    safe_name = validate_pdf_upload(filename, content)
    sha256 = hashlib.sha256(content).hexdigest()
    existing_dup = (
        db.query(PolicyDocument.id)
        .filter(PolicyDocument.content_sha256 == sha256)
        .order_by(PolicyDocument.created_at.asc())
        .first()
    )
    duplicate_of_id = existing_dup[0] if existing_dup else None

    target_dir = storage_dir or DOCUMENTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    doc_id = str(uuid.uuid4())
    stored_path = target_dir / f"{doc_id}.pdf"
    stored_path.write_bytes(content)

    uploader = (actor or settings.default_user).strip() or settings.default_user

    doc_row = PolicyDocument(
        id=doc_id,
        filename=safe_name,
        stored_path=str(stored_path),
        content_sha256=sha256,
        file_size_bytes=len(content),
        extraction_status="pending",
        extractor_used="pymupdf",
        uploaded_by=uploader,
    )
    db.add(doc_row)
    db.flush()

    try:
        pdf = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:
        doc_row.extraction_status = "failed"
        doc_row.extraction_error = f"Failed to parse PDF: {exc}"
        db.commit()
        db.refresh(doc_row)
        return _doc_to_summary(doc_row, duplicate_of=duplicate_of_id)

    try:
        if pdf.is_encrypted:
            doc_row.extraction_status = "failed"
            doc_row.extraction_error = "Encrypted/password-protected PDFs are not supported."
            db.commit()
            db.refresh(doc_row)
            return _doc_to_summary(doc_row, duplicate_of=duplicate_of_id)

        page_count = len(pdf)
        raw_toc = pdf.get_toc() or []
        toc_entries = [
            {"level": int(e[0]), "title": str(e[1]).strip(), "page": int(e[2])}
            for e in raw_toc
            if len(e) >= 3
        ]
        toc_section_map = _build_toc_section_map(raw_toc, page_count)

        chunk_index = 0
        non_empty_pages = 0
        last_heading: str | None = None

        for idx in range(page_count):
            page_num = idx + 1
            raw_text = pdf[idx].get_text("text") or ""
            clean_text = _normalize_page_text(raw_text)
            if len(clean_text) >= 20:
                non_empty_pages += 1

            heading = toc_section_map.get(page_num) or _detect_heading_in_text(clean_text) or last_heading
            if heading:
                last_heading = heading

            db.add(
                DocumentPage(
                    document_id=doc_id,
                    page_number=page_num,
                    section_heading=heading,
                    char_count=len(clean_text),
                    text=clean_text,
                )
            )

            for ch in _chunk_page_text(page_num, clean_text, heading):
                db.add(
                    DocumentChunk(
                        document_id=doc_id,
                        chunk_index=chunk_index,
                        page_number=ch["page_number"],
                        section_heading=ch["section_heading"],
                        clause_ref=ch["clause_ref"],
                        char_count=ch["char_count"],
                        text=ch["text"],
                    )
                )
                chunk_index += 1

        doc_row.page_count = page_count
        doc_row.chunk_count = chunk_index
        doc_row.toc_json = toc_entries
        if page_count == 0 or non_empty_pages == 0:
            doc_row.extraction_status = "completed_with_warnings"
            doc_row.extraction_error = "No extractable text found (possibly scanned or image-only PDF)."
        else:
            doc_row.extraction_status = "completed"
            doc_row.extraction_error = None
    finally:
        pdf.close()

    db.commit()
    db.refresh(doc_row)
    return _doc_to_summary(doc_row, duplicate_of=duplicate_of_id)


def list_documents(db: Session, limit: int = 50, offset: int = 0) -> list[PolicyDocumentSummary]:
    rows = (
        db.query(PolicyDocument)
        .order_by(PolicyDocument.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [_doc_to_summary(r) for r in rows]


def get_document_or_404(db: Session, document_id: str) -> PolicyDocument:
    doc = db.query(PolicyDocument).filter(PolicyDocument.id == document_id).first()
    if not doc:
        raise DocumentServiceError(f"Document '{document_id}' not found.", status_code=404)
    return doc


def get_document_detail(db: Session, document_id: str) -> PolicyDocumentDetailResponse:
    doc = get_document_or_404(db, document_id)
    summary = _doc_to_summary(doc)
    return PolicyDocumentDetailResponse(**summary.model_dump(), toc=doc.toc_json or [])


def list_document_pages(
    db: Session, document_id: str, limit: int = 50, offset: int = 0
) -> list[DocumentPageResponse]:
    get_document_or_404(db, document_id)
    rows = (
        db.query(DocumentPage)
        .filter(DocumentPage.document_id == document_id)
        .order_by(DocumentPage.page_number.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [
        DocumentPageResponse(
            page_number=p.page_number,
            section_heading=p.section_heading,
            char_count=p.char_count,
            text=p.text,
        )
        for p in rows
    ]


def list_document_chunks(
    db: Session,
    document_id: str,
    page_number: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[DocumentChunkResponse]:
    get_document_or_404(db, document_id)
    q = db.query(DocumentChunk).filter(DocumentChunk.document_id == document_id)
    if page_number is not None:
        q = q.filter(DocumentChunk.page_number == page_number)
    rows = q.order_by(DocumentChunk.chunk_index.asc()).offset(offset).limit(limit).all()
    return [
        DocumentChunkResponse(
            id=c.id,
            document_id=c.document_id,
            chunk_index=c.chunk_index,
            page_number=c.page_number,
            section_heading=c.section_heading,
            clause_ref=c.clause_ref,
            char_count=c.char_count,
            text=c.text,
        )
        for c in rows
    ]
