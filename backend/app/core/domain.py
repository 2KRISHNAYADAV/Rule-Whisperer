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

# RBI Directions (Lending Against Gold and Silver Collateral), Paragraph 6(iv):
# "Eligible Collateral" means the collateral of jewellery, ornaments or coins made of gold or silver.
ELIGIBLE_GOLD_SILVER_COLLATERAL_TYPES = (
    "gold_jewellery",
    "gold_ornaments",
    "gold_coins",
    "silver_jewellery",
    "silver_ornaments",
    "silver_coins",
)

# RBI Directions, Paragraphs 6(x) and 12(ii):
# Lending against primary gold/silver or financial assets backed by primary gold/silver is prohibited.
PROHIBITED_COLLATERAL_TYPES = (
    "primary_gold",
    "primary_silver",
    "primary_gold_bullion",
    "primary_silver_bullion",
    "gold_etf",
    "gold_mutual_fund",
)
EXCLUDED_PRIMARY_COLLATERAL_TYPES = PROHIBITED_COLLATERAL_TYPES

COLLATERAL_VERIFICATION_STATUSES = ("unverified", "verified", "rejected")
OWNERSHIP_VERIFICATION_STATUSES = ("unverified", "verified", "doubtful")
COLLATERAL_CLASSIFICATIONS = ("eligible", "prohibited", "unsupported", "missing")


def classify_collateral_type(collateral_type: str | None) -> str:
    """
    Classify collateral strictly per RBI (Lending Against Gold and Silver Collateral) Directions, 2025:
    - 'eligible': Paragraph 6(iv) gold/silver jewellery, ornaments, or coins.
    - 'prohibited': Paragraphs 6(x) & 12(ii) primary gold/silver or gold/silver-backed financial assets.
    - 'unsupported': Other asset types not covered by the Gold & Silver Collateral Directions.
    - 'missing': No collateral type provided.
    """
    if collateral_type is None or not str(collateral_type).strip():
        return "missing"
    normalized = str(collateral_type).strip().lower()
    if normalized in ELIGIBLE_GOLD_SILVER_COLLATERAL_TYPES:
        return "eligible"
    if normalized in PROHIBITED_COLLATERAL_TYPES:
        return "prohibited"
    return "unsupported"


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
    "collateral_value": {
        "type": "number",
        "min": 0,
        "unit": "INR",
        "description": "Appraised intrinsic value of eligible collateral in INR",
    },
    "ltv_ratio": {
        "type": "number",
        "min": 0,
        "max": 500,
        "unit": "percent",
        "description": "Server-calculated Loan-to-Value ratio as a percentage ((requested_loan_amount / collateral_value) * 100)",
    },
    "loan_purpose": {
        "type": "string",
        "description": "Loan purpose category (e.g., consumption, business, working_capital)",
    },
    "collateral_type": {
        "type": "string",
        "description": "Collateral category (e.g., gold_ornaments, silver_ornaments, primary_gold_bullion, unsecured)",
    },
    "collateral_eligible": {
        "type": "boolean",
        "description": "Server-derived collateral eligibility after independent assaying and RBI Paragraph 6(iv)/12(ii) check",
    },
    "collateral_verification_status": {
        "type": "enum",
        "allowed_values": list(COLLATERAL_VERIFICATION_STATUSES),
        "description": "Independent collateral verification status (unverified, verified, rejected)",
    },
    "collateral_verification_source": {
        "type": "string",
        "description": "Provenance of collateral verification (e.g., branch_assay_certificate, applicant_declared)",
    },
    "collateral_verified_by": {
        "type": "string",
        "description": "Identifier of the branch assayer or valuer who verified the collateral",
    },
    "collateral_assay_certificate_id": {
        "type": "string",
        "description": "Paragraph 27 assay certificate / e-certificate identifier",
    },
    "collateral_classification": {
        "type": "enum",
        "allowed_values": list(COLLATERAL_CLASSIFICATIONS),
        "description": "Classification of collateral under RBI Gold & Silver Directions (eligible, prohibited, unsupported, missing)",
    },
    "collateral_verified_at": {
        "type": "string",
        "description": "ISO timestamp of independent collateral verification",
    },
    "ownership_declared": {
        "type": "boolean",
        "description": "Whether the borrower declared ownership of the collateral (Paragraph 13)",
    },
    "ownership_verification_status": {
        "type": "enum",
        "allowed_values": list(OWNERSHIP_VERIFICATION_STATUSES),
        "description": "Independent ownership verification status (unverified, verified, doubtful)",
    },
    "ownership_verified_by": {
        "type": "string",
        "description": "Authorized officer/process identifier that verified collateral ownership",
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
