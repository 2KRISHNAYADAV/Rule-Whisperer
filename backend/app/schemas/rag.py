from typing import Optional
from pydantic import BaseModel, Field

from app.schemas.rule import RuleSchema, RuleTranslationResponse


class RagStatusResponse(BaseModel):
    embedding_model: str
    embedding_model_available: bool
    embedding_setup_hint: Optional[str] = None
    collection_name: str
    indexed_chunks_count: int
    indexed_documents_count: int
    total_documents_count: int


class RagIndexResponse(BaseModel):
    document_id: str
    document_name: str
    indexed_chunks: int
    skipped_existing_chunks: int
    deleted_stale_chunks: int = 0
    embedding_model: str
    status: str


class RagIndexAllResponse(BaseModel):
    documents_processed: int
    total_indexed_chunks: int
    total_skipped_chunks: int
    results: list[RagIndexResponse] = Field(default_factory=list)


class RagSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000, description="Natural-language policy search query")
    top_k: int = Field(default=5, ge=1, le=20)
    document_id: Optional[str] = None
    document_ids: Optional[list[str]] = None
    min_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class RagSearchHit(BaseModel):
    chunk_id: str
    document_id: str
    document_name: str
    page_number: int
    section_heading: Optional[str] = None
    clause_ref: Optional[str] = None
    score: float
    text: str


class RagSearchResponse(BaseModel):
    query: str
    embedding_model: str
    total_hits: int
    low_relevance_warning: bool = False
    message: Optional[str] = None
    hits: list[RagSearchHit] = Field(default_factory=list)


class RagGenerateRulesRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=3, ge=1, le=10)
    document_ids: Optional[list[str]] = None
    chunk_ids: Optional[list[str]] = None


class RagGenerateRulesResponse(BaseModel):
    policy_id: str
    query: str
    retrieved_evidence: list[RagSearchHit] = Field(default_factory=list)
    translation: RuleTranslationResponse


class ApproveCandidateRulesRequest(BaseModel):
    rules: list[RuleSchema] = Field(..., min_length=1)
    append_to_existing: bool = Field(default=True)
    actor: Optional[str] = None
