import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle, BookOpen, CheckCircle2, Database, FileText, Loader2, Search, Sparkles, Upload } from "lucide-react";
import { api } from "../services/api";
import type {
  PolicyDocumentSummary,
  RagGenerateRulesResponse,
  RagSearchResponse,
  RagStatusResponse,
} from "../types";
import { OutcomeBadge } from "./Badge";

interface Props {
  activePolicyId?: string;
  onApprovedRules?: () => Promise<void>;
}

export function BankingPolicySearch({ activePolicyId, onApprovedRules }: Props) {
  const [documents, setDocuments] = useState<PolicyDocumentSummary[]>([]);
  const [ragStatus, setRagStatus] = useState<RagStatusResponse | null>(null);
  const [query, setQuery] = useState("");
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [topK, setTopK] = useState<number>(5);

  const [loading, setLoading] = useState(false);
  const [indexing, setIndexing] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [approving, setApproving] = useState(false);
  const [selectedChunkIds, setSelectedChunkIds] = useState<string[]>([]);
  const [candidateResult, setCandidateResult] = useState<RagGenerateRulesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [searchResult, setSearchResult] = useState<RagSearchResponse | null>(null);

  const loadData = useCallback(async () => {
    try {
      const [docs, status] = await Promise.all([api.listDocuments(50, 0), api.getRagStatus()]);
      setDocuments(docs);
      setRagStatus(status);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load policy documents");
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError(null);
    setStatusMessage(null);
    try {
      const uploaded = await api.uploadDocument(file);
      setStatusMessage(
        `Uploaded '${uploaded.filename}' (${uploaded.page_count} pages, ${uploaded.chunk_count} chunks).`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "PDF upload failed");
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  };

  const handleIndexAll = async () => {
    setIndexing(true);
    setError(null);
    setStatusMessage(null);
    try {
      const res = await api.indexAllDocuments(false);
      setStatusMessage(
        `Indexed ${res.total_indexed_chunks} new chunk(s) across ${res.documents_processed} document(s) (${res.total_skipped_chunks} already indexed).`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Indexing failed");
    } finally {
      setIndexing(false);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.searchPolicies(query.trim(), topK, selectedDocIds);
      setSearchResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setLoading(false);
    }
  };

  const toggleDocSelection = (id: string) => {
    setSelectedDocIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const toggleChunkSelection = (cid: string) => {
    setSelectedChunkIds((prev) =>
      prev.includes(cid) ? prev.filter((x) => x !== cid) : [...prev, cid]
    );
  };

  const handleGenerateFromEvidence = async () => {
    if (!activePolicyId) {
      setError("Select or create a policy first before generating candidate rules.");
      return;
    }
    setGenerating(true);
    setError(null);
    try {
      const res = await api.generateRulesFromRag(
        activePolicyId,
        query.trim() || "Extract decision rules from selected evidence",
        3,
        selectedDocIds,
        selectedChunkIds.length > 0 ? selectedChunkIds : null
      );
      setCandidateResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Candidate rule generation failed");
    } finally {
      setGenerating(false);
    }
  };

  const handleApproveCandidates = async () => {
    if (!activePolicyId || !candidateResult || candidateResult.translation.rules.length === 0) return;
    setApproving(true);
    setError(null);
    try {
      await api.approveCandidateRules(activePolicyId, candidateResult.translation.rules, true);
      setStatusMessage(
        `Approved and added ${candidateResult.translation.rules.length} grounded rule(s) to the active policy draft.`
      );
      setCandidateResult(null);
      setSelectedChunkIds([]);
      if (onApprovedRules) await onApprovedRules();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to approve candidate rules");
    } finally {
      setApproving(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="bg-white border border-slate-200 rounded-md p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
          <div>
            <h2 className="text-base font-semibold text-[#142A3A] flex items-center gap-2">
              <BookOpen className="w-4 h-4 text-[#287C79]" />
              Banking Policy Search (Local RAG Retrieval)
            </h2>
            <p className="text-xs text-slate-600 mt-0.5">
              Retrieve source-grounded excerpts from uploaded banking policy PDFs using local embeddings and ChromaDB.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <label className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-slate-300 bg-white hover:bg-slate-50 rounded font-medium cursor-pointer">
              {uploading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
              <span>{uploading ? "Uploading..." : "Upload PDF"}</span>
              <input type="file" accept=".pdf,application/pdf" onChange={handleUpload} className="hidden" />
            </label>
            <button
              type="button"
              disabled={indexing || documents.length === 0}
              onClick={handleIndexAll}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-[#142A3A] hover:bg-[#1e3d54] disabled:opacity-50 text-white rounded font-medium cursor-pointer"
            >
              {indexing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Database className="w-3.5 h-3.5" />}
              {indexing ? "Indexing..." : "Index All Documents"}
            </button>
          </div>
        </div>

        {ragStatus && (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs bg-[#F1F5F7] border border-slate-200 rounded p-3">
            <div>
              <span className="text-slate-500 block">Embedding Model</span>
              <span
                className={`font-mono font-semibold ${
                  ragStatus.embedding_model_available ? "text-[#287C79]" : "text-[#C45D52]"
                }`}
              >
                {ragStatus.embedding_model} ({ragStatus.embedding_model_available ? "Ready" : "Unavailable"})
              </span>
            </div>
            <div>
              <span className="text-slate-500 block">Indexed Documents</span>
              <span className="font-mono font-semibold text-[#142A3A]">
                {ragStatus.indexed_documents_count} / {ragStatus.total_documents_count}
              </span>
            </div>
            <div>
              <span className="text-slate-500 block">Vector Chunks in ChromaDB</span>
              <span className="font-mono font-semibold text-[#142A3A]">{ragStatus.indexed_chunks_count}</span>
            </div>
          </div>
        )}

        {ragStatus && !ragStatus.embedding_model_available && ragStatus.embedding_setup_hint && (
          <div className="p-3 bg-[#D69A36]/15 border border-[#D69A36]/40 rounded text-xs text-[#9A6B16]">
            <strong>Setup Required:</strong> {ragStatus.embedding_setup_hint}
          </div>
        )}

        {statusMessage && (
          <div className="p-2.5 bg-[#287C79]/10 border border-[#287C79]/30 rounded text-xs text-[#287C79]">
            {statusMessage}
          </div>
        )}

        {error && (
          <div className="p-2.5 bg-[#C45D52]/10 border border-[#C45D52]/30 rounded text-xs text-[#C45D52] flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSearch} className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
          <div className="md:col-span-9 space-y-1">
            <label className="block text-[11px] font-semibold uppercase text-slate-600">Policy Question</label>
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g., What is the maximum loan-to-value ratio for gold collateral?"
              className="w-full border border-slate-300 rounded px-3 py-2 text-sm text-[#142A3A]"
            />
          </div>
          <div className="md:col-span-1 space-y-1">
            <label className="block text-[11px] font-semibold uppercase text-slate-600">Top K</label>
            <select
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="w-full border border-slate-300 rounded px-2 py-2 text-xs font-mono bg-white"
            >
              {[3, 5, 10, 15].map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
            </select>
          </div>
          <div className="md:col-span-2">
            <button
              type="submit"
              disabled={loading || !query.trim()}
              className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2 bg-[#287C79] hover:bg-[#206562] disabled:opacity-50 text-white text-sm font-medium rounded cursor-pointer"
            >
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />}
              Search
            </button>
          </div>
          {documents.length > 0 && (
            <div className="md:col-span-12 flex flex-wrap items-center gap-2 pt-1">
              <span className="text-[11px] font-semibold uppercase text-slate-500">Scope:</span>
              <button
                type="button"
                onClick={() => setSelectedDocIds([])}
                className={`px-2.5 py-1 rounded border text-xs cursor-pointer ${
                  selectedDocIds.length === 0
                    ? "bg-[#142A3A] text-white border-[#142A3A]"
                    : "bg-white text-slate-700 border-slate-300 hover:bg-slate-50"
                }`}
              >
                All Documents ({documents.length})
              </button>
              {documents.map((d) => {
                const selected = selectedDocIds.includes(d.id);
                return (
                  <button
                    key={d.id}
                    type="button"
                    onClick={() => toggleDocSelection(d.id)}
                    className={`px-2.5 py-1 rounded border text-xs font-mono cursor-pointer ${
                      selected
                        ? "bg-[#287C79] text-white border-[#287C79]"
                        : "bg-white text-slate-700 border-slate-300 hover:bg-slate-50"
                    }`}
                  >
                    {d.filename} ({d.page_count}p)
                  </button>
                );
              })}
            </div>
          )}
        </form>
      </div>

      {searchResult && (
        <div className="bg-white border border-slate-200 rounded-md p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-2">
            <div>
              <h3 className="text-sm font-semibold text-[#142A3A]">
                Retrieved Excerpts ({searchResult.total_hits})
              </h3>
              <span className="text-[11px] font-mono text-slate-500">
                embedding: {searchResult.embedding_model}
              </span>
            </div>
            {searchResult.hits.length > 0 && activePolicyId && (
              <button
                type="button"
                disabled={generating}
                onClick={handleGenerateFromEvidence}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-[#142A3A] hover:bg-[#1e3d54] disabled:opacity-50 text-white text-xs font-medium rounded cursor-pointer"
              >
                {generating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                {generating
                  ? "Generating Rules..."
                  : selectedChunkIds.length > 0
                  ? `Generate Rules from ${selectedChunkIds.length} Selected Excerpt(s)`
                  : "Generate Candidate Rules from Top Evidence"}
              </button>
            )}
          </div>

          {searchResult.message && (
            <div className="p-3 bg-[#D69A36]/15 border border-[#D69A36]/40 rounded text-xs text-[#9A6B16]">
              {searchResult.message}
            </div>
          )}

          <div className="space-y-3">
            {searchResult.hits.map((hit) => {
              const checked = selectedChunkIds.includes(hit.chunk_id);
              return (
                <div
                  key={hit.chunk_id}
                  className={`border rounded p-4 space-y-2 ${
                    checked ? "border-[#287C79] bg-[#287C79]/5" : "border-slate-200 bg-[#F1F5F7]/50"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleChunkSelection(hit.chunk_id)}
                        title="Select excerpt as evidence for rule generation"
                        className="rounded border-slate-300 text-[#287C79]"
                      />
                      <span className="inline-flex items-center gap-1 font-mono font-semibold text-[#142A3A]">
                        <FileText className="w-3.5 h-3.5 text-[#287C79]" />
                        {hit.document_name}
                      </span>
                      <span className="px-2 py-0.5 bg-white border border-slate-300 rounded font-mono text-[11px]">
                        Page {hit.page_number}
                      </span>
                      {hit.section_heading && (
                        <span className="px-2 py-0.5 bg-white border border-slate-200 rounded text-[11px] text-slate-700">
                          {hit.section_heading}
                        </span>
                      )}
                      {hit.clause_ref && (
                        <span className="px-2 py-0.5 bg-[#142A3A] text-white rounded font-mono text-[11px]">
                          Clause {hit.clause_ref}
                        </span>
                      )}
                    </div>
                    <span className="font-mono text-[11px] font-semibold text-[#287C79]">
                      similarity: {hit.score.toFixed(3)}
                    </span>
                  </div>
                  <p className="text-xs text-[#142A3A] whitespace-pre-wrap leading-relaxed font-sans bg-white border border-slate-200 rounded p-3">
                    {hit.text}
                  </p>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {candidateResult && (
        <div className="bg-white border-2 border-[#D69A36]/60 rounded-md p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
            <div>
              <h3 className="text-sm font-semibold text-[#142A3A]">
                Candidate Rules Pending Manual Approval ({candidateResult.translation.rules.length})
              </h3>
              <p className="text-xs text-slate-600">
                Candidate rules are disabled until you explicitly approve and add them to the active policy draft.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setCandidateResult(null)}
                className="px-3 py-1.5 border border-slate-300 rounded text-xs font-medium cursor-pointer"
              >
                Discard
              </button>
              {candidateResult.translation.rules.length > 0 && (
                <button
                  type="button"
                  disabled={approving}
                  onClick={handleApproveCandidates}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-[#287C79] hover:bg-[#206562] disabled:opacity-50 text-white text-xs font-medium rounded cursor-pointer"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  {approving ? "Approving..." : "Approve & Add to Policy Draft"}
                </button>
              )}
            </div>
          </div>

          {candidateResult.translation.clarification_needed && (
            <div className="p-3 bg-[#D69A36]/15 border border-[#D69A36]/40 rounded text-xs text-[#9A6B16] space-y-1">
              <div className="font-semibold">Human Review Flags:</div>
              {candidateResult.translation.unknown_fields.length > 0 && (
                <div>Unsupported fields: {candidateResult.translation.unknown_fields.join(", ")}</div>
              )}
              {candidateResult.translation.ambiguities.map((a, i) => (
                <div key={i}>• {a}</div>
              ))}
            </div>
          )}

          <div className="space-y-2.5">
            {candidateResult.translation.rules.map((r) => {
              const prov = r.metadata?.provenance as Record<string, unknown> | undefined;
              return (
                <div key={r.rule_id} className="border border-slate-200 rounded p-3 bg-[#F1F5F7] text-xs space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-[#142A3A]">
                      {r.rule_id} · P{r.priority} · {r.rule_name}
                    </span>
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 bg-[#D69A36]/15 border border-[#D69A36]/40 text-[#9A6B16] rounded font-mono text-[10px]">
                        PENDING APPROVAL
                      </span>
                      <OutcomeBadge outcome={r.action} />
                    </div>
                  </div>
                  {r.condition_explanation && <p className="text-slate-700">{r.condition_explanation}</p>}
                  <div className="font-mono text-[11px] bg-white border border-slate-200 rounded p-2">
                    {r.conditions.map((c) => `${c.field} ${c.operator} ${JSON.stringify(c.value)}`).join(` ${r.logical_operator} `) || "No conditions"}
                  </div>
                  {prov && (
                    <div className="text-[11px] font-mono text-slate-600">
                      Evidence: {String(prov.source_document_name || "")} · Page {String(prov.source_page || "")}
                      {prov.source_section ? ` · ${String(prov.source_section)}` : ""}
                      {prov.source_clause ? ` · Clause ${String(prov.source_clause)}` : ""}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
