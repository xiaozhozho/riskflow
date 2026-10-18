import { useCallback, useEffect, useMemo, useState } from "react";

import { api } from "@/lib/api";
import type {
  AgentMessage,
  AgentResponse,
  AgentSession,
  BacktestResult,
  BacktestRun,
  DraftSummary,
  FieldDef,
  PolicyDraft,
  QualitySummary,
  RuleNode,
  SampleProfile,
  ValidationResponse,
} from "@/lib/types";

export type Notice = {
  kind: "success" | "warning" | "error" | "info";
  text: string;
};

function sleep(ms: number) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

function newRuleNode(parentId: string | null, order: number): RuleNode {
  return {
    id: `n_${crypto.randomUUID().replaceAll("-", "").slice(0, 8)}`,
    parent_id: parentId,
    order,
    action: "reject",
    tag: "新规则",
    condition: {},
    expr: null,
    reason_code: "",
    owner: "策略分析师",
    note: "",
  };
}

export function useWorkbench() {
  const [profile, setProfile] = useState<SampleProfile | null>(null);
  const [quality, setQuality] = useState<QualitySummary | null>(null);
  const [fields, setFields] = useState<FieldDef[]>([]);
  const [drafts, setDrafts] = useState<DraftSummary[]>([]);
  const [draft, setDraft] = useState<PolicyDraft | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [validation, setValidation] = useState<ValidationResponse | null>(null);
  const [validatedRevision, setValidatedRevision] = useState<number | null>(null);
  const [run, setRun] = useState<BacktestRun | null>(null);
  const [split, setSplit] = useState("all");
  const [result, setResult] = useState<BacktestResult | null>(null);
  const [session, setSession] = useState<AgentSession | null>(null);
  const [messages, setMessages] = useState<AgentMessage[]>([]);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState<string | null>("bootstrap");

  const selectedNode = useMemo(
    () => draft?.nodes.find((node) => node.id === selectedId) ?? null,
    [draft, selectedId],
  );

  const updateDraftSummary = useCallback((next: PolicyDraft) => {
    setDrafts((current) => {
      const summary: DraftSummary = {
        id: next.id,
        name: next.name,
        version: next.version,
        revision: next.revision,
        status: next.status,
        created_at: next.created_at,
        updated_at: next.updated_at,
      };
      return current.map((item) => (item.id === summary.id ? summary : item));
    });
  }, []);

  const applyDraft = useCallback(
    (next: PolicyDraft, resetSelection = false) => {
      setDraft(next);
      updateDraftSummary(next);
      setSelectedId((current) => {
        const stillExists = next.nodes.some((node) => node.id === current);
        return resetSelection || !stillExists ? (next.nodes[0]?.id ?? null) : current;
      });
    },
    [updateDraftSummary],
  );

  const loadInitial = useCallback(async () => {
    setBusy("bootstrap");
    try {
      const [sampleResponse, fieldResponse, draftResponse] = await Promise.all([
        api.samples(),
        api.fields("risk_test_wide"),
        api.drafts(),
      ]);
      setProfile(sampleResponse.samples[0]?.profile ?? null);
      setFields(fieldResponse.fields);
      setQuality(fieldResponse.quality);
      setDrafts(draftResponse.drafts);
      if (draftResponse.drafts[0]) {
        const first = await api.getDraft(draftResponse.drafts[0].id);
        applyDraft(first, true);
      }
      setNotice(null);
    } catch (error) {
      setNotice({
        kind: "error",
        text: error instanceof Error ? error.message : "工作台初始化失败。",
      });
    } finally {
      setBusy(null);
    }
  }, [applyDraft]);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  const selectDraft = useCallback(
    async (draftId: string) => {
      setBusy("draft");
      try {
        const next = await api.getDraft(draftId);
        applyDraft(next, true);
        setSession(null);
        setMessages([]);
        setValidation(null);
        setValidatedRevision(null);
        setRun(null);
        setResult(null);
        setNotice(null);
      } catch (error) {
        setNotice({
          kind: "error",
          text: error instanceof Error ? error.message : "草稿加载失败。",
        });
      } finally {
        setBusy(null);
      }
    },
    [applyDraft],
  );

  const saveDraft = useCallback(
    async (nextDraft = draft) => {
      if (!nextDraft) return null;
      setBusy("save");
      try {
        const saved = await api.updateDraft(nextDraft);
        applyDraft(saved);
        setValidatedRevision(null);
        setNotice({
          kind: "success",
          text: `草稿已保存到 revision ${saved.revision}。`,
        });
        return saved;
      } catch (error) {
        setNotice({
          kind: "error",
          text: error instanceof Error ? error.message : "保存失败。",
        });
        return null;
      } finally {
        setBusy(null);
      }
    },
    [applyDraft, draft],
  );

  const validateDraft = useCallback(async () => {
    if (!draft) return null;
    setBusy("validate");
    try {
      const response = await api.validateDraft(draft.id);
      setValidation(response);
      setValidatedRevision(response.valid ? draft.revision : null);
      setNotice({
        kind: response.valid ? "success" : "error",
        text: response.valid
          ? `校验通过，共 ${response.execution_plan.length} 条执行规则。`
          : "校验未通过，请检查规则条件。",
      });
      return response;
    } catch (error) {
      setValidatedRevision(null);
      setNotice({
        kind: "error",
        text: error instanceof Error ? error.message : "校验失败。",
      });
      return null;
    } finally {
      setBusy(null);
    }
  }, [draft]);

  const applyNode = useCallback(
    async (node: RuleNode) => {
      if (!draft) return;
      const next = {
        ...draft,
        nodes: draft.nodes.map((item) => (item.id === node.id ? node : item)),
      };
      setDraft(next);
      await saveDraft(next);
    },
    [draft, saveDraft],
  );

  const addNode = useCallback(() => {
    if (!draft) return;
    const selected = draft.nodes.find((node) => node.id === selectedId);
    const parentId =
      selected && !["accept", "manual"].includes(selected.action) ? selected.id : null;
    const siblings = draft.nodes.filter((node) => (node.parent_id ?? null) === parentId);
    const maxOrder = Math.max(0, ...siblings.map((node) => Number(node.order || 0)));
    const node = newRuleNode(parentId, maxOrder + 10);
    setDraft({ ...draft, nodes: [...draft.nodes, node] });
    setSelectedId(node.id);
    setValidatedRevision(null);
    setNotice({ kind: "info", text: "已在本地新增规则，填写逻辑后保存草稿。" });
  }, [draft, selectedId]);

  const deleteNode = useCallback(async () => {
    if (!draft || !selectedId) return;
    const removed = draft.nodes.find((node) => node.id === selectedId);
    if (!removed) return;
    const nextNodes = draft.nodes
      .filter((node) => node.id !== selectedId)
      .map((node) =>
        node.parent_id === selectedId ? { ...node, parent_id: removed.parent_id } : node,
      );
    const next = { ...draft, nodes: nextNodes };
    setDraft(next);
    setSelectedId(nextNodes[0]?.id ?? null);
    await saveDraft(next);
  }, [draft, saveDraft, selectedId]);

  const moveNode = useCallback(
    async (nodeId: string, parentId: string | null) => {
      if (!draft || nodeId === parentId) return;
      const node = draft.nodes.find((item) => item.id === nodeId);
      if (!node) return;
      const siblings = draft.nodes.filter(
        (item) => item.id !== nodeId && (item.parent_id ?? null) === parentId,
      );
      const nextNode = {
        ...node,
        parent_id: parentId,
        order: Math.max(0, ...siblings.map((item) => Number(item.order || 0))) + 10,
      };
      const next = {
        ...draft,
        nodes: draft.nodes.map((item) => (item.id === nodeId ? nextNode : item)),
      };
      setDraft(next);
      await saveDraft(next);
    },
    [draft, saveDraft],
  );

  const makeRoot = useCallback(async () => {
    if (!selectedId) return;
    await moveNode(selectedId, null);
  }, [moveNode, selectedId]);

  const pollRun = useCallback(async (runId: string) => {
    for (let attempt = 0; attempt < 240; attempt += 1) {
      const current = await api.getRun(runId);
      setRun(current);
      if (current.status === "COMPLETED") {
        setResult(current.result);
        setNotice({ kind: "success", text: `回测完成，run ${current.id}。` });
        return current;
      }
      if (current.status === "FAILED") {
        setNotice({
          kind: "error",
          text: `回测失败：${current.error ?? "未知错误"}`,
        });
        return current;
      }
      await sleep(450);
    }
    setNotice({ kind: "warning", text: "回测仍在运行，可以稍后刷新结果。" });
    return null;
  }, []);

  const runBacktest = useCallback(async () => {
    if (!draft) return null;
    const saved = await saveDraft();
    if (!saved) return null;
    setBusy("run");
    setResult(null);
    try {
      const queued = await api.startBacktest({
        draft_id: saved.id,
        revision: saved.revision,
        sample_id: "risk_test_wide",
        split,
        manual_resolution: "separate",
      });
      setRun(queued);
      const finished = await pollRun(queued.id);
      if (finished?.status === "COMPLETED") {
        setValidatedRevision(saved.revision);
      }
      return finished;
    } catch (error) {
      setNotice({
        kind: "error",
        text: error instanceof Error ? error.message : "回测提交失败。",
      });
      return null;
    } finally {
      setBusy(null);
    }
  }, [draft, pollRun, saveDraft, split]);

  const refreshRun = useCallback(async () => {
    if (!run) return;
    setBusy("refresh");
    try {
      await pollRun(run.id);
    } finally {
      setBusy(null);
    }
  }, [pollRun, run]);

  const freezeDraft = useCallback(async () => {
    if (!draft) return;
    setBusy("freeze");
    try {
      const version = await api.freezeDraft(draft.id, draft.revision);
      const fresh = await api.getDraft(draft.id);
      applyDraft(fresh);
      setNotice({
        kind: "success",
        text: `已冻结 ${version.id}，策略哈希 ${version.spec_hash.slice(0, 12)}…。`,
      });
    } catch (error) {
      setNotice({
        kind: "error",
        text: error instanceof Error ? error.message : "冻结版本失败。",
      });
    } finally {
      setBusy(null);
    }
  }, [applyDraft, draft]);

  const approveRun = useCallback(
    async (reviewer: string, comment: string) => {
      if (!run) return;
      setBusy("approve");
      try {
        await api.approveRun(run.id, reviewer, comment);
        setNotice({ kind: "success", text: `已记录 ${reviewer} 的审批意见。` });
      } catch (error) {
        setNotice({
          kind: "error",
          text: error instanceof Error ? error.message : "审批记录失败。",
        });
      } finally {
        setBusy(null);
      }
    },
    [run],
  );

  const ensureSession = useCallback(async () => {
    if (session) return session;
    if (!draft) return null;
    const created = await api.createSession(draft.id);
    setSession(created);
    setMessages(
      created.messages.map((message) => ({
        role: message.role,
        content: message.content,
        payload: message.payload,
      })),
    );
    return created;
  }, [draft, session]);

  const sendAgentMessage = useCallback(
    async (content: string) => {
      if (!content.trim()) return;
      try {
        const active = await ensureSession();
        if (!active) return;
        setMessages((current) => [
          ...current,
          { role: "user", content: content.trim(), payload: undefined },
        ]);
        setBusy("agent");
        const response = await api.sendMessage(active.id, content.trim());
        setMessages((current) => [
          ...current,
          {
            role: "assistant",
            content: response.reply,
            payload: response,
          },
        ]);
        if (response.draft) applyDraft(response.draft);
        if (response.run) {
          setRun(response.run);
          await pollRun(response.run.id);
        }
      } catch (error) {
        setNotice({
          kind: "error",
          text: error instanceof Error ? error.message : "Agent 指令执行失败。",
        });
      } finally {
        setBusy(null);
      }
    },
    [applyDraft, ensureSession, pollRun],
  );

  const applyProposal = useCallback(
    async (proposalId: string, runAfter: boolean) => {
      setBusy("agent");
      try {
        const response = await api.applyProposal(proposalId, runAfter);
        applyDraft(response.draft);
        setMessages((current) => [
          ...current,
          {
            role: "assistant",
            content: runAfter ? "提案已应用，回测已提交。" : "提案已应用到草稿，请检查后运行回测。",
            payload: response.run ? ({ run: response.run, reply: "" } as AgentResponse) : undefined,
          },
        ]);
        if (response.run) {
          setRun(response.run);
          await pollRun(response.run.id);
        }
      } catch (error) {
        setNotice({
          kind: "error",
          text: error instanceof Error ? error.message : "应用提案失败。",
        });
      } finally {
        setBusy(null);
      }
    },
    [applyDraft, pollRun],
  );

  const createNewDraft = useCallback(async () => {
    setBusy("draft");
    try {
      const created = await api.createDraft({
        name: "新策略草稿",
        version: "0.1.0",
        nodes: [],
      });
      setDrafts((current) => [created, ...current]);
      applyDraft(created, true);
      setSession(null);
      setMessages([]);
      setNotice({ kind: "success", text: "已创建新策略草稿。" });
    } catch (error) {
      setNotice({
        kind: "error",
        text: error instanceof Error ? error.message : "新建草稿失败。",
      });
    } finally {
      setBusy(null);
    }
  }, [applyDraft]);

  const runStep =
    run?.status === "COMPLETED"
      ? "done"
      : run && ["QUEUED", "RUNNING"].includes(run.status)
        ? "active"
        : "idle";

  return {
    profile,
    quality,
    fields,
    drafts,
    draft,
    selectedId,
    selectedNode,
    validation,
    validatedRevision,
    run,
    split,
    result,
    session,
    messages,
    notice,
    busy,
    runStep,
    selectDraft,
    selectNode: setSelectedId,
    setSplit,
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
  };
}
