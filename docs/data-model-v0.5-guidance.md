# v0.5 数据模型：引导 schema（guidance）

> 状态：implemented · 最后校验：2026-12-06 · 负责人角色：数据/工程
> 范围：只覆盖 v0.5 阶段 5 的引导会话、冻结上下文、消息、提示、知识条目、证据链接、反馈与事件。写作输出、云 LLM、多语言内容翻译不在本轮。
> 关联：`migrations/versions/0008_guidance_foundation.py`、`api/domains/guidance/schemas.py`、`api/domains/guidance/service.py`、`data/guidance/knowledge_seed.json`、`docs/architecture/v0.5-stage5-guidance.md`。

## 1. 边界与规模

- 迁移 `0008_guidance_foundation`，`down_revision=0007_reading_pipeline`；`down_revision` 链完整，`alembic upgrade head` 后为 `0008_guidance_foundation (head)`。
- 新增 `guidance` schema 7 张表；`public` 仍为 35 张应用表，未改动既有 35 表与 `LICENSE`。
- 种子知识库 28 条：word 11、chunk 7、phenomenon 5、grammar 3、structure 2；confidence 为 high 24、medium 3、uncertain 1；共 162 条 `evidence_links`。
- 所有业务表主键为 UUID；时间字段为 `timestamptz`；JSON 字段为 `jsonb`；枚举值用 `CHECK` 约束，避免无效状态落库。

## 2. 表结构

### 2.1 `guidance.sessions`

一次引导会话对应一个模块 + 素材 + 冻结上下文。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK，默认 `gen_random_uuid()` |
| `user_id` | uuid | 可空，`users(id) ON DELETE SET NULL` |
| `anonymous_id` | uuid | 匿名学习者；与 `client_session_id` 组成幂等键 |
| `client_session_id` | text | 8–120；前端一次初始化生成 |
| `module_id` | text | `listening` / `reading` / `speaking` |
| `content_item_id` | text | 阅读文档 ID / 听力片段 ID / 口语片段 ID |
| `language` | text | `zh` / `en`，默认 `zh` |
| `context` | jsonb | 冻结快照，见第 3 节 |
| `context_hash` | text | 规范化 JSON 的 SHA256；用于复现与审计 |
| `hints_enabled` | boolean | 默认 true；可关闭主动提示 |
| `status` | text | `active` / `ended` |
| `last_active_at` / `ended_at` / `created_at` | timestamptz | 活动时间、结束时间、创建时间 |

约束与索引：

- `UNIQUE (anonymous_id, client_session_id)`：同一匿名会话重复创建返回同一条记录。
- `idx_guidance_sessions_module_time (module_id, created_at DESC)`。
- `idx_guidance_sessions_anon_time (anonymous_id, created_at DESC) WHERE anonymous_id IS NOT NULL`。

### 2.2 `guidance.messages`

用户提问、助手回答与系统消息。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `session_id` | uuid | `sessions(id) ON DELETE CASCADE` |
| `role` | text | `user` / `assistant` / `system` |
| `intent` | text | `ask` / `map` / `explain` / `research` / `hint` / `feedback` / `system` |
| `content` | text | 回复正文；确定性规则生成 |
| `language` | text | `zh` / `en` |
| `anchor` | jsonb | 消息对应的锚点 |
| `context_snapshot` | jsonb | 该条消息冻结时的完整快照 |
| `knowledge_entry_id` | uuid | 可空，关联知识条目 |
| `hint_id` | uuid | 可空，预留提示关联 |
| `client_message_id` | text | 8–120，幂等键 |
| `created_at` | timestamptz | 创建时间 |

约束与索引：`UNIQUE (session_id, client_message_id)`；`idx_guidance_messages_session_time (session_id, created_at)`。

### 2.3 `guidance.hints`

系统主动提示或用户触发的提示。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `session_id` | uuid | `sessions(id) ON DELETE CASCADE` |
| `kind` | text | `replay` / `pause` / `low_score` / `skip` / `confusion` |
| `trigger` | text | `user` / `proactive` |
| `prompt` | text | 提示文案；不打断播放 |
| `anchor` | jsonb | 锚点快照 |
| `actions` | jsonb | `accept` / `later` / `ignore` / `dismiss` |
| `status` | text | `shown` / `accepted` / `ignored` / `later` / `dismissed` |
| `dedupe_key` | text | 默认 `kind:anchor_id`，同会话内去重 |
| `knowledge_entry_id` | uuid | 可空，关联知识条目 |
| `created_at` / `responded_at` | timestamptz | 创建与响应时间 |

约束与索引：`UNIQUE (session_id, dedupe_key)`；`idx_guidance_hints_session_time (session_id, created_at DESC)`。

提示策略：同一锚点只出现一次；已忽略/不再提示的锚点不会重新弹出；主动提示有 60 秒冷却与每会话最多 8 条上限；`hints_enabled=false` 时返回 `disabled`。

### 2.4 `guidance.knowledge_entries`

带来源与置信度的知识条目。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `term` / `term_key` | text | 显示词条 / 规范化检索键 |
| `type` | text | `word` / `chunk` / `grammar` / `phenomenon` / `structure` |
| `language` | text | 默认 `en` |
| `pronunciation` | text | 可空，IPA |
| `definitions` | jsonb | 多义项数组；按语言取用 |
| `morphology` | jsonb | 词根、前缀、后缀、拆解 |
| `word_family` | jsonb | 词族 |
| `etymology` | jsonb | `origin` / `note` / `status`；无可靠资料时 `status=uncertain` |
| `synonyms` / `antonyms` | jsonb | 同义词 / 反义词 |
| `register_culture` | jsonb | 语域与文化说明 |
| `usage_examples` | jsonb | 例句与翻译 |
| `sources` | jsonb | 词典/词源/公开资料；每条含 label 与可选 URL |
| `confidence` | text | `high` / `medium` / `low` / `uncertain` |
| `notes` | text | 可空，人工备注 |
| `created_at` / `updated_at` | timestamptz | 更新时间由 `set_updated_at()` 触发器维护 |

约束与索引：`UNIQUE (term_key, type, language)`；`idx_guidance_knowledge_type (type, confidence)`。

置信度规则：

- 释义、词根、词族、同反义词、例句与来源能相互印证时标 `high`。
- 词源只到词根/借词层、缺少一手词源条目时标 `medium`。
- 拼写/来源存在争议时标 `low`。
- 词源无法核实时不写具体来源，明确标 `uncertain`，并在 UI 显示「资料不足，标为不确定，不编造」。示例：`rainmaker`，`etymology.status=partly_uncertain`。

### 2.5 `guidance.evidence_links`

知识条目与学习材料的证据链接。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `knowledge_entry_id` | uuid | `knowledge_entries(id) ON DELETE CASCADE` |
| `source_type` | text | `reading_sentence` / `listening_cue` / `speaking_unit` / `alignment_unit` |
| `source_id` | uuid | 来源句/单元 ID |
| `anchor` | jsonb | 锚点信息 |
| `relation` | text | `example` / `definition` / `contrast` / `pronunciation` / `syntax` |
| `created_at` | timestamptz | 创建时间 |

约束与索引：`UNIQUE (knowledge_entry_id, source_type, source_id)`；`idx_guidance_evidence_source (source_type, source_id)`。

关联查询使用 `source_id::text = ANY(:ids)`，兼容前端 token 锚点的非 UUID 字符串 ID；不会因为 `t1` 这类 token ID 触发 `uuid` 转换异常。

### 2.6 `guidance.feedback`

对解释、提示、知识卡片的反馈。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `session_id` | uuid | `sessions(id) ON DELETE CASCADE` |
| `message_id` / `hint_id` / `knowledge_entry_id` | uuid | 可空，至少一个目标 |
| `rating` | text | `useful` / `not_useful` |
| `reason` | text | 可空 |
| `created_at` | timestamptz | 创建时间 |

索引：`idx_guidance_feedback_session_time (session_id, created_at DESC)`。反馈写入时同时写一条 `event_type='feedback'` 的引导事件，事件带知识条目与置信度（若有）。

### 2.7 `guidance.events`

只增的引导遥测事件。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `session_id` | uuid | `sessions(id) ON DELETE CASCADE` |
| `anonymous_id` | uuid | 匿名标识 |
| `client_event_id` | text | 8–80，幂等键 |
| `event_type` | text | 12 类：session_open/close、message_user/assistant、hint_shown/action、feedback、knowledge_open、language_switch、tab_view、anchor_open、ask_submit |
| `module_id` | text | 默认 `guidance` |
| `content_item_id` | text | 素材 ID |
| `annotation_id` | text | 锚点/标注 ID |
| `trigger` | text | `user` / `proactive` |
| `knowledge_entry_id` | uuid | 可空 |
| `confidence` | text | 可空；有知识条目时写 high/medium/low/uncertain |
| `payload` | jsonb | 事件附加信息 |
| `created_at` | timestamptz | 创建时间 |

约束与索引：`UNIQUE (session_id, client_event_id)`；`idx_guidance_events_session_time (session_id, created_at DESC)`；`idx_guidance_events_module_time (module_id, created_at DESC)`；`BEFORE UPDATE OR DELETE` 触发器 `trg_guidance_events_immutable` 调用 `forbid_mutation()`，禁止改写与删除。

## 3. 冻结上下文快照

`context` 的结构：

```json
{
  "module_id": "reading",
  "content_item_id": "<document uuid>",
  "title": "开场与“好销售员”的特质",
  "language": "zh",
  "frozen_at": "2026-12-06T10:56:00+00:00",
  "content": {
    "segment_id": "<segment uuid>",
    "duration_ms": 224000,
    "sentence_count": 66,
    "level": "B1",
    "source_url": "https://www.bilibili.com/video/BV...",
    "license_status": "unknown_public",
    "license_note": "...",
    "non_commercial_demo": true
  },
  "anchor": {
    "type": "token",
    "id": "t103",
    "text": "commitment",
    "sentence_id": "f0c9...",
    "ordinal": 9,
    "start_ms": 26180,
    "end_ms": 28520,
    "annotation_id": "t103",
    "metadata": {}
  },
  "layer": "faithful",
  "fold_state": {"faithful": ["fold-1"]},
  "last_attempt": {"score": 58.0, "dimension": "prosody", "attempt_id": "a1"},
  "learner": {"goal": "sales English", "interests": ["sales"], "level": "B1"},
  "user_id": null,
  "anonymous_id": "..."
}
```

- 快照在创建会话时生成；`PATCH` 修改锚点、层级、折叠状态、最近尝试或学习者信息时重建，并重新计算 `context_hash`。
- 仅切换语言时更新 `language` 与 `context_hash`，保留锚点与折叠状态。
- 每条消息另存一份 `context_snapshot`，用于复现「当时为什么给这条建议」，不依赖后续会话状态。

## 4. 迁移与验证

```bash
DATABASE_URL=postgresql:///langlab python3 -m alembic upgrade head
python3 scripts/seed_guidance.py
python3 -m pytest -q tests/test_guidance_api.py
```

验证点：

- `alembic current` = `0008_guidance_foundation (head)`。
- 知识库 28 条、evidence 162 条、类型覆盖 word/chunk/grammar/phenomenon/structure。
- 至少一条 `uncertain`（rainmaker）且 `etymology.status=partly_uncertain`。
- 事件只增：`UPDATE guidance.events` 被触发器拒绝。
- 非 UUID token 锚点不触发数据库类型错误。
