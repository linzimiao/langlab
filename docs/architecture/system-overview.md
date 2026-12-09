# 系统总览

> 状态：baseline · 最后校验：2026-12-06 · 负责人角色：工程负责人
> 关联：`docs/data-architecture.md`、`docs/data-model.md`、`docs/data-model-v0.2.md`、`docs/architecture/security-architecture.md`、ADR 0002–0011。
> **v0.2 增量**：新增 React/Vite 前端与四域路由（`api/domains/`）；仍是单 FastAPI 进程 + 单 PostgreSQL，模块化单体边界见 `docs/architecture/four-domain-architecture.md`。

## 1. 系统上下文

```text
┌─────────────┐   HTTP/JSON   ┌──────────────┐   SQL (psycopg3)   ┌────────────────┐
│ 浏览器/原型  │ ────────────> │ FastAPI      │ ─────────────────> │ PostgreSQL 14/16│
│ (单文件 HTML)│ <──────────── │ api/main.py  │ <───────────────── │ 9 schema/113 表 │
└─────────────┘               └──────┬───────┘                    └────────────────┘
                                     │ metadata only
                                     v
                              ┌────────────────┐
                              │ 对象存储/本地   │
                              │ media_assets   │
                              └────────────────┘
```

系统边界：

- **内部**：API、PostgreSQL、对象存储元数据、迁移/seed/verify/健康检查脚本。
- **外部**：Bilibili 公开视频源（仅素材获取阶段）、ASR 模型（本地）、浏览器。
- **不包含**：生产集群、CDN、消息队列、缓存层、OIDC 提供方（仅预留）。

## 2. 组件

| 组件 | 位置 | 职责 | 当前限制 |
| --- | --- | --- | --- |
| Web 原型 | `docs`/`media-lab/out/seg01_prototype.html` | 单文件播放、字幕、逐词、搜索 | 无后端；媒体内嵌；7.26 MB |
| API | `api/main.py` + `api/auth.py`/`schemas.py`/`settings.py`/`security.py` | 读接口、登录后写、认证/会话/CSRF、健康/统计 | 应用层隔离；无 RLS；无 OIDC 实接 |
| 数据库 | `db/schema.sql` + Alembic | 9 schema、113 基表 + 12 视图、触发器、FTS/向量 | 无 RLS；14 本地/16 目标 |
| 迁移 | `migrations/` | 版本化 schema | `0001_baseline` → `0002_auth_identity` |
| 种子 | `db/seed_seg01.py` | 确定性 UUIDv5 写入 Segment 01 | 硬编码单片段（P2） |
| 校验 | `db/verify.sql`、`tests/` | 计数/约束/FTS/数据质量 | 依赖本地 DB |
| 台账 | `MANIFEST.yaml` + `scripts/build_ledger.py` | 文件来源/派生/校验/保留 | 人工登记 + 自动校验 |
| 健康检查 | `scripts/healthcheck.py` | 16 项 Gate + 证据置信度 + 快照/看板 | 需要本地工具链/DB |
| 备份 | `scripts/backup_db.sh`/`restore_db.sh` | dump/恢复/校验 | 生产存储位置未定 |

## 3. 关键数据流

### 3.1 素材进入（离线，人工触发）

```text
公开视频页/API → 音频流 → ffmpeg 16k mono → faster-whisper → 人工校对
→ SRT/词级 JSON → seed_seg01.py → PostgreSQL → verify.sql
→ 原型 HTML / API → MANIFEST 登记
```

控制点：

- 只处理公开可访问内容；不绕过付费/地区限制。
- 原始视频不长期保存；音频/字幕的再分发需许可确认。
- 每个文件登记来源、checksum、保留策略；敏感 URL/cookie 不入库。

### 3.2 学习者请求（在线，只读）

```text
浏览器 → GET /api/v1/videos|segments|words|search|stats
      → FastAPI 参数校验 → SQLAlchemy text() 参数化查询
      → PostgreSQL（FTS/trigram/视图） → JSON 响应
```

- 所有查询只读；无跨请求状态。
- 错误统一格式；404/422/429/503 不泄露内部细节。
- 公开视频/统计保持匿名；`/me` 与写操作需要登录。

### 3.3 登录与认证（在线）

```text
浏览器 → POST /auth/magic-link/request → 限流 → 生成一次性令牌（存 SHA-256）
       → 邮件适配器（dev 写 0600 日志） → 202
浏览器 → GET /auth/magic-link/verify?token → 原子标记 used_at → 创建会话
       → Set-Cookie langlab_session (HttpOnly) + langlab_csrf → 303 /account
浏览器 → 写请求 + X-CSRF-Token → 校验会话与 CSRF → 从会话派生 user_id
```

- 身份绑定在 `user_identities`；`users.id` 稳定，换绑不改变历史归属。
- 会话令牌/CSRF 仅存哈希；魔法链接 15 分钟、一次性。
- 解绑与主身份切换在用户行锁内完成，禁止删除最后一种登录方式。

### 3.4 练习写入（登录后）

```text
POST practice-sessions/events + 会话/CSRF → 会话 user_id → 事务写入
→ practice_events 追加 → 触发器写 point_ledger（不可变）
```

- 请求体不携带可信 `user_id`；服务端从会话派生。
- 点账本 append-only；修正用补偿条目，不 UPDATE/DELETE。

## 4. 部署视图（当前/目标）

| 环境 | 形态 | 数据 | 用途 |
| --- | --- | --- | --- |
| 本地 | 系统 Python + 本地 PostgreSQL 14 | 真实 Segment 01 | 开发/验证 |
| CI | GitHub Actions + PostgreSQL 16 + pgvector | 空库 migrate + seed | 回归门禁 |
| 本地 compose | Docker Compose（PG16+pgvector，可选 API） | 空库/卷 | 可复现环境 |
| 生产 | 未定（blocked） | 未定 | 对外服务前必须补齐 |

### 4.1 端口与进程（本地）

| 服务 | 默认 | 说明 |
| --- | --- | --- |
| PostgreSQL | 5432 | `DATABASE_URL` 可覆盖 |
| API | 8000 | `make run`；`/health` 探活 |
| 原型 | 文件打开 | 无服务器；无外部请求 |

## 5. 信任边界

1. **浏览器 ↔ API**：不可信输入；已启用认证、CSRF、限流、CORS、请求体限制；仍待 HTTPS/生产加固。
2. **API ↔ PostgreSQL**：受信连接；仍使用最小权限账号与参数化查询；未来 RLS 双保险。
3. **API ↔ 对象存储**：只存元数据；签名 URL 不落库/不写日志。
4. **素材获取 ↔ 外部平台**：公开内容；遵守平台条款；不保存会话凭据。
5. **CI ↔ 仓库/依赖**：最小权限 token；依赖固定；secret scan；不执行不可信 PR 代码于有密钥环境。

## 6. 质量属性

| 属性 | 当前 | 目标 |
| --- | --- | --- |
| 可维护性 | API 拆分后 main.py < 800 行；ruff/pytest | routers 拆分；覆盖率/类型检查 |
| 可追溯性 | 文件台账 + 数据血缘 + Git | 自动校验 + 审计日志 |
| 性能 | 单用户本地可用 | p95 基线 + 慢查询监控 |
| 可用性 | 手工进程/本地 compose | 进程管理 + 探针 + 告警 |
| 安全 | 魔法链接 + 会话/CSRF + 应用层隔离 | RLS/OIDC/2FA/生产 TLS |
| 合规 | 专有许可草案 + 法律草案 | 法律审核 + 下架流程演练 |

## 7. 关键约束

- 数据库是事实源；对象二进制只通过 `media_assets` 元数据引用。
- 不改写已发布字幕/媒体；新版本新增记录，不覆盖。
- schema 变更只能通过 Alembic；禁止在生产直接跑 `schema.sql`。
- 不在仓库保存媒体、模型、cookies、签名 URL、`.env`。
- 任何跨用户查询必须显式 `user_id`；认证已落地，RLS 作为后续 defense-in-depth。

## 8. 扩展触发点

| 触发 | 动作 |
| --- | --- |
| 单片段 > 10 万词/查询变慢 | 分区/物化视图/索引审查；基准测试 |
| 多用户写入 | RLS + 连接池 + 审计（认证已具备） |
| 多对象存储后端 | 抽象 storage adapter；签名 URL 短期化 |
| 多语言/多平台 | 扩平台/语言字段与导入流水线；不改核心表语义 |
| 公开 API | 版本化、配额、开发者文档、滥用监控 |
