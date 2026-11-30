from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, Field

from app.core.domain import FallbackAction
from app.schemas.rule import RuleSchema
from app.schemas.validation import ValidationReport


class PolicyCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="")
    domain: str = Field(default="loan_approval")
    source_instruction: str = Field(default="")
    rules: list[RuleSchema] = Field(default_factory=list)
    fallback_action: FallbackAction = Field(default=FallbackAction.NO_MATCH)
    actor: Optional[str] = None


class PolicyDraftUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    description: Optional[str] = None
    source_instruction: Optional[str] = None
    rules: Optional[list[RuleSchema]] = None
    fallback_action: Optional[FallbackAction] = None
    actor: Optional[str] = None


class PolicyPublishRequest(BaseModel):
    change_summary: str = Field(default="Published validated draft")
    actor: Optional[str] = None


class PolicyRestoreRequest(BaseModel):
    version_number: int = Field(..., ge=1)
    actor: Optional[str] = None


class PolicyCompareRequest(BaseModel):
    from_version: int = Field(..., ge=1)
    to_version: int = Field(..., ge=1)
    run_simulation: bool = True
    seed: int = 42
    count: int = Field(default=1000, ge=1, le=5000)


class PolicyVersionResponse(BaseModel):
    id: str
    policy_id: str
    version_number: int
    status: str
    source_instruction: str
    rules: list[RuleSchema]
    validation_report: Optional[ValidationReport] = None
    fallback_action: FallbackAction = FallbackAction.NO_MATCH
    change_summary: str
    created_by: str
    created_at: datetime


class AuditLogResponse(BaseModel):
    id: str
    policy_id: str
    action: str
    actor: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class PolicyResponse(BaseModel):
    id: str
    name: str
    description: str
    domain: str
    draft_instruction: str
    draft_rules: list[RuleSchema]
    draft_validation: Optional[ValidationReport] = None
    is_draft_validated: bool
    fallback_action: FallbackAction = FallbackAction.NO_MATCH
    published_version: Optional[int] = None
    created_by: str
    updated_by: str
    created_at: datetime
    updated_at: datetime


class RuleDiffItem(BaseModel):
    rule_id: str
    change_type: str  # added, removed, modified, unchanged
    before: Optional[RuleSchema] = None
    after: Optional[RuleSchema] = None
    changed_fields: list[str] = Field(default_factory=list)


class ChangedApplicantOutcome(BaseModel):
    applicant_id: str
    employment_type: str
    monthly_income: float
    cibil_score: int
    foir: float
    from_outcome: str
    to_outcome: str
    from_rule_id: Optional[str] = None
    to_rule_id: Optional[str] = None


class PolicyCompareResponse(BaseModel):
    policy_id: str
    from_version: int
    to_version: int
    diffs: list[RuleDiffItem]
    simulation_delta: Optional[dict[str, Any]] = None
    changed_applicants: list[ChangedApplicantOutcome] = Field(default_factory=list)
