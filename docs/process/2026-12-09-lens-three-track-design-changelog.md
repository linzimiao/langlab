# 2026-12-09 三轨 / Lens / 忠实转写设计变更清单

- 状态：设计交付完成，未实现、未迁移、未合并。
- 分支：`design/material-brief-v1`（仓库 `/data/shared/langlab`，基于 `1c339da`）。
- 范围：只改 `docs/` 与文件台账；不改 `web/`、`api/`、`migrations/`，不执行 Alembic，不重启服务，不推送远端。
- 依据：用户本轮确认的 8 组设计决策；现有 ADR 0017–0022、数据模型与 v0.11.0 数据身份层。

## 1. 文件变更

### 1.1 修改的现有文档

| 文件 | 变更 |
| --- | --- |
| `docs/adr/0021-material-brief-page.md` | 增加 2026-12-09 修订说明：独立导览页改为同一工作台的 Preview 镜头；Preview 可播三轨与逐句循环；视频默认在场；版本语义升级到 ADR 0024；事件增加 lens。职责、信息架构、状态矩阵、交接参数与路由同步改写，旧路径保留重定向。 |
| `docs/adr/0022-material-brief-data-events.md` | 增加修订说明与“与 ADR 0023/0024 的关系”。`material_briefs` 增加可空 `content_version_id` / `transcript_version_id`；`brief_events` 增加 `lens` 与索引；明确 `brief_node_texts` 不是字幕权威；明确跨镜头漏斗不混算、`lens_switch` 不写入 `brief_events`；旧记录保留版本绑定。 |
| `docs/product/material-brief-spec.md` | 全文口径改为 Preview 镜头：入口 `#/workbench/{content_item_uuid}?lens=preview`，旧路径可重定向；不再要求独立页面；状态矩阵、交接、漏斗、开放问题同步。原型降级为静态视觉参考，不代表最终 IA。 |

### 1.2 新增 ADR

| 编号 | 路径 | 主题 |
| --- | --- | --- |
| ADR 0023 | `docs/adr/0023-three-track-lens-workbench.md` | 三轨同场、“听力焦点”替代“听力模式”、Lens 定义与工作台布局、状态保持、选择驱动 UI、学习前/后旅程 |
| ADR 0024 | `docs/adr/0024-faithful-transcript-versioning.md` | 字幕三层（surface / normalized / interpretation）、来源与审核发布流水线、三套版本机制、旧尝试绑定、AI 与来源 |
| ADR 0025 | `docs/adr/0025-recall-attempt-error-fingerprint.md` | 回忆层与可视化层分离、先想/先说/再刮开、自适应与 Recite、尝试字段、错误分类与作废、错误指纹、掌握度概率 |
| ADR 0026 | `docs/adr/0026-external-material-tiers-ai-governance.md` | 播放与分析分开、外部素材 A/B/C 分级、能力徽章与升级路径、AI 三角色、事件即标注、治理清单 |

### 1.3 新增跨端规格

| 文件 | 内容 |
| --- | --- |
| `docs/product/frontend-interaction-spec-v0.1.md` | 前端交互需求规格 rev.2：表面地图、全站原则、Preview / Learn、三轨与听力焦点、Lens 工作台、外部素材分级、忠实转写展示口径、回忆层、尝试与错误、持久化、现状问题对照、验收方式。旧“音频/视频二选一”“听力模式隐藏视频”“视频只是跟随/辅助层”明确废止。 |

### 1.4 新增 Schema 草案

| 设计文档 | SQL 草案 | 主题 |
| --- | --- | --- |
| `docs/data/drafts/2026-12-09-transcript-version-token.md` | `docs/data/drafts/sql/2026-12-09-transcript-version-token.draft.sql` | `core.transcript_versions` / `core.transcript_tokens`；surface 不可覆盖；flags、alternatives、confidence、speaker、来源与审核状态；`alignment_versions.transcript_version_id` |
| `docs/data/drafts/2026-12-09-content-version-model.md` | `docs/data/drafts/sql/2026-12-09-content-version-model.draft.sql` | ChangeSet / ContentVersion / StatusEvent / PublishedPointer；PersonalOverlay / Snapshot；DerivedArtifacts；ContentPins；知识条目版本与影响分析 |
| `docs/data/drafts/2026-12-09-attempt-error-fingerprint.md` | `docs/data/drafts/sql/2026-12-09-attempt-error-fingerprint.draft.sql` | `core.attempts` / `error_types` / `error_pairs` / `attempt_errors`；内容错误作废；版本绑定；错误指纹视图；掌握度扩展建议 |
| `docs/data/drafts/README.md` | — | 三份草案的索引、依赖顺序、现有表复用/扩展/新增摘要、评审重点 |

SQL 文件头部均标注 `DRAFT ONLY — do not execute as a migration`，仅用于评审；未创建任何表。

### 1.5 文件台账

| 文件 | 变更 |
| --- | --- |
| `MANIFEST.yaml` | 新增 13 条 `doc` 条目（DOC-115–DOC-127）；更新 ADR 0021/0022、material-brief-spec、本变更清单的 size/checksum；同步 platform/total 计数。 |
| `MANIFEST.md` / `file-ledger.html` | 由 `scripts/build_ledger.py` 重新生成；`healthcheck --only manifest` 通过（771 entries / 729 hashes）。 |

## 2. 八条决策到文档/章节

| # | 决策 | 落点 |
| --- | --- | --- |
| 1 | 音视频文三轨默认同场；撤回“听力模式可以隐藏视频”；“听力焦点”只改注意力；视频不是辅助层；各轨可独立遮罩且偏好不被系统自动删除 | ADR 0023 §1 三轨同场、§2 听力焦点、§6 选择驱动 UI、§后果与限制；前端规格 §1 P9、§3.2、§3.3、§3.11；ADR 0021 修订说明第 2/3 点 |
| 2 | 一个工作台 + Preview/Learn/Review/Recite/Create 五个镜头；镜头 = 图层组合 + 交互规则 + 布局预设；切换保持 Selection/Playback/Zoom-Pan/MaskState/Notes；键盘 1–4；移动端底部页签；选择驱动、渐进披露 | ADR 0023 §3 Lens 定义、§4 布局、§5 状态保持、§6 选择驱动、§7 旅程；前端规格 §3A.1–§3A.5、§0 表面地图；ADR 0021 修订说明第 1 点；ADR 0022 §与 ADR 0023 的关系 |
| 3 | 外部素材播放与分析分开；只用官方嵌入/播放器 API，不下载/转存；A/B/C 分级；能力徽章解释可用/近似/原因；禁用必须解释；升级路径为用户提供文件/字幕或授权 | ADR 0026 §1 播放与分析分开、§2 A/B/C 分级、§与既有 ADR 的关系（ADR 0019 事件信封）；前端规格 §3B.1–§3B.3 |
| 4 | 字幕三层 surface/normalized/interpretation；normalized 永不覆盖 surface；平台字幕只作先验；100% 是质量标准而非系统假设；AI/转写→机器对齐→人工校对→专家确认→发布；三套版本机制（canonical 版本链+审核+发布指针；个人事件日志+undo+快照；派生数据模型版本+可重算）；知识条目版本与影响分析；旧尝试绑定旧版本 | ADR 0024 §1 字幕三层、§2 来源/审核/发布、§3 三套版本机制、§4 旧尝试与旧记录、§5 AI 与来源；前端规格 §3C.1–§3C.3；ADR 0022 修订说明第 2/4/5 点及 §版本、哈希、置信度与审核；Schema 草案 1 + 2 |
| 5 | 回忆层与可视化层分离；刮开 = 渲染+交互+状态+调度；任意粒度/模态；铁律“先想、先说、再刮开”；reveal-only 与 recall-first 数据区分；自适应空白与结构树热力；Recite 隐藏大部分文本、录音复述、AI 评分带引用、形成性反馈 | ADR 0025 §1 两层分开、§2 铁律与数据区分、§3 自适应与 Recite；前端规格 §3D.1–§3D.4 |
| 6 | 每次尝试记录 attempt_id、用户、mask、target、modality、response、correct_answer、error_type、latency、hint、reveal_only、content/alignment 版本、时间、confidence；错误分类；内容/对齐错误作废且不计入学习者；错误指纹聚合；掌握度是概率并会衰减 | ADR 0025 §4 尝试记录、§5 错误分类与作废、§6 错误指纹、§7 掌握度；前端规格 §3E.1–§3E.4；Schema 草案 3 |
| 7 | 学习前以对话+卡片为主，画布不是主体；筛选复用 Preview 镜头与同一对象；学习后用 Review 镜头+全局复习队列、Plan 仪表盘/日历、Create 创作板；全旅程共享 Material/Segment/Token/Pattern/LearnerModel/EventLog 底座 | ADR 0023 §7 学习前/学习后旅程；前端规格 §0 表面地图、§2 Preview 与 Discover、§3A.1、§4；ADR 0021 职责与信息架构（Preview）；ADR 0022 brief session/progress |
| 8 | AI 三角色：内容 AI 离线异步、伴侣 AI 语境问答/解释/建议/评分/规划、系统 AI 学习者模型；AI 不直接改源数据，保留来源/置信度；智能默认+解释+可覆盖；事件是标注不是日志垃圾；治理含 schema 版本、同意、PII、保留/删除、导出、审计、人工复核、训练 opt-in | ADR 0026 §3 AI 三角色、§4 事件即标注、§5 治理；ADR 0024 §5 AI 与来源；ADR 0022 `brief_notes` 的 AI 草稿/引用约束；前端规格 §3C.2、§3E.4、§5 |

## 3. 与 ADR 0021 / 0022 的关系

- **修订（改变旧结论）**：
  - 独立“素材导览页”与独立路由 → 同一工作台的 Preview 镜头；旧路由可重定向。
  - “导览页不做完整音频播放/逐句循环” → Preview 可播三轨、可逐句循环。
  - “视频辅助/跟随、默认可隐藏” → 三轨同场，视频默认在场，用户可显隐但系统不自动删。
  - `material_briefs.version/is_current` 作为唯一版本真相 → 兼容期保留，读取优先 `core.published_pointers`。
- **扩展（保留旧模型并加维度）**：
  - `brief_sessions` / `brief_events` / `brief_notes` / `brief_progress` 继续作为 Preview 存储；`brief_events` 增加 `lens`。
  - `material_briefs` 增加 `content_version_id` / `transcript_version_id`，作为通用版本链与忠实转写的桥。
  - `brief_node_texts` 继续存展示文案，但句子权威改为已发布 transcript 的 surface token 或对齐单元文本。
- **不变**：`listening.*` schema 位置、事件镜像与对账思路、旧 `listening.previews` 回退、旧数据不重写。

## 4. Schema 草案与现有表清单

三份草案均包含“复用 / 扩展 / 新增”映射与原因，摘要见 `docs/data/drafts/README.md`。关键结论：

- **复用** `core.content_items` 作为唯一内容身份；`public.subtitle_versions` 仍是不可变文本载体；`public.utterances`、`core.alignment_versions/units/unit_words` 仍是对齐与锚点；`core.lemmas/word_forms` 仍是词形身份；`core.activity_events` 仍是统一事件信封。
- **新增** `core.transcript_versions/tokens`、`core.content_versions` 系列、`core.attempts` 系列；不复制既有表，不改旧记录。
- **扩展** `alignment_versions.transcript_version_id`、`knowledge_entries.content_version_id`、`speaking.attempts.learning_attempt_id`；`mastery_states` 的模型/衰减字段在 SQL 中先注释，待实现任务确认。
- **边界**：`listening.events` 与 `brief_events` 不是尝试；`public.practice_events` 视为 legacy/只读；旧尝试不得被新版本静默重解释。

## 5. 待实现事项（均未开始，等待用户精确指令）

| 类别 | 事项 |
| --- | --- |
| 前端 | 工作台外壳、五镜头切换、键盘 1–4、移动端底部页签；替换 `MediaStage` 的 `source-switch` 为轨道显隐；统一 Selection Store / Playback Bus / LayerVisibility；三轨遮罩与一键恢复；Preview 镜头与旧路由重定向；检查器渐进披露；150–250ms 过渡与状态保持 |
| 原型 | 将 `prototypes/material-brief/` 从独立页视觉稿对齐到工作台外壳（顶栏/左树/中舞台/右检查器/底传输条）；保留为视觉参考，不冒充最终 IA |
| 外部素材 | A/B/C 能力探测、官方 embed 适配、能力徽章、禁用解释、B/C 级降级与升级引导；不实现下载/转存 |
| 转写与版本 | Alembic 迁移（需新 revision）、旧 cleaned 字幕回填为 normalized baseline、双写/读开关、Transcript/ContentVersion API 与 DTO、创作者审核 UI（转写/版本/知识条目）、发布指针与回滚、个人覆盖层/快照、派生数据重算任务、知识条目版本与影响分析 |
| 回忆与尝试 | 刮开渲染与调度、reveal_only/recall_first 采集、跨模态 Attempt API、错误分类与作废、指纹聚合任务、掌握度概率/衰减、Recite 录音与 AI 评分 |
| AI 治理 | 来源/置信度展示、智能默认解释与覆盖、同意与 PII、保留/删除/导出、审计、人工复核门、训练 opt-in |
| 迁移与运维 | 三份 SQL 草案转正式 Alembic（按 content_versions → transcript → attempts 顺序）、生产回填 dry-run、回滚演练、监控与对账；未获指令前不执行 |
| 台账 | 本次已同步 `MANIFEST.yaml` / `MANIFEST.md` / `file-ledger.html`；正式实现新增文件仍需更新台账并跑 `make health` |

## 6. 验证与限制

- 已做：文档口径检索与修订；ADR/Schema 交叉引用核对；SQL 草案语法与表头自查；`git diff --check`。
- 未做：Alembic 迁移、建表、回填、API/前端实现、浏览器界面验证、服务重启、master 合并、远端推送。
- 当前数据库基线仍为 103 张基础表 + 12 个视图，Alembic head `0016_envelope_lexicon`；三份草案不改变该状态。
- `docs/data/drafts/sql/*.draft.sql` 不是可执行迁移；若直接执行，会与现有 `core` 命名空间和未来 revision 冲突，必须在正式迁移任务中重写为 revision。
