# 数据架构 v0.1

## 0. 状态与范围

本版是**可执行的 v0.1 数据底座**，不是完整网站：

- 已实现：PostgreSQL 35 张表（30 核心 + 5 认证）、pgvector 向量列与 HNSW 索引、第 1 段真实语料入库、FastAPI 读接口与邮箱魔法链接登录后的写接口、对象存储元数据层、数据模型/治理/ERD/验收台。
- 未实现：OIDC/密码登录、正式前端、内容生产后台、自动评分、积分结算、数据库 RLS、生产部署、外部图/搜索/缓存服务。
- 实测环境：PostgreSQL 14.24（schema 目标 16+）、pgvector 0.8.0、Python 3.12、FastAPI 0.165、SQLAlchemy 2.1、psycopg 3.3。

目标是把“视频 → 片段 → 字幕/词级语料 → 语言知识 → 学习事件”这条链路做成可查询、可校验、可迁移的数据系统，而不是先堆一个空库或只写方案。

## 1. 目标与非目标

### 目标

1. 每次内容加工都能回答：视频从哪来、为什么选、处理成什么、文件在哪、谁在什么时候生成。
2. 词、词块、语法点都能回到真实时间轴和说话人；字幕有 verbatim/cleaned 多版本。
3. 学习记录（会话、事件、掌握度、积分）有正确的写入边界；积分不可篡改。
4. 当前单机 PostgreSQL 足够简单；同时明确何时引入对象存储、向量库、搜索引擎、图数据库、缓存和分析仓库。
5. 所有关键数据有可执行的验收方式（`db/verify.sql`、API smoke、控制台）。

### 非目标（v0.1 不做）

- 不做多租户、组织/班级、付费订阅；
- 不做实时协作编辑、评论、社区问答；
- 不做视频转码集群、CDN、DRM；
- 不做全自动内容抓取/批量下载；
- 不把 AI 生成的词源/文化解释直接标为已审核。

## 2. 总体架构

```text
                    ┌──────────────────────────────┐
                    │  Web / App（后续版本）        │
                    │  静态验收台 data-console.html │
                    └──────────────┬───────────────┘
                                   │ HTTPS / JSON
                    ┌──────────────▼───────────────┐
                    │ FastAPI /api/v1              │
                    │ 读接口 + 演示写接口           │
                    └───────┬──────────────┬───────┘
                            │              │
              ┌─────────────▼───┐   ┌──────▼────────────────┐
              │ PostgreSQL 16   │   │ 对象存储               │
              │ 目录/语料/学习   │   │ local → S3/MinIO      │
              │ FTS + pgvector  │   │ 音频/字幕/HTML/截图    │
              └─────────┬───────┘   └───────────────────────┘
                        │
        ┌───────────────┼────────────────┬─────────────────┐
        │               │                │                 │
  processing_jobs   只读副本/物化视图   后续：Redis      后续：OpenSearch/
  （当前任务表）     （统计/报表）       缓存/队列        语义/全文检索
```

当前是单写单读的模块化单体：一个 PostgreSQL、一个 API 进程、一个本地对象目录。这样可以用事务保证“视频-片段-字幕-资产-任务”一致，运维成本最低。拆分只应在出现明确瓶颈后进行。

## 3. 数据流

### 3.1 发现与选择

```text
discovery_queries
   └─ discovery_results（rank/score/method）
        └─ content_selections（reason/status/selected_at）
             └─ video_sources（platform/external_id/license/retention）
                  └─ video_topics → topics
```

- 发现查询记录“怎么找到的”：手动 URL、关键词、主题浏览、导入。
- 选择理由必填，当前为 `第1段字幕加工验证`；这比只存视频 URL 多一层“为什么处理”。
- 许可/保留策略在 `video_sources` 上，决定后续能不能保留源媒体、能不能分发。

### 3.2 媒体加工

```text
video_sources
   └─ media_assets（源音频/视频）
        └─ processing_jobs（download_audio → cut_segment → asr → build_artifact/export）
             └─ media_assets（片段 WAV / SRT / JSON / HTML / 截图）
                  └─ segments（自然主题段）
                       └─ speakers / utterances / word_occurrences / pauses
                            └─ subtitle_versions（verbatim / cleaned / word JSON）
```

`processing_jobs` 记录输入/输出资产、参数、状态和错误，使“这段字幕怎么来的”可重放。v0.1 的 6 个任务全部为 `succeeded`；任务执行仍是脚本，不是队列 worker。

### 3.3 语言知识

```text
words → word_occurrences（时间轴）
phrases → phrase_occurrences（起止 occurrence）
grammar_patterns → grammar_occurrences（utterance + 起止 occurrence）
words → word_senses
words/phrases/grammar_patterns → language_notes（etymology/culture/usage/…）
embeddings（owner_type/owner_id，暂空）
```

第 1 段导入了 275 个词条、701 次出现、3 个短语、3 个语法模式、3 个词义、4 条编辑草稿笔记。所有笔记 `review_status='draft'`，没有被误标为已审核。

### 3.4 学习闭环

```text
users → practice_sessions → practice_events（append-only）
      → mastery_states（item_type/item_id + next_review_at）
      → point_ledger（只追加，余额=SUM(delta)）
```

第 1 段没有伪造练习/掌握/积分数据；只有 demo 身份供写接口冒烟测试。API 写接口只追加会话与事件，不自动结算积分、不更新掌握度。真正的 SRS 算法和积分规则应在 v0.3 以独立服务/事务写入，并通过 `idempotency_key` 防重复。

## 4. 存储选型

### 4.1 PostgreSQL：核心事实源

**选择理由**

- 目录、语料、学习记录之间大量多对一/多对多关系，需要外键与事务；
- 当前数据量小（单段 701 occurrence），单库足够；
- PostgreSQL 同时提供 FTS、trgm、JSONB、数组、生成列、部分索引，减少 v0.1 组件数量；
- pgvector 可在同一事务内做语义检索，避免“向量库与主库不同步”。

**边界**

- 不在数据库存音频/视频/HTML/截图二进制；只存对象元数据；
- 不把核心关系塞进 JSONB；JSONB 只承载可变元数据/AI 输出；
- 写入路径必须走 API/脚本，不让前端直连数据库。

**版本策略**

- Schema 目标 PostgreSQL 16+；当前在 14.24 验证，未使用 16 独占语法。
- `db/schema.sql` 面向空库；后续变更使用 Alembic/迁移脚本，禁止在生产重跑建表文件。
- 主键 UUID 便于跨环境/离线导入；种子用确定性 UUIDv5，运行数据用随机 UUID。

**何时拆分/扩展**

| 信号 | 动作 |
|---|---|
| 单表 > 5,000 万行或写入 > 2k TPS | 分区（按时间/视频）、只读副本、归档冷数据 |
| 分析查询拖慢主库 | 只读副本/物化视图；再考虑 ClickHouse |
| 多租户/合规隔离 | 独立 schema/数据库，行级安全（RLS） |
| 跨区域低延迟 | 读副本 + 对象存储 CDN；而不是多主 |

### 4.2 对象存储：二进制与数据库分离

**当前**：本地目录 `/data/shared`，`storage_backend='local'`，`storage_root` + `object_key` 解析真实路径；DB 存 sha256/bytes/mime。

**理由**

- 音频/视频/HTML 体积远大于结构化数据；放数据库会拖慢备份、WAL、连接池；
- 对象存储便于 CDN、签名 URL、生命周期规则；
- sha256 支持去重、完整性校验和迁移。

**何时切换 S3/MinIO**

- 需要多实例/多机器共享对象；
- 需要 CDN、访问控制、版本、生命周期自动清理；
- 本地磁盘 > 100 GB 或备份窗口不可接受。

适配只改 `storage_backend/root/uri` 和读取 SDK，表结构不变。详见 `storage/README.md`。

### 4.3 pgvector：语义检索

**当前**：`embeddings` 表已建，`vector(384)`，HNSW 余弦部分索引；**0 行**，未写入占位/假向量。

**理由**

- 384 维是常见轻量 embedding 维度（如 all-MiniLM-L6-v2 / bge-small），适合 CPU 试验；
- HNSW 在百万级向量内查询延迟可控；
- 与 `utterances/words` 同库，过滤条件（语言、视频、主题）可与向量检索组合。

**何时独立向量库**

| 信号 | 动作 |
|---|---|
| > 500 万向量或 P95 > 200 ms | 评估 Qdrant/Milvus/pgvecto.rs |
| 需要多模型/多版本并发 | 独立 collection + 版本化索引 |
| 需要复杂混合检索/重排 | 引入检索服务（OpenSearch + 向量插件） |
| 需要跨库事务一致 | 继续用 pgvector，避免双写 |

v0.1 的 API 没有暴露向量搜索；`/api/v1/search` 只用 FTS。原因是没有真实 embedding 模型/审核流程，不应把未验证的向量结果当功能。

### 4.4 全文检索与模糊匹配

**当前**

- `utterances.text_tsv` 是 `to_tsvector('english', text)` 生成列，GIN 索引；
- `/api/v1/search` 用 `websearch_to_tsquery` + `ts_rank_cd` + `ts_headline`；
- 视频标题、词条 normalized/lemma 使用 `pg_trgm` GIN，支持拼写/子串。

**限制**

- `english` 配置不理解中文；当前语料是英文，中文只出现在 UI/笔记；
- 没有同义词、词形还原、拼写纠错、语义召回；
- 搜索结果只覆盖 utterances，不覆盖词义/笔记。

**何时换 OpenSearch/Meilisearch**

- 需要中文分词（zhparser/pg_jieba 或外部引擎）；
- 需要跨字段统一排名、拼写纠错、同义词、多语言；
- 搜索 QPS/数据量超过单库 GIN 的维护能力；
- 需要高亮、聚合、推荐等搜索产品能力。

切换时 PostgreSQL 仍是事实源，搜索引擎作为可重建索引；用 outbox/事件表同步，避免双写不一致。

### 4.5 图存储

**当前**：不引入图数据库。关系已经在关系表中：

- 主题树：`topics.parent_id`；
- 视频-主题：`video_topics`；
- 词-词关系：`words.relations` JSONB（v0.1 仅占位，当前为空）；
- 语法/词块与语料：occurrence 表。

**理由**

- 当前查询是 1–2 跳（词→出现→视频；主题→视频），SQL join 足够；
- 图数据库增加双写、事务、运维成本，收益不足；
- 递归 CTE 可处理主题树/先修关系。

**何时引入 Neo4j/AGE 等**

| 信号 | 动作 |
|---|---|
| 3+ 跳关系查询成为主路径（词根→同族→语义→课程） | 评估图数据库或 PostgreSQL AGE |
| 需要路径推荐/社区发现/图算法 | 图数据库 + 离线导出 |
| 关系规模 > 1 亿边且频繁变更 | 独立图服务，主库保留事实源 |

### 4.6 缓存与队列

**当前**

- 没有 Redis/Memcached；API 直接读 PostgreSQL；
- `processing_jobs` 是任务记录表，不是完整队列；执行仍是脚本；
- 统计查询直接聚合，数据量小。

**何时加缓存**

- 目录/统计等读多写少接口 P95 > 200 ms；
- 同一查询 QPS > 50 且结果可容忍秒级陈旧；
- 引入 Redis 后必须定义 key 版本、失效策略和降级路径；课程进度/积分余额不适合长时间缓存。

**何时加队列**

- 同时处理任务 > 3–5 个，或需要重试/超时/租约/优先级；
- 用 Redis + RQ/Celery 或 PostgreSQL SKIP LOCKED 队列；
- `processing_jobs` 保留为业务审计，队列只负责调度。

### 4.7 分析仓库

**当前**：统计由 `/api/v1/stats` 和视图实时计算；数据量小。

**何时引入 ClickHouse/BigQuery**

- `practice_events` > 1,000 万行，或学习分析查询影响主库；
- 需要按天/周/ cohort 的多维聚合、留存、漏斗；
- 通过 CDC/批量导出到分析库，主库只保留事务数据。

## 5. Schema 组织

35 张表分 7 个领域（详见 `docs/data-model.md`；认证表由迁移 `0002_auth_identity` 添加）：

| 领域 | 表数 | 代表表 |
|---|---|---|
| 身份与目标 | 3 | `users`、`user_profiles`、`learning_goals` |
| 认证与安全 | 5 | `user_identities`、`user_credentials`、`sessions`、`magic_link_tokens`、`auth_events` |
| 目录与发现 | 7 | `video_sources`、`discovery_queries`、`content_selections` |
| 媒体与语料 | 9 | `segments`、`utterances`、`word_occurrences`、`media_assets` |
| 语言内容 | 6 | `phrases`、`grammar_patterns`、`word_senses`、`language_notes` |
| 学习记录与经济 | 4 | `practice_sessions`、`practice_events`、`mastery_states`、`point_ledger` |
| AI 与检索 | 1 | `embeddings` |

两个读视图：`v_segment_stats`（片段计数）、`v_video_catalog`（视频目录 + 主题 + 选择理由）。视图不参与写入，只用于 API/验收。

## 6. API 与前端集成

### 6.1 读模型

| 页面/组件 | API | 数据 |
|---|---|---|
| 视频目录 | `GET /api/v1/videos` | 平台、标题、主题、选择理由、保留策略、片段/资产数 |
| 视频详情 | `GET /api/v1/videos/{id}` | 话题、发现查询、资产、片段列表 |
| 片段学习页 | `GET /api/v1/segments/{id}` | 统计、说话人、字幕版本 |
| 字幕/词级交互 | `GET /api/v1/segments/{id}/cues` | 66 cue + 嵌套 701 occurrence |
| 词卡 | `GET /api/v1/words/{id}` | 词义、笔记、全部出现与上下文 |
| 搜索 | `GET /api/v1/search?q=` | FTS 结果 + snippet + rank |
| 验收台 | `GET /api/v1/stats` + 静态导出 | 全库计数、扩展、资产字节 |

### 6.2 契约原则

- 前端不直连数据库；只使用 `/api/v1` JSON；
- 时间统一 UTC ISO 8601；秒数为 number；
- 列表使用 `limit/offset` 并返回 `total`；v0.2 再加 cursor/next URL；
- 404/409/422/503 语义固定，前端按 status code 处理；
- 目录/统计可缓存；词级 occurrence 以数据库为准；
- 演示写接口已由登录 + CSRF + 速率限制 + 审计替代；生产仍需 HTTPS/RLS/密钥管理。

### 6.3 静态验收台

`docs/data-console.html` 的数据由 `scripts/export_console_data.py` 从数据库导出后内嵌，不手写、不请求外部网络。它展示：

- 视频目录（平台/URL/主题/发现查询/选择理由/保留策略）；
- 片段语料（66 cue / 701 occurrence / 275 词 / 2 说话人 / 13 停顿）；
- 词例（commitment/You/Sit 的出现、置信度、纠错、不确定）；
- 35 张表行数（含认证表运行数据）；
- 治理摘要（分类、保留、许可、限制）。

`docs/erd.html` 是同一 schema 的 ERD 可视化，按领域分组并标出 v0.1 已实现与后续表。

## 7. 路线图

### v0.1（当前，已完成）

- 30 表 schema、扩展/索引/触发器/视图；
- 第 1 段真实数据 + 8 个资产 + 6 个处理任务；
- FastAPI 8 个读接口 + 2 个演示写接口；OpenAPI；
- 数据模型/治理/架构文档、ERD、验收台；
- `verify.sql` 全部通过。

**验收标准**：66 cue、701 occurrence、275 词、2 说话人、13 停顿、8 资产、3 字幕版本、FTS `commitment` 4 条、35 表、HNSW 索引存在、学习/向量表为空。

### v0.2 内容与权限

- 登录/会话/角色（learner/editor/admin），API 鉴权与审计（魔法链接/会话/CSRF 已完成，OIDC/RLS 待做）；
- 视频目录后台：新增/下架/许可变更；
- 多视频、多片段导入；字幕编辑器；审核队列；
- Alembic 迁移基线；对象上传/签名 URL；
- 单元/集成测试与 CI；备份恢复演练。

**退出条件**：至少 10 个视频、1000 个 cue 可导入；编辑流程可追溯；权限越权测试通过。

### v0.3 学习闭环

- 练习会话/事件 API（正式版）；SRS 调度写 `mastery_states`；
- 积分规则与 `point_ledger` 幂等结算；
- 词卡/听写/跟读/测验前端；
- 学习统计、连续天数、目标进度；
- 隐私/导出/删除流程。

**退出条件**：练习→掌握→复习→积分链路可回放；账本余额与事件可对账；删除请求可执行。

### v0.4 检索与规模化

- 真实 embedding 生产/回填；pgvector 混合检索；
- 中文分词/多语言搜索；
- 对象存储 S3/MinIO + CDN；
- 只读副本/物化视图；缓存/队列按触发条件引入；
- 图关系（词根/同义/先修）评估。

## 8. 容量与运维估算

| 维度 | 当前 | 每 1 小时视频（约） | 1,000 小时 |
|---|---|---|---|
| cue/utterance | 66 / 224.6 s | 1,000–1,600 | 1–1.6 M |
| 词 occurrence | 701 | 8,000–12,000 | 8–12 M |
| 去重词条 | 275 | 2,000–4,000 | 数十万 |
| 字幕文本 | 13 KB | 50–80 KB | 50–80 MB |
| 派生音频（16k mono WAV） | 7.2 MB / 3.7 min | 115 MB | 115 GB |
| 媒体资产（含截图/HTML） | 42 MB | 视产物而定 | 数十 TB |

结论：结构化数据在单库可支撑早期；对象存储是主要成本。v0.2 起应给对象存储做生命周期和配额，不能无限保留所有 HTML/截图。

## 9. 扩展触发条件（汇总）

| 能力 | 现在 | 触发条件 | 首选动作 |
|---|---|---|---|
| 对象存储 | 本地目录 | 多机/公网/CDN/>100 GB | S3/MinIO，URI 不变 |
| 向量库 | pgvector 384d | >500 万向量或 P95>200ms | Qdrant/Milvus；主库保留事实 |
| 搜索引擎 | PG FTS + trgm | 中文/多语言/复杂排名/QPS 高 | OpenSearch/Meilisearch，索引可重建 |
| 图数据库 | 关系表 | 3+ 跳为主/图算法 | Neo4j 或 AGE；离线同步 |
| 缓存 | 无 | P95>200ms 且读多写少 | Redis + 失效策略 |
| 队列 | processing_jobs | 并发任务/重试/优先级 | Redis RQ/Celery 或 SKIP LOCKED |
| 分析仓库 | 实时聚合 | events >1000 万/报表拖库 | ClickHouse/BigQuery + CDC |
| 分库分表 | 无 | 单表 >5000 万/写 >2k TPS | 按视频/时间分区，先副本后拆分 |

## 10. 安全与运维边界

- API 默认绑定 `127.0.0.1`；已实现魔法链接登录、会话/CSRF、限流与 A/B 隔离，但无 RLS/WAF，不能直接暴露公网；
- 数据库使用本机 peer 认证；生产需独立角色、最小权限、密码/证书、连接池；
- 对象存储不存密钥/签名 URL；凭据只从环境变量/密钥管理读取；
- 备份包含数据库 + 对象；恢复后必须用 sha256 校验；
- 许可状态未知的公开视频只做本地学习语料，不再分发原始媒体（详见治理文档）。

## 11. 已知限制与偏差

1. **版本**：实测 PostgreSQL 14.24，目标 16+；未在 16 上做迁移演练。
2. **规模**：只有 1 个片段、1 个视频、1 个演示用户；性能结论不适用于生产流量。
3. **向量**：表/索引已建但为空；没有 embedding 模型、回填任务或语义搜索 API。
4. **搜索**：仅英文 FTS；中文分词、同义词、拼写纠错未实现。
5. **图**：没有图数据库；词关系 JSONB 为空，主题树只有 4 个平级主题。
6. **学习闭环**：练习/掌握/积分表为空；写接口只追加会话/事件，不结算积分。
7. **认证**：魔法链接/会话/CSRF 已实现；无 RLS、OIDC、密码/2FA、账号恢复；真实邮件未联调。
8. **对象存储**：本地单机路径，无上传 API、签名 URL、生命周期自动清理。
9. **迁移**：没有 `schema_migrations` 表/Alembic；当前靠版本文件 + 备份。
10. **前端**：只有静态验收台/ERD，不是正式产品前端；端口和路径不是用户可访问的发布链接。

## 12. 复现与关联文件

```bash
cd /data/shared/langlab
psql -d langlab -v ON_ERROR_STOP=1 -f db/schema.sql
python3 db/seed_seg01.py
psql -d langlab -v ON_ERROR_STOP=1 -f db/verify.sql
python3 -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

- 结构：`db/schema.sql`
- 种子：`db/seed_seg01.py`
- 验收：`db/verify.sql`
- 模型：`docs/data-model.md`
- 治理：`docs/data-governance.md`
- ERD：`docs/erd.html`
- 验收台：`docs/data-console.html`
- API：`api/README.md`、`api/openapi.json`
- 对象存储：`storage/README.md`
