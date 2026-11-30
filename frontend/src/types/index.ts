export type LogicalOperator = "AND" | "OR";

export type RuleOperator =
  | "equals"
  | "not_equals"
  | "greater_than"
  | "greater_than_or_equal"
  | "less_than"
  | "less_than_or_equal"
  | "in"
  | "not_in"
  | "between"
  | "exists";

export type RuleAction = "APPROVE" | "REJECT" | "REFER" | "MANUAL_REVIEW";

export type FallbackAction = "NO_MATCH" | "MANUAL_REVIEW" | "REFER";

export interface RuleCondition {
  field: string;
  operator: RuleOperator;
  value: unknown;
}

export interface RuleSchema {
  rule_id: string;
  rule_name: string;
  description: string;
  condition_explanation?: string;
  priority: number;
  conditions: RuleCondition[];
  logical_operator: LogicalOperator;
  action: RuleAction;
  enabled: boolean;
  metadata: Record<string, unknown>;
}

export interface ValidationFinding {
  severity: "error" | "warning" | "info";
  category: string;
  affected_rule_ids: string[];
  explanation: string;
  suggested_correction: string;
}

export interface ValidationReport {
  is_valid: boolean;
  error_count: number;
  warning_count: number;
  info_count: number;
  definite_conflicts: ValidationFinding[];
  possible_overlaps: ValidationFinding[];
  findings: ValidationFinding[];
  ai_summary?: string | null;
}

export interface Policy {
  id: string;
  name: string;
  description: string;
  domain: string;
  draft_instruction: string;
  draft_rules: RuleSchema[];
  draft_validation: ValidationReport | null;
  is_draft_validated: boolean;
  fallback_action: FallbackAction;
  published_version: number | null;
  created_by: string;
  updated_by: string;
  created_at: string;
  updated_at: string;
}

export interface PolicyVersion {
  id: string;
  policy_id: string;
  version_number: number;
  status: string;
  source_instruction: string;
  rules: RuleSchema[];
  validation_report: ValidationReport | null;
  fallback_action: FallbackAction;
  change_summary: string;
  created_by: string;
  created_at: string;
}

export interface AuditLog {
  id: string;
  policy_id: string;
  action: string;
  actor: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface RuleTranslationResponse {
  raw_instruction: string;
  rules: RuleSchema[];
  ambiguities: string[];
  unknown_fields: string[];
  omitted_conditions: string[];
  clarification_needed: boolean;
  clarification_questions: string[];
  model_used: string;
  ollama_raw_response?: string | null;
}

export interface ApplicantRecord {
  applicant_id: string;
  employment_type: string;
  monthly_income: number;
  cibil_score: number;
  monthly_emi: number;
  monthly_obligations: number;
  foir: number;
  requested_loan_amount: number;
  employment_months: number;
  is_synthetic: boolean;
}

export interface EvaluatedConditionResult {
  field: string;
  operator: string;
  expected_value: unknown;
  actual_value: unknown;
  matched: boolean;
  reason: string;
}

export interface RuleEvaluationResult {
  rule_id: string;
  rule_name: string;
  priority: number;
  action: RuleAction;
  enabled: boolean;
  matched: boolean;
  logical_operator: string;
  condition_results: EvaluatedConditionResult[];
}

export interface ApplicantDecisionResult {
  applicant: ApplicantRecord;
  final_outcome: string;
  matched_rule_ids: string[];
  winning_rule_id: string | null;
  winning_rule_name: string | null;
  unmatched_rule_ids: string[];
  conflict_detected: boolean;
  conflicting_actions: string[];
  is_unmatched: boolean;
  manual_review_required: boolean;
  reason: string;
  evaluated_rules: RuleEvaluationResult[];
}

export interface SimulationSummary {
  total_applicants: number;
  approved_count: number;
  rejected_count: number;
  referred_count: number;
  manual_review_count: number;
  no_match_count: number;
  conflict_count: number;
  seed: number;
  is_synthetic: boolean;
  disclaimer: string;
}

export interface SimulationResponse {
  policy_id: string;
  version_number: number | null;
  summary: SimulationSummary;
  results: ApplicantDecisionResult[];
}

export interface DecisionExplanationResponse {
  applicant: ApplicantRecord;
  final_outcome: string;
  manual_review_required: boolean;
  winning_rule_id: string | null;
  winning_rule_name: string | null;
  matched_conditions: string[];
  failed_conditions: string[];
  conflict_detected: boolean;
  explanation_lines: string[];
  evidence_references?: Array<{
    rule_id?: string;
    source_document_name?: string;
    source_page?: number;
    source_section?: string;
    source_clause?: string;
    source_text?: string;
    source_chunk_id?: string;
  }>;
  summary: string;
  evaluated_rules: RuleEvaluationResult[];
}

export interface DecisionRecordResponse {
  id: string;
  policy_id: string;
  policy_version: number | null;
  applicant_id: string;
  sanitized_input: Record<string, unknown>;
  executed_rule_ids: string[];
  matched_rule_ids: string[];
  winning_rule_id: string | null;
  final_outcome: string;
  manual_review_required: boolean;
  rules_manually_approved: boolean;
  evidence_references: Array<Record<string, unknown>>;
  reason: string;
  executed_by: string;
  created_at: string;
}

export interface RagGenerateRulesResponse {
  policy_id: string;
  query: string;
  retrieved_evidence: RagSearchHit[];
  translation: RuleTranslationResponse;
}

export interface RuleDiffItem {
  rule_id: string;
  change_type: "added" | "removed" | "modified" | "unchanged";
  before: RuleSchema | null;
  after: RuleSchema | null;
  changed_fields: string[];
}

export interface ChangedApplicantOutcome {
  applicant_id: string;
  employment_type: string;
  monthly_income: number;
  cibil_score: number;
  foir: number;
  from_outcome: string;
  to_outcome: string;
  from_rule_id: string | null;
  to_rule_id: string | null;
}

export interface PolicyCompareResponse {
  policy_id: string;
  from_version: number;
  to_version: number;
  diffs: RuleDiffItem[];
  simulation_delta: {
    seed: number;
    count: number;
    from_summary: SimulationSummary;
    to_summary: SimulationSummary;
    outcome_shifts: number;
  } | null;
  changed_applicants: ChangedApplicantOutcome[];
}

export interface HealthResponse {
  status: "healthy" | "degraded" | "unhealthy";
  backend: string;
  database: { connected: boolean; error: string | null };
  ollama: {
    connected: boolean;
    base_url: string;
    configured_model: string;
    model_available: boolean;
    available_models: string[];
    error: string | null;
  };
  default_user: string;
}

export interface DomainSchemaResponse {
  domain: string;
  fields: Record<string, { type: string; description: string; allowed_values?: string[]; min?: number; max?: number; unit?: string }>;
  operators: RuleOperator[];
  logical_operators: LogicalOperator[];
  actions: RuleAction[];
}

export interface PolicyDocumentSummary {
  id: string;
  filename: string;
  content_sha256: string;
  file_size_bytes: number;
  page_count: number;
  chunk_count: number;
  extraction_status: string;
  extraction_error: string | null;
  extractor_used: string;
  uploaded_by: string;
  created_at: string;
  duplicate_of_document_id: string | null;
}

export interface RagStatusResponse {
  embedding_model: string;
  embedding_model_available: boolean;
  embedding_setup_hint: string | null;
  collection_name: string;
  indexed_chunks_count: number;
  indexed_documents_count: number;
  total_documents_count: number;
}

export interface RagIndexResponse {
  document_id: string;
  document_name: string;
  indexed_chunks: number;
  skipped_existing_chunks: number;
  deleted_stale_chunks: number;
  embedding_model: string;
  status: string;
}

export interface RagIndexAllResponse {
  documents_processed: number;
  total_indexed_chunks: number;
  total_skipped_chunks: number;
  results: RagIndexResponse[];
}

export interface RagSearchHit {
  chunk_id: string;
  document_id: string;
  document_name: string;
  page_number: number;
  section_heading: string | null;
  clause_ref: string | null;
  score: number;
  text: string;
}

export interface RagSearchResponse {
  query: string;
  embedding_model: string;
  total_hits: number;
  low_relevance_warning: boolean;
  message: string | null;
  hits: RagSearchHit[];
}
