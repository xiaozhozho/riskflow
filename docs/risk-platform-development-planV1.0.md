# RiskFlow 规则库、策略管理、用户权限与数据管理开发方案 V1.0

> **文档名**：RiskFlow 规则库、策略管理、用户权限与数据管理开发方案
> **版本号**：V1.0
> **日期**：2026-10-18
> **变更摘要**：基于模块化单体方案 A，新增用户认证与 RBAC、规则库、策略版本管理、四类数据源管理及对应前端模块。
> **完整记录**：见 `docs/版本变动.md`

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development`
> or `superpowers:executing-plans` to implement this plan task by task.
> Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在现有 RiskFlow 回测引擎上增加多用户认证、规则库、策略版本库、回测结果归档和四类宽表数据源管理，并交付可登录、可授权、可审计的前后端闭环。

**Architecture:** 继续采用 FastAPI 模块化单体与 SQLite 元数据库。现有回测引擎保持不变，通过 `DatasetRegistry` 接入动态数据源；策略草稿、策略版本、回测 run、审批和 Agent 会话统一归属用户，并通过所有者/共享/管理员三级权限控制。

**Tech Stack:** Python 3.10+、FastAPI、Pydantic 2、SQLite、pandas、openpyxl、Next.js 16、React 19、TypeScript、Tailwind CSS 4、Radix/shadcn、pytest。

**Spec:** 本文件第 2-10 节即为设计规格；第 14-16 节为实施计划与验收标准。

## 0. 执行约束

- 继续使用名为 `risk` 的 Conda 环境。
- 所有 SQL 使用参数绑定，禁止拼接用户输入。
- 禁止在日志、异常、审计详情中记录密码、会话 token、客户级敏感数据或文件内容。
- 不自动执行 `git commit`、`git push`、部署或生产数据迁移；每个任务中的“提交检查点”只在用户明确授权后执行。
- `pickle` 与 CSV、Excel、SQLite 使用相同的上传、权限、预览、共享、启用和删除流程。
- 所有格式统一进入独立解析子进程，并设置文件大小、解析超时、内存和环境变量限制。
- `data/uploads/` 和 `data/bootstrap_admin.txt` 必须加入 `.gitignore`，不得进入版本库。
- 管理员拥有最高权限；业务用户只可编辑自己的资源，可查看和复用共享资源。
- 共享语义为“所有启用的已登录业务用户可见”；共享资源的修改、删除、再共享仍仅限所有者或管理员。
- 数据删除、用户删除、规则/策略删除采用软删除；历史 run、审批和审计记录保留。
- 方案以当前本地单机部署为基线；未来可替换 SQLite 仓储与本地文件存储，不改 API 合同。

## 1. 现状与改造边界

### 1.1 已有能力

- `policy_drafts`：可变策略草稿，支持 revision 乐观锁。
- `policy_versions`：草稿冻结快照。
- `backtest_runs`：回测状态、配置和完整结果 JSON。
- `approvals`：回测审批记录。
- `agent_sessions` / `agent_messages` / `policy_proposals`：Agent 对话与提案。
- `SampleService`：固定读取 `data/risk_test_wide.db` 的 `risk_wide_table`。
- Next 工作台：总览、策略编辑、回测结果、数据资产、Agent 五个视图。

### 1.2 本次新增

- 用户、会话、角色、账户生命周期和首次登录改密。
- 可复用规则库及“插入到策略草稿”能力。
- 策略记录、不可变策略版本、策略库发布/取消发布、共享。
- 策略版本与数据集、回测 run、回测结果的关联和检索。
- 数据管理：SQLite、CSV、Pickle、Excel 上传、解析、预览、质量分析和共享。
- 所有既有业务 API 的登录鉴权和数据级权限控制。

### 1.3 非目标

- 不实现跨行多租户、组织树、SSO、LDAP、MFA。
- 不实现分布式任务队列；回测继续使用当前本地 worker。
- 不实现细粒度字段级权限。
- 不实现共享资源的协同编辑；共享为只读复用。
- 不提供生产级对象存储、KMS、容器沙箱；保留替换边界。

## 2. 目标架构

```mermaid
flowchart LR
  UI["Next.js 运营台"] --> API["FastAPI API"]
  API --> AUTH["认证与用户模块"]
  API --> RULE["规则库模块"]
  API --> STRAT["策略管理模块"]
  API --> DATA["数据管理模块"]
  API --> DRAFT["策略草稿模块"]
  API --> AGENT["Agent 模块"]
  STRAT --> BT["现有回测服务"]
  DRAFT --> BT
  BT --> REG["DatasetRegistry"]
  REG --> SQLITE["SQLite/CSV/Pickle/Excel 上传文件"]
  AUTH --> APP_DB[("riskflow_app.db")]
  RULE --> APP_DB
  STRAT --> APP_DB
  DATA --> APP_DB
  DRAFT --> APP_DB
  AGENT --> APP_DB
  DATA --> FILES["data/uploads/{dataset_id}/"]
```

### 2.1 后端模块边界

| 模块 | 职责 | 不负责 |
|---|---|---|
| 认证与用户 | 登录、退出、会话、密码、角色、账户启停删改 | 业务资源授权判断 |
| 规则库 | 原子规则 CRUD、共享、复制到草稿 | 策略版本和回测 |
| 策略管理 | 策略元数据、不可变版本、策略库状态、共享 | 规则执行和指标计算 |
| 数据管理 | 文件接收、解析、标准化、质量画像、共享 | 策略执行 |
| 回测服务 | run 生命周期、结果计算和归档 | 用户登录和数据文件解析 |
| 权限层 | 资源可见/可编辑判断、角色守卫 | 具体资源业务逻辑 |

### 2.2 推荐目录

```text
riskflow/
  security/
    __init__.py
    passwords.py
    sessions.py
  domain/
    identity.py
    rule_library.py
    strategy_library.py
    dataset.py
  application/
    auth_service.py
    user_service.py
    rule_service.py
    strategy_service.py
    dataset_service.py
    access_policy.py
    backtest_service.py        # 改造
  adapters/
    persistence/
      migrations.py
      identity_store.py
      rule_store.py
      strategy_store.py
      dataset_store.py
      audit_store.py
      sqlite_store.py          # 保留现有草稿/run/Agent 存储
    data/
      loaders.py
      ingest_worker.py
      dataset_reader.py
      sqlite_sample.py
  interfaces/
    api/
      main.py                  # 仅负责组装
      context.py
      dependencies.py
      schemas/
        auth.py
        users.py
        rules.py
        strategies.py
        datasets.py
      routes/
        auth.py
        users.py
        rules.py
        strategies.py
        datasets.py
        policy_drafts.py
        backtests.py
        agent.py
```

## 3. 权限模型

### 3.1 角色

- `admin`：全量查看、创建、修改、删除、重置密码、停用用户、管理所有资源。
- `business`：管理自己的资源；查看和复用共享资源；无用户管理权限。

### 3.2 资源判定

| 操作 | 所有者 | 共享接收者 | 管理员 |
|---|---:|---:|---:|
| 查看私有资源 | 是 | 否 | 是 |
| 查看共享资源 | 是 | 是 | 是 |
| 修改/删除资源 | 是 | 否 | 是 |
| 设置共享状态 | 是 | 否 | 是 |
| 从规则库插入规则 | 是 | 是 | 是 |
| 使用共享策略版本发起自己的回测 | 是 | 是 | 是 |
| 使用共享数据集发起回测 | 是 | 是 | 是 |
| 管理用户账户 | 否 | 否 | 是 |

### 3.3 安全约束

- 管理员不能删除或停用自己。
- 系统始终至少保留一个启用状态的管理员。
- 停用、删除用户时立即撤销其所有会话。
- 共享资源被关闭共享后，新的越权请求立即返回 403；已生成的回测结果不受影响。
- 所有列表查询必须带 `owner_user_id = 当前用户 OR visibility = 'shared' OR 当前用户是管理员` 条件。

## 4. 数据模型

### 4.1 用户与会话

```sql
CREATE TABLE users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'business')),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'disabled')),
    must_change_password INTEGER NOT NULL DEFAULT 1,
    last_login_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE TABLE user_sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    token_hash TEXT NOT NULL UNIQUE,
    user_agent TEXT NOT NULL DEFAULT '',
    ip_address TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT
);
```

密码使用标准库 `hashlib.scrypt`，存储格式：

```text
scrypt$16384$8$1$<base64-salt>$<base64-digest>
```

### 4.2 规则库

```sql
CREATE TABLE rule_library (
    id TEXT PRIMARY KEY,
    owner_user_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '通用',
    action TEXT NOT NULL
        CHECK (action IN ('accept', 'reject', 'block', 'manual', 'pass')),
    condition_json TEXT NOT NULL,
    expr TEXT,
    reason_code TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    visibility TEXT NOT NULL DEFAULT 'private'
        CHECK (visibility IN ('private', 'shared')),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'archived')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
```

### 4.3 策略与版本

```sql
CREATE TABLE strategies (
    id TEXT PRIMARY KEY,
    owner_user_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    in_library INTEGER NOT NULL DEFAULT 0,
    visibility TEXT NOT NULL DEFAULT 'private'
        CHECK (visibility IN ('private', 'shared')),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'retired')),
    current_version_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE TABLE strategy_versions (
    id TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL REFERENCES strategies(id),
    version TEXT NOT NULL,
    revision INTEGER NOT NULL,
    spec_json TEXT NOT NULL,
    spec_hash TEXT NOT NULL,
    source_draft_id TEXT NOT NULL,
    source_revision INTEGER NOT NULL,
    created_by_user_id TEXT NOT NULL REFERENCES users(id),
    created_by_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(strategy_id, version)
);
```

### 4.4 数据集

```sql
CREATE TABLE datasets (
    id TEXT PRIMARY KEY,
    owner_user_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    format TEXT NOT NULL
        CHECK (format IN ('sqlite', 'csv', 'pickle', 'excel')),
    original_filename TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    normalized_path TEXT NOT NULL,
    normalized_table TEXT NOT NULL DEFAULT 'dataset_data',
    source_name TEXT NOT NULL DEFAULT '',
    available_sources_json TEXT NOT NULL DEFAULT '[]',
    checksum_sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    row_count INTEGER NOT NULL DEFAULT 0,
    column_count INTEGER NOT NULL DEFAULT 0,
    target_column TEXT NOT NULL DEFAULT 'Y',
    key_column TEXT NOT NULL DEFAULT 'customer_id',
    split_column TEXT NOT NULL DEFAULT 'sample_split',
    schema_json TEXT NOT NULL DEFAULT '[]',
    profile_json TEXT NOT NULL DEFAULT '{}',
    quality_json TEXT NOT NULL DEFAULT '{}',
    visibility TEXT NOT NULL DEFAULT 'private'
        CHECK (visibility IN ('private', 'shared')),
    status TEXT NOT NULL DEFAULT 'processing'
        CHECK (status IN ('processing', 'ready', 'error', 'deleted')),
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
```

### 4.5 审计与现有表扩展

```sql
CREATE TABLE audit_logs (
    id TEXT PRIMARY KEY,
    actor_user_id TEXT,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    ip_address TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

ALTER TABLE policy_drafts ADD COLUMN owner_user_id TEXT;
ALTER TABLE agent_sessions ADD COLUMN owner_user_id TEXT;
ALTER TABLE agent_sessions ADD COLUMN dataset_id TEXT;
ALTER TABLE backtest_runs ADD COLUMN owner_user_id TEXT;
ALTER TABLE backtest_runs ADD COLUMN strategy_version_id TEXT;
ALTER TABLE backtest_runs ADD COLUMN dataset_id TEXT;
ALTER TABLE backtest_runs ADD COLUMN triggered_by_name TEXT;
```

需要新增的索引：

```sql
CREATE INDEX idx_users_status ON users(status, deleted_at);
CREATE INDEX idx_sessions_user ON user_sessions(user_id, revoked_at);
CREATE INDEX idx_rules_owner_visibility ON rule_library(owner_user_id, visibility);
CREATE INDEX idx_strategies_owner_library ON strategies(owner_user_id, in_library);
CREATE INDEX idx_strategy_versions_strategy ON strategy_versions(strategy_id, created_at);
CREATE INDEX idx_datasets_owner_visibility ON datasets(owner_user_id, visibility);
CREATE INDEX idx_runs_strategy_version ON backtest_runs(strategy_version_id, completed_at);
CREATE INDEX idx_runs_dataset ON backtest_runs(dataset_id, completed_at);
```

## 5. 数据管理设计

### 5.1 统一文件合同

- 允许格式：`.sqlite`、`.db`、`.csv`、`.pickle`、`.pkl`、`.xlsx`、`.xls`。
- 默认最大文件：512 MB，可通过 `RISKFLOW_MAX_UPLOAD_MB` 调整。
- 文件写入 `data/uploads/{dataset_id}/source.<ext>`，文件名由系统生成。
- 使用临时文件写入，计算 SHA256 后原子重命名。
- 原始文件保留用于审计；回测读取统一生成的 `normalized.sqlite`，避免重复执行原格式解析。

### 5.2 格式适配

| 格式 | 解析方式 | 可选来源 |
|---|---|---|
| SQLite | `sqlite3` 枚举表，`pd.read_sql_query` | 表名 |
| CSV | `pd.read_csv(low_memory=False)` | 无 |
| Pickle | `pd.read_pickle` | 无 |
| Excel | `pd.ExcelFile.sheet_names` + `pd.read_excel` | Sheet 名 |

所有格式都走同一 `IngestWorker`：

1. 校验扩展名和文件大小。
2. 在子进程中解析原始文件。
3. 校验目标列 `Y`。
4. 标准化列名和辅助列。
5. 写入 `normalized.sqlite` 的 `dataset_data` 表。
6. 生成字段字典、样本画像和质量摘要。
7. 原子写回结果 JSON。

子进程限制：

- 使用 `multiprocessing.get_context("spawn")`。
- 超时默认 120 秒，可通过 `RISKFLOW_INGEST_TIMEOUT_SECONDS` 配置。
- 使用 `resource.setrlimit` 限制 CPU、地址空间、文件大小和输出文件大小；不支持的平台跳过对应限制。
- 子进程环境变量使用最小白名单，不传入应用密钥。

### 5.3 标准化规则

- 目标列：必须存在 `Y`；否则数据集状态为 `error`。
- 主键列：缺失 `customer_id` 时生成 `customer_id = row_000001...`。
- 切分列：缺失 `sample_split` 时按 `application_date` 排序生成 `train/valid/oot` 70%/15%/15%；无日期时按稳定行号切分。
- 月份列：有 `application_date` 且无 `vintage_month` 时生成 `YYYY-MM`。
- 字段字典：除 `Y`、`customer_id`、`application_date`、`sample_split`、`vintage_month` 外，其余列默认 `is_risk_feature=true`、`direction=neutral`、`category=uploaded`、`time_semantics=application_time`。
- 数据质量至少返回：行数、去重客户数、重复客户行、未知标签数、坏样本数、坏率、起止日期、三类关键缺失计数。

### 5.4 删除与共享

- 删除数据集只更新 `status='deleted'`、`deleted_at`，保留文件和 run 关联。
- 已存在 run 仍可读取结果和报告。
- 共享数据集可被其他业务用户用于自己的回测，但不可修改、删除或重新共享。

## 6. 后端 API

### 6.1 认证与用户

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/api/v1/auth/login` | 公开 | 用户名密码登录，设置 HttpOnly Cookie |
| POST | `/api/v1/auth/logout` | 登录 | 撤销当前会话 |
| GET | `/api/v1/auth/me` | 登录 | 当前用户、角色、首次改密标记 |
| POST | `/api/v1/auth/change-password` | 登录 | 修改自己的密码 |
| GET | `/api/v1/users` | 管理员 | 用户列表，含停用和软删除 |
| POST | `/api/v1/users` | 管理员 | 新建用户并设置临时密码 |
| PATCH | `/api/v1/users/{id}` | 管理员 | 修改名称、角色、状态 |
| POST | `/api/v1/users/{id}/reset-password` | 管理员 | 重置密码并强制下次登录修改 |
| DELETE | `/api/v1/users/{id}` | 管理员 | 软删除并撤销会话 |

### 6.2 规则库

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/api/v1/rules` | 登录 | `scope=mine/shared`、关键字筛选 |
| POST | `/api/v1/rules` | 登录 | 新建规则 |
| GET | `/api/v1/rules/{id}` | 可见者 | 规则详情 |
| PATCH | `/api/v1/rules/{id}` | 所有者/管理员 | 修改或切换共享 |
| DELETE | `/api/v1/rules/{id}` | 所有者/管理员 | 软删除 |
| POST | `/api/v1/policy-drafts/{draft_id}/rules/from-library` | 可见者 | 将规则复制为新节点 |

### 6.3 策略管理

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/api/v1/strategies` | 登录 | `scope=mine/library/shared` |
| POST | `/api/v1/strategies` | 登录 | 从指定草稿 revision 创建策略与首个版本 |
| GET | `/api/v1/strategies/{id}` | 可见者 | 策略、版本、最近 run 详情 |
| PATCH | `/api/v1/strategies/{id}` | 所有者/管理员 | 名称、描述、加入/移出策略库、共享 |
| DELETE | `/api/v1/strategies/{id}` | 所有者/管理员 | 软删除 |
| POST | `/api/v1/strategies/{id}/versions` | 所有者/管理员 | 从草稿生成新版本 |
| GET | `/api/v1/strategies/{id}/versions` | 可见者 | 版本列表 |
| POST | `/api/v1/strategies/{id}/backtests` | 可见者 | 使用指定数据集运行当前版本 |
| GET | `/api/v1/strategies/{id}/runs` | 可见者 | 策略版本回测历史 |

### 6.4 数据管理

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/api/v1/datasets` | 登录 | `scope=mine/shared`、格式和状态筛选 |
| POST | `/api/v1/datasets` | 登录 | multipart 上传并同步解析 |
| GET | `/api/v1/datasets/{id}` | 可见者 | 元数据、来源列表、画像 |
| PATCH | `/api/v1/datasets/{id}` | 所有者/管理员 | 名称、共享、来源重新解析 |
| DELETE | `/api/v1/datasets/{id}` | 所有者/管理员 | 软删除 |
| GET | `/api/v1/datasets/{id}/preview` | 可见者 | 前 20 行，敏感列不隐去但仅返回授权用户 |
| GET | `/api/v1/datasets/{id}/fields` | 可见者 | 字段字典 |
| GET | `/api/v1/datasets/{id}/quality` | 可见者 | 质量摘要 |

### 6.5 既有接口鉴权

`/api/v1/samples/*`、`/policies/*`、`/backtests/*`、`/agent/*` 全部要求登录，并追加资源归属判断：

- 草稿：所有者或管理员可读写。
- run：所有者、策略/数据共享接收者或管理员可读；只有所有者/管理员可审批。
- Agent 会话：所有者或管理员可访问。
- 既有 `sample_id=risk_test_wide` 保留兼容，映射为种子数据集 ID。

列表 `scope` 语义：

- `mine`：当前用户拥有的资源。
- `shared`：其他用户设置 `visibility=shared` 的资源。
- `library`：仅用于策略，表示 `in_library=1` 且当前用户有权查看的策略。
- 管理员不传 `scope` 时默认返回全部资源。

## 7. 前端信息架构

### 7.1 页面与视图

| 视图 | 角色 | 主要内容 |
|---|---|---|
| 登录页 | 公开 | 用户名、密码、首次改密 |
| 策略总览 | 登录 | 个人资源、共享资源、最近回测 |
| 规则库 | 登录 | 我的规则、共享规则、创建/编辑、加入草稿 |
| 策略管理 | 登录 | 我的策略、策略库、共享给我、版本、发布、运行 |
| 策略编辑 | 登录 | 现有树编辑、数据集选择、从规则库添加 |
| 回测结果 | 登录 | 指标、节点、报告、审批 |
| 数据管理 | 登录 | 上传四类文件、来源选择、预览、质量、共享 |
| Agent 助手 | 登录 | 自然语言规则提案和回测 |
| 用户管理 | 管理员 | 新增、停用、删除、重置密码 |

### 7.2 前端新增模块

```text
my-app/
  components/auth/
    AuthGate.tsx
    LoginScreen.tsx
    ChangePasswordDialog.tsx
  components/workbench/
    RuleLibraryView.tsx
    RuleEditorDialog.tsx
    StrategyManagerView.tsx
    StrategyPublishDialog.tsx
    DatasetManagerView.tsx
    DatasetUploadDialog.tsx
    DatasetPreviewDialog.tsx
    UserManagerView.tsx
    UserFormDialog.tsx
  hooks/
    useAuth.ts
    useRuleLibrary.ts
    useStrategies.ts
    useDatasets.ts
    useUsers.ts
  lib/
    auth-events.ts
    access.ts
```

### 7.3 交互约束

- 所有请求带 `credentials: "include"`。
- 401 统一跳转登录；403 展示权限提示，不泄露资源是否存在。
- 首次登录且 `must_change_password=true` 时，除改密和退出外阻断业务视图。
- 共享资源卡片显示所有者、共享标识和“只读”状态。
- 加入/移出策略库、共享开关和软删除都需要确认对话框。
- 数据上传后若需选择 SQLite 表或 Excel Sheet，使用响应中的 `available_sources` 展示选择器；切换来源后重新解析。
- 策略运行时必须选择当前用户可见的数据集。

## 8. 核心流程

### 8.1 登录

1. 前端提交用户名密码。
2. 后端校验启用的未删除用户，并使用恒定时间比较校验 scrypt 哈希。
3. 创建随机 32 字节 token，只把 SHA256 结果存入 `user_sessions`。
4. 设置 `riskflow_session` HttpOnly Cookie，`SameSite=Lax`，生产环境启用 `Secure`。
5. 前端加载用户信息与角色菜单。

### 8.2 规则加入策略

1. 用户从规则库选择规则及目标父节点。
2. 后端检查规则可见性。
3. 复制条件、动作、原因码和标签，生成新节点 ID。
4. 新节点 owner 记录当前用户显示名，note 记录来源规则 ID。
5. 使用草稿 revision 乐观锁保存并返回新草稿。

### 8.3 策略保存与回测

1. 用户从当前草稿 revision 创建策略或新版本。
2. 后端验证 draft revision 和版本号唯一性。
3. 保存不可变 `spec_json` 和 `spec_hash`。
4. 用户选择“加入策略库”和共享状态。
5. 用户选择可见数据集运行回测。
6. `BacktestService` 从 `DatasetRegistry` 加载该数据集，写入 `strategy_version_id`、`dataset_id` 和触发用户。
7. 完成后结果 JSON 随 run 保存；策略列表展示最近完成 run 的时间、数据源和组合指标。

### 8.4 数据上传

1. 校验格式、大小和登录状态。
2. 流式写入临时文件并计算 SHA256。
3. 创建 `processing` 数据集记录。
4. 启动统一解析子进程，生成 `normalized.sqlite` 和摘要。
5. 成功则更新 `ready`；失败则保存脱敏错误信息并更新 `error`。
6. 前端刷新列表并可预览字段、质量和前 20 行。

## 9. 迁移方案

- 引入 `schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT)`。
- 版本 1：现有草稿、版本、run、审批、Agent 表。
- 版本 2：用户、会话、规则库、策略、数据集、审计表和扩展列。
- 对已有数据库：创建 admin，分配现有草稿、run、Agent 会话到 admin。
- 将 `data/risk_test_wide.db` 注册为 `risk_test_wide` 种子数据集，owner 为 admin，`visibility=shared`；`normalized_path` 指向该库，`normalized_table='risk_wide_table'`，字段字典从现有 `feature_dictionary` 固化到 `schema_json`。
- 对旧 run 回填 `dataset_id='risk_test_wide'`、`strategy_version_id=NULL`、`owner_user_id=admin.id`。
- 迁移在一个事务内执行；失败时回滚并保留原库。
- 迁移前复制 `riskflow_app.db` 到 `data/backups/riskflow_app_YYYYMMDD_HHMMSS.db`，备份成功后才执行。

## 10. 安全与审计

- 登录失败统一返回“用户名或密码错误”，不区分账户状态。
- 密码最小 10 位，至少包含字母和数字；禁止与用户名相同。
- `httponly=True`、`samesite="lax"`、`secure` 由 `RISKFLOW_SECURE_COOKIES` 控制。
- CORS 使用显式来源白名单，并允许 credentials。
- 所有列表/详情/修改接口在服务层调用 `AccessPolicy`，不能只依赖前端隐藏按钮。
- 审计事件：登录成功/失败、退出、改密、用户新增/停用/删除/重置、资源新增/修改/共享/删除、策略发布/新版本、数据上传/重新解析、回测提交、审批。
- 文件上传使用随机目录和系统生成文件名，拒绝路径穿越。
- `pickle` 风险在 UI 上传确认中提示；用户确认后方可上传。

## 11. 测试策略

### 11.1 后端

- 单元测试：密码哈希、会话、权限判定、四类 loader、数据标准化、字段推断、策略版本规则。
- API 测试：登录、用户管理、规则库、数据集 multipart、策略版本、回测、共享可见性。
- 迁移测试：空库、已有旧库、重复执行幂等。
- 回归测试：现有 `tests/platform/test_api.py` 全部登录后通过。

公共测试 fixture：

```python
@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    return create_app(tmp_path / "app.db", "data/risk_test_wide.db")


@pytest.fixture
def admin_client(app):
    client = TestClient(app)
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Riskflow123"},
    )
    assert response.status_code == 200
    client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "Riskflow123",
            "new_password": "Riskflow456",
        },
    )
    return client


@pytest.fixture
def business_client(app, admin_client):
    admin_client.post(
        "/api/v1/users",
        json={
            "username": "analyst",
            "display_name": "策略分析员",
            "role": "business",
            "temporary_password": "Analyst12345",
        },
    )
    client = TestClient(app)
    client.post(
        "/api/v1/auth/login",
        json={"username": "analyst", "password": "Analyst12345"},
    )
    client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "Analyst12345",
            "new_password": "Analyst67890",
        },
    )
    return client
```

### 11.2 前端

- `npm run lint`
- `npm run build`
- Playwright：登录、改密、规则加入草稿、策略发布、数据上传、管理员新增/停用用户。
- 响应式检查：390、768、1280 宽度。

### 11.3 安全

- 非所有者修改共享资源返回 403。
- 共享关闭后不可见。
- 非管理员访问用户管理返回 403。
- 停用/删除用户后旧 Cookie 立即失效。
- 最后一个管理员不可停用/删除。
- 上传超大文件返回 413；损坏文件返回 422 或 409，并清理临时文件。

## 12. 交付阶段、依赖与里程碑

| 阶段 | 交付物 | 依赖 | 预计工期 |
|---|---|---|---:|
| P0 基线与迁移 | 迁移框架、旧库备份、种子 admin/数据集 | 无 | 1-2 天 |
| P1 认证与用户 | 登录、会话、RBAC、用户管理 API | P0 | 3 天 |
| P2 数据管理 | 四格式 loader、统一解析、数据 API | P1 | 4 天 |
| P3 规则与策略 | 规则库、策略版本、策略库、共享 | P1 | 4 天 |
| P4 回测集成 | DatasetRegistry、策略版本 run、结果归档 | P2/P3 | 2 天 |
| P5 前端模块 | 登录、规则库、策略、数据、用户管理 | P1-P4 | 5 天 |
| P6 联调与验收 | E2E、安全、迁移演练、文档 | P5 | 3 天 |

总工作量约 22 人日，含 25% 缓冲后约 27-28 人日。单人串行约 5-6 周；前后端各一人并行约 3-4 周。

关键路径：`迁移 -> 认证 -> 数据解析 -> 策略版本 -> 回测集成 -> 前端联调`。

可并行分支：

- 规则库与用户管理 UI 可在认证 API 完成后并行。
- 数据管理后端可与规则/策略后端并行。
- 用户管理 UI 可与数据管理 UI 并行。

里程碑：

- M1：管理员可登录，业务用户可创建，旧 Cookie 无权限访问业务 API。
- M2：四种格式均可上传、标准化、预览并被现有引擎读取。
- M3：规则库可插入草稿；策略可发布版本并保存回测结果。
- M4：五个新前端模块完成并通过角色可见性检查。
- M5：全量回归、迁移演练、安全检查通过。

## 13. 文件改动清单

### 13.1 后端新建

- `riskflow/security/passwords.py`
- `riskflow/security/sessions.py`
- `riskflow/domain/identity.py`
- `riskflow/domain/rule_library.py`
- `riskflow/domain/strategy_library.py`
- `riskflow/domain/dataset.py`
- `riskflow/application/auth_service.py`
- `riskflow/application/user_service.py`
- `riskflow/application/access_policy.py`
- `riskflow/application/rule_service.py`
- `riskflow/application/strategy_service.py`
- `riskflow/application/dataset_service.py`
- `riskflow/adapters/persistence/migrations.py`
- `riskflow/adapters/persistence/identity_store.py`
- `riskflow/adapters/persistence/rule_store.py`
- `riskflow/adapters/persistence/strategy_store.py`
- `riskflow/adapters/persistence/dataset_store.py`
- `riskflow/adapters/persistence/audit_store.py`
- `riskflow/adapters/data/loaders.py`
- `riskflow/adapters/data/ingest_worker.py`
- `riskflow/adapters/data/dataset_reader.py`
- `riskflow/interfaces/api/context.py`
- `riskflow/interfaces/api/dependencies.py`
- `riskflow/interfaces/api/schemas/*.py`
- `riskflow/interfaces/api/routes/*.py`

### 13.2 后端修改

- `riskflow/application/store.py`：扩展草稿 owner、run 关联字段、会话 owner。
- `riskflow/application/backtest_service.py`：改用 `DatasetRegistry`，支持策略版本 run。
- `riskflow/application/sample_service.py`：保留接口，作为种子数据集只读适配器。
- `riskflow/agent/service.py`：会话 owner 与数据集上下文。
- `riskflow/interfaces/api/main.py`：拆为 router 组装与统一异常处理。
- `pyproject.toml`：添加 `python-multipart`、`openpyxl`。
- `README.md`：启动、初始管理员、数据目录和权限说明。

### 13.3 前端修改

- `my-app/lib/api.ts`：credentials、文件上传、401 处理。
- `my-app/lib/types.ts`：用户、规则、策略、数据集类型。
- `my-app/lib/workbench-view.ts`：新增视图。
- `my-app/components/App.tsx`：AuthGate、角色菜单、新模块路由式视图切换。
- `my-app/components/workbench/AppSidebar.tsx`：新导航和管理员菜单。
- `my-app/components/workbench/AppHeader.tsx`：用户菜单、退出、改密。
- `my-app/components/workbench/RuleEditor.tsx`：数据集字段和规则库插入入口。
- `my-app/components/workbench/DataCatalog.tsx`：并入数据管理视图或复用预览组件。

## 14. 详细 TDD 实施任务

### Task 0: 数据库迁移与旧库兼容

**Files:**
- Create: `riskflow/adapters/persistence/migrations.py`
- Modify: `riskflow/application/store.py`
- Create: `tests/platform/test_migrations.py`

**Interfaces:**
- Consumes: 现有 `riskflow_app.db`。
- Produces: `apply_migrations(path: Path) -> int`；`schema_migrations` 表；新增表与字段。

- [ ] **Step 1: 写迁移失败测试**

```python
def test_migration_preserves_existing_draft(tmp_path):
    db = tmp_path / "app.db"
    store = AppStore(db)
    before = store.list_drafts()[0]["id"]
    version = apply_migrations(db)
    assert version >= 2
    assert store.get_draft(before).id == before
```

- [ ] **Step 2: 运行测试确认失败**

Run: `conda run -n risk python -m pytest tests/platform/test_migrations.py -q`
Expected: FAIL because `migrations.py` does not exist.

- [ ] **Step 3: 实现迁移**

```python
MIGRATIONS: list[tuple[int, str]] = [
    (1, EXISTING_SCHEMA_SQL),
    (2, IDENTITY_RULE_STRATEGY_DATASET_SQL),
]


def apply_migrations(path: Path) -> int:
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
        for version, sql in MIGRATIONS:
            if version not in applied:
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                    (version, utc_now()),
                )
        return max(applied | {version for version, _ in MIGRATIONS})
```

- [ ] **Step 4: 接入 `AppStore.__init__`**

```python
def __init__(self, path: str | Path) -> None:
    self.path = Path(path)
    self.path.parent.mkdir(parents=True, exist_ok=True)
    apply_migrations(self.path)
    self.ensure_seed()
```

- [ ] **Step 5: 运行迁移、现有 API 和存储测试**

Run: `conda run -n risk python -m pytest tests/platform/test_api.py tests/platform/test_migrations.py -q`
Expected: PASS.

- [ ] **Step 6: 提交检查点（需用户授权）**

复查 `riskflow_app.db` 备份和迁移 diff；用户明确批准后再提交。

### Task 1: 密码、会话与登录

**Files:**
- Create: `riskflow/security/passwords.py`
- Create: `riskflow/security/sessions.py`
- Create: `riskflow/application/auth_service.py`
- Create: `riskflow/adapters/persistence/identity_store.py`
- Create: `tests/platform/test_auth.py`

**Interfaces:**
- Consumes: `users`、`user_sessions` 表。
- Produces: `hash_password(password: str) -> str`；`verify_password(password, encoded) -> bool`；`AuthService.login(...) -> AuthResult`；`AuthService.resolve(token) -> dict`；`require_ready_user(...)`。

- [ ] **Step 1: 写密码和登录测试**

```python
def test_password_round_trip():
    encoded = hash_password("Riskflow123")
    assert encoded.startswith("scrypt$")
    assert verify_password("Riskflow123", encoded)
    assert not verify_password("wrong", encoded)


def test_login_creates_revocable_session(app):
    client = TestClient(app)
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Riskflow123"},
    )
    assert login.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 200
    client.post("/api/v1/auth/logout")
    assert client.get("/api/v1/auth/me").status_code == 401
```

- [ ] **Step 2: 运行确认失败**

Run: `conda run -n risk python -m pytest tests/platform/test_auth.py -q`
Expected: FAIL with missing `hash_password`.

- [ ] **Step 3: 实现 scrypt**

```python
N, R, P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=N, r=R, p=P, dklen=64
    )
    return "$".join(
        [
            "scrypt",
            str(N),
            str(R),
            str(P),
            base64.b64encode(salt).decode(),
            base64.b64encode(digest).decode(),
        ]
    )


def verify_password(password: str, encoded: str) -> bool:
    algorithm, n, r, p, salt_b64, digest_b64 = encoded.split("$")
    if algorithm != "scrypt":
        return False
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=base64.b64decode(salt_b64),
        n=int(n),
        r=int(r),
        p=int(p),
        dklen=64,
    )
    return hmac.compare_digest(digest, base64.b64decode(digest_b64))
```

- [ ] **Step 4: 实现服务端会话**

```python
def create_session(user_id: str, user_agent: str, ip: str) -> tuple[str, dict]:
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    session = store.create_session(
        user_id=user_id,
        token_hash=token_hash,
        expires_at=now_plus(hours=8),
        user_agent=user_agent[:500],
        ip_address=ip,
    )
    return raw_token, session
```

- [ ] **Step 5: 写登录/退出 API 测试并实现 Cookie**

```python
def test_login_sets_httponly_cookie(app):
    client = TestClient(app)
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Riskflow123"},
    )
    assert response.status_code == 200
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "riskflow_session=" in response.headers["set-cookie"]
```

- [ ] **Step 6: 阻断未完成首次改密的业务请求**

```python
def require_ready_user(user: dict = Depends(require_user)) -> dict:
    if user["must_change_password"]:
        raise HTTPException(status_code=403, detail="PASSWORD_CHANGE_REQUIRED")
    return user
```

仅 `/auth/me`、`/auth/change-password`、`/auth/logout` 使用 `require_user`；
其余业务接口使用 `require_ready_user`。

- [ ] **Step 7: 运行测试**

Run: `conda run -n risk python -m pytest tests/platform/test_auth.py -q`
Expected: PASS.

### Task 2: 管理员初始化与用户管理

**Files:**
- Create: `riskflow/application/user_service.py`
- Create: `riskflow/adapters/persistence/audit_store.py`
- Create: `riskflow/interfaces/api/routes/users.py`
- Create: `tests/platform/test_users_api.py`
- Modify: `riskflow/interfaces/api/context.py`

**Interfaces:**
- Consumes: Task 1 的密码与会话。
- Produces: 管理员 CRUD API；`ensure_admin(username, password, store)`；`UserService.change_status/reset_password/delete`。

- [ ] **Step 1: 写管理员保护测试**

```python
def test_last_admin_cannot_be_disabled(admin_client):
    me = admin_client.get("/api/v1/auth/me").json()
    response = admin_client.patch(
        f"/api/v1/users/{me['id']}", json={"status": "disabled"}
    )
    assert response.status_code == 409


def test_admin_creates_business_user(admin_client):
    response = admin_client.post(
        "/api/v1/users",
        json={
            "username": "analyst",
            "display_name": "策略分析员",
            "role": "business",
            "temporary_password": "Riskflow123",
        },
    )
    assert response.status_code == 201
    assert response.json()["must_change_password"] is True
```

- [ ] **Step 2: 实现管理员 seed**

```python
def ensure_admin(store: IdentityStore) -> None:
    if store.count_active_admins():
        return
    username = os.getenv("RISKFLOW_ADMIN_USERNAME", "admin")
    password = os.getenv("RISKFLOW_ADMIN_PASSWORD")
    if not password:
        password = secrets.token_urlsafe(12)
        path = store.path.parent / "bootstrap_admin.txt"
        path.write_text(f"{username}\n{password}\n", encoding="utf-8")
        path.chmod(0o600)
    store.create_user(
        username=username,
        display_name="系统管理员",
        password_hash=hash_password(password),
        role="admin",
        must_change_password=True,
    )
```

- [ ] **Step 3: 实现角色依赖**

```python
def require_admin(user: dict = Depends(require_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Administrator role required")
    return user
```

- [ ] **Step 4: 实现用户 CRUD 与审计**

所有新增、修改、停用、删除、重置密码写入 `audit_logs`；
停用和删除同一事务调用 `revoke_sessions(user_id)`。

- [ ] **Step 5: 运行用户 API 测试**

Run: `conda run -n risk python -m pytest tests/platform/test_users_api.py -q`
Expected: PASS.

### Task 3: 通用权限策略

**Files:**
- Create: `riskflow/application/access_policy.py`
- Create: `tests/platform/test_access_policy.py`

**Interfaces:**
- Consumes: `user` dict；资源行 `owner_user_id`、`visibility`、`deleted_at`。
- Produces: `can_view(user, resource) -> bool`；`can_edit(user, resource) -> bool`；`visibility_sql(user) -> tuple[str, list]`。

- [ ] **Step 1: 写权限矩阵测试**

```python
@pytest.mark.parametrize(
    ("user", "resource", "view", "edit"),
    [
        ({"id": "u1", "role": "business"}, {"owner_user_id": "u1", "visibility": "private"}, True, True),
        ({"id": "u2", "role": "business"}, {"owner_user_id": "u1", "visibility": "private"}, False, False),
        ({"id": "u2", "role": "business"}, {"owner_user_id": "u1", "visibility": "shared"}, True, False),
        ({"id": "a1", "role": "admin"}, {"owner_user_id": "u1", "visibility": "private"}, True, True),
    ],
)
def test_access_matrix(user, resource, view, edit):
    assert can_view(user, resource) is view
    assert can_edit(user, resource) is edit
```

- [ ] **Step 2: 实现纯函数权限层**

```python
def can_view(user: dict, resource: dict) -> bool:
    if resource.get("deleted_at"):
        return user["role"] == "admin"
    return (
        user["role"] == "admin"
        or resource["owner_user_id"] == user["id"]
        or resource["visibility"] == "shared"
    )


def can_edit(user: dict, resource: dict) -> bool:
    return not resource.get("deleted_at") and (
        user["role"] == "admin" or resource["owner_user_id"] == user["id"]
    )
```

- [ ] **Step 3: 运行测试**

Run: `conda run -n risk python -m pytest tests/platform/test_access_policy.py -q`
Expected: PASS.

### Task 4: 四类数据 Loader 与标准化

**Files:**
- Create: `riskflow/domain/dataset.py`
- Create: `riskflow/adapters/data/loaders.py`
- Create: `tests/platform/test_dataset_loaders.py`

**Interfaces:**
- Consumes: 文件路径、格式、可选 source。
- Produces: `DatasetLoader.discover_sources()`；`DatasetLoader.load()`；`normalize_credit_frame(frame) -> tuple[pd.DataFrame, dict[str, Any]]`。

- [ ] **Step 1: 写四格式行为一致测试**

```python
@pytest.mark.parametrize("format_name", ["csv", "excel", "pickle", "sqlite"])
def test_all_formats_load_same_frame(tmp_path, format_name):
    path, source = make_dataset_file(tmp_path, format_name)
    loader = build_loader(format_name)
    frame = loader.load(path, source)
    normalized, profile = normalize_credit_frame(frame)
    assert "Y" in normalized.columns
    assert "customer_id" in normalized.columns
    assert "sample_split" in normalized.columns
    assert profile["rows"] == 6


def make_dataset_file(tmp_path, format_name):
    frame = pd.DataFrame(
        {
            "Y": [0, 1, 0, 0, 1, 0],
            "score": [620, 480, 700, 650, 510, 590],
            "application_date": pd.date_range("2024-01-01", periods=6),
        }
    )
    path = tmp_path / f"dataset.{format_name}"
    source = ""
    if format_name == "csv":
        path = path.with_suffix(".csv")
        frame.to_csv(path, index=False)
    elif format_name == "excel":
        path = path.with_suffix(".xlsx")
        frame.to_excel(path, index=False, sheet_name="data")
        source = "data"
    elif format_name == "pickle":
        path = path.with_suffix(".pkl")
        frame.to_pickle(path)
    else:
        path = path.with_suffix(".db")
        with sqlite3.connect(path) as conn:
            frame.to_sql("dataset_data", conn, index=False)
        source = "dataset_data"
    return path, source


def build_loader(format_name):
    return {
        "csv": CsvLoader(),
        "excel": ExcelLoader(),
        "pickle": PickleLoader(),
        "sqlite": SqliteLoader(),
    }[format_name]
```

- [ ] **Step 2: 实现 loader**

```python
class PickleLoader:
    def load(self, path: Path, source: str = "") -> pd.DataFrame:
        return pd.read_pickle(path)


class CsvLoader:
    def load(self, path: Path, source: str = "") -> pd.DataFrame:
        return pd.read_csv(path, low_memory=False)


def validate_table_name(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError(f"Unsafe table name: {name!r}")
    return name


class ExcelLoader:
    def discover_sources(self, path: Path) -> list[str]:
        return list(pd.ExcelFile(path).sheet_names)

    def load(self, path: Path, source: str = "") -> pd.DataFrame:
        return pd.read_excel(path, sheet_name=source or 0)


class SqliteLoader:
    def discover_sources(self, path: Path) -> list[str]:
        with sqlite3.connect(path) as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        return [row[0] for row in rows]

    def load(self, path: Path, source: str = "") -> pd.DataFrame:
        table = validate_table_name(source or self.discover_sources(path)[0])
        with sqlite3.connect(path) as conn:
            return pd.read_sql_query(f'SELECT * FROM "{table}"', conn)
```

- [ ] **Step 3: 实现标准化**

```python
def normalize_credit_frame(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    if "Y" not in frame.columns:
        raise ValueError("数据集必须包含目标列 Y")
    frame = frame.copy()
    if "customer_id" not in frame.columns:
        frame["customer_id"] = [f"row_{i:08d}" for i in range(1, len(frame) + 1)]
    if "sample_split" not in frame.columns:
        frame = assign_time_splits(frame)
    if "application_date" in frame.columns and "vintage_month" not in frame.columns:
        dates = pd.to_datetime(frame["application_date"], errors="coerce")
        frame["vintage_month"] = dates.dt.strftime("%Y-%m")
    frame["Y"] = pd.to_numeric(frame["Y"], errors="coerce")
    return frame, profile_frame(frame)


def assign_time_splits(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    if "application_date" in result.columns:
        result = result.sort_values("application_date").reset_index(drop=True)
    count = len(result)
    train_end = int(count * 0.70)
    valid_end = int(count * 0.85)
    result["sample_split"] = "train"
    result.loc[result.index >= train_end, "sample_split"] = "valid"
    result.loc[result.index >= valid_end, "sample_split"] = "oot"
    return result


def profile_frame(frame: pd.DataFrame) -> dict:
    bad = int((frame["Y"] == 1).sum())
    return {
        "rows": int(len(frame)),
        "bad": bad,
        "bad_rate": bad / len(frame) if len(frame) else 0.0,
        "unknown_target": int((~frame["Y"].isin([0, 1])).sum()),
        "columns": list(frame.columns),
    }
```

- [ ] **Step 4: 写损坏文件和缺 Y 测试**

```python
def test_missing_target_is_rejected():
    with pytest.raises(ValueError, match="Y"):
        normalize_credit_frame(pd.DataFrame({"score": [600]}))
```

- [ ] **Step 5: 运行 loader 测试**

Run: `conda run -n risk python -m pytest tests/platform/test_dataset_loaders.py -q`
Expected: PASS.

### Task 5: 数据解析子进程与标准化 SQLite

**Files:**
- Create: `riskflow/adapters/data/ingest_worker.py`
- Create: `riskflow/adapters/data/dataset_reader.py`
- Create: `tests/platform/test_dataset_ingest.py`

**Interfaces:**
- Consumes: 原文件、格式、source。
- Produces: `process_dataset(source_path, normalized_path, format_name, source_name, timeout) -> dict`；`ManagedDatasetReader.load_frame()`。

- [ ] **Step 1: 写子进程产物测试**

```python
def test_ingest_creates_normalized_sqlite(tmp_path):
    source = tmp_path / "data.csv"
    frame_fixture().to_csv(source, index=False)
    result = process_dataset(
        source_path=source,
        normalized_path=tmp_path / "normalized.sqlite",
        format_name="csv",
        source_name="",
        timeout=30,
    )
    assert result["rows"] == 6
    reader = ManagedDatasetReader(
        tmp_path / "normalized.sqlite",
        {"normalized_table": "dataset_data"},
    )
    assert len(reader.load_frame()) == 6
```

- [ ] **Step 2: 实现子进程入口与超时**

```python
def process_dataset(...):
    ctx = multiprocessing.get_context("spawn")
    result_path = normalized_path.with_suffix(".json")
    process = ctx.Process(
        target=_ingest_main,
        args=(str(source_path), str(normalized_path), str(result_path), format_name, source_name),
    )
    process.start()
    process.join(timeout)
    if process.is_alive():
        process.terminate()
        process.join(5)
        raise TimeoutError("dataset ingestion timed out")
    if process.exitcode != 0:
        raise ValueError(result_path.read_text(encoding="utf-8"))
    return json.loads(result_path.read_text(encoding="utf-8"))
```

- [ ] **Step 3: 写入标准化 SQLite**

```python
with sqlite3.connect(normalized_path) as conn:
    frame.to_sql("dataset_data", conn, if_exists="replace", index=False, chunksize=5000)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_dataset_customer_id ON dataset_data(customer_id)")
```

- [ ] **Step 4: 实现 reader**

```python
class ManagedDatasetReader:
    def __init__(self, normalized_path: Path, metadata: dict[str, Any]):
        self.normalized_path = normalized_path
        self.table_name = validate_table_name(metadata["normalized_table"])

    def load_frame(self) -> pd.DataFrame:
        with sqlite3.connect(self.normalized_path) as conn:
            return pd.read_sql_query(
                f'SELECT * FROM "{self.table_name}"',
                conn,
            )
```

- [ ] **Step 5: 运行解析测试**

Run: `conda run -n risk python -m pytest tests/platform/test_dataset_ingest.py -q`
Expected: PASS.

### Task 6: 数据集存储、上传 API 与共享

**Files:**
- Create: `riskflow/application/dataset_service.py`
- Create: `riskflow/adapters/persistence/dataset_store.py`
- Create: `riskflow/interfaces/api/routes/datasets.py`
- Create: `tests/platform/test_datasets_api.py`
- Modify: `pyproject.toml`

**Interfaces:**
- Consumes: Task 4/5 loader、Task 3 权限。
- Produces: DatasetService CRUD、preview、fields、quality；multipart API。

- [ ] **Step 1: 添加依赖**

```toml
"python-multipart>=0.0.9",
"openpyxl>=3.1",
```

- [ ] **Step 2: 写私有/共享可见性测试**

```python
def test_shared_dataset_is_visible_but_not_editable(
    admin_client, business_client, uploaded_dataset
):
    admin_client.patch(
        f"/api/v1/datasets/{uploaded_dataset['id']}",
        json={"visibility": "shared"},
    )
    visible = business_client.get(f"/api/v1/datasets/{uploaded_dataset['id']}")
    assert visible.status_code == 200
    denied = business_client.patch(
        f"/api/v1/datasets/{uploaded_dataset['id']}",
        json={"name": "hacked"},
    )
    assert denied.status_code == 403
```

- [ ] **Step 3: 实现安全落盘**

```python
def save_upload(file: UploadFile, target: Path, max_bytes: int) -> tuple[str, int]:
    hasher = hashlib.sha256()
    size = 0
    with target.open("wb") as output:
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            if size > max_bytes:
                raise HTTPException(status_code=413, detail="File exceeds upload limit")
            hasher.update(chunk)
            output.write(chunk)
    return hasher.hexdigest(), size
```

- [ ] **Step 4: 实现上传事务**

```python
record = store.create_processing(
    owner_user_id=user["id"],
    name=name,
    format=format_name,
    original_filename=file.filename or "upload",
    storage_path=str(source_path),
    normalized_path=str(normalized_path),
    checksum_sha256=checksum,
    size_bytes=size,
    visibility=visibility,
)
try:
    result = process_dataset(...)
    return store.mark_ready(record["id"], result)
except Exception as error:
    store.mark_error(record["id"], sanitize_error(error))
    raise HTTPException(status_code=422, detail="Dataset parsing failed") from error
```

- [ ] **Step 5: 实现 preview/fields/quality**

预览查询必须使用参数化：

```sql
SELECT * FROM dataset_data ORDER BY rowid LIMIT ?
```

- [ ] **Step 6: 运行数据 API 测试**

Run: `conda run -n risk python -m pytest tests/platform/test_datasets_api.py -q`
Expected: PASS.

### Task 7: 规则库服务、API 与插入草稿

**Files:**
- Create: `riskflow/domain/rule_library.py`
- Create: `riskflow/application/rule_service.py`
- Create: `riskflow/adapters/persistence/rule_store.py`
- Create: `riskflow/interfaces/api/routes/rules.py`
- Create: `tests/platform/test_rules_api.py`

**Interfaces:**
- Consumes: Task 3 权限、Task 2 当前用户。
- Produces: 规则 CRUD；`insert_into_draft(user, draft_id, rule_id, parent_id, order) -> PolicyDraft`。

- [ ] **Step 1: 写插入复制语义测试**

```python
def test_insert_rule_copies_node(business_client, draft_id, rule_id):
    before = business_client.get(f"/api/v1/policy-drafts/{draft_id}").json()
    response = business_client.post(
        f"/api/v1/policy-drafts/{draft_id}/rules/from-library",
        json={"rule_id": rule_id, "parent_id": None, "order": 90},
    )
    assert response.status_code == 200
    after = response.json()
    inserted = max(after["nodes"], key=lambda node: node["order"])
    assert inserted["id"] not in {node["id"] for node in before["nodes"]}
    assert inserted["condition"]
    assert inserted["note"].startswith("rule_library:")
```

- [ ] **Step 2: 实现 DTO 与校验**

```python
class RuleLibraryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    category: str = Field(default="通用", max_length=60)
    action: Literal["accept", "reject", "block", "manual", "pass"]
    condition: dict[str, Any] = Field(min_length=1)
    expr: str | None = None
    reason_code: str = ""
    tags: list[str] = Field(default_factory=list, max_length=20)
    visibility: Literal["private", "shared"] = "private"
```

- [ ] **Step 3: 实现访问与软删除**

```python
def get_visible(rule_id: str, user: dict) -> dict:
    rule = store.get(rule_id)
    if not can_view(user, rule):
        raise HTTPException(status_code=404, detail="Rule not found")
    return rule
```

- [ ] **Step 4: 实现复制节点**

```python
siblings = [node for node in draft.spec.nodes if node.parent_id == parent_id]
new_node = RuleNode(
    id=f"n_{uuid.uuid4().hex[:12]}",
    parent_id=parent_id,
    order=max((node.order for node in siblings), default=0) + 10,
    action=PolicyAction(rule["action"]),
    tag=rule["name"],
    condition=rule["condition"],
    expr=rule["expr"],
    reason_code=rule["reason_code"],
    owner=user["display_name"],
    note=f"rule_library:{rule['id']}",
)
```

- [ ] **Step 5: 运行规则 API 测试**

Run: `conda run -n risk python -m pytest tests/platform/test_rules_api.py -q`
Expected: PASS.

### Task 8: 策略版本、策略库与共享

**Files:**
- Create: `riskflow/domain/strategy_library.py`
- Create: `riskflow/application/strategy_service.py`
- Create: `riskflow/adapters/persistence/strategy_store.py`
- Create: `riskflow/interfaces/api/routes/strategies.py`
- Create: `tests/platform/test_strategies_api.py`

**Interfaces:**
- Consumes: `AppStore.get_draft`、Task 3 权限。
- Produces: `create_from_draft`、`create_version`、`update_library_state`、`list_visible`。

- [ ] **Step 1: 写版本不可变测试**

```python
def test_new_version_does_not_change_old_version(business_client, draft_id):
    created = business_client.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft_id,
            "revision": 1,
            "name": "A卡策略",
            "version": "1.0.0",
            "in_library": True,
            "visibility": "private",
        },
    ).json()
    old = business_client.get(
        f"/api/v1/strategies/{created['id']}/versions"
    ).json()["versions"][0]
    business_client.patch(
        f"/api/v1/policy-drafts/{draft_id}",
        json={"revision": 1, "name": "A卡策略", "version": "1.0.1", "nodes": []},
    )
    business_client.post(
        f"/api/v1/strategies/{created['id']}/versions",
        json={"draft_id": draft_id, "revision": 2, "version": "1.0.1"},
    )
    old_after = business_client.get(f"/api/v1/strategies/{created['id']}/versions").json()[
        "versions"
    ][-1]
    assert old_after["spec_hash"] == old["spec_hash"]
```

- [ ] **Step 2: 实现版本创建与唯一约束**

```python
spec_json = canonical_json(draft.spec.to_dict())
version_row = store.create_version(
    strategy_id=strategy_id,
    version=payload.version,
    revision=draft.revision,
    spec_json=spec_json,
    spec_hash=hashlib.sha256(spec_json.encode()).hexdigest(),
    source_draft_id=draft.id,
    source_revision=draft.revision,
    created_by_user_id=user["id"],
    created_by_name=user["display_name"],
)
```

- [ ] **Step 3: 实现策略库状态**

```python
def update_library_state(strategy_id: str, user: dict, in_library: bool, visibility: str):
    strategy = get_editable(strategy_id, user)
    if visibility not in {"private", "shared"}:
        raise ValueError("invalid visibility")
    return store.update_library_state(strategy["id"], in_library, visibility)
```

- [ ] **Step 4: 实现列表摘要**

列表项必须包含：

```python
{
    "id": strategy["id"],
    "name": strategy["name"],
    "owner": {"id": owner["id"], "display_name": owner["display_name"]},
    "in_library": bool(strategy["in_library"]),
    "visibility": strategy["visibility"],
    "current_version": version_summary,
    "latest_run": run_summary,
    "node_count": len(spec["nodes"]),
    "created_at": strategy["created_at"],
    "updated_at": strategy["updated_at"],
}
```

- [ ] **Step 5: 运行策略 API 测试**

Run: `conda run -n risk python -m pytest tests/platform/test_strategies_api.py -q`
Expected: PASS.

### Task 9: DatasetRegistry 与策略回测归档

**Files:**
- Create: `riskflow/application/dataset_registry.py`
- Modify: `riskflow/application/backtest_service.py`
- Modify: `riskflow/application/store.py`
- Modify: `riskflow/interfaces/api/routes/backtests.py`
- Create: `tests/platform/test_strategy_backtests.py`

**Interfaces:**
- Consumes: Task 5 reader、Task 8 strategy version。
- Produces: `BacktestService.submit_spec(...)`；`DatasetRegistry.reader_for_execution(...)`；run 带 `strategy_version_id`、`dataset_id`、owner。

- [ ] **Step 1: 写共享数据集回测测试**

```python
def test_strategy_backtest_uses_selected_dataset(
    business_client, published_strategy, shared_dataset
):
    response = business_client.post(
        f"/api/v1/strategies/{published_strategy['id']}/backtests",
        json={"dataset_id": shared_dataset["id"], "split": "all"},
    )
    assert response.status_code == 202
    run = _wait_for_run(business_client, response.json()["id"])
    assert run["status"] == "COMPLETED"
    assert run["dataset_id"] == shared_dataset["id"]
    assert run["strategy_version_id"] == published_strategy["current_version_id"]
```

- [ ] **Step 2: 实现 registry**

```python
class DatasetRegistry:
    def __init__(self, store: DatasetStore):
        self.store = store

    def reader_for_execution(self, dataset_id: str) -> ManagedDatasetReader:
        record = self.store.get(dataset_id)
        if record["status"] != "ready":
            raise KeyError(f"Dataset is not available: {dataset_id}")
        return ManagedDatasetReader(
            normalized_path=Path(record["normalized_path"]),
            metadata=record,
        )
```

- [ ] **Step 3: 改造 BacktestService**

```python
def submit_spec(
    self,
    *,
    spec: dict[str, Any],
    source_draft_id: str,
    source_revision: int,
    dataset_id: str,
    owner_user_id: str,
    triggered_by_name: str,
    strategy_version_id: str | None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    run = self.store.create_run(
        draft_id=source_draft_id,
        revision=source_revision,
        spec=spec,
        sample_id=dataset_id,
        config=self._normalize_config(config or {}),
        owner_user_id=owner_user_id,
        strategy_version_id=strategy_version_id,
        dataset_id=dataset_id,
        triggered_by_name=triggered_by_name,
    )
    self.worker.submit(run["id"], lambda: self.execute(run["id"]))
    return run
```

- [ ] **Step 4: 执行时读取动态数据集**

```python
run = self.store.get_run(run_id)
reader = self.registry.reader_for_execution(run["dataset_id"])
sample = reader.load_frame()
```

- [ ] **Step 5: 运行回测集成测试**

Run: `conda run -n risk python -m pytest tests/platform/test_strategy_backtests.py tests/platform/test_api.py -q`
Expected: PASS.

### Task 10: 保护既有接口并迁移资源归属

**Files:**
- Modify: `riskflow/interfaces/api/routes/policy_drafts.py`
- Modify: `riskflow/interfaces/api/routes/backtests.py`
- Modify: `riskflow/interfaces/api/routes/agent.py`
- Create: `tests/platform/test_resource_auth.py`

**Interfaces:**
- Consumes: `require_user`、`AppStore.owner` 字段。
- Produces: 既有功能全量鉴权，admin 可读全部，business 只能访问自己资源。

- [ ] **Step 1: 写未登录和越权测试**

```python
def test_drafts_require_login(client):
    assert client.get("/api/v1/policy-drafts").status_code == 401


def test_business_cannot_read_other_draft(business_client, admin_draft_id):
    response = business_client.get(f"/api/v1/policy-drafts/{admin_draft_id}")
    assert response.status_code == 404
```

- [ ] **Step 2: 修改现有查询与创建**

创建草稿时写入 `owner_user_id`。旧数据由迁移分配给 admin。

- [ ] **Step 3: 修改 run/审批权限**

读取 run 时检查所有者、关联共享策略/数据集或管理员；审批只允许所有者/管理员。

- [ ] **Step 4: 修改 Agent 会话**

创建会话写入 `owner_user_id`；所有 message/proposal 操作先校验会话 owner。

- [ ] **Step 5: 运行全部后端测试**

Run: `conda run -n risk python -m pytest tests -q`
Expected: PASS.

### Task 11: 前端 API 层、认证门禁与角色菜单

**Files:**
- Create: `my-app/hooks/useAuth.ts`
- Create: `my-app/components/auth/AuthGate.tsx`
- Create: `my-app/components/auth/LoginScreen.tsx`
- Create: `my-app/components/auth/ChangePasswordDialog.tsx`
- Modify: `my-app/lib/api.ts`
- Modify: `my-app/lib/types.ts`
- Modify: `my-app/components/App.tsx`
- Modify: `my-app/app/page.tsx`
- Modify: `my-app/components/workbench/AppSidebar.tsx`
- Modify: `my-app/components/workbench/AppHeader.tsx`

**Interfaces:**
- Consumes: Task 1/2 认证 API。
- Produces: 登录态上下文；401 全局处理；管理员菜单。

- [ ] **Step 1: 扩展 request**

```ts
const response = await fetch(path, {
  credentials: "include",
  ...init,
  headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
});
if (response.status === 401) {
  window.dispatchEvent(new Event("riskflow:unauthorized"));
}
```

- [ ] **Step 2: 实现 AuthGate**

```tsx
export function AuthGate({ children }: { children: React.ReactNode }) {
  const auth = useAuth();
  if (auth.loading) return <AppSkeleton />;
  if (!auth.user) return <LoginScreen onLogin={auth.login} />;
  if (auth.user.must_change_password) return <ChangePasswordDialog required />;
  return children;
}
```

`app/page.tsx` 中使用认证门禁：

```tsx
export default function Home() {
  return (
    <AuthGate>
      <App />
    </AuthGate>
  );
}
```

- [ ] **Step 3: 加管理员菜单**

```tsx
const navigation = [
  ...baseNavigation,
  ...(user.role === "admin"
    ? [{ id: "users", label: "用户管理", icon: Users }]
    : []),
];
```

- [ ] **Step 4: 实现 401 监听和退出**

```ts
useEffect(() => {
  const onUnauthorized = () => setUser(null);
  window.addEventListener("riskflow:unauthorized", onUnauthorized);
  return () => window.removeEventListener("riskflow:unauthorized", onUnauthorized);
}, []);
```

- [ ] **Step 5: 运行前端静态检查**

Run: `npm run lint && npm run build`
Expected: PASS.

### Task 12: 规则库前端

**Files:**
- Create: `my-app/components/workbench/RuleLibraryView.tsx`
- Create: `my-app/components/workbench/RuleEditorDialog.tsx`
- Create: `my-app/hooks/useRuleLibrary.ts`
- Modify: `my-app/components/workbench/RuleEditor.tsx`
- Modify: `my-app/components/App.tsx`

**Interfaces:**
- Consumes: Task 7 API。
- Produces: 规则列表、创建/编辑、共享切换、加入当前草稿。

- [ ] **Step 1: 写类型和 API**

```ts
export type LibraryRule = {
  id: string;
  name: string;
  description: string;
  category: string;
  action: RuleAction;
  condition: ConditionNode;
  reasonCode: string;
  tags: string[];
  visibility: "private" | "shared";
  owner: { id: string; displayName: string };
};
```

- [ ] **Step 2: 实现列表三 Tab**

“我的规则 / 共享规则 / 全部可见”；管理员额外“全部”。

- [ ] **Step 3: 实现创建编辑对话框**

字段名称、类别、动作、条件 JSON、原因码、标签、共享开关；提交前 JSON 解析失败不能提交。

- [ ] **Step 4: 实现加入策略**

```tsx
await api.insertRuleIntoDraft(draft.id, {
  rule_id: selectedRule.id,
  parent_id: selectedNode?.id ?? null,
  order: nextOrder,
});
```

- [ ] **Step 5: 前端检查**

Run: `npm run lint && npm run build`
Expected: PASS.

### Task 13: 策略管理前端

**Files:**
- Create: `my-app/components/workbench/StrategyManagerView.tsx`
- Create: `my-app/components/workbench/StrategyPublishDialog.tsx`
- Create: `my-app/hooks/useStrategies.ts`
- Modify: `my-app/components/App.tsx`
- Modify: `my-app/components/workbench/PolicySidebar.tsx`

**Interfaces:**
- Consumes: Task 8/9 API、Task 1 用户信息。
- Produces: 我的策略、策略库、共享给我、版本详情、运行回测、回测历史。

- [ ] **Step 1: 实现列表页**

列：策略名称、所有者、当前版本、策略库状态、共享状态、最近回测时间、数据源、通过率、坏账捕获率、操作。

- [ ] **Step 2: 实现发布对话框**

选择当前 draft revision、名称、版本号、是否加入策略库、共享状态。

- [ ] **Step 3: 实现版本详情**

展示版本列表、spec hash、创建人、创建时间、节点数、历史 run。

- [ ] **Step 4: 实现运行回测**

数据集选择器只显示当前用户可用的 `ready` 数据集；提交后轮询 run 并跳转结果。

- [ ] **Step 5: 前端检查**

Run: `npm run lint && npm run build`
Expected: PASS.

### Task 14: 数据管理前端

**Files:**
- Create: `my-app/components/workbench/DatasetManagerView.tsx`
- Create: `my-app/components/workbench/DatasetUploadDialog.tsx`
- Create: `my-app/components/workbench/DatasetPreviewDialog.tsx`
- Create: `my-app/hooks/useDatasets.ts`
- Modify: `my-app/components/workbench/DataCatalog.tsx`
- Modify: `my-app/components/App.tsx`

**Interfaces:**
- Consumes: Task 6 API。
- Produces: 数据集表格、上传、来源切换、预览、字段、质量、共享、删除。

- [ ] **Step 1: 实现上传表单**

接受 `.sqlite/.db/.csv/.pickle/.pkl/.xlsx/.xls`；显示大小限制和 pickle 风险确认。

- [ ] **Step 2: 实现来源选择**

上传响应 `available_sources` 非空时弹出 Sheet/表选择；PATCH 触发重新解析并显示 processing 状态。

- [ ] **Step 3: 实现预览**

前 20 行用可横向滚动表格显示；字段字典和质量指标复用现有卡片风格。

- [ ] **Step 4: 实现共享与删除**

共享只改变 visibility；删除需确认，成功后从当前列表移除但历史 run 仍可访问。

- [ ] **Step 5: 前端检查**

Run: `npm run lint && npm run build`
Expected: PASS.

### Task 15: 用户管理前端

**Files:**
- Create: `my-app/components/workbench/UserManagerView.tsx`
- Create: `my-app/components/workbench/UserFormDialog.tsx`
- Create: `my-app/hooks/useUsers.ts`
- Modify: `my-app/components/App.tsx`

**Interfaces:**
- Consumes: Task 2 API。
- Produces: 管理员用户列表与账户操作。

- [ ] **Step 1: 实现管理员路由保护**

非管理员即使手工把 view 改成 `users` 也渲染 403 页面，不调用用户 API。

- [ ] **Step 2: 实现列表**

列：用户名、显示名、角色、状态、最后登录、创建时间、操作。

- [ ] **Step 3: 实现新增/编辑**

新增填写临时密码；编辑可改显示名、角色、状态；角色/状态切换前确认。

- [ ] **Step 4: 实现停用/删除/重置密码**

停用、删除、重置密码均二次确认；管理员自停用或删除返回 409 时保留表单并显示错误。

- [ ] **Step 5: 前端检查**

Run: `npm run lint && npm run build`
Expected: PASS.

### Task 16: 端到端联调、回归与交付

**Files:**
- Create: `my-app/e2e/risk-platform.spec.ts`
- Create: `my-app/playwright.config.ts`
- Modify: `my-app/package.json`
- Modify: `README.md`
- Create: `docs/risk-platform-operations.md`

**Interfaces:**
- Consumes: 全部功能。
- Produces: 可重复验收脚本和运维说明。

- [ ] **Step 1: 添加 E2E 脚本**

```ts
test("business user publishes a strategy and runs it", async ({ page }) => {
  await loginAs(page, "analyst", "Riskflow123");
  await page.getByRole("button", { name: "策略编辑" }).click();
  await page.getByRole("button", { name: "保存到策略库" }).click();
  await page.getByLabel("版本号").fill("1.0.0");
  await page.getByRole("button", { name: "发布" }).click();
  await page.getByRole("button", { name: "策略管理" }).click();
  await page.getByRole("button", { name: "运行回测" }).first().click();
  await expect(page.getByText("回测完成")).toBeVisible();
});
```

- [ ] **Step 2: 添加数据上传 E2E**

分别上传 CSV、Excel、SQLite、Pickle fixture，断言四条记录状态为 `ready`。

- [ ] **Step 3: 添加权限 E2E**

业务用户看不到“用户管理”；直接访问 `/api/v1/users` 返回 403；共享策略可见但编辑按钮禁用。

- [ ] **Step 4: 全量后端验证**

Run: `conda run -n risk python -m pytest -q`
Expected: PASS.

- [ ] **Step 5: 前端与 E2E 验证**

Run: `npm run lint`
Run: `npm run build`
Run: `npx playwright test`
Expected: PASS.

- [ ] **Step 6: 文档与交付检查**

更新 `README.md`：初始管理员密码文件位置、登录方式、数据目录、备份和恢复命令。
确认无密钥、无真实客户数据、无临时上传文件进入仓库。

## 15. 验收标准

### 15.1 认证与用户

- 未登录访问任何业务 API 返回 401。
- 管理员可新增、停用、删除、重置业务用户密码。
- 业务用户无法访问用户管理 API。
- 最后一个管理员不可停用或删除。
- 停用/删除后旧会话立即失效。

### 15.2 规则库

- 业务用户可创建、编辑、共享、删除自己的规则。
- 共享规则可被其他业务用户查看和插入草稿。
- 非所有者不能修改共享规则。
- 插入草稿生成新节点，不改变原规则。

### 15.3 策略管理

- 策略记录包含所有者、名称、版本、策略库状态、数据源、回测时间和最近指标。
- 新版本不修改旧版本 spec 和 hash。
- 未加入策略库的策略仅在“我的策略”出现。
- 共享策略可被查看和用于发起新的回测，但不能被非所有者修改。
- 回测结果与策略版本、数据集、触发用户关联。

### 15.4 数据管理

- CSV、Excel、SQLite、Pickle 均可上传、解析、预览、共享、删除。
- 业务用户对四种格式拥有相同操作权限。
- 缺少 `Y` 的文件被拒绝并给出明确错误。
- 解析成功的数据集可被回测引擎读取。
- 删除数据集不破坏历史 run 的报告读取。

### 15.5 质量门槛

- `conda run -n risk python -m pytest -q` 全部通过。
- `npm run lint` 通过。
- `npm run build` 通过。
- 旧数据库迁移演练通过，现有草稿和 run 可读。
- 无未参数化 SQL、无明文密码、无 token 日志。

## 16. 风险、回滚与后续

| 风险 | 影响 | 缓解 |
|---|---|---|
| Pickle 反序列化安全 | 可能执行任意代码 | 所有格式统一在受限子进程解析；登录鉴权；大小/超时限制；UI 明示风险 |
| 动态宽表字段差异 | 规则字段不存在 | 数据集字段字典随 run 固化；编译阶段校验字段 |
| 旧库迁移失败 | 现有草稿/run 不可用 | 迁移前备份、事务、迁移测试 |
| SQLite 并发写 | 多用户上传/回测冲突 | WAL、30 秒 busy timeout、短事务、写操作串行化 |
| 文件体积较大 | 上传/解析耗时 | 512 MB 上限、分块写文件、解析超时、前端 processing 状态 |
| 共享权限遗漏 | 数据越权 | AccessPolicy 单点、API 测试、列表 SQL 统一过滤 |

回滚：

- 代码回滚前停止服务，保留新上传目录。
- 恢复迁移前备份 `riskflow_app.db`。
- 已上传数据集和 run 结果不删除，待代码回滚后人工处理。

后续可扩展但不纳入本次：

- 组织/租户、细粒度共享到指定用户。
- PostgreSQL、对象存储、独立任务队列。
- 数据集字段字典人工修订。
- 策略对比、版本差异视图和审批工作流增强。
