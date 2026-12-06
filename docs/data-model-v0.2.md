# 数据模型 v0.2：四域、共享锚点与事件流

> 状态：draft v0.2 · 最后校验：2026-12-06 · 负责人角色：数据负责人
> v0.1 基线见 `docs/data-model.md`（`public` 35 张表，保持不变）。结构以迁移 `0003_four_domains` 为准。
> 关联：`docs/architecture/multi-granularity-alignment.md`、`docs/product/learning-data-sedimentation.md`、ADR 0011。

## 0. 结论

v0.2 **不重写** v0.1，而是在旁边长出新结构：

- `public`：35 张旧表，保持原样；`/health` 仍校验 `tables=35`。
- `core`：7 个稳定视图 + 3 张跨域表（对齐单元、单元-词链接、发音事件）。
- `listening` / `speaking` / `reading` / `writing`：四个域各自的表，共 9 张。
- 合计新增 **12 张表 + 7 个视图**；旧表不删、不改名。

这样做的好处：旧接口和旧测试继续通过；新域有独立迁移面；以后拆服务时可以按 schema 整体搬迁。

## 1. 设计原则

| 原则 | 具体做法 |
| --- | --- |
| 先稳定标识，再谈内容 | 素材、句子、词 occurrence 使用原有 UUID；种子用确定性 UUIDv5，重复执行不产生重复行 |
| 时间用整数毫秒 | 对齐、事件、循环区间统一 `start_ms/end_ms`，避免浮点比较误差；媒体秒数只在展示层换算 |
| 文本即标签 | 每个对齐单元都有 `text` 和起止时间；界面点击文本即可 seek/loop，不依赖额外索引文件 |
| 事件只追加 | `listening.events` 禁止 UPDATE/DELETE（触发器 + 权限）；纠错靠追加新事件，不篡改历史 |
| 幂等优先 | 客户端为每个事件生成 `client_event_id`；数据库用 `(session_id, client_event_id)` 唯一约束去重 |
| 匿名优先 | 未登录也可产生学习数据：`listening.sessions.anonymous_id`；登录后再关联 `user_id`/`practice_session_id` |
| JSONB 只放可变结构 | 预看内容、rubric、事件 payload 用 JSONB；实体关系、时间、分数用普通列 |
| 域内强约束，域间弱耦合 | 域内用外键/CHECK 保证一致性；跨域只存 ID，不建跨 schema 外键链 |

## 2. 实体关系（文字版）

```text
users 1─n listening.sessions 1─n listening.events
                    │
                    └─0..1 listening.preview_views ──1 listening.previews

segments 1─n listening.sessions
segments 1─n listening.previews
segments 1─n core.alignment_units 1─n core.alignment_units   (parent_id, 树)
core.alignment_units n─n word_occurrences
        via core.alignment_unit_words

core.alignment_units 1─n core.pronunciation_events
speaking.sessions  1─n core.pronunciation_events

reading.passages 1─n reading.sessions
writing.prompts  1─n writing.submissions
```

说明：

- `listening.sessions` 可以只有 `anonymous_id`，也可以只有 `user_id`，但不能两者都空。
- `listening.sessions.practice_session_id` 指向旧的 `practice_sessions`，登录用户可把听力会话并入统一学习记录。
- `core.alignment_units` 是自引用树：`sentence → chunk → word`；`phenomenon` 通过 `alignment_unit_words` 跨词链接，允许不连续。
- `core.pronunciation_events` 同时被口语域和听力域引用：听力用于“听音辨音”，口语用于“跟读评分”。

## 3. 共享 `core` 层

### 3.1 视图（反腐蚀层）

| 视图 | 底层 | 对外提供 |
| --- | --- | --- |
| `core.materials` | `segments` + `video_sources` | 素材标题、来源、许可、时长、频道 |
| `core.media_assets` | `media_assets` | 媒体元数据、存储位置、校验和 |
| `core.transcripts` | `subtitle_versions` | 字幕版本、语言、格式、权威标记 |
| `core.sentences` | `utterances` + `speakers` | 句子、说话人、起止时间、置信度 |
| `core.lexemes` | `words` | 词形、词元、词性、频率 |
| `core.phrases` | `phrases` | 语块/短语 |
| `core.practice_events` | `practice_events` | 旧练习事件（答题、拼写、复习） |

为什么用视图而不是直接查旧表：

1. 旧表名是 v0.1 的物理实现，未来可能拆列/改名；视图是稳定契约。
2. 四个域都能读同一份定义，避免各自复制 JOIN 逻辑。
3. 视图可以逐步加过滤（例如软删除、发布状态），不改调用方。

### 3.2 `core.alignment_units`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 对齐单元 |
| `segment_id` | uuid FK → `segments` | 所属素材片段，级联删除 |
| `utterance_id` | uuid FK → `utterances` | 句子级单元对应的原句；语块/词/现象可空 |
| `parent_id` | uuid FK → 自身 | 树：chunk/word 的父节点；sentence 为空 |
| `level` | text | `word` / `chunk` / `sentence` / `phenomenon` |
| `ordinal` | int | 同层排序，从 0 开始 |
| `start_ms` / `end_ms` | int | 半开区间 `[start, end)`；`end > start` |
| `text` | text | 标准书面形式 |
| `spoken_text` | text | 口语缩减形式（可空；与 text 不同时才展示） |
| `phenomenon_kind` | text | 仅现象级：缩略/连读/弱读/省音/同化/闪音/填充/自我修正/其他 |
| `source` | text | `asr` / `forced_alignment` / `rule` / `llm` / `human` |
| `confidence` | numeric(4,3) | 0–1；人工校对可为 1.0 |
| `is_verified` | boolean | 人工确认后为 true；优先于自动结果 |
| `metadata` | jsonb | 模型版本、生成参数、备注 |
| `created_at` / `updated_at` | timestamptz | 更新时间由触发器维护 |

约束与索引：

- `CHECK (end_ms > start_ms)`、`CHECK (level <> 'phenomenon' OR phenomenon_kind IS NOT NULL)`；
- `UNIQUE (segment_id, level, ordinal)`：同一片段同一层不重号；
- `UNIQUE (id, segment_id)`：允许子表按 `(unit_id, segment_id)` 组合外键，防止跨片段挂错；
- `(segment_id, level, start_ms)`：按层级取时间轴；
- `(utterance_id, level, ordinal)`：取某句的子单元；
- `(parent_id, ordinal)`：递归/树查询。

### 3.3 `core.alignment_unit_words`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `unit_id` | uuid FK → `core.alignment_units` | 单元 |
| `word_occurrence_id` | uuid FK → `word_occurrences` | 具体某次出现的词，不是词典词条 |
| `ordinal` | int | 单元内的词序 |

主键 `(unit_id, word_occurrence_id)`；`UNIQUE (unit_id, ordinal)`；`word_occurrence_id` 单列索引用于“这个词出现在哪些现象里”。

为什么用链接表而不是 `start_word_id/end_word_id`：

- 连读、弱读、省音可能跨词，且可能**不连续**（例如填充词插入、指代修正）；
- 同一现象可能覆盖多个词，同一词也可能属于多个不同现象；
- 链接表保留词序，可还原原文，也便于统计“哪些词最常被循环”。

### 3.4 `core.pronunciation_events`

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 事件 |
| `user_id` | uuid FK → `users` | 可空（匿名尝试可先不落库） |
| `session_id` | uuid FK → `speaking.sessions` | 口语会话 |
| `alignment_unit_id` | uuid FK → `core.alignment_units` | 目标句/词/现象 |
| `word_occurrence_id` | uuid FK → `word_occurrences` | 词级评分时使用 |
| `audio_asset_id` | uuid FK → `media_assets` | 用户录音的对象存储元数据；默认不落原始音频 |
| `engine` | text | 评分引擎/版本 |
| `score` | numeric(5,2) | 0–100，总分的冗余列 |
| `scores` | jsonb | 分项：准确度、流利度、重音、语调等 |
| `feedback` | jsonb | 可解释反馈（哪几个音、哪个词） |
| `duration_ms` | int | 录音时长 |

索引：`(user_id, created_at desc)`、`(alignment_unit_id, created_at desc)`。

阶段 2 才会写入；当前建表是为了让口语域和听力域共享同一套发音数据契约。

## 4. 四个域的表

### 4.1 `listening`

| 表 | 关键列 | 索引/约束 | 用途 |
| --- | --- | --- | --- |
| `previews` | `segment_id`、`version`、`title`、`summary`、`structure`、`key_points`、`quiz`、`mind_map`、`glossary`、`estimated_seconds`、`status`、`source` | `UNIQUE (segment_id, version)`；`(segment_id, status)` | 可理解性预看内容；一个片段可有多个版本 |
| `sessions` | `user_id`、`anonymous_id`、`segment_id`、`practice_session_id`、`status`、`preview_mode`、`started_at`、`ended_at`、`last_event_at`、`client`、`summary` | `(user_id, started_at desc)`、`(segment_id, started_at desc)`、匿名部分索引 | 一次听力会话；匿名/登录均可 |
| `preview_views` | `session_id`、`preview_id`、`opened_at`、`closed_at`、`dwell_ms`、`sections_viewed`、`quiz_answers`、`helpful`、`skip_reason_code`、`skip_reason` | `UNIQUE (session_id, preview_id)`；`(preview_id, created_at desc)` | 预看参与情况；与事件流互补，便于直接查询 |
| `events` | `session_id`、`client_event_id`、`event_type`、`segment_id`、`alignment_unit_id`、`level`、`position_ms`、`start_ms`、`end_ms`、`playback_rate`、`loop_count`、`subtitle_mode`、`level_mode`、`reason_code`、`payload`、`client_ts` | `UNIQUE (session_id, client_event_id)`；会话/类型/单元/片段索引；不可变触发器 | 追加式交互事件；见下一节 |

### 4.2 `speaking`

| 表 | 关键列 | 用途 |
| --- | --- | --- |
| `sessions` | `user_id`、`segment_id`、`practice_session_id`、`mode`、`status`、`target_unit_id`、`started_at`、`ended_at`、`metrics` | 跟读/发音/自由说会话；`target_unit_id` 指向句子或现象 |

### 4.3 `reading`

| 表 | 关键列 | 用途 |
| --- | --- | --- |
| `passages` | `segment_id`、`title`、`body`、`language`、`level`、`source`、`status`、`metadata` | 分级读物；当前由 Segment 01 逐字稿派生 |
| `sessions` | `user_id`、`passage_id`、`status`、`started_at`、`ended_at`、`wpm`、`comprehension`、`details` | 阅读会话；阶段 2 记录速度与理解题 |

### 4.4 `writing`

| 表 | 关键列 | 用途 |
| --- | --- | --- |
| `prompts` | `title`、`prompt`、`genre`、`level`、`source_segment_id`、`rubric`、`status` | 写作任务；rubric 显式写权重/检查项 |
| `submissions` | `user_id`、`prompt_id`、`content`、`word_count`、`status`、`score`、`feedback`、`submitted_at` | 草稿/提交/批改；阶段 2 接入自动反馈 |

## 5. `listening.events`：学习数据的主血管

### 5.1 事件类型

| 类型 | 关键字段 | 说明 |
| --- | --- | --- |
| `session_start` | `payload.preview_mode` | 会话开始（后端也会在创建会话时记录） |
| `preview_open` | `payload.version` | 打开预看 |
| `preview_section` | `payload.section` | 切换预看栏目（概览/结构/小测/思维导图/词汇） |
| `preview_quiz_answer` | `payload.question_index/choice/correct` | 预看小测作答 |
| `preview_skip` | `reason_code`、`payload.reason/dwell_ms` | 跳过预看及原因 |
| `preview_complete` | `payload.dwell_ms/quiz_answered` | 看完预看并进入精听 |
| `play` / `pause` | `position_ms`、`playback_rate` | 播放控制 |
| `seek` | `position_ms`、`payload.from_ms/delta_ms` | 拖动进度条；可计算回看距离 |
| `replay` | `position_ms`、`payload.from_ms` | 回退超过 2 秒时额外记录 |
| `rate_change` | `playback_rate` | 0.25–4.0 变速使用 |
| `subtitle_mode` | `subtitle_mode` | 标准/口语/双语/关闭 |
| `level_mode` | `level_mode` | 词/语块/句子/现象 |
| `unit_click` | `alignment_unit_id`、`level`、`start_ms/end_ms`、`payload.text` | 点击任意锚点 |
| `loop_start` | 单元、区间、`loop_count` | 进入循环 |
| `loop_complete` | `loop_count`、`payload.cancelled` | 每完成一轮循环 |
| `sentence_complete` | `payload.cue_id/duration_ms` | 一句播放到结尾（首次） |
| `feedback` | `payload.helpful/segment_id/level` | 材料是否有帮助 |
| `session_end` | `payload.seconds_listened/loops/...` | 页面卸载/关闭时汇总 |

### 5.2 幂等与重放

```text
浏览器生成 client_event_id (UUID)
        │
        ▼
POST /sessions/{id}/events  ── 同 ID 已存在 ──> duplicates +1，不报错
        │
        └── 新事件 ──> INSERT ... ON CONFLICT DO NOTHING
```

- 网络抖动时前端保留队列并重放；重复不会造成重复计数。
- `session_end` 之后收到重复事件仍返回成功（只统计 duplicates），避免离线补发丢数据。
- 真正的新事件在会话结束后写入返回 `409`，防止“结束的会话继续长出新行为”。

### 5.3 不可变

`listening.events` 上有 `BEFORE UPDATE OR DELETE` 触发器，直接修改/删除会报错。测试清理使用临时禁用触发器的测试专用 helper，生产路径不提供删除接口。

## 6. 存储选型取舍

| 选型 | 适合什么 | 本项目怎么用 | 什么时候换/加 |
| --- | --- | --- | --- |
| 关系型（PostgreSQL） | 身份、会话、对齐锚点、成绩、强约束 | **主存储**：所有实体、外键、CHECK、事务 | 数据量/写入成为瓶颈时先分区、读写分离，而不是直接换库 |
| 对象存储 | 音频、视频、用户录音、导出包 | 数据库只存 URI/SHA-256/大小/类型；演示媒体放本地静态目录 | 上生产时接 S3 兼容存储 + 生命周期策略 |
| 向量（pgvector） | 语义搜索、相似句、推荐 | v0.1 已有 `embeddings` 表；MVP 不在关键路径使用 | 需要“找相似表达/按语义推荐”时启用，记录模型版本与维度 |
| 图数据库 | 多跳关系、知识图谱、先修关系 | 暂不用；对齐树用自引用表 + 递归 CTE | 出现大量多跳查询（如“这个词→语法→课程→目标”）且 SQL 难以维护时再评估 |
| 文档库（MongoDB 等） | 结构高度可变的内容 | 用 JSONB 覆盖预看/rubric/payload | 只有 JSONB 查询/更新成为主要负载时才考虑 |
| 时序库 | 高频指标、监控 | 事件表 + 时间索引；后续可按月分区 | 事件达到数千万/亿级、聚合变慢时 |

### 6.1 粗略容量场景（用于决策，不是实测）

假设每条 4 分钟素材约有 66 句、700 词、220 语块、100 现象：

- 1,000 条素材 ≈ 66,000 句、700,000 词锚点、220,000 语块；对 PostgreSQL 是小到中等规模。
- 每个学习会话约 50–200 条事件；100 万个会话 ≈ 0.5–2 亿条事件。此时应按月分区、冷热分离，并只保留聚合后的学习特征。
- `preview_views` 和 `sessions.summary` 是“预聚合”，用于避免每次都扫全量事件。

## 7. 数据质量与迁移

- **种子确定性**：`db/seed_listening.py` 使用 UUIDv5 命名空间，重复运行更新而非重复插入；`db/seed_domains.py` 同样。
- **计数基线**：66 句、701 词、220 语块、102 现象；`tests/test_listening_api.py` 固定这些数字，防止 seed 漂移。
- **约束测试**：非法层级、时间倒置、空匿名/用户、重复事件、会话结束后新事件均有测试。
- **迁移策略**：新增表/视图/触发器都在 `0003`；`public` 只增加 `practice_sessions.mode` 的 CHECK 取值（`listening/speaking/reading/writing`），不删旧值。
- **回滚**：`alembic downgrade 0002_auth_identity` 会删除新 schema 与视图，不影响旧表；执行前先备份。

## 8. 隐私与保留（建议，待正式政策确认）

- 事件只存匿名 UUID、素材 ID、单元 ID、时间、速度、模式、原因码；**不存**邮箱、姓名、IP、原始音频。
- `payload` 禁止写入自由文本中的个人信息；预看“其他原因”只存短句，前端限制 80 字。
- 原始录音默认不落库；如阶段 2 需要评分，优先“处理完即删”，只保留分数与可解释反馈。
- 建议保留：原始事件 180 天；会话汇总 2 年；聚合学习特征长期。正式期限以 `docs/data-governance.md` 更新为准。
