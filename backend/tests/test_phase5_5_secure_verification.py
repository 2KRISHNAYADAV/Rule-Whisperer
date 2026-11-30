import sys
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.domain import LogicalOperator, RuleAction, RuleOperator, classify_collateral_type
from app.database.session import Base, get_db
from app.main import app
from app.models.collateral import CollateralVerificationAudit, CollateralVerificationRecord
from app.schemas.rule import RuleCondition, RuleSchema


def _clause19_rules() -> list[RuleSchema]:
    prov = {
        "source_document_name": "Lending Against Gold and Silver Collateral.pdf",
        "source_page": 7,
        "source_section": "Loan to Value Ratio (LTV)",
        "source_clause": "19.",
    }
    return [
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
            rule_id="CL19-COL-NOT-VERIFIED",
            rule_name="Unverified or Ineligible Collateral Refer",
            priority=5,
            logical_operator=LogicalOperator.OR,
            action=RuleAction.REFER,
            enabled=True,
            conditions=[
                RuleCondition(field="collateral_verification_status", operator=RuleOperator.NOT_EQUALS, value="verified"),
                RuleCondition(field="collateral_eligible", operator=RuleOperator.NOT_EQUALS, value=True),
                RuleCondition(field="collateral_value", operator=RuleOperator.EXISTS, value=False),
                RuleCondition(field="ltv_ratio", operator=RuleOperator.EXISTS, value=False),
            ],
            metadata={"provenance": prov},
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


def _setup_client(tmp_path):
    db_file = tmp_path / "p55_secure.db"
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

    pol = client.post(
        "/api/policies",
        json={"name": "P5.5 Clause 19 Policy", "rules": [r.model_dump(mode="json") for r in _clause19_rules()]},
    ).json()
    pid = pol["id"]
    client.post(f"/api/policies/{pid}/validate")
    client.post(f"/api/policies/{pid}/publish", json={"change_summary": "v1"})
    return client, TestingSessionLocal, pid


def _applicant_payload(**overrides) -> dict:
    data = {
        "applicant_id": "APP-55-001",
        "employment_type": "salaried",
        "monthly_income": 90000.0,
        "cibil_score": 780,
        "monthly_emi": 15000.0,
        "monthly_obligations": 5000.0,
        "foir": 22.2,
        "requested_loan_amount": 400000.0,
        "employment_months": 36,
        "collateral_value": 500000.0,
        "loan_purpose": "consumption",
        "collateral_type": "gold_ornaments",
        "is_synthetic": True,
    }
    data.update(overrides)
    return data


def test_forged_verification_and_officer_identity_blocked_on_decision_apis(tmp_path):
    client, _Session, pid = _setup_client(tmp_path)
    try:
        # Even if client submits verified_collateral (ignored extra field), verified_by, and assay_certificate_id
        forged_body = {
            "policy_id": pid,
            "applicant": _applicant_payload(
                collateral_eligible=True,
                collateral_verification_status="verified",
                collateral_verification_source="branch_assay_certificate",
                collateral_verified_by="FORGED-OFFICER-999",
                collateral_assay_certificate_id="FORGED-CERT-999",
            ),
            "verified_collateral": {
                "collateral_type": "gold_ornaments",
                "appraised_value": 500000.0,
                "verification_status": "verified",
                "verification_source": "branch_assay_certificate",
                "verified_by": "FORGED-OFFICER-999",
                "assay_certificate_id": "FORGED-CERT-999",
            },
        }
        for endpoint in ("/api/decisions/explain", "/api/decisions/execute"):
            resp = client.post(endpoint, json=forged_body)
            assert resp.status_code == 200
            body = resp.json()
            explanation = body["explanation"] if "explanation" in body else body
            assert explanation["final_outcome"] == "REFER"
            assert explanation["winning_rule_id"] == "CL19-COL-NOT-VERIFIED"
            assert explanation["applicant"]["collateral_eligible"] is False
            assert explanation["applicant"]["collateral_verification_status"] == "unverified"
            assert explanation["applicant"]["collateral_verified_by"] is None
    finally:
        app.dependency_overrides.clear()


def test_unauthorized_verification_create_and_update_rejected_and_audited(tmp_path):
    client, TestingSessionLocal, _pid = _setup_client(tmp_path)
    try:
        create_resp = client.post(
            "/api/collateral-verifications",
            json={
                "applicant_id": "APP-55-001",
                "collateral_type": "gold_ornaments",
                "appraised_value": 500000.0,
                "verification_status": "verified",
            },
        )
        assert create_resp.status_code == 403

        update_resp = client.patch(
            "/api/collateral-verifications/CV-FAKE-001",
            json={"verification_status": "verified"},
        )
        assert update_resp.status_code == 403

        db = TestingSessionLocal()
        audits = db.query(CollateralVerificationAudit).all()
        actions = {a.action for a in audits}
        assert "CREATE_ATTEMPT_DENIED" in actions
        assert "UPDATE_ATTEMPT_DENIED" in actions
        db.close()
    finally:
        app.dependency_overrides.clear()


def test_changed_appraised_value_after_verification_fails_closed(tmp_path):
    client, TestingSessionLocal, pid = _setup_client(tmp_path)
    try:
        db = TestingSessionLocal()
        db.add(
            CollateralVerificationRecord(
                id="CV-55-VAL-CHECK",
                applicant_id="APP-55-001",
                collateral_type="gold_ornaments",
                appraised_value=500000.0,
                verification_status="verified",
                verification_source="branch_assay_certificate",
                verified_by="ASSAYER-01",
                ownership_declared=True,
                assay_certificate_id="CERT-55-01",
            )
        )
        db.commit()
        db.close()

        # Request tampers collateral_value to 800000.0 while referencing CV-55-VAL-CHECK (appraised at 500000.0)
        resp = client.post(
            "/api/decisions/execute",
            json={
                "policy_id": pid,
                "applicant": _applicant_payload(collateral_value=800000.0),
                "collateral_verification_id": "CV-55-VAL-CHECK",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["explanation"]["final_outcome"] == "REFER"
        assert data["audit_record"]["sanitized_input"]["collateral_eligible"] is False
        assert data["audit_record"]["sanitized_input"]["collateral_verification_status"] == "unverified"

        db = TestingSessionLocal()
        mismatch_audits = (
            db.query(CollateralVerificationAudit)
            .filter(CollateralVerificationAudit.action == "VALUE_MISMATCH_DETECTED")
            .all()
        )
        assert len(mismatch_audits) == 1
        db.close()
    finally:
        app.dependency_overrides.clear()


def test_collateral_classification_distinguishes_prohibited_vs_unsupported():
    assert classify_collateral_type("gold_ornaments") == "eligible"
    assert classify_collateral_type("silver_coins") == "eligible"
    assert classify_collateral_type("primary_gold_bullion") == "prohibited"
    assert classify_collateral_type("gold_etf") == "prohibited"
    assert classify_collateral_type("real_estate") == "unsupported"
    assert classify_collateral_type("vehicle_rc") == "unsupported"
    assert classify_collateral_type("equity_shares") == "unsupported"
    assert classify_collateral_type(None) == "missing"

