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
| 401 | `unauthorized` | 未认证（认证落地后） |
| 403 | `forbidden` | 已认证但无权限 |
| 404 | `not_found` | 资源不存在 |
| 409 | `conflict` | 唯一约束/幂等冲突 |
| 413 | `payload_too_large` | 超过请求体上限 |
| 422 | `validation_error` | 参数/body 校验失败（FastAPI 默认结构可保留，但不得含堆栈） |
| 429 | `rate_limited` | 超过限流；响应含 `Retry-After` |
| 500 | `internal_error` | 未预期错误；不返回异常字符串 |
| 503 | `unavailable` | 数据库/依赖不可用；不返回连接串 |

> 当前 FastAPI 默认 422 结构为 `{"detail":[...]}`；在 v0.2 统一为上述 envelope 时需版本化，避免破坏客户端。

## 4. 认证与授权（目标，当前未实现）

- 方案待定（OIDC/邮箱魔法链接/本地账号）；未决策前写接口只允许 demo 用户且不得对外。
- 传输：仅 HTTPS；Bearer token 或 HttpOnly session cookie（待定）。
- 授权：角色 `learner`/`editor`/`admin`；资源级检查必须显式。
- 数据库：用户域表启用 RLS，API 在事务内设置 `app.user_id`；SQL 仍显式带 `user_id` 作为双保险。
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
| POST | `/api/v1/practice-sessions` | demo 创建练习 |
| POST | `/api/v1/practice-events` | demo 追加事件 |

> 变更接口必须同步：`api/openapi.json`、本文件、PRD 验收标准、相关测试。
