# 依赖与漏洞管理策略

> 状态：baseline v0.1 · 最后校验：2026-12-06 · 负责人角色：工程负责人
> 关联：`pyproject.toml`、`requirements*.txt`、`scripts/healthcheck.py`、`docs/architecture/security-architecture.md`

## 1. 原则

1. **可复现**：直接依赖精确固定；CI/本地使用同一清单。
2. **最小化**：能不加依赖就不加；新增需说明用途、许可、维护状态。
3. **可审计**：扫描结果、例外、升级记录可追溯。
4. **及时修复**：按严重级别 SLA 处理；不能用“暂时忽略”长期挂起。

## 2. 依赖清单

- 运行时：`requirements.txt`（由 `pyproject.toml` 的 `[project].dependencies` 镜像）。
- 开发：`requirements-dev.txt`（`-r requirements.txt` + ruff/pytest/alembic/pip-audit/httpx）。
- 版本格式：`package==x.y.z`；禁止 `latest`/范围作为唯一约束。
- 新增/升级：改 pyproject + requirements，跑 `make setup/lint/test/health`，在 PR 说明变更理由与风险。
- 传递依赖由 pip 解析；需要完全锁定时生成 `requirements.lock`（P2），当前以直接依赖固定 + 扫描为准。

## 3. 漏洞扫描

- 工具：`pip-audit`；healthcheck 的 `dependencies` 检查执行。
- 命令：`pip-audit -r requirements.txt --format json`（healthcheck 内部解析）。
- 网络不可用/数据库超时：标记 `skip` 并写明原因，不伪造通过；下次重试。
- 例外：必须登记 CVE/包/版本/原因/到期日/补偿措施；到期自动失败。
- CI 与本地同一命令；生产发布前必须跑。

## 4. 修复 SLA

| 严重级别 | 目标 | 说明 |
| --- | --- | --- |
| Critical | 24 小时内缓解，7 天内修复 | 远程可利用/无认证/数据泄露 |
| High | 7 天内修复 | 需认证但影响大 |
| Medium | 30 天内修复 | 有限影响/需条件 |
| Low | 下个迭代 | 低风险/无可行利用 |

无法立即升级时：隔离/禁用受影响功能、加补偿控制、登记例外并设到期日。

## 5. 升级流程

1. 阅读 changelog/breaking changes；评估 API/DB/行为影响。
2. 小步升级；一次一个主版本；不混入功能改动。
3. 跑 lint/test/verify/health；必要时补迁移/兼容层。
4. 更新 CHANGELOG 与依赖清单；记录回滚版本。
5. 生产发布前在 staging/备份后执行；观察错误率/延迟。

## 6. 供应链安全

- 只从官方 PyPI/可信源安装；不使用未知 URL/本地 wheel（除非校验哈希）。
- CI 使用最小权限 token；fork PR 不注入密钥。
- 构建产物与 commit 绑定；容器固定 digest（未来）。
- 定期审查不再维护/无许可/高风险依赖。

## 7. 当前基线（2026-12-06）

| 包 | 版本 | 用途 |
| --- | --- | --- |
| fastapi | 0.165.2 | API |
| uvicorn | 0.55.0 | ASGI server |
| sqlalchemy | 2.1.10 | DB 访问 |
| psycopg[binary] | 3.3.9 | PostgreSQL driver |
| pydantic | 2.14.4 | 校验 |
| PyYAML | 6.0.3 | MANIFEST/脚本 |
| alembic | 1.20.1 | 迁移（dev） |
| pytest | 9.2.0 | 测试（dev） |
| ruff | 0.17.6 | lint/format（dev） |
| pip-audit | 2.10.1 | 漏洞扫描（dev） |
| httpx | 0.28.1 | API 测试（dev） |

> 版本升级后必须更新本表与清单；healthcheck 校验 pyproject/requirements 一致。
