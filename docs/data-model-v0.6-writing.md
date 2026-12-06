# v0.6 数据模型：写作 schema（writing）

> 状态：implemented · 最后校验：2026-12-06 · 负责人角色：数据/工程
> 范围：只覆盖 v0.6 阶段 6 的写作任务扩展、会话、草稿、修订、尝试、反馈、条目复用与事件。云 LLM、语法批改、口语输出评分不在本轮。
> 关联：`migrations/versions/0009_writing_studio.py`、`api/domains/writing/schemas.py`、`api/domains/writing/service.py`、`api/domains/writing/metrics.py`、`docs/architecture/v0.6-stage6-writing.md`。

## 1. 边界与规模

- 迁移 `0009_writing_studio`，`down_revision=0008_guidance_foundation`；`alembic upgrade head` 后为 `0009_writing_studio (head)`。
- `writing` schema 共 8 张表：既有 `prompts`（扩展任务字段）+ 新增 `sessions`、`drafts`、`revisions`、`attempts`、`feedback`、`item_usage`、`events`。
- `public` 仍为 35 张应用表，未改动既有 35 表与 `LICENSE`。
- 种子任务 9 条；数据库另保留 1 条历史复述提示。任务生成写入 `source='rule'`，不覆盖已有种子。
- 所有业务表主键为 UUID；时间字段为 `timestamptz`；JSON 字段为 `jsonb`；枚举值用 `CHECK` 约束。

## 2. 表结构

### 2.1 `writing.prompts`（既有表扩展）

任务定义与 rubric。

| 新增字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `difficulty` | text | `word` / `short` / `paragraph` / `full` |
| `goal` | text | 可空，学习目标 |
| `interests` | text[] | 默认 `{}`，兴趣线索 |
| `target_items` | jsonb | 默认 `[]`，目标表达（文本、例句、来源模块/素材/锚点、类型） |
| `instructions_zh` | text | 中文任务指令；与 `prompt` 同文 |
| `source` | text | 默认 `seed`；可选 `seed` / `rule` / `human` |
| `generator_version` | text | 规则生成版本，当前 `writing-rules-v1` |
| `metadata` | jsonb | 默认 `{}`，生成参数、兴趣关键词、目标数量 |

既有字段 `title`、`prompt`、`genre`、`level`、`source_segment_id`、`rubric`、`status`、`created_at` 保留；`rubric` 记录 `mode=rules`、`metric_version`、`word_range`、`target_items`、`not_graded`。

### 2.2 `writing.sessions`

一次写作会话对应一个任务与一份草稿。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK，默认 `gen_random_uuid()` |
| `user_id` | uuid | 可空，`users(id) ON DELETE SET NULL` |
| `anonymous_id` | uuid | 匿名学习者；与 `client_session_id` 组成幂等键 |
| `client_session_id` | text | 8–120；前端一次初始化生成 |
| `prompt_id` | uuid | `prompts(id) ON DELETE RESTRICT` |
| `content_item_id` | text | 可空，关联素材 |
| `goal` / `interests` | text / text[] | 学习目标与兴趣快照 |
| `context` | jsonb | 会话上下文，默认 `{}` |
| `status` | text | `active` / `completed` / `abandoned` |
| `started_at` / `last_active_at` / `ended_at` | timestamptz | 开始、最近活动、结束 |
| `created_at` / `updated_at` | timestamptz | 更新时间由 `set_updated_at()` 触发器维护 |

约束与索引：

- `UNIQUE (anonymous_id, client_session_id)`：同一匿名会话重复创建返回同一条记录。
- `CHECK (user_id IS NOT NULL OR anonymous_id IS NOT NULL)`：必须能归属到用户或匿名 ID。
- `CHECK (ended_at IS NULL OR ended_at >= started_at)`。
- `idx_writing_sessions_prompt_time (prompt_id, created_at DESC)`、`idx_writing_sessions_anon_time (anonymous_id, created_at DESC) WHERE anonymous_id IS NOT NULL`。

### 2.3 `writing.drafts`

会话当前草稿，一个会话一份。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `session_id` | uuid | `sessions(id) ON DELETE CASCADE`，`UNIQUE` |
| `prompt_id` | uuid | `prompts(id) ON DELETE RESTRICT` |
| `version` | integer | 当前修订版本，≥1 |
| `content` | text | 正文，默认空串 |
| `word_count` | integer | 英文词数，≥0 |
| `status` | text | `draft` / `submitted` / `archived` |
| `metrics` | jsonb | 最近一次计算的指标 |
| `created_at` / `updated_at` | timestamptz | 更新时间由触发器维护 |

### 2.4 `writing.revisions`

不可变修订快照。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `draft_id` | uuid | `drafts(id) ON DELETE CASCADE` |
| `version` | integer | 从 1 递增 |
| `content` | text | 快照正文 |
| `word_count` | integer | 英文词数 |
| `diff` | jsonb | 词级前后对比：词数、增删词数、变化比例、前 40 个增删词 |
| `metrics` | jsonb | 保存时计算的指标快照 |
| `note` | text | 可空，用户备注 |
| `created_at` | timestamptz | 创建时间 |

约束与索引：`UNIQUE (draft_id, version)`；`idx_writing_revisions_draft_time (draft_id, version DESC)`；`BEFORE UPDATE OR DELETE` 触发器 `trg_writing_revisions_immutable` 调用 `forbid_mutation()`。

### 2.5 `writing.attempts`

一次评估绑定一个修订。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `session_id` | uuid | `sessions(id) ON DELETE CASCADE` |
| `prompt_id` | uuid | `prompts(id) ON DELETE RESTRICT` |
| `draft_id` | uuid | `drafts(id) ON DELETE CASCADE` |
| `revision_id` | uuid | `revisions(id) ON DELETE RESTRICT` |
| `status` | text | 固定 `evaluated` |
| `metric_version` | text | 当前 `writing-metrics-1.0` |
| `metrics` | jsonb | 完整指标、检查项、公式说明、目标命中/缺失 |
| `target_coverage` | numeric(5,4) | 0–1，可空 |
| `created_at` | timestamptz | 创建时间 |

约束与索引：`UNIQUE (draft_id, revision_id)` 保证同一修订重复评估幂等；`idx_writing_attempts_session_time (session_id, created_at DESC)`；只增触发器 `trg_writing_attempts_immutable`。

### 2.6 `writing.feedback`

规则反馈与用户处理状态。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `attempt_id` | uuid | `attempts(id) ON DELETE CASCADE` |
| `draft_id` | uuid | `drafts(id) ON DELETE CASCADE` |
| `code` | text | `native_ratio_high` / `target_coverage_low` / `repetition` / `short_sentences` / `spelling` / `stretch` |
| `severity` | text | `info` / `warn` |
| `message` | text | 现象描述 |
| `suggestion` | text | 可执行建议 |
| `evidence` | jsonb | 触发依据（数值、缺失项、重复词等） |
| `metric` | text | 关联指标名，可空 |
| `status` | text | `active` / `accepted` / `dismissed` |
| `created_at` / `responded_at` | timestamptz | 创建与处理时间 |
| `updated_at` | timestamptz | 触发器维护 |

约束与索引：`UNIQUE (attempt_id, code)`；`idx_writing_feedback_draft_status (draft_id, status, created_at DESC)`。

### 2.7 `writing.item_usage`

草稿对已学词/块/句的复用记录。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `session_id` | uuid | `sessions(id) ON DELETE CASCADE` |
| `draft_id` | uuid | `drafts(id) ON DELETE CASCADE` |
| `attempt_id` | uuid | 可空，`attempts(id) ON DELETE SET NULL` |
| `source_module` | text | `listening` / `reading` / `speaking` |
| `content_item_id` | text | 来源素材 ID |
| `anchor_id` | text | 来源词/块/句锚点 |
| `item_type` | text | `word` / `chunk` / `sentence` |
| `text` | text | 条目原文，1–1000 字符 |
| `normalized` | text | 规范化文本，1–1000 字符 |
| `used` | boolean | 正文是否命中 |
| `count` | integer | 插入次数，≥0 |
| `metadata` | jsonb | 附加信息 |
| `created_at` / `updated_at` | timestamptz | 更新时间由触发器维护 |

约束与索引：

- `UNIQUE (draft_id, source_module, content_item_id, anchor_id, normalized)`：重复插入幂等，只累加 `count`。
- `idx_writing_item_usage_draft (draft_id, source_module, used)`。
- 评估时按 `position(' ' || normalized || ' ' IN content) > 0` 批量更新 `used`，并写入 `attempt_id`。

### 2.8 `writing.events`

只增写作遥测事件。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `seq` | bigint | `GENERATED ALWAYS AS IDENTITY UNIQUE`，权威顺序 |
| `session_id` | uuid | `sessions(id) ON DELETE CASCADE` |
| `anonymous_id` | uuid | 匿名标识 |
| `client_event_id` | text | 8–80，幂等键 |
| `event_type` | text | 11 类：session_open/session_end/prompt_generate/prompt_select/item_insert/draft_save/revision_save/evaluate/feedback_action/source_jump/metric_view |
| `module_id` | text | 固定 `writing` |
| `content_item_id` | text | 素材 ID，可空 |
| `annotation_id` | text | 锚点/标注 ID，可空 |
| `prompt_id` | uuid | 可空，任务 ID |
| `draft_id` | uuid | 可空，草稿 ID |
| `metric_version` | text | 可空，指标版本 |
| `payload` | jsonb | 事件附加信息 |
| `created_at` | timestamptz | 创建时间 |

约束与索引：`UNIQUE (session_id, client_event_id)`；`idx_writing_events_session_time (session_id, created_at DESC)`；`idx_writing_events_prompt_time (prompt_id, created_at DESC)`；`BEFORE UPDATE OR DELETE` 触发器 `trg_writing_events_immutable` 拒绝改写与删除。

## 3. 指标与事件字段

`attempts.metrics` / `revisions.metrics` / `drafts.metrics` 的公共结构：

```json
{
  "metric_version": "writing-metrics-1.0",
  "word_count": 42,
  "cjk_chars": 33,
  "token_count": 75,
  "native_ratio": 0.44,
  "sentence_count": 6,
  "avg_sentence_length": 7.0,
  "ttr": 0.5238,
  "msttr": 0.5238,
  "clause_markers": 3,
  "clause_markers_per_sentence": 0.5,
  "target_coverage": 0.6667,
  "target_matched": ["sales process", "B2B sales coach"],
  "target_missing": [{"text": "Fortune 500 companies", "example": "..."}],
  "target_total": 3,
  "repeated": [{"word": "sales", "count": 4, "synonyms": []}],
  "adjacent_repeats": [],
  "spelling": [],
  "checks": [{"code": "native_ratio_high", "severity": "warn", "detail": "..."}],
  "explanations": [{"metric": "native_ratio", "label": "母语占比", "formula": "...", "note": "..."}]
}
```

指标只由 `api/domains/writing/metrics.py` 计算，版本固定为 `writing-metrics-1.0`；调整公式或阈值必须升级版本，避免历史尝试失去可解释性。

事件 payload 约定：

- `item_insert`：`item_type`、`text`、`normalized`、`count`、`source_module`；
- `draft_save` / `revision_save`：`version`、`word_count`、`created_revision`；
- `evaluate`：`attempt_id`、`revision_id`、`target_coverage`、`word_count`；
- `feedback_action`：`feedback_id`、`action`、`code`；
- `source_jump`：目标模块、素材、锚点、条目类型；
- 所有自动事件带 `metric_version`（适用时）。

## 4. 迁移与验证

```bash
DATABASE_URL=postgresql:///langlab python3 -m alembic upgrade head
python3 scripts/seed_writing.py
python3 -m pytest -q tests/test_writing_api.py
```

验证点：

- `alembic current` = `0009_writing_studio (head)`。
- `writing` schema 8 张表；`writing.prompts` 新列存在，种子 9 条 + 历史复述 1 条。
- 草稿保存生成修订；重复评估同一修订返回同一 attempt，不重复插入。
- `UPDATE writing.revisions` / `writing.attempts` / `writing.events` 被触发器拒绝。
- 重复插入同一条目只增加 `count`，复用率分母不变。
- 事件 `(session_id, client_event_id)` 重复提交返回 duplicate，不重复落库。
