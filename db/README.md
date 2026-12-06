# 数据库 v0.1

PostgreSQL 结构、种子与验收脚本。数据库是内容/学习数据的唯一事实源；二进制对象存放在 `storage/README.md` 描述的本地/S3 对象层。

## 文件

| 文件 | 作用 |
|---|---|
| `schema.sql` | 30 张基线表、扩展、索引、触发器、视图；幂等 `IF NOT EXISTS`；认证表由迁移 0002 添加 |
| `seed_seg01.py` | 第 1 段真实数据导入；确定性 UUIDv5、全量 upsert；无伪造练习数据 |
| `verify.sql` | 计数、许可/选择溯源、资产哈希、FTS、空表约束的强制验收 |
| `README.md` | 本说明 |

## 初始化

```bash
# PostgreSQL 14 已安装；目标版本为 16+
pg_ctlcluster 14 main start
createdb langlab

cd /data/shared/langlab
psql -d langlab -v ON_ERROR_STOP=1 -f db/schema.sql
python3 db/seed_seg01.py
psql -d langlab -v ON_ERROR_STOP=1 -f db/verify.sql
```

种子脚本可重复执行；所有 id 由 `uuid5(NAMESPACE, '...')` 生成，重复运行不会增加行数。它只读取 `/data/shared/media-lab/` 的既有文件并计算 sha256，不移动/覆盖源文件。

## 连接

```text
postgresql:///langlab                      # 本机 peer 认证（当前验证环境）
postgresql+psycopg:///langlab              # API 默认 SQLAlchemy URL
```

## 结构概要

- 扩展：`pgcrypto`、`citext`、`pg_trgm`、`unaccent`、`vector`（pgvector 0.8.0）。
- 30 张基线表 + 迁移 0002 的 5 张认证表（共 35），6+1 个领域；视图 `v_segment_stats`、`v_video_catalog`。
- 生成列：`segments.duration_seconds`、`pauses.duration_seconds`、`utterances.text_tsv`。
- 只追加：`point_ledger`（UPDATE/DELETE 触发器拒绝）；`practice_events` 由应用层保持追加语义。
- 向量：`embeddings.embedding vector(384)` + HNSW 余弦部分索引（当前 0 行，未写入假向量）。
- 软删除：用户/内容表 `deleted_at`；事件/账本/occurrence 不使用软删除。

## 当前数据（验收）

| 指标 | 值 |
|---|---|
| 表 | 30 |
| 片段 | 1（0–224.6 s） |
| cue | 66 |
| 词 occurrence | 701 |
| 去重词条 | 275 |
| 说话人 | 2（Nick 535 / Ksenia 166） |
| 停顿 | 13 |
| 字幕版本 | 3 |
| 媒体资产 | 8（42,348,710 B） |
| 处理任务 | 6 |
| 短语/语法模式 | 3 / 3 |
| 词义/笔记 | 3 / 4 |
| 练习/掌握/积分/向量 | 0 / 0 / 0 / 0 |

## 限制

- 实测 PostgreSQL 14.24；schema 目标 16+，未在 16 上执行迁移演练。
- `schema.sql` 面向空库；已有库变更应使用迁移工具（建议 Alembic）而不是盲目重跑。
- 未创建 `schema_migrations` 表；当前以文件版本 + 备份/恢复流程管理。
- 根用户 peer 认证仅用于本地验收；生产必须使用独立最小权限角色和密码/证书。
