import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.domain import LogicalOperator, RuleAction, RuleOperator
from app.schemas.rule import RuleCondition, RuleSchema
from app.schemas.simulation import ApplicantRecord
from app.services.explanation_service import explain_decision
from app.services.simulator import (
    calculate_foir,
    export_simulation_csv,
    generate_synthetic_applicants,
    run_simulation,
)


def _sample_rules() -> list[RuleSchema]:
    return [
        RuleSchema(
            rule_id="RULE-001",
            rule_name="Low Income Reject",
            priority=10,
            action=RuleAction.REJECT,
            conditions=[RuleCondition(field="monthly_income", operator=RuleOperator.LESS_THAN, value=20000)],
        ),
        RuleSchema(
            rule_id="RULE-002",
            rule_name="High FOIR Refer",
            priority=20,
            action=RuleAction.REFER,
            conditions=[RuleCondition(field="foir", operator=RuleOperator.GREATER_THAN, value=50)],
        ),
        RuleSchema(
            rule_id="RULE-003",
            rule_name="Salaried Prime Approve",
            priority=30,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.APPROVE,
            conditions=[
                RuleCondition(field="employment_type", operator=RuleOperator.EQUALS, value="salaried"),
                RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750),
            ],
        ),
    ]


def test_foir_calculation_and_zero_income_guard():
    assert calculate_foir(50000, 15000, 10000) == 50.0
    with pytest.raises(ValueError, match="greater than zero"):
        calculate_foir(0, 1000, 500)


def test_synthetic_dataset_reproducibility_and_label():
    ds1 = generate_synthetic_applicants(count=1000, seed=42)
    ds2 = generate_synthetic_applicants(count=1000, seed=42)
    ds3 = generate_synthetic_applicants(count=1000, seed=99)

    assert len(ds1) == 1000
    assert ds1 == ds2
    assert ds1 != ds3
    assert all(a.is_synthetic is True for a in ds1)


def test_deterministic_simulation_reproducibility():
    rules = _sample_rules()
    sim1 = run_simulation(rules, count=200, seed=42, policy_id="p1")
    sim2 = run_simulation(rules, count=200, seed=42, policy_id="p1")
    assert sim1.summary == sim2.summary
    assert [r.final_outcome for r in sim1.results] == [r.final_outcome for r in sim2.results]
    total = (
        sim1.summary.approved_count
        + sim1.summary.rejected_count
        + sim1.summary.referred_count
        + sim1.summary.manual_review_count
        + sim1.summary.no_match_count
    )
    assert total == 200


def test_csv_export_contains_headers_and_rows():
    rules = _sample_rules()
    sim = run_simulation(rules, count=25, seed=7, policy_id="p1")
    csv_text = export_simulation_csv(sim)
    lines = [line for line in csv_text.strip().splitlines() if line]
    assert len(lines) == 26
    assert "is_synthetic,applicant_id,employment_type" in lines[0]
    assert "APP-0001" in lines[1]


def test_decision_explanation_precedence_example():
    rules = _sample_rules()
    applicant = ApplicantRecord(
        applicant_id="APP-001",
        employment_type="salaried",
        monthly_income=80000,
        cibil_score=780,
        monthly_emi=30000,
        monthly_obligations=14000,
        foir=55.0,
        requested_loan_amount=900000,
        employment_months=48,
        is_synthetic=True,
    )
    exp = explain_decision(rules, applicant)
    assert exp.final_outcome == "REFER"
    assert exp.winning_rule_id == "RULE-002"
    assert exp.manual_review_required is True
    assert any("RULE-002" in line and "precedence" in line for line in exp.explanation_lines)
    assert len(exp.matched_conditions) >= 3
    assert any("monthly_income" in c for c in exp.failed_conditions)


def test_decision_explanation_no_match():
    rules = _sample_rules()
    applicant = ApplicantRecord(
        applicant_id="APP-002",
        employment_type="business",
        monthly_income=60000,
        cibil_score=700,
        monthly_emi=12000,
        monthly_obligations=6000,
        foir=30.0,
        requested_loan_amount=500000,
        employment_months=24,
        is_synthetic=True,
    )
    exp = explain_decision(rules, applicant)
    assert exp.final_outcome == "NO_MATCH"
    assert exp.manual_review_required is True
    assert any("No enabled rules matched" in line for line in exp.explanation_lines)
