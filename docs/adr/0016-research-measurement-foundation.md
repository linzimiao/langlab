# ADR 0016 · 研究测量底座（R0）

- 状态：accepted（R0 已实现并验证）
- 日期：2026-12-06
- 决策者角色：工程负责人
- 关联：迁移 `0006_research_foundation.py`、`docs/research/metric-dictionary.md`、`docs/research/data-dictionary.md`、`docs/research/consent-flow.md`、`docs/research/r0-notes.md`

## 背景

v0.3 的学习数据以产品功能为中心：事件、会话、尝试、评测各自服务业务逻辑，没有统一的指标口径、研究身份、同意状态或可复现导出。进入 v0.4 后需要回答“学习是否有效、哪个干预更好”，但直接在生产表上做分析会带来四个问题：

1. **隐私**：学习表含 `user_id`、匿名 ID、可能的联系信息，分析脚本容易顺手带出 PII。
2. **口径漂移**：同一个“口语提升”在不同脚本里有不同分母、窗口和缺失处理，结论不可比。
3. **不可复现**：没有导出清单、校验和与版本化指标，无法判断报告基于哪批数据。
4. **实验污染**：功能开关、分组、曝光散落在代码常量里，无法稳定分组或审计。

R0 的目标是先把测量基础设施和基线做对，不做因果推断、不做自适应、不做完整测评 UI、不建数据湖。

## 选项

1. **直接在 `public`/模块 schema 加分析列，用 SQL 报表**：改动小；但 PII 与学习数据混在一起，口径散落，无法审计导出。
2. **独立 `research` schema + 伪匿名 ID + PII vault + 版本化指标 + 只读导出**：多一层映射与迁移；但边界清晰、可审计、可复现。
3. **外部数仓/湖仓（Snowflake/BigQuery/Iceberg）**：分析能力强；但当前单机 Postgres 部署过重，引入云依赖与成本，违背 R0 边界。
4. **只在应用层做内存统计**：实现快；但无法留存、无法复核、无法做质量检查。

## 决策

采用 **选项 2**，边界如下：

### 身份与同意

- `research.subjects` 保存 `research_id`（`rs_` + 32 hex）与可选 `user_id`/`anonymous_id` 映射；分析面只使用 `research_id`。
- `research.pii_vault` 独立加密保存邮箱/显示名/联系备注，Fernet 密文与 `subject_id + field` 绑定。
- `research.consents` 追加式记录 `opt_in/opt_out/withdraw/retention_update`，`forbid_mutation()` 拒绝 UPDATE/DELETE；`current_consents` 与 `consented_subjects` 视图给出当前状态。
- 同意三项数据用途独立开关；退出不影响学习功能；保留期 30–3650 天。
- 导出只包含当前有效 opt-in 且事件时间不早于同意生效时间的主体。

### 指标与快照

- `research.metric_definitions` 同时保存公式、分子/分母、窗口、缺失策略、单位、方向、版本、状态与 SQL；SQL 只读。
- 北极星定义为“每学习小时带来的延迟保持增益”：pre 与 delayed（21–35 天）标准化分差之和 / 有效学习小时之和；90 天滚动 cohort，单次会话 1 分钟–4 小时，至少 0.5 小时。
- `research.metric_snapshots` 按日/周保存 value、分子、分母、样本量与 `ok/insufficient_data` 状态；重算幂等。
- 12 个指标：1 北极星、6 模块、5 护栏；其中 8 个 `active`，4 个待仪器/校准的 `draft`。

### 事件与质量

- `core.activity_events` 增加 `research_id`、`client_ts`；schema v2 强制 `client_ts`，v1 兼容。
- `research.ingest_counters` 记录 accepted/duplicates/rejected，支持重复率检查。
- 13 项每日质量检查覆盖事件量、缺失 session/research_id、schema、时钟偏移、孤儿内容/标注、重复率、量级异常、同意元数据、撤回尖峰与导出校验和。
- admin 质量 API 与看板只返回聚合值。

### 实验

- 实验、变体、分配、曝光、功能开关进入 `research` schema。
- 分桶 `sha256(salt:research_id) % 10000`，按权重选变体；`assignments` 与 `exposures` 均幂等。
- 首个接入 flag 为 `speaking.reverse`，替代前端常量 `VITE_SPEAKING_REVERSE`；环境变量只作为降级默认。

### 导出与分析

- `scripts/research_export.py` 使用只读事务，非 loopback 数据库默认拒绝；按日期/模块导出 7 个 Parquet 数据集。
- `manifest.json` 记录 `masked=true`、`pii_included=false`、行数与 SHA-256；`views.sql` 与 `research.duckdb` 提供同名视图和 `data_dictionary` 表。
- `scripts/research_baseline.py` 先校验 manifest 与校验和，再通过 DuckDB 计算口语尝试分布与听力漏斗。
- 看板只读 `research` 聚合视图与 `data_quality_checks`，不返回 PII。

## 后果

正面：

- 隐私边界显式：PII vault 与分析面分离，导出默认脱敏且可校验。
- 指标口径进入数据库和文档，版本化后可比较、可审计。
- 分组、曝光、质量检查可复现；前端 flag 不再依赖构建时常量。
- 单机 Postgres + Parquet + DuckDB 即可运行，无云依赖。

负面/约束：

- `research_id` 是懒创建；历史学习数据在接入前没有该 ID，早期基线会显示高缺失率。
- 同意流水 append-only，测试与演练数据无法删除，测试库会累积合成主体。
- 北极星依赖 21–35 天延迟测评与 ≥0.5 学习小时，R0 数据通常 `insufficient_data`。
- `speaking.attempts` 的 `level` 是目标层级（word/sentence），不是 CEFR 等级；公平性分析需后续补充学习者等级。
- 导出按当前同意过滤，但不回溯清理已生成的历史 Parquet；需运维按 `data_exports` 清单执行保留期清理。
- R0 不提供实验分析 UI、置信区间、因果模型或自动决策。

## 复审触发

- 需要跨设备/跨账号合并研究身份，或需要删除同意流水。
- 北极星长期 `insufficient_data`，需要调整延迟窗口或学习小时口径。
- 引入外部数仓或对象存储，导出链路需要重设计。
- 实验从单 flag 扩展到多模块、多层分流或互斥实验。
- 法律/合规要求更严格的同意撤回删除或数据最小化。
