import hashlib
import math
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
import httpx
import pymupdf
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.session import Base, get_db
from app.main import app
from app.services import document_service
from app.services.embedding_service import EmbeddingError, EmbeddingService
from app.services.rag_service import RagService, RagServiceError
from app.services.vector_store import ChromaVectorStore


def _deterministic_embed(texts: list[str]) -> list[list[float]]:
    """Deterministic 8-dim keyword-sensitive embedding for unit tests (no LLM/network)."""
    keywords = [
        "gold",
        "silver",
        "collateral",
        "cibil",
        "foir",
        "nbfc",
        "commercial",
        "conduct",
    ]
    out: list[list[float]] = []
    for t in texts:
        tl = t.lower()
        vec = [float(tl.count(kw)) + 0.05 for kw in keywords]
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        out.append([v / norm for v in vec])
    return out


def _make_pdf(text_pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for i, txt in enumerate(text_pages, start=1):
        page = doc.new_page()
        page.insert_text((72, 72), txt)
    return doc.tobytes()


def _setup_db(tmp_path: Path):
    db_file = tmp_path / "rag_unit.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    return Session


def test_indexing_deduplication_persistence_and_filtering(tmp_path):
    Session = _setup_db(tmp_path)
    db = Session()
    try:
        doc1 = document_service.ingest_pdf_bytes(
            db,
            filename="gold_policy.pdf",
            content=_make_pdf(["1. Gold and silver collateral loan-to-value limits apply."]),
            storage_dir=tmp_path / "docs",
        )
        doc2 = document_service.ingest_pdf_bytes(
            db,
            filename="nbfc_conduct.pdf",
            content=_make_pdf(["2. NBFC responsible business conduct and fair practices code."]),
            storage_dir=tmp_path / "docs",
        )

        mock_embedder = MagicMock(spec=EmbeddingService)
        mock_embedder.model = "nomic-embed-text"
        mock_embedder.check_model_available.return_value = (True, None)
        mock_embedder.embed_texts.side_effect = _deterministic_embed
        mock_embedder.embed_query.side_effect = lambda q: _deterministic_embed([q])[0]

        chroma_dir = tmp_path / "chroma_persist"
        store1 = ChromaVectorStore(persist_dir=chroma_dir)
        rag1 = RagService(embedding_service=mock_embedder, vector_store=store1)

        res1 = rag1.index_document(db, doc1.id)
        assert res1.indexed_chunks == 1
        assert res1.skipped_existing_chunks == 0

        # Duplicate indexing should skip existing chunks
        res1_dup = rag1.index_document(db, doc1.id)
        assert res1_dup.indexed_chunks == 0
        assert res1_dup.skipped_existing_chunks == 1

        # Force reindex deletes stale and re-indexes
        res1_force = rag1.index_document(db, doc1.id, force_reindex=True)
        assert res1_force.deleted_stale_chunks == 1
        assert res1_force.indexed_chunks == 1

        rag1.index_document(db, doc2.id)

        # Simulate restart by opening a new ChromaVectorStore on the same directory
        store2 = ChromaVectorStore(persist_dir=chroma_dir)
        rag2 = RagService(embedding_service=mock_embedder, vector_store=store2)
        status = rag2.get_status(db)
        assert status.indexed_chunks_count == 2
        assert status.indexed_documents_count == 2

        # Search across all docs
        search_all = rag2.search(db, query="gold collateral", top_k=2, min_score=0.1)
        assert search_all.total_hits >= 1
        assert search_all.hits[0].document_name == "gold_policy.pdf"
        assert search_all.hits[0].page_number == 1

        # Filter by doc2 should only return doc2
        search_filtered = rag2.search(db, query="gold collateral", top_k=2, document_id=doc2.id, min_score=0.0)
        assert all(h.document_id == doc2.id for h in search_filtered.hits)

        # Multi-document filter (document_ids)
        search_multi = rag2.search(
            db, query="gold collateral", top_k=5, document_ids=[doc1.id, doc2.id], min_score=0.0
        )
        assert {h.document_id for h in search_multi.hits}.issubset({doc1.id, doc2.id})
        assert len(search_multi.hits) == 2
    finally:
        db.close()


def test_rag_handles_empty_query_unknown_doc_and_low_relevance(tmp_path):
    Session = _setup_db(tmp_path)
    db = Session()
    try:
        mock_embedder = MagicMock(spec=EmbeddingService)
        mock_embedder.model = "nomic-embed-text"
        mock_embedder.embed_query.side_effect = lambda q: _deterministic_embed([q])[0]

        store = ChromaVectorStore(persist_dir=tmp_path / "chroma_empty")
        rag = RagService(embedding_service=mock_embedder, vector_store=store)

        with pytest.raises(RagServiceError, match="cannot be empty"):
            rag.search(db, query="   ")

        with pytest.raises(document_service.DocumentServiceError, match="not found"):
            rag.search(db, query="gold", document_id="non-existent-doc-id")

        # Empty index returns safe low-relevance response
        empty_res = rag.search(db, query="gold collateral")
        assert empty_res.total_hits == 0
        assert empty_res.low_relevance_warning is True
    finally:
        db.close()


def test_rag_skips_malformed_metadata_without_fabricating_citations(tmp_path):
    Session = _setup_db(tmp_path)
    db = Session()
    try:
        store = ChromaVectorStore(persist_dir=tmp_path / "chroma_bad_meta")
        store.upsert_chunks(
            ids=["bad-chunk-1"],
            embeddings=[[1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]],
            documents=["Orphan chunk without valid page_number"],
            metadatas=[{"document_id": "", "document_name": "unknown.pdf"}],
        )
        mock_embedder = MagicMock(spec=EmbeddingService)
        mock_embedder.model = "nomic-embed-text"
        mock_embedder.embed_query.return_value = [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]

        rag = RagService(embedding_service=mock_embedder, vector_store=store)
        res = rag.search(db, query="gold", min_score=0.0)
        assert res.total_hits == 0
        assert res.hits == []
    finally:
        db.close()


def test_embedding_service_errors_unavailable_and_dimension_mismatch():
    svc = EmbeddingService(base_url="http://localhost:11434", model="nomic-embed-text")
    with patch("app.services.embedding_service.httpx.Client") as mock_cls:
        client = mock_cls.return_value.__enter__.return_value
        client.post.side_effect = httpx.ConnectError("refused")
        with pytest.raises(EmbeddingError, match="unavailable"):
            svc.embed_texts(["hello"])

        # Dimension mismatch
        resp1 = MagicMock(status_code=200)
        resp1.json.return_value = {"embeddings": [[0.1, 0.2], [0.1, 0.2, 0.3]]}
        client.post.side_effect = None
        client.post.return_value = resp1
        with pytest.raises(EmbeddingError, match="dimension mismatch"):
            svc.embed_texts(["a", "b"])


def test_rag_api_endpoints_end_to_end_mocked_embedder(tmp_path, monkeypatch):
    Session = _setup_db(tmp_path)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(document_service, "DOCUMENTS_DIR", tmp_path / "api_docs")

    mock_embedder = MagicMock(spec=EmbeddingService)
    mock_embedder.model = "nomic-embed-text"
    mock_embedder.check_model_available.return_value = (True, None)
    mock_embedder.embed_texts.side_effect = _deterministic_embed
    mock_embedder.embed_query.side_effect = lambda q: _deterministic_embed([q])[0]

    store = ChromaVectorStore(persist_dir=tmp_path / "api_chroma")
    rag_instance = RagService(embedding_service=mock_embedder, vector_store=store)

    client = TestClient(app)
    try:
        with patch("app.api.routes.RagService", return_value=rag_instance):
            up = client.post(
                "/api/documents/upload",
                files={"file": ("gold_collateral.pdf", _make_pdf(["1. Gold collateral LTV cap is 75%."]), "application/pdf")},
            )
            assert up.status_code == 201
            doc_id = up.json()["id"]

            idx = client.post(f"/api/rag/index/{doc_id}")
            assert idx.status_code == 200
            assert idx.json()["indexed_chunks"] == 1

            st = client.get("/api/rag/status")
            assert st.status_code == 200
            assert st.json()["indexed_chunks_count"] == 1

            sr = client.post("/api/rag/search", json={"query": "gold collateral", "top_k": 3})
            assert sr.status_code == 200
            assert sr.json()["total_hits"] == 1
            assert sr.json()["hits"][0]["document_name"] == "gold_collateral.pdf"
    finally:
        app.dependency_overrides.clear()
