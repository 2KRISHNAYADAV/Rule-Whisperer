import sys
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.session import Base
from app.services import document_service
from app.services.embedding_service import EmbeddingService
from app.services.rag_service import RagService
from app.services.vector_store import ChromaVectorStore


SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_banking_policies PDF"


def test_live_rag_end_to_end_with_actual_banking_pdfs(tmp_path):
    """
    Live integration test: ingests all 4 actual sample banking PDFs, indexes them into
    persistent ChromaDB using local Ollama `nomic-embed-text`, and verifies retrieval
    accuracy across all 4 documents. Skips if Ollama or `nomic-embed-text` is unavailable.
    """
    embedder = EmbeddingService()
    ok, hint = embedder.check_model_available()
    if not ok:
        pytest.skip(hint or "Local embedding model unavailable")

    pdf_files = [
        "commercial_bank_credit.pdf",
        "nbfc_credit_facilities.pdf",
        "nbfc_responsible_business.pdf",
        "Lending Against Gold and Silver Collateral.pdf",
    ]
    for fname in pdf_files:
        if not (SAMPLE_DIR / fname).exists():
            pytest.skip(f"Missing sample PDF: {fname}")

    db_file = tmp_path / "live_rag.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = Session()
    try:
        for fname in pdf_files:
            raw = (SAMPLE_DIR / fname).read_bytes()
            document_service.ingest_pdf_bytes(
                db, filename=fname, content=raw, storage_dir=tmp_path / "pdfs"
            )

        store = ChromaVectorStore(persist_dir=tmp_path / "live_chroma")
        rag = RagService(embedding_service=embedder, vector_store=store)

        idx_all = rag.index_all_documents(db)
        assert idx_all.documents_processed == 4
        assert idx_all.total_indexed_chunks > 200

        queries = [
            ("What are the guidelines for commercial bank credit facilities and board oversight?", "commercial_bank_credit.pdf"),
            ("What are NBFC credit facilities rules and restrictions?", "nbfc_credit_facilities.pdf"),
            ("What are NBFC responsible business conduct and fair practices requirements?", "nbfc_responsible_business.pdf"),
            ("What are the loan-to-value and collateral requirements for lending against gold and silver?", "Lending Against Gold and Silver Collateral.pdf"),
        ]

        for q, expected_doc in queries:
            res = rag.search(db, query=q, top_k=5, min_score=0.2)
            assert res.total_hits >= 1, f"No hits for query: {q}"
            hit_docs = [h.document_name for h in res.hits]
            assert expected_doc in hit_docs, f"Expected {expected_doc} in top-5 for '{q}', got {hit_docs}"
            top_hit = res.hits[0]
            assert top_hit.page_number >= 1
            assert len(top_hit.text.strip()) > 30
    finally:
        db.close()
