# LangLab 整改计划 · 2026-12-06

> 配套审计：`docs/audit/2026-12-06-project-audit.md`
> 机器可读发现清单：`docs/audit/findings.json`（36 项，P0 10 / P1 16 / P2 10）
> 状态口径：`fixed` 已落地并有验证证据；`blocked` 需用户决策或外部条件，已交付可交付部分并写明决策点；`planned` 未开始，列入后续迭代。
> 负责人是角色，不是已有团队；当前由同一人兼任项目负责人、工程负责人、数据负责人。

## 1. 结论与顺序

先修“不可逆风险”和“无法协作”的底座，再修“可维护性”，最后做产品功能：

1. **P0（本次）**：产品基线、Git、测试/CI、迁移、API 安全基线、敏感文件治理、备份恢复、部署运行手册。
2. **P0（blocked）**：认证/租户隔离、许可证与法律文本。前者决定数据模型与接口，后者决定能否对外分发；都需要用户决策，不能用临时实现冒充完成。
3. **P1（本次）**：入口文档、架构/ADR、依赖与 lint、单文件拆分、测试覆盖、依赖漏洞扫描、secret scan、协作流程、发布/环境/运维文档、台账自动校验。
4. **P2（后续）**：路由进一步拆分、seed 参数化、demo 写开关、契约/E2E、性能基准、对象存储生命周期、staging/prod、覆盖率/类型检查、audit_log、PII 流程。

## 2. 状态汇总

| 级别 | 总数 | fixed | blocked | planned |
| --- | ---: | ---: | ---: | ---: |
| P0 | 10 | 8 | 2 | 0 |
| P1 | 16 | 16 | 0 | 0 |
| P2 | 10 | 0 | 0 | 10 |
| 合计 | 36 | 24 | 2 | 10 |

修复前审计基线：**37/100**（历史 0–3 成熟度模型，仅用于排序）。
当前状态（质量体系 v2）：**Gate PASS 16/16**；**Quality Confidence 49/100（Medium，raw 67.8，cap 49）**；**Production Evidence NONE（E4=0）**；**Blind Spots 18**。Confidence 表示证据强度，不是产品质量分，也不再输出单一健康总分；快照与看板由 `make health` 生成。

## 3. P0 清单（本次必须完成或明确 blocked）

| ID | 发现 | 状态 | 负责人角色 | 依赖 | 完成定义（DoD） | 窗口 |
| --- | --- | --- | --- | --- | --- | --- |
| P0-01 | 产品愿景/PRD/验收/路线图缺失 | fixed | 项目负责人 | 无 | `docs/product/` 四份文档存在；PRD 含用户故事、验收标准、非目标、数据/安全影响 | 本次 |
| P0-02 | 无 Git 与提交历史 | fixed | 工程负责人 | 无 | `git log` 有初始提交；无 remote；敏感/媒体/缓存未跟踪 | 本次 |
| P0-03 | 无 pytest/CI | fixed | 工程负责人 | P0-04 | `make test` 全绿；CI 在 PostgreSQL 16 + pgvector 上执行 migrate/seed/test/lint/health | 本次 |
| P0-04 | 无迁移版本 | fixed | 数据负责人 | 无 | `alembic upgrade head` 建 35 表（0001+0002）；现有库升级；healthcheck 校验 current==head | 本次 |
| P0-05 | 无认证/授权/隔离 | fixed | 项目负责人 + 工程负责人 | 身份方案（已决策） | 邮箱魔法链接/会话/CSRF/限流/审计；未认证 401；用户 A 不能读写 B；换绑保留 user_id；测试覆盖 | 2026-12-06 |
| P0-06 | API 运行时安全基线缺失 | fixed | 工程负责人 | 无 | 错误脱敏、安全头、request_id、请求体上限、限流、CORS 配置；测试覆盖 413/429/无内部异常 | 本次 |
| P0-07 | 敏感临时文件无治理 | fixed | 工程负责人 | 无 | secret scan 0 命中；敏感文件未被 Git 跟踪；MANIFEST 标 `immediate`；未删除文件 | 本次 |
| P0-08 | 无备份/恢复 | fixed | 工程负责人（兼运维） | 本地 PostgreSQL | `make backup` 产出 dump；`make restore-check` 恢复到临时库并通过 verify.sql；演练模板存在 | 本次（生产存储待定） |
| P0-09 | 无部署/运行基线 | fixed | 工程负责人（兼运维） | Docker（可选） | compose 定义 PG16+pgvector 与可选 API；runbook 覆盖启动/停止/故障/回滚；本机无 Docker 时记录限制 | 本次（生产平台待定） |
| P0-10 | 无许可证/法律流程 | blocked | 项目负责人 | 用户决策 + 法律顾问 | 专有 LICENSE（版权人占位）+ 隐私/内测/下架/第三方内容四份草案；待补版权人、联系方式与法律审核 | 对外发布前 |

### 3.1 P0 blocked 决策点

| ID | 需要用户决定 | 不决定的后果 | 已交付的替代措施 |
| --- | --- | --- | --- |
| P0-10 | 版权人主体/联系方式、隐私政策与内测条款审核、第三方视频/字幕再分发授权 | 不能合法对外分发或接受外部贡献 | 仅邀请内测；专有 LICENSE 与四份草案；法律审核清单与下架流程 |

## 4. P1 清单（本次完成）

| ID | 发现 | 状态 | 负责人角色 | 依赖 | 完成定义（DoD） | 窗口 |
| --- | --- | --- | --- | --- | --- | --- |
| P1-01 | README 过时 | fixed | 项目负责人 | 无 | README 为项目入口；不硬编码漂移计数；快速开始可执行 | 本次 |
| P1-02 | 无文档地图/新人路径 | fixed | 项目负责人 | P1-01 | `docs/index.md` + `docs/index.html`；onboarding 一天内启动 | 本次 |
| P1-03 | 缺系统/API/安全架构 | fixed | 工程负责人 | 无 | 组件图、数据流、信任边界、API 错误/分页/鉴权/幂等约定齐全 | 本次 |
| P1-04 | 缺关键 ADR | fixed | 工程负责人 | P1-03 | ADR 0002–0007，含背景/选项/决策/后果 | 本次 |
| P1-05 | 依赖未声明/不可复现 | fixed | 工程负责人 | 无 | pyproject 与 requirements 精确固定且一致；`make setup` 可装 | 本次 |
| P1-06 | 无 lint/format | fixed | 工程负责人 | P1-05 | `make lint` 0 错误；editorconfig/pre-commit 存在 | 本次 |
| P1-07 | API 单文件过大 | fixed | 工程负责人 | P0-03 | 抽出 schemas/settings/security；main.py < 800 行；API 测试不变 | 本次 |
| P1-08 | 无 pytest 夹具/覆盖 | fixed | 工程负责人 | P0-04 | API/DB 约束/数据质量/治理测试全绿；无顺序依赖 | 本次 |
| P1-09 | 无依赖漏洞扫描 | fixed | 工程负责人 | P1-05 | healthcheck 调 pip-audit；SLA/例外登记在 `docs/security/dependency-policy.md` | 本次 |
| P1-10 | 无 secret scan | fixed | 工程负责人 | P0-02 | 扫描工作树与暂存区；0 命中；只输出路径/行号 | 本次 |
| P1-11 | 无贡献/安全/issue/PR 模板 | fixed | 项目负责人 | P0-02 | CONTRIBUTING/SECURITY/模板存在且含验证与安全检查项 | 本次 |
| P1-12 | 无 DoD/评审/变更流程 | fixed | 工程负责人 | P1-11 | DoD、review checklist、change management、onboarding 齐全 | 本次 |
| P1-13 | 无版本/CHANGELOG/发布流程 | fixed | 工程负责人 | P1-11 | CHANGELOG/ROADMAP/release-process；版本与 API 对齐 | 本次 |
| P1-14 | 环境配置无约定 | fixed | 工程负责人 | 无 | `.env.example`；settings 集中读取；environments 文档 | 本次 |
| P1-15 | 无 runbook/可观测性/事件响应 | fixed | 工程负责人（兼运维） | P0-09 | 请求日志含 request_id；runbook/observability/incident 文档 | 本次 |
| P1-16 | MANIFEST 无自动校验 | fixed | 数据负责人 | 无 | healthcheck 校验唯一性/存在/大小/checksum/统计/未登记文件 | 本次 |

## 5. P2 清单（后续迭代）

| ID | 发现 | 状态 | 负责人角色 | 依赖 | 完成定义（DoD） | 窗口 |
| --- | --- | --- | --- | --- | --- | --- |
| P2-01 | 路由仍在 main.py | planned | 工程负责人 | P0-05、P1-07 | 按领域拆 routers/queries；OpenAPI 与测试不变 | 下一迭代 |
| P2-02 | seed 硬编码 Segment 01 | planned | 数据负责人 | 无 | 支持输入清单；幂等；新增片段不改 Python 常量 | 下一迭代 |
| P2-03 | demo 写接口未默认关闭 | fixed | 工程负责人 | P0-05 | 移除 demo 用户与环境开关；写接口 401/403；测试覆盖 | 2026-12-06 |
| P2-04 | 无契约/E2E | planned | 工程负责人 | P1-08 | OpenAPI 快照测试；Playwright 入库为可选 make e2e | 下一迭代 |
| P2-05 | 无性能基准 | planned | 工程负责人 | P1-08 | 列表/搜索/详情 p95 基线；阈值与回归对比 | 下一迭代 |
| P2-06 | 对象存储无生命周期 | planned | 数据负责人 | 对象存储接入 | 对象清单对账、孤儿 dry-run、删除审批与审计 | 存储接入后 |
| P2-07 | 无 staging/prod/IaC | planned | 项目负责人 + 工程负责人 | 部署目标决策 | staging 一键部署；生产审批/回滚演练 | 决策后 |
| P2-08 | 无覆盖率/类型检查 | planned | 工程负责人 | P1-08 | 覆盖率阈值 70% 起步；mypy 增量门禁 | 下一迭代 |
| P2-09 | 无 audit_log/保留作业 | planned | 数据负责人 | 合规决策 | 通用 audit_log、软删清理、保留报告与审批；认证审计已有 auth_events | 决策后 |
| P2-10 | 无 PII 导出/删除流程 | planned | 项目负责人 | P0-10 | 申请、身份核验、SLA、审计记录；隐私草案已备 | 对外发布前 |
| P2-11 | 数据库 RLS 未启用 | planned | 工程负责人 | P0-05 | 用户域表 RLS + 事务内 app.user_id；直连隔离测试 | 生产化 |

## 6. 依赖关系与关键路径

```text
P0-02 Git ──> P1-10 secret scan ──> P1-11 模板/流程
P1-05 依赖 ──> P1-06 lint ──> P0-03 CI
P0-04 迁移 ──> P0-03 测试 ──> P1-08 覆盖 ──> P2-04 契约
P1-07 拆分 ──> P0-06 安全中间件（同批落地）
P0-05 认证 ──> P2-03 写开关 ──> P2-09 audit_log ──> P2-10 PII 流程
P0-05 认证 ──> P2-11 RLS（defense-in-depth）
P0-10 许可证/法律审核 ──> 对外发布
```

**关键路径**：Git/依赖/迁移 → 测试与 CI → 安全中间件与备份 → 文档/流程。认证已落地；许可证/法律审核是剩余外部决策路径，未完成前不得公开注册/收费/公开分发。

## 7. 验证门禁

每次变更至少通过：

```bash
make lint       # ruff check + format --check
make test       # pytest（需要 TEST_DATABASE_URL 或本地 langlab）
make verify     # db/verify.sql + alembic current + 数据计数
make health     # Gate + 证据（变异/性能/备份/检查器/复核）+ 快照 + 看板刷新
make health-full # 强制重跑变异测试后执行完整流水线
```

合并前额外要求：

- 涉及 schema：新增 Alembic migration，禁止直接改生产库；回滚步骤写入 PR。
- 涉及 API：更新 OpenAPI、契约测试与 `docs/architecture/api-conventions.md`。
- 涉及数据/文件：更新 MANIFEST，运行 `scripts/build_ledger.py`。
- 涉及安全边界：更新威胁模型或安全架构，并在 PR 勾选检查项。

## 8. 未完成与限制（如实记录）

- 认证/RLS、许可证/法律文本为 blocked，不计入 fixed。
- 生产部署平台、域名、TLS、备份存储位置未定；当前只保证本地/CI 可复现。
- 未做渗透测试、压力测试、真实 CVE 全量扫描；依赖扫描结果以 pip-audit 当次输出为准。
- P2 全部未开始，已在 `ROADMAP.md` 与本节登记。
- 健康状态以 Gate/Confidence/Production Evidence/Blind Spots 表达；Gate 通过不等于质量达标，Confidence 也不等于产品市场验证或代码绝对正确。
