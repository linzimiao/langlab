# 文档地图

> 状态：baseline · 最后校验：2026-12-06 · 负责人角色：项目负责人
> 入口：先读本页，再按角色/任务跳转。所有路径相对仓库根 `/data/shared/langlab/`。

## 1. 按角色

### 项目负责人 / 产品

1. `docs/product/vision.md`：目标用户、价值、成功指标、非目标。
2. `docs/product/prd-v0.1.md`：用户故事、验收标准、范围/非功能。
3. `docs/product/roadmap.md`：阶段、依赖、里程碑。
4. `docs/product/risk-register.md`：风险/概率/影响/缓解。
5. `docs/audit/2026-12-06-project-audit.md` + `remediation-plan.md`：现状与整改。
6. `docs/legal/README.md`：许可证/隐私/条款/版权现状与草案（不构成法律意见）。
7. `docs/legal/`：隐私通知、内测条款、版权下架、第三方内容政策（均为草案）。

### 工程

1. `docs/architecture/system-overview.md`：组件/数据流/信任边界。
2. `docs/architecture/four-domain-architecture.md`：v0.2 四域模块化单体、schema/目录边界、请求链路。
3. `docs/architecture/v0.3-module-architecture.md`：v0.3 六模块（听说读写引导字幕）注册表、端口/插槽、语言包、迁移路线。
4. `docs/architecture/v0.3-stage0-2-implementation.md`：阶段 0–2 已实现的契约、模块宿主、字幕独立包、事件研究字段与证据。
5. `docs/architecture/v0.3-stage3-implementation.md`：阶段 3 已实现的口语尝试、特征提取、四维评分基线、反馈节流、自评对比与证据。
6. `docs/architecture/v0.4-stage4-reading-pipeline.md`：v0.4 阶段 4 已实现的真实数据阅读管线、三层标注、折叠组、校正/事件 API 与证据。
7. `docs/architecture/v0.5-stage5-guidance.md`：v0.5 阶段 5 引导模块 MVP、知识库、上下文快照、主动提示、三端嵌入与证据。
8. `docs/architecture/v0.6-stage6-writing.md`：v0.6 阶段 6 写作/输出 MVP、规则任务生成、已学内容工作台、版本/指标/反馈与来源跳转。
9. `docs/architecture/v0.7-stage7-language.md`：v0.7 阶段 7 多语言底座、语言包/回退链、语言设置页、内容语言过滤与引导解释语言。
9. `docs/architecture/multi-granularity-alignment.md`：词/块/句/现象对齐、生成流水线、质量指标。
9. `docs/architecture/domain-api-contracts.md`：v0.2 四域 16 条路由 / 12 个业务端点、错误包络、幂等。
10. `docs/architecture/domain-api-contracts-v0.3.md`：v0.3 模块/字幕/引导/口语/阅读/输出/语言 API 增量。
11. `docs/architecture/api-conventions.md`：路径/错误/分页/鉴权/限流。
12. `docs/architecture/security-architecture.md` + `threat-model.md`：安全设计与 STRIDE。
13. `docs/engineering/coding-standards.md`、`testing-strategy.md`、`git-workflow.md`、`release-process.md`、`environments.md`、`merge-process.md`；一键门禁 `scripts/pre_merge_check.sh`。
14. `docs/adr/0002`–`0020`：技术栈/数据库/对象存储/API/部署/测试/身份/许可/四域/对齐遥测/模块注册表/字幕独立包/语言包/引导服务/研究测量/事件信封/词元词形决策。
15. `docs/adr/0017-subtitle-alignment-versioning.md`、`0018-content-item-registry.md`：2A 整轨版本/全局内容注册表决策。
16. `docs/adr/0019-research-event-envelope.md`、`0020-lexical-lemma-form-layer.md`：2B listening 统一研究信封与最小词元/词形层决策。
16. `tests/`、`web/src/**/*.test.ts`、`scripts/healthcheck.py`、`.github/workflows/ci.yml`：可执行门禁。
17. 认证：`api/auth.py`、`migrations/versions/0002_auth_identity.py`、`docs/adr/0008-auth-identity-model.md`。
18. 前端：`web/src/core/`（通用）+ `web/src/core/modules/`（宿主/插槽/注册表）+ `web/src/modules/`（六模块）+ `web/src/packages/subtitles/`（字幕包）；演示脚本 `docs/operations/listening-demo.md`。

### 数据

1. `docs/data-architecture.md`：存储/检索/容量/取舍。
2. `docs/data-model.md`：当前口径 9 schema/113 基表/12 视图的全表目录、关系、约束、索引与验收基线（含 `alembic_version` 与 0017 工作台切片新增表）。
3. `docs/data-model-v0.2.md`：四域 12 表 + 7 视图、`listening.events`、对齐模型、容量/迁移。
4. `docs/data-model-v0.3.md`：v0.3 新增 29 表 + 字段增量、字幕/口语/阅读/引导/语言包/输出草稿、事件幂等。
5. `docs/data-model-v0.4-reading.md`：v0.4 `reading` schema 10 表、三层 token/折叠树/链接/校正/事件、规模与读写原则。
6. `docs/data-model-v0.5-guidance.md`：v0.5 `guidance` schema 7 表、知识条目/证据链接/上下文快照/提示生命周期/事件幂等。
7. `docs/data-model-v0.6-writing.md`：v0.6 `writing` schema 8 表、任务扩展/草稿修订/尝试反馈/条目复用/指标与事件字段。
8. `docs/data-model-v0.7-language.md`：v0.7 `language` schema 7 表、语言注册表/学习者语言库/设置/UI 文案/内容标签/适配器/事件。
7. `docs/data-governance.md`：分类/生命周期/质量/备份/版权/AI 审核。
8. `docs/product/learning-data-sedimentation.md`：记录哪些学习行为、为什么、P0/P1/P2。
9. `db/README.md`、`db/schema.sql`、`db/seed_seg01.py`、`db/seed_listening.py`、`db/seed_domains.py`、`db/verify.sql`。
10. `docs/erd.html`、`docs/console-data.json`、`docs/data-console.html`：ERD/验收台。
11. `MANIFEST.yaml`、`docs/file-lifecycle.md`、`file-ledger.html`：文件台账。

### 运维

1. `docs/operations/runbook.md`：启动/停止/故障/回滚。
2. `docs/operations/listening-demo.md`：听力 MVP 演示脚本、截图、排障、边界。
3. `docs/operations/backup-restore.md`：RPO/RTO/演练。
4. `docs/operations/observability.md`：日志/指标/告警。
5. `docs/operations/incident-response.md`：分级/止血/复盘。
6. `docs/runbooks/rollback.md`：应用/数据库/数据回滚与演练。
7. `docker-compose.yml`、`Makefile`、`scripts/backup_db.sh`、`restore_db.sh`。

### 新人

1. `docs/process/onboarding.md`：第一天路线（4–6 小时）。
2. `README.md`：快速开始。
3. `docs/process/definition-of-done.md`、`code-review-checklist.md`、`change-management.md`。
4. `CONTRIBUTING.md`、`SECURITY.md`。

## 2. 按任务

| 我要… | 读/做 |
| --- | --- |
| 启动项目 | `README.md` §2；`make setup/db-create/migrate/seed/seed-listening/seed-domains/run` |
| 演示听力 MVP | `docs/operations/listening-demo.md`；`make web-dev`；`#/listening` |
| 看四域边界 | `docs/architecture/four-domain-architecture.md`；ADR 0010 |
| 看 v0.3 六模块架构 | `docs/architecture/v0.3-module-architecture.md`；ADR 0012–0015 |
| 看 v0.3 阶段 0–2 实现 | `docs/architecture/v0.3-stage0-2-implementation.md`；`contracts/subtitles/render-document.v1.json`；`artifacts/v0.3/` |
| 看 v0.3 阶段 3 口语评分 | `docs/architecture/v0.3-stage3-implementation.md`；`artifacts/v0.3/speaking-calibration.json`；`artifacts/v0.3/capture_stage3.py` |
| 看 v0.4 阶段 4 阅读三层 | `docs/architecture/v0.4-stage4-reading-pipeline.md`；`docs/data-model-v0.4-reading.md`；`artifacts/v0.4/stage4-three-layers.json`；`make seed-reading`；`#/reading` |
| 看 v0.5 阶段 5 引导模块 | `docs/architecture/v0.5-stage5-guidance.md`；`docs/data-model-v0.5-guidance.md`；`artifacts/v0.5/`；`make seed-guidance`；`#/listening`、`#/reading`、`#/speaking` 右侧引导栏 |
| 看 v0.6 阶段 6 写作 MVP | `docs/architecture/v0.6-stage6-writing.md`；`docs/data-model-v0.6-writing.md`；`artifacts/v0.6/`；`make seed-writing`；`#/writing` |
| 看 v0.7 阶段 7 多语言底座 | `docs/architecture/v0.7-stage7-language.md`；`docs/data-model-v0.7-language.md`；`artifacts/v0.7/`；`make seed-language`；`#/language` |
| 看 v0.8 交互基础改造 | `docs/releases/v0.8.0.md`；`web/src/core/PlayerControls.tsx`；`web/src/core/seek.ts`；`#/listening`、`#/reading`、`#/subtitles` |
| 看 v0.9 固定舞台与引导 | `docs/releases/v0.9.0.md`；`web/src/modules/listening/SentenceModule.tsx`；`web/src/core/useFollowScroll.ts`；`#/listening` |
| 看 v0.10 发音内嵌与情境提示 | `docs/releases/v0.10.0.md`；`web/src/modules/listening/PronunciationInline.tsx`；`web/src/modules/listening/ListeningHintDock.tsx`；`#/listening` |
| 看 v0.11 数据身份与发布 | `docs/releases/v0.11.0.md`；`docs/adr/0019-research-event-envelope.md`；`docs/adr/0020-lexical-lemma-form-layer.md`；`docs/data-model.md` |
| 查 v0.3 数据/API 增量 | `docs/data-model-v0.3.md`；`docs/architecture/domain-api-contracts-v0.3.md` |
| 改对齐/加语料 | `docs/architecture/multi-granularity-alignment.md`；`db/seed_listening.py` |
| 记学习行为 | `docs/product/learning-data-sedimentation.md`；`api/domains/listening/schemas.py` |
| 查四域 API | `docs/architecture/domain-api-contracts.md`；`api/openapi.json` |
| 登录/会话 | `README.md` §2 登录；`docs/adr/0008`；`api/auth.py` |
| 跑测试/门禁 | `docs/engineering/testing-strategy.md`；`make test/lint/verify/health/web-test/web-build` |
| 改数据库 | `docs/process/change-management.md` §3.1；新增 Alembic migration |
| 加 API | `docs/architecture/api-conventions.md`、`domain-api-contracts.md`；更新 OpenAPI/测试/PRD |
| 加语料/文件 | `docs/data-governance.md`、`MANIFEST.yaml`；`make build-ledger` |
| 处理敏感文件 | `docs/seg01-disposition.md`；`SECURITY.md`；不删除证据 |
| 发布/回滚 | `docs/engineering/merge-process.md`、`docs/engineering/release-process.md`、`docs/runbooks/rollback.md`、`docs/operations/runbook.md` |
| 处理故障 | `docs/operations/incident-response.md`、`runbook.md` |
| 看当前健康状态 | `make health`；`docs/health/health-snapshot.json`；`docs/audit/project-audit.html` |
| 看未完成/blocked | `docs/audit/remediation-plan.md`、`docs/audit/findings.json`、`ROADMAP.md` |
| 对外发布前 | `docs/legal/README.md`、`docs/architecture/security-architecture.md` §11 |

## 3. 文档状态与维护

| 标记 | 含义 |
| --- | --- |
| baseline | 当前有效，可作为评审依据 |
| living | 持续更新（风险/路线图/台账） |
| draft | 未评审，不得作为验收依据 |
| archived | 历史参考，不再维护 |
| blocked | 依赖用户/外部决策，未完成 |

规则：

- 每份文档头部标注状态/最后校验日期/负责人角色。
- 行为/接口/配置变更时同步更新相关文档与 CHANGELOG。
- 不复制长文；链接单一事实源（如数据分类以 `data-governance.md` 为准）。
- 过期内容标 archived，不静默删除；保留决策历史。
- `make health` 校验必需文档存在与本地链接可解析。

## 4. 关键事实源

| 事实 | 单一来源 |
| --- | --- |
| 文件清单/大小/校验/保留 | `MANIFEST.yaml`（`MANIFEST.md`/`file-ledger.html` 为生成物） |
| 数据模型/约束 | `db/schema.sql` + `docs/data-model.md` + `docs/data-model-v0.2.md` + `docs/data-model-v0.3.md` + Alembic |
| API 契约 | `api/openapi.json` + `docs/architecture/domain-api-contracts.md` + `domain-api-contracts-v0.3.md` + `api-conventions.md` |
| 学习事件字典 | `api/domains/listening/schemas.py` + `docs/product/learning-data-sedimentation.md` |
| 整改状态 | `docs/audit/findings.json` |
| 健康度/趋势 | `docs/health/health-snapshot.json` |
| 版本变更 | `CHANGELOG.md` |
| 路线图 | `docs/product/roadmap.md` |
| 风险 | `docs/product/risk-register.md` |

## 5. 不在本索引的内容

- 媒体项目原始交付物：`/data/shared/media-lab/out/`（以 MANIFEST 为准）。
- 模型缓存/环境依赖：不入库，见 `docs/engineering/environments.md`。
- 一次性脚本/历史草稿：`docs/seg01-disposition.md` 标注；不作为规范。
- 生产部署/法律文本：未建立/未审核，见对应 blocked 条目。
