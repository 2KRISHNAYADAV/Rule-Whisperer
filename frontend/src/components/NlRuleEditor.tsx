import React, { useState } from "react";
import { AlertTriangle, CheckCircle2, Cpu, Loader2, Sparkles } from "lucide-react";
import type { RuleSchema, RuleTranslationResponse } from "../types";
import { OutcomeBadge } from "./Badge";

interface Props {
  instruction: string;
  onInstructionChange: (val: string) => void;
  onGenerate: (instruction: string, append: boolean) => Promise<RuleTranslationResponse>;
  onApplyRules: (rules: RuleSchema[], instruction: string, append: boolean) => Promise<void>;
  ollamaConnected: boolean;
}

export function NlRuleEditor({
  instruction,
  onInstructionChange,
  onGenerate,
  onApplyRules,
  ollamaConnected,
}: Props) {
  const [append, setAppend] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<RuleTranslationResponse | null>(null);

  const handleTranslate = async () => {
    if (!instruction.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await onGenerate(instruction, append);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Translation failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="bg-white border border-slate-200 rounded-md p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
        <div>
          <h2 className="text-base font-semibold text-[#142A3A] flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-[#287C79]" />
            Natural-Language Policy Translator
          </h2>
          <p className="text-xs text-slate-600 mt-0.5">
            Describe business rules in plain English. Local Ollama translates them into strict schema-validated JSON.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs font-mono">
          <Cpu className="w-3.5 h-3.5 text-slate-500" />
          <span className={ollamaConnected ? "text-[#287C79] font-medium" : "text-[#C45D52] font-medium"}>
            {ollamaConnected ? "Local AI Ready" : "Ollama Unavailable"}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="space-y-3">
          <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600">
            Business Policy Instruction
          </label>
          <textarea
            rows={6}
            value={instruction}
            onChange={(e) => onInstructionChange(e.target.value)}
            placeholder="e.g., Approve salaried applicants with CIBIL above 750. Refer applications if FOIR exceeds 50%. Reject applicants whose monthly income is below ₹20,000."
            className="w-full border border-slate-300 rounded px-3 py-2 text-sm text-[#142A3A] focus:outline-none focus:border-[#287C79] font-sans"
          />

          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={append}
                onChange={(e) => setAppend(e.target.checked)}
                className="rounded border-slate-300 text-[#287C79]"
              />
              Append to existing draft rules
            </label>

            <button
              type="button"
              disabled={loading || !instruction.trim()}
              onClick={handleTranslate}
              className="inline-flex items-center gap-2 px-4 py-2 bg-[#142A3A] hover:bg-[#1e3d54] disabled:opacity-50 text-white text-sm font-medium rounded transition-colors cursor-pointer"
            >
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
              {loading ? "Translating via Ollama..." : "Translate to Rules"}
            </button>
          </div>

          {error && (
            <div className="p-3 bg-[#C45D52]/10 border border-[#C45D52]/30 rounded text-xs text-[#C45D52]">
              <strong>Translation Error:</strong> {error}
            </div>
          )}
        </div>

        <div className="space-y-3 bg-[#F1F5F7] border border-slate-200 rounded p-4">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-600">
              AI Output & Clarification Check
            </span>
            {result?.model_used && (
              <span className="text-[11px] font-mono text-slate-500">model: {result.model_used}</span>
            )}
          </div>

          {!result && (
            <p className="text-xs text-slate-500 py-8 text-center">
              Run translation to inspect structured rules, detected unknown fields, and ambiguity checks.
            </p>
          )}

          {result && (
            <div className="space-y-3">
              {result.clarification_needed && (
                <div className="p-3 bg-[#D69A36]/15 border border-[#D69A36]/40 rounded space-y-1.5">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-[#9A6B16]">
                    <AlertTriangle className="w-4 h-4" />
                    Clarification Required — Draft Not Auto-Overwritten
                  </div>
                  {result.unknown_fields.length > 0 && (
                    <div className="text-xs text-[#142A3A]">
                      Unknown fields: <span className="font-mono">{result.unknown_fields.join(", ")}</span>
                    </div>
                  )}
                  {result.omitted_conditions && result.omitted_conditions.length > 0 && (
                    <div className="p-2 bg-white/80 border border-[#D69A36]/40 rounded space-y-1">
                      <div className="text-[11px] font-semibold text-[#C45D52]">
                        Omitted Instruction Conditions ({result.omitted_conditions.length}):
                      </div>
                      {result.omitted_conditions.map((om, i) => (
                        <div key={`om-${i}`} className="text-xs text-[#142A3A]">• {om}</div>
                      ))}
                    </div>
                  )}
                  {result.ambiguities
                    .filter((a) => !result.omitted_conditions?.includes(a))
                    .map((a, i) => (
                      <div key={i} className="text-xs text-slate-700">• {a}</div>
                    ))}
                  {result.clarification_questions.map((q, i) => (
                    <div key={i} className="text-xs font-medium text-[#142A3A]">? {q}</div>
                  ))}
                </div>
              )}

              {!result.clarification_needed && result.rules.length > 0 && (
                <div className="p-2.5 bg-[#287C79]/10 border border-[#287C79]/30 rounded flex items-center justify-between text-xs text-[#287C79]">
                  <span className="flex items-center gap-1.5 font-medium">
                    <CheckCircle2 className="w-4 h-4" />
                    Generated {result.rules.length} schema-valid rule(s) and saved to draft.
                  </span>
                </div>
              )}

              {result.rules.length > 0 && (
                <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                  {result.rules.map((r) => (
                    <div key={r.rule_id} className="bg-white border border-slate-200 rounded p-2.5 text-xs space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-semibold text-[#142A3A]">
                          {r.rule_id} · P{r.priority} · {r.rule_name}
                        </span>
                        <OutcomeBadge outcome={r.action} />
                      </div>
                      <div className="font-mono text-[11px] text-slate-600">
                        {r.conditions
                          .map((c) => `${c.field} ${c.operator} ${JSON.stringify(c.value)}`)
                          .join(` ${r.logical_operator} `)}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {result.clarification_needed && result.rules.length > 0 && (
                <button
                  type="button"
                  onClick={() => onApplyRules(result.rules, result.raw_instruction, append)}
                  className="px-3 py-1.5 bg-[#287C79] text-white text-xs font-medium rounded hover:bg-[#206562] cursor-pointer"
                >
                  Apply Generated Rules to Draft Anyway
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
