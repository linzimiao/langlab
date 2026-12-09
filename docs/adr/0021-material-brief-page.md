# ADR 0021 · 素材导览（Material Brief）与 Preview 镜头

- 状态：proposed（设计方向已确认，实现未开始；2026-12-09 部分被 ADR 0023 修订，布局与信息架构进一步被 ADR 0027 取代）
- 日期：2026-12-08（2026-12-09 修订）
- 决策者角色：产品与工程联合设计评审（用户已确认“独立页面 + 可点击原型”方向；本轮改为 Preview 镜头；外部评审后确认画布优先）
- 关联：ADR 0018、ADR 0019、ADR 0022、ADR 0023、ADR 0024、`docs/product/material-brief-spec.md`、`docs/product/frontend-interaction-spec-v0.1.md`、原型 `prototypes/material-brief/`、当前 `web/src/modules/listening/PreviewGate.tsx` 与 `ListeningPage.tsx`

## 修订说明（2026-12-09）

用户本轮最终确认后，本 ADR 的以下决策被修订；未修订的职责、结构树、语言切换、选择与交接参数继续有效。

1. **不再新增独立 Material Brief 页面**。Material Brief 成为 Lens 工作台的 **Preview 镜头**预设与内容投影；Discover 以对话 + 卡片为主，画布不做主体。
2. **Preview 镜头可播放三轨、逐句循环**。本 ADR 原文“导览页不做完整音频播放、逐句循环”等边界废止；训练与预览的边界改为镜头切换，Selection / Playback / MaskState / Notes 保持。
3. **视频默认在场**。旧口径“视频辅助/跟随”废止；三轨同场，用户可显隐，系统记住偏好但不自动删。
4. **版本模型升级**。本 ADR 的 per-table `version/is_current/review_status` 继续作为 Preview 投影的局部字段；通用 ChangeSet / ContentVersion / PublishedPointer 见 ADR 0024，`material_briefs` 增加 `content_version_id` 后作为 brief 类型详情表。
5. **事件增加镜头维度**。`brief_events` 继续作为 Preview 镜头的权威事件；跨镜头分析必须带 `lens`，不得与 Learn/Review 漏斗混算。
6. **布局与信息架构再次修订（ADR 0027）**。外部评审确认“描述单位错误”后，本 ADR 的“结构区卡片 + 句子面板 + 右栏 + 底部操作条”页面式信息架构不再作为实现基线；Preview 改为画布优先：结构画布为主视觉、舞台停靠、检查器上下分割。职责、三轨、交接参数与版本语义继续有效。最新布局与元素追溯以 `docs/product/workbench/SCREENS.md` 为准。

## 背景

当前“可理解性预看 / COMPREHENSION PREVIEW”是听力页内的嵌入式卡片，不是独立页面：

- `ListeningPage.tsx` 用本地 `previewVisible` 控制显示，初始值为 `Boolean(payload.preview)`（约 204 行）；预看卡直接替换 `MediaStage`（约 880–887 行），底部提示坞在预看期间被禁用（约 1121 行）。
- `PreviewGate.tsx` 有 5 个页签（概览 / 结构 / 小测 / 地图 / 词汇），没有独立路由、没有“已看过”状态；切换 segment/module 会按新 payload 重新弹出。
- 预看结构与播放器、字幕、句子选择没有共享状态；用户看完后仍要在听力页重新找位置。
- 预看数据只有一条按 seg01 硬编码的 `listening.previews` JSONB；事件只有 `preview_open / preview_section / preview_quiz_answer / preview_skip / preview_complete`，且预看会话只在“开始/跳过/跳转”时创建，首屏 `preview_open` 可能先于会话丢失。
- 移动端预看卡位于高 hero 之后，首屏看不到结构；桌面右栏空间没有用于摘要、路径与学习意图。

用户已确认：不继续在听力页里加页签，而是把“先看懂、再选范围、再进入训练”拆成独立素材导览页，并与听力训练通过交接单衔接。（历史背景；2026-12-09 修订为同一工作台的 Preview 镜头，不再新增独立页面。）独立页不修改现有听力页、数据库或运行服务；先交付 ADR、产品规格与静态原型。

## 选项

1. **继续嵌入式预看，只优化页签与样式**：改动最小，但“理解”和“训练”仍共享一个页面状态，无法稳定记录“看过/选中/意图”，也无法深链或单独度量。
2. **抽屉 / 侧滑面板**：保留听力上下文，但桌面右栏与移动端底部空间都受限；结构树、摘要、备注无法同时展开，仍会遮挡播放器。
3. **独立页面 + 明确交接**（原方案；2026-12-09 改为 Preview 镜头）：导览负责“看懂 + 选范围 + 写下意图/问题”，Learn 负责“训练与评分”；通过 `brief_session_id` 与范围参数交接。
4. **独立页面但只做静态展示**：实现更小，但没有多选、备注与交接，不能验证“从导览到训练”的核心假设。

## 决策

采用 **选项 3 的职责分离**，但落点改为 **Lens 工作台的 Preview 镜头**（2026-12-09 修订）：Preview 负责“看懂 + 选范围 + 写下意图/问题”，Learn 负责“训练与评分”；通过镜头切换与交接参数衔接，不再新增独立页面。现有嵌入式预看保留为回退路径，不在本阶段删除。

### 职责（Preview 镜头）

| 负责 | 不负责 |
| --- | --- |
| 素材级摘要、关键点、适合人群、建议路径 | Recite 评分、正式掌握度结算 |
| 章节 → 段落 → 句子结构树与时间轴 | 字幕/翻译的最终审核与发布 |
| 句子原文 + L1 释义 + 连读提示 | 复习调度、训练计划 |
| 句子/段落/章节多选与筛选 | 机器翻译的编辑与审核后台 |
| L1 中文/英文辅助切换 | 正式 AI 对话的全部能力（复用 guidance，见 ADR 0022） |
| 学习意图、备注、问题与 AI 草稿回答 | 在 Preview 内伪造听力事件或成绩 |
| Preview 内三轨轻播放、逐句循环、来源/版本/能力徽章 | 创作板导出、分享审核 |
| 生成 Preview → Learn 的镜头交接参数 | 替学习者提交正式尝试 |

### 信息架构

以下为 **Preview 镜头**的内容区块；外层“顶部标题 + 能力徽章 + 镜头切换 / 左结构树 / 中舞台 / 右检查器 / 底部传输条”的工作台框架由 ADR 0023 提供，不在本表重复。

| 区域 | 内容 | 主要交互 |
| --- | --- | --- |
| 顶栏 | 素材标题、能力徽章、镜头切换（Preview/Learn/...）、L1 切换 | 切镜头、L1 切换、查看能力/版本 |
| Hero | 导览标题、素材标题、来源、时长、难度、语速、口音、说话人数、真实试听 15–30 秒 | 播放/暂停试听、查看来源 |
| 结构区 | 时间轴（章节块 + 试听带 + 已选带）、筛选 chips、章节/段落/句子树、树工具栏 | 展开/收起、筛选、勾选、点击句子 |
| 句子面板 | 原文、L1 释义、口语连读、说话人/时间/标签 | 勾选此句、从这句试听、关闭 |
| 右栏 | 这段在讲什么、你会学到、适合谁、建议路径、词汇表 | 阅读；词汇高亮 |
| 底部编排区 | 学习意图 chips、备注、问题、AI 草稿回复列表 | 多选意图、保存备注、提问 |
| 底部操作条 | 已选范围摘要、从头开始、只学选中段、切换到 Learn | 打开交接单/切镜头 |
| 交接单 | 素材、范围、覆盖章节、句数、意图、备注、参数 JSON | 复制参数、切换到 Learn（模拟） |
| 已看过态 | 一条继续条 + 上次停留 / 已选片段 / 备注摘要 | 继续导览、重看完整导览 |

### 桌面布局

以下为 Preview 镜头内部的内容排布；外框、右检查器宽度与底部传输条以 ADR 0023 为准。

- 内容最大宽度 1440px，左右留白随视口收缩；主栅格 `minmax(0,1fr) 360px`，右侧检查器 sticky（顶部 58px）。
- 结构卡内部顺序固定为：卡头 → 筛选 → 时间轴 → 选择带 → 图例 → 树工具栏 → 树（最大高度 650px，内部滚动）。
- 底部 Preview 操作条 sticky 于内容区底部 12px；桌面显示“从头开始 / 只学选中段 / 开始学习”三个按钮。
- 右栏摘要与句子详情都由工作台右侧检查器承载：未选中时显示“这段在讲什么/你会学到/适合谁”；选中句子时切换为该句详情，不另开抽屉。交接单为居中 560px 模态；训练交接模拟为全屏覆盖层。
- 1024–1120px 时右侧检查器收窄到 320px；960px 以下检查器落到主列下方，两列排列；不改变结构树顺序。

### 移动端布局

移动端沿用 ADR 0023 的舞台全宽、底部镜头 tab 与检查器底部抽屉；以下为 Preview 内容区细节。

- 内容区单列，左右 12px；Hero 压缩：标题 29px、摘要最多 3 行、来源行保留、音频卡简化为播放/进度/波形（可隐藏说明文字）。
- 首屏必须出现：标题、摘要、素材元信息、结构区标题与 CTA；结构树允许在首屏下方，不强行把 66 句全部塞入首屏。
- 结构树最大高度 48vh，内部滚动；章节/段落行保持可点，句子标签在窄屏隐藏但保留颜色与语义。
- 底部操作条固定，两行布局：第一行选择摘要，第二行三个按钮等宽；适配 `env(safe-area-inset-bottom)`。
- 句子面板改为底部 sheet（最大 86vh，圆角 16px）；交接单改为底部 sheet（最大 92vh）；备注/问题单列。
- 筛选 chips 换行，标签“筛选”独占一行；时间轴隐藏时间文字，保留章节块与试听/选择带。
- 触控目标不小于 44×44px（复选态由 label 扩大命中区）；句子正文可点击但不与勾选冲突。

### 展示 / 隐藏清单

| 条件 | 行为 |
| --- | --- |
| 素材有 `approved`（或 legacy published）导览，且用户未选择“不再提示” | 在素材卡/列表展示“先看导览”入口；首次进入工作台时默认 `lens=preview` |
| 用户已在本次流程看过导览 | 再次进入工作台沿用上次镜头；顶部显示窄继续条，可切回 Preview |
| 用户选择“跳过导览 / 直接训练” | 记录 `brief_skip`，本素材 7 天内不再自动弹出；入口仍保留 |
| 素材有导览但版本已过期（alignment/content 变化） | 入口保留，标注“导览待更新”；默认回退到旧版或内嵌预看，不自动展示过期全文 |
| 素材无导览 | 工作台正常进入；素材卡显示“暂无导览”；Preview 镜头显示空态，可请求生成（有权限时） |
| 生成中 | 入口显示“生成中”；Preview 镜头显示骨架屏与预计时间，不阻塞三轨播放 |
| 生成失败 | 入口显示“导览不可用”；Preview 镜头显示错误态与重试；音视频/字幕不受影响 |
| 用户无权访问该 segment 或 segment 不存在 | 404/无权限页，不渲染空壳 |
| 移动端首次进入且网络为慢网 | 先渲染标题/摘要/结构骨架；音频试听与右栏延迟加载，不阻塞 CTA |

### 首次进入与已看过

| 状态 | 判定 | Preview 表现 |
| --- | --- | --- |
| 首次进入 | `brief_progress.seen_at IS NULL` 且无 `brief_handoff_start` | 完整 Preview；默认展开第 1 章；Hero 下显示“先看结构，再选范围”的一条提示；底部 CTA 高亮“开始学习” |
| 已看过 | `seen_at` 非空（完成交接或达到阅读阈值） | 收窄为继续条：上次章节/句子、已选片段、备注数；不自动展开 66 句 |
| 继续导览 | 用户点“继续导览” | 回到完整 Preview，展开上次章节并滚动到上次句子；保留选择与意图 |
| 重看完整导览 | 用户点“重看完整导览” | 回到首次进入布局，保留历史选择但回到第 1 章顶部 |

`seen_at` 建议在以下任一条件成立时写入：用户完成一次交接（`brief_handoff_start`）；或停留 ≥ 60 秒且查看 ≥ 5 个句子；或展开 ≥ 70% 章节。阈值在实现时由产品确认，原型用固定 34% 进度模拟。

已看过状态按 `(user_id 或 anonymous_id, content_item_uuid)` 保存；跨设备仅登录用户同步；匿名用户存本地并随 `anonymous_id` 合并。导览版本变化时保留 seen，但显示“导览已更新”提示。

### 与 Learn 镜头的边界

- Preview 镜头不创建 `listening.sessions`，只创建 `brief_sessions`；避免把“看结构/轻预览”混入听力正确率/时长。
- 只有用户切换到 Learn 镜头（或点“开始学习”）并确认交接单后，才创建/进入听力训练；交接返回 `listening_session_id`（若 Learn 新建）并写回 `brief_sessions.listening_session_id`。
- 交接参数至少包含：`brief_session_id`、`brief_id`、`brief_version`、`content_version_id`、`segment_id`、`mode`（full/selected）、`range_start_ms`、`range_end_ms`、`selected_node_ids`、`alignment_version_id`、`intent_tags`、`support_lang`、`lens`。
- 选中句子可以不相邻：Learn 以 `selected_node_ids` 为准；`range_*` 只用于播放器定位与展示。若 Learn 仅支持连续区间，交接单必须提示“将按首句到末句播放，未选句子可跳过”，并列出未选句数。
- Preview 与 Learn 共享同一 Selection / Playback / MaskState / Notes；切换镜头不得重建内容或丢失状态（ADR 0023）。
- Preview 镜头提供“回到 Learn”入口；Learn 提供“回到 Preview”入口，带 `brief_session_id` 与 `content_version_id` 返回；恢复选择与进度，不重复计首次进入。
- Preview 的事件全部写 `brief_events` 并镜像 `core.activity_events`，不得写成 `listening.events`；事件带 `lens='preview'`。Learn 开始后的事件由 Learn 镜头写 `listening.events`。

### 路由与回退

- 2026-12-09 修订：不再新增独立页面路由。Preview 作为工作台镜头，建议路由 `#/workbench/{content_item_uuid}?lens=preview`；旧 `#/listening/brief/{segment_id}` 可重定向到 Preview 镜头。
- 深链进入时若 Preview 数据不存在：显示空态/错误态，不自动跳到 Learn；提供“直接进入 Learn”。
- 路由解析失败或前端版本不匹配：回退到现有嵌入预看（`PreviewGate`），并记录一次 `brief_fallback` 事件。
- 旧链接 `#/listening?segment=...` 继续可用；Preview 入口通过查询参数或路径进入，不破坏现有书签。

### 第一阶段范围

- 只做设计文档、静态原型、ADR 与规格；不改 `web/`、`api/`、`migrations/`。
- 原型不依赖后端，使用 seg01 真实 player 快照与 26 秒真实音频；状态切换用于评审首次/已看过/生成中/失败/无导览。
- 第二阶段再按 ADR 0022/0024 建表、API、事件与回填；第三阶段接入 Lens 工作台并灰度。

## 与 ADR 0023 / 0024 的关系

- **ADR 0023（三轨道同场与 Lens 工作台）**：本 ADR 的职责由 Preview 镜头承载；独立页面与独立路由被撤销；三轨同场、镜头状态保持、选择总线以 ADR 0023 为准。
- **ADR 0024（忠实转写与版本）**：本 ADR 的 `material_briefs.version/is_current/review_status` 保留为 Preview 投影的局部字段；通用 ChangeSet / ContentVersion / PublishedPointer 以其为准。`material_briefs` 增加 `content_version_id` 后作为 brief 类型详情表；`brief_events` 增加 `lens` 维度。
- 原 ADR 0022 的 `brief_sessions` / `brief_events` / `brief_notes` / `brief_progress` 继续有效，作为 Preview 镜头的会话、事件、笔记、进度存储。

## 兼容与回滚

- 现有 `ListeningPage` / `PreviewGate` 不改；通过 feature flag `lens_workbench_v1` 控制 Preview 镜头与新工作台，默认关闭。
- Preview 读取失败、超时或 flag 关闭时，回退到嵌入预看；旧数据 `listening.previews` 保持可读（详见 ADR 0022）。
- 回滚：关闭 flag 即恢复现有听力页；删除 Preview 入口不影响旧预看；不需要回滚数据库（新表可保留）。
- 若已上线新表，回滚代码后旧进程不读写新表；`listening.previews`、`listening.events`、`preview_views` 不变。

## 后果与限制

- 预览与训练从两次导航变为镜头切换；必须用“已看过继续条”和首屏 CTA 降低流失，否则预看打开率可能下降。
- 结构树、右栏、备注、交接单使 Preview 镜头信息密度高；移动端必须接受“首屏只看到结构区标题”，不能承诺 66 句全部首屏可见。
- 选中片段可能不连续；Learn 若只支持连续区间，需要额外的跳过逻辑或提示，不能静默把未选句子算入学习。
- Preview 与 Learn 共享工作台与 Selection Store 后，不再各自维护一套播放/时间轴交互；实现时按 ADR 0023 的组件边界落地。
- 预看历史事件只有 240 条、仅 2 条进入统一信封；新旧漏斗不能直接相加，报表必须带 `surface` / `lens` 维度。
- 本阶段未实现难度/语速/口音的自动标注；原型中的 B2、≈187 wpm、美式口音为标注示例，正式数据来源需产品确认。
- 本 ADR 不实现前端页面、不建表、不迁移；实现顺序与验收见 ADR 0023 与前端规格 §3A/§9。
