import math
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
from app.models.collateral import CollateralVerificationRecord
from app.schemas.policy import PolicyCreate
from app.schemas.rule import RuleCondition, RuleSchema
from app.schemas.simulation import ApplicantRecord
from app.services import rag_rule_service, version_service
from app.services.conflict_detector import validate_rules
from app.services.rule_engine import evaluate_applicant


def _clause19_safe_policy_rules(include_credit_eligibility: bool = True) -> list[RuleSchema]:
    """
    Production-safe Clause 19 LTV policy:
    - Priority 5: Ineligible / unverified / missing collateral or unverified purpose -> REFER / MANUAL_REVIEW.
    - Priority 10: Consumption loan against eligible gold/silver collateral exceeding LTV tier -> REFER.
    - Priority 20+: Separate credit-eligibility rules (LTV compliance NEVER auto-approves).
    """
    prov = {
        "source_document_name": "Lending Against Gold and Silver Collateral.pdf",
        "source_page": 7,
        "source_section": "Loan to Value Ratio (LTV)",
        "source_clause": "19.",
    }
    rules = [
        RuleSchema(
            rule_id="CL19-UNVERIFIED-PURPOSE",
            rule_name="Unverified Loan Purpose Manual Review",
            priority=3,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.MANUAL_REVIEW,
            enabled=True,
            conditions=[RuleCondition(field="loan_purpose", operator=RuleOperator.EXISTS, value=False)],
            metadata={"provenance": prov},
        ),
        RuleSchema(
            rule_id="CL19-NON-CONSUMPTION",
            rule_name="Non-Consumption Loan Outside Clause 19 Scope",
            priority=4,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.MANUAL_REVIEW,
            enabled=True,
            conditions=[RuleCondition(field="loan_purpose", operator=RuleOperator.NOT_EQUALS, value="consumption")],
            metadata={"provenance": prov},
        ),
        RuleSchema(
            rule_id="CL19-INELIGIBLE-COL",
            rule_name="Ineligible or Unverified Collateral Refer",
            priority=5,
            logical_operator=LogicalOperator.OR,
            action=RuleAction.REFER,
            enabled=True,
            conditions=[
                RuleCondition(field="collateral_eligible", operator=RuleOperator.EXISTS, value=False),
                RuleCondition(field="collateral_eligible", operator=RuleOperator.EQUALS, value=False),
                RuleCondition(field="collateral_type", operator=RuleOperator.EQUALS, value="primary_gold_bullion"),
                RuleCondition(field="collateral_value", operator=RuleOperator.EXISTS, value=False),
                RuleCondition(field="ltv_ratio", operator=RuleOperator.EXISTS, value=False),
            ],
            metadata={"provenance": prov},
        ),
        RuleSchema(
            rule_id="CL19-T1-EXCEED",
            rule_name="Tier 1 (<=2.5L) LTV > 85% Refer",
            priority=10,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.REFER,
            enabled=True,
            conditions=[
                RuleCondition(field="loan_purpose", operator=RuleOperator.EQUALS, value="consumption"),
                RuleCondition(field="collateral_eligible", operator=RuleOperator.EQUALS, value=True),
                RuleCondition(field="requested_loan_amount", operator=RuleOperator.LESS_THAN_OR_EQUAL, value=250000),
                RuleCondition(field="ltv_ratio", operator=RuleOperator.GREATER_THAN, value=85),
            ],
            metadata={"provenance": prov},
        ),
        RuleSchema(
            rule_id="CL19-T2-EXCEED",
            rule_name="Tier 2 (2.5L-5L) LTV > 80% Refer",
            priority=10,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.REFER,
            enabled=True,
            conditions=[
                RuleCondition(field="loan_purpose", operator=RuleOperator.EQUALS, value="consumption"),
                RuleCondition(field="collateral_eligible", operator=RuleOperator.EQUALS, value=True),
                RuleCondition(field="requested_loan_amount", operator=RuleOperator.GREATER_THAN, value=250000),
                RuleCondition(field="requested_loan_amount", operator=RuleOperator.LESS_THAN_OR_EQUAL, value=500000),
                RuleCondition(field="ltv_ratio", operator=RuleOperator.GREATER_THAN, value=80),
            ],
            metadata={"provenance": prov},
        ),
        RuleSchema(
            rule_id="CL19-T3-EXCEED",
            rule_name="Tier 3 (>5L) LTV > 75% Refer",
            priority=10,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.REFER,
            enabled=True,
            conditions=[
                RuleCondition(field="loan_purpose", operator=RuleOperator.EQUALS, value="consumption"),
                RuleCondition(field="collateral_eligible", operator=RuleOperator.EQUALS, value=True),
                RuleCondition(field="requested_loan_amount", operator=RuleOperator.GREATER_THAN, value=500000),
                RuleCondition(field="ltv_ratio", operator=RuleOperator.GREATER_THAN, value=75),
            ],
            metadata={"provenance": prov},
        ),
    ]
    if include_credit_eligibility:
        rules.extend(
            [
                RuleSchema(
                    rule_id="ELIG-LOW-CIBIL",
                    rule_name="Low CIBIL Reject",
                    priority=20,
                    logical_operator=LogicalOperator.AND,
                    action=RuleAction.REJECT,
                    enabled=True,
                    conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.LESS_THAN, value=600)],
                ),
                RuleSchema(
                    rule_id="ELIG-PRIME-APPROVE",
                    rule_name="Prime Salaried Approve",
                    priority=30,
                    logical_operator=LogicalOperator.AND,
                    action=RuleAction.APPROVE,
                    enabled=True,
                    conditions=[
                        RuleCondition(field="employment_type", operator=RuleOperator.EQUALS, value="salaried"),
                        RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750),
                        RuleCondition(field="foir", operator=RuleOperator.LESS_THAN, value=45),
                    ],
                ),
            ]
        )
    return rules


def _app(**overrides) -> ApplicantRecord:
    base = {
        "applicant_id": "APP-53-001",
        "employment_type": "salaried",
        "monthly_income": 80000.0,
        "cibil_score": 780,
        "monthly_emi": 15000.0,
        "monthly_obligations": 5000.0,
        "foir": 25.0,
        "requested_loan_amount": 400000.0,
        "employment_months": 36,
        "collateral_value": 500000.0,
        "loan_purpose": "consumption",
        "collateral_type": "gold_ornaments",
        "collateral_eligible": True,
        "collateral_verification_status": "verified",
        "collateral_verification_source": "branch_assay_certificate",
        "collateral_verified_by": "ASSAYER-01",
        "collateral_assay_certificate_id": "CERT-53-001",
        "ownership_declared": True,
        "ownership_verification_status": "verified",
        "ownership_verified_by": "OFFICER-01",
        "is_synthetic": True,
    }
    base.update(overrides)
    return ApplicantRecord(**base)


def test_compliant_ltv_does_not_independently_approve():
    ltv_only_rules = _clause19_safe_policy_rules(include_credit_eligibility=False)
    assert validate_rules(ltv_only_rules).is_valid is True

    # LTV is 80% (compliant for 4L), but without eligibility rules, outcome is NO_MATCH, never APPROVE
    res = evaluate_applicant(ltv_only_rules, _app(requested_loan_amount=400000, collateral_value=500000))
    assert res.final_outcome == "NO_MATCH"
    assert res.manual_review_required is True


def test_compliant_ltv_allows_other_approved_rules_to_run():
    rules = _clause19_safe_policy_rules(include_credit_eligibility=True)

    # Compliant LTV (80%) + Prime CIBIL/FOIR -> APPROVE via ELIG-PRIME-APPROVE
    good = _app(applicant_id="APP-GOOD", requested_loan_amount=400000, collateral_value=500000, cibil_score=780)
    assert evaluate_applicant(rules, good).final_outcome == "APPROVE"

    # Compliant LTV (80%) + Low CIBIL (550) -> REJECT via ELIG-LOW-CIBIL
    bad_cibil = _app(applicant_id="APP-LOW-CIBIL", requested_loan_amount=400000, collateral_value=500000, cibil_score=550)
    assert evaluate_applicant(rules, bad_cibil).final_outcome == "REJECT"


def test_excessive_ltv_and_missing_collateral_produce_refer():
    rules = _clause19_safe_policy_rules(include_credit_eligibility=True)

    # Prime CIBIL (780) but LTV 84% > 80% in Tier 2 -> REFER (priority 10 beats priority 30)
    high_ltv = _app(applicant_id="APP-HIGH-LTV", requested_loan_amount=420000, collateral_value=500000)
    res_high = evaluate_applicant(rules, high_ltv)
    assert res_high.final_outcome == "REFER"
    assert res_high.winning_rule_id == "CL19-T2-EXCEED"

    # Missing collateral -> REFER
    missing = _app(applicant_id="APP-NO-COL", collateral_value=None)
    res_miss = evaluate_applicant(rules, missing)
    assert res_miss.final_outcome == "REFER"
    assert res_miss.winning_rule_id == "CL19-INELIGIBLE-COL"


def test_ineligible_unverified_and_non_consumption_applicability():
    rules = _clause19_safe_policy_rules(include_credit_eligibility=True)

    # Ineligible collateral (primary_gold_bullion or collateral_eligible=False) -> REFER
    bullion = _app(collateral_type="primary_gold_bullion", collateral_eligible=False)
    assert evaluate_applicant(rules, bullion).final_outcome == "REFER"

    # Unverified collateral eligibility -> REFER
    unverified = _app(
        collateral_eligible=None,
        collateral_verification_status=None,
        collateral_verified_by=None,
        collateral_verification_source=None,
    )
    assert evaluate_applicant(rules, unverified).final_outcome == "REFER"

    # Non-consumption loan (business) -> MANUAL_REVIEW (Clause 19 LTV cap not applied)
    non_cons = _app(loan_purpose="business", requested_loan_amount=450000, collateral_value=500000)
    res_non = evaluate_applicant(rules, non_cons)
    assert res_non.final_outcome == "MANUAL_REVIEW"
    assert res_non.winning_rule_id == "CL19-NON-CONSUMPTION"


def test_server_side_ltv_validation_and_invalid_financial_inputs():
    # Valid server calculation
    rec = _app(requested_loan_amount=212500, collateral_value=250000)
    assert rec.ltv_ratio == 85.0

    # Incorrect client-supplied LTV rejected
    with pytest.raises(ValidationError, match="disagrees with server-calculated LTV"):
        _app(requested_loan_amount=400000, collateral_value=500000, ltv_ratio=50.0)

    # Client supplying ltv_ratio without collateral_value rejected
    with pytest.raises(ValidationError, match="without collateral_value"):
        _app(collateral_value=None, ltv_ratio=70.0)

    # Zero collateral with ltv_ratio rejected; zero collateral without ltv_ratio leaves ltv_ratio=None
    with pytest.raises(ValidationError, match="collateral_value is 0"):
        _app(collateral_value=0, ltv_ratio=50.0)
    zero_col = _app(collateral_value=0)
    assert zero_col.ltv_ratio is None

    # Negative collateral rejected
    with pytest.raises(ValidationError):
        _app(collateral_value=-1000)

    # NaN and Infinity rejected
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValidationError):
            _app(collateral_value=bad)
        with pytest.raises(ValidationError):
            _app(monthly_income=bad)


def test_audit_record_retains_server_calculated_ltv_and_api_rejects_spoofed_ltv(tmp_path):
    db_file = tmp_path / "p53_audit.db"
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
        rules = _clause19_safe_policy_rules(include_credit_eligibility=True)
        pol = client.post(
            "/api/policies",
            json={"name": "P5.3 Gold Policy", "rules": [r.model_dump(mode="json") for r in rules]},
        ).json()
        pid = pol["id"]
        client.post(f"/api/policies/{pid}/validate")
        client.post(f"/api/policies/{pid}/publish", json={"change_summary": "v1"})

        # Spoofed client LTV must return 422
        spoof_payload = _app(requested_loan_amount=400000, collateral_value=500000).model_dump()
        spoof_payload["ltv_ratio"] = 40.0
        bad_resp = client.post("/api/decisions/execute", json={"policy_id": pid, "applicant": spoof_payload})
        assert bad_resp.status_code == 422

        # Valid payload with server-side CollateralVerificationRecord computes 80.0% LTV and records in audit
        db_sess = TestingSessionLocal()
        ver_rec = CollateralVerificationRecord(
            id="CV-53-001",
            applicant_id="APP-53-001",
            collateral_type="gold_ornaments",
            appraised_value=500000.0,
            verification_status="verified",
            verification_source="branch_assay_certificate",
            verified_by="ASSAYER-01",
            ownership_declared=True,
            ownership_verification_status="verified",
            ownership_verified_by="OFFICER-01",
            assay_certificate_id="CERT-53-001",
        )
        db_sess.add(ver_rec)
        db_sess.commit()
        db_sess.close()

        valid_payload = _app(requested_loan_amount=400000, collateral_value=500000).model_dump()
        valid_payload["ltv_ratio"] = None
        ok_resp = client.post(
            "/api/decisions/execute",
            json={
                "policy_id": pid,
                "applicant": valid_payload,
                "collateral_verification_id": "CV-53-001",
            },
        )
        assert ok_resp.status_code == 200
        data = ok_resp.json()
        assert data["explanation"]["final_outcome"] == "APPROVE"
        assert data["audit_record"]["sanitized_input"]["ltv_ratio"] == 80.0
    finally:
        app.dependency_overrides.clear()
