# 数据模型 v0.3：六模块、语言包与输出组合

> 状态：partial implementation · 最后校验：2026-12-06 · 负责人角色：数据负责人
> 阶段 0–3 已落地 `core.activity_events` 与 `speaking` 5 张评分表（迁移 `0004`、`0005`）；其余语言/字幕/阅读/引导/输出结构仍为设计稿，尚未建表。v0.2 结构见 `docs/data-model-v0.2.md`。
> 关联：`docs/architecture/v0.3-module-architecture.md`、`docs/architecture/domain-api-contracts-v0.3.md`、`docs/architecture/v0.3-stage3-implementation.md`。

## 0. 结论

v0.3 在 v0.2 的 `public + core + listening/speaking/reading/writing` 之上，规划新增并已部分落地：

- **已落地（阶段 0–3）**：跨六模块 append-only 事件账本 `core.activity_events`；口语目标、尝试、四维评分、反馈与学习动作 5 张表。
- **待实现（设计稿）**：平台语言层；学习者与输出层；跨字幕/阅读折叠组；字幕 schema；阅读增量；引导 schema。

原设计约 **29 张新表 + 8 个字段增量**；当前实际落地 6 张新表（1 事件 + 5 口语），均已通过 `0004`、`0005` 迁移。`public` 35 张应用表一张不删、不改名。

## 1. 设计原则

| 原则 | 做法 |
| --- | --- |
| 唯一 owner | 每张表只属于一个 schema；跨模块只存 ID 或读 `core` 契约 |
| 语言标签 | 所有内容/会话带 BCP-47 `language_tag`；核心表不出现“英语专用列” |
| 只增不删 | 旧列保留；新列可空/有默认值；迁移可 downgrade |
| 时间毫秒 | 对齐、字幕、评分区间统一 `start_ms/end_ms` 半开区间 |
| 分数与证据分离 | 总分/维度分是数值；证据、模型版本、置信度放 JSONB/独立列 |
| 幂等优先 | 事件、采纳、评分提交都带客户端 ID；数据库唯一约束去重 |
| 匿名优先 | 所有学习者数据支持 `anonymous_id`；登录后关联 `user_id` |
| 多态弱引用 | `item_id`、`context_id` 等跨类型引用只存 ID，不建跨 schema 外键链 |
| 版本快照 | 语言包、评分 rubric、字幕文档、引导上下文带版本，历史可复现 |
| 隐私最小化 | 默认不存原始录音；不存邮箱/IP/自由文本中的个人信息 |

## 2. Schema 与归属

| schema | owner | v0.3 内容 | 写入方 |
| --- | --- | --- | --- |
| `public` | 遗留 | 35 张旧表；只加 `language_tag` 列 | 旧接口/回填脚本 |
| `core` | 平台内核 | v0.2 3 表 + 7 视图；v0.3 新增 11 张平台表 | 平台服务 |
| `listening` | 听力 | v0.2 4 表 | 听力模块 |
| `speaking` | 口语 | v0.2 1 表 + 5 张新表（已落地） | 口语模块 |
| `reading` | 阅读 | v0.2 2 表 + 5 张新表 | 阅读模块 |
| `writing` | 写作 | v0.2 2 表；字段增量 | 写作模块 |
| `subtitles` | 字幕 | 3 张新表 | 字幕模块 |
| `guidance` | 引导 | 6 张新表 | 引导模块 |

> `core` 的 11 张新表：`languages`、`language_packs`、`learner_languages`、`topics`、`learner_topics`、`learner_items`、`output_drafts`、`output_draft_items`、`fold_groups`、`fold_group_members`、`activity_events`。

## 3. 实体关系图

```mermaid
erDiagram
  core_languages ||--o{ core_language_packs : "has versions"
  core_languages ||--o{ core_learner_languages : "tagged"
  users ||--o{ core_learner_languages : "owns"
  core_topics ||--o{ core_learner_topics : "interest/goal"
  core_topics ||--o{ core_output_drafts : "drives"
  core_output_drafts ||--o{ core_output_draft_items : "contains"
  core_learner_items ||--o{ core_output_draft_items : "reused by"
  core_fold_groups ||--o{ core_fold_group_members : "contains"
  subtitles_documents ||--o{ subtitles_tokens : "contains"
  subtitles_documents ||--o{ subtitles_preferences : "preferred"
  reading_documents ||--o{ reading_lines : "contains"
  reading_lines ||--o{ reading_annotations : "annotates"
  reading_documents ||--o{ reading_rewrites : "has"
  reading_rewrites ||--o{ reading_rewrite_spans : "maps"
  speaking_segments ||--o{ speaking_attempts : "target of"
  speaking_attempts ||--o{ speaking_attempt_scores : "scored"
  speaking_attempts ||--o{ speaking_feedback_items : "feedback"
  speaking_attempts ||--o{ speaking_attempt_actions : "actions"
  guidance_sessions ||--o{ guidance_turns : "contains"
  guidance_sessions ||--o{ guidance_suggestions : "suggests"
  guidance_turns ||--o{ guidance_feedback : "rated"
  guidance_suggestions ||--o{ guidance_feedback : "rated"
```

说明：

- `core_output_draft_items.source_item_id` 逻辑引用 `core.learner_items`，不建多态外键。
- `core_fold_group_members.member_id` 可指向 `subtitles.tokens`、`reading.annotations` 或阅读 span，按 `member_type` 解释。
- `guidance_feedback` 的 `turn_id` 与 `suggestion_id` 二选一；用 CHECK 约束。
- `speaking_attempts`、`reading_documents`、`guidance_sessions` 通过 ID 关联 `core`，不建跨 schema 外键链。

## 4. 平台语言层

### 4.1 `core.languages`

| 列 | 类型 | 约束/说明 |
| --- | --- | --- |
| `tag` | text PK | BCP-47，小写规范形式，如 `en`、`zh`、`zh-hant` |
| `label_native` | text | 该语言的自称，如“中文”“English” |
| `label_en` | text | 英文名，便于管理 |
| `script` | text | ISO 15924，如 `Latn`、`Hani`、`Arab` |
| `direction` | text | `ltr` / `rtl` |
| `is_active` | boolean | 是否在切换器出现 |
| `metadata` | jsonb | 颜色/字体建议等非结构信息 |
| `created_at` | timestamptz | 默认 `now()` |

索引：`(is_active, tag)`。种子：`en`、`zh`；`zh-hant` 可通过回退到 `zh` 复用。

### 4.2 `core.language_packs`

| 列 | 类型 | 约束/说明 |
| --- | --- | --- |
| `id` | uuid PK | 语言包版本 |
| `language_tag` | text FK → `core.languages` | RESTRICT |
| `version` | text | semver，如 `1.0.0` |
| `status` | text | `draft` / `active` / `deprecated` |
| `manifest` | jsonb | 入口、能力、回退、脚本方向、校验和 |
| `capabilities` | text[] | `tokenize`、`phonology`、`morphology`、`syntax`、`prosody`、`assessment`、`ui` |
| `checksum` | text | 包内容 SHA-256，防篡改 |
| `created_at` | timestamptz | 默认 `now()` |

约束：`UNIQUE (language_tag, version)`；`CHECK (version ~ '^[0-9]+\.[0-9]+\.[0-9]+')` 可在应用层校验。索引：`(language_tag, status)`。

### 4.3 `core.learner_languages`

| 列 | 类型 | 约束/说明 |
| --- | --- | --- |
| `id` | uuid PK | 记录 |
| `user_id` | uuid FK → `users` | 可空；与 `anonymous_id` 二选一 |
| `anonymous_id` | uuid | 可空；浏览器匿名 ID |
| `language_tag` | text FK → `core.languages` | 语言 |
| `role` | text | `native` / `known` / `target` |
| `priority` | int | 越小越优先，默认 100 |
| `proficiency` | text | `A1`–`C2` / `native` / `unknown` |
| `is_active` | boolean | 当前目标语言为 true |
| `source` | text | `self_report` / `placement` / `import` |
| `created_at` / `updated_at` | timestamptz | 更新时间由触发器维护 |

约束：

- `CHECK ((user_id IS NOT NULL) <> (anonymous_id IS NOT NULL))`；
- `CHECK (role IN ('native','known','target'))`；
- `UNIQUE (user_id, language_tag, role)`、`UNIQUE (anonymous_id, language_tag, role)`（用部分唯一索引处理 NULL）；
- 每个 owner 只能有一个 `role='target' AND is_active`（部分唯一索引）；
- 每个 owner 至少一个 `native` 由应用层保证，不强制（允许未设置时回退 `zh`）。

## 5. 学习者、兴趣与输出

### 5.1 `core.topics`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 主题 |
| `slug` | text UNIQUE | 如 `sales`、`travel` |
| `labels` | jsonb | `{"en":"Sales","zh":"销售"}` |
| `parent_id` | uuid FK → 自身 | 层级主题，可空 |
| `status` | text | `active` / `archived` |
| `created_at` | timestamptz | 默认 `now()` |

索引：`(parent_id)`、`(status)`。

### 5.2 `core.learner_topics`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 记录 |
| `user_id` / `anonymous_id` | uuid | 二选一，规则同上 |
| `topic_id` | uuid FK → `core.topics` | 主题 |
| `kind` | text | `interest` / `goal` |
| `weight` | numeric(4,3) | 0–1，默认 0.5 |
| `source` | text | `self_report` / `behavior` / `guidance` |
| `created_at` / `updated_at` | timestamptz | — |

约束：`UNIQUE (user_id, topic_id, kind)` / 匿名等价；`CHECK (weight BETWEEN 0 AND 1)`。

### 5.3 `core.learner_items`

已学条目是“可复用表达”的索引，不是内容副本。

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 学习者条目 |
| `user_id` / `anonymous_id` | uuid | 二选一 |
| `item_type` | text | `lexeme` / `phrase` / `chunk` / `pattern` / `sentence` |
| `item_id` | uuid | 逻辑指向 `core.lexemes/phrases/alignment_units` |
| `language_tag` | text FK | 条目语言 |
| `mastery` | numeric(4,3) | 0–1，掌握度投影 |
| `status` | text | `new` / `learning` / `known` |
| `evidence_count` | int | 被点击/答对/使用的次数 |
| `last_seen_at` | timestamptz | 最近接触 |
| `source_module` | text | 首次来源模块 |
| `created_at` / `updated_at` | timestamptz | — |

约束：`UNIQUE (user_id, item_type, item_id)` / 匿名等价；`CHECK (mastery BETWEEN 0 AND 1)`。索引：`(user_id, language_tag, status)`、`(item_type, item_id)`。

> 掌握度是投影，不是真相；真相是事件与尝试。允许重算覆盖该表，不要求 append-only。

### 5.4 `core.output_drafts`

说/写共用的“表达草稿”。它不是最终提交，允许从单词、母语夹杂逐步长成段落。

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 草稿 |
| `user_id` / `anonymous_id` | uuid | 二选一 |
| `modality` | text | `speaking` / `writing` |
| `topic_id` | uuid FK → `core.topics` | 可空；兴趣/目标驱动 |
| `target_language_tag` | text FK | 目标语言 |
| `native_language_tag` | text FK | 解释/夹杂语言 |
| `stage` | text | `word` / `phrase` / `mixed` / `sentence` / `paragraph` |
| `status` | text | `draft` / `submitted` / `archived` |
| `title` | text | 可空 |
| `content` | jsonb | 结构化块；见下 |
| `plain_text` | text | 用于搜索/字数统计 |
| `metadata` | jsonb | 模型版本、来源、UI 状态 |
| `created_at` / `updated_at` / `submitted_at` | timestamptz | — |

`content` 结构（示意）：

```json
{
  "blocks": [
    {"id": "b1", "type": "paragraph", "text": "I want to ...", "language_tag": "en"},
    {"id": "b2", "type": "note", "text": "这里想表达“主动承担”", "language_tag": "zh"}
  ]
}
```

约束：`CHECK (modality IN ('speaking','writing'))`；`CHECK (stage IN ('word','phrase','mixed','sentence','paragraph'))`；owner 二选一。索引：`(user_id, modality, updated_at DESC)`、`(status, updated_at DESC)`。

### 5.5 `core.output_draft_items`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 条目 |
| `draft_id` | uuid FK → `core.output_drafts` | 级联删除 |
| `ordinal` | int | 顺序 |
| `item_kind` | text | `learned` / `new` / `native` / `connector` |
| `text` | text | 实际文本 |
| `language_tag` | text FK | 该条目语言 |
| `source_item_id` | uuid | 逻辑指向 `core.learner_items`，可空 |
| `note` | text | 可空 |
| `created_at` | timestamptz | — |

约束：`UNIQUE (draft_id, ordinal)`；`CHECK (item_kind IN (...))`；`CHECK (length(trim(text)) > 0)`。索引：`(source_item_id)` 用于“这个已学条目被复用多少次”。

## 6. 呈现：折叠组

### 6.1 `core.fold_groups`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 折叠组 |
| `owner_module` | text | `subtitles` / `reading` |
| `owner_id` | uuid | 文档/行 ID，逻辑引用 |
| `kind` | text | `contraction` / `connected` / `weak` / `filler` / `repair` / `pause` / `syntax` / `other` |
| `label_key` | text | 语言包消息 key |
| `default_collapsed` | boolean | 默认是否收起 |
| `metadata` | jsonb | 展开文本、样式提示 |
| `created_at` | timestamptz | — |

索引：`(owner_module, owner_id)`；`(kind)`。

### 6.2 `core.fold_group_members`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `group_id` | uuid FK → `core.fold_groups` | 级联删除 |
| `member_type` | text | `token` / `annotation` / `span` |
| `member_id` | uuid | 逻辑指向 token/annotation/span |
| `ordinal` | int | 组内顺序 |

主键 `(group_id, member_type, member_id)`；`UNIQUE (group_id, ordinal)`。成员顺序用于展开时保持原文词序；不存储“清洗后文本”，避免两份真相。

## 7. 字幕模块

### 7.1 `subtitles.documents`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 字幕文档 |
| `source_module` | text | `listening` / `reading` / `speaking` |
| `source_id` | uuid | 素材/文章/提示 ID |
| `language_tag` | text FK | 内容语言 |
| `version` | text | 文档版本 |
| `status` | text | `draft` / `published` / `archived` |
| `duration_ms` | int | 可空；静态阅读为 null |
| `layer_config` | jsonb | 可用层、默认层、样式 token |
| `metadata` | jsonb | 来源、生成器、校验和 |
| `created_at` | timestamptz | — |

约束：`UNIQUE (source_module, source_id, version)`；`CHECK (duration_ms IS NULL OR duration_ms > 0)`。索引：`(source_module, source_id)`。

### 7.2 `subtitles.tokens`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | token |
| `document_id` | uuid FK → `subtitles.documents` | 级联删除 |
| `ordinal` | int | 原文顺序，从 0 开始 |
| `text` | text | 展示文本（保留原始拼写） |
| `start_ms` / `end_ms` | int | 半开区间；静态阅读可空 |
| `speaker` | text | 可空 |
| `tone` | text | `neutral` / `question` / `emphasis` / `contrast` / `uncertain` |
| `pause_after_ms` | int | 停顿，默认 0 |
| `flags` | text[] | `filler` / `repair` / `contraction` / `connected` / `weak` |
| `syntax_depth` | int | 0–4，句法层级 |
| `fold_group_id` | uuid FK → `core.fold_groups` | 可空 |
| `alignment_unit_id` | uuid | 逻辑指向 `core.alignment_units` |
| `anchor_segment_id` | uuid | 媒体素材 |
| `metadata` | jsonb | 置信度、模型版本 |
| `created_at` | timestamptz | — |

约束：`UNIQUE (document_id, ordinal)`；`CHECK (ordinal >= 0)`；`CHECK (end_ms IS NULL OR end_ms > start_ms)`；`CHECK (syntax_depth BETWEEN 0 AND 4)`。索引：`(document_id, start_ms)`、`(alignment_unit_id)`、`(fold_group_id)`。

### 7.3 `subtitles.preferences`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 偏好 |
| `user_id` / `anonymous_id` | uuid | 二选一 |
| `document_id` | uuid FK → `subtitles.documents` | 可空；空表示全局偏好 |
| `mode` | text | `clean` / `faithful` / `dual` / `focus` |
| `layer_states` | jsonb | `{"tone":true,"pause":true,"syntax":false}` |
| `updated_at` | timestamptz | — |

约束：owner 二选一；`UNIQUE NULLS NOT DISTINCT (user_id, anonymous_id, document_id)`（PostgreSQL 15+；若版本较低用两个部分唯一索引）。索引：`(document_id)`。

## 8. 阅读模块

### 8.1 `reading.documents`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 阅读文档 |
| `segment_id` | uuid | 可空；关联媒体 |
| `language_tag` | text FK | 内容语言 |
| `mode` | text | `faithful` / `rewritten` |
| `version` | text | 文档版本 |
| `title` | text | 标题 |
| `status` | text | `draft` / `published` / `archived` |
| `source` | text | 来源说明 |
| `metadata` | jsonb | 生成器、许可、校验和 |
| `created_at` | timestamptz | — |

约束：`UNIQUE (segment_id, mode, version)`（`segment_id` 为空时用部分唯一索引）；`CHECK (mode IN ('faithful','rewritten'))`。索引：`(segment_id, mode)`。

### 8.2 `reading.lines`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 行/句 |
| `document_id` | uuid FK → `reading.documents` | 级联删除 |
| `ordinal` | int | 顺序 |
| `speaker` | text | 可空 |
| `start_ms` / `end_ms` | int | 可空；静态阅读可空 |
| `raw_text` | text | 100% 忠实转写，含错误/填充/修正 |
| `clean_text` | text | 清洗视图，**词序不变**，只删/展开标记 |
| `alignment_unit_id` | uuid | 逻辑指向句子锚点 |
| `created_at` | timestamptz | — |

约束：`UNIQUE (document_id, ordinal)`；`CHECK (end_ms IS NULL OR end_ms > start_ms)`。应用层校验 `clean_text` 与 `raw_text` 的词序一致（见 §16 验收 SQL）。

### 8.3 `reading.annotations`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 标注 |
| `line_id` | uuid FK → `reading.lines` | 级联删除 |
| `start_char` / `end_char` | int | 在 `raw_text` 中的字符偏移，半开区间 |
| `kind` | text | `error` / `filler` / `repair` / `contraction` / `connected` / `weak` / `other` |
| `expanded_text` | text | 展开/修正文本，可空 |
| `fold_group_id` | uuid FK → `core.fold_groups` | 可空 |
| `alignment_unit_id` | uuid | 可空；点击定位 |
| `note` | text | 可空 |
| `created_at` | timestamptz | — |

约束：`CHECK (start_char >= 0 AND end_char > start_char)`；字符上界由应用层按 `length(raw_text)` 校验。索引：`(line_id, start_char)`、`(alignment_unit_id)`。

### 8.4 `reading.rewrites`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 改写版本 |
| `document_id` | uuid FK → `reading.documents` | 级联删除 |
| `level` | text | `word` / `chunk` / `sentence` |
| `version` | text | 版本 |
| `text` | text | 书面改写全文 |
| `core_meaning` | text | 核心含义说明（母语/目标语言） |
| `status` | text | `draft` / `published` |
| `created_at` | timestamptz | — |

约束：`UNIQUE (document_id, level, version)`；`CHECK (level IN ('word','chunk','sentence'))`。

### 8.5 `reading.rewrite_spans`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 对照片段 |
| `rewrite_id` | uuid FK → `reading.rewrites` | 级联删除 |
| `source_start_char` / `source_end_char` | int | 忠实文本范围 |
| `target_start_char` / `target_end_char` | int | 改写文本范围 |
| `change_type` | text | `add` / `remove` / `replace` / `move` |
| `note` | text | 解释 |
| `alignment_unit_id` | uuid | 可空；点击定位 |
| `created_at` | timestamptz | — |

约束：`CHECK (source_end_char > source_start_char OR change_type = 'add')`；`CHECK (target_end_char > target_start_char OR change_type = 'remove')`。索引：`(rewrite_id)`。

> 模式一的“错误/填充/修正/缩略/连读弱读可展开折叠”由 `reading.annotations` + `core.fold_groups` 表达；模式二“词/块/句对照”由 `reading.rewrites` + `reading.rewrite_spans` 表达。两者都不覆盖原文。

## 9. 口语模块

阶段 3 已按实际实现落表（`migrations/versions/0005_speaking_scoring.py`），与原 v0.3 设计草案的差异在 9.1–9.4 直接以实现为准；旧 `speaking.sessions` 保留，但新尝试不依赖它。

### 9.1 `speaking.segments`

练习目标与参考特征缓存；一个对齐单元一行。

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 目标 |
| `segment_id` | uuid FK → `segments` | 素材；级联删除 |
| `target_unit_id` | uuid UNIQUE FK → `core.alignment_units` | 对齐单元；级联删除 |
| `level` | text | `word` / `chunk` / `sentence` / `phenomenon` |
| `text` / `spoken_text` | text | 标准文本与口语形式 |
| `start_ms` / `end_ms` | int | 片段区间；`end_ms > start_ms` |
| `audio_url` | text | 素材音频路径 |
| `language_tag` | text | 默认 `en` |
| `is_verified` | boolean | 是否人工校对；当前演示数据为 false |
| `reference_features` | jsonb | `feat-1.0` 参考特征缓存 |
| `feature_version` / `rubric_version` | text | 版本；变化时失效重算 |
| `created_at` / `updated_at` | timestamptz | 更新时间触发器 |

索引：`(segment_id, level, start_ms)`；`target_unit_id` 唯一。

### 9.2 `speaking.attempts`

一次录音尝试与评分摘要。

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 尝试 |
| `session_id` | uuid | 客户端会话 ID；不对旧 `speaking.sessions` 建外键 |
| `client_attempt_id` | text | 8–80 字符；与 session 组成幂等键 |
| `user_id` / `anonymous_id` | uuid | owner 二选一；认证用户 `user_id` 派生 |
| `target_id` | uuid FK → `speaking.segments` | 目标；禁止删除有尝试的目标 |
| `target_unit_id` / `target_segment_id` | uuid | 冗余锚点，便于按单元/素材查询 |
| `direction` | text | `forward` / `reverse` |
| `playback_rate` | numeric(4,2) | 0.25–2.0；反向由应用层限制 ≤1.0 |
| `duration_ms` | int | 300–20,000 ms |
| `status` | text | `recorded` / `scored` / `failed` |
| `rubric_version` / `model_version` / `feature_version` / `feedback_version` | text | 评分可回放与可比较 |
| `features` | jsonb | 派生特征；不是原始音频 |
| `overall_score` | numeric(5,2) | 0–100，可空 |
| `confidence` | numeric(4,3) | 0–1，可空 |
| `feedback_due` | boolean | 本次是否生成反馈 |
| `result` | jsonb | 四维分、词热图、对比点与指标的完整快照 |
| `retention` | text | `ephemeral`（默认）/ `saved` |
| `audio_asset_id` / `audio_object_key` | uuid / text | 仅显式保留时写入；不暴露下载 URL |
| `experiment_id` / `variant` | text | 研究字段，可空 |
| `client_meta` | jsonb | 客户端补充信息 |
| `created_at` | timestamptz | — |

约束：`UNIQUE (session_id, client_attempt_id)`；owner 二选一；方向/状态/保留策略 CHECK；`playback_rate 0.25–2.0`；`duration_ms 300–20000`；总分/置信度范围 CHECK。索引：`(session_id, created_at DESC)`、`(target_unit_id, created_at DESC)`、部分索引 `(user_id, created_at DESC)`、`(anonymous_id, created_at DESC)`。

### 9.3 `speaking.attempt_scores`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 分数 |
| `attempt_id` | uuid FK → `speaking.attempts` | 级联删除 |
| `dimension` | text | `segmental` / `prosody` / `fluency` / `completeness` |
| `score` | numeric(5,2) | 0–100 |
| `weight` | numeric(4,3) | 0–1；同一 rubric 内权重和=1 |
| `confidence` | numeric(4,3) | 0–1 |
| `evidence` | jsonb | 频率/音高/时长等证据 |
| `created_at` | timestamptz | — |

约束：`UNIQUE (attempt_id, dimension)`；维度 CHECK；分/权重/置信度范围 CHECK。总分同时冗余在 `attempts.overall_score`，由同一评分事务写入，避免查询时重新加权。

### 9.4 `speaking.feedback_items`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 反馈 |
| `attempt_id` | uuid FK → `speaking.attempts` | 级联删除 |
| `dimension` | text | 四维之一 |
| `severity` | text | `info` / `warn` / `block` |
| `start_ms` / `end_ms` | int | 问题时间段，可空 |
| `token_ref` | text | 词/片段引用，可空 |
| `message_key` | text | 语言包消息 key |
| `params` | jsonb | 建议参数 |
| `suggestion` | text | 一条可执行中文建议 |
| `status` | text | `active` / `accepted` / `dismissed` |
| `created_at` | timestamptz | — |

约束：维度/严重度/状态 CHECK；`start_ms IS NULL OR end_ms IS NULL OR end_ms > start_ms`。索引：`(attempt_id, dimension)`。反馈节流由服务端控制：位置 1、5、9… 生成，其余尝试不写行。

### 9.5 `speaking.attempt_actions`

替代设计草案中的 `feedback_adoptions`，统一记录学习动作。

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 动作 |
| `attempt_id` | uuid FK → `speaking.attempts` | 级联删除 |
| `feedback_id` | uuid FK → `speaking.feedback_items` | 可空；删除置空 |
| `action` | text | `retry` / `accept` / `dismiss` / `skip` / `self_rate` / `compare_open` |
| `self_rating` | smallint | 1–5，仅 `self_rate` |
| `new_attempt_id` | uuid FK → `speaking.attempts` | 可空；重试后的尝试 |
| `client_action_id` | text | 8–80 字符；与 attempt 组成幂等键 |
| `metadata` | jsonb | 动作补充信息 |
| `created_at` | timestamptz | — |

约束：`UNIQUE (attempt_id, client_action_id)`；动作 CHECK；自评范围 CHECK。索引：`(attempt_id, created_at)`、部分索引 `(new_attempt_id)`。

## 10. 引导模块

### 10.1 `guidance.sessions`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 引导会话 |
| `user_id` / `anonymous_id` | uuid | 二选一 |
| `module_id` | text | `listening` / `speaking` / `reading` / `writing` / `subtitles` |
| `context_type` | text | `anchor` / `passage` / `draft` / `attempt` / `free` |
| `context_id` | uuid | 逻辑指向当前对象 |
| `target_language_tag` | text FK | 内容语言 |
| `native_language_tag` | text FK | 解释语言 |
| `status` | text | `active` / `ended` |
| `context_snapshot` | jsonb | 创建时的上下文摘要 |
| `summary` | text | 会话总结，可空 |
| `started_at` / `ended_at` | timestamptz | — |

索引：`(user_id, started_at DESC)`、`(module_id, context_id)`；匿名部分索引。

### 10.2 `guidance.turns`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 轮次 |
| `session_id` | uuid FK → `guidance.sessions` | 级联删除 |
| `role` | text | `user` / `assistant` / `system` |
| `kind` | text | `question` / `explanation` / `prompt` / `answer` |
| `content_md` | text | Markdown 文本；前端安全渲染 |
| `citations` | jsonb | 词条/对齐单元/评分项/来源 |
| `context_snapshot` | jsonb | 本轮使用的上下文摘要 |
| `model` | text | `local-rules` / `llm:<name>` / `none` |
| `latency_ms` | int | 可空 |
| `created_at` | timestamptz | — |

约束：`CHECK (role IN ('user','assistant','system'))`；`CHECK (kind IN ('question','explanation','prompt','answer'))`。索引：`(session_id, created_at)`。

### 10.3 `guidance.suggestions`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 主动提示 |
| `session_id` | uuid FK → `guidance.sessions` | 可空；全局提示为 null |
| `module_id` | text | 触发模块 |
| `trigger` | text | `loop_repeat` / `score_low` / `new_material` / `output_ready` / `manual` |
| `priority` | int | 越小越优先 |
| `title` | text | 标题 |
| `body` | text | 正文 |
| `action` | jsonb | 按钮/深链接，如 `{"type":"open_guidance","prompt":"..."}` |
| `status` | text | `shown` / `dismissed` / `accepted` |
| `expires_at` | timestamptz | 可空 |
| `created_at` | timestamptz | — |

索引：`(module_id, status, priority)`、`(session_id)`。

### 10.4 `guidance.feedback`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 反馈 |
| `turn_id` | uuid FK → `guidance.turns` | 可空 |
| `suggestion_id` | uuid FK → `guidance.suggestions` | 可空 |
| `helpful` | boolean | 有用/没用 |
| `reason_code` | text | `wrong` / `unclear` / `too_long` / `other` |
| `comment` | text | 可空；前端限制 200 字 |
| `created_at` | timestamptz | — |

约束：`CHECK ((turn_id IS NOT NULL) <> (suggestion_id IS NOT NULL))`。索引：`(turn_id)`、`(suggestion_id)`。

### 10.5 `guidance.knowledge_items`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 知识条目 |
| `language_tag` | text FK | 语言 |
| `lemma` | text | 词/词根/词缀 |
| `kind` | text | `root` / `affix` / `etymology` / `family` / `synonym` / `antonym` / `register` / `usage` |
| `payload` | jsonb | 结构化解释、例句、来源 |
| `source` | text | 词典/人工/模型 |
| `review_status` | text | `draft` / `verified` / `rejected` |
| `version` | text | 条目版本 |
| `created_at` | timestamptz | — |

约束：`UNIQUE (language_tag, lemma, kind, version)`；`CHECK (kind IN ('root','affix','etymology','family','synonym','antonym','register','usage'))`；`CHECK (review_status IN ('draft','verified','rejected'))`。索引：`(language_tag, lemma)`、`(review_status)`。

### 10.6 `guidance.preferences`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 偏好 |
| `user_id` / `anonymous_id` | uuid | 二选一 |
| `proactive_enabled` | boolean | 默认 true |
| `max_per_day` | int | 默认 3 |
| `locale` | text | 解释语言覆盖，可空 |
| `updated_at` | timestamptz | — |

约束：owner 二选一；`UNIQUE (user_id)` / `UNIQUE (anonymous_id)`（部分索引）。

## 11. 字段增量（旧表）

| 表 | 新列 | 类型/默认 | 说明 |
| --- | --- | --- | --- |
| `public.segments` | `language_tag` | text NOT NULL DEFAULT `'en'` | 内容语言；回填 `en` |
| `public.subtitle_versions` | `language_tag` | text NOT NULL DEFAULT `'en'` | 字幕语言 |
| `core.alignment_units` | `language_tag` | text NOT NULL DEFAULT `'en'` | 锚点语言；冗余便于查询 |
| `reading.passages` | `language_tag` | text NOT NULL DEFAULT `'en'` | 保留旧 `language` 列 |
| `writing.prompts` | `language_tag` | text NOT NULL DEFAULT `'en'` | 题目语言 |
| `listening.sessions` | `target_language_tag` / `native_language_tag` | text | 会话语言快照 |
| `speaking.sessions` | `target_language_tag` / `native_language_tag` / `output_draft_id` | text/uuid | 语言快照与草稿关联 |
| `speaking.sessions.mode` | 扩展 CHECK | `shadow` / `imitation` / `free` / `reverse` | 不删除旧值 |
| `reading.sessions` | `target_language_tag` / `native_language_tag` | text | 语言快照 |
| `writing.submissions` | `output_draft_id` / `language_tag` | uuid/text | 关联共用草稿 |

说明：

- 旧 `reading.passages.language`、`writing.prompts` 等列保留；读取优先 `language_tag`，写入双写，阶段 8 再评估是否废弃（不删除）。
- 新增列均可空或有默认值，迁移不锁表大改；先加列、再回填、再加约束（三步）。
- `core.materials` 视图增加 `language_tag`；其他视图字段不变。

## 12. 事件账本

### 12.1 `core.activity_events`

阶段 0–2 已按下列列落地（`migrations/versions/0004_platform_activity_events.py`）：

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | `gen_random_uuid()` |
| `schema_version` | text | 事件信封版本，默认 `1.0`；研究层可回放而不改表 |
| `module_id` | text | `listening` / `speaking` / `reading` / `writing` / `subtitles` / `guidance` |
| `session_id` | uuid | 模块会话 ID；无会话时用客户端生成的 UUID |
| `anonymous_id` | uuid | 匿名学习者 ID；不存邮箱/IP |
| `client_event_id` | text | 客户端幂等键，8–80 字符 |
| `event_type` | text | 当前枚举：字幕折叠/层/锚点/模式、模块打开 |
| `experiment_id` | text | 研究实验 ID，可空 |
| `variant` | text | 实验组/呈现变体，可空 |
| `content_item_id` | text | 学习条目 ID（segment/passage/prompt），可空 |
| `annotation_id` | text | token、折叠组或标注 ID，可空 |
| `model_version` | text | 生成模型/规则版本，可空 |
| `payload` | jsonb | 事件私有字段，默认 `{}` |
| `created_at` | timestamptz | 默认 `now()` |

约束：`UNIQUE (module_id, session_id, client_event_id)`；`CHECK (length(client_event_id) BETWEEN 8 AND 80)`；`BEFORE UPDATE OR DELETE` 触发器拒绝修改/删除。

索引：

- `(module_id, created_at desc)`：按模块回放/指标；
- `(session_id, created_at desc)`：按会话回放；
- `(content_item_id, created_at desc) WHERE content_item_id IS NOT NULL`：按学习条目聚合；
- `(experiment_id, variant) WHERE experiment_id IS NOT NULL`：研究实验分组。

研究层字段（`schema_version`、`experiment_id`、`variant`、`content_item_id`、`annotation_id`、`model_version`）在阶段 0 冻结；本轮不实现研究/证据模块，也不计算指标。后续接入研究层不需要改表。

### 12.2 不可变与迁移

- `BEFORE UPDATE OR DELETE` 触发器拒绝修改/删除；测试用专用 helper 临时禁用。
- v0.2 `listening.events` 保留；迁移期 `EventSinkPort` 同事务双写，阶段 8 对账后听力读取切到 `core.activity_events`，旧表只读归档。
- 事件类型当前由平台枚举（字幕折叠/层/锚点/模式、模块打开）；新增模块事件需要迁移扩展 CHECK，而不是改幂等逻辑。
- 未来按月分区：`activity_events_2026_12` 等；查询走父表。当前不实现。

## 13. 容量与索引取舍

| 数据 | 估算 | 策略 |
| --- | --- | --- |
| `activity_events` | 50–200 条/会话；100 万会话 = 0.5–2 亿 | 先单表 + 时间索引；到千万级按月分区 |
| `subtitles.tokens` | 约 700 token/段；1 万段 = 700 万 | 文档内顺序索引；不全局检索原文 |
| `speaking.attempt_scores` | 4 行/尝试 | 唯一约束；按 attempt 查询 |
| `speaking.feedback_items` | 0–20 条/尝试 | 按 attempt/dimension |
| `guidance.turns` | 5–20 条/会话 | 按 session 时间；内容可归档 |
| `core.learner_items` | 每学习者 10^2–10^4 | 按 owner/language/status |
| `reading.annotations` | 每行 0–5 条 | 按 line 字符偏移 |

不引入图数据库：对齐树已是自引用表；折叠组/词族是浅层关系，SQL 足够。不引入文档库：JSONB 只放可变结构，实体关系仍用列。

## 14. 迁移映射

| 迁移 | 内容 | 依赖 | 回滚 |
| --- | --- | --- | --- |
| `0004_platform_activity_events` | `core.activity_events`、幂等键、append-only 触发器、研究字段 | 0003 | 删除事件表 |
| `0005_speaking_scoring` | `speaking.segments/attempts/attempt_scores/feedback_items/attempt_actions`；9 个口语事件类型 | 0004 | 删除口语表；恢复旧事件 CHECK |
| 后续（未实现） | `subtitles`、`reading`、`guidance`、`output_drafts`、语言字段回填 | 0005 | 按表/列分批回滚 |

执行顺序（后续迁移沿用）：先加表/列（可空）→ 回填（分批）→ 加约束/索引（`NOT VALID` 后 `VALIDATE`，减少锁）→ 切换读写 → 观察 → 清理临时触发器。每一步可单独回滚。阶段 3 只实现 `0005`，口语表未引用旧 `speaking.sessions`，避免把 v0.2 会话结构变成新评分的前置条件。

### 14.1 回填规则

1. `core.languages` 种子 `en`、`zh`；`zh-hant` 仅在有 pack 时启用。
2. 所有现有 `segments/subtitle_versions/reading.passages/writing.prompts` 的 `language_tag='en'`。
3. `core.alignment_units.language_tag` 从所属 segment 回填。
4. 现有用户不强制写 `learner_languages`；首次登录/设置时应用层默认 `native=zh`、`target=en`；匿名用户首次选择语言时写入。
5. `reading.documents` 从 `reading.passages.body` 生成忠实文档；`raw_text=clean_text=body`，无标注；后续内容管线补标注。
6. `subtitles.documents` 懒创建；不批量复制 66 句/701 词，避免双份真相。
7. `core.activity_events` 不回填历史；从阶段 1 起双写。需要历史分析时读 `listening.events`。

### 14.2 兼容性检查

- `public` 应用表数量仍 35（不含 `alembic_version`）；`/health` 不变。
- v0.2 16 条路由保持；新增端点只增不改；阶段 3 后 OpenAPI 为 46 条路径。
- `listening.events` 行数只增；双写对账 `COUNT(*)` 与幂等键一致。
- 旧 `reading.passages`、`writing.submissions` 仍可读。
- `core.materials` 视图新增列不破坏旧 SELECT。

## 15. 隐私与保留（建议，待正式政策）

| 数据 | 默认保留 | 说明 |
| --- | --- | --- |
| 事件 `activity_events` | 180 天原始，聚合长期 | 不含自由文本 PII；按模块/actor 可删 |
| 会话汇总 | 2 年 | 用于进度/复习 |
| 评分/反馈 | 2 年 | 分数与证据；原始音频另议 |
| 原始录音 | **默认不存** | 用户显式开启才存，建议 7 天自动删 |
| 引导上下文快照 | 180 天 | 只存摘要；可一键删除会话 |
| 语言包/知识条目 | 项目生命周期 | 版本化；不含用户数据 |
| 字幕/阅读文档 | 内容生命周期 | 与素材许可一致 |

删除策略：

- 用户删除学习数据时，按 `actor_key` 删除事件/会话/草稿；聚合指标保留匿名化结果。
- 原始录音删除走对象存储生命周期；数据库只留 `audio_asset_id` 墓碑。
- 引导回答中的自由文本可能含用户输入，需按会话删除；不进入训练集，除非显式授权。

## 16. 验收 SQL（设计）

```sql
-- 1) public 表数量不变
SELECT count(*) FROM information_schema.tables
WHERE table_schema='public' AND table_type='BASE TABLE';  -- 期望 36（含 alembic_version），应用表 35

-- 2) 六模块 schema 存在
SELECT schema_name FROM information_schema.schemata
WHERE schema_name IN ('core','listening','speaking','reading','writing','subtitles','guidance');

-- 3) 语言字段全部有值
SELECT count(*) FROM public.segments WHERE language_tag IS NULL;  -- 期望 0
SELECT count(*) FROM core.alignment_units WHERE language_tag IS NULL; -- 期望 0

-- 4) 每个已评分尝试恰好四个维度
SELECT attempt_id, count(*) FROM speaking.attempt_scores
GROUP BY attempt_id HAVING count(*) <> 4;  -- 期望空

-- 5) 每个学习者最多一个 active target
SELECT user_id, count(*) FROM core.learner_languages
WHERE role='target' AND is_active GROUP BY user_id HAVING count(*) > 1; -- 期望空

-- 6) 事件幂等
SELECT module_id, session_id, client_event_id, count(*)
FROM core.activity_events GROUP BY 1,2,3 HAVING count(*) > 1; -- 期望空

-- 7) 忠实文本词序不变（应用层校验的 SQL 近似）
SELECT d.id, l.id
FROM reading.documents d JOIN reading.lines l ON l.document_id=d.id
WHERE d.mode='faithful'
  AND regexp_replace(l.raw_text, '\s+', ' ', 'g')
   <> regexp_replace(l.clean_text, '\s+', ' ', 'g')
  AND l.clean_text <> '';  -- 允许标注删除，应用层需按 annotation 还原后比较
```

## 17. 未决问题

- `core.activity_events` 是否按模块分表？当前单表 + `module_id` 索引，简单；千万级再分区。
- 原始录音是否允许 opt-in 保存？涉及隐私/合规，需产品和法律确认。
- `reading.clean_text` 是否物化？当前存储，便于快速渲染；若标注频繁变更，改为视图派生。
- `subtitles.tokens` 与 `core.alignment_units` 是否重复？token 是呈现粒度，alignment 是教学粒度；允许一对多，不合并。
- 语言包是否允许社区贡献？涉及审核、签名、版本兼容；先内部维护。
- `core.learner_items` 的掌握度算法未定；先存投影，算法在 P2 用事件重算。
