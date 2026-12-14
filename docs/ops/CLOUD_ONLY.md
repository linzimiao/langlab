# 云端独有资产（不进 Git）

> 版本：v1.0 · 2026-12-14 · 现场：`/data/shared`
> 原则：媒体、数据库 dump、日志、部署包、审计证据与 worktree 不进入 Git；密钥只记录位置，不记录值。
> 机器可读清单：`docs/ops/cloud-assets.json`（含 sha256 / 目录树哈希）。

## 1. 为什么不在 Git

- GitHub 仓库不适合放 1 GB 级媒体、数据库 dump、Playwright 截图与运行日志。
- 日志可能含魔法链接 Token、代理 URL、邮箱等敏感信息；dump 可能含账号/学习记录。
- 这些资产的“事实源”是云端磁盘；Git 只保留代码、文档、契约与小型种子数据。

## 2. 资产清单

| 资产 | 路径 | 文件数 | 实际字节 | 敏感性 | 可重建性 | 恢复方式 |
| --- | --- | ---: | ---: | --- | --- | --- |
| 演示媒体 | `langlab/web/public/media/demo/` | 10 | 1,006,662,449 | 版权（Bilibili 源） | 部分可重建 | 1080p 有备份；其余从原始素材/种子重建 |
| 数据库备份 | `langlab/.backups/` | 28 | 43,844,666 | 高（可能含账号/学习记录） | 否（时间点快照） | `scripts/restore_db.sh` / `pg_restore` |
| Cut 2 审计证据 | `langlab/artifacts/cut-2-2026-12-12/` | 318 | 109,203,352 | 中（UI 截图） | 部分可重建 | 保留现场；必要时重跑审计/截图 |
| 预览切片证据 | `langlab/artifacts/preview-slice/` | 30 | 8,370,575 | 中（UI 截图） | 部分可重建 | 保留现场；重跑预览脚本 |
| 官方 v2 证据 | `langlab/artifacts/official-v2-2026-12-12/` | 7 | 1,708,232 | 中（UI 截图） | 部分可重建 | 保留现场；重跑验收脚本 |
| 学习切片证据 | `langlab/artifacts/learn-slice/` | 5 | 1,043,407 | 中（UI 截图） | 部分可重建 | 保留现场；重跑验收脚本 |
| 运行日志 | `langlab/logs/` | 146 | 6,812,614 | 高（可能含 Token/邮箱/代理 URL） | 否（运行记录） | 仅排障使用；按需轮转，不提交 |
| 部署包 | `/data/shared/langlab-deploy-2026-12-11/` | 96 | 43,928,017 | 高（含 DB dump 与媒体） | 部分可重建 | 保留；dump 用 `pg_restore`，web 重新构建 |
| 大媒体备份 | `/data/shared/langlab-assets/media/full_interview_1080p.mp4` | 1 | 926,756,408 | 版权 | 否（单点母本） | 已校验 sha256；建议后续异地备份 |
| Worktree | `/data/shared/langlab-worktrees/interaction-player-seek` | — | 152,576,709 | 低（代码） | 是 | `git worktree add` 重建；HEAD `295a817` |
| Worktree | `/data/shared/langlab-worktrees/listening-pronunciation-guidance` | — | 73,980,848 | 低（代码） | 是 | 同上；HEAD `c26f843` |
| Worktree | `/data/shared/langlab-worktrees/listening-ux-sync` | — | 71,464,366 | 低（代码） | 是 | 同上；HEAD `1263393` |
| 构建 worktree | `/tmp/build-head` | — | 44,949,260 | 低（代码） | 是 | 同上；HEAD `13aeb72`（detached） |

> “实际字节”为文件内容大小之和，不含目录项开销；目录树哈希算法见 `docs/ops/cloud-assets.json` 的 `hash_algorithm`。
> `artifacts/cut-2-2026-12-12/`、`preview-slice/`、`official-v2-2026-12-12/`、`learn-slice/` 已加入 `.gitignore`；只忽略，不删除。

## 3. 敏感位置（只写位置，不写值）

| 位置 | 风险 | 处理 |
| --- | --- | --- |
| `langlab/logs/magic_links.log` | 魔法链接 Token | 不读取、不提交、不粘贴；按需轮转/删除 |
| `langlab/logs/main-proxy-cloudflared*.url` / `*.log` | 临时公网隧道 URL | 不提交、不分享；隧道关闭后失效 |
| `langlab/.backups/*.dump` | 本地数据库内容 | 不提交；恢复时使用 `restore_db.sh` |
| `/data/shared/langlab-deploy-2026-12-11/langlab.dump` | 部署时数据库快照 | 不提交；按部署手册处理 |
| 运行时 `.env`（如有） | 数据库/服务凭据 | 只在云端存在，不入库；`AGENTS.md` 禁止提交 |

## 4. 恢复演练

- 数据库：`python3 scripts/backup_restore_check.py` 或 `scripts/restore_db.sh --check`（以脚本当前参数为准）。
- 媒体：从 `langlab-assets/media/` 复制回 `web/public/media/demo/full_draft/`，再用 `sha256sum` 对照 `cloud-assets.json`。
- Worktree：先确认没有未提交改动，再 `git worktree add <path> <branch>`；不要直接删除目录。
- 审计证据：优先保留原目录；确需重建时重跑对应 Playwright/验收脚本，并记录新证据日期。

## 5. 已知限制

1. 1080p 备份与源文件在同一块 `/data/shared` 磁盘，不是异地备份。
2. `.backups/` 是时间点快照，不保证覆盖最新数据；恢复前先确认目标时间点。
3. 日志与 dump 的保留周期未自动清理，需人工按 `docs/file-lifecycle.md` 管理。
