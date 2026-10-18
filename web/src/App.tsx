import { useState } from "react";
import { AlertTriangle, Check, CheckCircle2, Info, Loader2, X } from "lucide-react";

import { AgentPanel } from "@/components/workbench/AgentPanel";
import { ApprovalDialog } from "@/components/workbench/ApprovalDialog";
import { PolicySidebar } from "@/components/workbench/PolicySidebar";
import { ResultsDashboard } from "@/components/workbench/ResultsDashboard";
import { RuleEditor } from "@/components/workbench/RuleEditor";
import { TopBar } from "@/components/workbench/TopBar";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useWorkbench, type Notice } from "@/hooks/useWorkbench";
import { cn } from "@/lib/utils";

export default function App() {
  const workbench = useWorkbench();
  const [approvalOpen, setApprovalOpen] = useState(false);
  const {
    draft,
    drafts,
    profile,
    quality,
    fields,
    selectedId,
    selectedNode,
    validation,
    validatedRevision,
    run,
    result,
    messages,
    notice,
    busy,
    split,
    setSplit,
    selectDraft,
    selectNode,
    saveDraft,
    validateDraft,
    applyNode,
    addNode,
    deleteNode,
    moveNode,
    makeRoot,
    runBacktest,
    refreshRun,
    freezeDraft,
    approveRun,
    sendAgentMessage,
    applyProposal,
    createNewDraft,
    setNotice,
  } = workbench;

  const runStatus =
    run?.status === "COMPLETED"
      ? "COMPLETED · 100%"
      : run
        ? `${run.status} · ${run.progress}%`
        : "尚未运行回测";
  const validateDone = !!draft && validatedRevision === draft.revision;

  return (
    <TooltipProvider delayDuration={180}>
      <div className="min-h-screen">
        <TopBar draft={draft} profile={profile} />
        <main className="mx-auto flex w-full max-w-[1640px] flex-col gap-4 px-4 py-5 sm:px-6 lg:flex-row lg:gap-5">
          <PolicySidebar
            draft={draft}
            drafts={drafts}
            profile={profile}
            quality={quality}
            selectedId={selectedId}
            validation={validation}
            nodeMetrics={result?.node_metrics ?? []}
            split={split}
            busy={busy}
            onSelectDraft={(draftId) => void selectDraft(draftId)}
            onCreateDraft={() => void createNewDraft()}
            onSelectNode={selectNode}
            onAddNode={addNode}
            onMoveNode={(nodeId, parentId) => void moveNode(nodeId, parentId)}
            onSave={() => void saveDraft()}
            onValidate={() => void validateDraft()}
            onFreeze={() => void freezeDraft()}
            onRun={() => void runBacktest()}
            onSplitChange={setSplit}
          />

          <section className="min-w-0 flex-1">
            <WorkbenchHeader
              draft={draft}
              validationDone={validateDone}
              runStatus={runStatus}
              runStep={workbench.runStep as "done" | "active" | "idle"}
              busy={busy}
            />
            {notice ? <NoticeBanner notice={notice} onDismiss={() => setNotice(null)} /> : null}

            <div className="mt-4 grid items-stretch gap-4 xl:grid-cols-[minmax(0,1.36fr)_minmax(310px,0.64fr)]">
              <RuleEditor
                node={selectedNode}
                nodes={draft?.nodes ?? []}
                fields={fields}
                busy={busy}
                onApply={applyNode}
                onMakeRoot={() => void makeRoot()}
                onDelete={() => void deleteNode()}
              />
              <AgentPanel
                draft={draft}
                messages={messages}
                busy={busy}
                onSend={sendAgentMessage}
                onApplyProposal={applyProposal}
              />
            </div>

            <ResultsDashboard
              run={run}
              result={result}
              busy={busy}
              onRefresh={() => void refreshRun()}
              onApprove={() => setApprovalOpen(true)}
            />
          </section>
        </main>
        <ApprovalDialog
          open={approvalOpen}
          busy={busy}
          onOpenChange={setApprovalOpen}
          onSubmit={approveRun}
        />
      </div>
    </TooltipProvider>
  );
}

function WorkbenchHeader({
  draft,
  validationDone,
  runStatus,
  runStep,
  busy,
}: {
  draft: ReturnType<typeof useWorkbench>["draft"];
  validationDone: boolean;
  runStatus: string;
  runStep: "done" | "active" | "idle";
  busy: string | null;
}) {
  const runVariant = runStatus.startsWith("COMPLETED")
    ? "success"
    : runStatus.startsWith("FAILED")
      ? "destructive"
      : runStatus.startsWith("尚未")
        ? "outline"
        : "warning";
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 px-1 pb-1">
      <div>
        <div className="mb-1.5 text-[9px] font-extrabold uppercase tracking-[0.15em] text-primary">
          Policy workbench
        </div>
        <h1 className="text-balance text-[28px] font-extrabold leading-[1.08] tracking-[-0.035em] sm:text-[34px]">
          策略规则编辑
        </h1>
        <p className="mt-2 text-[11px] leading-relaxed text-muted-foreground">
          把策略意图变成可验证、可回测、可审计的规则。
        </p>
      </div>
      <div className="flex flex-col items-start gap-2.5 sm:items-end">
        <Badge variant={runVariant} className="gap-1.5 bg-white/60">
          {busy === "run" ? (
            <Loader2 className="size-3 animate-spin" />
          ) : runStep === "done" ? (
            <CheckCircle2 className="size-3" />
          ) : null}
          {runStatus}
        </Badge>
        <WorkflowRail draftReady={!!draft} validationDone={validationDone} runStep={runStep} />
      </div>
    </div>
  );
}

function WorkflowRail({
  draftReady,
  validationDone,
  runStep,
}: {
  draftReady: boolean;
  validationDone: boolean;
  runStep: "done" | "active" | "idle";
}) {
  return (
    <div className="flex items-center gap-1.5 text-[9px] text-muted-foreground">
      <WorkflowStep label="编辑" index="01" state={draftReady ? "done" : "active"} />
      <span className="h-px w-4 bg-border" />
      <WorkflowStep
        label="校验"
        index="02"
        state={validationDone ? "done" : draftReady ? "active" : "idle"}
      />
      <span className="h-px w-4 bg-border" />
      <WorkflowStep label="回测" index="03" state={runStep} />
    </div>
  );
}

function WorkflowStep({
  label,
  index,
  state,
}: {
  label: string;
  index: string;
  state: "done" | "active" | "idle";
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 whitespace-nowrap",
        state === "active" && "text-primary",
        state === "done" && "text-pass",
      )}
    >
      {state === "done" ? (
        <Check className="size-2.5" />
      ) : (
        <b className={cn("font-mono text-[8px]", state === "active" && "text-primary")}>{index}</b>
      )}
      {label}
    </span>
  );
}

function NoticeBanner({ notice, onDismiss }: { notice: Notice; onDismiss: () => void }) {
  const variant =
    notice.kind === "success"
      ? "success"
      : notice.kind === "error"
        ? "destructive"
        : notice.kind === "warning"
          ? "warning"
          : "default";
  const Icon =
    notice.kind === "success"
      ? CheckCircle2
      : notice.kind === "error" || notice.kind === "warning"
        ? AlertTriangle
        : Info;
  return (
    <Alert variant={variant} className="mt-3 flex items-start gap-2 pr-9">
      <Icon className="mt-0.5 shrink-0" />
      <AlertDescription>{notice.text}</AlertDescription>
      <button
        type="button"
        className="text-current/60 absolute right-3 top-2.5 rounded-sm p-1 hover:bg-black/5 hover:text-current"
        onClick={onDismiss}
        aria-label="关闭提示"
      >
        <X className="size-3.5" />
      </button>
    </Alert>
  );
}
