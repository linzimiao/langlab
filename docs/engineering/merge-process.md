# 合并流程与门禁 v0.1

> 状态：active · 生效日期：2026-12-06 · 负责人角色：工程负责人
> 适用：`/data/shared/langlab` 的所有变更。当前默认分支为 `master`，无 remote；本流程先在本机试点，接入远端后沿用同一规则。

## 1. 目标

把“改完了”变成“可验证、可复核、可回滚、可追溯”：

1. 任何变更都从分支进入，不直接改 `master`。
2. 合并前必须通过固定门禁，并留下机器可读/可核对的证据。
3. 单人项目也要有第二执行者复核；没有第二执行者时，明确记录“仅自审”，不得冒充独立评审。
4. 合并、发布、回滚都有明确命令与记录。

## 2. 分支与提交

### 2.1 分支命名

| 类型 | 命名 | 示例 |
| --- | --- | --- |
| 功能 | `feat/<topic>` | `feat/listening-loop` |
| 修复 | `fix/<topic>` | `fix/mutation-gate` |
| 文档 | `docs/<topic>` | `docs/merge-process` |
| 治理/构建 | `chore/<topic>` | `chore/governance-hardening` |
| 安全 | `security/<topic>` | `security/rate-limit` |

- 从 `master` 创建；分支生命周期建议 ≤ 3 天。
- 合并前把 `master` 最新提交合入分支，解决冲突后再跑门禁。
- 不直接提交 `master`；不 `push --force`、不 rewrite 已合并提交。

### 2.2 提交粒度

- 一个提交只做一件可描述的事；代码、测试、文档、MANIFEST 同属一个逻辑变更时可放在同一提交。
- 格式：`<type>(<scope>): <subject>`；正文写 why / impact / migration / rollback。
- 不混入无关格式化、临时文件、密钥、媒体或缓存。
- 每个提交都应能独立解释；禁止“wip”“fix”“update”这类无信息主题。

## 3. 门禁清单

在分支上、工作树干净、依赖已安装的前提下执行：

| # | 命令 | 验证内容 | 阻塞 |
| --- | --- | --- | --- |
| 1 | `make verify` | 数据库计数、约束、FTS、Alembic current=head | 是 |
| 2 | `make lint` | ruff 静态检查 | 是 |
| 3 | `make test` | 后端 pytest 全量 | 是 |
| 4 | `make web-test` | 前端 Vitest | 是 |
| 5 | `make mutation` | 变异测试；失败 run 不得复用旧 stats | 是 |
| 6 | `make health` | 16 项 Gate、Confidence、备份/性能/独立复核 | 是 |
| 7 | `make secrets` | 当前工作树密钥扫描 | 是 |
| 8 | `make web-build` | TypeScript + Vite 生产构建 | 是 |

补充规则：

- `make health` 内含 `make review`（同仓库脚本化复核）与 check-the-checker；仍需人工按 `docs/process/code-review-checklist.md` 自审。
- 任何一步失败即停止，不生成“通过”证据；修复后从第 1 步重跑。
- 不允许用 `--no-verify`、跳过测试、删除断言或降低阈值来通过门禁。
- Schema/认证/权限/备份相关变更必须额外写迁移与回滚说明。

## 4. 一键预合并检查

```bash
scripts/pre_merge_check.sh --reviewer "复核人/执行者"
```

脚本行为：

1. 拒绝在 `master`/`main` 上运行；要求工作树干净（先提交）。
2. 依次执行上表 8 个门禁，完整日志写入 `logs/pre-merge/<UTC时间>-<branch>/`（`logs/` 被 gitignore，不提交）。
3. 任一步失败：打印失败步骤与日志末尾，退出 1，不写证据。
4. 全部通过：写 `docs/audit/merges/<UTC日期>-<branch>.md`，退出 0。
   - 分支名中的 `/` 替换为 `-`，例如 `chore-governance-hardening`。
   - 证据含：分支、提交、基线、门禁表、测试/覆盖率/变异分数、健康 Gate/Confidence、工作树状态、复核人。
5. 证据生成后，把证据和 `docs/health/` 生成物登记/更新到 `MANIFEST.yaml`，提交后再合并。

## 5. 证据文件

路径：`docs/audit/merges/<date>-<branch>.md`。必须包含：

- 分支、HEAD commit、与 `master` 的 merge-base、执行时间。
- 8 个门禁的命令、退出码、关键输出摘要。
- 测试通过数、覆盖率、变异分数、健康 Gate/Confidence。
- 工作树状态（允许只有 `docs/health/` 与证据文件本身变更）。
- 复核方式与复核人；若仅自审，明确写“self-review only”。
- 结论：`PASS — allowed to merge` 或失败原因。

证据文件是审计记录，不手工改写结果；失败记录不得删除或覆盖，应新建一次运行记录。

## 6. 独立复核

单人项目采用“复核清单 + 第二执行者”：

1. 作者按 `docs/process/code-review-checklist.md` 自审，逐项在证据中记录。
2. 第二执行者（另一位 Coding Helper、同事或外部评审）在**同一分支、同一提交**上独立运行 `scripts/pre_merge_check.sh`，并检查：
   - diff 是否只含目标范围；
   - 迁移/回滚/安全边界；
   - 证据数字与命令输出一致；
   - 是否有跳过门禁、临时放宽阈值。
3. 第二执行者在证据的 `Reviewer` 字段留名/标识；作者不能替第二执行者签字。
4. 没有第二执行者时：只能标 `self-review only`；认证、权限、备份、发布、schema 破坏性变更不得以自审代替独立复核。
5. 当前仓库的 `make review` 是同仓库脚本化复核（E2），不是外部审计（E3），不能作为独立评审的唯一证据。

## 7. 合并

```bash
git switch master
git merge --no-ff chore/governance-hardening
```

- 使用 merge commit，保留分支上的提交与证据；不 squash（除非变更只有一个提交且证据已单独提交）。
- 合并提交信息包含：范围、证据路径、门禁结论。
- 合并后删除已合并分支；不移动已发布 tag。
- 合并后立即在 `master` 上复核 `git log --graph --oneline -5` 与 `git status`。

## 8. Tag 与 Release

1. 合并后在 `master` 上确认 `make health` 仍通过。
2. 更新 `CHANGELOG.md`（版本、日期、范围、已知限制）与 `docs/releases/<version>.md`。
3. 打 annotated tag：

```bash
git tag -a v0.7.0 -m "LangLab v0.7.0: stages 3-7 + governance hardening"
```

4. tag 只打一次；不移动、不删除已发布 tag。无 remote 时 tag 仅本地保存，接入远端后单独 push tag。
5. 发布记录包含：tag、commit、迁移 head、门禁结果、已知问题、回滚步骤。

## 9. 回滚

- 应用：优先 `git revert -m 1 <merge_commit>`，保留历史；紧急本地诊断可 checkout 上一 tag，但不长期处于 detached HEAD。
- 数据：优先向前修复；必须恢复时先备份，使用 `pg_restore` 或 `alembic downgrade`，禁止直接删库重来。
- 完整步骤见 `docs/runbooks/rollback.md`。
- 回滚后补 CHANGELOG 与事件记录，并重新跑门禁。

## 10. 当前限制与后续

- 无 remote、无分支保护、无 PR 平台强制；当前靠本地脚本与证据约束。
- CI 已配置 `master`/`main` 触发与独立 `langlab_test`，但尚未在远端实际运行。
- 第二执行者依赖实际可用的人/执行者；没有时只能记录自审，不能声称独立。
- 接入远端后：开启分支保护（require PR + CI）、禁止 force push、保护 tag、启用 secret scanning。
