# RiskFlow 代码书写规范

> **文档名**：RiskFlow 代码书写规范
> **版本号**：V1.0
> **日期**：2026-10-18
> **变更摘要**：统一 Python、Next.js、Vite 前端的格式化工具、命名、目录与验证要求。
> **完整记录**：见 `docs/版本变动.md`

## 1. 通用规则

- 源文件统一 UTF-8、LF 换行、文件末尾保留一个换行。
- 禁止尾随空格；Markdown 除外。
- Python 使用 4 空格缩进；TypeScript、TSX、CSS、JSON 使用 2 空格缩进。
- 单行宽度统一为 100 字符。
- 提交前必须通过格式化检查、静态检查和对应测试。

## 2. Python 规范

- 使用 Black 格式化，目标版本 Python 3.10。
- 使用 Ruff 检查 `E/F/I/UP/B` 规则，开启 import 排序。
- 函数、方法和公开类型必须提供类型注解。
- 公开类、函数和模块应包含简短 docstring。
- 命名：
  - 模块、函数、变量、参数：`snake_case`
  - 类：`PascalCase`
  - 常量：`UPPER_SNAKE_CASE`
- 文件路径使用 `pathlib.Path`。
- 资源、数据库连接、文件操作使用上下文管理器。
- 禁止裸 `except:` 和静默吞异常；捕获后必须处理、转换或记录。
- SQL 必须使用参数绑定；表名等标识符必须来自白名单或严格校验。
- 测试文件命名为 `tests/**/test_*.py`，测试函数以 `test_` 开头。
- 测试优先使用 fixture、parametrize 和真实行为断言。

## 3. TypeScript / React 规范

- 使用 Prettier 格式化，统一双引号、分号、尾随逗号和 100 列宽。
- 使用 `prettier-plugin-tailwindcss` 自动排序 Tailwind class。
- 使用 ESLint `eslint-config-next/core-web-vitals` 与 TypeScript 规则。
- 命名：
  - React 组件与类型：`PascalCase`
  - 函数、变量、Hooks：`camelCase`
  - 常量：`UPPER_SNAKE_CASE`
  - 自定义 Hook 必须以 `use` 开头
- 组件文件与导出的主要组件同名。
- 业务 API 统一通过 `lib/api.ts` 访问，不直接在组件中拼接请求。
- 共享类型放在 `lib/types.ts`；页面/工作台组件放在 `components/workbench/`。
- 表单、弹窗、列表和加载/错误/空状态必须显式实现。
- 禁止在渲染阶段直接访问浏览器全局对象；DOM、localStorage、window 事件放在 effect 或事件处理器中。

## 4. 目录边界

- `riskflow/core/`：纯策略、规则、指标与兼容 API。
- `riskflow/engine/`：编译器、执行器和回测读模型。
- `riskflow/application/`：用例编排，不直接处理 HTTP。
- `riskflow/adapters/`：SQLite、文件格式和外部存储适配器。
- `riskflow/interfaces/api/`：路由、DTO、依赖和错误映射。
- `tests/platform/`：工作台、认证、数据集、规则和策略管理测试。
- `my-app/`：当前 Next.js 运营台前端。
- `web/`：遗留 Vite 工作台，仅做兼容维护。

## 5. 格式化命令

```bash
cd /Users/xiaoyuyu/Documents/work/dev/riskflow

# 自动格式化全部 Python、Notebook、Next.js 和 Vite 前端
./scripts/format_code.sh write

# 只检查，不修改文件
./scripts/format_code.sh check
```

如前端目录不同，可设置：

```bash
RISKFLOW_FRONTEND_DIR=/absolute/path/to/my-app ./scripts/format_code.sh write
```

## 6. 合并前验证

```bash
./scripts/format_code.sh check
conda run -n risk python -m pytest -q

cd /Users/xiaoyuyu/Documents/work/dev/cash-analysis-agent/my-app
npm run lint
npm run build

cd /Users/xiaoyuyu/Documents/work/dev/riskflow/web
npm run build
```

已知非阻塞项：历史指标测试会输出两条业务语义警告；任何新增测试告警都应视为需要修复的问题。
