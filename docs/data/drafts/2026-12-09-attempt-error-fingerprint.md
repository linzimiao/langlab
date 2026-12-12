# Attempt / Error Fingerprint Schema 草案（2026-12-09）

- 状态：草案（设计评审用；未建表、未迁移、未改 API）
- 关联：ADR 0019、ADR 0023、ADR 0024、ADR 0025、ADR 0026
- SQL 草案：`docs/data/drafts/sql/2026-12-09-attempt-error-fingerprint.draft.sql`
- 前置：`core.content_versions`、`core.transcript_versions` 见另外两份草案。

## 1. 目标

1. 用一张跨模态 `core.attempts` 统一听辨、阅读、词汇、语块、语法、回忆、复述、口语的尝试语义。
2. 每次尝试记录固定字段：主体、目标、模态、mask、回答、正确答案、错误类型、延迟、提示、`reveal_only` / `recall_first`、版本绑定、置信度、时间。
3. 错误分类可扩展、可多错误；内容/对齐错误作废尝试，不计入学习者掌握度与错误指纹。
4. 聚合错误指纹：次数、频率、最近一次、反应时间、提示率、识别/检索率、语境、成对错误。
5. 掌握度是概率、会衰减；一次错误不永久标记。

## 2. 与现有表的关系

| 现有对象 | 处理 | 原因与联动 |
| --- | --- | --- |
| `public.practice_events` | **保留为历史，不再新写** | 现有 word/phrase/grammar 尝试字段固定、无 mask/reveal/版本/错误分类；新写入走 `core.attempts`；可解析的旧行回填，无法解析的保留并标 `legacy_unversioned` |
| `speaking.attempts` | **保留口语评分详情，扩展** | 新增可空 `learning_attempt_id` 指向 `core.attempts`；音频/rubric/评分留在原表；一次口语尝试对应一条 `core.attempts` |
| `public.mastery_states` | **复用，建议扩展** | 已有 `mastery/confidence/reps/lapses/next_review_at`；建议增加 `model_version`、`decay_half_life_days`、`last_evidence_at`；不另建掌握度表 |
| `core.hint_states` / `guidance.hints` | **复用** | 提示状态与提示内容仍由现有表管理；尝试只记录 `hint_used/hint_count` 与提示引用 |
| `core.content_items` | **复用** | 尝试目标的内容身份；`target_ref` 可存 token/chunk/pattern key |
| `core.content_versions` | **复用** | 新尝试必须绑定 `content_version_id`；旧尝试迁移绑 baseline，无法确定的不迁入 |
| `core.alignment_versions` / `core.transcript_versions` | **复用** | 按目标类型可空绑定；文本/字幕目标应有 `transcript_version_id`，听辨/对齐相关应有 `alignment_version_id` |
| `core.activity_events` | **扩展事件白名单** | `attempt_recorded`、`attempt_scored`、`attempt_revealed`、`attempt_invalidated`；同事务双写，失败隔离沿用 SAVEPOINT |
| `listening.events` | **不替代** | 听力播放/交互仍写模块事件；只有正式尝试写 `core.attempts`，不把播放事件当尝试 |

## 3. 错误分类

### 3.1 `core.error_types`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `code` | text PK | 稳定错误码 |
| `dimension` | text NOT NULL | 主维度；首版与 code 一致，子类可复用父维度 |
| `label_zh` / `label_en` | text NOT NULL | 展示 |
| `description` | text | 判定标准 |
| `parent_code` | text REFERENCES `core.error_types(code)` ON DELETE SET NULL | 子类 |
| `is_content_error` | boolean NOT NULL DEFAULT false | 内容/对齐错误，尝试作废 |
| `severity_default` | smallint NOT NULL DEFAULT 2 CHECK (1–5) | 默认严重度；可按尝试覆盖 |
| `metadata` | jsonb NOT NULL DEFAULT `'{}'` | 示例、模型提示 |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

首版分类：

| code | 中文 | 说明 | 内容错误 |
| --- | --- | --- | --- |
| `spelling` | 拼写 | 字母/词形拼写错误 | 否 |
| `phonology` | 语音 | 音素、重音、连读、弱读、语调 | 否 |
| `morphology` | 形态 | 词缀、屈折、派生 | 否 |
| `lexical` | 词汇 | 词义、搭配、语域 | 否 |
| `chunk` | 语块 | 固定搭配、公式化表达、切分 | 否 |
| `syntax` | 句法 | 结构、语序、从句 | 否 |
| `semantic_pragmatic` | 语义语用 | 指代、意图、言外之意 | 否 |
| `listening` | 听辨 | 切词、连读、弱读、语速导致的听辨 | 否 |
| `memory` | 记忆 | 遗忘、回忆失败 | 否 |
| `attention` | 注意 | 漏看/漏听、操作失误 | 否 |
| `content_or_alignment` | 内容/对齐错误 | 转写、字幕、对齐、答案本身错误 | **是** |

- 子类（如 `phoneme_theta_s`、`weak_form`、`linking`）通过 `parent_code` 挂到主类；首版可只启用主类。
- `content_or_alignment` 必须导致 `core.attempts.is_invalid=true`；不计入掌握度、错误指纹、评分。
- 错误类型不是“学习者人格标签”；只描述这次尝试的失败原因。

### 3.2 `core.error_pairs`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `pair_key` | text PK | 稳定键，如 `theta_s` |
| `error_type_code` | text NOT NULL REFERENCES `core.error_types(code)` | 所属主类 |
| `left_label` / `right_label` | text NOT NULL | 如 `/θ/`、`/s/` |
| `description` | text | 对比说明 |
| `examples` | jsonb NOT NULL DEFAULT `'[]'` | 例词/例句 |
| `metadata` | jsonb NOT NULL DEFAULT `'{}'` | 发音提示、模型特征 |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

- `attempt_errors.pair_key` 可空指向 `error_pairs`；一对错误可在一次尝试中标注。
- 示例：`theta_s`（/θ/-/s/）、`v_w`（/v/-/w/）、`l_r`（/l/-/r/）、`want_to_wanna`、`ship_sheep`（元音长度）。
- 成对错误用于针对性微练习与发音提示，不作为永久标签。

## 4. `core.attempts`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `client_attempt_id` | text NOT NULL，长度 8–80 | 幂等键 |
| `user_id` | uuid REFERENCES `users(id)` ON DELETE SET NULL | |
| `anonymous_id` | uuid | 与 guidance/brief 一致；不存明文设备信息 |
| `module` | text NOT NULL，长度 2–64 | listening/reading/language/speaking/... |
| `lens` | text NOT NULL CHECK (`preview/learn/review/recite/create`) | 发生在哪个镜头 |
| `target_kind` | text NOT NULL CHECK (`token/word/chunk/sentence/segment/paragraph/pattern/summary/structure/passage/prompt/other`) | 目标类型 |
| `target_id` | uuid | 有稳定 id 时使用 |
| `target_ref` | text，长度 1–300 | token key、chunk key、pattern key 等 |
| `modality` | text NOT NULL CHECK (`text/subtitle/audio/video/translation/speech/mixed`) | 呈现/作答模态 |
| `mask` | jsonb NOT NULL DEFAULT `'{}'` | 当时遮了什么：层级、范围、模式、刮开状态 |
| `response` | jsonb NOT NULL DEFAULT `'{}'` | 回答：文本、选择、音频引用等 |
| `correct_answer` | jsonb | 参考答案；内容错误时也保留 |
| `is_correct` | boolean | 判定 |
| `score` | numeric(5,2) CHECK (0–100) | 评分；与 is_correct 至少一个（评分完成后） |
| `error_type_code` | text REFERENCES `core.error_types(code)` ON DELETE SET NULL | 主错误 |
| `latency_ms` | integer CHECK (>=0) | 反应时间 |
| `hint_used` | boolean NOT NULL DEFAULT false | |
| `hint_count` | integer NOT NULL DEFAULT 0 CHECK (>=0) | |
| `reveal_only` | boolean NOT NULL DEFAULT false | 直接刮开 = 识别，低权重 |
| `recall_first` | boolean NOT NULL DEFAULT false | 先回忆再刮 = 检索，高权重 |
| `content_version_id` | uuid NOT NULL REFERENCES `core.content_versions(id)` ON DELETE RESTRICT | 新尝试必须绑定 |
| `alignment_version_id` | uuid REFERENCES `core.alignment_versions(id)` ON DELETE RESTRICT | 按目标可空 |
| `transcript_version_id` | uuid REFERENCES `core.transcript_versions(id)` ON DELETE RESTRICT | 文本/字幕目标应有 |
| `confidence` | numeric(4,3) CHECK (0–1) | 判定/评分置信度 |
| `context` | jsonb NOT NULL DEFAULT `'{}'` | 语速、口音、连读、弱读、语块、位置、设备等 |
| `is_invalid` | boolean NOT NULL DEFAULT false | 内容/对齐错误、重复、用户撤回等 |
| `invalid_reason` | text CHECK (`content_error/alignment_error/user_reported/system_detected/duplicate/other`) | |
| `invalidated_by` | uuid REFERENCES `users(id)` ON DELETE SET NULL | 系统作废可为空 |
| `invalidated_at` | timestamptz | |
| `scored_at` | timestamptz | 异步评分完成时间；未评分可空 |
| `client_ts` | timestamptz | 客户端时间 |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

约束：

- `CHECK (user_id IS NOT NULL OR anonymous_id IS NOT NULL)`。
- `CHECK (NOT (reveal_only AND recall_first))`：识别与检索互斥。
- `CHECK (target_id IS NOT NULL OR target_ref IS NOT NULL)`。
- `CHECK (NOT hint_used OR hint_count >= 1)`。
- `CHECK (is_invalid OR invalid_reason IS NULL)`；`CHECK (NOT is_invalid OR invalid_reason IS NOT NULL)`。
- `CHECK (NOT is_invalid OR invalidated_at IS NOT NULL)`。
- `CHECK (error_type_code IS NULL OR error_type_code <> 'content_or_alignment' OR is_invalid)`。
- `CHECK (scored_at IS NULL OR is_correct IS NOT NULL OR score IS NOT NULL)`。
- 部分唯一索引：`(user_id, client_attempt_id) WHERE user_id IS NOT NULL`、`(anonymous_id, client_attempt_id) WHERE anonymous_id IS NOT NULL`。
- 索引：`(user_id, created_at DESC)`、`(anonymous_id, created_at DESC)`、`(content_version_id)`、`(alignment_version_id)`、`(transcript_version_id)`、`(error_type_code, created_at)`、`(target_kind, target_id)`、`(module, lens, created_at)`。
- append-only：禁止 DELETE；除评分字段（`is_correct/score/confidence/error_type_code/scored_at`，仅在 `scored_at IS NULL` 时）与作废字段（`is_invalid/invalid_reason/invalidated_by/invalidated_at`，只允许 false→true）外，内容字段不可改。
- `mask` 是尝试时的快照，不是当前 UI 状态；事后可复现“当时遮了什么”。

## 5. `core.attempt_errors`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `attempt_id` | uuid NOT NULL REFERENCES `core.attempts(id)` ON DELETE CASCADE | |
| `error_type_code` | text NOT NULL REFERENCES `core.error_types(code)` | 主/次错误 |
| `is_primary` | boolean NOT NULL DEFAULT false | 每个尝试最多一个 primary |
| `severity` | smallint NOT NULL DEFAULT 2 CHECK (1–5) | |
| `pair_key` | text REFERENCES `core.error_pairs(pair_key)` ON DELETE SET NULL | 成对错误 |
| `evidence` | jsonb NOT NULL DEFAULT `'{}'` | 证据：音素、波形区间、token、规则命中 |
| `source` | text NOT NULL CHECK (`rule/ai/human/self_report`) | 谁判定的 |
| `confidence` | numeric(4,3) CHECK (0–1) | |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

- `UNIQUE (attempt_id, error_type_code)`。
- 部分唯一索引 `(attempt_id) WHERE is_primary`。
- `attempts.error_type_code` 是主错误的冗余投影，便于查询；`attempt_errors` 保留全部错误。应用层保证两者一致。
- 内容错误也可以在 `attempt_errors` 中记录细节，但尝试必须 `is_invalid=true`。

## 6. 错误指纹视图

`core.v_attempt_error_fingerprints` 以 **有效尝试** 为底，展开 `attempt_errors`：

```
attempts (is_invalid = false)
  LEFT JOIN attempt_errors
  → COALESCE(attempt_errors.error_type_code, attempts.error_type_code)
```

聚合维度：

- 用户 × 错误类型 × 目标类型 × 目标 key × 模态；
- 语境：语速档、口音、连读、弱读、语块、位置；
- 可选镜头/模块。

指标：

| 指标 | 定义 |
| --- | --- |
| `attempt_count` | `count(DISTINCT attempt_id)`；同一尝试多错误不重复计 |
| `error_count` | 展开后的错误行数 |
| `first_at` / `last_at` | 首次/最近一次 |
| `avg_latency_ms` | 平均反应时间 |
| `hint_rate` | 使用提示的比例 |
| `reveal_only_rate` | 直接刮开比例（低权重识别） |
| `recall_first_rate` | 先回忆再刮比例（高权重检索） |
| `avg_confidence` | 判定/评分平均置信度 |

用途：

- 针对性反馈：说清错在哪，不只说“错了”。
- 微练习：按指纹生成最小练习。
- 掩码难度：调整填空/刮开层级。
- 复习调度：到期与优先级。
- 反哺内容：高频错误可能指向转写/对齐/素材问题，触发内容审核。

注意：

- 指纹视图只统计 `is_invalid=false`；作废尝试保留在原表用于审计，不进入学习指标。
- 匿名与登录身份分开聚合；登录合并时按 ADR 0022 的匿名合并策略迁移，不能把两个身份的历史直接相加。
- 视图首版直接查询；数据量增长后再物化。

## 7. 掌握度

- `public.mastery_states` 继续使用；建议增加：
  - `model_version text`：掌握度模型版本；
  - `decay_half_life_days numeric(6,2)`：衰减半衰期；
  - `last_evidence_at timestamptz`：最近一次有效证据。
- 只从 `is_invalid=false` 的尝试更新；内容错误不惩罚学习者。
- 一次尝试的权重按 `reveal_only` / `recall_first` / 提示使用 / 模态区分；`reveal_only` 权重低，`recall_first` 权重高。
- 掌握度是概率，会随时间衰减；一次错误不永久标记；`lapses` 记录但不等同“不会”。
- 具体公式、半衰期、模态权重需研究定版；本草案只定字段与方向。

## 8. 事件与 API

事件（同事务双写 `core.activity_events`）：

- `attempt_recorded`：创建尝试；payload 带 `attempt_id/module/lens/target_kind/modality/content_version_id/reveal_only/recall_first`。
- `attempt_scored`：异步评分完成；payload 带 `score/confidence/model_version`。
- `attempt_revealed`：刮开/显示答案；payload 带 `reveal_only/recall_first/hint_count`。
- `attempt_invalidated`：作废；payload 带 `invalid_reason/invalidated_by`。

API 草案：

- `POST /api/v1/attempts`：创建；幂等 `client_attempt_id`；返回 attempt id。
- `PATCH /api/v1/attempts/{id}/score`：异步评分；仅未评分且未作废。
- `POST /api/v1/attempts/{id}/invalidate`：作废；需原因。
- `GET /api/v1/attempts?content_version_id=...&target=...`：本人尝试。
- `GET /api/v1/error-fingerprints?user=me&...`：聚合视图。
- `GET /api/v1/error-types`：分类字典。

## 9. 迁移与兼容

1. 新表先建；`practice_events` 继续可读，停止新写。
2. 回填 `practice_events`：
   - 能解析 `word_id/word_occurrence_id/phrase_id/grammar_pattern_id` 且能绑定 content version 的行，迁入 `core.attempts`；
   - 无法解析 content version 的行不迁入，保留原表并标 `metadata.legacy_unversioned=true`；不伪造版本。
3. `speaking.attempts` 增加 `learning_attempt_id`；新口语尝试先写 `core.attempts`，再写评分详情；旧行保持 NULL。
4. `mastery_states` 扩展字段在独立迁移评审；旧行 `model_version` 为空表示旧模型。
5. 读取切换开关 `attempt_read_v1`：关闭读旧表；开启读 `core.attempts` + 旧评分详情。
6. 回滚：关闭开关；新表保留，不删历史；旧表继续可读。

## 10. 验收断言（实现时）

- 每条新尝试 `content_version_id` 存在且为 published 或明确 draft（练习草稿）。
- `reveal_only` 与 `recall_first` 不同时为 true。
- `is_invalid=true` 的尝试不出现在错误指纹视图与掌握度更新中。
- `content_or_alignment` 错误必须伴随 `is_invalid=true`。
- `attempt_errors` 每个尝试最多一个 primary；primary 与 `attempts.error_type_code` 一致。
- 同一 `(user_id, client_attempt_id)` 不重复；匿名同理。
- 内容错误作废后，相关掌握度不下降；UI 显示“题目/对齐问题，不计入”。
- 指纹视图的 `attempt_count` 不因同一尝试多个错误而重复。
- `speaking.attempts.learning_attempt_id` 若非空，指向同用户的 `core.attempts`。

## 11. 开放问题

1. 一次口语尝试是否可能对应多条 `core.attempts`（如逐句评分）；当前按 1:1 设计。
2. 异步评分的状态机是否需要 `scoring_status`；当前用 `scored_at` 与可空分数表达。
3. 错误分类由谁判定：规则、AI、人工、自评；多来源冲突如何合并。
4. 内容错误的责任归属：素材/对齐/题目/平台字幕；是否需要单独的 `content_issue` 工单联动。
5. 匿名用户登录后错误指纹合并策略；是否保留匿名历史作为单独证据。
6. 掌握度衰减参数、模态权重、提示折扣需研究定版。
7. 错误指纹视图的隐私边界：本人可见、研究脱敏、教师/管理员权限。
