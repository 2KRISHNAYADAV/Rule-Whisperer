# Rule Whisperer

**Rule Whisperer is an AI-assisted decision-policy management platform that converts natural-language business policies into structured, validated, explainable, and executable decision rules.**

> **Demonstration Disclaimer:** In the current local application, personal loan underwriting (`loan_approval`) is used strictly as a configurable demonstration domain. All simulated applicant records are explicitly synthetic (`is_synthetic = True`), and simulation outputs do not represent real-world credit-scoring, underwriting, or lending recommendations.

> **Scope Notice:** This document clearly separates **what is implemented and running today** (**CURRENT PRODUCT**) from **the planned enterprise architecture** (**FUTURE SAAS PLATFORM — NOT YET IMPLEMENTED**).

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Product Status and Scope](#2-product-status-and-scope)
   - [A. Currently Implemented Product](#a-currently-implemented-product)
   - [B. Future SaaS Product Vision](#b-future-saas-product-vision)
3. [How the Current Product Works](#3-how-the-current-product-works)
4. [Current Technical Architecture](#4-current-technical-architecture)
5. [Future Product Vision: Rule Whisperer SaaS (PLANNED)](#5-future-product-vision-rule-whisperer-saas-planned)
6. [Future SaaS System Design and Architecture (PLANNED)](#6-future-saas-system-design-and-architecture-planned)
7. [Future Database Design (PLANNED)](#7-future-database-design-planned)
8. [Future API and Developer Platform (PLANNED)](#8-future-api-and-developer-platform-planned)
9. [Future Enterprise Security (PLANNED)](#9-future-enterprise-security-planned)
10. [Future UI/UX and Design System (PLANNED)](#10-future-uiux-and-design-system-planned)
11. [Future SaaS Business Model (PLANNED)](#11-future-saas-business-model-planned)
12. [Future Deployment and Operations (PLANNED)](#12-future-deployment-and-operations-planned)
13. [Implementation Roadmap (PLANNED)](#13-implementation-roadmap-planned)
14. [Future Testing and Quality Strategy (PLANNED)](#14-future-testing-and-quality-strategy-planned)

---

## 1. Project Overview

### The Problem
Organizations frequently manage operational and financial decision policies through spreadsheets, ad-hoc documents, and scattered conditional logic embedded inside application code. That approach creates recurring operational failures:

- **Inconsistent decision-making** across teams, channels, or manual reviews.
- **Difficult policy maintenance** where minor threshold updates require engineering sprints.
- **Conflicting business rules** that silently override one another or produce ambiguous outcomes.
- **Lack of decision transparency**, making it hard to explain why an individual record was approved, referred, or rejected.
- **Difficulty testing policy changes** before they affect live decisions.
- **Limited historical traceability** when auditing which policy version governed a past decision.
- **Dependence on developers** for routine policy adjustments.

### The Solution
Rule Whisperer separates **policy authoring** from **deterministic execution**:

1. **AI-Assisted Translation:** Business users describe policies in plain English, and an LLM translates them into strict, schema-validated JSON rules.
2. **Deterministic Validation & Conflict Analysis:** Static analysis checks every field, operator, value, overlap, priority tie, and unreachable rule before a policy can be published.
3. **Deterministic Execution & Simulation:** A pure Python rule engine (never the LLM and never `eval()`) executes rules reproducibly against synthetic datasets and produces condition-level explanations.
4. **Versioned Governance:** Policies progress through validated drafts and immutable published versions with side-by-side comparison.

### Current Local Application vs. Future SaaS Platform

| Dimension | Current Product (Implemented Today) | Future SaaS Platform (PLANNED) |
| :--- | :--- | :--- |
| **Deployment** | Local Windows/Linux workstation (`uvicorn` + Vite) | Multi-tenant cloud SaaS + optional local/VPC AI |
| **Tenancy** | Single local workspace, demo identity (`analyst@rulewhisperer.local`) | Multi-organization workspaces with strict tenant isolation |
| **Database** | Local SQLite (`data/rule_whisperer.db`) | PostgreSQL with Alembic migrations and Row-Level Security |
| **AI Provider** | Local Ollama (`qwen3.5:2b`) via `/api/chat` | Provider-independent adapter (Ollama, hosted models, custom endpoints) |
| **Governance** | Draft -> Validated -> Published + Restore + Compare | RBAC, Review Inbox, Two-Person Approval, Decision Replay, Shadow Testing |
| **Developer API** | Local REST endpoints on `127.0.0.1:8000` | API keys, rate limiting, batch evaluation, webhooks, usage metering |

### Intended Users & Example Applications
- **Intended Users:** Risk & policy analysts, credit/operations managers, compliance reviewers, and backend/platform engineers.
- **Example Business Applications:** Loan underwriting triage (current demo domain), insurance claims routing, fraud alert escalation, B2B credit-limit approvals, and SaaS discount/contract approval workflows.

---

## 2. Product Status and Scope

### A. Currently Implemented Product

Every capability listed below has been verified in the current repository source code:

| Capability | Status | Source Module(s) |
| :--- | :--- | :--- |
| **Natural Language Rule Editor** | Implemented | [NlRuleEditor.tsx](frontend/src/components/NlRuleEditor.tsx) |
| **Local Ollama Integration (`qwen3.5:2b`)** | Implemented | [ollama_service.py](backend/app/services/ollama_service.py) |
| **NL-to-JSON Rule Translation** | Implemented | [rule_translator.py](backend/app/services/rule_translator.py) |
| **Structured Rule Schema Validation** | Implemented | [rule.py](backend/app/schemas/rule.py), [domain.py](backend/app/core/domain.py) |
| **Instruction Completeness Checking** | Implemented | `_check_instruction_completeness` in [rule_translator.py](backend/app/services/rule_translator.py) |
| **Editable Decision Table** | Implemented | [DecisionTable.tsx](frontend/src/components/DecisionTable.tsx) |
| **Static Conflict & Reachability Detection** | Implemented | [conflict_detector.py](backend/app/services/conflict_detector.py), [ConflictInspector.tsx](frontend/src/components/ConflictInspector.tsx) |
| **Priority-Based Deterministic Engine** | Implemented | [rule_engine.py](backend/app/services/rule_engine.py) |
| **Configurable Unmatched Fallback Behavior** | Implemented | `FallbackAction` (`NO_MATCH`, `MANUAL_REVIEW`, `REFER`) in [domain.py](backend/app/core/domain.py) |
| **Visual Rule Flow (`reactflow`)** | Implemented | [VisualRuleFlow.tsx](frontend/src/components/VisualRuleFlow.tsx) |
| **Synthetic Applicant Generator & Simulator** | Implemented | [simulator.py](backend/app/services/simulator.py), [ApplicantSimulator.tsx](frontend/src/components/ApplicantSimulator.tsx) |
| **Condition-Level Decision Explanations** | Implemented | [explanation_service.py](backend/app/services/explanation_service.py), [DecisionExplanationView.tsx](frontend/src/components/DecisionExplanationView.tsx) |
| **Unmatched Applicant Filtering & Tracing** | Implemented | `is_unmatched` + `UNMATCHED` filter in [ApplicantSimulator.tsx](frontend/src/components/ApplicantSimulator.tsx) |
| **SQLite Policy Version Management** | Implemented | [version_service.py](backend/app/services/version_service.py), [policy.py](backend/app/models/policy.py) |
| **Same-Dataset Version Comparison** | Implemented | `compare_versions` in [version_service.py](backend/app/services/version_service.py), [VersionHistory.tsx](frontend/src/components/VersionHistory.tsx) |
| **Policy Dashboard & Status Badges** | Implemented | [App.tsx](frontend/src/App.tsx) |
| **Backend, SQLite & Ollama Health Monitoring** | Implemented | `GET /api/health` in [routes.py](backend/app/api/routes.py), [SettingsStatus.tsx](frontend/src/components/SettingsStatus.tsx) |

#### Verified Limitations of the Current Product
1. **Local Model Inference Latency:** Running `qwen3.5:2b` on CPU via Ollama takes approximately 30–80 seconds per structured translation request (configured with a 90-second HTTP timeout in [config.py](backend/app/core/config.py)).
2. **Small-Model Omissions Require Human Review:** Live testing confirmed that a 2B local model can occasionally omit a condition (such as `employment_type == "business"`) or assign suboptimal priorities. Incomplete translations are flagged (`INCOMPLETE_AI_TRANSLATION`) and blocked from publishing until reviewed and saved in the Decision Table.
3. **Domain-Specific Completeness Matching:** `_check_instruction_completeness()` uses deterministic regex/keyword matching tailored to the `loan_approval` fields; paraphrased concepts outside those keywords require manual inspection.
4. **OR-Rule Interval Analysis:** Exact interval/enum subsumption analysis in `conflict_detector.py` targets `AND`-rules; `OR`-rules with shared fields are conservatively flagged as potential overlaps.
5. **Single-Tenant Local Architecture:** Uses SQLite and a configured demo identity (`DEFAULT_USER=analyst@rulewhisperer.local`); there is no user authentication, RBAC, or multi-organization isolation yet.

#### Verified Test Results (Executed November 30, 2026)
- **Full Backend Suite (including live Ollama `qwen3.5:2b` integration):** `39 passed, 0 failed` in `71.43s` (`backend\.venv\Scripts\python.exe -m pytest backend/tests -v`).
- **Backend Unit & API Suite (after final UI polish):** `38 passed, 0 failed` in `4.07s` (`--ignore=backend/tests/test_ollama_integration.py`).
- **Frontend Production Build:** `tsc -b && vite build` succeeded in `3.42s` (`dist/assets/index-BJ6wX29y.js`, `376.26 kB`).

#### Screenshots (Current Local Workbench)

**Dashboard**
![Rule Whisperer Dashboard](docs/screenshots/dashboard.png)

**Policy Workspace (Natural-Language Translator & Decision Table)**
![Policy Workspace](docs/screenshots/policy-workspace.png)

**Decision Rule Table**
![Decision Rule Table](docs/screenshots/decision-table.png)

**Visual Decision Rule Flow**
![Visual Decision Rule Flow](docs/screenshots/visual-rule-flow.png)

**Settings & Local AI Connection Status**
![Settings and AI Status](docs/screenshots/settings-ai-status.png)

**Backend Health Endpoint (`/api/health`)**
![Health Endpoint JSON](docs/screenshots/health-api.png)

### B. Future SaaS Product Vision

**NOT YET IMPLEMENTED:** Multi-tenant organizations, authentication/MFA, RBAC, review/approval workflows, PostgreSQL + Row-Level Security, Decision Replay, Shadow Testing, developer API keys, webhooks, analytics dashboards, background job queues, and subscription billing are **PLANNED** for the future SaaS platform (documented in [Sections 5–14](#5-future-product-vision-rule-whisperer-saas-planned)).

---

## 3. How the Current Product Works

### End-to-End Application Workflow

1. **Natural-Language Input:** The user writes a business policy in plain English in the **NL Rule Editor** or **Policy Workspace**.
2. **Local LLM Translation:** `RuleTranslator` sends the instruction and the strict `TRANSLATION_JSON_SCHEMA` to local Ollama (`/api/chat`, `qwen3.5:2b`, `think: false`, `temperature: 0.0`).
3. **Completeness & Schema Validation:** Python validates every generated rule against `RuleSchema` and checks for unknown applicant fields (`unknown_fields`) and omitted entities/fields/thresholds (`omitted_conditions`). Incomplete translations set `clarification_needed = true` and attach `incomplete_translation = true` so they cannot be silently published.
4. **Decision Table Review & Editing:** The user reviews, edits, adds, enables/disables, or reprioritizes rules in the **Decision Table**, and selects an unmatched fallback action (`NO_MATCH`, `MANUAL_REVIEW`, or `REFER`).
5. **Conflict & Static Validation:** The **Conflict Inspector** runs deterministic checks for missing conditions, invalid fields/operators/values, duplicate rules, unreachable rules, definite conflicts (equal priority + contradictory actions), and possible overlaps (different priorities).
6. **Visual Rule Flow:** The **Visual Rule Flow** renders a priority-ordered `reactflow` graph from `Applicant Profile` through each rule node to `APPROVE`, `REFER`, `MANUAL_REVIEW`, `REJECT`, and `NO_MATCH`.
7. **Synthetic Applicant Simulation:** The **Applicant Simulator** generates `count` (default `1000`) reproducible synthetic applicants from a fixed random `seed` (default `42`), computes FOIR safely (guarding against `monthly_income <= 0`), and runs `evaluate_applicant()` deterministically on every record.
8. **Fallback Handling:** When zero enabled rules match an applicant, `is_unmatched` is set to `True`, `final_outcome` is set to the configured fallback (`NO_MATCH`, `MANUAL_REVIEW`, or `REFER`), and the applicant is never counted as approved or rejected.
9. **Decision Explanation:** Selecting any applicant opens the **Decision Explanation** view, showing all input fields, every evaluated rule, matched vs. failed conditions, priority precedence, or why no rule matched.
10. **Versioning & Comparison:** Validated drafts (`error_count == 0`) can be published as immutable `PolicyVersion` snapshots, restored as new drafts, or compared against another version on the exact same fixed-seed synthetic dataset.

```mermaid
flowchart TD
    U["Business User Enters NL Policy"] --> LLM["Ollama qwen3.5:2b JSON Schema Translation"]
    LLM --> COMP{"Unknown Fields or Omitted Conditions?"}
    COMP -- "Yes" --> CLAR["Flag Clarification Needed & Block Publish"]
    COMP -- "No" --> DRAFT["Save Draft Rules in SQLite"]
    CLAR --> EDIT["User Reviews & Edits in Decision Table"]
    DRAFT --> EDIT
    EDIT --> VAL["Deterministic Conflict & Schema Validator"]
    VAL -- "Errors > 0" --> EDIT
    VAL -- "Valid (0 Errors)" --> PUB["Publish Immutable PolicyVersion"]
    EDIT --> SIM["Synthetic Applicant Simulator (Fixed Seed)"]
    PUB --> SIM
    SIM --> ENG["Deterministic Python Rule Engine"]
    ENG --> EXP["Decision Explanation & CSV Export"]
    PUB --> CMP["Same-Dataset Version Comparison"]
```

### AI Translation vs. Deterministic Decision Engine

| Concern | Responsibility in Rule Whisperer |
| :--- | :--- |
| **AI Translation (`rule_translator.py`)** | Converts natural-language text into structured JSON conforming to `RuleSchema`. Never executes against applicants and never decides loan outcomes. |
| **Deterministic Engine (`rule_engine.py`)** | Evaluates structured conditions in pure Python using explicit operators (`equals`, `not_equals`, `greater_than`, `greater_than_or_equal`, `less_than`, `less_than_or_equal`, `in`, `not_in`, `between`, `exists`) and `AND`/`OR` logic. Never uses `eval()`. |

### Illustrative Example

**Natural-Language Instruction:**
> *"Approve salaried applicants with CIBIL above 750. Refer applications if FOIR exceeds 50%. Reject applicants whose monthly income is below 20000."*

**Representative Structured Rule Output (Illustrative Example matching the seeded demo policy):**
```json
[
  {
    "rule_id": "RULE-001",
    "rule_name": "Minimum Monthly Income Gate",
    "priority": 10,
    "logical_operator": "AND",
    "action": "REJECT",
    "enabled": true,
    "conditions": [
      { "field": "monthly_income", "operator": "less_than", "value": 20000 }
    ]
  },
  {
    "rule_id": "RULE-002",
    "rule_name": "High FOIR Referral",
    "priority": 20,
    "logical_operator": "AND",
    "action": "REFER",
    "enabled": true,
    "conditions": [
      { "field": "foir", "operator": "greater_than", "value": 50 }
    ]
  },
  {
    "rule_id": "RULE-003",
    "rule_name": "Prime Salaried Auto-Approval",
    "priority": 30,
    "logical_operator": "AND",
    "action": "APPROVE",
    "enabled": true,
    "conditions": [
      { "field": "employment_type", "operator": "equals", "value": "salaried" },
      { "field": "cibil_score", "operator": "greater_than", "value": 750 }
    ]
  }
]
```

### Priority Semantics & Fallback Behavior
- **Priority Convention:** Ascending integer order — **lower integer = higher precedence** (`priority: 10` executes before `priority: 20`).
- **Different-Priority Matches:** If both `RULE-002` (`REFER`, priority `20`) and `RULE-003` (`APPROVE`, priority `30`) match an applicant (`cibil_score: 780`, `foir: 55%`), `RULE-002` wins by priority.
- **Equal-Priority Contradictory Matches:** If two matching rules share the exact same highest priority with contradictory actions (e.g., `APPROVE` and `REJECT` both at priority `10`), the engine sets `conflict_detected = True` and routes the decision to `MANUAL_REVIEW`.
- **Fallback Behavior:** If zero rules match, `is_unmatched = True` and the engine applies the policy's `fallback_action` (`NO_MATCH`, `MANUAL_REVIEW`, or `REFER`). `APPROVE` and `REJECT` are disallowed as fallback actions.

---

## 4. Current Technical Architecture

### Architecture Diagram (Current Implementation)

```mermaid
flowchart LR
    subgraph Frontend ["React + TypeScript + Vite (:5173)"]
        UI["10 Workbench Views (App.tsx & Components)"]
        API_CLIENT["Fetch Client (services/api.ts)"]
        UI --> API_CLIENT
    end

    subgraph Backend ["FastAPI + Pydantic + SQLAlchemy (:8000)"]
        ROUTES["API Router (api/routes.py)"]
        TRANS["RuleTranslator"]
        CONF["ConflictDetector"]
        ENG["RuleEngine"]
        SIM["Simulator"]
        EXP["ExplanationService"]
        VER["VersionService"]
        ROUTES --> TRANS
        ROUTES --> CONF
        ROUTES --> SIM
        ROUTES --> EXP
        ROUTES --> VER
        SIM --> ENG
        EXP --> ENG
        VER --> CONF
        VER --> SIM
    end

    subgraph LocalInfra ["Local Services & Storage"]
        OLLAMA["Ollama (:11434) qwen3.5:2b"]
        SQLITE["SQLite (data/rule_whisperer.db)"]
    end

    API_CLIENT -- "HTTP /api/*" --> ROUTES
    TRANS -- "POST /api/chat" --> OLLAMA
    VER -- "SQLAlchemy ORM" --> SQLITE
```

### Module Responsibilities

- **Frontend (`frontend/src/`)**
  - `App.tsx`: Main workbench shell, sidebar navigation across 10 views, policy selector, and state coordination.
  - `services/api.ts`: Typed HTTP client calling `/api/*` (proxied to `http://127.0.0.1:8000` by `vite.config.ts`).
  - `components/`: `NlRuleEditor.tsx`, `DecisionTable.tsx`, `ConflictInspector.tsx`, `VisualRuleFlow.tsx`, `ApplicantSimulator.tsx`, `DecisionExplanationView.tsx`, `VersionHistory.tsx`, `SettingsStatus.tsx`, `Badge.tsx`.
- **Backend (`backend/app/`)**
  - `main.py`: FastAPI app initialization, CORS middleware, lifespan DB initialization, and demo policy seeding.
  - `api/routes.py`: REST API endpoints under `/api`.
  - `core/config.py`: `pydantic-settings` configuration reading `.env`.
  - `core/domain.py`: `APPLICANT_FIELD_SPECS`, `RuleOperator`, `LogicalOperator`, `RuleAction`, `FallbackAction`, and `PRIORITY_CONVENTION`.
  - `schemas/`: Pydantic models (`rule.py`, `policy.py`, `simulation.py`, `validation.py`).
  - `models/policy.py` & `database/session.py`: SQLAlchemy models (`Policy`, `PolicyVersion`, `PolicyAuditLog`) and SQLite session/migration setup.
  - `services/ollama_service.py`: HTTPX client for `/api/tags` health check and `/api/chat` JSON-schema generation.
  - `services/rule_translator.py`: Prompt construction, schema normalization, and instruction completeness verification.
  - `services/conflict_detector.py`: Static schema validation, interval/enum overlap math, subsumption reachability, and incomplete-translation blocking.
  - `services/rule_engine.py`: Deterministic condition/rule evaluation, priority resolution, conflict routing, and fallback handling.
  - `services/simulator.py`: Fixed-seed synthetic applicant generator, FOIR calculation, batch evaluation, and CSV export.
  - `services/explanation_service.py`: Condition-level matched/failed trace and human-readable reasoning.
  - `services/version_service.py`: Policy CRUD, validation-gated publishing, immutable version snapshots, restore-as-draft, same-dataset comparison, and audit logs.

### Repository Structure

```text
Rule Whisperer/
├── .env.example
├── .gitignore
├── README.md
├── requirements.txt
├── data/
│   ├── generated/
│   └── rule_whisperer.db
├── docs/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── api/routes.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   └── domain.py
│   │   ├── database/session.py
│   │   ├── models/policy.py
│   │   ├── schemas/
│   │   │   ├── policy.py
│   │   │   ├── rule.py
│   │   │   ├── simulation.py
│   │   │   └── validation.py
│   │   └── services/
│   │       ├── conflict_detector.py
│   │       ├── explanation_service.py
│   │       ├── ollama_service.py
│   │       ├── rule_engine.py
│   │       ├── rule_translator.py
│   │       ├── simulator.py
│   │       └── version_service.py
│   └── tests/
│       ├── test_conflict_detector.py
│       ├── test_ollama_integration.py
│       ├── test_rule_engine.py
│       ├── test_simulator_and_explanations.py
│       ├── test_stage2_improvements.py
│       └── test_translator_and_api.py
└── frontend/
    ├── index.html
    ├── package.json
    ├── postcss.config.js
    ├── tsconfig.json
    ├── vite.config.ts
    └── src/
        ├── App.tsx
        ├── index.css
        ├── main.tsx
        ├── components/
        │   ├── ApplicantSimulator.tsx
        │   ├── Badge.tsx
        │   ├── ConflictInspector.tsx
        │   ├── DecisionExplanationView.tsx
        │   ├── DecisionTable.tsx
        │   ├── NlRuleEditor.tsx
        │   ├── SettingsStatus.tsx
        │   ├── VersionHistory.tsx
        │   └── VisualRuleFlow.tsx
        ├── services/api.ts
        └── types/index.ts
```

### Existing API Endpoints

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Reports backend, SQLite (`SELECT 1`), and live Ollama connectivity & model availability |
| `GET` | `/api/domain/schema` | Returns supported fields, operators, actions, fallback actions, and priority convention |
| `POST` | `/api/policies` | Create a new policy |
| `GET` | `/api/policies` | List all policies |
| `GET` | `/api/policies/{policy_id}` | Fetch a policy and its draft rules/validation |
| `PUT` | `/api/policies/{policy_id}` | Update draft instruction, rules, or fallback action |
| `POST` | `/api/policies/{policy_id}/generate-rules` | Translate natural-language instruction via local Ollama |
| `POST` | `/api/policies/{policy_id}/validate` | Run deterministic validation and conflict detection on draft |
| `POST` | `/api/policies/{policy_id}/simulate` | Simulate draft or published version on synthetic applicants |
| `GET` | `/api/policies/{policy_id}/simulate/export` | Export simulation results as CSV |
| `POST` | `/api/policies/{policy_id}/publish` | Publish validated draft as an immutable `PolicyVersion` |
| `GET` | `/api/policies/{policy_id}/versions` | List published versions |
| `POST` | `/api/policies/{policy_id}/restore` | Restore a published version into the current draft |
| `POST` | `/api/policies/{policy_id}/compare` | Compare two versions (rule diff + same-dataset simulation delta) |
| `GET` | `/api/policies/{policy_id}/audit-logs` | List policy audit events |
| `POST` | `/api/decisions/explain` | Explain a decision for a synthetic or custom applicant |

### Existing Database Entities (`data/rule_whisperer.db`)
- `policies`: Stores policy metadata, `draft_instruction`, `draft_rules` (JSON), `draft_validation` (JSON), `is_draft_validated`, `fallback_action`, `published_version`, and actor timestamps.
- `policy_versions`: Immutable published snapshots (`policy_id`, `version_number`, `status`, `source_instruction`, `rules`, `validation_report`, `fallback_action`, `change_summary`, `created_by`, `created_at`).
- `policy_audit_logs`: Records `POLICY_CREATED`, `DRAFT_UPDATED`, `DRAFT_VALIDATED`, `VERSION_PUBLISHED`, and `VERSION_RESTORED_TO_DRAFT` events with actor and JSON details.

### Environment Variables (`.env.example`)

```env
APP_NAME=Rule Whisperer
APP_ENV=development
DATABASE_URL=sqlite:///./data/rule_whisperer.db
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen3.5:2b
OLLAMA_TIMEOUT_SECONDS=90
DEFAULT_USER=analyst@rulewhisperer.local
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

### Local Installation & Running (Windows)

**Prerequisites:** Python 3.11+ (verified on 3.14.2), Node.js 20+, and Ollama with `qwen3.5:2b` pulled (`ollama pull qwen3.5:2b`).

#### 1. Backend Setup & Run
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r requirements.txt
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

#### 2. Frontend Setup & Run
```powershell
Set-Location frontend
npm install
npm run dev
```
Open `http://localhost:5173` (or `http://127.0.0.1:5173`). FastAPI interactive docs are at `http://127.0.0.1:8000/docs`.

#### 3. Run Tests
```powershell
backend\.venv\Scripts\python.exe -m pytest backend/tests -v
```

---

## 5. Future Product Vision: Rule Whisperer SaaS (PLANNED)

> **Status: PLANNED — NOT YET IMPLEMENTED.** The following sections describe the target enterprise SaaS product: *"An enterprise-grade, multi-tenant decision intelligence platform for designing, governing, testing, publishing, monitoring, and integrating business decision policies."*

### 5.1 Organization Workspaces (PLANNED)
- **Capabilities:** Organization registration, guided onboarding, multiple organization memberships per user, workspace switching, organization profile/settings, team invitations, and workspace-level AI/governance configuration.
- **Tenant Isolation:** Every organization receives isolated policies, versions, applicant scenarios, decision records, API keys, webhooks, and audit trails. Cross-organization access must be impossible at both the API authorization layer and the database query layer.

### 5.2 Authentication and Identity (PLANNED)
- User registration, email verification, secure login, password reset, short-lived JWT access tokens + rotating refresh tokens, active session listing, logout/token revocation, optional TOTP MFA, and organization invite acceptance flows.

### 5.3 Role-Based Access Control (PLANNED)

| Role | Permitted Capabilities (Enforced at Backend Dependencies) |
| :--- | :--- |
| **`ORGANIZATION_ADMIN`** | Manage organization settings, invite/remove users, assign roles, manage API keys & webhooks, configure integrations, manage subscription/usage. |
| **`POLICY_AUTHOR`** | Create policies, generate rules with AI, edit draft rules, run validation, run simulations, submit drafts for review. |
| **`POLICY_REVIEWER`** | Review submitted policy changes, leave review comments, approve or reject submissions, publish approved policies (if configured). |
| **`ANALYST`** | Run simulations, compare policy versions, run Shadow Testing, inspect decision analytics and replays. |
| **`VIEWER`** | Read-only access to permitted policies, published versions, and analytics reports. |

### 5.4 Policy Governance and Approval (PLANNED)
- **Lifecycle:** `DRAFT -> VALIDATED -> PENDING_REVIEW -> APPROVED -> PUBLISHED -> ARCHIVED`
- **Controls:** Review requests, an Approval Inbox, structured review comments, mandatory rejection reasons, immutable published versions, rollback via publishing a new version from an older snapshot, optional two-person approval (preventing an author from approving their own submission), and workspace-configurable governance rules.

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> VALIDATED: Run Conflict & Schema Validation (0 Errors)
    VALIDATED --> DRAFT: Edit Rules
    VALIDATED --> PENDING_REVIEW: Submit for Review
    PENDING_REVIEW --> DRAFT: Rejected with Reason
    PENDING_REVIEW --> APPROVED: Reviewer Approves
    APPROVED --> PUBLISHED: Publish Immutable Snapshot
    PUBLISHED --> ARCHIVED: Superseded or Retired
```

### 5.5 Policy Intelligence (PLANNED)
- Natural-language policy generation, reusable domain rule templates, explicit rule dependency graphs, priority management, static conflict & missing-condition detection, completeness scoring, interactive visual rule graphs, version comparison, policy impact analysis, and rule execution history.

### 5.6 Policy Playground (PLANNED)
- Interactive sandbox where users manually enter or load saved `applicant_scenarios`, select any draft or published policy version, execute a decision, and inspect matched rules, failed conditions, priority resolution, and fallback behavior.

### 5.7 Decision Replay (PLANNED)
- Reproduces any historical production or sandbox decision deterministically by storing or referencing: original input payload (or protected encrypted reference), `policy_id`, immutable `policy_version_id`, `engine_version`, execution timestamp, matched rule IDs, final outcome, and condition-level explanation. Essential for regulatory audits and incident debugging.

### 5.8 Shadow Testing (PLANNED)
- Evaluates a proposed policy version alongside the currently published policy on live or replayed traffic **without altering actual production decisions**.
- Example: Comparing current policy (`cibil_score > 750`) against proposed policy (`cibil_score > 720`) on the same applicant stream to report existing vs. proposed outcomes, changed applicants, additional approvals/rejections, manual review shifts, and rule-level hit deltas.

### 5.9 Decision Analytics and Monitoring (PLANNED)
- Tracks approval/rejection/referral/manual-review/unmatched trends over time, rule execution frequency, version-over-version shifts, decision volume, processing latency, and anomaly alerts on sudden outcome spikes.
- **Note:** Outcome volume and approval-rate metrics measure operational behavior only and do not by themselves establish model or policy fairness.

---

## 6. Future SaaS System Design and Architecture (PLANNED)

> **Architectural Strategy:** Start with a **modular monolith** in FastAPI with strict internal module boundaries. Extract independent worker or decision-execution services only when decision volume, batch simulation concurrency, or webhook fan-out justifies the operational overhead.

```mermaid
flowchart TB
    CLIENT["React + TypeScript Enterprise UI"] --> GATE["HTTPS / Reverse Proxy & Rate Limiter"]
    GATE --> API["FastAPI Modular Monolith"]

    subgraph Modules ["Backend Domain Modules (FastAPI)"]
        AUTH["Auth & RBAC"]
        ORG["Organizations"]
        POL["Policy & Governance"]
        TRANS_M["AI Rule Translator"]
        VAL_M["Validation & Conflicts"]
        DEC["Deterministic Decision Engine"]
        SIM_M["Simulator & Shadow Testing"]
        DEV["Developer API & Webhooks"]
        ANA["Analytics & Audit"]
    end

    API --> Modules
    Modules --> PG[("PostgreSQL + Alembic + RLS")]
    Modules --> AI["Provider-Independent AI Adapter (Ollama / Hosted LLMs)"]
    Modules --> REDIS[("Redis Queue")]
    REDIS --> WORKER["Background Workers (Simulations, Batch Eval, Webhooks, Analytics)"]
    WORKER --> PG
```

### Synchronous vs. Asynchronous Boundaries
- **Synchronous (Low-Latency):** Authentication, policy CRUD, single-applicant decision evaluation (`/v1/decisions/evaluate`), Policy Playground, and Decision Replay.
- **Asynchronous (Background Queue via Redis + Worker):** Large synthetic simulations, batch applicant evaluation jobs, webhook deliveries with retries, and scheduled analytics rollups.

---

## 7. Future Database Design (PLANNED)

> **Status: PLANNED — NOT YET IMPLEMENTED.** The schema below is a proposed multi-tenant PostgreSQL design.

### Proposed Entity Relationship Diagram

```mermaid
erDiagram
    organizations ||--o{ organization_memberships : has
    users ||--o{ organization_memberships : belongs_to
    organizations ||--o{ invitations : sends
    roles ||--o{ organization_memberships : assigned
    roles ||--o{ permissions : grants
    organizations ||--o{ policies : owns
    policies ||--o{ policy_versions : snapshots
    policy_versions ||--o{ rules : contains
    policy_versions ||--o{ policy_reviews : receives
    policy_reviews ||--o{ approval_records : records
    organizations ||--o{ applicant_scenarios : stores
    policy_versions ||--o{ decision_records : produces
    decision_records ||--o{ decision_replays : replays
    policy_versions ||--o{ simulation_jobs : runs
    simulation_jobs ||--o{ simulation_results : outputs
    organizations ||--o{ audit_logs : tracks
    organizations ||--o{ api_keys : issues
    organizations ||--o{ webhook_endpoints : configures
    webhook_endpoints ||--o{ webhook_deliveries : dispatches
    organizations ||--o{ usage_records : meters
    organizations ||--o{ subscriptions : holds
    subscription_plans ||--o{ subscriptions : defines
```

### Proposed Entities Summary

| Entity | Purpose | Primary Key & Key Foreign Keys | Key Attributes & Tenant Ownership |
| :--- | :--- | :--- | :--- |
| `organizations` | Tenant workspace root | `id` (UUID) | `name`, `slug`, `settings_json`, `status`, `created_at` (Root tenant) |
| `users` | Platform user accounts | `id` (UUID) | `email`, `password_hash`, `is_verified`, `mfa_enabled` (Global identity) |
| `organization_memberships` | User-to-org role link | `id`, `organization_id`, `user_id`, `role_id` | `status`, `joined_at` (Org-owned) |
| `invitations` | Pending team invites | `id`, `organization_id`, `role_id`, `invited_by` | `email`, `token_hash`, `expires_at`, `accepted_at` (Org-owned) |
| `roles` | RBAC role definitions | `id`, `organization_id` (nullable for system roles) | `name`, `description`, `is_system` |
| `permissions` | Fine-grained actions | `id`, `role_id` | `resource`, `action` (e.g., `policy:publish`) |
| `policies` | Policy container & draft | `id`, `organization_id`, `created_by` | `name`, `domain`, `lifecycle_state`, `fallback_action` (Org-owned) |
| `policy_versions` | Immutable version snapshot | `id`, `organization_id`, `policy_id` | `version_number`, `status`, `source_instruction`, `published_at` (Org-owned) |
| `rules` | Normalized rule rows | `id`, `organization_id`, `policy_version_id` | `rule_code`, `priority`, `logical_operator`, `conditions_json`, `action`, `enabled` (Org-owned) |
| `policy_reviews` | Review submission record | `id`, `organization_id`, `policy_version_id`, `submitted_by` | `status`, `summary`, `created_at` (Org-owned) |
| `approval_records` | Reviewer decision log | `id`, `organization_id`, `policy_review_id`, `reviewer_id` | `decision`, `comment`, `decided_at` (Org-owned) |
| `applicant_scenarios` | Saved playground cases | `id`, `organization_id`, `created_by` | `name`, `payload_json`, `expected_outcome` (Org-owned) |
| `decision_records` | Production/API executions | `id`, `organization_id`, `policy_version_id` | `external_ref`, `input_hash`, `outcome`, `winning_rule_id`, `latency_ms` (Org-owned) |
| `decision_replays` | Re-executed audit checks | `id`, `organization_id`, `decision_record_id`, `policy_version_id` | `replayed_outcome`, `matches_original`, `replayed_by`, `created_at` (Org-owned) |
| `simulation_jobs` | Async simulation runs | `id`, `organization_id`, `policy_version_id` | `seed`, `record_count`, `status`, `summary_json` (Org-owned) |
| `simulation_results` | Per-applicant sim rows | `id`, `organization_id`, `simulation_job_id` | `applicant_ref`, `outcome`, `is_unmatched`, `matched_rules_json` (Org-owned) |
| `audit_logs` | Immutable security/change log | `id`, `organization_id`, `actor_user_id` | `action`, `resource_type`, `resource_id`, `details_json`, `ip_address` (Org-owned) |
| `api_keys` | Hashed machine credentials | `id`, `organization_id`, `created_by` | `name`, `key_prefix`, `key_hash`, `scopes_json`, `revoked_at` (Org-owned) |
| `webhook_endpoints` | Event callback targets | `id`, `organization_id` | `url`, `secret_hash`, `events_json`, `enabled` (Org-owned) |
| `webhook_deliveries` | Delivery & retry logs | `id`, `organization_id`, `webhook_endpoint_id` | `event_type`, `attempt_count`, `http_status`, `next_retry_at` (Org-owned) |
| `usage_records` | Metered usage counters | `id`, `organization_id` | `metric_name`, `quantity`, `period_start`, `period_end` (Org-owned) |
| `subscriptions` | Active org subscription | `id`, `organization_id`, `plan_id` | `status`, `current_period_start`, `current_period_end` (Org-owned) |
| `subscription_plans` | Tier definitions & quotas | `id` | `code`, `name`, `limits_json` (Global catalog) |

### Tenant Isolation Strategy
1. Every tenant-owned table includes a non-null `organization_id` foreign key and composite indexes `(organization_id, id)`.
2. All FastAPI queries scope through a mandatory tenant-context dependency extracted from the authenticated JWT or API key.
3. PostgreSQL Row-Level Security (RLS) policies (`USING (organization_id = current_setting('app.current_org_id')::uuid)`) act as defense-in-depth.
4. Automated tenant-isolation integration tests verify cross-tenant read/write denial on every endpoint.

---

## 8. Future API and Developer Platform (PLANNED)

> **Status: PLANNED — NOT YET IMPLEMENTED.** All routes below are proposed future SaaS `/api/v1/*` endpoints.

### Proposed Endpoint Groups
- **Authentication:** `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/refresh`, `POST /api/v1/auth/logout`, `POST /api/v1/auth/password-reset`
- **Organizations:** `POST /api/v1/orgs`, `GET /api/v1/orgs`, `POST /api/v1/orgs/{org_id}/invitations`, `PATCH /api/v1/orgs/{org_id}/members/{user_id}`
- **Policies & Governance:** `POST /api/v1/policies`, `GET /api/v1/policies`, `PUT /api/v1/policies/{id}`, `POST /api/v1/policies/{id}/validate`, `POST /api/v1/policies/{id}/submit-review`, `POST /api/v1/policies/{id}/approve`, `POST /api/v1/policies/{id}/reject`, `POST /api/v1/policies/{id}/publish`, `POST /api/v1/policies/{id}/archive`, `POST /api/v1/policies/{id}/compare`
- **Decisions:** `POST /api/v1/decisions/evaluate`, `POST /api/v1/decisions/batch`, `POST /api/v1/decisions/{id}/explain`, `POST /api/v1/decisions/{id}/replay`
- **Developer Platform:** `POST /api/v1/developer/api-keys`, `DELETE /api/v1/developer/api-keys/{id}`, `POST /api/v1/developer/api-keys/{id}/rotate`, `GET /api/v1/developer/usage`, `POST /api/v1/developer/webhooks`
- **Analytics:** `GET /api/v1/analytics/decisions`, `GET /api/v1/analytics/rules`, `GET /api/v1/analytics/policies/compare`, `GET /api/v1/analytics/usage`

### Platform Conventions
- **Authentication:** Bearer JWT for user sessions; `X-API-Key` header for server-to-server decision calls.
- **Rate Limiting & Idempotency:** Per-organization and per-key token-bucket rate limits (`429 Too Many Requests` with `Retry-After`); `Idempotency-Key` header on decision evaluation and publish calls.
- **API Versioning & Webhooks:** URI-versioned (`/api/v1/...`), strict Pydantic request/response validation, standardized error envelopes (`code`, `message`, `details`, `request_id`), HMAC-SHA256 signed webhook payloads with exponential backoff retries, and auto-generated OpenAPI specs.

**Illustrative Future Decision Evaluation Request & Response (PLANNED):**
```json
// POST /api/v1/decisions/evaluate
{
  "policy_id": "pol_01J9X...",
  "policy_version": 3,
  "idempotency_key": "req_88412",
  "applicant": {
    "employment_type": "salaried",
    "monthly_income": 75000,
    "cibil_score": 780,
    "foir": 42.5
  }
}
```
```json
{
  "decision_id": "dec_01J9Y...",
  "policy_version": 3,
  "outcome": "APPROVE",
  "winning_rule_id": "RULE-003",
  "manual_review_required": false,
  "evaluated_at": "2026-11-30T10:15:00Z"
}
```

---

## 9. Future Enterprise Security (PLANNED)

> **Compliance Note:** Rule Whisperer does not claim SOC 2, ISO 27001, GDPR, or financial regulatory compliance. Such certifications require formal organizational controls, audits, and legal programs beyond software architecture.

### Planned Security Controls
- **Authentication & Sessions:** Argon2id password hashing, short-lived signed JWTs, hashed refresh tokens with rotation and server-side revocation, optional MFA.
- **Authorization & Tenant Isolation:** Backend RBAC dependencies on every route, mandatory `organization_id` scoping, and PostgreSQL RLS.
- **API Keys & Secrets:** Store only salted hashes (`SHA-256` / HMAC) of API keys after one-time display; support key rotation and immediate revocation; store secrets in a managed secrets vault rather than source control.
- **Transport, Data & AppSec:** Enforce HTTPS/TLS, strict Pydantic input validation, SQLAlchemy parameterized queries (preventing SQL injection), never execute LLM-generated code or `eval()`, per-tenant rate limiting, append-only audit logs, encryption at rest for sensitive payloads and database backups, automated dependency scanning, and configurable data retention/deletion policies.

### Threat Scenarios and Mitigations

| Threat Scenario | Planned Mitigation |
| :--- | :--- |
| **1. User attempts to access another organization's policy** | Reject at RBAC/tenant middleware (`403`/`404`), enforce `organization_id` filter in SQLAlchemy, and backstop with PostgreSQL RLS. |
| **2. Revoked API key is reused** | Hash incoming key, verify `revoked_at IS NULL` in cache/DB, reject immediately with `401 Unauthorized`, and log the attempt. |
| **3. Unauthorized user attempts to publish a policy** | Enforce `policy:publish` permission (`POLICY_REVIEWER` / `ORGANIZATION_ADMIN`) and two-person approval check before state transition. |
| **4. Malicious input attempts arbitrary code execution** | Reject non-JSON/invalid schemas via Pydantic; rule engine evaluates only whitelisted operators without `eval()` or dynamic imports. |
| **5. Webhook endpoint repeatedly fails** | Bound retries with exponential backoff + jitter, record failures in `webhook_deliveries`, and auto-disable failing endpoints with an alert. |
| **6. Admin accidentally modifies a published policy** | `policy_versions` rows are immutable; edits are only permitted on new `DRAFT` copies, preserving historical decision integrity. |

---

## 10. Future UI/UX and Design System (PLANNED)

### Design Principles & Tokens
- **Principles:** Enterprise clarity, minimal clutter, strong tabular hierarchy, accessible contrast, responsive laptop-to-desktop layouts, and explicit loading/empty/error/success states.
- **Proposed Tokens (Extending Current Palette):**
  - **Colors:** Deep Slate `#142A3A` (primary chrome), Mist `#F1F5F7` (canvas), White `#FFFFFF` (surfaces), Decision Teal `#287C79` (approve/valid), Review Amber `#D69A36` (refer/review/draft), Rejection Red `#C45D52` (reject/error).
  - **Typography:** `IBM Plex Sans` (UI), `IBM Plex Mono` (rule expressions, IDs, JSON, metrics).
  - **Spacing & Radii:** 4px base scale (`4, 8, 12, 16, 20, 24px`), crisp `6px` border radius, subtle `1px solid #E2E8F0` borders instead of heavy drop shadows.

### Planned SaaS Navigation & Key Screens
- **Navigation Groups:**
  - `WORKSPACE`: Overview, Team, Settings
  - `POLICIES`: All Policies, Drafts, Review Inbox, Published Policies, Templates
  - `DECISION INTELLIGENCE`: Policy Playground, Applicant Simulator, Shadow Testing, Decision History, Decision Replay, Analytics
  - `DEVELOPER`: API Keys, API Documentation, Webhooks, Usage
  - `ADMINISTRATION`: Audit Logs, Subscription, Organization Settings
- **20 Planned Screens:** SaaS landing page, registration/login, organization onboarding, main dashboard, policy workspace, natural-language editor, decision table, conflict inspector, visual rule flow, approval inbox, policy comparison, shadow testing, applicant simulator, decision explanation, decision history & replay, team management, audit log, API management, analytics, and workspace settings.

---

## 11. Future SaaS Business Model (PLANNED)

> **Note:** The tiers below are proposed commercial concepts for future planning, not active billing plans.

| Tier (PLANNED) | Target User | Proposed Capabilities & Quotas |
| :--- | :--- | :--- |
| **FREE / DEVELOPER** | Individual developers & evaluators | Limited policies and simulations, local/sandbox usage, basic API quota. |
| **PRO** | Small teams & startups | Higher policy and simulation quotas, REST API access, version comparison, team collaboration. |
| **BUSINESS** | Growing operations & risk teams | Review Inbox, approval workflows, full audit history, Shadow Testing, higher API quotas. |
| **ENTERPRISE** | Large regulated organizations | Custom deployment/VPC options, dedicated infrastructure, custom retention, SLAs, custom integrations. |

**Proposed Metering Dimensions:** Active seats, active policies, decision evaluations, simulation volume, API request volume, and audit/replay storage.

---

## 12. Future Deployment and Operations (PLANNED)

| Stage | Stack & Infrastructure | Qualitative Cost & Operational Trade-offs |
| :--- | :--- | :--- |
| **Local Development (Current)** | Windows/Linux, Ollama, SQLite, FastAPI, React | Zero cloud cost; limited to single-user local execution and CPU inference speed. |
| **Early Hosted Demo / Portfolio** | Managed frontend static host, single container backend, managed PostgreSQL, HTTPS | Low cost; simple operations; single-region, no background worker cluster required initially. |
| **Private Beta** | Containerized FastAPI + PostgreSQL + Redis + background worker, managed secrets, automated backups | Moderate cost; supports async simulations, webhooks, and multi-tenant isolation. |
| **Production SaaS** | Auto-scaled containers, multi-AZ PostgreSQL with point-in-time recovery, Redis, observability (metrics/logs/error tracking), CI/CD with Alembic migrations | Higher operational complexity and cost; required for high-availability API SLAs and disaster recovery. |

---

## 13. Implementation Roadmap (PLANNED)

```mermaid
flowchart LR
    P1["Phase 1: Current Stabilization"] --> P2["Phase 2: SaaS Foundation"]
    P2 --> P3["Phase 3: Enterprise Governance"]
    P3 --> P4["Phase 4: Decision Intelligence"]
    P4 --> P5["Phase 5: Developer Platform"]
    P5 --> P6["Phase 6: Hosted SaaS"]
    P6 --> P7["Phase 7: Commercialization"]
```

| Phase | Goal | Main Features | Dependencies | Acceptance Criteria | Security Considerations |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Current Stabilization** | Harden local workbench | NL translation completeness, conflict detector, simulator, Visual Rule Flow, 39+ tests | Local Ollama, SQLite | All unit, API, and integration tests pass; frontend builds cleanly | No `eval()`, strict Pydantic validation |
| **2. SaaS Foundation** | Multi-tenant core | Auth, organizations, RBAC, PostgreSQL + Alembic + RLS | Phase 1 | Cross-tenant isolation tests pass 100%; RBAC enforced on all routes | Argon2id hashing, JWT rotation, RLS |
| **3. Enterprise Governance** | Controlled publishing | Review Inbox, approval records, two-person approval, audit logs | Phase 2 | Unapproved/unvalidated drafts cannot be published; immutable versions | Tamper-evident audit trail, role separation |
| **4. Decision Intelligence** | Pre- & post-decision insight | Policy Playground, Decision Replay, Shadow Testing, Analytics | Phase 3 | Replay reproduces historical outcomes 100%; shadow traffic never alters live results | Hash/encrypt sensitive replay inputs |
| **5. Developer Platform** | External API integration | API keys, rate limiting, batch evaluation, signed webhooks | Phase 2–4 | Keys hashed at rest; webhook retries and idempotency verified | Revoked-key rejection, HMAC webhook signing |
| **6. Hosted SaaS** | Production readiness | Docker, CI/CD, Redis workers, backups, monitoring, alerting | Phase 5 | Automated migrations, tested backup restore, zero-downtime deploy | Managed secrets, TLS, backup encryption |
| **7. Commercialization** | Sustainable operations | Subscription plans, usage metering, billing integration, onboarding | Phase 6 | Accurate quota enforcement and usage reporting per organization | Billing webhook verification, least privilege |

---

## 14. Future Testing and Quality Strategy (PLANNED)

- **Unit & Engine Tests:** Operator edge cases, priority tie-breaking, fallback invariants, and conflict interval math.
- **API & Integration Tests:** Full lifecycle testing against PostgreSQL and provider-independent AI mocks + live model checks.
- **Tenant Isolation & RBAC Tests:** Automated matrix verifying every endpoint denies cross-organization access and unauthorized role actions.
- **Governance, Replay & Shadow Tests:** Verify immutable published snapshots, 100% deterministic replay consistency, and zero side effects from shadow evaluations.
- **Performance, Security & E2E Tests:** Load-test `/v1/decisions/evaluate` latency, run dependency/SAST scans, and run Playwright end-to-end UI flows before production releases.
