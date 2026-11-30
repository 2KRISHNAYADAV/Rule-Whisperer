import React, { useState } from "react";
import { GitCompare, History, RotateCcw, UploadCloud } from "lucide-react";
import type { AuditLog, Policy, PolicyCompareResponse, PolicyVersion } from "../types";

interface Props {
  policy: Policy;
  versions: PolicyVersion[];
  auditLogs: AuditLog[];
  onPublish: (summary: string) => Promise<void>;
  onRestore: (versionNumber: number) => Promise<void>;
  onCompare: (fromVersion: number, toVersion: number) => Promise<PolicyCompareResponse>;
}

export function VersionHistory({ policy, versions, auditLogs, onPublish, onRestore, onCompare }: Props) {
  const [summary, setSummary] = useState("Policy rules updated and validated");
  const [publishing, setPublishing] = useState(false);
  const [publishError, setPublishError] = useState<string | null>(null);

  const [fromVer, setFromVer] = useState<number>(versions[1]?.version_number ?? versions[0]?.version_number ?? 1);
  const [toVer, setToVer] = useState<number>(versions[0]?.version_number ?? 1);
  const [compareResult, setCompareResult] = useState<PolicyCompareResponse | null>(null);
  const [comparing, setComparing] = useState(false);

  const handlePublish = async () => {
    setPublishing(true);
    setPublishError(null);
    try {
      await onPublish(summary);
    } catch (err) {
      setPublishError(err instanceof Error ? err.message : "Publish failed");
    } finally {
      setPublishing(false);
    }
  };

  const handleCompare = async () => {
    setComparing(true);
    try {
      const res = await onCompare(fromVer, toVer);
      setCompareResult(res);
    } finally {
      setComparing(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="bg-white border border-slate-200 rounded-md p-5 space-y-3">
        <h2 className="text-base font-semibold text-[#142A3A] flex items-center gap-2">
          <UploadCloud className="w-4 h-4 text-[#287C79]" />
          Publish Validated Draft as Immutable Version
        </h2>
        <div className="flex flex-wrap items-center gap-3">
          <input
            type="text"
            value={summary}
            onChange={(e) => setSummary(e.target.value)}
            placeholder="Change summary..."
            className="flex-1 min-w-[240px] border border-slate-300 rounded px-3 py-1.5 text-xs"
          />
          <button
            type="button"
            disabled={publishing || !policy.is_draft_validated}
            onClick={handlePublish}
            className="px-4 py-1.5 bg-[#287C79] hover:bg-[#206562] disabled:opacity-50 text-white text-xs font-medium rounded cursor-pointer"
          >
            {publishing ? "Publishing..." : "Publish New Version"}
          </button>
        </div>
        {!policy.is_draft_validated && (
          <p className="text-xs text-[#9A6B16]">
            Draft must be validated with zero errors before publishing.
          </p>
        )}
        {publishError && <p className="text-xs text-[#C45D52]">{publishError}</p>}
      </div>

      <div className="bg-white border border-slate-200 rounded-md p-5 space-y-4">
        <h3 className="text-sm font-semibold text-[#142A3A] flex items-center gap-2">
          <History className="w-4 h-4" /> Published Versions ({versions.length})
        </h3>
        {versions.length === 0 ? (
          <p className="text-xs text-slate-500">No published versions yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-[#F1F5F7] text-[11px] uppercase text-slate-600">
                  <th className="py-2 px-3">Version</th>
                  <th className="py-2 px-3">Rules</th>
                  <th className="py-2 px-3">Summary</th>
                  <th className="py-2 px-3">Author</th>
                  <th className="py-2 px-3">Published At</th>
                  <th className="py-2 px-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {versions.map((v) => (
                  <tr key={v.id}>
                    <td className="py-2 px-3 font-mono font-semibold">v{v.version_number}</td>
                    <td className="py-2 px-3 font-mono">{v.rules.length}</td>
                    <td className="py-2 px-3">{v.change_summary}</td>
                    <td className="py-2 px-3 font-mono text-slate-600">{v.created_by}</td>
                    <td className="py-2 px-3 font-mono text-slate-500">
                      {new Date(v.created_at).toLocaleString()}
                    </td>
                    <td className="py-2 px-3 text-right">
                      <button
                        type="button"
                        onClick={() => onRestore(v.version_number)}
                        className="inline-flex items-center gap-1 text-[#287C79] hover:underline font-medium cursor-pointer"
                      >
                        <RotateCcw className="w-3 h-3" /> Restore to Draft
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {versions.length >= 2 && (
        <div className="bg-white border border-slate-200 rounded-md p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-sm font-semibold text-[#142A3A] flex items-center gap-2">
              <GitCompare className="w-4 h-4 text-[#287C79]" /> Compare Policy Versions (Rules + Simulation Delta)
            </h3>
            <div className="flex items-center gap-2 text-xs">
              <select
                value={fromVer}
                onChange={(e) => setFromVer(Number(e.target.value))}
                className="border border-slate-300 rounded px-2 py-1 font-mono"
              >
                {versions.map((v) => (
                  <option key={v.id} value={v.version_number}>v{v.version_number}</option>
                ))}
              </select>
              <span>→</span>
              <select
                value={toVer}
                onChange={(e) => setToVer(Number(e.target.value))}
                className="border border-slate-300 rounded px-2 py-1 font-mono"
              >
                {versions.map((v) => (
                  <option key={v.id} value={v.version_number}>v{v.version_number}</option>
                ))}
              </select>
              <button
                type="button"
                disabled={comparing}
                onClick={handleCompare}
                className="px-3 py-1.5 bg-[#142A3A] text-white rounded font-medium cursor-pointer"
              >
                {comparing ? "Comparing..." : "Compare"}
              </button>
            </div>
          </div>

          {compareResult && (
            <div className="space-y-3">
              {compareResult.simulation_delta && (
                <div className="p-3 bg-[#F1F5F7] border border-slate-200 rounded text-xs grid grid-cols-2 sm:grid-cols-6 gap-3">
                  <div>
                    <span className="text-slate-500 block">Dataset (Seed {compareResult.simulation_delta.seed})</span>
                    <span className="font-mono font-semibold">{compareResult.simulation_delta.count} applicants</span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Outcome Shifts</span>
                    <span className="font-mono font-bold text-[#D69A36]">{compareResult.simulation_delta.outcome_shifts}</span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Approved</span>
                    <span className="font-mono font-semibold text-[#287C79]">
                      {compareResult.simulation_delta.from_summary.approved_count} → {compareResult.simulation_delta.to_summary.approved_count}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Rejected</span>
                    <span className="font-mono font-semibold text-[#C45D52]">
                      {compareResult.simulation_delta.from_summary.rejected_count} → {compareResult.simulation_delta.to_summary.rejected_count}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Referred / Review</span>
                    <span className="font-mono font-semibold text-[#9A6B16]">
                      {compareResult.simulation_delta.from_summary.referred_count + compareResult.simulation_delta.from_summary.manual_review_count} → {compareResult.simulation_delta.to_summary.referred_count + compareResult.simulation_delta.to_summary.manual_review_count}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Unmatched</span>
                    <span className="font-mono font-semibold text-[#142A3A]">
                      {compareResult.simulation_delta.from_summary.no_match_count} → {compareResult.simulation_delta.to_summary.no_match_count}
                    </span>
                  </div>
                </div>
              )}

              {compareResult.changed_applicants && compareResult.changed_applicants.length > 0 && (
                <div className="border border-slate-200 rounded overflow-hidden">
                  <div className="bg-[#F1F5F7] px-3 py-2 text-xs font-semibold text-[#142A3A] border-b border-slate-200">
                    Individual Applicants With Changed Decisions ({compareResult.changed_applicants.length} shown)
                  </div>
                  <div className="max-h-56 overflow-y-auto">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead className="bg-white border-b border-slate-200 text-[11px] uppercase text-slate-500 sticky top-0">
                        <tr>
                          <th className="py-1.5 px-3">Applicant</th>
                          <th className="py-1.5 px-3">Employment</th>
                          <th className="py-1.5 px-3">CIBIL</th>
                          <th className="py-1.5 px-3">FOIR</th>
                          <th className="py-1.5 px-3">v{fromVer} → v{toVer}</th>
                          <th className="py-1.5 px-3">Winning Rules</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {compareResult.changed_applicants.map((ca) => (
                          <tr key={ca.applicant_id}>
                            <td className="py-1.5 px-3 font-mono font-medium">{ca.applicant_id}</td>
                            <td className="py-1.5 px-3">{ca.employment_type}</td>
                            <td className="py-1.5 px-3 font-mono">{ca.cibil_score}</td>
                            <td className="py-1.5 px-3 font-mono">{ca.foir}%</td>
                            <td className="py-1.5 px-3 font-mono font-semibold">
                              {ca.from_outcome} → {ca.to_outcome}
                            </td>
                            <td className="py-1.5 px-3 font-mono text-slate-600">
                              {ca.from_rule_id || "—"} → {ca.to_rule_id || "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              <div className="space-y-1.5">
                {compareResult.diffs.map((d) => (
                  <div key={d.rule_id} className="border border-slate-200 rounded p-2.5 text-xs flex items-center justify-between">
                    <span className="font-mono font-semibold">{d.rule_id}</span>
                    <span className="font-mono uppercase text-[11px] px-2 py-0.5 rounded bg-[#F1F5F7]">
                      {d.change_type}
                      {d.changed_fields.length > 0 ? ` (${d.changed_fields.join(", ")})` : ""}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-md p-5 space-y-3">
        <h3 className="text-sm font-semibold text-[#142A3A]">Policy Audit Log</h3>
        <div className="max-h-60 overflow-y-auto space-y-1.5 text-xs">
          {auditLogs.map((log) => (
            <div key={log.id} className="flex flex-wrap items-center justify-between border-b border-slate-100 py-1.5">
              <div className="flex items-center gap-2">
                <span className="font-mono font-semibold text-[#142A3A]">{log.action}</span>
                <span className="text-slate-500">by {log.actor}</span>
              </div>
              <span className="font-mono text-[11px] text-slate-400">
                {new Date(log.created_at).toLocaleString()}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
