from pathlib import Path
from typing import Any
import chromadb

from app.core.config import CHROMA_DIR


DEFAULT_COLLECTION_NAME = "banking_policy_chunks"


class VectorStoreError(Exception):
    """Raised when ChromaDB operations fail or metadata/collection state is inconsistent."""


class ChromaVectorStore:
    """Persistent local ChromaDB vector store for banking policy document chunks."""

    def __init__(
        self,
        persist_dir: Path | str | None = None,
        collection_name: str = DEFAULT_COLLECTION_NAME,
    ) -> None:
        self.persist_dir = Path(persist_dir) if persist_dir else CHROMA_DIR
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name
        self._client = chromadb.PersistentClient(path=str(self.persist_dir))
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def count(self) -> int:
        return int(self._collection.count())

    def get_document_chunk_hashes(self, document_id: str) -> dict[str, str]:
        """Return {chunk_id: content_hash} for chunks already indexed for `document_id`."""
        res = self._collection.get(
            where={"document_id": document_id},
            include=["metadatas"],
        )
        ids = res.get("ids") or []
        metas = res.get("metadatas") or []
        out: dict[str, str] = {}
        for cid, meta in zip(ids, metas):
            if isinstance(meta, dict):
                out[str(cid)] = str(meta.get("content_hash", ""))
            else:
                out[str(cid)] = ""
        return out

    def count_indexed_documents(self) -> int:
        res = self._collection.get(include=["metadatas"])
        metas = res.get("metadatas") or []
        doc_ids = {
            str(m.get("document_id"))
            for m in metas
            if isinstance(m, dict) and m.get("document_id")
        }
        return len(doc_ids)

    def delete_document_chunks(self, document_id: str) -> int:
        existing = self.get_document_chunk_hashes(document_id)
        if not existing:
            return 0
        self._collection.delete(where={"document_id": document_id})
        return len(existing)

    def delete_chunks_by_ids(self, chunk_ids: list[str]) -> int:
        if not chunk_ids:
            return 0
        self._collection.delete(ids=chunk_ids)
        return len(chunk_ids)

    def upsert_chunks(
        self,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict[str, Any]],
    ) -> None:
        if not ids:
            return
        if not (len(ids) == len(embeddings) == len(documents) == len(metadatas)):
            raise VectorStoreError("Mismatched lengths in ChromaDB upsert payload.")
        self._collection.upsert(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )

    def query(
        self,
        query_embedding: list[float],
        top_k: int = 5,
        document_id: str | None = None,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        total = self.count()
        if total == 0:
            return []

        n_results = min(top_k, total)
        kwargs: dict[str, Any] = {
            "query_embeddings": [query_embedding],
            "n_results": n_results,
            "include": ["documents", "metadatas", "distances"],
        }
        if document_ids:
            unique_ids = list(dict.fromkeys(d for d in document_ids if d))
            if len(unique_ids) == 1:
                kwargs["where"] = {"document_id": unique_ids[0]}
            elif len(unique_ids) > 1:
                kwargs["where"] = {"document_id": {"$in": unique_ids}}
        elif document_id:
            kwargs["where"] = {"document_id": document_id}

        res = self._collection.query(**kwargs)
        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]

        hits: list[dict[str, Any]] = []
        for cid, doc_text, meta, dist in zip(ids, docs, metas, dists):
            m = meta if isinstance(meta, dict) else {}
            # Cosine distance in Chroma is in [0, 2]; similarity = 1 - distance
            score = round(max(0.0, min(1.0, 1.0 - float(dist))), 4)
            hits.append(
                {
                    "chunk_id": str(cid),
                    "text": str(doc_text or ""),
                    "metadata": m,
                    "score": score,
                }
            )
        return hits
