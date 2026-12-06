# 回滚 Runbook

> 状态：active · 生效日期：2026-12-06 · 负责人角色：工程负责人（兼运维）
> 适用：`/data/shared/langlab` 本机/内测环境；生产环境接入后需补充平台级步骤。
> 原则：**先止血、再定位、后修复**；优先 `git revert` 与向前修复，数据库恢复必须先备份并获确认。

## 1. 何时回滚

满足任一条件即评估回滚：

- 合并/发布后 `/health`、登录、听力/阅读/口语/写作核心路径持续 5xx 或空白页。
- 数据迁移导致计数、约束、索引或关键查询异常，且 15 分钟内无法向前修复。
- 安全边界回归（未认证可写、越权、密钥泄露）。
- 性能/错误率超过可接受范围，且回退版本可恢复。
- 备份/恢复演练失败，影响后续发布信心。

回滚决定由工程负责人提出；涉及数据删除、覆盖或对外服务时，必须由用户/项目负责人确认。保留现场日志与证据，不先清理。

## 2. 回滚前检查（5 分钟）

```bash
cd /data/shared/langlab
git status --short
git log --oneline -5
git tag --list 'v*' --sort=-v:refname | head
python3 -m alembic current
curl -s http://127.0.0.1:8000/health
```

确认：

- 当前 `master` 的 commit/tag、最后成功版本、merge commit。
- 最近一次数据库备份：`.backups/langlab-*.dump` 与 `.sha256`；没有就先 `make backup`（若数据库仍可连接）。
- 当前 Alembic revision 与目标版本；记录在事件记录中。
- 受影响范围：仅应用、仅数据、还是两者。

## 3. 应用回滚

### 3.1 首选：revert 合并提交（保留历史）

```bash
git switch master
git revert -m 1 <merge_commit>
```

- `<merge_commit>` 是本次发布的 merge commit；`-m 1` 表示保留 master 主线。
- 解决冲突后提交；不 `reset --hard`、不 `push --force`。
- 重新构建前端：

```bash
make web-build
```

### 3.2 紧急诊断：检出上一 tag

```bash
git switch --detach v0.6.0   # 示例；使用实际上一版本 tag
```

仅用于定位/对比，不长期在 detached HEAD 上开发；修复后回到 `master` 走正常分支流程。

### 3.3 重启本机服务

```bash
scripts/local_up.sh restart
scripts/local_up.sh status
```

若 API/Vite 由其他方式启动，按 `docs/operations/runbook.md` 停止并重启；不重启云电脑。

## 4. 数据库回滚

### 4.1 优先向前修复

能用新 migration 修复时，不回退数据库；先备份，再写修复 migration，跑 `make verify` 与 `make test`。

### 4.2 Alembic 单步回退

```bash
make backup
python3 -m alembic current
python3 -m alembic downgrade -1
python3 -m alembic current
make verify
```

- 只回退一个 revision；确认 downgrade 脚本可逆且不丢用户数据。
- 多步回退需逐个执行并记录；不要跳步。
- 若 downgrade 失败，停止并进入 4.3，不反复重试。

### 4.3 从备份恢复（破坏性，需确认）

```bash
make backup                         # 先保存当前现场（若可连接）
./scripts/restore_db.sh --check     # 先验证最新 dump 可恢复
pg_restore --dbname=langlab --clean --if-exists --no-owner --no-privileges .backups/<dump>
make verify
```

注意：

- `--clean --if-exists` 会删除并重建对象；执行前必须确认目标库、备份可用、用户已同意。
- 生产环境禁止直接对主库执行；使用临时库验证后再切换。
- 恢复后核对 `alembic_version`、核心表计数、登录与听力首屏。

## 5. 回滚后验证

```bash
make verify
make health
scripts/local_up.sh status
curl -s http://127.0.0.1:8000/health
```

至少验证：

- `/health` 返回 200，数据库连接正常。
- 登录（魔法链接）可用；未认证写接口仍返回 401。
- 听力页可播放/seek，阅读/口语/写作/引导/字幕页可打开。
- `docs/health/health-snapshot.json` Gate PASS；若失败，记录失败项与是否为已知问题。
- 备份恢复演练通过，RTO 记录在事件中。

## 6. 记录与复盘

在 `docs/operations/incident-response.md` 的事件模板中记录：

- 时间线（发现、决定、回滚、恢复）。
- 触发版本/tag、回滚到的版本、Alembic revision。
- 影响面（用户、数据、功能）。
- 根因、检测缺口、后续动作与负责人/期限。
- 证据：日志路径、备份文件名、health 快照、命令输出摘要。

24 小时内完成复盘；P0/P1 问题必须登记到 `docs/audit/findings.json` 或后续整改计划。

## 7. 演练

- 每月至少一次 `make backup` + `./scripts/restore_db.sh --check`；记录耗时与结果。
- 每次发布前确认最近备份时间与 RPO；无备份不得发布。
- 回滚演练优先在临时库/临时分支进行，不拿主库试错。

## 8. 当前限制

- 无 remote、无制品库/部署平台；应用回滚依赖本地 Git 与进程重启。
- 备份未自动调度、未异地存储；恢复脚本只支持 `--check`，实际恢复需人工执行并确认。
- 无蓝绿/灰度；生产接入后需补充平台级回滚与流量切换步骤。
