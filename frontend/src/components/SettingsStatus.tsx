import React from "react";
import { CheckCircle2, Database, Cpu, RefreshCw, Server, XCircle } from "lucide-react";
import type { DomainSchemaResponse, HealthResponse } from "../types";

interface Props {
  health: HealthResponse | null;
  domainSchema: DomainSchemaResponse | null;
  onRefreshHealth: () => Promise<void>;
}

export function SettingsStatus({ health, domainSchema, onRefreshHealth }: Props) {
  return (
    <div className="space-y-5">
      <div className="bg-white border border-slate-200/90 rounded-lg shadow-xs p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3.5">
          <div>
            <h2 className="text-base font-semibold text-[#142A3A]">System & Local AI Connection Status</h2>
            <p className="text-xs text-slate-600 mt-0.5">
              Live diagnostics from <code className="px-1 py-0.5 bg-slate-100 rounded">/api/health</code> — never mocked or cached.
            </p>
          </div>
          <button
            type="button"
            onClick={onRefreshHealth}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium rounded-md shadow-2xs transition-colors cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh Status
          </button>
        </div>

        {health && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
            <div className="p-4 border border-slate-200 rounded-lg bg-[#F8FAFC] space-y-2 min-w-0">
              <div className="flex items-center justify-between text-slate-500 uppercase font-semibold text-[11px] tracking-wide">
                <span className="inline-flex items-center gap-1.5">
                  <Database className="w-3.5 h-3.5 text-[#287C79]" /> Backend & SQLite
                </span>
                <CheckCircle2 className="w-4 h-4 text-[#287C79]" />
              </div>
              <div className="font-mono font-semibold text-[#287C79] text-sm">
                {health.backend.toUpperCase()} · {health.database.connected ? "SQLite Connected" : "DB Error"}
              </div>
              <div className="text-slate-600 font-mono text-[11px] break-all">
                Identity: <span className="text-[#142A3A]">{health.default_user}</span>
              </div>
            </div>

            <div className="p-4 border border-slate-200 rounded-lg bg-[#F8FAFC] space-y-2 min-w-0">
              <div className="flex items-center justify-between text-slate-500 uppercase font-semibold text-[11px] tracking-wide">
                <span className="inline-flex items-center gap-1.5">
                  <Server className="w-3.5 h-3.5 text-[#287C79]" /> Local Ollama Server
                </span>
                {health.ollama.connected ? (
                  <CheckCircle2 className="w-4 h-4 text-[#287C79]" />
                ) : (
                  <XCircle className="w-4 h-4 text-[#C45D52]" />
                )}
              </div>
              <div className={`font-mono font-semibold text-sm ${health.ollama.connected ? "text-[#287C79]" : "text-[#C45D52]"}`}>
                {health.ollama.connected ? "CONNECTED" : "DISCONNECTED"}
              </div>
              <div className="text-slate-600 font-mono text-[11px] break-all">{health.ollama.base_url}</div>
            </div>

            <div className="p-4 border border-slate-200 rounded-lg bg-[#F8FAFC] space-y-2 min-w-0">
              <div className="flex items-center justify-between text-slate-500 uppercase font-semibold text-[11px] tracking-wide">
                <span className="inline-flex items-center gap-1.5">
                  <Cpu className="w-3.5 h-3.5 text-[#287C79]" /> Configured Local Model
                </span>
                {health.ollama.model_available ? (
                  <CheckCircle2 className="w-4 h-4 text-[#287C79]" />
                ) : (
                  <XCircle className="w-4 h-4 text-[#C45D52]" />
                )}
              </div>
              <div className={`font-mono font-semibold text-sm ${health.ollama.model_available ? "text-[#287C79]" : "text-[#C45D52]"}`}>
                {health.ollama.configured_model} ({health.ollama.model_available ? "Available" : "Missing"})
              </div>
              <div className="flex flex-wrap gap-1 pt-0.5">
                {health.ollama.available_models.length > 0 ? (
                  health.ollama.available_models.map((m) => (
                    <span
                      key={m}
                      className="px-1.5 py-0.5 bg-white border border-slate-200 rounded font-mono text-[10px] text-slate-700"
                    >
                      {m}
                    </span>
                  ))
                ) : (
                  <span className="text-slate-500 font-mono text-[11px]">No models installed</span>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {domainSchema && (
        <div className="bg-white border border-slate-200/90 rounded-lg shadow-xs p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-[#142A3A]">
              Supported Applicant Schema ({domainSchema.domain})
            </h3>
            <span className="text-[11px] font-mono text-slate-500">
              {Object.keys(domainSchema.fields).length} validated fields
            </span>
          </div>
          <div className="overflow-x-auto border border-slate-200 rounded-md">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-[#F8FAFC] text-[11px] uppercase text-slate-600">
                  <th className="py-2.5 px-3.5">Field Name</th>
                  <th className="py-2.5 px-3.5">Type</th>
                  <th className="py-2.5 px-3.5">Constraints</th>
                  <th className="py-2.5 px-3.5">Description</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {Object.entries(domainSchema.fields).map(([name, spec]) => (
                  <tr key={name} className="hover:bg-slate-50/80 transition-colors">
                    <td className="py-2.5 px-3.5 font-mono font-semibold text-[#142A3A] whitespace-nowrap">{name}</td>
                    <td className="py-2.5 px-3.5 font-mono text-slate-600 whitespace-nowrap">{spec.type}</td>
                    <td className="py-2.5 px-3.5 font-mono text-slate-600">
                      {spec.allowed_values ? spec.allowed_values.join(", ") : `${spec.min ?? "—"} to ${spec.max ?? "—"}`}
                    </td>
                    <td className="py-2.5 px-3.5 text-slate-700">{spec.description}</td>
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
