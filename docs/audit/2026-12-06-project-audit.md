# LangLab 项目全盘治理审计 · 2026-12-06

> 审计范围：`/data/shared/langlab/` 全部现有内容，以及其依赖的 `/data/shared/media-lab/` 文件与运行环境。
> 审计基线：治理落地前。评分 0–3（0 缺失、1 临时、2 可重复、3 团队级/可审计）。
> 审计方式：静态检查 + 实际命令验证；不读取敏感文件内容，只记录路径/大小/风险。
> 评分说明：§0.1 的 0–3 成熟度与 37/100 是审计时点的**历史基线**，仅用于确定整改顺序；2026-12-06 起以 §13 的质量体系 v2（Gate / Confidence / Production Evidence / Blind Spots）为准，不再使用单一综合分。
> 说明：当前由同一人兼任项目负责人、工程负责人、数据负责人；本文中的“负责人”是角色，不代表已有团队。

## 0. 结论摘要

| 指标 | 结果 |
| --- | ---: |
| 审计基线（历史模型） | **37 / 100**（1.1 / 3，仅用于排序） |
| 审计发现 | **36 项**：P0 10、P1 16、P2 10 |
| 已有强项 | 数据模型、真实语料入库、数据治理文档、可验证脚本、文件台账 |
| 最大短板 | 安全/多租户、版本控制、测试/CI、迁移/运维、许可证与产品基线 |

**一句话判断：** 这是一个“数据底座做得比工程底座好”的项目。数据层已经达到可重复/可审计的雏形，但项目还没有 Git、没有自动化测试/CI、没有迁移与备份、没有认证与租户隔离，也没有许可证与产品验收基线；当前状态适合个人验证，不适合长期团队协作或对外提供服务。

### 0.1 成熟度评分

| # | 域 | 分数 | 等级 | 主要依据 |
| --- | --- | ---: | --- | --- |
| 1 | 产品与需求 | 1 | 临时 | README 有背景，缺愿景/PRD/用户故事/验收标准/路线图 |
| 2 | 架构与设计 | 2 | 可重复 | 数据架构、数据模型、ERD 完整；缺系统总览/API 约定/安全架构/ADR |
| 3 | 数据与治理 | 2 | 可重复 | 30 表、seed、verify、治理文档、MANIFEST；缺迁移/RLS/保留作业/审计表 |
| 4 | 工程与代码质量 | 1 | 临时 | 可运行但无 pyproject/lint/类型检查/模块化；API 927 行、seed 1075 行 |
| 5 | 测试与 QA | 1 | 临时 | verify.sql 与一次性 Playwright；无 pytest/CI/契约/E2E |
| 6 | 安全与隐私 | 1 | 临时 | 有分类/威胁意识；无认证、授权、RLS、限流、密钥管理、审计日志 |
| 7 | 运维与部署 | 0 | 缺失 | 无容器/部署/备份/监控/告警/runbook；API 以 PID 方式运行 |
| 8 | 项目协作与流程 | 0 | 缺失 | 无 Git、无提交历史、无 issue/PR 模板、无评审/DoD/变更流程 |
| 9 | 文档与知识 | 2 | 可重复 | 数据文档 1,215 行；缺文档地图/新人路径；README 已过时 |
| 10 | 合规与许可 | 1 | 临时 | 有版权/许可字段与治理章节；无许可证、隐私政策、服务条款、下架流程 |

综合分 = 11 / 30 = 36.7%，取整 **37/100**。

> 评分不是对代码质量的否定，而是“团队可接手程度”的度量。数据文档本身明显高于项目平均成熟度，导致平均分被工程/安全/运维短板拉低。

## 1. 产品与需求（1/3）

**现状**
- README 记录了 Segment 01 的来源、时长、说话人和交付物；数据架构文档描述了目标能力。
- 产品目标只存在于任务描述与分散文档中，没有形成可评审的基线。

**证据**
- `README.md:1-155`：入口文档以“文件治理/Segment 01”为主，不是产品说明。
- 无 `docs/product/` 目录；无 PRD、用户故事、验收标准、成功指标、范围/非目标。
- 无路线图/里程碑；`docs/data-architecture.md:323-345` 只有数据阶段路线图。
- 无风险登记册；风险散落在 README“当前限制”和 `docs/data-governance.md`。

**差距与风险**
- 需求靠口头/聊天传递，后续功能（对话画像、学习路径、社区、积分、导出）无法排期与验收。
- 没有“第一版必须多用户隔离”的明确验收条件，安全要求容易被功能开发挤掉。
- 没有成功指标，无法判断字幕交互/学习路径是否有效。

**严重级别：P0**（产品基线缺失，直接导致范围与验收失控）。

**整改建议**
- 新增 `docs/product/vision.md`：愿景、目标用户、核心价值、成功指标、非目标。
- 新增 `docs/product/prd-v0.1.md`：用户故事、验收标准、范围、非功能需求（多用户、版权、性能、可用性）。
- 新增 `docs/product/roadmap.md` 与 `docs/product/risk-register.md`。
- 每个需求必须写“验收标准 + 数据/安全影响 + 是否改变 schema/API”。

**验收标准**
- 任一功能开发前，能在 PRD 中找到对应用户故事与验收标准；找不到则不得进入开发。
- 路线图每项有依赖、负责人角色、完成定义；风险登记册每项有概率/影响/缓解/触发条件。

**如果现在不做**：3 个月后会出现“功能做了很多、但无法判断是否满足用户需求”的局面；多用户隔离、版权合规会被动补票，返工成本最高。

## 2. 架构与设计（2/3）

**现状**
- 数据架构完整：PostgreSQL + 对象存储元数据 + pgvector + FTS 的取舍、容量估算、扩展触发点都有。
- 数据模型 30 表、6 领域、51 外键、78 CHECK、21 UNIQUE、94 索引、21 触发器；`verify.sql` 全部通过。
- API 为单进程 FastAPI，读接口 + demo 写接口；OpenAPI 3.1 已导出。

**证据**
- `docs/data-architecture.md` 413 行；`docs/data-model.md` 331 行；`docs/data-governance.md` 471 行。
- `db/schema.sql` 682 行；`db/verify.sql` 157 行；`api/main.py` 927 行。
- `api/main.py:1-5` 明确“no authentication in v0.1”。
- 无系统上下文/组件/部署视图；无 API 错误格式/分页/鉴权/幂等约定；无安全架构。
- ADR 只有 `docs/adr/0001-file-governance.md`，没有技术栈/数据库/对象存储/API/部署/测试决策。

**差距与风险**
- 新成员无法从架构文档直接理解“浏览器 → API → PostgreSQL → 对象存储”的边界与信任边界。
- API 约定靠代码阅读；前端接入会反复确认错误码、分页、鉴权。
- 关键决策（为什么 PostgreSQL、为什么本地对象存储、为什么不用图数据库）只散落在长文，未形成可引用的 ADR。

**严重级别：P1**。

**整改建议**
- 新增 `docs/architecture/system-overview.md`（上下文、组件、数据流、部署视图、信任边界）。
- 新增 `api-conventions.md`（版本、错误格式、分页、鉴权、幂等、时间/ID 约定）。
- 新增 `security-architecture.md` 与 `threat-model.md`（STRIDE）。
- 补 ADR：技术栈、数据库、对象存储、API、部署、测试。

**验收标准**
- 架构文档能在 10 分钟内让新人画出组件图与数据流。
- 每个 ADR 含背景/选项/决策/后果；后续变更必须引用 ADR 编号。

**如果现在不做**：每次接入新前端/新同学都要重新解释；安全边界靠口头约定，越晚补越容易推翻已有接口。

## 3. 数据与治理（2/3）

**现状**
- 真实 Segment 01 已入库：66 cue、701 occurrence、275 词、2 说话人、13 停顿、8 资产、6 任务、3 字幕版本；学习/向量表为空。
- `db/verify.sql` 可重复执行并输出 `ALL CHECKS PASSED`；seed 使用确定性 UUIDv5，可重复。
- `docs/data-governance.md` 覆盖分类、生命周期、血缘、质量、迁移、备份、保留、版权、AI 审核、访问审计。
- `MANIFEST.yaml` 277 条（媒体 209 + 平台 30 + 环境 38），含 checksum/派生关系/保留策略。

**证据**
- `db/schema.sql:50-63` 的 `users` 注释明确“v0.1 has no password/auth”。
- 全库 grep 无 `ROW LEVEL SECURITY`、`POLICY`、`tenant`、`workspace`；多用户仅靠 `user_id` 列。
- 无 `audit_log` 表；无保留/清理作业；无迁移目录。
- `MANIFEST.yaml` 是人工维护 + 一次性刷新脚本，CI 不校验 checksum。

**差距与风险**
- 有 `user_id` 但没有数据库级隔离；一旦 API 查询漏加 `WHERE user_id`，就会跨用户泄露。
- schema 变更只能重跑 `schema.sql`，无法回答“生产库现在是什么版本”。
- 保留/删除策略写在文档里，没有定时任务、软删清理、对象删除审计。
- 数据血缘是静态清单，新增文件靠人工登记，容易漏。

**严重级别：P0（隔离/迁移） + P1（保留/审计/血缘自动化）**。

**整改建议**
- 引入 Alembic 基线迁移；现有库 `stamp head`，新库 `upgrade head`。
- 设计并落地 RLS 草案（至少为用户域表启用策略，API 设置 `app.user_id`）；在认证落地前，写接口保持 demo-only 并显式标注。
- 增加 `audit_log` 设计与后续迁移（v0.2），记录管理动作/数据导出/删除。
- 保留策略落到脚本/任务：软删清理、对象孤儿检查、备份过期。
- CI 校验 MANIFEST checksum 与新增文件是否登记。

**验收标准**
- 空库执行 `alembic upgrade head` 能创建 30 表；现有库 `alembic current` 显示基线。
- 任意用户域查询必须带 `user_id` 或 RLS 策略；集成测试覆盖“用户 A 不能读用户 B”。
- `make verify` 同时校验数据计数、约束、MANIFEST 一致性。

**如果现在不做**：多用户上线时会在最底层补隔离，所有查询/索引/接口都要改；schema 漂移会导致“代码能跑、库对不上”。

## 4. 工程与代码质量（1/3）

**现状**
- 代码可运行，类型标注较完整；SQL 全部参数化；搜索使用 `websearch_to_tsquery`。
- 但没有任何工程化约束：无 `pyproject.toml`、无 lint/format、无类型检查、无依赖锁、无模块分层。

**证据**
- 根目录无 `pyproject.toml`、`requirements*.txt`、`Makefile`、`.editorconfig`。
- `api/main.py` 927 行，路由、Pydantic 模型、SQL、demo 写逻辑全在一个文件。
- `db/seed_seg01.py` 1,075 行，Segment 01 的资产/字幕/词表/短语全部硬编码。
- `scripts/export_console_data.py` 1,074 行，数据查询 + HTML 模板耦合。
- 依赖仅存在于当前解释器（fastapi 0.165.2、SQLAlchemy 2.1.10、psycopg 3.3.9 等），无声明/锁定。

**差距与风险**
- 换机器/换人无法稳定复现；依赖升级无回归基线。
- 单文件过大，修改搜索/写接口容易触碰无关代码；评审成本高。
- 无统一格式，后续多人协作会产生大量格式 diff。

**严重级别：P1**。

**整改建议**
- 新增 `pyproject.toml`（固定直接依赖 + ruff + pytest 配置）。
- 新增 `Makefile`（setup/db/migrate/seed/test/lint/run/verify）。
- 拆分 API：`api/routers/`、`api/models/`、`api/queries/`，先保持行为不变。
- 新增 `.editorconfig`、`.gitattributes`、pre-commit。
- 为 seed 增加 `--segment`/输入路径参数，逐步去掉硬编码（P2）。

**验收标准**
- 新机器按 README 三条命令可启动 API；`ruff check` 0 错误；`pytest` 全绿。
- 单文件超过 800 行需在评审中说明理由；新增 SQL 必须参数化。

**如果现在不做**：代码会继续膨胀；第一次多人并行修改时冲突和回归会集中爆发。

## 5. 测试与 QA（1/3）

**现状**
- 有 `db/verify.sql`（数据计数/约束/FTS）与一次性 Playwright 验证；两个 HTML 无 console error/外部请求。
- 没有 pytest、没有 API 契约测试、没有 CI、没有覆盖率、没有测试数据库夹具。

**证据**
- `find` 无 `tests/`、`test_*.py`、`pytest.ini`。
- `db/verify.sql` 是 SQL 断言，不是自动化测试框架；未在 CI 中运行。
- 写入接口只做过一次手工 201 + 清理，没有回归测试。
- 前端/HTML 只验证了当前快照，没有可重复脚本入库。

**差距与风险**
- 任何 schema/seed/API 改动都可能悄悄破坏 66/701/275 等基线。
- 搜索、分页、404/409、约束冲突没有自动化覆盖。
- 无法在合并前判断“是否破坏演示数据”。

**严重级别：P0**（无自动化测试/CI 是长期项目的高风险）。

**整改建议**
- 新增 pytest：健康检查、视频/片段/搜索/词条、分页边界、404/422、DB 唯一/CHECK/点账本不可变、数据质量计数。
- 新增测试数据库夹具（`TEST_DATABASE_URL`），CI 用 PostgreSQL 16 + pgvector。
- CI：migrate → seed（有数据时）→ pytest → ruff → secret scan；无数据时用 smoke fixture。
- 把 Playwright 验证脚本入库，作为 `make e2e`（可选依赖）。

**验收标准**
- `make test` 在空测试库上可重复通过；CI 红/绿能阻止回归。
- 关键接口有 200/404/422/409 覆盖；数据质量断言与 `verify.sql` 一致。

**如果现在不做**：第一次重构就会破坏数据/接口；问题在用户侧发现，修复成本成倍增加。

## 6. 安全与隐私（1/3）

**现状**
- 有数据分类、版权/许可字段、AI 输出 draft 审核意识；`.gitignore` 覆盖 cookies/URL/密钥模式。
- 但没有任何运行时的认证/授权/隔离/限流/安全头/审计。

**证据**
- `api/main.py:4-5` 明确“There is no authentication in v0.1”；`api/main.py:27/386` 固定 demo 邮箱；写接口 `api/main.py:825-916` 只操作 demo 用户。
- 全库无 RLS；`users` 表无密码哈希/会话/token 字段（`db/schema.sql:50-63`）。
- `api/main.py:446-447` 把数据库异常字符串直接放进 503 detail，可能泄露内部信息。
- 无 CORS/TrustedHost/安全响应头/请求体大小限制/速率限制。
- media-lab 存在 `cookies.txt` 131 B、`cookies2.txt` 278 B、`*_url.txt` 694–697 B、`playurl.json` 28,211 B、`view.json` 1,928 B；未删除、未纳入 Git（当前也无 Git）。
- 无密钥管理规范/依赖漏洞扫描/STRIDE 威胁模型。

**差距与风险**
- 当前 API 只能在本机 demo 使用；一旦暴露，任何人可写练习数据、枚举视频/词条。
- 多用户上线后没有隔离，存在横向越权（IDOR）风险。
- 签名 URL/cookie 若被误提交/打包/发给他人，可能泄露账号会话或临时访问权。
- 版权内容（字幕/音频/截图）没有访问控制与下架流程。

**严重级别：P0**。

**整改建议**
- 认证/授权设计：OIDC/邮箱魔法链接（待选型）、会话、角色（learner/editor/admin）、资源级授权。
- 数据库 RLS + API 设置当前用户上下文；写接口在认证前保持 demo-only 且默认关闭（feature flag）。
- 限流、请求大小限制、CORS 白名单、TrustedHost、安全头、统一错误（不泄露异常）。
- 密钥管理：`.env` 不入库；生产用 secret manager；pre-commit secret scan；敏感临时文件标记/隔离。
- STRIDE 威胁模型覆盖视频 URL 抓取、字幕/LLM 提示注入、对象存储、PII、版权、依赖供应链。

**验收标准**
- 未认证请求无法访问写接口；用户 A 的 token 无法读用户 B 的会话/事件。
- 仓库历史与 CI 日志无密钥/签名 URL；依赖扫描有基线与修复 SLA。
- 安全头/限流/错误格式有自动化测试。

**如果现在不做**：上线即裸奔；数据泄露/版权投诉/账号会话泄露的代价远高于现在补设计。

## 7. 运维与部署（0/3）

**现状**
- 只有本机 PostgreSQL 14.24 与手动 `uvicorn` 进程；无容器、无部署清单、无备份、无监控。

**证据**
- 无 `Dockerfile`/`docker-compose.yml`/`deploy/`/`systemd`/`Procfile`。
- API 进程 PID 15638，日志在 `/tmp/langlab_api.log`；重启/崩溃后无自动拉起。
- 无备份脚本/恢复演练/保留策略；`docs/data-governance.md:210-252` 只有备份原则。
- 无指标/追踪/告警；`/health` 只做 DB 查询，没有 readiness/liveness 区分。
- 无 runbook/incident response；故障处理依赖个人记忆。

**差距与风险**
- 机器重启/进程退出即服务中断；数据库损坏无法恢复。
- 无法回答“昨天发生了什么/为什么慢/谁改了数据”。
- 备份未演练 = 没有备份。

**严重级别：P0**。

**整改建议**
- `docker-compose.yml`：PostgreSQL 16 + pgvector，可选 API；本地一键起。
- 部署基线：容器镜像/进程管理、环境变量、健康检查、只读文件系统/非 root（后续）。
- 备份：每日 `pg_dump` + 对象清单 + 恢复演练；保留 7/30/90 天分级。
- 可观测性：结构化日志、request_id、关键指标（请求数/延迟/错误/DB 连接）、告警阈值。
- Runbook/incident-response：启动/停止/故障/回滚/升级。

**验收标准**
- 新机器 `docker compose up` 后 `/health` 200；`make backup` 产出可恢复 dump；恢复演练记录在案。
- 故障演练：杀掉 API 进程后按 runbook 5 分钟内恢复。

**如果现在不做**：项目只能“演示”，不能“运行”；任何一次磁盘/误操作都可能丢数据。

## 8. 项目协作与流程（0/3）

**现状**
- 目录不是 Git 仓库；没有提交历史、分支、评审、issue/PR 模板、DoD、变更流程、onboarding。

**证据**
- `git rev-parse` 返回 `fatal: not a git repository`。
- 无 `.github/`、`CONTRIBUTING.md`、`SECURITY.md`、`CHANGELOG.md`、`ROADMAP.md`。
- 无 `docs/process/`、无 `docs/index.md`；新人只能从 README 和长文档自行拼凑。
- MANIFEST/ledger 是人工流程，没有 CI 检查。

**差距与风险**
- 无法回滚、无法对比变更、无法追责；文件覆盖/丢失风险高。
- “谁改了什么、为什么改”没有记录；多人协作会冲突。
- 没有 Definition of Done，功能“做完”的标准因人而异。

**严重级别：P0**。

**整改建议**
- `git init` + 初始提交（中性身份 `LangLab Project <dev@local>`，不推送）。
- `.gitignore/.gitattributes/.editorconfig`；确保媒体/缓存/密钥/临时文件不入库。
- CONTRIBUTING、SECURITY、CHANGELOG、ROADMAP、docs/index.md、issue/PR 模板。
- 流程文档：DoD、code review checklist、change management、onboarding。
- CI 检查测试/lint/secret/MANIFEST。

**验收标准**
- 任一变更通过分支 + PR + 评审 + CI；提交信息可读；回滚有记录。
- 新人按 onboarding 一天内能启动 API、跑测试、找到文档。

**如果现在不做**：项目永远绑定在当前这个人/这台机器上，无法交接，也无法证明“哪版是好的”。

## 9. 文档与知识（2/3）

**现状**
- 数据文档质量高：架构 413 行、模型 331 行、治理 471 行；ERD/验收台可交互。
- MANIFEST.md 427 行，file-ledger 交互式；文档总量约 7,000+ 行（含代码）。

**证据**
- README 仍写“247 个文件”，实际 MANIFEST 277 条（`README.md:22`）。
- README 未提及数据底座、API、ERD、验收台；入口信息过时。
- 无 `docs/index.md` 文档地图；无新人阅读顺序；无 ADR 索引。
- 文档之间的交叉引用较少；治理/架构/模型有重复概念但无“单一事实源”说明。

**差距与风险**
- 新成员不知道先读什么；容易读过时 README 后得到错误认知。
- 文档与代码/数据漂移（README 计数已漂移）。
- 关键决策只存在长文中，难以在评审时引用。

**严重级别：P2（但 README 过时是 P1 体验问题）**。

**整改建议**
- 重写 README 为项目入口（是什么/怎么跑/目录/当前阶段/文档地图）。
- 新增 `docs/index.md`（按角色/任务组织），链接审计、产品、架构、数据、工程、运维、流程。
- 每份文档标注“状态/最后校验日期/负责人角色”；过期内容标记 archived。
- 生成 `docs/index.html` 门户（可选，自包含）。

**验收标准**
- 新人按 docs/index.md 可在 30 分钟内完成本地启动并找到任一主题。
- README 中所有计数/链接由 `make verify-docs` 或人工清单校验。

**如果现在不做**：知识只存在个人脑中；文档越多，误导越大。

## 10. 合规与许可（1/3）

**现状**
- 有 `license_status=unknown_public`、`retention_policy`、版权章节、AI draft 审核。
- 未选择项目许可证；无隐私政策/服务条款/版权投诉/下架流程；第三方字幕/音频再分发边界未明确。

**证据**
- 根目录无 `LICENSE`；无 `docs/legal/`。
- `docs/data-governance.md:254-330` 有保留/版权原则，但没有法律文本与操作流程。
- `video_sources.license_status` 为 `unknown_public`，`notes` 说明公开可访问但未确认再分发许可。
- 字幕是对第三方视频的派生内容；音频/截图/HTML 内嵌媒体均涉及版权。
- `users.email` 为 PII；无隐私政策/数据主体请求流程/删除 SLA。

**差距与风险**
- 公开部署/商业化时可能收到版权投诉或监管问询；没有下架/删除证据链。
- 用户不知道数据如何被使用/保留；无法响应删除/导出请求。
- 没有许可证意味着默认保留所有权利，外部贡献/复用存在法律不确定性。

**严重级别：P0（对外）/P1（内部）**。

**整改建议**
- `LICENSE` 占位声明“未选择许可证，保留所有权利”，链接 `docs/legal/README.md`；由用户决策，不替选。
- `docs/legal/README.md`：隐私政策/服务条款/版权审核/下架流程待办与责任人角色。
- 数据分类/保留策略链接到 data-governance；明确第三方内容“仅嵌入播放、不存原始视频”的边界。
- 建立版权投诉/下架 runbook 与证据保留（不删原始证据，先下架访问）。

**验收标准**
- 对外发布前完成许可证/隐私/条款/版权审核 checklist；每个第三方视频有 license_status 与证据链接。
- 收到下架请求可在 1 个工作日内定位并停止分发，保留审计记录。

**如果现在不做**：功能越多，侵权面越大；一次投诉可能迫使整体下线。

## 11. 重点风险（跨域）

| 风险 | 触发条件 | 影响 | 当前缓解 | 级别 |
| --- | --- | --- | --- | --- |
| 跨用户数据泄露 | 上线多用户但无 RLS/鉴权 | 高 | 仅 demo 用户 | P0 |
| 数据库无法恢复 | 磁盘/误删/升级失败 | 高 | 无 | P0 |
| Schema 漂移 | 手工改库/重跑 schema | 高 | verify.sql | P0 |
| 密钥/签名 URL 泄露 | 误提交/打包/分享 | 高 | .gitignore 模式 | P0 |
| 版权投诉 | 公开分发字幕/音频 | 高 | 仅内部使用 | P0 |
| 回归破坏语料基线 | 改 seed/API | 中 | 手工 verify | P1 |
| 依赖供应链 | 无锁/无扫描 | 中 | 无 | P1 |
| 文档误导 | README 过时 | 中 | 无 | P2 |

## 12. 审计方法与可复现命令

```bash
cd /data/shared/langlab
git rev-parse --is-inside-work-tree            # 审计时：not a git repository
find . -maxdepth 3 -type f | sort              # 资产盘点
wc -l docs/*.md db/*.sql db/*.py api/*.py      # 文档/代码规模
psql -d langlab -f db/verify.sql               # 数据基线
grep -RIn "ROW LEVEL SECURITY\|POLICY\|tenant" db api || true
grep -RIn "authentication\|demo@langlab.local" api
find /data/shared/media-lab -maxdepth 3 -type f \( -iname '*cookie*' -o -iname '*_url.txt' -o -iname 'playurl*.json' \) -printf '%p\t%s\n'
```

**审计限制**
- 未读取 cookies/签名 URL 的内容，避免二次扩散。
- 未做渗透测试/压力测试/依赖 CVE 实测；相关结论基于静态检查。
- 未验证生产部署/备份恢复，因为当前不存在生产环境。
- 评分是治理成熟度，不是代码正确性评分。

## 13. 审计后治理落地状态（回填）

本次审计后已直接落地 P0/P1 中不依赖用户决策的部分，详见 `docs/audit/remediation-plan.md` 的状态列与 `CHANGELOG.md`。仍未落地/需用户决策的事项：

- 许可证选择（LICENSE 仅占位，未选择）。
- 真实认证/OIDC 选型与多租户 RLS 策略上线（已出设计与迁移草案，未接生产）。
- 生产部署平台/域名/TLS/备份存储位置。
- 第三方视频/字幕的再分发授权与隐私政策法律文本。
- 完整前端/E2E 与性能/安全渗透测试。

> 质量体系 v2（2026-12-06 `make health` 实测）：**Gate PASS 16/16**；**Quality Confidence 49/100（Medium，raw 67.8，cap 49）**——这是证据强度，不是产品质量分，不可与旧的 95 分直接比较；**Production Evidence NONE（E4=0）**；**Blind Spots 18 项**；findings 24 fixed / 2 blocked / 10 planned。
>
> 支撑证据：mutation 73.6%（313 killed / 112 survived，阈值 60%，目标 75%）；coverage 71.9% 仅作参考；pytest 112 passed；本地最差 p95 12.1 ms；恢复演练 31 表 / 1,112 行 / RTO 0.57 s；check-the-checker 7/7；独立复核 18 项 0 mismatch（同仓库脚本，E2，非外部审计）。置信度受三重上限约束：无生产证据（79）、无独立 E3（69）、关键维度为 E0（49，产品/学习与安全授权）。
>
> 设计与口径见 `docs/quality/health-framework-v2.md`、`metrics-catalog.md`、`quality-attribute-scenarios.md`、`blind-spots.md`；当前快照与看板由 `make health` 生成。下一阶段的置信度提升不靠“多勾选”，而靠真实用户/学习效果、生产 SLO、外部复核和认证/授权落地。
