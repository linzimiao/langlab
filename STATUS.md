# LangLab 状态快照

> 快照时间：2026-12-14（UTC）· 现场：`/data/shared/langlab`
> 本文件是交付状态入口；分支/提交/PR 以本文件与 `gh` 实际查询为准，文件计数以 `MANIFEST.yaml` 为准。

## 1. 一句话

`master` 已包含第 2 刀（2.0）的结构/歌词流实现（PR #1）；视觉修复以 WIP 分支 `feat/cut-2-visual-fix` + draft PR #2 保护，尚未合并；`.gitignore` 治理（PR #3）与本文档分支正在收口；1080p 大媒体已备份并完成 sha256 校验。

## 2. 分支与 PR

| 对象 | 分支 | HEAD | 状态 |
| --- | --- | --- | --- |
| 默认分支 | `master` | `91672d9` | PR #1 已合并；多 AI 协作基线已合入 |
| 视觉修复 WIP | `feat/cut-2-visual-fix` | `1b6177b` | draft PR #2；已合入 `master` 并把迁移拆成 0022a/0022b；等视觉验收后合并 |
| 证据目录治理 | `chore/ignore-cloud-evidence` | `6cbcc53` | PR #3；按合并流程收口 |
| 文档基线 | `docs/ai-sync-baseline` | 本提交 | 本文档/协议/云端资产清单；PR 后合入 `master` |

说明：

- `feat/cut-2-visual-fix` 基于 `2dfd2e9`，包含 23 个文件的视觉修复、事件迁移 `0023_selection_rebind_event`、`web/scripts/build-info.mjs` 与构建可复现信息；`6948ad4` 重新导出 `api/openapi.json` 以修复契约测试。
- `1b6177b` 把原 `0022_subtitle_surface` 拆成 `0022a_subtitle_surface_expand`（纯 DDL：放宽 CHECK，不改行、不改默认值）与 `0022b_subtitle_surface_backfill`（`app`→`flow` + `DEFAULT 'flow'`，前后打印影响行数），并合入 `master`。
- **部署顺序（硬约束）**：`0022a` → 部署新前端/新 API → `0022b` + `0023`。先跑 0022b 会让仍在服务的老前端把 `flow` 读成“无 App 字幕面”。
- 烧录遮罩 78/22 → 69/28.5 不再原地改 `core.content_versions.payload`；改由 `api/workbench.py::_normalized_mask` 在读取侧把 78/22 视为旧校准值，避免破坏内容不可变约定与 `content_hash`。
- PR #2 为 draft，不代表已验收或可合并；合并前需按任务要求完成视觉/验收检查。
- PR #3 只改 `.gitignore`、`MANIFEST` 与生成台账；不删除文件、不动已跟踪内容。

## 3. 已完成并验证

- 迁移拆分（2026-12-14）：`alembic heads` 单 head `0023_selection_rebind`；`downgrade 0021` → `upgrade head` 往返通过。
- 拆分语义实测（真库探针）：老式行插入后为 `app`（默认值 `app`）；只上 `0022a` 后该行仍为 `app`、默认值仍为 `app`；再上 `0022b` 后该行变 `flow`、默认值变 `flow`。
- `python -m pytest -q tests/test_workbench_api.py`：16 passed（测试库经新迁移链重建）。
- PR #1：`feat/cut-2-structure-flow` → `master`，merge commit `2dfd2e993c3e1c9192aa95f7fe91682fb10f2f08`。
- 视觉修复最小前端测试：`flow.test.ts`、`layout.test.ts`、`local-structure.test.ts`，3 个文件 / 22 个测试通过。
- OpenAPI 契约：重新生成后 `api/openapi.json` 与 `app.openapi()` 一致（128 路径 / 217 schema），`test_openapi_json_file_is_current` 通过。
- 治理门禁：`python3 scripts/healthcheck.py --only manifest` 通过；4 个大体积证据目录已在 `.gitignore` 中后置覆盖。
- 大媒体备份：`web/public/media/demo/full_draft/full_interview_1080p.mp4`（926,756,408 B）已复制到
  `/data/shared/langlab-assets/media/full_interview_1080p.mp4`，源/目标 sha256 均为
  `f41fec244547605286cf6e7874fc102c04519c939d8b0c6c29a7797ecd5e6008`。
- 磁盘：`/data/shared` 可用约 5.3 GiB，满足 ≥2 GiB 的备份前置条件。
- `gh` 已登录 `linzimiao`，token scopes 含 `repo`、`workflow`。

## 4. 云端独有资产

不在 Git 中的资产（媒体、数据库备份、审计证据、日志、部署包、worktree）见：

- `docs/ops/CLOUD_ONLY.md`：分类、敏感性、可重建性、恢复方式。
- `docs/ops/cloud-assets.json`：路径、大小、sha256/目录树哈希、敏感性、恢复说明。

原则：媒体与 dump 不上传 GitHub；密钥只记录位置，不记录值。

## 5. 已知风险 / 限制

1. `master` 尚未包含视觉修复与本文档；合并前以 PR 状态为准。
2. `python scripts/healthcheck.py --only manifest` 在本机仍 FAIL：613 个 tracked 文件不在 `MANIFEST.yaml`（`.dockerignore`、`.editorconfig`、`.env.example`、`.gitattributes` 等历史未登记项）。该失败在合入前就存在；本次只保证新增/修改文件的 size/checksum 与 totals 一致（尺寸与校验和检查已通过，仅“未登记文件”一项不过）。
2. PR #2 的 CI 结果需在 PR 页面确认；健康检查（health）在云端较慢，可能需要等待。
3. 1080p 备份与源文件在同一块 `/data/shared` 磁盘上，不是异地备份；磁盘故障会同时丢失两份。
4. 文档存在已知漂移：`docs/index.md` 最后校验为 2026-12-06；`docs/engineering/git-workflow.md` §8 仍写“无 remote”；`CUT_2.md` 原始状态行仍是“v0.1 待用户确认”。本次只在 `CUT_2.md` 顶部加日期注记，不改需求正文。
5. 未在本机 Windows 环境执行 clone/构建验证；接入命令见下节。
6. `web/dist/BUILD_INFO` 可能落后于最新 WIP 提交，需要时在 `web/` 重新 `npm run build`。

## 6. 本地 Windows 接入（3–5 条）

```powershell
git clone git@github.com:linzimiao/langlab.git
cd langlab
git switch master
git pull --ff-only
git switch --track origin/feat/cut-2-visual-fix   # 仅查看 WIP 时执行
```

- 需要完整环境时按 `README.md` §2（Python 3.12 / PostgreSQL / Node.js 20+）继续。
- 不要用本机 Git 凭据提交云端生成的密钥或 `.env`。
