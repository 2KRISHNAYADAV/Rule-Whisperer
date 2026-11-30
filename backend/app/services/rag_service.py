import hashlib
import re
from typing import Any
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.document import DocumentChunk, PolicyDocument
from app.schemas.rag import (
    RagIndexAllResponse,
    RagIndexResponse,
    RagSearchHit,
    RagSearchResponse,
    RagStatusResponse,
)
from app.services.document_service import get_document_or_404
from app.services.embedding_service import EmbeddingService
from app.services.vector_store import ChromaVectorStore, DEFAULT_COLLECTION_NAME

_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "for", "of", "in", "on", "at", "to", "from", "by", "with", "and", "or",
    "what", "which", "who", "how", "when", "where", "must", "should", "shall",
    "can", "could", "would", "do", "does", "did", "their", "its", "under", "case",
}
_TOC_DOTS_RE = re.compile(r"\.{6,}")


class RagServiceError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _chunk_content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _build_embedding_text(ch: DocumentChunk) -> str:
    """Enrich chunk text with its verified section heading and clause reference for embedding."""
    header_parts: list[str] = []
    if ch.section_heading:
        header_parts.append(f"Section: {ch.section_heading}")
    if ch.clause_ref:
        header_parts.append(f"Clause: {ch.clause_ref}")
    if not header_parts:
        return ch.text
    return "\n".join(header_parts) + "\n\n" + ch.text


def _extract_query_terms(query: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", query.lower())
    return [t for t in tokens if len(t) >= 2 and t not in _STOPWORDS]


def _compute_hybrid_score(
    dense_score: float,
    query_terms: list[str],
    chunk_text: str,
    section_heading: str,
) -> float:
    """
    Combine dense cosine similarity with bounded lexical + section-heading overlap
    and penalize Table-of-Contents dot-leader chunks. Never uses filename matching.
    """
    if not query_terms:
        return dense_score

    text_lower = chunk_text.lower()
    sec_lower = section_heading.lower()

    text_hits = sum(1 for t in query_terms if re.search(rf"\b{re.escape(t)}\b", text_lower))
    sec_hits = sum(1 for t in query_terms if re.search(rf"\b{re.escape(t)}\b", sec_lower))

    text_cov = text_hits / len(query_terms)
    sec_cov = sec_hits / len(query_terms)
    lexical_signal = min(1.0, 0.65 * text_cov + 0.35 * sec_cov)

    toc_penalty = 0.15 if _TOC_DOTS_RE.search(chunk_text) else 0.0
    combined = (0.82 * dense_score) + (0.18 * lexical_signal) - toc_penalty
    return round(max(0.0, min(1.0, combined)), 4)


class RagService:
    def __init__(
        self,
        embedding_service: EmbeddingService | None = None,
        vector_store: ChromaVectorStore | None = None,
    ) -> None:
        self.embedder = embedding_service or EmbeddingService()
        self.store = vector_store or ChromaVectorStore()

    def get_status(self, db: Session) -> RagStatusResponse:
        available, hint = self.embedder.check_model_available()
        total_docs = db.query(PolicyDocument).count()
        return RagStatusResponse(
            embedding_model=self.embedder.model,
            embedding_model_available=available,
            embedding_setup_hint=hint,
            collection_name=DEFAULT_COLLECTION_NAME,
            indexed_chunks_count=self.store.count(),
            indexed_documents_count=self.store.count_indexed_documents(),
            total_documents_count=total_docs,
        )

    def index_document(
        self,
        db: Session,
        document_id: str,
        force_reindex: bool = False,
    ) -> RagIndexResponse:
        doc = get_document_or_404(db, document_id)
        chunks = (
            db.query(DocumentChunk)
            .filter(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.chunk_index.asc())
            .all()
        )
        if not chunks:
            return RagIndexResponse(
                document_id=doc.id,
                document_name=doc.filename,
                indexed_chunks=0,
                skipped_existing_chunks=0,
                deleted_stale_chunks=0,
                embedding_model=self.embedder.model,
                status="no_chunks",
            )

        deleted_stale = 0
        if force_reindex:
            deleted_stale = self.store.delete_document_chunks(doc.id)
            existing_hashes: dict[str, str] = {}
        else:
            existing_hashes = self.store.get_document_chunk_hashes(doc.id)
            current_ids = {ch.id for ch in chunks}
            stale_ids = [cid for cid in existing_hashes if cid not in current_ids]
            if stale_ids:
                deleted_stale = self.store.delete_chunks_by_ids(stale_ids)

        to_index: list[tuple[DocumentChunk, str, str]] = []
        skipped = 0
        for ch in chunks:
            embed_input = _build_embedding_text(ch)
            c_hash = _chunk_content_hash(embed_input)
            if ch.id in existing_hashes and existing_hashes[ch.id] == c_hash:
                skipped += 1
            else:
                to_index.append((ch, embed_input, c_hash))

        if to_index:
            texts_to_embed = [embed_input for _, embed_input, _ in to_index]
            vectors = self.embedder.embed_texts(texts_to_embed)

            ids: list[str] = []
            docs_payload: list[str] = []
            metas: list[dict[str, Any]] = []
            for ch, _, c_hash in to_index:
                ids.append(ch.id)
                docs_payload.append(ch.text)
                metas.append(
                    {
                        "document_id": doc.id,
                        "document_name": doc.filename,
                        "page_number": int(ch.page_number),
                        "section_heading": ch.section_heading or "",
                        "clause_ref": ch.clause_ref or "",
                        "chunk_id": ch.id,
                        "content_hash": c_hash,
                    }
                )
            self.store.upsert_chunks(ids=ids, embeddings=vectors, documents=docs_payload, metadatas=metas)

        return RagIndexResponse(
            document_id=doc.id,
            document_name=doc.filename,
            indexed_chunks=len(to_index),
            skipped_existing_chunks=skipped,
            deleted_stale_chunks=deleted_stale,
            embedding_model=self.embedder.model,
            status="indexed",
        )

    def index_all_documents(self, db: Session, force_reindex: bool = False) -> RagIndexAllResponse:
        docs = db.query(PolicyDocument).order_by(PolicyDocument.created_at.asc()).all()
        results: list[RagIndexResponse] = []
        total_indexed = 0
        total_skipped = 0
        for d in docs:
            res = self.index_document(db, d.id, force_reindex=force_reindex)
            results.append(res)
            total_indexed += res.indexed_chunks
            total_skipped += res.skipped_existing_chunks

        return RagIndexAllResponse(
            documents_processed=len(docs),
            total_indexed_chunks=total_indexed,
            total_skipped_chunks=total_skipped,
            results=results,
        )

    def search(
        self,
        db: Session,
        query: str,
        top_k: int = 5,
        document_id: str | None = None,
        document_ids: list[str] | None = None,
        min_score: float | None = None,
    ) -> RagSearchResponse:
        clean_query = (query or "").strip()
        if not clean_query:
            raise RagServiceError("Search query cannot be empty.", status_code=400)

        target_ids: list[str] | None = None
        if document_ids:
            target_ids = list(dict.fromkeys(d.strip() for d in document_ids if d and d.strip()))
            for did in target_ids:
                get_document_or_404(db, did)
        elif document_id:
            get_document_or_404(db, document_id)
            target_ids = [document_id]

        if self.store.count() == 0:
            return RagSearchResponse(
                query=clean_query,
                embedding_model=self.embedder.model,
                total_hits=0,
                low_relevance_warning=True,
                message="Vector index is empty. Index at least one ingested policy document first.",
                hits=[],
            )

        query_vec = self.embedder.embed_query(clean_query)
        candidate_k = max(top_k * 4, 20)
        raw_hits = self.store.query(
            query_embedding=query_vec,
            top_k=candidate_k,
            document_ids=target_ids,
        )

        threshold = settings.rag_min_similarity if min_score is None else min_score
        query_terms = _extract_query_terms(clean_query)
        scored_hits: list[RagSearchHit] = []

        for h in raw_hits:
            meta = h["metadata"]
            doc_id_val = str(meta.get("document_id", "")).strip()
            doc_name_val = str(meta.get("document_name", "")).strip()
            page_val = meta.get("page_number")
            if not doc_id_val or not doc_name_val or not isinstance(page_val, int):
                continue

            sec_str = str(meta.get("section_heading") or "")
            hybrid_score = _compute_hybrid_score(
                dense_score=h["score"],
                query_terms=query_terms,
                chunk_text=h["text"],
                section_heading=sec_str,
            )
            if hybrid_score < threshold:
                continue

            scored_hits.append(
                RagSearchHit(
                    chunk_id=str(meta.get("chunk_id") or h["chunk_id"]),
                    document_id=doc_id_val,
                    document_name=doc_name_val,
                    page_number=page_val,
                    section_heading=sec_str or None,
                    clause_ref=str(meta.get("clause_ref") or "") or None,
                    score=hybrid_score,
                    text=h["text"],
                )
            )

        scored_hits.sort(key=lambda x: x.score, reverse=True)
        final_hits = scored_hits[:top_k]

        low_rel = len(final_hits) == 0
        msg = (
            f"No policy excerpts met the minimum similarity threshold ({threshold:.2f}). Try rephrasing or lowering min_score."
            if low_rel
            else None
        )

        return RagSearchResponse(
            query=clean_query,
            embedding_model=self.embedder.model,
            total_hits=len(final_hits),
            low_relevance_warning=low_rel,
            message=msg,
            hits=final_hits,
        )
