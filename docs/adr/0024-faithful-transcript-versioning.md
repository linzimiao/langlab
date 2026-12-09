# ADR 0024 · 忠实转写、内容版本与发布流水线

- 状态：proposed（设计方向已确认，未建表、未迁移）
- 日期：2026-12-09
- 决策者角色：产品与工程联合设计评审（用户本轮最终确认）
- 关联：ADR 0017、ADR 0018、ADR 0019、ADR 0020、ADR 0021、ADR 0022、ADR 0023、ADR 0026、`docs/data/drafts/2026-12-09-transcript-version-token.md`、`docs/data/drafts/2026-12-09-content-version-model.md`

## 背景

项目已在 v0.11.0 完成“数据身份层”：

- `public.subtitle_versions` 保存不可变整轨字幕文本，带 `content_hash` / `is_baseline` / 不可变触发器；`public.utterances` 通过 `subtitle_version_id` 归属到字幕版本。
- `core.alignment_versions` + `core.alignment_units` 提供字幕/对齐整轨版本；`core.alignment_unit_words` 把词级单元连到 `word_occurrences`。
- `core.content_items` 以 `(module, kind, source_id)` 给跨模块内容一个全局 UUID；9 张表已双写 `content_item_uuid`。
- `core.lemmas` / `core.word_forms` 提供稳定词元/词形身份；`public.word_occurrences` 保留 surface/时间/置信度。
- `core.activity_events` 是统一研究信封；listening 新事件已同事务双写。

但仍缺少：

1. **忠实层与规范层没有分开**：`subtitle_versions` 只有整轨文本；`utterances.text` 是清理后的句子；语气词、拖音、口误、重复、改口、停顿、重叠、笑声、听不清没有结构化字段，也没有 alternatives。
2. **来源与审核状态不完整**：平台字幕、AI 转写、人工校对混在 `kind` 里；没有逐 token 的来源/置信度/审核状态；没有“只有 published 可复用”的统一门禁。
3. **版本机制分散**：字幕、对齐、Material Brief 各自维护 `version/is_current/content_hash/review_status`；没有通用 ChangeSet / ContentVersion / Status / PublishedPointer；回滚、影响分析、个人覆盖层、快照、派生数据重算没有统一模型。
4. **旧尝试与旧笔记没有强制绑定版本**：`listening.events` 的 `content_version_id` 是逻辑指针；旧事件/旧笔记在新版本发布后可能被静默重解释。

用户本轮最终确认：字幕分三层；平台字幕只作参考和对齐先验；最终以自家脚本/大模型转写为准，经人工确认后发布；内容版本、个人学习、派生数据、知识条目分别版本化；旧尝试永远绑定其 `content_version` / `alignment_version`。

## 选项

### 转写模型

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| 继续只用 `subtitle_versions` 整轨文本 | 改动最小 | 无法表达 surface/normalized、flags、alternatives、逐 token 来源 | 不采用 |
| 只扩 `utterances` 增加 flags/alternatives | 查询简单 | 句级粒度不够；词/音素/停顿/重叠仍在 JSONB；版本化仍分散 | 不采用 |
| **新增 TranscriptVersion + Token，复用 subtitle_versions 作为文本载体** | 忠实层可查询；复用现有不可变文本/哈希；token 可挂词元/对齐/说话人 | 多两张表；回填与双写需要迁移 | **采用** |
| 另建一套完全独立的转写系统 | 语义最纯 | 与现有字幕/对齐/词元层脱节；重复存储与回填成本高 | 不采用 |

### 版本模型

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| 每张内容表各自版本化 | 局部简单 | 发布门禁/回滚/影响分析各写一套；跨类型无法统一 | 不采用 |
| 只做事件溯源 | 最灵活 | 读取要重放；审核/发布没有稳定实体；首版成本高 | 不采用 |
| **通用 ContentVersion + 类型详情表 + PublishedPointer** | 统一版本链/审核/发布；字幕/对齐/Brief/知识条目都能挂 | 需要迁移现有 `version/is_current` 语义；多一层间接 | **采用** |
| 只做发布快照，不保留版本链 | 存储少 | 无法回滚/对比/审计；旧尝试无法绑定 | 不采用 |

## 决策

### 1. 字幕三层

| 层 | 职责 | 是否可覆盖 |
| --- | --- | --- |
| **surface（忠实层）** | 实际说了什么：语气词、拖音、口误、重复、改口、停顿、重叠、笑声、听不清 | **永不覆盖**；只能新建版本 |
| **normalized（规范层）** | 拼写规范、标点、可读文本 | 可由 surface 派生、可修订；不回写 surface |
| **interpretation（解释层）** | 翻译、释义、语法/语块解释 | 可修订；标注来源/模型/置信度 |

surface token 至少包含：`surface`、`normalized`、`start/end`、`speaker`、`confidence`、`flags[]`、`alternatives[]`、`notes`。

- `flags` 至少覆盖：`filler / elongation / slip / repetition / repair / pause / overlap / laughter / inaudible / unclear / partial / noise`。
- `alternatives` 保存低置信度备选：`[{text, confidence, source, note}]`；听不清必须给备选或显式 `inaudible`，不猜。
- 规范层可以清理语气词/重复/口误，但必须保留指向 surface token 的链接；学习者可并排对比。
- 三层都能版本化；surface 版本是规范层/解释层的输入之一。

### 2. 来源、审核与发布流水线

- 来源枚举：`platform / asr / llm / human / hybrid`；`source_detail` 记录具体模型/脚本/平台。
- 平台字幕只作参考与对齐先验；可进入 `normalized` 辅助或作为对齐输入，但不能直接成为最终 surface 发布版本。
- 最终以自家脚本/大模型转写为准，经人工确认后发布。
- 流水线：

```
AI/脚本转写（surface）
  → 机器对齐（alignment）
  → 人工校对（surface/normalized）
  → 专家确认（reviewed）
  → 发布（published）
```

- 状态：`draft → machine → in_review → reviewed → published`；`rejected` 可回到 draft。
- 只有 `published` 的转写/对齐/解释版本可被学习者复用、共享、进入推荐/复习；`reviewed` 仅供内部预览。
- 100% 是质量标准，不是系统假设；达不到就标“听不清”并给备选。

### 3. 版本控制三套机制

#### 3.1 内容 canonical：ChangeSet + ContentVersion + Status + PublishedPointer

- **ChangeSet**：一次可评审的变更批次，包含作者、来源、目标内容、diff、影响分析、审核状态。
- **ContentVersion**：不可变版本节点，带 `version_no`、`content_hash`、`parent_version_id`、`change_set_id`、`status`、`source`、`model_version`、`confidence`；内容哈希覆盖规范化 payload。
- **Status**：`draft → reviewed → published`；`published → superseded/retracted`；`rejected` 终止。状态变更写 `content_version_status_events`。
- **PublishedPointer**：每个 `(content_item_uuid, kind, language)` 一个当前发布指针，指向某个 ContentVersion；只有指针目标对学习者可见。
- **回滚 = 新建版本，不删历史**：以旧版本为 base 生成新 ChangeSet/ContentVersion，审核后移动指针；旧版本、旧指针历史保留。
- 学习者改动默认进 **PersonalOverlay**；建议修改走 ChangeSet 审核，不直接写 canonical。
- 已发布版本不可原地改 payload/hash；只能新建版本。

#### 3.2 个人学习：事件日志 + 撤销 + 快照

- 个人学习行为写 `core.activity_events`（append-only）；撤销以补偿事件表达，不物理删除历史。
- `PersonalSnapshot` 保存某个时点的选择、播放位置、掩码、笔记引用、镜头/图层偏好、个人覆盖层版本；用于恢复/对比。
- 个人学习数据不发布、不共享；不进入 canonical 版本链。

#### 3.3 派生数据：模型版本 + 可重算

- 掩码建议、推荐、评分、难度、自动分段等派生数据不属于 canonical；记录 `model_version`、`algorithm_version`、输入版本集合、`recompute_key`、`computed_at`。
- 输入版本变化时标记 `stale`，按需重算；不覆盖历史结果，保留可追溯的旧派生版本。
- 派生数据可以被内容/学习层引用，但必须显示“由某模型版本生成”，不得伪装成人工结论。

#### 3.4 知识条目版本化

- 词根词缀、拼读组合、语块模式、句型模式等知识条目同样进入 ContentVersion/PublishedPointer。
- 定义变化必须先做影响分析：哪些素材/occurrence/题目/尝试引用了旧定义；影响报告进入 ChangeSet。
- 发布新版本时附 changelog；素材可 **pin** 旧版本（`content_pins`），避免旧素材被新定义静默改变。
- 知识条目的 occurrence/引用不复制定义，只引用 `content_version_id`。

### 4. 旧尝试与旧记录

- 所有新尝试必须绑定 `content_version_id` / `alignment_version_id` / `transcript_version_id`（按适用性）。
- 旧尝试/旧事件/旧笔记在迁移时绑定到当时的 baseline 版本；无法确定的标记 `legacy_unversioned`，不静默重解释。
- 内容版本变化不修改旧尝试；对比/统计必须显式按版本分组。
- 旧 `subtitle_versions` / `alignment_versions` 继续作为不可变 payload；新模型通过 `content_version_id` 引用它们。

### 5. AI 与来源

- 内容 AI（离线异步）：ASR、对齐、分段、摘要、语块、句型、词根词缀、拼读、韵律、翻译、难度；产出结构化数据 + 置信度，进入创作者端复核。
- AI 不直接改源数据；所有 AI 产出带 provenance、model_version、prompt_version、confidence、review_status。
- 平台字幕作为参考/先验，不作为最终 surface 发布依据。
- AI 治理的完整边界（陪伴 AI、系统 AI、同意、PII、保留/删除、导出、审计、训练 opt-in）见 ADR 0026。

## 与既有 ADR 的关系

- **ADR 0017（字幕/对齐快照版本化）**：继续有效；`subtitle_versions` / `alignment_versions` 作为不可变 payload 被复用。本 ADR 在其上增加 TranscriptVersion/Token 的层与来源/审核语义，不替换旧表。
- **ADR 0018（内容注册表）**：继续有效；`core.content_items` 是版本链的内容身份。新增 `content_versions` 以 `content_item_uuid` 聚合。
- **ADR 0019（研究事件信封）**：继续有效；版本/审核/发布/尝试事件继续双写 `core.activity_events`；新增事件类型需扩展白名单。
- **ADR 0020（词元/词形层）**：继续有效；`transcript_tokens` 通过 `lemma_id` / `word_form_id` 复用稳定词元/词形；不重复建词表。
- **ADR 0021/0022（Material Brief）**：其 `material_briefs` 变为 ContentVersion 的 brief 类型详情；`version/is_current` 保留一个兼容周期，新增 `content_version_id`。`brief_events` 增加 `lens` 维度。
- **ADR 0023（Lens 工作台）**：Preview/Learn/Review/Recite/Create 读取同一套已发布版本；镜头/图层偏好进个人覆盖层。

## 兼容与回滚

- 迁移只增表、增列、增索引；旧表旧列保留；旧进程继续读写 `subtitle_versions` / `alignment_versions` / `material_briefs`。
- 新表先回填 baseline，再切换读路径；切换前旧读取路径不变。
- `content_versions.content_hash` 与旧 `subtitle_versions.content_hash` 可互相校验；不一致时显式报错，不静默覆盖。
- 回滚：关闭读取开关，回到旧表；新表可保留，不删历史。回滚不删除已发布版本。

## 后果与限制

- 通用版本模型增加一层间接；查询已发布内容需要 join `published_pointers` → `content_versions` → 详情表。需要用视图/缓存控制复杂度。
- 回填旧字幕/对齐/Brief 到 ContentVersion 需要一次性迁移脚本与人工校验；旧 `version/is_current` 与新版本链并存一个兼容期，期间必须防止双写不一致。
- surface 逐 token 存储会增加数据量；第 1 段 701 词规模可接受，长素材需要分批与索引优化。
- 人工校对/专家确认是瓶颈；发布门禁不能退化为“AI 直接发布”。
- 影响分析需要引用关系查询；知识条目/素材 pin 的语义必须在实现前定稿。
- 本 ADR 不建表、不迁移、不改业务代码；schema 草案见 `docs/data/drafts/`。
