# ADR 0007 · 测试策略

- 状态：accepted
- 日期：2026-12-06
- 决策者角色：工程负责人
- 关联：`tests/`、`scripts/healthcheck.py`、`db/verify.sql`、ADR 0002

## 背景

已有 `verify.sql` 和一次性 Playwright 验证，但没有 pytest/CI。数据基线（66 cues/701 occurrences/275 words）、API 行为、约束、台账都可能在重构中悄然破坏。

## 选项

1. **pytest + 真实 PostgreSQL + SQL 断言 + healthcheck + Playwright（可选）**
   - 优点：贴近真实行为；能测约束/触发器/FTS；CI 可复现。
   - 缺点：需要数据库服务；测试较慢；数据隔离需管理。
2. 仅 mock/单元测试
   - 优点：快；缺点：测不到 SQL/约束/迁移，不足以防止数据回归。
3. 仅 E2E
   - 优点：贴近用户；缺点：慢/脆弱/定位难。
4. 仅 verify.sql
   - 优点：简单；缺点：无 API/错误/分页/安全覆盖。

## 决策

采用分层测试：

- **数据层**：`db/verify.sql` + pytest 直连数据库，断言 35 表、计数、约束、触发器、FTS。
- **API 层**：pytest + 启动真实 uvicorn（或 TestClient），覆盖 200/201/404/422/413/429/错误脱敏。
- **治理层**：MANIFEST 完整性、必需文档、findings 状态、链接。
- **健康检查**：`scripts/healthcheck.py` 聚合 lint/test/migrate/verify/API/secret/deps/manifest/git，输出快照并非零退出。
- **E2E**：Playwright 验证原型/审计看板无 console error/外部请求；暂为可选，P2 入库 CI。
- **CI**：PostgreSQL 16 + pgvector，migrate → seed → pytest → ruff → health。

## 后果

正面：

- 真实数据库行为被覆盖；迁移/约束问题早发现。
- 健康检查把“文档声明”变成可执行门禁。
- 测试与 CI 使用同一命令，减少“本地过/CI 挂”。

负面/约束：

- 需要测试数据库；本地需 `TEST_DATABASE_URL` 或默认 `langlab_test`。
- 写入测试需清理，避免污染基线；当前用事务/固定 demo 数据。
- 覆盖率/类型检查尚未启用（P2）；E2E 未进 CI。

## 复审触发

- 测试时间 > 5 分钟或 flaky。
- 需要多租户/RLS 集成测试。
- 前端工程化后需要组件/E2E 分层。
