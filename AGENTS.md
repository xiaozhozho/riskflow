# Repository Guidelines

## 1. 项目定位

RiskFlow 是面向银行信贷风控策略回测的多用户运营平台，采用 FastAPI 模块化单体后端、
SQLite 元数据存储、本地文件存储和 Next.js 运营台前端。核心流程为：

```text
登录 -> 选择数据集 -> 维护规则库 -> 编辑策略草稿/版本
     -> 执行回测 -> 查看结果与报告 -> 审批归档
```

Agent 通过自然语言生成结构化 `PolicyProposal`。提案必须先经过字段、动作和拓扑校验，
由用户显式“应用提案”后才能修改草稿，禁止 Agent 直接写入策略或自动执行高风险变更。

## 2. 目录与职责边界

| 路径 | 职责 |
|---|---|
| `riskflow/domain/` | 策略、规则、数据集、身份、回测和治理领域对象；不得依赖 FastAPI、SQLite 或前端协议 |
| `riskflow/core/` | 既有纯策略语义、规则执行、指标分析和兼容 API；新平台能力应优先沉淀到 `domain/`、`engine/` |
| `riskflow/engine/` | 策略编译、执行计划、决策评估、指标计算和树结构读模型 |
| `riskflow/application/` | 认证、用户、规则库、策略、数据集、回测等用例编排和资源权限判断；不处理 HTTP 传输细节 |
| `riskflow/adapters/persistence/` | SQLite 存储、迁移、审计和仓储实现；不得承载产品规则决策 |
| `riskflow/adapters/data/` | SQLite/CSV/Pickle/Excel 加载、标准化和受限子进程解析 |
| `riskflow/adapters/reporting/` | HTML 等报告导出适配器 |
| `riskflow/interfaces/api/` | FastAPI 组装、依赖注入、DTO、认证守卫、错误映射和瘦路由 |
| `riskflow/interfaces/cli.py` | 本地命令行入口 |
| `riskflow/security/` | 密码哈希、密码策略和会话基础设施 |
| `riskflow/agent/` | 自然语言解析、LLM 适配器和提案编排 |
| `riskflow/worker/` | 本地异步回测任务执行与状态恢复 |
| `riskflow/viz/`、`riskflow/io/`、`riskflow/utils/` | 可视化、数据库工具和通用工具；保持向后兼容 |
| `tests/` | 核心回归测试；`tests/platform/` 覆盖平台认证、权限、数据、规则、策略和 API |
| `scripts/` | 数据生成、CLI、本地启动和统一格式检查脚本 |
| `docs/` | 代码规范、开发方案、运维说明和版本变动记录 |
| `data/` | 本地运行数据；数据库、上传文件、备份和初始凭据不得提交 |
| `../cash-analysis-agent/my-app/` | 仓库外的独立 Next.js 16 主前端；可用 `RISKFLOW_FRONTEND_DIR` 覆盖 |
| `web/` | 遗留 Vite 工作台，仅做兼容维护，不在此重复开发新业务 |

架构约束：

- `domain/` 保持纯业务模型，不导入 `adapters/` 或 `interfaces/`。
- API 路由只负责协议转换和调用应用服务，不直接写 SQL、解析上传文件或实现权限判定。
- 权限必须在后端集中执行；前端隐藏菜单和按钮只能改善体验，不能替代服务端校验。
- 共享资源对非所有者只读，可查看和复用；所有者或管理员可修改、删除和重新共享。
- 策略版本不可变，草稿更新使用 `revision` 乐观锁，避免并发覆盖。
- 策略节点统一使用 `accept / block / manual / branch` 四类 `node_type`；`accept`、
  `manual` 为叶子节点，`branch` 按区间消费命中样本并进入独立子树，历史 `reject`
  与 `pass` 只作为读取兼容别名。
- 同一作用域内的节点必须按 `order` 生成显式 `next_id` 残差链；`next_id` 表示未命中
  样本流向，画布、卡片树和回测执行计划必须展示并遵循同一条漏斗链路。
- 所有数据格式统一标准化为 SQLite 宽表；原始文件保留，回测通过 `DatasetRegistry` 解析数据集。
- 新增跨模块功能先明确领域对象、应用服务、适配器和 API 合同，避免逻辑堆在路由或 React 组件中。

## 3. 代码书写规范

通用要求：

- 使用 UTF-8、LF 换行和文件末尾换行；除 Markdown 外不得保留尾随空格。
- 单行宽度 100 字符；Python 使用 4 空格，TypeScript、TSX、CSS、JSON 使用 2 空格。
- 配置优先复用根目录 `.editorconfig`、`pyproject.toml` 和前端 Prettier 配置。
- 新增代码必须通过格式、静态检查和对应测试；禁止提交缓存、构建产物或运行日志。

Python：

- 目标 Python 3.10+，遵循 PEP 8，使用 Black 格式化和 Ruff 检查。
- 公开函数、方法和类提供类型注解及简短 docstring；避免无必要扩大 `Any`。
- 命名使用 `snake_case`、`PascalCase`、`UPPER_SNAKE_CASE`，模块名保持简短。
- 路径使用 `pathlib.Path`；数据库连接、文件和进程资源使用上下文管理器。
- 禁止裸 `except:` 和静默吞异常；捕获后必须处理、转换或记录。
- SQL 必须参数化；表名等标识符必须来自白名单或严格校验。
- 业务逻辑保持可独立测试，优先纯函数并减少对全局状态和当前工作目录的依赖。

TypeScript / React：

- 使用 Next.js 16、React 19、TypeScript、Tailwind CSS，并由 Prettier 和 ESLint 约束。
- 命名使用 `camelCase`、`PascalCase`；自定义 Hook 以 `use` 开头，常量使用 `UPPER_SNAKE_CASE`。
- 通用 UI 原语放在 `my-app/components/ui/`，业务组件放在 `my-app/components/workbench/`，
  认证页面放在 `my-app/components/auth/`。
- 所有 HTTP 请求集中在 `my-app/lib/api.ts`；共享类型放在 `my-app/lib/types.ts`，
  不要在组件中散落 `fetch`、重复 URL 或重复类型。
- 表单、加载、错误、空状态和危险操作确认必须显式实现；交互后及时刷新服务端事实。
- 仅在需要浏览器状态、事件或副作用时使用客户端组件，避免无必要扩大 `"use client"` 边界。
- 页面需兼容明暗主题和移动端；关键流程至少在 390、768、1280 宽度验证。

## 4. 格式化、构建与运行

项目运行时使用 Anaconda 环境 `risk`。以下命令均从仓库根目录开始：

```bash
conda run -n risk python -m pip install -e ".[dev]"
```

统一格式化全部 Python、Notebook、Next.js 和 Vite 前端：

```bash
./scripts/format_code.sh write
```

只检查、不修改文件：

```bash
./scripts/format_code.sh check
```

如果主前端不在默认的同级目录，可覆盖路径：

```bash
RISKFLOW_FRONTEND_DIR=/absolute/path/to/my-app ./scripts/format_code.sh check
```

启动本地服务：

```bash
conda run -n risk uvicorn riskflow.interfaces.api.main:app \
  --host 127.0.0.1 --port 8000

cd ../cash-analysis-agent/my-app
npm run dev
```

前端地址为 `http://localhost:3000`，后端健康检查为
`http://127.0.0.1:8000/api/v1/health`。

## 5. 测试与合并前验证

Python：

```bash
conda run -n risk python -m pytest -q
conda run -n risk python -m compileall riskflow tests scripts
```

主前端：

```bash
cd ../cash-analysis-agent/my-app
npm run lint
npm run build
```

遗留 Vite 前端：

```bash
cd web
npm run build
```

端到端测试需要已启动的前后端和完成首次改密的有效账号：

```bash
cd ../cash-analysis-agent/my-app
RISKFLOW_E2E_PASSWORD='<当前管理员密码>' npm run test:e2e
```

测试约定：

- 测试文件命名为 `tests/**/test_*.py`，测试函数以 `test_` 开头，共享 fixture 放在 `conftest.py`。
- 优先测试真实业务行为，覆盖规则语义、权限边界、数据格式、迁移幂等、回测归档和会话失效。
- 修复缺陷必须先补回归测试；新增 API 同时覆盖成功、未认证、越权和非法输入路径。
- 前端改动至少验证 lint/build；涉及关键流程时补充 Playwright 或明确手工验收证据。
- 合并前必须执行 `./scripts/format_code.sh check`、Python 测试和受影响前端的构建。

完成定义（DoD）：

- 行为符合需求，接口和数据模型变更已同步文档与测试。
- 格式检查、静态检查、测试和构建通过；无法执行的检查需说明原因和剩余风险。
- 无明文密码、会话令牌、真实客户数据或不必要敏感日志。
- 已说明变更摘要、影响文件、验证结果和后续风险；不得自动 `commit` 或 `push`。

## 6. 安全、数据与运维约束

- 禁止在代码、测试、日志、截图或报告中写入真实客户数据、凭据、令牌和生产连接串。
- `.env` 和 `data/bootstrap_admin.txt` 不得提交；只保留安全的示例配置。
- 用户密码使用项目现有 scrypt 方案；会话 Cookie 使用 HttpOnly，登出、停用和删除账户必须撤销会话。
- 删除用户和业务资源采用软删除；保留审计和历史回测记录，最后一个启用管理员不可删除或停用。
- Pickle 上传存在反序列化执行风险。仅允许已登录用户上传，并继续在独立子进程内实施大小、CPU 和超时限制。
- 数据集迁移和结构变更必须通过 `riskflow/adapters/persistence/migrations.py` 幂等执行；
  修改迁移前先确认备份与旧库兼容性。
- 禁止使用 `rm -rf`、`git reset --hard`、强制覆盖数据库等破坏性操作处理用户工作区或数据。
- 当前工作区可能包含未提交的用户改动；不得 reset、clean 或删除与本任务无关的文件。

## 7. Git 与文档

- Git 提交信息使用简洁祈使句，可选前缀：`Fix:`、`Refactor:`、`Test:`、`Docs:`。
- PR 描述包含变更目的、影响模块、权限/数据/策略行为变化、测试结果和必要截图。
- 代码书写规范以 `docs/code-style.md` 为准；平台运维以 `docs/risk-platform-operations.md` 为准；
  详细设计以 `docs/risk-platform-development-planV1.0.md` 为准。
- 文档版本遵循用户的项目文档规则：最新版本覆盖同名版本文档，历史变更记录写入
  `docs/版本变动.md`。
- 新增依赖需说明用途、必要性和兼容性；不得用强制升级或 `npm audit fix --force` 掩盖依赖问题。
