# ADR 0018 · 全局内容注册表 `content_items`

- 状态：accepted
- 日期：2026-12-07
- 决策者角色：工程负责人（用户已确认推荐方案）
- 关联：ADR 0011、`docs/data-model.md`、迁移 `0015_content_registry (文件 0015_content_item_registry.py)`

## 背景

9 张表用 `content_item_id text` 弱引用内容，但值的含义随模块与表变化：多数是 segment UUID，个别是阅读文档 UUID、写作 prompt 文本或 sentinel；没有外键、没有 kind、没有统一解析入口。结果是：

- 跨模块按内容聚合只能靠字符串碰运气；
- 非法值无法拒绝，删除内容后仍留下悬空引用；
- 新模块接入要再复制一套“这个字段到底放什么”的约定。

## 选项

1. **只加 `content_item_kind` 文本列**：改动最小；但 ID 仍然异构，跨模块聚合与生命周期管理仍不可靠。
2. **各模块自建注册表**：边界清晰；但跨模块内容复用、统一统计和全局 ID 仍然做不到。
3. **全局 UUID 注册表 + 模块/kind 命名空间 + 文本列保留一个周期**：注册表提供稳定 UUID 与生命周期，`(module, kind, source_id)` 唯一键保留原语义；旧 text 列继续可读，新写入双写，回填可分批、可 dry-run。

## 决策

采用 **选项 3**。

### 注册表

新增 `core.content_items`：

| 列 | 说明 |
| --- | --- |
| `id uuid PK` | 全局内容 ID，新写入与跨模块引用使用 |
| `module text` | 所属模块：`listening/reading/writing/guidance/speaking/core/...` |
| `kind text` | 模块内内容类型，如 `segment`、`document`、`prompt`、`activity_content` |
| `source_id text` | 原业务 ID/文本值；与 `module+kind` 组成稳定键 |
| `content_hash char(64)` | 可选内容指纹，用于去重/变更检测 |
| `is_legacy boolean` | 迁移回填的旧值标记；新写入为 false |
| `metadata jsonb` | 扩展信息 |
| `created_at/updated_at` | 生命周期时间 |

唯一约束 `(module, kind, source_id)`；`source_id` 与 `is_legacy` 建索引。

### 双写与兼容

- 9 张表各新增 `content_item_uuid uuid REFERENCES core.content_items(id) ON DELETE RESTRICT`：
  `core.activity_events`、`core.hint_states`、`core.onboarding_states`、`guidance.events`、`guidance.sessions`、`reading.events`、`writing.events`、`writing.item_usage`、`writing.sessions`。
- 原 `content_item_id text` 列保留至少一个版本周期；旧代码/旧进程继续只写 text，`content_item_uuid` 可空。
- 新写入路径先调用 `register_content_item()`（同事务，`ON CONFLICT (module, kind, source_id) DO UPDATE` 仅刷新 `updated_at` 并返回已有 UUID），再同时写 text 与 uuid；注册失败或 uuid 无法解析时整体回滚。
- 9 张表加一致性触发器：当 `content_item_uuid` 非空时，必须存在同 `source_id = content_item_id` 的注册表行，否则拒绝写入。旧进程不写 uuid 时不受影响。
- 迁移把 9 张表现有非空 text 值去重写入注册表，`is_legacy=true`，并回填对应 uuid；NULL 保持 NULL。

### 回填脚本

`scripts/backfill_content_items.py`：

- 默认 dry-run，只打印每张表待处理行数、distinct 值与样例映射，不写库；
- `--apply` 才写入，`--batch-size` 控制每批行数，按主键分批；
- 每批在同一事务内“注册缺失值 + 回填 uuid”，可重复执行；
- 支持 `--table` 限定单表，便于灰度。

## 兼容与回滚

- 迁移只加表、加可空列、加索引与触发器；旧进程的 INSERT/UPDATE 不涉及新列时照常工作。
- `downgrade()`：删除 9 张表的触发器与 `content_item_uuid` 列、删除 `core.content_items`。回滚会丢失新写入的 uuid 映射，但 text 列仍完整保留一个版本周期。
- 新代码在迁移前不能运行；部署顺序为“迁移 → 新代码 → 回填（可选）→ 旧代码下线”。

## 后果与限制

- 注册表是全局 UUID 命名空间，但唯一键按 `(module, kind, source_id)` 命名空间化；同一 segment 在 listening 与 writing 中可拥有不同注册行，跨模块聚合需按 `source_id` 或显式映射，不能假设一个 segment 只有一个 UUID。
- 2A 不删除 text 列，也不强制所有历史 NULL 值补注册；NULL 表示“未提供内容引用”，不是非法值。
- 触发器只校验 uuid 与 text 的一致性，不校验业务内容是否存在；内容生命周期（删除/归档）由各模块负责。
