# R0 数据字典（research schema 与分析导出）

- 版本：r0-1.0
- 状态：active（R0 测量底座）
- 关联：[指标字典](metric-dictionary.md)、[同意流程](consent-flow.md)、[R0 说明](r0-notes.md)、迁移 `0006_research_foundation.py`

R0 的数据面分为三层：**产品库**（`public` + 模块 schema，保持原样）、**研究层**（`research` schema，伪匿名）、**分析导出**（Parquet + DuckDB，默认脱敏）。任何分析不得直接暴露 `user_id`、邮箱或 PII vault 内容。

## 1. 身份与 PII 隔离

| 表 | 关键列 | 说明 |
| --- | --- | --- |
| `research.subjects` | `id`、`research_id`、`user_id`、`anonymous_id`、`created_at` | 主体映射。`research_id` 形如 `rs_[0-9a-f]{32}`，是唯一进入分析面的标识；`user_id` 仅用于登录用户关联，`anonymous_id` 用于匿名访客。 |
| `research.pii_vault` | `subject_id`、`field`、`ciphertext`、`updated_at` | 加密保管邮箱/显示名/联系备注。`field ∈ {email, display_name, contact_note}`，密文使用 Fernet 并以 `subject_id + field` 绑定，换绑即解密失败。 |

规则：

- 学习/研究事件只写 `research_id`；`user_id`、`anonymous_id`、邮箱不得进入导出数据集。
- `pii_vault` 与 `subjects` 分离，普通研究查询不 JOIN vault；仅在用户主动要求联系时读取并解密。
- 删除同意记录不物理删除历史事件（事件为 append-only），但导出只包含**当前有效 opt-in 主体**。

## 2. 同意（append-only）

| 表/视图 | 关键列 | 说明 |
| --- | --- | --- |
| `research.consents` | `subject_id`、`action`、`data_uses`、`retention_days`、`policy_version`、`source`、`client_event_id`、`created_at` | 追加式同意流水。`action ∈ {opt_in, opt_out, withdraw, retention_update}`；`data_uses` 为 JSON 数组；`retention_days` 30–3650；`UNIQUE(subject_id, client_event_id)` 保证重试幂等。UPDATE/DELETE 被 `forbid_mutation()` 触发器拒绝。 |
| `research.current_consents`（视图） | `subject_id`、`action`、`data_uses`、`retention_days`、`effective_at` | 每个主体最新一条同意动作。 |
| `research.consented_subjects`（视图） | `research_id`、`effective_at`、`retention_days` | 当前有效同意且未过保留期的主体：最新动作为 `opt_in`/`retention_update`，`effective_at` 取最近一次 `opt_in`，到期按最新 `retention_days`。导出与指标只使用该集合。 |

`data_uses` 取值：`learning_analytics`、`research_exports`、`contact_for_followup`。关闭任一项不影响学习功能；`withdraw` 立即停止后续导出。

## 3. 指标与快照

| 表 | 关键列 | 说明 |
| --- | --- | --- |
| `research.metric_definitions` | `key`、`module`、`kind`、`formula`、`numerator`、`denominator`、`observation_window`、`missing_policy`、`unit`、`direction`、`version`、`status`、`sql` | 12 个指标（1 北极星 + 7 模块 + 4 护栏）。定义与 SQL 同表存放，SQL 只读。详见指标字典。 |
| `research.metric_snapshots` | `metric_key`、`period`、`period_start`、`module`、`dimension_key`、`value`、`numerator`、`denominator`、`sample_size`、`ci_low/high`、`status`、`dimensions` | 周期快照。`period ∈ {daily, weekly}`；`status ∈ {ok, insufficient_data}`；`UNIQUE(metric_key, period, period_start, module, dimension_key)` 保证重算幂等。R0 不写置信区间（`ci_*` 保留为空）。 |

## 4. 实验与功能开关

| 表 | 关键列 | 说明 |
| --- | --- | --- |
| `research.experiments` | `key`、`module`、`status`、`primary_metric`、`guardrail_metrics`、`salt`、`traffic_fraction`、`start_at/end_at`、`stop_reason` | `status ∈ {draft, running, paused, stopped, completed}`。`salt` 参与确定性分桶；`traffic_fraction` 控制进入实验的比例。 |
| `research.variants` | `experiment_id`、`key`、`weight`、`payload` | 变体与流量权重（正整数）。 |
| `research.assignments` | `experiment_id`、`research_id`、`variant_key`、`bucket`、`assigned_at` | 首次解析即落库；`UNIQUE(experiment_id, research_id)` 保证同一主体稳定分组。 |
| `research.exposures` | `experiment_id`、`research_id`、`variant_key`、`surface`、`client_event_id`、`occurred_at`、`metadata` | 曝光记录；`UNIQUE(experiment_id, client_event_id)` 幂等。只记录变体与界面位置，不记录 PII。 |
| `research.feature_flags` | `key`、`enabled`、`rollout`、`experiment_key`、`default_variant`、`updated_by` | 管理端读写；读路径为 `flag → experiment → 默认`。首个接入 flag 为 `speaking.reverse`（原 `VITE_SPEAKING_REVERSE`）。 |

分桶：`bucket = int(sha256(f"{salt}:{research_id}")[:8], 16) % 10000`，按权重选择变体；同一 salt + research_id 永远落在同一桶。

## 5. 测评与结果

| 表 | 关键列 | 说明 |
| --- | --- | --- |
| `research.assessments` | `research_id`、`module`、`kind`、`instrument`、`instrument_version`、`status`、`client_assessment_id`、`scheduled_for`、`started_at/completed_at`、`score`、`max_score`、`responses` | `kind ∈ {pre, post, delayed, transfer}`；`status ∈ {scheduled, in_progress, completed, abandoned}`；`UNIQUE(research_id, client_assessment_id)` 幂等；`0 ≤ score ≤ max_score`。R0 只提供表与 API，不含测评 UI。 |
| `research.outcomes` | `research_id`、`assessment_id`、`module`、`metric_key`、`value`、`unit`、`window_start/end`、`observed_at`、`source` | 派生结果值，`metric_key` 引用指标字典；`source` 默认 `manual`，后续可扩展为自动计算。 |

延迟保持增益依赖：同一主体的 `pre` 完成分与 `delayed` 完成分，`delayed.completed_at` 落在 `pre.completed_at + 21–35 天`；`delayed` 不使用 `post` 代替。

## 6. 数据质量与导出

| 表 | 关键列 | 说明 |
| --- | --- | --- |
| `research.data_quality_checks` | `check_key`、`check_date`、`module`、`severity`、`status`、`observed`、`expected`、`details`、`run_at` | 每日检查；`UNIQUE(check_key, check_date, module)` 幂等；`severity ∈ {info, warn, block}`。 |
| `research.data_exports` | `export_key`、`kind`、`start_date/end_date`、`modules`、`row_count`、`path`、`sha256`、`duckdb_view`、`masked`、`status`、`created_by` | 导出清单；默认 `masked=true`；完成的导出必须有 `sha256`。 |
| `research.ingest_counters` | `day`、`module_id`、`accepted`、`duplicates`、`rejected` | 摄取计数，用于重复率检查；不包含事件内容。 |
| `research.findings` | `finding_key`、`title`、`conclusion`、`effect_size`、`effect_metric`、`sample_size`、`ci_low/high`、`boundaries`、`citations`、`experiment_key`、`status` | 证据卡；`status ∈ {draft, review, published, retired}`。R0 只有 API 与只读展示。 |

### 6.1 每日质量检查键（13 项）

| check_key | severity | 判定 |
| --- | --- | --- |
| `events.volume` | info | 当日事件数 > 0 为 pass，否则 warn。 |
| `events.missing_research_id` | warn | 缺失率 > 50% fail，> 10% warn。 |
| `events.missing_session` | block | 任一缺失即 fail。 |
| `events.invalid_schema` | warn | `schema_version ∉ {1.0, 2.0}` 即 warn。 |
| `events.clock_skew` | warn | `|client_ts − created_at| > 300s` 占比 > 25% fail，> 5% warn；同时记录未来时间数。 |
| `events.v2_missing_client_ts` | warn | v2 事件缺 `client_ts` 即 warn。 |
| `events.orphan_content` | warn | UUID 形态的 `content_item_id` 在内容表中不存在。 |
| `events.orphan_annotation` | warn | UUID 形态的 `annotation_id` 在标注表中不存在。 |
| `events.duplicate_attempts` | warn | 重复率 > 5% fail，> 1% warn（来自 ingest counters）。 |
| `events.volume_outlier` | warn | 当日量 / 前 7 天中位数 > 3 或 < 0.33；历史不足 3 天则跳过。 |
| `consent.policy_metadata` | warn | 当日同意动作缺 `policy_version` 即 fail。 |
| `consent.withdrawal_spike` | warn | 当日撤回 ≥ 3 且超过前 7 天日均 3 倍。 |
| `exports.missing_checksum` | warn | 完成的导出缺 `sha256`。 |

## 7. `core.activity_events` v2

| 列 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | uuid | 是 | 服务端生成。 |
| `schema_version` | text | 是 | `1.0` 或 `2.0`；v2 必须带 `client_ts`。 |
| `module_id` | text | 是 | `listening/speaking/reading/writing/guidance/subtitles/research`。 |
| `session_id` | uuid | 是 | 学习会话；缺失为 block 级质量问题。 |
| `anonymous_id` | uuid | 否 | 旧版匿名标识，**不进入研究导出**。 |
| `client_event_id` | text | 是 | 客户端幂等键；同模块内重复投递按已接受计数。 |
| `event_type` | text | 是 | 模块事件名。 |
| `experiment_id` / `variant` | text | 否 | 实验曝光上下文。 |
| `content_item_id` / `annotation_id` | text | 否 | 内容/标注锚点，用于孤儿检查。 |
| `model_version` | text | 否 | 产生事件的模型/规则版本。 |
| `payload` | jsonb | 是 | 事件负载，导出为 JSON 字符串。 |
| `created_at` | timestamptz | 是 | 服务端接收时间。 |
| `research_id` | text | 否 | 伪匿名主体；缺失率受质量监控。 |
| `client_ts` | timestamptz | v2 必填 | 客户端发生时间；用于时钟偏移检查。 |

`listening.events`、`listening.sessions`、`speaking.attempts` 增加 `research_id` 列与索引；原始音频不进入研究面。

## 8. 导出数据集（Parquet + DuckDB）

CLI：`python scripts/research_export.py --start YYYY-MM-DD --end YYYY-MM-DD [--module ...] [--record]`。只读连接强制 `SET TRANSACTION READ ONLY`，非 loopback 数据库默认拒绝（除非显式设置 `RESEARCH_EXPORT_ALLOW_REMOTE=1`）。输出目录含 7 个 Parquet、`manifest.json`、`views.sql`、`research.duckdb`。

| dataset | 行粒度 | 主要列 |
| --- | --- | --- |
| `events` | 事件 | `event_id, event_date, created_at, client_ts, schema_version, module_id, event_type, session_id, research_id, experiment_id, variant, content_item_id, annotation_id, model_version, payload` |
| `listening_events` | 听力事件 | `event_id, event_date, created_at, client_ts, session_id, research_id, event_type, segment_id, alignment_unit_id, level, position_ms, start_ms, end_ms, playback_rate, loop_count, subtitle_mode, level_mode, reason_code, payload` |
| `speaking_attempts` | 口语尝试 | `attempt_id, attempt_date, created_at, research_id, level, target_unit_id, direction, playback_rate, duration_ms, status, overall_score, confidence, rubric_version, model_version, feature_version, feedback_version, experiment_id, variant, retention` |
| `assessments` | 测评 | `id, research_id, module, kind, instrument, instrument_version, status, scheduled_for, started_at, completed_at, score, max_score, created_at` |
| `outcomes` | 结果 | `id, research_id, assessment_id, module, metric_key, value, unit, window_start, window_end, observed_at, source` |
| `metric_snapshots` | 指标快照 | `metric_key, period, period_start, module, dimension_key, value, numerator, denominator, sample_size, ci_low, ci_high, ci_method, status, dimensions, computed_at` |
| `consent_summary` | 日 × 动作 × 保留期聚合 | `day, action, retention_days, actions, subjects`（无主体 ID） |

说明：`speaking_attempts.level` 来自 `speaking.segments.level`，表示目标粒度（word/phrase/sentence），不是学习者 CEFR 等级；跨等级公平性需要后续把学习者等级写入研究面。

导出约束：

- 只导出 `research.consented_subjects` 中的 `research_id`；`consent_summary` 不含 ID。
- `manifest.json` 记录 `masked: true`、`pii_included: false`、每个文件的 SHA-256 与行数；分析脚本（`scripts/research_baseline.py`）先校验 manifest 与校验和再计算。
- DuckDB 内 `data_dictionary` 表列出 7 个数据集说明；视图名与数据集同名。

## 9. 保留与删除

- `retention_days` 随同意记录保存；`consented_subjects` 在 `effective_at + retention_days` 后自动排除。
- 撤回/退出后不再进入新导出；已生成导出文件由运维按导出清单与保留期清理，`data_exports` 保留元数据用于审计。
- `research.subjects` 在无同意记录时可删除；存在同意流水的主体因 append-only 触发器不可级联删除，这是有意的审计约束。

## 10. 权限边界

- 研究 API 写接口要求登录或匿名主体；管理端读接口要求 `users.role = 'admin'`。
- 管理看板与质量报告返回聚合值，不返回 `research_id`、`anonymous_id`、`user_id` 或邮箱。
- 数据库账号：应用账号可写 `research`；分析导出使用只读事务；R0 不引入生产写库的分析任务。
