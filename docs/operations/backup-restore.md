# 备份与恢复

> 状态：local baseline · 最后校验：2026-12-09 · 负责人角色：工程负责人（兼运维）
> 目标：任何一次误删/迁移失败/磁盘故障后，能在可接受时间内恢复到已知良好状态。
> 覆盖：9 个 schema、113 张基表、12 个视图；本地单机，生产存储位置未定（0017 工作台切片新增 6 张 core 表，2026-12-09）。

## 1. 目标（本地基线）

| 指标 | 目标 | 说明 |
| --- | --- | --- |
| RPO | ≤ 24 小时 | 每日 03:15 全量（systemd timer，±15 分钟抖动）；生产需 WAL/更高频率 |
| RTO | ≤ 1 小时（本地） | 实测全量恢复 + 全表/视图校验 < 10 秒 |
| 保留 | 7 日 | 自动删除 7 天前的 dump 与 sha256；生产分级 |
| 校验 | 每次备份 sha256 + 恢复演练 | 未演练视为无备份 |

## 2. 备份内容

1. **PostgreSQL 全库**：`pg_dump --format=custom`，包含全部 9 个 schema（`public`、`core`、`listening`、`speaking`、`reading`、`writing`、`guidance`、`language`、`research`）的 schema + 数据 + 扩展依赖说明；不是只备 `public`。
2. **对象/媒体清单**：`media_assets` 导出（object_key/sha256/bytes），二进制按存储策略另行备份。
3. **配置**：`.env.example`、compose、迁移版本；不含真实密钥（密钥在 secret manager）。
4. **台账**：MANIFEST.yaml + 生成物（可重建，但保留历史便于审计）。

不备份：模型缓存（可重下）、临时文件、cookies/签名 URL（不应长期保存）。

## 3. 备份命令

```bash
make backup
# 等价：
scripts/backup_db.sh
```

输出：

```text
.backups/langlab-YYYYmmddTHHMMSSZ.dump
.backups/langlab-YYYYmmddTHHMMSSZ.dump.sha256
```

`.backups/` 已被 `.gitignore` 忽略；不得提交。

### 3.1 每日定时任务

仓库内单元文件：

- `deploy/systemd/langlab-backup.service`：执行 `scripts/backup_db.sh`，设置 `BACKUP_RETENTION_DAYS=7`。
- `deploy/systemd/langlab-backup.timer`：每日 03:15（本地时区）+ 最多 15 分钟随机抖动，`Persistent=true` 补跑错过的一次。

安装/检查：

```bash
systemctl link /data/shared/langlab/deploy/systemd/langlab-backup.service \
                 /data/shared/langlab/deploy/systemd/langlab-backup.timer
systemctl daemon-reload
systemctl enable --now langlab-backup.timer
systemctl list-timers langlab-backup.timer
systemctl start langlab-backup.service   # 手动触发一次
```

日志追加到 `logs/backup.log`（`logs/` 已被 `.gitignore` 忽略）。失败可通过 `systemctl status langlab-backup.service` 与日志定位；备份失败/校验失败视为事故，不得静默继续。

## 4. 恢复演练（不覆盖现库）

```bash
make restore-check      # 最新 dump -> 临时库 + verify.sql（9/113/12 断言）
make backup-verify      # 新 dump -> 临时库，逐表行数+md5、逐视图定义+行数比对
# 等价：
scripts/restore_db.sh --check
python3 scripts/backup_restore_check.py
```

步骤：

1. 校验 dump sha256。
2. 创建临时库 `langlab_restore_check_<pid>` / `langlab_health_restore_<pid>`。
3. `pg_restore --no-owner --no-privileges`。
4. 在临时库执行 `db/verify.sql`，要求 `ALL CHECKS PASSED`（9 schema/113 基表/12 视图 + 语料基线）。
5. `backup_restore_check.py` 额外比对全部 113 张表的行数与行内容 md5、12 个视图的定义与行数，并核对源/恢复库 `alembic_version` 一致。
6. 删除临时库（仅临时库；不触碰 `langlab`）。
7. 输出结果与耗时，写入 `docs/health/backup-restore.json`。

2026-12-07 实测：`status=pass`、`tables=107`、`views=12`、`schemas=9`、`rows_total=15857`、`rto=1.66s`、`verify_sql_passed=true`、源/恢复 head 均为 `0016_envelope_lexicon`（0017 前基线；0017 后基表 113，head 为 `0017_workbench_slice`）。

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

- `scripts/backup_db.sh` 默认保留 7 天：`BACKUP_RETENTION_DAYS=7`；每次成功备份后删除 `.backups/` 中超过 7 天的 `langlab-*.dump` 与 `.dump.sha256`。
- 定时任务见 §3.1；`Persistent=true` 保证关机/休眠错过后补跑。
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
- 已配置 systemd 每日定时任务与 7 天保留；日志未做 logrotate，生产需集中日志与告警。
- 恢复演练只恢复到临时库并校验；未在生产切换流程中演练。
