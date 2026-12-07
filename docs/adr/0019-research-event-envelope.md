# ADR 0019 · 模块事件统一研究信封双写（listening 先行）

- 状态：accepted
- 日期：2026-12-07
- 决策者角色：工程负责人（用户已确认推荐方案）
- 关联：ADR 0011、ADR 0018、`docs/data-model.md`、迁移 `0016_envelope_lexicon (文件 0016_research_envelope_lexicon.py)`

## 背景

`core.activity_events` 是跨模块研究分析的信封表，但当前只有 speaking 87 条与 subtitles 55 条。listening 的 2782 条事件只存在 `listening.events`，字段（`level/position_ms/alignment_unit_id/...`）与统一信封不一致，跨模块按 module/experiment/content 聚合时听力数据完全缺席。

模块表仍然是业务明细的权威来源；统一信封不能反过来成为 listening 的唯一写入目标，否则会破坏现有查询与旧进程。

## 选项

1. **只建视图**：把 `listening.events` 映射成统一列。改动小，但无法补 `research_id` 之外的实验字段，也无法在写入时保证一致性；跨表聚合仍需联合查询。
2. **模块表迁到统一信封**：以 `core.activity_events` 为唯一表。破坏模块查询与旧进程，回滚成本高。
3. **模块表保留为权威 + 同事务双写统一信封**：listening 写入路径在同一事务内追加一条 `core.activity_events`；历史不回填；新增对账脚本与失败告警。

## 决策

采用 **选项 3**，2B 先覆盖 listening 的新事件。

### 字段映射

| listening.events | core.activity_events |
| --- | --- |
| `session_id` | `session_id` |
| `client_event_id` | `client_event_id`（与 `module_id='listening'` 组成唯一键） |
| `event_type` | `event_type`（迁移 0016 扩展允许的听力事件类型） |
| `segment_id::text` | `content_item_id` |
| `research_id` | `research_id` |
| `client_ts` | `client_ts` |
| `alignment_unit_id::text` | `annotation_id` |
| `content_version_id`（新增列） | `content_version_id` |
| `payload` + 听力上下文字段 | `payload`（`listening` 子对象保存 `level/position_ms/start_ms/end_ms/playback_rate/loop_count/subtitle_mode/level_mode/reason_code`） |
| — | `schema_version='1.0'`、`module_id='listening'`、`experiment_id/variant/model_version=NULL` |

`content_item_uuid` 由 2A 的 `core.content_items` 按 `(module='listening', kind='segment', source_id=segment_id)` 注册；`content_version_id` 逻辑指向 `core.alignment_versions.id`（有 `alignment_unit_id` 时取该单元所属版本，否则取事件发生时的最新版本），不做外键以保持事件行只追加。

### 双写与失败策略

- `listening.events` 先写入，并设置 `envelope_version=1` 标记“应已双写”；历史行保持 `NULL`，2B 不回填 2782 条历史事件。
- 同一事务内写 `core.activity_events`；每条事件使用 SAVEPOINT：信封写入失败只回滚该 SAVEPOINT，模块事件保留并返回成功，同时记录 error 日志与 `client_event_id`。这样“双写失败不丢主事件”，且失败可由对账脚本发现。
- 重复事件由 `listening.events(session_id, client_event_id)` 与 `core.activity_events(module_id, session_id, client_event_id)` 双重去重；模块行重复时不重复写信封。
- `scripts/reconcile_activity_events.py` 按 `envelope_version=1` 比对：
  - `missing`：新模块事件没有 core 副本；
  - `mismatched`：`event_type/research_id/content_item_id/content_version_id/annotation_id/client_ts/content_item_uuid` 与模块行不一致；
  - `core_only`：core 中 listening 行找不到对应模块事件；
  - 历史 `envelope_version IS NULL` 单独计数，不计入差异。
- `verify.sql` 增加同样的缺副本/字段差异断言；健康检查继续跑对账脚本的只读查询。

### 兼容与回滚

- 迁移只加列、加索引、扩展 `event_type` 白名单，不改模块表已有列；旧进程写入不带 `envelope_version` 的行仍然合法，只是不会被对账视为新事件。
- 旧进程读取 `listening.events`、`core.activity_events` 的现有字段不受影响。
- `downgrade()` 删除 core 中 `module_id='listening'` 的副本（模块表仍是权威），再恢复原 `event_type` 白名单并删除新增列；不会删除模块事件。
- 需要逐步扩大模块时，继续复用 `envelope_version` 与对账脚本；`core` 暂不作为唯一权威源。

## 后果与限制

- 新 listening 事件写入多一次 registry upsert 与 core insert；批量事件按条执行 SAVEPOINT，当前批量上限 100，写入放大可接受。
- 历史 2782 条仍只能从模块表分析；回填时间窗与是否以 core 为权威源需另行决策。
- 双写失败只保证主事件不丢，不保证 core 副本最终一致；需要靠日志告警与对账脚本补偿。
- 2B 只覆盖 listening；reading/writing/guidance 的同类双写留待后续模块。
