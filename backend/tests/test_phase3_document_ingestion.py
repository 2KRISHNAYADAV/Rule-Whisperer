import sys
from pathlib import Path
from fastapi.testclient import TestClient
import pymupdf
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.session import Base, get_db
from app.main import app
from app.services import document_service
from app.services.document_service import DocumentServiceError


SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_banking_policies PDF"


def _create_test_client(tmp_path: Path, monkeypatch) -> TestClient:
    db_file = tmp_path / "test_docs.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    docs_dir = tmp_path / "docs_store"
    monkeypatch.setattr(document_service, "DOCUMENTS_DIR", docs_dir)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def _make_sample_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        "Chapter I - Credit Policy\n\n1. Salaried borrowers must have CIBIL above 750.\n\n2. Maximum FOIR is 50%.",
    )
    p2 = doc.new_page()
    p2.insert_text(
        (72, 72),
        "Chapter II - Risk Controls\n\n3. Minimum monthly income is INR 20,000.",
    )
    doc.set_toc([[1, "Chapter I - Credit Policy", 1], [1, "Chapter II - Risk Controls", 2]])
    return doc.tobytes()


def test_upload_list_pages_and_chunks_via_api(tmp_path, monkeypatch):
    client = _create_test_client(tmp_path, monkeypatch)
    try:
        pdf_bytes = _make_sample_pdf_bytes()
        resp = client.post(
            "/api/documents/upload",
            files={"file": ("../../unsafe/test_credit_policy.pdf", pdf_bytes, "application/pdf")},
        )
        assert resp.status_code == 201
        doc_summary = resp.json()
        assert doc_summary["filename"] == "test_credit_policy.pdf"
        assert doc_summary["page_count"] == 2
        assert doc_summary["chunk_count"] >= 2
        assert doc_summary["extraction_status"] == "completed"
        doc_id = doc_summary["id"]

        listed = client.get("/api/documents?limit=10&offset=0").json()
        assert len(listed) == 1
        assert listed[0]["id"] == doc_id

        detail = client.get(f"/api/documents/{doc_id}").json()
        assert len(detail["toc"]) == 2

        pages = client.get(f"/api/documents/{doc_id}/pages").json()
        assert len(pages) == 2
        assert pages[0]["page_number"] == 1
        assert pages[0]["section_heading"] == "Chapter I - Credit Policy"
        assert "CIBIL above 750" in pages[0]["text"]
        assert pages[1]["page_number"] == 2
        assert pages[1]["section_heading"] == "Chapter II - Risk Controls"

        chunks_p2 = client.get(f"/api/documents/{doc_id}/chunks?page_number=2").json()
        assert len(chunks_p2) >= 1
        assert all(c["page_number"] == 2 for c in chunks_p2)
        assert all(c["section_heading"] == "Chapter II - Risk Controls" for c in chunks_p2)
    finally:
        app.dependency_overrides.clear()


def test_invalid_pdf_uploads_rejected(tmp_path, monkeypatch):
    client = _create_test_client(tmp_path, monkeypatch)
    try:
        r_ext = client.post(
            "/api/documents/upload",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert r_ext.status_code == 400

        r_empty = client.post(
            "/api/documents/upload",
            files={"file": ("empty.pdf", b"", "application/pdf")},
        )
        assert r_empty.status_code == 400

        r_magic = client.post(
            "/api/documents/upload",
            files={"file": ("fake.pdf", b"NOT_A_PDF_HEADER", "application/pdf")},
        )
        assert r_magic.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_corrupt_pdf_records_failed_extraction_status(tmp_path, monkeypatch):
    client = _create_test_client(tmp_path, monkeypatch)
    try:
        resp = client.post(
            "/api/documents/upload",
            files={"file": ("corrupt.pdf", b"%PDF-1.4\ncorrupted-binary-data", "application/pdf")},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["extraction_status"] == "failed"
        assert "Failed to parse PDF" in (data["extraction_error"] or "")
    finally:
        app.dependency_overrides.clear()


def test_ingest_all_four_actual_sample_banking_pdfs(tmp_path):
    expected = [
        ("commercial_bank_credit.pdf", 153),
        ("nbfc_credit_facilities.pdf", 54),
        ("Lending Against Gold and Silver Collateral.pdf", 16),
        ("nbfc_responsible_business.pdf", 36),
    ]
    for fname, _ in expected:
        if not (SAMPLE_DIR / fname).exists():
            pytest.skip(f"Sample PDF not found: {fname}")

    db_file = tmp_path / "sample_pdfs.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        summaries = {}
        for fname, expected_pages in expected:
            raw = (SAMPLE_DIR / fname).read_bytes()
            summary = document_service.ingest_pdf_bytes(
                db, filename=fname, content=raw, storage_dir=tmp_path / "pdfs"
            )
            summaries[fname] = summary
            assert summary.filename == fname
            assert summary.page_count == expected_pages
            assert summary.extraction_status == "completed"
            assert summary.chunk_count > expected_pages
            assert summary.duplicate_of_document_id is None

        # Verify page-aware chunks & clause extraction on commercial_bank_credit.pdf
        p7_chunks = document_service.list_document_chunks(
            db, summaries["commercial_bank_credit.pdf"].id, page_number=7
        )
        assert len(p7_chunks) >= 1
        assert all(c.page_number == 7 for c in p7_chunks)
        assert any(c.section_heading == "C. Definitions" for c in p7_chunks)
        assert any(c.clause_ref == "4." for c in p7_chunks)
    finally:
        db.close()
