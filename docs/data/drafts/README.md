# Schema 草案索引（2026-12-09）

- 状态：设计草案，**未执行迁移**，不是 Alembic revision，也不代表数据库已变更。
- 目的：为 ADR 0024 / ADR 0025 与《前端交互需求规格 v0.1》的 3C / 3E 提供可评审的表结构、约束与迁移边界。
- 约束：只改文档；不改业务代码、不建表、不启动服务、不合并 master。正式迁移另立任务，按 `docs/process/change-management.md` 的 Schema 流程执行。

## 文件

| # | 设计文档 | SQL 草案 | 对应决策 |
| --- | --- | --- | --- |
| 1 | `2026-12-09-transcript-version-token.md` | `sql/2026-12-09-transcript-version-token.draft.sql` | 字幕三层 surface / normalized / interpretation；token 级 flags、confidence、alternatives；来源与审核状态；只复用已发布版本 |
| 2 | `2026-12-09-content-version-model.md` | `sql/2026-12-09-content-version-model.draft.sql` | ChangeSet → ContentVersion → Status → PublishedPointer；PersonalOverlay / Snapshot；DerivedArtifacts；ContentPins；知识条目版本与影响分析 |
| 3 | `2026-12-09-attempt-error-fingerprint.md` | `sql/2026-12-09-attempt-error-fingerprint.draft.sql` | Attempt 跨模态记录；错误分类与作废；content/alignment/transcript 版本绑定；错误指纹聚合；掌握度概率与衰减 |

## 依赖顺序

1. **内容版本模型**是底座：`core.content_versions` / `core.published_pointers` 被转写与尝试引用。
2. **忠实转写**建立在其上：`core.transcript_versions` 一对一挂 `content_version_id`；`core.alignment_versions` 增加 `transcript_version_id`。
3. **尝试与错误**同时绑定内容版本、对齐版本与转写版本；指纹视图只统计未作废尝试。

SQL 草案按上述顺序编写，但每份都可独立评审；正式迁移必须按同一顺序落地。

## 与现有表清单的关系（摘要）

- **复用**：`core.content_items`（内容身份）、`public.subtitle_versions`（不可变文本载体）、`public.utterances`（句级锚点）、`core.alignment_versions` / `alignment_units` / `alignment_unit_words`（对齐与词级锚点）、`core.lemmas` / `word_forms`（词形身份）、`public.words` / `word_occurrences`、`public.speakers`、`guidance.knowledge_entries`、`core.activity_events`（统一事件信封）、`core.hint_states` / `guidance.hints`、`public.mastery_states`、`speaking.attempts`（通过 `learning_attempt_id` 关联）。
- **扩展**：`core.alignment_versions.transcript_version_id`、`guidance.knowledge_entries.content_version_id`、`speaking.attempts.learning_attempt_id`、`public.mastery_states`（模型版本/衰减字段，草案中注释）。
- **新增**：`core.transcript_versions` / `core.transcript_tokens`、`core.change_sets` / `content_versions` / `content_version_status_events` / `published_pointers` / `personal_overlays` / `personal_snapshots` / `derived_artifacts` / `content_pins`、`core.error_types` / `error_pairs` / `attempts` / `attempt_errors` 及指纹视图。
- **不新增**：不复制 `subtitle_versions`、`utterances`、`alignment_units`、`content_items`；不把 `listening.events` 或 `brief_events` 当尝试；不覆盖旧记录。

## 评审重点

- `surface` 永不被 `normalized` 覆盖；旧 cleaned 字幕只能回填为 normalized baseline。
- 发布可见性只认 `core.published_pointers`；回滚 = 新版本 + 移动指针，不删除历史。
- 旧尝试保留原 `content_version_id` / `alignment_version_id` / `transcript_version_id`；内容错误作废后不计入学习者画像。
- 个人覆盖层与快照是私有数据；派生数据带模型版本，可重算，不伪装人工结论。
- SQL 中的守卫函数只做结构校验；权限、审核 UI、回填脚本、双写开关均在正式实现任务中处理。
