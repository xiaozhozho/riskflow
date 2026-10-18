# RiskFlow 运营台运维说明

> **文档名**：RiskFlow 运营台运维说明
> **版本号**：V1.0
> **日期**：2026-10-18
> **变更摘要**：建立登录、初始管理员、权限、数据目录、备份恢复和验证流程。
> **完整记录**：见 `docs/版本变动.md`

## 启动顺序

1. 启动后端：

```bash
cd /Users/xiaoyuyu/Documents/work/dev/riskflow
conda run -n risk uvicorn riskflow.interfaces.api.main:app \
  --host 127.0.0.1 --port 8000
```

2. 启动 Next.js 前端：

```bash
cd /Users/xiaoyuyu/Documents/work/dev/cash-analysis-agent/my-app
npm run dev
```

3. 打开 `http://localhost:3000`。

## 初始管理员

- 如已设置 `RISKFLOW_ADMIN_PASSWORD`，首次迁移会使用该口令创建管理员。
- 如未设置且系统中没有启用管理员，系统会生成随机口令并写入
  `data/bootstrap_admin.txt`，文件权限为 `0600`。
- 管理员首次登录后必须修改密码。
- `data/bootstrap_admin.txt` 已被 `.gitignore` 排除，不应提交或外传。

## 账户与权限

- 管理员：管理全部用户、规则、策略、数据和回测结果。
- 业务用户：管理自己的资源，可查看和复用共享资源。
- 停用或删除用户会立即撤销其现有会话。
- 最后一个启用管理员不能被停用、降级或删除。
- 用户删除和业务资源删除为软删除，审计与历史回测记录保留。

## 数据目录

```text
data/riskflow_app.db          # 用户、规则、策略、数据集元数据、run
data/risk_test_wide.db        # 内置 5 万行风险宽表
data/uploads/{dataset_id}/    # 上传原文件与 normalized.sqlite
data/backups/                 # 迁移前自动备份
data/bootstrap_admin.txt      # 首次管理员口令（如自动生成）
```

`data/uploads/`、`data/backups/` 和 `data/bootstrap_admin.txt` 均不应进入版本库。

## 支持的数据格式

- SQLite：`.db`、`.sqlite`
- CSV：`.csv`
- Pickle：`.pickle`、`.pkl`
- Excel：`.xlsx`、`.xls`

所有格式统一通过解析子进程生成 `normalized.sqlite`，并写入：

- 字段字典；
- 行数、列数、坏率、切分；
- 重复客户、未知标签、关键字段缺失；
- 目标列 `Y` 和客户键 `customer_id`。

Pickle 可执行反序列化代码。仅允许已登录用户上传；解析过程运行在独立子进程，
受文件大小、CPU 和超时限制。不要上传来源不可信的文件。

## 备份与恢复

迁移前备份位于 `data/backups/riskflow_app_*.db`。恢复步骤：

1. 停止后端。
2. 保留当前 `data/riskflow_app.db`。
3. 将备份复制回 `data/riskflow_app.db`。
4. 重新启动后端并运行健康检查：

```bash
curl http://127.0.0.1:8000/api/v1/health
```

## 健康检查

- 前端：`http://localhost:3000`
- 后端：`http://127.0.0.1:8000/api/v1/health`
- 健康检查不返回数据库路径、样本路径或用户列表。

## 验证命令

```bash
cd /Users/xiaoyuyu/Documents/work/dev/riskflow
conda run -n risk python -m pytest -q

cd /Users/xiaoyuyu/Documents/work/dev/cash-analysis-agent/my-app
npm run lint
npm run build
RISKFLOW_E2E_PASSWORD='<current-admin-password>' npm run test:e2e
```

Playwright 使用本机 Edge，并要求目标账户已完成首次登录改密。
