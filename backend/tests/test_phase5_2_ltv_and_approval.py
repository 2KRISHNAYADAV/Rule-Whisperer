import sys
from pathlib import Path
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.domain import LogicalOperator, RuleAction, RuleOperator
from app.database.session import Base, get_db
from app.main import app
from app.schemas.rule import RuleCondition, RuleSchema
from app.schemas.simulation import ApplicantRecord
from app.services import rag_rule_service
from app.services.conflict_detector import validate_rules
from app.services.rule_engine import evaluate_applicant
from app.services.simulator import calculate_ltv


def _clause19_provenance() -> dict:
    return {
        "source_document_name": "Lending Against Gold and Silver Collateral.pdf",
        "source_page": 7,
        "source_section": "Loan to Value Ratio (LTV)",
        "source_clause": "19.",
    }


def _clause19_ltv_rules() -> list[RuleSchema]:
    prov = _clause19_provenance()
    return [
        RuleSchema(
            rule_id="LTV-MISSING-COL",
            rule_name="Missing Collateral Refer",
            priority=5,
            logical_operator=LogicalOperator.OR,
            action=RuleAction.REFER,
            enabled=True,
            conditions=[
                RuleCondition(field="collateral_value", operator=RuleOperator.EXISTS, value=False),
                RuleCondition(field="ltv_ratio", operator=RuleOperator.EXISTS, value=False),
            ],
            metadata={"provenance": prov},
        ),
        RuleSchema(
            rule_id="LTV-T1-EXCEED",
            rule_name="Tier 1 (<=2.5L) LTV > 85% Refer",
            priority=10,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.REFER,
            enabled=True,
            conditions=[
                RuleCondition(field="requested_loan_amount", operator=RuleOperator.LESS_THAN_OR_EQUAL, value=250000),
                RuleCondition(field="ltv_ratio", operator=RuleOperator.GREATER_THAN, value=85),
            ],
            metadata={"provenance": prov},
        ),
        RuleSchema(
            rule_id="LTV-T2-EXCEED",
            rule_name="Tier 2 (2.5L-5L) LTV > 80% Refer",
            priority=10,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.REFER,
            enabled=True,
            conditions=[
                RuleCondition(field="requested_loan_amount", operator=RuleOperator.GREATER_THAN, value=250000),
                RuleCondition(field="requested_loan_amount", operator=RuleOperator.LESS_THAN_OR_EQUAL, value=500000),
                RuleCondition(field="ltv_ratio", operator=RuleOperator.GREATER_THAN, value=80),
            ],
            metadata={"provenance": prov},
        ),
        RuleSchema(
            rule_id="LTV-T3-EXCEED",
            rule_name="Tier 3 (>5L) LTV > 75% Refer",
            priority=10,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.REFER,
            enabled=True,
            conditions=[
                RuleCondition(field="requested_loan_amount", operator=RuleOperator.GREATER_THAN, value=500000),
                RuleCondition(field="ltv_ratio", operator=RuleOperator.GREATER_THAN, value=75),
            ],
            metadata={"provenance": prov},
        ),
        RuleSchema(
            rule_id="LTV-T1-OK",
            rule_name="Tier 1 (<=2.5L) Within 85% LTV Approve",
            priority=20,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.APPROVE,
            enabled=True,
            conditions=[
                RuleCondition(field="requested_loan_amount", operator=RuleOperator.LESS_THAN_OR_EQUAL, value=250000),
                RuleCondition(field="ltv_ratio", operator=RuleOperator.LESS_THAN_OR_EQUAL, value=85),
            ],
            metadata={"provenance": prov},
        ),
        RuleSchema(
            rule_id="LTV-T2-OK",
            rule_name="Tier 2 (2.5L-5L) Within 80% LTV Approve",
            priority=20,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.APPROVE,
            enabled=True,
            conditions=[
                RuleCondition(field="requested_loan_amount", operator=RuleOperator.GREATER_THAN, value=250000),
                RuleCondition(field="requested_loan_amount", operator=RuleOperator.LESS_THAN_OR_EQUAL, value=500000),
                RuleCondition(field="ltv_ratio", operator=RuleOperator.LESS_THAN_OR_EQUAL, value=80),
            ],
            metadata={"provenance": prov},
        ),
        RuleSchema(
            rule_id="LTV-T3-OK",
            rule_name="Tier 3 (>5L) Within 75% LTV Approve",
            priority=20,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.APPROVE,
            enabled=True,
            conditions=[
                RuleCondition(field="requested_loan_amount", operator=RuleOperator.GREATER_THAN, value=500000),
                RuleCondition(field="ltv_ratio", operator=RuleOperator.LESS_THAN_OR_EQUAL, value=75),
            ],
            metadata={"provenance": prov},
        ),
    ]


def _make_ltv_applicant(applicant_id: str, loan_amt: float, collateral_val: float | None) -> ApplicantRecord:
    return ApplicantRecord(
        applicant_id=applicant_id,
        employment_type="salaried",
        monthly_income=80000,
        cibil_score=760,
        monthly_emi=15000,
        monthly_obligations=5000,
        foir=25.0,
        requested_loan_amount=loan_amt,
        employment_months=36,
        collateral_value=collateral_val,
    )


def test_clause19_all_three_ltv_tiers_exact_and_exceeding():
    rules = _clause19_ltv_rules()
    assert validate_rules(rules).is_valid is True

    # Tier 1: <= 2.5L, max 85%
    t1_ok = _make_ltv_applicant("T1-EXACT", 212500, 250000)  # 85.0%
    t1_bad = _make_ltv_applicant("T1-OVER", 220000, 250000)  # 88.0%
    assert t1_ok.ltv_ratio == 85.0
    assert evaluate_applicant(rules, t1_ok).final_outcome == "APPROVE"
    assert evaluate_applicant(rules, t1_bad).final_outcome == "REFER"

    # Tier 2: > 2.5L & <= 5L, max 80%
    t2_ok = _make_ltv_applicant("T2-EXACT", 400000, 500000)  # 80.0%
    t2_bad = _make_ltv_applicant("T2-OVER", 420000, 500000)  # 84.0%
    assert t2_ok.ltv_ratio == 80.0
    assert evaluate_applicant(rules, t2_ok).final_outcome == "APPROVE"
    assert evaluate_applicant(rules, t2_bad).final_outcome == "REFER"

    # Tier 3: > 5L, max 75%
    t3_ok = _make_ltv_applicant("T3-EXACT", 600000, 800000)  # 75.0%
    t3_bad = _make_ltv_applicant("T3-OVER", 600000, 750000)  # 80.0%
    assert t3_ok.ltv_ratio == 75.0
    assert evaluate_applicant(rules, t3_ok).final_outcome == "APPROVE"
    assert evaluate_applicant(rules, t3_bad).final_outcome == "REFER"


def test_missing_or_zero_collateral_never_approves():
    rules = _clause19_ltv_rules()

    missing_col = _make_ltv_applicant("MISSING-COL", 200000, None)
    assert missing_col.ltv_ratio is None
    res_missing = evaluate_applicant(rules, missing_col)
    assert res_missing.final_outcome == "REFER"
    assert res_missing.winning_rule_id == "LTV-MISSING-COL"

    zero_col = _make_ltv_applicant("ZERO-COL", 200000, 0)
    assert zero_col.ltv_ratio is None
    res_zero = evaluate_applicant(rules, zero_col)
    assert res_zero.final_outcome == "REFER"

    with pytest.raises(ValueError, match="greater than zero"):
        calculate_ltv(200000, 0)

    with pytest.raises(ValidationError):
        _make_ltv_applicant("NEG-COL", 200000, -5000)


def test_editing_approved_rule_invalidates_approval_and_blocks_bypass(tmp_path):
    db_file = tmp_path / "approval_integrity.db"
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
    client = TestClient(app)
    try:
        pol = client.post("/api/policies", json={"name": "Approval Integrity Policy"}).json()
        pid = pol["id"]

        # 1. Attempting to sneak approval_status='approved' via PUT without /approve-rules is blocked
        forged_rule = {
            "rule_id": "R-LTV",
            "rule_name": "Forged Rule",
            "description": "Attempted bypass",
            "condition_explanation": "ltv_ratio > 75",
            "priority": 10,
            "logical_operator": "AND",
            "action": "REFER",
            "enabled": True,
            "conditions": [{"field": "ltv_ratio", "operator": "greater_than", "value": 75}],
            "metadata": {"approval_status": "approved"},
        }
        put_forged = client.put(f"/api/policies/{pid}", json={"rules": [forged_rule]}).json()
        assert put_forged["draft_rules"][0]["enabled"] is False
        assert put_forged["draft_rules"][0]["metadata"]["approval_status"] == "pending_review"

        # 2. Properly approve via POST /approve-rules
        approved = client.post(
            f"/api/policies/{pid}/approve-rules",
            json={"rules": put_forged["draft_rules"], "append_to_existing": False},
        ).json()
        approved_rule = approved["draft_rules"][0]
        assert approved_rule["enabled"] is True
        assert approved_rule["metadata"]["approval_status"] == "approved"
        assert "approved_by" in approved_rule["metadata"]

        # 3. Unchanged PUT preserves approval metadata
        unchanged = client.put(f"/api/policies/{pid}", json={"rules": [approved_rule]}).json()
        assert unchanged["draft_rules"][0]["metadata"]["approval_status"] == "approved"
        assert unchanged["draft_rules"][0]["enabled"] is True

        # 4. Editing threshold after approval invalidates approval & blocks execution/publish
        edited_rule = dict(approved_rule)
        edited_rule["conditions"] = [{"field": "ltv_ratio", "operator": "greater_than", "value": 90}]
        edited_resp = client.put(f"/api/policies/{pid}", json={"rules": [edited_rule]}).json()
        invalidated = edited_resp["draft_rules"][0]
        assert invalidated["enabled"] is False
        assert invalidated["metadata"]["approval_status"] == "pending_review"
        assert "approved_by" not in invalidated["metadata"]
        assert "approval_invalidated_reason" in invalidated["metadata"]

        # Cannot execute invalidated rule
        exec_res = client.post(
            "/api/decisions/execute",
            json={
                "policy_id": pid,
                "applicant": _make_ltv_applicant("APP-EDITED", 475000, 500000).model_dump(),
            },
        ).json()
        assert exec_res["explanation"]["final_outcome"] == "NO_MATCH"

        # Cannot validate or publish invalidated rule
        val_res = client.post(f"/api/policies/{pid}/validate").json()
        assert val_res["is_valid"] is False
        pub_res = client.post(f"/api/policies/{pid}/publish", json={"change_summary": "Should fail"})
        assert pub_res.status_code == 400

        # 5. Re-approving restores execution & publishability
        reapproved = client.post(
            f"/api/policies/{pid}/approve-rules",
            json={"rules": [invalidated], "append_to_existing": False},
        ).json()
        assert reapproved["draft_rules"][0]["enabled"] is True
        assert reapproved["draft_rules"][0]["metadata"]["approval_status"] == "approved"

        val_ok = client.post(f"/api/policies/{pid}/validate").json()
        assert val_ok["is_valid"] is True
        pub_ok = client.post(f"/api/policies/{pid}/publish", json={"change_summary": "Re-approved v1"})
        assert pub_ok.status_code == 200
    finally:
        app.dependency_overrides.clear()
