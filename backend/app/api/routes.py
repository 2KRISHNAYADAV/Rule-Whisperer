from fastapi import APIRouter, Depends, HTTPException, Query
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
    ExplainDecisionRequest,
    SimulationRequest,
    SimulationResponse,
)
from app.schemas.validation import ValidationReport
from app.services import version_service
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
def list_policies(db: Session = Depends(get_db)):
    return version_service.list_policies(db)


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
        result = translator.translate(payload.instruction)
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
def list_policy_versions(policy_id: str, db: Session = Depends(get_db)):
    try:
        return version_service.list_versions(db, policy_id)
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
def list_audit_logs(policy_id: str, db: Session = Depends(get_db)):
    try:
        return version_service.list_audit_logs(db, policy_id)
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

    return explain_decision(rules, applicant, fallback_action=fb)
