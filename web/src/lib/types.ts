export type RuleAction = "accept" | "reject" | "block" | "manual" | "pass";

export type ConditionNode = {
  field?: string;
  operator?: string;
  value?: unknown;
  all?: ConditionNode[];
  any?: ConditionNode[];
  not?: ConditionNode;
};

export type RuleNode = {
  id: string;
  parent_id: string | null;
  order: number;
  action: RuleAction;
  tag: string;
  condition: ConditionNode;
  expr: string | null;
  reason_code: string;
  owner: string;
  note: string;
};

export type DraftSummary = {
  id: string;
  name: string;
  version: string;
  revision: number;
  status: string;
  created_at: string;
  updated_at: string;
};

export type PolicyDraft = DraftSummary & {
  nodes: RuleNode[];
  min_sample: number;
};

export type FieldDef = {
  name: string;
  category: string;
  dtype: string;
  description: string;
  direction: string;
  is_pboc: boolean;
  is_risk_feature: boolean;
  time_semantics: string;
};

export type SampleProfile = {
  id: string;
  rows: number;
  bad: number;
  bad_rate: number;
  start_date: string;
  end_date: string;
  splits: Array<{ split: string; rows: number; bad_rate: number }>;
};

export type QualitySummary = {
  rows: number;
  distinct_customers: number;
  duplicate_customer_rows: number;
  unknown_target: number;
  bad: number;
  bad_rate: number;
  missing: {
    monthly_income: number;
    device_age_days: number;
    pboc_credit_score: number;
  };
  start_date: string;
  end_date: string;
  splits: Array<{ split: string; rows: number; bad_rate: number }>;
};

export type ValidationIssue = {
  code: string;
  severity: "error" | "warning";
  message: string;
  node_ids: string[];
};

export type ValidationResponse = {
  valid: boolean;
  issues: ValidationIssue[];
  warnings: ValidationIssue[];
  execution_plan: Array<{
    order: number;
    node_id: string;
    tag: string;
    action: string;
    parent_id: string | null;
    reason_code: string;
  }>;
};

export type BacktestSummary = {
  total: number;
  bad: number;
  good: number;
  bad_rate: number;
  approval_rate: number;
  reject_rate: number;
  manual_rate: number;
  block_rate: number;
  bad_capture: number;
  remaining_total: number;
  remaining_bad: number;
  remaining_bad_rate: number;
  risk_reduction: number;
  unknown?: number;
  raw_total?: number;
};

export type NodeMetric = {
  node_id: string;
  tag: string;
  action: string;
  order: number;
  parent_id: string | null;
  reason_code: string;
  scope_total: number;
  matched_total: number;
  matched_rate: number;
  bad: number;
  risk: number;
  lift: number;
  bad_capture: number;
  reliable: boolean;
};

export type ChartSeries = {
  decisions: Array<{ action: string; count: number; rate: number }>;
  nodes: NodeMetric[];
  cumulative: Array<{
    node_id: string;
    tag: string;
    cum_bad: number;
    cum_total: number;
    cum_bad_capture: number;
  }>;
  monthly: Array<{
    month: string;
    total: number;
    approval_rate: number;
    bad_rate: number;
  }>;
};

export type BacktestResult = {
  summary: BacktestSummary;
  node_metrics: NodeMetric[];
  tree: Record<string, unknown>;
  charts: ChartSeries;
  config: Record<string, unknown>;
  sample: Record<string, unknown>;
  decision_counts: Record<string, number>;
  policy?: { name: string; version: string; nodes: RuleNode[] };
  manifest?: {
    policy_hash: string;
    sample_sha256: string;
    draft_id: string;
    revision: number;
  };
};

export type BacktestRun = {
  id: string;
  draft_id: string;
  revision: number;
  sample_id: string;
  status: "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED" | "CANCELLED";
  progress: number;
  result: BacktestResult | null;
  error: string | null;
  created_at: string;
  completed_at: string | null;
};

export type AgentProposal = {
  id: string;
  status: string;
  operations: Array<Record<string, unknown>>;
  message: string;
  base_revision: number;
};

export type AgentResponse = {
  reply: string;
  proposal?: AgentProposal;
  requires_confirmation?: boolean;
  needs_clarification?: boolean;
  draft?: PolicyDraft;
  run?: BacktestRun;
  run_id?: string;
  report_url?: string;
};

export type AgentMessage = {
  role: "user" | "assistant";
  content: string;
  payload?: AgentResponse;
};

export type AgentSession = {
  id: string;
  title: string;
  draft_id: string;
  last_run_id: string | null;
  messages: Array<{
    id: string;
    role: "user" | "assistant";
    content: string;
    payload: AgentResponse;
    created_at: string;
  }>;
};
