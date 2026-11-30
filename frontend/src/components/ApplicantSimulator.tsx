import React, { useMemo, useState } from "react";
import { Download, Play, Search } from "lucide-react";
import type { ApplicantDecisionResult, PolicyVersion, SimulationResponse } from "../types";
import { api } from "../services/api";
import { OutcomeBadge } from "./Badge";

interface Props {
  policyId: string;
  versions: PolicyVersion[];
  simulation: SimulationResponse | null;
  onRunSimulation: (count: number, seed: number, versionNumber: number | null) => Promise<void>;
  onInspectApplicant: (result: ApplicantDecisionResult) => void;
  simulating?: boolean;
}

export function ApplicantSimulator({
  policyId,
  versions,
  simulation,
  onRunSimulation,
  onInspectApplicant,
  simulating,
}: Props) {
  const [count, setCount] = useState(1000);
  const [seed, setSeed] = useState(42);
  const [selectedVersion, setSelectedVersion] = useState<string>("draft");
  const [outcomeFilter, setOutcomeFilter] = useState<string>("ALL");
  const [searchId, setSearchId] = useState<string>("");

  const versionNum = selectedVersion === "draft" ? null : Number(selectedVersion);

  const filteredResults = useMemo(() => {
    if (!simulation) return [];
    return simulation.results.filter((r) => {
      if (outcomeFilter === "UNMATCHED") {
        if (!r.is_unmatched) return false;
      } else if (outcomeFilter !== "ALL" && r.final_outcome !== outcomeFilter) {
        return false;
      }
      if (searchId.trim() && !r.applicant.applicant_id.toLowerCase().includes(searchId.trim().toLowerCase())) {
        return false;
      }
      return true;
    });
  }, [simulation, outcomeFilter, searchId]);

  const exportUrl = api.getExportCsvUrl(policyId, count, seed, versionNum);

  return (
    <div className="bg-white border border-slate-200 rounded-md p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div>
          <h2 className="text-base font-semibold text-[#142A3A]">Synthetic Applicant Simulator</h2>
          <p className="text-xs text-slate-600">
            Reproducible deterministic batch simulation using fixed random seeds.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className="flex items-center gap-1.5">
            <span className="text-slate-600 font-medium">Target:</span>
            <select
              value={selectedVersion}
              onChange={(e) => setSelectedVersion(e.target.value)}
              className="border border-slate-300 rounded px-2 py-1 font-mono"
            >
              <option value="draft">Current Draft</option>
              {versions.map((v) => (
                <option key={v.id} value={String(v.version_number)}>
                  Published v{v.version_number}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1.5">
            <span className="text-slate-600 font-medium">Count:</span>
            <input
              type="number"
              min={1}
              max={5000}
              value={count}
              onChange={(e) => setCount(Math.max(1, Math.min(5000, Number(e.target.value) || 1000)))}
              className="w-20 border border-slate-300 rounded px-2 py-1 font-mono"
            />
          </label>
          <label className="flex items-center gap-1.5">
            <span className="text-slate-600 font-medium">Seed:</span>
            <input
              type="number"
              value={seed}
              onChange={(e) => setSeed(Number(e.target.value) || 0)}
              className="w-20 border border-slate-300 rounded px-2 py-1 font-mono"
            />
          </label>

          <button
            type="button"
            disabled={simulating}
            onClick={() => onRunSimulation(count, seed, versionNum)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-[#287C79] hover:bg-[#206562] disabled:opacity-50 text-white font-medium rounded cursor-pointer"
          >
            <Play className="w-3.5 h-3.5" /> {simulating ? "Simulating..." : "Run Simulation"}
          </button>

          <a
            href={exportUrl}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-slate-300 bg-white hover:bg-slate-50 text-[#142A3A] font-medium rounded"
          >
            <Download className="w-3.5 h-3.5" /> Export CSV
          </a>
        </div>
      </div>

      <div className="px-3 py-2 bg-[#F1F5F7] border border-slate-200 rounded text-[11px] text-slate-700">
        <strong>Synthetic Data Notice:</strong> All generated applicants are explicitly synthetic for policy verification only and do not represent real-world credit-scoring or lending performance.
      </div>

      {!simulation ? (
        <div className="py-10 text-center text-xs text-slate-500">
          Click "Run Simulation" to evaluate synthetic applicants against the selected rules.
        </div>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-6 gap-2.5">
            <div className="p-3 border border-slate-200 rounded bg-[#F1F5F7]">
              <div className="text-[11px] uppercase text-slate-500 font-semibold">Total</div>
              <div className="text-lg font-mono font-bold text-[#142A3A]">{simulation.summary.total_applicants}</div>
            </div>
            <div className="p-3 border border-[#287C79]/30 rounded bg-[#287C79]/5">
              <div className="text-[11px] uppercase text-[#287C79] font-semibold">Approved</div>
              <div className="text-lg font-mono font-bold text-[#287C79]">{simulation.summary.approved_count}</div>
            </div>
            <div className="p-3 border border-[#C45D52]/30 rounded bg-[#C45D52]/5">
              <div className="text-[11px] uppercase text-[#C45D52] font-semibold">Rejected</div>
              <div className="text-lg font-mono font-bold text-[#C45D52]">{simulation.summary.rejected_count}</div>
            </div>
            <div className="p-3 border border-[#D69A36]/40 rounded bg-[#D69A36]/10">
              <div className="text-[11px] uppercase text-[#9A6B16] font-semibold">Referred</div>
              <div className="text-lg font-mono font-bold text-[#9A6B16]">{simulation.summary.referred_count}</div>
            </div>
            <div className="p-3 border border-[#D69A36]/40 rounded bg-[#D69A36]/10">
              <div className="text-[11px] uppercase text-[#9A6B16] font-semibold">Manual Review</div>
              <div className="text-lg font-mono font-bold text-[#9A6B16]">{simulation.summary.manual_review_count}</div>
            </div>
            <div className="p-3 border border-slate-200 rounded bg-[#F1F5F7]">
              <div className="text-[11px] uppercase text-slate-500 font-semibold">No Match / Conflicts</div>
              <div className="text-lg font-mono font-bold text-[#142A3A]">
                {simulation.summary.no_match_count} / {simulation.summary.conflict_count}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs">
              <span className="font-medium text-slate-600">Filter outcome:</span>
              {["ALL", "APPROVE", "REJECT", "REFER", "MANUAL_REVIEW", "UNMATCHED"].map((opt) => (
                <button
                  key={opt}
                  type="button"
                  onClick={() => setOutcomeFilter(opt)}
                  className={`px-2.5 py-1 rounded border text-xs font-mono cursor-pointer ${
                    outcomeFilter === opt
                      ? "bg-[#142A3A] text-white border-[#142A3A]"
                      : "bg-white text-slate-700 border-slate-300 hover:bg-slate-50"
                  }`}
                >
                  {opt}
                </button>
              ))}
            </div>
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2" />
              <input
                type="text"
                value={searchId}
                onChange={(e) => setSearchId(e.target.value)}
                placeholder="Search APP-0001..."
                className="pl-8 pr-3 py-1 border border-slate-300 rounded text-xs font-mono"
              />
            </div>
          </div>

          <div className="overflow-x-auto max-h-96 border border-slate-200 rounded">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="sticky top-0 bg-[#F1F5F7] border-b border-slate-200 text-[11px] uppercase text-slate-600">
                <tr>
                  <th className="py-2 px-3">Applicant ID</th>
                  <th className="py-2 px-3">Employment</th>
                  <th className="py-2 px-3">Income (INR)</th>
                  <th className="py-2 px-3">CIBIL</th>
                  <th className="py-2 px-3">FOIR %</th>
                  <th className="py-2 px-3">Outcome</th>
                  <th className="py-2 px-3">Winning Rule</th>
                  <th className="py-2 px-3 text-right">Inspect</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {filteredResults.slice(0, 150).map((r) => (
                  <tr key={r.applicant.applicant_id} className="hover:bg-slate-50">
                    <td className="py-2 px-3 font-mono font-medium">
                      {r.applicant.applicant_id}
                      <span className="ml-1.5 text-[10px] text-slate-400">SYN</span>
                    </td>
                    <td className="py-2 px-3">{r.applicant.employment_type}</td>
                    <td className="py-2 px-3 font-mono">{r.applicant.monthly_income.toLocaleString()}</td>
                    <td className="py-2 px-3 font-mono">{r.applicant.cibil_score}</td>
                    <td className="py-2 px-3 font-mono">{r.applicant.foir.toFixed(1)}%</td>
                    <td className="py-2 px-3">
                      <OutcomeBadge outcome={r.final_outcome} />
                    </td>
                    <td className="py-2 px-3 font-mono text-slate-600">{r.winning_rule_id || "—"}</td>
                    <td className="py-2 px-3 text-right">
                      <button
                        type="button"
                        onClick={() => onInspectApplicant(r)}
                        className="text-[#287C79] hover:underline font-medium cursor-pointer"
                      >
                        Explain →
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {filteredResults.length > 150 && (
            <p className="text-[11px] text-slate-500">
              Showing first 150 of {filteredResults.length} matching synthetic records. Export CSV for full dataset.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
