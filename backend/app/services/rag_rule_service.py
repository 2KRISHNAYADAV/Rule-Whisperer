from datetime import datetime, timezone
from typing import Any
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.domain import FallbackAction
from app.models.document import DocumentChunk, PolicyDocument
from app.models.policy import DecisionRecord, PolicyAuditLog
from app.schemas.policy import PolicyDraftUpdate, PolicyResponse
from app.schemas.rag import RagGenerateRulesResponse, RagSearchHit
from app.schemas.rule import RuleSchema, RuleTranslationResponse, SourceProvenance
from app.schemas.simulation import (
    ApplicantRecord,
    DecisionExplanationResponse,
    DecisionRecordResponse,
)
from app.services import version_service
from app.services.explanation_service import explain_decision
from app.services.rag_service import RagService
from app.services.rule_translator import RuleTranslator


def _fetch_chunks_by_ids(db: Session, chunk_ids: list[str]) -> list[RagSearchHit]:
    rows = (
        db.query(DocumentChunk, PolicyDocument)
        .join(PolicyDocument, DocumentChunk.document_id == PolicyDocument.id)
        .filter(DocumentChunk.id.in_(chunk_ids))
        .all()
    )
    hits: list[RagSearchHit] = []
    for ch, doc in rows:
        hits.append(
            RagSearchHit(
                chunk_id=ch.id,
                document_id=doc.id,
                document_name=doc.filename,
                page_number=ch.page_number,
                section_heading=ch.section_heading,
                clause_ref=ch.clause_ref,
                score=1.0,
                text=ch.text,
            )
        )
    return hits


def generate_candidate_rules_from_rag(
    db: Session,
    policy_id: str,
    query: str,
    top_k: int = 3,
    document_ids: list[str] | None = None,
    chunk_ids: list[str] | None = None,
    rag_service: RagService | None = None,
    translator: RuleTranslator | None = None,
) -> RagGenerateRulesResponse:
    """
    Retrieve grounded banking policy chunks and propose candidate rules.
    Candidate rules are ALWAYS returned disabled with approval_status='pending_review'
    and are never auto-activated or executed without explicit manual approval.
    """
    version_service.get_policy_or_404(db, policy_id)
    rag = rag_service or RagService()
    rule_translator = translator or RuleTranslator()

    if chunk_ids:
        evidence = _fetch_chunks_by_ids(db, chunk_ids)
    else:
        search_res = rag.search(db, query=query, top_k=top_k, document_ids=document_ids)
        evidence = search_res.hits

    if not evidence:
        return RagGenerateRulesResponse(
            policy_id=policy_id,
            query=query,
            retrieved_evidence=[],
            translation=RuleTranslationResponse(
                raw_instruction=query,
                rules=[],
                ambiguities=["No relevant policy excerpts were retrieved to ground candidate rules."],
                clarification_needed=True,
                clarification_questions=[
                    "Please upload and index relevant banking policy PDFs or refine your search query."
                ],
                model_used=rule_translator.ollama.model,
            ),
        )

    primary = evidence[0]
    primary_prov = SourceProvenance(
        source_document_id=primary.document_id,
        source_document_name=primary.document_name,
        source_page=primary.page_number,
        source_section=primary.section_heading,
        source_clause=primary.clause_ref,
        source_text=primary.text,
        source_chunk_id=primary.chunk_id,
    )

    evidence_blocks = []
    for h in evidence:
        loc = f"{h.document_name}, Page {h.page_number}"
        if h.section_heading:
            loc += f", Section: {h.section_heading}"
        if h.clause_ref:
            loc += f", Clause: {h.clause_ref}"
        evidence_blocks.append(f"[{loc}]\n{h.text}")

    grounded_input = (
        f"Policy Requirement Query: {query.strip()}\n\n"
        "Retrieved Policy Evidence:\n" + "\n\n---\n\n".join(evidence_blocks)
    )

    translation = rule_translator.translate(grounded_input, provenance=primary_prov)

    supporting_refs = [
        {
            "source_document_id": h.document_id,
            "source_document_name": h.document_name,
            "source_page": h.page_number,
            "source_section": h.section_heading,
            "source_clause": h.clause_ref,
            "source_chunk_id": h.chunk_id,
        }
        for h in evidence
    ]

    for r in translation.rules:
        # Enforce safety: never auto-activate RAG candidate rules
        r.enabled = False
        r.metadata["approval_status"] = "pending_review"
        r.metadata["rag_grounded"] = True
        r.metadata["rag_query"] = query.strip()
        r.metadata["supporting_evidence"] = supporting_refs

    return RagGenerateRulesResponse(
        policy_id=policy_id,
        query=query,
        retrieved_evidence=evidence,
        translation=translation,
    )


def approve_candidate_rules(
    db: Session,
    policy_id: str,
    rules: list[RuleSchema],
    append_to_existing: bool = True,
    actor: str | None = None,
) -> PolicyResponse:
    """Manually approve candidate rules and add them to the policy draft."""
    policy = version_service.get_policy_or_404(db, policy_id)
    approver = (actor or settings.default_user).strip() or settings.default_user
    now_iso = datetime.now(timezone.utc).isoformat()

    approved_rules: list[RuleSchema] = []
    for r in rules:
        r_copy = r.model_copy(deep=True)
        r_copy.enabled = True
        r_copy.metadata["approval_status"] = "approved"
        r_copy.metadata["approved_by"] = approver
        r_copy.metadata["approved_at"] = now_iso
        r_copy.metadata.pop("incomplete_translation", None)
        approved_rules.append(r_copy)

    existing = version_service._to_rule_schemas(policy.draft_rules or []) if append_to_existing else []
    merged = existing + approved_rules

    updated = version_service.update_draft(
        db,
        policy_id,
        PolicyDraftUpdate(rules=merged, actor=approver),
        allow_approval_update=True,
    )

    db.add(
        PolicyAuditLog(
            policy_id=policy_id,
            action="RAG_RULES_APPROVED",
            actor=approver,
            details={"approved_rule_ids": [r.rule_id for r in approved_rules]},
        )
    )
    db.commit()
    return updated


def execute_and_audit_decision(
    db: Session,
    policy_id: str,
    applicant: ApplicantRecord,
    version_number: int | None = None,
    fallback_action: FallbackAction | None = None,
    actor: str | None = None,
) -> tuple[DecisionExplanationResponse, DecisionRecordResponse]:
    """Execute only approved active rules deterministically and persist an audit DecisionRecord."""
    rules, default_fb = version_service.get_version_rules_and_fallback(db, policy_id, version_number)
    fb = fallback_action or default_fb
    explanation = explain_decision(rules, applicant, fallback_action=fb)

    executor = (actor or settings.default_user).strip() or settings.default_user
    executed_ids = [er.rule_id for er in explanation.evaluated_rules if er.enabled]
    matched_ids = [er.rule_id for er in explanation.evaluated_rules if er.matched]

    rule_map = {r.rule_id: r for r in rules}
    all_approved = all(
        (rule_map[rid].metadata.get("approval_status") not in ("pending_review", "rejected"))
        for rid in executed_ids
        if rid in rule_map
    )

    # Store only structured evaluation fields (no unnecessary PII)
    sanitized = {
        "employment_type": applicant.employment_type,
        "monthly_income": applicant.monthly_income,
        "cibil_score": applicant.cibil_score,
        "monthly_emi": applicant.monthly_emi,
        "monthly_obligations": applicant.monthly_obligations,
        "foir": applicant.foir,
        "requested_loan_amount": applicant.requested_loan_amount,
        "employment_months": applicant.employment_months,
        "collateral_value": applicant.collateral_value,
        "ltv_ratio": applicant.ltv_ratio,
        "loan_purpose": applicant.loan_purpose,
        "collateral_type": applicant.collateral_type,
        "collateral_eligible": applicant.collateral_eligible,
        "collateral_verification_status": applicant.collateral_verification_status,
        "collateral_verification_source": applicant.collateral_verification_source,
        "collateral_verified_by": applicant.collateral_verified_by,
        "collateral_verified_at": applicant.collateral_verified_at,
        "collateral_assay_certificate_id": applicant.collateral_assay_certificate_id,
        "collateral_classification": applicant.collateral_classification,
        "ownership_declared": applicant.ownership_declared,
        "ownership_verification_status": applicant.ownership_verification_status,
        "ownership_verified_by": applicant.ownership_verified_by,
        "is_synthetic": applicant.is_synthetic,
    }

    record = DecisionRecord(
        policy_id=policy_id,
        policy_version=version_number,
        applicant_id=applicant.applicant_id,
        sanitized_input=sanitized,
        executed_rule_ids=executed_ids,
        matched_rule_ids=matched_ids,
        winning_rule_id=explanation.winning_rule_id,
        final_outcome=explanation.final_outcome,
        manual_review_required=explanation.manual_review_required,
        rules_manually_approved=all_approved,
        evidence_references=explanation.evidence_references,
        reason=explanation.summary,
        executed_by=executor,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    rec_resp = DecisionRecordResponse(
        id=record.id,
        policy_id=record.policy_id,
        policy_version=record.policy_version,
        applicant_id=record.applicant_id,
        sanitized_input=record.sanitized_input,
        executed_rule_ids=record.executed_rule_ids,
        matched_rule_ids=record.matched_rule_ids,
        winning_rule_id=record.winning_rule_id,
        final_outcome=record.final_outcome,
        manual_review_required=record.manual_review_required,
        rules_manually_approved=record.rules_manually_approved,
        evidence_references=record.evidence_references,
        reason=record.reason,
        executed_by=record.executed_by,
        created_at=record.created_at,
    )
    return explanation, rec_resp


def list_decision_records(
    db: Session, policy_id: str, limit: int = 50, offset: int = 0
) -> list[DecisionRecordResponse]:
    version_service.get_policy_or_404(db, policy_id)
    rows = (
        db.query(DecisionRecord)
        .filter(DecisionRecord.policy_id == policy_id)
        .order_by(DecisionRecord.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [
        DecisionRecordResponse(
            id=r.id,
            policy_id=r.policy_id,
            policy_version=r.policy_version,
            applicant_id=r.applicant_id,
            sanitized_input=r.sanitized_input,
            executed_rule_ids=r.executed_rule_ids,
            matched_rule_ids=r.matched_rule_ids,
            winning_rule_id=r.winning_rule_id,
            final_outcome=r.final_outcome,
            manual_review_required=r.manual_review_required,
            rules_manually_approved=r.rules_manually_approved,
            evidence_references=r.evidence_references,
            reason=r.reason,
            executed_by=r.executed_by,
            created_at=r.created_at,
        )
        for r in rows
    ]
