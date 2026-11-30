import type {
  ApplicantDecisionResult,
  AuditLog,
  DecisionExplanationResponse,
  DecisionRecordResponse,
  DomainSchemaResponse,
  HealthResponse,
  Policy,
  PolicyCompareResponse,
  PolicyDocumentSummary,
  PolicyVersion,
  RagGenerateRulesResponse,
  RagIndexAllResponse,
  RagIndexResponse,
  RagSearchResponse,
  RagStatusResponse,
  RuleSchema,
  RuleTranslationResponse,
  SimulationResponse,
  ValidationReport,
} from "../types";

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) {
        detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      // ignore parse error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => request<HealthResponse>("/api/health"),
  getDomainSchema: () => request<DomainSchemaResponse>("/api/domain/schema"),

  listPolicies: () => request<Policy[]>("/api/policies"),
  getPolicy: (id: string) => request<Policy>(`/api/policies/${id}`),
  createPolicy: (data: { name: string; description: string; source_instruction?: string; rules?: RuleSchema[] }) =>
    request<Policy>("/api/policies", { method: "POST", body: JSON.stringify(data) }),
  updatePolicyDraft: (
    id: string,
    data: {
      name?: string;
      description?: string;
      source_instruction?: string;
      rules?: RuleSchema[];
      fallback_action?: string;
    }
  ) => request<Policy>(`/api/policies/${id}`, { method: "PUT", body: JSON.stringify(data) }),

  generateRules: (id: string, instruction: string, appendToExisting = false) =>
    request<RuleTranslationResponse>(`/api/policies/${id}/generate-rules`, {
      method: "POST",
      body: JSON.stringify({ instruction, append_to_existing: appendToExisting }),
    }),

  validatePolicy: (id: string) =>
    request<ValidationReport>(`/api/policies/${id}/validate`, { method: "POST" }),

  publishPolicy: (id: string, changeSummary: string) =>
    request<PolicyVersion>(`/api/policies/${id}/publish`, {
      method: "POST",
      body: JSON.stringify({ change_summary: changeSummary }),
    }),

  listVersions: (id: string) => request<PolicyVersion[]>(`/api/policies/${id}/versions`),
  restoreVersion: (id: string, versionNumber: number) =>
    request<Policy>(`/api/policies/${id}/restore`, {
      method: "POST",
      body: JSON.stringify({ version_number: versionNumber }),
    }),

  compareVersions: (id: string, fromVersion: number, toVersion: number, seed = 42, count = 1000) =>
    request<PolicyCompareResponse>(`/api/policies/${id}/compare`, {
      method: "POST",
      body: JSON.stringify({
        from_version: fromVersion,
        to_version: toVersion,
        run_simulation: true,
        seed,
        count,
      }),
    }),

  listAuditLogs: (id: string) => request<AuditLog[]>(`/api/policies/${id}/audit-logs`),

  simulate: (id: string, count = 1000, seed = 42, versionNumber?: number | null) =>
    request<SimulationResponse>(`/api/policies/${id}/simulate`, {
      method: "POST",
      body: JSON.stringify({ count, seed, version_number: versionNumber ?? null }),
    }),

  getExportCsvUrl: (id: string, count = 1000, seed = 42, versionNumber?: number | null) => {
    const params = new URLSearchParams({ count: String(count), seed: String(seed) });
    if (versionNumber != null) params.set("version_number", String(versionNumber));
    return `/api/policies/${id}/simulate/export?${params.toString()}`;
  },

  explainDecision: (policyId: string, applicantId: string, seed = 42, count = 1000, versionNumber?: number | null) =>
    request<DecisionExplanationResponse>("/api/decisions/explain", {
      method: "POST",
      body: JSON.stringify({
        policy_id: policyId,
        applicant_id: applicantId,
        seed,
        count,
        version_number: versionNumber ?? null,
      }),
    }),

  listDocuments: (limit = 50, offset = 0) =>
    request<PolicyDocumentSummary[]>(`/api/documents?limit=${limit}&offset=${offset}`),

  uploadDocument: async (file: File): Promise<PolicyDocumentSummary> => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch("/api/documents/upload", { method: "POST", body: form });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const body = await res.json();
        if (body?.detail) detail = String(body.detail);
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    return res.json() as Promise<PolicyDocumentSummary>;
  },

  getRagStatus: () => request<RagStatusResponse>("/api/rag/status"),

  indexDocument: (documentId: string, forceReindex = false) =>
    request<RagIndexResponse>(`/api/rag/index/${documentId}?force_reindex=${forceReindex}`, {
      method: "POST",
    }),

  indexAllDocuments: (forceReindex = false) =>
    request<RagIndexAllResponse>(`/api/rag/index-all?force_reindex=${forceReindex}`, {
      method: "POST",
    }),

  searchPolicies: (query: string, topK = 5, documentIds?: string[] | null) =>
    request<RagSearchResponse>("/api/rag/search", {
      method: "POST",
      body: JSON.stringify({
        query,
        top_k: topK,
        document_ids: documentIds && documentIds.length > 0 ? documentIds : null,
      }),
    }),

  generateRulesFromRag: (policyId: string, query: string, topK = 3, documentIds?: string[] | null, chunkIds?: string[] | null) =>
    request<RagGenerateRulesResponse>(`/api/policies/${policyId}/generate-from-rag`, {
      method: "POST",
      body: JSON.stringify({
        query,
        top_k: topK,
        document_ids: documentIds && documentIds.length > 0 ? documentIds : null,
        chunk_ids: chunkIds && chunkIds.length > 0 ? chunkIds : null,
      }),
    }),

  approveCandidateRules: (policyId: string, rules: RuleSchema[], appendToExisting = true) =>
    request<Policy>(`/api/policies/${policyId}/approve-rules`, {
      method: "POST",
      body: JSON.stringify({ rules, append_to_existing: appendToExisting }),
    }),

  executeDecision: (policyId: string, applicantId: string, seed = 42, count = 1000, versionNumber?: number | null) =>
    request<{ explanation: DecisionExplanationResponse; audit_record: DecisionRecordResponse }>("/api/decisions/execute", {
      method: "POST",
      body: JSON.stringify({
        policy_id: policyId,
        applicant_id: applicantId,
        seed,
        count,
        version_number: versionNumber ?? null,
      }),
    }),

  listDecisionRecords: (policyId: string, limit = 50, offset = 0) =>
    request<DecisionRecordResponse[]>(`/api/policies/${policyId}/decision-records?limit=${limit}&offset=${offset}`),
};
