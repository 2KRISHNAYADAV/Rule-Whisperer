from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, Field


class PolicyDocumentSummary(BaseModel):
    id: str
    filename: str
    content_sha256: str
    file_size_bytes: int
    page_count: int
    chunk_count: int
    extraction_status: str
    extraction_error: Optional[str] = None
    extractor_used: str
    uploaded_by: str
    created_at: datetime
    duplicate_of_document_id: Optional[str] = None


class PolicyDocumentDetailResponse(PolicyDocumentSummary):
    toc: list[dict[str, Any]] = Field(default_factory=list)


class DocumentPageResponse(BaseModel):
    page_number: int
    section_heading: Optional[str] = None
    char_count: int
    text: str


class DocumentChunkResponse(BaseModel):
    id: str
    document_id: str
    chunk_index: int
    page_number: int
    section_heading: Optional[str] = None
    clause_ref: Optional[str] = None
    char_count: int
    text: str
