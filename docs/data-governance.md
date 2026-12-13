# 数据治理 v0.1

本文档定义 langlab 数据底座在 v0.1 的分类、生命周期、来源、质量、迁移、备份、保留、版权、AI 审核、权限与审计规则。目标是让数据“可解释、可追溯、可删除、可恢复”，而不是只把表建出来。

## 1. 范围与原则

适用对象：

- PostgreSQL `langlab` 数据库中的 9 个 schema、113 张基表（`public` 36 含 `alembic_version`，其余 8 个 schema 77 张）与 12 个视图；
- 对象存储中的音频、字幕、JSON、HTML、截图；
- 种子脚本、处理任务、导出数据、验收台内嵌 JSON；
- 与这些数据相关的日志、备份、临时文件。

原则：

1. **最小化**：只收集学习所需数据；v0.1 只有一个 demo 身份，没有真实用户 PII。
2. **可追溯**：内容能回到视频、发现查询、选择理由、处理任务和文件哈希。
3. **可重建**：派生数据尽量能由源数据 + 版本化脚本重建；不能重建的标注清楚。
4. **默认不公开**：未知许可的第三方内容不对外分发；AI 输出默认草稿。
5. **不可变优先**：积分账本、练习事件只追加；更正用反向分录/新事件。
6. **先证据后结论**：验收以 SQL/文件哈希/API 响应为准，不以文档口头声明为准。

## 2. 数据分类

| 类别 | 定义 | 当前例子 | 敏感度 | 存放 | 默认可见性 |
|---|---|---|---|---|---|
| PII/账号 | 可识别自然人的信息 | `demo@langlab.local`、显示名“演示学习者” | 中（当前为假数据） | PostgreSQL `users` | 仅管理员/本人 |
| 用户内容 | 学习者作答、笔记、录音 | v0.1 无；未来 `practice_events.response`、个人笔记 | 高 | PostgreSQL + 对象存储 | 本人/授权编辑 |
| 第三方元数据 | 视频标题、URL、频道、时长、许可 | B 站 BV 号、标题、上传者 | 低–中 | PostgreSQL | 公开目录可展示 |
| 第三方派生内容 | 字幕、词级时间轴、截图、片段音频 | 第 1 段 SRT/JSON/WAV/HTML | 中–高（版权） | 对象存储 + 元数据 | 内部；不公开分发 |
| AI 输出 | 模型生成的释义、例句、标签、向量 | v0.1 无真实 AI 输出；`language_notes` 为编辑草稿 | 中 | PostgreSQL | 审核前内部 |
| 遥测/日志 | 请求、任务、错误、审计 | uvicorn 日志、`processing_jobs` | 低–中 | 日志/PostgreSQL | 运维 |
| 密钥/凭据 | 数据库密码、对象存储密钥 | v0.1 无入库密钥；未来环境变量 | 极高 | 密钥管理/环境变量 | 不记录、不导出 |

分类规则：

- 同一张表可含多个类别，按列判定；例如 `practice_events.response` 属用户内容，`created_at` 属遥测。
- 新增字段先定分类，再决定保留期、访问角色、是否加密/脱敏。
- 任何密钥、token、签名 URL 不得进入数据库、日志、代码库、验收台或备份说明。

## 3. 生命周期

```text
发现 → 选择 → 获取 → 派生 → 入库 → 使用 → 归档 → 删除
```

| 阶段 | 动作 | 责任角色 | 证据 |
|---|---|---|---|
| 发现 | 记录 query/platform/URL/候选 | 内容编辑 | `discovery_queries/results` |
| 选择 | 填写 reason、确认许可/保留 | 内容编辑 + 审核 | `content_selections.reason/status` |
| 获取 | 下载/转码/切段，登记资产 | 工程 | `media_assets.sha256/bytes`、`processing_jobs` |
| 派生 | ASR、字幕、词级对齐、QC | 工程 + 语言编辑 | `subtitle_versions`、`utterances`、`word_occurrences` |
| 入库 | schema 校验、计数验收 | 工程 | `db/verify.sql` |
| 使用 | API/前端读取；学习事件写入 | 产品/学习者 | API 日志、`practice_events` |
| 归档 | 下架、压缩、转冷存储 | 运维 | 状态字段/归档记录 |
| 删除 | 软删/硬删/对象删除/备份过期 | 管理员 + 合规 | 删除审计（待建） |

v0.1 的状态：

- 视频：`availability_status='available'`，`retention_policy='metadata_and_derived_audio'`；
- 片段：`status='active'`；
- 字幕：verbatim SRT 与词级 JSON（faster-whisper ASR + 66 句人工修正，`human_corrected`）；cleaned 参考副本已退役；完整版 v2 为剪映 AI（`unverified`）；
- 资产：8 个本地对象，全部有 sha256；
- 任务：6 个 `succeeded`；
- 学习/积分/向量：空。

## 4. 来源与血缘

### 4.1 视频来源

`video_sources` 保存：平台、`external_id`（BV 号）、URL、标题、频道、语言、时长、许可状态、许可备注、保留策略、可用性、首次/最近检查时间、平台元数据。

第 1 段：

```text
platform: bilibili
external_id: BV136HQ6WEY8
url: https://www.bilibili.com/video/BV136HQ6WEY8
title: HQTS播客空间·第四期（上） | 嘉宾Nick White
channel: 汉斯曼集团_HQTS
duration: 1435.88 s
license_status: unknown_public
retention_policy: metadata_and_derived_audio
```

### 4.2 发现与选择链

```text
discovery_queries(manual_url, URL)
  → discovery_results(rank=1, score=1.0, method=manual_url)
  → content_selections(reason=第1段字幕加工验证, status=processed)
  → video_sources(BV136HQ6WEY8)
  → video_topics(sales/communication/personality/career)
```

任何“为什么有这个视频”的问题应能沿这条链回答；删除选择记录会破坏血缘，因此 `content_selections` 使用软删除。

### 4.3 文件血缘

`media_assets` 每个对象记录：

- `object_key`/`uri`：对象位置；
- `sha256`/`bytes`：内容指纹与大小；
- `storage_backend/root`：解析方式；
- `metadata.original_path`：来源路径；
- `segment_id`：片段级/视频级归属。

`subtitle_versions.content_sha256` 与对应 `media_assets.sha256` 应一致（对 SRT/JSON 文件）。`processing_jobs.input_asset_id/output_asset_id` 记录加工链：源音频 → 片段 WAV → 词级 JSON → SRT/HTML。

### 4.4 语料血缘

- `utterances.metadata.cue_id` 对应原始 cue；`source_text_with_pause_markers` 保留带停顿标记的原文；
- `word_occurrences.correction_note` 记录 ASR 纠错来源（如 burned-in subtitle）；
- `word_occurrences.uncertainty_note` 记录不确定原因；
- `pauses.after_occurrence_id` 指向停顿前词（`inside_word_span` 的停顿不强行关联，`kind='other'`）；
- `subtitle_versions.source_path` 指向原始文件。

### 4.5 确定性 ID

种子使用 `uuid5(NAMESPACE, "langlab:...")`，同一输入重复导入得到同一 ID。这样：

- 可重复执行、可对比差异；
- 跨环境迁移时引用稳定；
- 不会因为重新导入产生重复视频/片段/词条。

运行数据（用户、练习、积分）使用随机 UUID；不要用业务可预测 ID 作为安全边界。

## 5. 质量规则

### 5.1 数据库层

- 主键/外键/唯一约束：防止孤立 occurrence、重复 cue/词条/视频；
- `CHECK`：时间非负、结束大于开始、分数 0–100、`delta <> 0`、`num_nonnulls` 边界；
- 生成列：时长、`text_tsv` 自动计算，避免手工不一致；
- 触发器：`updated_at` 自动更新；`point_ledger` 禁止 UPDATE/DELETE；`subtitle_versions` 与版本化 `core.alignment_units` 禁止内容 UPDATE/DELETE；`core.content_item_ref_guard` 校验内容注册表 UUID 与 text 一致；
- 校验和：`media_assets.sha256`、`subtitle_versions.content_sha256` 格式校验；
- 索引：外键、FTS、trgm、HNSW、到期复习。

### 5.2 内容层（第 1 段）

| 检查 | 值 | 说明 |
|---|---|---|
| cue | 66 | 与 SRT 块数一致 |
| 词 occurrence | 701 | 与 JSON words 长度一致 |
| 去重词条 | 275 | 大小写/标点归一 |
| 说话人 | 2 | Nick 535 / Ksenia 166 |
| 停顿 | 13 | 12 个 between_words + 1 个 inside_word_span（DB 记为 `other`，不强行关联前词） |
| 纠错记录 | 10 | 含 1 条全段大小写规范；逐词注记 19 个 occurrence |
| 不确定 span | 3 | 8 个 occurrence 标记 `is_uncertain` |
| 字幕版本 | 3 | verbatim SRT / cleaned SRT / word JSON |
| 资产 | 8 | 42,348,710 B |
| 任务 | 6 | 全部 succeeded |
| 全文搜索 | commitment 4 条 | cue 9/10/11/13 |

### 5.3 可执行验收

```bash
psql -d langlab -v ON_ERROR_STOP=1 -f db/verify.sql
```

`verify.sql` 会在以下情况直接报错退出：

- schema/表/视图计数不是 9/113/12（含分 schema 计数）、缺 pgvector/HNSW/视图；
- cue/occurrence/词条/说话人/停顿计数不符；
- 视频/选择理由/主题数不符；
- 资产数、sha256 格式、字幕版本数、字幕 `verification` 覆盖、任务状态不符；
- commitment/you/sit 出现次数不符；
- 笔记不是 draft；
- commitment FTS 不是 4 条；
- 学习/积分/向量表非空；
- 2A 结构缺失、字幕哈希不符、对齐/内容注册表引用不一致；
- 2B 结构缺失、词元/词形链接不完整、新 listening 事件缺 core 信封副本或字段不一致。

API 层另有冒烟：`/health` 返回 113 表/12 视图/9 schema 与实际迁移号、`/api/v1/search?q=commitment` 4 条、`/api/v1/stats` 66/701/275/13/2/8/3、匿名 `/api/v1/auth/me` 401。

### 5.4 2B 研究信封与词元层

- **模块表权威**：`listening.events` 仍是听力明细的唯一权威源；`core.activity_events` 只保存同事务追加的统一信封副本，历史 2782 条不回填，`envelope_version IS NULL` 明确标识。
- **新事件必须可对账**：新写入行带 `envelope_version=1`；`scripts/reconcile_activity_events.py` 与 `db/verify.sql` 要求缺副本、字段差异、core-only 三类差异均为 0。
- **双写失败不丢主事件**：信封写入包在 SAVEPOINT 中，失败只回滚副本并记录 error 日志；主事件保持成功，由对账脚本暴露为 `missing` 并触发健康门禁。
- **信封字段**：`content_item_id` 使用 segment UUID 文本，`annotation_id` 使用 alignment unit UUID 文本，`content_version_id` 逻辑指向 `core.alignment_versions.id`（不建外键以保持事件只追加），`payload.listening` 保存模块上下文字段。
- **词元/词形稳定 ID**：`core.lemmas`、`core.word_forms` 使用固定 namespace 的 UUIDv5（`lemma:<language>:<normalized>`、`form:<language>:<normalized>`）；同一词跨素材、重复 seed、跨进程得到同一 ID。
- **兼容层**：`words` 保留原主键、唯一键与 `word_id` 外键；新增 `lemma_id`/`word_form_id` 可空外键，`word_occurrences.word_form_id` 挂到词形；音素/字素/GPC 表未建立，`rule_set_version`/`model_version` 仅预留。

### 5.5 已知质量限制

- ASR 置信度不是事实正确率；低置信度词需人工复核；
- 2B 的 `core.lemmas`/`core.word_forms` 只是最小闭环：`lemma=normalized`、一个 surface 对应一个 lemma/form，尚未处理同形异义（bank）与不规则词形（go/went）；
- 纠错注记按时间重叠附加，长 span 可能覆盖多个词；
- 1 个停顿落在词内部，无法用“前一个词”表达，DB 用 `kind='other'` 且 `after_occurrence_id` 为空；
- cleaned SRT 是参考，不是学习事实源；API/学习默认用 verbatim；
- 没有语言级人工签收记录（只有 `review_status='draft'`）。

## 6. 迁移

### 6.1 版本策略

- `db/schema.sql` 是 v0.1 基线，面向空库；
- 生产变更使用迁移工具（建议 Alembic），每个迁移有 upgrade/downgrade；
- 迁移前备份，迁移后在副本上跑 `verify.sql` + API smoke；
- 破坏性变更（删列/改类型）分三步：expand → backfill → contract；
- 不在生产直接重跑 `schema.sql`（虽然多数语句 `IF NOT EXISTS`，但不会处理列变更）。

### 6.2 当前缺口

- Alembic 版本表与 `migrations/versions/` 已建立，CI/健康门禁校验 head；尚未在 PostgreSQL 16 执行升级演练；
- 迁移回滚已在临时库演练，生产回滚窗口与数据保留仍需运维确认；
- pgvector 0.8.0 为源码编译安装，生产需固定版本/镜像。

### 6.3 迁移检查清单

1. 记录当前行数/哈希（`db/verify.sql` + 资产清单）；
2. 在临时库执行迁移；
3. 跑 `verify.sql`，对比计数；
4. 跑 API smoke（health/videos/cues/search/stats）；
5. 检查索引/约束/触发器是否保留；
6. 备份验证后再切换；
7. 保留回滚脚本和旧版本对象。

## 7. 备份与恢复

### 7.1 备份对象

- PostgreSQL：`pg_dump -Fc`（自定义格式，支持选择性恢复）；
- 对象存储：`/data/shared/media-lab` 与未来上传目录；
- 配置：schema/seed/verify/API 版本、环境变量模板（不含密钥）；
- 清单：文件大小、sha256、生成时间。

### 7.2 建议命令

```bash
# 数据库
pg_dump -Fc -d langlab -f /backup/langlab-$(date +%F).dump

# 对象（本地后端）
tar -C /data/shared -czf /backup/media-$(date +%F).tgz media-lab
sha256sum /backup/langlab-*.dump /backup/media-*.tgz > /backup/SHA256SUMS
```

恢复：

```bash
createdb langlab_restore
pg_restore -d langlab_restore /backup/langlab-YYYY-MM-DD.dump
psql -d langlab_restore -v ON_ERROR_STOP=1 -f db/verify.sql

mkdir -p /data/shared_restore
tar -C /data/shared_restore -xzf /backup/media-YYYY-MM-DD.tgz
# 按 media_assets 的 object_key 重算 sha256 比对
```

### 7.3 目标与现状

| 项 | 现状 | v0.2 目标 |
|---|---|---|
| 自动备份 | 无 | 每日全量 + WAL 归档 |
| RPO | 未定义（人工） | ≤ 24 h（初期），后续 ≤ 15 min |
| RTO | 未演练 | ≤ 4 h |
| 对象校验 | 人工脚本 | 备份后自动 sha256 对比 |
| 恢复演练 | 未执行 | 每季度一次 |

备份中同样含第三方派生内容，按第 9 节许可限制使用，不公开分发。

## 8. 保留与删除

### 8.1 数据保留矩阵

| 数据 | 保留 | 删除方式 | 依据 |
|---|---|---|---|
| 视频元数据 | 长期 | 软删除 `video_sources.deleted_at` | 目录/血缘 |
| 源音频/视频 | 按 `retention_policy`；当前只保留派生音频 | 对象删除 + 资产软删 | 许可/成本 |
| 片段 WAV | 片段生命周期 | 对象删除 | 可重建 |
| 字幕/词级 JSON | 长期/版本化 | 版本废弃 + 对象删除 | 学习语料 |
| HTML/截图 | 验收证据，可归档 | 对象删除 | 非学习必需 |
| 用户账号 | 账号存续 + 法定保留 | 软删 → 定期硬删/匿名化 | 隐私 |
| 用户练习事件 | 学习历史；可导出/删除 | 会话级删除（cascade）或匿名化 | 隐私/产品 |
| 掌握度 | 可重算 | 随用户删除/重算 | 派生 |
| 积分账本 | 长期（审计/对账） | 不删除；用户注销时按合规处理 | 不可篡改 |
| 处理任务 | 长期 | 归档 | 血缘 |
| 日志 | 30–90 天 | 轮转删除 | 运维/安全 |
| 备份 | 30–90 天 | 过期销毁 | 灾难恢复 |

### 8.2 删除规则

- **软删除**优先：`deleted_at` 置位，API/视图过滤；保留恢复与审计能力。
- **硬删除**需审批：对象二进制、备份、日志；记录操作者/时间/范围/哈希。
- `video_sources` 删除会 cascade 到 `segments`、`media_assets`、`subtitle_versions`、`processing_jobs`、`discovery_results` 等；删除前必须确认下游无引用/已导出。
- `point_ledger` 对用户是 `ON DELETE RESTRICT`，不能因删用户丢账；按合规流程处理。
- `practice_sessions` 删除会 cascade `practice_events`；仅用于测试清理或用户请求，不作为常规编辑。
- 对象删除前用 `sha256` 确认目标；删除后更新/软删 `media_assets`，不要保留悬空 URI。
- 备份中的副本不会立即消失；对外承诺删除时需说明备份保留窗口。

### 8.3 版权下架

收到权利人下架请求时：

1. 将 `video_sources.availability_status` 改为 `deleted` 或 `takedown_pending`；
2. 停止 API/前端展示该视频/片段；
3. 删除或隔离源媒体/派生音频/字幕/截图（按请求范围）；
4. 保留最小元数据/审计记录（标题、BV 号、请求时间、处理结果），避免再次导入；
5. 在备份周期后确认彻底删除；
6. 通知下游（搜索索引、缓存、导出）。

## 9. 版权与许可

### 9.1 当前内容

- 视频为 B 站公开可访问内容，未声明开放许可证；`license_status='unknown_public'`；
- 仅用于本地学习语料/技术验证，不将原始视频、完整音频或完整字幕公开分发；
- 不绕过登录、付费、地域限制；原始视频已删除，保留派生音频/字幕用于研究；
- 页面/文档中标注标题、BV 号、频道、URL，尊重署名；
- 截图/HTML 作为验收证据，不用于商业宣传；
- 如权利人要求，按 8.3 下架。

### 9.2 使用边界

| 用途 | 允许 | 说明 |
|---|---|---|
| 本地学习/研究 | 是 | 不公开传播完整替代品 |
| 内部教学演示 | 是（小范围） | 标注来源，不收费 |
| 公开展示完整字幕/音频 | 否（未获许可） | 需取得授权 |
| 公开引用短句/词汇分析 | 谨慎 | 合理引用，标注来源 |
| 训练/微调模型 | 需单独评估 | 版权/平台条款风险 |
| 商业再分发 | 否 | 需书面授权 |

### 9.3 用户内容

未来用户笔记、录音、作答的许可应明确：

- 用户保留内容所有权；
- 平台获得“提供服务所必需”的有限许可；
- 导出/删除权；
- 不将用户内容用于模型训练，除非单独同意。

## 10. AI 输出审核

### 10.1 当前状态

- `language_notes`/`word_senses` 是人工编写的编辑草稿，`source='editorial'`、`review_status='draft'`；
- 没有真实 AI 生成内容入库；
- `embeddings` 为空，没有模型/版本/供应商记录；
- `processing_jobs` 的 ASR 参数记录了引擎/模型/解码设置，可作为“AI 派生”的示例。

### 10.2 规则

1. AI 生成内容必须有 `source`（模型/版本/时间）和 `review_status`；
2. 默认 `draft`，只有人工审核后才能 `approved`；`rejected` 保留原因；
3. 公开页只展示 `approved`；草稿仅在编辑后台可见；
4. 不得把 AI 生成的词源/文化解释标为“权威词典”；
5. 生成内容不得包含 PII、未授权长引用、仇恨/歧视内容；
6. 保存 prompt/response 时脱敏，设置保留期；
7. 模型/供应商变更要版本化，可回滚；
8. 向量必须记录 `model/dim/content_hash`，模型升级时重建索引而不是混用。

### 10.3 审核队列（v0.2）

建议增加 `ai_generations`/`audit_log` 或独立审核表，字段：目标、模型、prompt 哈希、输出、引用、审核人、状态、时间。v0.1 用 `language_notes` 的 `source/review_status` 过渡。

## 11. 访问控制

### 11.1 角色

| 角色 | 权限 |
|---|---|
| learner | 读公开目录/语料；写自己的练习/掌握；导出自己的数据 |
| editor | 内容导入、字幕/笔记编辑、提交审核；不能改账本 |
| admin | 用户/权限、许可/下架、迁移/备份；账本只追加 |
| service | API/任务最小权限；无交互登录 |

### 11.2 当前实现

- API 已实现邮箱魔法链接、会话/CSRF 与限流，默认绑定 `127.0.0.1`；
- 写接口从会话派生 `user_id`，不再查找固定 demo 邮箱；
- PostgreSQL 使用本机 peer 认证（root），不是生产方案；
- 对象存储是本地文件权限，无签名 URL；
- 尚无 RLS；CORS/速率限制/CSRF 已在 API 层实现；
- 没有密钥入库；未来凭据只从环境变量/密钥管理读取。

### 11.3 生产要求

- OIDC/邮箱登录 + 会话/刷新 token；
- RBAC + 资源级授权（用户只能读自己的练习）；
- 数据库独立角色：`langlab_api`（DML）、`langlab_readonly`、`langlab_migrator`；
- 对象存储私有 bucket + 短期签名 URL；
- 密钥轮换、最小权限、审计；
- 管理操作二次确认/MFA。

## 12. 审计

### 12.1 已有审计线索

- `created_at/updated_at`：大多数可变表；
- `processing_jobs`：任务参数、状态、输入/输出资产、错误、起止时间；
- `practice_events`：追加式事件，含 seq/prompt/response/score；
- `point_ledger`：不可变分录 + `idempotency_key`；
- `content_selections`：选择理由/时间；
- `subtitle_versions`：内容哈希/来源路径/基线标记；`core.alignment_versions`：整轨版本、内容哈希、来源；
- `core.content_items`：内容 UUID 与 legacy 标记；9 张表的 `content_item_uuid` 双写；
- `media_assets`：sha256/bytes；
- 日志：uvicorn 访问/错误日志（未集中收集）。

### 12.2 缺口

- 没有通用 `audit_log`（谁改了哪行、旧值/新值）；版本表记录了快照来源与编辑者 metadata，但不是通用审计；
- 没有登录/权限变更审计；
- 没有对象删除/下载审计；
- 日志未集中/未设保留策略；
- 没有数据导出/删除请求记录。

### 12.3 v0.2 建议

- 增加 `audit_log(actor_id, action, entity_type, entity_id, before, after, ip, user_agent, created_at)`；
- API 中间件记录写操作；管理员操作强制审计；
- 对象存储访问日志/签名 URL 记录；
- 日志集中（Loki/ELK）30–90 天，安全事件更长；
- 每季度权限/备份/删除演练。

## 13. 事件响应与数据主体请求

### 13.1 事件类型

- 数据泄露/越权；
- 版权下架；
- 数据损坏/误删；
- 密钥泄露；
- 模型/供应商事故。

### 13.2 响应步骤

1. 止损：停 API/下架对象/撤销密钥；
2. 评估范围：表/对象/用户/时间；
3. 保留证据：日志、快照、哈希；
4. 修复：回滚/恢复/补丁；
5. 通知：按法律/平台要求；
6. 复盘：根因、改进、演练。

### 13.3 数据主体请求（v0.2）

- 访问/导出：按 user_id 导出练习、掌握、积分、笔记；
- 更正：用户内容可改；账本用反向分录；
- 删除：软删→硬删/匿名化；说明备份窗口；
- 限制处理：标记账号状态，停止分析；
- 响应时限：按适用法律（如 GDPR 30 天）。

## 14. 责任与评审

| 事项 | 负责 | 频率 |
|---|---|---|
| Schema/迁移 | 工程 | 每次变更 |
| 内容许可/下架 | 内容负责人 | 每次导入/收到请求 |
| 语言内容审核 | 语言编辑 | 发布前 |
| 备份/恢复 | 运维 | 每日/每季度演练 |
| 权限/审计 | 安全/管理员 | 每季度 |
| AI 输出审核 | 编辑 + 领域审校 | 每条公开内容 |

v0.1 由同一执行者完成工程与内容初稿，因此所有编辑内容保持 `draft`，不冒充独立审核。

## 15. 已知差距与验收

| 差距 | 影响 | 计划 |
|---|---|---|
| 无 RLS（仅应用层隔离） | 直连数据库时隔离不足 | P2-11 |
| 无通用 audit_log | 无法追溯行级变更 | P2-09（auth_events 已覆盖认证） |
| 无自动备份/恢复演练 | RPO/RTO 未达标 | v0.2 |
| 无迁移工具/版本表 | 生产变更风险 | v0.2 |
| 无真实 AI 审核流 | AI 内容不能公开 | v0.2–v0.3 |
| 许可未知 | 不能公开分发完整内容 | 取得授权/仅内部 |
| 无用户数据导出/删除 | 隐私请求无法执行 | v0.3 |
| 对象存储单机 | 多机/容量风险 | 按触发条件迁移 S3/MinIO |

**v0.1 验收**：

```bash
psql -d langlab -v ON_ERROR_STOP=1 -f db/verify.sql
# ALL CHECKS PASSED

curl -s http://127.0.0.1:8000/health
curl -s 'http://127.0.0.1:8000/api/v1/search?q=commitment'
curl -s http://127.0.0.1:8000/api/v1/stats
```

同时满足：无真实 PII、无密钥入库、未知许可内容不公开分发、AI/编辑内容均为 draft、账本不可变、学习/向量表为空。
