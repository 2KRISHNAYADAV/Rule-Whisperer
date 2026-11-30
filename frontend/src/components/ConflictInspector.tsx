import React from "react";
import { AlertCircle, AlertTriangle, CheckCircle2, Info } from "lucide-react";
import type { ValidationFinding, ValidationReport } from "../types";
import { SeverityBadge } from "./Badge";

interface Props {
  report: ValidationReport | null;
  onRunValidation: () => Promise<void>;
  validating?: boolean;
}

function FindingCard({ finding }: { finding: ValidationFinding }) {
  return (
    <div className="border border-slate-200 rounded p-3 bg-white space-y-1.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <SeverityBadge severity={finding.severity} />
          <span className="font-mono text-xs font-semibold text-[#142A3A]">{finding.category}</span>
        </div>
        <div className="flex items-center gap-1">
          {finding.affected_rule_ids.map((id) => (
            <span key={id} className="px-1.5 py-0.5 bg-[#F1F5F7] border border-slate-200 rounded font-mono text-[11px]">
              {id}
            </span>
          ))}
        </div>
      </div>
      <p className="text-xs text-[#142A3A]">{finding.explanation}</p>
      <p className="text-xs text-slate-600">
        <strong className="text-[#287C79]">Suggested fix:</strong> {finding.suggested_correction}
      </p>
    </div>
  );
}

export function ConflictInspector({ report, onRunValidation, validating }: Props) {
  return (
    <div className="bg-white border border-slate-200 rounded-md p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div>
          <h2 className="text-base font-semibold text-[#142A3A]">Rule Validation & Conflict Inspector</h2>
          <p className="text-xs text-slate-600">
            Deterministic static analysis separating definite conflicts from priority-resolved overlaps.
          </p>
        </div>
        <button
          type="button"
          disabled={validating}
          onClick={onRunValidation}
          className="px-3 py-1.5 bg-[#142A3A] hover:bg-[#1e3d54] disabled:opacity-50 text-white text-xs font-medium rounded cursor-pointer"
        >
          {validating ? "Analyzing..." : "Run Validation"}
        </button>
      </div>

      {!report ? (
        <div className="py-8 text-center text-xs text-slate-500">
          No validation report yet. Click "Run Validation" to inspect the current draft rules.
        </div>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="p-3 border border-slate-200 rounded bg-[#F1F5F7]">
              <div className="text-[11px] uppercase text-slate-500 font-semibold">Publishable</div>
              <div className={`text-sm font-bold mt-0.5 flex items-center gap-1.5 ${report.is_valid ? "text-[#287C79]" : "text-[#C45D52]"}`}>
                {report.is_valid ? <CheckCircle2 className="w-4 h-4" /> : <AlertCircle className="w-4 h-4" />}
                {report.is_valid ? "Yes (Valid)" : "Blocked (Errors)"}
              </div>
            </div>
            <div className="p-3 border border-slate-200 rounded bg-[#F1F5F7]">
              <div className="text-[11px] uppercase text-slate-500 font-semibold">Errors</div>
              <div className="text-lg font-mono font-bold text-[#C45D52]">{report.error_count}</div>
            </div>
            <div className="p-3 border border-slate-200 rounded bg-[#F1F5F7]">
              <div className="text-[11px] uppercase text-slate-500 font-semibold">Warnings / Overlaps</div>
              <div className="text-lg font-mono font-bold text-[#D69A36]">{report.warning_count}</div>
            </div>
            <div className="p-3 border border-slate-200 rounded bg-[#F1F5F7]">
              <div className="text-[11px] uppercase text-slate-500 font-semibold">Info</div>
              <div className="text-lg font-mono font-bold text-[#142A3A]">{report.info_count}</div>
            </div>
          </div>

          {report.findings.length === 0 ? (
            <div className="p-4 bg-[#287C79]/10 border border-[#287C79]/30 rounded text-xs text-[#287C79] font-medium flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4" />
              Zero conflicts, schema errors, or unreachable rules detected.
            </div>
          ) : (
            <div className="space-y-4">
              {report.definite_conflicts.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[#C45D52] flex items-center gap-1.5">
                    <AlertCircle className="w-3.5 h-3.5" /> Definite Conflicts ({report.definite_conflicts.length})
                  </h3>
                  <div className="space-y-2">
                    {report.definite_conflicts.map((f, i) => (
                      <FindingCard key={`dc-${i}`} finding={f} />
                    ))}
                  </div>
                </div>
              )}

              {report.possible_overlaps.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[#9A6B16] flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5" /> Possible Overlaps ({report.possible_overlaps.length})
                  </h3>
                  <div className="space-y-2">
                    {report.possible_overlaps.map((f, i) => (
                      <FindingCard key={`po-${i}`} finding={f} />
                    ))}
                  </div>
                </div>
              )}

              {report.findings.filter(
                (f) => f.category !== "definite_conflict" && f.category !== "possible_overlap"
              ).length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-600 flex items-center gap-1.5">
                    <Info className="w-3.5 h-3.5" /> Schema, Reachability & Rule Status Findings
                  </h3>
                  <div className="space-y-2">
                    {report.findings
                      .filter((f) => f.category !== "definite_conflict" && f.category !== "possible_overlap")
                      .map((f, i) => (
                        <FindingCard key={`other-${i}`} finding={f} />
                      ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
