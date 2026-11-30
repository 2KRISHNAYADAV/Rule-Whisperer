from enum import Enum
from pydantic import BaseModel, Field


class FindingSeverity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class FindingCategory(str, Enum):
    DEFINITE_CONFLICT = "definite_conflict"
    POSSIBLE_OVERLAP = "possible_overlap"
    DUPLICATE_RULE = "duplicate_rule"
    MISSING_CONDITION = "missing_condition"
    INVALID_FIELD = "invalid_field"
    INVALID_OPERATOR = "invalid_operator"
    INVALID_VALUE = "invalid_value"
    UNREACHABLE_RULE = "unreachable_rule"
    DISABLED_RULE = "disabled_rule"
    PRIORITY_CONFLICT = "priority_conflict"
    INCOMPLETE_AI_TRANSLATION = "incomplete_ai_translation"
    UNAPPROVED_RAG_RULE = "unapproved_rag_rule"


class ValidationFinding(BaseModel):
    severity: FindingSeverity
    category: FindingCategory
    affected_rule_ids: list[str] = Field(default_factory=list)
    explanation: str
    suggested_correction: str


class ValidationReport(BaseModel):
    is_valid: bool = Field(..., description="True when there are zero error-severity findings")
    error_count: int = 0
    warning_count: int = 0
    info_count: int = 0
    definite_conflicts: list[ValidationFinding] = Field(default_factory=list)
    possible_overlaps: list[ValidationFinding] = Field(default_factory=list)
    findings: list[ValidationFinding] = Field(default_factory=list)
    ai_summary: str | None = None
