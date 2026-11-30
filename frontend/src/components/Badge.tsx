import React from "react";

export function OutcomeBadge({ outcome }: { outcome: string }) {
  const styles: Record<string, string> = {
    APPROVE: "bg-[#287C79]/12 text-[#287C79] border-[#287C79]/30",
    REFER: "bg-[#D69A36]/15 text-[#9A6B16] border-[#D69A36]/40",
    MANUAL_REVIEW: "bg-[#D69A36]/15 text-[#9A6B16] border-[#D69A36]/40",
    REJECT: "bg-[#C45D52]/12 text-[#C45D52] border-[#C45D52]/30",
    NO_MATCH: "bg-slate-200 text-slate-700 border-slate-300",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 text-xs font-semibold font-mono border rounded ${
        styles[outcome] ?? "bg-slate-100 text-slate-700 border-slate-300"
      }`}
    >
      {outcome}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: "error" | "warning" | "info" }) {
  const styles = {
    error: "bg-[#C45D52]/12 text-[#C45D52] border-[#C45D52]/30",
    warning: "bg-[#D69A36]/15 text-[#9A6B16] border-[#D69A36]/40",
    info: "bg-[#142A3A]/10 text-[#142A3A] border-[#142A3A]/20",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide border rounded ${styles[severity]}`}
    >
      {severity}
    </span>
  );
}
