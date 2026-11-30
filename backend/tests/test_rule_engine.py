import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.domain import LogicalOperator, RuleAction, RuleOperator
from app.schemas.rule import RuleCondition, RuleSchema
from app.schemas.simulation import ApplicantRecord
from app.services.rule_engine import evaluate_applicant, evaluate_condition


def _make_applicant(**overrides) -> ApplicantRecord:
    base = {
        "applicant_id": "APP-TEST-001",
        "employment_type": "salaried",
        "monthly_income": 60000.0,
        "cibil_score": 780,
        "monthly_emi": 15000.0,
        "monthly_obligations": 5000.0,
        "foir": 33.33,
        "requested_loan_amount": 500000.0,
        "employment_months": 36,
        "is_synthetic": True,
    }
    base.update(overrides)
    return ApplicantRecord(**base)


def test_and_logic_matches_when_all_conditions_hold():
    rule = RuleSchema(
        rule_id="RULE-001",
        rule_name="Salaried High CIBIL",
        priority=30,
        logical_operator=LogicalOperator.AND,
        action=RuleAction.APPROVE,
        conditions=[
            RuleCondition(field="employment_type", operator=RuleOperator.EQUALS, value="salaried"),
            RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750),
        ],
    )
    applicant = _make_applicant(employment_type="salaried", cibil_score=780)
    res = evaluate_applicant([rule], applicant)
    assert res.final_outcome == "APPROVE"
    assert res.winning_rule_id == "RULE-001"
    assert res.matched_rule_ids == ["RULE-001"]


def test_and_logic_fails_when_one_condition_fails():
    rule = RuleSchema(
        rule_id="RULE-001",
        rule_name="Salaried High CIBIL",
        priority=30,
        logical_operator=LogicalOperator.AND,
        action=RuleAction.APPROVE,
        conditions=[
            RuleCondition(field="employment_type", operator=RuleOperator.EQUALS, value="salaried"),
            RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750),
        ],
    )
    applicant = _make_applicant(employment_type="self_employed", cibil_score=780)
    res = evaluate_applicant([rule], applicant)
    assert res.final_outcome == "NO_MATCH"
    assert res.matched_rule_ids == []
    assert res.unmatched_rule_ids == ["RULE-001"]


def test_or_logic_matches_when_any_condition_holds():
    rule = RuleSchema(
        rule_id="RULE-002",
        rule_name="Low Income or Low CIBIL",
        priority=10,
        logical_operator=LogicalOperator.OR,
        action=RuleAction.REJECT,
        conditions=[
            RuleCondition(field="monthly_income", operator=RuleOperator.LESS_THAN, value=20000),
            RuleCondition(field="cibil_score", operator=RuleOperator.LESS_THAN, value=600),
        ],
    )
    applicant = _make_applicant(monthly_income=50000, cibil_score=550)
    res = evaluate_applicant([rule], applicant)
    assert res.final_outcome == "REJECT"
    assert res.winning_rule_id == "RULE-002"


def test_priority_resolution_prefers_lower_priority_number():
    approve_rule = RuleSchema(
        rule_id="RULE-APPROVE",
        rule_name="High CIBIL Approve",
        priority=30,
        action=RuleAction.APPROVE,
        conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750)],
    )
    refer_rule = RuleSchema(
        rule_id="RULE-REFER",
        rule_name="High FOIR Refer",
        priority=20,
        action=RuleAction.REFER,
        conditions=[RuleCondition(field="foir", operator=RuleOperator.GREATER_THAN, value=50)],
    )
    applicant = _make_applicant(cibil_score=780, foir=55.0)
    res = evaluate_applicant([approve_rule, refer_rule], applicant)
    assert res.final_outcome == "REFER"
    assert res.winning_rule_id == "RULE-REFER"
    assert set(res.matched_rule_ids) == {"RULE-REFER", "RULE-APPROVE"}
    assert res.conflict_detected is False
    assert res.manual_review_required is True


def test_equal_priority_contradictory_rules_trigger_manual_review_conflict():
    rule_a = RuleSchema(
        rule_id="RULE-A",
        rule_name="Approve High CIBIL",
        priority=10,
        action=RuleAction.APPROVE,
        conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750)],
    )
    rule_b = RuleSchema(
        rule_id="RULE-B",
        rule_name="Reject High FOIR",
        priority=10,
        action=RuleAction.REJECT,
        conditions=[RuleCondition(field="foir", operator=RuleOperator.GREATER_THAN, value=50)],
    )
    applicant = _make_applicant(cibil_score=780, foir=55.0)
    res = evaluate_applicant([rule_a, rule_b], applicant)
    assert res.final_outcome == "MANUAL_REVIEW"
    assert res.conflict_detected is True
    assert res.manual_review_required is True
    assert set(res.conflicting_actions) == {"APPROVE", "REJECT"}


def test_operators_between_in_not_in_exists():
    data = _make_applicant(cibil_score=720, employment_type="business").model_dump()
    assert evaluate_condition(
        RuleCondition(field="cibil_score", operator=RuleOperator.BETWEEN, value=[700, 750]),
        data,
    ).matched is True
    assert evaluate_condition(
        RuleCondition(field="employment_type", operator=RuleOperator.IN, value=["salaried", "business"]),
        data,
    ).matched is True
    assert evaluate_condition(
        RuleCondition(field="employment_type", operator=RuleOperator.NOT_IN, value=["salaried", "freelancer"]),
        data,
    ).matched is True
    assert evaluate_condition(
        RuleCondition(field="cibil_score", operator=RuleOperator.EXISTS, value=True),
        data,
    ).matched is True


def test_unknown_field_in_condition_returns_unmatched():
    data = _make_applicant().model_dump()
    res = evaluate_condition(
        RuleCondition(field="nonexistent_field", operator=RuleOperator.EQUALS, value=123),
        data,
    )
    assert res.matched is False
    assert "Unknown applicant field" in res.reason


def test_disabled_rule_is_skipped_in_evaluation():
    disabled_rule = RuleSchema(
        rule_id="RULE-DIS",
        rule_name="Disabled Reject",
        priority=1,
        action=RuleAction.REJECT,
        enabled=False,
        conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=300)],
    )
    res = evaluate_applicant([disabled_rule], _make_applicant(cibil_score=780))
    assert res.final_outcome == "NO_MATCH"
    assert res.matched_rule_ids == []


def test_not_equals_and_inclusive_numeric_operators():
    data = _make_applicant(employment_type="salaried", cibil_score=750, foir=50.0).model_dump()
    assert evaluate_condition(
        RuleCondition(field="employment_type", operator=RuleOperator.NOT_EQUALS, value="business"),
        data,
    ).matched is True
    assert evaluate_condition(
        RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN_OR_EQUAL, value=750),
        data,
    ).matched is True
    assert evaluate_condition(
        RuleCondition(field="foir", operator=RuleOperator.LESS_THAN_OR_EQUAL, value=50.0),
        data,
    ).matched is True


def test_rule_with_no_conditions_does_not_match():
    empty_rule = RuleSchema(
        rule_id="RULE-EMPTY",
        rule_name="Empty",
        priority=10,
        action=RuleAction.APPROVE,
        conditions=[],
    )
    res = evaluate_applicant([empty_rule], _make_applicant())
    assert res.final_outcome == "NO_MATCH"


def test_between_invalid_bounds_returns_unmatched():
    data = _make_applicant(cibil_score=750).model_dump()
    res = evaluate_condition(
        RuleCondition(field="cibil_score", operator=RuleOperator.BETWEEN, value=[700]),
        data,
    )
    assert res.matched is False
    assert "pair" in res.reason

