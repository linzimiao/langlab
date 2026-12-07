# 发布流程

> 状态：baseline v0.1 · 最后校验：2026-12-06 · 负责人角色：工程负责人
> 当前无生产环境；本流程先用于本地/内部版本与未来 CI 发布。

## 1. 版本规则

- 语义化版本：`MAJOR.MINOR.PATCH`；当前 `0.11.0`。
- MAJOR：破坏性 API/数据迁移/不兼容配置。
- MINOR：向后兼容功能/新表/新接口。
- PATCH：修复/文档/无行为变更的治理。
- 版本以 `pyproject.toml`、`api/main.py:APP_VERSION`、`web/package.json`、`CHANGELOG.md` 一致为准。

## 2. 发布前检查

```bash
make lint
make test
make verify
make health
git status --short
```

- 发布前完整门禁以 `docs/engineering/merge-process.md` 为准；优先执行 `scripts/pre_merge_check.sh`。
- `git status` 只允许健康快照/看板等生成物差异，且需提交或说明。
- CI 绿；Alembic `current == head`；空库 `upgrade head` + seed 验证通过。
- 依赖扫描无未登记高危；secret scan 0 命中。
- 文档：README/CHANGELOG/ROADMAP/API/迁移说明更新。
- 备份：生产发布前必须完成可恢复备份（本地发布可选）。

## 3. 变更分类与审批

| 类型 | 示例 | 额外要求 |
| --- | --- | --- |
| 常规 | 文档、测试、只读接口 | 自审 + CI |
| Schema | 新表/列/索引 | 迁移 + 回滚 + 数据影响 + 评审 |
| API 破坏性 | 删字段/改路径 | 新版本 + 弃用期 + 客户端通知 |
| 安全边界 | 认证/RLS/CORS | 威胁模型更新 + 安全评审 |
| 数据修复 | 批量更新/删除 | 备份 + dry-run + 审批 + 审计 |
| 依赖大版本 | PG/FastAPI 升级 | 兼容性测试 + 回滚方案 |

## 4. 发布步骤

1. 冻结范围：确认本次包含的 PR/整改项，更新 CHANGELOG 的 `Unreleased`。
2. 更新版本号（pyproject/APP_VERSION）。
3. 生成发布提交：`chore(release): vX.Y.Z`。
4. 打 annotated tag：`git tag -a vX.Y.Z -m "..."`。
5. 构建/部署（生产待定）：执行迁移 → 启动 → `/health` → 冒烟。
6. 记录：发布时间、commit、迁移版本、验证结果、已知问题。
7. 观察：错误率/延迟/429/DB 连接；异常按事件响应处理。

## 5. 回滚

- 应用：`git revert` 或部署上一镜像/commit；保留当前日志。
- 数据库：优先向前修复；必须 downgrade 时先备份，按迁移的回滚步骤执行。
- 数据：使用备份恢复或补偿脚本；禁止直接删表“重来”。
- 回滚后：更新 CHANGELOG，记录根因与后续动作。

## 6. 发布记录模板

```text
版本：
commit/tag：
日期：
范围：
迁移：0001 → …（up/down 是否验证）
验证：lint/test/verify/health；API 冒烟；关键计数
已知问题/blocked：
回滚步骤：
```

## 7. 当前限制

- 无生产部署/制品库/签名；发布仅本地 tag + 记录。
- 无蓝绿/灰度；生产上线前需补。
- 未做性能/安全渗透发布门禁；上线前单独执行。
