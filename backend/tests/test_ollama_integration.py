import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.ollama_service import OllamaService
from app.services.rule_translator import RuleTranslator


def test_live_ollama_qwen35_translation_integration():
    """
    Real integration test against local Ollama (qwen3.5:2b).
    Skips cleanly if Ollama is unreachable in a sandboxed environment.
    """
    svc = OllamaService()
    health = svc.check_health()
    if not health["connected"] or not health["model_available"]:
        pytest.skip(f"Local Ollama not reachable or model unavailable: {health.get('error')}")

    translator = RuleTranslator(ollama_service=svc)
    instruction = (
        "Approve salaried applicants with CIBIL above 750. "
        "Refer applications if FOIR exceeds 50%. "
        "Reject applicants whose monthly income is below 20000."
    )
    result = translator.translate(instruction)
    assert len(result.rules) >= 2
    actions = {r.action.value for r in result.rules}
    assert "APPROVE" in actions
    assert "REJECT" in actions or "REFER" in actions
