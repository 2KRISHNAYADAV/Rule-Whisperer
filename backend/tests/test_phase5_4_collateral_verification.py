import sys
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.domain import (
    ELIGIBLE_GOLD_SILVER_COLLATERAL_TYPES,
    PROHIBITED_COLLATERAL_TYPES,
    LogicalOperator,
    RuleAction,
    RuleOperator,
)
from app.database.session import Base, get_db
from app.main import app
from app.models.collateral import CollateralVerificationRecord
from app.schemas.rule import RuleCondition, RuleSchema
from app.schemas.simulation import ApplicantRecord, resolve_applicant_with_collateral_trust
from app.services.rule_engine import evaluate_applicant


def _clause19_policy_rules() -> list[RuleSchema]:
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


def _base_applicant_dict(**overrides) -> dict:
    data = {
        "applicant_id": "APP-54-001",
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


def test_forged_eligibility_in_applicant_request_is_rejected():
    forged_direct = ApplicantRecord(
        **_base_applicant_dict(
            collateral_eligible=True,
            collateral_verification_status="verified",
            collateral_verification_source="applicant_declared",
            collateral_verified_by="SELF",
        )
    )
    assert forged_direct.collateral_eligible is False
    assert forged_direct.collateral_verification_status == "unverified"

    forged_req = ApplicantRecord(**_base_applicant_dict())
    sanitized = resolve_applicant_with_collateral_trust(forged_req, db=None, collateral_verification_id=None)
    assert sanitized.collateral_eligible is False
    assert sanitized.collateral_verification_status == "unverified"
    assert sanitized.collateral_verification_source == "applicant_declared"

    res = evaluate_applicant(_clause19_policy_rules(), sanitized)
    assert res.final_outcome == "REFER"
    assert res.winning_rule_id == "CL19-COL-NOT-VERIFIED"


def test_missing_verification_produces_refer():
    unverified = ApplicantRecord(**_base_applicant_dict(collateral_eligible=None, collateral_verification_status=None))
    assert unverified.collateral_verification_status == "unverified"
    assert unverified.collateral_eligible is False

    res = evaluate_applicant(_clause19_policy_rules(), unverified)
    assert res.final_outcome == "REFER"
    assert res.winning_rule_id == "CL19-COL-NOT-VERIFIED"


def test_verified_eligible_collateral_types_and_all_three_ltv_tiers(tmp_path):
    db_file = tmp_path / "p54_tiers.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    rules = _clause19_policy_rules()

    try:
        for idx, ctype in enumerate(ELIGIBLE_GOLD_SILVER_COLLATERAL_TYPES):
            cid = f"CV-ELIG-{idx}"
            db.add(
                CollateralVerificationRecord(
                    id=cid,
                    applicant_id="APP-54-001",
                    collateral_type=ctype,
                    appraised_value=250000.0,
                    verification_status="verified",
                    verification_source="branch_assay_certificate",
                    verified_by="ASSAYER-101",
                    ownership_declared=True,
                    ownership_verification_status="verified",
                    ownership_verified_by="OFFICER-101",
                    assay_certificate_id=f"CERT-{idx}",
                )
            )
            db.commit()
            app_rec = resolve_applicant_with_collateral_trust(
                ApplicantRecord(**_base_applicant_dict(requested_loan_amount=200000.0, collateral_value=None)),
                db=db,
                collateral_verification_id=cid,
            )
            assert app_rec.collateral_eligible is True
            assert app_rec.collateral_verification_status == "verified"
            assert app_rec.collateral_classification == "eligible"
            assert app_rec.ltv_ratio == 80.0
            assert evaluate_applicant(rules, app_rec).final_outcome == "APPROVE"

        # Tier 1 (>85%), Tier 2 (>80%), Tier 3 (>75%) exceed -> REFER
        for idx, (loan_amt, appraised, expected_rule) in enumerate(
            [
                (220000.0, 250000.0, "CL19-T1-EXCEED"),
                (410000.0, 500000.0, "CL19-T2-EXCEED"),
                (760000.0, 1000000.0, "CL19-T3-EXCEED"),
            ]
        ):
            cid = f"CV-TIER-{idx}"
            db.add(
                CollateralVerificationRecord(
                    id=cid,
                    applicant_id="APP-54-001",
                    collateral_type="gold_jewellery",
                    appraised_value=appraised,
                    verification_status="verified",
                    verification_source="branch_assay_certificate",
                    verified_by="ASSAYER-101",
                    ownership_declared=True,
                    ownership_verification_status="verified",
                    ownership_verified_by="OFFICER-101",
                    assay_certificate_id=f"CERT-T-{idx}",
                )
            )
            db.commit()
            exceed_rec = resolve_applicant_with_collateral_trust(
                ApplicantRecord(**_base_applicant_dict(requested_loan_amount=loan_amt, collateral_value=None)),
                db=db,
                collateral_verification_id=cid,
            )
            res = evaluate_applicant(rules, exceed_rec)
            assert res.final_outcome == "REFER"
            assert res.winning_rule_id == expected_rule
    finally:
        db.close()


def test_prohibited_and_unsupported_collateral_types_never_eligible():
    rules = _clause19_policy_rules()

    for bad_type in PROHIBITED_COLLATERAL_TYPES:
        rec = ApplicantRecord(
            **_base_applicant_dict(
                collateral_type=bad_type,
                collateral_eligible=True,
                collateral_verification_status="verified",
                collateral_verified_by="ASSAYER-101",
                collateral_verification_source="branch_assay_certificate",
            )
        )
        assert rec.collateral_classification == "prohibited"
        assert rec.collateral_verification_status == "rejected"
        assert rec.collateral_eligible is False
        assert evaluate_applicant(rules, rec).final_outcome == "REFER"

    for unsup_type in ["real_estate", "vehicle_rc", "equity_shares"]:
        rec = ApplicantRecord(
            **_base_applicant_dict(
                collateral_type=unsup_type,
                collateral_eligible=True,
                collateral_verification_status="verified",
                collateral_verified_by="ASSAYER-101",
                collateral_verification_source="branch_assay_certificate",
            )
        )
        assert rec.collateral_classification == "unsupported"
        assert rec.collateral_verification_status == "unverified"
        assert rec.collateral_eligible is False
        assert evaluate_applicant(rules, rec).final_outcome == "REFER"


def test_api_forged_eligibility_blocked_and_non_ltv_backward_compatible(tmp_path):
    db_file = tmp_path / "p54_security.db"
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
        ltv_pol = client.post(
            "/api/policies",
            json={"name": "P5.4 Clause 19 Policy", "rules": [r.model_dump(mode="json") for r in _clause19_policy_rules()]},
        ).json()
        ltv_pid = ltv_pol["id"]
        client.post(f"/api/policies/{ltv_pid}/validate")
        client.post(f"/api/policies/{ltv_pid}/publish", json={"change_summary": "v1"})

        # Forged applicant payload claiming verified & eligible without server-side CollateralVerificationRecord -> REFER
        forged_payload = _base_applicant_dict(
            collateral_eligible=True,
            collateral_verification_status="verified",
            collateral_verification_source="branch_assay_certificate",
            collateral_verified_by="FAKE-ASSAYER",
            collateral_assay_certificate_id="FAKE-CERT",
        )
        resp_forged = client.post("/api/decisions/execute", json={"policy_id": ltv_pid, "applicant": forged_payload})
        assert resp_forged.status_code == 200
        forged_data = resp_forged.json()
        assert forged_data["explanation"]["final_outcome"] == "REFER"
        assert forged_data["audit_record"]["sanitized_input"]["collateral_eligible"] is False
        assert forged_data["audit_record"]["sanitized_input"]["collateral_verification_status"] == "unverified"

        # With server-side CollateralVerificationRecord -> APPROVE and audit provenance retained
        db_sess = TestingSessionLocal()
        db_sess.add(
            CollateralVerificationRecord(
                id="CV-54-202",
                applicant_id="APP-54-001",
                collateral_type="gold_coins",
                appraised_value=500000.0,
                verification_status="verified",
                verification_source="branch_assay_certificate",
                verified_by="ASSAYER-202",
                ownership_declared=True,
                ownership_verification_status="verified",
                ownership_verified_by="OFFICER-202",
                assay_certificate_id="CERT-202",
            )
        )
        db_sess.commit()
        db_sess.close()

        resp_ok = client.post(
            "/api/decisions/execute",
            json={
                "policy_id": ltv_pid,
                "applicant": _base_applicant_dict(),
                "collateral_verification_id": "CV-54-202",
            },
        )
        assert resp_ok.status_code == 200
        ok_data = resp_ok.json()
        assert ok_data["explanation"]["final_outcome"] == "APPROVE"
        assert ok_data["audit_record"]["sanitized_input"]["collateral_verification_status"] == "verified"
        assert ok_data["audit_record"]["sanitized_input"]["collateral_verified_by"] == "ASSAYER-202"
        assert ok_data["audit_record"]["sanitized_input"]["collateral_assay_certificate_id"] == "CERT-202"
        assert ok_data["audit_record"]["sanitized_input"]["ltv_ratio"] == 80.0

        # Non-LTV backward compatibility
        non_ltv_rule = RuleSchema(
            rule_id="NON-LTV-APPROVE",
            rule_name="Standard Prime Approve",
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

        std_applicant = {
            "applicant_id": "APP-STD-001",
            "employment_type": "salaried",
            "monthly_income": 75000.0,
            "cibil_score": 780,
            "monthly_emi": 15000.0,
            "monthly_obligations": 5000.0,
            "foir": 26.7,
            "requested_loan_amount": 300000.0,
            "employment_months": 24,
            "is_synthetic": True,
        }
        std_resp = client.post("/api/decisions/execute", json={"policy_id": std_pid, "applicant": std_applicant})
        assert std_resp.status_code == 200
        assert std_resp.json()["explanation"]["final_outcome"] == "APPROVE"
    finally:
        app.dependency_overrides.clear()
