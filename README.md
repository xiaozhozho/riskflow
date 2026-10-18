# riskflow

riskflow backtests credit-risk strategy rules as a tree and summarizes rule-level and portfolio-level risk impact.

## RiskFlow Strategy Operations Platform

The repository contains a multi-user local strategy operations platform:

- log in with administrator or business accounts;
- maintain a reusable rule library and insert rule copies into policies;
- save immutable strategy versions, manage the strategy library, and share;
- manage SQLite, CSV, Pickle, and Excel wide-table datasets;
- edit a versioned policy draft in a browser tree;
- add, move, delete, and reorder explicit rule nodes;
- switch to a full-screen React Flow canvas for drag-and-drop tree construction,
  keep the card tree in sync, and drag reusable rules from the rule library;
- validate fields, actions, execution order, and terminal-node constraints;
- run an asynchronous deterministic backtest against the generated 50,000-row
  SQLite sample;
- review portfolio metrics, node contribution, decision distribution, and
  monthly stability;
- ask the local policy agent to propose a rule from natural language;
- explicitly apply the proposal before running a backtest;
- freeze a draft revision and download a printable HTML report.
- submit immutable strategy versions for independent review, with reviewer
  permission and creator self-approval protection;
- confirm dataset label contracts, map source columns, mask sensitive preview
  fields, and block backtests until the contract is confirmed;
- inspect confidence intervals, sample sufficiency, segment analysis, PSI,
  manual-review sensitivity, economic impact, and version diffs;
- archive immutable report snapshots, export Excel, discuss report comments,
  and configure recurring report schedules;
- scope shared datasets, rules, strategies, and reports to organization teams,
  with explicit sensitive-field access.

The browser frontend is a Next.js 16 + React + TypeScript application using
Tailwind CSS, Radix/shadcn components, and the Studio Admin visual language.
The backend is a FastAPI modular monolith with SQLite application metadata and
local file storage.

### Accounts and permissions

- `admin`: manage all users, rules, strategies, datasets, and backtests.
- `business`: manage own resources and read/reuse shared resources.
- Existing legacy drafts and runs are assigned to the bootstrap administrator.
- The first login requires a password change.

If `RISKFLOW_ADMIN_PASSWORD` is not configured and no active administrator
exists, a random password is written to `data/bootstrap_admin.txt` with mode
`0600`.

### Quick Start

Generate the synthetic sample once:

```bash
conda run -n risk python scripts/generate_test_wide_table.py \
    --rows 50000 --seed 20261018 --force
```

Start the local workbench:

```bash
conda run -n risk uvicorn riskflow.interfaces.api.main:app \
    --host 127.0.0.1 --port 8000

cd /Users/xiaoyuyu/Documents/work/dev/cash-analysis-agent/my-app
npm run dev
```

Open `http://localhost:3000`.

The application database is `data/riskflow_app.db`. Uploaded datasets live
under `data/uploads/{dataset_id}/` with original files and normalized SQLite
copies. Migration backups live under `data/backups/`.

See `docs/risk-platform-operations.md` for bootstrap, backup, and recovery
instructions.

### Code formatting

Python uses Black + Ruff; both frontends use Prettier + Tailwind class sorting.
See `docs/code-style.md` for naming, directory, and formatting rules.

```bash
./scripts/format_code.sh write
./scripts/format_code.sh check
```

### Local CLI

```bash
conda run -n risk python scripts/run_cli.py validate
conda run -n risk python scripts/run_cli.py backtest --split oot \
    --report /tmp/riskflow_oot_report.html
```

### Agent Workflow

Example instruction:

```text
新增规则：人行征信评分低于 420 且 3 个月查询次数大于 3，拒绝
```

The agent returns a `PolicyProposal` with an `add_node` operation. It does not
mutate the draft until the user clicks “应用提案” or calls the apply endpoint.
The proposal is validated against the sample field dictionary before commit.
The local parser is deterministic and intentionally falls back to a clarification
when it cannot identify a field, operator, or value. An internal LLM adapter can
emit the same proposal contract without bypassing these checks.

To use an internal OpenAI-compatible model gateway, configure
`RISKFLOW_LLM_BASE_URL`, `RISKFLOW_LLM_API_KEY`, and `RISKFLOW_LLM_MODEL` in the
environment. If they are absent, the deterministic parser remains active and no
external model call is made.

### Policy Canvas

Open `策略编辑 → 画布编辑` to construct the same policy draft in a full-screen
React Flow canvas. The card tree remains available and both views share the
existing flat `nodes + parent_id + order` contract.

- Drag a node onto another node to make it a child.
- Drag from a node's bottom connection handle to another node's top handle to
  create the same parent-child relationship explicitly.
- Hold `Shift` while dropping onto a sibling to reorder the same level.
- Drop on empty canvas space to make the node a root rule.
- Drag a rule from the rule-library panel onto a node or the canvas.
- Add a classification rule from the canvas or card sidebar; define ordered
  numeric ranges such as `age < 18`, `18 <= age < 50`, and `age >= 50`, and the
  system creates one `branch` node per range.
- Same-scope rules are persisted as an explicit residual chain using `next_id`.
  The first rule receives the incoming sample, while every later rule receives
  only the samples that did not match its predecessor.
- `保存画布` updates the draft revision and immediately synchronizes the card tree.
- `保存并校验` additionally runs the existing field and expression validation.

Policy nodes use one unified type field: `accept`, `block`, `manual`, or `branch`.
`accept` and `manual` are leaf nodes; `block` and `branch` may own child nodes.
Node positions are local UI state, and canvas coordinates are never written into
the policy version or policy hash.

Tree backtests use sequential residual scopes: a BLOCK node consumes its
matched rows, executes its child subtree on the remaining rows, and returns the
child subtree's residual rows to the next sibling. ACCEPT and MANUAL record a
terminal decision for matched rows.

Branch nodes behave like ACCEPT for scope consumption, while remaining
non-terminal: each matching cohort enters that branch's isolated child subtree,
and unmatched rows continue through `next_id`. A branch condition can be omitted
for an unconditional fallback branch. The canvas renders the `next_id` residual
flow as a vertical funnel and branch subtrees as separate matched-cohort lanes.

### API Surface

```text
GET  /api/v1/health
GET  /api/v1/monitoring/summary
POST /api/v1/auth/login
POST /api/v1/auth/logout
GET  /api/v1/auth/me
POST /api/v1/auth/change-password
GET  /api/v1/users
POST /api/v1/users
PATCH /api/v1/users/{user_id}
POST /api/v1/users/{user_id}/reset-password
DELETE /api/v1/users/{user_id}
GET  /api/v1/teams
POST /api/v1/teams
POST /api/v1/teams/{team_id}/members
GET  /api/v1/rules
POST /api/v1/rules
GET  /api/v1/strategies
POST /api/v1/strategies
POST /api/v1/strategies/{strategy_id}/versions
POST /api/v1/strategies/{strategy_id}/backtests
GET  /api/v1/strategies/{strategy_id}/runs
POST /api/v1/strategies/{strategy_id}/compare
POST /api/v1/strategies/{strategy_id}/versions/{version_id}/submit-review
POST /api/v1/strategies/{strategy_id}/versions/{version_id}/approve
GET  /api/v1/approvals/inbox
POST /api/v1/strategies/{strategy_id}/versions/{version_id}/analytics
GET  /api/v1/datasets
POST /api/v1/datasets
GET  /api/v1/datasets/{dataset_id}/preview
GET  /api/v1/datasets/{dataset_id}/fields
GET  /api/v1/datasets/{dataset_id}/quality
POST /api/v1/rules/{rule_id}/impact
GET  /api/v1/samples
GET  /api/v1/samples/{sample_id}/fields
GET  /api/v1/policy-drafts
POST /api/v1/policy-drafts
PUT  /api/v1/policy-drafts/{draft_id}
POST /api/v1/policy-drafts/{draft_id}/validate
POST /api/v1/policy-drafts/{draft_id}/freeze
GET  /api/v1/policy-drafts/{draft_id}/versions
POST /api/v1/backtests
GET  /api/v1/backtests/{run_id}
GET  /api/v1/backtests/{run_id}/tree
GET  /api/v1/backtests/{run_id}/metrics
GET  /api/v1/backtests/{run_id}/report
POST /api/v1/backtests/{run_id}/approve
GET  /api/v1/reports
POST /api/v1/reports
GET  /api/v1/reports/{report_id}/html
GET  /api/v1/reports/{report_id}/excel
POST /api/v1/reports/{report_id}/comments
POST /api/v1/reports/schedules
POST /api/v1/agent/sessions
POST /api/v1/agent/sessions/{session_id}/messages
POST /api/v1/agent/proposals/{proposal_id}/apply
```

### New Module Boundaries

- `riskflow/domain/`: immutable policy, sample, backtest, and governance objects.
- `riskflow/engine/`: explicit policy compiler, decision evaluator, metrics, and tree
  read model.
- `riskflow/application/`: sample access, application persistence, backtest
  orchestration, reports, and agent session service.
- `riskflow/agent/`: natural-language intent parsing and proposal orchestration.
- `riskflow/worker/`: local asynchronous backtest runner.
- `riskflow/interfaces/`: FastAPI, CLI, and local application entry points.
- `my-app/` (configured external path): Next.js 16 operations frontend.
- `riskflow/security/`: password and session primitives.
- `riskflow/adapters/data/loaders.py`: uniform four-format dataset loaders.
- `riskflow/application/dataset_registry.py`: backtest dataset resolution.

The existing `riskflow/core/`, `riskflow/viz/`, and Notebook entry points remain available for
backward compatibility.

### Verification

```bash
conda run -n risk python -m pytest -q
cd /Users/xiaoyuyu/Documents/work/dev/cash-analysis-agent/my-app
npm run lint
npm run build
RISKFLOW_E2E_PASSWORD='<current-admin-password>' npm run test:e2e
```

The Playwright smoke test expects an active account that has already completed
the first-login password change.

## Business Value

riskflow helps credit strategy teams evaluate interception, lift, and risk segmentation before production rollout.

The project is especially useful for:

- Credit policy backtesting on historical application or behavior data.
- Comparing block, accept, manual-review, and classification branches in a single strategy flow.
- Identifying high-lift rules and cumulative bad-capture contribution.
- Producing visual strategy-tree and line-chart outputs for policy review meetings.
  Tree legend: node badges read `[id #order·扣减/切片]` in execution order; solid edges are
  subtract links (REJECT/BLOCK, mutually exclusive), dashed edges are terminal slices
  (ACCEPT/MANUAL); a fork in the picture is not mutual exclusion by itself.
- Supporting iteration before strategy deployment in loan origination, credit card, consumer finance, or anti-fraud decisioning scenarios.

## JupyterLab 离线交互

内网无 CDN 也可画图：echarts 5.5.1 已 vendor 在 `riskflow/viz/assets/`，`riskflow/viz/notebook.py`
把期权 JSON 与主库拼成独立 HTML，经 iframe 内联展示，零外部请求。

```python
from riskflow.viz.notebook import show, StrategyExplorer, NotebookChart

show(strategy.etree)                        # 总览（高度自适应）
show(strategy.etree_focus(12))              # 聚焦子树
StrategyExplorer(strategy).show()           # 搜索 + 深度/布局/宽度联动 + 明细
NotebookChart(strategy.etree, height=800).save("review/tree.html")  # 单文件发会
```

100+ 节点默认策略：首屏折叠 3 层（`initial_depth`）、宽层保留 15 个孩子
（`max_children`，其余进聚合叶）、径向布局看全貌。`StrategyExplorer` 需
`pip install ipywidgets`；缺失时仅该功能报安装指引，主流程不受影响。

## Project Structure

- `riskflow/core/metadata.py`: Validates sample keys, normalizes time ordering, merges features point-in-time, records lineage, splits train/valid/oot.
- `riskflow/core/rule.py`: Defines rule nodes (typed `RuleType`), threshold scanning, rule execution, node statistics, and decision-tree assisted rule discovery.
- `riskflow/core/strategy.py`: Builds the tree strategy, executes nodes, validates topology (incl. sibling
  intercept overlap warnings), exposes `execution_plan()`, aggregates results, diffs versions, and
  exports visual/table summaries (`tree_data()` supports focus/max_children for deep trees).
- `riskflow/core/result.py`: Typed `NodeMetrics`/`PortfolioSummary`, strategy-level, root-sample, rule-node (incl. block) and decisions-based portfolio metrics.
- `riskflow/core/bad_definition.py`: Configurable DPD/MOB bad definitions with exclusions.
- `riskflow/core/splits.py`: Time-based train/valid/oot splitting for out-of-time validation.
- `riskflow/core/univariate.py`: Quantile binning, WOE/IV, KS, PSI single-variable analysis.
- `riskflow/core/model_metrics.py`: KS/AUC/Gini/PR-AUC/Brier and calibration tables.
- `riskflow/core/segments.py`: Risk breakdowns by segment dimensions.
- `riskflow/core/compare.py`: Champion-challenger swap matrix and portfolio deltas.
- `riskflow/core/profit.py`: Cutoff scan with approval/bad-rate/profit tradeoff.
- `riskflow/core/registry.py`: File-backed run registry (CSV + JSON) keyed by run id.
- `riskflow/core/metrics.py` / `riskflow/core/groups.py`: Shared pure portfolio math (Wilson intervals, decisions attribution).
- `riskflow/enums.py`: `RuleType` / `ResultKind` / `SplitKind` with string coercion helpers.
- `riskflow/viz/charts.py`: Wraps pyecharts components for line, bar, table, map, funnel, and tree visualizations.
- `riskflow/io/database.py`: Provides MySQL and PostgreSQL helpers for SQL reads, writes, and ORM table creation.
- `riskflow/utils/`: Shared logging, timing, formatting, merge, and color helpers.

## Environment

The intended interpreter is the Anaconda environment named `risk`:

```bash
conda run -n risk python -m compileall .
```

Install development tools when needed:

```bash
conda run -n risk python -m pip install -e ".[dev]"
```

## Optimization Suggestions

- Replace dynamic `eval` dispatch in `RuleResult.init()` with an explicit method map for safer and easier-to-test result generation.
- Add unit tests for rule execution semantics, especially reject-node subtraction, accept/manual leaf aggregation, empty-node statistics, and metadata merge behavior.
- Add fixture data and example notebooks/scripts so analysts can validate a complete backtest quickly.
- Avoid hard-coded default credentials in `riskflow/config.py`; keep sample values in `.env.example` and require real credentials through environment variables.
- Add typed return values and validation for public APIs such as `Strategy.create_node()`, `Rule.run()`, and database methods.
- Split visualization generation from metric calculation so batch backtests can run without pyecharts/notebook dependencies.
