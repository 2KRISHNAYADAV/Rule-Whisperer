from enum import Enum
from typing import Any


class LogicalOperator(str, Enum):
    AND = "AND"
    OR = "OR"


class RuleOperator(str, Enum):
    EQUALS = "equals"
    NOT_EQUALS = "not_equals"
    GREATER_THAN = "greater_than"
    GREATER_THAN_OR_EQUAL = "greater_than_or_equal"
    LESS_THAN = "less_than"
    LESS_THAN_OR_EQUAL = "less_than_or_equal"
    IN = "in"
    NOT_IN = "not_in"
    BETWEEN = "between"
    EXISTS = "exists"


class RuleAction(str, Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    REFER = "REFER"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class FallbackAction(str, Enum):
    """Allowed outcomes when zero rules match an applicant. Never APPROVE or REJECT."""
    NO_MATCH = "NO_MATCH"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    REFER = "REFER"


PRIORITY_CONVENTION = {
    "order": "ascending",
    "rule": "Lower integer = higher precedence (e.g., priority 10 executes before priority 20).",
    "tie_breaker": "Equal-priority rules with contradictory actions trigger MANUAL_REVIEW conflict.",
}


EMPLOYMENT_TYPES = ("salaried", "self_employed", "business", "freelancer")


APPLICANT_FIELD_SPECS: dict[str, dict[str, Any]] = {
    "applicant_id": {
        "type": "string",
        "description": "Unique synthetic applicant identifier (e.g., APP-001)",
    },
    "employment_type": {
        "type": "enum",
        "allowed_values": list(EMPLOYMENT_TYPES),
        "description": "Applicant employment category",
    },
    "monthly_income": {
        "type": "number",
        "min": 0,
        "unit": "INR",
        "description": "Gross monthly income in INR",
    },
    "cibil_score": {
        "type": "integer",
        "min": 300,
        "max": 900,
        "description": "Synthetic credit bureau score (300-900)",
    },
    "monthly_emi": {
        "type": "number",
        "min": 0,
        "unit": "INR",
        "description": "Proposed or existing monthly EMI in INR",
    },
    "monthly_obligations": {
        "type": "number",
        "min": 0,
        "unit": "INR",
        "description": "Other recurring monthly debt obligations in INR",
    },
    "foir": {
        "type": "number",
        "min": 0,
        "max": 200,
        "unit": "percent",
        "description": "Fixed Obligation to Income Ratio as a percentage (0-100+)",
    },
    "requested_loan_amount": {
        "type": "number",
        "min": 0,
        "unit": "INR",
        "description": "Requested loan principal in INR",
    },
    "employment_months": {
        "type": "integer",
        "min": 0,
        "unit": "months",
        "description": "Tenure in current employment in months",
    },
}

NUMERIC_OPERATORS = {
    RuleOperator.EQUALS,
    RuleOperator.NOT_EQUALS,
    RuleOperator.GREATER_THAN,
    RuleOperator.GREATER_THAN_OR_EQUAL,
    RuleOperator.LESS_THAN,
    RuleOperator.LESS_THAN_OR_EQUAL,
    RuleOperator.IN,
    RuleOperator.NOT_IN,
    RuleOperator.BETWEEN,
    RuleOperator.EXISTS,
}

STRING_ENUM_OPERATORS = {
    RuleOperator.EQUALS,
    RuleOperator.NOT_EQUALS,
    RuleOperator.IN,
    RuleOperator.NOT_IN,
    RuleOperator.EXISTS,
}
