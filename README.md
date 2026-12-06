# LangLab

把真实英语访谈变成**逐词可回听、来源可追溯、流程可复制**的学习数据。当前以 Segment 01（Bilibili `BV136HQ6WEY8`，0–224.6 s）为第一条完整语料，建立了 PostgreSQL 数据底座、FastAPI 读接口、单文件交互原型与可执行的治理/健康检查。

> 当前阶段：**内部可验证，邀请内测准备中**。邮箱魔法链接登录、会话/CSRF 与应用层多用户隔离已实现；数据库 RLS、真实邮件投递、法律审核与生产部署仍未完成。详见 `docs/audit/remediation-plan.md`。

## 1. 现在有什么

| 能力 | 状态 | 入口 |
| --- | --- | --- |
| Segment 01 逐字稿/词级数据/音频 | 已交付 | `MANIFEST.yaml`、`/data/shared/media-lab/out/` |
| 35 表 PostgreSQL 数据底座 | 已入库 | `db/schema.sql`、`docs/data-model.md` |
| 版本化迁移 | 0001 基线 + 0002 认证 | `migrations/`、`alembic upgrade head` |
| FastAPI 读接口 + 登录后写接口 | 可运行 | `api/main.py`、`api/openapi.json` |
| 邮箱魔法链接 / 会话 / CSRF | 已实现，开发适配器 | `/login`、`/account`、`docs/adr/0008` |
| 单文件交互原型 | 可打开 | `/data/shared/media-lab/out/seg01_prototype.html` |
| 自动化测试/CI | pytest + GitHub Actions | `tests/`、`.github/workflows/ci.yml` |
| 健康检查/审计看板 | Gate + 证据置信度 + 盲区 | `make health`、`docs/audit/project-audit.html` |
| 备份/恢复/运行手册 | 本地基线 | `make backup`、`docs/operations/` |
| 专有许可证 + 法律草案 | 待法律审核 | `LICENSE`、`docs/legal/` |

文件数量、大小、校验以 `MANIFEST.yaml` 为唯一事实源；不要在本文件硬编码计数（会漂移，`make health` 会校验）。

## 2. 快速开始

前置：Python 3.12、PostgreSQL 14+（推荐 16 + pgvector）、make。没有 Docker 也可用本机 PostgreSQL。

```bash
cd /data/shared/langlab
cp .env.example .env          # 可选；不要提交
make setup                    # 安装固定版本依赖
make db-create                # 创建 langlab（已存在则跳过）
make migrate                  # alembic upgrade head
make seed                     # 写入 Segment 01（幂等）
make verify                   # 数据/约束/FTS 校验
make run                      # http://127.0.0.1:8000
```

验证：

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/api/v1/stats
make test
make health
```

预期：`/health` 返回 `status=ok`、`tables=35`；`verify.sql` 输出 `ALL CHECKS PASSED`；`make health` 退出码 0 并刷新 `docs/health/health-snapshot.json`。

### 登录（邮箱魔法链接）

开发环境默认 `EMAIL_ADAPTER=console`，链接写入 `logs/magic_links.log`（0600，不进 stdout）：

```bash
curl -fsS -X POST http://127.0.0.1:8000/api/v1/auth/magic-link/request \
  -H 'content-type: application/json' -d '{"email":"you@example.com"}'
tail -n 1 logs/magic_links.log      # 取其中的 verify 链接
# 浏览器打开链接 → 303 到 /account；会话 Cookie + CSRF Cookie 同时下发
```

写接口需带 `X-CSRF-Token`（值取自 `langlab_csrf` Cookie）。生产切换 SMTP/Resend 见 `.env.example`；不要提交真实凭据。

### 用 Docker 起数据库（可选）

```bash
docker compose up -d db
export DATABASE_URL=postgresql://langlab:langlab@localhost:5433/langlab
make migrate && make seed && make verify
```

> 本机若无 Docker，跳过本节，直接使用本地 PostgreSQL；报告中会注明未验证项。

## 3. 目录

```text
langlab/
├── README.md                  # 本文件：入口/快速开始/文档地图
├── CONTRIBUTING.md            # 贡献流程与约束
├── SECURITY.md                # 安全披露
├── CHANGELOG.md               # 版本变更
├── ROADMAP.md                 # 路线图摘要
├── LICENSE                    # 专有许可草案：保留所有权利（版权人待确认）
├── Makefile                   # setup/db/migrate/seed/test/lint/run/verify/health/backup
├── pyproject.toml             # 依赖/ruff/pytest 配置
├── requirements*.txt          # 固定版本清单
├── alembic.ini + migrations/  # 数据库迁移（0001 基线 + 0002 认证）
├── api/                       # FastAPI 应用（main/auth/schemas/settings/security/db）
├── db/                        # schema.sql、seed_seg01.py、verify.sql
├── tests/                     # pytest：API/DB 约束/数据质量/治理
├── scripts/                   # healthcheck/secret scan/backup/ledger/dashboard
├── storage/                   # 对象存储元数据约定
├── docs/                      # 产品/架构/数据/工程/运维/流程/审计/健康
├── .github/                   # CI、issue/PR 模板
└── MANIFEST.yaml/.md          # 文件台账（唯一事实源）
```

媒体、模型、备份、`.env`、cookies/签名 URL 不入库；见 `.gitignore` 与 `docs/file-lifecycle.md`。

## 4. 文档地图

先读 `docs/index.md`（按角色/任务组织）。核心入口：

| 主题 | 文档 |
| --- | --- |
| 产品目标/范围/验收 | `docs/product/vision.md`、`prd-v0.1.md`、`roadmap.md`、`risk-register.md` |
| 系统/API/安全 | `docs/architecture/system-overview.md`、`api-conventions.md`、`security-architecture.md`、`threat-model.md` |
| 数据架构/模型/治理 | `docs/data-architecture.md`、`data-model.md`、`data-governance.md` |
| 技术决策 | `docs/adr/0001`–`0009` |
| 工程规范 | `docs/engineering/coding-standards.md`、`testing-strategy.md`、`git-workflow.md`、`release-process.md`、`environments.md` |
| 运维 | `docs/operations/runbook.md`、`backup-restore.md`、`observability.md`、`incident-response.md` |
| 流程/交接 | `docs/process/definition-of-done.md`、`code-review-checklist.md`、`change-management.md`、`onboarding.md` |
| 审计/整改/健康 | `docs/audit/2026-12-06-project-audit.md`、`remediation-plan.md`、`project-audit.html`、`docs/health/` |
| 法律/合规 | `docs/legal/README.md`、`privacy-notice-draft.md`、`beta-terms-draft.md`、`copyright-takedown.md`、`third-party-content-policy.md`（均不构成法律意见） |
| 文件治理 | `docs/file-lifecycle.md`、`MANIFEST.yaml`、`file-ledger.html` |

## 5. 常用命令

```bash
make lint          # ruff check + format --check
make format        # ruff format
make test          # pytest（TEST_DATABASE_URL 可覆盖）
make test-api      # 仅 API
make test-db       # 仅数据/约束
make verify        # verify.sql + 迁移状态 + 关键计数
make health        # Gate + 证据（变异/性能/备份/检查器/复核）+ 快照/看板
make health-full   # 强制重跑变异测试后执行完整健康流水线
make secrets       # 敏感文件/密钥扫描
make backup        # pg_dump 到 .backups/
make restore-check # 恢复到临时库并校验，不覆盖现库
make build-ledger  # MANIFEST.yaml → MANIFEST.md + file-ledger.html
make ci            # CI 同款：安装/迁移/seed/lint/test/health
```

## 6. 数据基线（用于回归）

| 项 | 值 |
| --- | ---: |
| 表/视图 | 35 表 + 2 视图 |
| 字幕 cue | 66 |
| 词 occurrence | 701 |
| 不同词 | 275 |
| 说话人 | 2 |
| 停顿 | 13 |
| 视频/资产/任务/字幕版本 | 1 / 8 / 6 / 3 |

来源：`db/verify.sql` 与 `tests/test_data_quality.py`。修改 seed/清洗脚本必须保持或显式更新基线。

## 7. 当前限制与风险

1. **认证已实现但非最终形态**：邮箱魔法链接 + 会话/CSRF + 应用层隔离；无密码/2FA/OIDC 实接、无账号恢复、无数据库 RLS（P0-05 部分完成）。
2. **许可证/法律文本待审核**：专有 LICENSE 与四份草案已备，版权人/联系方式与法律意见未完成；未审核前不得公开分发音频/字幕/截图（P0-10 待法律确认）。
3. **生产部署未定**：只有本地/compose/CI；无域名/TLS/监控/异地备份。
4. **原视频已删除**：`src/video_raw.m4s` 缺失；部分证据无法从本地重建。
5. **临时 MP4 未删除**：`work/proto_media.mp4` 为验收后删除候选，删除前确认 HTML 内嵌副本可播放。
6. **构建脚本漂移**：698/701 词断言差异、清理版文件名差异，详见 `docs/seg01-disposition.md`。
7. **敏感临时文件**：media-lab 的 cookies/URL/playurl/view 仅标记/忽略，未删除；由负责人按处置文档清理。
8. **ASR 非完全可复现**：模型缓存约 4.45 GiB 不入库；最终 701 词含人工修订。

## 8. 维护规则

- 不删除/移动原始字幕/媒体；新版本新增记录，不覆盖。
- schema 变更只通过 Alembic；禁止在生产直接跑 `schema.sql`。
- 新文件登记 `MANIFEST.yaml`，运行 `make build-ledger`；`make health` 会校验。
- 任何跨用户查询必须带 `user_id`；数据库 RLS 作为后续 defense-in-depth。
- 不提交密钥、cookies、签名 URL、媒体、模型、备份；发现泄露按 `SECURITY.md`。
- 变更前读 `docs/process/definition-of-done.md`；完成以可运行验证为准，不以“文档写完”为准。

## 9. 来源与致谢

- 视频：Bilibili《【HQTS播客空间·第四期（上）| 嘉宾 Nick White】》`BV136HQ6WEY8`。
- 说话人：Ksenia（主持人）、Nick White（嘉宾）。
- ASR：faster-whisper large-v3（int8，CPU）；人工校对与修订。
- 版权状态：`unknown_public`；再分发边界未确认，见 `docs/legal/README.md`。
