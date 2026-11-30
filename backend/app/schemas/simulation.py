from datetime import datetime
import math
from typing import Any, Optional
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.core.domain import (
    COLLATERAL_VERIFICATION_STATUSES,
    OWNERSHIP_VERIFICATION_STATUSES,
    FallbackAction,
    RuleAction,
    classify_collateral_type,
)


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
    collateral_value: Optional[float] = Field(default=None, ge=0)
    ltv_ratio: Optional[float] = Field(default=None, ge=0)
    loan_purpose: Optional[str] = None
    collateral_type: Optional[str] = None
    collateral_eligible: Optional[bool] = None
    collateral_verification_status: Optional[str] = None
    collateral_verification_source: Optional[str] = None
    collateral_verified_by: Optional[str] = None
    collateral_verified_at: Optional[str] = None
    collateral_assay_certificate_id: Optional[str] = None
    collateral_classification: Optional[str] = None
    ownership_declared: Optional[bool] = None
    ownership_verification_status: Optional[str] = None
    ownership_verified_by: Optional[str] = None
    is_synthetic: bool = True

    @model_validator(mode="after")
    def _validate_financials_and_compute_ltv(self) -> "ApplicantRecord":
        numeric_fields = (
            "monthly_income",
            "monthly_emi",
            "monthly_obligations",
            "foir",
            "requested_loan_amount",
            "collateral_value",
            "ltv_ratio",
        )
        for fname in numeric_fields:
            val = getattr(self, fname)
            if val is not None and not math.isfinite(val):
                raise ValueError(f"Field '{fname}' must be a finite number.")

        if self.collateral_type is not None:
            self.collateral_type = self.collateral_type.strip().lower()

        if self.collateral_verification_status is not None:
            self.collateral_verification_status = self.collateral_verification_status.strip().lower()
            if self.collateral_verification_status not in COLLATERAL_VERIFICATION_STATUSES:
                raise ValueError(
                    f"collateral_verification_status must be one of {COLLATERAL_VERIFICATION_STATUSES}."
                )

        if self.ownership_verification_status is not None:
            self.ownership_verification_status = self.ownership_verification_status.strip().lower()
            if self.ownership_verification_status not in OWNERSHIP_VERIFICATION_STATUSES:
                raise ValueError(
                    f"ownership_verification_status must be one of {OWNERSHIP_VERIFICATION_STATUSES}."
                )

        # Classify collateral per RBI Gold & Silver Directions:
        # 'eligible' (Para 6(iv)), 'prohibited' (Para 6(x) & 12(ii)), 'unsupported', or 'missing'.
        classification = classify_collateral_type(self.collateral_type)
        self.collateral_classification = classification

        has_provenance = bool(
            self.collateral_verification_status == "verified"
            and self.collateral_verified_by
            and self.collateral_verified_by.strip()
            and self.collateral_verification_source
            and self.collateral_verification_source.strip().lower() != "applicant_declared"
            and self.collateral_value is not None
            and self.collateral_value > 0
            and self.ownership_declared is True
            and self.ownership_verification_status == "verified"
            and self.ownership_verified_by
            and self.ownership_verified_by.strip()
        )

        if classification == "prohibited":
            self.collateral_eligible = False
            self.collateral_verification_status = "rejected"
        elif classification == "unsupported":
            # Unsupported types (e.g., real estate, vehicle) are NOT labeled prohibited by Gold/Silver PDF,
            # but cannot be treated as verified eligible collateral for Clause 19.
            self.collateral_eligible = False
            self.collateral_verification_status = "unverified"
        elif classification == "eligible" and has_provenance:
            if self.collateral_eligible is not False:
                self.collateral_eligible = True
        else:
            # Never treat applicant-declared collateral_eligible=True or ownership_verification_status='verified'
            # as verified without full server provenance.
            if self.ownership_verification_status == "verified" and not has_provenance:
                self.ownership_verification_status = "unverified"
            if self.collateral_eligible is True:
                self.collateral_eligible = False
                self.collateral_verification_status = "unverified"
                if not self.collateral_verification_source:
                    self.collateral_verification_source = "applicant_declared"
            elif (
                self.collateral_value is not None
                or self.collateral_type is not None
                or self.collateral_verification_status is not None
            ):
                self.collateral_eligible = False
                if self.collateral_verification_status is None or self.collateral_verification_status == "verified":
                    self.collateral_verification_status = "unverified"
                if not self.collateral_verification_source:
                    self.collateral_verification_source = "applicant_declared"
                if self.ownership_verification_status is None:
                    self.ownership_verification_status = "unverified"

        if self.collateral_value is None:
            if self.ltv_ratio is not None:
                raise ValueError("ltv_ratio cannot be supplied without collateral_value.")
            return self

        if self.collateral_value == 0:
            if self.ltv_ratio is not None:
                raise ValueError("ltv_ratio cannot be supplied when collateral_value is 0.")
            return self

        computed_ltv = round((self.requested_loan_amount / self.collateral_value) * 100.0, 2)
        if self.ltv_ratio is not None and abs(self.ltv_ratio - computed_ltv) > 0.05:
            raise ValueError(
                f"Supplied ltv_ratio ({self.ltv_ratio}%) disagrees with server-calculated LTV ({computed_ltv}%)."
            )
        self.ltv_ratio = computed_ltv
        return self


def resolve_applicant_with_collateral_trust(
    applicant: ApplicantRecord,
    db: Optional[Session] = None,
    collateral_verification_id: Optional[str] = None,
) -> ApplicantRecord:
    """
    Fail-closed collateral & ownership trust boundary for decision endpoints:
    1. Always strips client-submitted verification/eligibility/ownership-verification claims from `applicant`.
    2. Never lets applicant-declared ownership_declared=True satisfy ownership verification.
    3. Uses authoritative server-side CollateralVerificationRecord.appraised_value for LTV when valid,
       and fails closed if applicant submits a conflicting collateral_value or if ownership is unverified/doubtful.
    """
    from app.models.collateral import CollateralVerificationAudit, CollateralVerificationRecord

    data = applicant.model_dump()
    has_collateral_input = (
        data.get("collateral_value") is not None or data.get("collateral_type") is not None
    )
    data["collateral_eligible"] = False if has_collateral_input else None
    data["collateral_verification_status"] = "unverified" if has_collateral_input else None
    data["collateral_verification_source"] = "applicant_declared" if has_collateral_input else None
    data["collateral_verified_by"] = None
    data["collateral_verified_at"] = None
    data["collateral_assay_certificate_id"] = None
    data["ownership_verification_status"] = "unverified" if (has_collateral_input or data.get("ownership_declared") is not None) else None
    data["ownership_verified_by"] = None

    if collateral_verification_id and db is not None:
        record = (
            db.query(CollateralVerificationRecord)
            .filter(CollateralVerificationRecord.id == collateral_verification_id)
            .first()
        )
        if record is not None:
            classification = classify_collateral_type(record.collateral_type)
            ownership_ok = bool(
                record.ownership_declared is True
                and record.ownership_verification_status == "verified"
                and record.ownership_verified_by
                and record.ownership_verified_by.strip()
            )
            # Detect post-verification appraised value tampering/mismatch
            if (
                applicant.collateral_value is not None
                and abs(applicant.collateral_value - record.appraised_value) > 0.01
            ):
                db.add(
                    CollateralVerificationAudit(
                        verification_id=record.id,
                        action="VALUE_MISMATCH_DETECTED",
                        actor=applicant.applicant_id,
                        reason=(
                            f"Request collateral_value ({applicant.collateral_value}) differs from "
                            f"authoritative appraised_value ({record.appraised_value}); failing closed."
                        ),
                        details={
                            "requested_value": applicant.collateral_value,
                            "verified_appraised_value": record.appraised_value,
                        },
                    )
                )
                db.commit()
            elif not ownership_ok:
                status_out = "doubtful" if record.ownership_verification_status == "doubtful" else "unverified"
                db.add(
                    CollateralVerificationAudit(
                        verification_id=record.id,
                        action="OWNERSHIP_UNVERIFIED_OR_DOUBTFUL",
                        actor=applicant.applicant_id,
                        reason=(
                            f"Collateral ownership is not independently verified "
                            f"(ownership_declared={record.ownership_declared}, "
                            f"ownership_verification_status={record.ownership_verification_status}); failing closed."
                        ),
                        details={
                            "ownership_declared": record.ownership_declared,
                            "ownership_verification_status": record.ownership_verification_status,
                        },
                    )
                )
                db.commit()
                data["collateral_type"] = record.collateral_type.strip().lower()
                data["collateral_verification_status"] = "unverified"
                data["ownership_declared"] = record.ownership_declared
                data["ownership_verification_status"] = status_out
                data["collateral_eligible"] = False
            elif (
                record.applicant_id == applicant.applicant_id
                and record.verification_status == "verified"
                and record.appraised_value > 0
                and classification == "eligible"
                and record.verified_by.strip()
                and record.verification_source.strip().lower() != "applicant_declared"
            ):
                data["collateral_type"] = record.collateral_type.strip().lower()
                data["collateral_value"] = record.appraised_value
                data["ltv_ratio"] = None
                data["collateral_verification_status"] = "verified"
                data["collateral_verification_source"] = record.verification_source.strip()
                data["collateral_verified_by"] = record.verified_by.strip()
                data["collateral_verified_at"] = record.verified_at.isoformat() if record.verified_at else None
                data["collateral_assay_certificate_id"] = record.assay_certificate_id
                data["ownership_declared"] = True
                data["ownership_verification_status"] = "verified"
                data["ownership_verified_by"] = record.ownership_verified_by.strip()
                data["collateral_eligible"] = True
            else:
                data["collateral_type"] = record.collateral_type.strip().lower()
                data["collateral_verification_status"] = (
                    "rejected" if classification == "prohibited" else "unverified"
                )
                data["collateral_eligible"] = False

    return ApplicantRecord(**data)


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
    collateral_verification_id: Optional[str] = None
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
    evidence_references: list[dict[str, Any]] = Field(default_factory=list)
    summary: str
    evaluated_rules: list[RuleEvaluationResult] = Field(default_factory=list)


class DecisionRecordResponse(BaseModel):
    id: str
    policy_id: str
    policy_version: Optional[int] = None
    applicant_id: str
    sanitized_input: dict[str, Any]
    executed_rule_ids: list[str]
    matched_rule_ids: list[str]
    winning_rule_id: Optional[str] = None
    final_outcome: str
    manual_review_required: bool
    rules_manually_approved: bool
    evidence_references: list[dict[str, Any]] = Field(default_factory=list)
    reason: str
    executed_by: str
    created_at: datetime
