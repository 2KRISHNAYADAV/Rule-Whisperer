import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.domain import LogicalOperator, RuleAction, RuleOperator
from app.schemas.rule import RuleCondition, RuleSchema
from app.schemas.validation import FindingCategory
from app.services.conflict_detector import validate_rules


def test_valid_non_overlapping_rules_pass():
    rules = [
        RuleSchema(
            rule_id="R1",
            rule_name="Low CIBIL Reject",
            priority=10,
            action=RuleAction.REJECT,
            conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.LESS_THAN, value=600)],
        ),
        RuleSchema(
            rule_id="R2",
            rule_name="High CIBIL Approve",
            priority=20,
            action=RuleAction.APPROVE,
            conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750)],
        ),
    ]
    report = validate_rules(rules)
    assert report.is_valid is True
    assert report.error_count == 0
    assert report.definite_conflicts == []
    assert report.possible_overlaps == []


def test_missing_conditions_is_error():
    rules = [
        RuleSchema(
            rule_id="R1",
            rule_name="Empty Rule",
            priority=10,
            action=RuleAction.APPROVE,
            conditions=[],
        )
    ]
    report = validate_rules(rules)
    assert report.is_valid is False
    assert any(f.category == FindingCategory.MISSING_CONDITION for f in report.findings)


def test_invalid_field_name_is_error():
    rules = [
        RuleSchema(
            rule_id="R1",
            rule_name="Unknown Field Rule",
            priority=10,
            action=RuleAction.APPROVE,
            conditions=[RuleCondition(field="favorite_color", operator=RuleOperator.EQUALS, value="blue")],
        )
    ]
    report = validate_rules(rules)
    assert report.is_valid is False
    assert any(f.category == FindingCategory.INVALID_FIELD for f in report.findings)


def test_invalid_operator_for_enum_field_is_error():
    rules = [
        RuleSchema(
            rule_id="R1",
            rule_name="Bad Operator",
            priority=10,
            action=RuleAction.APPROVE,
            conditions=[RuleCondition(field="employment_type", operator=RuleOperator.GREATER_THAN, value="salaried")],
        )
    ]
    report = validate_rules(rules)
    assert report.is_valid is False
    assert any(f.category == FindingCategory.INVALID_OPERATOR for f in report.findings)


def test_invalid_between_range_is_error():
    rules = [
        RuleSchema(
            rule_id="R1",
            rule_name="Inverted Range",
            priority=10,
            action=RuleAction.REFER,
            conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.BETWEEN, value=[800, 650])],
        )
    ]
    report = validate_rules(rules)
    assert report.is_valid is False
    assert any(f.category == FindingCategory.INVALID_VALUE for f in report.findings)


def test_definite_conflict_same_priority_contradictory_actions():
    rules = [
        RuleSchema(
            rule_id="R1",
            rule_name="Approve Salaried High CIBIL",
            priority=10,
            action=RuleAction.APPROVE,
            conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750)],
        ),
        RuleSchema(
            rule_id="R2",
            rule_name="Refer High FOIR",
            priority=10,
            action=RuleAction.REFER,
            conditions=[RuleCondition(field="foir", operator=RuleOperator.GREATER_THAN, value=50)],
        ),
    ]
    report = validate_rules(rules)
    assert report.is_valid is False
    assert len(report.definite_conflicts) == 1
    assert set(report.definite_conflicts[0].affected_rule_ids) == {"R1", "R2"}


def test_possible_overlap_different_priorities():
    rules = [
        RuleSchema(
            rule_id="R1",
            rule_name="Refer High FOIR",
            priority=10,
            action=RuleAction.REFER,
            conditions=[RuleCondition(field="foir", operator=RuleOperator.GREATER_THAN, value=50)],
        ),
        RuleSchema(
            rule_id="R2",
            rule_name="Approve High CIBIL",
            priority=20,
            action=RuleAction.APPROVE,
            conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750)],
        ),
    ]
    report = validate_rules(rules)
    assert report.is_valid is True
    assert len(report.possible_overlaps) == 1
    assert report.definite_conflicts == []


def test_unreachable_subsumed_rule_detected():
    rules = [
        RuleSchema(
            rule_id="R1",
            rule_name="Broad CIBIL Approve",
            priority=10,
            action=RuleAction.APPROVE,
            conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN_OR_EQUAL, value=700)],
        ),
        RuleSchema(
            rule_id="R2",
            rule_name="Narrow Salaried CIBIL Reject",
            priority=20,
            action=RuleAction.REJECT,
            conditions=[
                RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750),
                RuleCondition(field="employment_type", operator=RuleOperator.EQUALS, value="salaried"),
            ],
        ),
    ]
    report = validate_rules(rules)
    assert any(f.category == FindingCategory.UNREACHABLE_RULE and "R2" in f.affected_rule_ids for f in report.findings)


def test_self_contradictory_and_rule_is_unreachable_error():
    rules = [
        RuleSchema(
            rule_id="R1",
            rule_name="Impossible Rule",
            priority=10,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.APPROVE,
            conditions=[
                RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750),
                RuleCondition(field="cibil_score", operator=RuleOperator.LESS_THAN, value=600),
            ],
        )
    ]
    report = validate_rules(rules)
    assert report.is_valid is False
    assert any(f.category == FindingCategory.UNREACHABLE_RULE for f in report.findings)


def test_duplicate_rule_id_and_disabled_rule_info():
    rules = [
        RuleSchema(
            rule_id="R1",
            rule_name="Rule One",
            priority=10,
            action=RuleAction.APPROVE,
            enabled=True,
            conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750)],
        ),
        RuleSchema(
            rule_id="R1",
            rule_name="Rule Duplicate ID",
            priority=20,
            action=RuleAction.REJECT,
            enabled=False,
            conditions=[RuleCondition(field="cibil_score", operator=RuleOperator.LESS_THAN, value=550)],
        ),
    ]
    report = validate_rules(rules)
    assert report.is_valid is False
    assert any(f.category == FindingCategory.DUPLICATE_RULE for f in report.findings)
    assert any(f.category == FindingCategory.DISABLED_RULE for f in report.findings)
