# ADR 0003 · 数据库

- 状态：accepted
- 日期：2026-12-06
- 决策者角色：数据负责人
- 关联：`docs/data-architecture.md`、`docs/data-model.md`、`db/schema.sql`、ADR 0002

## 背景

需要同时表达：视频来源/发现/选片、片段/说话人/字幕版本、词/occurrence/义项/笔记、学习记录/点账本/事件、资产/任务/审计边界。数据有强关系、时间戳、版本、来源与版权字段，且需要全文与向量检索。

## 选项

1. **PostgreSQL 单库**（关系 + JSONB + FTS + pgvector）
   - 优点：事务/约束/外键/触发器成熟；FTS/trigram/向量同库；运维简单；SQL 可审计。
   - 缺点：向量规模大时需专用索引/库；JSONB 滥用会导致 schema 漂移。
2. PostgreSQL + 专用搜索引擎（Elastic/OpenSearch）
   - 优点：搜索强；缺点：双写/一致性/运维成本，当前数据量不需要。
3. MongoDB/文档库
   - 优点：灵活；缺点：关系/约束/血缘/事务弱，不适合点账本与版本。
4. SQLite
   - 优点：零运维；缺点：并发/扩展/RLS/扩展生态不足。

## 决策

采用 **PostgreSQL 16 目标（本地 14 兼容）单库**，30 张核心表；迁移 `0002` 增补 5 张认证表（共 35）：

- UUID 主键（`gen_random_uuid`；seed 用 UUIDv5 确定性）。
- `timestamptz`、软删 `deleted_at`、JSONB 仅用于平台元数据/AI 输出/配置。
- 外键 + CHECK + UNIQUE + 触发器（`updated_at`、点账本不可变）。
- FTS（`tsvector` + GIN）、trigram、pgvector（HNSW）。
- Schema 变更只通过 Alembic；`schema.sql` 仅作为基线参考。

## 后果

正面：

- 一套事务边界覆盖语料、学习记录、点账本；约束在数据库层兜底。
- 检索/向量/关系查询同库，减少同步与运维。
- 迁移可版本化，CI 可在空库重建。

负面/约束：

- 向量规模/召回要求提升后需评估专用方案。
- JSONB 字段需要应用层 schema 与测试，避免成为“第二数据库”。
- 单库故障影响全部功能；备份/恢复是 P0。
- 本地 14 与目标 16 有差异，CI 用 16 验证；升级需演练。

## 复审触发

- 向量 > 百万级或召回延迟不达标。
- 多租户写入需要分区/独立库。
- 分析查询影响 OLTP；考虑只读副本/数仓。
