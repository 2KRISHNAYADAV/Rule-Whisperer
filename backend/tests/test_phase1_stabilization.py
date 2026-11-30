import json
import sys
from pathlib import Path
from unittest.mock import MagicMock
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.domain import LogicalOperator, RuleAction, RuleOperator
from app.database.session import Base
from app.models.policy import Policy, PolicyVersion
from app.schemas.rule import RuleCondition, RuleSchema
from app.schemas.validation import FindingCategory
from app.services.conflict_detector import validate_rules
from app.services.rule_translator import RuleTranslator


def test_completeness_ignores_unrelated_numbers_like_rule_1_or_30_days():
    mock_ollama = MagicMock()
    mock_ollama.model = "qwen3.5:2b"
    payload = {
        "rules": [
            {
                "rule_id": "RULE-001",
                "rule_name": "Salaried High CIBIL",
                "description": "Approve salaried applicants with CIBIL above 750",
                "priority": 10,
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
    res = translator.translate(
        "Rule 1 (v2): Approve salaried applicants with CIBIL above 750 within 30 days."
    )
    assert res.omitted_conditions == []
    assert res.clarification_needed is False


def test_completeness_still_flags_genuinely_omitted_threshold():
    mock_ollama = MagicMock()
    mock_ollama.model = "qwen3.5:2b"
    payload = {
        "rules": [
            {
                "rule_id": "RULE-001",
                "rule_name": "Salaried Check",
                "description": "Approve salaried",
                "priority": 10,
                "logical_operator": "AND",
                "action": "APPROVE",
                "enabled": True,
                "conditions": [
                    {"field": "employment_type", "operator": "equals", "value": "salaried"},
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
    res = translator.translate("Approve salaried applicants with CIBIL above 750 for 24 months.")
    assert res.clarification_needed is True
    assert any("750" in m for m in res.omitted_conditions)
    assert any("24" in m for m in res.omitted_conditions)


def test_or_rule_disjoint_from_and_rule_has_no_false_overlap():
    rules = [
        RuleSchema(
            rule_id="R-OR-LOW",
            rule_name="Very Low CIBIL",
            priority=10,
            logical_operator=LogicalOperator.OR,
            action=RuleAction.REJECT,
            conditions=[
                RuleCondition(field="cibil_score", operator=RuleOperator.LESS_THAN, value=500),
                RuleCondition(field="cibil_score", operator=RuleOperator.LESS_THAN, value=550),
            ],
        ),
        RuleSchema(
            rule_id="R-AND-HIGH",
            rule_name="High CIBIL",
            priority=10,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.APPROVE,
            conditions=[
                RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750),
            ],
        ),
    ]
    report = validate_rules(rules)
    assert report.is_valid is True
    assert report.definite_conflicts == []
    assert report.possible_overlaps == []


def test_or_rule_overlapping_and_rule_same_priority_is_definite_conflict():
    rules = [
        RuleSchema(
            rule_id="R-OR",
            rule_name="High CIBIL or High FOIR",
            priority=10,
            logical_operator=LogicalOperator.OR,
            action=RuleAction.REFER,
            conditions=[
                RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750),
                RuleCondition(field="foir", operator=RuleOperator.GREATER_THAN, value=50),
            ],
        ),
        RuleSchema(
            rule_id="R-AND",
            rule_name="Prime Approve",
            priority=10,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.APPROVE,
            conditions=[
                RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=780),
            ],
        ),
    ]
    report = validate_rules(rules)
    assert report.is_valid is False
    assert len(report.definite_conflicts) == 1


def test_or_rule_higher_priority_subsumes_narrow_and_rule():
    rules = [
        RuleSchema(
            rule_id="R-OR-BROAD",
            rule_name="Broad CIBIL or FOIR Refer",
            priority=10,
            logical_operator=LogicalOperator.OR,
            action=RuleAction.REFER,
            conditions=[
                RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN_OR_EQUAL, value=700),
                RuleCondition(field="foir", operator=RuleOperator.GREATER_THAN, value=60),
            ],
        ),
        RuleSchema(
            rule_id="R-AND-NARROW",
            rule_name="Salaried Prime Approve",
            priority=20,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.APPROVE,
            conditions=[
                RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750),
                RuleCondition(field="employment_type", operator=RuleOperator.EQUALS, value="salaried"),
            ],
        ),
    ]
    report = validate_rules(rules)
    assert any(
        f.category == FindingCategory.UNREACHABLE_RULE and "R-AND-NARROW" in f.affected_rule_ids
        for f in report.findings
    )


def test_policy_version_unique_constraint_prevents_duplicates(tmp_path):
    db_file = tmp_path / "uq_test.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        p = Policy(name="UQ Policy", created_by="test", updated_by="test")
        db.add(p)
        db.flush()

        v1 = PolicyVersion(policy_id=p.id, version_number=1, rules=[], created_by="test")
        v1_dup = PolicyVersion(policy_id=p.id, version_number=1, rules=[], created_by="test")
        db.add(v1)
        db.commit()

        db.add(v1_dup)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()
