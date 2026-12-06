# 新人 Onboarding

> 状态：baseline v0.1 · 最后校验：2026-12-06 · 负责人角色：项目负责人
> 目标：一天内能启动、跑测试、找到文档、完成一个小变更；不依赖口头传帮带。

## 1. 第一天路线（约 4–6 小时）

### 0. 先读（30 分钟）

1. `README.md`：项目是什么、当前阶段、快速开始。
2. `docs/index.md`：文档地图。
3. `docs/product/vision.md` + `prd-v0.1.md`：目标与验收。
4. `docs/architecture/system-overview.md`：组件/数据流/信任边界。
5. `docs/audit/2026-12-06-project-audit.md` 第 0 节 + `remediation-plan.md`：已知问题与 blocked。

### 1. 环境（60–90 分钟）

```bash
cd /data/shared/langlab
python3 -V                  # 3.12
cp .env.example .env        # 可选
make setup
make db-create
make migrate
make seed
make verify
```

预期：`verify.sql` 输出 `ALL CHECKS PASSED`；计数 66/701/275。

### 2. 启动与验证（30 分钟）

```bash
make run
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/api/v1/stats
make test
make health
```

- 打开 `docs/audit/project-audit.html`（审计看板）与原型 HTML。
- 记录任何失败：是环境/权限/依赖/数据，不要直接改断言。

### 3. 代码走读（60 分钟）

- `api/main.py` 路由 → `api/schemas.py` 模型 → `api/security.py` 中间件。
- `db/schema.sql` 30 张基线表 + 迁移 `0002_auth_identity` 的 5 张认证表、`db/seed_seg01.py`、`db/verify.sql`。
- `migrations/versions/0001_baseline.py`：迁移如何复用基线。
- `scripts/healthcheck.py`：门禁如何计算分数/退出码。
- `MANIFEST.yaml` + `scripts/build_ledger.py`：文件如何登记。

### 4. 第一个小任务（60–120 分钟）

建议从 P2/文档/测试开始：

- 修一个文档链接/计数（跑 `make health` 验证）。
- 补一个 API 边界测试（404/422/分页）。
- 给 runbook 补一个故障场景。

流程：分支 → 改动 → `make lint/test/health` → 自审清单 → 提交/PR。

## 2. 必读/选读

| 角色 | 必读 | 选读 |
| --- | --- | --- |
| 工程 | system-overview、api-conventions、coding-standards、testing-strategy、git-workflow | ADR 0002–0007、threat-model |
| 数据 | data-architecture、data-model、data-governance、db/README | ERD、manifest |
| 运维 | runbook、backup-restore、observability、incident-response | environments、release-process |
| 产品/编辑 | vision、prd、roadmap、risk-register | 原型、QC 报告 |
| 所有人 | SECURITY、CONTRIBUTING、DoD、legal/README | 审计/整改 |

## 3. 权限与边界

- 当前无生产环境/真实用户；不要对外暴露本地 API。
- 不读取/传播 cookies、签名 URL、密钥；需要时只记录路径/用途。
- 不删除/移动原始媒体/字幕；新增版本而非覆盖。
- 不 push remote/不选许可证/不替用户做法律/身份决策。
- 发现安全问题按 `SECURITY.md`，不在公开 issue 贴细节。

## 4. 常见问题

| 现象 | 处理 |
| --- | --- |
| `psql: database "langlab" does not exist` | `make db-create` |
| `extension "vector" is not available` | 安装 pgvector 或用 compose PG16 |
| `alembic current` 为空 | 现有库执行 `alembic stamp 0001`；空库 `upgrade head` |
| pytest 连错库 | 设置 `TEST_DATABASE_URL`；不要指向生产 |
| `make health` 因 MANIFEST 失败 | 新文件登记到 MANIFEST，重建台账 |
| 依赖安装慢/失败 | 检查网络/镜像；不要跳过版本固定 |
| 端口占用 | `API_PORT=8001 make run` |

## 5. 交接检查

- [ ] 能独立启动/停止 API 与 DB。
- [ ] 能解释 66/701/275 的来源与校验方式。
- [ ] 能跑 `make health` 并读懂失败项。
- [ ] 知道哪些是 blocked（认证/许可证/生产部署），不擅自实现半套。
- [ ] 完成一个小变更并通过评审。
- [ ] 知道如何登记文件/更新文档/写 CHANGELOG。

## 6. 反馈

Onboarding 失败不是新人的问题：记录卡点、修复文档/脚本、更新本文件。目标下一次更短。
