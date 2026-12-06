# 运行手册（Runbook）

> 状态：baseline v0.1 · 最后校验：2026-12-06 · 负责人角色：工程负责人（兼运维）
> 适用：本地/CI/单机开发环境。生产部署未定；生产章节为待办，不冒充已实现。

## 1. 服务清单

| 服务 | 启动 | 停止 | 探活 |
| --- | --- | --- | --- |
| PostgreSQL | 系统服务/`docker compose up -d db` | 系统服务/`docker compose stop db` | `pg_isready` |
| API | `make run` 或 `uvicorn api.main:app` | `Ctrl-C`/`kill <pid>` | `curl -fsS localhost:8000/health` |
| 原型 | 直接打开 HTML | 关闭浏览器 | 页面可播放 |

## 2. 首次启动

```bash
cd /data/shared/langlab
cp .env.example .env        # 可选
make setup
make db-create
make migrate
make seed
make verify
make run
```

验证：

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/api/v1/stats
```

预期：health `status=ok`、tables=35、扩展含 vector；stats 计数 66/701/275。认证冒烟：匿名 `GET /api/v1/auth/me` 返回 401。

## 3. 日常操作

| 场景 | 命令 | 备注 |
| --- | --- | --- |
| 改代码后 | `make lint && make test` | 提交前 |
| 改 schema | 新增 migration → `make migrate` → `make test` | 禁止直接改库 |
| 重新导入语料 | `make seed` | 幂等；先备份 |
| 数据校验 | `make verify` | `ALL CHECKS PASSED` |
| 全量门禁 | `make health` | 生成快照/看板；非零即失败 |
| 备份 | `make backup` | 输出到 `.backups/` |
| 恢复演练 | `make restore-check` | 临时库，不覆盖现库 |
| 查日志 | `tail -f /tmp/langlab_api.log` | 生产用集中日志 |

## 4. 故障处理

### 4.1 API 起不来

1. `python3 -c "import api.main"` 看导入错误。
2. 检查 `DATABASE_URL`、PostgreSQL `pg_isready`。
3. 检查端口占用：`ss -ltnp | grep 8000`。
4. 看启动日志；修复后重启，不要反复盲启。

### 4.2 `/health` 503

1. `psql "$DATABASE_URL" -c 'select 1'`。
2. 检查扩展：`select extname, extversion from pg_extension;`。
3. 表数是否 35；迁移是否 head：`alembic current`。
4. 若 DB 正常但 API 仍 503，查看服务端日志（响应已脱敏，细节只在日志）。

### 4.3 迁移失败

1. `alembic current`/`alembic history` 确认版本。
2. 不要直接改 `alembic_version`；先备份。
3. 在临时库复现：`createdb langlab_mig_test` → `DATABASE_URL=... alembic upgrade head`。
4. 修复迁移或向前修复；记录事件。

### 4.4 数据计数异常

1. `make verify` 看失败断言。
2. `psql` 查 `v_segment_stats`。
3. 确认是否跑了测试写入/错误 seed；用备份恢复或补偿脚本。
4. 不直接 DELETE 生产数据；先隔离/备份。

### 4.5 登录邮件/魔法链接问题

1. 开发环境默认 `EMAIL_ADAPTER=console`：查看 `logs/magic_links.log`（0600），确认链接主机为 `APP_BASE_URL`。
2. 202 但无邮件：检查适配器配置/凭据；生产看 SMTP/Resend 退信与服务商日志；不要打印令牌到工单。
3. 链接 400：已使用或过期（15 分钟）；重新请求。429：触发邮箱/IP 限流，等待窗口或调整配置（需评审）。
4. 登录后 401/403：确认 `langlab_session` 存在且未过期；写请求带 `X-CSRF-Token`（值来自 `langlab_csrf`）；生产 `COOKIE_SECURE=true` 时必须是 HTTPS。
5. 不要手工把明文令牌写入数据库；表内只应有 SHA-256。

### 4.6 磁盘/内存不足

1. `df -h`、`du -sh .backups models`。
2. 清理临时文件需确认非唯一副本；敏感文件不擅自删除。
3. 模型缓存可重新下载；备份按保留策略轮转。

## 5. 启停与回滚

```bash
# 停止
kill <uvicorn_pid>
# 启动
nohup uvicorn api.main:app --host 127.0.0.1 --port 8000 > /tmp/langlab_api.log 2>&1 &
# 回滚应用
git revert <commit>
# 回滚数据库（仅演练/必要时，先备份）
alembic downgrade -1
```

- 生产禁止直接 `kill -9`/删库；按事件响应。
- 回滚后跑 `make verify`/`make health` 并记录。

## 6. 发布/变更

见 `docs/engineering/release-process.md` 与 `docs/process/change-management.md`。核心：备份 → 迁移 → 启动 → 健康 → 冒烟 → 观察 → 记录。

## 7. 生产待办（未实现）

- 进程管理/容器编排、TLS/域名、secret manager、日志/指标/告警。
- 每日备份 + 异地保留 + 恢复演练；RPO/RTO 目标。
- liveness/readiness 分离、限流网关、WAF、灰度/回滚。
- 值班/告警路由/升级路径。

> 生产环境未建立前，禁止将本地 API 暴露到公网。
