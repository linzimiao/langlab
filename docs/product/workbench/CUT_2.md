# 第 2 刀（2.0）开工前契约：结构 · 歌词流 · 语言层

> **状态注记（2026-12-14）**：2.0 已在 `feat/cut-2-visual-fix` 实现并完成前端最小测试，尚未合入 `master`；当前交付/验证状态以根目录 `STATUS.md` 为准。本文需求正文保持 2026-12-12 契约不变。

- 状态：v0.1 待用户确认（2026-12-12）
- 范围：只定义 2.0；本轮不写产品代码、不建迁移、不改前后端、不重启服务
- 依据：用户 2026-12-12 对 2.0 包 A–E 范围的批准，以及两点拍板：①暂停=冻结歌词流、当前句上下局部浮出结构，不整页切；②主字幕层用 App，烧录区压暗/遮罩 +「原字幕」开关，挡脸则 App 字幕移到视频下方
- 优先级：本文与 `CUT_0_1 / PRODUCT / DOMAIN / INTERACTION / SCREENS / ACCEPTANCE / ADR 0027` 冲突时，**本文优先**；被取代的旧口径在 §0.2 列明，不保留两套说法
- 流程规则：**2.0 先交本文，用户确认后才写代码**；未确认前不建迁移、不改产品代码、不部署

---

## 人话摘要

**这一刀做什么**：把工作台从“单句字幕 + 结构画布”推进到“时间歌词流 + 结构镜头 + 语言层 + 单一主时钟”。具体是：

1. 结构模型纠偏：`summary` 不再是结构节点，改成挂在素材/章/段上的**摘要附件**；`morpheme` 与 `letter_cluster` 是并列的 L4 两轴。
2. 缩放和字号收口：统一锚点缩放、滚轮归一化与 rAF、LOD 不再改焦点/重居中、字号走角色表。
3. 歌词流：舞台有按时间滚动的整段歌词，当前句在阅读线（58–62%）；暂停时冻结歌词流，只在当前句上下局部浮出语块/词，不整页切画布。
4. 语言层：英文保留口语原样（verbatim）作为唯一主文本；中文默认隐藏，`T` 切换并记忆；标题/摘要徽标、调试控件、侧栏 pin 与宽度持久化一起清理。
5. 同步与音频：工作台只保留一个 `HTMLMediaElement` 主时钟；加真实波形和句/语块 span；当前区间改成半开区间并处理 gap；烧录字幕默认 App 字幕开 + 遮罩，可切「原字幕」，挡脸可移到视频下方。

**这一刀不做什么**：不做结构切分/合并/编辑 UI（归 2C），不做字幕特效（4b），不做 OCR/人脸检测（2C），不做自动摘要/翻译生成，不做多选/播放列表，不做导出，不做第二套转写或第二个播放引擎。

**做完用户能看到什么**：

1. 打开素材就是完整歌词流，当前句停在阅读线；播放时歌词按时间滚动，点击任一句直接 seek。
2. 暂停后歌词流停住，当前句上下展开语块/词；再播放自动收起，不会突然变成整页画布。
3. 结构镜头是一个独立侧栏/底部面板；Tab 开、Esc 关、P 固定；缩放不跳焦点、不把整棵树批量展开。
4. 字幕默认是英文原话（`I'm`、`don't` 不被改写成 `I am`、`do not`）；按 `T` 才出现中文，刷新后记得。
5. 烧录字幕的素材默认显示 App 字幕，画面原字幕被压暗；点「原字幕」才露出原字幕；字幕挡脸时可一键移到视频下方。
6. 音频波形是真实峰值，句/语块分段可点；视频/音频/字幕/歌词流只有一个主时钟，不漂移。
7. 刷新后覆盖层、侧栏宽度、缩放、选择、播放头、字幕模式、翻译开关、偏移校准都恢复。

---

## 0. 适用范围与优先级

### 0.1 与现有文档的关系

| 文档 | 本刀怎么用 | 冲突处理 |
| --- | --- | --- |
| `CUT_0_1.md` | 0+1 已实现；对象模型、单一选择总线、状态持久化、双投影继续有效 | §11.1“第 2 刀=Edit + 外部代理时间线”被本文 §0.2 S1 取代；Edit 移到 2C，2.0 只做 A–E |
| ADR 0027 | 对象模型、世界坐标、语义缩放、选择总线继续有效 | “画布优先/默认分栏”的默认呈现继续按 0+1 的 Hidden 全屏；2.0 的结构镜头是独立面板，不是新的默认首屏 |
| ADR 0024 | ChangeSet / ContentVersion / PublishedPointer、旧尝试绑版本继续有效 | 2.0 只消费现有发布版本；D/E 需要新内容版本时按同一版本链，不原地改已发布版本 |
| `DOMAIN.md` | `structure_segments`、`annotations`、`personal_overlays`、版本/锚点规则继续有效 | `summary` 从结构层移出，改为 `content_versions.payload.summaries[]`；字段口径见 §7 |
| `INTERACTION.md` | LOD、选择总线、状态保持、键盘/触控原则继续有效 | 滚轮固定 1.12、LOD 改焦点、F=聚焦、P=画布 pin 的旧口径被本文 §0.2 取代 |
| `SCREENS.md` | 五镜头定义、图层清单、空/错态原则继续有效 | 舞台从“单句字幕盒”扩展为“歌词流 + 当前句局部结构”；结构镜头仍复用画布 |
| `ACCEPTANCE.md` | A-04/A-05/A-06/A-14 的选择、状态、缩放、恢复断言继续有效 | 2.0 新增 C2-01–C2-12 与 D2-01–D2-08；旧 P-01–P-08 不再是 2.0 门槛 |
| `PRODUCT.md` | 对象优先、投影而非页面、个人层与 canonical 分离继续有效 | 2.0 不改变产品原则；只把“时间歌词流”作为舞台投影的一种呈现 |

### 0.2 明确 superseded 的旧口径

以下说法从本契约起废止，不再作为 2.0 实现或验收依据：

| # | 旧口径 | 新口径 |
| --- | --- | --- |
| S1 | `CUT_0_1.md` §11.1：第 2 刀 = Edit + 外部代理时间线 + PlayerAdapter/导出边界 | 2.0 = 包 A–E（结构纠偏、缩放字号、歌词流/结构镜头、语言层/UI 清理、同步/音频轨/烧录字幕）；Edit 移到 2C，外部代理时间线/导出不在 2.0 |
| S2 | `summary` 是 `structure_segments.level` 的一种，参与 rank/世界坐标/LOD/选择 | `summary` 不是结构节点；摘要改为 `SummaryAttachment`，挂 material/chapter/paragraph 作用域，只读、无独立时间、不可选、不可循环 |
| S3 | 舞台只渲染当前句一个 `<p>`，没有上一句/下一句时间同步歌词流 | 舞台渲染 `FlowLayer`：整段句子按时间排布，当前句在阅读线 ±2%，上一句/下一句可见 |
| S4 | 打开画布强制 `L0→L1`、把焦点改成选择/当前句、并重居中 | 打开结构镜头保持当前 LOD/focus/viewport；LOD 切换只改可见深度，不改焦点、不重居中 |
| S5 | 滚轮每事件固定 ×1.12，clamp 硬编码 8，忽略 deltaMode/滚动量 | 统一 `zoomAt`：deltaMode 归一化、每帧最多一个缩放、clamp `[MIN_ZOOM, MAX_ZOOM] = [0.18, 4]` |
| S6 | `F` = 聚焦选中对象；`0` = fit 素材；`P` = 画布 peek↔pinned | `F` = 跟随开/关（建议值，待用户确认）；`Shift+F` = 聚焦选中对象；`0` = fit 素材；`Ctrl+0` = 100%；`P` = 结构镜头 pin |
| S7 | `splitPct` 只是本地 state，刷新丢失；分隔条只在 pinned 出现 | `splitPct`/侧栏宽度进入 `ViewState.layout`，随 viewer state 持久化；pinned 时可拖拽/键盘调整并恢复 |
| S8 | 烧录字幕素材默认把 App 字幕关掉 | 烧录字幕素材默认 App 字幕**开** + 烧录区压暗/遮罩；「原字幕」开关切到原字幕；`off` 才完全关闭 |
| S9 | 字幕只有“开/关”两态，没有“原字幕/App 字幕”区分 | 增加 `subtitleMode: app / original / off`；`original` 只在 `captionsBurnedIn=true` 时可用 |
| S10 | 字号由各组件各自硬编码（7–15px 不等） | 画布字号走角色表 CSS 变量；画布内正文不小于 11px（移动 12px）；字幕档位保持现有 3 档 |

### 0.3 术语唯一化

- **结构层（StructuralLevel）**：`material / chapter / paragraph / sentence / chunk / word / morpheme / letter_cluster` 八种；不含 `summary`。
- **摘要附件（SummaryAttachment）**：挂在 material/chapter/paragraph 作用域上的只读摘要对象；`derived=true`，无独立时间，不是树节点。
- **歌词流（FlowLayer）**：舞台中按时间排布的整段句子列表；当前句固定在阅读线，播放时滚动，手动滚动暂停跟随。
- **结构镜头（StructureLens）**：独立侧栏/底部面板中的结构画布；Tab 开、Esc 关、P 固定；与歌词流共享选择与播放头，但滚轮所有权分离。
- **局部结构（LocalStructure）**：暂停时在当前句上下浮出的语块/词，不是整页画布。
- **主时钟（MasterClock）**：工作台唯一的活动 `HTMLMediaElement` + `PlaybackController`；所有字幕、歌词流、波形、画布、局部结构都订阅它。
- **时间来源（TimingSource）**：`own`（独立时间）、`inherited`（继承父 word 时间，L4）、`none`（无时间）；只有 `own` 可循环。
- **字幕模式（SubtitleMode）**：`app`（App 字幕，烧录区遮罩）、`original`（原字幕，遮罩关闭）、`off`（App 字幕关闭，烧录区仍遮罩）。
- **字幕位置（CaptionPlacement）**：`overlay`（视频内）或 `below`（视频下方）；挡脸时手动切 `below`，本轮不做自动人脸检测。
- **经典回退（Classic）**：URL `?classic=1` 时回到 2.0 之前的单句字幕舞台，不加载歌词流/结构镜头/波形；用于故障回退，不持久化。

### 0.4 只读核对摘要（14 项）

以下为 2026-12-12 对 14 项外部审查意见的只读核对结果；完整逐条证据见本轮回报。结论口径：**符合**（代码与意见一致）、**不符**（意见与代码相反）、**已变化**（曾经成立但当前数据/行为已不同）、**不存在**（所指对象不存在）。

| # | 审查意见 | 真实证据（文件:行） | 结论 | 2.0 处理 |
| --- | --- | --- | --- | --- |
| 1 | `Level` 仍包含 `summary` | `web/src/features/workbench/types.ts:3-12`（`summary` 在第 5 行） | 符合 | 包 A：移除 `summary`，改为 `StructuralLevel` |
| 2 | `summary` 参与 rank/世界坐标/LOD 标签 | `web/src/features/workbench/layout.ts:3-13`、`27-33`、`40-50` | 符合 | 包 A：从 `LEVEL_RANK`/`X`/`LOD_BANDS` 移除；L0 文案改“素材 · 章 · 段” |
| 3 | `projectWorld` 基础总览谓词会包含 `summary` | `layout.ts:193-200`（`rank <= Math.min(2, depth)`）；但当前种子/线上树无 summary 节点（`scripts/seed_workbench.py:454-455`；线上 v2/草稿/演示三棵树 summary 均为 0） | 已变化 | 包 A：谓词保留 rank≤2，但 summary 不再有 rank；另加投影单测锁死 |
| 4 | LOD 按钮 `title` 来自 `LOD_BANDS` | `web/src/features/workbench/WorkbenchPage.tsx:2509-2522`（2517） | 符合 | 包 B：保留，标签随八层模型更新 |
| 5 | LOD 按钮文本/aria 仍是 L0–L4 语义 | `WorkbenchPage.tsx:2508-2521`（2520；aria “语义缩放” 2508） | 符合 | 包 B：保留 L0–L4，不改成连续缩放档位 |
| 6 | 滚轮固定 ×1.12、clamp 8、无 deltaMode/rAF；`zoomBy` ×1.2 居中；`applyZoomLevel` 改 focus 并重居中；`MAX_ZOOM=4` 与硬编码 8 不一致；`fitMaterial` 只适配 rank≤2 | `WorkbenchPage.tsx:1045-1066`（1055/1057）、`1024-1029`、`1009-1022`（1011/1013/1015-1021）、`401/1027/1057`；`layout.ts:37`、`269`、`1031-1043` | 符合（多处不一致） | 包 B：统一 `zoomAt`、常量、LOD 不改焦点/不重居中、ghost、停靠点 |
| 7 | 舞台只渲染当前句一个 `<p>`，没有上一句/下一句；但有可开关的句子大纲抽屉（非时间同步） | `WorkbenchPage.tsx:2272-2291`（唯一的 `wb-caption-text`）；`2595-2644`（句子大纲）；`workbench.css:2412-2418`（可滚动） | 符合（无上一句/下一句）；但句子大纲不是时间同步歌词流 | 包 C：新增 `FlowLayer`；句子大纲保留为无障碍索引/待拍板去留 |
| 8 | follow 效果在当前句变化时重设 `cx/cy` | `WorkbenchPage.tsx:1112-1130`（1117-1122） | 符合 | 包 C：歌词流改为时间→scrollTop；画布 follow 保留 |
| 9 | 当前句/词判定只用 `start <= playhead`，无 end | `WorkbenchPage.tsx:670-686`（句 674-676，词 681-683） | 符合 | 包 E：改半开区间 `start <= t < end`，gap 最多 120ms 尾显 |
| 10 | 字符比例插值只在 token 时间缺失/非法时兜底；真实时间优先 | `web/src/features/workbench/timing.ts:5-49`（27-35） | 符合（仅兜底） | 包 E：API 增加 `timingSource/interpolated`；v2 的 224 个 seed 内插值词需标记并降权 |
| 11 | 存在两套播放引擎：`PlaybackController` 只接受 `HTMLVideoElement`；`useMediaPlayer` 是另一套（rAF + 33ms 节流） | `playback.ts:10-11,40`；`web/src/core/useMediaPlayer.ts:22,104-111`；使用方 `ListeningPage.tsx:15,130`、`subtitles/index.tsx:8,53`、`web/src/features/reading/ReadingPage.tsx:32,186` | 符合 | 包 E：只把 Workbench 的 `PlaybackController` 泛化为 `HTMLMediaElement`；其他页面本轮不迁移 |
| 12 | `splitPct` 是本地 state，不在 `ViewState`/`ViewerStateIn`；分隔条只在 pinned 渲染 | `WorkbenchPage.tsx:326`、保存 payload `1136-1153`；`types.ts:299-310`；`api/workbench.py:592-606`；分隔条 `2451-2460` | 符合 | 包 D：`layout.splitPct` 进入 ViewState/DB/API；pinned 可拖拽/键盘调整并恢复 |
| 13 | `<video>` 无 `<track>`；`captionsBurnedIn` 存在；Workbench 默认 `subtitleOn=true` 但 effect 在烧录时置 false；Listening 同样默认关 | `WorkbenchPage.tsx:2194-2204`（无 track）；`api/workbench.py:100`；`WorkbenchPage.tsx:330-332`、`2232-2236`；`ListeningPage.tsx:206`；`MediaStage.tsx:115-118` | 符合 | 包 E：烧录素材默认 App 字幕开 + 遮罩；`subtitleMode` 三态；Listening 本轮不改（待确认） |
| 14 | 字幕盒宽度 `min(980px, calc(100% - 48px))`；字号分散、无集中表（7–15px） | `workbench.css:267-276`、`296-312`、`2004-2019`；节点字号 `1029`（head 8）、`1075-1097`（title 11、material/chapter 15、paragraph 12）、`1104-1113`（sentence 11）、`1123-1153`（chunk 10.5、word 11、L4 11） | 宽度符合；字号不符合 | 包 B：字号角色表；画布正文 ≥11px（移动 12px）；字幕宽度保持 |

补充核对（契约必须写清的两点）：

- **Workbench 种子文本源**：`scripts/seed_workbench.py:263` 读取 `public.utterances.text`，该字段来自 `db/seed_seg01.py` 的 `spoken_text`（verbatim）。因此工作台现有句/语块/词文本**已经是口语原样**；`db/seed_listening.py:657` 的 `expand_text` 影响的是共享 `segment_units`（Listening/Subtitles/Reading），不是 Workbench 树。包 D 要锁死 Workbench verbatim，并决定共享读模型是否本轮一起改（开放问题 Q9）。
- **重大出入判定**：14 项中唯一改变包边界/顺序的是 `CUT_0_1` §11.1 把“第 2 刀”写成 Edit。用户 2026-12-12 已明确 Edit 归 2C，本文 §0.2 S1 取代；其余均为实现细节或数据现状差异，按本文写入契约，不改变 A–E 的包边界。

---

## 1. 目标与 In/Out

### 1.1 In（2.0 必须交付）

| 包 | 交付 | 关键验收 |
| --- | --- | --- |
| A 模型纠偏 | `StructuralLevel` 八层；`SummaryAttachment` 挂作用域；summary 移出 rank/X/LOD/projectWorld/选择器；L4 两轴并列 rank 6；派生节点不可循环 | C2-01、C2-02、D2-01/02/03/05 |
| B 缩放与字号 | 统一 `zoomAt`（锚点、deltaMode、rAF、clamp 0.18–4）；LOD 不改焦点/不重居中；ghost；100%/适配选择/150%/200% + `Ctrl+0`；字号角色表 | C2-03、C2-04、C2-05、D2-02 |
| C 歌词流与结构镜头 | `FlowLayer` 虚拟化、时间→y、阅读线 58–62%、scroll-snap、点击 seek、跟随开关；暂停局部浮出 chunk/word；`StructureLens` 独立面板；歌词滚时间、结构滚缩放互不抢；F/Tab/Esc/P 键盘 | C2-06、C2-07、C2-08 |
| D 语言层与 UI 清理 | 英文 verbatim 唯一主文本；中文默认隐藏、`T` 切换并记忆；标题/摘要徽标；`dev=1` 收纳调试控件；侧栏 pin + widths 持久化；顶栏状态一致 | C2-09、C2-12、D2-04/D2-06 |
| E 同步、音频轨、烧录字幕 | `PlaybackController` 泛化 `HTMLMediaElement` + 单一主时钟；真实波形峰值 + 句/语块 span；半开区间 + 120ms 尾显；真实词时间优先、插值词标记降权；offset/drift 校准；App 字幕默认开 + 烧录区遮罩 +「原字幕」；挡脸移到视频下方 | C2-10、C2-11、C2-12、D2-07/D2-08 |

### 1.2 Out（2.0 明确不做）

| 不做 | 归属 |
| --- | --- |
| 结构切分/合并/编辑 UI、ChangeSet 提交、发布流程 | 2C（Edit） |
| 字幕特效（动效/逐字入场/花字） | 4b |
| OCR、人脸检测、自动判断“字幕挡脸”、自动说话人检测 | 2C |
| 自动生成摘要/翻译；无源数据时伪造译文 | 后续；2.0 只显示已有数据 |
| 多选/框选/播放列表/片单 | 后续 |
| 导出媒体/学习卡片/时间码链接 | 后续 |
| 第二套转写数据或第二个播放引擎 | 永久不做 |
| 外部素材/平台嵌入/代理时间线/PlayerAdapter E0–E3 | 后续刀（不在 2.0） |
| 服务端波形峰值端点 | 2.0 默认客户端解码；端点作为后续可选（Q6） |
| Listening/Subtitles/Reading 全面迁移到新主时钟 | 2.0 只改 Workbench；共享引擎 2C/后续（Q4） |
| DisplayCue 断行编辑/持久化 | 默认不做；仅在用户选 Q1 选项 A 时纳入最小只读接口 |

### 1.3 实现顺序与依赖

- **A 必须先做**：B/C/E 的节点选择、字号、时间语义都依赖八层模型。
- **B 与 D 可并行**：B 改缩放/字号；D 改语言层/侧栏/顶栏。
- **E 的主时钟/半开区间先于 C 的歌词流**：否则歌词流会接在旧的“start-only”判定上。
- 建议顺序：**A → B → E（主时钟/区间）→ C → D → E（波形/校准/烧录）**。每包可独立验收；任何一包红不得进入下一包。

### 1.4 流程规则（写死）

1. 用户确认本文后才开工；确认前不建迁移、不改前后端、不部署。
2. 每包先写定向单测/构建，再写 Playwright；不接受“先做完再补测试”。
3. 只交付 A–E；不顺手做 2C/4b/OCR，不把“未来字段”当已实现。
4. 旧文档与本文冲突时，以本文 §0.2 为准；实现代码里不得保留两套并行的 summary/缩放/字幕口径。
5. 不伪造转写、时间、翻译、波形；没有数据就显示“不可用/未提供”，不静默补。
6. 不提交媒体进 Git；不在 master 上开发；不合并 master。

---

## 2. 包 A：模型纠偏

### 2.1 结构层与摘要附件

```ts
export type StructuralLevel =
  | "material"
  | "chapter"
  | "paragraph"
  | "sentence"
  | "chunk"
  | "word"
  | "morpheme"
  | "letter_cluster";

export type SummaryScope = "material" | "chapter" | "paragraph";

export interface SummaryAttachment {
  scope: SummaryScope;
  scopeUid: string;          // material/chapter/paragraph 的 segment_uid
  contentVersionId: string;
  title: string | null;
  body: string;              // 纯文本/Markdown-lite；非空
  source: "seed" | "human" | "ai";
  derived: true;             // 永远是派生对象，不是结构节点
}
```

- `SummaryAttachment` 只读、无 `startMs/endMs`、不参与世界坐标、不可被选择总线选中。
- 摘要正文存放在 `core.content_versions.payload.summaries[]`；不写 `core.structure_segments`。
- 摘要作用域只能是 material/chapter/paragraph；`scopeUid` 必须存在于当前结构版本，且级别匹配。
- 点击摘要附件只打开检查器的“摘要”区；点“定位作用域”才选择对应作用域节点，不 seek、不循环。
- `summary` 不允许出现在：`Level/StructuralLevel`、`LEVEL_RANK`、`X`、`LOD_BANDS`、`projectWorld`、选择器、L4 轴、节点标题下拉。

### 2.2 rank / 世界坐标 / LOD / 投影

| 项 | 现状 | 2.0 契约 |
| --- | --- | --- |
| `LEVEL_RANK` | `summary:1`、`chapter:1`、`morpheme:6`、`letter_cluster:6` | 删除 `summary`；`material:0`、`chapter:1`、`paragraph:2`、`sentence:3`、`chunk:4`、`word:5`、`morpheme:6`、`letter_cluster:6` |
| `X` | `summary:340`、`chapter:340` | 删除 `summary`；其余列不变 |
| `LOD_BANDS` | L0 文案“摘要 · 章 · 段”；L4“词素 / 字母组合” | L0“素材 · 章 · 段”；L4 保持“词素 / 字母组合”；depth 不变（L0=2…L4=6） |
| `projectWorld` | `rank <= Math.min(2, depth)` 基础总览 + 焦点路径 + 当前句路径 | 保留公式；因 summary 不再有 rank，即使脏数据里有 summary 节点也不会进入投影；另加 `isStructuralLevel` 过滤与单测 |
| `get_nodes_by_level` | `LEVELS` 含 summary | 移除 summary；请求 `level=summary` 返回 `400 unknown level` |
| DB CHECK | `structure_segments.level` 仍允许 summary | 迁移 0020 收紧为八层；迁移前 guard：存在 summary 行则中止并报告，不静默删除 |
| 选择器 | `selectNode` 接受任意 `TreeNode` | 只接受 `StructuralLevel` 节点；summary 附件走 `openSummary(scopeUid)`，不进选择总线 |

### 2.3 L4 两轴（morpheme / letter_cluster）

- 两轴都是 occurrence 一等对象：独立 `segment_uid`、`char_start/char_end`、`definition_ref`、`ordinal`；父节点必须是 `word`。
- 两轴**并列 rank 6**，同一 L4 层同时可见；不得把其中一轴降级为“元数据”或“单词列表”。
- L4 节点时间**继承父 word**（`TimingSource = inherited`）；不是独立时间。
- 演示内容必须至少各有 1 个 morpheme 与 1 个 letter_cluster；L4 检查器同时显示轴标签、切分/组合、定义摘要、`definition_ref` 状态。
- L4 节点可以选中并 seek 到父 word 起点以定位发音；**不允许**对 L4 设置循环（没有独立时间，循环会误导为整个词/句）。

### 2.4 选择、时间与派生节点

```ts
export type TimingKind = "own" | "inherited" | "none";

export interface NodeTiming {
  kind: TimingKind;
  startMs: number | null;
  endMs: number | null;
  parentWordUid?: string;   // inherited 时指向父 word
}

export function canSeek(timing: NodeTiming): boolean {
  return timing.kind === "own" || timing.kind === "inherited";
}

export function canLoop(timing: NodeTiming): boolean {
  return timing.kind === "own" && timing.startMs !== null && timing.endMs !== null && timing.endMs > timing.startMs;
}
```

规则：

| 节点 | 时间 | 点击 | `R` 键 |
| --- | --- | --- | --- |
| material/chapter/paragraph/sentence/chunk/word | `own` | 选中 + seek 范围起点 + 循环（按 0+1 单击语义） | 循环/退出循环 |
| morpheme/letter_cluster | `inherited` | 选中；seek 父 word 起点；不循环 | 不设 loop；toast“词素/字母组合继承词时间，不单独循环” |
| SummaryAttachment | `none` | 打开检查器摘要；不选中、不 seek、不循环 | 不设 loop；toast“摘要为派生对象，无独立时间” |
| 其他无时间节点（脏数据/虚拟节点） | `none` | 只选中；toast“派生节点无独立时间，无法循环” | 不设 loop；toast 同上 |

- `selectNode` 与 `repeatSelection` 必须共用 `canLoop`，不能只在点击路径检查；`repeatSelection` 当前未检查 hasTime，包 A 必须修。
- 选择总线仍只允许单选（0+1 口径）；`SummaryAttachment` 不进 `SelectionState`。
- 循环范围必须精确等于节点 own 范围；不允许 L4 循环扩到父 word，不允许 summary 用作用域范围“假装循环”。

### 2.5 包 A 验收

- C2-01：树 API 无 `level=summary`；`summaries[]` 作用域合法；L4 同时出现两轴。
- C2-02：summary 点击不 seek/不循环；L4/R 不设 loop；无时间节点/R 不设 loop。
- D2-01/02/03/05：summary 不在结构表/投影；八层 rank 正确；时间来源合法；摘要作用域完整。

---

## 3. 包 B：缩放与字号

### 3.1 统一 `zoomAt`

```ts
const MIN_ZOOM = 0.18;
const MAX_ZOOM = 4;

function normalizeWheelDelta(event: WheelEvent, viewportHeight: number): number {
  if (event.deltaMode === 1) return event.deltaY * 16;       // lines
  if (event.deltaMode === 2) return event.deltaY * viewportHeight; // pages
  return event.deltaY;                                        // pixels
}

function zoomFactor(deltaY: number): number {
  // 每帧最多 ±18%，避免一次滚轮跳变
  return clamp(Math.exp(-deltaY * 0.0015), 0.85, 1.18);
}

function zoomAt(screenX: number, screenY: number, factor: number): void {
  // 1. 屏幕点 → 世界点
  // 2. zoom = clamp(zoom * factor, MIN_ZOOM, MAX_ZOOM)
  // 3. 反向求 cx/cy，使世界点在屏幕上保持不动（±2px）
}
```

契约：

- 所有缩放入口（滚轮、触控板、按钮、快捷键、`fit*`、双击）都走同一个 `zoomAt`/`clamp`；删除硬编码 `8` 等私有常量，所有入口引用 `MIN_ZOOM/MAX_ZOOM`。
- 滚轮 deltaMode 必须归一化；一次滚轮事件只产生一个缩放因子；同一帧内多次事件合并为一次提交（rAF），不允许每个事件 `setState`。
- 指针下的世界点缩放前后屏幕位置误差 ≤2px（C2-03 用 `getBoundingClientRect` 断言）。
- 画布内滚轮阻止页面滚动；画布外滚轮不劫持页面；`Ctrl/Cmd+滚轮` 不劫持浏览器缩放（保留可访问性）；触控板 pinch 用 pointer/touch 手势处理，不依赖 `ctrl+wheel`。
- `MIN_ZOOM=0.18`、`MAX_ZOOM=4` 为唯一真值；`fitViewport` 也不得超过 `MAX_ZOOM`。
- 缩放不改变选择、不改变 focus、不触发树/转写请求；只改 `viewport.zoom/cx/cy`。

### 3.2 LOD 行为

| 行为 | 现状 | 2.0 契约 |
| --- | --- | --- |
| `applyZoomLevel` | 设置 `focusNodeId` 到 selection/focus/current，并重设 `cx/cy` | 只设置 `zoomLevel`；不改 focus、不改 viewport、不重居中 |
| 打开结构镜头 | `L0` 时强制 `L1`；无 focus 时设 focus | 保持当前 LOD/focus/viewport；`L0` 就显示 L0；不强行设 focus |
| 焦点路径 | 已有实现 | 保留“只展开焦点路径”不变量；LOD 切换不批量展开兄弟 |
| ghost | 无 | 离开可见层的节点 120ms 淡出 ghost，进入的淡入；世界坐标不变；`prefers-reduced-motion` 下瞬时 |
| 当前句 | 画布 follow 重设 `cx/cy` | 保留画布 follow；歌词流 follow 独立，不共享 scrollTop |

- LOD 切换后若当前锚点不在视口内，显示“定位当前句/选择”按钮，不自动拉回。
- `fitMaterial`（`0`）仍适配 rank≤2 的基础总览；新增“适配当前选择”按钮：只 fit 选中节点 + 直接子节点（≤8 个），最大 200%。

### 3.3 停靠点与快捷键

| 操作 | 行为 |
| --- | --- |
| `100%` | `zoom=1`；以当前句/选择/focus 为中心（若可见则不动） |
| `适配选择` | fit 选中节点 + 直接子节点；`zoom` 不超过 2.0 |
| `150%` / `200%` | 以当前选择/当前句为中心，`zoom=1.5/2.0`；超过 `MAX_ZOOM` 时取 4 |
| `Ctrl+0` | 重置 `zoom=1` 并居中当前句/选择；不改 LOD |
| 双击节点 | 选中 + 聚焦到该节点主 LOD + fit 自身/子节点（保留 0+1 双击语义） |
| `0` | fit 素材基础总览（rank≤2） |

- 缩放读数显示整数百分比；键盘 `Ctrl+0` 在输入框内不劫持。
- 停靠点按钮是命令，不是模式；连续缩放不吸附到停靠点。

### 3.4 字号角色表

字幕档位保持不变（已有 3 档，用户设置继续生效）：

| 角色 | 桌面 | 移动 |
| --- | --- | --- |
| 舞台字幕档 0 | 24px | 18px |
| 舞台字幕档 1 | 26px | 20px |
| 舞台字幕档 2 | 28px | 22px |
| 歌词流句子（主文本） | 24px（档 1/2 为 26/28px） | 18px（档 1/2 为 20/22px） |
| 歌词流译文 | 0.82em | 0.82em |

画布/结构镜头字号收口为角色表（CSS 变量，禁止组件内散落 px）：

| 角色 | CSS 变量 | 桌面 | 移动 |
| --- | --- | --- | --- |
| 画布 meta（head/LOD/时间） | `--wb-fs-meta` | 11px | 12px |
| 节点标题-大（material/chapter） | `--wb-fs-node-lg` | 13px | 14px |
| 节点标题（paragraph/sentence） | `--wb-fs-node` | 12px | 13px |
| 节点标题-小（chunk/word/L4） | `--wb-fs-node-sm` | 11px | 12px |
| 检查器正文 | `--wb-fs-body` | 13px | 13px |
| 徽标/角标 | `--wb-fs-badge` | 10px | 10px |

- 画布内正文不得小于 11px（移动 12px）；删除 7px/8px/10.5px 等散落字号；徽标最小 10px。
- `workbench.css` 中 `.wb-canvas` 范围内的 `font-size` 只允许引用上述变量；新增静态检查脚本 `scripts/check_wb_typography.py` 扫描并失败于硬编码 px。
- 字幕正文行宽上限 `42ch`：桌面字幕盒/歌词流容器宽 `min(calc(42ch + 56px), calc(100% - 48px))`，正文 `max-width: 42ch`；移动沿用左右 12px 单列，不横向溢出。不再使用 `980px` 固定盒宽。
- 说话人颜色/标签、选中/当前/循环形状继续双通道，不靠字号区分。

### 3.5 包 B 验收

- C2-03：滚轮 deltaMode/锚点/clamp/rAF。
- C2-04：L0→L4→L2 焦点/viewport 不变；ghost；无批量展开。
- C2-05：停靠点/`Ctrl+0`/fit 选择；读数与 clamp。
- 单测：`web/src/features/workbench/zoom.test.ts`、`layout.test.ts`；静态检查 `scripts/check_wb_typography.py`。
- 构建：`cd web && npm run build`。

---

## 4. 包 C：歌词流与结构镜头

### 4.1 FlowLayer

**数据与布局**

- 输入：当前版本的 `sentences[]`（按 `ordinal/startMs` 排序）、每句 `tokens[]`、可选 `translationZh`、`currentSentenceUid`、`playheadMs`、`follow`、`selection`。
- 每句一个块；块高 = max(36px, 文本行高 × 行数 + 可选译文)；主文本最多 2 行，译文最多 2 行；超出省略但可聚焦读全。
- 时间→位置：`top_i = readingLine + (start_i - playheadMs) * PX_PER_MS`，`PX_PER_MS = 0.06`（默认 60px/s，可按字幕档位微调但不超过 0.08）。
- 阅读线：容器高度的 **60%**（允许 58–62%），当前句块中心与阅读线误差 ≤2% 容器高度。
- 当前句块始终在阅读线；上一句在上方、下一句在下方可见；句子之间允许自然空白，不伪造时间。

**滚动与跟随**

- 使用滚动容器 + spacer（总高 = 素材时长(ms) × `PX_PER_MS` + 上下留白），句子块绝对定位；`scrollTop` 跟随播放头。
- 播放中 `follow=true`：每帧用 rAF 更新 `scrollTop = playheadMs * PX_PER_MS - readingLine`；不通过 React `setState` 每帧重渲染。
- 手动滚轮/触摸/拖动滚动条：立即 `follow=false`，停止自动拉回；播放继续；出现“恢复跟随”按钮。
- 点击“恢复跟随”或按 `F`：`follow=true`，平滑滚回当前句（≤200ms；`prefers-reduced-motion` 瞬时）。
- `scroll-snap-type: y proximity`；吸附点=句子起点；`scroll-padding-top` 对齐阅读线；follow 时不强制吸附，手动滚动停止 160ms 后吸附到最近句。
- 虚拟化：只渲染可视窗口 ±1.5 屏 + 当前句/选择句；最多 80 个句子块；滚动时复用节点；不得一次渲染整篇 1000+ 句。
- 空白/加载/错误：无句子时显示“暂无转写”，不显示假句子；加载中骨架；请求失败显示重试，不静默清空。

**点击与选择**

| 操作 | 行为 |
| --- | --- |
| 单击句子空白 | 选中该句；seek 到 `startMs`；清除 loop；播放状态不变（播放中继续播） |
| 单击 token | 选中该词；seek 到词起点；设置 loop=词范围；播放（与 0+1 单击词一致） |
| 双击句子 | 选中该句；设置 loop=句范围；seek 起点并播放 |
| `Shift+单击` | 只选中，不 seek、不 loop |
| 点击译文 | 等同点击句子空白；译文不单独选择 |
| 滚动后误触 | 指针移动 >6px 视为滚动，不触发点击 |
| 空白处 | 不清除播放；清除选择（与 0+1 一致） |

- 点击句子行不改变 `follow`；手动滚动才关闭 follow。
- 当前句高亮 + 当前 token 高亮与舞台字幕/画布同一数据源；延迟 ≤50ms。
- 句子块包含说话人标签/颜色/时间小字；时间只作次级信息，不作主标题。

**暂停局部浮出（LocalStructure）**

- 暂停时：`playheadMs` 停止，歌词流 `scrollTop` 冻结（不再跟随）。
- 当前句块向上/向下展开 **语块层**（chunk），当前语块再展开 **词层**（word）；上一句/下一句只显示一行语块摘要，不展开整棵树。
- 局部结构最大占歌词流容器 40%；超出内部滚动；不改变覆盖层模式（hidden 仍是 hidden），不整页切画布。
- 点击 chunk/word：按包 A 的 own 时间规则选中/seek/循环；word 循环精确到词。
- 恢复播放：局部结构 180ms 收起，当前句回到单行高亮；`prefers-reduced-motion` 瞬时。
- 暂停时仍可用 `Tab` 打开结构镜头；镜头与局部结构共享选择，不共享滚动位置。

### 4.2 StructureLens

- 独立面板：桌面左侧侧栏（沿用 `wb-overlay-shell` 位置）或移动底部 sheet；不是歌词流的一部分。
- 三态沿用 0+1：`hidden / peek / pinned`；`Tab` hidden↔peek，`Esc`→hidden，`P` peek↔pinned。
- 打开镜头**不改变** LOD、focus、viewport；不强制 `L0→L1`；不重居中。
- pinned：可拖拽分隔条调整宽度；`splitPct` 持久化（§5.5）；最小画布 320px、最小舞台 280px；低于阈值退回 peek。
- 镜头内滚轮=画布缩放；歌词流内滚轮=歌词滚动；两者不共享 wheel 监听，互不抢。
- 镜头内点击节点：按包 A 选择/seek/loop；镜头内双击=聚焦到主 LOD + fit；镜头内 `0`=fit 素材。
- 镜头关闭后播放位置、选择、follow 不变；焦点回舞台播放按钮。
- 镜头加载失败：显示错误 + 重试；歌词流/播放不受影响。

### 4.3 滚轮/手势所有权

| 区域 | 滚轮/双指 | 结果 |
| --- | --- | --- |
| 歌词流 | 垂直滚动 | 滚动歌词；`follow=false`；播放继续 |
| 歌词流 | 横向滚动 | 忽略（不横向溢出） |
| 结构镜头画布 | 垂直滚动 | 缩放画布（`zoomAt`）；不滚动页面 |
| 结构镜头画布 | 双指 pinch | 缩放画布；锚点=手势中心 |
| 页面其他区域 | 滚动 | 正常页面滚动；不触发画布缩放 |
| 字幕盒 | 滚轮 | 不缩放；不劫持（点击穿透由现有样式决定） |

- 全局只允许一个 wheel 监听绑定在画布元素上；歌词流用原生滚动容器；不得在 `window` 上挂第二个缩放监听。
- 移动端：歌词流原生触摸滚动；结构镜头 sheet 内画布 pinch；两者不同时响应同一手势。

### 4.4 键盘与焦点

| 键 | 动作 | 作用域 |
| --- | --- | --- |
| `Tab` | 歌词流 ↔ 结构镜头 peek；再 Tab 收起 | 全局（非输入框） |
| `Esc` | 镜头/局部结构→hidden；播放继续 | 全局 |
| `P` | 镜头 peek↔pinned | 全局 |
| `F` | 跟随开/关（建议值，待确认 Q3） | 全局 |
| `Shift+F` | 聚焦选中对象（旧 F 行为） | 镜头/全局 |
| `Space` | 播放/暂停 | 全局 |
| `←/→` | 后退/前进 5s；镜头内焦点为父/子导航 | 按焦点 |
| `Shift+←/→` | 后退/前进 1s | 全局 |
| `↑/↓` | 镜头内上一/下一兄弟；歌词流焦点上一/下一句 | 按焦点 |
| `T` | 中文译文开/关（记忆） | 全局 |
| `R` | 循环当前选择/退出循环 | 全局 |
| `0` | fit 素材（镜头） | 镜头 |
| `Ctrl+0` | 画布 100% | 镜头 |
| `?` | 快捷键帮助 | 全局 |

- `F` 与 `Shift+F` 的最终分配以用户确认 Q3 为准；确认前实现 `F=follow`、`Shift+F=focus`，并在帮助里写清。
- 输入框/笔记编辑器内不劫持 Tab/Space/T/F；Esc 退出编辑后再生效。
- 焦点进入歌词流：当前句 `aria-current="true"`；上下键移动句子焦点但不 seek，Enter 才 seek；点击/Enter 后焦点留在该句。
- 焦点进入镜头：沿用画布 tree/treeitem 镜像；当前句 live region 每秒最多 1 次。

### 4.5 包 C 验收

- C2-06：歌词流跟随/阅读线/点击 seek/手动滚动暂停跟随/恢复。
- C2-07：暂停冻结 + 当前句上下局部浮出 chunk/word；不整页切；恢复收起。
- C2-08：Tab/Esc/P；镜头与歌词流滚轮互不抢；pinned 宽度持久化。
- 单测：`flow.test.ts`（时间→y、虚拟化窗口、滚动所有权）、`local-structure.test.ts`（暂停展开/恢复）。
- Playwright：桌面 + 移动各一轮；无横向溢出。

---

## 5. 包 D：语言层与 UI 清理

### 5.1 英文 surface（verbatim 唯一主文本）

- 主文本必须是**口语原样**：保留缩写、大小写、标点、重复、口头语；`I'm` 不得显示成 `I am`，`don't` 不得显示成 `do not`，`gonna` 不得显示成 `going to`。
- Workbench 的 `structure_segments.text_surface` 以 `public.utterances.text`/`word_occurrences.surface` 为源（现状已 verbatim，见 §0.4 补充）；2.0 加种子断言锁死，不允许回退到 `expand_text`。
- 共享 `segment_units`（Listening/Subtitles/Reading）当前句子/语块 `text` 由 `db/seed_listening.py:657` 的 `expand_text` 生成；包 D 的目标是**新内容版本**改为 verbatim 主文本，展开形式只作为显式辅助字段/以后功能，不再自动替换主文本。
- 不原地重写已发布 v2/草稿/演示版本；新版本通过 ChangeSet/ContentVersion 生成，验收后移动 PublishedPointer，旧版本保留用于回滚。
- 词文本必须由句子字符区间切片得到，保留大小写/标点；不得用 `clean_word` 的小写裸词作为显示主文本（可用于检索/归一化字段）。
- Workbench 的句/语块/词必须是 verbatim；共享读模型若本轮不改（Q9 选 B），Listening 的旧表面不用于 Workbench 验收，但不得把旧表面反向同步进 Workbench。

### 5.2 中文默认隐藏，`T` 切换并记忆

- 中文翻译是**句级**可选字段 `translationZh`；不做词级/字符级对齐，不伪造逐词译文。
- 默认 `showTranslation=false`；`T` 切换；状态写入 viewer state，刷新恢复；每用户/素材/镜头独立。
- 舞台字幕/歌词流/局部结构显示译文时：主文本在上，译文在下，字号 0.82em、低对比度、最多 2 行；不覆盖说话人标签/时间。
- 没有译文时：不显示空行、不显示“暂无翻译”占位（检查器可显示“未提供译文”）；`T` 仍可切换但无内容。
- 翻译来源：Workbench 从 `structure_segments.metadata.translation_zh` 或 `content_versions.payload.translations[sentenceUid]` 读取；Listening 继续用 `sentence_metadata.translation_zh`；两边不得互相伪造。
- 完整版 208 句译文来自剪映 AI 中英双语字幕（自动识别 + 机翻）的 657 条 cue：按 v1 句边界用动态规划就近分组（`choose_boundaries`），每句的 `source_cues` 记录合并了几条 cue；句译文是该组中文 cue 按顺序拼接（去掉 cue 间空白，只有两侧都是 ASCII 字母/数字时才补一个空格），不增删标点、不改写原译。208 句的 `source_cues` 总和必须为 657。中文为机翻，`verification=unverified`。
- 中文不参与英文 surface 的字符区间/词时间；切换译文不改变选择/播放/循环。

### 5.3 标题与摘要徽标

- 素材标题在顶栏 `h1`；章/段标题用节点 `label`，不以时间作主标题。
- 摘要附件显示徽标：`摘要` + `派生` + 作用域（素材/章/段）；点击打开检查器摘要区，不选中、不循环。
- 摘要正文按段落渲染，支持纯文本/Markdown-lite；不显示伪造时间；可显示作用域时间小字（如 `0:00–1:39`），仅作次级信息。
- 摘要缺失时：不显示“摘要”徽标；不生成占位摘要。

### 5.4 `dev=1` 收纳调试控件

- 所有调试/诊断控件（原始 payload、节点 uid 复制、viewer state dump、事件日志、性能读数、内部开关）默认不渲染；只有 URL `?dev=1` 时出现，收纳在 `<details>`/“开发”面板中，默认折叠。
- 生产默认页面不得出现“调试/Dev/Raw/JSON”入口；不得用 localStorage 持久化 dev 模式。
- 现有面向用户的帮助/快捷键入口不属于调试控件，保留。
- `?classic=1` 是回退开关，不是调试面板；不与 `dev=1` 混用。

### 5.5 侧栏 pin 与 widths 持久化

- `P`：镜头 peek↔pinned；pinned 时显示分隔条；`splitPct` 为画布宽度百分比，clamp 30–70（桌面）；默认 45。
- `splitPct` 从本地 state 移入 `ViewState.layout.splitPct`，随 viewer state 2.4s 防抖保存；刷新恢复；无记录用 45。
- 分隔条支持指针拖拽与键盘（←/→ 调整 2%，Home/End 到 30/70）；双击重置 45；`aria-valuenow` 同步。
- 移动端 sheet 高度（45/72dvh）不写入 `splitPct`；沿用现有 sheet 行为；刷新恢复 pinned 时用 72dvh。
- 最小画布 320px、最小舞台 280px；低于阈值自动退回 peek，并保留最后有效 `splitPct`。
- 侧栏宽度只影响结构镜头，不影响歌词流行宽/字幕盒宽度。

### 5.6 顶栏状态一致

- 顶栏显示：素材标题、segment label、demo/draft/正式徽标、演示结构徽标、烧录字幕说明、当前字幕模式、翻译开关、跟随状态、镜头状态。
- 所有状态来自同一 store；不得出现“顶栏说 App 字幕关闭、舞台却显示 App 字幕”这类双重真相。
- 烧录字幕说明改为动态：`app` → “画面已烧录中英字幕 · App 字幕已开启（遮罩）”；`original` → “正在显示原字幕”；`off` → “App 字幕已关闭 · 原字幕已遮罩”。
- 按钮用 `aria-pressed`/`data-state` 表达开/关/pinned；不用仅靠颜色。
- 顶栏不重复放置画布内已有的 LOD/缩放控件；状态 chip 可点击但不改变播放头。

### 5.7 包 D 验收

- C2-09：verbatim 主文本、T 译文、摘要徽标、dev=1、顶栏状态。
- C2-12（与 E 共用）：侧栏宽度/字幕模式/翻译/偏移刷新恢复。- D2-04：verbatim surface 断言；D2-06：viewer state round-trip。
- 单测：`language.test.ts`（T/译文缺失/持久化）、`seed-verbatim.test`（pytest）。
- 静态检查：`rg`/脚本确认 Workbench 路径不调用 `expand_text`；`segment_units` 新版本断言 `text` 为 verbatim。

---

## 6. 包 E：同步、音频轨与烧录字幕

### 6.1 单一主时钟

```ts
export class PlaybackController {
  attach(element: HTMLMediaElement | null): void; // video 或 audio
  // 其余 API 不变：play/pause/seek/setRate/setLoop/setFollow/getSnapshot
}
```

- Workbench 只允许一个活动 `HTMLMediaElement` 作为主时钟；视频/音频二选一，另一个暂停并静音（或卸载 `src`）。
- `attach` 接受 `HTMLMediaElement`；`<video>` 与 `<audio>` 共用同一套事件/循环/快照逻辑；不再只接受 `HTMLVideoElement`。
- 工作台不引入 `useMediaPlayer`；`grep useMediaPlayer web/src/features/workbench` 必须为空。
- 主时钟是唯一 playhead 真相；字幕、歌词流、波形、画布、局部结构都订阅同一 snapshot；不得各自维护 `currentTime`。
- 切换 video/audio：记录当前内容时间 → 暂停旧元素 → 新元素 seek 到同一位置 → 恢复播放状态；切换后 100ms 内 snapshot 对齐。
- 播放/暂停/seek/rate/loop 只有一个入口；事件 `play/pause/seek/rate/loop` 只从控制器发出。
- 单测：`playback.test.ts` 用 mock `HTMLMediaElement` 验证 attach video/audio、seek、loop、事件去重。

### 6.2 音频轨与真实波形

- `AudioTrack` 是舞台下方的波形条；只在素材有 `media.audio` 时显示；无音频则隐藏，不画假波形。
- 真实峰值：客户端 `AudioContext.decodeAudioData` 解码 `media.audio`，计算 800 个 bucket 的 max-abs 峰值；缓存 IndexedDB（key=`url + revision`），二次打开不重复解码。
- 解码失败/跨域/超时（>8s）：显示“波形不可用”+ 时间刻度/句边界；不伪造随机峰值；播放不受影响。
- 波形上叠加句/语块 span：句边界来自 `sentences[].startMs/endMs`，语块边界来自 `chunk` 节点；当前 span 高亮；点击 span seek 到起点。
- 波形与歌词流/字幕共用主时钟；播放时波形播放头 ≤50ms 偏差；不另起 audio 播放。
- 音频源切换：`mediaSource: "video" | "audio"` 写入 ViewState；有音频时显示“音频/视频”切换；切音频后视频隐藏但歌词流/波形继续；切回视频 seek 对齐。
- 波形不写入 Git；峰值缓存属于浏览器本地数据；服务端端点不做（Q6）。

### 6.3 当前区间、gap 与词时间

```ts
function activeSentence(t: number): Sentence | null {
  // 1. 取 start <= t < end 的最后一个句子
  // 2. 若没有，且上一句 end <= t 且 t - end <= 120ms：返回上一句（尾显）
  // 3. 若 t < 第一句 start：返回第一句（待开始，不亮词）
  // 4. 否则 null（gap > 120ms：字幕区显示“…”占位，不显示错句）
}
```

- 句/词都用半开区间 `start <= t < end`；恰好 `t == end` 归下一句/不亮词。
- gap 尾显最多 **120ms**；超过后不保留上一句正文，显示低对比度“…”占位，保持字幕区高度，避免跳动。
- 开始前显示第一句但标“待开始”，不高亮任何词；不把第一句当“正在说”。
- 循环边界：`t >= end - 40ms` 回 `start`；循环范围只允许 own 时间；循环中 seek 不叠加第二个 range。
- 词时间：真实 token `startMs/endMs` 优先；只有缺失/非法时才按字符比例插值（现有 `timing.ts` 行为保留）。
- API 必须返回 `timingSource`（`asr/forced_alignment/seed_interpolated/inherited/unknown`）与 `interpolated`；v2 的 224 个 seed 内插值词标记 `seed_interpolated/interpolated=true`。
- UI 对 `interpolated=true` 的词加虚线/低透明度标记，`title="按句内比例估算"`；不把估算词显示成精确对齐；循环仍可用，但检查器提示“估算时间”。
- 不伪造转写/对齐：缺失就标 unknown/估算，不静默补成“精确”。

### 6.4 offset / drift 校准

- `timingCalibration = { offsetMs: number, scale: number }`，默认 `{0, 1}`；按 viewer+material+lens 持久化。
- `offsetMs` 范围 -500…+500；正数表示字幕/结构整体提前 `offsetMs`；单点滑杆即可调。
- 两点 drift 校准（可选实现，接口先锁）：在媒体时间 `m1/m2` 分别对齐内容时间 `c1/c2`，解 `c = m * scale + offset`；`scale` clamp 0.98–1.02，超出拒绝并提示；两次锚点间隔 ≥30s。
- 所有派生视图（字幕、歌词流、波形播放头、局部结构、画布当前句）用 `toContentTime(mediaTime)`；seek/loop 用 `toMediaTime(contentTime)`；媒体元素本身不改 `currentTime` 语义。
- 校准只影响显示/定位，不写 canonical `structure_segments` 时间，不重写转写。
- UI 放在字幕设置/开发面板（非 `dev=1` 也可用，因为是学习辅助）；显示当前偏移；一键重置。
- 单测：`calibration.test.ts` 验证双向换算、clamp、loop 边界、持久化。

### 6.5 烧录字幕：App 默认开 + 遮罩 + 原字幕开关

- `captionsBurnedIn=true` 时，**App 字幕默认开**；删除现有“烧录时 `setSubtitleOn(false)`”的 effect。
- 视频上覆盖遮罩：默认覆盖底部 `topPct=78`、`heightPct=22` 的区域（相对视频高度）；`background: rgba(0,0,0,0.72)` + 轻微 blur；不遮挡播放控件/字幕盒。
- 遮罩参数来自 `material.media.burnedInMask`；缺失用默认 78/22；非法（top<0、height<=0、top+height>100）回落默认并记录 warning。
- `subtitleMode`：
  - `app`（默认）：App 字幕可见，遮罩开（若有烧录）；原字幕被压暗。
  - `original`：遮罩关，App 字幕隐藏，原字幕可见；仅 `captionsBurnedIn=true` 可用。
  - `off`：App 字幕隐藏，遮罩开（若有烧录）；画面干净。
- 「原字幕」按钮只在 `captionsBurnedIn=true` 显示；点击在 `app ↔ original` 切换；关闭 App 字幕（`off`）后再点「原字幕」→ `original`。
- 位置 `captionPlacement`：`overlay`（默认）或 `below`；提供“字幕挡脸？移到视频下方”按钮；切换后视频区域缩小、字幕在视频下方，不覆盖人脸；刷新恢复。
- 自动挡脸检测/OCR/人脸跟踪**不做**（2C）；本轮只提供手动位置 + 每素材默认 `caption_placement` 元数据。
- 烧录区遮罩不影响歌词流；歌词流仍在舞台内独立滚动；字幕盒宽度不变。
- Listening 的烧录默认关闭逻辑本轮不改（Q4）；不得把 Workbench 的 `subtitleMode` 强加到 Listening。

### 6.6 包 E 验收

- C2-10：单主时钟、video/audio 切换、半开区间、120ms 尾显、插值标记、波形真实峰值、offset。
- C2-11：烧录默认 App + 遮罩 + 原字幕 + 下置 + 持久化。
- C2-12：移动端/刷新/无溢出/无 console error（与 D 共用）。
- 单测：`playback.test.ts`、`timing.test.ts`、`calibration.test.ts`、`waveform.test.ts`（解码失败回退）。
- pytest：`tests/test_transcript_timing.py`、`tests/test_workbench_api.py`（timingSource/interpolated/校准字段）。
- 人工：真机听音对拍、烧录素材遮罩位置、视频/音频切换 10 次无漂移。

---

## 7. 数据模型与迁移 0020

### 7.1 表与字段

| 表 | 2.0 变更 | 关键字段 | 说明 |
| --- | --- | --- | --- |
| `core.structure_segments` | **收紧 CHECK + 增列** | `level` 八层；`timing_source text NULL` | 迁移前 guard：存在 `level='summary'` 行则中止；`timing_source` 允许 `null/own/asr/forced_alignment/seed_interpolated/inherited/unknown` |
| `core.viewer_states` | **增列** | `layout jsonb NOT NULL DEFAULT '{}'`；`subtitle_mode text NOT NULL DEFAULT 'app'`；`show_translation boolean NOT NULL DEFAULT false`；`caption_placement text NOT NULL DEFAULT 'overlay'`；`timing_calibration jsonb NOT NULL DEFAULT '{"offsetMs":0,"scale":1}'`；`media_source text NOT NULL DEFAULT 'video'` | 全部 additive；旧行用默认；不删旧列 |
| `core.content_versions.payload` | **schema 扩展（不建表）** | `schema_version`、`summaries[]`、`translations{}`、`media.burnedInMask`、`media.captionPlacementDefault` | 摘要附件/译文/遮罩参数；旧 payload 缺字段时读默认 |
| `public.segment_units` | **新内容版本，不改表结构** | `text`=verbatim；展开形式不自动覆盖主文本 | 包 D；旧版本保留；不原地 UPDATE 已发布内容 |
| `core.masks` / `core.attempts` | 不建 | — | 2C/第三刀 |

迁移 0020（draft，用户确认后实现）：

```python
# 1) guard：summary 行必须为 0
#    SELECT count(*) FROM core.structure_segments WHERE level='summary'
#    若 >0：raise，迁移中止，人工确认数据来源
# 2) 收紧 level CHECK 为八层
#    ALTER TABLE core.structure_segments DROP CONSTRAINT structure_segments_level_check;
#    ALTER TABLE core.structure_segments ADD CONSTRAINT structure_segments_level_check
#      CHECK (level IN ('material','chapter','paragraph','sentence','chunk','word','morpheme','letter_cluster'));
# 3) 增列 timing_source（nullable，CHECK 枚举）
# 4) core.viewer_states 增列（全部 DEFAULT，NOT NULL 除 timing_source）
# 5) downgrade：删除新增列；恢复含 summary 的 CHECK（仅当 summary 行仍为 0）
```

硬规则：

- 迁移必须在一个事务内；guard 失败不得留下半迁移状态。
- 不删除任何旧列/旧行；`viewer_states` 旧字段继续保留，新字段默认。
- `structure_segments` 的 `level='summary'` 行若存在，先报告并人工决定（不静默 DELETE）。
- 不提交媒体；波形缓存不进 DB/Git。

### 7.2 内容版本与种子

- 不改已发布的 v2/草稿/演示版本；为 2.0 生成**新结构版本**，写入：
  - `timing_source`（真实/插值/继承）；
  - `payload.summaries[]`（material 摘要；章/段按现有数据，不新生成）；
  - `payload.translations{}`（仅有真实译文时；没有则空）；
  - `payload.media.burnedInMask` / `captionPlacementDefault`（按素材配置）。
- 种子报告必须列出：版本号、节点数、summary 作用域、L4 两轴数量、插值词数量（v2 已知 224）、verbatim 断言结果。
- `PublishedPointer` 在验收通过后移动；旧版本保留；回滚=移动指针，不做原地修改。
- 三棵线上树（v2 5908、草稿 5835、演示 1012）是否都重发新版本，见 Q10；默认只重发 2.0 演示/验收所需版本，不静默改其他树。

### 7.3 回填与兼容

| 情况 | 处理 |
| --- | --- |
| 旧 `viewer_states` 无新字段 | API 读默认；PUT 时写全量；不因缺字段报错 |
| 旧 `structure_segments.timing_source=NULL` | API 返回 `unknown`；UI 不标记“精确”；不推断插值 |
| `payload.summaries` 缺失 | 不显示摘要徽标；`summaries=[]` |
| `payload.translations` 缺失 | `translationZh=null`；不伪造 |
| `media.burnedInMask` 缺失/非法 | 默认 78/22；warning；不阻塞播放 |
| 旧内容版本无 `timingSource` | 客户端按 unknown；新版本才显示插值标记 |
| API 旧客户端 | 新字段 additive；旧客户端忽略；不破坏 0+1 响应 |

### 7.4 数据不变量 D2

| ID | 断言 | 测试方式 |
| --- | --- | --- |
| D2-01 | summary 不在结构表/投影/选择器：`structure_segments` 无 `level='summary'`；`projectWorld` 输出无 summary；`LEVEL_RANK` 无 summary 键 | pytest SQL count；vitest `layout.test.ts` |
| D2-02 | 结构八层完整且 rank 正确：API `level` ∈ 八层；morpheme/letter_cluster rank=6 且父=word；无孤儿 | pytest tree 遍历；vitest rank 断言 |
| D2-03 | 时间来源合法：own 节点 `end>start`；inherited L4 有父 word 时间；`canLoop(inherited/none)=false`；`interpolated` 与种子报告一致 | pytest + vitest |
| D2-04 | verbatim surface：句/语块/词 `text` 保留缩写/大小写/标点；词字符区间可重建句文本；不出现 `expand_text` 结果作主文本 | pytest `test_seed_verbatim.py`；固定样例 `I'm/don't/gonna` |
| D2-05 | 摘要作用域完整：每个 `summaries[].scopeUid` 存在且级别匹配；无重复 scope；`body` 非空；无时间字段 | pytest API/种子 |
| D2-06 | viewer state round-trip：`layout/subtitleMode/showTranslation/captionPlacement/timingCalibration/mediaSource` PUT→GET 一致；旧行默认；非法 422；按 viewer+lens 隔离 | pytest `tests/test_workbench_api.py` |
| D2-07 | 单一主时钟：Workbench 同时最多一个活动媒体元素、一个非静音；snapshot 与 `currentTime` 差 ≤50ms；播放中按 160ms 连续采样 ≥20 次，`data-status="active"` 时舞台字幕当前句 `data-start/end-ms` 与当前词 `data-start/end-ms` 必须包含活动媒体 `currentTime`，误差 ≤50ms；字幕与歌词流当前句 UID、当前词 UID 一致；`tail`（120ms 尾显）/`upcoming`/`gap` 是独立状态，不计入 active 高亮契约；无第二个 `PlaybackController`/`useMediaPlayer`。采样明细写入 `d2-07-sampling.json` | 单测 + Playwright DOM 采样断言 + 静态 grep |
| D2-08 | 烧录默认：`captionsBurnedIn=true` → `subtitleMode` 默认 `app`；mask 参数 0–100 且 top+height≤100；`original` 仅在烧录时可用；placement 持久化 | pytest API + Playwright |

- D2-01–D2-08 全绿才算 2.0 数据层通过；任何一条红不得进入部署。
- D2-04 的固定样例必须来自真实种子，不得手写假句；若种子没有 `gonna`，只断言实际存在的缩写（如 `I'm/don't`）。

---

## 8. API 契约

### 8.1 端点

| 端点 | 方法 | 请求 | 响应 | 说明 |
| --- | --- | --- | --- | --- |
| `/api/workbench/materials/{id}/tree` | GET | `depth<=6`, `versionId/content_version`, `viewerId` | `material`, `nodes[]`, `summaries[]`, `speakers[]`, `content_version`, `stale` | `nodes[].level` 八层；无 summary 节点；`summaries` 为附件 |
| `/api/workbench/materials/{id}/transcript` | GET | `content_version`, `from_ms`, `to_ms`, `selection_token`, `includeTranslation` | `tokens[]`, `sentences[]`, `speakers[]`, `content_version`, `stale` | token 增 `timingSource/interpolated`；sentence 增 `translationZh` |
| `/api/workbench/materials/{id}/outline` | GET | `content_version`, `selection_token`, `depth<=4` | `nodes[]`, `summaries[]`, `content_version`, `stale` | 首屏大纲；summary 只读附件 |
| `/api/workbench/materials/{id}/children` | GET | `parent_uid`, `content_version`, `selection_token` | `nodes[]`, `content_version`, `stale` | 不返回 summary 节点 |
| `/api/workbench/materials/{id}/l4` | GET | `word_uid`/`range`, `axis=morpheme/letter_cluster/both`, `content_version` | `occurrences[]`（`axis`, `definition_ref`, `timingSource=inherited`） | 两轴并列；不返回单词列表 |
| `/api/workbench/materials/{id}/viewer-state` | GET/PUT | `viewer_id`, `lens` | `state`（含新字段）, `content_version`, `updated_at` | 整包；2.4s 防抖 |
| `/api/workbench/materials/{id}/annotations` | GET/POST | `content_version_id`, `targets[]`, `kind`, `body` | `annotation`, `content_version`, `stale` | 2.0 不新增 mask/attempt |
| `/api/workbench/events` | POST | `event_type`, `lens`, `content_version`, `payload` | 202 | 新增字幕/翻译/缩放/偏移事件；不含正文/PII |

> 现有 `tree?depth=`、`children`、`nodes?level=`、`node?uid=` 可映射到上述语义；对外字段以本表为准，不要求改路径。`level=summary` 返回 400。

### 8.2 字段

```ts
interface WorkbenchTreeResponse {
  material: {
    id: string;
    title: string;
    durationMs: number;
    media: {
      video: string;
      audio: string | null;
      poster: string | null;
      captionsBurnedIn: boolean;
      burnedInMask: { topPct: number; heightPct: number };
      captionPlacementDefault: "overlay" | "below";
      revision: string | null;
    };
    segmentLabel: string | null;
    demoStructure: boolean;
    draft: boolean;
    draftNote: string | null;
  };
  nodes: TreeNode[];              // level: StructuralLevel
  summaries: SummaryAttachment[];
  speakers: Speaker[];
  content_version: string;
  stale: boolean;
}

interface TranscriptToken {
  uid: string;
  sentenceUid: string;
  text: string;                  // verbatim，不展开
  startMs: number | null;
  endMs: number | null;
  timingSource: "asr" | "forced_alignment" | "seed_interpolated" | "inherited" | "unknown";
  interpolated: boolean;
  charStart: number | null;
  charEnd: number | null;
}

interface TranscriptSentence {
  uid: string;
  text: string;                  // verbatim
  translationZh: string | null;  // 无译文为 null
  startMs: number | null;
  endMs: number | null;
  speakerId: string | null;
  speakerLabel: string | null;
  colorToken: string | null;
  tokens: TranscriptToken[];
}
```

Viewer state 新增：

```ts
interface ViewerStatePatch {
  layout: { splitPct: number };                        // clamp 30–70
  subtitleMode: "app" | "original" | "off";
  showTranslation: boolean;
  captionPlacement: "overlay" | "below";
  timingCalibration: { offsetMs: number; scale: number };
  mediaSource: "video" | "audio";
}
```

### 8.3 版本与错误规则

1. 所有读请求带 `content_version`/`selection_token`；响应回显实际版本与 `stale`。
2. `level=summary` → 400 `unknown level`；summary 附件无效作用域 → 422 `invalid_summary_scope`。
3. `subtitleMode=original` 但素材非烧录 → 422 `original_subtitles_unavailable`；缺字段用默认 `app`（烧录）/`app`（非烧录）。
4. `layout.splitPct` 越界 → 422 `invalid_layout`；`timingCalibration.offsetMs` 越界或 `scale` 越界 → 422 `invalid_timing_calibration`。
5. `mediaSource=audio` 但无 `media.audio` → 422 `audio_unavailable`。
6. 版本冲突 409、对象不存在 410、旧实现沿用 CUT_0_1 §6.2；不得静默回退到最近对象。
7. 事件写入失败不阻塞播放/选择；本地队列重试；不写正文/PII。

### 8.4 响应示例

```json
{
  "content_version": "uuid",
  "stale": false,
  "material": {
    "title": "Segment 01 · 开场与“好销售员”的特质",
    "media": {
      "video": "/media/demo/seg01/proto_media.mp4",
      "audio": "/media/demo/seg01/seg01_16k_mono.wav",
      "captionsBurnedIn": true,
      "burnedInMask": { "topPct": 78, "heightPct": 22 },
      "captionPlacementDefault": "overlay",
      "revision": "v2"
    }
  },
  "summaries": [
    {
      "scope": "material",
      "scopeUid": "d9987643-59a9-5608-b225-c6f3aedf3378",
      "contentVersionId": "uuid",
      "title": "好销售员的核心特质",
      "body": "Ksenia 访谈 Nick White：commitment、courage、差异化价值……",
      "source": "seed",
      "derived": true
    }
  ],
  "nodes": [
    { "uid": "s1", "level": "sentence", "text": "I'm here with Nick White.", "startMs": 1200, "endMs": 4200 }
  ]
}
```

---

## 9. 交互与状态

### 9.1 ViewState

```ts
export interface ViewState {
  overlayMode: "hidden" | "peek" | "pinned";
  panel: { inspectorOpen: boolean; activeTab: "object" | "notes" | "l4" };
  viewport: { cx: number; cy: number; zoom: number };
  zoomLevel: "L0" | "L1" | "L2" | "L3" | "L4";
  expandedNodeIds: string[];
  focusNodeId: string | null;
  selection: SelectionState | null;
  playheadMs: number;
  follow: boolean;
  layout: { splitPct: number };
  subtitleMode: "app" | "original" | "off";
  showTranslation: boolean;
  captionPlacement: "overlay" | "below";
  timingCalibration: { offsetMs: number; scale: number };
  mediaSource: "video" | "audio";
  updatedAt?: string;
}
```

- 持久化键 `(viewer_id, material_id, lens)` 不变；新增字段同包 PUT；旧记录默认。
- `layout.splitPct` 只在 pinned 生效；移动端不写。
- `showTranslation` 不改变选择/播放；`subtitleMode` 不改变 loop/playhead。
- `timingCalibration` 不写内容版本；只影响派生显示/定位。

### 9.2 状态机

**歌词流**

| 当前 | 事件 | 下一状态 | 副作用 |
| --- | --- | --- | --- |
| playing/follow | 播放头前进 | playing/follow | scrollTop 跟随；当前句高亮 |
| playing/follow | 手动滚轮/触摸 | playing/manual | `follow=false`；播放继续；显示“恢复跟随” |
| playing/manual | 点“恢复跟随”/F | playing/follow | 滚回当前句 |
| playing/follow | 暂停 | paused/frozen | 歌词流冻结；局部结构展开 |
| paused/frozen | 播放 | playing/follow | 局部结构收起；跟随恢复（若之前 follow） |
| paused/frozen | 手动滚动 | paused/manual | 仍冻结；局部结构跟随当前句，不跟滚动 |

**结构镜头**

| 当前 | 事件 | 下一状态 | 副作用 |
| --- | --- | --- | --- |
| hidden | Tab | peek | 打开镜头；保留 LOD/focus/viewport |
| peek | Tab/Esc | hidden | 关闭；播放位置不变；焦点回舞台 |
| peek | P | pinned | 侧栏固定；`splitPct` 生效 |
| pinned | P | peek | 取消固定；保留 splitPct |
| pinned | 拖拽/键盘 | pinned | 更新 splitPct；2.4s 防抖保存 |
| 任意 | 刷新 | 上次状态 | 恢复 overlay/layout/LOD/focus/selection/playhead |

**字幕模式**

| 当前 | 事件 | 下一状态 | 副作用 |
| --- | --- | --- | --- |
| app | 点“原字幕”（烧录） | original | 遮罩关；App 字幕隐藏；原字幕可见 |
| original | 点“原字幕” | app | 遮罩开；App 字幕可见 |
| app | 关闭字幕 | off | App 字幕隐藏；遮罩保持（烧录） |
| off | 打开字幕 | app | App 字幕可见；遮罩开 |
| original | 关闭字幕 | off | 原字幕隐藏；遮罩开 |
| off | 点“原字幕”（烧录） | original | 遮罩关；原字幕可见 |

- 非烧录素材：`original` 不可用；按钮隐藏；状态只能是 app/off。
- `captionPlacement` 独立于 `subtitleMode`：`below` 时视频缩小，字幕在下方；`off` 时无字幕，placement 保留但无效果。

### 9.3 键盘表

见 §4.4；补充：

- `T` 在输入框/笔记编辑器内不劫持；`Ctrl+0` 只在镜头聚焦时生效。
- `?` 打开帮助，列出 F/Shift+F、Tab/Esc/P、T、R、0/Ctrl+0；帮助中注明“F=跟随（待确认）”。
- 所有快捷键在 `prefers-reduced-motion` 下行为不变，只取消动画。

### 9.4 移动端与可访问性

| 项 | 契约 | 验收 |
| --- | --- | --- |
| 触控 | 主控制 ≥44×44px；歌词流句子块可点区域 ≥44px 高；sheet 手柄 ≥44px | C2-12 DOM 测量 |
| 阅读线 | 移动端仍 58–62% 容器高；不被 home indicator 遮挡 | C2-12 截图/测量 |
| 横向溢出 | 390×844 全状态 `scrollWidth <= innerWidth` | C2-12 |
| 歌词流 | `list/listitem`/按钮语义；当前句 `aria-current`；live region 每秒 ≤1 次 | axe/手动 |
| 结构镜头 | `tree/treeitem` 镜像；焦点顺序 舞台→歌词流→镜头→检查器→回舞台 | 键盘走查 |
| 字幕对比度 | 主文本/背景 ≥4.5:1；译文 ≥3:1；遮罩不降低文字对比 | 对比度计算 |
| reduced motion | ghost/局部结构/跟随滚动动画取消，状态瞬时 | 模拟 |
| 色彩 | 说话人颜色 + 标签/图标；当前/选中/循环形状可区分 | 色盲模拟 |
| 译文 | 不覆盖主文本；无译文不占位；`T` 状态可读 | C2-09 |

---

## 10. 验收

### 10.1 C2-01–C2-12（Given/When/Then）

**C2-01 结构八层与摘要附件**
**Given** 打开 2.0 演示素材，树已加载
**When** 检查 tree 响应与 L4 层
**Then**
- `nodes[].level` 只出现八层，**没有** `summary`；
- `summaries[]` 至少一条 material 摘要，`scope/scopeUid/body/source/derived` 完整；
- 摘要不出现在画布节点、LOD 按钮、选择器；
- L4 同时出现 morpheme 与 letter_cluster 各 ≥1，父节点均为 word；
- 无 console/page error。

**C2-02 派生节点不可循环**
**Given** L4 选中一个 morpheme；另有一个 summary 附件
**When** 点击 summary；按 `R`；点击 L4；再按 `R`
**Then**
- 点击 summary 只打开检查器摘要，不产生 selection、不 seek、不设 loop；
- summary 上按 R 不设 loop，toast 说明“无独立时间”；
- 点击 L4 选中并 seek 父 word 起点，但不设 loop；
- L4 上按 R 不设 loop，toast 说明“继承词时间，不单独循环”；
- 整个过程中 `loop` 保持 null 或原值，不出现 0–0 循环。

**C2-03 滚轮缩放**
**Given** 画布 100%，指针停在一个 sentence 节点中心
**When** 连续滚轮向上 10 次（含 deltaMode=0/1/2 各若干），再向下 10 次
**Then**
- 缩放值始终在 `[0.18, 4]`；
- 单帧缩放因子不超过 1.18；
- 指针下节点屏幕位置误差 ≤2px；
- 页面不滚动、不触发浏览器缩放；
- 读数每帧最多更新一次；无 console error。

**C2-04 LOD 不改焦点/不重居中**
**Given** 镜头打开，LOD=L2，focus=sentence A，viewport=(cx,cy,zoom)
**When** 依次点 L0、L4、L2
**Then**
- focus 始终是 sentence A；
- viewport cx/cy/zoom 不变（允许 ±0.5px 舍入）；
- 选择不丢；
- 离开可见层的节点有 ghost 淡出，坐标不重排；
- 不批量展开兄弟子树；无额外 tree/transcript 请求。

**C2-05 停靠点与 fit**
**Given** 画布 100%，选中一个 sentence
**When** 点 150%、200%、适配选择、`Ctrl+0`
**Then**
- zoom 分别为 1.5、2.0、fit 值、1.0；
- fit 值不超过 2.0，选中节点+直接子节点在视口内（边距 ≥24px）；
- 读数与 zoom 一致；`Ctrl+0` 不改 LOD/focus；
- 任何操作不超过 400%。

**C2-06 歌词流跟随与点击**
**Given** 素材播放中，playhead 在第 10 句内
**When** 观察 2s；点击第 14 句；滚轮向上；点“恢复跟随”
**Then**
- 当前句块中心在容器 58–62% 高度；
- 上一句/下一句可见；歌词随播放滚动；
- 点击第 14 句后 seek 到该句 `startMs`，选中该句，loop 清除，播放状态不变；
- 手动滚轮后 `follow=false`，播放继续，歌词不再自动拉回；
- 点恢复后滚回当前句（或点击句），`follow=true`。

**C2-07 暂停局部浮出**
**Given** 播放中，follow=true
**When** 按 Space 暂停
**Then**
- 歌词流停止滚动，当前句仍在阅读线；
- 当前句上下展开 chunk（当前 chunk 再展开 word），最大占容器 40%；
- 覆盖层仍为 hidden（没有整页切到画布）；
- 点击一个 chunk 只循环该 chunk；
- 再按 Space 播放，局部结构 180ms 收起，歌词继续跟随；reduced motion 下瞬时。

**C2-08 结构镜头与滚轮所有权**
**Given** 舞台歌词流打开，镜头 hidden
**When** Tab 打开；在镜头内滚轮；在歌词流内滚轮；P 固定；拖动分隔条；刷新；Esc
**Then**
- Tab 打开镜头，LOD/focus/viewport 保持（不被强制 L1）；
- 镜头内滚轮缩放画布，不滚动歌词；歌词流内滚轮滚动歌词，不缩放画布；
- P 固定后出现分隔条；拖动改变宽度，刷新后宽度恢复（±1%）；
- Esc 关闭镜头，播放位置/选择/follow 不变；
- 移动端 sheet 为 45dvh/72dvh，不横向溢出。

**C2-09 语言层与 UI 清理**
**Given** 默认打开素材（含 `I'm/don't` 的句子）
**When** 查看主文本；按 T；刷新；检查顶栏/摘要/调试入口
**Then**
- 主文本保留 `I'm/don't` 等口语原样，不出现 `I am/do not` 自动展开；
- 默认不显示中文；按 T 显示句级译文，刷新后仍显示；
- 无译文句子不显示空占位/假译文；
- 摘要显示“摘要/派生”徽标，点击只开检查器；
- 无 `?dev=1` 时看不到调试/原始 JSON 入口；
- 顶栏字幕模式/翻译/跟随/镜头状态与舞台一致，无矛盾文案。

**C2-10 单一主时钟、音频轨与校准**
**Given** 素材同时有 video/audio；播放中
**When** 播放 10s；切音频；seek；循环一个 word；暂停/恢复；调 offset +120ms；重置
**Then**
- DOM 中同时只有一个活动媒体元素、一个非静音；无第二个 `useMediaPlayer` 实例；
- 字幕/歌词流/波形/画布当前句与主时钟偏差 ≤50ms；
- 波形有真实峰值（非全零/非随机），句/语块 span 可见可点；
- 半开区间生效：句尾后不再高亮词；gap ≤120ms 尾显，超过后显示“…”占位；
- 插值词有标记，真实词时间优先；
- offset +120ms 使所有派生视图一致提前；重置回 0；不写 canonical 时间；
- 循环边界回跳误差 ≤40ms。

**C2-11 烧录字幕、遮罩与位置**
**Given** `captionsBurnedIn=true` 的素材
**When** 打开；点“原字幕”；再点回；切“移到视频下方”；刷新
**Then**
- 默认 App 字幕开；视频底部烧录区被遮罩压暗；顶栏文案为 App 模式；
- 点“原字幕”后遮罩关、App 字幕隐藏、原字幕可见；再点回恢复 App+遮罩；
- `off` 时 App 字幕隐藏、遮罩仍开；
- 切“下方”后字幕在视频下方、不覆盖画面；刷新后位置/模式恢复；
- 没有 OCR/人脸检测入口或伪造的自动判断。

**C2-12 移动端、刷新与回归**
**Given** 390×844 移动视口，已完成一次完整操作（播放、Tab、暂停、T、P、切字幕模式、调 offset）
**When** 刷新页面
**Then**
- 无横向溢出（`scrollWidth <= innerWidth`）；
- 触控目标 ≥44px；阅读线 58–62%；
- overlay/splitPct/LOD/focus/selection/playhead/subtitleMode/showTranslation/captionPlacement/calibration/mediaSource 全部恢复；
- 恢复后暂停，不自动播放；
- 零 console/page error；歌词流/镜头/波形无崩溃。

### 10.2 每包测试矩阵

| 包 | 单测/静态 | 构建 | Playwright | 人工验收 |
| --- | --- | --- | --- | --- |
| A | `web/src/features/workbench/layout.test.ts`（八层/无 summary/rank）；`selection.test.ts`（canLoop/repeatSelection）；`pytest tests/test_workbench_api.py -q`（tree 无 summary/summaries 作用域） | `cd web && npm run build` | C2-01、C2-02 | L4 两轴各点一次；summary 只开检查器 |
| B | `zoom.test.ts`（deltaMode/锚点/clamp/rAF/LOD 不改 focus）；`python3 scripts/check_wb_typography.py` | `npm run build` | C2-03、C2-04、C2-05 | 触控板 pinch、鼠标滚轮、键盘 Ctrl+0；小屏字号 |
| C | `flow.test.ts`（时间→y、虚拟化、滚动所有权）；`local-structure.test.ts`（暂停展开/恢复） | `npm run build` | C2-06、C2-07、C2-08 | 真实手机滚动/暂停；镜头与歌词流交替滚轮 |
| D | `language.test.ts`（T/缺译文/持久化）；`pytest tests/test_seed_verbatim.py -q`；`pytest tests/test_workbench_api.py -q`（viewer state） | `npm run build` | C2-09、C2-12（与 E 共用） | 缩写句逐条看；中译开关；顶栏状态 |
| E | `playback.test.ts`（HTMLMediaElement/单时钟/半开区间/120ms）；`timing.test.ts`（插值标记）；`calibration.test.ts`；`waveform.test.ts`（解码失败回退）；`pytest tests/test_transcript_timing.py -q` | `npm run build` | C2-10、C2-11、C2-12 | 真机听音对拍；烧录遮罩位置；video/audio 切换 10 次 |

统一收尾命令（实现阶段执行）：

```bash
cd /data/shared/langlab/web && npm test
cd /data/shared/langlab/web && npm run build
cd /data/shared/langlab && pytest -q
cd /data/shared/langlab && python3 scripts/check_wb_typography.py
cd /data/shared/langlab && node scripts/cut2_acceptance.js --viewport 1280x800
cd /data/shared/langlab && node scripts/cut2_acceptance.js --viewport 390x844
```

> `scripts/cut2_acceptance.js` 为实现阶段新增的 Playwright 脚本，覆盖 C2-01–C2-12；本轮只写契约，不写脚本。

### 10.3 验收证据

- Playwright 桌面 1280×800、移动 390×844 各一轮；C2-01–C2-12 全过。
- 截图：歌词流播放/暂停局部结构、结构镜头 peek/pinned、烧录 app/original/off、下置字幕、移动端。
- 网络日志：tree/transcript 请求次数；无第二次全量转写；无 4xx/5xx（除预期的 400/422 单测）。
- 控制台：零 error；允许 warning 但需记录。
- pytest：D2-01–D2-08 + 种子 verbatim/时间来源断言。
- 人工：真机视频/音频切换、烧录遮罩、触控板缩放、移动端滚动。

---

## 11. 部署与回滚

### 11.1 部署清单（用户确认并实现完成后）

1. **分支**：从当前 `feat/cut-2-structure-flow` 继续；不合并 master；不 force push；PR 在实现完成后创建。
2. **预检**：`git status` 确认只有本任务文件；`npm test`、`npm run build`、`pytest`、`check_wb_typography.py` 全绿；无媒体进入 Git。
3. **数据库**：备份；`alembic upgrade head`（0020）；执行 summary guard；验证 CHECK/新列；失败即回滚事务并停止。
4. **内容版本**：运行种子 dry-run，检查报告（节点数/summary 作用域/插值词/verbatim 断言）；生成新版本；验收后移动 PublishedPointer；旧版本保留。
5. **后端**：部署到 `/opt/langlab`；`systemctl restart langlab-api`；`curl` 健康检查 + tree/transcript/viewer-state 冒烟。
6. **前端**：`npm run build`；发布 `web/dist`；Nginx `nginx -t && systemctl reload nginx`；静态资源缓存头；波形客户端缓存不部署。
7. **服务器**：`ssh -i /root/.ssh/langlab_hk_deploy ubuntu@43.128.39.133`；路径 `/opt/langlab`；systemd `langlab-api.service`；Nginx 静态 `web/dist`。
8. **端到端**：桌面 1280×800 + 手机 390×844 真机/模拟；C2-01–C2-12；截图；console/network。
9. **台账**：`MANIFEST.yaml` 增加 DOC-138（本文）；`python3 scripts/build_ledger.py`；`python3 scripts/healthcheck.py --only manifest`；检查 MANIFEST.md/file-ledger.html。
10. **Git/PR**：提交实现与台账（不含 artifacts/媒体）；push `feat/cut-2-structure-flow`；PR 描述含包 A–E、测试命令、部署结果、回滚步骤；不合并 master。
11. **回报**：URL、commit、逐条验收、迁移/种子、已知限制、回滚演练结果。

### 11.2 降级（运行时）

| 故障 | 降级 | 用户看到 |
| --- | --- | --- |
| 歌词流数据缺失/渲染异常 | `?classic=1` 或自动回退单句字幕 | “歌词流不可用，已切换经典字幕”；播放继续 |
| 结构镜头加载失败 | 保持 hidden/peek 空态 | 错误 + 重试；歌词流/播放不受影响 |
| 波形解码失败/超时 | 隐藏波形，保留时间刻度/句边界 | “波形不可用”；播放继续 |
| 译文缺失 | 不显示译文 | 无空行/假译文；T 可切换但无内容 |
| 烧录遮罩参数非法 | 默认 78/22 | warning；不阻塞 |
| 校准越界 | 拒绝保存，保留旧值 | 422/提示；不写坏数据 |
| API 旧版本缺字段 | 客户端默认 | 正常播放；新功能降级 |
| 迁移 guard 失败 | 中止迁移 | 服务保持旧版本；报告 summary 行 |

- `?classic=1` 只影响当前会话，不写入 viewer state；刷新去掉参数即回 2.0。
- 降级不得静默改内容版本/选择/播放头；不得伪造数据。

### 11.3 回滚

1. **前端**：回滚到上一 `web/dist` 构建；或 `?classic=1` 先止血。
2. **后端**：`alembic downgrade -1` 删除 0020 新增列并恢复旧 CHECK（仅当 summary 行仍为 0）；重启 `langlab-api`。
3. **内容**：PublishedPointer 移回旧版本；新版本保留不删；不原地改旧版本。
4. **viewer state**：新增列回滚后旧列仍在；旧客户端忽略新字段；不删除用户旧状态。
5. **验证**：回滚后跑 C2-12 冒烟 + 0+1 C-06 刷新恢复；确认无 500/console error。
6. **记录**：回滚原因、影响版本、数据指针、后续修复计划写入回报；不把回滚当“已完成”。

---

## 12. 风险与开放问题

### 12.1 风险

| 风险 | 影响 | 处理 | 阻塞 2.0？ |
| --- | --- | --- | --- |
| 歌词流性能（长素材/1000+ 句） | 滚动掉帧 | 虚拟化 ±1.5 屏；rAF；CSS transform/scrollTop；C2-06 性能断言 | 否 |
| 歌词流与画布 follow 抢滚动 | 两处乱跳 | 所有权分离：歌词流滚时间、镜头滚缩放；不共享 wheel/scrollTop | 否 |
| 缩放锚点抖动 | 视觉跳动 | 统一 zoomAt；每帧一次；±2px 断言；触控板测试 | 否 |
| 字幕挡脸/遮罩位置不准 | 看字/看脸冲突 | 默认 78/22；手动下置；每素材 metadata；2C 再做自动检测 | 否 |
| 共享 `segment_units` 改 verbatim 影响 Listening | 旧页面文本变化 | 新版本+验收；Q9 确认范围；旧版本可回滚 | 是（Q9） |
| 插值词被当成精确时间 | 误导学习 | `timingSource/interpolated` + 视觉标记 + 检查器提示；不伪造 | 否 |
| 波形解码失败/跨域 | 无波形 | 明确“不可用”；保留时间刻度；不画假峰 | 否 |
| 迁移收紧 CHECK 遇到 summary 行 | 迁移失败 | guard 中止；人工确认；不静默删除 | 否（有保护） |
| 2C/4b 范围蔓延 | 2.0 拖期 | §1.2 Out 写死；评审拒绝顺手做 | 否 |
| 旧文档冲突 | 两套口径 | §0.2 superseded；实现只读本文 | 否 |

### 12.2 开放问题（需用户拍板）

| # | 问题 | 选项 | 建议 | 是否阻塞 |
| --- | --- | --- | --- | --- |
| Q1 | **DisplayCue 断行层**：2.0 是否引入最小句级断行接口？ | A. 引入最小只读接口：`DisplayCue { cueId, sentenceUid, startMs, endMs, lines[], charRanges[] }`，一句一 cue，由句子/词字符区间派生，不建表、不做编辑 UI；B. 整体放 2C，2.0 只用 CSS 自动换行 | **A**：一句一 cue 足以稳定舞台/歌词流两行断行，不改数据、不做编辑器；避免 2C 再返工 | **是**（C 开工前） |
| Q2 | 章/段摘要本轮是否生成？ | A. 只保留 material 摘要；B. 为 chapter/paragraph 也生成摘要 | **A**：现有数据只有 material 摘要；不新造内容；章/段摘要等真实内容 | 否 |
| Q3 | `F` 键重映射 | A. `F`=跟随，`Shift+F`=聚焦；B. `F`=聚焦，另找键做跟随 | **A**：跟随是高频操作；旧 F 行为保留在 Shift+F | 否（确认后写死） |
| Q4 | Listening/Subtitles/Reading 是否同步迁移？ | A. 2.0 只改 Workbench；B. 一起迁移到新主时钟/verbatim | **A**：2.0 聚焦工作台；共享引擎放到 2C/后续，避免跨模块回归 | 否 |
| Q5 | 句子大纲抽屉去留 | A. 保留为“句子索引”（无障碍回退，默认收起）；B. 删除 | **A**：歌词流已覆盖视觉主路径，但大纲对键盘/读屏有价值；改名避免与歌词流混淆 | 否 |
| Q6 | 波形峰值来源 | A. 客户端 WebAudio 解码 + IndexedDB 缓存；B. 服务端预生成峰值端点 | **A**：2.0 无需新后端/新存储；失败可明确降级；服务端端点后续再做 | 否 |
| Q7 | 烧录遮罩默认/位置配置 | A. 每素材 metadata，默认 78/22；B. 全局固定 78/22 | **A**：不同素材烧录区不同；无 metadata 用默认；手动下置保底 | 否 |
| Q8 | 侧栏宽度作用域 | A. 按 viewer+material+lens 持久化；B. 全局一个宽度 | **A**：不同素材/镜头布局不同；与现有 viewer state 键一致 | 否 |
| Q9 | verbatim surface 来源与范围 | A. Workbench 用 `utterances/word_occurrences`（已 verbatim）；共享 `segment_units` 新版本改 verbatim，展开形式存辅助字段或按需计算；B. 只锁 Workbench，不动共享读模型 | **A**（分两步）：先锁 Workbench；共享读模型新版本需确认 Listening 回归；若用户不想动 Listening，则退 B | **是**（D 开工前） |
| Q10 | 内容版本重发范围 | A. 只重发 2.0 验收所需版本（演示/草稿/剪映 AI v2 按需）；B. 三棵树全部重发 | **A**：先小范围验收；其他树按需；避免静默改线上内容 | 否 |
| Q11 | 音频轨范围 | A. 波形 + 句/语块 span + video/audio 切换；B. 只做波形，不做切换 | **A**：主时钟已泛化，切换成本低；无音频素材自动隐藏 | 否 |
| Q12 | drift 校准范围 | A. 2.0 只做单点 offset；两点 drift 留接口/不 UI；B. 2.0 同时做两点 drift | **A**：单点覆盖录屏偏移；两点 drift 需要用户操作锚点，先留接口 | 否 |

**Q1/Q9 未拍板前不得开工对应包**；其余问题可按建议先实现，用户确认后调整。Q1 若选 B，则 §4 不引入 DisplayCue，舞台/歌词流用 CSS `text-wrap: pretty` + 句级换行；Q9 若选 B，则 §5.1 只锁 Workbench，`segment_units` 保持现状并在文档注明。

---

## 13. 完成定义（2.0 DoD）

- [ ] C2-01–C2-12 全部通过（Playwright 桌面 1280×800 + 移动 390×844）。
- [ ] D2-01–D2-08 全部通过（pytest/vitest/静态检查）。
- [ ] 包 A–E 全部交付；§1.2 Out 未越界（无 Edit/特效/OCR/多选/导出）。
- [ ] `summary` 已从结构层/rank/X/LOD/projectWorld/选择器移除；摘要附件正常显示。
- [ ] L4 两轴并列；派生节点不可循环；`repeatSelection` 有 `canLoop` 保护。
- [ ] 缩放统一 `zoomAt`；`MAX_ZOOM=4`；LOD 不改焦点/不重居中；字号角色表生效。
- [ ] 歌词流播放/暂停/手动滚动/恢复；暂停局部浮出不整页切。
- [ ] 结构镜头独立面板；Tab/Esc/P；歌词滚时间、镜头滚缩放互不抢；宽度持久化。
- [ ] 英文 verbatim 主文本；中文默认隐藏、`T` 记忆；无译文不伪造。
- [ ] 单一 `HTMLMediaElement` 主时钟；无 `useMediaPlayer` 于 Workbench；半开区间 + 120ms 尾显；插值词标记。
- [ ] 真实波形 + 句/语块 span；offset 校准；无波形时明确降级。
- [ ] 烧录素材默认 App 字幕 + 遮罩 +「原字幕」；挡脸可下置；无 OCR 伪造。
- [ ] 刷新恢复 overlay/layout/LOD/focus/selection/playhead/subtitleMode/showTranslation/placement/calibration/mediaSource；恢复后暂停。
- [ ] 全量测试、构建、部署 43.128.39.133、桌面+手机实测通过；零 console/page error、零横向溢出。
- [ ] `MANIFEST.yaml` DOC-138 更新；`build_ledger.py`/`healthcheck.py --only manifest` 通过。
- [ ] Git 分支 `feat/cut-2-structure-flow` 提交并推送；**PR 在实现完成后**创建；不合并 master。
- [ ] 回报含：URL、commit、逐条验收、迁移/种子、已知限制、回滚演练、开放问题结论。

---

## 附录 A：本刀钉死的 12 个决定

| # | 决定 |
| --- | --- |
| 1 | `summary` 不是结构节点；改为 material/chapter/paragraph 作用域的只读 `SummaryAttachment`，不参与 rank/世界坐标/选择/循环 |
| 2 | 结构层固定八层；`morpheme` 与 `letter_cluster` 并列 rank 6；L4 同时显示两轴 |
| 3 | L4 继承父 word 时间，可 seek 不可循环；summary/无时间节点不可 seek/不可循环；`repeatSelection` 必须检查 `canLoop` |
| 4 | 缩放统一 `zoomAt`：deltaMode 归一化、每帧一次、锚点 ±2px、clamp 0.18–4；LOD 不改焦点/不重居中 |
| 5 | 画布字号走角色表，正文 ≥11px（移动 12px）；字幕档位不变；字幕盒宽度不变 |
| 6 | 舞台是时间歌词流：当前句在阅读线 58–62%；点击 seek；手动滚动关跟随；`F`/按钮恢复 |
| 7 | 暂停=冻结歌词流 + 当前句上下局部浮出 chunk/word，不整页切画布；恢复自动收起 |
| 8 | 结构镜头独立面板；Tab/Esc/P；歌词滚时间、镜头滚缩放；`splitPct` 持久化；F=跟随（待确认） |
| 9 | 英文 verbatim 是唯一主文本；中文默认隐藏、`T` 记忆；无译文不伪造；摘要/标题徽标清晰 |
| 10 | 工作台单一 `HTMLMediaElement` 主时钟；视频/音频二选一；半开区间 `start<=t<end`；gap 最多 120ms 尾显；真实词时间优先、插值标记 |
| 11 | 真实波形 + 句/语块 span + 单点 offset；波形解码失败明确降级；不画假峰 |
| 12 | 烧录素材默认 App 字幕开 + 遮罩 +「原字幕」；`off` 保留遮罩；挡脸可下置；OCR/人脸检测不做；DisplayCue 待拍板 |
