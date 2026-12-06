# 文件生命周期规范 v0.1

> 适用范围：`/data/shared/langlab/` 治理的项目，以及其当前托管的 `/data/shared/media-lab/` Segment 01 文件。  
> 生效日期：2026-12-06。  
> 本规范只定义规则与建议；**v0.1 不执行任何删除、移动、覆盖**。

## 1. 目的与原则

目标是让文件在“创建—使用—归档—清理”全过程中可回答四个问题：**它是谁、从哪来、给谁用、什么时候可以删**。为此遵循五条原则：

1. **单一事实源**：`MANIFEST.yaml` 是文件身份与状态的唯一事实源；`MANIFEST.md` 与 `file-ledger.html` 只是派生视图，不手工维护。
2. **先登记，后使用**：新增文件先分配台账 ID 与用途，再进入交付链路；禁止“先放进去再说”。
3. **不静默删除**：删除前必须核对派生关系、保留策略与唯一副本；删除后保留台账记录（墓碑），不把历史抹掉。
4. **血缘可追溯**：源文件、中间件、交付物、证据之间用 `derived_from` / `used_by` 明确上下游。
5. **轻量可执行**：不引入数据库、不强制 Git、不要求迁移；用 YAML + 一个生成脚本 + 一次月度审计即可运行。

## 2. 目录职责

| 目录 | 职责 | 是否进入 Git | 说明 |
| --- | --- | --- | --- |
| `data/` | 原始数据、中间件、证据、日志 | 默认否 | 体积大、可再生或含敏感临时信息；用 manifest 记录 |
| `artifacts/` | 对外交付物：字幕、JSON、音频、HTML、截图 | 是（大文件用 LFS/附件） | 需可独立分发、可校验 |
| `docs/` | 规范、ADR、质检报告、处置建议 | 是 | 文本为主，评审重点 |
| `scripts/` | 可复用脚本与生成器 | 是 | 不存放模型、媒体、密钥 |
| `MANIFEST.yaml` | 逐文件台账 | 是 | 唯一事实源 |
| `MANIFEST.md` / `file-ledger.html` | 派生台账 | 是（生成物） | 不手工改；由 `scripts/build_ledger.py` 生成 |

在 v0.1 中，真实文件仍位于 `/data/shared/media-lab/`；`data/` 与 `artifacts/` 只是未来规范占位。迁移时必须同步修改 `path`、`future_path`、`checksum` 与引用关系。

## 3. 文件分类

| 类别 | 定义 | 典型例子 | 默认存放 | 默认状态 |
| --- | --- | --- | --- | --- |
| `source` | 外部获取或人工编写的源材料，改动会改变下游 | 公开音频流、HTML 模板 | `data/` 或 `scripts/` | active |
| `intermediate` | 由源文件生成、可重建的中间产物 | 全片 WAV、声道拆分、封面帧 | `data/` | active/temp |
| `final` | 对外交付、需要版本管理的成果 | 逐字 SRT、词级 JSON、音频、HTML | `artifacts/` | active |
| `evidence` | 支撑结论或验收的证据，不直接交付 | ASR 原始输出、VAD/说话人、截图、日志 | `data/evidence/` | archived |
| `doc` | 解释、质检、决策文档 | QC 报告、交叉核对、ADR | `docs/` | active |
| `script` | 可执行代码 | ASR、构建、测试、台账生成 | `scripts/` | active |
| `temp` | 明确可丢弃的临时文件 | cookies、签名 URL、测试音频、临时 MP4 | `data/temp/` | temp |
| `environment` | 工具链缓存，不属于项目资产 | faster-whisper / sherpa 模型 | 环境目录 | active/archived |

分类看“在链路中的角色”，不看扩展名：同一个 `.json` 可以是 `final`（词级 JSON）、`evidence`（ASR 原始输出）或 `temp`（接口响应）。

## 4. 命名规范

### 4.1 新文件

```text
<project>_<segment>_<content>_<variant>.<ext>
```

- 全小写 ASCII，单词用下划线；不使用空格、中文、括号、`final_final`、`new`、`copy`。
- 片段号固定两位：`seg01`、`seg02`；项目前缀固定：`seg01_`。
- 版本用 `_v1`、`_v2`；首次交付可省略 `_v1`，但 manifest 的 `version` 必须写 `v1`。
- 变体用语义后缀：`_verbatim`、`_cleaned_reference_only`、`_words`、`_qc`、`_crosscheck`。
- 临时文件以 `tmp_` 开头，或放在 `temp/` 下；临时文件不进入 `artifacts/`。
- 日期用 ISO 8601：`2026-12-06`；不要用 `1206`、`Dec6`。

示例：

```text
seg01_verbatim_v2.srt
seg01_verbatim_words_v2.json
seg01_qc_report_v2.md
tmp_proto_media_2026-12-06.mp4
```

### 4.2 既有文件

v0.1 **不改名**。`out/seg01_cleaned_reference_only.srt`、`work/proto_media.mp4` 等历史名称保持不变，通过 manifest 的 `id`、`purpose` 和 `notes` 解释。未来迁移时再按新规范命名，并在 `future_path` 中记录目标名。

## 5. 元数据字段

`MANIFEST.yaml` 的每个文件条目必须包含以下字段：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 是 | 台账稳定标识，按类别+路径排序分配；一旦分配不随改名变化 |
| `path` | 是 | 当前真实绝对路径；v0.1 不移动 |
| `future_path` | 是 | 未来规范路径（相对 langlab）；临时文件/环境缓存为 `null` |
| `category` | 是 | 见第 3 节 |
| `purpose` | 是 | 一句话说明“是什么、为什么存在” |
| `source` | 是 | 来源、生成方式或上游仓库/接口 |
| `derived_from` | 是 | 上游文件 ID 列表；无上游写 `[]` |
| `used_by` | 是 | 下游消费者 ID 列表；无下游写 `[]` |
| `format` | 是 | SRT/JSON/Markdown/WAV/MP4/PNG/HTML/YAML 等 |
| `version` | 是 | `v1`、`pass1`、`source`、`upstream` 等 |
| `status` | 是 | draft/active/deprecated/archived/temp；缺失记录用 missing |
| `retention` | 是 | 见第 8 节 |
| `delete_when` | 是 | 具体事件或期限；禁止写“以后”“看情况” |
| `owner` | 是 | 资产负责人；项目文件为 `langlab`，模型为 `environment` |
| `rebuildable` | 是 | yes（本地可重建）/ partial（部分或需人工）/ no（不可重建）/ external（仅能外部重新获取） |
| `rebuild_note` | 是 | 重建方式、成本与限制 |
| `checksum` | 是 | `md5:<hex>`；缺失文件为 `null` |
| `size_bytes` | 是 | 字节数；缺失文件为 `null` |
| `notes` | 是 | 限制、已知问题、敏感提示；不得写密钥本身 |
| `scope` | 是 | `project` 或 `environment` |

派生关系必须双向一致：若 A 的 `derived_from` 包含 B，则 B 的 `used_by` 应包含 A。新增/修改后用 `scripts/build_ledger.py` 重新生成视图并抽查。

## 6. 生命周期状态

```text
draft ──验收──> active ──被取代──> deprecated ──保留期满──> archived
                   │                                      │
                   └──────────项目结束/证据归档────────────┘

temp ──验收/清理条件满足──> deleted（台账保留墓碑）
missing：预期路径不存在，作为异常记录，不计入文件总数
```

| 状态 | 含义 | 允许的操作 | 禁止的操作 |
| --- | --- | --- | --- |
| `draft` | 正在制作，未验收 | 修改、覆盖、重生成 | 对外发布、被下游引用 |
| `active` | 当前有效，可被引用 | 读取、派生、发布 | 未登记就改内容 |
| `deprecated` | 已被新版取代，仍保留 | 读取、对照、归档 | 新下游引用、继续修改 |
| `archived` | 不再活跃，作为历史/证据保留 | 读取、审计、迁移 | 删除（除非保留期满且审批） |
| `temp` | 临时文件，预期清理 | 读取、再生、删除（按条件） | 作为唯一交付物、进入发布包 |
| `missing` | 预期存在但实际缺失 | 记录、重取、影响分析 | 静默忽略、假装存在 |

状态是**元数据**，不是文件系统动作。`archived` 不等于移动到归档目录；`deprecated` 不等于删除。v0.1 只改 YAML 字段，不动文件。

### 6.1 状态转换规则

- `draft → active`：通过验收（内容、格式、校验和、下游可用）。
- `active → deprecated`：出现明确替代版本，或上游源失效；在 `notes` 写替代者 ID。
- `deprecated → archived`：保留期满、项目阶段结束或不再需要快速访问。
- `active → archived`：证据类文件在交付验收后归档；不删除。
- `temp → deleted`：满足 `delete_when`，且无下游依赖、无唯一副本；删除后保留条目，`status` 改为 `deleted` 并在 `notes` 写删除日期与原因。
- `missing`：发现路径缺失时新增/更新记录；不要从 manifest 中删掉历史条目。

## 7. 创建前检查

新增文件前按顺序检查：

1. **是否已有同用途文件**：按 `purpose`、`derived_from`、文件名搜索 manifest；能复用就不新建。
2. **用途一句话能说清**：说不清说明分类或边界有问题。
3. **路径与命名**：符合第 4 节；未来路径写入 `future_path`；临时文件放 `temp/` 或 `tmp_` 前缀。
4. **类别与状态**：按第 3、6 节选择；不确定时先 `draft`。
5. **保留策略与删除条件**：`retention` + 具体 `delete_when`；临时文件必须写。
6. **血缘**：列出 `derived_from`；预填下游 `used_by`，没有就写 `[]`。
7. **敏感与授权**：是否含 cookie、token、签名 URL、个人信息、未授权素材；敏感文件必须标 `temp/immediate`，且不进入 Git/发布包。
8. **格式与体积**：按第 11 节检查；超过 5 MB 的交付物考虑 Git LFS/对象存储。
9. **写入后校验**：计算 md5 与字节数，更新 manifest；运行 `python3 scripts/build_ledger.py`。
10. **验收**：确认下游能读取、页面能打开、字幕能解析；把验收证据登记为 `evidence`。

## 8. 保留与清理

### 8.1 保留策略

| `retention` | 含义 | 默认 `delete_when` |
| --- | --- | --- |
| `permanent` | 长期保留，版本化 | 不删除；新版验收后旧版归档 |
| `project-lifetime` | 项目周期内保留 | 项目归档或可稳定重建后 |
| `evidence-archive` | 证据归档 | 验收后 180 天，且最终稿仍可复核 |
| `until-superseded` | 被新版替代后可清理 | 新版验收后 |
| `with-artifact` | 随某个交付物保留 | 交付物新版本验收后 |
| `delete-after-acceptance` | 验收后删除 | Segment 验收通过后 |
| `immediate` | 立即清理（敏感/过期） | 发现后立即；v0.1 不执行 |
| `environment-cache` | 环境缓存 | 环境回收时 |

### 8.2 删除标准

只有同时满足以下条件才允许删除：

1. 状态为 `temp`，或 `deprecated` 且保留期满，或 `archived` 且明确批准；
2. `used_by` 为空，或所有下游已归档/替代；
3. 不是唯一副本：`derived_from` 可在本地或公开源重建，或已有归档副本；
4. 校验和、大小、删除原因已记录；
5. 负责人确认，且在 manifest 中保留墓碑（`status: deleted`、`deleted_at`、`reason`）。

**绝对禁止**：删除 `final`/`doc`/`source` 的唯一副本；删除唯一证据；用 `rm -rf` 清理未知目录；删除前不查 manifest；用清空文件代替删除。

### 8.3 清理顺序

1. 标记 `deprecated`，观察 30 天（轻量冷静期）。
2. 确认无下游引用，记录校验和。
3. 移入隔离目录（如未来 `data/temp/quarantine/`）保留 7 天；v0.1 不执行。
4. 删除并保留墓碑；重建台账。

v0.1 对 `work/cookies*.txt`、`work/*_url.txt`、`work/playurl*.json` 等敏感文件只标记 `immediate`，不执行删除；由负责人在确认无复现需求后处理。

## 9. 归档与迁移

- **归档**：只改 `status: archived` 与 `retention`，文件留在原位；必要时在 `notes` 写归档原因。
- **迁移**：按 `future_path` 逐批执行；每批更新 `path`、`checksum`、`derived_from`/`used_by`，并重建台账。禁止一次性批量移动后补记录。
- **命名迁移**：历史名称可保留；新名称写入 `future_path`，迁移完成后再改 `path`。
- **引用更新**：字幕/HTML/文档中的相对链接必须同步；迁移后跑一次原型与台账验收。
- **模型缓存**：不迁移进项目目录；保持 `scope: environment`，只记录用途与 md5。

## 10. 审查与审计

### 10.1 频率

- 每次交付/发布后：重建台账，核对统计与关键交付物 md5。
- 每月或每个 Segment 结束时：全量审计一次（文件数、大小、缺失、哈希、临时文件）。
- 变更 `MANIFEST.yaml` 后：抽查 5 条派生关系是否双向一致。

### 10.2 可执行检查

文件数与大小：

```bash
find /data/shared/media-lab -type f | wc -l
du -sb /data/shared/media-lab
```

缺失与哈希核对（只读，不修改）：

```bash
cd /data/shared/langlab
python3 - <<'PY'
import hashlib, os, yaml
d = yaml.safe_load(open('MANIFEST.yaml'))
bad = []
for f in d['files']:
    p = f['path']
    if not os.path.exists(p):
        bad.append((f['id'], 'MISSING', p)); continue
    if f.get('checksum'):
        h = hashlib.md5(open(p,'rb').read()).hexdigest()
        if 'md5:' + h != f['checksum']:
            bad.append((f['id'], 'HASH', p))
print('checked', len(d['files']), 'issues', len(bad))
for row in bad[:20]: print(*row)
PY
```

台账重建与一致性：

```bash
cd /data/shared/langlab
python3 scripts/build_ledger.py
python3 - <<'PY'
import yaml
d = yaml.safe_load(open('MANIFEST.yaml'))
print(d['totals'])
print(d['counts'])
PY
```

### 10.3 审计记录

审计结果写入 `docs/` 下的月度记录或在 `MANIFEST.yaml` 的 `notes` 标注；发现哈希不符时：

1. 不覆盖原文件；
2. 标记 `notes: checksum-mismatch @ date`；
3. 查清是内容变更、传输损坏还是路径替换；
4. 重新生成或恢复后更新 `checksum`；
5. 若是未授权变更，保留原文件并升级处理。

## 11. 格式规范

### 11.1 SRT（字幕）

- **用途**：逐字稿/参考字幕的通用交换格式，播放器与编辑器可直接加载。
- **为什么**：纯文本、兼容性最好、时间轴直观；适合人工校对与交付。
- **内容规则**：
  - UTF-8 无 BOM，LF 换行；禁止 CRLF 混用。
  - 序号从 1 连续递增；时间格式 `HH:MM:SS,mmm`；箭头前后各一个空格。
  - 逐字稿保留填充词、重复、口误、自纠；停顿用 `[pause X.Xs]`，不伪造台词。
  - 说话人前缀 `Ksenia:` / `Nick:`；不要用 HTML 标签、ASS 覆盖代码、颜色样式。
  - 清理版必须命名为 `*_cleaned_reference_only.srt`，并在文件头或 README 声明“仅参考”。
  - 不把烧录字幕直接当逐字稿来源；差异写入校对报告。
- **验收**：能被 ffmpeg/VLC/播放器解析；条数与 JSON cues 一致；无空字幕块；时间单调不重叠。

### 11.2 JSON（结构化数据）

- **用途**：词级时间、置信度、说话人、停顿、修正/不确定标记的机器可读载体。
- **为什么**：保留 SRT 丢失的词级信息，供交互原型、检索和二次分析。
- **内容规则**：
  - UTF-8；顶层至少包含 `source`、`segment`、`asr`、`words`、`cues`、`pauses`、`corrections`、`uncertain`。
  - 时间单位为秒，浮点保留 3 位小数；`start < end`；词按时间升序。
  - 每个词含 `w/start/end/prob/speaker`；cue 含 `id/start/end/speaker/text/words`。
  - `prob` 为 0–1；`uncertain` 必须能定位到时间与文本；`corrections` 记录 from/to/reason。
  - 不写 NaN/Infinity；不写密钥、cookie、签名 URL；不把 base64 媒体塞进 JSON。
  - 生成后 `python3 -m json.tool file.json > /dev/null` 校验；大文件可用 `jq`。
- **验收**：词数、cue 数、停顿数与 QC 报告一致；抽样词时间与音频对齐；原型能加载。

### 11.3 Markdown（文档）

- **用途**：QC 报告、ADR、规范、处置建议、README。
- **为什么**：可 diff、可评审、渲染轻量；适合与代码同仓。
- **内容规则**：
  - UTF-8；ATX 标题（`#`）；表格用于字段/对比；代码块标注语言。
  - 链接使用相对路径；不嵌入 base64 图片；大图放 `artifacts/` 并在 manifest 登记。
  - 日期用 ISO 8601；数字带单位；结论与限制分开写。
  - QC/校对报告必须含：来源与访问限制、片段边界、语言/说话人、ASR 配置、逐字策略、抽检、不确定项、环境、局限。
  - 不复制大段受版权保护的原文；引用需标注来源与用途。
- **验收**：标题层级连续；表格列数一致；相对链接可打开；无遗留 TODO 当结论。

### 11.4 WAV（音频）

- **用途**：ASR 输入、试听、验收的权威音频。
- **为什么**：无压缩、无解码歧义、时间轴稳定；比 MP4 更适合作为音频母本。
- **内容规则**：
  - PCM s16le，16 kHz，单声道；RIFF/WAVE；无压缩、无 DRM。
  - 时长与片段边界一致（224.600 s）；开头不补静音、结尾不裁切语义。
  - 文件名含 `16k_mono`；不把 44.1 kHz 立体声直接当交付音频。
  - 生成后 `ffprobe` 核对采样率/声道/时长；记录 md5。
- **验收**：`ffprobe` 显示 `pcm_s16le / 16000 Hz / 1 channel`；试听无爆音/截断；ASR 可复现。

### 11.5 MP4（视频）

- **用途**：原型播放、演示、临时审阅。
- **为什么**：浏览器兼容性好；可内嵌到单文件 HTML。
- **内容规则**：
  - H.264 + AAC；分辨率与源一致或明确降采样；时长与片段一致；无 DRM。
  - **MP4 不是逐字稿的事实源**；字幕以 SRT/JSON 为准。
  - 临时 MP4 必须标 `temp`，写 `delete_when`；删除前确认 HTML 内嵌副本或归档副本存在。
  - 不把完整原视频、未授权素材长期放在 `artifacts/`；大文件用对象存储/附件。
- **验收**：Chrome/Edge `file://` 可播放；音画偏移可接受（本项目实测 0 ms）；文件大小与 manifest 一致。

### 11.6 PNG/JPEG（截图与证据）

- **用途**：验收截图、烧录字幕帧、关键帧、联系表。
- **为什么**：无失真（PNG）或高压缩（JPEG），便于人工核对与归档。
- **内容规则**：
  - 证据帧保留原始裁剪/时间点，不美颜、不修字、不重新压缩到失真；文件名含时间点（如 `k_129.4.jpg`）。
  - 截图标注视口尺寸；桌面 1440 宽、移动 390 宽；不遮挡关键 UI。
  - 截图与对应 HTML/版本绑定；HTML 更新后重新截图，旧图归档。
  - 大图不塞进 Markdown/base64；用相对路径引用并登记 manifest。
- **验收**：能看清字幕/控件；尺寸与备注一致；与对应交付物版本匹配。

### 11.7 HTML（单文件原型/台账）

- **用途**：可直接双击打开的原型或台账。
- **为什么**：零安装、零后端、易分发；适合验收与演示。
- **内容规则**：
  - 单文件：CSS/JS 内联；媒体 base64 内嵌；**禁止任何外部请求**（CDN、字体、埋点、API）。
  - 中文 UI，英文内容保持原文；`file://` 下可用；不依赖构建工具。
  - 不写 cookie/token；不加载本地绝对路径资源；不弹窗索要权限。
  - 原型数据来自最终 JSON/SRT；台账数据来自 `MANIFEST.yaml`；不手工双写。
  - 体积控制：本项目原型 7.26 MB；超过 15 MB 时改用 HTML + 媒体 zip。
- **验收**：无控制台错误；无外部请求；关键交互（播放/跳转/切换/搜索）通过；截图与版本一致。

### 11.8 YAML（台账）

- **用途**：`MANIFEST.yaml` 及未来配置。
- **为什么**：人类可读、可 diff、可被脚本消费；比 CSV 更能表达嵌套血缘。
- **内容规则**：
  - UTF-8；2 空格缩进；禁止 Tab；键名用 snake_case。
  - 每个文件条目字段完整（第 5 节）；ID 唯一且稳定；列表用 `[]` 而不是空字符串。
  - 字符串含 `:`、`#`、引号时加引号；中文直接写，不用转义。
  - `checksum` 统一 `md5:<hex>`；`size_bytes` 为整数；时间 ISO 8601。
  - `MANIFEST.yaml` 手工维护；`MANIFEST.md`/`file-ledger.html` 只由脚本生成。
- **验收**：`python3 -c "import yaml; yaml.safe_load(open('MANIFEST.yaml'))"` 通过；统计与磁盘一致；派生关系双向一致。

## 12. 本项目应用

| 当前路径 | 类别 | 说明 |
| --- | --- | --- |
| `src/audio_raw.m4s` | source | 公开音频流母本，27 MB；保留 |
| `audio/full_16k_mono.wav` | intermediate | 全片 16 kHz WAV，可重建；保留到项目归档 |
| `audio/seg01_16k_mono.wav` | final | 交付音频，永久保留 |
| `out/seg01_*.{srt,json,md,html}` | final/doc | 7 项主要交付物，永久/版本化 |
| `work/asr_*.json`、`work/diar_*`、`work/vad_*` | evidence | 原始识别证据，归档 |
| `work/subs/*`、`work/frames/k_*`、`work/frames/qc_*` | evidence | 烧录字幕截图/关键帧；原视频已删除，不可本地重建 |
| `work/*.py` | script | 构建/测试脚本；`build_outputs.py` 已标记 deprecated |
| `work/cookies*`、`work/*_url.txt`、`work/playurl*.json` | temp | 敏感/过期，`immediate`；未删除 |
| `work/proto_media.mp4` | temp | 唯一独立视频片段，pending-delete；删除前确认 HTML |
| `models/**` | environment | 4.45 GiB 模型缓存，38 个文件，md5 已记录 |

### 12.1 已知例外

1. **历史命名不统一**：`seg01_cleaned_reference_only.srt` 与 `build_cleaned.py` 输出名不一致；v0.1 不改名，记录在 manifest 与处置建议。
2. **构建脚本漂移**：`build_outputs.py` 断言 698 词，最终 701 词；标记 deprecated，重跑前必须修正。
3. **原视频缺失**：`src/video_raw.m4s` 已删除；截图类证据是唯一影像来源，优先归档。
4. **模型缓存**：单列 `environment`，不进入项目 Git；md5 仅本机完整性核对。
5. **临时 MP4**：虽为 `temp`，但删除会影响独立视频演示；先验收 HTML 内嵌副本。

## 13. 违规处理

- 发现未登记文件：先补 manifest，再决定保留/删除；不得直接清理。
- 发现哈希不符：不覆盖原文件；标记 `checksum-mismatch`，查因后更新。
- 发现路径缺失：新增 `missing` 记录，分析下游影响；不得静默删除引用。
- 发现敏感文件进入 Git/发布包：立即停止发布，轮换凭据（如适用），从历史中清理，并记录事件。
- 发现重复文件：保留一个权威副本，其余标记 deprecated；写清替代关系后再清理。

## 14. 变更记录

| 版本 | 日期 | 变更 |
| --- | --- | --- |
| v0.1 | 2026-12-06 | 首版：分类、命名、元数据、状态、保留/清理、审计、8 种格式规范；建立 Segment 01 台账 |
