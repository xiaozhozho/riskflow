import { useState } from "react";
import { Bot, Check, Loader2, Send, Sparkles } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Textarea } from "@/components/ui/textarea";
import type { AgentMessage, AgentProposal, PolicyDraft } from "@/lib/types";
import { cn } from "@/lib/utils";

type AgentPanelProps = {
  draft: PolicyDraft | null;
  messages: AgentMessage[];
  busy: string | null;
  onSend: (message: string) => Promise<void>;
  onApplyProposal: (proposalId: string, runAfter: boolean) => Promise<void>;
};

const promptSuggestions = [
  {
    label: "新增高使用率规则",
    prompt: "新增规则：贷记卡使用率高于 0.9，拒绝",
  },
  {
    label: "新增低分规则",
    prompt: "新增规则：人行征信评分低于 600，拒绝",
  },
  {
    label: "运行 OOT 回测",
    prompt: "按 OOT 回测",
  },
];

export function AgentPanel({ draft, messages, busy, onSend, onApplyProposal }: AgentPanelProps) {
  const [input, setInput] = useState("");

  const submit = async () => {
    const value = input.trim();
    if (!value) return;
    setInput("");
    await onSend(value);
  };

  return (
    <Card className="agent-surface relative flex min-h-[420px] flex-col overflow-hidden border-white/10 bg-transparent text-white shadow-float md:min-h-[520px] xl:sticky xl:top-[94px] xl:min-h-[640px]">
      <div className="pointer-events-none absolute -right-16 bottom-1/3 size-44 rounded-full bg-teal-300/10 blur-3xl" />
      <CardHeader className="relative z-10 pb-3">
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="mb-1.5 flex items-center gap-1.5 text-[9px] font-extrabold uppercase tracking-[0.15em] text-teal-200/80">
              <Bot className="size-3" />
              Agent copilot
            </div>
            <CardTitle className="text-lg text-white">策略助手</CardTitle>
          </div>
          <Badge variant="outline" className="border-white/10 bg-white/[0.06] text-teal-100/75">
            <span className="size-1.5 rounded-full bg-teal-300 shadow-[0_0_0_3px_rgba(83,214,178,.12)]" />
            在线
          </Badge>
        </div>
        <p className="mt-3 text-[10.5px] leading-relaxed text-cyan-50/60">
          用自然语言描述规则或回测要求。助手先给出变更提案，确认后才会修改草稿。
        </p>
      </CardHeader>

      <CardContent className="relative z-10 flex flex-1 flex-col pt-0">
        <div className="flex items-center justify-between gap-2 rounded-lg border border-white/10 bg-white/[0.06] px-3 py-2">
          <div className="min-w-0">
            <div className="text-[8px] uppercase tracking-[0.08em] text-cyan-100/35">
              当前上下文
            </div>
            <div className="truncate text-[10px] font-semibold text-white/85">
              {draft?.name ?? "策略草稿"}
            </div>
          </div>
          <span className="shrink-0 font-mono text-[9px] text-cyan-100/50">
            {draft?.nodes.length ?? 0} 条规则
          </span>
        </div>

        <ScrollArea className="mt-3 min-h-[160px] flex-1 pr-1 md:min-h-[230px]">
          <div className="space-y-3 pb-2">
            {messages.length ? (
              messages.map((message, index) => (
                <MessageBubble
                  key={`${message.role}-${index}-${message.content.slice(0, 20)}`}
                  message={message}
                  busy={busy}
                  onApplyProposal={onApplyProposal}
                />
              ))
            ) : (
              <div className="rounded-xl border border-dashed border-white/15 bg-white/[0.04] p-3 text-[10.5px] leading-relaxed text-cyan-50/60">
                <Sparkles className="mb-2 size-4 text-teal-200/80" />
                告诉我你想调整什么。例如：“新增规则：人行征信评分低于 420 且 3 个月查询次数大于
                3，拒绝”
              </div>
            )}
          </div>
        </ScrollArea>

        <div className="mt-3 flex flex-wrap gap-1.5">
          {promptSuggestions.map((item) => (
            <Button
              key={item.label}
              type="button"
              variant="outline"
              size="sm"
              className="h-7 rounded-full border-white/10 bg-white/[0.06] px-2.5 text-[9px] font-medium text-cyan-50/65 hover:border-white/20 hover:bg-white/10 hover:text-white"
              onClick={() => setInput(item.prompt)}
            >
              {item.label}
            </Button>
          ))}
        </div>

        <form
          className="mt-3"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <label className="sr-only" htmlFor="agent-input">
            描述策略调整要求
          </label>
          <Textarea
            id="agent-input"
            className="agent-input min-h-[88px] resize-none"
            placeholder="描述你想调整的策略或回测要求…"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void submit();
              }
            }}
          />
          <Button type="submit" className="mt-2 w-full" disabled={!!busy}>
            {busy === "agent" ? <Loader2 className="animate-spin" /> : <Send />}
            发送指令
          </Button>
        </form>
        <p className="mt-2.5 text-[8.5px] leading-relaxed text-cyan-100/35">
          所有变更均可回溯到对话、草稿 revision 与回测 run。
        </p>
      </CardContent>
    </Card>
  );
}

function MessageBubble({
  message,
  busy,
  onApplyProposal,
}: {
  message: AgentMessage;
  busy: string | null;
  onApplyProposal: (proposalId: string, runAfter: boolean) => Promise<void>;
}) {
  const proposal = message.payload?.proposal;
  const run = message.payload?.run;
  return (
    <div
      className={cn("space-y-2 text-[10.5px] leading-relaxed", message.role === "user" && "ml-6")}
    >
      <div
        className={cn(
          "rounded-xl px-3 py-2",
          message.role === "user"
            ? "rounded-br-sm bg-cyan-100/95 text-cyan-950"
            : "rounded-bl-sm border border-white/10 bg-white/[0.08] text-cyan-50/80",
        )}
      >
        {message.content}
      </div>
      {proposal ? (
        <ProposalCard proposal={proposal} busy={busy} onApplyProposal={onApplyProposal} />
      ) : null}
      {run ? (
        <div className="px-1 font-mono text-[8.5px] text-cyan-100/40">
          run {run.id} · {run.status}
        </div>
      ) : null}
    </div>
  );
}

function ProposalCard({
  proposal,
  busy,
  onApplyProposal,
}: {
  proposal: AgentProposal;
  busy: string | null;
  onApplyProposal: (proposalId: string, runAfter: boolean) => Promise<void>;
}) {
  return (
    <div className="rounded-xl border border-teal-300/25 bg-slate-50 p-3 text-slate-700 shadow-sm">
      <div className="flex items-center gap-2 text-[10px] font-bold">
        <span className="grid size-5 place-items-center rounded-full bg-teal-100 text-teal-700">
          <Check className="size-3" />
        </span>
        待确认变更
      </div>
      <pre className="code-field mt-2 max-h-32 overflow-auto rounded-md bg-white/80 p-2 text-[8.5px] leading-relaxed text-slate-600">
        {JSON.stringify(proposal.operations, null, 2)}
      </pre>
      <div className="mt-2 flex flex-wrap gap-1.5">
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-7 bg-white text-[9px]"
          onClick={() => void onApplyProposal(proposal.id, false)}
          disabled={!!busy}
        >
          应用提案
        </Button>
        <Button
          type="button"
          size="sm"
          className="h-7 px-2.5 text-[9px]"
          onClick={() => void onApplyProposal(proposal.id, true)}
          disabled={!!busy}
        >
          应用并回测
        </Button>
      </div>
    </div>
  );
}
