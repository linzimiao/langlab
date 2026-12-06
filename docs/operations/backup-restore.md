# 备份与恢复

> 状态：baseline v0.1 · 最后校验：2026-12-06 · 负责人角色：工程负责人（兼运维）
> 目标：任何一次误删/迁移失败/磁盘故障后，能在可接受时间内恢复到已知良好状态。
> 当前仅本地/单机；生产存储位置与保留策略未定。

## 1. 目标（本地基线）

| 指标 | 目标 | 说明 |
| --- | --- | --- |
| RPO | ≤ 24 小时 | 每日全量；生产需 WAL/更高频率 |
| RTO | ≤ 1 小时（本地） | 恢复演练验证 |
| 保留 | 7 日 / 4 周 / 6 月 | 本地先保留最近 7 份；生产分级 |
| 校验 | 每次备份 sha256 + 恢复演练 | 未演练视为无备份 |

## 2. 备份内容

1. **PostgreSQL**：`pg_dump --format=custom`（含 schema + 数据 + 扩展依赖说明）。
2. **对象/媒体清单**：`media_assets` 导出（object_key/sha256/bytes），二进制按存储策略另行备份。
3. **配置**：`.env.example`、compose、迁移版本；不含真实密钥（密钥在 secret manager）。
4. **台账**：MANIFEST.yaml + 生成物（可重建，但保留历史便于审计）。

不备份：模型缓存（可重下）、临时文件、cookies/签名 URL（不应长期保存）。

## 3. 备份命令

```bash
make backup
# 等价：
BACKUP_DIR=.backups scripts/backup_db.sh
```

输出：

```text
.backups/langlab-YYYYmmddTHHMMSSZ.dump
.backups/langlab-YYYYmmddTHHMMSSZ.dump.sha256
.backups/langlab-YYYYmmddTHHMMSSZ.manifest.txt
```

`.backups/` 已被 `.gitignore` 忽略；不得提交。

## 4. 恢复演练（不覆盖现库）

```bash
make restore-check
# 等价：
scripts/restore_db.sh --check
```

步骤：

1. 校验 dump sha256。
2. 创建临时库 `langlab_restore_check_<pid>`。
3. `pg_restore --no-owner --no-privileges`。
4. 在临时库执行 `db/verify.sql`，要求 `ALL CHECKS PASSED`。
5. 删除临时库（仅临时库；不触碰 `langlab`）。
6. 输出结果与耗时，记录到演练日志。

## 5. 真实恢复（谨慎）

仅在确认现库损坏/需要回滚时执行：

1. 停止 API 写入；通知相关方。
2. 对现库再做一次备份（即使损坏，保留证据）。
3. 创建新库/清空目标库（需明确授权）。
4. `pg_restore` 最新可用 dump。
5. 跑 `verify.sql` + `alembic current` + API 冒烟。
6. 切换连接/重启 API；观察错误率。
7. 记录事件、数据丢失窗口、根因与改进。

> 禁止直接 `dropdb langlab` 后盲目恢复；必须先保留现状并确认目标。

## 6. 保留与轮转

- 本地保留最近 7 份；超出按时间删除（只删 `.backups/` 内自家生成文件）。
- 生产：7 日热备、4 周周备、6 月月备；异地/加密；删除需审批与记录。
- 备份失败/校验失败视为事故；不得静默继续。

## 7. 演练记录模板

```text
日期/执行人：
dump 文件/大小/sha256：
恢复库名：
开始/结束时间：
verify.sql 结果：
alembic 版本：
发现问题：
后续动作：
```

## 8. 当前限制

- 未接入生产对象存储/WAL 归档；RPO 24h 仅本地。
- 未做异地/加密备份；生产前必须补。
- 未自动调度；当前手动 `make backup`；生产用 cron/平台任务并告警。
