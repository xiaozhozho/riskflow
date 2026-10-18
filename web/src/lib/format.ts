import type { RuleAction, RuleNode } from "@/lib/types";

export function formatRate(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
  return `${(Number(value) * 100).toFixed(2)}%`;
}

export function formatNumber(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
  return Number(value).toLocaleString("zh-CN");
}

export const actionLabels: Record<RuleAction, string> = {
  accept: "通过",
  reject: "拒绝",
  block: "阻断",
  manual: "人工复核",
  pass: "继续",
};

export const actionBadgeVariant: Record<
  RuleAction,
  "default" | "secondary" | "destructive" | "outline" | "success" | "warning"
> = {
  accept: "success",
  reject: "destructive",
  block: "destructive",
  manual: "warning",
  pass: "secondary",
};

export function simpleCondition(node: RuleNode | null) {
  if (!node?.condition) return null;
  if (node.condition.all?.length) return node.condition.all[0];
  if (node.condition.any?.length) return node.condition.any[0];
  if (node.condition.field) return node.condition;
  return null;
}

export function nodeLabel(node: Pick<RuleNode, "tag" | "action">) {
  return `${node.tag || "未命名规则"} · ${actionLabels[node.action]}`;
}

export function descendantsOf(nodeId: string, nodes: RuleNode[]) {
  const result = new Set<string>();
  let changed = true;
  while (changed) {
    changed = false;
    for (const node of nodes) {
      if (node.parent_id === nodeId || (node.parent_id && result.has(node.parent_id))) {
        if (!result.has(node.id)) {
          result.add(node.id);
          changed = true;
        }
      }
    }
  }
  return result;
}
