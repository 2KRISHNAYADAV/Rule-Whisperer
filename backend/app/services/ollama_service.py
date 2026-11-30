import json
from typing import Any
import httpx

from app.core.config import settings


class OllamaError(Exception):
    """Raised when Ollama is unreachable, returns an error, or produces invalid JSON."""


class OllamaService:
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: int | None = None,
    ) -> None:
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.model = model or settings.ollama_model
        self.timeout = timeout_seconds or settings.ollama_timeout_seconds

    def check_health(self) -> dict[str, Any]:
        """Check live Ollama connectivity and whether the configured model is available."""
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            return {
                "connected": False,
                "base_url": self.base_url,
                "configured_model": self.model,
                "model_available": False,
                "available_models": [],
                "error": str(exc),
            }

        models = [m.get("name", "") for m in payload.get("models", []) if m.get("name")]
        model_available = any(
            m == self.model or m.startswith(f"{self.model}:") or self.model == m.split(":")[0]
            for m in models
        )
        # Exact match preferred if tag is specified
        if ":" in self.model:
            model_available = self.model in models

        return {
            "connected": True,
            "base_url": self.base_url,
            "configured_model": self.model,
            "model_available": model_available,
            "available_models": models,
            "error": None if model_available else f"Model '{self.model}' not found in local Ollama",
        }

    def generate_structured_json(
        self,
        system_prompt: str,
        user_prompt: str,
        json_schema: dict[str, Any],
        temperature: float = 0.0,
    ) -> tuple[dict[str, Any], str]:
        """Call local Ollama /api/chat with JSON schema constraint and parse the JSON response."""
        request_body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "think": False,
            "format": json_schema,
            "options": {"temperature": temperature},
        }

        try:
            with httpx.Client(timeout=float(self.timeout)) as client:
                resp = client.post(f"{self.base_url}/api/chat", json=request_body)
                resp.raise_for_status()
                data = resp.json()
        except httpx.TimeoutException as exc:
            raise OllamaError(
                f"Ollama request timed out after {self.timeout}s at {self.base_url}."
            ) from exc
        except httpx.ConnectError as exc:
            raise OllamaError(
                f"Ollama is unavailable at {self.base_url}. Ensure the local Ollama server is running."
            ) from exc
        except httpx.HTTPError as exc:
            raise OllamaError(f"Failed to communicate with Ollama at {self.base_url}: {exc}") from exc

        raw_content = data.get("message", {}).get("content", "")
        if not raw_content or not isinstance(raw_content, str):
            raise OllamaError("Ollama returned an empty response")

        try:
            parsed = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            raise OllamaError(f"Ollama returned invalid JSON: {exc}") from exc

        if not isinstance(parsed, dict):
            raise OllamaError("Ollama JSON output must be a JSON object")

        return parsed, raw_content
