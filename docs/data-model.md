# 数据模型（当前实现口径）

> 状态：v0.13 · 最后校验：2026-12-09 · Alembic head：`0017_workbench_slice`
> 口径：PostgreSQL 14，9 个 schema，**113 张基表**（含 `public.alembic_version`）+ **12 个视图**。
> 0017 迁移为 Preview 工作台切片新增 6 张 `core` 基表：`content_versions`、`structure_segments`、`annotations`、`annotation_targets`、`personal_overlays`、`viewer_states`（仅 additive）。
> 结构定义以 `db/schema.sql` + `migrations/versions/` 为准；本文档解释全量目录、领域划分、关键取舍与验收口径。历史版本说明见 `docs/data-model-v0.2.md` … `docs/data-model-v0.7-language.md`（仅作演进记录，数字已过时）。

## 1. 口径总览

| schema | 基表数 | 视图数 | 归属 |
|---|---:|---:|---|
| `public` | 36 | 2 | v0.1 基线 35 表 + `alembic_version`；认证/目录/媒体/语料/学习记录 |
| `core` | 16 | 7 | 平台内核：对齐与版本、内容注册表、工作台结构/注释/个人层、活动事件、引导进度、提示状态、发音事件、词元/词形 |
| `listening` | 4 | 0 | 听力模块 |
| `speaking` | 6 | 0 | 口语模块 |
| `reading` | 12 | 0 | 阅读模块 |
| `writing` | 9 | 0 | 写作模块 |
| `guidance` | 7 | 0 | 引导模块 |
| `language` | 7 | 0 | 语言注册表/设置/文案 |
| `research` | 16 | 3 | 研究测量：受试者、同意、实验、指标、导出、PII |
| **合计** | **113** | **12** | |

计数口径：`information_schema.tables` 中 `table_type='BASE TABLE'`；分 schema 数字由 `db/verify.sql` 与 `scripts/healthcheck.py` 共同断言。`/health`、`/api/v1/stats` 返回同一组数字（`tables=113`、`views=12`、`schemas=9`）以及实际 `alembic_version`。

## 2. 建模约定

| 约定 | 实现 |
|---|---|
| 主键 | UUID；手工种子使用确定性 UUIDv5，运行数据使用 `gen_random_uuid()` |
| 时间 | `timestamptz`，统一 UTC 存储；API 输出 ISO 8601；模块内时间轴用整数毫秒半开区间 |
| 媒体时间 | `numeric(10,3)` 秒，避免浮点误差；片段时长是生成列 |
| 软删除 | 用户/内容表使用 `deleted_at`；事件/账本/occurrence/研究记录不软删 |
| 枚举 | 用 `text + CHECK`，不用 PostgreSQL enum 类型 |
| JSONB | 只用于平台元数据、AI 输出、配置、可变结构；不用于核心关系 |
| 全文检索 | `utterances.text_tsv` 生成列 + GIN；标题/词形用 `pg_trgm` |
| 向量 | `embeddings.embedding vector(384)`，HNSW 余弦索引（部分索引） |
| 对象存储 | 数据库只存 `storage_backend/root/object_key/uri/sha256/bytes/mime` |
| 命名 | 表复数 snake_case；外键 `<entity>_id`；索引 `idx_*`，唯一索引 `uq_*` |
| 模块隔离 | 每张表只属于一个 schema；跨模块只存 ID 或读 `core` 契约视图；跨 schema 外键仅允许指向 `public` 基础实体（语料/用户） |
| 匿名优先 | 学习者数据同时支持 `user_id`（可空）与 `anonymous_id`；归属校验见 `api/domains/ownership.py` |
| 事件信封 | 模块事件表统一带 `client_event_id` 幂等键、`module_id`、`session_id`、`anonymous_id`、`created_at`；`core.activity_events` 另有实验/研究字段 |

## 3. 全表目录（按 schema 分组）

### 3.1 `public`（36 表）

| 表 | 作用 |
|---|---|
| `alembic_version` | 当前迁移版本（单行 `version_num`） |
| `users` | 账号身份：稳定 `id`、`email citext UNIQUE`（可空）、`role`、`is_demo`、软删除 |
| `user_profiles` | 学习者画像：`level`、`interests text[]` + GIN、`preferences jsonb` |
| `learning_goals` | 学习目标：类型、目标值/单位、截止日期、状态、软删除 |
| `user_identities` | 类型化登录方式（email/phone/oidc）；部分唯一 + 软撤销 |
| `user_credentials` | 密码/TOTP/恢复码哈希；不存明文 |
| `sessions` | 服务端会话：令牌/CSRF 哈希、过期与撤销时间 |
| `magic_link_tokens` | 一次性魔法链接：仅存哈希、15 分钟过期、原子标记使用 |
| `auth_events` | 追加式认证审计；无外键，保留历史 UUID |
| `platforms` | 外部平台：slug、站点/API 地址、条款、元数据 |
| `video_sources` | 视频源：平台外键、许可/保留/可用性、标题 trgm |
| `topics` | 受控主题树：slug、英文/中文名、`parent_id` 自引用 |
| `video_topics` | 视频-主题多对多：相关度、来源 |
| `discovery_queries` | 发现查询：类型、文本、过滤条件、结果数 |
| `discovery_results` | 查询结果：排名、分数、方法；`UNIQUE(query_id, video_source_id)` |
| `content_selections` | 人工选择与理由：`reason NOT NULL`、状态、软删除 |
| `segments` | 视频内自然片段：`UNIQUE(video_source_id, idx)`、起止、生成时长 |
| `speakers` | 片段内说话人：`UNIQUE(segment_id, label)`、角色、颜色 |
| `utterances` | 时间轴 cue/句子：`UNIQUE(segment_id, idx)`、`text_tsv`、置信度 |
| `words` | 兼容词条：`UNIQUE(language, normalized)`、词频、形态/关系 JSONB、可空 `lemma_id`/`word_form_id`（0016） |
| `word_occurrences` | 每次真实出现：词/句/说话人外键、`word_form_id`、surface、置信度、QC 注记 |
| `pauses` | 停顿时段：`UNIQUE(segment_id, start_seconds)`、`after_occurrence_id`、种类 |
| `media_assets` | 二进制对象元数据：后端/对象键、sha256、字节数、MIME、尺寸/时长 |
| `processing_jobs` | 可复现处理任务：类型、状态、输入/输出资产、参数、错误/时间 |
| `subtitle_versions` | 字幕/词级 JSON 版本：kind/format/version、内容哈希、legacy `is_authoritative`（当前全部为 false） |
| `phrases` | 词块/习语/语篇标记：`UNIQUE(language, normalized)`、类型、频次 |
| `phrase_occurrences` | 词块出现位置：起止 occurrence 外键 |
| `grammar_patterns` | 可复用语法模式：slug、pattern、等级、标签、例句 |
| `grammar_occurrences` | 语法模式实例：utterance + 起止 occurrence |
| `word_senses` | 有序词义：`UNIQUE(word_id, sense_no)`、中英释义、审核状态 |
| `language_notes` | 词源/文化/用法/语法/个人/编辑笔记；三选一外键 |
| `practice_sessions` | 一次练习会话：用户、片段、模式、状态、起止、分数 |
| `practice_events` | 追加式练习事件：`UNIQUE(session_id, seq)`、至多一个语言目标 |
| `mastery_states` | 间隔复习状态：`UNIQUE(user_id, item_type, item_id)`、到期时间 |
| `point_ledger` | 只追加积分账本：`idempotency_key UNIQUE`、UPDATE/DELETE 触发器禁止 |
| `embeddings` | 多态向量：`UNIQUE(owner_type, owner_id, model)`、HNSW 部分索引 |

### 3.2 `core`（10 表）

| 表 | 作用 |
|---|---|
| `alignment_units` | 词/块/句/现象对齐树：片段 + utterance + `parent_id`、毫秒区间、来源/置信度 |
| `alignment_unit_words` | 对齐单元到 `word_occurrences` 的有序映射 |
| `activity_events` | 跨模块活动事件：统一研究信封（experiment/variant/research_id）、追加写 |
| `pronunciation_events` | 发音评分事件：对齐单元、词出现、音频资产、引擎、分数/反馈 |
| `onboarding_states` | 引导进度：按用户/匿名身份记录步骤与完成状态（0011） |
| `hint_states` | 提示状态：提示展示/接受/忽略的持久状态（0012） |
| `alignment_versions` | 对齐整轨版本：segment + 字幕版本、内容哈希、基线标记、来源（0014） |
| `content_items` | 全局内容注册表：`(module, kind, source_id)` 唯一 + UUID、legacy 标记（0015） |
| `lemmas` | 全局词元：`UNIQUE(language, normalized)`、词性/词频、`rule_set_version`/`model_version`（0016） |
| `word_forms` | 全局词形：`lemma_id` 外键、`UNIQUE(language, normalized)`、features/频率、规则/模型版本（0016） |

### 3.3 `listening`（4 表）

| 表 | 作用 |
|---|---|
| `previews` | 听力预览：片段/字幕/对齐快照，供客户端一次拉取 |
| `preview_views` | 预览查看记录：谁在何时打开过哪个预览 |
| `sessions` | 听力会话：用户/匿名、片段、播放与循环状态 |
| `events` | 听力事件：`UNIQUE(session_id, client_event_id)` 幂等、追加写 |

### 3.4 `speaking`（6 表）

| 表 | 作用 |
|---|---|
| `segments` | 口语练习片段：目标句/词/现象，关联对齐单元 |
| `sessions` | 口语会话：用户/匿名、方向、状态、时间 |
| `attempts` | 口语尝试：片段、音频资产、引擎、总分、状态 |
| `attempt_scores` | 尝试分项评分：准确度/流利度/重音/语调等 |
| `feedback_items` | 可解释反馈项：音素/词级问题与建议 |
| `attempt_actions` | 尝试上的用户动作：重录、对比、自评等 |

### 3.5 `reading`（12 表）

| 表 | 作用 |
|---|---|
| `documents` | 阅读文档：由片段生成，标题/语言/等级/来源/许可/生成版本 |
| `layers` | 文档层：faithful / clean / written 三层文本 |
| `sentences` | 阅读句：所属文档/层、序号、起止 token |
| `tokens` | 三层 token：文本、归一化、锚点、韵律/视觉标注、折叠标记 |
| `fold_groups` | 折叠组：句内/跨句折叠单元 |
| `fold_group_members` | 折叠组成员及顺序 |
| `paraphrase_units` | 书面改写单元：原文/替代、理由、语域、置信度、状态 |
| `token_links` | token 关系：忠实层到清洗/书面层的链接、改写覆盖范围 |
| `corrections` | 文本校正记录：目标、原文/修正、来源（`target_id` 为多态弱引用） |
| `events` | 阅读事件：`UNIQUE(session_id, client_event_id)` 幂等、追加写 |
| `sessions` | 阅读会话：用户/匿名、文档、状态、时间 |
| `passages` | 既有阅读文章（可空关联文档），保留导入来源 |

### 3.6 `writing`（9 表）

| 表 | 作用 |
|---|---|
| `prompts` | 写作题目：难度、目标、兴趣、目标表达、生成版本 |
| `sessions` | 写作会话：用户/匿名、题目、上下文快照、状态 |
| `drafts` | 当前草稿：每会话一份、版本、正文、词数、指标 |
| `revisions` | 修订快照：版本、正文、diff、指标、备注 |
| `attempts` | 写作尝试：提交后的评分/状态 |
| `feedback` | 反馈：维度、评分、建议、来源 |
| `item_usage` | 目标表达使用情况：是否使用、位置、质量 |
| `submissions` | 提交记录：草稿版本、字数、状态 |
| `events` | 写作事件：`UNIQUE(session_id, client_event_id)` 幂等、追加写 |

### 3.7 `guidance`（7 表）

| 表 | 作用 |
|---|---|
| `sessions` | 引导会话：模块、内容项、冻结上下文快照、上下文哈希、提示开关 |
| `messages` | 对话消息：角色、意图、正文、锚点、知识条目关联、幂等键 |
| `hints` | 提示生命周期：种类、触发、文案、动作、状态、去重键 |
| `knowledge_entries` | 知识条目：词/块/语法/现象/结构、释义、示例 |
| `evidence_links` | 知识条目到语料证据的链接（片段/句/词出现/对齐单元） |
| `feedback` | 用户对引导/提示的反馈：有用性、原因、动作 |
| `events` | 引导事件：按 session/client_event_id 幂等、追加写 |

### 3.8 `language`（7 表）

| 表 | 作用 |
|---|---|
| `registry` | 语言注册表：BCP-47 风格 code、名称、脚本、方向、版本、能力、回退 |
| `learner_languages` | 学习者语言：基础/目标语言、熟练度、主语言标记 |
| `settings` | 语言设置：UI/基础/目标/解释/内容语言 |
| `ui_messages` | UI 文案：按语言/版本/键存文案与来源 |
| `content_tags` | 内容语言标签：内容类型/ID、语言、等级、来源 |
| `assessment_adapters` | 评测适配器声明：语言、能力、适配器版本与配置 |
| `events` | 语言设置事件：按 session/client_event_id 幂等、追加写 |

### 3.9 `research`（16 表）

| 表 | 作用 |
|---|---|
| `subjects` | 研究受试者：`rs_…` research_id、用户/匿名映射 |
| `pii_vault` | PII 加密保管：字段级密文，仅存 `subject_id` 关联 |
| `consents` | 知情同意：动作、数据用途、保留天数、政策版本 |
| `metric_definitions` | 指标定义：key、公式、方向、最小样本 |
| `metric_snapshots` | 指标快照：周期、维度、值/分子分母、置信区间、状态 |
| `experiments` | 实验：假设、状态、起止、分配方式 |
| `variants` | 实验变体：权重、配置 |
| `assignments` | 受试者-实验分组指派：唯一、稳定 |
| `exposures` | 实验暴露：受试者首次进入变体的时间与上下文 |
| `feature_flags` | 功能开关：key、状态、灰度规则 |
| `assessments` | 前后测/延迟/迁移测评：工具、版本、计划/完成、分数 |
| `outcomes` | 研究结果：受试者、指标、测评、值、时间窗 |
| `data_quality_checks` | 数据质量检查：检查项、范围、结果、样本量 |
| `data_exports` | 数据导出记录：范围、格式、状态、校验和、审批 |
| `findings` | 研究发现：结论、证据、状态、评审 |
| `ingest_counters` | 事件入库计数：按天/模块统计 accepted/duplicates/rejected |

## 4. 视图目录（12 个）

| 视图 | 作用 |
|---|---|
| `public.v_segment_stats` | 片段统计：cue/occurrence/去重词/说话人/停顿数 |
| `public.v_video_catalog` | 视频目录：平台、主题数组、选择理由、许可/保留/可用性 |
| `core.materials` | 反腐蚀视图：片段 + 视频源（未删除） |
| `core.media_assets` | 反腐蚀视图：媒体对象元数据 |
| `core.transcripts` | 反腐蚀视图：字幕版本与 legacy 标记 |
| `core.sentences` | 反腐蚀视图：utterance + 说话人 |
| `core.lexemes` | 反腐蚀视图：词条/lemma |
| `core.phrases` | 反腐蚀视图：词块 |
| `core.practice_events` | 反腐蚀视图：旧练习事件 |
| `research.consented_subjects` | 最新同意为 opt-in 的受试者 |
| `research.current_consents` | 每个受试者当前有效同意 |
| `research.daily_event_volume` | 按天/模块汇总活动事件与听力事件量 |

`core.*` 视图是模块读取 `public` 语料的唯一契约；模块不直接跨 schema 读 `public` 表，避免耦合基线结构。

## 5. 关键设计决策

### 5.1 四层素材分离

- `video_sources`：平台上的一个视频，含许可、保留、可用性、发现来源。
- `media_assets`：实际文件（源音频、WAV、SRT、HTML、截图），一个视频/片段可有多个对象和版本。
- `segments`：视频内的自然主题段，是学习内容和时间轴边界；不直接绑定文件。
- `utterances`：片段内 cue，是字幕、搜索、练习的最小文本单位；`idx` 稳定排序。

同一视频可重切片段、同一片段可保留多版字幕、同一字幕可导出多个对象，而不会复制视频元数据。`media_assets.segment_id` 可空：源音频属于视频级，片段 WAV 属于片段级。

### 5.2 词条与出现

`words` 存“学什么”：语言、lemma、规范化形式、词频、形态/关系 JSONB。`word_occurrences` 存“在哪里出现”：`surface` 保留原大小写/标点，`start/end` 精确到词，`confidence` 来自 ASR，`correction_note` / `uncertainty_note` 保留 QC 决策。

v0.1 不做自动词形还原，`lemma = normalized`（小写、去边缘标点）；将来引入 lemmatizer 时新增 `lemma_source`/`morphology`，不覆盖原 surface。`word_occurrences` 同时外键到 `utterances` 与 `speakers`，任意词的上下文、时间、说话人都可联查。

### 5.3 字幕版本

`subtitle_versions` 用 `kind`（verbatim/cleaned/translated/platform）+ `format`（srt/vtt/json）+ `version` 区分。唯一索引使用 `COALESCE(segment_id, zero_uuid)`，允许视频级字幕（segment 为空）和片段级字幕共存。第 1 段保留 2 个版本：verbatim SRT 与 word-level JSON（`version=words-v1`），均为 faster-whisper ASR + 66 句人工修正，`verification=human_corrected`；cleaned 参考副本已软退役，不再作为字幕版本。

0014 起增加 `content_hash`（内容规范化哈希）与 `is_baseline`；既有行标记为 baseline，之后只在内容哈希变化时插入新行，同一 scope 的相同内容由唯一索引去重。`subtitle_versions` 的 DELETE 与内容字段 UPDATE 被触发器拒绝，版本只增不改。`utterances.subtitle_version_id` 固定每条 cue 产生时的字幕版本；不同版本的 cue 各自有唯一 `(subtitle_version_id, idx)`，legacy 行仍由 `(segment_id, idx)` 部分唯一索引约束。`content_sha256` 继续用于与 `media_assets.sha256` 交叉校验。

完整版 v2 的 657 条中英 cue 来自剪映 AI（自动识别 + 机翻）：英文母本 `master_en.srt`、中文母本 `master_zh.srt`，派生对齐在 `full_master_alignment.json`。三者均标 `verification=unverified`；`is_authoritative` 仅为 legacy 字段，已全部为 false。66 句人工修正覆盖 0–224.6 s，作为 `human_corrections` overlay 合并进对齐数据，不改写两语言母本。未来可信度流程见 `docs/data/subtitle-provenance.md`。

### 5.4 模块事件与活动事件

模块事件表（`listening.events`、`speaking.*`、`reading.events`、`writing.events`、`guidance.events`、`language.events`）统一使用 `UNIQUE(session_id, client_event_id)` 做幂等；事件只追加，纠错靠追加新事件。`core.activity_events` 是跨模块研究信封：带 `schema_version`、`module_id`、`experiment_id`、`variant`、`research_id`、`content_item_id`、`annotation_id`、`model_version`、`payload`，由触发器禁止 UPDATE/DELETE。

### 5.5 多态与弱引用

`mastery_states.item_type/item_id`、`embeddings.owner_type/owner_id`、`language_notes` 的三选一外键、`reading.corrections.target_type/target_id`、`writing.item_usage.item_id` 都是多态设计。共同代价是无法用单一外键约束 `item_id`；接受这个代价换取扩展性，写入端必须校验目标存在，查询端按类型分支。`reading.corrections.target_id` 当前无外键，是已知弱引用（见审计 P1 数据完整性项）。

### 5.6 软删除矩阵

| 表 | 软删除 | 原因 |
|---|---|---|
| `users`、`learning_goals`、`video_sources`、`content_selections`、`segments`、`media_assets`、`subtitle_versions`、`language_notes` | 是 | 需要保留历史/审计/恢复 |
| `words`、`word_occurrences`、`utterances`、`pauses`、`phrases`、语法/词义 | 否 | 语料是版本化重建对象；删除通过版本/片段级操作 |
| `practice_sessions/events`、`point_ledger` | 否 | 学习历史/账本不可变；用状态或反向分录 |
| `mastery_states` | 否 | 可重算的派生状态 |
| 模块会话/事件、研究记录 | 否 | 事件与研究证据不可变；用状态/追加记录表达变化 |

### 5.7 JSONB 边界

允许 JSONB：`video_sources.metadata`、`media_assets.metadata`、`processing_jobs.params`、`subtitle_versions.metadata`、`words.morphology/relations`、`grammar_patterns.examples`、`practice_events.prompt/response`、`learning_goals.details`、`user_profiles.preferences`、`embeddings.metadata`、模块会话的 `context`/`metrics`/`payload`。

不允许 JSONB 承载可查询的核心关系：视频-主题、词-出现、词块-出现、语法-出现、学习事件目标、积分分录。JSONB 字段不参与外键和唯一性约束；需要筛选时建表达式索引或提升为列。

### 5.8 对象存储与哈希

`media_assets` 只存 `storage_backend + storage_root + object_key + uri + sha256 + bytes + mime_type`，不存二进制。`UNIQUE(storage_backend, object_key)` 防重复登记；sha256 用于完整性校验和跨后端迁移。详见 `storage/README.md`。

### 5.9 发现与选择溯源

`discovery_queries` 记录“怎么找到的”（手动 URL/关键词/主题浏览/导入），`discovery_results` 保留 rank/score/method，`content_selections` 记录“为什么加工”。这三层让“视频为什么在库里”可回答，而不是只留一个 URL。

### 5.10 研究测量隔离

PII 只进 `research.pii_vault`（密文），`research.subjects` 只存 `research_id` 与用户/匿名映射。同意状态由 `research.consents` 追加，`research.current_consents` / `consented_subjects` 视图解析最新有效同意。导出、质量检查、发现分别留记录，避免研究数据与产品数据混写。

### 5.11 版本化对齐与内容注册表（2A）

**对齐整轨版本。** `core.alignment_versions` 每个 segment 至少一条 baseline（迁移 0014 为既有数据生成 `baseline-v1`），列包括 `segment_id`、`subtitle_version_id`、`version`、`content_hash`、`source`、`is_baseline`、`metadata`。`(segment_id, version)` 与 `(segment_id, content_hash)` 唯一，因此相同内容重复 seed 不新增版本；内容变化时克隆整条对齐轨（sentence/chunk/word/phenomenon 全量 + 词映射），新版本共享原字幕版本，旧版本与其 unit id 保持不变。`core.alignment_units.alignment_version_id` 指向所属版本；唯一约束改为 `(alignment_version_id, level, ordinal)` 的部分唯一索引（legacy 行仍用 `(segment_id, level, ordinal)`）。版本化 unit 的内容字段与 DELETE 被触发器拒绝，只能通过创建新版本修改。

读取端统一解析每个 segment 的最新对齐版本（`created_at DESC, version DESC`）：听力 player/list-alignments、阅读 pipeline、口语练习目标、写作 learned-items 都只取当前版本，避免多版本重复。旧事件中的 `alignment_unit_id` 仍指向旧版本 unit，旧版本可继续按 id 联查。

**全局内容注册表。** `core.content_items` 以 `(module, kind, source_id)` 为命名空间唯一键，生成全局 UUID，`is_legacy` 标记迁移回填的旧 text 值。9 张表（`core.activity_events`、`core.hint_states`、`core.onboarding_states`、`guidance.events`、`guidance.sessions`、`reading.events`、`writing.events`、`writing.item_usage`、`writing.sessions`）新增可空 `content_item_uuid` 外键；新写入先 `register_content_item`（或 `content_item_uuid`）双写，旧进程只写 text 列仍然可用。`core.content_item_ref_guard()` 在 INSERT/UPDATE 时校验 UUID 与 `content_item_id` 的 `source_id` 一致。text 列保留一个兼容周期；`scripts/backfill_content_items.py` 默认 dry-run、按表/批次回填，append-only 表在回填时短暂禁用不可变触发器并在同一事务恢复。

### 5.12 研究事件信封与最小词元/词形层（2B）

**listening 研究信封。** `listening.events` 仍是听力事件权威表；新写入行带 `envelope_version=1` 与 `content_version_id`（逻辑指向 `core.alignment_versions.id`，不建外键以保持事件只追加）。同一事务内向 `core.activity_events` 追加统一信封：`module_id='listening'`、`schema_version='1.0'`、`content_item_id=segment_id::text`、`content_item_uuid` 由 2A 注册表按 `(listening, segment, segment_id)` 解析、`annotation_id=alignment_unit_id::text`、`research_id/client_ts` 照抄，模块专属字段放入 `payload.listening`。信封写入包在 SAVEPOINT 中，失败只回滚副本，模块事件仍提交。

历史 2782 条事件不回填，`envelope_version IS NULL` 单独计数；对账脚本 `scripts/reconcile_activity_events.py` 按 `envelope_version=1` 输出 `missing/mismatched/core_only` 与样本，差异非 0 时退出码为 1。`db/verify.sql` 与 `scripts/healthcheck.py` 执行同一组断言。

**词元/词形最小闭环。** 新增 `core.lemmas` 与 `core.word_forms`，均以 `(language, normalized)` 唯一；`words` 增加可空 `lemma_id`/`word_form_id` 外键，`word_occurrences` 增加可空 `word_form_id`。迁移 0016 为既有 275 词回填 275 lemma/275 form，并把 701 条 occurrence 挂到词形，回填词元标记 `rule_set_version='baseline-v1'`。ID 为固定 namespace 的 UUIDv5（`lemma:<language>:<normalized>`、`form:<language>:<normalized>`），seed 与后续素材按 `(language, normalized)` 解析复用；同一词在第二份素材出现时不新增 word/lemma/form，也不撞唯一约束。`core.lexemes` 视图保留为 `words` 的兼容读取入口；音素/字素/GPC 表未建立。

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

### 6.3 到期复习

```sql
SELECT ms.item_type, ms.item_id, ms.mastery, ms.next_review_at
FROM mastery_states ms
WHERE ms.user_id = (SELECT id FROM users WHERE email = 'demo@langlab.local')
  AND ms.next_review_at <= now()
ORDER BY ms.next_review_at
LIMIT 20;
```

### 6.4 全文搜索

```sql
SELECT u.idx, u.start_seconds, sp.display_name, u.text,
       ts_rank_cd(u.text_tsv, websearch_to_tsquery('english', 'commitment')) AS rank
FROM utterances u
JOIN speakers sp ON sp.id = u.speaker_id
WHERE u.text_tsv @@ websearch_to_tsquery('english', 'commitment')
ORDER BY rank DESC, u.start_seconds;
```

### 6.5 片段统计

```sql
SELECT utterance_count, word_occurrence_count, distinct_word_count,
       speaker_count, pause_count
FROM v_segment_stats;
```

### 6.6 全 schema 盘点

```sql
SELECT table_schema, count(*) FILTER (WHERE table_type = 'BASE TABLE') AS tables,
       (SELECT count(*) FROM information_schema.views v
        WHERE v.table_schema = t.table_schema) AS views
FROM information_schema.tables t
WHERE table_schema IN ('public','core','listening','speaking','reading','writing','guidance','language','research')
GROUP BY table_schema ORDER BY table_schema;
```

期望：9 行，基表合计 113，视图合计 12。

## 7. 索引与性能

- 外键/常用过滤：`video_sources(platform_id)`、`segments(video_source_id)`、`utterances(segment_id, start_seconds)`、`word_occurrences(word_id)`、`word_occurrences(utterance_id)`、`word_occurrences(segment_id, start_seconds)`、`media_assets(sha256)`、`subtitle_versions(video_source_id)`。
- 全文：`utterances.text_tsv` GIN；标题/词形 `gin_trgm_ops`。
- 数组：`user_profiles.interests` GIN。
- 向量：`embeddings.embedding` HNSW `vector_cosine_ops`，`WHERE embedding IS NOT NULL`。
- 复习：`mastery_states(user_id, next_review_at)`。
- 账本：`point_ledger(user_id, created_at DESC)`。
- 事件：各模块 `(session_id, created_at DESC)`、`core.activity_events(module_id, created_at DESC)` 等。
- 外键覆盖：迁移 `0013_fk_leading_indexes` 为 69 个缺前导索引的外键列补 `CREATE INDEX CONCURRENTLY`（含 `lock_timeout`，可回滚）；新增外键时必须同时评估前导索引，`scripts/healthcheck.py` 的 schema/迁移门禁不会替代该检查。

第 1 段只有 701 个 occurrence、66 条 cue，顺序扫描即可；索引是为多视频/多用户扩展保留的。小数据量下 `EXPLAIN` 可能选择顺序扫描，属正常；数据增长后应复核索引使用。

## 8. 需求覆盖矩阵

| 需求概念 | 落点 |
|---|---|
| 视频源/发现记录 | `platforms`、`video_sources`、`discovery_queries`、`discovery_results`、`content_selections` |
| 媒体/字幕/语料 | `media_assets`、`subtitle_versions`、`segments`、`speakers`、`utterances`、`pauses`、`word_occurrences` |
| 对齐/发音 | `core.alignment_units`、`core.alignment_unit_words`、`core.pronunciation_events`、`speaking.attempt_scores` |
| 词/词块/语法 | `words`、`core.lemmas`、`core.word_forms`、`word_senses`、`phrases`、`phrase_occurrences`、`grammar_patterns`、`grammar_occurrences` |
| 词源/文化/用法 | `language_notes.note_type`（etymology/culture/usage/grammar/personal/editorial） |
| 听力/口语/阅读/写作/引导 | 各自 schema 的 sessions/events + 内容表 |
| 语言注册表/设置/文案 | `language.registry`、`learner_languages`、`settings`、`ui_messages`、`content_tags` |
| 学习记录/掌握/积分 | `practice_sessions`、`practice_events`、`mastery_states`、`point_ledger` |
| 研究测量 | `research.*` 16 表 + 3 视图；`core.activity_events` 统一信封 |
| 关系/对象/向量/图/搜索 | PostgreSQL + 对象存储 + pgvector + 关系边；图和外部搜索引擎暂缓（见架构文档） |

## 9. 有意暂缓的表/能力

| 暂缓项 | 当前替代 | 触发条件 |
|---|---|---|
| `interests`/`user_interests` | `user_profiles.interests text[]` + GIN | 需要兴趣多对多权重、来源、时间衰减 |
| `word_relations`/`morphology` 独立表 | `words.morphology/relations JSONB` | 需要按词根/同义/反义关系查询或图遍历 |
| `etymology_notes`/`cultural_notes` | `language_notes.note_type` | 笔记字段差异大到无法共用 |
| `lookup_events` | 暂无；查词 API 不记录 | 需要查词行为分析/个性化 |
| `qa_questions`/`qa_answers`/`votes` | 暂无 | 社区问答上线 |
| `learning_paths` | 暂无 | 需要课程路径/先修关系 |
| 独立 `pronunciation_scores` | `core.pronunciation_events` + `speaking.attempt_scores` | 需要音素级独立查询/聚合表 |
| `ai_generations`/`audit_log` | `language_notes.source/review_status`；`processing_jobs` | 需要 AI 生成审计/人工审核队列 |
| 统一 `research_events` 大表 | 各模块 events + `core.activity_events` | 需要跨模块单表扫描/列存 |
| 图数据库 | 关系表 + 递归 CTE | 3+ 跳关系查询成为主路径 |

## 10. 数据质量基线

当前库（`langlab`）自检值：

| 指标 | 值 |
|---|---|
| schema / 基表 / 视图 | 9 / 113 / 12 |
| 片段 | 1（0–224.6 s） |
| cue | 66 |
| 词 occurrence | 701 |
| 去重词条 | 275 |
| 说话人 | 2（Nick 535 / Ksenia 166） |
| 停顿 | 13 |
| 不确定 occurrence | 8（3 个不确定 span） |
| 带纠错注记 occurrence | 19（10 条 correction 记录） |
| 字幕版本 | 3 |
| 媒体资产 | 8（42,348,710 B） |
| 处理任务 | 6（全部 succeeded） |
| 短语/短语出现 | 3 / 3 |
| 语法模式/出现 | 3 / 5 |
| 词义/语言笔记 | 3 / 4 |
| 练习/掌握/积分/向量 | 0 / 0 / 0 / 0 |
| 对齐单元/词映射 | 1089 / 2243 |
| 对齐版本 | 1（`baseline-v1`，0014 回填） |
| 词元 / 词形 | 275 / 275（0016 回填，`rule_set_version=baseline-v1`） |
| occurrence 词形链接 | 701 / 701 |
| 新 listening 信封事件 | 0（历史 2782 条保持 module-only） |
| 内容注册表 | 迁移时按 9 表 distinct text 回填，`is_legacy=true` |
| 阅读文档/句/token | 1 / 66 / 2103 |
| 研究受试者 | 84（有效同意见 `research.current_consents`） |

验收 SQL 见 `db/verify.sql`（断言 9/113/12、分 schema 计数与上述语料基线）；健康门禁见 `scripts/healthcheck.py`。

## 11. 文档维护

任何新增/删除表、视图、schema 或迁移，必须同步更新：

1. 本文档第 1、3、4 节的目录与计数；
2. `docs/index.md` 的“数据”入口描述；
3. `docs/engineering/testing-strategy.md` 的必测清单；
4. `db/verify.sql` 的 schema/表/视图断言；
5. `api/platform/schema.py` 的 `EXPECTED_*` 常量（`/health`、`/api/v1/stats`、healthcheck、备份校验共用）；
6. `MANIFEST.yaml` 中相关文件的大小与校验和。
