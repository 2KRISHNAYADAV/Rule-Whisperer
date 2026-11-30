import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.session import Base, get_db
from app.main import app
from app.services.ollama_service import OllamaError
from app.services.rule_translator import RuleTranslator


def _create_test_client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "test_rw.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def test_translator_valid_json_with_mocked_ollama():
    mock_ollama = MagicMock()
    mock_ollama.model = "qwen3.5:2b"
    payload = {
        "rules": [
            {
                "rule_id": "RULE-001",
                "rule_name": "Salaried High CIBIL",
                "description": "Approve salaried applicants with CIBIL above 750",
                "priority": 30,
                "logical_operator": "AND",
                "action": "APPROVE",
                "enabled": True,
                "conditions": [
                    {"field": "employment_type", "operator": "equals", "value": "salaried"},
                    {"field": "cibil_score", "operator": "greater_than", "value": 750},
                ],
            }
        ],
        "ambiguities": [],
        "unknown_fields": [],
        "clarification_needed": False,
        "clarification_questions": [],
    }
    mock_ollama.generate_structured_json.return_value = (payload, json.dumps(payload))

    translator = RuleTranslator(ollama_service=mock_ollama)
    res = translator.translate("Approve salaried applicants with CIBIL above 750.")
    assert len(res.rules) == 1
    assert res.rules[0].action.value == "APPROVE"
    assert res.clarification_needed is False
    assert res.rules[0].metadata["source_instruction"] == "Approve salaried applicants with CIBIL above 750."


def test_translator_detects_unknown_fields_from_llm():
    mock_ollama = MagicMock()
    mock_ollama.model = "qwen3.5:2b"
    payload = {
        "rules": [
            {
                "rule_id": "RULE-001",
                "rule_name": "Age Check",
                "description": "Reject applicants under age 21",
                "priority": 10,
                "logical_operator": "AND",
                "action": "REJECT",
                "enabled": True,
                "conditions": [{"field": "applicant_age", "operator": "less_than", "value": 21}],
            }
        ],
        "ambiguities": [],
        "unknown_fields": [],
        "clarification_needed": False,
        "clarification_questions": [],
    }
    mock_ollama.generate_structured_json.return_value = (payload, json.dumps(payload))

    translator = RuleTranslator(ollama_service=mock_ollama)
    res = translator.translate("Reject applicants younger than 21.")
    assert "applicant_age" in res.unknown_fields
    assert res.clarification_needed is True
    assert len(res.clarification_questions) >= 1


def test_translator_handles_invalid_json_error():
    mock_ollama = MagicMock()
    mock_ollama.model = "qwen3.5:2b"
    mock_ollama.generate_structured_json.side_effect = OllamaError("Ollama returned invalid JSON")

    translator = RuleTranslator(ollama_service=mock_ollama)
    try:
        translator.translate("Approve good customers")
        assert False, "Expected OllamaError"
    except OllamaError as exc:
        assert "invalid JSON" in str(exc)


def test_api_policy_lifecycle_publish_restrictions_and_compare(tmp_path):
    client = _create_test_client(tmp_path)
    try:
        # 1. Create policy with an invalid rule (missing condition)
        create_resp = client.post(
            "/api/policies",
            json={
                "name": "API Test Policy",
                "description": "Test policy lifecycle",
                "source_instruction": "Test",
                "rules": [
                    {
                        "rule_id": "R1",
                        "rule_name": "Broken Rule",
                        "priority": 10,
                        "logical_operator": "AND",
                        "action": "APPROVE",
                        "enabled": True,
                        "conditions": [],
                    }
                ],
            },
        )
        assert create_resp.status_code == 201
        policy = create_resp.json()
        pid = policy["id"]
        assert policy["is_draft_validated"] is False

        # 2. Publishing unvalidated/invalid policy must fail (400)
        pub_fail = client.post(f"/api/policies/{pid}/publish", json={"change_summary": "Should fail"})
        assert pub_fail.status_code == 400

        # 3. Fix draft rules, validate, and publish v1
        valid_rules_v1 = [
            {
                "rule_id": "R1",
                "rule_name": "High CIBIL Approve",
                "priority": 20,
                "logical_operator": "AND",
                "action": "APPROVE",
                "enabled": True,
                "conditions": [{"field": "cibil_score", "operator": "greater_than", "value": 750}],
            }
        ]
        upd_resp = client.put(f"/api/policies/{pid}", json={"rules": valid_rules_v1})
        assert upd_resp.status_code == 200
        assert upd_resp.json()["is_draft_validated"] is False  # invalidated after edit

        val_resp = client.post(f"/api/policies/{pid}/validate")
        assert val_resp.status_code == 200
        assert val_resp.json()["is_valid"] is True

        pub_v1 = client.post(f"/api/policies/{pid}/publish", json={"change_summary": "v1"})
        assert pub_v1.status_code == 201 or pub_v1.status_code == 200
        assert pub_v1.json()["version_number"] == 1

        # 4. Update draft with a second rule, validate, publish v2
        valid_rules_v2 = valid_rules_v1 + [
            {
                "rule_id": "R2",
                "rule_name": "Low Income Reject",
                "priority": 10,
                "logical_operator": "AND",
                "action": "REJECT",
                "enabled": True,
                "conditions": [{"field": "monthly_income", "operator": "less_than", "value": 25000}],
            }
        ]
        client.put(f"/api/policies/{pid}", json={"rules": valid_rules_v2})
        client.post(f"/api/policies/{pid}/validate")
        pub_v2 = client.post(f"/api/policies/{pid}/publish", json={"change_summary": "v2"})
        assert pub_v2.json()["version_number"] == 2

        # 5. List versions
        vers = client.get(f"/api/policies/{pid}/versions").json()
        assert len(vers) == 2

        # 6. Compare v1 vs v2
        cmp_resp = client.post(
            f"/api/policies/{pid}/compare",
            json={"from_version": 1, "to_version": 2, "run_simulation": True, "seed": 42, "count": 100},
        )
        assert cmp_resp.status_code == 200
        cmp_data = cmp_resp.json()
        assert any(d["rule_id"] == "R2" and d["change_type"] == "added" for d in cmp_data["diffs"])
        assert cmp_data["simulation_delta"]["count"] == 100

        # 7. Restore v1 as draft
        rest_resp = client.post(f"/api/policies/{pid}/restore", json={"version_number": 1})
        assert rest_resp.status_code == 200
        assert len(rest_resp.json()["draft_rules"]) == 1

        # 8. Simulate and export CSV
        sim_resp = client.post(f"/api/policies/{pid}/simulate", json={"count": 50, "seed": 42})
        assert sim_resp.status_code == 200
        assert sim_resp.json()["summary"]["total_applicants"] == 50

        csv_resp = client.get(f"/api/policies/{pid}/simulate/export?count=20&seed=42")
        assert csv_resp.status_code == 200
        assert "text/csv" in csv_resp.headers["content-type"]

        # 9. Explain decision
        exp_resp = client.post(
            "/api/decisions/explain",
            json={"policy_id": pid, "applicant_id": "APP-0001", "seed": 42, "count": 50},
        )
        assert exp_resp.status_code == 200
        assert exp_resp.json()["applicant"]["applicant_id"] == "APP-0001"

        # 10. Health endpoint (mocked Ollama check so API test runs offline)
        with patch(
            "app.api.routes.OllamaService.check_health",
            return_value={
                "connected": True,
                "base_url": "http://localhost:11434",
                "configured_model": "qwen3.5:2b",
                "model_available": True,
                "available_models": ["qwen3.5:2b"],
                "error": None,
            },
        ):
            health_resp = client.get("/api/health")
            assert health_resp.status_code == 200
            assert health_resp.json()["database"]["connected"] is True
            assert health_resp.json()["status"] == "healthy"
    finally:
        app.dependency_overrides.clear()


def test_health_endpoint_degraded_when_ollama_offline(tmp_path):
    client = _create_test_client(tmp_path)
    try:
        with patch(
            "app.api.routes.OllamaService.check_health",
            return_value={
                "connected": False,
                "base_url": "http://localhost:11434",
                "configured_model": "qwen3.5:2b",
                "model_available": False,
                "available_models": [],
                "error": "Connection refused",
            },
        ):
            resp = client.get("/api/health")
            assert resp.status_code == 200
            data = resp.json()
            assert data["status"] == "degraded"
            assert data["database"]["connected"] is True
            assert data["ollama"]["connected"] is False
    finally:
        app.dependency_overrides.clear()


def test_pagination_on_policies_and_audit_logs(tmp_path):
    client = _create_test_client(tmp_path)
    try:
        created_ids = []
        for idx in range(3):
            resp = client.post("/api/policies", json={"name": f"Paginated Policy {idx}"})
            assert resp.status_code == 201
            created_ids.append(resp.json()["id"])

        page1 = client.get("/api/policies?limit=2&offset=0").json()
        page2 = client.get("/api/policies?limit=2&offset=2").json()
        assert len(page1) == 2
        assert len(page2) == 1

        pid = created_ids[0]
        client.put(f"/api/policies/{pid}", json={"description": "edit 1"})
        client.put(f"/api/policies/{pid}", json={"description": "edit 2"})
        logs_p1 = client.get(f"/api/policies/{pid}/audit-logs?limit=2&offset=0").json()
        logs_p2 = client.get(f"/api/policies/{pid}/audit-logs?limit=2&offset=2").json()
        assert len(logs_p1) == 2
        assert len(logs_p2) == 1
    finally:
        app.dependency_overrides.clear()
