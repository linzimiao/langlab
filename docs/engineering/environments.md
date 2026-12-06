# 环境与配置

> 状态：baseline v0.1 · 最后校验：2026-12-06 · 负责人角色：工程负责人
> 原则：本地默认可跑；CI 可复现；生产必须显式配置且不依赖默认值。

## 1. 环境矩阵

| 环境 | Python | PostgreSQL | 扩展 | 数据 | 用途 |
| --- | --- | --- | --- | --- | --- |
| local | 3.12 | 14.24（本机） | pgcrypto/citext/pg_trgm/unaccent/vector | 真实 Segment 01 | 开发/验证 |
| test | 3.12 | 14/16 | 同上 | 测试库/事务 | pytest |
| ci | 3.12 | 16 | 同上（pgvector 镜像） | 空库 + seed | 门禁 |
| compose | 容器 | 16 + pgvector | 同上 | 卷/空库 | 可复现环境 |
| prod | 待定 | 16+ | 同上 | 待定 | 对外（blocked） |

## 2. 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql:///langlab` | API/脚本连接串；生产必须显式 |
| `TEST_DATABASE_URL` | `postgresql:///langlab_test` | pytest；未设置时回退本地 |
| `LANG_LAB_ENV` | `local` | `local`/`ci`/`prod`；影响日志/安全默认 |
| `API_HOST` | `127.0.0.1` | 绑定地址；生产由平台注入 |
| `API_PORT` | `8000` | 端口 |
| `CORS_ORIGINS` | 空 | 逗号分隔白名单；默认关闭 |
| `RATE_LIMIT_PER_MINUTE` | `120` | 进程内限流 |
| `MAX_REQUEST_BYTES` | `1048576` | 请求体上限 |
| `ENABLE_DEMO_WRITES` | `false`（目标） | demo 写开关（P2；当前接口始终注册，需配合不对外） |
| `LOG_LEVEL` | `INFO` | 日志级别 |

规则：

- `.env` 不入库；`.env.example` 只放占位/默认值，不含真实密钥。
- 生产密钥用 secret manager；不写入镜像/仓库/日志。
- 代码不硬编码连接串/域名/凭据；通过 settings 读取。
- 新增变量必须更新本文件与 `.env.example`。

## 3. 本地启动

```bash
cp .env.example .env        # 可选；不提交
make setup                  # 安装依赖（建议 venv）
make db-create              # 创建 langlab（如不存在）
make migrate                # alembic upgrade head
make seed                   # Segment 01（幂等）
make verify                 # 数据校验
make run                    # http://127.0.0.1:8000
```

无 `.env` 时使用默认本地连接；若本机 PostgreSQL 用户/端口不同，显式设置 `DATABASE_URL`。

## 4. CI 配置

- PostgreSQL 16 service + `pgvector/pgvector:pg16` 镜像。
- `DATABASE_URL=postgresql://postgres:postgres@localhost:5432/langlab`。
- 步骤：checkout → setup Python 3.12 → pip install -r requirements-dev.txt → alembic upgrade head → seed → ruff → pytest → healthcheck。
- 不使用生产密钥；`GITHUB_TOKEN` 只读默认权限。
- 缓存 pip 可加速；缓存键包含 requirements 哈希。

## 5. 生产要求（未实现）

- 显式 `DATABASE_URL`（TLS）、secret manager、非 root、只读根文件系统。
- 反向代理/TLS/HSTS；安全头由应用/网关共同保证。
- 健康探针 liveness/readiness 分离；启动前迁移由 Job/一次性任务执行。
- 日志集中、指标/告警、备份/恢复演练；禁止在生产跑 `schema.sql`。
- 环境隔离：staging 与 prod 不共享数据库/密钥。

## 6. 配置变更

- 变更默认值/新增变量：更新文档/示例/测试；评估对本地/CI/生产影响。
- 安全相关默认值（CORS/限流/写开关）变更需评审。
- 生产配置变更走变更管理，保留 diff/审批/回滚。
