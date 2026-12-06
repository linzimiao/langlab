# API 约定

> 状态：baseline v0.1 · 最后校验：2026-12-06 · 负责人角色：工程负责人
> 适用范围：`api/` 下所有 HTTP 接口；OpenAPI 3.1 由 FastAPI 生成，`api/openapi.json` 为发布快照。

## 1. 版本与路径

- 基础路径：`/api/v1`；系统接口 `/health`、`/` 不带版本。
- 版本升级：破坏性变更升 `/api/v2`，旧版至少保留一个迭代并标注 deprecated。
- 资源名用复数、kebab-case：`practice-sessions`、`practice-events`。
- 路径参数为 UUID；非法 UUID 返回 422，不存在返回 404。

## 2. 请求

| 项 | 约定 |
| --- | --- |
| Content-Type | `application/json`；写接口必须 |
| 字符集 | UTF-8 |
| 时间 | ISO 8601 UTC，带 `Z`/偏移；数据库 `timestamptz` |
| ID | UUID 字符串；不暴露自增序列 |
| 分页 | `limit`（默认 20，最大 100）、`offset`（≥0）；响应含 `total` |
| 过滤 | 查询参数，未知值返回空集；不做模糊猜测 |
| 幂等 | 写接口支持 `Idempotency-Key`（后续）；当前 demo 写以唯一约束兜底 |
| 请求体上限 | 1 MiB（中间件）；超限 413 |
| 请求 ID | 接受 `X-Request-ID`，否则生成；响应回写；日志使用同一 ID |

## 3. 响应

### 3.1 成功

- 200：读取/更新；201：创建；204：删除（当前无删除接口）。
- JSON 对象或数组；字段使用 snake_case。
- 列表统一为对象：`{ "items": [], "total": 0, "limit": 20, "offset": 0 }`；仅 `/api/v1/videos` 当前返回裸数组，迁移到统一分页需新版本。

### 3.2 错误（统一格式）

```json
{
  "error": {
    "code": "not_found",
    "message": "segment not found",
    "request_id": "…"
  }
}
```

| HTTP | code | 场景 |
| ---: | --- | --- |
| 400 | `bad_request` | 语义非法、无法处理的输入 |
| 401 | `unauthorized` | 未认证或会话无效 |
| 403 | `forbidden` | CSRF 校验失败或无权限 |
| 404 | `not_found` | 资源不存在 |
| 409 | `conflict` | 唯一约束/幂等冲突 |
| 413 | `payload_too_large` | 超过请求体上限 |
| 422 | `validation_error` | 参数/body 校验失败（FastAPI 默认结构可保留，但不得含堆栈） |
| 429 | `rate_limited` | 超过限流；响应含 `Retry-After` |
| 500 | `internal_error` | 未预期错误；不返回异常字符串 |
| 503 | `unavailable` | 数据库/依赖不可用；不返回连接串 |

> 当前 FastAPI 默认 422 结构为 `{"detail":[...]}`；在 v0.2 统一为上述 envelope 时需版本化，避免破坏客户端。

## 4. 认证与授权

### 4.1 登录（邮箱魔法链接）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/v1/auth/magic-link/request` | 规范化邮箱；对合法格式一律 202，防枚举；按邮箱/IP 限流 |
| GET | `/api/v1/auth/magic-link/verify?token=` | 一次性令牌校验；成功 303 `/account` 并下发 Cookie |

- 令牌 32 字节随机，数据库仅存 SHA-256，15 分钟过期，一次性。
- 成功登录下发两个 Cookie：`langlab_session`（HttpOnly、SameSite=Lax、生产 Secure）与 `langlab_csrf`（可读，供 JS 读取）。
- 风格：服务端会话（非 JWT）；登出撤销会话。

### 4.2 受保护接口与 CSRF

- 写操作（POST/PATCH/DELETE）必须带 `X-CSRF-Token`，值取自 `langlab_csrf` Cookie；缺失/不匹配返回 403 `forbidden`。
- 未认证访问受保护接口返回 401 `unauthorized`；错误响应不泄露用户是否存在。
- `user_id` 由服务端会话派生，请求体不得携带可信用户标识。
- 当前受保护：`/api/v1/auth/me`（GET/PATCH）、`/api/v1/auth/logout`、主身份设置、身份解绑、练习会话/事件写入。
- 公开读取（视频/片段/词/搜索/统计）保持匿名。

### 4.3 身份模型

- `users.id` 为不可变 `user_id`；邮箱/手机/OIDC 是 `user_identities` 中的可变绑定。
- 每个用户一个主身份；主身份切换/解绑需已验证身份，且至少保留一种登录方式。
- 换绑不改变 `user_id`、历史练习与审计；详见 ADR 0008。

### 4.4 授权与数据库

- 角色 `learner`/`editor`/`admin` 预留；资源级检查必须显式。
- 数据库 RLS 尚未启用；当前应用层隔离 + 测试覆盖，RLS 作为后续 defense-in-depth。
- 服务间：最小权限数据库账号；不使用超级用户。

## 5. 安全响应头

中间件设置：

- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: no-referrer`
- `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`（API JSON 响应）
- `Cache-Control: no-store`（含用户数据时）
- `X-Request-ID`

CORS 默认关闭；需要前端跨域时配置显式白名单，不使用 `*` 携带凭据。

## 6. 限流

- 进程内固定窗口（当前）：按客户端 IP + 路径，默认 120 请求/分钟；突发 20。
- 生产目标：网关/Redis 分布式限流；按用户/租户配额。
- 超限 429，带 `Retry-After`；健康检查不计入或单独配额。

## 7. 日志与可观测性

- 每个请求记录：request_id、method、path（不含查询串中的敏感值）、status、duration_ms、client_ip（可脱敏）。
- 不记录：Authorization、Cookie、email、签名 URL、请求体全文。
- 健康检查区分 liveness（进程）与 readiness（DB）；当前 `/health` 同时查 DB。
- 指标（目标）：请求数/延迟/错误率、DB 连接、慢查询；当前由 healthcheck 记录耗时。

## 8. 兼容与弃用

- 新增字段向后兼容；删除/改义必须升版本。
- 弃用：响应头 `Deprecation`/文档标注；至少一个迭代后移除。
- OpenAPI 快照变更需在 PR 说明；契约测试（P2）阻止意外破坏。

## 9. 当前接口清单（v0.1）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/` | 服务信息 |
| GET | `/health` | DB/扩展/表数/延迟 |
| GET | `/api/v1/videos` | 视频列表/过滤 |
| GET | `/api/v1/videos/{id}` | 视频详情（主题/选片/发现） |
| GET | `/api/v1/segments/{id}` | 片段详情（说话人/字幕版本/资产） |
| GET | `/api/v1/segments/{id}/cues` | 分页 cue |
| GET | `/api/v1/words/{id}` | 词条 + occurrence |
| GET | `/api/v1/search` | FTS/trigram 搜索 |
| GET | `/api/v1/stats` | 语料统计 |
| POST | `/api/v1/practice-sessions` | 登录后创建练习（需 CSRF） |
| POST | `/api/v1/practice-events` | 登录后追加事件（需 CSRF） |
| POST | `/api/v1/auth/magic-link/request` | 请求登录链接（匿名） |
| GET | `/api/v1/auth/magic-link/verify` | 验证登录链接（匿名） |
| GET | `/api/v1/auth/me` | 当前用户与身份（登录） |
| PATCH | `/api/v1/auth/me` | 修改昵称（登录 + CSRF） |
| POST | `/api/v1/auth/logout` | 撤销会话（登录 + CSRF） |
| POST | `/api/v1/auth/identities/{id}/primary` | 设为主身份（登录 + CSRF） |
| DELETE | `/api/v1/auth/identities/{id}` | 解绑身份（登录 + CSRF） |

> 变更接口必须同步：`api/openapi.json`、本文件、PRD 验收标准、相关测试。
