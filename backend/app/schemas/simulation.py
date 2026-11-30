from typing import Any, Optional
from pydantic import BaseModel, Field

from app.core.domain import FallbackAction, RuleAction


class ApplicantRecord(BaseModel):
    applicant_id: str
    employment_type: str
    monthly_income: float = Field(..., ge=0)
    cibil_score: int = Field(..., ge=300, le=900)
    monthly_emi: float = Field(..., ge=0)
    monthly_obligations: float = Field(..., ge=0)
    foir: float = Field(..., ge=0)
    requested_loan_amount: float = Field(..., ge=0)
    employment_months: int = Field(..., ge=0)
    is_synthetic: bool = True


class EvaluatedConditionResult(BaseModel):
    field: str
    operator: str
    expected_value: Any
    actual_value: Any
    matched: bool
    reason: str


class RuleEvaluationResult(BaseModel):
    rule_id: str
    rule_name: str
    priority: int
    action: RuleAction
    enabled: bool
    matched: bool
    logical_operator: str
    condition_results: list[EvaluatedConditionResult] = Field(default_factory=list)


class ApplicantDecisionResult(BaseModel):
    applicant: ApplicantRecord
    final_outcome: str  # APPROVE, REJECT, REFER, MANUAL_REVIEW, NO_MATCH
    matched_rule_ids: list[str] = Field(default_factory=list)
    winning_rule_id: Optional[str] = None
    winning_rule_name: Optional[str] = None
    unmatched_rule_ids: list[str] = Field(default_factory=list)
    conflict_detected: bool = False
    conflicting_actions: list[str] = Field(default_factory=list)
    is_unmatched: bool = False
    manual_review_required: bool = False
    reason: str
    evaluated_rules: list[RuleEvaluationResult] = Field(default_factory=list)


class SimulationRequest(BaseModel):
    count: int = Field(default=1000, ge=1, le=5000)
    seed: int = Field(default=42)
    version_number: Optional[int] = None
    fallback_action: Optional[FallbackAction] = None


class SimulationSummary(BaseModel):
    total_applicants: int
    approved_count: int
    rejected_count: int
    referred_count: int
    manual_review_count: int
    no_match_count: int
    conflict_count: int
    seed: int
    is_synthetic: bool = True
    disclaimer: str = (
        "All records are explicitly synthetic for demonstration and policy testing only. "
        "Results do not represent real-world lending or credit-scoring performance."
    )


class SimulationResponse(BaseModel):
    policy_id: str
    version_number: Optional[int] = None
    summary: SimulationSummary
    results: list[ApplicantDecisionResult]


class ExplainDecisionRequest(BaseModel):
    policy_id: str
    applicant: Optional[ApplicantRecord] = None
    applicant_id: Optional[str] = None
    seed: int = 42
    count: int = 1000
    version_number: Optional[int] = None
    fallback_action: Optional[FallbackAction] = None


class DecisionExplanationResponse(BaseModel):
    applicant: ApplicantRecord
    final_outcome: str
    is_unmatched: bool = False
    manual_review_required: bool
    winning_rule_id: Optional[str] = None
    winning_rule_name: Optional[str] = None
    matched_conditions: list[str] = Field(default_factory=list)
    failed_conditions: list[str] = Field(default_factory=list)
    conflict_detected: bool = False
    explanation_lines: list[str] = Field(default_factory=list)
    summary: str
    evaluated_rules: list[RuleEvaluationResult] = Field(default_factory=list)
