import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  FileSearch,
  GitBranch,
  History,
  LayoutDashboard,
  Layers,
  Play,
  Plus,
  Settings,
  Sparkles,
  Table2,
} from "lucide-react";
import { ApplicantSimulator } from "./components/ApplicantSimulator";
import { ConflictInspector } from "./components/ConflictInspector";
import { DecisionExplanationView } from "./components/DecisionExplanationView";
import { DecisionTable } from "./components/DecisionTable";
import { NlRuleEditor } from "./components/NlRuleEditor";
import { SettingsStatus } from "./components/SettingsStatus";
import { VersionHistory } from "./components/VersionHistory";
import { VisualRuleFlow } from "./components/VisualRuleFlow";
import { api } from "./services/api";
import type {
  ApplicantDecisionResult,
  AuditLog,
  DecisionExplanationResponse,
  DomainSchemaResponse,
  HealthResponse,
  Policy,
  PolicyVersion,
  RuleSchema,
  SimulationResponse,
} from "./types";

type PageKey =
  | "dashboard"
  | "workspace"
  | "nl_editor"
  | "decision_table"
  | "conflicts"
  | "visual_flow"
  | "simulator"
  | "explanation"
  | "versions"
  | "settings";

const NAV_ITEMS: { key: PageKey; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { key: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { key: "workspace", label: "Policy Workspace", icon: Layers },
  { key: "nl_editor", label: "NL Rule Editor", icon: Sparkles },
  { key: "decision_table", label: "Decision Table", icon: Table2 },
  { key: "conflicts", label: "Conflict Inspector", icon: AlertTriangle },
  { key: "visual_flow", label: "Visual Rule Flow", icon: GitBranch },
  { key: "simulator", label: "Applicant Simulator", icon: Play },
  { key: "explanation", label: "Decision Explanation", icon: FileSearch },
  { key: "versions", label: "Version History", icon: History },
  { key: "settings", label: "Settings & AI Status", icon: Settings },
];

export default function App() {
  const [page, setPage] = useState<PageKey>("workspace");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [domainSchema, setDomainSchema] = useState<DomainSchemaResponse | null>(null);
  const [policies, setPolicies] = useState<Policy[]>([]);
  const [selectedPolicyId, setSelectedPolicyId] = useState<string>("");
  const [activePolicy, setActivePolicy] = useState<Policy | null>(null);

  const [draftInstruction, setDraftInstruction] = useState("");
  const [draftRules, setDraftRules] = useState<RuleSchema[]>([]);
  const [fallbackAction, setFallbackAction] = useState<string>("NO_MATCH");
  const [versions, setVersions] = useState<PolicyVersion[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [simulation, setSimulation] = useState<SimulationResponse | null>(null);
  const [selectedApplicant, setSelectedApplicant] = useState<ApplicantDecisionResult | null>(null);
  const [explanation, setExplanation] = useState<DecisionExplanationResponse | null>(null);

  const [saving, setSaving] = useState(false);
  const [validating, setValidating] = useState(false);
  const [simulating, setSimulating] = useState(false);
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [showNewModal, setShowNewModal] = useState(false);
  const [newPolicyName, setNewPolicyName] = useState("");
  const [newPolicyDesc, setNewPolicyDesc] = useState("");

  const refreshHealth = useCallback(async () => {
    try {
      const h = await api.getHealth();
      setHealth(h);
    } catch {
      setHealth(null);
    }
  }, []);

  const loadPolicyDetails = useCallback(async (id: string) => {
    const [p, vers, logs] = await Promise.all([
      api.getPolicy(id),
      api.listVersions(id),
      api.listAuditLogs(id),
    ]);
    setActivePolicy(p);
    setDraftInstruction(p.draft_instruction);
    setDraftRules(p.draft_rules);
    setFallbackAction(p.fallback_action || "NO_MATCH");
    setVersions(vers);
    setAuditLogs(logs);
  }, []);

  useEffect(() => {
    (async () => {
      try {
        await refreshHealth();
        const [schema, pols] = await Promise.all([api.getDomainSchema(), api.listPolicies()]);
        setDomainSchema(schema);
        setPolicies(pols);
        if (pols.length > 0) {
          setSelectedPolicyId(pols[0].id);
          await loadPolicyDetails(pols[0].id);
        }
      } catch (err) {
        setBannerError(err instanceof Error ? err.message : "Failed to connect to backend API");
      }
    })();
  }, [refreshHealth, loadPolicyDetails]);

  const handleSelectPolicy = async (id: string) => {
    setSelectedPolicyId(id);
    setSimulation(null);
    setSelectedApplicant(null);
    setExplanation(null);
    await loadPolicyDetails(id);
  };

  const handleCreatePolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newPolicyName.trim()) return;
    const created = await api.createPolicy({
      name: newPolicyName.trim(),
      description: newPolicyDesc.trim(),
    });
    const list = await api.listPolicies();
    setPolicies(list);
    setSelectedPolicyId(created.id);
    await loadPolicyDetails(created.id);
    setNewPolicyName("");
    setNewPolicyDesc("");
    setShowNewModal(false);
  };

  const handleSaveDraft = async () => {
    if (!activePolicy) return;
    setSaving(true);
    setBannerError(null);
    try {
      const updated = await api.updatePolicyDraft(activePolicy.id, {
        source_instruction: draftInstruction,
        rules: draftRules,
        fallback_action: fallbackAction,
      });
      setActivePolicy(updated);
      setAuditLogs(await api.listAuditLogs(activePolicy.id));
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : "Failed to save draft");
    } finally {
      setSaving(false);
    }
  };

  const handleValidate = async () => {
    if (!activePolicy) return;
    setValidating(true);
    setBannerError(null);
    try {
      await api.updatePolicyDraft(activePolicy.id, {
        source_instruction: draftInstruction,
        rules: draftRules,
        fallback_action: fallbackAction,
      });
      await api.validatePolicy(activePolicy.id);
      await loadPolicyDetails(activePolicy.id);
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : "Validation failed");
    } finally {
      setValidating(false);
    }
  };

  const handleGenerateRules = async (instruction: string, append: boolean) => {
    if (!activePolicy) throw new Error("No policy selected");
    const res = await api.generateRules(activePolicy.id, instruction, append);
    await loadPolicyDetails(activePolicy.id);
    return res;
  };

  const handleApplyRules = async (rules: RuleSchema[], instruction: string, append: boolean) => {
    if (!activePolicy) return;
    const merged = append ? [...draftRules, ...rules] : rules;
    await api.updatePolicyDraft(activePolicy.id, {
      source_instruction: instruction,
      rules: merged,
    });
    await loadPolicyDetails(activePolicy.id);
  };

  const handleRunSimulation = async (count: number, seed: number, versionNumber: number | null) => {
    if (!activePolicy) return;
    setSimulating(true);
    setBannerError(null);
    try {
      const sim = await api.simulate(activePolicy.id, count, seed, versionNumber);
      setSimulation(sim);
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : "Simulation failed");
    } finally {
      setSimulating(false);
    }
  };

  const handleInspectApplicant = async (res: ApplicantDecisionResult) => {
    if (!activePolicy || !simulation) return;
    setSelectedApplicant(res);
    setPage("explanation");
    try {
      const exp = await api.explainDecision(
        activePolicy.id,
        res.applicant.applicant_id,
        simulation.summary.seed,
        simulation.summary.total_applicants,
        simulation.version_number
      );
      setExplanation(exp);
    } catch {
      setExplanation(null);
    }
  };

  const handlePublish = async (summary: string) => {
    if (!activePolicy) return;
    await api.publishPolicy(activePolicy.id, summary);
    await loadPolicyDetails(activePolicy.id);
    setPolicies(await api.listPolicies());
  };

  const handleRestore = async (versionNumber: number) => {
    if (!activePolicy) return;
    await api.restoreVersion(activePolicy.id, versionNumber);
    await loadPolicyDetails(activePolicy.id);
  };

  const handleCompare = async (fromV: number, toV: number) => {
    if (!activePolicy) throw new Error("No policy selected");
    return api.compareVersions(activePolicy.id, fromV, toV);
  };

  const ollamaOk = Boolean(health?.ollama.connected && health?.ollama.model_available);

  return (
    <div className="min-h-screen flex bg-[#F1F5F7] text-[#142A3A]">
      {/* Sidebar */}
      <aside className="w-64 bg-[#142A3A] text-white flex flex-col shrink-0">
        <div className="p-5 border-b border-white/10">
          <div className="flex items-center gap-2 font-semibold text-base tracking-tight">
            <Activity className="w-5 h-5 text-[#287C79]" />
            <span>Rule Whisperer</span>
          </div>
          <p className="text-[11px] text-slate-300 mt-1">
            AI Decision Policy Workbench
          </p>
        </div>

        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {NAV_ITEMS.map(({ key, label, icon: Icon }) => {
            const active = page === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => setPage(key)}
                className={`w-full flex items-center gap-2.5 px-3 py-2 rounded text-xs font-medium transition-colors cursor-pointer ${
                  active ? "bg-[#287C79] text-white" : "text-slate-300 hover:bg-white/10 hover:text-white"
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{label}</span>
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-white/10 text-[11px] space-y-1">
          <div className="flex items-center justify-between">
            <span className="text-slate-400">Local AI</span>
            <span className={`font-mono font-semibold ${ollamaOk ? "text-[#4fd1c5]" : "text-[#fc8181]"}`}>
              {ollamaOk ? health?.ollama.configured_model : "Offline"}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400">Database</span>
            <span className="font-mono text-slate-200">
              {health?.database.connected ? "SQLite OK" : "Error"}
            </span>
          </div>
        </div>
      </aside>

      {/* Main content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="bg-white border-b border-slate-200 px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Policy:</label>
            <select
              value={selectedPolicyId}
              onChange={(e) => handleSelectPolicy(e.target.value)}
              className="border border-slate-300 rounded px-3 py-1.5 text-sm font-medium text-[#142A3A] bg-white"
            >
              {policies.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} {p.published_version ? `(v${p.published_version})` : "(Draft)"}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => setShowNewModal(true)}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 border border-slate-300 rounded text-xs font-medium hover:bg-slate-50 cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" /> New Policy
            </button>
          </div>

          {activePolicy && (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-mono text-slate-600 px-2 py-0.5 bg-[#F1F5F7] border border-slate-200 rounded">
                Rules: <strong className="text-[#142A3A]">{draftRules.length}</strong>
              </span>
              <span
                className={`px-2 py-0.5 rounded font-medium border ${
                  activePolicy.is_draft_validated
                    ? "bg-[#287C79]/12 text-[#287C79] border-[#287C79]/30"
                    : "bg-[#D69A36]/15 text-[#9A6B16] border-[#D69A36]/40"
                }`}
              >
                {activePolicy.is_draft_validated ? "Validated" : "Draft (Unvalidated)"}
              </span>
              <span
                className={`px-2 py-0.5 rounded font-mono font-medium border ${
                  activePolicy.published_version
                    ? "bg-[#142A3A] text-white border-[#142A3A]"
                    : "bg-slate-100 text-slate-500 border-slate-300"
                }`}
              >
                {activePolicy.published_version ? `Published v${activePolicy.published_version}` : "Unpublished"}
              </span>
            </div>
          )}
        </header>

        <main className="flex-1 p-6 space-y-5 overflow-y-auto">
          {bannerError && (
            <div className="p-3 bg-[#C45D52]/10 border border-[#C45D52]/30 rounded text-xs text-[#C45D52] flex items-center justify-between">
              <span>{bannerError}</span>
              <button type="button" onClick={() => setBannerError(null)} className="underline cursor-pointer">
                Dismiss
              </button>
            </div>
          )}

          {page === "dashboard" && activePolicy && (
            <div className="space-y-5">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="bg-white border border-slate-200 rounded-md p-4 flex flex-col justify-between">
                  <div className="text-[11px] text-slate-500 uppercase tracking-wider font-semibold">
                    Selected Policy Rules
                  </div>
                  <div className="mt-2 flex items-baseline justify-between">
                    <span className="text-2xl font-mono font-bold text-[#142A3A]">{draftRules.length}</span>
                    <span className="text-xs font-mono text-slate-500">
                      {draftRules.filter((r) => r.enabled).length} enabled
                    </span>
                  </div>
                </div>

                <div className="bg-white border border-slate-200 rounded-md p-4 flex flex-col justify-between">
                  <div className="text-[11px] text-slate-500 uppercase tracking-wider font-semibold">
                    Draft Validation Status
                  </div>
                  <div className="mt-2">
                    <span
                      className={`inline-flex items-center px-2.5 py-1 rounded text-xs font-semibold border ${
                        activePolicy.is_draft_validated
                          ? "bg-[#287C79]/12 text-[#287C79] border-[#287C79]/30"
                          : "bg-[#D69A36]/15 text-[#9A6B16] border-[#D69A36]/40"
                      }`}
                    >
                      {activePolicy.is_draft_validated ? "Validated — Ready to Publish" : "Draft — Needs Validation"}
                    </span>
                  </div>
                </div>

                <div className="bg-white border border-slate-200 rounded-md p-4 flex flex-col justify-between">
                  <div className="text-[11px] text-slate-500 uppercase tracking-wider font-semibold">
                    Publication Status
                  </div>
                  <div className="mt-2 flex items-center justify-between">
                    <span
                      className={`inline-flex items-center px-2.5 py-1 rounded text-xs font-mono font-semibold border ${
                        activePolicy.published_version
                          ? "bg-[#142A3A] text-white border-[#142A3A]"
                          : "bg-slate-100 text-slate-600 border-slate-300"
                      }`}
                    >
                      {activePolicy.published_version ? `Published v${activePolicy.published_version}` : "Draft Only"}
                    </span>
                    <span className="text-xs font-mono text-slate-500">{versions.length} ver(s)</span>
                  </div>
                </div>

                <div className="bg-white border border-slate-200 rounded-md p-4 flex flex-col justify-between">
                  <div className="text-[11px] text-slate-500 uppercase tracking-wider font-semibold">
                    Validation Findings
                  </div>
                  <div className="mt-2 flex items-baseline justify-between">
                    <span
                      className={`text-2xl font-mono font-bold ${
                        (activePolicy.draft_validation?.error_count ?? 0) > 0
                          ? "text-[#C45D52]"
                          : "text-[#287C79]"
                      }`}
                    >
                      {activePolicy.draft_validation?.error_count ?? "—"}
                    </span>
                    <span className="text-xs font-mono text-slate-500">
                      {activePolicy.draft_validation?.warning_count ?? 0} warning(s)
                    </span>
                  </div>
                </div>
              </div>

              <div className="bg-white border border-slate-200 rounded-md p-5 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-base font-semibold text-[#142A3A]">{activePolicy.name}</h2>
                    <p className="text-xs text-slate-600 mt-0.5">
                      {activePolicy.description || "Configurable demonstration policy."}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <button
                      type="button"
                      onClick={() => setPage("nl_editor")}
                      className="px-2.5 py-1.5 border border-slate-300 rounded hover:bg-slate-50 font-medium cursor-pointer"
                    >
                      Edit Instructions
                    </button>
                    <button
                      type="button"
                      onClick={() => setPage("visual_flow")}
                      className="px-2.5 py-1.5 border border-slate-300 rounded hover:bg-slate-50 font-medium cursor-pointer"
                    >
                      Visual Flow
                    </button>
                    <button
                      type="button"
                      onClick={() => setPage("simulator")}
                      className="px-2.5 py-1.5 bg-[#287C79] text-white rounded hover:bg-[#206562] font-medium cursor-pointer"
                    >
                      Run Simulator
                    </button>
                  </div>
                </div>
                <div className="p-3 bg-[#F1F5F7] border border-slate-200 rounded text-xs font-mono text-[#142A3A]">
                  {activePolicy.draft_instruction || "No natural-language instruction recorded."}
                </div>
                <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-500 font-mono">
                  <span>Policies in workspace: {policies.length}</span>
                  <span>Unmatched fallback: {fallbackAction}</span>
                  <span>Updated by: {activePolicy.updated_by}</span>
                </div>
              </div>

              {simulation && (
                <ApplicantSimulator
                  policyId={activePolicy.id}
                  versions={versions}
                  simulation={simulation}
                  onRunSimulation={handleRunSimulation}
                  onInspectApplicant={handleInspectApplicant}
                  simulating={simulating}
                />
              )}
            </div>
          )}

          {page === "workspace" && activePolicy && (
            <div className="space-y-5">
              <NlRuleEditor
                instruction={draftInstruction}
                onInstructionChange={setDraftInstruction}
                onGenerate={handleGenerateRules}
                onApplyRules={handleApplyRules}
                ollamaConnected={ollamaOk}
              />
              <DecisionTable
                rules={draftRules}
                domainSchema={domainSchema}
                fallbackAction={fallbackAction}
                onFallbackActionChange={setFallbackAction}
                onChange={setDraftRules}
                onSaveDraft={handleSaveDraft}
                onValidate={handleValidate}
                saving={saving}
                validating={validating}
                isValidated={activePolicy.is_draft_validated}
              />
              <ConflictInspector
                report={activePolicy.draft_validation}
                onRunValidation={handleValidate}
                validating={validating}
              />
              <ApplicantSimulator
                policyId={activePolicy.id}
                versions={versions}
                simulation={simulation}
                onRunSimulation={handleRunSimulation}
                onInspectApplicant={handleInspectApplicant}
                simulating={simulating}
              />
            </div>
          )}

          {page === "nl_editor" && activePolicy && (
            <NlRuleEditor
              instruction={draftInstruction}
              onInstructionChange={setDraftInstruction}
              onGenerate={handleGenerateRules}
              onApplyRules={handleApplyRules}
              ollamaConnected={ollamaOk}
            />
          )}

          {page === "decision_table" && activePolicy && (
            <DecisionTable
              rules={draftRules}
              domainSchema={domainSchema}
              fallbackAction={fallbackAction}
              onFallbackActionChange={setFallbackAction}
              onChange={setDraftRules}
              onSaveDraft={handleSaveDraft}
              onValidate={handleValidate}
              saving={saving}
              validating={validating}
              isValidated={activePolicy.is_draft_validated}
            />
          )}

          {page === "conflicts" && activePolicy && (
            <ConflictInspector
              report={activePolicy.draft_validation}
              onRunValidation={handleValidate}
              validating={validating}
            />
          )}

          {page === "visual_flow" && (
            <VisualRuleFlow rules={draftRules} fallbackAction={fallbackAction} />
          )}

          {page === "simulator" && activePolicy && (
            <ApplicantSimulator
              policyId={activePolicy.id}
              versions={versions}
              simulation={simulation}
              onRunSimulation={handleRunSimulation}
              onInspectApplicant={handleInspectApplicant}
              simulating={simulating}
            />
          )}

          {page === "explanation" && (
            <DecisionExplanationView selectedResult={selectedApplicant} explanation={explanation} />
          )}

          {page === "versions" && activePolicy && (
            <VersionHistory
              policy={activePolicy}
              versions={versions}
              auditLogs={auditLogs}
              onPublish={handlePublish}
              onRestore={handleRestore}
              onCompare={handleCompare}
            />
          )}

          {page === "settings" && (
            <SettingsStatus
              health={health}
              domainSchema={domainSchema}
              onRefreshHealth={refreshHealth}
            />
          )}
        </main>
      </div>

      {/* Create Policy Modal */}
      {showNewModal && (
        <div className="fixed inset-0 bg-black/40 flex items-center justify-center p-4 z-50">
          <form onSubmit={handleCreatePolicy} className="bg-white rounded-md border border-slate-200 p-5 w-full max-w-md space-y-4">
            <h3 className="text-base font-semibold text-[#142A3A]">Create New Decision Policy</h3>
            <div className="space-y-2">
              <label className="block text-xs font-semibold text-slate-600">Policy Name</label>
              <input
                type="text"
                required
                value={newPolicyName}
                onChange={(e) => setNewPolicyName(e.target.value)}
                placeholder="e.g., Salaried Home Loan Policy"
                className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
              />
            </div>
            <div className="space-y-2">
              <label className="block text-xs font-semibold text-slate-600">Description</label>
              <textarea
                rows={3}
                value={newPolicyDesc}
                onChange={(e) => setNewPolicyDesc(e.target.value)}
                placeholder="Brief scope of this demonstration policy..."
                className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowNewModal(false)}
                className="px-3 py-1.5 border border-slate-300 rounded text-xs font-medium cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-1.5 bg-[#287C79] text-white rounded text-xs font-medium cursor-pointer"
              >
                Create Policy
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
