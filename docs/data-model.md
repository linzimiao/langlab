# 数据模型 v0.1

> **v0.2 增量**：四域新增 12 张表 + 7 个反腐蚀视图（`core`/`listening`/`speaking`/`reading`/`writing`），`public` 35 表保持不变。详见 `docs/data-model-v0.2.md`；本文继续作为 legacy 35 表的说明。

本文档描述 PostgreSQL 中已实现的 35 张表：`db/schema.sql` 的 30 张基线表，以及迁移 `0002_auth_identity` 新增的 5 张认证表。结构定义以 `db/schema.sql` + Alembic 迁移为准；本文档解释领域划分、关键取舍、查询方式和演进边界。

## 1. 建模约定

| 约定 | 实现 |
|---|---|
| 主键 | UUID；手工种子使用确定性 UUIDv5，运行数据使用 `gen_random_uuid()` |
| 时间 | `timestamptz`，统一 UTC 存储；API 输出 ISO 8601 |
| 媒体时间 | `numeric(10,3)` 秒，避免浮点误差；片段时长是生成列 |
| 软删除 | 用户/内容表使用 `deleted_at`；事件/账本/occurrence 不软删 |
| 枚举 | 用 `text + CHECK`，便于 v0.1 迁移；不用 PostgreSQL enum 类型 |
| JSONB | 只用于平台元数据、AI 输出、配置、可变结构；不用于核心关系 |
| 全文检索 | `utterances.text_tsv` 生成列 + GIN；标题/词形用 `pg_trgm` |
| 向量 | `embeddings.embedding vector(384)`，HNSW 余弦索引（部分索引） |
| 对象存储 | 数据库只存 `storage_backend/root/object_key/uri/sha256/bytes/mime` |
| 命名 | 表复数 snake_case；外键 `<entity>_id`；索引 `idx_*`，唯一索引 `uq_*` |

## 2. 领域划分

| 领域 | 表 | 解决的问题 |
|---|---|---|
| 身份与目标 | `users`、`user_profiles`、`learning_goals` | 谁是学习者、偏好、目标 |
| 认证与安全 | `user_identities`、`user_credentials`、`sessions`、`magic_link_tokens`、`auth_events` | 登录方式、凭据、会话、一次性令牌、审计 |
| 目录与发现 | `platforms`、`video_sources`、`topics`、`video_topics`、`discovery_queries`、`discovery_results`、`content_selections` | 视频从哪来、为什么选它、归到什么主题 |
| 媒体与语料 | `segments`、`speakers`、`utterances`、`words`、`word_occurrences`、`pauses`、`media_assets`、`processing_jobs`、`subtitle_versions` | 时间轴、字幕、词级对齐、对象文件、处理链路 |
| 语言内容 | `phrases`、`phrase_occurrences`、`grammar_patterns`、`grammar_occurrences`、`word_senses`、`language_notes` | 词块、语法、词义、词源/文化/用法笔记 |
| 学习记录与经济 | `practice_sessions`、`practice_events`、`mastery_states`、`point_ledger` | 练习、事件流、掌握度/复习、积分账本 |
| AI 与检索 | `embeddings` | 语义向量与模型版本 |

第 1 段数据实际落入的领域：目录发现全部 7 张表、媒体语料 8 张表（`processing_jobs` 有 6 条真实任务记录）、语言内容 6 张表；学习记录与 `embeddings` 为空，避免伪造学习行为。

## 3. 实体关系（文字版）

```text
platforms 1─n video_sources 1─n segments 1─n utterances 1─n word_occurrences n─1 words
                                  │                 │
                                  │                 └─n speakers
                                  ├─n pauses (after_occurrence_id → word_occurrences)
                                  ├─n media_assets
                                  ├─n subtitle_versions
                                  └─n processing_jobs (input/output media_assets)

discovery_queries 1─n discovery_results n─1 video_sources
discovery_queries 1─n content_selections n─1 video_sources
topics n─n video_sources (video_topics)

words 1─n word_senses
words/phrases/grammar_patterns 1─n language_notes（三选一）
phrases 1─n phrase_occurrences n─1 word_occurrences（起止）
grammar_patterns 1─n grammar_occurrences n─1 utterances

users 1─n user_identities（类型化登录方式，软撤销）
users 1─n user_credentials（password/totp/recovery_code 哈希）
users 1─n sessions（服务端会话，仅存令牌哈希）
users 1─n magic_link_tokens（一次性，仅存哈希）
auth_events（追加写审计；无外键，保留历史 UUID）
users 1─n practice_sessions 1─n practice_events
users 1─n mastery_states（item_type/item_id 多态）
users 1─n point_ledger（只追加）
embeddings（owner_type/owner_id 多态）
```

## 4. 表目录与当前行数

行数为 2026-12-06 的 `langlab` 数据库实测；空表是设计选择，不是导入失败。

### 4.1 身份与目标

| 表 | 作用 | 关键字段/约束 | 行数 |
|---|---|---|---|
| `users` | 账号身份（稳定 `user_id`） | `id` 不可变、`email citext UNIQUE`（可空，仅镜像主邮箱身份）、`role`、`is_demo`、`deleted_at` | 1 |
| `user_profiles` | 学习者画像 | PK/FK `user_id`、`level`、`interests text[]` + GIN、`preferences jsonb` | 1 |
| `learning_goals` | 学习目标 | `goal_type`、`target_value/unit`、`deadline`、`status`、软删除 | 0 |

### 4.2 目录与发现

| 表 | 作用 | 关键字段/约束 | 行数 |
|---|---|---|---|
| `platforms` | 外部平台 | `slug UNIQUE`、`base_url/api_base_url/terms_url`、`metadata` | 1 |
| `video_sources` | 视频源与许可/保留策略 | `UNIQUE(platform_id, external_id)`、`license_status`、`retention_policy`、`availability_status`、标题 trgm | 1 |
| `topics` | 受控主题树 | `slug UNIQUE`、`name_en/name_zh`、`parent_id` 自引用 | 4 |
| `video_topics` | 视频-主题多对多 | PK `(video_source_id, topic_id)`、`relevance 0..1`、`source` | 4 |
| `discovery_queries` | 发现查询记录 | `query_type`、`query_text`、`filters jsonb`、`result_count` | 1 |
| `discovery_results` | 查询结果集 | `UNIQUE(query_id, video_source_id)`、`rank`、`score`、`method` | 1 |
| `content_selections` | 人工选择及理由 | `reason NOT NULL`、`status`、`selected_at`、软删除 | 1 |

### 4.3 媒体与语料

| 表 | 作用 | 关键字段/约束 | 行数 |
|---|---|---|---|
| `segments` | 自然主题片段 | `UNIQUE(video_source_id, idx)`、`start/end`、生成 `duration_seconds` | 1 |
| `speakers` | 片段内说话人 | `UNIQUE(segment_id, label)`、`role`、`color` | 2 |
| `utterances` | 时间轴 cue/句子 | `UNIQUE(segment_id, idx)`、`text`、生成 `text_tsv`、`confidence_avg`、`is_uncertain` | 66 |
| `words` | 词条/lemma | `UNIQUE(language, normalized)`、`frequency`、`morphology/relations jsonb` | 275 |
| `word_occurrences` | 每次真实出现 | `UNIQUE(segment_id, idx)`、`word/utterance/speaker` 外键、`surface`、`confidence`、纠错/不确定注记 | 701 |
| `pauses` | 停顿时段 | `UNIQUE(segment_id, start_seconds)`、`after_occurrence_id`、生成时长、`kind` | 13 |
| `media_assets` | 二进制对象元数据 | `UNIQUE(storage_backend, object_key)`、`sha256`、`bytes`、`mime_type`、尺寸/时长、软删除 | 8 |
| `processing_jobs` | 可复现处理任务 | `job_type`、`status`、输入/输出资产、`params jsonb`、错误/起止时间 | 6 |
| `subtitle_versions` | 字幕/词级 JSON 版本 | 唯一表达式 `(video, segment, kind, language, version)`、`content_sha256`、`is_authoritative`、软删除 | 3 |

### 4.4 语言内容

| 表 | 作用 | 关键字段/约束 | 行数 |
|---|---|---|---|
| `phrases` | 词块/习语/语篇标记/标题 | `UNIQUE(language, normalized)`、`phrase_type`、`frequency` | 3 |
| `phrase_occurrences` | 词块出现位置 | `start/end_occurrence_id`、`UNIQUE(phrase_id, segment_id, start_occurrence_id)` | 3 |
| `grammar_patterns` | 可复用语法模式 | `slug UNIQUE`、`pattern`、`level`、`tags text[]`、`examples jsonb` | 3 |
| `grammar_occurrences` | 语法模式实例 | `utterance_id`、起止 occurrence、`UNIQUE(pattern_id, utterance_id, start_occurrence_id)` | 5 |
| `word_senses` | 有序词义 | `UNIQUE(word_id, sense_no)`、英文/中文释义、`review_status` | 3 |
| `language_notes` | 词源/文化/用法/语法/个人/编辑笔记 | `CHECK num_nonnulls(word_id, phrase_id, grammar_pattern_id) = 1`、`review_status`、`visibility`、软删除 | 4 |

### 4.5 学习记录与经济

| 表 | 作用 | 关键字段/约束 | 行数 |
|---|---|---|---|
| `practice_sessions` | 一次练习会话 | `user_id`、`segment_id`、`mode`、`status`、`started/ended_at`、`score` | 0 |
| `practice_events` | 追加式练习事件 | `UNIQUE(session_id, seq)`、`event_type`、至多一个目标、`prompt/response jsonb` | 0 |
| `mastery_states` | 间隔复习状态 | `UNIQUE(user_id, item_type, item_id)`、`mastery/confidence/reps/lapses`、`next_review_at` | 0 |
| `point_ledger` | 只追加积分账本 | `delta <> 0`、`idempotency_key UNIQUE`、UPDATE/DELETE 触发器禁止 | 0 |

### 4.6 AI 与检索

| 表 | 作用 | 关键字段/约束 | 行数 |
|---|---|---|---|
| `embeddings` | 多态向量 | `UNIQUE(owner_type, owner_id, model)`、`vector(384)`、`dim`、HNSW 部分索引 | 0 |

### 4.7 认证与安全

| 表 | 作用 | 关键字段/约束 | 行数 |
|---|---|---|---|
| `user_identities` | 类型化登录方式（email/phone/oidc） | 部分唯一 `(identity_type, identifier) WHERE revoked_at IS NULL`；每用户仅一条 active 主身份；`verified_at`、`last_used_at`、软撤销 | 运行数据 |
| `user_credentials` | 密码/TOTP/恢复码哈希 | 每用户每种类型仅一条 active；不存明文 | 0 |
| `sessions` | 服务端会话 | `token_hash`/`csrf_token_hash` 为 SHA-256、唯一；`expires_at > created_at`；撤销时间 | 运行数据 |
| `magic_link_tokens` | 一次性魔法链接 | `token_hash` 唯一、15 分钟过期、`used_at` 原子标记；记录请求 IP/UA | 运行数据 |
| `auth_events` | 追加式认证审计 | 无外键；UPDATE/DELETE 触发器禁止；`event_type` 受 CHECK 约束 | 运行数据 |

认证表的详细规则见 `docs/adr/0008-auth-identity-model.md`；审计表故意不设外键，以便账号/身份/会话删除后仍保留历史 UUID，且不被 `ON DELETE SET NULL` 改写。

## 5. 关键设计决策

### 5.1 `video_sources` / `media_assets` / `segments` / `utterances` 四层分离

- `video_sources`：平台上的一个视频，含许可、保留、可用性、发现来源；删除/下架状态在这里。
- `media_assets`：实际文件（源音频、WAV、SRT、HTML、截图），一个视频/片段可有多个对象和版本。
- `segments`：视频内的自然主题段，是学习内容和时间轴边界；不直接绑定文件。
- `utterances`：片段内 cue，是字幕、搜索、练习的最小文本单位；`idx` 稳定排序。

这样同一视频可重切片段、同一片段可保留多版字幕、同一字幕可导出多个对象，而不会复制视频元数据。`media_assets.segment_id` 可空，源音频属于视频级，片段 WAV 属于片段级。

### 5.2 词条与出现（word / lemma / occurrence）

`words` 存“学什么”：语言、lemma、规范化形式、词频、形态/关系 JSONB。`word_occurrences` 存“在哪里出现”：`surface` 保留原大小写/标点，`start/end` 精确到词，`confidence` 来自 ASR，`correction_note` / `uncertainty_note` 保留 QC 决策。

v0.1 不做自动词形还原，`lemma = normalized`（小写、去边缘标点），例如 `Welcome`、`welcome`、`Welcome,` 合并为一个词；`You` 与 `you` 合并。这保证 275 个词条与 701 次出现可核对。将来引入 lemmatizer 时新增 `lemma_source`/`morphology`，不覆盖原 surface。

`word_occurrences` 同时外键到 `utterances` 与 `speakers`，因此任意词的上下文、时间、说话人都可联查；`UNIQUE(segment_id, idx)` 保证词序稳定。

### 5.3 字幕版本

`subtitle_versions` 用 `kind`（verbatim/cleaned/translated/platform）+ `format`（srt/vtt/json）+ `version` 区分。唯一索引使用 `COALESCE(segment_id, zero_uuid)`，允许视频级字幕（segment 为空）和片段级字幕共存。

第 1 段有 3 个版本：verbatim SRT（权威）、cleaned SRT（参考）、word-level JSON（`version=words-v1`，因为同一 `kind/language/version` 下 SRT 与 JSON 会与唯一索引冲突，故 JSON 使用独立版本号）。内容哈希用于与 `media_assets.sha256` 交叉校验。

### 5.4 事件流与积分账本

`practice_events` 是 append-only 事件流：`UNIQUE(session_id, seq)` 防重复，`prompt`/`response` 用 JSONB 保留题目与作答，`is_correct/score/latency_ms` 支持分析。`num_nonnulls(...) <= 1` 保证一个事件只指向一个语言目标。

`point_ledger` 不存“余额”，余额是 `SUM(delta)`；`idempotency_key` 防重复发放，触发器禁止 UPDATE/DELETE。需要更正时追加反向分录，而不是修改历史。v0.1 不自动发积分，避免“练习即得分”的虚假经济。

### 5.5 多态表

`mastery_states.item_type/item_id`、`embeddings.owner_type/owner_id`、`language_notes` 的三选一外键都是多态设计。共同代价是无法用单一外键约束 `item_id`；v0.1 接受这个代价，换取表数量可控和扩展方便。写入端必须校验目标存在；查询端按 `item_type` 分支。

`language_notes` 用 `CHECK num_nonnulls(...) = 1` 强制“恰好一个目标”，比三个可空外键更安全。

### 5.6 软删除矩阵

| 表 | 软删除 | 原因 |
|---|---|---|
| `users`、`learning_goals`、`video_sources`、`content_selections`、`segments`、`media_assets`、`subtitle_versions`、`language_notes` | 是 | 需要保留历史/审计/恢复 |
| `words`、`word_occurrences`、`utterances`、`pauses`、`phrases`、语法/词义 | 否 | 语料是版本化重建对象；删除通过版本/片段级操作 |
| `practice_sessions/events`、`point_ledger` | 否 | 学习历史/账本不可变；用状态或反向分录 |
| `mastery_states` | 否 | 可重算的派生状态 |

### 5.7 JSONB 边界

允许 JSONB：`video_sources.metadata`、`media_assets.metadata`、`processing_jobs.params`、`subtitle_versions.metadata`、`words.morphology/relations`、`grammar_patterns.examples`、`practice_events.prompt/response`、`learning_goals.details`、`user_profiles.preferences`、`embeddings.metadata`。

不允许 JSONB 承载可查询的核心关系：视频-主题、词-出现、词块-出现、语法-出现、学习事件目标、积分分录。JSONB 字段不参与外键和唯一性约束；需要筛选时建表达式索引或提升为列。

### 5.8 对象存储与哈希

`media_assets` 只存 `storage_backend + storage_root + object_key + uri + sha256 + bytes + mime_type`，不存二进制。`UNIQUE(storage_backend, object_key)` 防重复登记；sha256 用于完整性校验和跨后端迁移。详见 `storage/README.md`。

### 5.9 发现与选择溯源

`discovery_queries` 记录“怎么找到的”（手动 URL/关键词/主题浏览/导入），`discovery_results` 保留 rank/score/method，`content_selections` 记录“为什么加工”（本段为 `第1段字幕加工验证`）。这三层让“视频为什么在库里”可回答，而不是只留一个 URL。

## 6. 查询示例（已实测）

### 6.1 按主题取视频（带平台、选择理由、保留策略）

```sql
SELECT v.id, p.slug AS platform, v.title,
       array_agg(DISTINCT t.slug ORDER BY t.slug) AS topics,
       cs.reason AS selection_reason, v.retention_policy
FROM video_sources v
JOIN platforms p ON p.id = v.platform_id
JOIN video_topics vt ON vt.video_source_id = v.id
JOIN topics t ON t.id = vt.topic_id
LEFT JOIN content_selections cs
  ON cs.video_source_id = v.id AND cs.deleted_at IS NULL
WHERE t.slug = 'sales' AND v.deleted_at IS NULL
GROUP BY v.id, p.slug, cs.reason, v.retention_policy;
```

当前返回 1 行：`bilibili`、HQTS 第四期（上）、`{sales}`、`第1段字幕加工验证`、`metadata_and_derived_audio`。

### 6.2 一个词的全部出现（跨视频/片段/说话人）

```sql
SELECT w.lemma, v.title, s.idx AS segment_idx, u.idx AS utterance_idx,
       round(wo.start_seconds, 2) AS t, sp.display_name AS speaker,
       wo.surface, wo.confidence, wo.is_uncertain
FROM words w
JOIN word_occurrences wo ON wo.word_id = w.id
JOIN segments s ON s.id = wo.segment_id
JOIN video_sources v ON v.id = s.video_source_id
JOIN utterances u ON u.id = wo.utterance_id
JOIN speakers sp ON sp.id = wo.speaker_id
WHERE w.normalized = 'commitment'
ORDER BY wo.start_seconds;
```

当前返回 3 行：cue 9（28.16 s）、cue 11（35.44 s）、cue 13（41.98 s），均由 Nick White 说出，置信度 1.0 / 1.0 / 0.9744。

### 6.3 用户的练习历史

```sql
SELECT ps.id, ps.mode, ps.status, ps.started_at, count(pe.id) AS events
FROM practice_sessions ps
LEFT JOIN practice_events pe ON pe.session_id = ps.id
WHERE ps.user_id = (SELECT id FROM users WHERE email = 'demo@langlab.local')
GROUP BY ps.id
ORDER BY ps.started_at DESC;
```

当前返回 0 行；演示账号存在，但没有伪造练习记录。

### 6.4 到期复习

```sql
SELECT ms.item_type, ms.item_id, ms.mastery, ms.next_review_at
FROM mastery_states ms
WHERE ms.user_id = (SELECT id FROM users WHERE email = 'demo@langlab.local')
  AND ms.next_review_at <= now()
ORDER BY ms.next_review_at
LIMIT 20;
```

当前返回 0 行；`idx_mastery_due(user_id, next_review_at)` 已就绪。

### 6.5 全文搜索

```sql
SELECT u.idx, u.start_seconds, sp.display_name, u.text,
       ts_rank_cd(u.text_tsv, websearch_to_tsquery('english', 'commitment')) AS rank
FROM utterances u
JOIN speakers sp ON sp.id = u.speaker_id
WHERE u.text_tsv @@ websearch_to_tsquery('english', 'commitment')
ORDER BY rank DESC, u.start_seconds;
```

当前返回 4 行（cue 9/10/11/13）。API 的 `/api/v1/search?q=commitment` 返回同样的 4 条，并附带 `ts_headline` snippet。

### 6.6 片段统计

```sql
SELECT utterance_count, word_occurrence_count, distinct_word_count,
       speaker_count, pause_count
FROM v_segment_stats;
```

当前：`66 / 701 / 275 / 2 / 13`。

## 7. 索引与性能

v0.1 已建索引：

- 外键/常用过滤：`video_sources(platform_id)`、`segments(video_source_id)`、`utterances(segment_id, start_seconds)`、`word_occurrences(word_id)`、`word_occurrences(utterance_id)`、`word_occurrences(segment_id, start_seconds)`、`media_assets(sha256)`、`subtitle_versions(video_source_id)`；
- 全文：`utterances.text_tsv` GIN；标题/词形 `gin_trgm_ops`；
- 数组：`user_profiles.interests` GIN；
- 向量：`embeddings.embedding` HNSW `vector_cosine_ops`，`WHERE embedding IS NOT NULL`；
- 复习：`mastery_states(user_id, next_review_at)`；
- 账本：`point_ledger(user_id, created_at DESC)`。

第 1 段只有 701 个 occurrence、66 条 cue，顺序扫描即可；索引是为多视频/多用户扩展保留的。小数据量下 `EXPLAIN` 可能选择顺序扫描，属正常；数据增长后应复核 `idx_utterances_text_tsv` 等索引的使用。

## 8. 需求覆盖矩阵

| 需求概念 | 落点 |
|---|---|
| 视频源/发现记录 | `platforms`、`video_sources`、`discovery_queries`、`discovery_results`、`content_selections` |
| 媒体/字幕/语料 | `media_assets`、`subtitle_versions`、`segments`、`speakers`、`utterances`、`pauses`、`word_occurrences` |
| 词/词块/语法 | `words`、`word_senses`、`phrases`、`phrase_occurrences`、`grammar_patterns`、`grammar_occurrences` |
| 词源/文化/用法 | `language_notes.note_type`（etymology/culture/usage/grammar/personal/editorial） |
| 学习记录/掌握/积分 | `practice_sessions`、`practice_events`、`mastery_states`、`point_ledger` |
| 关系/对象/向量/图/搜索 | PostgreSQL + 对象存储 + pgvector + 关系边；图和外部搜索引擎暂缓（见架构文档） |

## 9. 有意暂缓的表/能力

| 暂缓项 | v0.1 替代 | 触发条件 |
|---|---|---|
| `interests`/`user_interests` | `user_profiles.interests text[]` + GIN | 需要兴趣多对多权重、来源、时间衰减 |
| `word_relations`/`morphology` 独立表 | `words.morphology/relations JSONB` | 需要按词根/同义/反义关系查询或图遍历 |
| `etymology_notes`/`cultural_notes` | `language_notes.note_type` | 笔记字段差异大到无法共用 |
| `lookup_events` | 暂无；查词 API 不记录 | 需要查词行为分析/个性化 |
| `qa_questions`/`qa_answers`/`votes` | 暂无 | 社区问答上线 |
| `learning_paths` | 暂无 | 需要课程路径/先修关系 |
| `pronunciation_scores` | `practice_events(event_type='pronunciation', score, response)` | 需要音素级评分、音频切片 |
| `ai_generations`/`audit_log` | `language_notes.source/review_status`；`processing_jobs` | 需要 AI 生成审计/人工审核队列 |
| 图数据库 | 关系表 + 递归 CTE | 3+ 跳关系查询成为主路径 |

## 10. 数据质量基线

当前库的自检值：

| 指标 | 值 |
|---|---|
| 表数量 | 35（30 基线 + 5 认证） |
| 片段 | 1（0–224.6 s） |
| cue | 66 |
| 词 occurrence | 701 |
| 去重词条 | 275 |
| 说话人 | 2（Nick 535 / Ksenia 166） |
| 停顿 | 13 |
| 不确定 occurrence | 8（3 个不确定 span） |
| 带纠错注记 occurrence | 19（10 条 correction 记录，其中 1 条为全段大小写规范，未逐词标注） |
| 字幕版本 | 3 |
| 媒体资产 | 8（42,348,710 B） |
| 处理任务 | 6（全部 succeeded） |
| 短语/短语出现 | 3 / 3 |
| 语法模式/出现 | 3 / 5 |
| 词义/语言笔记 | 3 / 4 |
| 练习/掌握/积分/向量 | 0 / 0 / 0 / 0 |

验收 SQL 见 `db/verify.sql` 与 `docs/data-governance.md` 第 5 节。
