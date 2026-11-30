from typing import Any, Optional
from pydantic import BaseModel, Field

from app.core.domain import LogicalOperator, RuleAction, RuleOperator


class SourceProvenance(BaseModel):
    """Optional clause-level provenance metadata for future document/RAG workflows."""

    source_document_id: Optional[str] = None
    source_document_name: Optional[str] = None
    source_page: Optional[int] = Field(default=None, ge=1)
    source_section: Optional[str] = None
    source_clause: Optional[str] = None
    source_text: Optional[str] = None
    source_chunk_id: Optional[str] = None


class RuleCondition(BaseModel):
    field: str = Field(..., min_length=1, description="Applicant field name")
    operator: RuleOperator = Field(..., description="Comparison operator")
    value: Any = Field(None, description="Target value or list/range for comparison")


class RuleSchema(BaseModel):
    rule_id: str = Field(..., min_length=1, description="Unique rule identifier, e.g. RULE-001")
    rule_name: str = Field(..., min_length=1, description="Human-readable rule title")
    description: str = Field(default="", description="Detailed explanation of the rule")
    condition_explanation: str = Field(
        default="",
        description="Plain-English explanation of extracted conditions, logic, and exceptions",
    )
    priority: int = Field(default=100, ge=1, le=10000, description="Lower number = higher priority")
    conditions: list[RuleCondition] = Field(default_factory=list)
    logical_operator: LogicalOperator = Field(default=LogicalOperator.AND)
    action: RuleAction = Field(..., description="Decision outcome when rule matches")
    enabled: bool = Field(default=True)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RuleTranslationRequest(BaseModel):
    instruction: str = Field(..., min_length=1, description="Natural-language business policy instruction")
    append_to_existing: bool = Field(default=False)
    provenance: Optional[SourceProvenance] = None


class RuleTranslationResponse(BaseModel):
    raw_instruction: str
    rules: list[RuleSchema] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    unknown_fields: list[str] = Field(default_factory=list)
    unsupported_concepts: list[str] = Field(default_factory=list)
    omitted_conditions: list[str] = Field(default_factory=list)
    injection_warnings: list[str] = Field(default_factory=list)
    clarification_needed: bool = False
    clarification_questions: list[str] = Field(default_factory=list)
    provenance: Optional[SourceProvenance] = None
    model_used: str = ""
    ollama_raw_response: Optional[str] = None
