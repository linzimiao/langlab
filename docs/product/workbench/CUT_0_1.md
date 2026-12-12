# 第 0+1 刀开工前契约：同一转写，两个投影

- 状态：v1.0 待用户确认（2026-12-10）
- 范围：只定义第 0+1 刀；本轮不写代码、不建迁移、不改前后端、不重启服务
- 依据：用户 2026-12-10 对五刀方案的确认（85 分，方向同意）与逐条修订
- 优先级：本文与 `PRODUCT / DOMAIN / INTERACTION / SCREENS / ACCEPTANCE / ADR 0027` 冲突时，**本文优先**；被取代的旧口径在 §0.2 列明，不保留两套说法
- 流程规则：**每一刀先交 `CUT_X.md`（In/Out、数据、API、验收、演示脚本），用户确认后才写代码**

---

## 人话摘要

**这一刀做什么**：用一段 3:45、两个说话人的真实访谈，证明「同一份转写、两个投影」能跑通：全屏看视频时字幕在舞台上；按 Tab 唤出结构画布，画布用同一句转写、同一个词高亮；点词/语块/句/段只循环该范围；刷新后覆盖层、面板、视口、选择、播放头都还在。

**这一刀不做什么**：不接外部素材，不做结构编辑（Edit），不做遮罩，不做知识层/对比托盘，不做嘴旁字幕，不做导出，不做多选/播放列表。

**做完用户能看到什么**：

1. 打开素材就是全屏视频 + 当前句字幕，没有永久左右分栏。
2. Tab 唤出画布，画布上当前句与舞台字幕同步高亮；Esc 收起，播放不中断。
3. 点一个词就只循环这个词，点一段就只循环这一段；视频/音频/字幕不漂移。
4. 缩放只展开焦点路径，不把整棵树批量展开。
5. 手动滚动立即暂停 follow，按钮可恢复；刷新后一切回到原样。
6. 摘要回答“谁/主题/关键点/为什么学”，问题带答案，说话人有颜色/标签/顺序。
7. L4 出现词根词缀与拼读组合，不是一列单词。

---

## 0. 适用范围与优先级

### 0.1 与现有文档的关系

| 文档 | 本刀怎么用 | 冲突处理 |
| --- | --- | --- |
| ADR 0027 | 对象模型、世界坐标、语义缩放、选择总线、版本化继续有效 | §1「画布主视觉 + 舞台右停靠」的**默认呈现**被本文 §2/§7 取代；对象模型与 §2–§6 保留 |
| ADR 0024 | ChangeSet / ContentVersion / PublishedPointer、旧尝试绑定版本，全部有效 | 本刀只消费现有发布版本；不新建第二套版本链 |
| ADR 0026 | A/B/C 能力、播放与分析分开、AI 不直接改源数据，全部有效 | 导出边界与 E0–E3 见 §11；0+1 不实现外部素材 |
| PRODUCT.md | 对象优先、投影而非页面、选择总线、个人层与 canonical 分离继续有效 | P1「打开第一眼是结构画布」的**默认首屏**被本文 Hidden 全屏取代；画布仍是主投影之一 |
| DOMAIN.md | 对象层级、`structure_segments`、`annotations`、`personal_overlays`、版本/锚点规则继续有效 | 增补 `annotations.content_version_id`；Mask/Attempt 表口径在本文锁定、第三刀建表 |
| INTERACTION.md | LOD、选择总线、状态保持、键盘/触控原则继续有效 | §1.7 舞台右停靠默认、§4.3 单击=选中+seek+暂停、§5.2 旧状态清单被本文 §4/§7 取代 |
| SCREENS.md | 五镜头定义、图层清单、空/错态原则继续有效 | §1.1 区域所有权、§1.2/§2.2/§2.3 右侧舞台线框与「文字轨只在舞台」口径被本文 §2/§7 取代 |
| ACCEPTANCE.md | A-04/A-05/A-06/A-14 的选择、状态、缩放、恢复断言继续有效 | A-01「视频只在右侧舞台、中心无字幕」被本文 C-01 取代；P-01–P-08 不再作为 0+1 门槛 |

### 0.2 明确 superseded 的旧口径

以下说法从本契约起废止，不再作为实现或验收依据：

| # | 旧口径 | 新口径 |
| --- | --- | --- |
| S1 | “左侧是字幕栏/字幕列表，右侧是画布” | 没有独立字幕栏；画布与舞台是**同一转写的两个投影**（§2） |
| S2 | 右侧保留一份完整句子列表，与画布字幕并行 | 删除重复句子列表；同一句只在画布节点/舞台字幕中渲染（§2.3） |
| S3 | 默认打开就是永久左右分栏（画布 + 舞台 + 检查器） | 默认 Hidden 全屏舞台；Tab 唤出 Peek，P 固定为 Pinned（§7） |
| S4 | 画布只显示结构，不显示转写 | 画布可见时，句子节点同时是该句的转写投影（§2.2） |
| S5 | 单击对象=选中+seek+暂停 | 0+1 单击=选中+只循环该对象范围并播放；Shift+单击=只选（§7.4） |
| S6 | 视频/音频/文字三轨必须同时常驻 | 0+1 仍保留三轨能力，但默认 Hidden 只显示舞台；轨道显隐不自动发生 |
| S7 | 遮罩、尝试、知识层属于 0+1 | 明确 Out；Mask/Attempt 第三刀建表，知识层 4a，嘴旁字幕 4c（§11） |

### 0.3 术语唯一化

- **转写（Transcript）**：一份按 token/句/说话人组织的文本与时间数据；全工作台只有一个读模型。
- **投影（Projection）**：同一转写在某个视图上的渲染结果；画布投影与舞台投影不是两份数据。
- **覆盖层（Overlay）**：画布相对舞台的呈现状态，只有 `hidden / peek / pinned` 三态；Edit 模式是第 2 刀，不在此列。
- **舞台（Stage）**：媒体 + 当前片段字幕的播放表面；不是“字幕数据源”。
- **画布（Canvas）**：结构图 + 可见句子的转写投影；不是“左侧字幕栏”。

---

## 1. 目标与 In/Out

### 1.1 In（0+1 必须交付）

| 项 | 契约 |
| --- | --- |
| 素材 | 1 个演示素材：Segment 01，224.6s（3:45），2 个说话人 |
| 结构 | 1–2 个 section/turn → paragraph → sentence；句/语块/词/L4 两轴 |
| 对象 | sentence / chunk / word / morpheme / letter_cluster occurrence 可选中、可循环 |
| 选择 | 单一选择总线；`Selection{target_ids,ranges,mode}`；0+1 只允许单选 |
| 播放 | 单一 `PlaybackController`；播放/暂停/seek/rate/loop 只有一个真相 |
| 覆盖层 | hidden / peek / pinned 三态；Tab/Esc/P；pinned 可调分栏 |
| 持久化 | overlay / panel / viewport / selection / playhead 刷新恢复 |
| 两个投影 | 舞台当前片段字幕 + 画布同一句字幕，同一高亮 |
| 种子 | 重建过度切分：不硬造 4 章；摘要四要素、问题带答案、说话人颜色/标签/顺序 |
| 移动端 | bottom sheet 三停靠；44px；无横向溢出 |
| 测试 | 8 条 C 验收 + 4 条 D 数据不变量；桌面 1280×800、移动 390×844 |

### 1.2 Out（本刀明确不做）

| 不做 | 归属 |
| --- | --- |
| 外部素材/平台嵌入/代理时间线 | 第 2 刀 |
| Edit 结构编辑（切分/合并 UI、发布） | 第 2 刀 |
| 遮罩（mask）与尝试（attempt）表/交互 | 第 3 刀 |
| 知识层 L0–L3、对比托盘、媒体/来源面板 | 4a |
| 舞台字幕特效（动效/逐字入场等） | 4b |
| 嘴旁字幕/人脸跟踪/说话人检测 | 4c |
| 导出媒体/学习卡片/时间码链接 | 第 2 刀起；0+1 不做 |
| 多选、播放列表、片单 | 后续 |
| 计划/目标/复习调度/评分 | 后续 |
| AI 回答（未接入，不伪造） | 后续；入口若出现必须显“AI 未接入” |
| 账号/分享/公开提交 | 后续 |

### 1.3 流程规则（写死）

1. 每一刀开工前先交 `CUT_X.md`，至少含 In/Out、数据、API、验收、演示脚本。
2. 用户确认文档后才写代码；确认前不建迁移、不改前后端、不部署。
3. 每刀只交付该刀范围；不顺手做下一刀，不把“未来字段”当已实现。
4. 旧文档与 `CUT_X.md` 冲突时，以最新已确认的 `CUT_X.md` 为准，并在该文档列 superseded。

---

## 2. 两个投影（钉死）

### 2.1 一份数据，两个渲染器

| 投影 | 位置 | 渲染什么 | 高亮 | 数据来源 |
| --- | --- | --- | --- | --- |
| 舞台投影 | 全屏/停靠舞台的字幕层 | 当前片段（当前句/相邻句） | 当前 token + 当前句 | 同一 `TranscriptViewModel` |
| 画布投影 | 画布中可见的 sentence 节点 | 该句完整文本（按 LOD 截断） | 同一当前 token + 同一选中范围 | 同一 `TranscriptViewModel` |

```text
core transcript read model
        │
        ├─ StageSubtitleRenderer(currentSentenceUid, currentTokenUid, selectedRange)
        └─ CanvasSentenceRenderer(currentSentenceUid, currentTokenUid, selectedRange)
```

- **不是两份数据**：不允许画布与舞台各自请求一份 transcript，不允许各自维护 `currentSentence`。
- 两个渲染器只消费派生视图模型：`{sentenceUid, tokenUids, currentTokenUid, selectedRange, speaker, text}`。
- 当前句/当前 token 由**播放头**推导；选择范围由**选择总线**提供；两者分离。

### 2.2 三种覆盖层下的投影义务

| 覆盖层 | 舞台 | 画布 | 字幕义务 |
| --- | --- | --- | --- |
| Hidden | 全屏可见 | 不显示 | 舞台**必须**显示当前句字幕与当前词高亮；不得出现“无字幕”空窗 |
| Peek | 可见（被覆盖层部分遮挡） | 临时覆盖层可见 | 画布中当前句节点**必须**显示同一句字幕/高亮；舞台字幕仍可见 |
| Pinned | 可见（分栏缩小） | 常驻分栏 | 两处都显示同一句/同一 token；滚动与高亮同步 |

- 两处高亮同步阈值：选择/播放头变化后 **≤50ms**（与 `INTERACTION.md` 选择总线预算一致）。
- 两处文本必须同源：同一 `sentenceUid`、同一 token 序列、同一说话人；允许截断策略不同，不允许内容不同。
- 覆盖层切换不改播放位置、不改选择、不重新请求内容；只改布局与可见性。

### 2.3 删除重复句子列表

- 删除右侧/底部任何“完整句子列表/逐字稿列表”作为独立数据视图。
- 句子只出现在两个地方：舞台当前片段、画布 sentence 节点。
- 检查器只显示**选中对象**的详情，不承担全量句子列表。
- 搜索/大纲若需要全量句子，使用同一 `TranscriptViewModel` 的只读索引，不渲染成第二份字幕列表。

### 2.4 两个投影的验收

折进 C-01/C-02/C-03（§9），不单独做“看起来像”的视觉检查：

- C-01 验证 Hidden 下舞台有当前字幕；
- C-02 验证 Tab 后画布同一句/同一高亮，Esc 后播放位置保持；
- C-03 验证点词/语块/句/段只循环该范围，两处高亮一致。

---

## 3. 对象、结构与种子

### 3.1 对象层级（0+1 实际使用）

```text
material
└─ section/turn（1–2）
   └─ paragraph（每 section 1–3）
      └─ sentence（带 speaker/颜色/顺序）
         └─ chunk（可嵌套 1 层）
            └─ word
               ├─ morpheme（词根/词缀 occurrence）
               └─ letter_cluster（拼读组合 occurrence）
```

- `section/turn` 在数据层复用 `chapter` 级别，但**语义是话题段/说话轮次**，不是“章”。
- 0+1 不建 `summary` 独立节点表；摘要作为 `structure_segments(level='summary')` 或版本 payload 的只读派生节点，挂 material/section。
- L4 两轴都是 occurrence 一等对象：独立 `segment_uid`、字符区间、继承 word 时间、`definition_ref` 钉知识版本。

### 3.2 演示素材结构表

| 节点 | 目标数量 | 说话人 | 说明/示例 |
| --- | ---: | --- | --- |
| material | 1 | — | Segment 01《开场与“好销售员”的特质》，224.6s，演示素材 |
| section/turn | 2 | Ksenia / Nick | S1 0:00–1:39「开场与自我介绍」；S2 1:39–3:45「销售职业与好销售员」 |
| paragraph | 4 | 按句归属 | S1 两个、S2 两个；不硬造 12 段/4 章 |
| sentence | 66 | 交替 | 保留现有 66 句对齐；每句有 speaker、颜色、顺序 |
| chunk | 210 | 继承句 | 语块可嵌套一层；不重切已有词边界 |
| word | 701 | 继承句 | 保留现有词级时间锚点 |
| morpheme occurrence | 18 | 继承 word | 如 commitment=com+mit+ment；salesperson=sales+person |
| letter_cluster occurrence | 10 | 继承 word | 如 phone=ph、right=igh、enough=ough、question=tion |

> 数量是种子重建目标；若因真实对齐差异调整，只允许在 ±10% 内并写入种子报告，不允许改回 4 章。

### 3.3 说话人

| 说话人 | 角色 | 颜色/标签 | 规则 |
| --- | --- | --- | --- |
| Ksenia | 主持人/提问者 | 青色 + “主持人” | 开场、追问、转场；句子背景色浅青 |
| Nick White | 嘉宾/销售教练 | 琥珀色 + “嘉宾” | 主体回答；句子背景色浅琥珀 |

- 颜色不是唯一通道：同时有姓名/角色标签与图标，满足色盲可读。
- 句子必须带 `speaker_id`、`speaker_label`、`speaker_color_token`、`ordinal`；切换说话人时字幕行显示姓名标签。
- 重叠说话在 0+1 标 `overlap=true`，字幕按主说话人显示并加“重叠”标记；不假装分离。

### 3.4 摘要四要素

素材摘要必须回答四件事，不能只有一句标题：

| 要素 | 本素材内容 |
| --- | --- |
| 谁 | Ksenia 访谈 Nick White：30 年 B2B 销售教练、服务 Fortune 500 |
| 主题 | 好销售员的核心特质，以及销售为什么是“痛苦但让人变强”的职业 |
| 关键点 | commitment（承诺）、courage（勇气）、新战术、差异化/独特价值、在痛苦中成长 |
| 为什么值得学 | 真实访谈语速与口语现象；销售/职场英语；抽象特质如何用具体例子表达 |

- 摘要节点显示“派生”徽标；不伪造逐词时间；点击摘要只播放其作用域范围。
- 时间只作为小字次级信息（如 `0:00–1:39`），不得作为节点主标题。

### 3.5 问题树（有答案，不是空标签）

| # | 问题 | 答案（种子必须给出） | 锚点 |
| --- | --- | --- | --- |
| Q1 | Nick 认为好销售员的第一特质是什么？ | commitment（承诺） | 对应句 |
| Q2 | 第二特质是什么？ | courage（勇气） | 对应句 |
| Q3 | 为什么销售是痛苦职业却值得做？ | 在难事中成长、变强；不是轻松职业 | 对应句/段 |
| Q4 | Ksenia 在访谈中的角色？ | 主持人/提问者，负责开场与追问 | S1 开头 |

- 问题节点必须带 `answer`、`answer_source_segment_uid`、`confidence`；答案为空的问题不允许发布。
- 问题不是“待填标签”；0+1 不实现答题/评分，只显示问题与答案。

### 3.6 L4 两轴示例

| 轴 | 词例 | 切分/组合 | 定义摘要 | definition_ref |
| --- | --- | --- | --- | --- |
| morpheme | commitment | com- + mit + -ment | com- 共同/加强；mit 送；-ment 名词结果/状态 | 钉 `knowledge_entry_version_id` |
| morpheme | salesperson | sales + person | sales 销售；person 人 | 钉版本 |
| morpheme | information | in- + form + -ation | in- 进入；form 形状/形成；-ation 名词化 | 钉版本 |
| letter_cluster | phone | ph | /f/ 拼写组合 | 钉版本 |
| letter_cluster | right | igh | /aɪ/ 拼写组合 | 钉版本 |
| letter_cluster | enough | ough | /ʌf/ 拼写组合 | 钉版本 |
| letter_cluster | question | tion | /ʃən/ 拼写组合 | 钉版本 |

- L4 画布显示 occurrence + 轴标签 + 定义摘要；**不得**退化为单词列表。
- 0+1 只显示种子定义；知识层浏览、对比托盘、来源/媒体面板在 4a。

### 3.7 种子重建规则

1. 3:45 素材默认 `article → 1–2 section/turn → paragraph → sentence`；只有内容明显有 3–4 个主题段才允许多，且需在种子报告说明理由。
2. 现有 4 章/12 段种子在实现时重建；保留 66 句/701 词的对齐与 token 时间，不改词边界。
3. 句子必须有说话人、颜色/标签、顺序；时间只作小字次级信息。
4. 摘要四要素、问题答案、L4 两轴定义必须落库；缺答案/缺定义的问题与节点不允许标“已发布”。
5. 所有演示数据带 `is_demo=true` 与界面“演示素材/演示结构”标识；不伪装成真实课程。

---

## 4. 状态模型

### 4.1 状态分层（0+1 实现到哪层）

| 层 | 内容 | 存储 | 0+1 状态 |
| --- | --- | --- | --- |
| content | 发布结构版本、转写、L4 定义引用、摘要/问题 | 服务端只读 | **实现**：按 content_version 读取；无发布版本则“内容未就绪” |
| view | overlay_mode、panel、viewport、zoom_level、expanded_node_ids、focus_node_id | viewer state（服务端）+ 内存 | **实现**：全部持久化 |
| selection | `Selection{target_ids,ranges,mode}` | viewer state（恢复）+ 内存 | **实现**：单选；多选字段预留 |
| playback | 单一 `PlaybackController`：playhead、playing、rate、loop、follow | 内存 + playhead 持久化 | **实现**：单一实例；恢复暂停 |
| edit | 笔记/标注/个人结构编辑 | annotations / personal_overlays | **部分**：笔记读写；结构编辑 UI 不做，字段留好 |
| async | selection_token、content_version、请求取消 | 内存 | **实现**：过期响应丢弃 |
| session | 拖拽/悬停/peek 临时态、未保存草稿 | 内存/localStorage | **实现**：peek 临时态；无草稿 |
| derived | LOD、可见节点、当前句/token、follow 派生 | 内存计算 | **实现**：纯派生，不持久化 |

### 4.2 zoomLevel / expandedNodeIds / focusNodeId 分离

| 字段 | 含义 | 取值 | 持久化 |
| --- | --- | --- | --- |
| `zoom_level` | 语义 LOD | `L0/L1/L2/L3/L4` | 是 |
| `viewport.zoom` | 连续缩放 | 0.2–8.0 | 是（按 lens） |
| `expanded_node_ids` | 用户显式展开的节点集合 | `string[]` | 是 |
| `focus_node_id` | 当前焦点对象 | `segment_uid` | 是 |

- **MUST NOT** 用 `viewport.zoom` 反推 `zoom_level` 后覆盖用户展开集合；三者独立读写。
- 缩放只展开**焦点路径**：焦点节点 + 祖先链 + 当前 LOD 的直接子节点；不批量展开兄弟子树。
- `expanded_node_ids` 只记录显式展开；LOD 自动显示的层级不算“展开”，不写入集合。
- 折叠只隐藏子树，不压缩兄弟世界坐标（沿用 INTERACTION §1.3）。

### 4.3 Selection

```ts
type Selection = {
  target_ids: string[];                    // segment_uid；0+1 长度 0 或 1
  ranges: Record<string, {                 // 每个 target 的不可变快照
    startMs: number;
    endMs: number;
    startTokenOrdinal: number;
    endTokenOrdinal: number;
    charStart?: number;
    charEnd?: number;
  }>;
  mode: "single";                          // 0+1 固定 single；multi 预留
  contentVersionId: string;
  source: "canvas" | "stage" | "restore" | "keyboard";
};
```

- 选择是 ObjectRef + 范围快照，不是字符串/DOM 节点。
- 0+1 不允许 `mode="multi"`；多选 UI、Shift 框选、播放列表全部 Out。
- 选择变化后，画布与舞台都从同一 Store 读取；组件不得缓存第二份选择。
- 选择为空合法：不显示空卡片墙；舞台保持当前字幕，画布取消高亮。

### 4.4 单一 PlaybackController

```ts
interface PlaybackController {
  readonly playheadMs: number;
  readonly playing: boolean;
  readonly rate: number;
  readonly loop: { startMs: number; endMs: number } | null;
  readonly follow: boolean;
  play(): void;
  pause(): void;
  seek(ms: number): void;
  setRate(rate: 0.5 | 0.75 | 1 | 1.25 | 1.5 | 2): void;
  setLoop(range: { startMs: number; endMs: number } | null): void;
  setFollow(on: boolean): void;
}
```

- **只有一个**媒体实例/控制器；画布、舞台字幕、检查器都订阅它，不各自创建 `<audio>`/`<video>`。
- 播放头是唯一时间真相；当前句/当前 token 由 `playheadMs` 派生，不由选择决定。
- 循环到 `endMs` 回到 `startMs`；循环不计数、不写正确率。
- 选择对象时：seek 到范围起点；是否播放见 §7.4；不改变 rate。
- 恢复页面时：恢复 `playheadMs` 但**不自动播放**。

### 4.5 ViewState 与持久化键

```ts
type ViewState = {
  overlayMode: "hidden" | "peek" | "pinned";
  panel: { inspectorOpen: boolean; activeTab: "object" | "notes" | "l4" };
  viewport: { cx: number; cy: number; zoom: number };
  zoomLevel: "L0" | "L1" | "L2" | "L3" | "L4";
  expandedNodeIds: string[];
  focusNodeId: string | null;
  selection: Selection;
  playheadMs: number;
  follow: boolean;
  updatedAt: string;
};
```

- 持久化键：`(viewer_id, material_id, lens)`；匿名用 `viewer` UUID，登录后合并。
- 存储：`core.viewer_states` 一行，`viewport_by_lens[lens]`、`overlay_mode`、`panel`、`selection`、`playhead_ms`、`zoom_level`、`expanded_node_ids`、`focus_node_id`、`follow`。
- 写入：变更后 2.4s 防抖整包 PUT；页面隐藏/暂停/离开时 flush；失败保留本地待同步，不覆盖服务端。
- 恢复：先 content/version 解析，再 view/selection/playback；`missing` 显示幽灵与横幅，不静默换对象。
- 冲突：同字段 last-write-wins；0+1 不做 CRDT。

### 4.6 异步：selection_token 与 content_version

| 机制 | 规则 |
| --- | --- |
| `selection_token` | 单调递增；每次选择/展开/缩放请求递增；响应携带 token，旧 token 响应直接丢弃 |
| `content_version` | 每个读请求携带期望版本；响应回显；不匹配时标 `stale=true`，不合并到当前视图 |
| 取消 | 新请求发出时 abort 旧请求；abort 不写错误态 |
| 过期 | 版本已撤稿/不存在 → `stale=true` + `missing`，UI 提示“内容已更新”，不静默重挂 |
| 事件 | 过期丢弃写 `stale_dropped`（采样），不含用户文本 |

### 4.7 状态转换（覆盖层）

| 当前 | 事件 | 下一状态 | 副作用 |
| --- | --- | --- | --- |
| hidden | Tab | peek | 显示画布覆盖层；播放继续；焦点进画布 |
| peek | Tab | hidden | 收起；播放继续；焦点回舞台 |
| peek | P | pinned | 分栏常驻；保存 overlay_mode=pinned |
| pinned | P | peek | 取消固定；保存 |
| peek/pinned | Esc | hidden | 收起；播放位置不变；保存 |
| hidden | 打开素材且上次 pinned | pinned | 恢复上次模式；无记录则 hidden |

---

## 5. 数据契约

### 5.1 表与字段：本刀建/改 vs 后续建但口径锁定

| 表 | 0+1 | 关键字段 | 说明 |
| --- | --- | --- | --- |
| `core.content_versions` | 已有（0017） | id, content_item_uuid, kind, version_no, status, content_hash, parent_version_id | 结构/知识条目版本；只读消费 |
| `core.published_pointers` | 已有/按需读 | content_item_uuid, kind, language, content_version_id | 只认指针目标 |
| `core.structure_segments` | 已有（0017） | segment_uid, content_version_id, parent_uid, level, ordinal, start_ms/end_ms, speaker_id, definition_ref | 0+1 重建种子；增 `speaker_id/speaker_label`（若缺） |
| `core.annotations` | **本刀增列** | **content_version_id NOT NULL**, kind, body, payload | Note/Question 现在就要有版本 |
| `core.annotation_targets` | 已有 | segment_uid, content_version_id, range, resolution | 锚点快照 |
| `core.personal_overlays` | 已有（0017） | **base_version_id, origin, status, proposed_change** | Edit 现在就要有版本；结构编辑 UI 第 2 刀 |
| `core.viewer_states` | **本刀增字段** | overlay_mode, panel, selection, playhead_ms, zoom_level, expanded_node_ids, focus_node_id, follow | 按 viewer+material+lens |
| `core.masks` | **第 3 刀建表** | id, owner, material, **content_version_id**, target_segment_uid, range, mode, base_version_id, origin/status/proposed_change, created_at | 字段口径现在锁定；0+1 不写入 |
| `core.attempts` | **第 3 刀建表** | id, owner, **content_version_id**, transcript_version_id, alignment_version_id, target_segment_uid, target_kind, mask_snapshot, result, is_invalid, base_version_id, created_at | 字段口径现在锁定；0+1 不写入 |
| `core.transcript_versions/tokens` | 后续（ADR 0024） | content_version_id, layer, token ordinal/surface/start/end/speaker | 0+1 用现有 token 读模型；不建第二套 |

**硬规则**：

- Note/Annotation/Edit 的每一行都必须能回答 `content_version_id` 或 `base_version_id`；缺版本的写入直接拒绝。
- Mask/Attempt 第三刀建表时不得改字段口径；若必须改，先改本契约并重新确认。
- 0+1 不创建 `masks/attempts` 表，也不写 mask/attempt 数据。

### 5.2 版本链（ADR 0024）

```text
ChangeSet → ContentVersion（不可变）→ 审核 → PublishedPointer
                                   └─ 旧版本保留，回滚=新版本+移动指针
```

- 结构、转写、知识条目都走同一链；0+1 只读 `published` 指针目标。
- occurrence 的 `definition_ref` 指向 `knowledge_entry_version_id`（`core.content_versions(kind='knowledge_entry')`）。
- **默认 pin**：素材发布时钉住当时的知识版本；升级必须新建结构版本 + `definition_ref_upgraded` 事件；不原地 UPDATE。
- 旧笔记/旧尝试继续指向原版本；不因指针移动而重判/重挂。

### 5.3 结构不变量

| # | 不变量 | 说明 |
| --- | --- | --- |
| I1 | canonical 子节点覆盖父范围 | `section/paragraph` 的 `[start_ms,end_ms]` 覆盖其子节点范围；允许静音间隙，不允许子节点越界 |
| I2 | 同级无重叠、顺序正确 | 同一父下按 `ordinal` 单调；时间范围不重叠（重叠说话另标 overlap） |
| I3 | 父子层级合法 | 非根有父；无环；summary 挂作用域；morpheme/letter_cluster 父为 word |
| I4 | 个人结构可自由但必须提示 | 个人 split/merge 允许空洞/重叠，但读模型返回 `warnings[]`，不静默修正 |
| I5 | 拆分/合并更新子范围 | split 子范围分区父范围；merge 范围=成员 min start–max end；只引用不复制正文 |
| I6 | 文字改动不动时间 | 标签/摘要/问题答案只改文字，不改 `start_ms/end_ms`；改时间必须新结构版本 |

### 5.4 stale 与旧尝试

| 情况 | 结果 | UI |
| --- | --- | --- |
| 同 uid + 同版本 + 同范围 | `exact` | 正常 |
| 同 uid 新版本、范围变化 | `moved` | “锚点已移动”，可看旧/新 |
| 同 uid 不存在 | `missing` | 幽灵节点；只读旧笔记/旧尝试 |
| 个人层 `base_version_id` 过期 | `stale=true` | “基于旧版本（vN）”；不自动合并 |
| 旧尝试绑定 vN，当前 vN+1 | 旧尝试仍按 vN 解释 | 不静默重判；提供“在新版本重试” |

- 0+1 的 D-04 用版本解析器单测覆盖：旧 base_version + 新指针 → `stale=true`，不自动 rebind。
- 第 3 刀建 attempts 表后，同一解析器必须直接复用，不另写一套。

---

## 6. API 契约

### 6.1 端点

| 端点 | 方法 | 请求 | 响应 | 说明 |
| --- | --- | --- | --- | --- |
| `/api/workbench/materials/{id}/outline` | GET | `content_version`, `selection_token`, `depth<=4` | `nodes[]`, `content_version`, `stale`, `selection_token` | 首屏大纲；默认 L0–L2 |
| `/api/workbench/materials/{id}/children` | GET | `parent_uid`, `content_version`, `selection_token` | `nodes[]`, `content_version`, `stale` | 按需展开；只返回直接子节点 |
| `/api/workbench/materials/{id}/transcript` | GET | `content_version`, `from_ms`, `to_ms`, `selection_token` | `tokens[]`, `sentences[]`, `speakers[]`, `content_version`, `stale` | 窗口化；画布/舞台共用 |
| `/api/workbench/materials/{id}/l4` | GET | `word_uid` 或 `range`, `axis=morpheme\|letter_cluster\|both`, `content_version` | `occurrences[]`（含 `definition_ref`, `knowledge_entry_version_id`, `pinned`） | L4 两轴；不返回单词列表 |
| `/api/workbench/materials/{id}/viewer-state` | GET/PUT | `viewer_id`, `lens` | `state`, `content_version`, `updated_at` | 整包；2.4s 防抖 |
| `/api/workbench/materials/{id}/annotations` | GET/POST | `content_version_id`, `targets[]`, `kind`, `body` | `annotation`, `content_version`, `stale` | Note 必须有版本；0+1 不做 mask |
| `/api/workbench/events` | POST | `event_type`, `lens`, `content_version`, `payload` | 202 | 事件统一信封；不含正文/PII |

> 现有 `tree?depth=`、`children`、`nodes?level=`、`node?uid=` 可在实现时映射到上述语义；对外契约以本表字段为准，不要求改路径。

### 6.2 版本与并发规则

1. 所有读请求必须带 `content_version` 或 `selection_token`；缺省时服务端用当前 published，但响应必须回显实际版本。
2. 响应必须含 `content_version` 与 `stale`；`stale=true` 时客户端不得把结果合并到当前版本视图。
3. `selection_token` 由客户端单调递增；服务端原样回显；客户端丢弃旧 token。
4. 版本冲突返回 `409`（`error.code=content_version_conflict`）；对象不存在返回 `410`（`missing`）；不得静默回退到最近对象。
5. `annotations` 写入缺 `content_version_id` 返回 `422`；`personal_overlays` 缺四字段返回 `422`。
6. 事件写入失败不阻塞播放/选择；本地队列重试；不写正确率字段。

### 6.3 响应示例

```json
{
  "content_version": "uuid",
  "stale": false,
  "selection_token": 42,
  "sentences": [
    {
      "uid": "uuid",
      "speaker_id": "ksenia",
      "speaker_label": "主持人",
      "color_token": "teal",
      "start_ms": 0,
      "end_ms": 3200,
      "text": "Welcome to the Sit Down, powered by HQTS.",
      "tokens": [
        {"uid": "uuid", "text": "Welcome", "start_ms": 0, "end_ms": 480, "char_start": 0, "char_end": 7}
      ]
    }
  ]
}
```

---

## 7. 交互契约

### 7.1 覆盖层三态

| 状态 | 桌面 | 手机 | 画布字幕 | 舞台字幕 | 持久化 |
| --- | --- | --- | --- | --- | --- |
| Hidden | 全屏舞台，无永久分栏 | 全屏舞台 + 底部迷你控制 | 不显示 | **必须显示当前句** | 是 |
| Peek | 画布覆盖层（建议左侧 42–50% 或底部 45%），半透明/可交互 | 底部 sheet 半展开 | **必须显示同一句/同一高亮** | 仍可见 | 是 |
| Pinned | 可拖拽分栏；舞台与画布并存 | sheet 全展开/固定 | **必须显示同一句/同一高亮** | 可见 | 是 |

- Peek/Pinned 的画布不是“另一个字幕列表”；句子文本就是 sentence 节点内容。
- Pinned 分栏可拖拽，最小画布 320px、最小舞台 280px；低于阈值自动退回 Peek。
- 覆盖层切换不重建对象图、不重新请求树/转写、不改变 URL。

### 7.2 键盘

| 键 | 动作 | 作用域 |
| --- | --- | --- |
| `Tab` | hidden↔peek；peek 时再次 Tab 收起 | 全局（焦点不在输入框） |
| `P` | peek↔pinned；pinned 再按回 peek | 全局 |
| `Esc` | peek/pinned→hidden；播放继续 | 全局 |
| `Space` | 播放/暂停 | 全局 |
| `←/→` | 后退/前进 5s | 舞台/全局 |
| `Shift+←/→` | 后退/前进 1s | 舞台/全局 |
| `↑/↓` | 画布焦点：上一/下一兄弟 | 画布 |
| `←/→` | 画布焦点：父/第一个子节点 | 画布 |
| `E` | 展开/折叠焦点子树 | 画布 |
| `F` | 聚焦选中对象 | 画布 |
| `0` | fit 素材 | 画布 |
| `R` | 循环当前选择 | 全局 |
| `V` | 显式显示/隐藏视频轨 | 全局 |
| `?` | 快捷键帮助 | 全局 |

- 画布拿到焦点时方向键导航节点；`Alt+方向键` 或舞台焦点下方向键 seek。
- `Tab` 在输入框/笔记编辑器中不劫持；用 Esc 退出编辑后再生效。
- 所有快捷键在 `prefers-reduced-motion` 下行为不变，只取消动画。

### 7.3 覆盖层焦点与焦点顺序

- Hidden：焦点在舞台（播放按钮 → 进度条 → 字幕开关）；Tab 唤出画布后焦点进画布当前节点。
- Peek：焦点进入画布；Esc 收起后焦点回舞台播放按钮。
- Pinned：画布与舞台都可聚焦；Tab 键按“舞台控制 → 画布树 → 检查器 → 回到舞台”循环，不困在覆盖层。
- 屏幕阅读器：画布提供 `tree/treeitem` 镜像；当前句/ token 用 live region 播报，但播放中每秒最多 1 次，避免刷屏。

### 7.4 点击与循环

| 操作 | 行为 |
| --- | --- |
| 单击 word | 选中该词；`loop={word.startMs,word.endMs}`；seek 到起点并播放；两处高亮该词 |
| 单击 chunk | 选中该语块；loop=语块范围；播放 |
| 单击 sentence | 选中该句；loop=句子范围；播放 |
| 单击 paragraph | 选中该段；loop=段落范围；播放 |
| `Shift+单击` | 只选中，不播放、不改 loop |
| 双击对象 | 选中 + 聚焦到对象主 LOD + 居中；不改变 loop |
| 点击空白 | 清除选择；保留播放与 loop（用户可 R 关闭） |

- “只循环该范围”= loop start/end 精确等于对象 `start_ms/end_ms`；不得扩到整句/整段。
- 若对象无独立时间（summary）：禁用循环并提示“派生节点无独立时间”，不假装循环。
- 循环中改变选择：200ms 稳定后 loop 切到新对象；不叠加多个 range。
- 0+1 不做多选、不做 A–B 拖选（A–B 属后续 Learn 增强）；但 loop 数据模型支持任意 range。

### 7.5 字幕与 follow

- 播放中：当前 token 在舞台字幕与画布 sentence 节点同时高亮；当前句自动滚入视野。
- 手动滚动（滚轮/触摸/拖动进度条）→ `follow=false`，不自动拉回；播放继续。
- 状态栏/舞台出现“跟随关闭 · 恢复”按钮；点击恢复 `follow=true` 并滚到当前句。
- 选择对象不自动恢复 follow；只有按钮/F 恢复。
- 字幕开关只影响字幕可见性，不删除转写数据；关闭后画布仍显示句子文本（若画布可见）。
- 舞台字幕必须显示当前句；即使视频暂停/缓冲，也显示最后一次已知句，不显示空白。

### 7.6 移动端 bottom sheet

- 三停靠：hidden（迷你条）→ peek（45%）→ pinned（85%）；拖拽手柄切换，松手吸附。
- 画布在 sheet 内可平移/缩放；舞台视频保持顶部可见；不横向溢出。
- 触控目标 ≥44×44px；节点小于 44px 时点击聚类下钻，不缩小热区。
- 底部安全区适配 `env(safe-area-inset-bottom)`；字幕不被 home indicator 遮挡。

### 7.7 明确不做

- 不做多选/框选/Shift 范围选择；
- 不做播放列表/片单；
- 不做 Edit 模式/结构切分合并 UI；
- 不做遮罩/ Attempt；
- 不做“右侧完整句子列表”；
- 不做两份转写数据或两个媒体实例。

---

## 8. 移动端、键盘与可访问性

| 项 | 契约 | 验收 |
| --- | --- | --- |
| 触控 | 所有主控制 ≥44×44px；sheet 手柄 ≥44px 高 | C-01/C-08 移动截图 + DOM 测量 |
| 字幕字号 | 桌面 ≥18px，移动 ≥16px；用户可 3 档调节 | 视觉走查 + 设置持久化 |
| 字幕对比度 | 文本/背景 ≥4.5:1；有半透明底衬 | 对比度计算 |
| 字幕开关 | 可关闭；关闭后不删除数据；再开恢复当前句 | 手动 + DOM |
| reduced motion | 覆盖层/滚动动画取消，状态瞬时切换 | `prefers-reduced-motion` 模拟 |
| 屏幕阅读器 | 画布 `tree/treeitem` 镜像；当前句 live region；按钮有名称 | axe/手动 |
| 焦点顺序 | 舞台控制 → 画布树 → 检查器 → 回舞台；Esc 可退出 | 键盘走查 |
| 线性列表回退 | 提供“大纲列表”只读视图，同对象/同动作；不作为默认 | 可访问性验收 |
| 色彩 | 说话人颜色 + 标签/图标双通道；选中/播放/循环形状可区分 | 色盲模拟 |
| 横向溢出 | 390×844 全状态 `scrollWidth <= innerWidth` | C-08 |

---

## 9. 验收

### 9.1 八条 Given/When/Then（可直接转 Playwright）

**C-01 全屏 Hidden 的当前字幕**
**Given** 打开演示素材，viewer 无历史状态
**When** 不按任何键，等待首帧稳定
**Then**
- 页面无永久左右分栏（画布默认不可见）；
- 舞台全屏/主区域可见，显示当前句字幕；
- 播放头所在 token 有高亮；字幕不是空白；
- 页面不存在“完整句子列表”面板。

**C-02 Tab 覆盖层与双投影同步**
**Given** 素材正在播放（playhead 在句内）
**When** 按 Tab 唤出 Peek，观察 1s；再按 Esc
**Then**
- 画布出现，且当前句节点显示与舞台**同一句**文本；
- 两处当前 token 高亮一致（同一 uid/同一词）；
- 只有一份 transcript 请求（无第二次全量转写请求）；
- Esc 后画布收起，播放位置与播放/暂停状态保持（±200ms），不回到句首。

**C-03 点对象只循环该范围**
**Given** Peek 或 Pinned，播放头在素材内
**When** 依次单击 word、chunk、sentence、paragraph
**Then**
- 每次 `loop.startMs/endMs` 精确等于该对象范围；
- 视频/音频/字幕同步（无 >200ms 漂移）；
- 舞台字幕与画布高亮指向同一对象/同一 token；
- 不出现第二个 loop range、不扩到父级范围。

**C-04 缩放只展开焦点路径**
**Given** 画布在 L0 或 L2，存在未展开子树
**When** 选中一个 sentence 并缩放到其主 LOD/双击聚焦
**Then**
- 只展开焦点节点、祖先链与直接子节点；
- 不批量展开所有兄弟/所有章节；
- 展开请求数有界（≤焦点路径节点数）；
- 世界坐标不重排，选择不丢失。

**C-05 手动滚动暂停 follow**
**Given** 播放中且 follow=true，字幕/画布自动跟随
**When** 手动滚轮/触摸滚动字幕或画布
**Then**
- follow 立即变 false，视图不再被拉回；
- 播放头继续前进，播放不暂停；
- 出现“恢复跟随”按钮；点击后 follow=true 并滚到当前句。

**C-06 刷新恢复**
**Given** 已设置 overlay=pinned、panel 打开 notes、viewport 缩放 1.6、选择某句、playhead=33.2s
**When** 刷新页面/重新打开同一 viewer+material+lens
**Then**
- overlay/panel/viewport/selection/playhead 全部恢复；
- 恢复后为暂停态，不自动播放；
- 选择按 exact/moved/missing 解析并显示状态；
- 无 console/page error。

**C-07 L4 两轴而非单词列表**
**Given** 画布缩放到 L4 或选中一个 word
**When** 打开 L4 层
**Then**
- 同时出现 morpheme 与 letter_cluster 两类 occurrence（至少各 1 个）；
- 每个 occurrence 显示切分/组合与定义摘要；
- 不出现“整篇单词列表”；
- `definition_ref` 指向已发布知识版本，响应 `pinned=true`。

**C-08 摘要/问题/说话人/时间层级**
**Given** 演示素材种子已重建
**When** 查看素材摘要、问题树、句子列表
**Then**
- 摘要含谁/主题/关键点/为什么值得学四要素；
- 每个问题有非空答案与锚点；
- 句子有 speaker、颜色/标签、正确顺序；
- 时间只以小字次级信息出现，不是主标题；
- 页面标“演示素材/演示结构”。

### 9.2 数据不变量验收 D-01–D-04

| ID | 断言 | 测试方式 |
| --- | --- | --- |
| D-01 | canonical 同级无重叠、ordinal 单调、子范围覆盖于父范围 | pytest 遍历 seed：每父节点排序后检查 `start < prev_end`（允许静音 gap）、`child.start>=parent.start && child.end<=parent.end` |
| D-02 | 个人结构允许自由但返回空洞/重叠提示 | API/服务层创建 split/merge overlay fixture；读模型返回 `warnings[]` 含 `gap/overlap`，不静默修正 |
| D-03 | 拆分/合并更新子范围且不复制正文 | split：两子范围分区父范围；merge：范围=min start–max end；payload 只含 uid/边界，无 `text_surface` |
| D-04 | 旧尝试不因新版本静默重解释 | 版本解析器单测：attempt 绑 vN，指针到 vN+1 → `stale=true`、`base_version=vN`、不自动 rebind；新尝试需显式创建 |

- D-01 在 0+1 必须绿；D-02/D-03 用服务层 fixture（UI Edit 不做）；D-04 用解析器单测，第三刀接 attempts 表后复用。
- 8 条 C + 4 条 D 全绿才算本刀通过；任何一条红不得进入第 2 刀。

### 9.3 验收证据

- Playwright 桌面 1280×800、移动 390×844 各一轮；C-01–C-08 全过。
- 截图：Hidden、Peek、Pinned、L4、移动 sheet 各一张。
- 网络日志：transcript 请求次数证明“只有一份”；事件日志：loop/selection/overlay 事件。
- pytest：D-01–D-04 + 种子结构断言；无 console/page error。

---

## 10. 演示脚本

| # | 操作 | 应看到 |
| --- | --- | --- |
| 1 | 打开 `/workbench?viewer=…` | Hidden 全屏舞台，当前句字幕 + 当前词高亮；无分栏、无句子列表 |
| 2 | 点播放 | 字幕逐词跟随；说话人标签/颜色正确 |
| 3 | 按 Tab | 画布 Peek；同一句、同一词高亮；无第二次转写请求 |
| 4 | 点一个 word | 只循环该词；两处高亮该词；视频/音频/字幕同步 |
| 5 | 点一个 paragraph | 只循环该段；范围不扩到整章 |
| 6 | 缩放到 L2/L3 | 只展开焦点路径；世界坐标不跳；选择不丢 |
| 7 | 手动滚轮 | follow 关闭；播放继续；按钮恢复 |
| 8 | 按 P 固定分栏并拖动 | 分栏可调；两处字幕仍同步 |
| 9 | 刷新 | overlay/panel/viewport/selection/playhead 恢复；暂停态 |
| 10 | 查看摘要/问题/L4/说话人 | 四要素、问题有答案、L4 两轴、时间小字、演示标识 |

---

## 11. 后续刀路标

| 刀 | 范围 | 关键契约 |
| --- | --- | --- |
| 第 2 刀 | Edit + 外部代理时间线 + PlayerAdapter/E0–E3 + 导出边界 | 结构切分/合并 UI、ChangeSet 提交、外部素材代理时间线、播放器能力降级 |
| 第 3 刀 | 遮罩 + 尝试 | `masks`/`attempts` 建表；版本绑定；掩码快照；旧尝试 stale |
| 4a | 知识层 L0–L3、对比托盘、媒体/来源 | 定义版本、来源/证据、对比；不改变对象模型 |
| 4b | 舞台字幕特效 | 动效/逐字入场；不改变转写数据与时间 |
| 4c | 嘴旁字幕 | 仅 A 级/AI 视频；前置见 §11.3 |

每刀仍先交 `CUT_X.md`，用户确认后开工。

### 11.1 第 2 刀：Edit 与外部代理时间线

- Edit：切分/合并只写个人覆盖层，不改 canonical；四字段固定；提交 ChangeSet 是显式动作。
- 外部素材：官方嵌入/播放器 API + 代理时间线；不下载、不转存；平台字幕只作参考。
- 导出：见 §11.2；0+1 不做。

### 11.2 E0–E3 与导出边界（第 2 刀实现，现在锁定）

| 级别 | 媒体形态 | 能力 | 导出 |
| --- | --- | --- | --- |
| E0 | 自有/授权文件（A 级） | 全功能：精确 seek/rate/波形/词级；PlayerAdapter 原生 | 可服务端 ffmpeg 渲染导出（后续刀实现） |
| E1 | 平台官方嵌入/API（B 级） | 受平台限制的 play/pause/seek/rate；能力探测 | 只能时间码/链接/学习卡片，不导出媒体 |
| E2 | 普通外部链接（C 级） | 只读时间码/文本结构；不能控制播放 | 只能时间码/链接/学习卡片 |
| E3 | 参考轨道（无音频字节） | 只显示时间码/字幕/结构；**不画真波形**，标“参考轨道” | 只能学习卡片/时间码 |

**导出规则**：

- “不能导出媒体”只约束 E1/E2/E3 外部素材；A 级自有内容可走服务端 ffmpeg 渲染导出（后续刀）。
- 外部素材导出只允许：时间码、原链接、学习卡片（文本/笔记/问题），不得含媒体字节。
- 导出必须显示来源、许可、能力级别；不把“参考轨道”伪装成可下载音频。

**PlayerAdapter 接口（现在锁定）**：

```ts
interface PlayerAdapter {
  isReady(): Promise<boolean>;
  getDuration(): number | null;
  getCurrentTime(): number;
  seek(ms: number): Promise<void>;
  play(): Promise<void>;
  pause(): void;
  setRate(rate: number): Promise<void>;
  capabilities(): {
    preciseSeek: boolean;
    rate: boolean;
    waveform: boolean;
    wordTiming: boolean;
    mediaExport: boolean;
  };
}
```

- 能力 flags 必须驱动 UI：不支持精确 seek 时禁用循环/精确 seek 并说明；不支持 rate 时隐藏倍速。
- 无音频字节（E3）不画真波形，只画时间刻度/参考条，并标“参考轨道”。
- 0+1 只有 E0 本地演示媒体；PlayerAdapter 可在第 2 刀接入，但 UI 不得假设所有素材全能力。

### 11.3 4c 嘴旁字幕前置

- 仅对 A 级自有/AI 生成视频启用；外部 B/C 级默认不做。
- 前置能力：说话人分离（diarization）、人脸跟踪、主动说话人检测（ASD）。
- 单人镜头可简单回退到固定嘴部区域；多人/遮挡/镜头切换必须回退到普通字幕，不硬贴。
- AI 生成视频若自带人脸/说话人元数据，优先使用元数据；没有则显式标“未启用”。
- 嘴旁字幕是深度体验，不是核心学习闭环；不阻塞 0+1/第 2/3 刀。

---

## 12. ROI 指标

| 指标 | 定义 | 怎么记录 | 优先级 |
| --- | --- | --- | --- |
| 理解率 | 看完一段后的快速理解题正确率/自评 | `comprehension_check` 事件：material/version/lens/overlay_mode/正确数；0+1 可只埋点不做面板 | P0 |
| 记忆保持 | 24h/7d 延迟回忆或掩码后回忆 | `recall_check` 事件 + 后续 attempts；第 3 刀接遮罩 | P0（遮罩优先） |
| 参与度 | 播放完成率、循环次数、overlay 切换、会话时长 | `play/pause/loop_set/overlay_change` 采样事件 | P1 |
| 认知负荷 | 单题心理努力（Paas 1–9）或 NASA-TLX 简版 | `mental_load` 事件：1–9 + overlay_mode；不采集正文 | P1 |
| 偏好 | Hidden/Peek/Pinned 选择、字幕字号/开关 | `preference` 事件 + viewer state | P2 |

- 遮罩（第 3 刀）优先验证记忆保持；嘴旁字幕（4c）只作为深度体验指标，不作为核心学习闭环 KPI。
- 所有事件带 `content_version/lens/overlay_mode`，不含用户文本正文/PII；0+1 只埋点，不做分析后台。
- 基线未建立前不宣称学习效果；数值只用于迭代比较。

---

## 13. 风险与未决

| 风险/未决 | 影响 | 处理 | 阻塞 0+1？ |
| --- | --- | --- | --- |
| ASR/对齐误差 | 词级时间/边界不准，循环范围漂移 | 0+1 用现有 66 句/701 词对齐；显示置信度/允许人工校正（后续）；不伪造 | 否 |
| 真实素材未接入 | 只有演示素材，外部能力未验证 | 0+1 明确演示；第 2 刀接外部代理时间线 | 否 |
| AI 未接入 | 问 AI/摘要生成不可用 | 显示“AI 未接入”；摘要/问题用种子；不生成假回答 | 否 |
| 隧道 URL 会变 | 验收链接失效 | 验收记录当前 URL + 重新生成；不把 URL 写进契约常量 | 否 |
| 种子重建工作量 | 4 章→2 section 需重排 66 句 | 保留句子/词边界，只改父级与 speaker/摘要；写迁移/种子报告 | 否 |
| L4 定义质量 | 词根/拼读定义可能不准确 | 种子标 confidence/source；不确定标“待复核”；不冒充词典 | 否 |
| PlayerAdapter 平台差异 | E1 能力不一致 | 第 2 刀做能力探测 + UI 降级；0+1 不承诺外部 | 否 |
| 单人/多人嘴旁字幕 | 4c 多人遮挡失败 | 4c 前置 diarization/ASD；失败回退普通字幕 | 否（4c） |
| 旧文档冲突 | 实现两套口径 | 本文 §0.2 列 superseded；实现前只读本契约 | 否 |

---

## 14. 完成定义（0+1 DoD）

- [ ] C-01–C-08 全部通过（Playwright 桌面 1280×800 + 移动 390×844）。
- [ ] D-01–D-04 全部通过（pytest/服务层 fixture/解析器单测）。
- [ ] 种子重建完成：1 素材、2 说话人、2 section、4 paragraph、66 句、摘要四要素、问题有答案、L4 两轴；页面标“演示素材/演示结构”。
- [ ] 只有一份转写数据；无右侧完整句子列表；Hidden/Peek/Pinned 双投影同步。
- [ ] 刷新恢复 overlay/panel/viewport/selection/playhead；恢复后暂停。
- [ ] 桌面/手机截图；公开 URL 可访问；零 console/page error、零横向溢出。
- [ ] 测试绿（pytest + web + Playwright）；lint/health 门禁通过。
- [ ] 文档与种子提交到 `design/material-brief-v1`；**不 push、不合并 master**。
- [ ] 回报含：URL、验收逐条、变更文件、迁移/种子、已知限制、下一刀。

---

## 附录 A：本刀钉死的 10 个决定

| # | 决定 |
| --- | --- |
| 1 | 删除“左侧字幕栏”；画布与舞台是同一转写的两个投影，不是两份数据 |
| 2 | Hidden 全屏舞台必须有当前字幕；Peek/Pinned 画布必须显示同一句/同一高亮 |
| 3 | 默认 Hidden；Tab=Peek，P=Pinned，Esc=收起且播放位置不变 |
| 4 | 单击词/语块/句/段=只循环该对象范围并播放；Shift+单击=只选 |
| 5 | 0+1 只做 1 素材/2 说话人/2 section；不硬造 4 章；Out 明确列在 §1.2 |
| 6 | Note/Annotation/Edit 现在必须有 content_version；Mask/Attempt 第三刀建表但字段现在锁定 |
| 7 | 结构不变量：canonical 无重叠/顺序；个人结构提示空洞/重叠；拆分合并更新子范围；旧尝试不静默重解释 |
| 8 | 版本链按 ADR 0024；occurrence 默认 pin 知识版本，升级显式 |
| 9 | 第 4 刀拆 4a/4b/4c；4c 仅 A 级/AI 视频，多人/遮挡回退 |
| 10 | 导出只限外部不可导出媒体；A 级可 ffmpeg；E0–E3 + PlayerAdapter 能力降级现在锁定 |
