# Changelog

All notable changes to this project are documented here. Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows SemVer. Proprietary license; no remote configured.

## [Unreleased]

### Added

- **Preview 垂直切片（镜头工作台）**：新增 `/workbench` 画布优先工作台，结构树/思维导图、L0–L4 语义缩放、视口记忆、缩略图、三轨舞台（视频/波形/文本）、选择总线三处同步、检查器任意对象笔记/掩码、底部状态栏与窄屏布局。
- **工作台 API**：`GET /api/workbench/materials/{id}/structure`（树 + 转写 + token/occurrence 锚点 + 版本）、viewer state 读写、任意层级 annotations CRUD、个人切分/合并/导出/删除、`simulate-version` 与 `activity_events` 双写。
- **个人覆盖层**：`core.personal_overlays` 四字段（base_version_id/origin/status/proposed_change）只引用 canonical；虚拟拆分段/合并段读取时生成不落库；canonical 升级后标“基于旧版本”。
- **Learn 垂直切片（精听）**：`/workbench` 新增 Learn 镜头，沿用同一画布/选择/视口记忆；句循环、拖选 A–B 区间循环、语块整体播放、0.5–2.0x 倍速与三轨显隐；句/语块/词级笔记与掩码带徽标并在刷新后还原；默认目标“精听 3 遍 / 标记 5 个词”含进度、完成与持久化；个人起点“从这句开始”跨刷新/重开保留。
- **AI 与轻反馈**：Ask AI 面板展示对象/时间/历史上下文，明确“AI 未接入”且不伪造回答，问题与上下文以事件和标注留痕；太难/太简单/不感兴趣写入 `feedback_light` 事件。
- **Preview 打磨**：词级字幕高亮与自动滚动（缺失词时间按句内字符比例插值，已有锚点不变）；首屏懒加载 L0–L2、词/字母组合按需加载（首屏负载下降约 70%）；空/加载/错误/离线状态、缩略图、键盘 1–5/Space 与双指缩放；窄屏 <768px 三面板标签、44px 触控目标、零横向溢出。
- **懒加载 API**：`/tree?depth=4`、`/children`、`/nodes`、`/node` 与 `/transcript` token 流；Segment 01 生成 1,010 节点结构树（4 章/12 段/66 句/210 语块/701 词/15 字母组合）与 5 条知识条目版本。

### Changed

- `/health`、`/api/v1/stats`、`verify.sql`、healthcheck 与备份校验统一为 9 schema、113 基表/12 视图与 Alembic head `0018_learn_slice`；OpenAPI 扩展至 123 paths。
- 工作台文档 `SCREENS.md`、`ACCEPTANCE.md`、`PRODUCT.md`、`DOMAIN.md`、`INTERACTION.md` 与 ADR 0027 更新为 Preview/Learn 已实现口径；两镜头均只交付切片范围。

### Data & migration

- 新增 Alembic `0017_workbench_slice`：加法式新增 `core.content_versions`、`core.structure_segments`、`core.annotations`、`core.annotation_targets`、`core.personal_overlays`、`core.viewer_states`，并扩展 `core.activity_events` 的工作台事件列与索引；迁移前全量备份 `.backups/langlab-20261209T135150Z.dump`。
- 新增 Alembic `0018_learn_slice`：加法式新增 `core.viewer_states.start_intent`、`learning_state`、`rate`（0.5–2.0），并扩展 `core.activity_events` 事件白名单（7 个 Learn 事件）；迁移前全量备份 `.backups/langlab-learn-20261209T214724Z.dump`。
- 回滚：`alembic downgrade 0017_workbench_slice` 仅删除 0018 新列并恢复旧事件 CHECK；`downgrade 0016_envelope_lexicon` 仅删除 0017 新表/列；既有数据不受影响。

### Verification

- 全量 Health Gate 16/16：269 tests、coverage 86.1%、mutation 67.5%（293 killed / 141 survived）、备份恢复 113 表/12 视图/RTO 1.79s、checker 7/7。
- `tests/test_workbench_api.py` 10/10（含懒加载、transcript token、Learn 状态往返与事件审计）；Playwright L-01–L-08 与 P-01–P-08 全部通过，零 console/page error。
- 公开隧道 1280×800 与 390×844 截图零 console error、无横向溢出；首屏懒加载请求 118,805 B，较全量 395,252 B 下降约 70%。

## [0.11.0] - 2026-12-07

### Added

- **资源归属校验（P0 加固）**：writing/guidance 会话按创建时的登录用户或匿名主体校验，跨主体读写统一 404；匿名凭证由 HttpOnly cookie 下发，支持 header/query 复用。
- **研究密钥 fail-closed**：`RESEARCH_PII_KEY` 在非 local 环境缺失时启动失败，本地默认仅用于开发。
- **字幕/对齐版本化（2A）**：字幕与对齐轨道按内容哈希生成不可变版本，utterance 固定字幕版本，四域读取解析最新对齐版本。
- **内容注册表（2A）**：新增 `core.content_items` 统一 UUID 注册表，9 张内容表同事务双写，提供批量 dry-run 回填脚本，旧文本列保留兼容。
- **听力研究信封（2B）**：新 listening 事件在模块行权威写入后以逐事件 SAVEPOINT 镜像到 `core.activity_events`；模块表仍是权威，镜像失败不丢主事件；新增对账脚本。
- **词元/词形层（2B）**：新增 `core.lemmas`、`core.word_forms` 与确定性 UUIDv5；同词跨素材复用同一词元/词形，`words` 与 `word_occurrences` 完成回填，seed 幂等。

### Changed

- `/health`、`/api/v1/stats`、`verify.sql`、healthcheck 与备份校验统一为 9 schema、107 基表/12 视图与 Alembic head。
- 备份/恢复覆盖全部 9 schema、逐表行数与视图定义，默认保留 7 天，并附 systemd 每日定时单元。
- 版本统一为 `0.11.0`：`pyproject.toml`、`web/package.json`、`web/package-lock.json`、`api/main.py`、`api/openapi.json`、UI 品牌副标题与 `CHANGELOG.md`。
- UI 语言包种子品牌副标题/footer 更新为 v0.11.0；`make seed-language` 幂等更新。

### Data & migration

- 新增 Alembic `0013_fk_leading_indexes`：补齐 69 个 FK 前导索引与 3 个事件查询索引，`CREATE INDEX CONCURRENTLY` + `lock_timeout`。
- 新增 `0014_subtitle_alignment_versioning`、`0015_content_item_registry`、`0016_envelope_lexicon`：字幕/对齐版本、内容注册表、事件 `content_version_id`/`envelope_version` 与词元/词形表；均为加法式迁移。
- 主库 head 为 `0016_envelope_lexicon`；`0016` 在克隆库完成 up/down/up。
- 历史 2782 条 listening 事件不回填，保持模块表唯一权威；新事件 100% 双写并可通过对账脚本核验。

### Verification

- 后端 259 tests；前端 107 tests（18 files）；coverage 85.8%；mutation 67.7%（294 killed / 140 survived，阈值 60%）。
- 预合并 8/8：verify/lint/test/web-test/mutation/health/secrets/build；Health Gate 16/16。
- `verify.sql`：107 表/12 视图/9 schema，275 lemmas/275 forms/701 occurrences 全挂接；备份恢复 15857 行、RTO 1.67s。
- 2B 对账场景 5 条新事件 missing/mismatched/core_only 均为 0、diff=0；同词第二素材复用同一 UUID，无唯一约束冲突。

## [0.10.0] - 2026-12-07

### Added

- **句内发音现象（Phase 2B）**：逐句稿的句子行与语块行内嵌口语 ↔ 标准形式，支持展开/收起与当前句首条现象预览；句子、语块、现象共用 `AlignmentUnit` 锚点，独立发音现象列表与句内数据一致；七层详情面板复用同一组件。
- **情境提示浮层**：移除听力页常驻右侧长文，改为「提示」FAB + 抽屉；按首访、回听 ≥3 次、小测低分、停滞 45 秒、媒体错误给出 1–3 张短卡，每张卡一个可执行动作和折叠「为什么」。
- **提示状态持久化**：新增 `core.hint_states` 与 `GET/PUT /api/v1/hints/state`，按 owner + module + content + hint 记录 seen/dismissed/acted、出现次数与冷却；同一提示最多 3 次，关闭后 6 小时内不自动重开。
- **怎么练**：提示抽屉保留 3 张短卡（盲听、0.75× 逐句循环、口语/标准对照），替代长文练习区块。
- **听力设计 tokens**：字号阶梯、8pt 间距、文本色、圆角、阴影与动效时长应用到舞台、句子面板、按钮、语块/现象 chip 和提示浮层；触控 ≥44px，对比度 ≥4.5:1。

### Changed

- 听力页不再常驻显示完整引导 rail，仍可通过锚点/详情打开；提示 FAB 与引导入口互不遮挡。
- 版本统一为 `0.10.0`：`pyproject.toml`、`web/package.json`、`web/package-lock.json`、`api/main.py`、`api/openapi.json`、UI 品牌副标题与 `CHANGELOG.md`。
- UI 语言包种子品牌副标题/footer 更新为 v0.10.0；`make seed-language` 幂等更新。

### Data & migration

- 新增 Alembic `0012_hint_states`：`core.hint_states`、按登录/匿名 owner 的部分唯一索引、`module_id` / `status` 约束；仅增量表，不改四域业务表。
- OpenAPI 增加 `/api/v1/hints/state` 的 GET/PUT，共 106 paths；`alembic current` 为 `0012_hint_states (head)`。
- 回滚：`alembic downgrade 0011_onboarding_progress` 仅删除提示状态表；业务数据与评分不受影响。

### Verification

- 后端 232 tests；前端 107 tests（18 files）；coverage 86.3%；mutation 68.0%（295 killed / 139 survived，阈值 60%）。
- 预合并 8/8：verify/lint/test/web-test/mutation/health/secrets/build；Health Gate 16/16，Confidence 49/100 Medium（raw 75.5）。
- 真实 Chromium E2E：40 项检查全部通过、0 console/page error；10 张桌面/390px 截图；覆盖句内发音一致性、提示触发/冷却/关闭、tokens 与移动端。
- 无评分、排序或学习规则变更；无生产环境。

## [0.9.0] - 2026-12-07

### Added

- **固定舞台与逐句工作区（Phase 2A）**：听力页视频、特效字幕与选中信息固定在顶部，字幕带固定 2–3 行；右侧句子模块即逐字稿，默认按句并保留「全文」折叠开关；七层标注改为选中项详情抽屉，素材信息、遥测与「这段材料对你有帮助吗」收进默认收起的「详情/反馈」抽屉。
- **容器内跟随播放**：新增 `useFollowScroll`，播放时高亮当前句、词/语块与字幕 token，只在句子列表、Alignment 列表、字幕容器内滚动；滚轮/触摸/点选暂停自动跟随，舞台提供「跟随播放」恢复开关。
- **一次性引导**：新增 `core.onboarding_states` 与 `GET/PUT /api/v1/onboarding/state`，按用户（或匿名 UUID）+ 模块 + 素材只出现一次；localStorage 只做防闪烁缓存，顶栏提供「重新看引导」并可跳过。
- **共享学习容器**：阅读、口语、写作接入 `study-page` 容器、折叠能力契约/详情；口语参考片段与写作任务卡固定在列内，阅读 token 定位改为容器内滚动。
- 前端单测：句子模块、详情抽屉 7 个用例；Playwright 采集脚本与 62 项检查、13 张桌面/390px 截图。

### Changed

- 删除独立 66 句完整逐字稿面板，逐字稿与句子操作合并到右侧句子模块；点击句子、词、语块只更新选中态并 seek+play，不再把整页滚到七层标注。
- 引导侧栏默认收起，只保留右下角短入口和顶栏重看入口；详情抽屉打开时聚焦面板但不改变页面滚动位置。
- 版本统一为 `0.9.0`：`pyproject.toml`、`web/package.json`、`web/package-lock.json`、`api/main.py`、`api/openapi.json`、UI 品牌副标题与 `CHANGELOG.md`。
- UI 语言包种子品牌副标题/footer 更新为 v0.9.0；`make seed-language` 幂等更新。
- CORS 允许 `PUT`，用于引导状态写入。

### Data & migration

- 新增 Alembic `0011_onboarding_progress`：`core.onboarding_states`（owner/module/content/status/version、双唯一索引），仅增量表，不改四域业务表；`alembic current` 为 `0011_onboarding_progress (head)`。
- 回滚：`alembic downgrade 0010_language_foundation` 仅删除引导状态表；业务数据与评分不受影响。

### Fixed

- 修复点击侧栏/播放/抽屉打开导致整页跳转的问题；自动跟随不再调用 `scrollIntoView`。
- 修复字幕 token 空格丢失与当前词不高亮；修复移动端来源按钮换行与横向溢出。

### Verification

- 后端 225 tests；前端 91 tests（15 files）；coverage 86.2%；mutation 67.3%（292 killed / 142 survived，阈值 60%）。
- 预合并 8/8：verify/lint/test/web-test/mutation/health/secrets/build；Health Gate 16/16，Confidence 49/100 Medium（raw 75.5）。
- 真实 Chromium E2E：62 项检查全部通过、0 console/page error；覆盖 sticky 舞台、容器内跟随、点句不跳页、去逐字稿、详情抽屉、引导只出现一次、四域容器与 390×844 移动端。
- 无评分、排序或学习规则变更；无生产环境。

## [0.8.0] - 2026-12-06

### Added

- **交互基础改造 Phase 1**：新增共享播放器 `PlayerControls`（播放/暂停、±5/10s、进度、音量/静音、0.25–4x 倍速、A-B 循环、字幕开关、全屏），听力/阅读/字幕工作台共用；保留原有 A-B/重复与学习逻辑。
- 站点级时间锚点跳转规则 `activateSeek`/`nudgeSeek`：token、折叠组、三层对照表、视频底部字幕条均可点击跳转，可选 arm A-B loop 与当前项高亮；支持 Enter/Space 与可见焦点。
- 键盘快捷键：Space 播放/暂停、←/→ 5s、↑/↓ 音量；移动端 44px 点击目标。
- 前端交互测试：`PlayerControls`、`seek`、`MediaStage`、`SubtitleRenderer` 用例；真实 Chromium E2E 覆盖听力/阅读/字幕与 390×844 移动端。

### Changed

- 字幕工作台 token 由“仅选中”改为选中 + seek + loop；阅读 token 跳转默认保持循环；折叠组与三层对照表按时间锚点跳转。
- 视频底部字幕条改为可点 token（原 `pointer-events:none`），不阻挡视频区域点击；纯介绍文字保持不可点。
- 版本统一为 `0.8.0`：`pyproject.toml`、`web/package.json`、`web/package-lock.json`、`api/main.py`、`api/openapi.json`、UI 品牌副标题与 `CHANGELOG.md`。
- UI 语言包种子品牌副标题/footer 更新为 v0.8.0；`make seed-language` 幂等更新。

### Fixed

- 修复字幕 token 只选中不跳转、阅读 token 跳转不循环、折叠/对照表无法按时间锚点跳转、底部字幕条不可点。
- 修复 Git worktree 内 `check-the-checker` fixture 未重写 canonical `MANIFEST` 路径导致预合并门禁失败。

### Verification

- 后端 220 tests；前端 84 tests（13 files）；coverage 86.0%；mutation 67.5%（293 killed / 141 survived，阈值 60%）。
- 预合并 8/8：verify/lint/test/web-test/mutation/health/secrets/build；Health Gate 16/16，Confidence 49/100 Medium（raw 75.5）。
- 真实 Chromium E2E：`E2E PASS`，0 page/console error；移动端 44px 与无横向溢出断言通过。
- 无数据库 schema/migration 变更；无学习逻辑变更。独立复核为同仓库脚本化 + 作者自审（self-review only）。

## [0.7.0] - 2026-12-06

### Added

- **治理加固 Phase 0（试点）**：合并流程与 pre-merge 门禁、mutation 失败 run 阻断、pre-commit 启用、CI 支持 master/main 且测试库隔离、版本统一 0.7.0、回滚 runbook、历史密钥扫描记录。详见 `docs/engineering/merge-process.md`、`docs/runbooks/rollback.md`、`docs/releases/v0.7.0.md`。
- v0.7 阶段 7：多语言底座（zh/en 跑通 + ja stub，不改模块代码）。Migration `0010_language_foundation` 新建 `language` schema 7 表（registry/learner_languages/settings/ui_messages/content_tags/assessment_adapters/events）；`public` 35 张应用表与 `LICENSE` 不变。
- 语言注册表 3 包（zh/en active、ja stub）× 8 项能力声明；版本化 UI 文案 340 条（zh 163 / en 163 / ja 14）；适配器注册表 3 条（rule-baseline-en、rule-baseline-zh、noop-ja）。
- 逐 key 回退链 exact → primary base → default zh：`ja` 解析为 `ja → zh`、149 个 key 回退；缺失 key 渲染回退文案并写入 `language.events`，不崩页。
- 学习者语言库：多根基/多目标、熟练度、主语言；默认 zh 根基 / en 目标；解释语言与 UI 语言可独立设置。
- 语言 API 10 条新路径 / 12 条语言路径（含既有 `/api/v1/languages`）：registry、pack、UI resolve、settings GET/PUT、switch、content、adapters、missing key；OpenAPI 扩展到 104 条路径。
- 内容语言过滤：out-of-band `language.content_tags` 302 条覆盖 8 类既有内容；听力/阅读/口语/写作/字幕接受可选 `language` 参数，旧数据默认 en 可读。
- 前端 `LanguageProvider` + 语言设置页：界面/解释/内容语言、多根基/多目标、熟练度、快速切换、包能力、回退链/来源、缺失 key 统计、内容预览、适配器与移动端布局；AppShell、内容页与引导侧栏改用语包。
- 引导解释语言跟随全局 `explanation_language`，侧栏“中/EN”同步持久设置；阅读页 `ja` 内容空态干净，切回 en 恢复三层渲染。
- 测试与证据：后端 language 10 项、前端 i18n 3 项；`artifacts/v0.7/capture_stage7.py` 38 项 Playwright 检查覆盖 zh/en/ja、回退统计、多根基、内容过滤、引导双语与 390 px 移动端，9 张截图与 `stage7-checks.json`。
- 文档：`docs/architecture/v0.7-stage7-language.md`、`docs/data-model-v0.7-language.md`；`make seed-language`。

- v0.6 阶段 6：写作/输出 MVP（规则基线，不接 LLM 批改）。Migration `0009_writing_studio` 扩展 `writing.prompts` 并新增 `writing` schema 7 表（sessions/drafts/revisions/attempts/feedback/item_usage/events）；`public` 35 张应用表与 `LICENSE` 不变。
- 任务生成 `writing-rules-v1`：五类体裁 × 四级难度（word/short/paragraph/full），中文指令、英文输出、词数区间与目标表达；可按学习目标/兴趣从已学内容自动抽取目标，生成任务写入 `writing.prompts`。
- 已学内容工作台：听力/阅读/口语 × 词/块/句 9 条查询聚合，返回来源素材、例句、时间锚点与阅读 `sentence_id`/口语 `target_unit_id`；插入草稿幂等，重复插入只累加次数。
- 草稿版本链：每次保存生成不可变修订快照与词级 diff；同一修订重复评估幂等，尝试绑定修订，支持前后对比与趋势。
- 可解释指标 `writing-metrics-1.0`：母语占比（CJK/总 token）、TTR、50 词窗口 MSTTR、平均句长、从句标记、目标覆盖、重复检查、基础拼写检查；每项返回公式/口径，rubric 明确 `not_graded=[grammar_correctness, teacher_score]`。
- 规则反馈：每次最多 2 条，按母语占比 → 目标覆盖 → 重复 → 短句 → 拼写优先级给出可执行建议；无问题时给 1 条拉伸建议；支持采纳/忽略并落库。
- 写作 API 12 条唯一路径 / 14 个操作，OpenAPI 扩展到 95 条路径；事件 11 类，`module_id=writing`，带 `content_item_id`/`annotation_id`/`prompt_id`/`draft_id`/`metric_version`，append-only 且 `(session_id, client_event_id)` 幂等。
- 前端写作页：任务卡、已学条目面板、编辑器、指标面板、反馈卡、版本历史/对比、趋势、复用率与目标进度；条目可跳回听力/阅读/口语原锚点或打开引导深度研究。
- 测试与证据：后端 writing 8 项、前端 writing 3 项；`artifacts/v0.6/capture_stage6.py` 34 项 Playwright 检查覆盖任务→插入→混写→指标→反馈采纳→第二稿→趋势→三模块来源跳转→深度研究→390 px 移动端，10 张截图、会话/事件/检查 JSON。
- 文档：`docs/architecture/v0.6-stage6-writing.md`、`docs/data-model-v0.6-writing.md`。

- v0.5 阶段 5：引导模块 MVP。Migration `0008_guidance_foundation` 新增 `guidance` schema 7 表（sessions/messages/hints/knowledge_entries/evidence_links/feedback/events）；`public` 35 张应用表与 `LICENSE` 不变。
- 引导会话冻结上下文快照：模块、素材、锚点（句/词/块/现象）、层级/折叠状态、最近一次尝试与分数、学习者目标/兴趣；canonical JSON SHA256 存 `context_hash`，消息另存快照，支持复现与审计。
- 三层规则生成（`guidance-rules-v1`，不接云 LLM）：全局地图（结构/问题链/摘要/关键点）、当前锚点解释（what/why/1 条 action）、深度研究（词根词缀/词族/词源/同反义/语域文化/例句/来源/confidence）。
- 主动提示：重听/长停顿/低分/连续跳过信号，60 秒冷却、每会话最多 8 条、可关闭；采纳/稍后/忽略/不再提示全状态落库，不打断播放。
- 知识库 seed 28 条（word 11/chunk 7/phenomenon 5/grammar 3/structure 2，high 24/medium 3/uncertain 1）与 162 条证据链接；无可靠词源标 `uncertain`（如 rainmaker），不编造。
- 引导 API 11 条路径 / 13 个操作：知识、会话、消息、提示评估/动作、反馈、事件；OpenAPI 扩展到 85 条路径。
- 事件带 `module_id=guidance`、`content_item_id`、`annotation_id`、`trigger`、`knowledge_entry_id`、`confidence`；append-only + `(session_id, client_event_id)` 幂等。
- 前端常驻侧栏 + 行内锚点按钮，嵌入听力/阅读/口语；全局地图/当前解释/深度研究三卡、有用/没用/追问、zh/en 切换、提示开关、移动端抽屉与浮动入口。
- 引导模块工作台：三层说明、28 条知识库搜索/类型筛选/来源与证据展开、边界声明。
- 测试与证据：后端 guidance 9 项、前端 guidance 4 项；`artifacts/v0.5/capture_stage5.py` 45 项 Playwright 检查覆盖提问、四种提示动作、跨三模块锚点、深度研究与 390 px 移动端，15 张截图、事件/知识样例与报告。
- 文档：`docs/architecture/v0.5-stage5-guidance.md`、`docs/data-model-v0.5-guidance.md`。

- v0.4 阶段 4：阅读真实数据管线与三层标注 MVP。Migration `0007_reading_pipeline` 新增 `reading` schema 10 表（documents/sentences/tokens/layers/fold_groups/fold_group_members/paraphrase_units/token_links/corrections/events）；`public` 35 张应用表不变。
- 确定性生成器 `api/domains/reading/pipeline.py` + `scripts/reading_pipeline.py`：从 Segment 01 逐字稿生成 66 句 / 701 token/层 / 388 折叠组 / 1402 token links / 26 改写；版本 `reading-rules-v1`，幂等可重跑，`--force` 不删除人工校正。
- 忠实 / 清洗 / 书面改写三层：忠实层保留填充、修正、重复、缩略、连读弱读与 token 时间锚点；清洗层展开缩略/弱读并隐藏口语噪声但词序不变；书面层用规则 + 金标适配器给出词/块/句级替代表达（不接云 LLM）。
- 折叠组树：`parent_group_id` 支持任意层级，覆盖 filler/self_repair/repetition/contraction/linking/weak_form/syntax；前端可筛选文本折叠、句法层级或全部，并独立保存每层展开状态。
- 阅读 API：文档摘要/详情、三层 render、折叠组、改写、三层对照、append-only 校正（editor + CSRF）与幂等批量事件（`module_id=reading`、`content_item_id`、`annotation_id`、`layer`、`fold_group_id`）。OpenAPI 扩展到 74 条路径。
- 阅读页接真实数据：三层切换、任意折叠组展开/收起、点击 token 精准 seek 视频、三层对照表、Bilibili 非商业演示标注；复用 `@langlab/subtitles` RenderDocument v1.0.0，不重复实现渲染。
- 阅读测试与证据：后端 `tests/test_reading_api.py` 9 项、前端阅读辅助函数 4 项；`artifacts/v0.4/capture_stage4.py` 覆盖三层切换、折叠、token seek、对照句跳转与 390 px 移动端，无 pageerror；五张 `stage4-*.png` 与 `stage4-three-layers.json` 样例。
- 文档：`docs/architecture/v0.4-stage4-reading-pipeline.md`、`docs/data-model-v0.4-reading.md`。
- 口语 API：practice 目标、特征评分、尝试详情/历史、学习动作、显式音频保留与事件批量写入；OpenAPI 扩展到 46 条路径。
- 浏览器 16 kHz 特征提取（25 ms 帧 / 10 ms 步长、16 频带、RMS、F0）与 `feat-1.0` 契约；服务端同算法缓存参考特征，DTW 对齐后输出音段/韵律/流利/完整四维分、总分与质量置信度。
- 反馈节流：首次立即给一条改进点，之后每 4 次汇总；低置信度抑制建议。自评 1–5 后才能打开波形/音高叠放与词级热图；重试/采纳/跳过/自评/对比动作幂等落库。
- 正放/倒放共用 `speech-1.0` rubric；倒放为 `VITE_SPEAKING_REVERSE` 控制的实验模式，Web Audio 反转播放，服务端只做帧序归一化。
- 默认只上传派生特征、不保存原始录音；显式选择保留时按 octet-stream 上传到本地对象目录，限制 10 MiB 并只存不透明对象键。
- 评分标定脚本与报告：`artifacts/v0.3/speaking-calibration.json`（MAE 3.7、Spearman 0.952、27 对排序 0.963、静音置信度 0.25）。
- 阶段 3 前端测试 11 项（特征提取/重采样/裁剪/摘要）与后端评分/API 测试 14 项；Playwright `capture_stage3.py` 覆盖正放、倒放、录音、评分、反馈、自评、对比、历史与 390 px 移动端，无 pageerror。
- 文档与证据：`docs/architecture/v0.3-stage3-implementation.md`、五张 `stage3-*.png` 截图与标定 JSON。

- v0.3 阶段 0–2：`api/platform/` 模块注册表、`ModuleSpec`/`ModuleContext`、端口（`language.pack`/`transcript.source`/`event.sink`）与 `GET /api/v1/modules`；六模块依赖/启停/降级；OpenAPI 扩展到 40 条路径。
- 前端模块宿主：`ModuleDefinition`、`ModuleHost` 错误边界、`Slot` 插槽、注册表导航；听力页迁入 `web/src/modules/listening/`，其余五个模块注册为骨架/占位。
- 字幕独立包 `@langlab/subtitles@1.0.0`：`RenderDocument v1.0.0` TypeScript 类型 + JSON Schema、数据-only token/锚点/折叠组、七种视觉编码、四模式；听力播放器接入 token 精确 seek、折叠、层切换与标准/口语模式，阅读页接入忠实/清洗/书面改写三层占位。
- Migration `0004_platform_activity_events`：跨模块 append-only 事件账本，`UNIQUE (module_id, session_id, client_event_id)`，研究层预留 `schema_version`、`experiment_id`、`variant`、`content_item_id`、`annotation_id`、`model_version`；`POST /api/v1/subtitles/events` 批量写入。
- 契约文档与证据：`contracts/subtitles/render-document.v1.json`、`docs/architecture/v0.3-stage0-2-implementation.md`、`artifacts/v0.3/` 八张 Playwright 截图与断言脚本。
- 测试：后端新增模块注册表/事件幂等研究字段用例（149 passed）；前端新增模块注册表、插槽、字幕契约/折叠/SSR/点击用例（30 passed）。
- 可执行证据链：mutmut 变异测试（73.6%，313 killed / 112 survived）、Hypothesis 性质测试、OpenAPI 契约测试、故障注入、性能冒烟（p50/p95/吞吐）、依赖许可证清单、备份恢复逐表校验和、check-the-checker（7/7 注入缺陷被捕获）、同仓库独立复核（18 项复算 0 mismatch）。
- `scripts/run_mutation.py`、`performance_smoke.py`、`license_inventory.py`、`backup_restore_check.py`、`check_the_checker.py`、`independent_review.py`；`make health-full/mutation/check-checker/review/performance/backup-verify/license`。
- 健康快照升级为 `langlab-health/v2`：16 项 Gate、置信度维度与上限、生产证据、盲区、ISO 质量属性、分层证据与趋势；看板顶部改为 Gate/Confidence/Production Evidence/Blind Spots，不再输出单一总分。
- Migration `0002_auth_identity`：新增 `user_identities`、`user_credentials`、`sessions`、`magic_link_tokens`、`auth_events`（35 表）；`users.email` 改为可空主邮箱镜像；审计追加写、无外键。
- 邮箱魔法链接认证：15 分钟一次性令牌（仅存 SHA-256）、防枚举 202、邮箱/IP 限流、开发适配器 0600 日志、SMTP/Resend 适配器；`/login`、`/account` 中文页面。
- 服务端会话双 Cookie（HttpOnly 会话 + 可读 CSRF）与 `X-CSRF-Token` 保护；登出、`/me`、昵称、主身份切换、身份解绑；禁止删除最后一种登录方式；换绑保留 `user_id` 与历史。
- 多用户 A/B 隔离、CSRF、Cookie 标志、令牌过期/复用、限流与防枚举测试（`tests/test_auth.py`）。
- 专有 `LICENSE`（All rights reserved，版权人占位）与法律草案：隐私通知、内测条款、版权下架、第三方内容政策；ADR 0008/0009。
- 治理基线：产品愿景/PRD/路线图/风险登记；架构总览、API 约定、安全架构、STRIDE 威胁模型；ADR 0002–0007。
- Engineering skeleton: `pyproject.toml`, pinned `requirements*.txt`, `Makefile`, `.env.example`, `.editorconfig`, `.gitattributes`, pre-commit, GitHub Actions CI.
- Alembic baseline migration `0001` (30 baseline tables/views/triggers), stamp path for existing databases.
- pytest suite: API smoke/contracts, DB constraints/immutable ledger, data-quality baselines, governance/MANIFEST checks.
- `scripts/healthcheck.py` (12 checks, score, history, non-zero exit), `scripts/scan_secrets.py`, audit dashboard + docs portal generation.
- Health snapshot contract (`docs/health/health-snapshot.json`), dashboard auto-refresh after `make health`, and the same `make health` gate in CI.
- MANIFEST expanded to all 109 platform files (governance docs, engineering config, tests, migrations, seed data, generated evidence); ledger validation now covers scope totals, sizes/checksums and untracked-file drift.
- Operations baseline: Docker Compose PG16+pgvector, backup/restore scripts, runbook, observability, incident response.
- Process baseline: Definition of Done, code review checklist, change management, onboarding; CONTRIBUTING/SECURITY/issue/PR templates.
- Legal/compliance drafts (proprietary license placeholder; privacy/beta/takedown/third-party content; not legal advice).
- Audit report (`docs/audit/2026-12-06-project-audit.md`), remediation plan, machine-readable findings, health snapshots.

### Changed

- README/ROADMAP/数据模型/API 契约文档更新到 v0.3 阶段 3；阶段 0–2 记录保留为历史。
- `AppShell` 由注册表生成六模块导航与状态徽章；听力/阅读/字幕页面共用独立字幕包，不再各自实现渲染。口语徽章与导航状态推进为 MVP。
- 事件契约补齐研究字段并保持 append-only；`on conflict do nothing` 按模块幂等。
- README/ROADMAP/数据模型/API 契约文档更新到 v0.3 阶段 0–2。
- README rewritten as project entry (no hard-coded drifting counts).
- API split: Pydantic models → `api/schemas.py`; settings → `api/settings.py`; security middleware → `api/security.py`; `api/main.py` reduced below 800 lines.
- API hardening: request ID, security headers, 1 MiB body limit, in-process rate limit, sanitized 503; no internal exception strings.
- Practice write endpoints now require login + CSRF and derive `user_id` from the session; demo user path removed.
- `.gitignore` expanded for backups/health artifacts/sensitive temp files; media/model/cache remain untracked.

### Security

- Secret scan + pre-commit; sensitive cookies/URLs/playurl/view remain ignored and only marked, not deleted.
- Dependency pinning + pip-audit policy/SLA; CI least-privilege defaults.
- Known blocked: legal review/rightsholder, production deployment target; RLS/OIDC/real email delivery planned.

### Fixed

- 引导会话以非 UUID token 锚点（如 `t1`）创建时不再触发 `uuid[]` 转换 500；evidence 关联改为 `source_id::text` 比较。
- 主动提示去重/冷却顺序修正：同一锚点已有提示时返回 `existing`，已忽略/不再提示返回 `dismissed`，不会被冷却掩盖。
- 提示「采纳」后重新解释该提示锚点，侧栏不再停留在上一个锚点；反馈事件与前端重复上报合并，统一由后端在反馈写入时记录知识条目与 confidence。
- README file-count drift; missing docs map; missing migration/test/CI/backup/runbook baseline.
- Health endpoint no longer leaks database exception details.
- Direct `pytest` now resolves the `api` package via `pythonpath`; `make verify` reports the selected subset instead of a misleading whole-project score.
- Backup + restore drill executed locally: custom-format dump, sha256 verified, temporary restore passed `db/verify.sql`.


## [0.2.0] - 2026-12-06

### Added

- 四域解耦（模块化单体）：`core`/`listening`/`speaking`/`reading`/`writing` schema，12 张新表 + 7 个反腐蚀视图；`public` 35 表保持不变。
- 四域 API：`api/domains/{listening,speaking,reading,writing}`（schemas + service + router），16 条路由 / 12 个业务端点；OpenAPI 扩展到 31 条路径。
- 听力 MVP：音视频/字幕同步载荷（约 400 KB）、0.25x–2x 步进 + 3x/4x、词/块/句/现象四级标注、点击 seek + A-B 循环、标准/口语还原双字幕。
- 多粒度对齐：Segment 01 共 701 词 / 220 块 / 66 句 / 102 现象 / 2243 条词链接；`core.alignment_units`、`core.alignment_unit_words`。
- 可理解性预看：概览/结构/小测/思维导图/词汇五种呈现；可跳过并记录五类原因；`listening.previews`、`listening.preview_views`。
- 学习遥测：19 类事件、`(session_id, client_event_id)` 幂等、批量 1–100 条、匿名优先会话、`seq` 权威顺序、只增触发器；会话汇总接口返回事件数/循环数/跳过原因。
- React 18 + Vite 5 + TypeScript 前端：`core`（api/types/hooks/styles）+ `features`（四域页面），hash 路由；Vitest 14 项单测。
- 确定性 seed：`db/seed_listening.py`、`db/seed_domains.py`（阅读 816 词、写作 rubric 0.4/0.35/0.25）。
- 中文文档：四域架构、数据模型 v0.2、学习数据沉淀、多粒度对齐、四域 API 契约、听力演示手册、ADR 0010/0011。
- 演示证据：`artifacts/listening/` 截图；`docs/operations/listening-demo.md` 逐步脚本。
- `Makefile` 前端目标：`web-setup`、`web-dev`、`web-build`、`web-test`、`demo-media`。

### Changed

- `api/main.py` 注册四域路由，挂载 `/media` 静态目录；对齐修正纳入受保护操作（登录 + CSRF）。
- OpenAPI 错误包络统一为 `{"error":{"code","message","request_id"}}`；新增 401/403/404/413/429/503 文档。
- 开发/演示流程更新：`make seed-listening`、`make seed-domains`、`make web-dev`。
- README 更新为 v0.2 能力、目录、文档地图与数据基线。

### Fixed

- 播放器 `canplay` 反复 seek 导致音频卡在 0.066 s：改为 `loadedmetadata` 一次性恢复。
- 预看关闭后媒体元素才挂载、rAF 未启动：回调 ref + `boundMedia` 依赖触发重新绑定。
- 进度/段落下标 off-by-one：DB `idx` 为 1-based，UI 不再 +1。
- 词级对齐页为空：前端从 `cues[].words` 派生 701 个词级单元。
- 亚秒循环显示 `0:00–0:00`：新增 `formatTimePrecise`，词级显示到 0.1 s。
- 页面 favicon 404：内联 SVG data URI。
- 移动端顶栏导航被截断：≤760 px 时导航独占一行并隐藏状态徽章，四个域全部可见。

### Limitations

- 口语/阅读/写作仅只读骨架；不录音、不提交、不评分。
- 预看小测答案随 payload 下发，正式化需服务端判分。
- 事件表未分区/归档；推荐/自适应调度未上线。
- 媒体版权 `unknown_public`，公开分发待法律确认。


## [0.1.0] - 2026-12-06

### Added

- Segment 01 corpus: 30-table PostgreSQL schema, deterministic seed, `verify.sql`, FastAPI read API + demo writes, OpenAPI, ERD, data console.
- File governance v0.1: MANIFEST/ledger/lifecycle/ADR 0001/disposition.
- Single-file interactive prototype (7.26 MB, embedded media, no external requests).

### Notes

- Original video `src/video_raw.m4s` missing; temp `work/proto_media.mp4` pending deletion.
- No authentication, no license, no production deployment at this version.
