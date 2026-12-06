# 学习数据沉淀清单（v0.2）

> 状态：living · 最后校验：2026-12-06 · 负责人角色：产品 + 工程
> 适用范围：听力 MVP 已落库；口语/阅读/写作仅预留结构与阶段计划。
> 单一事件字典以 `api/domains/listening/schemas.py` 的 `EventType` 和 `listening.events` 表为准；本文解释“为什么记、记来做什么、什么时候做”。

## 1. 一句话结论

**先把“学习过程”记成可重放的事件，再谈推荐和 AI。** 没有过程数据，所谓“自适应”只能靠猜；过程数据记错了，后面所有模型都会放大错误。因此 v0.2 的原则是：**事件最小、语义明确、匿名优先、只增不改、先服务四个具体决策，再扩展。**

## 2. 为什么不是“先做报表”

初学者常见做法是直接做“学习时长统计”和“正确率仪表盘”。问题是：

1. **总时长不能解释学习是否发生。** 同样 20 分钟，有人循环精听 3 个难句，有人开着视频走神。
2. **正确率没有分母语义。** 预览小测 3 题答对 2 题，和精听中反复回听后的“听懂”不是一回事。
3. **无法反推产品问题。** 某个句子被点击 40 次，可能是句子难，也可能是时间轴对齐错了。只有“点击 + 循环 + 完成 + 反馈”的组合才能区分。

所以先定义**事件**（发生了什么），再定义**会话汇总**（一次学习怎么样），最后才是**派生指标与画像**（该推荐什么）。三层职责分开，任何一层都可以重建。

## 3. 三层数据模型

| 层 | 存放 | 特点 | 例子 |
| --- | --- | --- | --- |
| 事件层 | `listening.events`（只增） | 原始、不可变、可重放；`(session_id, client_event_id)` 幂等 | `unit_click`、`loop_start`、`preview_quiz_answer` |
| 会话层 | `listening.sessions`、`listening.preview_views` | 一次学习一行；保存预览模式、跳过原因、结束时间 | `preview_mode=skipped`、`skip_reason_code=just_listen` |
| 派生层 | 汇总视图/离线任务（P1） | 可重算、可删除；不反写事件 | 每句平均循环数、用户速度偏好、内容难度分 |

**事件是事实，汇总是观点。** 汇总算错了可以重算；事件丢了就再也补不回来。因此事件表只允许 INSERT，不提供 UPDATE/DELETE API（数据库层用触发器保护，见 `docs/data-model-v0.2.md`）。

## 4. 要记录哪些行为，分别支撑什么决策

### 4.1 四个目标决策

1. **听力解码诊断**：用户到底卡在哪个词、哪个连读、哪种语速？
2. **难度自适应**：下一句要不要自动降速、是否默认打开“口语还原”字幕、是否先给中文提示？
3. **复习调度**：哪些句子/词值得进入间隔复习，下一次什么时候出现？
4. **内容与对齐质量**：哪些片段天然难，哪些是标注/对齐有问题，哪些预览内容该重写？

### 4.2 行为清单（P0 已实现）

| 行为 | 事件 | 关键字段 | 支撑决策 | 设计理由 |
| --- | --- | --- | --- | --- |
| 开始学习 | `session_start` | `preview_mode`、client 信息 | 分母、分群 | 没有会话起点，后续事件无法归因 |
| 打开预看 | `preview_open` | `payload.version` | 预览使用率 | 区分“没看”与“看了又跳过” |
| 浏览预看栏目 | `preview_section` | `payload.section` | 哪种呈现形式有用 | 概览/结构/小测/思维导图/词汇分别计数 |
| 预看小测作答 | `preview_quiz_answer` | `question_index`、`choice`、`correct` | 先验知识、难度校准 | 作答是主动提取，比“看过了”更有信息量 |
| 跳过预看 | `preview_skip` | `reason_code`、`reason` | 预览产品决策 | 跳过不是失败；原因决定该缩短、改写还是默认关闭 |
| 完成预看 | `preview_complete` | `dwell_ms`、`quiz_answered` | 参与度、成本 | 停留时长与是否作答一起看，避免“开着页面不算学” |
| 播放/暂停 | `play`、`pause` | `position_ms` | 学习节奏 | 用于还原“听—停—想”的片段 |
| 拖动进度 | `seek` | `position_ms`、`start_ms`/`end_ms` | 回听定位精度 | 粗粒度拖动 vs 句内微调含义不同 |
| 变速 | `rate_change` | `playback_rate` | 难度自适应 | 0.25–2.0 步进 + 3x/4x 是产品能力，使用分布是难度信号 |
| 字幕模式 | `subtitle_mode` | `standard`/`spoken`/`dual`/`off` | 支架强度 | 何时需要“口语还原”说明连读听力负担 |
| 标注层级 | `level_mode` | `word`/`chunk`/`sentence`/`phenomenon` | 学习策略 | 用户偏好看词、块还是现象 |
| 点击标注 | `unit_click` | `alignment_unit_id`、`level`、`position_ms` | 薄弱点定位 | 点击是“我想知道这里”的最直接信号 |
| 开始循环 | `loop_start` | `start_ms`、`end_ms`、`loop_count` | 难点强度 | 循环次数比单次点击更能区分“难点”与“好奇” |
| 完成循环 | `loop_complete` | `loop_count` | 练习量 | 与 `loop_start` 配对，防止只点不听 |
| 重播 | `replay` | 片段范围 | 复习需求 | 用于识别“听漏—回放—听懂”的模式 |
| 句子完成 | `sentence_complete` | `alignment_unit_id` | 进度与掌握 | 以句子为最小完成单元，便于调度 |
| 学习反馈 | `feedback` | `payload.helpful` 等 | 内容质量 | 主观反馈与行为指标互相校验 |
| 结束会话 | `session_end` | `payload.duration_ms` 等 | 会话完整性 | keepalive 发送；缺失时用最后事件时间兜底 |

> 事件名与 `EventType` 一一对应。新增事件必须先改 schema、迁移、前端类型和测试，不能只在客户端“先发了再说”。

### 4.3 预看参与度的特别说明

预看是“可理解性输入”的支架，不是强制广告。我们记录：

- **是否打开**（`preview_open`）与**打开后看了哪些栏目**（`preview_section`）；
- **停留多久**（`preview_complete.payload.dwell_ms`）；
- **是否作答、答对没有**（`preview_quiz_answer`）；
- **是否跳过、为什么跳过**（`preview_skip.reason_code`）。

跳过原因固定为五类，避免自由文本难以聚合：

| code | 中文含义 | 产品上可能的动作 |
| --- | --- | --- |
| `know_topic` | 我已经了解这个话题 | 对同类用户默认折叠预看 |
| `just_listen` | 只想直接听声音 | 提供“直接开始”入口，预看不拦截 |
| `too_long` | 预看内容太长 | 缩短概览，改为 30 秒卡片 |
| `not_helpful` | 预看对我帮助不大 | 检查呈现形式与内容质量 |
| `other` | 其他原因 | 保留自由文本，仅用于人工抽查 |

**不要用“跳过率”单独评价预看。** 跳过 + 后续听力表现好，说明预看对该用户确实不必要；跳过 + 高频循环，才说明预看可能没起作用。

### 4.4 听力行为的时间语义

- `position_ms` 是事件发生时的播放头位置；`start_ms`/`end_ms` 是用户选中的区间。
- 所有时间以**媒体时间轴**为准，不以墙钟为准。倍速播放不影响媒体时间；`client_ts` 只用于排序和离线补传，不参与学习时长计算。
- 循环用 `[start_ms, end_ms)` 半开区间，避免相邻片段首尾重叠导致重复计数。
- 前端不记录每次 `timeupdate`（每秒几十次、噪声极大）；只在**用户动作**和**句子边界**发事件。这是“最小必要”原则的直接体现。

### 4.5 口语、阅读、写作（P1/P2 预留）

| 域 | 表 | 计划记录 | 说明 |
| --- | --- | --- | --- |
| 口语 | `speaking.sessions`、`core.pronunciation_events` | 跟读尝试、整句/词级得分、引擎、反馈、时长 | v0.2 只有 12 条影子跟读提示，不录音、不打分 |
| 阅读 | `reading.sessions` | 阅读时长、WPM、理解题作答、回看次数 | 表已建，接口只读 |
| 写作 | `writing.submissions` | 草稿/提交/批改状态、字数、rubric 分项 | 表已建，提交接口阶段 2 |

**发音准确率**在 v0.2 还不是可采集指标：没有录音上传与评分引擎。文档中把它列为阶段 2 目标，不用听力行为冒充发音数据。

## 5. 研究与实践依据

以下概念用于解释“为什么这样设计”，**不是**声称本产品已经验证了这些结论；我们的数据量还远未到可以下结论的程度。

| 概念 | 对我们的启发 | 出处（便于继续阅读） |
| --- | --- | --- |
| 提取练习 / 测试效应 | 预看小测、听后回忆比重复看字幕更可能形成长期记忆 | Roediger & Karpicke (2006), *Test-enhanced learning* |
| 间隔重复与遗忘曲线 | 句子/词应作为可调度卡片，按表现安排下次出现 | Ebbinghaus (1885)；Cepeda et al. (2006) 元分析；SuperMemo SM-2、Anki 的工程实践 |
| 可理解输入（i+1） | 材料略高于当前水平最有效；因此需要“难度”与“支架”两个维度 | Krashen (1982), *Principles and Practice in Second Language Acquisition* |
| 合意困难 | 适度降速/提示有利于理解，但长期依赖会削弱提取 | Bjork (1994), *Memory and metamemory considerations* |
| 多媒体学习与双通道 | 声音 + 文本 + 可视标注要同步且不互相干扰 | Mayer (2001), *Multimedia Learning* |
| 影子跟读 | 跟读训练语音感知与产出，但需要可对齐的句级锚点 | 口译训练传统；Tamai (1992) 等二语研究 |
| 学习分析 / xAPI | 事件化、可重放、带 actor/verb/object 语义是行业常见做法 | ADL xAPI 规范；学习分析常见实践 |
| 半衰期回归 | 用行为预测“记忆保持时间”是可行方向，但需要足够数据 | Settles & Meeder (2016), Duolingo half-life regression |

**设计上的保守结论：**

- 先用**规则**（阈值 + 分群）做难度自适应，不急着上模型；
- 复习调度先做“句子级 + 简单间隔”，等数据足够再考虑个性化半衰期；
- 任何模型输出都要能回溯到具体事件，否则无法解释、无法纠错。

## 6. `listening.events` 字段字典

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `session_id` | uuid | 是 | 服务端创建的学习会话 |
| `client_event_id` | text(8–80) | 是 | 客户端生成，会话内唯一；重传不重复入库 |
| `event_type` | text | 是 | 19 种之一，见 §4.2 |
| `alignment_unit_id` | uuid | 否 | 与标注交互时填写 |
| `level` | text | 否 | `word`/`chunk`/`sentence`/`phenomenon` |
| `position_ms` | int | 否 | 播放头位置 |
| `start_ms`/`end_ms` | int | 否 | 选中区间；`end_ms > start_ms` |
| `playback_rate` | numeric(5,2) | 否 | 0.25–4.0 |
| `loop_count` | int | 否 | 循环次数（客户端累计） |
| `subtitle_mode` | text | 否 | `standard`/`spoken`/`dual`/`off` |
| `level_mode` | text | 否 | 当前标注层级 |
| `reason_code` | text(≤64) | 否 | 跳过/反馈原因码 |
| `payload` | jsonb | 是（默认 `{}`） | 事件专属字段，见下 |
| `client_ts` | timestamptz | 否 | 客户端时间，仅辅助排序 |
| `seq` | bigint | 自动 | 服务端全局自增，权威顺序 |
| `created_at` | timestamptz | 自动 | 入库时间 |

常用 `payload` 约定：

```json
{"payload": {"version": "v1", "segment_id": "..."}}
{"payload": {"dwell_ms": 38420, "quiz_answered": true}}
{"payload": {"section": "quiz"}}
{"payload": {"question_index": 0, "choice": 1, "correct": true}}
{"payload": {"helpful": false, "note": "example"}}
```

**不记录的内容（同样重要）：**

- 不记录每帧播放位置、鼠标轨迹、键盘输入；
- 不记录完整 IP、User-Agent 原文（仅保留粗粒度客户端信息，且可关闭）；
- 不记录预看/字幕的全文副本（文本已在语料表，事件只存 ID）；
- 不记录用户之间的对比排名所需身份信息（匿名 ID 与账号分离）。

## 7. 幂等、乱序与离线

1. **幂等键**：`(session_id, client_event_id)` 唯一。客户端重试、网络抖动导致的重复提交只会计为 `duplicates`。
2. **批量上限**：单次最多 100 条，保证请求体可控；超出由客户端分批。
3. **乱序**：服务端以 `seq` 为权威顺序，`client_ts` 只作参考；分析时按 `seq` 或 `created_at` 排序。
4. **离线补传**：前端队列在会话创建后 flush；页面关闭用 `keepalive` 发 `session_end`。补传失败不阻塞播放。
5. **会话结束兜底**：若 `session_end` 丢失，用最后一条事件时间作为 `last_event_at`，状态标记为 `abandoned` 而非伪造结束时间。

## 8. 隐私、保留与伦理

- **匿名优先**：未登录用户使用 `anonymous_id`（浏览器本地 UUID），不要求注册即可体验；登录后才关联 `user_id`。
- **最小化**：只收集改进学习体验所必需的行为；不做跨站追踪，不接第三方广告 SDK。
- **可解释**：任何推荐都能回答“基于哪次会话、哪些事件”。
- **可删除**：P1 提供按用户删除/导出；匿名数据按保留期聚合后删除原始事件。
- **保留期建议**：原始事件 180 天；聚合指标 24 个月；删除请求 30 天内完成（与隐私通知草案保持一致，最终以法律审核为准）。
- **未成年人**：当前不面向未成年人设计；若开放，需监护人同意与更严格的最小化。
- **敏感内容**：不采集录音（阶段 2 录音功能上线前需单独授权与加密存储方案）。

## 9. 分阶段落地

### P0（v0.2，已完成）

- 19 类听力事件、`preview_views`、会话汇总接口；
- 幂等入库、批量上限、只增不改触发器；
- 前端匿名队列、预看跳过原因、单词/句子循环遥测；
- 测试：`tests/test_listening_api.py` 覆盖幂等、校验、越权、汇总。

### P1（下一阶段，建议 2–4 周）

- 派生表/物化视图：每句点击/循环/完成率、每用户速度与字幕偏好、预览栏目效果；
- 推荐输入 v0：基于规则的“难句复习清单”；
- 事件导出与删除接口；保留期任务；
- 对齐质量反馈：把“高频循环 + 低完成”的单元送入人工复核队列；
- 口语：录音上传、评分适配器、`pronunciation_events` 实际写入。

### P2（有真实用户后）

- 句子级间隔重复调度（先 SM-2 简化版，再评估半衰期回归）；
- 难度自适应策略（速度/字幕/提示的 bandit 或规则树）；
- 内容难度校准与 A/B 实验框架；
- 学习成效与外部分数（如 CEFR 自评）相关性分析。

## 10. 反模式清单

| 反模式 | 为什么错 | 替代做法 |
| --- | --- | --- |
| 记录每次 `timeupdate` | 数据量爆炸、无解释力 | 只记用户动作与句子边界 |
| 用页面停留时长当学习时长 | 后台标签页会虚高 | 用 `play`/`pause` 区间并集 |
| 把答案/评分只放客户端 | 可篡改、无法复算 | 答案在服务端，客户端只提交选择 |
| 事件表允许 UPDATE | 历史被改写，无法审计 | 只增 + 汇总层修正 |
| 用跳过率单独判断预看好坏 | 忽略后续表现 | 跳过 × 循环 × 小测联合分析 |
| 先上模型再补数据 | 无法解释、无法纠错 | 规则基线 → 数据 → 模型 |
| 把匿名 ID 当用户 ID | 跨设备/清缓存后断裂 | 登录时显式合并，保留匿名历史 |

## 11. 验收标准（可执行）

```sql
-- 1) 事件只增：尝试 UPDATE 应失败（触发器）
UPDATE listening.events SET event_type = 'play' WHERE false;

-- 2) 幂等：同一 client_event_id 重复提交，accepted 不增加
--    见 tests/test_listening_api.py::test_event_batch_is_idempotent

-- 3) 预看跳过原因可聚合
SELECT skip_reason_code, count(*)
FROM listening.preview_views
GROUP BY skip_reason_code
ORDER BY 2 DESC;

-- 4) 每个会话的事件数与循环数
SELECT session_id, count(*) AS events,
       count(*) FILTER (WHERE event_type = 'loop_start') AS loops
FROM listening.events
GROUP BY session_id
ORDER BY events DESC
LIMIT 10;
```

产品验收：

- 任意一次演示会话，都能从 `session_id` 还原“看了预看哪些栏目 → 跳过了什么 → 点了哪些词/句 → 循环了几次 → 何时结束”；
- 关闭页面后 `session_end` 仍能到达（keepalive）；
- 同一事件重复发送不会造成统计翻倍；
- 删除某用户数据时，能定位到其全部会话与事件（P1 接口）。

## 12. 与其它文档的关系

- 表结构/索引/约束：`docs/data-model-v0.2.md`
- 四域边界与事件归属：`docs/architecture/four-domain-architecture.md`
- 对齐单元如何产生：`docs/architecture/multi-granularity-alignment.md`
- API 字段与错误：`docs/architecture/domain-api-contracts.md`
- 隐私/保留的治理口径：`docs/data-governance.md`、`docs/legal/privacy-notice-draft.md`（草案，不构成法律意见）
