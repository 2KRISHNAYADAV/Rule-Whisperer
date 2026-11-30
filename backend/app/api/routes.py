from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.domain import (
    APPLICANT_FIELD_SPECS,
    FallbackAction,
    LogicalOperator,
    PRIORITY_CONVENTION,
    RuleAction,
    RuleOperator,
)
from app.database.session import get_db
from app.schemas.document import (
    DocumentChunkResponse,
    DocumentPageResponse,
    PolicyDocumentDetailResponse,
    PolicyDocumentSummary,
)
from app.schemas.rag import (
    ApproveCandidateRulesRequest,
    RagGenerateRulesRequest,
    RagGenerateRulesResponse,
    RagIndexAllResponse,
    RagIndexResponse,
    RagSearchRequest,
    RagSearchResponse,
    RagStatusResponse,
)
from app.schemas.policy import (
    AuditLogResponse,
    PolicyCompareRequest,
    PolicyCompareResponse,
    PolicyCreate,
    PolicyDraftUpdate,
    PolicyPublishRequest,
    PolicyResponse,
    PolicyRestoreRequest,
    PolicyVersionResponse,
)
from app.schemas.rule import RuleTranslationRequest, RuleTranslationResponse
from app.schemas.simulation import (
    DecisionExplanationResponse,
    DecisionRecordResponse,
    ExplainDecisionRequest,
    SimulationRequest,
    SimulationResponse,
    resolve_applicant_with_collateral_trust,
)
from app.schemas.validation import ValidationReport
from app.services import document_service, rag_rule_service, version_service
from app.services.document_service import DocumentServiceError
from app.services.embedding_service import EmbeddingError
from app.services.ollama_service import OllamaError, OllamaService
from app.services.rag_service import RagService, RagServiceError
from app.services.explanation_service import explain_decision
from app.services.ollama_service import OllamaError, OllamaService
from app.services.rule_translator import RuleTranslator
from app.services.simulator import export_simulation_csv, generate_synthetic_applicants, run_simulation
from app.services.version_service import PolicyServiceError

router = APIRouter(prefix="/api")


def _handle_service_error(exc: PolicyServiceError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict:
    db_ok = False
    db_error = None
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        db_error = str(exc)

    ollama_status = OllamaService().check_health()

    overall_status = "healthy" if (db_ok and ollama_status["connected"] and ollama_status["model_available"]) else "degraded"
    if not db_ok:
        overall_status = "unhealthy"

    return {
        "status": overall_status,
        "backend": "ok",
        "database": {"connected": db_ok, "error": db_error},
        "ollama": ollama_status,
        "default_user": settings.default_user,
    }


@router.get("/domain/schema")
def get_domain_schema() -> dict:
    return {
        "domain": "loan_approval",
        "fields": APPLICANT_FIELD_SPECS,
        "operators": [op.value for op in RuleOperator],
        "logical_operators": [lo.value for lo in LogicalOperator],
        "actions": [act.value for act in RuleAction],
        "fallback_actions": [fa.value for fa in FallbackAction],
        "priority_convention": PRIORITY_CONVENTION,
    }


@router.post("/policies", response_model=PolicyResponse, status_code=201)
def create_policy(payload: PolicyCreate, db: Session = Depends(get_db)):
    return version_service.create_policy(db, payload)


@router.get("/policies", response_model=list[PolicyResponse])
def list_policies(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return version_service.list_policies(db, limit=limit, offset=offset)


@router.get("/policies/{policy_id}", response_model=PolicyResponse)
def get_policy(policy_id: str, db: Session = Depends(get_db)):
    try:
        policy = version_service.get_policy_or_404(db, policy_id)
        return version_service.policy_to_response(policy)
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.put("/policies/{policy_id}", response_model=PolicyResponse)
def update_policy_draft(policy_id: str, payload: PolicyDraftUpdate, db: Session = Depends(get_db)):
    try:
        return version_service.update_draft(db, policy_id, payload)
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.post("/policies/{policy_id}/generate-rules", response_model=RuleTranslationResponse)
def generate_rules_from_instruction(
    policy_id: str,
    payload: RuleTranslationRequest,
    db: Session = Depends(get_db),
):
    try:
        policy = version_service.get_policy_or_404(db, policy_id)
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)

    translator = RuleTranslator()
    try:
        result = translator.translate(payload.instruction, provenance=payload.provenance)
    except OllamaError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    # Persist draft instruction & generated rules when translation produced valid rules
    if result.rules and not result.clarification_needed:
        existing_rules = version_service._to_rule_schemas(policy.draft_rules or []) if payload.append_to_existing else []
        merged_rules = existing_rules + result.rules
        version_service.update_draft(
            db,
            policy_id,
            PolicyDraftUpdate(
                source_instruction=payload.instruction,
                rules=merged_rules,
            ),
        )
    return result


@router.post("/policies/{policy_id}/validate", response_model=ValidationReport)
def validate_policy(policy_id: str, db: Session = Depends(get_db)):
    try:
        return version_service.validate_policy_draft(db, policy_id)
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.post("/policies/{policy_id}/simulate", response_model=SimulationResponse)
def simulate_policy(
    policy_id: str,
    payload: SimulationRequest,
    db: Session = Depends(get_db),
):
    try:
        rules, default_fb = version_service.get_version_rules_and_fallback(db, policy_id, payload.version_number)
        fb = payload.fallback_action or default_fb
        return run_simulation(
            rules=rules,
            count=payload.count,
            seed=payload.seed,
            policy_id=policy_id,
            version_number=payload.version_number,
            fallback_action=fb,
        )
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.get("/policies/{policy_id}/simulate/export")
def export_simulation_csv_endpoint(
    policy_id: str,
    count: int = Query(default=1000, ge=1, le=5000),
    seed: int = Query(default=42),
    version_number: int | None = Query(default=None),
    fallback_action: FallbackAction | None = Query(default=None),
    db: Session = Depends(get_db),
):
    try:
        rules, default_fb = version_service.get_version_rules_and_fallback(db, policy_id, version_number)
        fb = fallback_action or default_fb
        sim = run_simulation(
            rules=rules,
            count=count,
            seed=seed,
            policy_id=policy_id,
            version_number=version_number,
            fallback_action=fb,
        )
        csv_text = export_simulation_csv(sim)
        return PlainTextResponse(
            content=csv_text,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="simulation_{policy_id}_seed{seed}.csv"'},
        )
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.post("/policies/{policy_id}/publish", response_model=PolicyVersionResponse)
def publish_policy(
    policy_id: str,
    payload: PolicyPublishRequest,
    db: Session = Depends(get_db),
):
    try:
        return version_service.publish_policy(
            db,
            policy_id=policy_id,
            change_summary=payload.change_summary,
            actor=payload.actor,
        )
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.get("/policies/{policy_id}/versions", response_model=list[PolicyVersionResponse])
def list_policy_versions(
    policy_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    try:
        return version_service.list_versions(db, policy_id, limit=limit, offset=offset)
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.post("/policies/{policy_id}/restore", response_model=PolicyResponse)
def restore_policy_version(
    policy_id: str,
    payload: PolicyRestoreRequest,
    db: Session = Depends(get_db),
):
    try:
        return version_service.restore_version_as_draft(
            db,
            policy_id=policy_id,
            version_number=payload.version_number,
            actor=payload.actor,
        )
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.post("/policies/{policy_id}/compare", response_model=PolicyCompareResponse)
def compare_policy_versions(
    policy_id: str,
    payload: PolicyCompareRequest,
    db: Session = Depends(get_db),
):
    try:
        return version_service.compare_versions(
            db,
            policy_id=policy_id,
            from_version=payload.from_version,
            to_version=payload.to_version,
            run_sim=payload.run_simulation,
            seed=payload.seed,
            count=payload.count,
        )
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.get("/policies/{policy_id}/audit-logs", response_model=list[AuditLogResponse])
def list_audit_logs(
    policy_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    try:
        return version_service.list_audit_logs(db, policy_id, limit=limit, offset=offset)
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.post("/decisions/explain", response_model=DecisionExplanationResponse)
def explain_applicant_decision(
    payload: ExplainDecisionRequest,
    db: Session = Depends(get_db),
):
    try:
        rules, default_fb = version_service.get_version_rules_and_fallback(
            db, payload.policy_id, payload.version_number
        )
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)

    fb = payload.fallback_action or default_fb
    applicant = payload.applicant
    if applicant is None:
        if not payload.applicant_id:
            raise HTTPException(
                status_code=400,
                detail="Provide either 'applicant' object or 'applicant_id' from the synthetic dataset.",
            )
        synthetic = generate_synthetic_applicants(count=payload.count, seed=payload.seed)
        match = next((a for a in synthetic if a.applicant_id == payload.applicant_id), None)
        if not match:
            raise HTTPException(
                status_code=404,
                detail=f"Synthetic applicant '{payload.applicant_id}' not found in seed={payload.seed}, count={payload.count}.",
            )
        applicant = match

    applicant = resolve_applicant_with_collateral_trust(
        applicant, db=db, collateral_verification_id=payload.collateral_verification_id
    )
    return explain_decision(rules, applicant, fallback_action=fb)


# --- Phase 3: Banking Policy Document Ingestion Endpoints ---


@router.post("/documents/upload", response_model=PolicyDocumentSummary, status_code=201)
async def upload_policy_document(
    file: UploadFile = File(...),
    actor: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    content = await file.read()
    try:
        return document_service.ingest_pdf_bytes(
            db,
            filename=file.filename or "",
            content=content,
            actor=actor,
        )
    except DocumentServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


# --- Phase 4: RAG, Embeddings & ChromaDB Endpoints ---


@router.get("/rag/status", response_model=RagStatusResponse)
def get_rag_status(db: Session = Depends(get_db)):
    return RagService().get_status(db)


@router.post("/rag/index/{document_id}", response_model=RagIndexResponse)
def index_document_for_rag(
    document_id: str,
    force_reindex: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    try:
        return RagService().index_document(db, document_id=document_id, force_reindex=force_reindex)
    except DocumentServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except EmbeddingError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.post("/rag/index-all", response_model=RagIndexAllResponse)
def index_all_documents_for_rag(
    force_reindex: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    try:
        return RagService().index_all_documents(db, force_reindex=force_reindex)
    except EmbeddingError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.post("/rag/search", response_model=RagSearchResponse)
def search_banking_policies(
    payload: RagSearchRequest,
    db: Session = Depends(get_db),
):
    try:
        return RagService().search(
            db,
            query=payload.query,
            top_k=payload.top_k,
            document_id=payload.document_id,
            document_ids=payload.document_ids,
            min_score=payload.min_score,
        )
    except (DocumentServiceError, RagServiceError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except EmbeddingError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


# --- Phase 5: RAG-Grounded Candidate Rules & Audited Execution ---


@router.post("/policies/{policy_id}/generate-from-rag", response_model=RagGenerateRulesResponse)
def generate_candidate_rules_from_rag(
    policy_id: str,
    payload: RagGenerateRulesRequest,
    db: Session = Depends(get_db),
):
    try:
        return rag_rule_service.generate_candidate_rules_from_rag(
            db,
            policy_id=policy_id,
            query=payload.query,
            top_k=payload.top_k,
            document_ids=payload.document_ids,
            chunk_ids=payload.chunk_ids,
        )
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)
    except (DocumentServiceError, RagServiceError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except (EmbeddingError, OllamaError) as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.post("/policies/{policy_id}/approve-rules", response_model=PolicyResponse)
def approve_candidate_rules(
    policy_id: str,
    payload: ApproveCandidateRulesRequest,
    db: Session = Depends(get_db),
):
    try:
        return rag_rule_service.approve_candidate_rules(
            db,
            policy_id=policy_id,
            rules=payload.rules,
            append_to_existing=payload.append_to_existing,
            actor=payload.actor,
        )
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.post("/decisions/execute")
def execute_and_audit_decision(
    payload: ExplainDecisionRequest,
    db: Session = Depends(get_db),
):
    applicant = payload.applicant
    if applicant is None:
        if not payload.applicant_id:
            raise HTTPException(
                status_code=400,
                detail="Provide either 'applicant' object or 'applicant_id' from the synthetic dataset.",
            )
        synthetic = generate_synthetic_applicants(count=payload.count, seed=payload.seed)
        match = next((a for a in synthetic if a.applicant_id == payload.applicant_id), None)
        if not match:
            raise HTTPException(
                status_code=404,
                detail=f"Synthetic applicant '{payload.applicant_id}' not found in seed={payload.seed}, count={payload.count}.",
            )
        applicant = match

    applicant = resolve_applicant_with_collateral_trust(
        applicant, db=db, collateral_verification_id=payload.collateral_verification_id
    )
    try:
        explanation, audit_record = rag_rule_service.execute_and_audit_decision(
            db,
            policy_id=payload.policy_id,
            applicant=applicant,
            version_number=payload.version_number,
            fallback_action=payload.fallback_action,
        )
        return {"explanation": explanation, "audit_record": audit_record}
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.get("/policies/{policy_id}/decision-records", response_model=list[DecisionRecordResponse])
def list_decision_records(
    policy_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    try:
        return rag_rule_service.list_decision_records(db, policy_id=policy_id, limit=limit, offset=offset)
    except PolicyServiceError as exc:
        raise _handle_service_error(exc)


@router.post("/collateral-verifications", status_code=403)
def create_collateral_verification_fail_closed(
    payload: dict = {},
    db: Session = Depends(get_db),
):
    """
    Fail-closed collateral verification creation endpoint:
    Rule Whisperer does not yet have authenticated officer/assayer RBAC, so arbitrary callers
    are never permitted to create verified collateral records over HTTP.
    """
    from app.models.collateral import CollateralVerificationAudit

    db.add(
        CollateralVerificationAudit(
            verification_id=None,
            action="CREATE_ATTEMPT_DENIED",
            actor="unauthenticated_caller",
            reason="Rejected unauthenticated attempt to create collateral verification record (no officer RBAC configured).",
            details={"applicant_id": payload.get("applicant_id"), "collateral_type": payload.get("collateral_type")},
        )
    )
    db.commit()
    raise HTTPException(
        status_code=403,
        detail=(
            "Collateral verification creation requires authenticated officer/assayer RBAC, "
            "which is not configured. Failing closed."
        ),
    )


@router.patch("/collateral-verifications/{verification_id}", status_code=403)
def update_collateral_verification_fail_closed(
    verification_id: str,
    payload: dict = {},
    db: Session = Depends(get_db),
):
    """Fail-closed collateral verification update endpoint until authenticated officer RBAC exists."""
    from app.models.collateral import CollateralVerificationAudit

    db.add(
        CollateralVerificationAudit(
            verification_id=verification_id,
            action="UPDATE_ATTEMPT_DENIED",
            actor="unauthenticated_caller",
            reason="Rejected unauthenticated attempt to update collateral verification record (no officer RBAC configured).",
            details={"requested_status": payload.get("verification_status")},
        )
    )
    db.commit()
    raise HTTPException(
        status_code=403,
        detail=(
            "Collateral verification updates require authenticated officer/assayer RBAC, "
            "which is not configured. Failing closed."
        ),
    )


@router.get("/documents", response_model=list[PolicyDocumentSummary])
def list_policy_documents(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return document_service.list_documents(db, limit=limit, offset=offset)


@router.get("/documents/{document_id}", response_model=PolicyDocumentDetailResponse)
def get_policy_document(document_id: str, db: Session = Depends(get_db)):
    try:
        return document_service.get_document_detail(db, document_id)
    except DocumentServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/documents/{document_id}/pages", response_model=list[DocumentPageResponse])
def list_policy_document_pages(
    document_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    try:
        return document_service.list_document_pages(db, document_id, limit=limit, offset=offset)
    except DocumentServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/documents/{document_id}/chunks", response_model=list[DocumentChunkResponse])
def list_policy_document_chunks(
    document_id: str,
    page_number: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    try:
        return document_service.list_document_chunks(
            db, document_id, page_number=page_number, limit=limit, offset=offset
        )
    except DocumentServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

