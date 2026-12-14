# Host 环境契约模板

> 每个执行环境一份（`local-windows.md`、`cloud-sandbox.md`、`staging.md`）。
> 缺字段即视为不合格。**任何字段不许写密钥值**，只写键名或位置。
> 每次环境变化（装依赖、换 PG、改端口、换 Python）都必须更新本文件并提交。

## 1. 身份

| 项 | 值 |
| --- | --- |
| 主机名 / 标识 | |
| 操作系统 | |
| 角色 | 开发 / 只读核验 / 验收 |
| 仓库路径 | |
| 最后验证时间 | |

## 2. 工具链版本

| 项 | 实际版本 | CI 基准 | 是否一致 |
| --- | --- | --- | --- |
| Python | | 3.12 | |
| Node | | 见 `ci.yml` | |
| npm | | | |
| PostgreSQL 服务端 | | 16 | |
| PostgreSQL 客户端 | | | |
| pgvector | | | |

## 3. 数据库

| 项 | 值 |
| --- | --- |
| 来源（原生 / Docker / 托管） | |
| 主机与端口 | |
| 数据库名 | |
| 迁移版本（`alembic current`） | |
| 与仓库 migration head 是否一致 | |

## 4. Seed 步骤清单（必填，逐条写跑没跑）

| 命令 | 跑了没 | 结果 |
| --- | --- | --- |
| `alembic upgrade head` | | |
| `python db/seed_seg01.py` | | |
| `python scripts/seed_language.py` | | |
| `python scripts/seed_workbench.py` | | |
| 其他： | | |

## 5. 媒体与外部资产

| 资产 | 在位 | 缺失时的后果 |
| --- | --- | --- |
| `web/public/media/demo/` | | 依赖媒体的 seed 会 SKIP |
| 原始母本（960 MB 级） | | 无法做真实音视频验收 |

## 6. `.env` 键名（**只写键名，绝不写值**）

```
DATABASE_URL
...
```

## 7. 自检输出（原样粘贴）

```text
$ python scripts/env_selfcheck.py
（粘贴完整矩阵）
```

## 8. 已知差异与绕行

| 差异 | 原因 | 绕行 | 风险 |
| --- | --- | --- | --- |
| | | | |
