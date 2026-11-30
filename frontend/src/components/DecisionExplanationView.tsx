import React from "react";
import { BookOpen, Check, ClipboardCheck, FileSearch, X } from "lucide-react";
import type { ApplicantDecisionResult, DecisionExplanationResponse, DecisionRecordResponse } from "../types";
import { OutcomeBadge } from "./Badge";

interface Props {
  selectedResult: ApplicantDecisionResult | null;
  explanation: DecisionExplanationResponse | null;
  decisionRecords?: DecisionRecordResponse[];
  onExecuteAudit?: () => Promise<void>;
  executingAudit?: boolean;
}

export function DecisionExplanationView({
  selectedResult,
  explanation,
  decisionRecords = [],
  onExecuteAudit,
  executingAudit,
}: Props) {
  const applicant = explanation?.applicant ?? selectedResult?.applicant;
  const outcome = explanation?.final_outcome ?? selectedResult?.final_outcome;
  const evaluatedRules = explanation?.evaluated_rules ?? selectedResult?.evaluated_rules ?? [];

  if (!applicant || !outcome) {
    return (
      <div className="bg-white border border-slate-200 rounded-md p-8 text-center text-sm text-slate-500">
        <FileSearch className="w-8 h-8 mx-auto mb-2 text-slate-400" />
        Select any synthetic applicant in the Simulator ("Explain →") to inspect the full rule evaluation trace.
      </div>
    );
  }

  return (
    <div className="bg-white border border-slate-200 rounded-md p-5 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div>
          <div className="flex items-center gap-2.5">
            <h2 className="text-base font-semibold font-mono text-[#142A3A]">{applicant.applicant_id}</h2>
            <span className="px-2 py-0.5 text-[10px] font-mono uppercase bg-[#F1F5F7] border border-slate-300 rounded text-slate-600">
              Synthetic Applicant
            </span>
          </div>
          <p className="text-xs text-slate-600 mt-0.5">
            Deterministic decision trace and condition-level explanation
          </p>
        </div>

        <div className="flex items-center gap-3">
          {onExecuteAudit && (
            <button
              type="button"
              disabled={executingAudit}
              onClick={onExecuteAudit}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-[#142A3A] hover:bg-[#1e3d54] disabled:opacity-50 text-white text-xs font-medium rounded cursor-pointer"
            >
              <ClipboardCheck className="w-3.5 h-3.5" />
              {executingAudit ? "Recording..." : "Execute & Record Audit"}
            </button>
          )}
          <div className="text-right">
            <div className="text-[11px] uppercase text-slate-500">Final Outcome</div>
            <OutcomeBadge outcome={outcome} />
          </div>
          {(explanation?.manual_review_required ?? selectedResult?.manual_review_required) && (
            <span className="px-2.5 py-1 bg-[#D69A36]/15 border border-[#D69A36]/40 text-[#9A6B16] text-xs font-semibold rounded">
              Manual Review Required
            </span>
          )}
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-[#F1F5F7] border border-slate-200 rounded p-4 text-xs">
        <div>
          <span className="text-slate-500 block">Employment Type</span>
          <span className="font-mono font-semibold">{applicant.employment_type}</span>
        </div>
        <div>
          <span className="text-slate-500 block">Monthly Income</span>
          <span className="font-mono font-semibold">₹{applicant.monthly_income.toLocaleString()}</span>
        </div>
        <div>
          <span className="text-slate-500 block">CIBIL Score</span>
          <span className="font-mono font-semibold">{applicant.cibil_score}</span>
        </div>
        <div>
          <span className="text-slate-500 block">FOIR</span>
          <span className="font-mono font-semibold">{applicant.foir}%</span>
        </div>
        <div>
          <span className="text-slate-500 block">Monthly EMI</span>
          <span className="font-mono font-semibold">₹{applicant.monthly_emi.toLocaleString()}</span>
        </div>
        <div>
          <span className="text-slate-500 block">Other Obligations</span>
          <span className="font-mono font-semibold">₹{applicant.monthly_obligations.toLocaleString()}</span>
        </div>
        <div>
          <span className="text-slate-500 block">Requested Loan</span>
          <span className="font-mono font-semibold">₹{applicant.requested_loan_amount.toLocaleString()}</span>
        </div>
        <div>
          <span className="text-slate-500 block">Tenure</span>
          <span className="font-mono font-semibold">{applicant.employment_months} months</span>
        </div>
      </div>

      <div className="p-4 border border-slate-200 rounded space-y-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-600">Outcome Explanation</h3>
        <p className="text-sm font-medium text-[#142A3A]">
          {explanation?.summary ?? selectedResult?.reason}
        </p>
        {explanation?.explanation_lines.map((line, i) => (
          <div key={i} className="text-xs text-slate-700 flex items-start gap-2">
            <span className="text-[#287C79] font-mono">•</span>
            <span>{line}</span>
          </div>
        ))}
      </div>

      {explanation?.evidence_references && explanation.evidence_references.length > 0 && (
        <div className="p-4 border border-[#287C79]/30 bg-[#287C79]/5 rounded space-y-2.5">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[#287C79] flex items-center gap-1.5">
            <BookOpen className="w-3.5 h-3.5" /> Supporting Banking Policy Evidence ({explanation.evidence_references.length})
          </h3>
          {explanation.evidence_references.map((ev, idx) => (
            <div key={idx} className="bg-white border border-slate-200 rounded p-3 text-xs space-y-1">
              <div className="font-mono font-semibold text-[#142A3A]">
                {ev.rule_id} ← {ev.source_document_name} · Page {ev.source_page}
                {ev.source_section ? ` · ${ev.source_section}` : ""}
                {ev.source_clause ? ` · Clause ${ev.source_clause}` : ""}
              </div>
              {ev.source_text && (
                <p className="text-slate-600 text-[11px] line-clamp-3">{ev.source_text}</p>
              )}
            </div>
          ))}
        </div>
      )}

      <div className="space-y-2.5">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-600">
          Evaluated Rules ({evaluatedRules.length})
        </h3>
        <div className="space-y-2">
          {evaluatedRules.map((er) => (
            <div
              key={er.rule_id}
              className={`border rounded p-3 text-xs space-y-2 ${
                er.matched ? "border-[#287C79]/40 bg-[#287C79]/5" : "border-slate-200 bg-white"
              }`}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <span className="font-mono font-semibold text-[#142A3A]">
                    {er.rule_id} · P{er.priority} · {er.rule_name}
                  </span>
                  <span className="font-mono text-[11px] text-slate-500">({er.logical_operator})</span>
                </div>
                <div className="flex items-center gap-2">
                  <OutcomeBadge outcome={er.action} />
                  <span
                    className={`font-mono font-semibold ${
                      !er.enabled ? "text-slate-400" : er.matched ? "text-[#287C79]" : "text-slate-500"
                    }`}
                  >
                    {!er.enabled ? "DISABLED" : er.matched ? "MATCHED" : "UNMATCHED"}
                  </span>
                </div>
              </div>
              {er.condition_results.length > 0 && (
                <div className="space-y-1 pl-2 border-l-2 border-slate-200">
                  {er.condition_results.map((cr, idx) => (
                    <div key={idx} className="flex items-center gap-2 font-mono text-[11px]">
                      {cr.matched ? (
                        <Check className="w-3.5 h-3.5 text-[#287C79] shrink-0" />
                      ) : (
                        <X className="w-3.5 h-3.5 text-[#C45D52] shrink-0" />
                      )}
                      <span className={cr.matched ? "text-[#142A3A]" : "text-slate-500"}>{cr.reason}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {decisionRecords.length > 0 && (
        <div className="space-y-2 pt-2 border-t border-slate-200">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-600">
            Recorded Decision Audit History ({decisionRecords.length})
          </h3>
          <div className="overflow-x-auto border border-slate-200 rounded">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-[#F1F5F7] border-b border-slate-200 text-[11px] uppercase text-slate-600">
                  <th className="py-1.5 px-2.5">Applicant</th>
                  <th className="py-1.5 px-2.5">Outcome</th>
                  <th className="py-1.5 px-2.5">Winning Rule</th>
                  <th className="py-1.5 px-2.5">Evidence Refs</th>
                  <th className="py-1.5 px-2.5">Approved</th>
                  <th className="py-1.5 px-2.5">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {decisionRecords.slice(0, 15).map((rec) => (
                  <tr key={rec.id}>
                    <td className="py-1.5 px-2.5 font-mono">{rec.applicant_id}</td>
                    <td className="py-1.5 px-2.5"><OutcomeBadge outcome={rec.final_outcome} /></td>
                    <td className="py-1.5 px-2.5 font-mono">{rec.winning_rule_id || "—"}</td>
                    <td className="py-1.5 px-2.5 font-mono">{rec.evidence_references.length}</td>
                    <td className="py-1.5 px-2.5 font-mono">{rec.rules_manually_approved ? "Yes" : "No"}</td>
                    <td className="py-1.5 px-2.5 font-mono text-slate-500">{new Date(rec.created_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
