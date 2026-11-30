import json
import sys
from pathlib import Path
from unittest.mock import MagicMock
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.domain import FallbackAction, LogicalOperator, RuleAction, RuleOperator
from app.database.session import Base, get_db
from app.main import app
from app.schemas.rule import RuleCondition, RuleSchema
from app.schemas.simulation import ApplicantRecord
from app.schemas.validation import FindingCategory
from app.services.conflict_detector import validate_rules
from app.services.explanation_service import explain_decision
from app.services.rule_engine import evaluate_applicant
from app.services.rule_translator import RuleTranslator
from app.services.simulator import run_simulation


def _make_applicant(**overrides) -> ApplicantRecord:
    base = {
        "applicant_id": "APP-S2-001",
        "employment_type": "business",
        "monthly_income": 60000.0,
        "cibil_score": 730,
        "monthly_emi": 10000.0,
        "monthly_obligations": 5000.0,
        "foir": 25.0,
        "requested_loan_amount": 500000.0,
        "employment_months": 30,
        "is_synthetic": True,
    }
    base.update(overrides)
    return ApplicantRecord(**base)


def _create_test_client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "test_stage2.db"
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


def test_translator_detects_omitted_employment_type_and_threshold():
    mock_ollama = MagicMock()
    mock_ollama.model = "qwen3.5:2b"
    # Simulate the exact omission observed with small LLMs: dropped 'business' and '24'
    payload = {
        "rules": [
            {
                "rule_id": "RULE-001",
                "rule_name": "Approve High CIBIL",
                "description": "Approve CIBIL >= 720",
                "priority": 10,
                "logical_operator": "AND",
                "action": "APPROVE",
                "enabled": True,
                "conditions": [
                    {"field": "cibil_score", "operator": "greater_than_or_equal", "value": 720},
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
    res = translator.translate(
        "Approve business applicants with CIBIL at least 720 and employment months at least 24."
    )
    assert res.clarification_needed is True
    assert len(res.omitted_conditions) >= 2
    assert any("business" in msg for msg in res.omitted_conditions)
    assert any("employment_months" in msg for msg in res.omitted_conditions)
    assert res.rules[0].metadata.get("incomplete_translation") is True


def test_incomplete_ai_translation_blocks_publishing_until_reviewed(tmp_path):
    client = _create_test_client(tmp_path)
    try:
        p = client.post(
            "/api/policies",
            json={
                "name": "Incomplete AI Policy",
                "rules": [
                    {
                        "rule_id": "R1",
                        "rule_name": "Partial Rule",
                        "priority": 10,
                        "logical_operator": "AND",
                        "action": "APPROVE",
                        "enabled": True,
                        "conditions": [{"field": "cibil_score", "operator": "greater_than", "value": 720}],
                        "metadata": {"incomplete_translation": True, "omitted_conditions": ["Missing business"]},
                    }
                ],
            },
        ).json()
        pid = p["id"]
        val = client.post(f"/api/policies/{pid}/validate").json()
        assert val["is_valid"] is False
        assert any(f["category"] == "incomplete_ai_translation" for f in val["findings"])

        pub_fail = client.post(f"/api/policies/{pid}/publish", json={"change_summary": "Should fail"})
        assert pub_fail.status_code == 400

        # Once user saves reviewed rules in Decision Table, incomplete flag is cleared
        client.put(f"/api/policies/{pid}", json={"rules": p["draft_rules"]})
        val2 = client.post(f"/api/policies/{pid}/validate").json()
        assert val2["is_valid"] is True
        pub_ok = client.post(f"/api/policies/{pid}/publish", json={"change_summary": "Reviewed & valid"})
        assert pub_ok.status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_duplicate_conditions_same_and_contradictory_actions():
    same_action_rules = [
        RuleSchema(
            rule_id="R1",
            rule_name="Dup A",
            priority=10,
            action=RuleAction.APPROVE,
            conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750)],
        ),
        RuleSchema(
            rule_id="R2",
            rule_name="Dup B",
            priority=20,
            action=RuleAction.APPROVE,
            conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750)],
        ),
    ]
    rep1 = validate_rules(same_action_rules)
    assert any(f.category == FindingCategory.DUPLICATE_RULE for f in rep1.findings)

    contradictory_same_prio = [
        RuleSchema(
            rule_id="R1",
            rule_name="Approve",
            priority=10,
            action=RuleAction.APPROVE,
            conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750)],
        ),
        RuleSchema(
            rule_id="R2",
            rule_name="Reject",
            priority=10,
            action=RuleAction.REJECT,
            conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750)],
        ),
    ]
    rep2 = validate_rules(contradictory_same_prio)
    assert rep2.is_valid is False
    assert len(rep2.definite_conflicts) == 1


def test_priority_semantics_equal_vs_different_priorities():
    app_rec = _make_applicant(cibil_score=780, foir=55.0)
    r_approve_10 = RuleSchema(
        rule_id="R-APP",
        rule_name="Approve",
        priority=10,
        action=RuleAction.APPROVE,
        conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750)],
    )
    r_reject_10 = RuleSchema(
        rule_id="R-REJ",
        rule_name="Reject",
        priority=10,
        action=RuleAction.REJECT,
        conditions=[RuleCondition(field="foir", operator=RuleOperator.GREATER_THAN, value=50)],
    )
    eq_res = evaluate_applicant([r_approve_10, r_reject_10], app_rec)
    assert eq_res.conflict_detected is True
    assert eq_res.final_outcome == "MANUAL_REVIEW"

    r_reject_5 = r_reject_10.model_copy(update={"priority": 5})
    diff_res = evaluate_applicant([r_approve_10, r_reject_5], app_rec)
    assert diff_res.conflict_detected is False
    assert diff_res.final_outcome == "REJECT"
    assert diff_res.winning_rule_id == "R-REJ"


def test_unmatched_applicant_fallback_and_explanation():
    rule = RuleSchema(
        rule_id="R1",
        rule_name="Salaried Only",
        priority=10,
        action=RuleAction.APPROVE,
        conditions=[RuleCondition(field="employment_type", operator=RuleOperator.EQUALS, value="salaried")],
    )
    applicant = _make_applicant(employment_type="freelancer")

    res_default = evaluate_applicant([rule], applicant, fallback_action=FallbackAction.NO_MATCH)
    assert res_default.is_unmatched is True
    assert res_default.final_outcome == "NO_MATCH"
    assert res_default.manual_review_required is True

    res_manual = evaluate_applicant([rule], applicant, fallback_action=FallbackAction.MANUAL_REVIEW)
    assert res_manual.is_unmatched is True
    assert res_manual.final_outcome == "MANUAL_REVIEW"

    with pytest.raises(ValueError, match="Invalid fallback_action"):
        evaluate_applicant([rule], applicant, fallback_action="APPROVE")

    exp = explain_decision([rule], applicant, fallback_action=FallbackAction.REFER)
    assert exp.is_unmatched is True
    assert exp.final_outcome == "REFER"
    assert any("R1" in line and "failed" in line for line in exp.explanation_lines)


def test_unmatched_never_counted_as_approved_or_rejected_in_simulation():
    rule = RuleSchema(
        rule_id="R1",
        rule_name="High CIBIL Salaried",
        priority=10,
        logical_operator=LogicalOperator.AND,
        action=RuleAction.APPROVE,
        conditions=[
            RuleCondition(field="employment_type", operator=RuleOperator.EQUALS, value="salaried"),
            RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=800),
        ],
    )
    sim = run_simulation([rule], count=100, seed=42, fallback_action=FallbackAction.MANUAL_REVIEW)
    assert sim.summary.no_match_count > 0
    assert sim.summary.approved_count + sim.summary.no_match_count == 100
    assert sim.summary.rejected_count == 0


def test_same_dataset_policy_comparison_returns_changed_applicants(tmp_path):
    client = _create_test_client(tmp_path)
    try:
        r_v1 = [
            {
                "rule_id": "R1",
                "rule_name": "Approve CIBIL > 780",
                "priority": 10,
                "logical_operator": "AND",
                "action": "APPROVE",
                "enabled": True,
                "conditions": [{"field": "cibil_score", "operator": "greater_than", "value": 780}],
            }
        ]
        p = client.post("/api/policies", json={"name": "Compare Test", "rules": r_v1}).json()
        pid = p["id"]
        client.post(f"/api/policies/{pid}/validate")
        client.post(f"/api/policies/{pid}/publish", json={"change_summary": "v1"})

        r_v2 = [
            {
                "rule_id": "R1",
                "rule_name": "Approve CIBIL > 700",
                "priority": 10,
                "logical_operator": "AND",
                "action": "APPROVE",
                "enabled": True,
                "conditions": [{"field": "cibil_score", "operator": "greater_than", "value": 700}],
            }
        ]
        client.put(f"/api/policies/{pid}", json={"rules": r_v2})
        client.post(f"/api/policies/{pid}/validate")
        client.post(f"/api/policies/{pid}/publish", json={"change_summary": "v2"})

        cmp_res = client.post(
            f"/api/policies/{pid}/compare",
            json={"from_version": 1, "to_version": 2, "run_simulation": True, "seed": 42, "count": 200},
        ).json()
        delta = cmp_res["simulation_delta"]
        assert delta["outcome_shifts"] > 0
        assert delta["to_summary"]["approved_count"] > delta["from_summary"]["approved_count"]
        assert len(cmp_res["changed_applicants"]) > 0
        first_change = cmp_res["changed_applicants"][0]
        assert first_change["from_outcome"] == "NO_MATCH"
        assert first_change["to_outcome"] == "APPROVE"
    finally:
        app.dependency_overrides.clear()
