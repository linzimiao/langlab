# v0.4 阅读数据模型：`reading` schema

> 状态：baseline · 最后校验：2026-12-06 · 负责人角色：数据/工程
> 范围：迁移 `0007_reading_pipeline` 引入的 10 张表，以及与 `core` / 听力对齐模型的关系。`public` 35 张应用表不变。
> 关联：`docs/architecture/v0.4-stage4-reading-pipeline.md`、`docs/architecture/multi-granularity-alignment.md`、`migrations/versions/0007_reading_pipeline.py`。

## 1. 总体关系

```text
segments / subtitle_versions / utterances / word_occurrences / core.alignment_units
        │
        ▼
reading.documents ──< reading.layers
        │
        ├──< reading.sentences ──< reading.tokens (faithful / clean / written)
        │                              │
        │                              ├──< reading.token_links (source → target)
        │                              ├──< reading.fold_group_members
        │                              └──< reading.paraphrase_units
        ├──< reading.fold_groups (parent_group_id 自引用树)
        ├──< reading.paraphrase_units
        ├──< reading.corrections (append-only overlay)
        └──< reading.events (append-only 遥测)
```

所有表都带 `document_id`，删除文档级联清理生成数据；`reading.events` 使用 `ON DELETE RESTRICT`，保留事件证据。时间统一为毫秒整数，`end > start`。

## 2. 表与约束

### 2.1 `reading.documents`

| 列 | 说明 |
| --- | --- |
| `id` | UUIDv5(`reading-document:{segment_id}:{generation_version}`) |
| `segment_id` | 指向 `segments`，与听力片段同源；`ON DELETE CASCADE` |
| `passage_id` | 既有阅读文章，可空 |
| `transcript_id` | 指向 `subtitle_versions`，可空 |
| `title` / `language` / `level` | 标题、语言、CEFR |
| `status` | `draft / published / archived` |
| `source_kind` | `bilibili_demo / import / editorial` |
| `source_url` / `license_status` / `license_note` | 来源与许可说明 |
| `generation_version` | 默认 `reading-rules-v1` |
| `stats` / `metadata` | jsonb 统计与生成元数据 |

约束：`UNIQUE (segment_id, generation_version)`。`updated_at` 由 `set_updated_at()` 触发器维护。

### 2.2 `reading.layers`

每文档每层一行，记录层状态、来源、生成器版本与统计。约束：`UNIQUE (document_id, layer)`；`layer IN (faithful, clean, written)`；`source IN (rule, gold, llm, human)`；`status IN (draft, published, archived)`。

### 2.3 `reading.sentences`

对齐到 `utterances` 与 `core.alignment_units` 的句级单元：`ordinal`、`speaker`、`start_ms`、`end_ms`、`faithful_text`、`clean_text`、`written_text`。约束：`UNIQUE (document_id, ordinal)`、`UNIQUE (id, document_id)`。

### 2.4 `reading.tokens`

三层 token 分别存行，共享稳定语义：

| 列 | 说明 |
| --- | --- |
| `layer` | `faithful / clean / written` |
| `ordinal` | 文档内层内序号；约束 `UNIQUE (document_id, layer, ordinal)` |
| `text` | 该层显示文本 |
| `normalized` | 归一化检索形式 |
| `source_token_id` | 指向忠实层 token（清洗/书面层） |
| `alignment_unit_id` / `word_occurrence_id` | 音频/视频锚点与词出现 |
| `start_ms` / `end_ms` | `[start, end)` 时间锚点 |
| `tone` / `stress` / `linking` / `syntax_depth` / `pause_after_ms` | 视觉与韵律标注 |
| `flags` | jsonb 数组（filler/repair/repetition 等） |
| `is_fold_leader` / `omitted` | 折叠组 leader 与默认隐藏 |
| `metadata` | jsonb，含折叠组 key、改写关系等 |

索引：`(document_id, layer, ordinal)`、`source_token_id`。

### 2.5 `reading.fold_groups` + `reading.fold_group_members`

- 组：`kind`（filler/self_repair/repetition/contraction/linking/weak_form/syntax）、`level`（token/phrase/chunk/sentence/clause/document）、`start_ms/end_ms`、`anchor_token_id`、`leader_token_id`、`label`、`expanded_text`、`default_collapsed`、`expand_mode`、`parent_group_id`（自引用树）。
- 成员：`(group_id, token_id, ordinal, role)`，`role IN (member, leader)`；`UNIQUE (group_id, ordinal)`。
- 约束：`parent_group_id <> id` 防自环（更深环由生成顺序与读取树构建保证）。

### 2.6 `reading.paraphrase_units`

| 列 | 说明 |
| --- | --- |
| `layer` | 固定 `written` |
| `scope` | `word / chunk / sentence` |
| `sentence_id` | 所属句 |
| `start_token_id` / `end_token_id` | 改写覆盖的忠实 token 范围 |
| `source_text` / `replacement_text` | 原文 / 替代 |
| `rationale` | 改写理由 |
| `register` | 书面语域 |
| `source` | `rule / gold / llm / human` |
| `confidence` | 0–1 |
| `status` | `draft / published / archived` |
| `version` | 生成版本 |
| `metadata` | jsonb，当前含 `applied` |

约束：`UNIQUE (document_id, scope, sentence_id, source_text, replacement_text)`。

### 2.7 `reading.token_links`

层间 token 关系：`source_token_id`、`target_token_id`、`source_layer`、`target_layer`、`relation`（`same / expand / omit / rewrite / paraphrase`）、`note`。约束：`UNIQUE (document_id, source_token_id, target_layer)`。

当前分布：

| 关系 | 数量 |
| --- | --- |
| faithful→clean: same | 623 |
| faithful→clean: expand | 64 |
| faithful→clean: omit | 14 |
| faithful→written: same | 585 |
| faithful→written: expand | 64 |
| faithful→written: rewrite | 20 |
| faithful→written: paraphrase | 17 |
| faithful→written: omit | 15 |

### 2.8 `reading.corrections`

append-only 人工校正：`layer (faithful/clean/written/all)`、`target_type (token/sentence/fold_group/paraphrase)`、`target_id`、`field`、`old_value`、`new_value`、`status (applied/rejected)`、`note`、`corrected_by`、`created_at`。没有 UPDATE/DELETE API；读取时按时间叠加到生成数据上。

### 2.9 `reading.events`

| 列 | 说明 |
| --- | --- |
| `seq` | identity，权威顺序 |
| `document_id` | 非空，`ON DELETE RESTRICT` |
| `session_id` / `anonymous_id` | 客户端会话与匿名身份 |
| `research_id` | 研究层关联，可空 |
| `client_event_id` | 8–80 字符；幂等键 |
| `event_type` | 8 种阅读事件 |
| `module_id` | 固定 `reading` |
| `content_item_id` / `annotation_id` | 研究字段 |
| `layer` / `fold_group_id` / `sentence_id` / `token_id` | 层与标注引用 |
| `position_ms` / `start_ms` / `end_ms` | 播放位置与 token 区间 |
| `payload` / `client_ts` / `created_at` | jsonb 与时间 |

约束：`UNIQUE (document_id, session_id, client_event_id)`；`CHECK (module_id = 'reading')`；`end_ms > start_ms`（若同时给出）。触发器 `trg_reading_events_immutable` 阻止 UPDATE/DELETE。

## 3. 生成与规模

Segment 01 当前种子结果：

| 指标 | 值 |
| --- | --- |
| 文档 | 1 |
| 层 | 3 |
| 句子 | 66 |
| 每层 token | 701（三层共 2103） |
| 可见 token | faithful 701 / clean 687 / written 669 |
| 折叠组 | 388（syntax 286、contraction 54、linking 21、weak_form 20、filler 6、self_repair 1） |
| 折叠组成员 | 1542 |
| token links | 1402 |
| 改写单元 | 26（word 10、chunk 11、sentence 5） |

## 4. 读写原则

1. **生成层不可变**：管线只替换同一 `(segment_id, generation_version)` 的生成行；校正单独 append。
2. **层内稳定 ID**：忠实层 token ID 作为跨层规范 ID；清洗/书面行通过 `source_token_id` 关联。
3. **同源时间锚点**：同一词在三个层的 `start_ms/end_ms` 相同，保证任何层点击 seek 一致。
4. **折叠组是视图语义**：隐藏只影响渲染，不删除 token；展开后仍可读到原词。
5. **事件不参与生成**：`reading.events` 只做遥测/研究，不反向修改文档或统计。

## 5. 迁移与回滚

- `alembic upgrade head` → `0007_reading_pipeline`；`alembic downgrade -1` 按依赖逆序删除 `reading` 10 表与触发器。
- 迁移不触碰 `public` 既有表结构；`reading.documents.segment_id`、`transcript_id`、`passage_id` 只新增外键引用。
- 测试库 `langlab_test` 由 `tests/conftest.py` 建表并运行 `scripts/reading_pipeline.py`，确保迁移与生成一致。

## 6. 已知限制

- `token_links` 每源 token/目标层一行，无法直接表达一对多展开的同层多 token；渲染时以层 token 行的 `source_token_id` 为主。
- `corrections` 无自动冲突检测；同一字段多次校正按 `created_at` 最后一条生效。
- `events` 未分区，长期增长需归档策略。
- jsonb `metadata` 是生成器内部结构，不作为稳定外部契约；稳定字段在显式列中。
