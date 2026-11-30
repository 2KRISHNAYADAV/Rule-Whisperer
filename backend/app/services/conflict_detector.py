from collections import defaultdict
import math
from typing import Any

from app.core.domain import (
    APPLICANT_FIELD_SPECS,
    EMPLOYMENT_TYPES,
    LogicalOperator,
    NUMERIC_OPERATORS,
    RuleOperator,
    STRING_ENUM_OPERATORS,
)
from app.schemas.rule import RuleCondition, RuleSchema
from app.schemas.validation import (
    FindingCategory,
    FindingSeverity,
    ValidationFinding,
    ValidationReport,
)


Interval = tuple[float, bool, float, bool]  # (low, low_inc, high, high_inc)


def _condition_to_interval(cond: RuleCondition) -> Interval | None:
    op = cond.operator
    val = cond.value
    try:
        if op == RuleOperator.EQUALS:
            v = float(val)
            return (v, True, v, True)
        if op == RuleOperator.GREATER_THAN:
            return (float(val), False, math.inf, False)
        if op == RuleOperator.GREATER_THAN_OR_EQUAL:
            return (float(val), True, math.inf, False)
        if op == RuleOperator.LESS_THAN:
            return (-math.inf, False, float(val), False)
        if op == RuleOperator.LESS_THAN_OR_EQUAL:
            return (-math.inf, False, float(val), True)
        if op == RuleOperator.BETWEEN and isinstance(val, (list, tuple)) and len(val) == 2:
            return (float(val[0]), True, float(val[1]), True)
    except (TypeError, ValueError):
        return None
    return None


def _intervals_overlap(a: Interval, b: Interval) -> bool:
    a_low, a_linc, a_high, a_hinc = a
    b_low, b_linc, b_high, b_hinc = b
    if a_high < b_low or (a_high == b_low and not (a_hinc and b_linc)):
        return False
    if b_high < a_low or (b_high == a_low and not (b_hinc and a_linc)):
        return False
    return True


def _intersect_intervals(a: Interval, b: Interval) -> Interval | None:
    if not _intervals_overlap(a, b):
        return None
    a_low, a_linc, a_high, a_hinc = a
    b_low, b_linc, b_high, b_hinc = b

    if a_low > b_low:
        low, linc = a_low, a_linc
    elif b_low > a_low:
        low, linc = b_low, b_linc
    else:
        low, linc = a_low, (a_linc and b_linc)

    if a_high < b_high:
        high, hinc = a_high, a_hinc
    elif b_high < a_high:
        high, hinc = b_high, b_hinc
    else:
        high, hinc = a_high, (a_hinc and b_hinc)

    return (low, linc, high, hinc)


def _interval_subsumes(broader: Interval, narrower: Interval) -> bool:
    """Return True if every value in `narrower` is also in `broader`."""
    b_low, b_linc, b_high, b_hinc = broader
    n_low, n_linc, n_high, n_hinc = narrower

    low_ok = (b_low < n_low) or (b_low == n_low and (b_linc or not n_linc))
    high_ok = (b_high > n_high) or (b_high == n_high and (b_hinc or not n_hinc))
    return low_ok and high_ok


def _enum_domain(cond: RuleCondition, allowed: list[str]) -> set[str] | None:
    allowed_lower = {x.lower() for x in allowed}
    op = cond.operator
    val = cond.value
    if op == RuleOperator.EQUALS and isinstance(val, str):
        return {val.strip().lower()}
    if op == RuleOperator.NOT_EQUALS and isinstance(val, str):
        return allowed_lower - {val.strip().lower()}
    if op == RuleOperator.IN and isinstance(val, (list, tuple, set)):
        return {str(x).strip().lower() for x in val}
    if op == RuleOperator.NOT_IN and isinstance(val, (list, tuple, set)):
        return allowed_lower - {str(x).strip().lower() for x in val}
    return None


def _extract_and_constraints(rule: RuleSchema) -> tuple[dict[str, Interval], dict[str, set[str]], bool]:
    """
    For an AND-rule, compute per-field numeric intervals and enum sets.
    Returns (numeric_intervals, enum_sets, is_self_contradictory).
    """
    intervals: dict[str, Interval] = {}
    enums: dict[str, set[str]] = {}

    if rule.logical_operator != LogicalOperator.AND:
        return intervals, enums, False

    for cond in rule.conditions:
        spec = APPLICANT_FIELD_SPECS.get(cond.field)
        if not spec:
            continue
        if spec["type"] in ("number", "integer"):
            iv = _condition_to_interval(cond)
            if iv is not None:
                if cond.field in intervals:
                    merged = _intersect_intervals(intervals[cond.field], iv)
                    if merged is None:
                        return intervals, enums, True
                    intervals[cond.field] = merged
                else:
                    intervals[cond.field] = iv
        elif spec["type"] == "enum":
            dom = _enum_domain(cond, spec["allowed_values"])
            if dom is not None:
                if cond.field in enums:
                    enums[cond.field] = enums[cond.field] & dom
                else:
                    enums[cond.field] = dom
                if not enums[cond.field]:
                    return intervals, enums, True

    return intervals, enums, False


def _single_condition_can_match_constraints(
    cond: RuleCondition,
    intervals: dict[str, Interval],
    enums: dict[str, set[str]],
) -> bool:
    """Return True if a single condition can be satisfied simultaneously with an AND-constraint map."""
    spec = APPLICANT_FIELD_SPECS.get(cond.field)
    if not spec:
        return True
    if spec["type"] in ("number", "integer") and cond.field in intervals:
        iv = _condition_to_interval(cond)
        if iv is not None:
            return _intervals_overlap(iv, intervals[cond.field])
    elif spec["type"] == "enum" and cond.field in enums:
        dom = _enum_domain(cond, spec["allowed_values"])
        if dom is not None:
            return bool(dom & enums[cond.field])
    return True


def _single_conditions_overlap(c1: RuleCondition, c2: RuleCondition) -> bool:
    if c1.field != c2.field:
        return True
    spec = APPLICANT_FIELD_SPECS.get(c1.field)
    if not spec:
        return True
    if spec["type"] in ("number", "integer"):
        iv1 = _condition_to_interval(c1)
        iv2 = _condition_to_interval(c2)
        if iv1 is not None and iv2 is not None:
            return _intervals_overlap(iv1, iv2)
    elif spec["type"] == "enum":
        d1 = _enum_domain(c1, spec["allowed_values"])
        d2 = _enum_domain(c2, spec["allowed_values"])
        if d1 is not None and d2 is not None:
            return bool(d1 & d2)
    return True


def _rules_can_co_match(r1: RuleSchema, r2: RuleSchema) -> bool:
    """Return True if there can exist an applicant satisfying both r1 and r2."""
    if not r1.conditions or not r2.conditions:
        return False

    iv1, en1, contra1 = _extract_and_constraints(r1)
    iv2, en2, contra2 = _extract_and_constraints(r2)
    if contra1 or contra2:
        return False

    if r1.logical_operator == LogicalOperator.AND and r2.logical_operator == LogicalOperator.AND:
        for field in set(iv1.keys()) & set(iv2.keys()):
            if not _intervals_overlap(iv1[field], iv2[field]):
                return False
        for field in set(en1.keys()) & set(en2.keys()):
            if not (en1[field] & en2[field]):
                return False
        return True

    if r1.logical_operator == LogicalOperator.OR and r2.logical_operator == LogicalOperator.AND:
        return any(_single_condition_can_match_constraints(c, iv2, en2) for c in r1.conditions)

    if r1.logical_operator == LogicalOperator.AND and r2.logical_operator == LogicalOperator.OR:
        return any(_single_condition_can_match_constraints(c, iv1, en1) for c in r2.conditions)

    # Both OR: co-match is possible if any pair of branches can co-match
    return any(
        _single_conditions_overlap(c1, c2)
        for c1 in r1.conditions
        for c2 in r2.conditions
    )


def _condition_subsumes_and(cond: RuleCondition, iv_l: dict[str, Interval], en_l: dict[str, set[str]]) -> bool:
    spec = APPLICANT_FIELD_SPECS.get(cond.field)
    if not spec:
        return False
    if spec["type"] in ("number", "integer"):
        iv_h = _condition_to_interval(cond)
        if iv_h is None or cond.field not in iv_l:
            return False
        return _interval_subsumes(iv_h, iv_l[cond.field])
    if spec["type"] == "enum":
        dom_h = _enum_domain(cond, spec["allowed_values"])
        if dom_h is None or cond.field not in en_l:
            return False
        return en_l[cond.field].issubset(dom_h)
    return False


def _rule_subsumes(higher: RuleSchema, lower: RuleSchema) -> bool:
    """Return True if whenever `lower` matches an applicant, `higher` is guaranteed to match too."""
    if not higher.conditions or not lower.conditions:
        return False

    iv_l, en_l, contra_l = _extract_and_constraints(lower)
    if contra_l:
        return False

    # If `higher` is OR and `lower` is AND, `higher` subsumes `lower` if ANY branch of `higher` subsumes `lower`
    if higher.logical_operator == LogicalOperator.OR:
        if lower.logical_operator == LogicalOperator.AND:
            return any(_condition_subsumes_and(c, iv_l, en_l) for c in higher.conditions)
        return False

    if lower.logical_operator != LogicalOperator.AND:
        return False

    iv_h, en_h, contra_h = _extract_and_constraints(higher)
    if contra_h:
        return False

    # Every constraint in `higher` must be covered by `lower`
    for cond in higher.conditions:
        if cond.field not in APPLICANT_FIELD_SPECS:
            return False
        spec = APPLICANT_FIELD_SPECS[cond.field]
        if spec["type"] in ("number", "integer"):
            if cond.field not in iv_h or cond.field not in iv_l:
                return False
            if not _interval_subsumes(iv_h[cond.field], iv_l[cond.field]):
                return False
        elif spec["type"] == "enum":
            if cond.field not in en_h or cond.field not in en_l:
                return False
            if not en_l[cond.field].issubset(en_h[cond.field]):
                return False
        else:
            return False

    return True


def _normalize_rule_signature(rule: RuleSchema) -> tuple:
    conds = tuple(
        sorted(
            (c.field, c.operator.value, str(c.value).lower() if isinstance(c.value, str) else repr(c.value))
            for c in rule.conditions
        )
    )
    return (rule.logical_operator.value, conds)


def validate_rules(rules: list[RuleSchema]) -> ValidationReport:
    """Run deterministic schema, semantic, conflict, and reachability validation on a rule set."""
    findings: list[ValidationFinding] = []
    definite_conflicts: list[ValidationFinding] = []
    possible_overlaps: list[ValidationFinding] = []

    seen_ids: dict[str, int] = defaultdict(int)
    for r in rules:
        seen_ids[r.rule_id] += 1

    for rid, count in seen_ids.items():
        if count > 1:
            findings.append(
                ValidationFinding(
                    severity=FindingSeverity.ERROR,
                    category=FindingCategory.DUPLICATE_RULE,
                    affected_rule_ids=[rid],
                    explanation=f"Duplicate rule_id '{rid}' appears {count} times.",
                    suggested_correction=f"Assign unique rule IDs to each rule currently sharing '{rid}'.",
                )
            )

    # Per-rule checks
    for rule in rules:
        if rule.metadata.get("approval_status") in ("pending_review", "rejected"):
            findings.append(
                ValidationFinding(
                    severity=FindingSeverity.ERROR,
                    category=FindingCategory.UNAPPROVED_RAG_RULE,
                    affected_rule_ids=[rule.rule_id],
                    explanation=(
                        f"Rule {rule.rule_id} is an unapproved candidate rule "
                        f"(status: {rule.metadata.get('approval_status')}) and cannot be executed or published."
                    ),
                    suggested_correction="Review and manually approve the candidate rule before validating and publishing.",
                )
            )

        if rule.metadata.get("incomplete_translation"):
            omitted_list = rule.metadata.get("omitted_conditions", [])
            findings.append(
                ValidationFinding(
                    severity=FindingSeverity.ERROR,
                    category=FindingCategory.INCOMPLETE_AI_TRANSLATION,
                    affected_rule_ids=[rule.rule_id],
                    explanation=(
                        f"Rule {rule.rule_id} was flagged as an incomplete AI translation: "
                        + ("; ".join(str(x) for x in omitted_list) if omitted_list else "omitted instruction conditions.")
                    ),
                    suggested_correction=(
                        "Review and complete the missing conditions in the Decision Table, then save the draft."
                    ),
                )
            )

        if not rule.enabled:
            findings.append(
                ValidationFinding(
                    severity=FindingSeverity.INFO,
                    category=FindingCategory.DISABLED_RULE,
                    affected_rule_ids=[rule.rule_id],
                    explanation=f"Rule {rule.rule_id} ({rule.rule_name}) is currently disabled and will not execute.",
                    suggested_correction="Enable the rule if it should participate in decisions, or remove it if obsolete.",
                )
            )

        if not rule.conditions:
            findings.append(
                ValidationFinding(
                    severity=FindingSeverity.ERROR,
                    category=FindingCategory.MISSING_CONDITION,
                    affected_rule_ids=[rule.rule_id],
                    explanation=f"Rule {rule.rule_id} ({rule.rule_name}) has no conditions.",
                    suggested_correction="Add at least one valid condition before publishing.",
                )
            )
            continue

        for cond in rule.conditions:
            spec = APPLICANT_FIELD_SPECS.get(cond.field)
            if not spec:
                findings.append(
                    ValidationFinding(
                        severity=FindingSeverity.ERROR,
                        category=FindingCategory.INVALID_FIELD,
                        affected_rule_ids=[rule.rule_id],
                        explanation=f"Rule {rule.rule_id} references unknown field '{cond.field}'.",
                        suggested_correction=f"Use a supported field: {', '.join(APPLICANT_FIELD_SPECS.keys())}.",
                    )
                )
                continue

            ftype = spec["type"]
            if ftype in ("number", "integer") and cond.operator not in NUMERIC_OPERATORS:
                findings.append(
                    ValidationFinding(
                        severity=FindingSeverity.ERROR,
                        category=FindingCategory.INVALID_OPERATOR,
                        affected_rule_ids=[rule.rule_id],
                        explanation=f"Operator '{cond.operator.value}' is not valid for numeric field '{cond.field}'.",
                        suggested_correction="Use a numeric operator (greater_than, less_than, between, etc.).",
                    )
                )
            elif ftype in ("string", "enum", "boolean") and cond.operator not in STRING_ENUM_OPERATORS:
                findings.append(
                    ValidationFinding(
                        severity=FindingSeverity.ERROR,
                        category=FindingCategory.INVALID_OPERATOR,
                        affected_rule_ids=[rule.rule_id],
                        explanation=f"Operator '{cond.operator.value}' cannot be used on '{cond.field}' ({ftype}).",
                        suggested_correction="Use equals, not_equals, in, not_in, or exists.",
                    )
                )

            # Value checks
            if cond.operator == RuleOperator.BETWEEN:
                if not isinstance(cond.value, (list, tuple)) or len(cond.value) != 2:
                    findings.append(
                        ValidationFinding(
                            severity=FindingSeverity.ERROR,
                            category=FindingCategory.INVALID_VALUE,
                            affected_rule_ids=[rule.rule_id],
                            explanation=f"Rule {rule.rule_id} uses 'between' on '{cond.field}' without a [min, max] pair.",
                            suggested_correction="Provide a 2-element numeric list [min, max].",
                        )
                    )
                else:
                    try:
                        lo, hi = float(cond.value[0]), float(cond.value[1])
                        if lo > hi:
                            findings.append(
                                ValidationFinding(
                                    severity=FindingSeverity.ERROR,
                                    category=FindingCategory.INVALID_VALUE,
                                    affected_rule_ids=[rule.rule_id],
                                    explanation=f"Rule {rule.rule_id} has inverted 'between' range [{lo}, {hi}] on '{cond.field}'.",
                                    suggested_correction=f"Swap bounds to [{hi}, {lo}].",
                                )
                            )
                    except (TypeError, ValueError):
                        findings.append(
                            ValidationFinding(
                                severity=FindingSeverity.ERROR,
                                category=FindingCategory.INVALID_VALUE,
                                affected_rule_ids=[rule.rule_id],
                                explanation=f"Rule {rule.rule_id} has non-numeric 'between' bounds on '{cond.field}'.",
                                suggested_correction="Use numeric [min, max] bounds.",
                            )
                        )
            elif cond.operator in (RuleOperator.IN, RuleOperator.NOT_IN):
                if not isinstance(cond.value, (list, tuple)) or len(cond.value) == 0:
                    findings.append(
                        ValidationFinding(
                            severity=FindingSeverity.ERROR,
                            category=FindingCategory.INVALID_VALUE,
                            affected_rule_ids=[rule.rule_id],
                            explanation=f"Rule {rule.rule_id} uses '{cond.operator.value}' without a non-empty list.",
                            suggested_correction="Provide a non-empty list of values.",
                        )
                    )
            elif cond.operator != RuleOperator.EXISTS:
                if ftype in ("number", "integer"):
                    try:
                        if isinstance(cond.value, bool):
                            raise ValueError("bool")
                        num_val = float(cond.value)
                        if "min" in spec and num_val < spec["min"]:
                            findings.append(
                                ValidationFinding(
                                    severity=FindingSeverity.WARNING,
                                    category=FindingCategory.INVALID_VALUE,
                                    affected_rule_ids=[rule.rule_id],
                                    explanation=f"Value {num_val} for '{cond.field}' is below minimum {spec['min']}.",
                                    suggested_correction=f"Use a value >= {spec['min']}.",
                                )
                            )
                        if "max" in spec and num_val > spec["max"]:
                            findings.append(
                                ValidationFinding(
                                    severity=FindingSeverity.WARNING,
                                    category=FindingCategory.INVALID_VALUE,
                                    affected_rule_ids=[rule.rule_id],
                                    explanation=f"Value {num_val} for '{cond.field}' exceeds maximum {spec['max']}.",
                                    suggested_correction=f"Use a value <= {spec['max']}.",
                                )
                            )
                    except (TypeError, ValueError):
                        findings.append(
                            ValidationFinding(
                                severity=FindingSeverity.ERROR,
                                category=FindingCategory.INVALID_VALUE,
                                affected_rule_ids=[rule.rule_id],
                                explanation=f"Rule {rule.rule_id} compares numeric '{cond.field}' to non-numeric value '{cond.value}'.",
                                suggested_correction=f"Provide a valid number for '{cond.field}'.",
                            )
                        )
                elif ftype == "enum" and cond.operator in (RuleOperator.EQUALS, RuleOperator.NOT_EQUALS):
                    if not isinstance(cond.value, str) or cond.value.strip().lower() not in EMPLOYMENT_TYPES:
                        findings.append(
                            ValidationFinding(
                                severity=FindingSeverity.ERROR,
                                category=FindingCategory.INVALID_VALUE,
                                affected_rule_ids=[rule.rule_id],
                                explanation=f"Value '{cond.value}' is not a valid '{cond.field}'.",
                                suggested_correction=f"Use one of: {', '.join(EMPLOYMENT_TYPES)}.",
                            )
                        )

        # Self-contradictory AND rule -> unreachable
        _, _, is_contra = _extract_and_constraints(rule)
        if is_contra:
            findings.append(
                ValidationFinding(
                    severity=FindingSeverity.ERROR,
                    category=FindingCategory.UNREACHABLE_RULE,
                    affected_rule_ids=[rule.rule_id],
                    explanation=f"Rule {rule.rule_id} has mutually exclusive AND conditions and can never match.",
                    suggested_correction="Fix the conflicting conditions or change logical_operator to OR.",
                )
            )

    # Pairwise checks on enabled rules with conditions
    enabled_rules = sorted(
        [r for r in rules if r.enabled and r.conditions],
        key=lambda r: (r.priority, r.rule_id),
    )

    sig_map: dict[tuple, list[RuleSchema]] = defaultdict(list)
    for r in enabled_rules:
        sig_map[_normalize_rule_signature(r)].append(r)

    for sig, group in sig_map.items():
        if len(group) > 1:
            actions = {r.action.value for r in group}
            ids = [r.rule_id for r in group]
            if len(actions) == 1:
                findings.append(
                    ValidationFinding(
                        severity=FindingSeverity.WARNING,
                        category=FindingCategory.DUPLICATE_RULE,
                        affected_rule_ids=ids,
                        explanation=f"Rules {', '.join(ids)} have identical conditions and the same action ({next(iter(actions))}).",
                        suggested_correction="Remove or disable the redundant duplicate rule.",
                    )
                )

    for i in range(len(enabled_rules)):
        for j in range(i + 1, len(enabled_rules)):
            r1 = enabled_rules[i]
            r2 = enabled_rules[j]

            # Unreachable check: r1 has higher precedence (lower priority number) and subsumes r2
            if r1.priority < r2.priority and _rule_subsumes(r1, r2):
                findings.append(
                    ValidationFinding(
                        severity=FindingSeverity.WARNING,
                        category=FindingCategory.UNREACHABLE_RULE,
                        affected_rule_ids=[r1.rule_id, r2.rule_id],
                        explanation=(
                            f"Rule {r2.rule_id} (priority {r2.priority}) is unreachable because higher-priority "
                            f"rule {r1.rule_id} (priority {r1.priority}) matches every applicant that {r2.rule_id} matches."
                        ),
                        suggested_correction=f"Narrow {r1.rule_id}'s conditions or give {r2.rule_id} a lower priority number.",
                    )
                )

            if r1.action != r2.action and _rules_can_co_match(r1, r2):
                if r1.priority == r2.priority:
                    finding = ValidationFinding(
                        severity=FindingSeverity.ERROR,
                        category=FindingCategory.DEFINITE_CONFLICT,
                        affected_rule_ids=[r1.rule_id, r2.rule_id],
                        explanation=(
                            f"Definite conflict: {r1.rule_id} ({r1.action.value}) and {r2.rule_id} ({r2.action.value}) "
                            f"share priority {r1.priority} and can match the same applicant with contradictory outcomes."
                        ),
                        suggested_correction=(
                            f"Assign distinct priorities to {r1.rule_id} and {r2.rule_id}, "
                            "or make their conditions mutually exclusive."
                        ),
                    )
                    findings.append(finding)
                    definite_conflicts.append(finding)
                else:
                    finding = ValidationFinding(
                        severity=FindingSeverity.WARNING,
                        category=FindingCategory.POSSIBLE_OVERLAP,
                        affected_rule_ids=[r1.rule_id, r2.rule_id],
                        explanation=(
                            f"Possible overlap: {r1.rule_id} ({r1.action.value}, priority {r1.priority}) and "
                            f"{r2.rule_id} ({r2.action.value}, priority {r2.priority}) can both match the same applicant. "
                            f"Priority currently resolves in favor of {r1.rule_id}."
                        ),
                        suggested_correction="Confirm the priority order is intentional or tighten conditions.",
                    )
                    findings.append(finding)
                    possible_overlaps.append(finding)

    error_count = sum(1 for f in findings if f.severity == FindingSeverity.ERROR)
    warning_count = sum(1 for f in findings if f.severity == FindingSeverity.WARNING)
    info_count = sum(1 for f in findings if f.severity == FindingSeverity.INFO)

    return ValidationReport(
        is_valid=(error_count == 0),
        error_count=error_count,
        warning_count=warning_count,
        info_count=info_count,
        definite_conflicts=definite_conflicts,
        possible_overlaps=possible_overlaps,
        findings=findings,
    )
