# 镜头工作台验收规格：场景、总检查与契约追溯

- 状态：v1.0（Preview 垂直切片已实现，P-01–P-08 全部通过；A/G 其余场景为后续切片验收基线）
- 日期：2026-12-09
- 依据：`PRODUCT.md` S1–S10；`INTERACTION.md` §8 不变量；`SCREENS.md` §7 元素追溯；ADR 0021–0027
- 读者：测试、前端、后端、产品、研究

## 0. 验收口径

本文把新契约变成可执行的 Given/When/Then 与检查表。Preview 垂直切片已实现并通过 §6.1 的 P-01–P-08（API pytest + Playwright）；A-01–A-15 与 G1–G8 继续作为后续切片的全量验收基线，其中与 Preview 对应的子集见 P 表。

约定：

- **阻断级**：不通过则不得进入下一镜头切片。
- 证据必须可核查：录屏/截图、DOM 快照、网络日志（请求列表与 URL）、事件日志、数据库只读查询结果、状态 digest。
- 验收环境：本地/共享云电脑的开发构建；桌面 1440×900 与 1280×800，平板 1024×768，移动 390×844；网络正常与离线各一次。
- 测试数据：已发布素材 1 个（含视频/音频/字幕/结构版本 v3），1k 节点压力素材 1 个，无发布版本素材 1 个，旧版本 v2 素材 1 个。
- 角色：匿名学习者、登录学习者；L4 morpheme/letter_cluster 在切片中对全部学习者开放，不设编辑角色门槛。
- 所有“≤/≥”数字均为阻断阈值，不是建议值。

---

## 1. 场景验收 A-01 – A-15

### A-01 首屏画布优先

**Given** 已发布素材（含结构 v3）与桌面视口 ≥1440px
**When** 打开 `/workbench?viewer={viewerId}&lens=preview`（切片默认加载唯一演示素材）
**Then**

- 画布占主区域宽度 ≥60%，且是首屏最大视觉区域。
- 视频只在右侧舞台小窗（或用户明确展开的舞台），中心区域无视频、无字幕列表、无营销卡。
- 首屏 300ms 内出现画布骨架（根 + 一级节点），5s 内可交互。
- 顶栏镜头切换器可见；页面无“开始学习计划/每日目标/打卡”入口。

**证据**：首屏截图 + 布局测量（画布宽度/视口宽度）+ performance 标记。

### A-02 对象可达 ≤3 次操作

**Given** Preview 默认 L0，素材摘要与目标词/字母组合均存在
**When** 用户从素材摘要定位到指定 `letter_cluster` 或 `morpheme`
**Then**

- 通过缩放/双击/点击组合，≤3 次操作即可选中目标对象。
- 选中后画布、舞台文字轨、检查器、小地图同时反映选择。
- 检查器显示层级、文本、时间/字符范围、版本与锚点状态。
- 缩放过程中世界坐标不重排，选择不丢失。

**证据**：操作录屏 + 选择事件序列 + 视口变化日志。

### A-03 对象 × 动作矩阵

**Given** 8 类对象（material / chapter / paragraph / sentence / chunk / word / morpheme+letter_cluster / summary）各一个
**When** 依次执行定位、播放、循环、笔记、提问、掩码、切分、合并
**Then**

- 矩阵中标 ✓ 的动作全部成功，且结果可观察（循环生效、笔记落库、掩码渲染、切分产生两段）。
- 标 △ 的动作在满足条件时成功；不满足时禁用并显示具体原因。
- 标 — 的动作不可用且不产生任何写入。
- 每个成功动作写事件，携带 lens、ObjectRef、content_version_id；无静默失败。
- 掩码对 summary 可用（与其它层级一致）；切分/合并为个人层操作，Preview 与 Learn 均可执行，只写 personal_overlays，不改 canonical（P-07）。

**证据**：动作矩阵执行表 + 事件日志 + annotations/personal_overlays 查询。

### A-04 选择总线多视图同步

**Given** 工作台已打开，选择句 12（00:32–00:36）
**When** 分别从画布、舞台字幕、小地图、搜索面板选择同一对象或相邻对象
**Then**

- 画布选中环、舞台文字高亮、检查器内容、小地图选中点在 50ms 内同步。
- 任一视图不保存独立选择副本；切换视图不产生“两个选中”。
- 选择变化对播放头的影响必须符合 followSelection 规则：开启时 seek 到对象起点并暂停，关闭时播放头不动；不存在规则之外的跳转。
- 多选时检查器显示聚合信息，主对象为最后加入者。

**证据**：DOM/状态快照 + 时间戳日志（选择事件与各视图更新）。

### A-05 镜头切换状态保持

**Given** 已完成：选择句 12、播放到 33.2s、Preview 视口缩放 1.6、掩码 2 个、笔记过滤“当前对象”、循环开启、速率 1.25
**When** 依次切换 Preview → Learn → Preview（切片范围；Review/Recite/Create 全链在后续切片验收）
**Then**

- 每次切换前后 `stateDigest`（selection/playhead/mask/notesDigest/loop/rate + viewportByLens）一致；各镜头视口按 `(viewer, material, lens)` 恢复，互不覆盖（INV-I3）。
- URL path 不变（最多 `?lens=` 变化），无整页刷新、无内容接口请求、无对象图重建。
- 过渡 ≤250ms；切换过程中选择/播放仍可用。
- 每次切换写 `lens_switch {from,to,stateDigest}`；不写正确率。
- 镜头默认图层差异可见，但不得重置状态。

**证据**：切换前后 digest + 网络请求列表 + URL 记录 + 事件日志。

### A-06 语义缩放与坐标稳定

**Given** 选中词 W（zoom 3.0，L3），记录其世界坐标与兄弟节点坐标
**When** 缩放到 L0（0.4），再回到 L3（3.0）；期间折叠/展开一个子树
**Then**

- 世界坐标不变；折叠只隐藏子树并显示 `+N`，兄弟坐标不压缩。
- 选择始终为 W；检查器始终显示 W 的完整信息。
- LOD 主层与 `INTERACTION.md` §2.2 表一致；边界迟滞生效，无闪烁。
- 从 L0 到 L3 的缩放不触发重新布局请求。

**证据**：坐标日志（前后对比）+ LOD 截图 + 布局调用计数。

### A-07 个人层与 canonical 隔离

**Given** 用户 A 在 Preview 或 Learn 对句 12 切分、加 2 个掩码、写 1 条笔记
**When** 用户 B（另一账号/匿名）打开同一素材同一版本；随后检查数据库
**Then**

- B 看到 canonical 原结构（未切分），看不到 A 的笔记/掩码。
- A 的切分/合并只写 `personal_overlays`（引用 canonical，不复制文本），掩码/笔记只写 `annotations + annotation_targets`；canonical 结构表/发布指针无写入。
- 分享链接/导出不包含 A 的个人层数据与匿名 ID。
- A 撤销切分后恢复原对象及锚点，不物理删除注释。

**证据**：双账号截图 + 表写入前后 diff + 分享链接检查。

### A-08 版本变化、锚点与回滚

**Given** 旧尝试与笔记绑定 v3；v3 中句 12 存在
**When** 发布 v4（句 12 移动/删除各一例；切片用 simulate-version 接口模拟），随后回滚（新建 v5 并移动发布指针）
**Then**

- v3 的尝试不被重新判分；旧笔记按 `exact/moved/missing` 解析并显示版本来源。
- 回滚不删除历史版本；v5 指针生效；旧注释可查看，不静默重挂。
- 复习任务指向旧版本时按当前发布版本重建，旧尝试保留版本绑定。
- 选择/深链在 missing 时显示幽灵 + 横幅。

**证据**：版本链查询 + 尝试评分记录 + 笔记解析结果 + UI 截图。

### A-09 Preview 不生成计划

**Given** 任一 Preview 会话：浏览、选择、设起点、轻反馈、进入 Learn
**When** 会话结束后查询 `plans` / `plan_items`
**Then**

- 写入 0 条 plan / plan_item；无每日目标、日历、连续打卡界面。
- 起点写入 `personal_overlays.startIntent`，不是 plan item。
- 进入 Learn 只切镜头并携带选择/播放头/起点，不创建计划。
- 计划入口不出现于 Preview 主路径；后续 Plan 由独立表面按画像/尝试生成。

**证据**：数据库计数（前后）+ Preview 截图 + 网络请求。

### A-10 起点意图持久化

**Given** Preview 选中句 12（v3，00:32）
**When** 点击“从这句开始” → 进入 Learn → 返回 Preview → 刷新页面 → 清除起点
**Then**

- `startIntent` 持久化并跨刷新恢复（对象 + 版本 + ms）；每个素材最多一个当前值。
- Learn 定位到起点但不自动播放；返回 Preview 后起点仍显示。
- 清除后起点为空，写补偿事件，不删除历史事件。
- 若起点在新版本中 missing，显示“起点来自 vN，已失效”，提供重新选择，不静默清空。

**证据**：personal_overlays 查询 + 刷新前后截图 + 事件日志。

### A-11 Discovery 冷启动与内容锚定校准

**Given** 新匿名用户，无画像；准备两组素材：有字幕样本、无字幕样本
**When** 进入 Discovery → 轻量选择目标 → 打开有锚点素材 → 再打开无锚点素材
**Then**

- 状态从 `cold_start → provisional`；不强制注册、不强制测评、无营销落地页。
- 有锚点素材才出现“内容锚定校准”（真实对象试听/难度判断）；校准结果可跳过/修改。
- 无锚点素材跳过校准，记录 `calibration_skipped` 与原因，不生成假分数/假等级。
- 轻反馈写 `profile_signals`（append-only），不写内容版本。
- 匿名可用；登录后合并画像与个人层，冲突按后写。

**证据**：用户状态查询 + profile_signals 记录 + 两组素材截图。

### A-12 笔记/掩码/提问/切分共用对象锚点

**Given** 对 word、chunk、sentence、paragraph、summary 各创建一个笔记、掩码、提问；对 sentence/chunk 做切分
**When** 查询 `annotations` 与 `annotation_targets`
**Then**

- 全部使用同一 target 结构（segment_uid + content_version_id + 范围快照），无 sentence-only 字段或路径。
- 多对象注释一行一个 target；锚点不可变；编辑正文不改锚点。
- 切分/合并 payload 含 parent/children 或 memberUids，targets 覆盖相关对象。
- 版本变化时四类注释使用同一 `exact/moved/missing` 解析规则。
- summary 有掩码入口，与其它层级一致；掩码不写 canonical。

**证据**：表查询 + 每类对象 UI 截图 + 解析结果。

### A-13 三轨同场与视频不自动隐藏

**Given** Preview/Learn 镜头（切片范围；其余镜头后续覆盖），播放 30s
**When** 切换镜头、进入/退出听力焦点、调整窗口到平板/移动尺寸
**Then**

- 视频轨道始终在场（小窗/缩略/悬浮），不自动隐藏；只有显式 `V`/轨道开关可隐藏，且状态持久化。
- 音频与文字轨同场；无“切换媒体源（视频/音频）”控件。
- 听力焦点只改舞台内部权重，不改变选择/播放/掩码。
- Recite 的文字隐藏是图层可见性，不写 mask 注释；退出后恢复。

**证据**：五镜头截图 + 轨道可见性状态查询 + 图层事件日志。

### A-14 恢复、深链与失效

**Given** 上次会话：播放到 33.2s、选择句 12、缩放 1.6、镜头 Learn
**When** 重新打开深链 `/workbench?viewer={viewerId}&lens=learn`（`v/seg/t` 参数为后续切片；切片已验证选择/播放头/视口跨刷新恢复）
**Then**

- 视口、选择、播放头位置、镜头恢复；媒体保持暂停，不自动播放/循环。
- 深链不含个人笔记/掩码/匿名 ID；分享给他人不泄露个人层。
- 选择 missing 时显示幽灵 + 横幅，不跳转其他素材。
- 浏览器前进/后退只恢复镜头与定位，不恢复播放。
- 首屏骨架 ≤300ms，不白屏等待全部注释。

**证据**：恢复前后截图 + 状态查询 + 网络日志 + 深链分享检查。

### A-15 追溯完整性

**Given** 5 份规格（PRODUCT/DOMAIN/INTERACTION/SCREENS/ACCEPTANCE）+ ADR 0027 + 线框
**When** 审查每个 UI 元素、字段、状态、动作
**Then**

- 每个 Preview UI 元素在 `SCREENS.md` §7 有 E-PV 行；无未登记元素。
- 12 条契约在本文 §4 矩阵都有“组件/数据/状态/测试”四列。
- 每个字段能落到 DOMAIN 表/JSON；每个动作能落到事件；每个测试引用原则。
- ADR 0021–0026 与 0027 的一致性表存在；旧布局口径标注“被 0027 取代”。
- MANIFEST 登记 6 份新文档与切片实现文件并通过 `python3 scripts/healthcheck.py --only manifest`（D5）。

**证据**：追溯矩阵 + 文档清单 + healthcheck 输出。

---

## 2. 总检查 G1–G8

### G1 画布优先视觉走查

- 桌面首屏：画布 ≥60%，舞台停靠，视频不居中、不占主区域。
- 不存在“深色三栏 + 卡片堆叠”的 dashboard 默认布局。
- 结构是树/思维导图 + 语义缩放，不是垂直句子列表/窄侧栏。
- 首屏无营销卡、课程推荐、强制注册、倒计时。
- 镜头切换器不是页面 Tab 的视觉语义（无整页切换动画/白屏）。

**阻断**：任一不符即不通过。

### G2 空态与加载

- 加载：骨架按根/一级节点渲染，非中心大 spinner；舞台有占位；状态栏显示加载阶段。
- 空素材/无发布版本/无选择：按 `SCREENS.md` §2.6/§9 文案与行为；无假结构/假时长/假计数。
- 空态不出现营销文案、推荐课、强制注册。
- 骨架到可交互 ≤5s（本地基线）；无布局跳动（CLS 可观察）。

### G3 错误与恢复

- 模拟：媒体 404/不支持 Range、注释接口 500、布局 Worker 失败、版本无发布。
- 每种错误：可见提示 + 重试/降级 + 画布仍可操作（除无版本）。
- 不出现整页错误遮挡画布、控制台未捕获异常、静默失败。
- 错误状态不伪造“已保存/已同步”。

### G4 响应式与溢出

- 1440×900、1280×800、1024×768、390×844 四档走查。
- 无横向溢出；画布可平移/缩放；舞台在窄屏变抽屉/悬浮；检查器不遮挡主操作。
- 触控目标 ≥44×44px；长按/双击可用；不依赖 hover。
- 移动端镜头切换可用，状态保持（抽测 A-05 子集）。

### G5 控制台与网络

- 全程无 console error、无未处理 Promise rejection。
- 无阻断性 4xx/5xx；允许的 401（匿名）必须被处理且不阻断浏览。
- 镜头切换/缩放/选择不产生内容接口请求（切换只读缓存）。
- 性能标记存在：骨架、可交互、布局、镜头切换。

### G6 键盘与可访问性

- 全部对象动作可由键盘完成；快捷键不与输入框冲突。
- 画布有 ARIA tree 语义镜像；选择变化有 live region 播报；`aria-selected`/`aria-expanded` 正确。
- 对比度 ≥4.5:1；焦点可见；颜色不是唯一状态通道。
- `prefers-reduced-motion` 下无惯性/瞬时切换；200% 缩放不破版。
- 线性列表回退可用，且不是默认视图。

### G7 性能

- 1k 节点：平移/缩放 60fps（本地基线）；LOD 切换 ≤1 帧；选择 → 多视图高亮 ≤50ms。
- 镜头切换 ≤250ms；不重新请求内容。
- 连续播放/切换/缩放 10 分钟无内存持续增长（DevTools 采样）。
- 5k 节点素材按聚类降级，不一次性渲染全部。

### G8 追溯与文档治理

- 每个 UI 元素有追溯行；每个契约有矩阵行；无“无来源”的设计元素。
- ADR 0027 存在并说明取代关系；ADR 0021–0026 有一致性核对。
- 旧页面化规格（`frontend-interaction-spec-v0.1.md`、`material-brief-spec.md`）有“布局废止/以工作台规格为准”的顶部提示。
- MANIFEST 登记全部新文档并通过 `python3 scripts/healthcheck.py --only manifest`。
- 实现阶段：迁移仅 additive（0017，迁移前全量备份）；未合并 master、未推送；本地开发栈按需重启，不影响无关服务；改动只在 `design/material-brief-v1`。

---

## 3. 禁止项检查（逐条可测）

| 禁止项 | 检查方式 | 关联 |
| --- | --- | --- |
| 镜头做成页面/路由/Tab 重载 | URL path 不变、无内容请求、无白屏 | A-05、G1 |
| 视频居中/字幕列表主视觉/结构树侧栏 | 首屏布局测量与截图 | G1、A-01 |
| 只有句子可点可循环 | 8 类对象动作矩阵 | A-03 |
| 笔记只挂句子 | annotations/targets 查询 | A-12 |
| 营销首访/强制注册/一次性测评/固定计划 | Discovery/Preview 流程与 DB 计数 | A-09、A-11、G2 |
| 三栏 dashboard + 卡片堆叠 | 视觉走查 | G1 |
| 平台字幕当最终转写 | 版本链/转写层检查 | C9b、A-08 |
| 无对象 ID/版本/状态的设计 | DOMAIN 映射 + 追溯矩阵 | A-15、G8 |
| 视频自动隐藏/切换媒体源 | 轨道可见性状态与控件检查 | A-13 |

---

## 4. 12 条契约追溯矩阵

契约编号对应外部评审确认的新契约：C1–C8 + C9a–C9d。

| # | 契约 | 组件/区域 | 数据/表 | 状态 | 测试 |
| --- | --- | --- | --- | --- | --- |
| C1 | 主视觉是结构画布；舞台是浮层/停靠面板，视频不主导、不自动隐藏 | 画布、舞台、顶栏 | `structure_segments`、assets | `viewport`、`layerVisibility` | A-01、A-13、G1 |
| C2 | 任意层级对象可定位/播放/循环/笔记/提问/掩码/切分合并 | 画布节点、检查器、对象菜单 | `structure_segments`、`annotations`、`personal_overlays` | `selection`、`playhead`、`loop` | A-02、A-03 |
| C3 | 镜头只改图层可见性与交互规则，不是页面/路由；状态保持 | 镜头切换器、图层菜单 | lens 预设（个人层） | `lens`、`layers` + 全部会话状态 | A-05、G1 |
| C4 | 笔记/掩码/提问/切分合并共用同一对象锚点 | 检查器、笔记/掩码面板、菜单 | `annotations` + `annotation_targets`；切分/合并写 `personal_overlays`（引用不复制） | `mask`、`notesDigest` | A-12、P-07 |
| C5 | 首访 Discovery 冷启动；画像持续更新；测评仅内容锚定校准 | Discovery 入口、轻反馈 | `profile_signals`、`user_profiles`、`learner_languages` | `cold_start/provisional/calibrated` | A-11 |
| C6 | Preview 不设计划；只确认“内容是否想要/从哪开始” | Preview 检查器、起点栏 | `personal_overlays.startIntent`；`plans` 不写（切片暂未实现 startIntent） | `startIntent` | A-09、A-10 |
| C7 | 画布 = 世界坐标 + 视口 + 对象图 + 语义缩放 + 命中测试 + 选择总线 + 持久化 | 画布引擎、小地图、概览条 | `structure_segments`、layout | `viewport`、`selection`、`collapsedUids` | A-04、A-06、A-14 |
| C8 | 每个 UI 元素可追溯到原则/对象/状态/验收；无追溯即删除 | 全部界面 | 文档追溯表 | — | A-15、G8 |
| C9a | 三轨同场（视频/音频/文字）；视频不自动隐藏 | 舞台三轨、传输条 | assets、`transcript_versions` | `layerVisibility`、`playhead` | A-13、G1 |
| C9b | 忠实转写：surface/normalized/interpretation；平台字幕仅参考；published 才复用 | 文字轨、检查器转写层 | `transcript_versions`、`transcript_tokens` | `selection`、版本解析 | A-04、A-08、C9b 文档审查 |
| C9c | 内容版本化：ChangeSet → ContentVersion → 审核 → PublishedPointer；回滚 = 新版本 + 移指针 | 版本链、复习任务、恢复流程 | `change_sets`、`content_versions`、`published_pointers` | `publishedVersion`、锚点解析 | A-08、A-14 |
| C9d | AI 只提议，人工确认；AI 产出带 provenance/confidence/review_status | 问 AI、检查器、审核入口 | `annotations.provenance`、`confidence`、`review_status` | `review_status` | A-03、A-12、C9d 文档审查 |

矩阵使用规则：

- 新增契约必须先加一行并绑定测试；没有测试的契约不得进入实现。
- 每个实现 PR 至少映射到一行契约与一个 A/G；无法映射的改动不做。
- 测试失败时先修实现或修契约，不允许删除测试行。

---

## 5. 不变量对照

`INTERACTION.md` §8 的 INV-I1–I12 与 A/G 的对应：

| 不变量 | 测试 |
| --- | --- |
| INV-I1 对象引用必带版本 | A-03、A-04 |
| INV-I2 唯一选择 Store | A-04 |
| INV-I3 镜头切换摘要一致（视口按镜头持久化） | A-05、P-05 |
| INV-I4 切镜头不请求内容/不改路由 | A-05、G5 |
| INV-I5 缩放不重排/折叠不压缩 | A-06 |
| INV-I6 选择解析三态、检查器不空白 | A-14 |
| INV-I7 播放头独立、恢复不自动播放 | A-14 |
| INV-I8 个人层不写 canonical | A-07 |
| INV-I9 统一锚点 | A-12 |
| INV-I10 视频不自动隐藏 | A-13 |
| INV-I11 Preview 零计划 | A-09 |
| INV-I12 事件含 lens/object/version 且不含用户文本 | A-03、G5 |

---

## 6. 本轮文档验收 D1–D6（当前交付）

| # | 标准 | 验证 |
| --- | --- | --- |
| D1 | `docs/product/workbench/` 下五份规格齐全，均含边界、契约、非目标 | 文件清单 + 章节检查 |
| D2 | ADR 0027 存在，明确取代 ADR 0023 §4 布局；ADR 0021–0026 一致性核对完成 | ADR 内容 + 修订说明 |
| D3 | 12 条契约追溯矩阵完整（组件/数据/状态/测试） | 本文 §4 |
| D4 | Preview 有 ASCII 线框 + 元素追溯表 + 状态保持/空态 | `SCREENS.md` §1–§2、§7–§9 |
| D5 | MANIFEST 登记新文档并通过 healthcheck；ledger 可再生成 | `python3 scripts/healthcheck.py --only manifest`、`build_ledger.py` |
| D6 | 文档阶段只改文档；实现阶段仅切片文件 + additive 迁移 0017；无 master 合并、不推送 | `git status`、`git diff --stat`、分支日志 |

D5 说明：6 份新文档指 `PRODUCT.md`、`DOMAIN.md`、`INTERACTION.md`、`SCREENS.md`、`ACCEPTANCE.md`、ADR 0027；修改的旧文档另计校验和更新。

### 6.1 Preview 切片验收 P-01–P-08（2026-12-09 已执行）

| ID | 对应 A | 验证点 | 结果 |
| --- | --- | --- | --- |
| P-01 | A-01、G1 | 画布 ≥60%、视频右停靠、分支树非缩进列表 | 通过 |
| P-02 | A-02、A-06 | L0→L4 连续缩放、节点数递增、选择保持、无导航 | 通过 |
| P-03 | A-04 | 画布/文字轨/检查器三处同步、seek 与跟随规则 | 通过 |
| P-04 | A-12 | 任意层级笔记/掩码、角标 +1、锚点版本正确、刷新恢复 | 通过 |
| P-05 | A-05 | Preview↔Learn 选择/播放头/笔记保持，各镜头视口恢复 | 通过 |
| P-06 | A-13 | 三轨独立显隐、视频不自动隐藏、刷新保持 | 通过 |
| P-07 | A-07 | 个人切分/合并/导出/删除，canonical 计数不变 | 通过 |
| P-08 | A-08 | v2 stale 标记、旧引用仍读 v1、历史版本只读 | 通过 |

证据：API pytest 6 项、Playwright 脚本 `scripts/workbench_acceptance.js` 8 项全过、零 console error；结果 `artifacts/preview-slice/acceptance-results.json`。

---

## 7. 未来实现的最小证据包

每个镜头切片提交验收时，至少附：

1. 首屏与关键状态截图（桌面 + 移动）。
2. 选择/播放/镜头切换的 `stateDigest` 前后值。
3. 网络请求清单（证明切镜头/缩放无内容请求）。
4. 事件日志样本（selection/lens_switch/annotation/mask）。
5. 数据库只读查询：canonical 未写、个人层已写、计划为 0。
6. 失败场景截图与恢复步骤。
7. 性能标记（骨架、可交互、布局、镜头切换）。
8. 追溯矩阵勾选（本次覆盖的 A/G 行）。

没有证据包的“口头通过”不视为验收通过。

---

## 8. 与其它文档的对应

| 本文 | 来源 |
| --- | --- |
| A-01/A-02/A-13 | `PRODUCT.md` S1/S2、P1/P7；`SCREENS.md` §1/§2 |
| A-03/A-12 | `PRODUCT.md` S3、P2/P4/P6；`INTERACTION.md` §4 |
| A-05/A-06 | `PRODUCT.md` S4、P3/P5；`INTERACTION.md` §2/§5 |
| A-07/A-08 | `PRODUCT.md` S5/S6、P7/P8；`DOMAIN.md` §4.4/§9 |
| A-09/A-10/A-11 | `PRODUCT.md` S7、P9/P10；`SCREENS.md` §1.6/§2.5 |
| A-14 | `INTERACTION.md` §3.4/§5.4/§5.5 |
| A-15/G8 | `PRODUCT.md` P11/S8；`SCREENS.md` §7；MANIFEST |
| G1–G7 | `PRODUCT.md` S9/S10；`INTERACTION.md` §6/§7 |
