<div align="center">

# Rule Whisperer

### RAG-Grounded Policy Intelligence & Deterministic Lending Decision Workbench

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-TypeScript-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![SQLite](https://img.shields.io/badge/SQLite-SQLAlchemy_2.0-003B57?style=for-the-badge&logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-Vector_Store-FF6F00?style=for-the-badge)](https://www.trychroma.com/)
[![Ollama](https://img.shields.io/badge/Ollama-qwen3.5%3A2b_%2B_nomic--embed--text-111827?style=for-the-badge)](https://ollama.com/)
[![Tests](https://img.shields.io/badge/Tests-93_Unit%2FAPI_%2B_2_Live_Passed-287C79?style=for-the-badge)](#12-verified-test-and-build-results)

**Convert banking policy PDFs and natural-language rules into schema-validated, conflict-checked, human-approved, and deterministically executable decision policies — with full page-level provenance and fail-closed collateral safety.**

[Architecture](#-3-system-architecture) • [RAG Pipeline](#-4-pdf-ingestion-and-hybrid-rag-pipeline) • [Security & LTV](#-7-collateral-ownership-and-ltv-safety-architecture) • [Quick Start](#-9-installation-and-execution) • [API Reference](#-10-api-reference) • [Screenshots](#-11-workbench-screenshots)

</div>

---

> [!IMPORTANT]
> **Demonstration & Security Scope:** Loan underwriting (`loan_approval`) is used as the demonstration domain with synthetic applicant records (`is_synthetic = True`). Rule Whisperer is a **local single-workspace engineering prototype** — it does **not** include user authentication, multi-user RBAC, or production deployment infrastructure. Unauthenticated collateral verification mutation endpoints (`POST` / `PATCH /api/collateral-verifications`) intentionally fail closed with `403 Forbidden`.

---

## 1. What Rule Whisperer Solves

Financial and operational policies are routinely trapped inside multi-page regulatory PDFs, spreadsheets, and hardcoded `if/else` branches. That creates recurring engineering and compliance failures:

| Problem | How Rule Whisperer Addresses It |
| :--- | :--- |
| **Policy-to-Code Drift** | Extracts clauses from uploaded PDFs with page/section/clause provenance and translates them into structured JSON rules via local LLM (`qwen3.5:2b`). |
| **Non-Deterministic AI Risk** | The LLM **never** evaluates applicants or issues `APPROVE`/`REJECT` decisions. All decisions execute in a pure Python deterministic engine (`rule_engine.py`, zero `eval()`). |
| **Silent Rule Conflicts** | Static analysis (`conflict_detector.py`) catches missing conditions, invalid operators, equal-priority contradictions, overlaps, and unreachable rules before publishing. |
| **Unapproved AI Output** | Every RAG-proposed rule is created with `enabled = False` and `approval_status = "pending_review"`. Editing an approved rule invalidates prior approval. |
| **Unsafe LTV / Collateral Spoofing** | Server-side LTV calculation, fail-closed collateral & ownership verification, and non-auto-approving Clause 19 LTV gates prevent client-side bypasses. |

---

## 2. Why RAG & Why the LLM Never Makes Decisions

### Why Local RAG?
- Regulatory circulars (such as the 4 included RBI banking PDFs) span dozens of pages. Stuffing full PDFs into a 2B local model overflows context budgets and increases hallucination.
- Local **PyMuPDF + `nomic-embed-text` + ChromaDB** retrieves only the highest-signal chunks using hybrid scoring (dense cosine similarity + lexical/section-heading overlap − Table-of-Contents dot-leader penalty), while keeping banking documents 100% local.

### Strict Separation of Responsibilities
1. **RAG** retrieves verifiable policy excerpts (`document_id`, `document_name`, `page_number`, `section_heading`, `clause_ref`, `chunk_id`).
2. **LLM (`qwen3.5:2b`)** proposes candidate JSON rules grounded strictly in retrieved evidence and flags unsupported concepts (`unsupported_concepts`, `ambiguities`, `clarification_needed`).
3. **Human Reviewer** inspects, edits, and explicitly approves rules (`POST /api/policies/{id}/approve-rules`).
4. **Deterministic Python Engine** evaluates approved rules in ascending integer priority order and writes an immutable `DecisionRecord` with condition-level explanations.

---

## 3. System Architecture

### High-Level Component Architecture

```mermaid
flowchart TB
    subgraph Client["Frontend Workbench (React + TypeScript + Vite + Tailwind)"]
        UI_Dash["Dashboard & Policy Workspace"]
        UI_RAG["Banking Policy Search & Approval"]
        UI_Table["Decision Table & Conflict Inspector"]
        UI_Flow["Visual Rule Flow (reactflow)"]
        UI_Sim["Applicant Simulator & Decision Explanation"]
    end

    subgraph API["FastAPI Backend (backend/app/api/routes.py)"]
        R_Pol["Policies & Versioning"]
        R_Doc["PDF Upload & Inspection"]
        R_RAG["RAG Search & Rule Approval"]
        R_Dec["Decision Explain & Execute"]
        R_Col["Collateral Verification (Fail-Closed 403)"]
    end

    subgraph Services["Domain & AI Services"]
        S_Doc["DocumentService (PyMuPDF)"]
        S_Emb["EmbeddingService (nomic-embed-text)"]
        S_RAG["RagService (Hybrid Retrieval)"]
        S_Trans["RuleTranslator (qwen3.5:2b)"]
        S_Conf["ConflictDetector (Static Analysis)"]
        S_Eng["RuleEngine & ExplanationService"]
        S_Trust["Collateral & Ownership Trust Boundary"]
    end

    subgraph Storage["Local Persistence"]
        DB[("SQLite (PRAGMA foreign_keys=ON)")]
        Chroma[("ChromaDB (HNSW Cosine)")]
        Files[("data/documents/ (Uploaded PDFs)")]
    end

    Client -->|"REST / JSON (/api/*)"| API
    R_Doc --> S_Doc --> Files
    S_Doc --> DB
    R_RAG --> S_RAG --> S_Emb
    S_RAG --> Chroma
    R_RAG --> S_Trans
    R_Pol --> S_Conf --> DB
    R_Dec --> S_Trust --> DB
    R_Dec --> S_Eng --> DB
```

### End-to-End PDF-to-Decision Lifecycle

```mermaid
flowchart LR
    A["1. Upload PDF"] --> B["2. PyMuPDF Page Extraction & Chunking"]
    B --> C["3. nomic-embed-text + ChromaDB Index"]
    C --> D["4. Hybrid Search + Citations"]
    D --> E["5. qwen3.5:2b Candidate Rule Draft"]
    E --> F{"6. Pydantic & Domain Schema Check"}
    F -->|"enabled=False, pending_review"| G["7. Human Review & Approval"]
    G -->|"enabled=True, approved"| H["8. Conflict Detector & Publish"]
    H --> I["9. Immutable PolicyVersion"]
    I --> J["10. Deterministic Engine + DecisionRecord"]
```

### Database Schema (`erDiagram`)

```mermaid
erDiagram
    POLICY ||--o{ POLICY_VERSION : "publishes"
    POLICY ||--o{ POLICY_AUDIT_LOG : "records"
    POLICY ||--o{ DECISION_RECORD : "audits"
    POLICY_DOCUMENT ||--o{ DOCUMENT_PAGE : "contains"
    POLICY_DOCUMENT ||--o{ DOCUMENT_CHUNK : "splits into"
    COLLATERAL_VERIFICATION ||--o{ COLLATERAL_VERIFICATION_AUDIT : "logs attempts"

    POLICY {
        string id PK
        string name
        json draft_rules
        boolean is_draft_validated
        string fallback_action
        int published_version
    }
    POLICY_VERSION {
        string id PK
        string policy_id FK
        int version_number
        json rules
        string fallback_action
    }
    DECISION_RECORD {
        string id PK
        string policy_id FK
        int policy_version
        string applicant_id
        json sanitized_input
        string final_outcome
        boolean rules_manually_approved
        json evidence_references
    }
    POLICY_DOCUMENT {
        string id PK
        string filename
        string content_sha256
        int page_count
        int chunk_count
        string extraction_status
    }
    COLLATERAL_VERIFICATION {
        string id PK "CV-128bit-hex"
        string applicant_id
        string collateral_type
        float appraised_value
        string verification_status
        string verified_by
        boolean ownership_declared
        string ownership_verification_status
        string ownership_verified_by
    }
```

---

## 4. PDF Ingestion & Hybrid RAG Pipeline

The PDF ingestion pipeline transforms banking policy documents into structured, searchable knowledge chunks. It combines document validation, page-level text extraction, incremental vector indexing, and hybrid retrieval to improve the relevance and traceability of retrieved policy clauses.

### Architecture Overview

```mermaid
flowchart TD
    A[Banking Policy PDF] --> B[PDF Validation]
    B --> C[SHA-256 Document Hash]
    C --> D[PyMuPDF Text Extraction]
    D --> E[Section & Clause Detection]
    E --> F[Structured DocumentChunks]
    F --> G[SQLite Storage]
    F --> H[Content Hash Check]
    H -->|New or Changed| I[Embedding Generation]
    I --> J[ChromaDB Vector Index]
    H -->|Unchanged| K[Skip Re-embedding]
    J --> L[Hybrid Retrieval]
    L --> M[Ranked Policy Chunks]
```

### 4.1 Document Validation and Ingestion

**Implementation:** `document_service.py`

The ingestion layer validates and processes source PDFs before making their contents available for retrieval.

- **PDF Validation:** Checks PDF magic bytes and document structure to reject invalid or malformed files.
- **Document Deduplication:** Computes a SHA-256 hash to identify previously ingested documents.
- **Original File Storage:** Preserves uploaded PDF files under `data/documents/`.
- **Text Extraction:** Uses PyMuPDF to extract text page-by-page while retaining page references.
- **Structured Chunking:** Generates `DocumentChunk` records with page, section, and clause metadata to maintain document context and source traceability.

### 4.2 Incremental Vector Indexing

**Implementation:** `rag_service.py`, `vector_store.py`

Extracted document chunks are converted into vector embeddings and synchronized with ChromaDB.

- **Context Enrichment:** Prepends verified `Section:` and `Clause:` headers to chunk content before embedding. This provides additional structural context to the embedding model.
- **Embedding Generation:** Uses `nomic-embed-text` to generate semantic vector representations of document chunks.
- **Content-Based Deduplication:** Uses `content_hash` to detect unchanged chunks and avoid unnecessary embedding generation.
- **Index Synchronization:** Compares indexed chunks with the current SQLite records and removes stale chunk IDs from ChromaDB when document content changes.
- **Storage Consistency:** Keeps the SQLite document records and ChromaDB vector index synchronized during document re-ingestion.

### 4.3 Hybrid Retrieval and Scoring

**Implementation:** `_compute_hybrid_score()`

Pure semantic retrieval can return chunks that are conceptually related but lack the exact policy terminology or section context required by a query.

To address this, the pipeline combines dense vector similarity with lexical and structural coverage.

The final hybrid score is calculated as:

$$
\text{Score} =
\min\left(1,\max\left(0,\,
0.82D + 0.18(0.65T + 0.35S) - P
\right)\right)
$$


Where:

| Variable | Description |
|---|---|
| \(D\) | Dense cosine similarity from vector retrieval |
| \(T\) | Text coverage score |
| \(S\) | Section coverage score |
| \(P\) | Table-of-Contents penalty |
| \(0.82\) | Weight assigned to dense semantic similarity |
| \(0.18\) | Weight assigned to lexical and structural coverage |

**Scoring Breakdown:**

1. **Semantic Similarity (82%):** Measures how closely the retrieved chunk's embedding matches the query.
2. **Text Coverage (11.7%):** Contributes 65% of the 18% lexical and structural scoring component.
3. **Section Coverage (6.3%):** Contributes the remaining 35%, rewarding matches with relevant section context.
4. **TOC Penalty:** Subtracts `0.15` from chunks identified as Table-of-Contents entries using dot-leader patterns such as `......`.
5. **Score Clamping:** Restricts the final score to the range `[0, 1]`.

**Retrieval Filtering:**

- Uses a configurable `rag_min_similarity` threshold, with a default value of `0.25`.
- Discards results scoring below this threshold instead of returning weakly relevant matches.
- Ranks the remaining chunks using their final hybrid scores.

This approach prioritizes semantically relevant policy clauses while incorporating document terminology and structural context into retrieval.

### Included Sample Banking Policy PDFs (`sample_banking_policies PDF/`)

| File | Regulatory Scope |
| :--- | :--- |
| `commercial_bank_credit.pdf` | Commercial Bank Credit Facilities Directions |
| `nbfc_credit_facilities.pdf` | NBFC Credit Facilities Rules & Restrictions |
| `nbfc_responsible_business.pdf` | NBFC Responsible Business Conduct & Fair Practices |
| `Lending Against Gold and Silver Collateral.pdf` | RBI (Lending Against Gold and Silver Collateral) Directions, 2025 |

---

## 5. Human Approval & Deterministic Engine

- **Pending/Rejected Gate**: RAG-generated rules enter as `enabled = False`, `metadata.approval_status = "pending_review"`. They cannot execute or be published until explicitly approved via `POST /api/policies/{id}/approve-rules`.
- **Tamper Invalidation**: Modifying an approved rule via `PUT /api/policies/{id}` automatically resets `approval_status = "pending_review"` and `enabled = False` unless performed through the explicit approval path.
- **Priority & Conflict Semantics (`domain.py`, `rule_engine.py`)**:
  - Lower integer `priority` executes first (e.g., `10` beats `20`).
  - Equal-priority matching rules with contradictory actions trigger `MANUAL_REVIEW` (`conflict_detected = True`).
  - Zero matching rules set `is_unmatched = True` and apply `FallbackAction` (`NO_MATCH`, `MANUAL_REVIEW`, or `REFER`) — never automatic `APPROVE` or `REJECT`.

---

## 6. Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python 3.11+, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2.0, httpx |
| **Database & Vectors** | SQLite (`data/rule_whisperer.db`), ChromaDB (`data/chroma/`, `hnsw:space: cosine`) |
| **Document & AI** | PyMuPDF (`pymupdf`), Ollama (`qwen3.5:2b`, `nomic-embed-text`) |
| **Frontend** | React 18, TypeScript, Vite 6, Tailwind CSS, `reactflow`, `lucide-react` |
| **Testing** | Pytest, FastAPI `TestClient` |

---

## 7. Collateral, Ownership, and LTV Safety Architecture

Implemented strictly per *RBI (Lending Against Gold and Silver Collateral) Directions, 2025*:

```mermaid
sequenceDiagram
    participant Client as Untrusted Decision Request
    participant API as /api/decisions/execute
    participant Trust as resolve_applicant_with_collateral_trust
    participant DB as SQLite (CollateralVerificationRecord)
    participant Engine as Deterministic RuleEngine

    Client->>API: applicant + optional collateral_verification_id
    API->>Trust: Strip client collateral_eligible / verified_by / ownership_verification_status
    alt No collateral_verification_id
        Trust-->>Engine: collateral_eligible=False, status="unverified"
        Engine-->>Client: REFER (CL19-COL-NOT-VERIFIED)
    else collateral_verification_id provided
        Trust->>DB: Lookup 128-bit CV-... record
        alt Value mismatch OR ownership unverified/doubtful OR prohibited/unsupported type
            Trust->>DB: Audit VALUE_MISMATCH_DETECTED / OWNERSHIP_UNVERIFIED_OR_DOUBTFUL
            Trust-->>Engine: Fail closed (collateral_eligible=False)
            Engine-->>Client: REFER
        else Verified eligible collateral + verified ownership
            Trust->>Trust: Compute LTV = round((loan / appraised_value) * 100, 2)
            Trust-->>Engine: Pass authoritative appraised_value & ltv_ratio
            Engine-->>Client: LTV > tier (85/80/75%) -> REFER | Compliant -> Downstream Eligibility Rules
        end
    end
```

- **LTV Tiers (Paragraph 19, Consumption Loans)**: `<= ₹2.5L` max `85%`, `> ₹2.5L & <= ₹5L` max `80%`, `> ₹5L` max `75%`. Compliant LTV **never** auto-approves; it only passes the LTV gate so credit-eligibility rules evaluate.
- **Collateral Classification (`classify_collateral_type`)**:
  - `eligible` (Paragraph 6(iv)): `gold_jewellery`, `gold_ornaments`, `gold_coins`, `silver_jewellery`, `silver_ornaments`, `silver_coins`.
  - `prohibited` (Paragraphs 6(x) & 12(ii)): `primary_gold`, `primary_silver`, `primary_gold_bullion`, `primary_silver_bullion`, `gold_etf`, `gold_mutual_fund`.
  - `unsupported`: Other asset types (e.g., `real_estate`, `vehicle_rc`, `equity_shares`) — never treated as verified eligible gold/silver collateral.
- **Ownership Verification (Paragraph 13)**: `ownership_declared=True` alone is insufficient; `ownership_verification_status == "verified"` and `ownership_verified_by` on a server-side `CollateralVerificationRecord` are required.

---

## 8. Repository Structure

```text
Rule Whisperer/
├── backend/
│   ├── app/
│   │   ├── api/routes.py                  # 31 FastAPI REST endpoints
│   │   ├── core/config.py & domain.py     # Settings, field specs, RBI collateral classification
│   │   ├── database/session.py            # SQLite engine (PRAGMA foreign_keys=ON) & migrations
│   │   ├── models/                        # policy.py, document.py, collateral.py
│   │   ├── schemas/                       # Pydantic schemas & collateral trust boundary
│   │   └── services/                      # RAG, PyMuPDF, Ollama, translator, engine, audits
│   └── tests/                             # 93 unit/API/security tests + 2 live integration tests
├── frontend/
│   └── src/
│       ├── components/                    # Workspace, BankingPolicySearch, DecisionTable, Flow, Simulator
│       ├── services/api.ts                # Typed REST client
│       └── types/index.ts                 # TypeScript domain types
├── sample_banking_policies PDF/           # 4 sample RBI banking policy PDFs
├── docs/screenshots/                      # UI workbench screenshots
├── .env.example                           # Environment template
├── requirements.txt                       # Python dependencies
└── README.md
```

---

## 9. Installation and Execution

### Prerequisites
- **Python 3.11+** (tested on Python 3.14)
- **Node.js 18+** and `npm`
- **Ollama** installed locally ([ollama.com](https://ollama.com))

### Step 1: Pull Local Ollama Models
| Model | Role | Approximate Download Size |
| :--- | :--- | :--- |
| `qwen3.5:2b` | Structured NL-to-JSON rule translation | ~2.7 GB |
| `nomic-embed-text` | Local PDF chunk & query embeddings | ~274 MB |

```bash
ollama pull qwen3.5:2b
ollama pull nomic-embed-text
```

### Step 2: Backend Setup & Startup
```bash
python -m venv backend/.venv
# Windows PowerShell:
backend\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source backend/.venv/bin/activate

pip install -r requirements.txt
cp .env.example .env

# Starts FastAPI on http://127.0.0.1:8000 (auto-initializes SQLite & ChromaDB)
uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

### Step 3: Frontend Setup & Startup
```bash
cd frontend
npm install
npm run dev
```
Open `http://127.0.0.1:5173` in your browser.

---

## 10. API Reference

Interactive Swagger/OpenAPI docs: `http://127.0.0.1:8000/docs`

| Group | Method & Path | Purpose |
| :--- | :--- | :--- |
| **Health & Schema** | `GET /api/health`, `GET /api/domain/schema` | Live DB/Ollama health & supported `APPLICANT_FIELD_SPECS` |
| **Policies** | `POST /api/policies`, `GET /api/policies`, `GET /api/policies/{id}`, `PUT /api/policies/{id}` | Create, list, inspect, and update policy drafts |
| **AI & Validation** | `POST /api/policies/{id}/generate-rules`, `POST /api/policies/{id}/validate` | Translate NL rules & run static conflict/reachability checks |
| **Governance** | `POST /api/policies/{id}/publish`, `GET /api/policies/{id}/versions`, `POST /api/policies/{id}/restore`, `POST /api/policies/{id}/compare`, `GET /api/policies/{id}/audit-logs` | Immutable snapshots, version restore, same-seed diff, audit logs |
| **Simulation & Decisions** | `POST /api/policies/{id}/simulate`, `GET /api/policies/{id}/simulate/export`, `POST /api/decisions/explain`, `POST /api/decisions/execute`, `GET /api/policies/{id}/decision-records` | Synthetic cohort simulation, CSV export, condition-level explanation, audited execution |
| **PDF & RAG** | `POST /api/documents/upload`, `GET /api/documents`, `GET /api/documents/{id}`, `GET /api/documents/{id}/pages`, `GET /api/documents/{id}/chunks` | Upload & inspect PDFs, pages, and chunks |
| **Vector Search & Approval** | `GET /api/rag/status`, `POST /api/rag/index/{id}`, `POST /api/rag/index-all`, `POST /api/rag/search`, `POST /api/policies/{id}/generate-from-rag`, `POST /api/policies/{id}/approve-rules` | Index into ChromaDB, hybrid search, draft grounded rules, manual approval |
| **Collateral (Fail-Closed)** | `POST /api/collateral-verifications`, `PATCH /api/collateral-verifications/{id}` | Returns `403 Forbidden` until authenticated officer/assayer RBAC exists |

---

## 11. Workbench Screenshots

| View | Preview |
| :--- | :--- |
| **Policy Workspace & NL Translator** | ![Policy Workspace](docs/screenshots/policy-workspace.png) |
| **Visual Decision Rule Flow (`reactflow`)** | ![Visual Rule Flow](docs/screenshots/visual-rule-flow.png) |
| **Settings, Local AI & Schema (23 Fields)** | ![Settings and AI Status](docs/screenshots/settings-ai-status.jpg) |
| **Dashboard Overview** | ![Rule Whisperer Dashboard](docs/screenshots/dashboard.png) |
| **Decision Rule Table** | ![Decision Rule Table](docs/screenshots/decision-table.png) |
| **OpenAPI / Swagger Docs (`/docs`)** | ![OpenAPI Docs](docs/screenshots/openapi-docs.png) |
| **Health Endpoint (`/api/health`)** | ![Health Endpoint JSON](docs/screenshots/health-api.png) |
<img width="1882" height="847" alt="image" src="https://github.com/user-attachments/assets/c6ab769c-2332-4d38-8a46-c000daf34478" />


---

## 12. Verified Test and Build Results

| Suite | Command | Result |
| :--- | :--- | :--- |
| **Backend Unit, API & Security** | `backend\.venv\Scripts\python.exe -m pytest backend/tests -v --ignore=backend/tests/test_ollama_integration.py --ignore=backend/tests/test_phase4_rag_integration.py` | **93 passed, 0 failed, 0 skipped** (`11.63s`) |
| **Live Ollama & RAG Integration** | `backend\.venv\Scripts\python.exe -m pytest backend/tests/test_ollama_integration.py backend/tests/test_phase4_rag_integration.py -v` | **2 passed, 0 failed, 0 skipped** (`317.93s`) |
| **Frontend Typecheck & Build** | `cd frontend && npx tsc --noEmit && npm run build` | **Exited with code 0** (`tsc -b && vite build`, `3.80s`) |

---

## 13. Known Limitations & Planned Future Work

| Area | Current State (Implemented) | Planned Future Work (Not Yet Implemented) |
| :--- | :--- | :--- |
| **Authentication & RBAC** | Local `DEFAULT_USER` audit label only; collateral mutation endpoints fail closed (`403`). | OAuth2/JWT authentication, officer/assayer RBAC, two-person approval. |
| **Storage & Tenancy** | Single-tenant local SQLite + local ChromaDB. | Multi-tenant PostgreSQL + Alembic + Row-Level Security. |
| **Local CPU Inference** | `qwen3.5:2b` translation (~30–80s) & 4-PDF indexing (~4–5 min) on CPU. | GPU acceleration or configurable external/VPC LLM provider adapters. |
| **RBI Gold/Silver Coverage** | Clause 19 LTV tiers, Para 6(iv) eligible types, Para 12(ii) prohibitions, Para 13 ownership verification. | Para 16 weight caps (`1 kg` gold / `10 kg` silver ornaments; `50g`/`500g` coins) & Para 15 `12`-month bullet-loan tenor caps. |
