# ADR 0022 · 素材导览数据与事件模型

- 状态：proposed（设计评审稿，未建表、未改 API；2026-12-09 扩展为 Preview 镜头数据模型，句子中心节点模型被 ADR 0027 修订）
- 日期：2026-12-08（2026-12-09 修订）
- 决策者角色：产品与工程联合设计评审（用户已确认先出 ADR + 原型；2026-12-09 确认 Preview 镜头与通用版本模型）
- 关联：ADR 0017、ADR 0018、ADR 0019、ADR 0021、ADR 0023、ADR 0024、ADR 0025、`docs/product/material-brief-spec.md`、`docs/product/frontend-interaction-spec-v0.1.md`、现有 `listening.previews` / `listening.preview_views` / `listening.events`、原型 `prototypes/material-brief/`

## 背景

现有素材预看只有一条按 seg01 硬编码的 `listening.previews` 行：

- `structure / key_points / quiz / mind_map / glossary` 全是 JSONB；`segment_id` 仍外键到遗留的 `public.segments`，没有指向 `core.content_items` 或 `core.alignment_versions`。
- 没有 `content_hash`、`confidence`、`review_status`、`reviewed_by`、`model_version`，无法判断“这条导览由谁生成、是否人工复核、对应哪版对齐、是否已过期”。
- `listening.preview_views` 只有打开/关闭、dwell、sections、quiz、helpful；前端与后端的 quiz 字段键不一致，`quiz_answers` 实际为空，`helpful` 始终为 NULL。
- 预看事件只有 `preview_open / preview_section / preview_quiz_answer / preview_skip / preview_complete`；预看 session 只在“开始/跳过/跳转”时创建，首屏 `preview_open` 可能先于 session 丢失。2B 后只有 2 条预看事件进入 `core.activity_events`，历史 238 条未镜像。
- 没有章节/段落/句子的规范化实体，无法做句子级多选、筛选、备注、问题引用、逐节点事件，也无法把导览选择稳定交给听力训练。
- Preview 镜头需要在没有听力 session 的情况下记录“看懂/选范围”的行为（原文为“导览页”）；复用 `listening.sessions` 会把导览探索混入听力正确率与时长。

本 ADR 只定义数据、事件、版本、生成/缓存/回退与旧数据迁移；Preview 职责与布局见 ADR 0021。

## 修订说明（2026-12-09）

用户本轮最终确认后，本 ADR 的数据与事件主体保留，边界与版本语义调整如下：

1. **落点变化**：素材导览不再是独立页面，而是 Lens 工作台的 **Preview 镜头**（ADR 0021/0023）。`brief_sessions` / `brief_events` / `brief_notes` / `brief_progress` 继续承担 Preview 的会话、事件、笔记与进度。
2. **版本语义升级**：`material_briefs` 的目标角色是 ADR 0024 通用版本链中 `kind='brief'` 的**类型详情表**；`version/is_current/review_status` 保留一个兼容周期，迁移时新增可空 `content_version_id` 指向 `core.content_versions`；发布指针以 `core.published_pointers` 为准。迁移前，`version/is_current` 仍是唯一实现。
3. **事件增加镜头维度**：`brief_events` 与 `core.activity_events` 镜像都带 `lens`（brief 事件固定 `preview`；工作台通用事件可为 `learn/review/recite/create`）；跨镜头漏斗不得混算。
4. **文本与锚点**：`brief_node_texts` 只存导览展示文案与引用，不作为字幕权威；句子文本以 ADR 0024 的 surface/normalized 层与 `subtitle_versions` 为准。`material_briefs` 增加可空 `transcript_version_id`，与 `alignment_version_id` 一起锁定生成时的文本/锚点版本。
5. **旧记录绑定**：旧 brief、旧 session、旧尝试必须保留其 `content_version_id` / `alignment_version_id` / `transcript_version_id`；版本变化只令 brief `stale`，不得静默重解释旧记录。
6. 表名与 schema 暂不变（仍为 `listening.*`）；通用版本表落地后再评估是否迁到 `core`，本期不迁移。
7. **对象模型升级（ADR 0027）**。外部评审确认“任何层级都是一等对象”后，本 ADR 的 `brief_nodes`（章节→段落→句子）与 `brief_notes` 不再作为通用结构/锚点模型；canonical 结构对象改为 `core.structure_segments`，笔记/掩码/提问/切分/合并统一到 `core.annotations` + `core.annotation_targets`。`material_briefs` 系列继续作为 Preview 镜头的投影、会话与事件存储；`brief_nodes` 只保留为兼容期展示快照，不再承载唯一结构真相。字段见 `docs/product/workbench/DOMAIN.md` §4.2/§4.4。

## 选项

1. **继续 JSONB，只加版本/审核列**：迁移最小；但句子级多选、筛选、备注、逐节点事件仍要在 JSONB 里做字符串匹配，版本 diff、锚点校验和旧数据回填都不可靠。
2. **完全规范化，无 JSONB 快照**：语义最纯；但每次页面读取要拼 66+ 节点与多语言文本，生成/审核/发布缺少一个不可变的整体快照，缓存与回滚更复杂。
3. **混合模型：规范化树 + 版本化 brief 行 + 少量 JSONB overview/render 快照**（采用）：结构、文本、事件、进度、备注可查询；brief 行用 `content_hash` 做整体版本与缓存；legacy 行保留 JSONB 形状作为回退。
4. **事件溯源，导览只存事件**：研究最灵活；但页面读取需要重放，审核与发布没有稳定实体，首版成本过高。

### 结构层级：章节–段落–句子 vs chunk–word

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| 章节 → 段落 → 句子 | 与“先看懂结构、再选范围”一致；句子是听力训练的自然单位；可直接锚定 `alignment_units(level='sentence')` | 段落边界不一定有对齐数据；长句仍需拆分 | **采用**，段落可由标题/停顿/说话人转折生成，允许 `anchor_status='timed'` |
| chunk → word | 与辨音、连读、词汇高亮一致；已有 220 chunk / 701 word | 66 句会产生数百节点，移动端不可导航；chunk 不适合作为“学习范围” | 只用于句子内高亮、词汇与连读提示，不作为主导航 |
| 章节 → 句子（跳过段落） | 更简单 | 章节内 20+ 句平铺，扫读困难；无法表达“这一段在讲什么” | 不采用 |

句子节点优先锚定 `core.alignment_units` 的 `level='sentence'` 单元；找不到时按 utterance/字幕时间建立 `anchor_status='timed'` 节点，并在生成审核中标记，不阻塞发布。

### 生成方式：LLM 草稿 + 人工复核 vs 纯人工 vs 纯 LLM

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| LLM 草稿 + 人工复核 | 成本可控；结构/摘要/翻译快；有 `confidence` 与审核门 | 需要审核人力；LLM 可能漏句/编造标题 | **采用**；发布必须 `approved` |
| 纯人工 | 质量最高、责任清晰 | 66 句 + 6 章 + 翻译成本高，无法覆盖长尾素材 | 保留为高价值素材的覆盖路径 |
| 纯 LLM 直接发布 | 最快 | 幻觉、漏句、错误翻译无法拦截；不可审计 | 不采用；低置信度必须进审核 |
| 规则模板 | 稳定、便宜 | 摘要/标题生硬，无法处理不同话题 | 只用于结构骨架与校验，不用于最终文案 |

### 事件与会话：独立 brief 事件 vs 复用 listening 事件

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| 独立 `brief_events` + 独立 `brief_sessions` | 导览漏斗干净；可在未开始训练前记录；不污染听力正确率 | 多两张表与一套上报；需要统一信封镜像 | **采用** |
| 复用 `listening.events` | 少一套表 | 必须提前创建 listening session；导览行为混入听力漏斗；event_type 语义冲突 | 不采用 |
| 只发前端埋点，不落库 | 最轻 | 无法回放、对账、关联备注/交接 | 不采用 |

### 其他备选

- **schema 位置**：放 `listening`（模块内聚，和 `previews` 同域）而不是 `core`；跨模块内容身份仍通过 `core.content_items`。若未来阅读/写作也要导览，再抽公共层。
- **brief 会话与听力会话**：不合并；交接时创建/关联 `listening.sessions`，并新增可空 `listening.sessions.brief_session_id` 作为归因。
- **渲染快照**：`material_briefs.overview` 存结构化概览；发布时可选写 `render_snapshot jsonb` 缓存整页 DTO。首版 66 句规模可直接 join，快照作为性能后备，不作为权威。

## 决策

采用 **选项 3 的混合模型**：`listening` schema 下新增 7 张表；复用 `core.content_items`、`core.alignment_versions` / `alignment_units`、`guidance`；旧 `listening.previews` 保留并作为回退。

### 表总览

| 表 | 作用 | 关键关系 |
| --- | --- | --- |
| `listening.material_briefs` | 一条版本化导览（Preview 的 brief 版本详情） | `content_item_uuid`、`alignment_version_id`、`transcript_version_id`、`content_version_id`、`version`、`content_hash`、`review_status` |
| `listening.brief_nodes` | 章节/段落/句子树与时间锚点 | `brief_id`、`parent_id`、`alignment_unit_id` |
| `listening.brief_node_texts` | 节点级原文/译文/标题/口语提示 | `node_id`、`lang`、`confidence` |
| `listening.brief_sessions` | 一次 Preview 访问/交接 | `brief_id`、用户/匿名、handoff 字段、`listening_session_id` |
| `listening.brief_events` | Preview 交互事件（模块权威） | `brief_session_id`、`lens`、`client_event_id`、`envelope_version` |
| `listening.brief_notes` | 备注、问题、AI 草稿回答 | `brief_session_id`、`node_id`、`guidance_message_id` |
| `listening.brief_progress` | 已看过/上次位置/选择/意图 | 用户/匿名 + `content_item_uuid` 唯一 |

### `material_briefs`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `content_item_uuid` | uuid NOT NULL REFERENCES `core.content_items(id)` | `(module='listening', kind='segment', source_id=segment_id)` 的注册行 |
| `segment_id` | uuid NOT NULL | 逻辑冗余，便于现有听力接口过滤；不新增到遗留 `public.segments` 的外键 |
| `content_version_id` | uuid，可空；目标 `REFERENCES core.content_versions(id) ON DELETE RESTRICT` | ADR 0024 通用版本节点；迁移前为空，回填后与 `version` 双写校验；brief 详情表与版本链的桥 |
| `transcript_version_id` | uuid，可空；目标 `REFERENCES core.transcript_versions(id) ON DELETE RESTRICT` | 生成时锁定的忠实转写版本；无逐 token 数据时为空；与 `alignment_version_id` 一起固定文本/锚点 |
| `alignment_version_id` | uuid NOT NULL REFERENCES `core.alignment_versions(id)` ON DELETE RESTRICT | 生成时锁定的对齐版本 |
| `version` | integer NOT NULL CHECK (version > 0) | 同素材/语言内递增 |
| `is_current` | boolean NOT NULL DEFAULT false | 每个 `(content_item_uuid, support_lang)` 仅一条 current |
| `schema_version` | text NOT NULL DEFAULT `'brief-v1'` | DTO/节点语义版本 |
| `source_lang` | text NOT NULL DEFAULT `'en'` | 原素材语言 |
| `support_lang` | text NOT NULL CHECK (`support_lang IN ('zh','en')`) | L1/辅助语言；与 `guidance.sessions.language` 对齐 |
| `title` | text NOT NULL | 导览标题（该语言） |
| `overview` | jsonb NOT NULL DEFAULT `'{}'` | `summary / learn / audience / path / key_points / glossary_refs` |
| `source` | text NOT NULL CHECK (`source IN ('legacy','human','llm','hybrid')`) | 内容来源 |
| `generation_method` | text NOT NULL CHECK (`generation_method IN ('legacy','human','llm','hybrid')`) | 生成路径；与 source 分开便于统计 |
| `model_version` | text | LLM/规则版本；人工为 NULL |
| `prompt_version` | text | 生成提示版本 |
| `content_hash` | char(64) | 规范化内容的 sha256；缓存/去重/过期判断；`status='generating'` 时可空，其余状态必填 |
| `confidence` | numeric(4,3) CHECK (0..1) | 整体置信度；`<0.75` 强制人工复核 |
| `review_status` | text NOT NULL CHECK (`review_status IN ('draft','ai_draft','in_review','approved','rejected')`) | 学习者只读 `approved` |
| `status` | text NOT NULL CHECK (`status IN ('generating','draft','published','failed','archived')`) | 可用性；legacy 映射为 `published` |
| `reviewed_by` | uuid REFERENCES `users(id)` ON DELETE SET NULL | 审核人 |
| `reviewed_at` | timestamptz | |
| `published_at` | timestamptz | |
| `metadata` | jsonb NOT NULL DEFAULT `'{}'` | 生成任务、来源提示、旧 preview id 等 |
| `created_at / updated_at` | timestamptz | |

约束与索引：

- `UNIQUE (content_item_uuid, support_lang, version)`。
- `UNIQUE (content_item_uuid, support_lang, content_hash)`：相同内容只存一条；重试/重复生成命中缓存（`content_hash` 为 NULL 的 generating 行不参与冲突）。
- 部分唯一索引：`(content_item_uuid, support_lang) WHERE is_current`，保证一个当前版本。
- `(content_item_uuid, status, support_lang)`、`(alignment_version_id)` 普通索引。
- `CHECK (status = 'generating' OR content_hash IS NOT NULL)`。
- `CHECK (review_status <> 'approved' OR reviewed_by IS NOT NULL OR source = 'legacy')`：人工发布必须有审核人；legacy 例外。
- 发布后结构/文本不可原地改：触发器或服务层禁止修改 `content_hash/version/alignment_version_id/overview/title` 以及子节点/文本；编辑生成新 `version` 并把 `is_current` 移过去。
- 兼容期：`version/is_current` 与 `content_version_id` 并存；写入新版本时同一事务创建/关联 ContentVersion，并校验 `content_hash` 一致；读取优先 `core.published_pointers`，指针缺失才回退 `is_current`。回滚以旧版本为 base 新建版本并移动 pointer，不把 pointer 指回旧行、不删除历史。

### `brief_nodes`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `brief_id` | uuid NOT NULL REFERENCES `material_briefs(id)` ON DELETE CASCADE | |
| `parent_id` | uuid REFERENCES `brief_nodes(id)` ON DELETE CASCADE | root 为 NULL |
| `node_key` | text NOT NULL | 版本内稳定键：`c1`、`p1-1`、`s1`；便于调试/埋点 |
| `kind` | text NOT NULL CHECK (`kind IN ('root','chapter','paragraph','sentence')`) | |
| `depth` | smallint NOT NULL CHECK (depth BETWEEN 0 AND 3) | root=0，chapter=1，paragraph=2，sentence=3 |
| `ordinal` | integer NOT NULL CHECK (ordinal >= 0) | 同级顺序 |
| `start_ms` | integer | root 可空；其他节点必填 |
| `end_ms` | integer | 必须大于 `start_ms`（非 root） |
| `alignment_version_id` | uuid NOT NULL | 与 brief 一致，便于按版本校验 |
| `alignment_unit_id` | uuid | 句子锚点；**不加外键**，保证单元被清理后历史节点仍可渲染；文本另有快照 |
| `anchor_status` | text NOT NULL CHECK (`anchor_status IN ('aligned','timed','fallback')`) | 是否命中 sentence unit |
| `confidence` | numeric(4,3) CHECK (0..1) | 结构/时间锚点置信度 |
| `flags` | jsonb NOT NULL DEFAULT `'{}'` | `speaker`、`tags`（core/evidence/turn/qa）、`key_point`、`glossary_terms` |
| `created_at / updated_at` | timestamptz | |

约束与索引：

- `UNIQUE (brief_id, node_key)`。
- `(brief_id, parent_id, ordinal)` 普通索引；`(brief_id, kind, start_ms)`；`(alignment_unit_id)`。
- `CHECK (kind = 'root' OR (start_ms IS NOT NULL AND end_ms IS NOT NULL AND end_ms > start_ms))`。
- `CHECK (parent_id IS NULL OR parent_id <> id)`。
- 覆盖校验：同一 brief 的 sentence 节点必须覆盖 `0..duration_ms` 无空洞（允许句间静音），ordinal 单调；生成审核时跑 SQL 断言。

### `brief_node_texts`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `node_id` | uuid NOT NULL REFERENCES `brief_nodes(id)` ON DELETE CASCADE | |
| `lang` | text NOT NULL CHECK (`lang IN ('en','zh')`) | 原文 + L1 |
| `title` | text | 章节/段落标题；句子可空 |
| `body` | text | 原文、译文或摘要 |
| `spoken_text` | text | 口语连读形式，仅句子 |
| `summary` | text | 章节/段落 gist |
| `source` | text NOT NULL CHECK (`source IN ('alignment','utterance','human','llm','legacy')`) | |
| `model_version` | text | |
| `confidence` | numeric(4,3) CHECK (0..1) | 翻译/文案置信度 |
| `review_status` | text NOT NULL CHECK (`review_status IN ('draft','ai_draft','approved','rejected')`) | 译文可单独审核 |
| `metadata` | jsonb NOT NULL DEFAULT `'{}'` | 词汇高亮、术语引用 |
| `created_at / updated_at` | timestamptz | |

- `UNIQUE (node_id, lang)`。
- 句子英文 `body` 默认来自对齐单元的 `text`；若存在已发布 `transcript_version_id`，以 surface token 为准并保留 token 引用；`spoken_text` 来自对齐单元。`brief_node_texts` 只服务展示，不反向成为字幕权威。
- 章节/段落的中英文 `title`、`summary` 各一行；root 节点的 `body` 可存摘要，`overview` 仍保留结构化列表。
- 若翻译失败或未审核，仍保留英文节点；API 按 `support_lang` 回退到 `en` 并在 DTO 标 `translation_status='missing'`，不显示半截中文。

### `brief_sessions`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 也是 `core.activity_events.session_id` |
| `brief_id` | uuid NOT NULL REFERENCES `material_briefs(id)` ON DELETE RESTRICT | 历史会话不随 brief 删除 |
| `user_id` | uuid REFERENCES `users(id)` ON DELETE SET NULL | |
| `anonymous_id` | uuid | 与 guidance 一致；不存明文设备信息 |
| `client_session_id` | text CHECK (length BETWEEN 8 AND 120) | 前端生成，幂等 |
| `entry_source` | text NOT NULL CHECK (`entry_source IN ('listening_card','segment_list','deep_link','training_return','prototype')`) | 入口归因 |
| `support_lang` | text NOT NULL | |
| `status` | text NOT NULL CHECK (`status IN ('active','handed_off','abandoned')`) | |
| `handoff_mode` | text CHECK (`handoff_mode IN ('full','selected')`) | 交接时写入 |
| `range_start_ms / range_end_ms` | integer | 交接范围 |
| `selected_node_ids` | jsonb NOT NULL DEFAULT `'[]'` | 句子节点 id 数组；可不相邻 |
| `intent_tags` | text[] NOT NULL DEFAULT `'{}'` | |
| `listening_session_id` | uuid REFERENCES `listening.sessions(id)` ON DELETE SET NULL | 交接后回填；新增列见下 |
| `started_at / last_event_at / ended_at` | timestamptz | |
| `metadata` | jsonb NOT NULL DEFAULT `'{}'` | 客户端、实验分组、UA 摘要 |

- `CHECK (user_id IS NOT NULL OR anonymous_id IS NOT NULL)`。
- 部分唯一索引：`(user_id, client_session_id) WHERE user_id IS NOT NULL`、`(anonymous_id, client_session_id) WHERE anonymous_id IS NOT NULL`。
- 索引：`(brief_id, started_at DESC)`、`(user_id, started_at DESC)`、`(anonymous_id, started_at DESC)`。
- Preview 镜头打开即创建 session；关闭/离开 30 分钟无事件标 `abandoned`；交接成功标 `handed_off`。
- `listening.sessions` 新增可空 `brief_session_id uuid`（逻辑关联，避免跨表循环外键）；`preview_mode` 仍保留，导览交接写 `full/partial`，跳过写 `skipped`。

### `brief_events`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `seq` | bigint GENERATED ALWAYS AS IDENTITY UNIQUE | 对账顺序 |
| `brief_session_id` | uuid NOT NULL REFERENCES `brief_sessions(id)` ON DELETE CASCADE | |
| `client_event_id` | text NOT NULL CHECK (length BETWEEN 8 AND 80) | 去重 |
| `event_type` | text NOT NULL，CHECK 枚举见下方事件字典（17 项） | |
| `lens` | text NOT NULL DEFAULT `'preview'` CHECK (`lens IN ('preview','learn','review','recite','create')`) | 事件所属镜头；brief_events 首版固定 `preview`，为统一分析保留 |
| `node_id` | uuid | 句子/章节节点；不设外键，保留历史 |
| `chapter_node_id` | uuid | 便于漏斗按章聚合 |
| `position_ms` | integer CHECK (>=0) | 试听/查看位置 |
| `payload` | jsonb NOT NULL DEFAULT `'{}'` | 事件属性 |
| `client_ts` | timestamptz | 客户端时间 |
| `server_ts` | timestamptz NOT NULL DEFAULT now() | |
| `envelope_version` | smallint CHECK (envelope_version = 1) | 1 = 应已双写 core |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

- `UNIQUE (brief_session_id, client_event_id)`。
- 索引：`(brief_session_id, created_at)`、`(event_type, created_at)`、`(lens, event_type, created_at)`、`(chapter_node_id)`、`(envelope_version) WHERE envelope_version = 1`。
- 批量上报上限 100 条/请求；同事务写模块表后逐条 SAVEPOINT 写 `core.activity_events`；失败只回滚该 SAVEPOINT，模块事件保留并记日志/返回 `mirrored:false`。

### 事件字典

| `event_type` | 触发 | 必填 payload |
| --- | --- | --- |
| `brief_open` | Preview 镜头首次可见 | `entry_source`、`brief_version`、`support_lang`、`viewport` |
| `brief_section` | 区域曝光/停留 ≥1s | `section`（hero/structure/rail/compose/handoff）、`dwell_ms` |
| `brief_structure_expand` | 展开/收起章节或段落 | `node_id`、`node_kind`、`action=expand/collapse` |
| `brief_sentence_view` | 句子详情打开或句子在视口停留 ≥1.5s | `node_id`、`chapter_node_id`、`source=panel/inline` |
| `brief_select` | 勾选句子/段落/章节 | `node_id`、`node_kind`、`selected_count`、`selection_range_ms` |
| `brief_deselect` | 取消勾选 | 同上 |
| `brief_filter` | 切换筛选 | `filter`（all/core/evidence/turn/qa/speaker:*）、`match_count` |
| `brief_audio_preview` | 播放/暂停/seek 试听 | `action`、`position_ms`、`duration_ms` |
| `brief_intent_select` | 切换学习意图 | `intent`、`active`、`intent_tags` |
| `brief_note_save` | 保存私人备注 | `note_id`、`length`、`node_id?` |
| `brief_question_ask` | 提交问题 | `question_id`、`length`、`node_id?`、`guidance_message_id?` |
| `brief_handoff_open` | 打开交接单 | `mode`、`selected_count`、`range_start_ms/range_end_ms` |
| `brief_handoff_start` | 确认进入听力 | `mode`、`selected_node_ids`、`intent_tags`、`listening_session_id?` |
| `brief_resume` | 已看过态点继续导览 | `last_node_id`、`seen_at` |
| `brief_replay` | 重看完整导览 | `brief_version` |
| `brief_skip` | 跳过导览/直接训练 | `reason_code`、`source` |
| `brief_fallback` | Preview 回退旧预看 | `reason`（flag/404/parse/timeout） |

事件属性通用字段：`brief_id`、`brief_version`、`support_lang`、`surface='brief'`、`lens='preview'`、`client_ts`。句子级事件必须带 `chapter_node_id` 与 `node_id`；选择/交接事件带 `selected_node_ids` 或范围。

`lens_switch` 属于工作台层事件，由前端直接写 `core.activity_events`（`module_id='workbench'`），不写入 `brief_events`；brief 事件只描述 Preview 镜头内部行为。

### 与 `core.activity_events` 的镜像

| `brief_events` | `core.activity_events` |
| --- | --- |
| `brief_session_id` | `session_id` |
| — | `module_id='brief'`（独立表面，不与 listening 漏斗混算） |
| `client_event_id` | `client_event_id` |
| `event_type` | `event_type`（迁移扩展白名单） |
| `lens` | `payload.lens`（brief 固定 `preview`；`core.activity_events` 暂不加列） |
| `segment_id::text`（来自 brief） | `content_item_id` |
| `material_briefs.content_item_uuid` | `content_item_uuid`（0015 已加列） |
| `node_id` / `alignment_unit_id` | `annotation_id`（优先 node_id；payload 内保留 alignment_unit_id） |
| `material_briefs.alignment_version_id` | `content_version_id`（逻辑指向对齐版本） |
| `client_ts` | `client_ts` |
| `payload` + brief 上下文 | `payload`（`brief` 子对象：`brief_id/version/node_kind/chapter_node_id/selection_count/filter/mode/intent_tags`） |
| `brief_sessions.user_id/anonymous_id` | 同名/同语义列 |
| — | `schema_version='1.0'`、`experiment_id/variant/model_version` 可空 |

- `core.activity_events` 的 `event_type` CHECK 需新增上述事件类型；`module_id` 只校验长度，无需改约束。
- 对账脚本 `scripts/reconcile_brief_events.py`：按 `envelope_version=1` 比对 missing/mismatched/core_only；历史 null 单独计数。
- 若产品坚持所有学习行为归入 `listening` 模块，可把 `module_id` 改为 `listening` 并在 `payload.surface='brief'` 区分；本 ADR 选择独立 `brief` 以免污染听力正确率/时长。

### `brief_notes`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `brief_session_id` | uuid NOT NULL REFERENCES `brief_sessions(id)` ON DELETE CASCADE | |
| `node_id` | uuid | 关联句子/章节；可空 |
| `kind` | text NOT NULL CHECK (`kind IN ('note','question','answer')`) | |
| `role` | text NOT NULL CHECK (`role IN ('user','assistant')`) | |
| `body` | text NOT NULL CHECK (length BETWEEN 1 AND 4000) | 用户备注/问题/AI 回答 |
| `language` | text NOT NULL CHECK (`language IN ('zh','en')`) | |
| `visibility` | text NOT NULL DEFAULT `'private'` CHECK (`visibility IN ('private','shared')`) | 首版只 private |
| `citations` | jsonb NOT NULL DEFAULT `'[]'` | `[{"node_id":"...","alignment_unit_id":"...","start_ms":...}]` |
| `guidance_session_id` | uuid REFERENCES `guidance.sessions(id)` ON DELETE SET NULL | AI 问答复用 |
| `guidance_message_id` | uuid REFERENCES `guidance.messages(id)` ON DELETE SET NULL | 用户问题或助手回答 |
| `ai_generated` | boolean NOT NULL DEFAULT false | 回答必须标 AI 草稿/复核 |
| `model_version` | text | |
| `review_status` | text CHECK (`review_status IN ('ai_draft','human_reviewed','rejected')`) | |
| `confidence` | numeric(4,3) CHECK (0..1) | |
| `created_at / updated_at` | timestamptz | |

- 索引：`(brief_session_id, created_at)`、`(node_id)`。
- 私人备注只写 `brief_notes`；问题与 AI 回答同时写 `guidance.sessions/messages`，`brief_notes` 保存展示副本与 citations，避免 Preview 依赖 guidance 的上下文结构。
- 词汇释义不复制到 notes；`overview.glossary_refs` 指向 `guidance.knowledge_entries.id` 或 `term_key`，复用现有知识条目。
- AI 回答必须带 `ai_generated=true` 与 `review_status='ai_draft'`；前端显示“AI 草稿”，不得伪装人工。低置信度/无引用回答标记 `needs_review`，不进入长期记忆。

### `brief_progress`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `user_id` | uuid REFERENCES `users(id)` ON DELETE CASCADE | |
| `anonymous_id` | uuid | |
| `content_item_uuid` | uuid NOT NULL REFERENCES `core.content_items(id)` ON DELETE CASCADE | |
| `brief_id` | uuid REFERENCES `material_briefs(id)` ON DELETE SET NULL | 最近版本 |
| `last_node_id` | uuid | 上次句子/章节 |
| `last_position_ms` | integer CHECK (>=0) | 上次试听/滚动位置 |
| `seen_at` | timestamptz | 已看过判定 |
| `seen_brief_version` | integer | 看过的版本 |
| `handoff_count` | integer NOT NULL DEFAULT 0 CHECK (>=0) | |
| `last_handoff_at` | timestamptz | |
| `selection_node_ids` | jsonb NOT NULL DEFAULT `'[]'` | 恢复选择 |
| `intent_tags` | text[] NOT NULL DEFAULT `'{}'` | |
| `support_lang` | text NOT NULL DEFAULT `'zh'` | |
| `updated_at` | timestamptz NOT NULL DEFAULT now() | |

- `CHECK (user_id IS NOT NULL OR anonymous_id IS NOT NULL)`。
- 部分唯一索引：`(user_id, content_item_uuid) WHERE user_id IS NOT NULL`、`(anonymous_id, content_item_uuid) WHERE anonymous_id IS NOT NULL`。
- 登录合并：匿名 progress 在登录后可迁移/合并到 user；冲突取 `updated_at` 较新，`handoff_count` 相加，选择取最近。
- `seen_at` 触发：`brief_handoff_start` 或阅读阈值（见 ADR 0021）。`brief_open` 不直接算 seen。

## 版本、哈希、置信度与审核

### 版本

- `version` 从 1 递增；相同 `content_hash` 复用，不新增。
- `is_current` 每个 `(content_item_uuid, support_lang)` 仅一条；发布新版本时用事务把旧行置 false、新行置 true。
- 已 `published` 的 brief 行及其节点/文本不可原地修改；编辑必须复制新版本（与 ADR 0017 的整轨快照思路一致）。
- `alignment_version_id` 变化视为内容变化：即使文本未变，也要新版本，因为锚点可能变；旧版本可回看。
- 与通用版本链的映射：`material_briefs` 对应 `core.content_versions(kind='brief', content_item_uuid, language=support_lang)`；brief 的 `content_hash` 必须等于 ContentVersion 的 `content_hash`；`is_current` 只在兼容期使用，新读取路径按 PublishedPointer 取当前版本。
- 本节只描述 brief 局部投影；canonical 的 ChangeSet / 审核 / 发布 / 回滚语义以 ADR 0024 为准。回滚 = 新建 brief 版本与 ContentVersion，再移动发布指针；不得改写旧行或删除旧版本。

### `content_hash`

规范化 JSON（键排序、数组按 `ordinal` 排序）后 sha256：

```
{
  "schema_version": "brief-v1",
  "content_item_uuid": "...",
  "alignment_version_id": "...",
  "support_lang": "zh",
  "title": "...",
  "overview": {...},
  "nodes": [{"node_key":"c1","kind":"chapter","ordinal":0,"start_ms":0,"end_ms":26200,
             "parent_key":null,"alignment_unit_id":null,"texts":{"zh":{...},"en":{...}}}]
}
```

- `content_hash` 只覆盖内容与锚点，不覆盖 `is_current/status/reviewed_by/published_at`。
- 相同 hash 的生成请求命中缓存；人工修改文案会产生新 hash。
- `alignment_version_id` 或节点时间变化也会改变 hash，避免“旧导览套新对齐”。

### `confidence`

- 存储 0–1；来源：LLM 自评、结构校验通过率、翻译回译相似度、锚点命中率的加权；具体权重在实现时定版。
- 展示：学习者不显示数字，只显示“AI 草稿 / 已复核”徽标；审核后台显示分项。
- 门禁：`confidence < 0.75` 或存在漏句/时间重叠/未锚定句子时，`review_status` 不得直接 `approved`；必须 `in_review`。
- 人工审核通过后可覆盖 confidence；`reviewed_by/reviewed_at` 是发布依据，不是 confidence。

### 审核

- `draft`（新建）→ `ai_draft`（生成完成）→ `in_review`（提交审核）→ `approved` / `rejected`。
- 学习者 API 默认只返回 `status='published'` 且 `review_status='approved'` 或 `source='legacy'`。
- 内部预览可用 `include_draft=true`，必须鉴权；前端显示“AI 草稿，未复核”。
- 翻译可单独 `rejected`，但英文结构仍可发布；API 返回 `translation_status='missing'`，L1 切换显示“暂无中文辅助”。

## 生成、缓存与回退

### 生成流程

1. 解析 `core.content_items` 注册行；缺失则按 ADR 0018 注册。
2. 取当前 `core.alignment_versions` 与 `alignment_units(level='sentence')`，以及字幕/utterance 作为文本来源。
3. 生成骨架：章节（标题/时间范围）→ 段落（标题/停顿/说话人转折）→ 句子（优先对齐单元）。所有句子必须覆盖时间轴；不连续/缺口写 `anchor_status='timed'` 并进审核。
4. LLM 生成标题、章节 gist、摘要、learn/audience/path、L1 翻译、关键句标签；规则校验：
   - 句子数/时间覆盖与对齐单元一致；
   - 父子时间包含关系、ordinal 单调；
   - 无空标题/空句子；译文非空或明确标记缺失；
   - 词汇高亮只引用现有 `guidance.knowledge_entries`；
   - 关键句必须能在节点中找到对应时间。
5. 写 `material_briefs(status='generating')` + 节点/文本草稿；完成后 `status='draft'` + `review_status='ai_draft'`；审核通过后 `status='published'`。
6. 审核后台（不在本阶段）可编辑标题/文本/节点；保存生成新版本。
7. 发布：`review_status='approved'`、`status='published'`、`published_at`、`is_current=true`。

### 缓存

- 读缓存：`(content_item_uuid, support_lang, content_hash)` 唯一；生成前先算输入 hash（对齐版本 + 字幕 hash + prompt/model + support_lang），命中直接复用。
- 页面缓存：ETag = `content_hash`；`GET` 支持 `If-None-Match` 返回 304；CDN 只缓存已发布版本，不缓存草稿。
- 渲染快照（可选）：发布时写 `render_snapshot jsonb`（整页 DTO），读取优先快照；节点更新必须新版本，避免快照与树不一致。

### 回退链

```
当前 approved brief（support_lang）
  → 同素材 en brief（翻译缺失时）
  → legacy listening.previews 适配 DTO（source='legacy'）
  → 空态/错误态（音频与字幕仍可用）
```

- brief 存在但 `alignment_version_id` 落后于当前对齐：返回 `stale=true`，前端标“导览待更新”；7 天内继续可读，之后回退 legacy/空态。
- 生成失败：`status='failed'`，记录 `metadata.error_code`；不影响旧 preview 与听力。
- 旧 preview 适配 DTO 时：章节来自 `structure`，句子来自对齐单元；缺少段落/翻译/意图时对应区域隐藏，不伪造。

## 旧数据迁移与兼容

### `listening.previews` 迁移

- 不删除旧表；`listening.previews` 继续服务旧 `PreviewGate`。
- 回填脚本 `scripts/backfill_material_briefs.py`（默认 dry-run，`--apply` 才写）：
  1. 解析 preview 的 `segment_id` → `core.content_items` 注册行；
  2. 取该 segment 最新 `alignment_versions`；
  3. 用 `structure` 的章节标题/时间/摘要创建 chapter 节点；
  4. 用 `alignment_units(level='sentence')` 创建 sentence 节点；找不到时按 utterance/字幕时间创建 `timed` 节点；
  5. 每个 chapter 先建 1 个 paragraph（legacy 无段落信息），`node_key='p-legacy-{n}'`，并标记 `anchor_status='fallback'`；
  6. `overview` 写入 `summary/key_points/glossary`；`learn/audience/path` 为空，前端隐藏空卡片；
  7. 写 `material_briefs(source='legacy', generation_method='legacy', review_status='approved', status='published', confidence=1.0, version=1, is_current=true)`。
- 迁移后 `GET` 优先新表；若新表无行或适配失败，回退旧 preview。旧 `preview_views` 不迁移，保留历史聚合；新 `brief_progress` 从新事件开始。
- 旧 `preview_*` 事件不重命名、不回填；报表用 `surface=preview|brief` 区分，跨切换期不能直接把两段漏斗相加。

### 旧事件与会话

- `listening.events` 的 `preview_*` 类型继续合法；旧进程不受影响。
- 历史 240 条预看事件中仅 2 条有 core 副本；不补写，避免制造虚假时间线；研究分析明确标注“2B 前未镜像”。
- `listening.sessions.preview_mode` 保留；新交接可写 `full/partial/skipped`；新增 `brief_session_id` 可空，旧行保持 NULL。
- `preview_views` 的 `quiz_answers/helpful` 缺陷不修历史；新 `brief_notes` / `brief_events` 用正确字段，旧数据只读。

### 迁移顺序与回滚

1. 迁移 `0017_material_brief`：建 7 张表、索引、事件类型白名单、`listening.sessions.brief_session_id`（可空）。
2. 部署 API/前端（flag 关闭）。
3. dry-run 回填 → 抽样校验 → apply。
4. 打开 flag 灰度；保留嵌入预看回退。
5. 回滚：关闭 flag；`downgrade()` 删除新表与新增列、恢复 `core.activity_events` 类型白名单；`listening.previews` 与旧事件不动。已写入的新数据会丢失，生产回滚前需导出。

## API 与 DTO 草案

| 方法/路径 | 作用 |
| --- | --- |
| `GET /api/v1/listening/briefs/by-segment/{segment_id}?lang=zh` | 当前已发布导览 DTO；带 `source=legacy` 回退、`stale`、`review_status` |
| `POST /api/v1/listening/briefs/{brief_id}/sessions` | Preview 打开创建 `brief_session`，返回 session id + 当前进度 |
| `POST /api/v1/listening/brief-sessions/{id}/events` | 批量事件（≤100），同事务镜像 core |
| `PATCH /api/v1/listening/brief-sessions/{id}/progress` | 更新 last_node/selection/intent/seen（也可由事件派生） |
| `POST /api/v1/listening/brief-sessions/{id}/notes` | 保存私人备注 |
| `POST /api/v1/listening/brief-sessions/{id}/questions` | 提问；复用 guidance，返回 AI 草稿 + citations |
| `POST /api/v1/listening/brief-sessions/{id}/handoff` | 写交接字段，创建/关联 listening session，返回训练参数 |
| `GET /api/v1/listening/briefs/{brief_id}` | 详情（管理/审核用，需鉴权） |

DTO 顶层包含：`brief_id/version/content_hash/source/review_status/stale/alignment_version_id/support_lang/title/overview/nodes/glossary/progress/session_id`。句子节点包含 `id/node_key/start_ms/end_ms/text/spoken_text/translation/tags/speaker/alignment_unit_id`。不返回 `reviewed_by` 等内部字段给学习者。

## 验收与校验

实现时至少跑以下断言：

- 每个 published/current brief 的 sentence 节点覆盖整段时长，无重叠；`start_ms/end_ms` 单调。
- sentence 节点 `alignment_unit_id` 若存在，必须属于同一 `alignment_version_id` 且 `level='sentence'`。
- `content_hash` 唯一且与规范化内容一致；相同输入不产生第二个版本。
- 每个 `(content_item_uuid,support_lang)` 只有一个 `is_current`。
- `approved` 行必须有 `reviewed_by`（legacy 除外）。
- `brief_events` 每行有 session；`envelope_version=1` 的行在 core 有副本或进入对账差异。
- `brief_notes` 的 AI 回答 `ai_generated=true` 且 citations 可解析到当前/历史节点。
- 旧 preview 存在时新表为空也能回退；回填 dry-run 计数与 apply 后计数一致。

## 与 ADR 0023 / 0024 的关系

- **ADR 0023（Lens 工作台）**：`brief_sessions` / `brief_events` / `brief_notes` / `brief_progress` 是 Preview 镜头的存储；镜头切换保持 Selection / Playback / MaskState / Notes，不重建 brief 会话。`brief_events.lens` 固定 `preview`，工作台 `lens_switch` 另写 `core.activity_events`。
- **ADR 0024（忠实转写与版本）**：`material_briefs.content_version_id` 指向通用版本；`transcript_version_id` 固定生成时的文本层；`brief_node_texts` 的句子文本引用 surface，不覆盖。发布指针、回滚、个人覆盖层、派生数据重算以 ADR 0024 为准。
- **ADR 0025（尝试与错误）**：Preview 产生的正式尝试（如自测）写 `core.attempts` 并绑定 `content_version_id` / `alignment_version_id` / `transcript_version_id`；`brief_events` 只记录交互，不冒充尝试。

## 后果与限制

- 7 张表 + 事件镜像增加写入与维护成本；首版 66 句/素材规模很小，存储不是瓶颈，审核人力才是。
- 句子节点以生成时的对齐版本为准；后续对齐修改会令导览 stale，需要重新生成/审核，不能静默复用。
- 段落边界没有权威对齐数据，首版可能按章节粗分；legacy 回填只有 1 段/章，体验弱于新生成。
- L1 翻译与摘要可能错误；confidence 不是正确性证明，发布仍依赖人工。低置信度导览可以展示但必须带“AI 草稿”标识，是否允许学习者看到由产品决定。
- `brief_notes` 可能含个人信息；首版只 private，需补保留期、导出/删除与合规说明。
- `alignment_unit_id` 不设外键，历史节点可能在单元清理后悬空；文本快照保证展示，统计需用 `alignment_version_id` 判有效性。
- `content_hash` 的规范化实现必须跨语言一致（键排序、空值、数字格式）；否则缓存会失效或误命中。
- 独立 `brief` 事件不进入听力漏斗；跨表面分析必须显式合并 `surface`，不能把 `brief_handoff_start` 当作听力开始。
- 旧 `preview_views` 的 quiz/helpful 缺陷不修复；历史数据只能作为低可信参考。
- `content_version_id` / `transcript_version_id` 在迁移前为空；双写期必须校验 brief `content_hash` 与 ContentVersion 一致，否则会出现“brief 已换版、发布指针未动”的静默漂移。
- `lens` 首版只落在 `brief_events` 与 core `payload`；跨镜头报表需要统一事件视图，不能只查 `brief_events`。
- 通用版本表尚未创建；本 ADR 的 `version/is_current` 仍是当前实现，草案与迁移不得被理解为已上线。
- 本 ADR 未实现后台审核 UI、生成任务队列、配额与成本控制；这些在实现阶段另立任务。
