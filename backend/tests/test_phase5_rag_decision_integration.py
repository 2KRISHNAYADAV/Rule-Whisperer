import json
import math
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
import pymupdf
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.domain import LogicalOperator, RuleAction, RuleOperator
from app.database.session import Base, get_db
from app.main import app
from app.schemas.policy import PolicyCreate
from app.schemas.rule import RuleCondition, RuleSchema
from app.schemas.simulation import ApplicantRecord
from app.schemas.validation import FindingCategory
from app.services import document_service, rag_rule_service, version_service
from app.services.conflict_detector import validate_rules
from app.services.embedding_service import EmbeddingService
from app.services.rag_service import RagService
from app.services.rule_engine import evaluate_applicant
from app.services.rule_translator import RuleTranslator
from app.services.vector_store import ChromaVectorStore


SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_banking_policies PDF"


def _deterministic_embed(texts: list[str]) -> list[list[float]]:
    keywords = ["gold", "silver", "collateral", "ltv", "cibil", "foir", "income", "nbfc"]
    out: list[list[float]] = []
    for t in texts:
        tl = t.lower()
        vec = [float(tl.count(kw)) + 0.05 for kw in keywords]
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        out.append([v / norm for v in vec])
    return out


def _setup_db(tmp_path: Path):
    db_file = tmp_path / "phase5.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    return Session


def _make_applicant(**overrides) -> ApplicantRecord:
    base = {
        "applicant_id": "APP-P5-001",
        "employment_type": "salaried",
        "monthly_income": 60000.0,
        "cibil_score": 780,
        "monthly_emi": 15000.0,
        "monthly_obligations": 5000.0,
        "foir": 33.33,
        "requested_loan_amount": 300000.0,
        "employment_months": 36,
        "is_synthetic": True,
    }
    base.update(overrides)
    return ApplicantRecord(**base)


def test_rag_candidate_generation_preserves_provenance_and_requires_manual_approval(tmp_path):
    Session = _setup_db(tmp_path)
    db = Session()
    try:
        pdf_doc = pymupdf.open()
        p1 = pdf_doc.new_page()
        p1.insert_text(
            (72, 72),
            "Chapter I - Credit Policy\n\n12. Approve salaried applicants with CIBIL above 750 and FOIR below 45%.",
        )
        pdf_doc.set_toc([[1, "Chapter I - Credit Policy", 1]])
        doc_summary = document_service.ingest_pdf_bytes(
            db, "bank_credit_demo.pdf", pdf_doc.tobytes(), storage_dir=tmp_path / "docs"
        )

        mock_embedder = MagicMock(spec=EmbeddingService)
        mock_embedder.model = "nomic-embed-text"
        mock_embedder.embed_texts.side_effect = _deterministic_embed
        mock_embedder.embed_query.side_effect = lambda q: _deterministic_embed([q])[0]

        rag = RagService(
            embedding_service=mock_embedder,
            vector_store=ChromaVectorStore(persist_dir=tmp_path / "chroma"),
        )
        rag.index_document(db, doc_summary.id)

        policy = version_service.create_policy(db, PolicyCreate(name="Phase 5 Policy"))

        mock_ollama = MagicMock()
        mock_ollama.model = "qwen3.5:2b"
        llm_payload = {
            "rules": [
                {
                    "rule_id": "RULE-RAG-001",
                    "rule_name": "Salaried CIBIL & FOIR Gate",
                    "description": "Approve salaried applicants with CIBIL > 750 and FOIR < 45%",
                    "condition_explanation": "Requires salaried, CIBIL > 750, and FOIR < 45%.",
                    "priority": 10,
                    "logical_operator": "AND",
                    "action": "APPROVE",
                    "enabled": True,  # Even if LLM says enabled=True, service must force False until approved!
                    "conditions": [
                        {"field": "employment_type", "operator": "equals", "value": "salaried"},
                        {"field": "cibil_score", "operator": "greater_than", "value": 750},
                        {"field": "foir", "operator": "less_than", "value": 45},
                    ],
                }
            ],
            "ambiguities": [],
            "unknown_fields": [],
            "clarification_needed": False,
            "clarification_questions": [],
        }
        mock_ollama.generate_structured_json.return_value = (llm_payload, json.dumps(llm_payload))
        translator = RuleTranslator(ollama_service=mock_ollama)

        gen_res = rag_rule_service.generate_candidate_rules_from_rag(
            db,
            policy_id=policy.id,
            query="salaried CIBIL above 750 FOIR below 45",
            top_k=1,
            rag_service=rag,
            translator=translator,
        )

        assert len(gen_res.retrieved_evidence) == 1
        assert len(gen_res.translation.rules) == 1
        cand = gen_res.translation.rules[0]

        # 1. Manual approval requirement enforced
        assert cand.enabled is False
        assert cand.metadata["approval_status"] == "pending_review"
        assert cand.metadata["rag_grounded"] is True

        # 2. Full provenance preserved
        prov = cand.metadata["provenance"]
        assert prov["source_document_id"] == doc_summary.id
        assert prov["source_document_name"] == "bank_credit_demo.pdf"
        assert prov["source_page"] == 1
        assert prov["source_section"] == "Chapter I - Credit Policy"
        assert prov["source_clause"] == "12."
        assert "source_chunk_id" in prov and prov["source_chunk_id"]

        # 3. Unapproved rule CANNOT execute in deterministic rule engine or pass validation
        unapproved_exec = evaluate_applicant([cand], _make_applicant())
        assert unapproved_exec.final_outcome == "NO_MATCH"
        assert unapproved_exec.is_unmatched is True

        val_report = validate_rules([cand])
        assert val_report.is_valid is False
        assert any(f.category == FindingCategory.UNAPPROVED_RAG_RULE for f in val_report.findings)

        # 4. Explicit manual approval enables rule & preserves provenance
        updated_policy = rag_rule_service.approve_candidate_rules(
            db, policy_id=policy.id, rules=[cand], actor="reviewer@bank.local"
        )
        assert len(updated_policy.draft_rules) == 1
        approved_rule = updated_policy.draft_rules[0]
        assert approved_rule.enabled is True
        assert approved_rule.metadata["approval_status"] == "approved"
        assert approved_rule.metadata["approved_by"] == "reviewer@bank.local"

        # 5. Validated & published version compatibility + conflict detection
        val_ok = version_service.validate_policy_draft(db, policy.id)
        assert val_ok.is_valid is True
        published = version_service.publish_policy(db, policy.id, change_summary="Approved RAG rule v1")
        assert published.version_number == 1

        # 6. Execute & audit decision with evidence traceability
        exp, audit_rec = rag_rule_service.execute_and_audit_decision(
            db, policy_id=policy.id, applicant=_make_applicant(), version_number=1
        )
        assert exp.final_outcome == "APPROVE"
        assert exp.winning_rule_id == "RULE-RAG-001"
        assert len(exp.evidence_references) == 1
        assert exp.evidence_references[0]["source_document_name"] == "bank_credit_demo.pdf"
        assert exp.evidence_references[0]["source_page"] == 1

        assert audit_rec.policy_id == policy.id
        assert audit_rec.policy_version == 1
        assert audit_rec.final_outcome == "APPROVE"
        assert audit_rec.rules_manually_approved is True
        assert len(audit_rec.evidence_references) == 1
        assert "applicant_id" not in audit_rec.sanitized_input  # only evaluation attributes

        # 7. NO_MATCH remains NO_MATCH (never converted to APPROVE/REJECT)
        no_match_exp, no_match_rec = rag_rule_service.execute_and_audit_decision(
            db,
            policy_id=policy.id,
            applicant=_make_applicant(applicant_id="APP-P5-002", cibil_score=650),
            version_number=1,
        )
        assert no_match_exp.final_outcome == "NO_MATCH"
        assert no_match_rec.final_outcome == "NO_MATCH"

        records = rag_rule_service.list_decision_records(db, policy.id)
        assert len(records) == 2
    finally:
        db.close()


def test_rag_rejects_unsupported_concepts_and_fabricated_thresholds(tmp_path):
    Session = _setup_db(tmp_path)
    db = Session()
    try:
        pdf_doc = pymupdf.open()
        pdf_doc.new_page().insert_text(
            (72, 72),
            "1. Reject applicants with overdue amount above INR 50,000 and age above 65.",
        )
        doc_summary = document_service.ingest_pdf_bytes(
            db, "unsupported_policy.pdf", pdf_doc.tobytes(), storage_dir=tmp_path / "docs"
        )
        mock_embedder = MagicMock(spec=EmbeddingService)
        mock_embedder.model = "nomic-embed-text"
        mock_embedder.embed_texts.side_effect = _deterministic_embed
        mock_embedder.embed_query.side_effect = lambda q: _deterministic_embed([q])[0]

        rag = RagService(
            embedding_service=mock_embedder,
            vector_store=ChromaVectorStore(persist_dir=tmp_path / "chroma_unsup"),
        )
        rag.index_document(db, doc_summary.id)
        policy = version_service.create_policy(db, PolicyCreate(name="Unsupported Check"))

        mock_ollama = MagicMock()
        mock_ollama.model = "qwen3.5:2b"
        llm_payload = {
            "rules": [
                {
                    "rule_id": "RULE-BAD",
                    "rule_name": "Age Reject",
                    "description": "Reject age > 65",
                    "condition_explanation": "Uses unsupported age field",
                    "priority": 10,
                    "logical_operator": "AND",
                    "action": "REJECT",
                    "enabled": True,
                    "conditions": [{"field": "age", "operator": "greater_than", "value": 65}],
                }
            ],
            "ambiguities": [],
            "unknown_fields": ["age"],
            "clarification_needed": True,
            "clarification_questions": ["Field 'age' is unsupported."],
        }
        mock_ollama.generate_structured_json.return_value = (llm_payload, json.dumps(llm_payload))
        translator = RuleTranslator(ollama_service=mock_ollama)

        res = rag_rule_service.generate_candidate_rules_from_rag(
            db, policy.id, query="overdue and age", top_k=1, rag_service=rag, translator=translator
        )
        assert res.translation.clarification_needed is True
        assert "age" in res.translation.unknown_fields
        assert "overdue_amount" in res.translation.unsupported_concepts
    finally:
        db.close()


def test_end_to_end_real_banking_pdf_chunk_to_deterministic_engine_and_audit(tmp_path):
    """End-to-end test using an actual ingested RBI PDF from sample_banking_policies PDF/."""
    pdf_path = SAMPLE_DIR / "nbfc_responsible_business.pdf"
    if not pdf_path.exists():
        pytest.skip("Sample PDF nbfc_responsible_business.pdf not found")

    Session = _setup_db(tmp_path)
    db = Session()
    try:
        doc_summary = document_service.ingest_pdf_bytes(
            db, pdf_path.name, pdf_path.read_bytes(), storage_dir=tmp_path / "real_docs"
        )
        # Retrieve an actual chunk from page 7 (Fair Practices Code / Loan appraisal)
        p7_chunks = document_service.list_document_chunks(db, doc_summary.id, page_number=7)
        assert len(p7_chunks) >= 1
        target_chunk = p7_chunks[0]

        policy = version_service.create_policy(db, PolicyCreate(name="RBI NBFC Fair Practices Demo"))

        mock_ollama = MagicMock()
        mock_ollama.model = "qwen3.5:2b"
        llm_payload = {
            "rules": [
                {
                    "rule_id": "RULE-RBI-001",
                    "rule_name": "NBFC Appraisal Referral Gate",
                    "description": "Refer applications with FOIR > 50% for manual appraisal review.",
                    "condition_explanation": "Checks foir > 50 grounded in RBI Fair Practices Code.",
                    "priority": 10,
                    "logical_operator": "AND",
                    "action": "REFER",
                    "enabled": True,
                    "conditions": [{"field": "foir", "operator": "greater_than", "value": 50}],
                }
            ],
            "ambiguities": [],
            "unknown_fields": [],
            "clarification_needed": False,
            "clarification_questions": [],
        }
        mock_ollama.generate_structured_json.return_value = (llm_payload, json.dumps(llm_payload))
        translator = RuleTranslator(ollama_service=mock_ollama)

        gen = rag_rule_service.generate_candidate_rules_from_rag(
            db,
            policy_id=policy.id,
            query="NBFC loan appraisal terms and conditions",
            chunk_ids=[target_chunk.id],
            translator=translator,
        )
        assert gen.retrieved_evidence[0].document_name == "nbfc_responsible_business.pdf"
        assert gen.retrieved_evidence[0].page_number == 7
        cand = gen.translation.rules[0]
        assert cand.enabled is False

        rag_rule_service.approve_candidate_rules(db, policy.id, [cand], actor="compliance@nbfc.local")
        version_service.validate_policy_draft(db, policy.id)
        version_service.publish_policy(db, policy.id, change_summary="RBI NBFC v1")

        exp, rec = rag_rule_service.execute_and_audit_decision(
            db,
            policy_id=policy.id,
            applicant=_make_applicant(foir=58.0),
            version_number=1,
        )
        assert exp.final_outcome == "REFER"
        assert exp.evidence_references[0]["source_document_name"] == "nbfc_responsible_business.pdf"
        assert exp.evidence_references[0]["source_page"] == 7
        assert rec.final_outcome == "REFER"
        assert rec.rules_manually_approved is True
    finally:
        db.close()


def test_phase5_api_endpoints_end_to_end(tmp_path, monkeypatch):
    Session = _setup_db(tmp_path)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(document_service, "DOCUMENTS_DIR", tmp_path / "api_p5_docs")
    client = TestClient(app)
    try:
        pdf_doc = pymupdf.open()
        pdf_doc.new_page().insert_text((72, 72), "1. Reject if monthly income is below 20000.")
        up = client.post(
            "/api/documents/upload",
            files={"file": ("income_policy.pdf", pdf_doc.tobytes(), "application/pdf")},
        )
        doc_id = up.json()["id"]
        chunks = client.get(f"/api/documents/{doc_id}/chunks").json()
        chunk_id = chunks[0]["id"]

        pol = client.post("/api/policies", json={"name": "API P5 Policy"}).json()
        pid = pol["id"]

        mock_llm_payload = {
            "rules": [
                {
                    "rule_id": "RULE-INC-001",
                    "rule_name": "Min Income Reject",
                    "description": "Reject monthly income < 20000",
                    "condition_explanation": "monthly_income < 20000",
                    "priority": 10,
                    "logical_operator": "AND",
                    "action": "REJECT",
                    "enabled": True,
                    "conditions": [{"field": "monthly_income", "operator": "less_than", "value": 20000}],
                }
            ],
            "ambiguities": [],
            "unknown_fields": [],
            "clarification_needed": False,
            "clarification_questions": [],
        }

        with patch(
            "app.services.ollama_service.OllamaService.generate_structured_json",
            return_value=(mock_llm_payload, json.dumps(mock_llm_payload)),
        ):
            gen_resp = client.post(
                f"/api/policies/{pid}/generate-from-rag",
                json={"query": "minimum income 20000", "chunk_ids": [chunk_id]},
            )
        assert gen_resp.status_code == 200
        cand_rules = gen_resp.json()["translation"]["rules"]
        assert cand_rules[0]["enabled"] is False

        app_resp = client.post(
            f"/api/policies/{pid}/approve-rules",
            json={"rules": cand_rules, "append_to_existing": True},
        )
        assert app_resp.status_code == 200
        assert app_resp.json()["draft_rules"][0]["enabled"] is True

        exec_resp = client.post(
            "/api/decisions/execute",
            json={
                "policy_id": pid,
                "applicant": _make_applicant(monthly_income=15000).model_dump(),
            },
        )
        assert exec_resp.status_code == 200
        data = exec_resp.json()
        assert data["explanation"]["final_outcome"] == "REJECT"
        assert data["audit_record"]["final_outcome"] == "REJECT"
        assert data["audit_record"]["evidence_references"][0]["source_document_name"] == "income_policy.pdf"

        recs = client.get(f"/api/policies/{pid}/decision-records").json()
        assert len(recs) == 1
    finally:
        app.dependency_overrides.clear()
