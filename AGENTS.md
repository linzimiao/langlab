# AGENTS.md — LangLab 多 AI 工具协作基线

> 生效日期：2026-12-14 · 适用：所有在本仓库工作的 AI 工具与执行者（Claude Code、GitHub Copilot、Cursor、TRAE、Codex、通用 Helper 等）。
> 阅读顺序：本文件 → `STATUS.md`（当前状态）→ `docs/index.md`（文档地图）→ 任务相关契约。
> `CLAUDE.md` 与 `.github/copilot-instructions.md` 只转发到本文件；规则冲突时以本文件为准。

## 1. 仓库与运行环境

- 云端工作区：`/data/shared/langlab`；GitHub：`linzimiao/langlab`（`origin`）。
- 默认分支：`master`，必须保持可运行；任何改动走分支 + PR，不直接改 `master`。
- 云端独有资产（媒体、备份、审计证据、日志、部署包、worktree）不在 Git 中，清单见
  `docs/ops/CLOUD_ONLY.md` 与 `docs/ops/cloud-assets.json`。
- 本机/Windows 接入：见 `STATUS.md` 的“接入命令”；不要把云端绝对路径写进产品代码。

## 2. 唯一事实源

| 主题 | 事实源 | 不要 |
| --- | --- | --- |
| 文件清单、大小、校验和 | `MANIFEST.yaml`（生成物 `MANIFEST.md`、`file-ledger.html`） | 在文档里硬编码会漂移的计数 |
| API 契约 | `api/openapi.json`（来源 `app.openapi()`） | 手改契约；改路由/模型后必须重新导出 |
| 数据库结构 | `db/schema.sql` + `migrations/versions/`（单一 head） | 手改已应用迁移 |
| 2.0 需求契约 | `docs/product/workbench/CUT_2.md` | 用实现现状覆盖需求正文 |
| 当前交付状态 | `STATUS.md` | 用聊天记录当作状态来源 |
| 协作与同步规则 | 本文件 + `docs/collaboration/SYNC_PROTOCOL.md` | 各工具自定流程 |

## 3. 开工前检查（每个任务必做）

```bash
git fetch --all --prune
git status --short --branch
git log --oneline --decorate -5
git worktree list
python3 scripts/repo_sync_status.py   # 可选：分支/HEAD/dirty/ahead-behind 只读汇总
```

- 先确认现场：如果已有他人/其他工具的提交、未提交改动、worktree 或 PR，基于实际状态继续，不覆盖、不重做。
- 修改前先读 `docs/engineering/git-workflow.md` 与 `docs/engineering/merge-process.md`。
- 任务要求的文件不存在、挂载未就绪或权限不足时，如实报告，不用别的文件冒充输入。

## 4. 硬规则（不可协商）

1. **不丢改动**：禁止 `git reset --hard`、`git checkout -- <path>`、`git clean -fd`、强制推送、重写已合并提交。
2. **不直接改 `master`**：一个任务一个分支；命名 `feat/`、`fix/`、`docs/`、`chore/`、`security/`。
3. **不提交敏感与大文件**：密钥、`.env`、Token、Cookie、签名 URL、日志、数据库 dump、模型缓存、媒体大文件、`node_modules`、`dist` 构建缓存一律不入库。
4. **不越权**：不部署、不重启服务、不改数据库、不改产品逻辑，除非任务明确授权；不修改与本任务无关的文件。
5. **不绕过门禁**：不用 `--no-verify`，不跳过测试、不删断言、不降低阈值；CI 必须绿或明确记录环境限制。
6. **不猜路径**：TRAE 等工具的规则目录未经确认不要猜；需要时先问。
7. **不覆盖他人现场**：多个 worktree/执行者共享同一仓库时，只提交自己范围内的文件；提交前核对 `git diff --cached`。

## 5. 提交与 PR

- 格式：`<type>(<scope>): <subject>`，正文写 why / impact / rollback；一个提交只做一件事。
- 提交前至少运行与本改动相关的最小测试；涉及契约、台账、文档时额外运行：
  ```bash
  python3 scripts/healthcheck.py --only manifest
  ```
- 新增/修改/删除任何 tracked 文件后，更新 `MANIFEST.yaml` 并重建台账：
  ```bash
  python3 scripts/build_ledger.py
  ```
- PR 描述按 `.github/pull_request_template.md`：改动、范围、验证、DoD、风险/回滚。
- 合并按 `docs/engineering/merge-process.md`：CI 绿、保留历史、不 squash（单提交且证据单独提交除外）。
- WIP 保护用 draft PR；draft 不等于可合并，未明确要求不要合并。

## 6. 文档与状态维护

- 交付完成时更新 `STATUS.md`（分支、HEAD、PR、验证、风险、下一步）。
- 新增长期文档放进 `docs/` 对应目录；跨工具入口只维护本文件与 `STATUS.md`，其余入口做转发。
- 文档中的数字若来自 `MANIFEST.yaml`，只写“以 MANIFEST 为准”，不复制计数。

## 7. 交接格式（向协调者/下一个工具）

```text
分支 / HEAD：
改动文件：
验证命令与结果：
PR：
未完成 / 阻塞：
风险：
下一步：
```

- 只报告影响判断的证据与限制；不贴大段日志、不输出密钥明文。
- 结果未知的写操作不重复执行；先核对状态，再决定。
