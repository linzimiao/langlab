# R0 指标字典

本字典是 v0.4 R0 测量底座的唯一口径来源。定义存放在
`research.metric_definitions`，API `GET /api/v1/research/metrics` 直接读取同一行；
文档与数据库若不一致，以迁移 `0006_research_foundation` 和数据库为准，并在下一次迁移中修正版本号。

- 版本：`1.0`（策略版本 `r0-1.0`）
- 状态：`active` 可生成快照，`draft` 仅登记、需校准后再启用
- 方向：`higher_better` / `lower_better`
- 每个指标都有 `formula`、`numerator`、`denominator`、`observation_window`、
  `missing_policy`、`unit`、`owner` 和可执行 SQL
- 快照通过 `POST /api/v1/research/admin/snapshots/compute` 计算，按
  `(metric_key, period, period_start, module, dimension_key)` 幂等 upsert

## 北极星：每学习小时带来的延迟保持增益

`north_star.delayed_retention_gain_per_hour`

**定义**：同一学习者的标准化延迟测评得分减去标准化前测得分，求和后除以同期有效学习小时数。

```text
sum(delayed_score - pre_score) / sum(study_hours)
```

- 标准化：`score / max_score * 100`，只接受 `status=completed`、`score` 非空、`max_score>0`
- 配对：同一 `research_id` 的 `pre` 与 `delayed` 测评；延迟测评必须落在 pre 完成日后的第 21–35 天
- 队列：以快照周期结束日 `:end` 为终点向前滚动 90 天
- 学习小时：`listening.sessions` 与 `speaking.sessions` 中已结束、单次持续 1 分钟–4 小时的会话；
  同一队列窗口内按主体求和
- 分母：仅统计完成有效配对且累计学习 ≥ 0.5 小时的主体；不足 0.5 小时的主体整对排除
- 缺失：缺 pre、缺 delayed、延迟窗口不符、分数为空或时长不足均不插补；返回 `sample_size` 为有效配对数
- 单位：`points_per_hour`；方向：越高越好
- 快照为描述性指标，R0 不据此做因果解释

SQL 位于数据库 `metric_definitions.sql`，关键片段：

```sql
WITH pre AS (
    SELECT research_id, min(completed_at) AS pre_at,
           max(score / NULLIF(max_score, 0) * 100) AS pre_score
    FROM research.assessments
    WHERE kind = 'pre' AND status = 'completed'
      AND completed_at >= CAST(:end AS timestamptz) - interval '90 days'
      AND completed_at < CAST(:end AS timestamptz)
    GROUP BY research_id
), delayed AS (
    SELECT research_id, max(completed_at) AS delayed_at,
           max(score / NULLIF(max_score, 0) * 100) AS delayed_score
    FROM research.assessments
    WHERE kind = 'delayed' AND status = 'completed'
      AND completed_at >= CAST(:end AS timestamptz) - interval '90 days'
      AND completed_at < CAST(:end AS timestamptz)
    GROUP BY research_id
), gain AS (
    SELECT pre.research_id, delayed.delayed_score - pre.pre_score AS gain
    FROM pre JOIN delayed USING (research_id)
    WHERE delayed.delayed_at BETWEEN pre.pre_at + interval '21 days'
                                 AND pre.pre_at + interval '35 days'
)
SELECT sum(gain.gain) / NULLIF(sum(hours.hours), 0) AS value,
       sum(gain.gain) AS numerator, sum(hours.hours) AS denominator,
       count(*)::int AS sample_size
FROM gain JOIN hours USING (research_id)
WHERE hours.hours >= 0.5;
```

## 模块指标

| key | 名称 | 公式 | 分子 / 分母 | 窗口 | 缺失处理 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `listening.comprehension_gain` | 听力理解增益 | `mean(post_accuracy - pre_accuracy)` | `sum(post-pre)` / `count(paired learners)` | 14 天配对；UTC 日切分 | 缺 pre/post 排除；instrument_version 不一致不配对 | draft |
| `speaking.similarity` | 口语相似度 | `mean(overall_score)` | `sum(overall_score)` / `count(scored attempts)` | UTC 自然日/周；仅 `status=scored` | 未评分排除；低置信度计入但单独报告 | active |
| `speaking.fluency` | 口语流利度 | `mean(fluency score)` | `sum(fluency)` / `count(dimension rows)` | UTC 自然日/周 | 无 fluency 维度排除；sample_size 为维度行数 | active |
| `reading.comprehension` | 阅读理解 | `mean(comprehension * 100)` | `sum(comprehension*100)` / `count(completed sessions)` | `ended_at` UTC 日/周 | 未完成或空值排除 | active |
| `writing.quality` | 写作质量 | `mean(score)` | `sum(score)` / `count(scored submissions)` | `submitted_at` UTC 日/周 | 草稿或未评分排除 | active |
| `guidance.helpfulness` | 引导有用率 | `accept / (accept + dismiss)` | `count(accept)` / `count(accept,dismiss)` | 动作创建时间 UTC 日/周 | retry/skip 不进分母；无动作则 insufficient_data | active |

## 护栏指标

| key | 名称 | 公式 | 窗口 | 缺失处理 | 状态 |
| --- | --- | --- | --- | --- | --- |
| `guardrail.exit_rate` | 退出率 | `early_exits / started_sessions`，早退 = 30 秒内结束 | `started_at` UTC 日/周 | 未结束会话不进分子但进分母 | active |
| `guardrail.cognitive_load` | 认知负荷 | `mean(self_rating)`（1–5，越高越轻松） | 动作创建时间 UTC 日/周 | 仅显式 self_rate；不插补 | draft |
| `guardrail.fairness_gap` | 公平性差距 | `max(level_mean) - min(level_mean)` | 7 天滚动；每层 ≥5 次已评分尝试 | 样本不足层级不参与极差，明细报告排除层级 | draft |
| `guardrail.privacy_complaints` | 隐私投诉率 | `withdrawals / consenting_subjects * 1000` | 同意记录创建时间 UTC 日/周 | 只计显式 withdraw；opt_out 单列 | draft |
| `platform.consent_rate` | 研究同意率 | `opted_in / subjects_with_consent` | 当前状态 | 从未打开同意中心不进分母；分母 0 返回 insufficient_data | active |

## 公平性口径的边界

R0 的 `guardrail.fairness_gap` 使用口语难度层级（word/chunk/sentence/phenomenon）作为分组维度，
这是最小可用代理，不等同于语言、地区或母语公平性。R1 若扩展分组，必须新增维度键
`dimension_key`（例如 `language`、`level`）并保留历史快照，不覆盖旧口径。

## 快照与置信区间

- `metric_snapshots` 保存 `value`、`numerator`、`denominator`、`sample_size`、`ci_low`、`ci_high`、
  `ci_method`、`status` 和 `dimensions`
- 目前只有口语相似度、口语流利度、阅读理解、写作质量计算正态近似 95% CI；
  比例型指标暂不计算 CI，`ci_method` 为空
- `sample_size=0` 或 `value` 为空时快照状态为 `insufficient_data`，仍保留一行便于看板展示
- 删除或撤回同意的 subject 不会删除历史快照；导出和看板按当前同意集过滤明细

## 变更流程

1. 新口径先以 `draft` 写入迁移并补充本文件
2. 加一个使用固定样本的 SQL 测试或离线 DuckDB 校验
3. 校准后改为 `active`，提升 `version`，保留旧快照
4. 任何分母或窗口变化必须在 `r0-notes.md` 或后续 ADR 中记录
