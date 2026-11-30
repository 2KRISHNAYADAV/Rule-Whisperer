from typing import Any

from app.core.domain import (
    APPLICANT_FIELD_SPECS,
    FallbackAction,
    LogicalOperator,
    RuleAction,
    RuleOperator,
)
from app.schemas.rule import RuleCondition, RuleSchema
from app.schemas.simulation import (
    ApplicantDecisionResult,
    ApplicantRecord,
    EvaluatedConditionResult,
    RuleEvaluationResult,
)


def _coerce_numeric(val: Any) -> float:
    if isinstance(val, bool):
        raise ValueError("Boolean is not a valid numeric value")
    return float(val)


def evaluate_condition(condition: RuleCondition, applicant_data: dict[str, Any]) -> EvaluatedConditionResult:
    """Deterministically evaluate a single rule condition against an applicant dictionary."""
    field = condition.field
    op = condition.operator
    expected = condition.value

    if field not in APPLICANT_FIELD_SPECS:
        return EvaluatedConditionResult(
            field=field,
            operator=op.value,
            expected_value=expected,
            actual_value=applicant_data.get(field),
            matched=False,
            reason=f"Unknown applicant field '{field}'",
        )

    has_field = field in applicant_data and applicant_data[field] is not None
    actual = applicant_data.get(field)

    if op == RuleOperator.EXISTS:
        want_exists = True if expected is None else bool(expected)
        matched = has_field if want_exists else not has_field
        return EvaluatedConditionResult(
            field=field,
            operator=op.value,
            expected_value=want_exists,
            actual_value=actual,
            matched=matched,
            reason=f"{field} {'exists' if has_field else 'is missing'}",
        )

    if not has_field:
        return EvaluatedConditionResult(
            field=field,
            operator=op.value,
            expected_value=expected,
            actual_value=None,
            matched=False,
            reason=f"{field} is missing on applicant",
        )

    try:
        if op == RuleOperator.EQUALS:
            if isinstance(actual, str) and isinstance(expected, str):
                matched = actual.strip().lower() == expected.strip().lower()
            else:
                matched = actual == expected
        elif op == RuleOperator.NOT_EQUALS:
            if isinstance(actual, str) and isinstance(expected, str):
                matched = actual.strip().lower() != expected.strip().lower()
            else:
                matched = actual != expected
        elif op == RuleOperator.GREATER_THAN:
            matched = _coerce_numeric(actual) > _coerce_numeric(expected)
        elif op == RuleOperator.GREATER_THAN_OR_EQUAL:
            matched = _coerce_numeric(actual) >= _coerce_numeric(expected)
        elif op == RuleOperator.LESS_THAN:
            matched = _coerce_numeric(actual) < _coerce_numeric(expected)
        elif op == RuleOperator.LESS_THAN_OR_EQUAL:
            matched = _coerce_numeric(actual) <= _coerce_numeric(expected)
        elif op == RuleOperator.IN:
            if not isinstance(expected, (list, tuple, set)):
                return EvaluatedConditionResult(
                    field=field,
                    operator=op.value,
                    expected_value=expected,
                    actual_value=actual,
                    matched=False,
                    reason=f"Operator 'in' requires a list value",
                )
            if isinstance(actual, str):
                matched = actual.strip().lower() in [str(x).strip().lower() for x in expected]
            else:
                matched = actual in expected
        elif op == RuleOperator.NOT_IN:
            if not isinstance(expected, (list, tuple, set)):
                return EvaluatedConditionResult(
                    field=field,
                    operator=op.value,
                    expected_value=expected,
                    actual_value=actual,
                    matched=False,
                    reason=f"Operator 'not_in' requires a list value",
                )
            if isinstance(actual, str):
                matched = actual.strip().lower() not in [str(x).strip().lower() for x in expected]
            else:
                matched = actual not in expected
        elif op == RuleOperator.BETWEEN:
            if not isinstance(expected, (list, tuple)) or len(expected) != 2:
                return EvaluatedConditionResult(
                    field=field,
                    operator=op.value,
                    expected_value=expected,
                    actual_value=actual,
                    matched=False,
                    reason="Operator 'between' requires a [min, max] pair",
                )
            low = _coerce_numeric(expected[0])
            high = _coerce_numeric(expected[1])
            val = _coerce_numeric(actual)
            matched = low <= val <= high
        else:
            return EvaluatedConditionResult(
                field=field,
                operator=op.value,
                expected_value=expected,
                actual_value=actual,
                matched=False,
                reason=f"Unsupported operator '{op}'",
            )
    except (TypeError, ValueError) as exc:
        return EvaluatedConditionResult(
            field=field,
            operator=op.value,
            expected_value=expected,
            actual_value=actual,
            matched=False,
            reason=f"Comparison error on {field}: {exc}",
        )

    status_word = "matched" if matched else "failed"
    return EvaluatedConditionResult(
        field=field,
        operator=op.value,
        expected_value=expected,
        actual_value=actual,
        matched=matched,
        reason=f"{field} ({actual}) {op.value} {expected}: {status_word}",
    )


def evaluate_rule(rule: RuleSchema, applicant_data: dict[str, Any]) -> RuleEvaluationResult:
    """Evaluate all conditions of a rule using its logical_operator (AND/OR)."""
    approval_status = rule.metadata.get("approval_status") if isinstance(rule.metadata, dict) else None
    is_unapproved = approval_status in ("pending_review", "rejected")
    if not rule.enabled or is_unapproved:
        return RuleEvaluationResult(
            rule_id=rule.rule_id,
            rule_name=rule.rule_name,
            priority=rule.priority,
            action=rule.action,
            enabled=False,
            matched=False,
            logical_operator=rule.logical_operator.value,
            condition_results=[],
        )

    if not rule.conditions:
        return RuleEvaluationResult(
            rule_id=rule.rule_id,
            rule_name=rule.rule_name,
            priority=rule.priority,
            action=rule.action,
            enabled=True,
            matched=False,
            logical_operator=rule.logical_operator.value,
            condition_results=[],
        )

    cond_results = [evaluate_condition(c, applicant_data) for c in rule.conditions]
    if rule.logical_operator == LogicalOperator.AND:
        matched = all(cr.matched for cr in cond_results)
    else:
        matched = any(cr.matched for cr in cond_results)

    return RuleEvaluationResult(
        rule_id=rule.rule_id,
        rule_name=rule.rule_name,
        priority=rule.priority,
        action=rule.action,
        enabled=True,
        matched=matched,
        logical_operator=rule.logical_operator.value,
        condition_results=cond_results,
    )


def evaluate_applicant(
    rules: list[RuleSchema],
    applicant: ApplicantRecord,
    fallback_action: FallbackAction | str = FallbackAction.NO_MATCH,
) -> ApplicantDecisionResult:
    """
    Execute a list of rules deterministically against an applicant.

    Priority convention: ascending integer (lower number = higher precedence).
    If multiple rules match at the same highest priority with contradictory actions,
    the engine flags a conflict and routes the decision to MANUAL_REVIEW.
    If multiple rules match at different priorities, the highest-priority rule wins.
    If zero rules match, applies `fallback_action` (NO_MATCH, MANUAL_REVIEW, or REFER)
    and never silently counts unmatched applicants as APPROVE or REJECT.
    """
    try:
        resolved_fallback = (
            fallback_action
            if isinstance(fallback_action, FallbackAction)
            else FallbackAction(str(fallback_action))
        )
    except ValueError as exc:
        raise ValueError(
            f"Invalid fallback_action '{fallback_action}'. Allowed: NO_MATCH, MANUAL_REVIEW, REFER."
        ) from exc

    applicant_data = applicant.model_dump()
    sorted_rules = sorted(rules, key=lambda r: (r.priority, r.rule_id))

    evaluated_rules: list[RuleEvaluationResult] = []
    matched_evals: list[RuleEvaluationResult] = []
    unmatched_ids: list[str] = []

    for rule in sorted_rules:
        res = evaluate_rule(rule, applicant_data)
        evaluated_rules.append(res)
        if res.matched:
            matched_evals.append(res)
        else:
            unmatched_ids.append(rule.rule_id)

    matched_ids = [r.rule_id for r in matched_evals]

    if not matched_evals:
        enabled_evals = [e for e in evaluated_rules if e.enabled]
        if not enabled_evals:
            unmatched_reason = "No enabled rules exist in the policy; fallback applied."
        else:
            failed_parts = []
            for er in enabled_evals:
                failed_conds = [c.reason for c in er.condition_results if not c.matched]
                if failed_conds:
                    failed_parts.append(f"{er.rule_id}: {'; '.join(failed_conds)}")
            unmatched_reason = (
                f"No enabled rules matched (fallback: {resolved_fallback.value}). "
                + (" | ".join(failed_parts[:3]) if failed_parts else "")
            ).strip()

        return ApplicantDecisionResult(
            applicant=applicant,
            final_outcome=resolved_fallback.value,
            matched_rule_ids=[],
            winning_rule_id=None,
            winning_rule_name=None,
            unmatched_rule_ids=unmatched_ids,
            conflict_detected=False,
            conflicting_actions=[],
            is_unmatched=True,
            manual_review_required=True,
            reason=unmatched_reason,
            evaluated_rules=evaluated_rules,
        )

    highest_priority = matched_evals[0].priority
    top_priority_matches = [r for r in matched_evals if r.priority == highest_priority]
    top_actions = sorted({r.action.value for r in top_priority_matches})
    all_matched_actions = sorted({r.action.value for r in matched_evals})

    if len(top_actions) > 1:
        # Equal-priority rules produced contradictory actions with no explicit tie-breaker.
        return ApplicantDecisionResult(
            applicant=applicant,
            final_outcome=RuleAction.MANUAL_REVIEW.value,
            matched_rule_ids=matched_ids,
            winning_rule_id=None,
            winning_rule_name=None,
            unmatched_rule_ids=unmatched_ids,
            conflict_detected=True,
            conflicting_actions=top_actions,
            manual_review_required=True,
            reason=(
                f"Conflict detected: equal-priority rules ({', '.join(r.rule_id for r in top_priority_matches)}) "
                f"matched with contradictory actions ({', '.join(top_actions)}). Routed to MANUAL_REVIEW."
            ),
            evaluated_rules=evaluated_rules,
        )

    winner = top_priority_matches[0]
    conflict_across_priorities = len(all_matched_actions) > 1
    manual_review_required = winner.action in (RuleAction.MANUAL_REVIEW, RuleAction.REFER)

    if conflict_across_priorities:
        reason = (
            f"Rule {winner.rule_id} ({winner.rule_name}) matched with outcome {winner.action.value} "
            f"and took precedence by priority ({winner.priority}) over other matched rules "
            f"({', '.join(r.rule_id for r in matched_evals if r.rule_id != winner.rule_id)})."
        )
    else:
        reason = f"Rule {winner.rule_id} ({winner.rule_name}) matched with outcome {winner.action.value}."

    return ApplicantDecisionResult(
        applicant=applicant,
        final_outcome=winner.action.value,
        matched_rule_ids=matched_ids,
        winning_rule_id=winner.rule_id,
        winning_rule_name=winner.rule_name,
        unmatched_rule_ids=unmatched_ids,
        conflict_detected=False,
        conflicting_actions=all_matched_actions if conflict_across_priorities else [],
        manual_review_required=manual_review_required,
        reason=reason,
        evaluated_rules=evaluated_rules,
    )
