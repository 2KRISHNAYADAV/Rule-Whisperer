from typing import Any, Optional
from pydantic import BaseModel, Field

from app.core.domain import LogicalOperator, RuleAction, RuleOperator


class RuleCondition(BaseModel):
    field: str = Field(..., min_length=1, description="Applicant field name")
    operator: RuleOperator = Field(..., description="Comparison operator")
    value: Any = Field(None, description="Target value or list/range for comparison")


class RuleSchema(BaseModel):
    rule_id: str = Field(..., min_length=1, description="Unique rule identifier, e.g. RULE-001")
    rule_name: str = Field(..., min_length=1, description="Human-readable rule title")
    description: str = Field(default="", description="Detailed explanation of the rule")
    priority: int = Field(default=100, ge=1, le=10000, description="Lower number = higher priority")
    conditions: list[RuleCondition] = Field(default_factory=list)
    logical_operator: LogicalOperator = Field(default=LogicalOperator.AND)
    action: RuleAction = Field(..., description="Decision outcome when rule matches")
    enabled: bool = Field(default=True)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RuleTranslationRequest(BaseModel):
    instruction: str = Field(..., min_length=3, description="Natural-language business policy instruction")
    append_to_existing: bool = Field(default=False)


class RuleTranslationResponse(BaseModel):
    raw_instruction: str
    rules: list[RuleSchema] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    unknown_fields: list[str] = Field(default_factory=list)
    omitted_conditions: list[str] = Field(default_factory=list)
    clarification_needed: bool = False
    clarification_questions: list[str] = Field(default_factory=list)
    model_used: str = ""
    ollama_raw_response: Optional[str] = None
