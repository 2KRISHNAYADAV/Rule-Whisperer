from typing import Any
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.domain import FallbackAction, LogicalOperator, RuleAction, RuleOperator
from app.models.policy import Policy, PolicyAuditLog, PolicyVersion
from app.schemas.policy import (
    ChangedApplicantOutcome,
    PolicyCompareResponse,
    PolicyCreate,
    PolicyDraftUpdate,
    PolicyResponse,
    PolicyVersionResponse,
    RuleDiffItem,
)
from app.schemas.rule import RuleCondition, RuleSchema
from app.schemas.validation import ValidationReport
from app.services.conflict_detector import validate_rules
from app.services.simulator import generate_synthetic_applicants, run_simulation


class PolicyServiceError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _actor_or_default(actor: str | None) -> str:
    return (actor or settings.default_user).strip() or settings.default_user


def _record_audit(db: Session, policy_id: str, action: str, actor: str, details: dict[str, Any] | None = None) -> None:
    log = PolicyAuditLog(
        policy_id=policy_id,
        action=action,
        actor=actor,
        details=details or {},
    )
    db.add(log)


def _to_rule_schemas(raw_rules: list[dict[str, Any]] | list[RuleSchema]) -> list[RuleSchema]:
    return [r if isinstance(r, RuleSchema) else RuleSchema.model_validate(r) for r in raw_rules]


def policy_to_response(policy: Policy) -> PolicyResponse:
    rules = _to_rule_schemas(policy.draft_rules or [])
    validation = ValidationReport.model_validate(policy.draft_validation) if policy.draft_validation else None
    return PolicyResponse(
        id=policy.id,
        name=policy.name,
        description=policy.description,
        domain=policy.domain,
        draft_instruction=policy.draft_instruction,
        draft_rules=rules,
        draft_validation=validation,
        is_draft_validated=policy.is_draft_validated,
        fallback_action=FallbackAction(policy.fallback_action or "NO_MATCH"),
        published_version=policy.published_version,
        created_by=policy.created_by,
        updated_by=policy.updated_by,
        created_at=policy.created_at,
        updated_at=policy.updated_at,
    )


def version_to_response(ver: PolicyVersion) -> PolicyVersionResponse:
    rules = _to_rule_schemas(ver.rules or [])
    validation = ValidationReport.model_validate(ver.validation_report) if ver.validation_report else None
    return PolicyVersionResponse(
        id=ver.id,
        policy_id=ver.policy_id,
        version_number=ver.version_number,
        status=ver.status,
        source_instruction=ver.source_instruction,
        rules=rules,
        validation_report=validation,
        fallback_action=FallbackAction(ver.fallback_action or "NO_MATCH"),
        change_summary=ver.change_summary,
        created_by=ver.created_by,
        created_at=ver.created_at,
    )


def create_policy(db: Session, payload: PolicyCreate) -> PolicyResponse:
    actor = _actor_or_default(payload.actor)
    rules_dicts = [r.model_dump(mode="json") for r in payload.rules]
    validation = validate_rules(payload.rules) if payload.rules else None

    policy = Policy(
        name=payload.name,
        description=payload.description,
        domain=payload.domain,
        draft_instruction=payload.source_instruction,
        draft_rules=rules_dicts,
        draft_validation=validation.model_dump(mode="json") if validation else None,
        is_draft_validated=bool(validation and validation.is_valid and len(payload.rules) > 0),
        fallback_action=payload.fallback_action.value,
        created_by=actor,
        updated_by=actor,
    )
    db.add(policy)
    db.flush()
    _record_audit(
        db,
        policy.id,
        "POLICY_CREATED",
        actor,
        {"name": policy.name, "rule_count": len(rules_dicts)},
    )
    db.commit()
    db.refresh(policy)
    return policy_to_response(policy)


def list_policies(db: Session, limit: int = 50, offset: int = 0) -> list[PolicyResponse]:
    rows = (
        db.query(Policy)
        .order_by(Policy.updated_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [policy_to_response(p) for p in rows]


def get_policy_or_404(db: Session, policy_id: str) -> Policy:
    policy = db.query(Policy).filter(Policy.id == policy_id).first()
    if not policy:
        raise PolicyServiceError(f"Policy '{policy_id}' not found", status_code=404)
    return policy


def _substantive_rule_signature(r_dict: dict[str, Any]) -> dict[str, Any]:
    meta = r_dict.get("metadata") or {}
    return {
        "rule_id": r_dict.get("rule_id"),
        "rule_name": r_dict.get("rule_name"),
        "description": r_dict.get("description"),
        "condition_explanation": r_dict.get("condition_explanation", ""),
        "priority": r_dict.get("priority"),
        "conditions": r_dict.get("conditions"),
        "logical_operator": r_dict.get("logical_operator"),
        "action": r_dict.get("action"),
        "enabled": r_dict.get("enabled"),
        "provenance": meta.get("provenance") if isinstance(meta, dict) else None,
    }


def update_draft(
    db: Session,
    policy_id: str,
    payload: PolicyDraftUpdate,
    allow_approval_update: bool = False,
) -> PolicyResponse:
    policy = get_policy_or_404(db, policy_id)
    actor = _actor_or_default(payload.actor)

    if payload.name is not None:
        policy.name = payload.name
    if payload.description is not None:
        policy.description = payload.description
    if payload.source_instruction is not None:
        policy.draft_instruction = payload.source_instruction
    if payload.fallback_action is not None:
        policy.fallback_action = payload.fallback_action.value
    if payload.rules is not None:
        existing_by_id = {
            r.get("rule_id"): r
            for r in (policy.draft_rules or [])
            if isinstance(r, dict) and r.get("rule_id")
        }
        cleaned_rules = []
        for r in payload.rules:
            r_dict = r.model_dump(mode="json")
            meta = r_dict.get("metadata") if isinstance(r_dict.get("metadata"), dict) else {}
            meta.pop("incomplete_translation", None)

            if not allow_approval_update:
                prev = existing_by_id.get(r_dict.get("rule_id"))
                prev_meta = (prev.get("metadata") or {}) if isinstance(prev, dict) else {}
                prev_status = prev_meta.get("approval_status")
                incoming_status = meta.get("approval_status")

                if prev_status == "approved":
                    if _substantive_rule_signature(r_dict) == _substantive_rule_signature(prev):
                        # Unchanged approved rule: preserve existing approval metadata
                        meta["approval_status"] = "approved"
                        if "approved_by" in prev_meta:
                            meta["approved_by"] = prev_meta["approved_by"]
                        if "approved_at" in prev_meta:
                            meta["approved_at"] = prev_meta["approved_at"]
                    else:
                        # Edited after approval: invalidate prior approval & disable execution
                        meta["approval_status"] = "pending_review"
                        meta.pop("approved_by", None)
                        meta.pop("approved_at", None)
                        meta["approval_invalidated_reason"] = (
                            "Rule modified after approval; fresh manual approval required."
                        )
                        r_dict["enabled"] = False
                elif incoming_status == "approved":
                    # Prevent bypassing /approve-rules via PUT /api/policies/{id}
                    meta["approval_status"] = "pending_review"
                    meta.pop("approved_by", None)
                    meta.pop("approved_at", None)
                    r_dict["enabled"] = False

            r_dict["metadata"] = meta
            cleaned_rules.append(r_dict)
        policy.draft_rules = cleaned_rules
        # Editing rules invalidates prior validation until re-validated
        policy.is_draft_validated = False
        policy.draft_validation = None

    policy.updated_by = actor
    _record_audit(
        db,
        policy.id,
        "DRAFT_UPDATED",
        actor,
        {"rule_count": len(policy.draft_rules or [])},
    )
    db.commit()
    db.refresh(policy)
    return policy_to_response(policy)


def validate_policy_draft(db: Session, policy_id: str, actor: str | None = None) -> ValidationReport:
    policy = get_policy_or_404(db, policy_id)
    actor_name = _actor_or_default(actor)
    rules = _to_rule_schemas(policy.draft_rules or [])
    report = validate_rules(rules)

    policy.draft_validation = report.model_dump(mode="json")
    policy.is_draft_validated = report.is_valid and len(rules) > 0
    policy.updated_by = actor_name

    _record_audit(
        db,
        policy.id,
        "DRAFT_VALIDATED",
        actor_name,
        {
            "is_valid": report.is_valid,
            "error_count": report.error_count,
            "warning_count": report.warning_count,
        },
    )
    db.commit()
    return report


def publish_policy(
    db: Session,
    policy_id: str,
    change_summary: str = "Published validated draft",
    actor: str | None = None,
) -> PolicyVersionResponse:
    policy = get_policy_or_404(db, policy_id)
    actor_name = _actor_or_default(actor)
    rules = _to_rule_schemas(policy.draft_rules or [])

    if not rules:
        raise PolicyServiceError("Cannot publish an empty policy with no rules.", status_code=400)

    report = validate_rules(rules)
    policy.draft_validation = report.model_dump(mode="json")
    policy.is_draft_validated = report.is_valid

    if not report.is_valid:
        db.commit()
        raise PolicyServiceError(
            f"Cannot publish unvalidated policy: {report.error_count} validation error(s) found.",
            status_code=400,
        )

    latest = (
        db.query(PolicyVersion)
        .filter(PolicyVersion.policy_id == policy.id)
        .order_by(PolicyVersion.version_number.desc())
        .first()
    )
    next_version = (latest.version_number + 1) if latest else 1

    version = PolicyVersion(
        policy_id=policy.id,
        version_number=next_version,
        status="published",
        source_instruction=policy.draft_instruction,
        rules=[r.model_dump(mode="json") for r in rules],
        validation_report=report.model_dump(mode="json"),
        fallback_action=policy.fallback_action or FallbackAction.NO_MATCH.value,
        change_summary=change_summary,
        created_by=actor_name,
    )
    db.add(version)

    policy.published_version = next_version
    policy.updated_by = actor_name
    _record_audit(
        db,
        policy.id,
        "VERSION_PUBLISHED",
        actor_name,
        {"version_number": next_version, "change_summary": change_summary},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise PolicyServiceError(
            f"Version {next_version} already exists for policy '{policy.id}'.",
            status_code=409,
        ) from exc
    db.refresh(version)
    return version_to_response(version)


def list_versions(db: Session, policy_id: str, limit: int = 50, offset: int = 0) -> list[PolicyVersionResponse]:
    get_policy_or_404(db, policy_id)
    rows = (
        db.query(PolicyVersion)
        .filter(PolicyVersion.policy_id == policy_id)
        .order_by(PolicyVersion.version_number.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [version_to_response(v) for v in rows]


def get_version_rules_and_fallback(
    db: Session, policy_id: str, version_number: int | None = None
) -> tuple[list[RuleSchema], FallbackAction]:
    policy = get_policy_or_404(db, policy_id)
    if version_number is None:
        return (
            _to_rule_schemas(policy.draft_rules or []),
            FallbackAction(policy.fallback_action or "NO_MATCH"),
        )
    ver = (
        db.query(PolicyVersion)
        .filter(PolicyVersion.policy_id == policy_id, PolicyVersion.version_number == version_number)
        .first()
    )
    if not ver:
        raise PolicyServiceError(f"Version {version_number} not found for policy '{policy_id}'", status_code=404)
    return (
        _to_rule_schemas(ver.rules or []),
        FallbackAction(ver.fallback_action or "NO_MATCH"),
    )


def get_version_rules(db: Session, policy_id: str, version_number: int | None = None) -> list[RuleSchema]:
    rules, _ = get_version_rules_and_fallback(db, policy_id, version_number)
    return rules


def restore_version_as_draft(
    db: Session,
    policy_id: str,
    version_number: int,
    actor: str | None = None,
) -> PolicyResponse:
    policy = get_policy_or_404(db, policy_id)
    actor_name = _actor_or_default(actor)
    ver = (
        db.query(PolicyVersion)
        .filter(PolicyVersion.policy_id == policy_id, PolicyVersion.version_number == version_number)
        .first()
    )
    if not ver:
        raise PolicyServiceError(f"Version {version_number} not found", status_code=404)

    rules = _to_rule_schemas(ver.rules or [])
    report = validate_rules(rules)

    policy.draft_instruction = ver.source_instruction
    policy.draft_rules = [r.model_dump(mode="json") for r in rules]
    policy.draft_validation = report.model_dump(mode="json")
    policy.is_draft_validated = report.is_valid and len(rules) > 0
    policy.fallback_action = ver.fallback_action or FallbackAction.NO_MATCH.value
    policy.updated_by = actor_name

    _record_audit(
        db,
        policy.id,
        "VERSION_RESTORED_TO_DRAFT",
        actor_name,
        {"restored_from_version": version_number},
    )
    db.commit()
    db.refresh(policy)
    return policy_to_response(policy)


def compare_versions(
    db: Session,
    policy_id: str,
    from_version: int,
    to_version: int,
    run_sim: bool = True,
    seed: int = 42,
    count: int = 1000,
) -> PolicyCompareResponse:
    rules_a, fb_a = get_version_rules_and_fallback(db, policy_id, from_version)
    rules_b, fb_b = get_version_rules_and_fallback(db, policy_id, to_version)

    map_a = {r.rule_id: r for r in rules_a}
    map_b = {r.rule_id: r for r in rules_b}
    all_ids = sorted(set(map_a.keys()) | set(map_b.keys()))

    diffs: list[RuleDiffItem] = []
    for rid in all_ids:
        ra = map_a.get(rid)
        rb = map_b.get(rid)
        if ra is None and rb is not None:
            diffs.append(RuleDiffItem(rule_id=rid, change_type="added", after=rb))
        elif ra is not None and rb is None:
            diffs.append(RuleDiffItem(rule_id=rid, change_type="removed", before=ra))
        elif ra is not None and rb is not None:
            da = ra.model_dump(mode="json")
            db_dict = rb.model_dump(mode="json")
            changed = [k for k in da.keys() if da[k] != db_dict[k]]
            diffs.append(
                RuleDiffItem(
                    rule_id=rid,
                    change_type="modified" if changed else "unchanged",
                    before=ra,
                    after=rb,
                    changed_fields=changed,
                )
            )

    simulation_delta = None
    changed_applicants: list[ChangedApplicantOutcome] = []
    if run_sim:
        shared_dataset = generate_synthetic_applicants(count=count, seed=seed)
        sim_a = run_simulation(
            rules_a,
            count=count,
            seed=seed,
            policy_id=policy_id,
            version_number=from_version,
            fallback_action=fb_a,
            applicants=shared_dataset,
        )
        sim_b = run_simulation(
            rules_b,
            count=count,
            seed=seed,
            policy_id=policy_id,
            version_number=to_version,
            fallback_action=fb_b,
            applicants=shared_dataset,
        )

        outcome_shifts = 0
        for res_a, res_b in zip(sim_a.results, sim_b.results):
            if res_a.final_outcome != res_b.final_outcome:
                outcome_shifts += 1
                if len(changed_applicants) < 200:
                    app = res_a.applicant
                    changed_applicants.append(
                        ChangedApplicantOutcome(
                            applicant_id=app.applicant_id,
                            employment_type=app.employment_type,
                            monthly_income=app.monthly_income,
                            cibil_score=app.cibil_score,
                            foir=app.foir,
                            from_outcome=res_a.final_outcome,
                            to_outcome=res_b.final_outcome,
                            from_rule_id=res_a.winning_rule_id,
                            to_rule_id=res_b.winning_rule_id,
                        )
                    )

        simulation_delta = {
            "seed": seed,
            "count": count,
            "from_summary": sim_a.summary.model_dump(),
            "to_summary": sim_b.summary.model_dump(),
            "outcome_shifts": outcome_shifts,
        }

    return PolicyCompareResponse(
        policy_id=policy_id,
        from_version=from_version,
        to_version=to_version,
        diffs=diffs,
        simulation_delta=simulation_delta,
        changed_applicants=changed_applicants,
    )


def list_audit_logs(db: Session, policy_id: str, limit: int = 50, offset: int = 0) -> list[PolicyAuditLog]:
    get_policy_or_404(db, policy_id)
    return (
        db.query(PolicyAuditLog)
        .filter(PolicyAuditLog.policy_id == policy_id)
        .order_by(PolicyAuditLog.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def seed_demo_policy_if_empty(db: Session) -> None:
    """Seed one realistic loan-approval demonstration policy if database has no policies."""
    if db.query(Policy).count() > 0:
        return

    demo_instruction = (
        "Approve salaried applicants with CIBIL above 750. "
        "Refer applications if FOIR exceeds 50%. "
        "Reject applicants whose monthly income is below ₹20,000."
    )
    demo_rules = [
        RuleSchema(
            rule_id="RULE-001",
            rule_name="Minimum Monthly Income Gate",
            description="Reject applicants whose monthly income is below INR 20,000.",
            priority=10,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.REJECT,
            enabled=True,
            conditions=[
                RuleCondition(field="monthly_income", operator=RuleOperator.LESS_THAN, value=20000),
            ],
            metadata={"source_instruction": demo_instruction, "seeded": True},
        ),
        RuleSchema(
            rule_id="RULE-002",
            rule_name="High FOIR Referral",
            description="Refer applications for manual underwriting if FOIR exceeds 50%.",
            priority=20,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.REFER,
            enabled=True,
            conditions=[
                RuleCondition(field="foir", operator=RuleOperator.GREATER_THAN, value=50),
            ],
            metadata={"source_instruction": demo_instruction, "seeded": True},
        ),
        RuleSchema(
            rule_id="RULE-003",
            rule_name="Prime Salaried Auto-Approval",
            description="Approve salaried applicants with CIBIL score above 750.",
            priority=30,
            logical_operator=LogicalOperator.AND,
            action=RuleAction.APPROVE,
            enabled=True,
            conditions=[
                RuleCondition(field="employment_type", operator=RuleOperator.EQUALS, value="salaried"),
                RuleCondition(field="cibil_score", operator=RuleOperator.GREATER_THAN, value=750),
            ],
            metadata={"source_instruction": demo_instruction, "seeded": True},
        ),
    ]

    created = create_policy(
        db,
        PolicyCreate(
            name="Personal Loan Underwriting (Demo)",
            description="Configurable demonstration policy for synthetic loan approval simulation.",
            domain="loan_approval",
            source_instruction=demo_instruction,
            rules=demo_rules,
            actor="system@rulewhisperer.local",
        ),
    )
    publish_policy(
        db,
        created.id,
        change_summary="Initial demonstration policy v1",
        actor="system@rulewhisperer.local",
    )
