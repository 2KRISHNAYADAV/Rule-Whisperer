import React from "react";
import { RefreshCw } from "lucide-react";
import type { DomainSchemaResponse, HealthResponse } from "../types";

interface Props {
  health: HealthResponse | null;
  domainSchema: DomainSchemaResponse | null;
  onRefreshHealth: () => Promise<void>;
}

export function SettingsStatus({ health, domainSchema, onRefreshHealth }: Props) {
  return (
    <div className="space-y-5">
      <div className="bg-white border border-slate-200 rounded-md p-5 space-y-4">
        <div className="flex items-center justify-between border-b border-slate-200 pb-3">
          <div>
            <h2 className="text-base font-semibold text-[#142A3A]">System & Local AI Connection Status</h2>
            <p className="text-xs text-slate-600">Live diagnostics from /api/health — never mocked or cached.</p>
          </div>
          <button
            type="button"
            onClick={onRefreshHealth}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium rounded cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>

        {health && (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
            <div className="p-3.5 border border-slate-200 rounded bg-[#F1F5F7] space-y-1">
              <div className="text-slate-500 uppercase font-semibold text-[11px]">Backend & SQLite</div>
              <div className="font-mono font-semibold text-[#287C79]">
                Backend: {health.backend.toUpperCase()} · DB: {health.database.connected ? "CONNECTED" : "ERROR"}
              </div>
              <div className="text-slate-600 font-mono">Identity: {health.default_user}</div>
            </div>

            <div className="p-3.5 border border-slate-200 rounded bg-[#F1F5F7] space-y-1">
              <div className="text-slate-500 uppercase font-semibold text-[11px]">Local Ollama Server</div>
              <div className={`font-mono font-semibold ${health.ollama.connected ? "text-[#287C79]" : "text-[#C45D52]"}`}>
                {health.ollama.connected ? "CONNECTED" : "DISCONNECTED"}
              </div>
              <div className="text-slate-600 font-mono">{health.ollama.base_url}</div>
            </div>

            <div className="p-3.5 border border-slate-200 rounded bg-[#F1F5F7] space-y-1">
              <div className="text-slate-500 uppercase font-semibold text-[11px]">Configured Local Model</div>
              <div className={`font-mono font-semibold ${health.ollama.model_available ? "text-[#287C79]" : "text-[#C45D52]"}`}>
                {health.ollama.configured_model} ({health.ollama.model_available ? "Available" : "Missing"})
              </div>
              <div className="text-slate-600 font-mono truncate">
                Installed: {health.ollama.available_models.join(", ") || "None"}
              </div>
            </div>
          </div>
        )}
      </div>

      {domainSchema && (
        <div className="bg-white border border-slate-200 rounded-md p-5 space-y-3">
          <h3 className="text-sm font-semibold text-[#142A3A]">Supported Applicant Schema ({domainSchema.domain})</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-[#F1F5F7] text-[11px] uppercase text-slate-600">
                  <th className="py-2 px-3">Field Name</th>
                  <th className="py-2 px-3">Type</th>
                  <th className="py-2 px-3">Constraints</th>
                  <th className="py-2 px-3">Description</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {Object.entries(domainSchema.fields).map(([name, spec]) => (
                  <tr key={name}>
                    <td className="py-2 px-3 font-mono font-semibold text-[#142A3A]">{name}</td>
                    <td className="py-2 px-3 font-mono text-slate-600">{spec.type}</td>
                    <td className="py-2 px-3 font-mono text-slate-600">
                      {spec.allowed_values ? spec.allowed_values.join(", ") : `${spec.min ?? "—"} to ${spec.max ?? "—"}`}
                    </td>
                    <td className="py-2 px-3 text-slate-700">{spec.description}</td>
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
