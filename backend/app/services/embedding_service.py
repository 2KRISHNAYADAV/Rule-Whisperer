import httpx

from app.core.config import settings
from app.services.ollama_service import OllamaService


class EmbeddingError(Exception):
    """Raised when the local embedding service is unavailable, misconfigured, or returns invalid vectors."""


class EmbeddingService:
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: int = 60,
        batch_size: int = 16,
    ) -> None:
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.model = model or settings.ollama_embed_model
        self.timeout = timeout_seconds
        self.batch_size = batch_size

    def check_model_available(self) -> tuple[bool, str | None]:
        health = OllamaService(base_url=self.base_url, model=self.model).check_health()
        if not health["connected"]:
            return False, f"Ollama is unavailable at {self.base_url}. Start Ollama and run: ollama pull {self.model}"
        if not health["model_available"]:
            return False, f"Embedding model '{self.model}' is not installed. Run: ollama pull {self.model}"
        return True, None

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate normalized-ready embedding vectors for a list of texts via Ollama /api/embed."""
        if not texts:
            return []

        cleaned = [t.strip() for t in texts]
        if any(not t for t in cleaned):
            raise EmbeddingError("Cannot generate embeddings for empty text.")

        all_vectors: list[list[float]] = []
        expected_dim: int | None = None

        try:
            with httpx.Client(timeout=float(self.timeout)) as client:
                for start in range(0, len(cleaned), self.batch_size):
                    batch = cleaned[start : start + self.batch_size]
                    resp = client.post(
                        f"{self.base_url}/api/embed",
                        json={"model": self.model, "input": batch},
                    )
                    if resp.status_code == 404:
                        raise EmbeddingError(
                            f"Embedding model '{self.model}' not found in Ollama. Run: ollama pull {self.model}"
                        )
                    resp.raise_for_status()
                    payload = resp.json()
                    embeddings = payload.get("embeddings")
                    if not isinstance(embeddings, list) or len(embeddings) != len(batch):
                        raise EmbeddingError(
                            f"Embedding count mismatch from Ollama: expected {len(batch)}, got {len(embeddings) if isinstance(embeddings, list) else 'invalid'}."
                        )
                    for vec in embeddings:
                        if not isinstance(vec, list) or not vec:
                            raise EmbeddingError("Ollama returned an empty embedding vector.")
                        dim = len(vec)
                        if expected_dim is None:
                            expected_dim = dim
                        elif dim != expected_dim:
                            raise EmbeddingError(
                                f"Embedding dimension mismatch: expected {expected_dim}, got {dim}."
                            )
                        all_vectors.append([float(x) for x in vec])
        except EmbeddingError:
            raise
        except httpx.TimeoutException as exc:
            raise EmbeddingError(f"Ollama embedding request timed out after {self.timeout}s.") from exc
        except httpx.ConnectError as exc:
            raise EmbeddingError(
                f"Ollama embedding service unavailable at {self.base_url}. Ensure Ollama is running."
            ) from exc
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"Ollama embedding HTTP error: {exc}") from exc

        return all_vectors

    def embed_query(self, query: str) -> list[float]:
        q = (query or "").strip()
        if not q:
            raise EmbeddingError("Search query cannot be empty.")
        vectors = self.embed_texts([q])
        return vectors[0]
