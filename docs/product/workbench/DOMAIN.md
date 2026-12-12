# 镜头工作台领域模型（DOMAIN）

- 状态：设计评审稿 v0.1（未建表、未迁移、未改业务代码）
- 日期：2026-12-09
- 依据：`PRODUCT.md` 的对象投影契约；ADR 0024（版本）、0025（尝试）、0027（画布优先）
- 关联：`INTERACTION.md`、`SCREENS.md`、`ACCEPTANCE.md`、`docs/data/drafts/2026-12-09-*.md`
- 目标读者：数据、后端、前端、研究

## 1. 边界与口径

1. 本文定义“工作台需要什么对象与状态”，不是可执行迁移；SQL/Alembic 另立任务。
2. 现有数据库基线：v0.10.0 盘点 **103 张基表 + 12 个视图**；v0.11.0 新增 4 张基表（`core.alignment_versions`、`core.content_items`、`core.lemmas`、`core.word_forms`），0016 实测 **107 张基表 + 12 个视图**（Alembic head `0016_envelope_lexicon`）。本文 §8 的逐表映射以 0016/107 为基线；0017 工作台切片（2026-12-09）再新增 6 张 core 表，当前 **113 张基表**（head `0017_workbench_slice`），新增表见 §8.5 与 ADR 0027。
3. 复用优先：已有 `content_items`、`subtitle_versions`、`utterances`、`alignment_*`、`lemmas/word_forms`、`knowledge_entries`、`activity_events`、`mastery_states`、`speaking.attempts` 等不复制；新表只补“对象树、任意锚点、通用版本、个人层、复习/计划/片单”缺口。
4. 命名消歧：
   - **Material（素材）**：一段可学习的素材（当前为 224.6s 的访谈片段），对应遗留 `public.segments` 行 + `core.content_items` 身份。
   - **Asset（资产）**：视频/音频/字幕/封面等媒体资产，对应 `video_sources` / `media_assets` / `subtitle_versions`。
   - **Segment（结构对象）**：画布中的任一节点；物理表 **`core.structure_segments`**，**不是** `public.segments`。遗留 `public.segments` 是 Material 的片段行，本文不改名、不删除。
   - **Occurrence（出现）**：morpheme/letter_cluster 在具体素材中的一次出现；是一等 Segment（`level=morpheme/letter_cluster`），有独立 `segment_uid` 与字符/时间锚点。
   - **DefinitionRef（定义引用）**：occurrence 的 `definition_ref` 指向一个 **KnowledgeEntryVersion**（`core.content_versions(kind='knowledge_entry')`）；发布时钉住，升级显式。
5. 三类数据严格分开：
   - **Canonical**：经 ChangeSet/审核/PublishedPointer 发布的内容版本；学习者只读。
   - **Personal**：笔记、掩码、提问、个人切分/合并、视口、镜头偏好、片单；只属于本人。
   - **Derived**：布局、摘要建议、难度、推荐、评分、自动分段等；带模型/算法版本，可重算，不冒充人工结论。

## 2. 对象层级与身份

### 2.1 对象层级

```
Material（素材根）
├─ Chapter（章/结构节点）
│  ├─ Paragraph（段）
│  │  ├─ Sentence（句）
│  │  │  ├─ Chunk（语块，可嵌套一层）
│  │  │  │  └─ Word（词）
│  │  │  │     ├─ Morpheme（词根/词缀）
│  │  │  │     └─ LetterCluster（字母组合）
│  │  └─ Summary（段摘要，派生）
│  └─ Summary（章摘要，派生）
└─ Summary（素材摘要，派生）
```

- `level` 枚举：`material / chapter / paragraph / sentence / chunk / word / morpheme / letter_cluster / summary`。
- `chapter` / `paragraph` 是“结构节点”；`summary` 是“派生节点”，挂在其作用域下，不参与时间轴顺序。
- `chunk` 可以嵌套（短语套短语），默认最多 2 层；`word` 的父节点可以是 `chunk` 或 `sentence`。
- `morpheme` / `letter_cluster` 是 **occurrence 一等对象**：父节点是 `word`，用字符区间定位，不单独占时间轴（时间继承 word）；定义由 `definition_ref` 指向 `KnowledgeEntryVersion`，不在节点上复制释义。
- 每个对象有**一个主父节点**；交叉关系（同义词、变体、知识条目）通过引用/证据表表达，不建第二棵树。

### 2.2 对象身份（ObjectRef）

```json
{
  "materialId": "content_item_uuid",
  "segmentUid": "stable-object-uuid",
  "contentVersionId": "structure-content-version-uuid",
  "level": "word",
  "range": {
    "startMs": 8120,
    "endMs": 8640,
    "startTokenOrdinal": 42,
    "endTokenOrdinal": 42,
    "charStart": 0,
    "charEnd": 8
  },
  "label": "commitment"
}
```

- `segment_uid`：跨版本稳定的对象 ID；同一对象在 v1/v2 中保持同一个 uid。
- `content_version_id`：这个对象所在的结构版本；没有版本的对象引用无效。
- `start/end`、token ordinal、char range：锚点快照；用于版本变化后的 `exact/moved/missing` 解析。
- 展示用 `stable_key`（如 `s3/w2/m1`）只用于调试与日志，不作为跨版本身份。

### 2.3 对象与证据链

| 对象层 | 主要来源 | 证据/锚点 |
| --- | --- | --- |
| material | `core.content_items` + `public.segments` + `video_sources` | 时长、来源、许可、能力级别 |
| chapter/paragraph | 发布结构版本（AI/人工/导入） | `start_ms/end_ms`、标题、摘要；无对齐单元时 `anchor_status='timed'` |
| sentence | 发布结构版本；优先 `alignment_units(level='sentence')` | `utterances`、`alignment_unit_id`、transcript token 范围 |
| chunk | 发布结构版本；知识条目/短语/语法现象 | `alignment_units(level='chunk')`、`phrases/phrase_occurrences`、token 范围 |
| word | 发布结构版本；`alignment_units(level='word')`、`transcript_tokens` | `word_occurrences`、`lemmas/word_forms`、token |
| morpheme/letter_cluster | **occurrence 一等对象**：发布结构版本里的一次出现 | 独立 `segment_uid`、字符区间、继承 word 时间；`definition_ref` 指向 `KnowledgeEntryVersion` |
| summary | 内容 AI/人工生成，挂在作用域下 | 作用域 `segment_uid` + 版本；不伪造逐词时间 |

## 3. 实体总表（概念 → 物理表）

| 实体（用户口径） | 物理表 | 身份 | 版本绑定 | 说明 |
| --- | --- | --- | --- | --- |
| Material | `core.content_items` + `public.segments` + `public.video_sources` | `content_item_uuid` | `content_versions(kind='structure')` | 素材片段；`public.segments` 只是 legacy 片段行 |
| Asset | `public.video_sources` / `public.media_assets` / `public.subtitle_versions` | asset id | 字幕版本；媒体资产不可变 | A/B/C 能力在 metadata |
| Segment | **`core.structure_segments`（新增）** | `segment_uid` | `content_version_id` | 结构对象树；父/子、时间/文本范围 |
| TranscriptVersion | **`core.transcript_versions`（新增）** | `id` | `content_version_id` | surface/normalized/interpretation 三层 |
| Token | **`core.transcript_tokens`（新增）** | `id` | `transcript_version_id` | 词/语气/停顿/重叠等逐 token |
| Annotation | **`core.annotations` + `core.annotation_targets`（新增）** | `id` | target 的 `content_version_id` | 笔记/提问/掩码/切分合并共用锚点 |
| KnowledgeEntry / KnowledgeEntryVersion | `guidance.knowledge_entries`（扩展）+ `guidance.evidence_links`（扩展） | `content_item_uuid` | `content_version_id` = **KnowledgeEntryVersion**（`kind='knowledge_entry'`） | 词根/词缀/字母组合/语块/句型的定义；occurrence 通过 `definition_ref` 钉住版 |
| ChangeSet | **`core.change_sets`（新增）** | `id` | `base_content_version_id` | 可评审变更批次 |
| ContentVersion | **`core.content_versions`（新增）** | `id` | `parent_version_id` / `version_no` | 通用不可变版本 |
| PublishedPointer | **`core.published_pointers`（新增）** | `id` | `content_version_id` | 每个 key 唯一发布指针 |
| ReviewTask | **`core.review_tasks`（新增）** | `id` | `target_content_version_id` | 复习队列任务 |
| PersonalOverlay | **`core.personal_overlays`（新增）** + `core.personal_snapshots` | `id` | `base_version_id` | 视口/镜头/掩码/个人切分等；四字段 `base_version_id/origin/status/proposed_change` |
| Attempt | **`core.attempts`（新增）** | `id` | content/alignment/transcript 版本 | 跨模态尝试 |
| ErrorType | **`core.error_types` + `core.error_pairs`（新增）** | `code` / `pair_key` | 由尝试引用 | 错误分类字典 |
| EventLog | `core.activity_events`（扩展）+ 模块事件表 | `id` | `content_version_id` | 统一事件信封；模块明细 |
| LearnerProfile | `public.user_profiles`（扩展）+ `language.learner_languages` + `public.learning_goals` + **`core.profile_signals`（新增）** | `user_id` / `anonymous_id` | 信号 append-only | 冷启动与渐进画像 |
| Plan | **`core.plans` + `core.plan_items`（新增）** | `id` | `input_snapshot` | 后置、数据驱动；Preview 不写 |
| Playlist | **`core.playlists` + `core.playlist_items`（新增）** | `id` | item 的 `content_version_id` | 个人/共享片单 |

## 4. 最小表集定义

> 只列工作台新增/扩展的关键表；`content_versions`、`change_sets`、`personal_overlays`、`transcript_versions`、`attempts` 等完整字段见 `docs/data/drafts/2026-12-09-*.md`，本文只补工作台相关约束与扩展。

### 4.1 Material / Asset

**Material**

- 身份：`core.content_items(module='listening', kind='segment', source_id=public.segments.id)`。
- 读取视图：`core.materials`（现有）返回标题、来源、时间、许可、状态。
- 关键字段（现有，不复制）：`content_item_uuid`、`segment_id`、`video_source_id`、`duration_seconds`、`license_status`、`availability_status`、`metadata`。
- 扩展建议：`metadata.capability_tier`（A/B/C）、`metadata.structure_status`、`metadata.transcript_status`；不新建 Material 表。
- 观察：当前库只有 1 个 video_source + 1 个 segment + 66 utterances + 701 word occurrences；工作台首版以这段真实素材为基线。

**Asset**

- 视频/音频/封面：`public.video_sources` + `public.media_assets`；`asset_type` 区分 video/audio/poster。
- 字幕载体：`public.subtitle_versions`（不可变整轨文本 + `content_hash`）；平台字幕 `kind/source` 标记为参考。
- 外部 B/C 级素材：不下载、不转存；`media_assets` 可为空，播放走官方嵌入/播放器 API；能力徽章读 `metadata.capability`。
- 资产不进入工作台版本链；字幕/转写/结构各自有版本；资产删除不影响历史版本引用（读取时标 missing）。

### 4.2 Segment（`core.structure_segments`）

结构对象树。**不要**与 `public.segments` 混淆。

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | 版本内行 ID |
| `segment_uid` | uuid NOT NULL | 跨版本稳定对象 ID |
| `content_version_id` | uuid NOT NULL REFERENCES `core.content_versions(id)` ON DELETE RESTRICT | 必须 `kind='structure'` |
| `material_content_item_uuid` | uuid NOT NULL REFERENCES `core.content_items(id)` | 素材身份 |
| `parent_id` | uuid REFERENCES `core.structure_segments(id)` ON DELETE RESTRICT | 版本内父节点 |
| `parent_uid` | uuid | 跨版本父对象 ID；根为空 |
| `level` | text NOT NULL CHECK (`material/chapter/paragraph/sentence/chunk/word/morpheme/letter_cluster/summary`) | 对象层 |
| `ordinal` | integer NOT NULL CHECK (>=0) | 同级顺序 |
| `stable_key` | text NOT NULL | 版本内稳定键，如 `s3/c2/w1` |
| `path` | text NOT NULL | 物化路径（stable_key 用 `/` 连接），用于祖先查询 |
| `start_ms` / `end_ms` | integer | 时间范围；`end_ms > start_ms`（summary 继承作用域） |
| `start_token_ordinal` / `end_token_ordinal` | integer | 文本范围；可空；`end >= start` |
| `char_start` / `char_end` | integer | 子词字符区间；可空；`end > start` |
| `text_surface` | text | 版本快照（surface/展示文本） |
| `text_normalized` | text | 规范文本；不回写 surface |
| `label` | text | 章/段标题、摘要标题 |
| `language` | text NOT NULL DEFAULT `'en'` | 文本语言 |
| `anchor_status` | text NOT NULL CHECK (`aligned/timed/derived/fallback`) | 对齐/时间/派生/回退 |
| `alignment_unit_id` | uuid REFERENCES `core.alignment_units(id)` ON DELETE SET NULL | 证据锚点；可空 |
| `primary_token_id` | uuid REFERENCES `core.transcript_tokens(id)` ON DELETE SET NULL | word 的主 token |
| `knowledge_entry_id` | uuid REFERENCES `guidance.knowledge_entries(id)` ON DELETE SET NULL | 定义所属知识条目身份（反查用）；可空 |
| `definition_ref` | uuid REFERENCES `core.content_versions(id)` ON DELETE RESTRICT | **定义版本指针**：必须指向 `kind='knowledge_entry'` 的 ContentVersion（即 KnowledgeEntryVersion）；morpheme/letter_cluster/chunk 发布时应非空 |
| `source` | text NOT NULL CHECK (`human/ai/llm/asr/platform/import/hybrid`) | 来源 |
| `model_version` / `prompt_version` | text | AI 生成时记录 |
| `confidence` | numeric(4,3) CHECK (0–1) | 结构/锚点置信度 |
| `review_status` | text NOT NULL DEFAULT `'draft'` CHECK (`draft/ai_draft/in_review/approved/rejected`) | 节点审核；父版本发布门禁 |
| `derived_from_id` | uuid REFERENCES `core.structure_segments(id)` ON DELETE SET NULL | 派生/拆分来源 |
| `flags` | jsonb NOT NULL DEFAULT `'{}'` | 口语现象、关键点、词性等 |
| `metadata` | jsonb NOT NULL DEFAULT `'{}'` | 生成任务、旧节点 id、布局提示 |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

约束与索引：

- `UNIQUE (content_version_id, stable_key)`；`UNIQUE (content_version_id, segment_uid)`。
- 部分唯一索引：`(content_version_id) WHERE level='material'`（每个结构版本一个根）。
- `CHECK (parent_id IS NULL OR parent_id <> id)`；`CHECK (level='material' OR parent_id IS NOT NULL)`。
- `CHECK (start_ms IS NULL OR end_ms IS NULL OR end_ms > start_ms)`；summary 必须有作用域范围。
- `definition_ref` 目标必须是同 Material 的 `kind='knowledge_entry'` 版本；发布版本内禁止指向 draft/rejected 定义。
- 索引：`(material_content_item_uuid, segment_uid)`、`(content_version_id, parent_id, ordinal)`、`(content_version_id, level, start_ms)`、`(parent_uid)`、`(alignment_unit_id)`、`(knowledge_entry_id)`、`(definition_ref)`。
- 发布后不可原地改；编辑/拆分/合并产生新 `content_version` 与新节点行；旧行保留。升级 `definition_ref` 也是显式变更：新结构版本 + changelog 事件，不原地 UPDATE 已发布行。
- `segment_uid` 在同一素材内稳定复用；新版本对账按 `(level, parent_uid, start_ms, text_surface/lemma)` 匹配；无法匹配的旧 uid 标 `retired`（通过 metadata），不静默复用给别的对象。

### 4.3 TranscriptVersion / Token

直接采用 `docs/data/drafts/2026-12-09-transcript-version-token.md`，工作台补充：

- `core.transcript_versions`：`content_version_id` 一对一；`layer ∈ surface/normalized/interpretation`；`source_language`；`subtitle_version_id`；`is_reference`；`review_status`；`content_hash`。
- `core.transcript_tokens`：`ordinal`、`surface`、`normalized`、`start_ms/end_ms`、`speaker_id`、`utterance_id`、`alignment_unit_id`、`word_occurrence_id`、`lemma_id/word_form_id`、`flags[]`、`alternatives[]`、`confidence`、`char_start/char_end`。
- 工作台对象引用 Token 时使用 token `id` + `ordinal`；word 对象的 `primary_token_id` 指向词 token；chunk/sentence 用 token ordinal 范围。
- 平台字幕只作 `is_reference=true`；结构画布可以显示“参考文本”，但不得把它标成 `published surface`。
- 旧 cleaned 字幕回填为 `normalized` baseline（`source='import'`）；不伪造 surface。

### 4.4 Annotation（笔记/提问/掩码/切分合并）

**`core.annotations`**

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `owner_user_id` | uuid REFERENCES `users(id)` ON DELETE CASCADE | 可空 |
| `anonymous_id` | uuid | 可空；与 guidance/brief 一致 |
| `material_content_item_uuid` | uuid NOT NULL REFERENCES `core.content_items(id)` | |
| `kind` | text NOT NULL CHECK (`note/question/mask/split/merge/bookmark/proposal`) | 同一套锚点 |
| `body` | text | note/question 必填；mask/split/merge 可空 |
| `language` | text | 正文语言 |
| `payload` | jsonb NOT NULL DEFAULT `'{}'` | mask 模式、切分结果、合并成员、回答引用等 |
| `visibility` | text NOT NULL DEFAULT `'private'` CHECK (`private/shared`) | 首版默认 private |
| `status` | text NOT NULL DEFAULT `'active'` CHECK (`active/resolved/archived/merged/rejected`) | |
| `provenance` | text NOT NULL DEFAULT `'human'` CHECK (`human/ai/import`) | |
| `model_version` / `prompt_version` | text | AI 提议时记录 |
| `confidence` | numeric(4,3) CHECK (0–1) | |
| `review_status` | text NOT NULL DEFAULT `'none'` CHECK (`none/ai_draft/human_reviewed/rejected`) | |
| `guidance_session_id` / `guidance_message_id` | uuid REFERENCES guidance.* | 提问/回答复用 |
| `created_at` / `updated_at` | timestamptz | |

- `CHECK (owner_user_id IS NOT NULL OR anonymous_id IS NOT NULL)`。
- 索引：`(owner_user_id, material_content_item_uuid, created_at DESC)`、`(anonymous_id, material_content_item_uuid, created_at DESC)`、`(material_content_item_uuid, kind, status)`、GIN `payload`。
- 笔记/提问可编辑；每次编辑写事件；删除按用户删除/保留期，不物理删历史审计（用 `status='archived'`）。

**`core.annotation_targets`**

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `annotation_id` | uuid NOT NULL REFERENCES `core.annotations(id)` ON DELETE CASCADE | |
| `segment_uid` | uuid NOT NULL | 对象稳定 ID |
| `content_version_id` | uuid NOT NULL REFERENCES `core.content_versions(id)` ON DELETE RESTRICT | 锚定版本 |
| `anchor_kind` | text NOT NULL CHECK (`object/range/mask`) | |
| `level` | text NOT NULL | 冗余，便于查询 |
| `start_ms` / `end_ms` | integer | 时间快照 |
| `start_token_ordinal` / `end_token_ordinal` | integer | 文本快照 |
| `char_start` / `char_end` | integer | 子词快照 |
| `surface_snapshot` | text | 锚定时的文本 |
| `resolution` | text NOT NULL DEFAULT `'exact'` CHECK (`exact/moved/missing`) | 读取时计算/物化 |
| `metadata` | jsonb NOT NULL DEFAULT `'{}'` | |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

- `UNIQUE (annotation_id, segment_uid, content_version_id, start_ms, end_ms)`。
- 复合外键建议：`(content_version_id, segment_uid) REFERENCES core.structure_segments(content_version_id, segment_uid) ON DELETE RESTRICT`；若目标不是结构节点（例如纯 token 层），仍需先有对应 word/material 节点。
- 多对象掩码/切分/合并写多行 targets；一行一个对象。
- 锚点不可变；修改笔记正文不改变 targets；重新锚定创建新 annotation 或更新 targets（需事件）。
- 版本变化时：目标版本行仍存在 → `resolution='exact'`；同 uid 在新版本存在但范围变化 → `moved`；不存在 → `missing`；UI 显示“锚点来自 vN”，不静默重挂。

**切分/合并语义**

- `kind='split'`：payload `{parentUid, childUids[], boundary:{tokenOrdinal|ms}}`；targets 包含 parent 与 children。
- `kind='merge'`：payload `{memberUids[], mergedUid, range}`；targets 包含所有成员。
- **只引用、不复制**：payload 只存 canonical 的 `segment_uid` / 范围 / 边界，不复制 `text_surface`；正文始终从 canonical 版本读。
- 个人切分/合并写 `personal_overlays`（`kind='structure_edit'`，`proposed_change` 存上述 diff）与 annotation；不改 canonical。
- canonical 更新后，`base_version_id` 过期的个人切分/合并标“基于旧版本”，不自动重算、不静默合并。
- “提交建议”创建 `change_sets(kind='structure')`，diff 引用 annotation；批准后生成新 structure version。**Preview 切片不实现公开提交**。

### 4.5 KnowledgeEntry / KnowledgeEntryVersion / DefinitionRef

复用 `guidance.knowledge_entries`，但把“身份”和“定义版本”拆开：

- **KnowledgeEntry（身份）**：`guidance.knowledge_entries` 保存词条身份与类型，不持有唯一可变正文；新增 `content_item_uuid`（全局身份）。
- **KnowledgeEntryVersion（定义版本）**：`core.content_versions(kind='knowledge_entry')` 的不可变节点；payload 存释义、形态、词族、例句、来源、置信度。`guidance.knowledge_entries.content_version_id` 只表示“当前建议版本”，**不代表已发布素材跟随**。
- **Occurrence（出现）**：`core.structure_segments` 中 `level=morpheme/letter_cluster` 的行，独立 `segment_uid` + 字符/时间锚点；`definition_ref` 指向某个 KnowledgeEntryVersion。occurrence 不复制释义，也不因知识库出新版而自动改 ref。
- **发布钉住**：结构版本发布时，`definition_ref` 默认填发布当时知识库的 published 指针（同 `kind='knowledge_entry'` + language）；发布后不可原地改。
- **升级显式**：换用新定义必须走 ChangeSet → 新结构版本，更新 `definition_ref`，并写 `definition_ref_upgraded` changelog 事件（逐 occurrence 记录 old_ref → new_ref）；旧笔记/旧尝试仍读旧结构版本的旧 ref。
- **content_pins**：素材/片单可 pin 知识库版本作为读取提示；它不替代每个 occurrence 的 `definition_ref`，也不自动改写已发布结构。
- `type` 扩展：`word / root / affix / letter_cluster / chunk / pattern / sentence_pattern`；现有词条类型保留。
- `guidance.evidence_links` 扩展：`material_content_item_uuid`、`segment_uid`、`content_version_id`、`char_start/char_end`、`start_ms/end_ms`、`relation`（occurrence/definition/source）；用于证据反查，不承担版本指针。

### 4.6 ChangeSet / ContentVersion / PublishedPointer

直接采用 `docs/data/drafts/2026-12-09-content-version-model.md`：

- `core.change_sets`：草稿/in_review/approved/rejected/merged/abandoned；`diff`、`impact_analysis`、`base_content_version_id`。
- `core.content_versions`：不可变版本节点；`kind` 包含 `structure/transcript/alignment/brief/knowledge_entry/playlist`；`status` 状态机；`content_hash`；`payload`/`payload_ref`。
- `core.content_version_status_events`：append-only 状态日志。
- `core.published_pointers`：每个 `(content_item_uuid, kind, language)` 唯一；目标必须 published。
- `core.content_pins`：素材/片单 pin 旧定义。
- `core.derived_artifacts`：布局、摘要建议、难度、推荐等；带 `input_version_ids`、`model_version`、`recompute_key`、`status=fresh/stale`。
- 工作台结构版本：`kind='structure'`；`payload` 存 `{schema_version, root_uid, node_count, transcript_version_id, alignment_version_id}`；节点行在 `structure_segments`。
- 发布/回滚：只移动指针；旧版本/旧尝试不变；回滚 = 以旧版本为 base 新建版本，不把指针指回旧行（除非显式撤稿策略）。

### 4.7 ReviewTask

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `user_id` | uuid NOT NULL REFERENCES `users(id)` ON DELETE CASCADE | |
| `material_content_item_uuid` | uuid REFERENCES `core.content_items(id)` ON DELETE SET NULL | 可跨素材 |
| `target_segment_uid` | uuid | 可空（跨素材/全局任务） |
| `target_content_version_id` | uuid REFERENCES `core.content_versions(id)` ON DELETE SET NULL | |
| `kind` | text NOT NULL CHECK (`recall/review/calibration/repair`) | |
| `status` | text NOT NULL DEFAULT `'pending'` CHECK (`pending/in_progress/done/snoozed/cancelled`) | |
| `due_at` | timestamptz | |
| `priority` | smallint NOT NULL DEFAULT 3 CHECK (1–5) | |
| `source` | text NOT NULL CHECK (`attempt/mastery/plan/manual/system`) | |
| `source_ref` | text | attempt/error/plan item id |
| `payload` | jsonb NOT NULL DEFAULT `'{}'` | 推荐理由、掩码难度等 |
| `created_at` / `updated_at` / `completed_at` | timestamptz | |

- 索引：`(user_id, status, due_at)`、`(material_content_item_uuid, target_segment_uid)`、`(source, source_ref)`。
- ReviewTask 是队列任务，不是掌握度；掌握度仍在 `public.mastery_states`。
- 任务完成写事件；内容版本变化时任务不重写，标 `stale` 由 Plan/Review 读模型处理。

### 4.8 PersonalOverlay / Snapshot

采用 `docs/data/drafts/2026-12-09-content-version-model.md` 的 `personal_overlays` / `personal_snapshots`，扩展四字段与最小个人层路径。

**四字段（每条 overlay 必填/有默认）**

| 字段 | 类型/约束 | 说明 |
| --- | --- | --- |
| `base_version_id` | uuid NOT NULL REFERENCES `core.content_versions(id)` ON DELETE RESTRICT | 写入时所基于的 canonical 版本；canonical 更新后不自动改 |
| `origin` | text NOT NULL DEFAULT `'personal'` CHECK (`personal/suggested/published`) | 来源；Preview 只产生 personal |
| `status` | text NOT NULL DEFAULT `'draft'` CHECK (`draft/submitted/accepted/rejected`) | `submitted+` 为公开提交预留；Preview 不实现 |
| `proposed_change` | jsonb NOT NULL DEFAULT `'{}'` | diff；split/merge 只存 uid/范围/边界，不复制正文 |

**kind 与 payload**

- `personal_overlays.kind`：`viewport / lens_preset / track_preference / mask_layer / structure_edit / note_layer`；`layout_mode` 预留给后续自由拖拽。
- `lens` 列（新增，可空）：viewport 行以 `(owner, material_content_item_uuid, lens)` 唯一；切换镜头读目标镜头视口，没有记录时继承当前视口再另存。
- `overlay` 示例（viewport 行）：
  ```json
  {
    "viewport": {"x": 120, "y": -40, "zoom": 1.25, "focusUid": "..."},
    "lens": "preview",
    "tracks": {"video": true, "audio": true, "text": true},
    "masks": [{"annotationId": "...", "mode": "recall_first"}],
    "structureEdits": [{"annotationId": "...", "kind": "split"}],
    "startIntent": {"segmentUid": "...", "contentVersionId": "...", "startMs": 32000, "label": "句 12"},
    "playheadMs": 32100,
    "collapsedUids": ["..."],
    "rate": 1.0,
    "nodePositions": {}
  }
  ```
- `structure_edit` 的 `proposed_change`：`{ops:[{op:'split', parentUid, childUids, boundary}, {op:'merge', memberUids, mergedUid, range}]}`；只引用 canonical，不存 `text_surface`。
- `nodePositions`：可选节点位置（`segment_uid → {x,y}`），为后续“布局模式”预留；Preview 不写。
- `startIntent`：每个素材最多一个当前值；覆盖写新值并保留事件；只用于 Preview/Learn 的起点定位，不是 `plan_items`（C6/A-10）。
- `personal_snapshots.state`：`{selection, playhead, viewport, lens, tracks, masks, openNotes, stateDigest}`；用于恢复/对比/撤销。
- **旧版本标记**：`base_version_id` 不等于当前 published 指针时，读取标 `stale=true`，UI 显示“基于旧版本（vN）”；不自动合并、不重算个人切分。
- 约束：只有本人可读写；匿名本地 + 登录合并；不进入 PublishedPointer；不共享（片单共享另表）。
- **导出/删除（Preview 最小路径）**：单素材个人层可导出 JSON（含四字段与锚点引用）；删除按 ADR 0026 与用户 CASCADE，写事件，不物理删审计副本。

### 4.9 Attempt / ErrorType

采用 `docs/data/drafts/2026-12-09-attempt-error-fingerprint.md`，工作台补充：

- `target_kind` 扩展为：`material/chapter/paragraph/sentence/chunk/word/morpheme/letter_cluster/summary/token/structure/...`。
- 每次尝试必须绑定 `content_version_id`；文本/字幕目标带 `transcript_version_id`；听辨/对齐目标带 `alignment_version_id`。
- `mask` 是尝试时的掩码快照，不是当前 UI 状态。
- `reveal_only` 与 `recall_first` 互斥；`content_or_alignment` 错误 → `is_invalid=true`，不计入掌握度/指纹。
- 旧尝试不因新版本发布/回滚而重新判分；统计按版本分组；UI 可提供“在新版本重试”创建新 attempt。

### 4.10 EventLog

`core.activity_events` 是统一信封；模块表保留明细。工作台扩展：

| 列 | 变更 | 说明 |
| --- | --- | --- |
| `lens` | 新增 text，CHECK 五镜头 | 镜头维度；brief_events 已有，core 暂在 payload；本次建议提升为列 |
| `target_kind` | 新增 text | object/token/annotation/plan/playlist 等 |
| `target_segment_uid` | 新增 uuid | 对象级事件可直接查询 |
| `state_digest` | 新增 char(64) | 镜头切换/快照的状态摘要 |
| `surface` | 新增 text | `workbench/discover/plan/create` |

- 保留现有 `content_item_uuid`、`content_version_id`、`annotation_id`、`payload`、`client_event_id`、`schema_version`。
- 索引：`(target_segment_uid, created_at)`、`(lens, event_type, created_at)`、`(content_item_uuid, created_at)`。
- 模块表：`listening.events`、`reading.events`、`writing.events`、`guidance.events`、`brief_events`（未来）；工作台事件不替代模块明细。
- `lens_switch` 不算学习正确率；`attempt_*` 才进尝试统计。

事件字典见 §7。

### 4.11 LearnerProfile

实体由四部分组成，不新建单体大表：

| 组成 | 表 | 作用 |
| --- | --- | --- |
| 身份/偏好 | `public.user_profiles`（扩展） | 语言、水平、兴趣、偏好、`profile_state`、`profile_confidence`、`last_calibrated_at` |
| 语言库 | `language.learner_languages` | 多语言、角色、熟练度、主语言 |
| 目标 | `public.learning_goals` | 目标类型、目标值、截止、状态 |
| 证据 | **`core.profile_signals`（新增）** | 自报/行为/尝试/系统推断的 append-only 信号 |

`core.profile_signals`：

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `user_id` / `anonymous_id` | uuid | 至少一个 |
| `signal_type` | text CHECK (`goal/level/interest/constraint/calibration/preference/material_fit`) | |
| `signal_key` | text | 稳定键，如 `target_level`、`interest:business` |
| `value` | jsonb NOT NULL | 值/分布 |
| `confidence` | numeric(4,3) CHECK (0–1) | |
| `source` | text CHECK (`self_report/behavior/attempt/system/import`) | |
| `evidence_ref` | text | 事件/尝试/素材 id |
| `expires_at` | timestamptz | 可空；短期兴趣可过期 |
| `created_at` | timestamptz | |

- 索引：`(user_id, signal_type, created_at DESC)`、`(anonymous_id, ...)`、`(signal_key)`。
- 读取视图取每个 key 的最新有效信号；不覆盖历史。
- 画像状态：`cold_start`（无有效信号）→ `provisional`（有自报/行为但未校准）→ `calibrated`（有内容锚定校准）。可回退到 provisional（信号过期/用户修改）。
- 校准只在素材有样本/字幕时进行；无锚点时写 `calibration_skipped`，不生成假分数。

### 4.12 Plan

| 表 | 关键列 | 说明 |
| --- | --- | --- |
| `core.plans` | `id`、`user_id`、`status(draft/active/completed/archived)`、`horizon_start/end`、`generated_by(system/user)`、`model_version`、`input_snapshot jsonb`、`created_at/updated_at` | 计划头；`input_snapshot` 记录画像信号、掌握度、ReviewTask、可用时间 |
| `core.plan_items` | `id`、`plan_id`、`scheduled_for`、`kind(study/review/calibrate/create/rest)`、`material_content_item_uuid`、`segment_uid`、`content_version_id`、`review_task_id`、`estimated_minutes`、`status(pending/done/skipped/rescheduled)`、`rationale`、`ordinal`、`payload` | 计划项；引用材质/对象/复习任务 |

- 索引：`plans(user_id,status,horizon_start)`、`plan_items(plan_id,scheduled_for,ordinal)`。
- 计划由系统提议、用户确认/编辑；Preview 不写 plan；计划项必须能追溯到画像/尝试/复习任务，不允许硬编码。
- 计划生成/调整写事件；旧计划保留，不覆盖。

### 4.13 Playlist

| 表 | 关键列 | 说明 |
| --- | --- | --- |
| `core.playlists` | `id`、`owner_user_id`、`title`、`description`、`visibility(private/shared)`、`status(active/archived)`、`created_at/updated_at` | 片单头 |
| `core.playlist_items` | `id`、`playlist_id`、`ordinal`、`target_kind(material/segment/annotation)`、`material_content_item_uuid`、`segment_uid`、`content_version_id`、`note`、`created_at` | 片单项；共享时锁定版本 |

- 索引：`playlists(owner_user_id,status,updated_at)`、`playlist_items(playlist_id,ordinal)`。
- 个人片单默认 private；共享片单必须显式发布/分享，并固定 item 的 `content_version_id`，避免内容换版后片单漂移。
- 片单不是学习计划；不参与复习调度。

## 5. 状态机

### 5.1 内容版本

```
draft ──► reviewed ──► published ──► superseded
  │           │             │
  │           └──► rejected └──► retracted
  └──► rejected
```

- `published → superseded`：新版本发布；旧版本保留。
- `published → retracted`：撤稿；指针移到替代版本或删除，读取方处理空态。
- 回滚 = 以旧版本为 base 新建版本，审核后移动指针；不原地改状态。

### 5.2 Annotation

```
active ──► resolved
  │          │
  ├──► archived
  └──► merged（split/merge 被接受/合并）
```

- `rejected` 用于 AI 提议/提交建议被拒；保留记录。

### 5.3 ReviewTask

```
pending ──► in_progress ──► done
   │             │
   ├──► snoozed ─┘
   └──► cancelled
```

### 5.4 Plan / PlanItem

```
Plan: draft ──► active ──► completed / archived
PlanItem: pending ──► done / skipped / rescheduled
```

### 5.5 Attempt

```
recorded ──► scored ──► (valid) 
        └──► invalidated（content/alignment error、重复、撤回）
```

- `scored_at` 可空；未评分不阻塞展示。
- `invalidated` 保留原记录；不进入掌握度/指纹。

## 6. 关系与 ERD

### 6.1 核心关系

- `content_items 1 ── n content_versions`：身份 → 版本。
- `content_versions 1 ── n structure_segments`：结构版本 → 对象树。
- `content_versions 1 ── 1 transcript_versions`（每个 layer 一条）→ `transcript_tokens`。
- `content_items 1 ── n published_pointers`：每个 `(kind,language)` 一个当前指针。
- `change_sets 1 ── n content_versions`：一次变更产生一个/多个版本。
- `annotations n ── n structure_segments`（通过 `annotation_targets`）：任意对象锚点。
- `structure_segments.definition_ref → content_versions(kind='knowledge_entry')`：occurrence 钉住定义版本；`knowledge_entry_id` 仅反查身份。
- `attempts n ── 1 content_versions`；`attempts n ── 1 transcript_versions / alignment_versions`（按目标）。
- `review_tasks` 引用 material/segment/content_version；`plan_items` 引用 review_task/material/segment。
- `playlist_items` 引用 material/segment/annotation；共享时固定版本。
- `personal_overlays/personal_snapshots` 引用 user + material + base version；不进入发布链。

### 6.2 ERD（canonical）

```mermaid
erDiagram
  CONTENT_ITEMS ||--o{ CONTENT_VERSIONS : "identity to versions"
  CONTENT_VERSIONS ||--o{ STRUCTURE_SEGMENTS : "structure payload"
  CONTENT_VERSIONS ||--o{ STRUCTURE_SEGMENTS : "definition pin"
  CONTENT_VERSIONS ||--o{ TRANSCRIPT_VERSIONS : "transcript payload"
  TRANSCRIPT_VERSIONS ||--o{ TRANSCRIPT_TOKENS : "contains"
  CHANGE_SETS ||--o{ CONTENT_VERSIONS : "produces"
  CONTENT_VERSIONS ||--o{ CHANGE_SETS : "base"
  PUBLISHED_POINTERS }o--|| CONTENT_ITEMS : "key"
  PUBLISHED_POINTERS }o--|| CONTENT_VERSIONS : "target"
  CONTENT_ITEMS ||--o{ KNOWLEDGE_ENTRIES : "defines"
  CONTENT_VERSIONS ||--o{ KNOWLEDGE_ENTRIES : "definition version"
  ANNOTATIONS ||--o{ ANNOTATION_TARGETS : "targets"
  STRUCTURE_SEGMENTS ||--o{ ANNOTATION_TARGETS : "anchored"
  CONTENT_VERSIONS ||--o{ ATTEMPTS : "bound version"
  ATTEMPTS ||--o{ ATTEMPT_ERRORS : "errors"
  ERROR_TYPES ||--o{ ATTEMPT_ERRORS : "classifies"
```

### 6.3 ERD（personal / learning）

```mermaid
erDiagram
  USERS ||--o{ ANNOTATIONS : "owns"
  USERS ||--o{ PERSONAL_OVERLAYS : "owns"
  USERS ||--o{ PERSONAL_SNAPSHOTS : "owns"
  USERS ||--o{ ATTEMPTS : "makes"
  USERS ||--o{ REVIEW_TASKS : "owns"
  USERS ||--o{ PLANS : "owns"
  USERS ||--o{ PLAYLISTS : "owns"
  PLANS ||--o{ PLAN_ITEMS : "contains"
  PLAYLISTS ||--o{ PLAYLIST_ITEMS : "contains"
  ANNOTATIONS ||--o{ ANNOTATION_TARGETS : "targets"
  STRUCTURE_SEGMENTS ||--o{ ANNOTATION_TARGETS : "anchored"
  ATTEMPTS ||--o{ REVIEW_TASKS : "generates"
  PLAN_ITEMS }o--|| REVIEW_TASKS : "references"
```

> Mermaid 只表达主关系；完整字段/约束以 §4 与 schema 草案为准。

## 7. 事件字典（工作台）

所有事件写 `core.activity_events`（统一信封），必要明细写模块表。通用 payload：`schema_version`、`module_id='workbench'`、`session_id`、`content_item_uuid`、`content_version_id`、`lens`、`target_kind`、`target_segment_uid`、`selection`、`client_ts`。

| 事件 | 触发 | 必填 payload |
| --- | --- | --- |
| `workbench_open` | 工作台首帧可见 | `entry_source`、`material_id`、`structure_version_id`、`viewport` |
| `workbench_close` | 离开/隐藏 | `dwell_ms`、`last_selection`、`state_digest` |
| `lens_switch` | 镜头切换 | `from_lens`、`to_lens`、`state_digest` |
| `selection_change` | 选择总线变更 | `source`（canvas/stage/tree/keyboard）、`from`、`to`、`multi` |
| `viewport_change` | 平移/缩放/聚焦 | `x`、`y`、`zoom`、`focus_uid` |
| `stage_dock_change` | dock 展开/折叠/改宽 | `size`、`collapsed` |
| `track_visibility_change` | 三轨显隐/静音 | `track`、`visible`、`reason` |
| `object_action` | 对象动作 | `action`（locate/play/loop/note/ask/mask/split/merge）、`target`、`version` |
| `annotation_created` | 笔记/提问/掩码/切分 | `annotation_id`、`kind`、`targets[]` |
| `annotation_updated` | 编辑/解决/归档 | `annotation_id`、`field` |
| `mask_applied` | 掩码应用/清除 | `mode`、`targets[]`、`scope` |
| `split_proposed` / `merge_proposed` | 个人切分/合并 | `parent_uid`、`children[]`、`boundary`、`base_version_id` |
| `personal_overlay_exported` / `personal_overlay_deleted` | 个人层导出/删除 | `kind`、`material_id`、`overlay_ids[]` |
| `discovery_answer` | Discovery chips/跳过 | `question_key`、`value`、`skipped` |
| `profile_signal` | 画像信号写入 | `signal_type`、`signal_key`、`confidence`、`source` |
| `calibration_started` / `calibration_completed` / `calibration_skipped` | 内容锚定校准 | `material_id`、`reason`（skipped）、`attempt_ids` |
| `plan_generated` / `plan_item_completed` | 计划后置 | `plan_id`、`inputs`、`item_id` |
| `playlist_created` / `playlist_item_added` | 片单 | `playlist_id`、`target`、`ordinal` |
| `content_version_published` / `content_version_rolled_back` | 版本发布/回滚 | `content_version_id`、`previous_pointer` |
| `definition_ref_upgraded` | 显式升级 occurrence 定义 | `from_ref`、`to_ref`、`segment_uids[]`、`change_set_id` |
| `attempt_recorded` / `attempt_scored` / `attempt_invalidated` | 尝试 | 见 ADR 0025 |
| `review_task_scheduled` / `review_task_completed` | 复习 | `task_id`、`due_at`、`target` |

不写入事件的内容：密码/token、完整 PII、未脱敏音频、用户自由文本原文（仅存长度/语言/引用 id；正文在 annotations，受同意与保留期约束）。

## 8. 与现有表的逐表映射（0016 基线 107 张基表）

### 8.1 口径说明

- v0.10.0 基线 103 张；v0.11.0 新增 4 张（下表标 `*`）。0016 共 107 张；0017 再新增 6 张（§8.5 落地子集），当前 113 张。
- 处置：**复用**（不改结构/语义）、**扩展**（加列/加索引/加枚举值）、**保留**（legacy/只读/不新写）、**不接入**（非目标，不删）。
- 视图不计入基表数（0016 基线 107，0017 后 113）；单独列在 §8.3。

### 8.2 基表

#### core（10）

| # | 表 | 作用 | 处置 | 与新模型的关系 |
| --- | --- | --- | --- | --- |
| 1 | `core.activity_events` | 统一事件信封 | 扩展 | 新增 `lens/target_kind/target_segment_uid/state_digest/surface`；工作台事件入口 |
| 2 | `core.alignment_unit_words` | 词级对齐连接 | 复用 | Token/word 的证据链 |
| 3 | `core.alignment_units` | 句/语块/词/现象对齐 | 复用 | `structure_segments.alignment_unit_id` 的证据；不复制 |
| 4 | `core.alignment_versions` * | 对齐整轨版本 | 扩展 | 增加 `transcript_version_id`；结构版本绑定 |
| 5 | `core.content_items` * | 全局内容身份 | 复用 | Material/KnowledgeEntry 的 `content_item_uuid` |
| 6 | `core.hint_states` | 提示状态 | 复用 | Attempt 的 hint 引用 |
| 7 | `core.lemmas` * | 词元身份 | 复用 | Token/word 的 `lemma_id` |
| 8 | `core.onboarding_states` | 模块 onboarding | 复用 | Discovery 可读；不新增一次性流程 |
| 9 | `core.pronunciation_events` | 发音事件 | 复用 | Recite/口语尝试证据 |
| 10 | `core.word_forms` * | 词形身份 | 复用 | Token/word 的 `word_form_id` |

#### guidance（7）

| # | 表 | 作用 | 处置 | 与新模型的关系 |
| --- | --- | --- | --- | --- |
| 11 | `guidance.events` | 引导事件 | 复用 | 提问/回答事件明细 |
| 12 | `guidance.evidence_links` | 知识条目证据 | 扩展 | 增加 material/segment/content_version/char/time；作为 occurrence 锚点 |
| 13 | `guidance.feedback` | 反馈 | 复用 | AI/人工反馈 |
| 14 | `guidance.hints` | 提示内容 | 复用 | 提示卡片 |
| 15 | `guidance.knowledge_entries` | 知识条目 | 扩展 | 增加 `content_item_uuid`；`content_version_id` 指向当前建议 KnowledgeEntryVersion；类型扩展 root/affix/letter_cluster/chunk/pattern |
| 16 | `guidance.messages` | AI 消息 | 复用 | Ask AI 引用与回答 |
| 17 | `guidance.sessions` | 引导会话 | 复用 | Ask AI 会话 |

#### language（7）

| # | 表 | 作用 | 处置 | 与新模型的关系 |
| --- | --- | --- | --- | --- |
| 18 | `language.assessment_adapters` | 评估适配器 | 复用 | 校准/评分适配器注册 |
| 19 | `language.content_tags` | 内容语言标签 | 复用 | 素材语言/能力标签 |
| 20 | `language.events` | 语言事件 | 复用 | 语言设置/切换事件 |
| 21 | `language.learner_languages` | 学习者语言库 | 复用 | LearnerProfile 的语言/熟练度 |
| 22 | `language.registry` | 语言包注册 | 复用 | 支持语言 |
| 23 | `language.settings` | 语言设置 | 复用 | 主语言/目标语言 |
| 24 | `language.ui_messages` | UI 文案 | 复用 | 本地化 |

#### listening（4）

| # | 表 | 作用 | 处置 | 与新模型的关系 |
| --- | --- | --- | --- | --- |
| 25 | `listening.events` | 听力模块事件 | 扩展 | 增加镜头/对象字段或 payload 约定；不替代 `core.activity_events` |
| 26 | `listening.preview_views` | 旧预看视图 | 保留 | legacy 报表；新 Preview 事件走 `brief_events`/core |
| 27 | `listening.previews` | 旧预看 JSONB | 保留 | 回退/迁移输入；不作为新结构权威 |
| 28 | `listening.sessions` | 听力会话 | 扩展 | 增加 `brief_session_id`（ADR 0022）、`content_version_id` 绑定 |

#### public（36）

| # | 表 | 作用 | 处置 | 与新模型的关系 |
| --- | --- | --- | --- | --- |
| 29 | `public.alembic_version` | 迁移版本 | 保留 | 基础设施，不是业务对象 |
| 30 | `public.auth_events` | 认证事件 | 复用 | 登录/安全审计 |
| 31 | `public.content_selections` | 早期选材 | 保留 | legacy；新 Discovery 走 profile_signals/discovery_* |
| 32 | `public.discovery_queries` | 发现查询 | 扩展 | 增加画像快照/语境；不做强制漏斗 |
| 33 | `public.discovery_results` | 发现结果 | 扩展 | 增加 material fit/why/能力级别 |
| 34 | `public.embeddings` | 向量 | 复用 | 相似素材/推荐 |
| 35 | `public.grammar_occurrences` | 语法现象 | 复用 | chunk/pattern 证据 |
| 36 | `public.grammar_patterns` | 语法模式 | 复用 | KnowledgeEntry 引用 |
| 37 | `public.language_notes` | 旧语言笔记 | 保留 | legacy；迁移到 `annotations` |
| 38 | `public.learning_goals` | 学习目标 | 复用 | LearnerProfile/Plan 输入 |
| 39 | `public.magic_link_tokens` | 魔法链接 | 复用 | 认证 |
| 40 | `public.mastery_states` | 掌握度 | 扩展 | 增加 model/decay/last_evidence；ReviewTask 的输入 |
| 41 | `public.media_assets` | 媒体资产 | 复用 | Asset |
| 42 | `public.pauses` | 停顿 | 复用 | Token pause 证据 |
| 43 | `public.phrase_occurrences` | 语块出现 | 复用 | chunk occurrence 证据 |
| 44 | `public.phrases` | 语块定义 | 复用 | KnowledgeEntry/chunk 引用 |
| 45 | `public.platforms` | 平台 | 复用 | 外部素材来源 |
| 46 | `public.point_ledger` | 积分 | 不接入 | 非目标；保留不删 |
| 47 | `public.practice_events` | 旧尝试 | 保留 | legacy；新写 `core.attempts` |
| 48 | `public.practice_sessions` | 旧练习会话 | 保留 | legacy |
| 49 | `public.processing_jobs` | 处理任务 | 复用 | 结构/转写/对齐生成任务 |
| 50 | `public.segments` | 素材片段（Material 行） | 复用 | **不是 Segment 实体**；Material 的 legacy ID |
| 51 | `public.sessions` | 登录会话 | 复用 | 认证 |
| 52 | `public.speakers` | 说话人 | 复用 | utterance/token |
| 53 | `public.subtitle_versions` | 字幕整轨 | 复用 | Transcript 文本载体；平台字幕仅参考 |
| 54 | `public.topics` | 主题 | 复用 | 画像/素材标签 |
| 55 | `public.user_credentials` | 凭据 | 复用 | 认证 |
| 56 | `public.user_identities` | 身份 | 复用 | 认证/合并 |
| 57 | `public.user_profiles` | 用户画像 | 扩展 | 增加 `profile_state/profile_confidence/last_calibrated_at` |
| 58 | `public.users` | 用户 | 复用 | 主体 |
| 59 | `public.utterances` | 句级锚点 | 复用 | sentence/token 时间/说话人 |
| 60 | `public.video_sources` | 视频源 | 复用 | Material/Asset |
| 61 | `public.video_topics` | 视频主题 | 复用 | 素材标签 |
| 62 | `public.word_occurrences` | 词出现 | 复用 | Token/word 词级证据 |
| 63 | `public.word_senses` | 词义 | 复用 | KnowledgeEntry 引用 |
| 64 | `public.words` | 词表 | 复用 | 词元/词形 legacy 投影 |

#### reading（12）

| # | 表 | 作用 | 处置 | 与新模型的关系 |
| --- | --- | --- | --- | --- |
| 65 | `reading.corrections` | 阅读纠错 | 复用 | 模块内；不并入工作台结构 |
| 66 | `reading.documents` | 阅读文档 | 复用 | 模块内；未来通过 content_items 接入 |
| 67 | `reading.events` | 阅读事件 | 复用 | 模块事件；core 镜像 |
| 68 | `reading.fold_group_members` | 折叠成员 | 复用 | 阅读结构，不复制到结构画布 |
| 69 | `reading.fold_groups` | 折叠组 | 复用 | 同上 |
| 70 | `reading.layers` | 阅读层 | 复用 | 同上 |
| 71 | `reading.paraphrase_units` | 改写单元 | 复用 | 阅读知识条目 |
| 72 | `reading.passages` | 阅读段落 | 复用 | 模块内 |
| 73 | `reading.sentences` | 阅读句 | 复用 | 模块内 |
| 74 | `reading.sessions` | 阅读会话 | 复用 | 模块内 |
| 75 | `reading.token_links` | Token 连接 | 复用 | 模块内 |
| 76 | `reading.tokens` | 阅读 token | 复用 | 模块内；不与 listening token 复制 |

#### research（16）

| # | 表 | 作用 | 处置 | 与新模型的关系 |
| --- | --- | --- | --- | --- |
| 77 | `research.assessments` | 评估 | 复用 | 校准/研究测量 |
| 78 | `research.assignments` | 实验分组 | 复用 | 实验 |
| 79 | `research.consents` | 同意 | 复用 | 录音/AI/研究同意 |
| 80 | `research.data_exports` | 导出 | 复用 | 个人数据导出 |
| 81 | `research.data_quality_checks` | 数据质量 | 复用 | 结构/转写校验 |
| 82 | `research.experiments` | 实验 | 复用 | 镜头/交互实验 |
| 83 | `research.exposures` | 暴露 | 复用 | 实验分组 |
| 84 | `research.feature_flags` | 功能开关 | 复用 | `lens_workbench_v1` 等 |
| 85 | `research.findings` | 研究发现 | 复用 | 研究结论 |
| 86 | `research.ingest_counters` | 摄取计数 | 复用 | 管线监控 |
| 87 | `research.metric_definitions` | 指标定义 | 复用 | 研究指标 |
| 88 | `research.metric_snapshots` | 指标快照 | 复用 | 报表 |
| 89 | `research.outcomes` | 结果 | 复用 | 实验/学习结果 |
| 90 | `research.pii_vault` | PII 隔离 | 复用 | 治理 |
| 91 | `research.subjects` | 受试者 | 复用 | 研究 |
| 92 | `research.variants` | 实验变体 | 复用 | 实验 |

#### speaking（6）

| # | 表 | 作用 | 处置 | 与新模型的关系 |
| --- | --- | --- | --- | --- |
| 93 | `speaking.attempt_actions` | 口语动作 | 复用 | 评分明细 |
| 94 | `speaking.attempt_scores` | 口语分数 | 复用 | 评分明细 |
| 95 | `speaking.attempts` | 口语尝试 | 扩展 | 增加 `learning_attempt_id` 指向 `core.attempts` |
| 96 | `speaking.feedback_items` | 口语反馈 | 复用 | 反馈明细 |
| 97 | `speaking.segments` | 口语切分 | 复用 | 发音单元；未来关联结构对象 |
| 98 | `speaking.sessions` | 口语会话 | 复用 | 模块会话 |

#### writing（9）

| # | 表 | 作用 | 处置 | 与新模型的关系 |
| --- | --- | --- | --- | --- |
| 99 | `writing.attempts` | 写作尝试 | 复用 | 模块内；未来 core.attempts 关联 |
| 100 | `writing.drafts` | 草稿 | 复用 | 模块内 |
| 101 | `writing.events` | 写作事件 | 复用 | 模块事件；core 镜像 |
| 102 | `writing.feedback` | 写作反馈 | 复用 | 模块内 |
| 103 | `writing.item_usage` | 题目使用 | 复用 | 模块内 |
| 104 | `writing.prompts` | 写作题 | 复用 | 模块内 |
| 105 | `writing.revisions` | 修订 | 复用 | 模块内 |
| 106 | `writing.sessions` | 写作会话 | 复用 | 模块内 |
| 107 | `writing.submissions` | 提交 | 复用 | 模块内 |

### 8.3 视图（12，不计入基表）

| 视图 | 处置 | 说明 |
| --- | --- | --- |
| `core.lexemes` | 复用 | 词元投影；工作台读词条时可用 |
| `core.materials` | 复用 | Material 的标题/来源/许可/时长投影；工作台首屏读它 |
| `core.media_assets` | 复用 | 有效媒体资产 |
| `core.phrases` | 复用 | 语块投影 |
| `core.practice_events` | 保留 | legacy 尝试只读 |
| `core.sentences` | 复用 | 句级投影；结构回填参考 |
| `core.transcripts` | 复用 | 转写投影；结构回填参考 |
| `public.v_segment_stats` | 复用 | 片段统计 |
| `public.v_video_catalog` | 复用 | 素材目录 |
| `research.consented_subjects` | 复用 | 研究同意 |
| `research.current_consents` | 复用 | 当前同意 |
| `research.daily_event_volume` | 复用 | 事件量监控 |

新增建议视图（未来，不建表）：`core.v_published_contents`、`core.v_structure_tree`、`core.v_object_anchors`、`core.v_review_queue`、`core.v_attempt_error_fingerprints`。

### 8.4 映射统计

| 处置 | 数量 | 说明 |
| --- | --- | --- |
| 复用 | 88 | 不改结构/语义；直接作为新模型的来源/证据 |
| 扩展 | 11 | `activity_events`、`alignment_versions`、`evidence_links`、`knowledge_entries`、`listening.events`、`listening.sessions`、`discovery_queries`、`discovery_results`、`mastery_states`、`user_profiles`、`speaking.attempts` |
| 保留 | 7 | `alembic_version`、`listening.preview_views`、`listening.previews`、`content_selections`、`language_notes`、`practice_events`、`practice_sessions` |
| 不接入 | 1 | `point_ledger`（非目标） |
| **合计** | **107** | 与 0016 基线一致（0017 后 113） |

### 8.5 新增表（23）

> 0017 工作台切片（2026-12-09）已落地其中 6 张：`core.content_versions`、`core.structure_segments`、`core.annotations`、`core.annotation_targets`、`core.personal_overlays`、`core.viewer_states`（`viewer_states` 为 Preview 视口记忆新增，不在 23 张内）；其余 17 张仍为契约稿。详见 ADR 0027 实现注记与 `PREVIEW_SLICE.md` §12。

| 组 | 表 | 对应实体 |
| --- | --- | --- |
| 结构/锚点 | `core.structure_segments`、`core.annotations`、`core.annotation_targets` | Segment、Annotation |
| 版本/治理 | `core.change_sets`、`core.content_versions`、`core.content_version_status_events`、`core.published_pointers`、`core.content_pins`、`core.derived_artifacts`、`core.personal_overlays`、`core.personal_snapshots` | ChangeSet、ContentVersion、PublishedPointer、PersonalOverlay |
| 转写 | `core.transcript_versions`、`core.transcript_tokens` | TranscriptVersion、Token |
| 尝试/错误 | `core.attempts`、`core.attempt_errors`、`core.error_types`、`core.error_pairs` | Attempt、ErrorType |
| 复习/画像/计划 | `core.review_tasks`、`core.profile_signals`、`core.plans`、`core.plan_items` | ReviewTask、LearnerProfile、Plan |
| 片单 | `core.playlists`、`core.playlist_items` | Playlist |

## 9. 版本、锚点与回滚规则

### 9.1 版本绑定

- 所有 canonical 对象/结构/转写/知识条目都必须有 `content_version_id`；发布可见性只认 `published_pointers`。
- occurrence 的 `definition_ref` 必须指向已发布的 KnowledgeEntryVersion；结构版本发布时钉住，之后只能通过新结构版本 + `definition_ref_upgraded` 事件升级。
- 新尝试必须绑定 `content_version_id`；文本目标带 `transcript_version_id`；听辨/对齐目标带 `alignment_version_id`。
- 新笔记/掩码/提问/切分必须绑定目标对象的 `content_version_id`；不绑定版本的笔记不允许写入。
- 个人层/快照记录 `base_version_id`；个人修改不改变 canonical；`base_version_id` 过期即标“基于旧版本”。

### 9.2 版本变化后的锚点解析

| 情况 | `resolution` | UI |
| --- | --- | --- |
| 同 uid + 同版本存在，范围一致 | `exact` | 正常显示 |
| 同 uid 在新版本存在，范围变化 | `moved` | 显示“锚点已移动”，可查看旧版/新版 |
| 同 uid 不存在 | `missing` | 显示“对象已在当前版本移除”，提供旧版快照/重新锚定 |
| 目标版本未发布/已撤稿 | `missing` | 显示历史版本，不自动挂到新对象 |

- 不静默把旧笔记挂到“看起来相似”的新节点；需要用户确认重新锚定。
- 统计旧笔记/尝试按 `content_version_id` 分组；跨版本趋势必须显式声明。

### 9.3 回滚

- 回滚 = 以旧版本为 base 新建 ContentVersion + ChangeSet，审核后移动 PublishedPointer；不删除/不改写旧版本。
- 旧尝试/旧笔记继续指向其原版本；不因指针移动而重判。
- 学习者看到“当前版本 vN”，可切换到“我学习时的版本 vM”（只读）；提供“在新版本重试/重新锚定”。

## 10. 不变量与验收断言

1. 每个 `(content_item_uuid, kind, language)` 至多一个 PublishedPointer，且目标 `status='published'`。
2. 每个 `structure_segments.content_version_id` 属于 `kind='structure'` 且同 Material；每个结构版本恰有一个 `level='material'` 根。
3. 非根节点有父；父子时间包含；同级 `ordinal` 单调；无环；句子/词时间覆盖素材时长（允许静音间隙）。
4. `segment_uid` 在版本间稳定；同一版本内 `stable_key`/`segment_uid` 唯一；删除对象只标记 retired，不复用给新对象。
5. 每个 annotation target 的 `content_version_id` 存在；多对象锚点至少一行；锚点范围非空。
6. 个人覆盖层/快照不出现在 PublishedPointer 或公开读取中。
7. `attempts.content_version_id` 必填；`reveal_only` 与 `recall_first` 互斥；`is_invalid=true` 不进掌握度/指纹。
8. `transcript_versions.is_reference=true` 不得 `published`；platform 字幕不能作最终 surface。
9. 结构/转写/知识条目发布后不可原地改 payload/节点/文本；只能新建版本。
10. `review_tasks`/`plan_items`/`playlist_items` 的目标版本存在；共享片单固定 `content_version_id`。
11. `core.activity_events` 的 `target_segment_uid`/`content_version_id` 若存在必须能解析；事件不含 PII/凭据。
12. 所有 UI 元素有追溯行；没有追溯行的元素不得进入实现。
13. 已发布结构版本的 `definition_ref` 不被知识库新版本静默改写；升级只能生成新结构版本并写 `definition_ref_upgraded`。
14. PersonalOverlay 每条记录带 `base_version_id/origin/status/proposed_change`；`proposed_change` 只引用 canonical uid/范围，不复制正文；`base_version_id` 过期标“基于旧版本”。
15. 视口记忆按 `(owner, material, lens)` 唯一；镜头切换不丢 selection/playhead/mask/notes，返回原镜头恢复原视口。

## 11. 迁移、兼容与回滚（文档级）

- 本轮不建表、不迁移、不改 API；以下为未来实现顺序建议。
- 迁移顺序：
  1. `core.content_versions` 系列（change_sets/status_events/published_pointers/content_pins/derived_artifacts/personal_overlays/personal_snapshots）。
  2. `core.transcript_versions` / `transcript_tokens`；回填旧 cleaned 字幕为 normalized baseline。
  3. `core.structure_segments`；从现有 `alignment_units` + `utterances` + `public.segments` 生成 baseline（`source='import'`, `review_status='reviewed'`），dry-run 后 apply。occurrence 的 `definition_ref` 回填现有 `knowledge_entries` 当时的 published 版本；无法确定的标 `definition_ref=null` 并进入审核，不猜定义。knowledge_entries 先生成首版 `content_versions(kind='knowledge_entry')`。
  4. `core.annotations` / `annotation_targets`；旧 `language_notes`/`brief_notes`（若已建）迁移为 legacy annotation，保留原 id 映射。
  5. `core.attempts` 系列；旧 `practice_events`/`speaking.attempts` 能绑定版本的回填，不能绑定的保留 `legacy_unversioned`。
  6. `core.review_tasks` / `profile_signals` / `plans` / `plan_items` / `playlists` / `playlist_items`。
- 读取开关：`structure_read_v1`、`transcript_read_v1`、`attempt_read_v1`、`workbench_layout_v1`；关闭时回旧路径。
- 旧表不删除：`public.segments`、`subtitle_versions`、`alignment_*`、`listening.previews` 等保留；新表只增。
- 回滚：关闭读取开关；新表保留；不删除已发布版本/历史尝试；个人层可导出/删除。
- 旧数据限制：当前只有 1 个 segment/66 句/701 词；结构 baseline 的章/段可能由规则粗分，必须标 `anchor_status='fallback'` 并进入审核，不假装人工结构。

## 12. 技术开放问题

1. `segment_uid` 跨版本对账算法：按 `(level, parent_uid, start_ms, surface)` 匹配的歧义处理；是否需要人工 merge 工具。
2. `summary` 是否允许作为独立发布对象（有自己的版本链），还是始终随 scope 版本；当前按随 scope。
3. `chunk` 嵌套层数与跨句语块：跨句语块挂哪个父节点；当前允许挂到句或段，需规则。
4. 子词对象（morpheme/letter_cluster）的时间继承：是 word 的完整时间，还是按字符比例近似；后者不能伪装精确。occurrence 的检查器展示按 `definition_ref` 还是按词条“当前建议版本”，需在产品层固定为前者。
5. `annotation_targets` 的复合外键在目标对象被新版删除时的迁移策略（RESTRICT vs 快照）。
6. `profile_signals` 的隐私边界：哪些行为信号可用于画像、哪些只能研究脱敏。
7. `plan` 的输入快照粒度与重算：画像/掌握度变化后，旧计划是否自动重排。
8. 共享片单的发布模型：是否作为 `kind='playlist'` 的 ContentVersion 进入发布链。
9. `definition_ref` 升级粒度：一次 ChangeSet 批量升级同素材全部 occurrence，还是逐 occurrence 升级；批量时 changelog 需汇总但仍保留逐 uid 的 old/new ref。
