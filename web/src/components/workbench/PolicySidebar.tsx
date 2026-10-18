import { useState, type DragEvent } from "react";
import { CheckCheck, Database, ListTree, Loader2, Play, Plus, Save, Snowflake } from "lucide-react";

import { Alert, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import {
  actionBadgeVariant,
  actionLabels,
  descendantsOf,
  formatNumber,
  formatRate,
} from "@/lib/format";
import type {
  DraftSummary,
  NodeMetric,
  PolicyDraft,
  QualitySummary,
  RuleNode,
  SampleProfile,
  ValidationResponse,
} from "@/lib/types";
import { cn } from "@/lib/utils";

type PolicySidebarProps = {
  draft: PolicyDraft | null;
  drafts: DraftSummary[];
  profile: SampleProfile | null;
  quality: QualitySummary | null;
  selectedId: string | null;
  validation: ValidationResponse | null;
  nodeMetrics: NodeMetric[];
  split: string;
  busy: string | null;
  onSelectDraft: (draftId: string) => void;
  onCreateDraft: () => void;
  onSelectNode: (nodeId: string) => void;
  onAddNode: () => void;
  onMoveNode: (nodeId: string, parentId: string | null) => void;
  onSave: () => void;
  onValidate: () => void;
  onFreeze: () => void;
  onRun: () => void;
  onSplitChange: (split: string) => void;
};

export function PolicySidebar({
  draft,
  drafts,
  profile,
  quality,
  selectedId,
  validation,
  nodeMetrics,
  split,
  busy,
  onSelectDraft,
  onCreateDraft,
  onSelectNode,
  onAddNode,
  onMoveNode,
  onSave,
  onValidate,
  onFreeze,
  onRun,
  onSplitChange,
}: PolicySidebarProps) {
  const healthy =
    quality?.rows && quality.unknown_target === 0 && quality.duplicate_customer_rows === 0;
  const issues = [...(validation?.issues ?? []), ...(validation?.warnings ?? [])].slice(0, 2);

  return (
    <aside className="grid w-full shrink-0 content-start gap-3.5 lg:sticky lg:top-[94px] lg:w-[300px]">
      <Card className="overflow-hidden bg-gradient-to-br from-white to-secondary/40">
        <CardHeader className="pb-3">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="mb-1.5 text-[9px] font-extrabold uppercase tracking-[0.15em] text-primary">
                Policy control
              </div>
              <CardTitle>策略草稿</CardTitle>
              <p className="mt-1.5 text-[10px] leading-relaxed text-muted-foreground">
                编辑规则、验证口径并运行回测。
              </p>
            </div>
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="size-7 rounded-full text-primary"
                  onClick={onCreateDraft}
                  disabled={!!busy}
                  aria-label="新建草稿"
                >
                  <Plus />
                </Button>
              </TooltipTrigger>
              <TooltipContent>新建策略草稿</TooltipContent>
            </Tooltip>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="space-y-1.5">
            <span className="text-[10px] font-semibold text-muted-foreground">当前草稿</span>
            <Select value={draft?.id} onValueChange={onSelectDraft} disabled={!drafts.length}>
              <SelectTrigger aria-label="选择策略草稿">
                <SelectValue placeholder="选择草稿" />
              </SelectTrigger>
              <SelectContent>
                {drafts.map((item) => (
                  <SelectItem key={item.id} value={item.id}>
                    {item.name} · {item.id}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {draft ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge variant="outline" className="font-mono text-[8px]">
                v{draft.version}
              </Badge>
              <Badge variant="outline" className="font-mono text-[8px]">
                revision {draft.revision}
              </Badge>
              <Badge
                variant={draft.status === "approved" ? "success" : "secondary"}
                className="ml-auto"
              >
                {draft.status}
              </Badge>
            </div>
          ) : (
            <div className="h-7 animate-pulse rounded-md bg-secondary" />
          )}

          <div className="grid grid-cols-2 gap-2">
            <Button className="col-span-2" onClick={onRun} disabled={!draft || !!busy}>
              {busy === "run" ? <Loader2 className="animate-spin" /> : <Play />}
              运行回测
            </Button>
            <Button variant="outline" size="sm" onClick={onValidate} disabled={!draft || !!busy}>
              <CheckCheck />
              校验策略
            </Button>
            <Button variant="outline" size="sm" onClick={onSave} disabled={!draft || !!busy}>
              <Save />
              保存草稿
            </Button>
            <Button
              variant="ghost"
              size="sm"
              className="col-span-2 text-[10px] text-muted-foreground"
              onClick={onFreeze}
              disabled={!draft || !!busy}
            >
              <Snowflake />
              冻结版本
            </Button>
          </div>

          <Separator />
          <div className="space-y-1.5">
            <span className="text-[10px] font-semibold text-muted-foreground">回测样本</span>
            <Select value={split} onValueChange={onSplitChange}>
              <SelectTrigger aria-label="选择回测样本">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">全样本</SelectItem>
                <SelectItem value="train">训练集 train</SelectItem>
                <SelectItem value="valid">验证集 valid</SelectItem>
                <SelectItem value="oot">时间外样本 oot</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between gap-3">
            <div>
              <div className="mb-1.5 text-[9px] font-extrabold uppercase tracking-[0.15em] text-primary">
                Sample profile
              </div>
              <CardTitle>数据样本</CardTitle>
            </div>
            <Badge variant={healthy ? "success" : "warning"} className="gap-1">
              <span className="size-1.5 rounded-full bg-current" />
              {healthy ? "样本就绪" : "需关注"}
            </Badge>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex items-center gap-2 text-[10px] font-semibold text-foreground/80">
            <Database className="size-3.5 text-primary" />
            Risk test wide table
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-lg bg-secondary/70 px-2.5 py-2">
              <div className="text-lg font-bold tracking-tight">{formatNumber(profile?.rows)}</div>
              <div className="mt-0.5 text-[9px] text-muted-foreground">申请样本</div>
            </div>
            <div className="rounded-lg bg-secondary/70 px-2.5 py-2">
              <div className="text-lg font-bold tracking-tight">
                {formatRate(profile?.bad_rate)}
              </div>
              <div className="mt-0.5 text-[9px] text-muted-foreground">坏客户占比</div>
            </div>
          </div>
          <p className="text-[9px] leading-relaxed text-muted-foreground">
            申请窗口 {profile?.start_date?.slice(0, 7).replace("-", ".") ?? "--"} —{" "}
            {profile?.end_date?.slice(0, 7).replace("-", ".") ?? "--"} · 标签窗口 12 个月
          </p>
        </CardContent>
      </Card>

      <Card className="min-h-0">
        <CardHeader className="pb-2">
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="mb-1.5 flex items-center gap-1.5 text-[9px] font-extrabold uppercase tracking-[0.15em] text-primary">
                <ListTree className="size-3" />
                Policy tree
              </div>
              <CardTitle>策略树</CardTitle>
            </div>
            <Button variant="ghost" size="sm" className="text-primary" onClick={onAddNode}>
              <Plus />
              新增规则
            </Button>
          </div>
          <div className="flex justify-between pt-1 text-[9px] text-muted-foreground">
            <span>{draft?.nodes.length ?? 0} 条规则</span>
            <span>拖拽调整层级</span>
          </div>
        </CardHeader>
        <CardContent className="pt-0">
          <ScrollArea className="max-h-[412px] pr-1">
            {draft?.nodes.length ? (
              <PolicyTree
                nodes={draft.nodes}
                selectedId={selectedId}
                nodeMetrics={nodeMetrics}
                onSelect={onSelectNode}
                onMove={onMoveNode}
              />
            ) : (
              <div className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-[10px] leading-relaxed text-muted-foreground">
                当前策略还没有规则
                <br />
                点击“新增规则”开始。
              </div>
            )}
          </ScrollArea>
        </CardContent>
      </Card>

      {issues.length ? (
        <Alert variant={validation?.valid ? "warning" : "destructive"}>
          <AlertTitle>{validation?.valid ? "校验提示" : "校验未通过"}</AlertTitle>
          {issues.map((issue) => (
            <p key={`${issue.code}-${issue.node_ids.join("-")}`}>{issue.message}</p>
          ))}
        </Alert>
      ) : null}
    </aside>
  );
}

type PolicyTreeProps = {
  nodes: RuleNode[];
  selectedId: string | null;
  nodeMetrics: NodeMetric[];
  onSelect: (nodeId: string) => void;
  onMove: (nodeId: string, parentId: string | null) => void;
};

function PolicyTree({ nodes, selectedId, nodeMetrics, onSelect, onMove }: PolicyTreeProps) {
  const metrics = new Map(nodeMetrics.map((item) => [item.node_id, item]));
  const roots = nodes
    .filter((node) => !node.parent_id)
    .sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
  return (
    <TreeLevel
      nodes={nodes}
      roots={roots}
      depth={0}
      metrics={metrics}
      selectedId={selectedId}
      onSelect={onSelect}
      onMove={onMove}
    />
  );
}

function TreeLevel({
  nodes,
  roots,
  depth,
  metrics,
  selectedId,
  onSelect,
  onMove,
}: {
  nodes: RuleNode[];
  roots: RuleNode[];
  depth: number;
  metrics: Map<string, NodeMetric>;
  selectedId: string | null;
  onSelect: (nodeId: string) => void;
  onMove: (nodeId: string, parentId: string | null) => void;
}) {
  const [dragOverId, setDragOverId] = useState<string | null>(null);

  return (
    <div className={cn("space-y-1.5", depth > 0 && "tree-guide ml-2 pl-2")}>
      {roots.map((node) => {
        const children = nodes
          .filter((child) => child.parent_id === node.id)
          .sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
        const metric = metrics.get(node.id);
        return (
          <div key={node.id}>
            <button
              type="button"
              draggable
              className={cn(
                "group relative w-full overflow-hidden rounded-lg border bg-white px-3 py-2 text-left shadow-[0_1px_2px_rgba(18,44,70,.03)] transition-all hover:border-primary/25 hover:bg-secondary/40",
                selectedId === node.id
                  ? "border-primary/50 bg-primary/[0.045] shadow-[0_4px_13px_hsl(var(--primary)/0.08)]"
                  : "border-border",
                dragOverId === node.id && "border-primary bg-primary/[0.075]",
              )}
              onClick={() => onSelect(node.id)}
              onDragStart={(event: DragEvent<HTMLButtonElement>) => {
                event.dataTransfer.setData("text/plain", node.id);
              }}
              onDragOver={(event: DragEvent<HTMLButtonElement>) => {
                event.preventDefault();
                setDragOverId(node.id);
              }}
              onDragLeave={() => setDragOverId(null)}
              onDrop={(event: DragEvent<HTMLButtonElement>) => {
                event.preventDefault();
                const dragged = event.dataTransfer.getData("text/plain");
                setDragOverId(null);
                if (!dragged || dragged === node.id) return;
                if (descendantsOf(dragged, nodes).has(node.id)) return;
                onMove(dragged, node.id);
              }}
            >
              <span
                className={cn(
                  "absolute inset-y-2 left-0 w-[3px] rounded-r-full",
                  node.action === "accept"
                    ? "bg-pass"
                    : node.action === "manual"
                      ? "bg-review"
                      : node.action === "pass"
                        ? "bg-muted-foreground/30"
                        : "bg-risk",
                )}
                aria-hidden="true"
              />
              <span className="flex items-center justify-between gap-2 pl-1">
                <span className="truncate text-[11px] font-bold">{node.tag || node.id}</span>
                <Badge variant={actionBadgeVariant[node.action]}>{node.action}</Badge>
              </span>
              <span className="mt-1 flex flex-wrap gap-x-2 gap-y-0.5 pl-1 font-mono text-[8px] text-muted-foreground">
                <span>#{node.order}</span>
                <span>{node.reason_code || "无原因码"}</span>
                {metric ? (
                  <>
                    <span>命中 {formatNumber(metric.matched_total)}</span>
                    <span>坏率 {formatRate(metric.risk)}</span>
                  </>
                ) : null}
              </span>
            </button>
            {children.length ? (
              <TreeLevel
                nodes={nodes}
                roots={children}
                depth={depth + 1}
                metrics={metrics}
                selectedId={selectedId}
                onSelect={onSelect}
                onMove={onMove}
              />
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
