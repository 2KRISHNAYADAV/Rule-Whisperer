from datetime import datetime, timezone
import re
from typing import Any
from pydantic import ValidationError

from app.core.domain import APPLICANT_FIELD_SPECS, EMPLOYMENT_TYPES, RuleAction, RuleOperator
from app.schemas.rule import RuleSchema, RuleTranslationResponse
from app.services.ollama_service import OllamaError, OllamaService


TRANSLATION_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "rules": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "rule_id": {"type": "string"},
                    "rule_name": {"type": "string"},
                    "description": {"type": "string"},
                    "priority": {"type": "integer"},
                    "logical_operator": {"type": "string", "enum": ["AND", "OR"]},
                    "action": {
                        "type": "string",
                        "enum": ["APPROVE", "REJECT", "REFER", "MANUAL_REVIEW"],
                    },
                    "enabled": {"type": "boolean"},
                    "conditions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "field": {"type": "string"},
                                "operator": {
                                    "type": "string",
                                    "enum": [op.value for op in RuleOperator],
                                },
                                "value": {},
                            },
                            "required": ["field", "operator", "value"],
                        },
                    },
                },
                "required": [
                    "rule_id",
                    "rule_name",
                    "description",
                    "priority",
                    "logical_operator",
                    "action",
                    "enabled",
                    "conditions",
                ],
            },
        },
        "ambiguities": {"type": "array", "items": {"type": "string"}},
        "unknown_fields": {"type": "array", "items": {"type": "string"}},
        "clarification_needed": {"type": "boolean"},
        "clarification_questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "rules",
        "ambiguities",
        "unknown_fields",
        "clarification_needed",
        "clarification_questions",
    ],
}


def _build_system_prompt() -> str:
    field_lines = []
    for name, spec in APPLICANT_FIELD_SPECS.items():
        extra = ""
        if "allowed_values" in spec:
            extra = f" (allowed values: {', '.join(spec['allowed_values'])})"
        elif "min" in spec or "max" in spec:
            extra = f" (range: {spec.get('min', '-inf')} to {spec.get('max', '+inf')})"
        field_lines.append(f"- {name} [{spec['type']}]{extra}: {spec['description']}")

    return (
        "You are a precision business-rule translator for a loan approval demonstration engine.\n"
        "Convert the user's natural-language policy instructions into strict JSON matching the provided schema.\n\n"
        "SUPPORTED APPLICANT FIELDS (use ONLY these exact field names):\n"
        + "\n".join(field_lines)
        + "\n\nSUPPORTED OPERATORS:\n"
        + ", ".join(op.value for op in RuleOperator)
        + "\n\nSUPPORTED ACTIONS:\n"
        + ", ".join(act.value for act in RuleAction)
        + "\n\nSTRICT RULES:\n"
        "1. Never invent thresholds, fields, or business policies that were not stated.\n"
        "2. If the user mentions an attribute NOT in the supported applicant fields (e.g. age, city, collateral), "
        "add its name to `unknown_fields`, set `clarification_needed` to true, and ask a clarification question.\n"
        "3. If an instruction is vague or missing numeric thresholds (e.g., 'approve good customers'), "
        "add an explanation to `ambiguities`, set `clarification_needed` to true, and ask in `clarification_questions`.\n"
        "4. Assign sequential rule IDs like RULE-001, RULE-002 and priorities (10, 20, 30... where lower number = higher priority; "
        "typically REJECT/REFER rules have higher priority than APPROVE).\n"
        "5. For 'between', value must be a 2-element array [min, max]. For 'in'/'not_in', value must be an array.\n"
        "6. Currency values like ₹20,000 or 20k must be converted to plain numbers like 20000. Percentages like 50% must be 50.\n"
    )


def _check_instruction_completeness(instruction: str, rules: list[RuleSchema]) -> list[str]:
    """
    Deterministically check whether explicit entities, fields, or numeric thresholds
    in the natural-language instruction were omitted from the generated rules.
    """
    text = instruction.lower()
    omitted: list[str] = []

    all_conditions = [c for r in rules for c in r.conditions]
    used_fields = {c.field for c in all_conditions}
    used_emp_values = {
        str(c.value).strip().lower()
        for c in all_conditions
        if c.field == "employment_type" and c.value is not None
    }
    # Also flatten list values for in/not_in on employment_type
    for c in all_conditions:
        if c.field == "employment_type" and isinstance(c.value, (list, tuple)):
            for v in c.value:
                used_emp_values.add(str(v).strip().lower())

    # 1. Check explicitly mentioned employment types
    emp_aliases = {
        "salaried": "salaried",
        "self-employed": "self_employed",
        "self employed": "self_employed",
        "self_employed": "self_employed",
        "business": "business",
        "freelancer": "freelancer",
    }
    for alias, canonical in emp_aliases.items():
        if re.search(rf"\b{re.escape(alias)}\b", text):
            if canonical not in used_emp_values:
                msg = f"Employment type '{canonical}' mentioned in instruction is missing from generated conditions."
                if msg not in omitted:
                    omitted.append(msg)

    # 2. Check explicitly mentioned domain fields
    field_keywords = {
        "cibil_score": [r"\bcibil\b", r"\bcredit score\b"],
        "foir": [r"\bfoir\b"],
        "monthly_income": [r"\bmonthly income\b", r"\bincome\b", r"\bsalary\b"],
        "monthly_emi": [r"\bemi\b"],
        "monthly_obligations": [r"\bobligations?\b"],
        "requested_loan_amount": [r"\bloan amount\b", r"\brequested loan\b"],
        "employment_months": [r"\bemployment months\b", r"\btenure\b"],
    }
    for field_name, patterns in field_keywords.items():
        if any(re.search(pat, text) for pat in patterns):
            if field_name not in used_fields:
                omitted.append(f"Field '{field_name}' mentioned in instruction is missing from generated conditions.")

    # 3. Check explicit numeric thresholds
    normalized_text = re.sub(r"(\d),(\d)", r"\1\2", text)
    mentioned_numbers = {float(m) for m in re.findall(r"\b\d+(?:\.\d+)?\b", normalized_text)}
    used_numbers: set[float] = set()
    for c in all_conditions:
        if isinstance(c.value, (int, float)) and not isinstance(c.value, bool):
            used_numbers.add(float(c.value))
        elif isinstance(c.value, (list, tuple)):
            for item in c.value:
                if isinstance(item, (int, float)) and not isinstance(item, bool):
                    used_numbers.add(float(item))

    for num in sorted(mentioned_numbers):
        if num not in used_numbers:
            num_str = str(int(num)) if num.is_integer() else str(num)
            omitted.append(f"Numeric threshold '{num_str}' mentioned in instruction is missing from generated conditions.")

    return omitted


class RuleTranslator:
    def __init__(self, ollama_service: OllamaService | None = None) -> None:
        self.ollama = ollama_service or OllamaService()

    def translate(self, instruction: str) -> RuleTranslationResponse:
        if not instruction or not instruction.strip():
            return RuleTranslationResponse(
                raw_instruction=instruction,
                rules=[],
                ambiguities=["Instruction is empty."],
                clarification_needed=True,
                clarification_questions=["Please provide a natural-language business policy instruction."],
                model_used=self.ollama.model,
            )

        system_prompt = _build_system_prompt()
        user_prompt = f"Translate the following business policy instruction into structured decision rules:\n\n{instruction.strip()}"

        parsed, raw_text = self.ollama.generate_structured_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            json_schema=TRANSLATION_JSON_SCHEMA,
            temperature=0.0,
        )

        return self._validate_and_normalize(instruction, parsed, raw_text)

    def _validate_and_normalize(
        self,
        instruction: str,
        parsed: dict[str, Any],
        raw_text: str,
    ) -> RuleTranslationResponse:
        raw_rules = parsed.get("rules", [])
        if not isinstance(raw_rules, list):
            raise OllamaError("LLM output 'rules' must be a list")

        ambiguities: list[str] = [str(x) for x in parsed.get("ambiguities", []) if x]
        unknown_fields: list[str] = [str(x) for x in parsed.get("unknown_fields", []) if x]
        clarification_questions: list[str] = [str(x) for x in parsed.get("clarification_questions", []) if x]
        clarification_needed = bool(parsed.get("clarification_needed", False))

        validated_rules: list[RuleSchema] = []
        now_iso = datetime.now(timezone.utc).isoformat()

        for idx, item in enumerate(raw_rules, start=1):
            if not isinstance(item, dict):
                ambiguities.append(f"Skipped malformed rule entry at index {idx}.")
                continue

            item_copy = dict(item)
            if not item_copy.get("rule_id"):
                item_copy["rule_id"] = f"RULE-{idx:03d}"

            # Inspect conditions for unknown fields or invalid operators before Pydantic validation
            raw_conditions = item_copy.get("conditions", [])
            if isinstance(raw_conditions, list):
                for cond in raw_conditions:
                    if isinstance(cond, dict):
                        f_name = str(cond.get("field", "")).strip()
                        if f_name and f_name not in APPLICANT_FIELD_SPECS and f_name not in unknown_fields:
                            unknown_fields.append(f_name)
                            clarification_needed = True
                            clarification_questions.append(
                                f"Field '{f_name}' is not in the supported applicant schema. "
                                f"Please clarify or map it to one of: {', '.join(APPLICANT_FIELD_SPECS.keys())}."
                            )

            item_copy["metadata"] = {
                "source_instruction": instruction.strip(),
                "generated_by": self.ollama.model,
                "generated_at": now_iso,
            }

            try:
                rule = RuleSchema.model_validate(item_copy)
                validated_rules.append(rule)
            except ValidationError as exc:
                ambiguities.append(f"Rule {item_copy.get('rule_id', idx)} failed schema validation: {exc.errors()[0]['msg']}")
                clarification_needed = True

        if unknown_fields or ambiguities:
            clarification_needed = True

        omitted_conditions = _check_instruction_completeness(instruction, validated_rules)
        if omitted_conditions:
            clarification_needed = True
            for om in omitted_conditions:
                if om not in ambiguities:
                    ambiguities.append(om)
            clarification_questions.append(
                "Some conditions or thresholds from your instruction were omitted by the AI translator. "
                "Please review and complete the missing conditions before publishing."
            )
            for r in validated_rules:
                r.metadata["incomplete_translation"] = True
                r.metadata["omitted_conditions"] = omitted_conditions

        return RuleTranslationResponse(
            raw_instruction=instruction.strip(),
            rules=validated_rules,
            ambiguities=ambiguities,
            unknown_fields=sorted(set(unknown_fields)),
            omitted_conditions=omitted_conditions,
            clarification_needed=clarification_needed,
            clarification_questions=clarification_questions,
            model_used=self.ollama.model,
            ollama_raw_response=raw_text,
        )
