# TranscriptVersion / Token Schema 草案（2026-12-09）

- 状态：草案（设计评审用；未建表、未迁移、未改 API）
- 关联：ADR 0017、ADR 0018、ADR 0019、ADR 0020、ADR 0022、ADR 0024
- SQL 草案：`docs/data/drafts/sql/2026-12-09-transcript-version-token.draft.sql`
- 前置：通用版本表 `core.content_versions` 见 `docs/data/drafts/2026-12-09-content-version-model.md`；本草案的 `transcript_versions.content_version_id` 指向它。若单独评审本草案，可先建列不加外键，回填后再补约束。

## 1. 目标

1. 把“实际说了什么”与“规范文本、翻译解释”分开，surface 永不覆盖。
2. 逐 token 记录 `surface / normalized / start / end / speaker / confidence / flags[] / alternatives[] / notes`。
3. 平台字幕只作参考与对齐先验；最终以自家脚本/模型转写 + 人工确认 + 发布为准。
4. 复用现有 `subtitle_versions`、`utterances`、`alignment_versions/units`、`lemmas/word_forms`、`content_items`，不另建一套字幕/词表/时间轴。
5. 100% 是质量标准，不是系统假设：听不清必须标 `inaudible` 并给 alternatives 或 notes。

## 2. 三层模型

| 层 | 存什么 | 来源 | 可变性 | 可复用 |
| --- | --- | --- | --- | --- |
| `surface` | 实际说出的 token：语气词、拖音、口误、重复、改口、停顿、重叠、笑声、听不清 | `platform`（仅参考）、`asr`、`llm`、`human`、`hybrid` | 创建后不覆盖；校对只能新建版本 | 仅 `published` |
| `normalized` | 拼写规范、标点、可读文本；保留指向 surface token 的映射 | 由 surface 派生，人工/LLM 修订 | 可修订，但不回写 surface | 仅 `published` |
| `interpretation` | 翻译、释义、语法/语块解释 | LLM/人工；带模型与置信度 | 可修订；来源/模型/置信度保留 | 仅 `published` |

- 每行 `transcript_versions` 只属于一层；同一转写内容的 surface / normalized / interpretation 是三条版本链。
- `normalized` / `interpretation` 通过 `derived_from_id` 指向其输入版本；`surface` 的 `derived_from_id` 为空。历史 cleaned 字幕回填的 `import` baseline 是例外：它没有可指向的 surface 输入，`derived_from_id` 为空，见 §7。
- 同一层的版本链用 `supersedes_id` 连接；回滚 = 以旧版本为 base 新建版本，不删除历史。
- 平台字幕 `is_reference=true`，不得 `review_status='published'`；可作为 `normalized` 的参考或对齐输入。

## 3. 与现有表的关系

| 现有对象 | 处理 | 原因与联动 |
| --- | --- | --- |
| `core.content_items` | **复用** | 转写的全局内容身份；`transcript_versions.content_item_uuid` 指向注册行 |
| `public.subtitle_versions` | **复用，不改结构** | 作为整轨文本载体与 `content_hash` 校验；`transcript_versions.subtitle_version_id` 指向它；token 是其结构化展开，不重复存整轨文本 |
| `public.utterances` | **复用** | 句级时间/说话人锚点；`transcript_tokens.utterance_id` 指向它；`utterances.text` 是展示文本，不被 surface 覆盖 |
| `core.alignment_versions` | **扩展** | 新增可空 `transcript_version_id`，把一次对齐锁定到某个转写版本；同一转写可有多个对齐版本，因此不在 transcript 侧再放 `alignment_version_id` |
| `core.alignment_units` | **复用** | token 可挂 `alignment_unit_id`；时间轴、chunk/phenomenon 层级继续以对齐单元为准 |
| `core.alignment_unit_words` | **复用** | 词级对齐与 `word_occurrences` 的现有连接；token 不重复建词序表 |
| `core.lemmas` / `core.word_forms` | **复用** | `transcript_tokens.lemma_id` / `word_form_id` 使用稳定身份；不复制词表 |
| `public.words` / `public.word_occurrences` | **复用** | legacy 词表与出现；token 可挂 `word_occurrence_id`；新数据优先 `lemmas/word_forms`，不把两套词表合并 |
| `public.speakers` | **复用** | `transcript_tokens.speaker_id`；说话人仍按 segment 归属 |
| `core.transcript_versions` | **新增** | 三层转写版本头 |
| `core.transcript_tokens` | **新增** | 逐 token 忠实层、flags、alternatives、来源与审核 |
| `core.activity_events` | **扩展事件白名单** | `transcript_version_created`、`transcript_token_flagged`、`transcript_reviewed`、`transcript_published`、`transcript_superseded`；同事务双写，失败隔离沿用 SAVEPOINT |
| `listening.material_briefs` | **下游引用（待 ADR 0022 落地）** | 增加可空 `transcript_version_id`，与 `alignment_version_id` 一起锁定导览生成时的文本/锚点 |

## 4. `core.transcript_versions`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `content_version_id` | uuid NOT NULL UNIQUE REFERENCES `core.content_versions(id)` ON DELETE RESTRICT | 通用版本节点；转写详情与版本链一对一 |
| `content_item_uuid` | uuid NOT NULL REFERENCES `core.content_items(id)` ON DELETE RESTRICT | 冗余便于查询；触发器校验与 `content_version_id` 一致 |
| `segment_id` | uuid，可空 | 逻辑冗余；不新增到遗留 `public.segments` 外键；非 segment 内容可为空 |
| `source_language` | text NOT NULL DEFAULT `'en'`，长度 2–16 | 实际说出的语言 |
| `language` | text NOT NULL DEFAULT `'en'`，长度 2–16 | 本层文本语言；interpretation 可为 zh |
| `layer` | text NOT NULL CHECK (`surface/normalized/interpretation`) | 三层之一 |
| `subtitle_version_id` | uuid REFERENCES `public.subtitle_versions(id)` ON DELETE RESTRICT | 整轨文本载体；平台字幕也在这里 |
| `derived_from_id` | uuid REFERENCES `core.transcript_versions(id)` ON DELETE RESTRICT | normalized/interpretation 的输入版本；surface 为空；`source='import'` 的 normalized baseline 可为空 |
| `supersedes_id` | uuid REFERENCES `core.transcript_versions(id)` ON DELETE RESTRICT | 同层上一版本；回滚/重做也走这里 |
| `source` | text NOT NULL CHECK (`platform/asr/llm/human/hybrid/import`) | `import` 仅用于历史回填 |
| `source_detail` | text | 具体模型/脚本/平台/版本备注 |
| `review_status` | text NOT NULL DEFAULT `'draft'` CHECK (`draft/machine/in_review/reviewed/published/rejected`) | 转写流水线状态；发布可见性最终以 `content_versions.status` + PublishedPointer 为准 |
| `is_reference` | boolean NOT NULL DEFAULT false | 平台字幕/仅参考；不得发布为最终 surface |
| `confidence` | numeric(4,3) CHECK (0–1) | 整体置信度 |
| `coverage` | numeric(5,4) CHECK (0–1) | token 覆盖音频时长的比例；不假装 100% |
| `content_hash` | char(64) NOT NULL CHECK (`^[0-9a-f]{64}$`) | 规范化 token 序列的 sha256；用于校验/缓存，不作为唯一键 |
| `model_version` / `prompt_version` | text | AI 生成时记录 |
| `metadata` | jsonb NOT NULL DEFAULT `'{}'` | 生成任务、语言混合、旧数据标记等 |
| `reviewed_by` | uuid REFERENCES `users(id)` ON DELETE SET NULL | 人工确认人 |
| `reviewed_at` / `published_at` | timestamptz | |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

约束与索引：

- `CHECK (layer = 'interpretation' OR language = source_language)`：surface/normalized 的语言必须等于源语言；interpretation 可为目标语言。
- `CHECK (review_status <> 'published' OR (reviewed_by IS NOT NULL AND published_at IS NOT NULL))`。
- `CHECK (NOT is_reference OR review_status <> 'published')`：平台参考字幕不能直接发布。
- `CHECK (derived_from_id IS NULL OR derived_from_id <> id)`；`supersedes_id` 同理。
- `(content_item_uuid, layer, language, created_at DESC)`、`(content_hash)`、`(subtitle_version_id)`、`(derived_from_id)` 索引。
- 触发器校验 `content_version_id` 的 `content_item_uuid/kind/language` 与本行一致，且 `kind='transcript'`。
- 发布状态必须与 `content_versions.status='published'` 一致；由应用层同一事务校验，避免两个“已发布”真相。

## 5. `core.transcript_tokens`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `transcript_version_id` | uuid NOT NULL REFERENCES `core.transcript_versions(id)` ON DELETE CASCADE | |
| `ordinal` | integer NOT NULL CHECK (>=0) | 版本内顺序；与 `UNIQUE (transcript_version_id, ordinal)` |
| `token_kind` | text NOT NULL CHECK (`word/filler/pause/noise/laughter/other`) | punctuation 不单独建 token；标点属于 normalized 文本/区间 |
| `surface` | text NOT NULL，长度 1–500 | 实际听感/字形 |
| `normalized` | text | 规范写法；不覆盖 surface |
| `start_ms` / `end_ms` | integer；可空；`end_ms > start_ms` | 词/语气词/停顿/重叠区间；无时间 token 允许为空 |
| `speaker_id` | uuid REFERENCES `public.speakers(id)` ON DELETE SET NULL | |
| `utterance_id` | uuid REFERENCES `public.utterances(id)` ON DELETE SET NULL | 句级归属 |
| `alignment_unit_id` | uuid REFERENCES `core.alignment_units(id)` ON DELETE SET NULL | 词/语块/句对齐；不设 CASCADE，保留历史 |
| `word_occurrence_id` | uuid REFERENCES `public.word_occurrences(id)` ON DELETE SET NULL | legacy 词级出现 |
| `lemma_id` / `word_form_id` | uuid REFERENCES `core.lemmas(id)` / `core.word_forms(id)` ON DELETE SET NULL | 稳定词元/词形 |
| `confidence` | numeric(4,3) CHECK (0–1) | 逐 token 置信度 |
| `flags` | text[] NOT NULL DEFAULT `'{}'` | 允许值见下 |
| `alternatives` | jsonb NOT NULL DEFAULT `'[]'`，数组 | `[{text, confidence, source, note}]` |
| `notes` | text | 校对说明/听不清原因 |
| `source` | text NOT NULL DEFAULT `'asr'` CHECK (`platform/asr/llm/human/hybrid/import`) | 逐 token 来源；人工修订后可为 human |
| `review_status` | text NOT NULL DEFAULT `'draft'` CHECK (`draft/machine/in_review/reviewed/published/rejected`) | 逐 token 审核；与父版本发布门禁一致 |
| `is_uncertain` | boolean NOT NULL DEFAULT false | 低置信/听不清标记 |
| `char_start` / `char_end` | integer；可空；`char_end > char_start` | normalized 文本中的字符区间，用于并排对照；无映射可空 |
| `metadata` | jsonb NOT NULL DEFAULT `'{}'` | 重叠组、现象、旧索引等 |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

`flags` 允许值：

```
filler, elongation, slip, repetition, repair, pause, overlap,
laughter, inaudible, unclear, partial, noise
```

约束与索引：

- `CHECK (flags <@ ARRAY['filler','elongation','slip','repetition','repair','pause','overlap','laughter','inaudible','unclear','partial','noise']::text[])`。
- `CHECK (NOT is_uncertain OR confidence IS NULL OR confidence < 0.75)`。
- `CHECK (NOT ('inaudible' = ANY(flags)) OR notes IS NOT NULL OR jsonb_array_length(alternatives) > 0)`：听不清必须给备选或说明，不猜。
- `CHECK (start_ms IS NULL OR end_ms IS NULL OR end_ms > start_ms)`；`CHECK ((start_ms IS NULL) = (end_ms IS NULL))`。
- `CHECK ((char_start IS NULL) = (char_end IS NULL))`；`char_end > char_start`。
- `(transcript_version_id, start_ms)`、`(utterance_id)`、`(alignment_unit_id)`、`(lemma_id, word_form_id)`、`(word_occurrence_id)` 索引；`flags` 用 GIN。
- 父版本处于 `reviewed/published` 时，token 禁止插入/修改/删除；草稿/机器/审核中可改。
- surface token 的 `flags` 才承载口语现象；normalized/interpretation 行原则上为空 flags，由触发器校验。

## 6. 不变量

1. **surface 永不覆盖**：任何编辑都新建 `transcript_versions` 行；旧 token 行保留。
2. **normalized 不回写 surface**：normalized 通过 `derived_from_id` 与 `char_start/char_end` 指向 surface；移除语气词只影响 normalized。
3. **平台字幕不作最终 surface**：`is_reference=true` 的行不能 `published`；需要自家转写 + 人工确认。
4. **只有 published 可复用**：共享、推荐、复习、Material Brief 生成只读 `content_versions.status='published'` 且 PublishedPointer 指向的版本；`reviewed` 仅内部预览。
5. **token 顺序稳定**：`ordinal` 从 0 递增；同一版本内唯一；时间轴单调（允许 pause/overlap 的显式区间）。
6. **听不清不猜**：`inaudible` 必须有 alternatives 或 notes；低置信度 token 保留 `is_uncertain`。
7. **哈希可校验**：`content_hash` 覆盖按 `ordinal` 排序的 token 序列（surface/normalized/start/end/speaker/flags/alternatives），键排序、空值、数字格式固定；同内容重复生成应命中缓存。

规范化哈希示例：

```json
{
  "schema_version": "transcript-v1",
  "content_item_uuid": "...",
  "layer": "surface",
  "language": "en",
  "subtitle_version_id": "...",
  "tokens": [
    {"ordinal": 0, "kind": "word", "surface": "I", "normalized": "I",
     "start_ms": 120, "end_ms": 210, "speaker": "spk1",
     "confidence": 0.98, "flags": [], "alternatives": []}
  ]
}
```

## 7. 回填与兼容

- 旧 `subtitle_versions` / `utterances` 只有清理后的整轨/句级文本，**不能直接当 surface**。回填时：
  - 建 `layer='normalized'` 的 baseline 版本，`source='import'`，`review_status='reviewed'`，`metadata.legacy_cleaned=true`；
  - 不伪造 surface；需要忠实层的素材重新跑 ASR/人工校对；
  - `content_version_id` 指向回填的 baseline ContentVersion（`source='import'`）。
- `alignment_versions.transcript_version_id` 先回填 NULL；新对齐写入时绑定当前转写版本；旧对齐继续可读。
- 旧 `listening.events.content_version_id` 仍逻辑指向 `alignment_versions`；新尝试应同时带 `transcript_version_id`，避免把“对齐版本”误当“文本版本”。
- 回滚：关闭读取开关，回到旧 `subtitle_versions`/`utterances`；新表保留，不删历史。

## 8. API / DTO 影响（不含实现）

- `GET /api/v1/transcripts/{content_version_id}?layer=surface&include=tokens`：只返回已发布版本；内部预览用 `include_draft=true` 并鉴权。
- token DTO 至少含：`ordinal/token_kind/surface/normalized/start_ms/end_ms/speaker/confidence/flags/alternatives/notes/alignment_unit_id`。
- 写接口只允许 draft/machine/in_review 版本；发布走 ContentVersion 审核/发布接口，不直接改 token。
- 事件：`transcript_version_created`、`transcript_token_flagged`、`transcript_reviewed`、`transcript_published`、`transcript_superseded`；payload 带 `content_version_id/layer/language/flag_counts`。

## 9. 验收断言（实现时）

- 每个 published transcript 的 `content_version_id` 在 PublishedPointer 中且 status='published'。
- 每个 token 的 `transcript_version_id` 存在；`ordinal` 无空洞/重复。
- `surface` 行无 `derived_from_id`；`normalized/interpretation` 行必须有 `derived_from_id`，例外是 `source='import'` 的历史 baseline（无输入版本，需标 `metadata.legacy_cleaned=true`）；其他 independent 行需产品确认。
- `is_reference=true` 的行不存在 `review_status='published'`。
- `inaudible` token 均有 alternatives 或 notes。
- `alignment_versions.transcript_version_id` 若非空，指向同 `content_item_uuid` 的 transcript 版本。
- 相同 canonical hash 的重复生成不新增版本（缓存命中），人工编辑产生新 hash。

## 10. 开放问题

1. 标点/停顿是否单独成 token；当前用 `pause` token + normalized 文本，需原型验证。
2. 重叠语音用单 token 的 `overlap` flag，还是并行 token/区间；首版建议 flag + metadata.overlap_group。
3. 语言混合（code-switching）是否需要逐 token `language`；当前只有版本级 `language`。
4. 说话人分离错误如何审核；`speaker_id` 可空还是强制。
5. `normalized` 的字符区间能否稳定映射到 surface；编辑后是否重算。
6. 旧 cleaned 字幕回填为 normalized 是否会让学习者误以为 surface；UI 必须标注“历史清理文本”。
