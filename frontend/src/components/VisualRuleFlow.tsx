import React, { useCallback, useEffect, useMemo } from "react";
import ReactFlow, {
  Background,
  Controls,
  MarkerType,
  Position,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Edge,
  type Node,
} from "reactflow";
import "reactflow/dist/style.css";
import { GitBranch, Maximize2 } from "lucide-react";
import type { RuleSchema } from "../types";

interface Props {
  rules: RuleSchema[];
  fallbackAction?: string;
}

const ACTION_COLORS: Record<string, { bg: string; border: string; text: string }> = {
  APPROVE: { bg: "#287C79", border: "#287C79", text: "#FFFFFF" },
  REJECT: { bg: "#C45D52", border: "#C45D52", text: "#FFFFFF" },
  REFER: { bg: "#D69A36", border: "#B77E1E", text: "#FFFFFF" },
  MANUAL_REVIEW: { bg: "#D69A36", border: "#9A6B16", text: "#FFFFFF" },
  NO_MATCH: { bg: "#475569", border: "#334155", text: "#FFFFFF" },
};

function VisualRuleFlowInner({ rules, fallbackAction = "NO_MATCH" }: Props) {
  const { fitView } = useReactFlow();

  const { initialNodes, initialEdges } = useMemo(() => {
    const sorted = [...rules].sort((a, b) => a.priority - b.priority || a.rule_id.localeCompare(b.rule_id));

    if (sorted.length === 0) {
      return { initialNodes: [], initialEdges: [] };
    }

    // Estimate each rule node's height based on condition count for clean, non-overlapping spacing
    const ruleHeights = sorted.map((r) => 76 + Math.max(1, r.conditions.length) * 20);
    const verticalGap = 28;
    const topPadding = 24;

    const ruleYPositions: number[] = [];
    let currentY = topPadding;
    for (let i = 0; i < sorted.length; i++) {
      ruleYPositions.push(currentY);
      currentY += ruleHeights[i] + verticalGap;
    }
    const totalHeight = Math.max(240, currentY - verticalGap + topPadding);

    const inputX = 40;
    const ruleX = 300;
    const outcomeX = 720;

    const builtNodes: Node[] = [
      {
        id: "input",
        type: "input",
        sourcePosition: Position.Right,
        position: { x: inputX, y: Math.max(40, totalHeight / 2 - 36) },
        data: {
          label: (
            <div className="text-center space-y-0.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-300 font-semibold">Input</div>
              <div className="text-xs font-semibold">Applicant Profile</div>
            </div>
          ),
        },
        style: {
          background: "#142A3A",
          color: "#FFFFFF",
          border: "1.5px solid #142A3A",
          borderRadius: 6,
          padding: 12,
          width: 180,
        },
      },
    ];

    const builtEdges: Edge[] = [];
    const orderedOutcomes = ["APPROVE", "REFER", "MANUAL_REVIEW", "REJECT", "NO_MATCH"];
    const activeOutcomes = orderedOutcomes.filter(
      (act) => sorted.some((r) => r.action === act) || act === fallbackAction || act === "NO_MATCH"
    );

    sorted.forEach((rule, idx) => {
      const nodeId = `rule-${rule.rule_id}-${idx}`;
      const actionColor = ACTION_COLORS[rule.action]?.bg ?? "#142A3A";

      builtNodes.push({
        id: nodeId,
        sourcePosition: Position.Right,
        targetPosition: Position.Left,
        position: { x: ruleX, y: ruleYPositions[idx] },
        data: {
          label: (
            <div className="text-left space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono font-semibold text-[11px] text-[#142A3A]">
                  P{rule.priority} · {rule.rule_id}
                </span>
                <span
                  className="px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold text-white"
                  style={{ backgroundColor: actionColor }}
                >
                  {rule.action}
                </span>
              </div>
              <div className="text-xs font-semibold text-[#142A3A] leading-tight">
                {rule.rule_name} {!rule.enabled && <span className="text-slate-400">(DISABLED)</span>}
              </div>
              <div className="space-y-0.5 pt-1 border-t border-slate-100">
                {rule.conditions.length === 0 ? (
                  <div className="font-mono text-[10px] text-[#C45D52]">No conditions defined</div>
                ) : (
                  rule.conditions.map((c, cIdx) => (
                    <div key={cIdx} className="font-mono text-[10px] text-slate-600 break-words">
                      {cIdx > 0 && <span className="text-[#287C79] font-semibold">{rule.logical_operator} </span>}
                      {c.field} {c.operator} {JSON.stringify(c.value)}
                    </div>
                  ))
                )}
              </div>
            </div>
          ),
        },
        style: {
          background: rule.enabled ? "#FFFFFF" : "#F1F5F7",
          border: `1.5px solid ${rule.enabled ? "#142A3A" : "#94A3B8"}`,
          borderRadius: 6,
          padding: 10,
          width: 330,
          opacity: rule.enabled ? 1 : 0.65,
        },
      });

      builtEdges.push({
        id: `e-in-${nodeId}`,
        source: "input",
        target: nodeId,
        type: "smoothstep",
        animated: rule.enabled,
        style: { stroke: rule.enabled ? "#64748B" : "#CBD5E1", strokeWidth: 1.5 },
        markerEnd: { type: MarkerType.ArrowClosed, color: rule.enabled ? "#64748B" : "#CBD5E1" },
      });

      builtEdges.push({
        id: `e-${nodeId}-act-${rule.action}`,
        source: nodeId,
        target: `outcome-${rule.action}`,
        type: "smoothstep",
        label: `P${rule.priority}`,
        labelStyle: { fontSize: 10, fontFamily: "IBM Plex Mono", fill: actionColor, fontWeight: 600 },
        labelBgStyle: { fill: "#FFFFFF", fillOpacity: 0.9 },
        style: { stroke: actionColor, strokeWidth: 1.75, opacity: rule.enabled ? 1 : 0.45 },
        markerEnd: { type: MarkerType.ArrowClosed, color: actionColor },
      });
    });

    const outcomeSpacing = Math.max(85, totalHeight / Math.max(1, activeOutcomes.length));
    const outcomeStartY = Math.max(24, (totalHeight - (activeOutcomes.length - 1) * outcomeSpacing - 52) / 2);

    activeOutcomes.forEach((act, idx) => {
      const palette = ACTION_COLORS[act] ?? ACTION_COLORS.NO_MATCH;
      const isFallback = act === fallbackAction;
      builtNodes.push({
        id: `outcome-${act}`,
        type: "output",
        targetPosition: Position.Left,
        position: { x: outcomeX, y: outcomeStartY + idx * outcomeSpacing },
        data: {
          label: (
            <div className="text-center space-y-0.5">
              <div className="font-mono font-semibold text-xs">{act}</div>
              {isFallback && (
                <div className="text-[9px] uppercase tracking-wider opacity-90">Fallback Outcome</div>
              )}
            </div>
          ),
        },
        style: {
          background: palette.bg,
          color: palette.text,
          border: `1.5px solid ${palette.border}`,
          borderRadius: 6,
          padding: 10,
          width: 175,
          textAlign: "center",
        },
      });
    });

    // Connect Input -> Fallback outcome with dashed line to represent unmatched applicants
    builtEdges.push({
      id: `e-in-fallback-${fallbackAction}`,
      source: "input",
      target: `outcome-${fallbackAction}`,
      type: "smoothstep",
      label: "No Rule Match",
      labelStyle: { fontSize: 10, fontFamily: "IBM Plex Mono", fill: "#475569" },
      labelBgStyle: { fill: "#F1F5F7", fillOpacity: 0.9 },
      style: { stroke: "#64748B", strokeWidth: 1.25, strokeDasharray: "5 4" },
      markerEnd: { type: MarkerType.ArrowClosed, color: "#64748B" },
    });

    return { initialNodes: builtNodes, initialEdges: builtEdges };
  }, [rules, fallbackAction]);

  const [nodes, setNodes, onNodesChange] = useNodesState(initialNodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(initialEdges);

  useEffect(() => {
    setNodes(initialNodes);
    setEdges(initialEdges);
    const timer = window.setTimeout(() => {
      fitView({ padding: 0.18, duration: 250 });
    }, 50);
    return () => window.clearTimeout(timer);
  }, [initialNodes, initialEdges, setNodes, setEdges, fitView]);

  const handleFitView = useCallback(() => {
    fitView({ padding: 0.18, duration: 250 });
  }, [fitView]);

  return (
    <div className="bg-white border border-slate-200 rounded-md p-5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div>
          <h2 className="text-base font-semibold text-[#142A3A]">Visual Decision Rule Flow</h2>
          <p className="text-xs text-slate-600">
            Priority-ordered evaluation graph (lower priority number executes first). Drag nodes, pan, or zoom to inspect.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="hidden md:flex items-center gap-1.5 text-[11px] font-mono mr-2">
            {(["APPROVE", "REFER", "MANUAL_REVIEW", "REJECT", "NO_MATCH"] as const).map((k) => (
              <span
                key={k}
                className="px-1.5 py-0.5 rounded text-white"
                style={{ backgroundColor: ACTION_COLORS[k].bg }}
              >
                {k}
              </span>
            ))}
          </div>
          {rules.length > 0 && (
            <button
              type="button"
              onClick={handleFitView}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-[#142A3A] rounded cursor-pointer"
            >
              <Maximize2 className="w-3.5 h-3.5" /> Fit to Screen
            </button>
          )}
        </div>
      </div>

      {rules.length === 0 ? (
        <div className="h-[360px] border border-dashed border-slate-300 rounded bg-[#F1F5F7] flex flex-col items-center justify-center text-center p-6 space-y-2">
          <GitBranch className="w-8 h-8 text-slate-400" />
          <div className="text-sm font-semibold text-[#142A3A]">No Rules in Current Policy Draft</div>
          <p className="text-xs text-slate-600 max-w-md">
            Generate rules using the Natural-Language Rule Editor or add rules in the Decision Table to visualize the decision flow.
          </p>
        </div>
      ) : (
        <div className="w-full h-[520px] min-h-[380px] border border-slate-200 rounded bg-[#F1F5F7] overflow-hidden">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            fitView
            fitViewOptions={{ padding: 0.18 }}
            minZoom={0.35}
            maxZoom={1.75}
            proOptions={{ hideAttribution: true }}
          >
            <Background color="#cbd5e1" gap={16} />
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>
      )}
    </div>
  );
}

export function VisualRuleFlow(props: Props) {
  return (
    <ReactFlowProvider>
      <VisualRuleFlowInner {...props} />
    </ReactFlowProvider>
  );
}
