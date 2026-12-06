# Git 工作流

> 状态：baseline v0.1 · 最后校验：2026-12-06 · 负责人角色：工程负责人
> 当前仓库：本地 Git，无 remote；初始提交使用中性身份 `LangLab Project <dev@local>`，不冒充用户。

## 1. 分支模型

- 默认分支：`master`，始终保持可运行（lint/test/health 通过）。
- 功能分支：`feat/<short-topic>`；修复：`fix/<short-topic>`；文档：`docs/<short-topic>`；治理：`chore/<short-topic>`。
- 分支短生命周期（建议 ≤ 3 天）；长期分支需在 PR 说明原因。
- 不使用 `master` 直接开发；紧急修复也走分支 + 快速评审。
- 合并门禁、证据与独立复核以 `docs/engineering/merge-process.md` 为准。

## 2. 提交信息

格式：

```text
<type>(<scope>): <subject>

<body: why / impact / migration / rollback>
```

类型：`feat`、`fix`、`docs`、`test`、`refactor`、`chore`、`security`、`perf`。
示例：

```text
feat(api): add request id and security headers

Why: baseline hardening before any external exposure.
Impact: all responses gain X-Request-ID; no schema change.
Rollback: revert this commit; no data migration.
```

规则：

- 一行主题 ≤ 72 字符；正文说明“为什么”和影响面。
- 一个提交只做一件事；不混入格式化/无关重排。
- 不提交密钥、媒体、模型、缓存、`.env`、签名 URL、临时文件。
- 不伪造作者身份；初始提交使用中性身份，后续可配置真实身份但不冒充他人。

## 3. 提交前

```bash
make lint
make test
make health
git status --short
git diff --stat
```

- 确认 diff 只含本任务文件；检查是否误带敏感文件。
- 涉及 schema：确认 Alembic migration 与回滚说明。
- 涉及数据/文件：更新 MANIFEST 并重建台账。
- 涉及文档：链接可解析、计数不漂移。

## 4. PR 要求

- 标题与提交同格式；描述包含：背景、改动、验证、影响面、回滚。
- 关联 issue/整改 ID（如 P0-06）；未关联需说明原因。
- 至少一名评审者（当前同一人也需自审清单；团队建立后不得自批）。
- CI 必须绿；失败需修复或写明环境限制，不得跳过。
- 不 push 到 remote，除非用户明确授权；当前无 remote。

## 5. 评审

- 看行为/边界/安全/数据影响，不只看风格。
- 重点：SQL 参数化、租户条件、错误脱敏、迁移可逆、测试覆盖、文档同步。
- 评论区分 blocking/non-blocking；blocking 必须解决。
- 评审通过后由作者合并（当前本地 squash/merge 均可，保持历史可读）。

## 6. 合并与回滚

- 合并前 rebase/merge `main`，解决冲突；不强制推送共享分支。
- 合并后删除功能分支；保留提交历史，不 rewrite 已合并提交。
- 回滚优先 `git revert`（保留历史）；数据库回滚用 migration downgrade/备份恢复，需演练。
- 回滚后更新 CHANGELOG 与事件记录。

## 7. 发布标签

- 版本发布打 annotated tag：`v0.7.0`；标签说明链接 CHANGELOG 与 `docs/releases/`。
- 标签只在 `master` 且 health 通过后创建；不移动已发布标签。

## 8. 当前限制

- 无 remote/PR 平台；本地流程先固化，接入 GitHub 后沿用同一规则。
- 无签名提交/分支保护；团队建立后启用。
- 不执行 `push --force`、`reset --hard` 等破坏性操作，除非用户明确授权并已备份。
