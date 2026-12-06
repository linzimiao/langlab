# ADR 0013 · 字幕作为独立包与数据化渲染契约

- 状态：proposed（v0.3 设计，待实现验证）
- 日期：2026-12-06
- 决策者角色：工程负责人（设计稿，等待评审）
- 关联：`docs/architecture/v0.3-module-architecture.md`、`docs/data-model-v0.3.md`、ADR 0012

## 背景

v0.2 的字幕能力内嵌在听力模块中：`SubtitleTwin` 组件读取 `Cue`，按时间轴高亮，标准/口语双轨切换。v0.3 中，字幕需求扩展为：

- 视觉编码：语调、停顿、填充词、修正、连读/弱读、句法层级；
- 多层折叠/展开：句法层、现象层、注释层可独立开关；
- 多来源复用：听力、阅读（音频定位）、口语（示范/回放）、写作（朗读预览）都可能需要字幕；
- 独立 API 与独立渲染契约。

如果继续把字幕放在听力模块内，其他模块要么复制渲染逻辑，要么依赖听力模块内部实现，违背“自由组合”。同时字幕的视觉编码和折叠状态有独立的数据模型，不属于听力会话。

## 选项

1. **继续内嵌听力模块**：改动最小；但字幕无法被其他模块复用，听力模块被其他模块反向依赖。
2. **共享 React 组件库（无独立服务）**：避免重复实现；但视觉编码规则、折叠分组、token 数据仍散落在调用方，没有稳定契约。
3. **独立后端模块 + 独立前端包 + 数据化渲染契约**：字幕有自己的 schema、API、版本和数据表；渲染契约只传数据（token、层级、锚点、折叠组），不传 HTML；各模块通过端口/插槽组合。
4. **服务端渲染字幕为 HTML/SVG**：前端简单；但样式不可主题化、不可交互、不可访问性定制，且把表现层耦合进后端。

## 决策

采用 **选项 3**：字幕是独立支持模块，后端 schema `subtitles`，前端包 `@langlab/subtitles`，通过 `subtitles.renderer` 端口与 `subtitles.renderer` 插槽被其他模块消费。

### 边界

- 字幕模块拥有：`subtitles.documents`、`subtitles.tokens`、`subtitles.preferences`；token 视觉属性（tone、pause、filler、repair、linking、syntax_depth）与时间锚点。
- 字幕模块不拥有：媒体文件、听力会话、阅读文档、评分。它只接收 `source_type/source_id`，通过 `transcript.source` 端口解析来源。
- 其他模块不得直接读 `subtitles.*` 表，只能调用字幕 API 或渲染端口。

### 渲染契约

- 输入：文档版本、语言包、显示偏好（层开关、字号、对比度、折叠状态）。
- 输出：纯数据 `RenderDocument`，包含 `tokens[]`、`layers[]`、`anchors[]`、`fold_groups[]`、`diagnostics[]`；禁止返回 HTML 字符串。
- token 字段：`id`、`text`、`start_ms`、`end_ms`、`kind`、`tone`、`pause_after_ms`、`repair_of`、`linking`、`syntax_depth`、`fold_group_ids`。
- 前端负责主题、排版、交互与无障碍；相同契约可渲染为行内字幕、阅读边注、口语示范条。
- 契约版本 `contract_version` 随 `GET /api/v1/subtitles/capabilities` 返回；破坏性变更升主版本。

### 折叠模型

- 折叠组是通用能力，落在 `core.fold_groups` / `core.fold_group_members`，字幕与阅读共用；组有 `scope`（`sentence`/`paragraph`/`document`）、`default_state`、`layer`。
- 折叠只影响展示，不删除 token；导出/复制仍可获取完整文本。
- 前端折叠状态本地持久化，匿名可用；登录后同步到 `subtitles.preferences`。

### 视觉编码原则

- 每个维度最多一种主要视觉通道，避免叠加冲突：语调用音高曲线/颜色，停顿用间距，填充词用弱化样式，修正用删除线+箭头，连读用下弧线，句法层级用缩进/边线。
- 颜色不是唯一信息载体，必须同时提供形状/文字/ARIA 标签，满足色盲与屏幕阅读器。
- 视觉编码由语言包声明（如声调语言 vs 重音语言），字幕包只负责渲染声明，不硬编码语言规则。

### API

- `GET /api/v1/subtitles/capabilities`
- `GET /api/v1/subtitles/documents/{document_id}`
- `GET /api/v1/subtitles/documents/{document_id}/render?mode=&layers=`（返回 `RenderDocument`）
- `GET /api/v1/subtitles/documents/by-source?source_module=&source_id=`
- `GET/PATCH /api/v1/subtitles/preferences`

## 后果

正面：

- 字幕可被听/说/读/写复用，新增模块不需要重写字幕；
- 渲染契约稳定、可测试、可版本化，前后端可并行开发；
- 视觉编码与折叠状态有独立数据模型，支持多语言差异化；
- 服务端不产出 HTML，主题与无障碍由前端控制。

负面/约束：

- 多一层包与契约版本管理；调用方需适配 `RenderDocument`；
- 字幕文档需要从现有 `subtitle_versions` 迁移/派生，存在一次性回填成本；
- 折叠组跨字幕/阅读共用，需要约定 `scope` 语义，避免两边解释不一致；
- 视觉编码规则需要语言包与设计共同维护，初期规则集不可能覆盖所有现象。

## 复审触发

- 出现第三种渲染目标（如视频烧录、PDF 导出），数据化契约不足；
- `RenderDocument` 体积超过前端性能预算（单文档 > 5000 token）；
- 需要实时字幕/流式转写，渲染契约需要增量更新；
- 折叠组语义在字幕与阅读之间出现冲突；
- 语言包需要完全不同的视觉编码，现有 token 字段无法表达。
