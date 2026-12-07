# 多粒度对齐设计（v0.2）

> 状态：baseline · 最后校验：2026-12-06 · 负责人角色：工程 + 语料
> 实现：`migrations/versions/0003_four_domains.py`、`0014_subtitle_alignment_versioning.py`、`db/seed_listening.py`、`api/domains/listening/`
> 数据：Segment 01（0–224.6 s）；701 词 / 220 块 / 66 句 / 102 现象，2243 条词链接。

## 1. 为什么“一句字幕”不够

传统播放器只有一条字幕轨：一句一行，点击整句跳转。但真实听力困难发生在更细的地方：

- 用户可能只听不懂 **一个词**（`commitment`）；
- 也可能听不懂 **一个语块**（`as well as`）；
- 还可能听不出 **一个语音现象**（`that you` 说成 `that'cha`）；
- 或者问题根本不在局部，而是 **整句语速/语调**。

如果只有句级粒度，用户点击后只能整句重播，无法回答“到底哪里没听清”；产品也无法知道“该补词、补块还是补连读”。所以需要**多粒度对齐**：同一段媒体上同时存在词、块、句、现象四种锚点，并且彼此有层级/交叉关系。

## 2. 四层模型

| 层级 | 英文 | 作用 | 典型时长 | 本语料数量 |
| --- | --- | --- | --- | ---: |
| 词 | `word` | 最小可点击单位；词典/发音/复习的挂载点 | 0.1–0.6 s | 701 |
| 语块 | `chunk` | 意群/呼吸群；比词更接近“听感单位” | 0.4–2.5 s | 220 |
| 句 | `sentence` | 完成/复习/跟读的最小单元 | 1–12 s | 66 |
| 现象 | `phenomenon` | 横切标签：连读、弱读、同化、省音、缩约、闪音、填充词、自我修正 | 0.2–1.5 s | 102 |

**层级不是四选一，而是同时存在。** 0014 起每套完整对齐轨属于 `core.alignment_versions` 的一个版本：既有数据在迁移时生成 `baseline-v1`，seed 只有在整轨内容哈希变化时才克隆新版本；unit 的内容不可修改，旧事件引用的 unit 永久保留。读取端默认解析每个 segment 的最新版本，历史版本仍可按 `alignment_version_id` 查询。 前端可以切换“词/块/句/现象”显示模式，但数据层始终保留全部层级；切换只影响交互焦点，不改变事实。

### 2.1 树：sentence → chunk → word

```text
sentence "I am Ksenia and I am joined today by Nick White."  2840–5400 ms
├── chunk "I am Ksenia and I am"                            2840–4020 ms
│   ├── word I       2840–2900
│   ├── word am      2900–2960
│   ├── ...
├── chunk "joined today by Nick"                            4020–5160 ms
└── chunk "White."                                          5160–5400 ms
```

- `core.alignment_units.parent_id` 指向父单元；句的 `parent_id` 为 `NULL`。
- 每个词单元有且只有一个直接父块；每个块有且只有一个父句（本语料约束，见 §7 边界情况）。
- `core.alignment_unit_words` 保存“单元 ↔ 词 occurrence”的多对多链接，用于：
  - 句/块/现象快速展开到词；
  - 一个词被多个现象引用（例如弱读 + 连读）；
  - 保持词形与 occurrence 的区分（同一单词在语料中出现多次）。

### 2.2 现象：横切链接，不是第五层

现象不是词的父级，而是**挂在句上、跨词标注**的标签：

```text
sentence "Do you think that you can ...?"          110980–...
├── phenomenon linking      "that you"  → that'cha   66440–66760
├── phenomenon assimilation "do you"    → d'you      110980–111440
└── phenomenon contraction  "I am"      → I'm        2840–3080
```

- `level='phenomenon'` 的单元有 `phenomenon_kind`，并可通过 `alignment_unit_words` 关联到 1–N 个词。
- 现象可以**不连续**（例如 `going to` 中间插入停顿），也可以跨块边界；因此不能用简单的树父子关系表达。
- 同一个词可以同时属于“弱读”和“连读”两个现象；查询时按 `phenomenon_kind` 过滤。

### 2.3 现象类型定义

| kind | 中文 | 解释 | 本语料例子（标准形 → 口语还原） |
| --- | --- | --- | --- |
| `linking` | 连读 | 词尾辅音与词首元音连起来 | `that you` → `that'cha`（同时涉及同化） |
| `weak_form` | 弱读 | 功能词在非重读位置弱化 | `to` → `/tə/`、`and` → `/ən/` |
| `assimilation` | 同化 | 相邻音相互影响，发音部位靠近 | `do you` → `d'you` |
| `elision` | 省音 | 某些音被吞掉 | `next day` 中 `/t/` 脱落 |
| `contraction` | 缩约 | 助动词/系动词与主语合并 | `I am` → `I'm`、`going to` → `gonna` |
| `flapping` | 闪音 | 美音中 `/t/` 在元音间读得像 `/d/` | `better` → `bedder` |
| `filler` | 填充词 | `um`、`uh`、`you know` 等非实义词 | 口语中的犹豫标记 |
| `self_repair` | 自我修正 | 说话人改口、重复、修正 | `I mean...`、半句重启 |

> 这些标签是**描述性**的，不是“错误”。目标是帮助学习者理解真实口语，而不是要求他们说成播报腔。

## 3. 时间模型

### 3.1 半开区间

所有区间使用 `[start_ms, end_ms)`：

- 相邻块 `[66,860)` 与 `[860,1280)` 不重叠；
- 循环播放时不会把边界帧播两遍；
- 判断“当前词”时用 `start <= t < end`，最后一个词在句尾用 `<=` 兜底。

### 3.2 三种时间来源

| 来源 | 精度 | 用途 | 本语料 |
| --- | --- | --- | --- |
| 强制对齐（forced alignment） | 词级 ±30–80 ms | 初始锚点 | 主来源 |
| 人工修订 | 可到 ±10 ms | 修正错误边界 | 部分已确认 |
| 规则/LLM 生成 | 块/现象级 | 语义分组与标签 | 辅助来源 |

- `confidence` 为 0–1 的数值；`is_verified` 表示人工确认。
- 前端对低置信度词显示虚线下划线（当前演示数据均已人工检查到可用水平）。
- `source` 记录来源（`forced_alignment`、`rule`、`llm`、`human` 等），便于回溯与重跑。

### 3.3 倍速播放

媒体时间轴不随 `playbackRate` 改变；0.25x–4x 只改变墙钟推进速度。因此：

- 对齐数据只存一份媒体时间；
- 循环/点击/进度全部用媒体时间；
- 事件里的 `playback_rate` 单独记录，用于分析“用户在多快的速度下仍听不懂”。

## 4. 文本即标签（text-as-label）的媒体同步

核心思想：**字幕文本本身就是标签，不需要另一套时间轴。** 每个 cue/word/chunk 都有稳定 ID 和时间区间；播放器用 `currentTime` 反查当前单元，用单元 ID 驱动高亮、点击和循环。

```text
媒体 currentTime ──► activeCueIndex(cues, t) ──► cue.id
                                        ├──► 高亮当前行
                                        ├──► 当前词（word.start <= t < word.end）
                                        └──► 用户点击 → unit.start/end → seek + loop
```

优点：

1. **单一事实源**：文本、时间、层级都在同一张表，不会出现“字幕改了、时间轴没改”。
2. **可点击**：任何层级的标签都能直接映射到时间区间。
3. **可访问**：屏幕阅读器读文本，键盘用户按 Tab 选词，行为与鼠标一致。
4. **可扩展**：新增语言/翻译只是给 cue 增加字段，不改变同步机制。

实现细节：

- 播放器只渲染**当前句**和前后各一句，避免 66 句全部挂 DOM；
- 当前词用二分/线性扫描（66 句规模下线性足够），不引入复杂索引；
- 字幕点击 = `seek(unit.start)` + 可选循环；双击 = 进入循环；
- 视频/音频共用同一套 `useMediaPlayer`，只是绑定的元素不同。

## 5. 生成流水线

### 5.1 总览

```text
原始媒体 ──► 抽音轨/转码 ──► ASR（faster-whisper）──► 人工校对文本
                                                         │
                                                         ▼
                                              强制对齐（词级时间）
                                                         │
                              ┌──────────────────────────┼──────────────────────────┐
                              ▼                          ▼                          ▼
                        句子切分（标点/停顿）      语块切分（规则+LLM）      现象标注（规则+LLM）
                              │                          │                          │
                              └──────────────────────────┴──────────────────────────┘
                                                         ▼
                                              人工复核（抽样/重点）
                                                         ▼
                                              发布（is_verified / confidence）
```

### 5.2 各步骤要点

1. **文本准备**：ASR 输出 + 人工校对；保留原始 ASR 版本，不覆盖。文本错误会直接污染对齐，必须先解决。
2. **强制对齐**：用声学模型把每个词对齐到时间；输出词级 `start/end` 与置信度。长静音、笑声、重叠说话是主要失败点。
3. **句子切分**：以标点、停顿、语法完整性为主；口语中的半句/重启单独处理（见 §7）。
4. **语块切分**：优先按意群/呼吸群；规则（标点、连词、介词短语）+ LLM 建议；块边界必须落在词边界上。
5. **现象标注**：规则先覆盖高频模式（`going to`→`gonna`、`want to`→`wanna`、`do you`→`d'you`），LLM 补充上下文相关例子；每条现象必须能链接到具体词。
6. **人工复核**：优先检查低置信度、长句、现象密集处；复核后写 `is_verified=true`，保留 `source` 与修改记录。

### 5.3 为什么不是“全自动”

- 对齐错误会直接导致点击跳错位置，用户体验比没有标注更差；
- 现象标注带主观性（是否算连读、是否算弱读），需要统一口径；
- 本语料仅 224.6 s，人工复核成本可控；规模化时用“自动 + 抽样复核 + 用户反馈”闭环。

## 6. 质量指标

| 指标 | 定义 | 目标（P1） |
| --- | --- | --- |
| 词边界误差 | 人工标注与自动对齐的 `abs(start_diff)` 中位数 | ≤ 80 ms |
| 句覆盖率 | 有句级单元的 cue 占比 | 100% |
| 块覆盖率 | 有块级单元的句子占比 | ≥ 95% |
| 现象精确率 | 人工抽查中标注正确的比例 | ≥ 90% |
| 现象召回率 | 抽查样本中被标出的真实现象比例 | ≥ 70%（先保精确） |
| 对齐可用率 | 点击后 1.5 s 内能听到目标词的比例 | ≥ 98% |
| 用户纠错率 | 用户点击后立即再点相邻单元的比例 | 越低越好，需结合内容难度 |

**不要用“标注数量”当质量指标。** 102 条现象不代表比 80 条更好；精确率优先。

## 7. 边界情况与处理

| 情况 | 风险 | 处理 |
| --- | --- | --- |
| 连读跨词 | 单词边界与听感边界不一致 | 词级仍按词典边界；现象层单独标注跨词区间 |
| 同一词多次出现 | 用词形 ID 会混淆 | 一律用 `word_occurrence_id`；词形只在词典表 |
| 静音/笑声/掌声 | 强制对齐把静音算进词 | 检测非语音区间；词区间不覆盖长静音 |
| 重叠说话 | 两个说话人同时说 | 当前语料无严重重叠；未来按 speaker 分层 |
| ASR 错词 | 文本错 → 对齐错 | 人工校对优先；保留 `source` 便于重跑 |
| 自我修正/半句 | 句子不完整 | 允许句子单元不完整；`self_repair` 现象标注改口处 |
| 极短词（`I`, `a`） | 点击区域太小 | UI 最小点击热区 24 px；词级仍保留真实区间 |
| 极长句 | 循环范围过大 | 句内再分块；默认循环块而不是整句 |
| 媒体转码 | 时间戳漂移 | 转码保持时间基；发布前用抽样点校验 |
| 多语言/翻译 | 文本层膨胀 | 翻译作为 cue 的附加字段，不改变对齐 |

## 8. 分阶段落地

### P0（v0.2，已完成）

- 单段（Segment 01）手工/半自动对齐：701 词、220 块、66 句、102 现象；
- 数据库表、约束、索引、只增触发器；
- 播放器四级切换、点击 seek、循环、双字幕；
- 对齐查询 API（分页）与编辑 PATCH（需登录 + CSRF）。

### P1（下一阶段）

- 自动流水线脚本化：输入新 Segment → 输出候选对齐 → 人工复核队列；
- 复核 UI：波形 + 文本 + 拖拽边界 + 一键确认；
- 质量抽样任务与指标看板；
- 用户反馈（“这里对不上”）进入复核队列；
- 批量导入 5–10 个 Segment，验证流水线稳定性。

### P2（规模化）

- 主动学习：优先复核模型不确定/用户高频纠错的片段；
- 多说话人分离与重叠处理；
- 跨段落的语块/现象统计与课程编排；
- 与口语评分共享音素级时间轴（`pronunciation_events`）。

## 9. 当前实现与数据

### 9.1 数据事实（2026-12-06）

```sql
SELECT level, count(*) FROM core.alignment_units GROUP BY level;
-- chunk 220 | phenomenon 102 | sentence 66 | word 701

SELECT phenomenon_kind, count(*) FROM core.alignment_units
WHERE level='phenomenon' GROUP BY 1 ORDER BY 2 DESC;
-- contraction 54 | weak_form 20 | linking 11 | filler 6
-- elision 5 | assimilation 3 | flapping 2 | self_repair 1

SELECT count(*) FROM core.alignment_unit_words;  -- 2243
```

### 9.2 API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/listening/segments/{id}/player` | 一次返回 segment/media/playback/levels/cues/units/preview |
| GET | `/api/v1/listening/segments/{id}/alignments?level=word&limit=...` | 分页查询某一层级 |
| PATCH | `/api/v1/listening/alignments/{unit_id}` | 人工修正文本/时间/现象；需登录 + CSRF |

> 注意：player 的 `units` 只含 chunk/sentence/phenomenon（388 条），词锚点嵌套在 `cues[].words` 中；这是为了减小 payload（约 400 KB）。前端在需要词级列表时从 cues 派生，不重复请求。

### 9.3 前端行为

- 层级切换：词/块/句/现象；
- 点击任意单元：seek 到 `start`，可选循环；
- 循环：A-B 区间 + `requestAnimationFrame` 检测 `currentTime >= end` 后回到 `start`；
- 双字幕：标准文本 vs 口语还原（`spoken_text`），可切换/同时显示；
- 词级循环显示到 0.1 s（`0:02.8–0:03.1`），避免短词显示成 `0:00–0:00`。

## 10. 验收标准（可执行）

```bash
# 1) 层级计数
psql -d langlab -c "SELECT level, count(*) FROM core.alignment_units GROUP BY 1 ORDER BY 1;"
# 期望：chunk 220 / phenomenon 102 / sentence 66 / word 701

# 2) 每个词有父块、每个块有父句
psql -d langlab -c "
SELECT level, count(*) FILTER (WHERE parent_id IS NULL) AS orphan
FROM core.alignment_units GROUP BY 1 ORDER BY 1;"
# 期望：sentence 66 orphan（正常）；chunk/word/phenomenon 0

# 3) 区间合法
psql -d langlab -c "
SELECT count(*) FROM core.alignment_units WHERE end_ms <= start_ms;"
# 期望：0

# 4) 现象都有 kind
psql -d langlab -c "
SELECT count(*) FROM core.alignment_units
WHERE level='phenomenon' AND phenomenon_kind IS NULL;"
# 期望：0

# 5) 点击跳转可用（演示脚本）
#    打开 /#/listening → 选择“词”层级 → 点击 “commitment” → 播放头落在词区间
```

产品验收：

- 任意点击一个词/块/句/现象，播放头在 300 ms 内到达该区间起点；
- 循环 3 次后停止，播放头不越过 `end_ms`；
- 切换双字幕，文本与音频保持同步；
- 低置信度/未复核单元有视觉区分（当前数据均已达到可用水平）。

## 11. 与其它文档的关系

- 架构边界：`docs/architecture/four-domain-architecture.md`
- 表结构/索引：`docs/data-model-v0.2.md`
- 事件如何记录点击/循环：`docs/product/learning-data-sedimentation.md`
- API 字段/错误：`docs/architecture/domain-api-contracts.md`
- 演示步骤：`docs/operations/listening-demo.md`
