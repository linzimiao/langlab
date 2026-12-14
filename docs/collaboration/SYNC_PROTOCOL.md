# 多 AI 工具同步协议

> 版本：v1.0 · 2026-12-14 · 适用：多个 AI 工具/执行者共享 `/data/shared/langlab` 的场景。
> 目标：任何工具在任何时刻都能判断“别人改了什么、我能不能改、改完怎么交接”，避免互相覆盖。

## 1. 基本原则

1. **一个任务一个分支**：分支是隔离单元；不同工具默认不在同一分支上并行写。
2. **先同步后动手**：开工前 fetch + 看 status/log/worktree；收工前再次 fetch，确认没有落后。
3. **只提交自己的范围**：按路径 `git add`，不用 `git add -A`；提交前看 `git diff --cached --stat`。
4. **历史只追加**：不 force push、不 rebase 已推送提交、不重写已合并提交；落后时把 `origin/master` 合入自己的分支。
5. **现场优先**：发现未提交改动、worktree、draft PR、进行中的 CI 时，基于实际状态继续，不清理、不覆盖。

## 2. 开工握手（每个任务）

```bash
git fetch --all --prune
git status --short --branch
git log --oneline --decorate -5
git worktree list
python3 scripts/repo_sync_status.py
```

在交接记录中写明：

- 当前分支与 HEAD；
- 上游分支与 ahead/behind；
- 工作树是否干净（哪些文件属于本任务）；
- 是否存在同名/相关 PR。

任何一项与任务描述不一致，先向协调者报告，不自行“修复”现场。

## 3. 分支与文件所有权

| 场景 | 做法 |
| --- | --- |
| 单工具独立任务 | 从最新 `master` 建 `feat/`、`fix/`、`docs/`、`chore/` 分支 |
| 多工具同一目标 | 拆成互不重叠的文件集；各自分支 + 各自 PR |
| 必须共用分支 | 串行执行：一方提交并推送后，另一方 fetch/merge 再继续；禁止同时改同一文件 |
| 共享生成物（`MANIFEST.md`、`file-ledger.html`） | 只在提交前由当前执行者重建；另一执行者合并后重建，不手工合并生成内容 |
| 迁移编号 | 先查 `migrations/versions/` 与远端分支；冲突时停手报告，不抢号 |
| 文档 ID / 台账 ID | 追加前查当前最大值；跨分支预留时在交接中注明，避免重复 |

## 4. 提交前同步

1. `git fetch origin`。
2. 若分支落后 `origin/master`：`git merge origin/master`（解决冲突后再跑测试），不 rebase 已推送历史。
3. 重跑本任务最小测试；涉及契约/台账时跑 `python3 scripts/healthcheck.py --only manifest`。
4. 更新 `MANIFEST.yaml` 并 `python3 scripts/build_ledger.py`（如新增/修改 tracked 文件）。
5. `git status --short` 只应包含本任务文件与预期生成物；敏感/大文件必须为 ignored。

## 5. 提交、推送、PR

- 提交信息：`<type>(<scope>): <subject>`；正文 why / impact / rollback。
- 推送后设置 upstream：`git push -u origin <branch>`。
- WIP 用 draft PR；PR 描述包含验证命令与结果、风险、回滚。
- CI 未绿不合并；失败先修，不跳过门禁。
- 合并按 `docs/engineering/merge-process.md`：CI 绿、保留历史；合并后删除分支并同步 `master`。

## 6. 冲突处理

- 冲突时先停：`git status` 列出冲突文件，保留双方内容，不执行 `checkout --ours/--theirs` 整文件覆盖。
- 生成物冲突（`MANIFEST.md`、`file-ledger.html`）以 `MANIFEST.yaml` 为准，重新生成，不手工编辑。
- 迁移/契约冲突：以 `master` 已合并版本为基线，新增改动向后追加；编号冲突由协调者分配。
- 无法判断时向协调者报告冲突文件、双方提交与建议，不擅自“清理”。

## 7. 收工交接（必须可复现）

```text
分支 / HEAD：
上游 / ahead-behind：
改动文件：
验证命令与结果：
PR：
未完成 / 阻塞：
风险：
下一步：
```

- 写明未提交改动属于谁；不要把别人的改动一起提交。
- 结果未知的写操作（push、merge、迁移）不重复执行，先查远端/本地状态。
- 交接后保持现场：不删除 worktree、不关闭服务、不清理日志，除非任务明确要求。

## 8. 云端与本地

- 云端 `/data/shared/langlab` 是当前共享现场；本地 Windows 通过 GitHub 同步，不直接挂载云端磁盘。
- 云端独有资产见 `docs/ops/CLOUD_ONLY.md`；不要把媒体、dump、日志带入 Git。
- 多个 worktree 共享同一 `.git`：只在自己 worktree 内操作；不改别人的 worktree。

## 9. 失败与升级

| 情况 | 动作 |
| --- | --- |
| CI 失败 | 读失败日志，修当前分支；不重跑碰运气 |
| 推送被拒 | `git fetch` 后合并远端，再推送；不 force |
| 合并冲突 | 按 §6 处理；无法判断则报告 |
| 现场与任务描述不符 | 停手报告实际状态，等待协调者决定 |
| 需要额外权限/登录 | 报告阻塞，不绕过、不借用其他账号 |
