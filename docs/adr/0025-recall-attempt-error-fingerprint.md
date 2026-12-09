# ADR 0025 · 回忆层、尝试与错误指纹

- 状态：proposed（设计方向已确认，未建表、未迁移）
- 日期：2026-12-09
- 决策者角色：产品与工程联合设计评审（用户本轮最终确认）
- 关联：ADR 0019、ADR 0023、ADR 0024、ADR 0026、`docs/data/drafts/2026-12-09-attempt-error-fingerprint.md`、`public.practice_events`、`speaking.attempts`、`public.mastery_states`

## 背景

现有学习记录分散：

- `public.practice_events` 记录 word/phrase/grammar 的尝试、正确性、分数、延迟；但目标类型固定、无 mask/recall/reveal、无错误分类、无内容版本绑定。
- `speaking.attempts` 记录口语评分（方向、时长、rubric、模型版本、分数、音频资产）；但只覆盖口语，不覆盖听辨/阅读/回忆/复述。
- `public.mastery_states` 有 `mastery/confidence/reps/lapses/next_review_at`；但没有模型版本、衰减参数、最近证据，也没有和错误指纹打通。
- 听力/阅读/写作/引导事件各写各的；`core.activity_events` 是统一信封，但 `attempt` 语义不统一。
- 回忆/刮刮乐目前只是前端交互概念；没有 mask 状态、reveal_only / recall_first 区分、错误分类、错误指纹聚合。

用户本轮最终确认：

1. 回忆层与可视化层分开；刮刮乐能作用于任意层级与任意模态；先想、先说，再刮。
2. 直接刮开 = 识别（权重低）；先尝试再刮 = 检索练习（权重高）；数据必须区分 `reveal_only` 与 `recall_first`。
3. 自适应：掌握越多，低层填空越少、高层复述越多；结构树热力图。
4. Recite 镜头：隐藏大部分文字，录音复述，AI 按覆盖点/准确性/组织性评分并引用原文；可自评；形成性反馈。
5. 每次尝试记录固定字段；错误分类；内容/对齐错误作废；聚合错误指纹；掌握度是概率、会衰减。

## 选项

### 尝试记录

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| 继续扩 `practice_events` | 复用现有表 | 目标/模态/mask/reveal/版本字段会把它撑成万能 JSON；口语/听力/复述语义冲突 | 不采用 |
| 每模块各建一张 attempts | 模块内聚 | 跨素材错误指纹/复习调度要 union；字段漂移 | 不采用 |
| **一张跨模态 `core.attempts` + 类型详情/错误子表** | 统一尝试语义；可跨素材聚合；口语评分表可保留并链接 | 新表 + 迁移；需要定义目标/模态枚举 | **采用** |
| 只记录事件，不建尝试表 | 最轻 | 无法强约束正确/错误/版本；聚合查询昂贵 | 不采用 |

### 错误分类

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| 自由文本 error_type | 灵活 | 无法聚合/对比/调度 | 不采用 |
| 单一枚举列 | 简单 | 一次尝试多个错误、主/次错误无法表达 | 不采用 |
| **ErrorType 参考表 + Attempt 主错误 + AttemptError 多错误** | 可扩展、可多错误、可版本化 | 多一张表 | **采用** |

## 决策

### 1. 回忆层与可视化层分开

| 层 | 内容 | 默认 | 状态 |
| --- | --- | --- | --- |
| 可视化层 | 语气、重音、连读、弱读、语法高亮等视觉标记 | 关 | 用户可开；不进尝试 |
| 回忆层 | 隐藏/显示/填空/刮开/尝试/评分 | 按镜头/练习 | 有状态；写尝试 |

- 刮刮乐 = 渲染 + 交互 + 状态 + 调度；不是单一组件。
- 可作用于任意层级：字母组合 / 单词 / 词根词缀 / 语块 / 句子 / 段落 / 摘要结构。
- 可作用于任意模态：文字 / 字幕 / 音频 / 视频 / 翻译。
- mask 是用户主动选择；mask 快照写入尝试，保证事后可复现“当时遮了什么”。

### 2. 铁律与数据区分

- **先想、先说，再刮。**
- `reveal_only=true`：直接刮开 = 识别，权重低。
- `recall_first=true`：先尝试/先回忆，再刮开 = 检索练习，权重高。
- 二者互斥；`reveal_only` 不能同时 `recall_first`。
- 提示使用记录 `hint_used` / `hint_count`；提示后的正确不能当作独立掌握。
- 刮开前可给提示，但提示必须显式、可记录；不静默给答案。

### 3. 自适应与 Recite

- 掌握越多，低层填空越少、高层复述越多；按 `mastery` 概率 + 错误指纹 + 最近尝试 + 反应时间调度。
- 结构树热力图：绿/黄/红；点击看错误指纹、下次复习、相关尝试。
- Recite 镜头：
  - 隐藏大部分文字，只留音视频（可关）。
  - 学习者录音复述；AI 按覆盖点/准确性/组织性评分，并引用原文片段。
  - 可自评覆盖；形成性反馈，不是考试/排名。
  - 评分带模型版本、引用、置信度；低置信度显示“不确定/需人工复核”，不装确定。

### 4. 尝试记录

`core.attempts` 至少记录：

| 字段 | 说明 |
| --- | --- |
| `id` / `client_attempt_id` | 尝试 ID / 幂等键 |
| `user_id` / `anonymous_id` | 主体 |
| `module` / `lens` | 模块与镜头 |
| `target_kind` / `target_id` / `target_ref` | token/chunk/sentence/segment/pattern/summary/structure |
| `modality` | text/subtitle/audio/video/translation/speech/mixed |
| `mask` | 掩码快照（层级、范围、模式） |
| `response` / `correct_answer` | 回答/参考 |
| `is_correct` / `score` | 判定/评分 |
| `error_type_code` | 主错误 |
| `latency_ms` | 反应时间 |
| `hint_used` / `hint_count` | 提示 |
| `reveal_only` / `recall_first` | 识别 vs 检索 |
| `content_version_id` / `alignment_version_id` / `transcript_version_id` | 版本绑定 |
| `confidence` | 判定/评分置信度 |
| `context` | 语速、口音、连读、弱读、语块、位置等 |
| `is_invalid` / `invalid_reason` | 作废 |
| `client_ts` / `created_at` | 时间 |

- 新尝试必须绑定内容版本；旧尝试迁移时绑 baseline，无法确定标 `legacy_unversioned`。
- `content_version_id` 是必填；`alignment_version_id` 按素材类型可空；`transcript_version_id` 按文本/字幕目标可空。

### 5. 错误分类与作废

- ErrorType 维度：拼写 / 语音 / 形态 / 词汇 / 语块 / 句法 / 语义语用 / 听辨 / 记忆 / 注意 / 内容或对齐错误。
- `content_or_alignment` 维度的错误：尝试标记 `is_invalid=true`，原因 `content_error` / `alignment_error`；不计入学习者掌握度、错误指纹、评分。
- 一次尝试可有多个错误：`core.attempt_errors` 记录主/次、严重度、证据、来源、置信度。
- 错误指纹视图只统计 `is_invalid=false` 的尝试。

### 6. 错误指纹

聚合维度：

- 用户 × 错误类型 × 目标（token/chunk/sentence/pattern）× 模态。
- 次数、频率、最近一次、平均反应时间、提示率、reveal_only 率、recall_first 率。
- 语境：语速、连读、弱读、口音、语块、位置。
- 成对错误：/θ/-/s/、want to-wanna 等（`core.error_pairs`）。

用途：

- 针对性反馈：说清错在哪，不是只说“错了”。
- 微练习：按指纹生成最小练习。
- 掩码难度：调整填空/刮开层级。
- 复习调度：到期与优先级。
- 反哺内容改进：高频错误可能指向转写/对齐/素材问题。

### 7. 掌握度

- 掌握度是概率，会衰减；不因一次错永久标记。
- `mastery_states` 继续使用；建议增加 `model_version`、`decay_half_life_days`、`last_evidence_at`（迁移时另行评审）。
- 只从有效尝试更新；内容错误不惩罚学习者；一次尝试的权重按 `reveal_only` / `recall_first` / 提示使用 / 模态区分。

## 与既有结构的关系

- **ADR 0019（研究事件信封）**：尝试写入 `core.attempts` 的同时，同事务写 `core.activity_events`（`attempt_recorded`、`attempt_revealed`、`attempt_invalidated`、`attempt_scored`），失败隔离沿用 SAVEPOINT 模式。
- **ADR 0024（版本模型）**：尝试通过 `content_version_id` / `alignment_version_id` / `transcript_version_id` 绑定版本；旧尝试不被静默重解释。
- **ADR 0023（Lens）**：Recite/Review/Learn 镜头共享尝试与错误指纹；镜头切换不重置未提交的尝试，但离开时按草稿保存/丢弃要明确。
- **既有表**：
  - `speaking.attempts` 保留为口语评分详情；新增可空 `learning_attempt_id` 指向 `core.attempts`（迁移时）。
  - `public.practice_events` 保留为历史；新写入走 `core.attempts`；旧数据可回填或标记 legacy。
  - `public.mastery_states` 复用并扩展；不另建掌握度表。
  - `core.hint_states` / `guidance.hints` 复用为提示来源；尝试记录 hint 使用。

## 兼容与回滚

- 新表与旧表并存；旧 `practice_events` / `speaking.attempts` 继续可读。
- 新写入双写 `core.attempts` + 模块事件；失败不丢主尝试（SAVEPOINT 隔离）。
- 回滚：关闭新写入开关，回到旧表；`core.attempts` 保留，不删历史。

## 后果与限制

- 一张跨模态 attempts 表需要严格的目标/模态枚举与校验；否则会退化成 JSON 垃圾场。
- 错误分类的粒度和标注成本需要控制；首版可只做主分类 + 少量高频子类。
- 错误指纹视图在数据量增长后需要物化/索引；首版 701 词规模可直接视图。
- 掌握度模型/衰减参数需要研究定版；本 ADR 只定“概率 + 衰减 + 版本化”的方向，不给具体公式。
- Recite 评分涉及音频存储、隐私与模型版本；音频保留策略与同意见 ADR 0026。
- 本 ADR 不建表、不迁移、不改业务代码；schema 草案见 `docs/data/drafts/2026-12-09-attempt-error-fingerprint.md`。
