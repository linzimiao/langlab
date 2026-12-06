# Changelog

All notable changes to this project are documented here. Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows SemVer. Proprietary license; no remote configured.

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

## [Unreleased]

### Added

- v0.3 阶段 3：口语尝试与评分 MVP。Migration `0005_speaking_scoring` 新增 `speaking.segments/attempts/attempt_scores/feedback_items/attempt_actions`，扩展 9 个口语事件类型；`public` 35 张应用表不变。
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

- README file-count drift; missing docs map; missing migration/test/CI/backup/runbook baseline.
- Health endpoint no longer leaks database exception details.
- Direct `pytest` now resolves the `api` package via `pythonpath`; `make verify` reports the selected subset instead of a misleading whole-project score.
- Backup + restore drill executed locally: custom-format dump, sha256 verified, temporary restore passed `db/verify.sql`.

## [0.1.0] - 2026-12-06

### Added

- Segment 01 corpus: 30-table PostgreSQL schema, deterministic seed, `verify.sql`, FastAPI read API + demo writes, OpenAPI, ERD, data console.
- File governance v0.1: MANIFEST/ledger/lifecycle/ADR 0001/disposition.
- Single-file interactive prototype (7.26 MB, embedded media, no external requests).

### Notes

- Original video `src/video_raw.m4s` missing; temp `work/proto_media.mp4` pending deletion.
- No authentication, no license, no production deployment at this version.
