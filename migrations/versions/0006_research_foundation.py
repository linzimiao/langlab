"""Research measurement foundation: metrics, experiments, consent, quality, exports.

Revision ID: 0006_research_foundation
Revises: 0005_speaking_scoring
Create Date: 2026-12-06

R0 is deliberately additive. ``public`` keeps exactly 35 application tables;
the research layer lives in its own schema and only links to learning data by
pseudonymous ``research_id``. Raw email and other direct identifiers live in an
encrypted vault table that is never part of an export.
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import text

revision = "0006_research_foundation"
down_revision = "0005_speaking_scoring"

METRICS = [
    {
        "key": "north_star.delayed_retention_gain_per_hour",
        "name": "每学习小时带来的延迟保持增益",
        "description": (
            "同一学习者在学习前测评与延迟测评之间的标准化得分增益，"
            "除以该学习者记录到的有效学习小时数。"
        ),
        "module": "platform",
        "kind": "north_star",
        "formula": "sum(delayed_score - pre_score) / sum(study_hours)",
        "numerator": "sum(delayed_score - pre_score)",
        "denominator": "sum(study_hours)",
        "window": "以快照周期结束日为终点的 90 天滚动队列；延迟测评相对 pre 完成日的第 21–35 天；单次学习时长 1 分钟–4 小时",
        "missing_policy": (
            "仅纳入 pre 与 delayed 测评配对、延迟测评落在 pre 后 21–35 天、"
            "且累计学习 ≥ 0.5 小时的学习者；缺失任一测评或时长不足者排除，"
            "并报告 effective sample_size"
        ),
        "unit": "points_per_hour",
        "direction": "higher_better",
        "version": "1.0",
        "owner": "research",
        "status": "active",
        "sql": """
            WITH pre AS (
                SELECT research_id,
                       min(completed_at) AS pre_at,
                       max(score / NULLIF(max_score, 0) * 100) AS pre_score
                FROM research.assessments
                WHERE kind = 'pre' AND status = 'completed'
                  AND score IS NOT NULL AND max_score > 0
                  AND completed_at >= CAST(:end AS timestamptz) - interval '90 days'
                  AND completed_at < CAST(:end AS timestamptz)
                GROUP BY research_id
            ),
            delayed AS (
                SELECT research_id,
                       max(completed_at) AS delayed_at,
                       max(score / NULLIF(max_score, 0) * 100) AS delayed_score
                FROM research.assessments
                WHERE kind = 'delayed' AND status = 'completed'
                  AND score IS NOT NULL AND max_score > 0
                  AND completed_at >= CAST(:end AS timestamptz) - interval '90 days'
                  AND completed_at < CAST(:end AS timestamptz)
                GROUP BY research_id
            ),
            gain AS (
                SELECT pre.research_id, delayed.delayed_score - pre.pre_score AS gain
                FROM pre JOIN delayed USING (research_id)
                WHERE delayed.delayed_at BETWEEN pre.pre_at + interval '21 days'
                                             AND pre.pre_at + interval '35 days'
            ),
            hours AS (
                SELECT research_id, sum(hours) AS hours FROM (
                    SELECT research_id,
                           extract(epoch FROM (ended_at - started_at)) / 3600.0 AS hours
                    FROM listening.sessions
                    WHERE research_id IS NOT NULL AND ended_at IS NOT NULL
                      AND started_at >= CAST(:end AS timestamptz) - interval '90 days'
                      AND started_at < CAST(:end AS timestamptz)
                      AND ended_at - started_at BETWEEN interval '1 minute' AND interval '4 hours'
                    UNION ALL
                    SELECT research_id,
                           extract(epoch FROM (ended_at - started_at)) / 3600.0 AS hours
                    FROM speaking.sessions
                    WHERE research_id IS NOT NULL AND ended_at IS NOT NULL
                      AND started_at >= CAST(:end AS timestamptz) - interval '90 days'
                      AND started_at < CAST(:end AS timestamptz)
                      AND ended_at - started_at BETWEEN interval '1 minute' AND interval '4 hours'
                ) session_hours
                GROUP BY research_id
            )
            SELECT sum(gain.gain) / NULLIF(sum(hours.hours), 0) AS value,
                   sum(gain.gain) AS numerator,
                   sum(hours.hours) AS denominator,
                   count(*)::int AS sample_size,
                   NULL::numeric AS ci_low,
                   NULL::numeric AS ci_high
            FROM gain JOIN hours USING (research_id)
            WHERE hours.hours >= 0.5
        """,
    },
    {
        "key": "listening.comprehension_gain",
        "name": "听力理解增益",
        "description": "同一学习者听力 pre/post 测评的标准化得分差，按完成配对的学习者取均值。",
        "module": "listening",
        "kind": "module",
        "formula": "mean(post_accuracy - pre_accuracy)",
        "numerator": "sum(post_accuracy - pre_accuracy)",
        "denominator": "count(paired learners)",
        "window": "14 天配对窗口；测评完成时间按 UTC 日切分",
        "missing_policy": "缺少 pre 或 post 的学习者排除；instrument_version 不一致的测评不配对",
        "unit": "points",
        "direction": "higher_better",
        "version": "1.0",
        "owner": "listening",
        "status": "draft",
        "sql": """
            WITH paired AS (
                SELECT research_id, instrument_version,
                       max(CASE WHEN kind = 'pre' THEN score / NULLIF(max_score, 0) * 100 END) AS pre_score,
                       max(CASE WHEN kind = 'post' THEN score / NULLIF(max_score, 0) * 100 END) AS post_score
                FROM research.assessments
                WHERE module = 'listening' AND status = 'completed'
                  AND score IS NOT NULL AND max_score > 0
                  AND completed_at >= :start AND completed_at < :end
                GROUP BY research_id, instrument_version
            )
            SELECT avg(post_score - pre_score) AS value,
                   sum(post_score - pre_score) AS numerator,
                   count(*)::numeric AS denominator,
                   count(*)::int AS sample_size,
                   NULL::numeric AS ci_low,
                   NULL::numeric AS ci_high
            FROM paired
            WHERE pre_score IS NOT NULL AND post_score IS NOT NULL
        """,
    },
    {
        "key": "speaking.similarity",
        "name": "口语相似度",
        "description": "已评分口语尝试的总体相似度均值（0–100）。",
        "module": "speaking",
        "kind": "module",
        "formula": "mean(overall_score)",
        "numerator": "sum(overall_score)",
        "denominator": "count(scored attempts)",
        "window": "按自然日/周聚合；仅纳入 status=scored 的尝试",
        "missing_policy": "未评分、失败或低置信度尝试仍计入均值但单独报告 low_confidence 比例",
        "unit": "score_0_100",
        "direction": "higher_better",
        "version": "1.0",
        "owner": "speaking",
        "status": "active",
        "sql": """
            SELECT avg(overall_score) AS value,
                   sum(overall_score) AS numerator,
                   count(*)::numeric AS denominator,
                   count(*)::int AS sample_size,
                   avg(overall_score) - 1.96 * stddev_samp(overall_score) / sqrt(count(*)) AS ci_low,
                   avg(overall_score) + 1.96 * stddev_samp(overall_score) / sqrt(count(*)) AS ci_high
            FROM speaking.attempts
            WHERE status = 'scored' AND overall_score IS NOT NULL
              AND created_at >= :start AND created_at < :end
        """,
    },
    {
        "key": "speaking.fluency",
        "name": "口语流利度",
        "description": "口语评分中 fluency 维度的均值（0–100）。",
        "module": "speaking",
        "kind": "module",
        "formula": "mean(attempt_scores.score WHERE dimension='fluency')",
        "numerator": "sum(fluency score)",
        "denominator": "count(fluency dimension rows)",
        "window": "按自然日/周聚合",
        "missing_policy": "没有 fluency 维度的尝试排除；sample_size 为维度行数而非尝试数",
        "unit": "score_0_100",
        "direction": "higher_better",
        "version": "1.0",
        "owner": "speaking",
        "status": "active",
        "sql": """
            SELECT avg(s.score) AS value,
                   sum(s.score) AS numerator,
                   count(*)::numeric AS denominator,
                   count(*)::int AS sample_size,
                   avg(s.score) - 1.96 * stddev_samp(s.score) / sqrt(count(*)) AS ci_low,
                   avg(s.score) + 1.96 * stddev_samp(s.score) / sqrt(count(*)) AS ci_high
            FROM speaking.attempt_scores s
            JOIN speaking.attempts a ON a.id = s.attempt_id
            WHERE s.dimension = 'fluency' AND a.status = 'scored'
              AND a.created_at >= :start AND a.created_at < :end
        """,
    },
    {
        "key": "reading.comprehension",
        "name": "阅读理解",
        "description": "完成阅读会话的理解题得分均值，统一换算到 0–100。",
        "module": "reading",
        "kind": "module",
        "formula": "mean(comprehension * 100)",
        "numerator": "sum(comprehension * 100)",
        "denominator": "count(completed sessions)",
        "window": "按 ended_at 的 UTC 自然日/周聚合",
        "missing_policy": "未完成或 comprehension 为空的会话排除",
        "unit": "score_0_100",
        "direction": "higher_better",
        "version": "1.0",
        "owner": "reading",
        "status": "active",
        "sql": """
            SELECT avg(comprehension * 100) AS value,
                   sum(comprehension * 100) AS numerator,
                   count(*)::numeric AS denominator,
                   count(*)::int AS sample_size,
                   avg(comprehension * 100) - 1.96 * stddev_samp(comprehension * 100) / sqrt(count(*)) AS ci_low,
                   avg(comprehension * 100) + 1.96 * stddev_samp(comprehension * 100) / sqrt(count(*)) AS ci_high
            FROM reading.sessions
            WHERE status = 'completed' AND comprehension IS NOT NULL
              AND ended_at >= :start AND ended_at < :end
        """,
    },
    {
        "key": "writing.quality",
        "name": "写作质量",
        "description": "已提交作文的评分均值（0–100）。",
        "module": "writing",
        "kind": "module",
        "formula": "mean(score)",
        "numerator": "sum(score)",
        "denominator": "count(scored submissions)",
        "window": "按 submitted_at 的 UTC 自然日/周聚合",
        "missing_policy": "未评分或草稿状态的提交排除",
        "unit": "score_0_100",
        "direction": "higher_better",
        "version": "1.0",
        "owner": "writing",
        "status": "active",
        "sql": """
            SELECT avg(score) AS value,
                   sum(score) AS numerator,
                   count(*)::numeric AS denominator,
                   count(*)::int AS sample_size,
                   avg(score) - 1.96 * stddev_samp(score) / sqrt(count(*)) AS ci_low,
                   avg(score) + 1.96 * stddev_samp(score) / sqrt(count(*)) AS ci_high
            FROM writing.submissions
            WHERE score IS NOT NULL AND status IN ('submitted', 'scored')
              AND submitted_at >= :start AND submitted_at < :end
        """,
    },
    {
        "key": "guidance.helpfulness",
        "name": "引导有用率",
        "description": "反馈动作中 accept 占 accept+dismiss 的比例，作为引导有用性的行为代理。",
        "module": "guidance",
        "kind": "module",
        "formula": "accept_actions / (accept_actions + dismiss_actions)",
        "numerator": "count(action='accept')",
        "denominator": "count(action IN ('accept','dismiss'))",
        "window": "按动作创建时间的 UTC 自然日/周聚合",
        "missing_policy": "只统计明确的 accept/dismiss；retry/skip 不计入分母",
        "unit": "ratio",
        "direction": "higher_better",
        "version": "1.0",
        "owner": "guidance",
        "status": "active",
        "sql": """
            SELECT count(*) FILTER (WHERE action = 'accept')::numeric
                       / NULLIF(count(*), 0) AS value,
                   count(*) FILTER (WHERE action = 'accept')::numeric AS numerator,
                   count(*)::numeric AS denominator,
                   count(*)::int AS sample_size,
                   NULL::numeric AS ci_low,
                   NULL::numeric AS ci_high
            FROM speaking.attempt_actions
            WHERE action IN ('accept', 'dismiss')
              AND created_at >= :start AND created_at < :end
        """,
    },
    {
        "key": "guardrail.exit_rate",
        "name": "退出率",
        "description": "开始后 30 秒内结束的听力会话占比，用于发现体验或认知负荷问题。",
        "module": "platform",
        "kind": "guardrail",
        "formula": "early_exits / started_sessions",
        "numerator": "count(ended_at - started_at < 30s)",
        "denominator": "count(started sessions)",
        "window": "按 started_at 的 UTC 自然日/周聚合",
        "missing_policy": "未结束会话不计入分子，但计入分母；删除账号的会话按当时 owner 保留",
        "unit": "ratio",
        "direction": "lower_better",
        "version": "1.0",
        "owner": "research",
        "status": "active",
        "sql": """
            SELECT count(*) FILTER (
                       WHERE ended_at IS NOT NULL AND ended_at - started_at < interval '30 seconds'
                   )::numeric / NULLIF(count(*), 0) AS value,
                   count(*) FILTER (
                       WHERE ended_at IS NOT NULL AND ended_at - started_at < interval '30 seconds'
                   )::numeric AS numerator,
                   count(*)::numeric AS denominator,
                   count(*)::int AS sample_size,
                   NULL::numeric AS ci_low,
                   NULL::numeric AS ci_high
            FROM listening.sessions
            WHERE started_at >= :start AND started_at < :end
        """,
    },
    {
        "key": "guardrail.cognitive_load",
        "name": "认知负荷",
        "description": "口语练习后自评的认知负荷代理值（1–5，越高越轻松），需单独问卷校准。",
        "module": "platform",
        "kind": "guardrail",
        "formula": "mean(self_rating)",
        "numerator": "sum(self_rating)",
        "denominator": "count(self_rate actions)",
        "window": "按动作创建时间的 UTC 自然日/周聚合",
        "missing_policy": "只有显式 self_rate 动作进入；未自评不插补",
        "unit": "score_1_5",
        "direction": "higher_better",
        "version": "1.0",
        "owner": "research",
        "status": "draft",
        "sql": """
            SELECT avg(self_rating) AS value,
                   sum(self_rating)::numeric AS numerator,
                   count(*)::numeric AS denominator,
                   count(*)::int AS sample_size,
                   NULL::numeric AS ci_low,
                   NULL::numeric AS ci_high
            FROM speaking.attempt_actions
            WHERE action = 'self_rate' AND self_rating IS NOT NULL
              AND created_at >= :start AND created_at < :end
        """,
    },
    {
        "key": "guardrail.fairness_gap",
        "name": "公平性差距",
        "description": "不同口语难度层级平均相似度的最大值与最小值之差；越小越公平。",
        "module": "platform",
        "kind": "guardrail",
        "formula": "max(level_mean) - min(level_mean)",
        "numerator": "max(level_mean)",
        "denominator": "min(level_mean)",
        "window": "7 天滚动；每个层级至少 5 次已评分尝试才纳入",
        "missing_policy": "样本不足的层级不参与极差计算，并在明细中报告被排除层级",
        "unit": "score_points",
        "direction": "lower_better",
        "version": "1.0",
        "owner": "research",
        "status": "draft",
        "sql": """
            WITH scored AS (
                SELECT sg.level, a.overall_score
                FROM speaking.attempts a
                JOIN speaking.segments sg ON sg.id = a.target_id
                WHERE a.status = 'scored' AND a.overall_score IS NOT NULL
                  AND a.created_at >= :start AND a.created_at < :end
            ), agg AS (
                SELECT level, avg(overall_score) AS avg_score, count(*) AS n
                FROM scored GROUP BY level HAVING count(*) >= 5
            )
            SELECT max(avg_score) - min(avg_score) AS value,
                   max(avg_score) AS numerator,
                   min(avg_score) AS denominator,
                   coalesce(sum(n), 0)::int AS sample_size,
                   NULL::numeric AS ci_low,
                   NULL::numeric AS ci_high
            FROM agg
        """,
    },
    {
        "key": "guardrail.privacy_complaints",
        "name": "隐私投诉率",
        "description": "每 1000 名有同意记录的学习者中撤回同意的数量，作为隐私投诉代理。",
        "module": "platform",
        "kind": "guardrail",
        "formula": "withdrawals / consenting_subjects * 1000",
        "numerator": "count(action='withdraw')",
        "denominator": "count(distinct subject with any consent) * 1000",
        "window": "按 consent created_at 的 UTC 自然日/周聚合",
        "missing_policy": "只统计显式 withdraw；opt_out 不计入投诉，但会在同意面板单独展示",
        "unit": "per_1000",
        "direction": "lower_better",
        "version": "1.0",
        "owner": "research",
        "status": "draft",
        "sql": """
            WITH period AS (
                SELECT * FROM research.consents
                WHERE created_at >= :start AND created_at < :end
            ), population AS (
                SELECT count(DISTINCT subject_id)::numeric AS subjects
                FROM research.consents
            )
            SELECT (SELECT count(*) FROM period WHERE action = 'withdraw')::numeric
                       / NULLIF((SELECT subjects FROM population) * 1000, 0) AS value,
                   (SELECT count(*) FROM period WHERE action = 'withdraw')::numeric AS numerator,
                   (SELECT subjects FROM population) * 1000 AS denominator,
                   (SELECT count(DISTINCT subject_id) FROM research.consents)::int AS sample_size,
                   NULL::numeric AS ci_low,
                   NULL::numeric AS ci_high
        """,
    },
    {
        "key": "platform.consent_rate",
        "name": "研究同意率",
        "description": "当前 opted_in 的研究主体占所有有同意记录主体的比例。",
        "module": "platform",
        "kind": "guardrail",
        "formula": "opted_in_subjects / subjects_with_consent",
        "numerator": "count(consented_subjects)",
        "denominator": "count(subjects with any consent)",
        "window": "截至快照时间的当前状态",
        "missing_policy": "从未打开同意中心的主体不进入分母；分母为 0 时返回 insufficient_data",
        "unit": "ratio",
        "direction": "higher_better",
        "version": "1.0",
        "owner": "research",
        "status": "active",
        "sql": """
            SELECT (SELECT count(*) FROM research.consented_subjects)::numeric
                       / NULLIF((SELECT count(*) FROM research.current_consents), 0) AS value,
                   (SELECT count(*) FROM research.consented_subjects)::numeric AS numerator,
                   (SELECT count(*) FROM research.current_consents)::numeric AS denominator,
                   (SELECT count(*) FROM research.current_consents)::int AS sample_size,
                   NULL::numeric AS ci_low,
                   NULL::numeric AS ci_high
        """,
    },
]


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS research")

    op.execute(
        """
        CREATE TABLE research.subjects (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            research_id     text NOT NULL UNIQUE
                            CHECK (research_id ~ '^rs_[0-9a-f]{32}$'),
            user_id         uuid UNIQUE REFERENCES users(id) ON DELETE SET NULL,
            anonymous_id    uuid UNIQUE,
            created_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_research_subjects_created "
        "ON research.subjects(created_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE research.pii_vault (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            subject_id      uuid NOT NULL REFERENCES research.subjects(id) ON DELETE CASCADE,
            field           text NOT NULL CHECK (field IN ('email', 'display_name', 'contact_note')),
            ciphertext      bytea NOT NULL,
            created_at      timestamptz NOT NULL DEFAULT now(),
            updated_at      timestamptz NOT NULL DEFAULT now(),
            UNIQUE (subject_id, field)
        )
        """
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_research_pii_vault_updated_at ON research.pii_vault"
    )
    op.execute(
        "CREATE TRIGGER trg_research_pii_vault_updated_at "
        "BEFORE UPDATE ON research.pii_vault "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    op.execute(
        """
        CREATE TABLE research.consents (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            subject_id      uuid NOT NULL REFERENCES research.subjects(id) ON DELETE CASCADE,
            action          text NOT NULL
                            CHECK (action IN ('opt_in', 'opt_out', 'withdraw', 'retention_update')),
            data_uses       jsonb NOT NULL DEFAULT '[]'::jsonb,
            retention_days  integer NOT NULL DEFAULT 365
                            CHECK (retention_days BETWEEN 30 AND 3650),
            policy_version  text NOT NULL,
            source          text NOT NULL DEFAULT 'consent_center'
                            CHECK (source IN ('consent_center', 'api', 'import')),
            client_event_id text NOT NULL CHECK (length(client_event_id) BETWEEN 8 AND 80),
            created_at      timestamptz NOT NULL DEFAULT now(),
            UNIQUE (subject_id, client_event_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_research_consents_subject_time "
        "ON research.consents(subject_id, created_at DESC)"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_research_consents_immutable ON research.consents"
    )
    op.execute(
        "CREATE TRIGGER trg_research_consents_immutable "
        "BEFORE UPDATE OR DELETE ON research.consents "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )

    op.execute(
        """
        CREATE TABLE research.metric_definitions (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            key             text NOT NULL UNIQUE,
            name            text NOT NULL,
            description     text NOT NULL,
            module          text NOT NULL,
            kind            text NOT NULL
                            CHECK (kind IN ('north_star', 'module', 'guardrail')),
            formula         text NOT NULL,
            numerator       text NOT NULL,
            denominator     text NOT NULL,
            observation_window text NOT NULL,
            missing_policy  text NOT NULL,
            unit            text NOT NULL,
            direction       text NOT NULL
                            CHECK (direction IN ('higher_better', 'lower_better')),
            version         text NOT NULL,
            owner           text NOT NULL,
            status          text NOT NULL
                            CHECK (status IN ('draft', 'active', 'retired')),
            sql             text,
            created_at      timestamptz NOT NULL DEFAULT now(),
            updated_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_research_metric_definitions_updated_at "
        "ON research.metric_definitions"
    )
    op.execute(
        "CREATE TRIGGER trg_research_metric_definitions_updated_at "
        "BEFORE UPDATE ON research.metric_definitions "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    op.execute(
        """
        CREATE TABLE research.metric_snapshots (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            metric_key      text NOT NULL REFERENCES research.metric_definitions(key) ON DELETE CASCADE,
            period          text NOT NULL CHECK (period IN ('daily', 'weekly')),
            period_start    date NOT NULL,
            module          text NOT NULL DEFAULT 'platform',
            dimension_key   text NOT NULL DEFAULT 'all',
            value           numeric(14,4),
            numerator       numeric(18,4),
            denominator     numeric(18,4),
            sample_size     integer NOT NULL DEFAULT 0 CHECK (sample_size >= 0),
            ci_low          numeric(14,4),
            ci_high         numeric(14,4),
            ci_method       text,
            status          text NOT NULL DEFAULT 'ok'
                            CHECK (status IN ('ok', 'insufficient_data')),
            dimensions      jsonb NOT NULL DEFAULT '{}'::jsonb,
            computed_at     timestamptz NOT NULL DEFAULT now(),
            UNIQUE (metric_key, period, period_start, module, dimension_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_research_metric_snapshots_period "
        "ON research.metric_snapshots(period, period_start DESC, metric_key)"
    )

    op.execute(
        """
        CREATE TABLE research.experiments (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            key             text NOT NULL UNIQUE,
            name            text NOT NULL,
            description     text NOT NULL DEFAULT '',
            module          text NOT NULL,
            status          text NOT NULL DEFAULT 'draft'
                            CHECK (status IN ('draft', 'running', 'paused', 'stopped', 'completed')),
            hypothesis      text NOT NULL DEFAULT '',
            primary_metric  text REFERENCES research.metric_definitions(key) ON DELETE SET NULL,
            guardrail_metrics jsonb NOT NULL DEFAULT '[]'::jsonb,
            assignment_unit text NOT NULL DEFAULT 'subject'
                            CHECK (assignment_unit IN ('subject')),
            salt            text NOT NULL,
            traffic_fraction numeric(4,3) NOT NULL DEFAULT 1.0
                            CHECK (traffic_fraction BETWEEN 0 AND 1),
            start_at        timestamptz,
            end_at          timestamptz,
            stop_reason     text,
            created_at      timestamptz NOT NULL DEFAULT now(),
            updated_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_research_experiments_updated_at ON research.experiments"
    )
    op.execute(
        "CREATE TRIGGER trg_research_experiments_updated_at "
        "BEFORE UPDATE ON research.experiments "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    op.execute(
        """
        CREATE TABLE research.variants (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            experiment_id   uuid NOT NULL REFERENCES research.experiments(id) ON DELETE CASCADE,
            key             text NOT NULL,
            name            text NOT NULL,
            weight          integer NOT NULL DEFAULT 1 CHECK (weight > 0),
            payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at      timestamptz NOT NULL DEFAULT now(),
            UNIQUE (experiment_id, key)
        )
        """
    )

    op.execute(
        """
        CREATE TABLE research.assignments (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            experiment_id   uuid NOT NULL REFERENCES research.experiments(id) ON DELETE CASCADE,
            research_id     text NOT NULL,
            variant_key     text NOT NULL,
            bucket          integer NOT NULL CHECK (bucket BETWEEN 0 AND 9999),
            assigned_at     timestamptz NOT NULL DEFAULT now(),
            UNIQUE (experiment_id, research_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_research_assignments_variant "
        "ON research.assignments(experiment_id, variant_key)"
    )

    op.execute(
        """
        CREATE TABLE research.exposures (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            experiment_id   uuid NOT NULL REFERENCES research.experiments(id) ON DELETE CASCADE,
            research_id     text NOT NULL,
            variant_key     text NOT NULL,
            surface         text NOT NULL DEFAULT 'unknown',
            client_event_id text NOT NULL CHECK (length(client_event_id) BETWEEN 8 AND 80),
            occurred_at     timestamptz NOT NULL DEFAULT now(),
            metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
            UNIQUE (experiment_id, client_event_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_research_exposures_variant_time "
        "ON research.exposures(experiment_id, variant_key, occurred_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE research.feature_flags (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            key             text NOT NULL UNIQUE,
            description     text NOT NULL DEFAULT '',
            enabled         boolean NOT NULL DEFAULT false,
            rollout         integer NOT NULL DEFAULT 0 CHECK (rollout BETWEEN 0 AND 100),
            experiment_key  text REFERENCES research.experiments(key) ON DELETE SET NULL,
            default_variant text NOT NULL DEFAULT 'control',
            updated_by      text NOT NULL DEFAULT 'seed',
            created_at      timestamptz NOT NULL DEFAULT now(),
            updated_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_research_feature_flags_updated_at ON research.feature_flags"
    )
    op.execute(
        "CREATE TRIGGER trg_research_feature_flags_updated_at "
        "BEFORE UPDATE ON research.feature_flags "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    op.execute(
        """
        CREATE TABLE research.assessments (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            research_id     text NOT NULL REFERENCES research.subjects(research_id) ON DELETE CASCADE,
            module          text NOT NULL,
            kind            text NOT NULL
                            CHECK (kind IN ('pre', 'post', 'delayed', 'transfer')),
            instrument      text NOT NULL,
            instrument_version text NOT NULL,
            status          text NOT NULL DEFAULT 'scheduled'
                            CHECK (status IN ('scheduled', 'in_progress', 'completed', 'abandoned')),
            client_assessment_id text NOT NULL CHECK (length(client_assessment_id) BETWEEN 8 AND 80),
            scheduled_for   timestamptz,
            started_at      timestamptz,
            completed_at    timestamptz,
            score           numeric(8,3),
            max_score       numeric(8,3) CHECK (max_score IS NULL OR max_score > 0),
            responses       jsonb NOT NULL DEFAULT '{}'::jsonb,
            metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at      timestamptz NOT NULL DEFAULT now(),
            updated_at      timestamptz NOT NULL DEFAULT now(),
            UNIQUE (research_id, client_assessment_id),
            CHECK (score IS NULL OR max_score IS NULL OR score BETWEEN 0 AND max_score)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_research_assessments_subject "
        "ON research.assessments(research_id, module, kind, completed_at DESC)"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_research_assessments_updated_at ON research.assessments"
    )
    op.execute(
        "CREATE TRIGGER trg_research_assessments_updated_at "
        "BEFORE UPDATE ON research.assessments "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    op.execute(
        """
        CREATE TABLE research.outcomes (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            research_id     text NOT NULL REFERENCES research.subjects(research_id) ON DELETE CASCADE,
            assessment_id   uuid REFERENCES research.assessments(id) ON DELETE SET NULL,
            module          text NOT NULL,
            metric_key      text NOT NULL REFERENCES research.metric_definitions(key) ON DELETE RESTRICT,
            value           numeric(14,4) NOT NULL,
            unit            text NOT NULL,
            window_start    timestamptz,
            window_end      timestamptz,
            observed_at     timestamptz NOT NULL DEFAULT now(),
            source          text NOT NULL DEFAULT 'manual',
            metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_research_outcomes_subject "
        "ON research.outcomes(research_id, observed_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_research_outcomes_metric "
        "ON research.outcomes(metric_key, observed_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE research.data_quality_checks (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            check_key       text NOT NULL,
            check_date      date NOT NULL,
            module          text NOT NULL DEFAULT 'platform',
            severity        text NOT NULL CHECK (severity IN ('info', 'warn', 'block')),
            status          text NOT NULL CHECK (status IN ('pass', 'warn', 'fail')),
            observed        numeric(18,4),
            expected        numeric(18,4),
            details         jsonb NOT NULL DEFAULT '{}'::jsonb,
            run_at          timestamptz NOT NULL DEFAULT now(),
            UNIQUE (check_key, check_date, module)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_research_quality_date "
        "ON research.data_quality_checks(check_date DESC, status)"
    )

    op.execute(
        """
        CREATE TABLE research.data_exports (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            export_key      text NOT NULL UNIQUE,
            kind            text NOT NULL
                            CHECK (kind IN ('events', 'attempts', 'assessments', 'outcomes', 'metrics', 'mixed')),
            start_date      date NOT NULL,
            end_date        date NOT NULL,
            modules         jsonb NOT NULL DEFAULT '[]'::jsonb,
            row_count       integer NOT NULL DEFAULT 0 CHECK (row_count >= 0),
            path            text NOT NULL,
            sha256          text,
            duckdb_view     text,
            masked          boolean NOT NULL DEFAULT true,
            status          text NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'completed', 'failed')),
            created_by      text NOT NULL DEFAULT 'cli',
            created_at      timestamptz NOT NULL DEFAULT now(),
            completed_at    timestamptz,
            CHECK (end_date >= start_date)
        )
        """
    )

    op.execute(
        """
        CREATE TABLE research.findings (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            finding_key     text NOT NULL UNIQUE,
            title           text NOT NULL,
            conclusion      text NOT NULL,
            effect_size     numeric(14,4),
            effect_metric   text REFERENCES research.metric_definitions(key) ON DELETE SET NULL,
            sample_size     integer NOT NULL DEFAULT 0 CHECK (sample_size >= 0),
            ci_low          numeric(14,4),
            ci_high         numeric(14,4),
            boundaries      text NOT NULL DEFAULT '',
            citations       jsonb NOT NULL DEFAULT '[]'::jsonb,
            experiment_key  text REFERENCES research.experiments(key) ON DELETE SET NULL,
            status          text NOT NULL DEFAULT 'draft'
                            CHECK (status IN ('draft', 'review', 'published', 'retired')),
            owner           text NOT NULL DEFAULT 'research',
            created_at      timestamptz NOT NULL DEFAULT now(),
            updated_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_research_findings_updated_at ON research.findings"
    )
    op.execute(
        "CREATE TRIGGER trg_research_findings_updated_at "
        "BEFORE UPDATE ON research.findings "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    op.execute(
        """
        CREATE TABLE research.ingest_counters (
            day             date NOT NULL,
            module_id       text NOT NULL,
            accepted        bigint NOT NULL DEFAULT 0 CHECK (accepted >= 0),
            duplicates      bigint NOT NULL DEFAULT 0 CHECK (duplicates >= 0),
            rejected        bigint NOT NULL DEFAULT 0 CHECK (rejected >= 0),
            updated_at      timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (day, module_id)
        )
        """
    )

    op.execute(
        """
        CREATE VIEW research.current_consents AS
        SELECT DISTINCT ON (subject_id)
               subject_id, action, data_uses, retention_days, policy_version,
               created_at AS effective_at, id AS consent_id
        FROM research.consents
        ORDER BY subject_id, created_at DESC, id DESC
        """
    )
    op.execute(
        """
        CREATE VIEW research.consented_subjects AS
        WITH latest AS (
            SELECT DISTINCT ON (subject_id)
                   subject_id, action, retention_days, created_at
            FROM research.consents
            ORDER BY subject_id, created_at DESC, id DESC
        ), opt_in AS (
            SELECT subject_id, max(created_at) AS effective_at
            FROM research.consents
            WHERE action = 'opt_in'
            GROUP BY subject_id
        )
        SELECT s.research_id, o.effective_at, l.retention_days
        FROM research.subjects s
        JOIN latest l ON l.subject_id = s.id
        JOIN opt_in o ON o.subject_id = s.id
        WHERE l.action IN ('opt_in', 'retention_update')
          AND o.effective_at + make_interval(days => l.retention_days) > now()
        """
    )
    op.execute(
        """
        CREATE VIEW research.daily_event_volume AS
        SELECT created_at::date AS day, module_id, count(*) AS events
        FROM core.activity_events
        GROUP BY 1, 2
        UNION ALL
        SELECT created_at::date AS day, 'listening' AS module_id, count(*) AS events
        FROM listening.events
        GROUP BY 1, 2
        """
    )

    # Pseudonymous link on learning tables. PII never enters these columns.
    op.execute("ALTER TABLE core.activity_events ADD COLUMN IF NOT EXISTS research_id text")
    op.execute("ALTER TABLE core.activity_events ADD COLUMN IF NOT EXISTS client_ts timestamptz")
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_activity_events_research_time "
        "ON core.activity_events(research_id, created_at DESC) "
        "WHERE research_id IS NOT NULL"
    )
    op.execute("ALTER TABLE listening.sessions ADD COLUMN IF NOT EXISTS research_id text")
    op.execute("ALTER TABLE listening.events ADD COLUMN IF NOT EXISTS research_id text")
    op.execute("ALTER TABLE speaking.sessions ADD COLUMN IF NOT EXISTS research_id text")
    op.execute("ALTER TABLE speaking.attempts ADD COLUMN IF NOT EXISTS research_id text")
    op.execute("ALTER TABLE reading.sessions ADD COLUMN IF NOT EXISTS research_id text")
    op.execute("ALTER TABLE writing.submissions ADD COLUMN IF NOT EXISTS research_id text")
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_listening_events_research_time "
        "ON listening.events(research_id, created_at DESC) WHERE research_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_speaking_attempts_research_time "
        "ON speaking.attempts(research_id, created_at DESC) WHERE research_id IS NOT NULL"
    )

    bind = op.get_bind()
    for metric in METRICS:
        bind.execute(
            text(
                """
                INSERT INTO research.metric_definitions
                    (key, name, description, module, kind, formula, numerator, denominator,
                     observation_window, missing_policy, unit, direction, version, owner, status, sql)
                VALUES
                    (:key, :name, :description, :module, :kind, :formula, :numerator, :denominator,
                     :window, :missing_policy, :unit, :direction, :version, :owner, :status, :sql)
                ON CONFLICT (key) DO NOTHING
                """
            ),
            metric,
        )

    bind.execute(
        text(
            """
            INSERT INTO research.experiments
                (key, name, description, module, status, hypothesis, primary_metric,
                 guardrail_metrics, assignment_unit, salt, traffic_fraction)
            VALUES
                ('exp-speaking-reverse', '口语倒放模仿', '首个人工实验：比较正放与倒放模仿的相似度与留存。',
                 'speaking', 'draft', '倒放模仿能提升音段意识，但可能增加认知负荷。',
                 'speaking.similarity',
                 '["guardrail.cognitive_load", "guardrail.exit_rate"]'::jsonb,
                 'subject', 'speaking-reverse-r0', 1.0)
            ON CONFLICT (key) DO NOTHING
            """
        )
    )
    bind.execute(
        text(
            """
            INSERT INTO research.variants (experiment_id, key, name, weight, payload)
            SELECT e.id, v.key, v.name, v.weight, v.payload::jsonb
            FROM research.experiments e
            CROSS JOIN (VALUES
                ('control', '仅正放', 1, '{"reverse": false}'),
                ('reverse_on', '开放倒放', 1, '{"reverse": true}')
            ) AS v(key, name, weight, payload)
            WHERE e.key = 'exp-speaking-reverse'
            ON CONFLICT (experiment_id, key) DO NOTHING
            """
        )
    )
    bind.execute(
        text(
            """
            INSERT INTO research.feature_flags
                (key, description, enabled, rollout, experiment_key, default_variant, updated_by)
            VALUES
                ('speaking.reverse', '口语倒放模仿入口；首批接入实验分配服务。', true, 100,
                 'exp-speaking-reverse', 'reverse_on', 'seed')
            ON CONFLICT (key) DO NOTHING
            """
        )
    )


def downgrade() -> None:
    op.execute(
        "DROP INDEX IF EXISTS idx_speaking_attempts_research_time"
    )
    op.execute(
        "DROP INDEX IF EXISTS idx_listening_events_research_time"
    )
    op.execute("ALTER TABLE writing.submissions DROP COLUMN IF EXISTS research_id")
    op.execute("ALTER TABLE reading.sessions DROP COLUMN IF EXISTS research_id")
    op.execute("ALTER TABLE speaking.attempts DROP COLUMN IF EXISTS research_id")
    op.execute("ALTER TABLE speaking.sessions DROP COLUMN IF EXISTS research_id")
    op.execute("ALTER TABLE listening.events DROP COLUMN IF EXISTS research_id")
    op.execute("ALTER TABLE listening.sessions DROP COLUMN IF EXISTS research_id")
    op.execute("DROP INDEX IF EXISTS idx_activity_events_research_time")
    op.execute("ALTER TABLE core.activity_events DROP COLUMN IF EXISTS client_ts")
    op.execute("ALTER TABLE core.activity_events DROP COLUMN IF EXISTS research_id")
    op.execute("DROP SCHEMA IF EXISTS research CASCADE")
