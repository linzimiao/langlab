# 测试策略

> 状态：baseline v0.1 · 最后校验：2026-12-06 · 负责人角色：工程负责人
> 关联：ADR 0007、`tests/`、`db/verify.sql`、`scripts/healthcheck.py`

## 1. 目标

- 防止数据基线（66 cues / 701 occurrences / 275 words / 2 speakers / 13 pauses）回归。
- 防止 API 契约、错误处理、安全中间件回归。
- 防止迁移、约束、触发器、FTS 在 schema 变更后失效。
- 让本地与 CI 使用同一套命令，减少环境差异。

## 2. 分层

| 层 | 范围 | 工具 | 何时跑 |
| --- | --- | --- | --- |
| 静态 | 语法/风格/未使用导入 | ruff | 每次提交/CI |
| 数据 | 表数、约束、触发器、计数、FTS | pytest + PostgreSQL + verify.sql | 每次 PR/CI |
| API | 状态码、字段、分页、错误、安全头/限流 | pytest + uvicorn/TestClient | 每次 PR/CI |
| 治理 | 文档、MANIFEST、findings、链接 | healthcheck | 每次 PR/CI |
| 健康 | 聚合以上 + 迁移/依赖/密钥/Git | `make health` | 合并前/发布前 |
| E2E | 原型/看板交互、无外部请求 | Playwright | 手动/发布前（P2 入 CI） |

## 3. 测试数据库

- 默认：`TEST_DATABASE_URL=postgresql:///langlab_test`；未设置时回退 `postgresql:///langlab`（只读断言）。
- 写入测试必须使用事务回滚或专用测试库；不得修改真实 Segment 01 基线。
- CI：PostgreSQL 16 + pgvector service；`alembic upgrade head` → `seed_seg01.py` → pytest。
- 本地：`make db-create`/`make migrate`/`make seed` 可重建；`make test` 不自动删库。

## 4. 必测清单

### 4.1 数据

- 9 个 schema、107 张基表（`public` 36 含 `alembic_version`；`core` 10、`listening` 4、`speaking` 6、`reading` 12、`writing` 9、`guidance` 7、`language` 7、`research` 16）、12 个视图（`public` 2、`core` 7、`research` 3）、扩展版本。
- 迁移门禁：`alembic current` 必须等于 `alembic heads`，落后或分叉即失败（`scripts/healthcheck.py check_database`）。
- 66 utterances、701 word_occurrences、275 words、2 speakers、13 pauses。
- 2A 版本化：`subtitle_versions.content_hash` 与内容一致；`core.alignment_versions` 有 baseline；同内容 seed 不新增版本；改字幕/对齐后新版本生成且旧 unit/事件仍可解析；版本化 unit 的 UPDATE/DELETE 被触发器拒绝；`(version, level, ordinal)` 唯一。
- 2A 内容注册表：9 张表非空 `content_item_id` 的 `content_item_uuid` 与注册表 `source_id` 一致；旧进程只写 text 列可插入；UUID/text 不匹配被触发器拒绝；回填脚本默认 dry-run、`--apply` 幂等。
- 2B 研究信封：新 listening 事件（`envelope_version=1`）100% 有 `core.activity_events` 副本且 `event_type/research_id/content_item_id/content_version_id/annotation_id/client_ts/content_item_uuid` 一致；历史 2782 条保持 `NULL` 不回填；信封失败只回滚 SAVEPOINT、主事件保留；`scripts/reconcile_activity_events.py` 差异 0 才退出 0。
- 2B 词元/词形：275 words 全部挂 `lemma_id`/`word_form_id`，701 occurrence 全部挂 `word_form_id`；重复 seed 不新增 word/lemma/form；第二份素材同一单词复用同一 word/lemma/form 且不撞唯一约束；不建音素/字素/GPC 表。
- `point_ledger` UPDATE/DELETE 被触发器拒绝。
- 唯一约束/CHECK 生效（重复字幕版本、非法分数等）。
- FTS 搜索 `commitment` 命中 ≥4；trigram 不报错。

### 4.2 API

- `/health` 200 + `tables=107`/`views=12`/`schemas=9` + 实际迁移号；DB 故障 503 不含异常字符串。
- 列表/详情/搜索/统计 200；未知 UUID 404；非法 UUID 422；空 q 422。
- 归属隔离：writing/guidance 按 UUID 读写在跨用户、跨匿名、匿名读登录会话时 404；`tests/test_ownership.py` 覆盖 cookie/header/query 三种匿名凭证。
- 密钥门禁：`LANG_LAB_ENV != local` 且 `RESEARCH_PII_KEY` 缺失/为空时启动失败；`tests/test_settings.py` 覆盖。
- 分页 limit/offset 边界；limit 上限。
- demo 写接口 201/422；重复数据 409/幂等（按约定）。
- 安全头存在；超大 body 413；高频请求 429（测试用低阈值）。
- 响应不含 `password`/`token`/连接串/堆栈。

### 4.3 治理

- 必需文档存在且非空。
- MANIFEST 条目唯一、平台文件存在、大小/checksum 一致。
- findings 计数 P0/P1/P2 = 10/16/10；P0/P1 无 planned。
- 本地 Markdown 链接可解析。

## 5. 运行

```bash
make test                 # pytest
make test-api             # 仅 API
make test-db              # 仅数据/约束
make verify               # verify.sql + 迁移状态
make health               # Gate + 证据聚合（变异/性能/故障/恢复）
```

pytest 标记建议：`@pytest.mark.api`、`@pytest.mark.db`、`@pytest.mark.slow`；默认全跑，CI 可分组。

## 6. 覆盖率与质量门禁

- 当前未启用 coverage（P2-08）；目标先 70%，重点覆盖 API/错误路径/约束。
- 新增代码必须带测试；修复 bug 先加复现用例。
- 不追求数字：关键路径未覆盖时，覆盖率再高也不算通过。
- Flaky 测试：标记原因、限时修复；禁止无限重试掩盖。

## 7. 不测试/限制

- 不测试第三方平台可用性/网络；素材获取用手工/离线验证。
- 不做压力/渗透测试（上线前单独安排）。
- Playwright 只验证当前快照，不作为像素级回归。
- 生产备份恢复需单独演练，不由 pytest 替代。

## 8. 失败处理

1. 先看 healthcheck 哪个 check 失败，再看 pytest 具体用例。
2. 环境问题（DB 未启动/扩展缺失）与代码问题分开记录。
3. 不允许通过跳过测试/降低断言来“修复”；确需 skip 时写明原因与跟踪项。
4. 修复后重跑 `make health`，快照写入 `docs/health/`。
