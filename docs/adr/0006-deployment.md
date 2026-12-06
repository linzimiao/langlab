# ADR 0006 · 部署与运行

- 状态：accepted（本地/CI），生产待定
- 日期：2026-12-06
- 决策者角色：工程负责人（兼运维）
- 关联：`docker-compose.yml`、`Makefile`、`docs/operations/runbook.md`

## 背景

当前 API 以手工 `uvicorn` 进程运行，数据库是本机 PostgreSQL 14；没有容器、进程管理、备份或监控。需要先让任意机器可复现，再谈生产平台。

## 选项

1. **本地系统进程 + docker-compose（PG16+pgvector）+ GitHub Actions CI**
   - 优点：改动小、离线可用；CI 与本地命令一致；compose 可复现数据库。
   - 缺点：生产仍需平台；容器镜像/密钥/网络未定。
2. Kubernetes
   - 优点：扩展/生态；缺点：当前规模过重，运维成本高。
3. 单机 systemd + 反向代理
   - 优点：简单；缺点：无隔离/弹性，恢复靠人。
4. 托管 PaaS（Fly/Render/Railway）
   - 优点：快；缺点：数据驻留/成本/供应商锁定需评估。

## 决策

- **开发/CI**：本地 Python + 本地 PostgreSQL；提供 `docker-compose.yml`（PG16 + pgvector，可选 API）作为可复现环境。
- **CI**：GitHub Actions，PostgreSQL 16 + pgvector service，执行 migrate/seed/test/lint/health。
- **生产**：暂不选型（blocked）；要求至少：容器/进程管理、TLS、secret manager、每日备份、健康探针、日志/指标、回滚。
- **运行约定**：`make run` 启动 API；`make health` 作为统一门禁；端口/URL 由环境变量覆盖。

## 后果

正面：

- 新机器可按 README/compose 启动；CI 与本地一致。
- 不提前锁定云厂商；生产决策可基于成本/合规。
- 健康检查成为部署前门禁。

负面/约束：

- 本地 compose 与生产仍有差异；需要 staging 验证（P2）。
- 无自动扩缩容/多副本；单机故障需人工恢复。
- Docker 不可用时只能本机验证，需在报告中说明。

## 复审触发

- 确定生产平台/合规区域。
- 需要多环境/蓝绿/灰度。
- 流量/可用性要求超过单机。
