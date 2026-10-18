import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Code2, CornerUpLeft, Save, ShieldCheck, Trash2 } from "lucide-react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { Textarea } from "@/components/ui/textarea";
import { actionBadgeVariant, descendantsOf, simpleCondition } from "@/lib/format";
import type { FieldDef, RuleAction, RuleNode } from "@/lib/types";

type RuleEditorProps = {
  node: RuleNode | null;
  nodes: RuleNode[];
  fields: FieldDef[];
  busy: string | null;
  onApply: (node: RuleNode) => Promise<void>;
  onMakeRoot: () => void;
  onDelete: () => void;
};

const operators = [
  ["lt", "小于 <"],
  ["le", "小于等于 <="],
  ["gt", "大于 >"],
  ["ge", "大于等于 >="],
  ["eq", "等于 ="],
  ["ne", "不等于 !="],
  ["is_null", "为空"],
  ["not_null", "不为空"],
] as const;

export function RuleEditor({
  node,
  nodes,
  fields,
  busy,
  onApply,
  onMakeRoot,
  onDelete,
}: RuleEditorProps) {
  const [tag, setTag] = useState("");
  const [action, setAction] = useState<RuleAction>("reject");
  const [order, setOrder] = useState("0");
  const [parentId, setParentId] = useState("__root__");
  const [reasonCode, setReasonCode] = useState("");
  const [field, setField] = useState("");
  const [operator, setOperator] = useState("lt");
  const [value, setValue] = useState("");
  const [conditionJson, setConditionJson] = useState("{}");
  const [expr, setExpr] = useState("");
  const [formError, setFormError] = useState("");

  useEffect(() => {
    if (!node) return;
    const clause = simpleCondition(node);
    setTag(node.tag ?? "");
    setAction(node.action);
    setOrder(String(node.order ?? 0));
    setParentId(node.parent_id ?? "__root__");
    setReasonCode(node.reason_code ?? "");
    setField(clause?.field ?? "");
    setOperator(clause?.operator ?? "lt");
    setValue(
      clause?.value === undefined || clause?.value === null
        ? ""
        : Array.isArray(clause.value)
          ? JSON.stringify(clause.value)
          : String(clause.value),
    );
    setConditionJson(JSON.stringify(node.condition ?? {}, null, 2));
    setExpr(node.expr ?? "");
    setFormError("");
  }, [node]);

  const fieldOptions = useMemo(() => fields.filter((item) => item.is_risk_feature), [fields]);

  const parentOptions = useMemo(() => {
    if (!node) return [];
    const excluded = descendantsOf(node.id, nodes);
    return nodes.filter((item) => item.id !== node.id && !excluded.has(item.id));
  }, [node, nodes]);

  const syncCondition = (nextField = field, nextOperator = operator, nextValue = value) => {
    const condition: Record<string, unknown> = {
      field: nextField,
      operator: nextOperator,
    };
    if (!["is_null", "not_null"].includes(nextOperator) && nextValue !== "") {
      condition.value = parseValue(nextValue);
    }
    setConditionJson(JSON.stringify(condition, null, 2));
  };

  const changeField = (next: string) => {
    setField(next);
    syncCondition(next, operator, value);
  };

  const changeOperator = (next: string) => {
    setOperator(next);
    syncCondition(field, next, value);
  };

  const changeValue = (next: string) => {
    setValue(next);
    syncCondition(field, operator, next);
  };

  const submit = async () => {
    if (!node) return;
    setFormError("");
    try {
      const parsed = JSON.parse(conditionJson) as RuleNode["condition"];
      await onApply({
        ...node,
        tag: tag.trim() || node.id,
        action,
        order: Number(order || 0),
        parent_id: parentId === "__root__" ? null : parentId,
        reason_code: reasonCode.trim(),
        condition: parsed,
        expr: expr.trim() || null,
      });
    } catch (error) {
      setFormError(error instanceof Error ? error.message : "条件 JSON 无法解析。");
    }
  };

  return (
    <Card className="min-w-0 animate-fade-in">
      <CardHeader className="border-b border-border pb-4">
        <div className="flex items-start justify-between gap-4">
          <div>
            <div className="mb-1.5 flex items-center gap-1.5 text-[9px] font-extrabold uppercase tracking-[0.15em] text-primary">
              <ShieldCheck className="size-3" />
              Rule inspector
            </div>
            <CardTitle className="text-xl">{node?.tag || "选择一个节点"}</CardTitle>
            <CardDescription className="mt-1.5 max-w-[560px]">
              点击左侧策略树中的节点进行编辑。节点身份与执行顺序分开管理。
            </CardDescription>
          </div>
          {node ? <Badge variant={actionBadgeVariant[node.action]}>{node.action}</Badge> : null}
        </div>
      </CardHeader>

      <CardContent className="pt-0">
        {!node ? (
          <div className="grid min-h-[440px] place-items-center text-center">
            <div className="max-w-xs space-y-2">
              <div className="mx-auto grid size-10 place-items-center rounded-full bg-secondary text-primary">
                <ShieldCheck className="size-5" />
              </div>
              <p className="text-sm font-bold">还没有选中规则</p>
              <p className="text-[11px] leading-relaxed text-muted-foreground">
                从左侧策略树选择一条规则，或点击“新增规则”开始编辑。
              </p>
            </div>
          </div>
        ) : (
          <form
            className="space-y-0"
            onSubmit={(event) => {
              event.preventDefault();
              void submit();
            }}
          >
            <section className="space-y-4 py-5">
              <SectionHeading
                index="01"
                title="节点身份"
                description="名称、动作和执行顺序共同描述一条可解释规则。"
              />
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-[1.5fr_1fr_110px]">
                <Field label="规则名称" htmlFor="node-tag">
                  <Input
                    id="node-tag"
                    value={tag}
                    onChange={(event) => setTag(event.target.value)}
                  />
                </Field>
                <Field label="动作" htmlFor="node-action">
                  <Select value={action} onValueChange={(next) => setAction(next as RuleAction)}>
                    <SelectTrigger id="node-action" aria-label="动作">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="reject">拒绝 reject</SelectItem>
                      <SelectItem value="block">阻断 block</SelectItem>
                      <SelectItem value="manual">人工复核 manual</SelectItem>
                      <SelectItem value="accept">通过 accept</SelectItem>
                      <SelectItem value="pass">继续 pass</SelectItem>
                    </SelectContent>
                  </Select>
                </Field>
                <Field label="执行顺序" htmlFor="node-order">
                  <Input
                    id="node-order"
                    type="number"
                    step="10"
                    value={order}
                    onChange={(event) => setOrder(event.target.value)}
                  />
                </Field>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="父节点" htmlFor="node-parent">
                  <Select value={parentId} onValueChange={setParentId}>
                    <SelectTrigger id="node-parent" aria-label="父节点">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="__root__">根级节点</SelectItem>
                      {parentOptions.map((item) => (
                        <SelectItem key={item.id} value={item.id}>
                          {item.tag || item.id} [{item.action}]
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </Field>
                <Field label="原因码" htmlFor="node-reason">
                  <Input
                    id="node-reason"
                    value={reasonCode}
                    placeholder="例如：R_LOW_SCORE"
                    onChange={(event) => setReasonCode(event.target.value)}
                  />
                </Field>
              </div>
            </section>

            <Separator />

            <section className="space-y-4 py-5">
              <SectionHeading
                index="02"
                title="执行逻辑"
                description="条件只使用申请时点可见字段，避免将贷后结果带入策略。"
              />
              <div className="rounded-xl border border-border bg-secondary/35 p-4">
                <div className="mb-3 flex items-center justify-between gap-3">
                  <span className="text-[11px] font-bold">结构化条件</span>
                  <Badge variant="outline" className="text-[8px]">
                    SAFE · APPLICATION TIME
                  </Badge>
                </div>
                <div className="grid gap-3 sm:grid-cols-[minmax(0,1.8fr)_minmax(110px,.7fr)_minmax(100px,.7fr)]">
                  <Field label="字段" htmlFor="condition-field">
                    <Select value={field || undefined} onValueChange={changeField}>
                      <SelectTrigger id="condition-field" aria-label="字段">
                        <SelectValue placeholder="选择字段" />
                      </SelectTrigger>
                      <SelectContent className="max-h-[340px]">
                        {fieldOptions.map((item) => (
                          <SelectItem key={item.name} value={item.name}>
                            {item.description} · {item.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </Field>
                  <Field label="比较" htmlFor="condition-operator">
                    <Select value={operator} onValueChange={changeOperator}>
                      <SelectTrigger id="condition-operator" aria-label="比较">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {operators.map(([key, label]) => (
                          <SelectItem key={key} value={key}>
                            {label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </Field>
                  <Field label="值" htmlFor="condition-value">
                    <Input
                      id="condition-value"
                      value={value}
                      placeholder="数值"
                      onChange={(event) => changeValue(event.target.value)}
                    />
                  </Field>
                </div>
                <div className="mt-4 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <Label htmlFor="condition-json">条件 JSON</Label>
                    <span className="text-[9px] text-muted-foreground">支持 all / any</span>
                  </div>
                  <Textarea
                    id="condition-json"
                    className="code-field min-h-[96px] bg-background"
                    value={conditionJson}
                    onChange={(event) => setConditionJson(event.target.value)}
                  />
                </div>
                <div className="mt-3 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <Label htmlFor="node-expr">高级表达式</Label>
                    <span className="text-[9px] text-muted-foreground">可选，后端沙箱校验</span>
                  </div>
                  <div className="relative">
                    <Code2 className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
                    <Input
                      id="node-expr"
                      className="pl-8"
                      value={expr}
                      placeholder="例如：score < 600"
                      onChange={(event) => setExpr(event.target.value)}
                    />
                  </div>
                </div>
              </div>
            </section>

            {formError ? (
              <Alert variant="destructive">
                <AlertDescription>{formError}</AlertDescription>
              </Alert>
            ) : null}

            <div className="flex flex-wrap items-center gap-2 pt-1">
              <Button type="submit" disabled={!!busy}>
                <Save />
                应用节点修改
              </Button>
              <Button type="button" variant="outline" onClick={onMakeRoot} disabled={!!busy}>
                <CornerUpLeft />
                设为根级节点
              </Button>
              <Button
                type="button"
                variant="destructive"
                className="ml-auto bg-transparent text-risk shadow-none hover:bg-risk-soft"
                onClick={onDelete}
                disabled={!!busy}
              >
                <Trash2 />
                删除节点
              </Button>
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  );
}

function Field({
  label,
  htmlFor,
  children,
}: {
  label: string;
  htmlFor: string;
  children: ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={htmlFor}>{label}</Label>
      {children}
    </div>
  );
}

function SectionHeading({
  index,
  title,
  description,
}: {
  index: string;
  title: string;
  description: string;
}) {
  return (
    <div className="flex gap-2.5">
      <span className="grid size-6 shrink-0 place-items-center rounded-md bg-primary/10 font-mono text-[9px] font-bold text-primary">
        {index}
      </span>
      <div>
        <h3 className="text-xs font-bold">{title}</h3>
        <p className="mt-0.5 text-[10px] leading-relaxed text-muted-foreground">{description}</p>
      </div>
    </div>
  );
}

function parseValue(raw: string): string | number | string[] {
  const trimmed = raw.trim();
  if (!trimmed) return raw;
  if (/^-?\d+(\.\d+)?$/.test(trimmed)) return Number(trimmed);
  if (trimmed.startsWith("[") && trimmed.endsWith("]")) {
    try {
      return JSON.parse(trimmed) as string[];
    } catch {
      return trimmed;
    }
  }
  return trimmed;
}
