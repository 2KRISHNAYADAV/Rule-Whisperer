import sys
from pathlib import Path
from fastapi.routing import APIRoute
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.session import Base
from app.main import app
from app.models import collateral, document, policy  # noqa: F401
from app.models.document import DocumentChunk, PolicyDocument
from app.services.rag_service import RagService
from app.services.vector_store import ChromaVectorStore


def test_no_duplicate_api_routes():
    seen: dict[tuple[str, str], str] = {}
    duplicates: list[tuple[str, str]] = []
    for route in app.routes:
        if isinstance(route, APIRoute):
            for method in route.methods or ():
                key = (method, route.path)
                if key in seen:
                    duplicates.append(key)
                seen[key] = route.name
    assert duplicates == [], f"Duplicate routes found: {duplicates}"


def test_rag_reindex_cleans_up_stale_chromadb_chunks(tmp_path):
    db_file = tmp_path / "stale_rag.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = Session()

    class StubEmbedder:
        model = "stub-embed"

        def check_model_available(self):
            return True, None

        def embed_texts(self, texts):
            return [[0.1, 0.2, 0.3] for _ in texts]

    try:
        doc = PolicyDocument(
            id="doc-stale-1",
            filename="sample.pdf",
            stored_path=str(tmp_path / "sample.pdf"),
            content_sha256="abc123",
            file_size_bytes=100,
            page_count=1,
            chunk_count=2,
            extraction_status="completed",
            uploaded_by="tester",
        )
        db.add(doc)
        c1 = DocumentChunk(
            id="chunk-1", document_id=doc.id, chunk_index=0, page_number=1, text="Rule 1 text", char_count=11
        )
        c2 = DocumentChunk(
            id="chunk-2", document_id=doc.id, chunk_index=1, page_number=1, text="Rule 2 text", char_count=11
        )
        db.add_all([c1, c2])
        db.commit()

        store = ChromaVectorStore(persist_dir=tmp_path / "chroma")
        rag = RagService(embedding_service=StubEmbedder(), vector_store=store)
        res1 = rag.index_document(db, doc.id)
        assert res1.indexed_chunks == 2
        assert store.count() == 2

        # Delete chunk-2 in SQLite and re-index without force_reindex
        db.delete(c2)
        db.commit()
        res2 = rag.index_document(db, doc.id, force_reindex=False)
        assert res2.deleted_stale_chunks == 1
        assert store.count() == 1
    finally:
        db.close()


def test_fresh_database_schema_has_all_tables(tmp_path):
    db_file = tmp_path / "fresh_install.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    tables = set(inspect(engine).get_table_names())
    expected = {
        "policies",
        "policy_versions",
        "policy_audit_logs",
        "decision_records",
        "policy_documents",
        "document_pages",
        "document_chunks",
        "collateral_verifications",
        "collateral_verification_audits",
    }
    assert expected.issubset(tables)
    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys=ON"))
        fk = conn.execute(text("PRAGMA foreign_keys")).scalar()
        assert fk == 1
