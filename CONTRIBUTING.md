# 贡献指南

> 状态：baseline v0.1 · 最后校验：2026-12-06 · 负责人角色：项目负责人
> 当前为本地仓库、无 remote；不要在未授权情况下 push/公开发布。

## 1. 先做什么

- 读 `README.md`、`docs/index.md`、`docs/process/onboarding.md`。
- 读 `docs/process/definition-of-done.md` 与 `docs/process/code-review-checklist.md`。
- 接受边界：不删除/移动原始媒体/字幕；不替用户选许可证/身份方案；不把未完成说成完成。

## 2. 环境

```bash
cd /data/shared/langlab
cp .env.example .env      # 可选
make setup
make db-create
make migrate
make seed
make verify
```

需要 Python 3.12、PostgreSQL 14+（CI 用 16 + pgvector）。没有 Docker 也可用本机数据库。

## 3. 工作流

1. 从 `main` 建分支：`feat/…`、`fix/…`、`docs/…`、`chore/…`。
2. 小步修改；不混入无关格式化/重构。
3. 更新测试/文档/MANIFEST（新文件必须登记）。
4. 跑：

```bash
make lint
make test
make verify
make health
```

5. 自审 diff：`git status --short`、`git diff --stat`；确认无密钥/媒体/缓存。
6. 提交信息遵循 `docs/engineering/git-workflow.md`。
7. 需要评审时按 PR 模板填写；当前无 remote，可本地 review/记录。

## 4. 代码要求

- 遵循 `docs/engineering/coding-standards.md`。
- SQL 参数化；用户域查询带 `user_id`；错误脱敏。
- 新接口同步 `api/openapi.json`、`docs/architecture/api-conventions.md`、测试。
- 新表/列走 Alembic；更新 data-model/ERD。
- 单文件 < 800 行；否则说明理由。
- 不新增“万能工具”；优先复用现有模块。

## 5. 数据/文件

- 原始字幕/媒体不覆盖、不移动；新增版本。
- 新文件加入 `MANIFEST.yaml`（路径/大小/md5/来源/许可/保留/可重建性）。
- 运行 `make build-ledger` 重建 `MANIFEST.md`/`file-ledger.html`。
- 不提交 `data/`、模型、备份、cookies、`*_url.txt`、playurl/view、`.env`。
- 敏感文件只标记/忽略，不擅自删除；清理由负责人按处置文档执行。

## 6. 安全

- 不在 issue/PR/日志贴 token、cookie、签名 URL、用户数据。
- 发现漏洞按 `SECURITY.md` 私密报告。
- 新依赖需说明用途/许可/漏洞；更新 requirements/pyproject。
- 不绕过 secret scan/pre-commit；不 `--no-verify`。

## 7. 文档

- 面向读者写：目的、前置、步骤、验证、限制。
- 标注状态/最后校验日期/负责人角色。
- 不复制长文；链接单一事实源。
- 修改行为/配置/接口时同步 README/runbook/CHANGELOG。

## 8. 评审与合并

- 按 `code-review-checklist.md` 自审/互审；blocking 必须解决。
- CI/`make health` 必须通过；失败需修复或记录环境限制，不得跳过。
- 合并后删除分支；回滚用 `git revert`，数据库回滚先备份。
- 不 push remote/不改写已发布历史，除非用户明确授权。

## 9. 不接受的贡献

- 删除/覆盖原始证据、媒体、字幕。
- 引入密钥/签名 URL/敏感数据。
- 关闭认证/限流/校验来“让测试过”。
- 伪造数据/跳过测试/把 blocked 写成 fixed。
- 未经授权选择许可证/代替用户做法律或身份决策。
