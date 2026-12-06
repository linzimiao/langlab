# ADR 0008 · 身份与认证模型

- 状态：accepted
- 日期：2026-12-06
- 决策者角色：工程负责人（用户已拍板产品方向）
- 关联：`migrations/versions/0002_auth_identity.py`、`api/auth.py`、`tests/test_auth.py`、ADR 0005

## 背景

原实现只有 `users` 表与固定 `demo@langlab.local`，写接口无认证。需要支持邮箱魔法链接登录、后续 OIDC/手机号等可插拔登录方式，并保证换绑不改变数据归属。用户明确要求：

- 稳定、不可变的系统 `user_id` 是所有权主键；
- 邮箱/手机/OIDC/密码/昵称是可变的绑定；
- 支持多登录方式、一个主身份、验证与最近使用时间；
- 解绑需审计，且至少保留一种登录方式；
- 换绑不得影响 `user_id` 与历史数据。

## 选项

1. **独立身份表 + 稳定 users.id**
   - `users.id` 作为不可变 `user_id`；`user_identities` 存类型化标识；`users.email` 仅作主邮箱镜像。
   - 优点：换绑不动业务表外键；可扩展 OIDC/手机号；审计清晰。
   - 缺点：多一层 join；镜像字段需要同步。
2. 直接把 email 当主键/唯一登录名
   - 优点：简单；缺点：换绑会断历史，无法多登录方式，不可行。
3. 每个登录方式一张表
   - 优点：字段独立；缺点：查询/约束/扩展成本高，审计分散。
4. 外部 IdP 唯一事实源
   - 优点：少存凭据；缺点：当前无 IdP，且用户明确要可插拔，不能绑定单一提供方。

## 决策

采用方案 1：**稳定 `user_id` + 类型化身份绑定**。

### 数据模型（迁移 `0002_auth_identity`）

- `users.id`（UUID）为不可变 `user_id`；`users.email` 改为可空，仅镜像当前主邮箱身份，供旧查询兼容。
- `user_identities`：`identity_type`（email/phone/oidc）、`identifier`、`display_name`、`verified_at`、`is_primary`、`last_used_at`、`metadata`、软撤销 `revoked_at`。
  - 部分唯一索引：同一类型+标识仅一条 active；每个用户仅一条 active 主身份。
- `user_credentials`：password/totp/recovery_code 的哈希与撤销；为后续密码/2FA 预留，不存明文。
- `sessions`：服务端会话，仅存 token/CSRF 的 SHA-256；含 IP/UA/过期/撤销。
- `magic_link_tokens`：一次性登录令牌，仅存 SHA-256，15 分钟过期，记录请求 IP/UA。
- `auth_events`：追加写审计；**不设外键**，保留历史 UUID，配合不可变触发器，避免删除账号/身份时改写审计。
- 可选 `invite_codes` 未在本期启用（内测邀请由运营侧控制）。

### 认证流程

- `POST /api/v1/auth/magic-link/request`：规范化邮箱（NFKC/小写/去尾点），对合法格式一律 202，防枚举；按邮箱与 IP 限流；使旧未用令牌失效；发送新链接。
- `GET /api/v1/auth/magic-link/verify?token=`：原子标记 `used_at`，创建会话，设置 `langlab_session`（HttpOnly/SameSite=Lax/生产 Secure）与可读 `langlab_csrf`，303 到 `/account`。
- 受保护写操作要求 `X-CSRF-Token` 与 Cookie 双提交，服务端比对哈希。
- 登出撤销会话；`/api/v1/auth/me` 返回用户与身份；主身份切换、解绑在用户行锁内完成，禁止删除最后一种登录方式。
- 开发邮件适配器写 `logs/magic_links.log`（0600），不输出到 stdout；生产可切 SMTP/Resend，凭据仅走环境变量。

### 授权边界

- 业务写接口从会话派生 `user_id`，不信任请求体中的用户标识。
- 公开视频读取保持匿名；`/me`、账号操作、查词/练习写入需要登录。
- 本期为应用层隔离 + 测试覆盖；数据库 RLS 作为后续 defense-in-depth（见 `SECURITY.md`）。

## 后果

正面：

- 换绑邮箱/手机不影响 `user_id`、历史练习与审计。
- 多登录方式与主身份规则明确；OIDC 可作为新 `identity_type` 接入。
- 令牌仅存哈希，泄露数据库不等于可直接登录。
- 审计不可篡改且不阻塞账号删除。

负面/约束：

- `users.email` 镜像需在身份变更后同步（已封装 `_sync_primary_email`）。
- 身份变更需用户行锁串行化，写并发有轻微锁竞争。
- 尚无密码/2FA 登录、账号恢复、RLS；OIDC 仅预留模型。
- 邮件真实投递（SMTP/Resend）未做线上验证，仅代码与配置。

## 复审触发

- 接入 OIDC/手机号/密码登录或 2FA。
- 需要多租户/RLS 或组织账号。
- 会话改为分布式存储/多实例部署。
- 引入邀请码、账号合并或数据导出/删除自助流程。
