# R0 说明：测量底座

- 版本：v0.4.0 / R0
- 日期：2026-12-06
- 范围：研究 schema、指标字典、事件 v2、同意中心、质量检查、Parquet/DuckDB 导出、实验分配、基线看板、测试与文档
- 关联：[指标字典](metric-dictionary.md)、[数据字典](data-dictionary.md)、[同意流程](consent-flow.md)、[ADR 0016](../adr/0016-research-measurement-foundation.md)

## 1. 交付清单

| 层 | 交付 |
| --- | --- |
| 数据库 | 迁移 `0006_research_foundation.py`：`research` schema 16 表 + 3 视图；`core.activity_events` 增加 `research_id/client_ts`；`listening.sessions/events`、`speaking.attempts` 增加 `research_id` 与索引。 |
| 指标 | 12 个版本化定义（1 北极星 / 6 模块 / 5 护栏），每项含公式、分子/分母、窗口、缺失策略、SQL；8 个 active，4 个 draft。 |
| API | `/api/v1/research/*`：capabilities、metrics、consent、flags、exposures、assessments、outcomes、admin overview/quality/flags/experiments/findings/snapshots/exports。 |
| 事件 | schema v2 必填 `client_ts`；300s 时钟偏移阈值；`ingest_counters` 记录 accepted/duplicates/rejected；13 项每日质量检查。 |
| 同意 | 匿名优先同意中心；opt-in/opt-out/withdraw/retention；PII vault；`research_id` 与账号/匿名映射；导出只含当前同意且不早于同意时间的数据。 |
| 实验 | SHA-256 确定性分桶、加权变体、流量比例、幂等 assignment/exposure、flag 读写；首个 flag `speaking.reverse` 替代 `VITE_SPEAKING_REVERSE`。 |
| 导出 | `scripts/research_export.py` 只读、默认脱敏、7 个 Parquet、manifest SHA-256、DuckDB 视图与 `data_dictionary`、`--record` 元数据。 |
| 基线 | `scripts/research_baseline.py`：manifest/校验和验证、口语尝试分布、听力漏斗、覆盖与限制；输出 `baseline.json` / `baseline.md`。 |
| 前端 | 第 7 个支撑模块 `research`：同意中心与管理看板；研究看板含事件量、模块使用、质量、同意率、实验曝光、指标快照、导出与证据卡。 |
| 文档 | 指标字典、数据字典、同意流程、R0 说明、ADR 0016。 |

## 2. 指标字典摘要

- **北极星**：`north_star.delayed_retention_gain_per_hour` = `sum(delayed_score - pre_score) / sum(study_hours)`。
  - 90 天滚动 cohort，以快照周期结束日为锚；
  - delayed 必须发生在 pre 完成后 21–35 天；`post` 不能替代 delayed；
  - 学习小时来自结束的听力/口语会话，单次 1 分钟–4 小时；
  - 至少 0.5 学习小时，pre/delayed 必须成对；
  - 得分统一换算为 0–100。
- **模块**：听力理解增益、口语相似度、口语流利度、阅读理解、写作质量、引导有用率。
- **护栏**：退出率、认知负荷、跨层级公平性差距、隐私投诉率、研究同意率。
- **状态**：`draft` 仅登记，不生成快照；`active` 生成快照。当前 4 个 draft：听力理解增益、认知负荷、公平性差距、隐私投诉率。
- **快照**：按日/周写入 `metric_snapshots`，`sample_size=0` 或 value 为空时写 `insufficient_data`，仍保留一行供看板展示。
- **边界**：R0 不写置信区间、不做显著性检验、不做因果推断。

## 3. 数据质量基线（开发库，2026-12-06）

检查命令：`POST /api/v1/research/admin/quality/run`（管理员）。结果 **10 pass / 2 warn / 1 fail**。

| 检查 | 结果 | 观测 |
| --- | --- | --- |
| `events.volume` | pass | 73 条核心事件 |
| `events.missing_research_id` | **fail** | 65 / 73（89.04%）缺失 |
| `events.missing_session` | pass | 0 |
| `events.invalid_schema` | pass | 0 |
| `events.clock_skew` | pass | 0，阈值 300s |
| `events.v2_missing_client_ts` | pass | 0 |
| `events.orphan_content` | warn | 6 个 UUID 形态内容 ID 不在内容表 |
| `events.orphan_annotation` | warn | 8 个 UUID 形态标注 ID 不在标注表 |
| `events.duplicate_attempts` | pass | 0 / 40 |
| `events.volume_outlier` | pass | 历史不足 3 天，跳过比较 |
| `consent.policy_metadata` | pass | 4 个动作均有版本 |
| `consent.withdrawal_spike` | pass | 0 |
| `exports.missing_checksum` | pass | 0 |

结论：

- 缺失 `research_id` 是**接入前的历史事件**造成的，不是新写入路径的问题；新口语事件带 `research_id` 的 8 条全部有效。
- 孤儿内容/标注来自早期演示/测试数据；它们不阻断 R0，但提示内容 ID 需要统一校验。
- 重复率、时钟偏移与 schema 均通过，说明 v2 写入路径健康。

## 4. 指标快照（开发库，2026-12-06 daily）

| 指标 | 值 | 样本 | 状态 |
| --- | --- | --- | --- |
| `speaking.fluency` | 82.71 | 16 | ok |
| `speaking.similarity` | 82.65 | 16 | ok |
| `guardrail.exit_rate` | 0.3846 | 26 | ok |
| `guidance.helpfulness` | 1.0 | 1 | ok |
| `platform.consent_rate` | 1.0 | 4 | ok |
| `north_star.delayed_retention_gain_per_hour` | — | 0 | insufficient_data |
| `reading.comprehension` | — | 0 | insufficient_data |
| `writing.quality` | — | 0 | insufficient_data |

北极星为 `insufficient_data` 的原因：演示会话时长短于 1 分钟、累计学习小时 < 0.5，且延迟测评虽已构造但未达到学习小时门槛。这是 R0 的预期状态，不是计算错误。

## 5. 导出与基线（`research_exports/r0-2026-12-06`）

导出命令：

```bash
python scripts/research_export.py \
  --start 2026-12-06 --end 2026-12-06 \
  --out research_exports/r0-2026-12-06 --record
python scripts/research_baseline.py --exports research_exports/r0-2026-12-06
```

行数：

| dataset | rows |
| --- | --- |
| events | 8 |
| listening_events | 40 |
| speaking_attempts | 8 |
| assessments | 8 |
| outcomes | 4 |
| metric_snapshots | 8 |
| consent_summary | 1 |

基线结果：

- 口语：4 名学习者、8 次尝试、1 个目标；均分 100.0、中位 100.0；每人 2 次；重复尝试占比 1.0；全部落在 90–100 段；目标层级均为 `sentence`。
- 听力漏斗：4 个会话，`session_start → preview_open → preview_complete → play → sentence_complete → loop_complete → session_end` 全部 4/4（100%）。
- 覆盖：manifest `masked=true`、`pii_included=false`，7 个数据集校验和全部匹配。
- 说明：该数据集是**通过公开 API 创建的 4 名演示学习者 + 既有开发数据**，不是生产数据；分数集中在 100 是因为演示特征取自参考音频的轻微缩放，仅用于验证链路，不代表学习效果。

## 6. 验证结果

| 项 | 结果 |
| --- | --- |
| 后端测试 | `172 passed`（基线 163 + 研究 9）；覆盖 82.0% |
| 前端单测 | `44 passed`（基线 41 + flag 3） |
| 前端构建 | `tsc --noEmit && vite build` 通过（70 modules） |
| Ruff | `All checks passed!` |
| 健康检查 | `make health` 16/16 PASS；mutation 78.8%；checker 7/7；confidence 49/100（Medium，E4=NONE） |
| 截图 | `artifacts/v0.4/r0-consent-center.png`、`r0-consent-center-mobile.png`、`r0-admin-dashboard.png` |

## 7. 风险与未完成项

1. **历史数据无 `research_id`**：接入前的 65 条核心事件无法进入研究面；质量检查会持续 fail，直到 7 天窗口滚出或做一次性回填（R0 不做回填）。
2. **测试库合成主体累积**：`research.consents` append-only，测试创建的主体无法级联删除；测试库会保留合成同意记录。生产不受影响。
3. **导出回溯范围**：导出按当前同意与同意生效时间过滤，但不追溯删除已生成的 Parquet；需运维按 `data_exports` 清单执行保留期清理。
4. **北极星样本门槛高**：21–35 天延迟测评 + ≥0.5 学习小时意味着早期长期 `insufficient_data`；需要真实学习周期才能得到首个非空值。
5. **公平性层级**：`speaking_attempts.level` 是目标层级（word/phrase/sentence），不是 CEFR 等级；跨语言/等级公平性需要后续把学习者等级写入研究面。
6. **指标状态**：4 个 draft 指标有 SQL 但未启用快照；需要仪器或校准后再提升为 active。
7. **无因果/自适应**：R0 只提供描述性基线与实验分配，不提供效应估计、显著性、序贯检验或自动策略切换。
8. **管理员边界**：管理看板依赖 `users.role='admin'`；R0 没有独立的研究员角色与细粒度权限。
