import React from "react";
import { Plus, Save, ShieldCheck, Trash2 } from "lucide-react";
import type {
  DomainSchemaResponse,
  LogicalOperator,
  RuleAction,
  RuleCondition,
  RuleOperator,
  RuleSchema,
} from "../types";
import { OutcomeBadge } from "./Badge";

interface Props {
  rules: RuleSchema[];
  domainSchema: DomainSchemaResponse | null;
  fallbackAction: string;
  onFallbackActionChange: (val: string) => void;
  onChange: (rules: RuleSchema[]) => void;
  onSaveDraft: () => Promise<void>;
  onValidate: () => Promise<void>;
  saving?: boolean;
  validating?: boolean;
  isValidated: boolean;
}

export function DecisionTable({
  rules,
  domainSchema,
  fallbackAction,
  onFallbackActionChange,
  onChange,
  onSaveDraft,
  onValidate,
  saving,
  validating,
  isValidated,
}: Props) {
  const fields = domainSchema ? Object.keys(domainSchema.fields) : [
    "employment_type",
    "monthly_income",
    "cibil_score",
    "monthly_emi",
    "monthly_obligations",
    "foir",
    "requested_loan_amount",
    "employment_months",
  ];
  const operators: RuleOperator[] = domainSchema?.operators ?? [
    "equals",
    "not_equals",
    "greater_than",
    "greater_than_or_equal",
    "less_than",
    "less_than_or_equal",
    "in",
    "not_in",
    "between",
    "exists",
  ];
  const actions: RuleAction[] = domainSchema?.actions ?? ["APPROVE", "REJECT", "REFER", "MANUAL_REVIEW"];

  const addRule = () => {
    const nextNum = rules.length + 1;
    const newRule: RuleSchema = {
      rule_id: `RULE-${String(nextNum).padStart(3, "0")}`,
      rule_name: "New Decision Rule",
      description: "",
      priority: nextNum * 10,
      logical_operator: "AND",
      action: "REFER",
      enabled: true,
      conditions: [{ field: "cibil_score", operator: "greater_than", value: 700 }],
      metadata: {},
    };
    onChange([...rules, newRule]);
  };

  const updateRule = (idx: number, patch: Partial<RuleSchema>) => {
    const next = [...rules];
    next[idx] = { ...next[idx], ...patch };
    onChange(next);
  };

  const removeRule = (idx: number) => {
    onChange(rules.filter((_, i) => i !== idx));
  };

  const updateCondition = (ruleIdx: number, condIdx: number, patch: Partial<RuleCondition>) => {
    const next = [...rules];
    const conds = [...next[ruleIdx].conditions];
    conds[condIdx] = { ...conds[condIdx], ...patch };
    next[ruleIdx] = { ...next[ruleIdx], conditions: conds };
    onChange(next);
  };

  const addCondition = (ruleIdx: number) => {
    const next = [...rules];
    next[ruleIdx] = {
      ...next[ruleIdx],
      conditions: [
        ...next[ruleIdx].conditions,
        { field: "monthly_income", operator: "greater_than_or_equal", value: 25000 },
      ],
    };
    onChange(next);
  };

  const removeCondition = (ruleIdx: number, condIdx: number) => {
    const next = [...rules];
    next[ruleIdx] = {
      ...next[ruleIdx],
      conditions: next[ruleIdx].conditions.filter((_, i) => i !== condIdx),
    };
    onChange(next);
  };

  const parseValueInput = (raw: string, op: RuleOperator, field: string): unknown => {
    if (op === "between" || op === "in" || op === "not_in") {
      try {
        const parsed = JSON.parse(raw);
        return parsed;
      } catch {
        return raw.split(",").map((s) => {
          const t = s.trim();
          const n = Number(t);
          return t !== "" && !Number.isNaN(n) ? n : t;
        });
      }
    }
    if (op === "exists") {
      return raw.toLowerCase() !== "false";
    }
    const fieldType = domainSchema?.fields[field]?.type;
    if (fieldType === "number" || fieldType === "integer") {
      const n = Number(raw);
      return raw.trim() !== "" && !Number.isNaN(n) ? n : raw;
    }
    return raw;
  };

  const formatValueInput = (val: unknown): string => {
    if (Array.isArray(val)) return JSON.stringify(val);
    if (val === null || val === undefined) return "";
    return String(val);
  };

  return (
    <div className="bg-white border border-slate-200 rounded-md p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div>
          <h2 className="text-base font-semibold text-[#142A3A]">Decision Rule Table</h2>
          <p className="text-xs text-slate-600">
            Lower priority number executes first. Status:{" "}
            <span className={`font-semibold ${isValidated ? "text-[#287C79]" : "text-[#D69A36]"}`}>
              {isValidated ? "Validated" : "Needs Validation"}
            </span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-xs text-slate-600 mr-2">
            <span className="font-medium">Unmatched Fallback:</span>
            <select
              value={fallbackAction}
              onChange={(e) => onFallbackActionChange(e.target.value)}
              className="font-mono border border-slate-300 rounded px-2 py-1 text-xs bg-white text-[#142A3A]"
            >
              <option value="NO_MATCH">NO_MATCH</option>
              <option value="MANUAL_REVIEW">MANUAL_REVIEW</option>
              <option value="REFER">REFER</option>
            </select>
          </label>
          <button
            type="button"
            onClick={addRule}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-[#142A3A] rounded cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" /> Add Rule
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={onSaveDraft}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-[#142A3A] hover:bg-[#1e3d54] disabled:opacity-50 text-white text-xs font-medium rounded cursor-pointer"
          >
            <Save className="w-3.5 h-3.5" /> {saving ? "Saving..." : "Save Draft"}
          </button>
          <button
            type="button"
            disabled={validating}
            onClick={onValidate}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-[#287C79] hover:bg-[#206562] disabled:opacity-50 text-white text-xs font-medium rounded cursor-pointer"
          >
            <ShieldCheck className="w-3.5 h-3.5" /> {validating ? "Validating..." : "Validate Rules"}
          </button>
        </div>
      </div>

      {rules.length === 0 ? (
        <div className="py-10 text-center text-sm text-slate-500">
          No rules in draft. Use the Natural-Language Translator or click "Add Rule".
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-[#F1F5F7] text-slate-600 uppercase tracking-wider text-[11px]">
                <th className="py-2 px-2">On</th>
                <th className="py-2 px-2">ID</th>
                <th className="py-2 px-2">Priority</th>
                <th className="py-2 px-2">Rule Name</th>
                <th className="py-2 px-2">Logic</th>
                <th className="py-2 px-2 min-w-[340px]">Conditions</th>
                <th className="py-2 px-2">Action</th>
                <th className="py-2 px-2 text-right">Remove</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {rules.map((rule, rIdx) => (
                <tr key={`${rule.rule_id}-${rIdx}`} className={!rule.enabled ? "opacity-55 bg-slate-50" : ""}>
                  <td className="py-2.5 px-2 align-top">
                    <input
                      type="checkbox"
                      checked={rule.enabled}
                      onChange={(e) => updateRule(rIdx, { enabled: e.target.checked })}
                      className="rounded border-slate-300 text-[#287C79]"
                    />
                  </td>
                  <td className="py-2.5 px-2 align-top">
                    <input
                      type="text"
                      value={rule.rule_id}
                      onChange={(e) => updateRule(rIdx, { rule_id: e.target.value })}
                      className="w-24 font-mono border border-slate-300 rounded px-1.5 py-1 text-xs"
                    />
                  </td>
                  <td className="py-2.5 px-2 align-top">
                    <input
                      type="number"
                      min={1}
                      max={10000}
                      value={rule.priority}
                      onChange={(e) => updateRule(rIdx, { priority: Number(e.target.value) || 100 })}
                      className="w-16 font-mono border border-slate-300 rounded px-1.5 py-1 text-xs"
                    />
                  </td>
                  <td className="py-2.5 px-2 align-top">
                    <input
                      type="text"
                      value={rule.rule_name}
                      onChange={(e) => updateRule(rIdx, { rule_name: e.target.value })}
                      className="w-44 border border-slate-300 rounded px-2 py-1 text-xs font-medium"
                    />
                  </td>
                  <td className="py-2.5 px-2 align-top">
                    <select
                      value={rule.logical_operator}
                      onChange={(e) => updateRule(rIdx, { logical_operator: e.target.value as LogicalOperator })}
                      className="font-mono border border-slate-300 rounded px-1.5 py-1 text-xs"
                    >
                      <option value="AND">AND</option>
                      <option value="OR">OR</option>
                    </select>
                  </td>
                  <td className="py-2.5 px-2 align-top space-y-1.5">
                    {rule.conditions.map((cond, cIdx) => (
                      <div key={cIdx} className="flex items-center gap-1.5">
                        <select
                          value={cond.field}
                          onChange={(e) => updateCondition(rIdx, cIdx, { field: e.target.value })}
                          className="font-mono border border-slate-300 rounded px-1.5 py-1 text-[11px]"
                        >
                          {!fields.includes(cond.field) && <option value={cond.field}>{cond.field}</option>}
                          {fields.map((f) => (
                            <option key={f} value={f}>{f}</option>
                          ))}
                        </select>
                        <select
                          value={cond.operator}
                          onChange={(e) => updateCondition(rIdx, cIdx, { operator: e.target.value as RuleOperator })}
                          className="font-mono border border-slate-300 rounded px-1.5 py-1 text-[11px]"
                        >
                          {operators.map((op) => (
                            <option key={op} value={op}>{op}</option>
                          ))}
                        </select>
                        <input
                          type="text"
                          value={formatValueInput(cond.value)}
                          onChange={(e) =>
                            updateCondition(rIdx, cIdx, {
                              value: parseValueInput(e.target.value, cond.operator, cond.field),
                            })
                          }
                          className="w-28 font-mono border border-slate-300 rounded px-1.5 py-1 text-[11px]"
                        />
                        <button
                          type="button"
                          onClick={() => removeCondition(rIdx, cIdx)}
                          className="text-slate-400 hover:text-[#C45D52] cursor-pointer"
                          title="Remove condition"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                    <button
                      type="button"
                      onClick={() => addCondition(rIdx)}
                      className="text-[11px] font-medium text-[#287C79] hover:underline cursor-pointer"
                    >
                      + condition
                    </button>
                  </td>
                  <td className="py-2.5 px-2 align-top space-y-1">
                    <select
                      value={rule.action}
                      onChange={(e) => updateRule(rIdx, { action: e.target.value as RuleAction })}
                      className="font-mono border border-slate-300 rounded px-1.5 py-1 text-xs block"
                    >
                      {actions.map((act) => (
                        <option key={act} value={act}>{act}</option>
                      ))}
                    </select>
                    <OutcomeBadge outcome={rule.action} />
                  </td>
                  <td className="py-2.5 px-2 align-top text-right">
                    <button
                      type="button"
                      onClick={() => removeRule(rIdx)}
                      className="text-slate-400 hover:text-[#C45D52] p-1 cursor-pointer"
                      title="Delete rule"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
