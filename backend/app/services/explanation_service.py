from app.core.domain import FallbackAction, PRIORITY_CONVENTION
from app.schemas.rule import RuleSchema
from app.schemas.simulation import ApplicantRecord, DecisionExplanationResponse
from app.services.rule_engine import evaluate_applicant


def explain_decision(
    rules: list[RuleSchema],
    applicant: ApplicantRecord,
    fallback_action: FallbackAction | str = FallbackAction.NO_MATCH,
) -> DecisionExplanationResponse:
    """Produce a structured, deterministic decision explanation for a single applicant."""
    eval_result = evaluate_applicant(rules, applicant, fallback_action=fallback_action)

    matched_conditions: list[str] = []
    failed_conditions: list[str] = []
    explanation_lines: list[str] = []

    for rule_eval in eval_result.evaluated_rules:
        if not rule_eval.enabled:
            continue
        for cond in rule_eval.condition_results:
            label = f"[{rule_eval.rule_id}] {cond.field} {cond.operator} {cond.expected_value} (actual: {cond.actual_value})"
            if cond.matched:
                matched_conditions.append(label)
            else:
                failed_conditions.append(label)

        if rule_eval.matched:
            cond_summary = "; ".join(c.reason for c in rule_eval.condition_results if c.matched)
            explanation_lines.append(
                f"Matched {rule_eval.rule_id} ({rule_eval.rule_name}, priority {rule_eval.priority}, action {rule_eval.action.value}): {cond_summary}"
            )

    if eval_result.conflict_detected:
        explanation_lines.append(
            f"Conflict detected between equal-priority rules with actions {', '.join(eval_result.conflicting_actions)}. "
            "Manual review is required."
        )
    elif eval_result.winning_rule_id and len(eval_result.matched_rule_ids) > 1:
        explanation_lines.append(
            f"{eval_result.winning_rule_id} ({eval_result.winning_rule_name}) takes precedence according to configured rule priority "
            f"({PRIORITY_CONVENTION['rule']})."
        )
    elif eval_result.is_unmatched:
        explanation_lines.append(
            f"No enabled rules matched the applicant profile. Fallback outcome '{eval_result.final_outcome}' applied; manual review required."
        )
        for rule_eval in eval_result.evaluated_rules:
            if rule_eval.enabled and not rule_eval.matched:
                failed = [c.reason for c in rule_eval.condition_results if not c.matched]
                if failed:
                    explanation_lines.append(f"Rule {rule_eval.rule_id} ({rule_eval.rule_name}) failed: {'; '.join(failed)}")

    evidence_references: list[dict] = []
    rule_map = {r.rule_id: r for r in rules}
    for rid in eval_result.matched_rule_ids:
        r_obj = rule_map.get(rid)
        if r_obj and isinstance(r_obj.metadata, dict) and r_obj.metadata.get("provenance"):
            prov = dict(r_obj.metadata["provenance"])
            prov["rule_id"] = rid
            evidence_references.append(prov)

    return DecisionExplanationResponse(
        applicant=applicant,
        final_outcome=eval_result.final_outcome,
        is_unmatched=eval_result.is_unmatched,
        manual_review_required=eval_result.manual_review_required,
        winning_rule_id=eval_result.winning_rule_id,
        winning_rule_name=eval_result.winning_rule_name,
        matched_conditions=matched_conditions,
        failed_conditions=failed_conditions,
        conflict_detected=eval_result.conflict_detected,
        explanation_lines=explanation_lines,
        evidence_references=evidence_references,
        summary=eval_result.reason,
        evaluated_rules=eval_result.evaluated_rules,
    )
