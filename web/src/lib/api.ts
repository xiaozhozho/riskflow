import type {
  AgentResponse,
  AgentSession,
  BacktestRun,
  DraftSummary,
  FieldDef,
  PolicyDraft,
  QualitySummary,
  SampleProfile,
  ValidationResponse,
} from "@/lib/types";

type SampleResponse = {
  samples: Array<{
    id: string;
    name: string;
    path: string;
    profile: SampleProfile;
  }>;
};

type FieldsResponse = {
  sample_id: string;
  fields: FieldDef[];
  profile: SampleProfile;
  quality: QualitySummary;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    let detail = await response.text();
    try {
      const parsed = JSON.parse(detail) as { detail?: string };
      detail = parsed.detail ?? detail;
    } catch {
      // Keep plain-text error responses readable.
    }
    throw new Error(`${response.status}: ${detail}`);
  }
  return (await response.json()) as T;
}

export const api = {
  samples: () => request<SampleResponse>("/api/v1/samples"),

  fields: (sampleId: string) => request<FieldsResponse>(`/api/v1/samples/${sampleId}/fields`),

  drafts: () => request<{ drafts: DraftSummary[] }>("/api/v1/policy-drafts"),

  getDraft: (draftId: string) => request<PolicyDraft>(`/api/v1/policy-drafts/${draftId}`),

  createDraft: (payload: { name: string; version: string; nodes: [] }) =>
    request<PolicyDraft>("/api/v1/policy-drafts", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateDraft: (draft: PolicyDraft) =>
    request<PolicyDraft>(`/api/v1/policy-drafts/${draft.id}`, {
      method: "PUT",
      body: JSON.stringify({
        revision: draft.revision,
        name: draft.name,
        version: draft.version,
        min_sample: draft.min_sample,
        nodes: draft.nodes,
      }),
    }),

  validateDraft: (draftId: string) =>
    request<ValidationResponse>(`/api/v1/policy-drafts/${draftId}/validate`, {
      method: "POST",
    }),

  freezeDraft: (draftId: string, revision: number) =>
    request<{ id: string; revision: number; spec_hash: string }>(
      `/api/v1/policy-drafts/${draftId}/freeze`,
      {
        method: "POST",
        body: JSON.stringify({ revision }),
      },
    ),

  startBacktest: (payload: {
    draft_id: string;
    revision: number;
    sample_id: string;
    split: string;
    manual_resolution?: string;
  }) =>
    request<BacktestRun>("/api/v1/backtests", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getRun: (runId: string) => request<BacktestRun>(`/api/v1/backtests/${runId}`),

  approveRun: (runId: string, reviewer: string, comment: string) =>
    request<{ id: string; decision: string }>(`/api/v1/backtests/${runId}/approve`, {
      method: "POST",
      body: JSON.stringify({ reviewer, decision: "approved", comment }),
    }),

  createSession: (draftId: string) =>
    request<AgentSession>("/api/v1/agent/sessions", {
      method: "POST",
      body: JSON.stringify({ draft_id: draftId }),
    }),

  sendMessage: (sessionId: string, content: string) =>
    request<AgentResponse>(`/api/v1/agent/sessions/${sessionId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content }),
    }),

  applyProposal: (proposalId: string, runAfter: boolean) =>
    request<{ proposal: unknown; draft: PolicyDraft; run: BacktestRun | null }>(
      `/api/v1/agent/proposals/${proposalId}/apply`,
      {
        method: "POST",
        body: JSON.stringify({ run_after: runAfter }),
      },
    ),
};

export function reportUrl(runId: string) {
  return `/api/v1/backtests/${runId}/report`;
}
