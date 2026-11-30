import sys
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.domain import LogicalOperator, RuleAction, RuleOperator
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
            rule_id="CL19-COL-OR-OWNERSHIP-NOT-VERIFIED",
            rule_name="Unverified Collateral or Doubtful Ownership Refer",
            priority=5,
            logical_operator=LogicalOperator.OR,
            action=RuleAction.REFER,
            enabled=True,
            conditions=[
                RuleCondition(field="collateral_verification_status", operator=RuleOperator.NOT_EQUALS, value="verified"),
                RuleCondition(field="ownership_verification_status", operator=RuleOperator.NOT_EQUALS, value="verified"),
                RuleCondition(field="collateral_eligible", operator=RuleOperator.NOT_EQUALS, value=True),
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
    db_file = tmp_path / "p56_ownership.db"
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
        json={"name": "P5.6 Ownership & Appraisal Policy", "rules": [r.model_dump(mode="json") for r in _clause19_rules()]},
    ).json()
    pid = pol["id"]
    client.post(f"/api/policies/{pid}/validate")
    client.post(f"/api/policies/{pid}/publish", json={"change_summary": "v1"})
    return client, TestingSessionLocal, pid


def _applicant_payload(**overrides) -> dict:
    data = {
        "applicant_id": "APP-56-001",
        "employment_type": "salaried",
        "monthly_income": 90000.0,
        "cibil_score": 780,
        "monthly_emi": 15000.0,
        "monthly_obligations": 5000.0,
        "foir": 22.2,
        "requested_loan_amount": 400000.0,
        "employment_months": 36,
        "loan_purpose": "consumption",
        "collateral_type": "gold_ornaments",
        "ownership_declared": True,
        "is_synthetic": True,
    }
    data.update(overrides)
    return data


def test_ownership_declaration_alone_without_verification_produces_refer(tmp_path):
    client, TestingSessionLocal, pid = _setup_client(tmp_path)
    try:
        db = TestingSessionLocal()
        rec = CollateralVerificationRecord(
            applicant_id="APP-56-001",
            collateral_type="gold_ornaments",
            appraised_value=500000.0,
            verification_status="verified",
            verification_source="branch_assay_certificate",
            verified_by="ASSAYER-01",
            ownership_declared=True,
            ownership_verification_status="unverified",
            ownership_verified_by=None,
            assay_certificate_id="CERT-56-UNVER",
        )
        db.add(rec)
        db.commit()
        vid = rec.id
        # Verification ID must be unpredictable (CV- + 32 hex chars = 128-bit entropy)
        assert vid.startswith("CV-") and len(vid) == 35
        db.close()

        resp = client.post(
            "/api/decisions/execute",
            json={
                "policy_id": pid,
                "applicant": _applicant_payload(ownership_declared=True),
                "collateral_verification_id": vid,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["explanation"]["final_outcome"] == "REFER"
        assert data["audit_record"]["sanitized_input"]["ownership_declared"] is True
        assert data["audit_record"]["sanitized_input"]["ownership_verification_status"] == "unverified"
        assert data["audit_record"]["sanitized_input"]["collateral_eligible"] is False

        db = TestingSessionLocal()
        audits = db.query(CollateralVerificationAudit).filter(
            CollateralVerificationAudit.action == "OWNERSHIP_UNVERIFIED_OR_DOUBTFUL"
        ).all()
        assert len(audits) == 1
        db.close()
    finally:
        app.dependency_overrides.clear()


def test_trusted_ownership_verification_and_omitted_applicant_value_uses_authoritative_appraisal(tmp_path):
    client, TestingSessionLocal, pid = _setup_client(tmp_path)
    try:
        db = TestingSessionLocal()
        rec = CollateralVerificationRecord(
            applicant_id="APP-56-001",
            collateral_type="gold_ornaments",
            appraised_value=500000.0,
            verification_status="verified",
            verification_source="branch_assay_certificate",
            verified_by="ASSAYER-01",
            ownership_declared=True,
            ownership_verification_status="verified",
            ownership_verified_by="BRANCH-OFFICER-12",
            assay_certificate_id="CERT-56-OK",
        )
        db.add(rec)
        db.commit()
        vid = rec.id
        db.close()

        # Applicant omits collateral_value; server uses authoritative appraised_value=500000.0 -> LTV 80.0%
        resp = client.post(
            "/api/decisions/execute",
            json={
                "policy_id": pid,
                "applicant": _applicant_payload(),
                "collateral_verification_id": vid,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["explanation"]["final_outcome"] == "APPROVE"
        sanitized = data["audit_record"]["sanitized_input"]
        assert sanitized["collateral_value"] == 500000.0
        assert sanitized["ltv_ratio"] == 80.0
        assert sanitized["ownership_verification_status"] == "verified"
        assert sanitized["ownership_verified_by"] == "BRANCH-OFFICER-12"
        assert sanitized["collateral_verified_by"] == "ASSAYER-01"
        assert sanitized["collateral_verified_at"] is not None
        assert sanitized["collateral_assay_certificate_id"] == "CERT-56-OK"
    finally:
        app.dependency_overrides.clear()


def test_conflicting_applicant_value_and_forged_ownership_verification_fail_closed(tmp_path):
    client, TestingSessionLocal, pid = _setup_client(tmp_path)
    try:
        db = TestingSessionLocal()
        rec = CollateralVerificationRecord(
            applicant_id="APP-56-001",
            collateral_type="gold_ornaments",
            appraised_value=500000.0,
            verification_status="verified",
            verification_source="branch_assay_certificate",
            verified_by="ASSAYER-01",
            ownership_declared=True,
            ownership_verification_status="verified",
            ownership_verified_by="BRANCH-OFFICER-12",
            assay_certificate_id="CERT-56-OK",
        )
        db.add(rec)
        db.commit()
        vid = rec.id
        db.close()

        # Conflicting collateral_value submitted by applicant -> logs VALUE_MISMATCH_DETECTED and fails closed
        resp_conflict = client.post(
            "/api/decisions/execute",
            json={
                "policy_id": pid,
                "applicant": _applicant_payload(collateral_value=650000.0),
                "collateral_verification_id": vid,
            },
        )
        assert resp_conflict.status_code == 200
        assert resp_conflict.json()["explanation"]["final_outcome"] == "REFER"
        assert resp_conflict.json()["audit_record"]["sanitized_input"]["collateral_eligible"] is False

        # Forged ownership_verification_status="verified" without server record -> REFER
        resp_forged = client.post(
            "/api/decisions/execute",
            json={
                "policy_id": pid,
                "applicant": _applicant_payload(
                    collateral_value=500000.0,
                    collateral_eligible=True,
                    collateral_verification_status="verified",
                    ownership_verification_status="verified",
                    ownership_verified_by="FORGED-OFFICER",
                ),
            },
        )
        assert resp_forged.status_code == 200
        assert resp_forged.json()["explanation"]["final_outcome"] == "REFER"
        assert resp_forged.json()["audit_record"]["sanitized_input"]["ownership_verification_status"] == "unverified"
        assert resp_forged.json()["audit_record"]["sanitized_input"]["ownership_verified_by"] is None
    finally:
        app.dependency_overrides.clear()


def test_existing_ltv_tiers_and_non_ltv_policies_with_phase56(tmp_path):
    client, TestingSessionLocal, pid = _setup_client(tmp_path)
    try:
        db = TestingSessionLocal()
        rec = CollateralVerificationRecord(
            applicant_id="APP-56-001",
            collateral_type="gold_jewellery",
            appraised_value=1000000.0,
            verification_status="verified",
            verification_source="branch_assay_certificate",
            verified_by="ASSAYER-01",
            ownership_declared=True,
            ownership_verification_status="verified",
            ownership_verified_by="BRANCH-OFFICER-12",
            assay_certificate_id="CERT-56-T3",
        )
        db.add(rec)
        db.commit()
        vid = rec.id
        db.close()

        # Tier 3 (>5L): loan 760,000 / appraised 1,000,000 = 76% > 75% -> REFER
        resp_t3 = client.post(
            "/api/decisions/execute",
            json={
                "policy_id": pid,
                "applicant": _applicant_payload(requested_loan_amount=760000.0),
                "collateral_verification_id": vid,
            },
        )
        assert resp_t3.status_code == 200
        assert resp_t3.json()["explanation"]["final_outcome"] == "REFER"
        assert resp_t3.json()["explanation"]["winning_rule_id"] == "CL19-T3-EXCEED"

        # Non-LTV policy backward compatibility
        non_ltv_rule = RuleSchema(
            rule_id="STD-APPROVE",
            rule_name="Standard Approve",
            priority=10,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.APPROVE,
            enabled=True,
            conditions=[
                RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN_OR_EQUAL, value=750),
                RuleCondition(field="foir", operator=RuleOperator.LESS_THAN_OR_EQUAL, value=40),
            ],
        )
        std_pol = client.post(
            "/api/policies",
            json={"name": "Standard Non-LTV Policy", "rules": [non_ltv_rule.model_dump(mode="json")]},
        ).json()
        std_pid = std_pol["id"]
        client.post(f"/api/policies/{std_pid}/validate")
        client.post(f"/api/policies/{std_pid}/publish", json={"change_summary": "v1"})

        std_resp = client.post(
            "/api/decisions/execute",
            json={
                "policy_id": std_pid,
                "applicant": {
                    "applicant_id": "APP-STD-56",
                    "employment_type": "salaried",
                    "monthly_income": 80000.0,
                    "cibil_score": 780,
                    "monthly_emi": 12000.0,
                    "monthly_obligations": 3000.0,
                    "foir": 18.75,
                    "requested_loan_amount": 300000.0,
                    "employment_months": 24,
                    "is_synthetic": True,
                },
            },
        )
        assert std_resp.status_code == 200
        assert std_resp.json()["explanation"]["final_outcome"] == "APPROVE"
    finally:
        app.dependency_overrides.clear()
