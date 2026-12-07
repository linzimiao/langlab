import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CapabilityCard } from "../../core/CapabilityCard";
import { anonymousId } from "../../core/anonymous";
import { api, ApiError } from "../../core/api";
import { envSpeakingReverse, useFeatureFlag } from "../../core/featureFlags";
import { useLanguage } from "../../core/i18n";
import { formatTime } from "../../core/lib";
import { GuidanceAnchorButton } from "../../features/guidance/GuidanceAnchorButton";
import { useGuidance } from "../../features/guidance/GuidanceProvider";
import { OnboardingCard } from "../../features/onboarding/OnboardingCard";
import { useOnboarding } from "../../features/onboarding/useOnboarding";
import { clearWritingJump, readWritingJump, type WritingJump } from "../../features/writing/sourceJump";
import type {
  AlignmentUnit,
  Capability,
  GuidanceAnchor,
  Level,
  SegmentListItem,
  SpeakingAttempt,
  SpeakingAttemptSummary,
  SpeakingComparePoint,
  SpeakingDimension,
  SpeakingDirection,
  SpeakingEventType,
  SpeakingPractice,
  SpeakingReferenceFrame,
} from "../../core/types";
import { summary as featureSummary } from "./features";
import { useClipPlayer } from "./useClipPlayer";
import { useRecorder } from "./useRecorder";

interface Props {
  capability?: Capability;
}

const LEVELS: { id: Level; label: string }[] = [
  { id: "word", label: "单词" },
  { id: "chunk", label: "语块" },
  { id: "sentence", label: "整句" },
  { id: "phenomenon", label: "发音现象" },
];

const DIMENSION_LABEL: Record<SpeakingDimension, string> = {
  segmental: "音段",
  prosody: "韵律",
  fluency: "流利",
  completeness: "完整",
};

const STATUS_LABEL: Record<string, string> = {
  idle: "准备录音",
  requesting: "请求麦克风…",
  recording: "正在录音",
  processing: "提取声学特征…",
  ready: "录音就绪",
  error: "录音失败",
};

function formatSeconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)}s`;
}

function formatWhen(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
}

function heatColor(score: number): string {
  const hue = Math.max(0, Math.min(135, score * 1.35));
  return `hsl(${hue}, 62%, 34%)`;
}

function scale(values: number[]): { x: number; y: number }[] {
  const max = Math.max(0.0001, ...values.map((value) => Math.abs(value)));
  return values.map((value, index) => ({
    x: values.length <= 1 ? 0 : index / (values.length - 1),
    y: Math.max(0, Math.min(1, Math.abs(value) / max)),
  }));
}

function wavePath(frames: { rms: number }[]): string {
  const points = scale(frames.map((frame) => frame.rms));
  return points
    .map((point, index) => `${index === 0 ? "M" : "L"} ${(point.x * 100).toFixed(2)} ${(90 - point.y * 66).toFixed(2)}`)
    .join(" ");
}

function pitchPath(frames: { f0: number }[]): string {
  const voiced = frames.map((frame) => frame.f0);
  const max = Math.max(1, ...voiced);
  let path = "";
  let drawing = false;
  frames.forEach((frame, index) => {
    const x = frames.length <= 1 ? 0 : (index / (frames.length - 1)) * 100;
    if (frame.f0 <= 0) {
      drawing = false;
      return;
    }
    const y = 86 - Math.min(1, frame.f0 / max) * 58;
    path += `${drawing ? "L" : "M"} ${x.toFixed(2)} ${y.toFixed(2)} `;
    drawing = true;
  });
  return path.trim();
}

function compareWavePath(points: SpeakingComparePoint[], key: "ref_rms" | "user_rms"): string {
  return points
    .map((point, index) => {
      const x = points.length <= 1 ? 0 : (index / (points.length - 1)) * 100;
      const y = 90 - Math.max(0, Math.min(1, point[key])) * 66;
      return `${index === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`;
    })
    .join(" ");
}

function comparePitchPath(points: SpeakingComparePoint[], key: "ref_f0" | "user_f0"): string {
  const max = Math.max(1, ...points.map((point) => point[key]));
  let path = "";
  let drawing = false;
  points.forEach((point, index) => {
    const value = point[key];
    const x = points.length <= 1 ? 0 : (index / (points.length - 1)) * 100;
    if (value <= 0) {
      drawing = false;
      return;
    }
    const y = 86 - Math.min(1, value / max) * 58;
    path += `${drawing ? "L" : "M"} ${x.toFixed(2)} ${y.toFixed(2)} `;
    drawing = true;
  });
  return path.trim();
}

function ReferenceChart({
  frames,
  position,
  duration,
}: {
  frames: SpeakingReferenceFrame[];
  position: number;
  duration: number;
}) {
  if (frames.length === 0) return <p className="empty-note">参考特征不可用。</p>;
  const ratio = duration > 0 ? Math.max(0, Math.min(1, position / duration)) : 0;
  return (
    <div className="feature-chart-wrap" aria-label="参考音频波形与音高">
      <svg className="feature-chart" viewBox="0 0 100 100" preserveAspectRatio="none" role="img">
        <line x1="0" y1="90" x2="100" y2="90" className="chart-axis" />
        <path d={wavePath(frames)} className="chart-wave" />
        <path d={pitchPath(frames)} className="chart-pitch" />
        <line x1={ratio * 100} y1="4" x2={ratio * 100} y2="94" className="chart-playhead" />
      </svg>
      <div className="chart-legend">
        <span><i className="legend-wave" /> 能量包络</span>
        <span><i className="legend-pitch" /> 音高 F0</span>
        <span>{formatTime(position)} / {formatTime(duration)}</span>
      </div>
    </div>
  );
}

function CompareView({ attempt }: { attempt: SpeakingAttempt }) {
  const points = attempt.compare.points;
  const weakest = useMemo(() => {
    if (attempt.word_heatmap.length === 0) return null;
    return attempt.word_heatmap.reduce((worst, item) => (item.score < worst.score ? item : worst));
  }, [attempt.word_heatmap]);

  return (
    <section className="panel compare-panel">
      <header className="panel-head">
        <div>
          <p className="eyebrow">SELF-ASSESS → COMPARE</p>
          <h3>参考与你的录音叠放</h3>
        </div>
        <span className="chip chip-quiet">同一评分标准</span>
      </header>
      <div className="compare-grid">
        <div className="compare-block">
          <p className="compare-title">能量包络</p>
          <svg className="compare-chart" viewBox="0 0 100 100" preserveAspectRatio="none" role="img">
            <line x1="0" y1="90" x2="100" y2="90" className="chart-axis" />
            <path d={compareWavePath(points, "ref_rms")} className="chart-wave ref" />
            <path d={compareWavePath(points, "user_rms")} className="chart-wave user" />
          </svg>
          <div className="chart-legend">
            <span><i className="legend-ref" /> 参考</span>
            <span><i className="legend-user" /> 我的录音</span>
          </div>
        </div>
        <div className="compare-block">
          <p className="compare-title">音高走向</p>
          <svg className="compare-chart" viewBox="0 0 100 100" preserveAspectRatio="none" role="img">
            <path d={comparePitchPath(points, "ref_f0")} className="chart-pitch ref" />
            <path d={comparePitchPath(points, "user_f0")} className="chart-pitch user" />
          </svg>
          <div className="chart-legend">
            <span><i className="legend-ref" /> 参考</span>
            <span><i className="legend-user" /> 我的录音</span>
          </div>
        </div>
      </div>
      <div className="heatmap-block">
        <p className="compare-title">词级差异热图</p>
        <div className="word-heatmap">
          {attempt.word_heatmap.length === 0 ? (
            <span className="empty-note">本段没有可用的词级对齐。</span>
          ) : (
            attempt.word_heatmap.map((word, index) => (
              <span
                key={`${word.text}-${index}`}
                className={`heat-word${weakest && word === weakest ? " weakest" : ""}`}
                style={{ background: heatColor(word.score) }}
                title={`${word.text} · ${word.score.toFixed(0)} 分`}
              >
                {word.text}
              </span>
            ))
          )}
        </div>
        {weakest ? (
          <p className="compare-note">
            最弱词：<b>{weakest.text}</b>（{weakest.score.toFixed(0)} 分）。对比只用于定位一个改进点，不替代教师判断。
          </p>
        ) : null}
      </div>
    </section>
  );
}

export function SpeakingPage({ capability }: Props) {
  const guidance = useGuidance();
  const { t, contentLanguage } = useLanguage();
  const [segments, setSegments] = useState<SegmentListItem[]>([]);
  const [segmentId, setSegmentId] = useState<string | null>(null);
  const onboarding = useOnboarding("speaking", segmentId);
  const jumpRef = useRef<WritingJump | null>(readWritingJump("speaking"));
  const [level, setLevel] = useState<Level>(() => {
    const type = jumpRef.current?.item_type;
    return type === "word" || type === "chunk" || type === "sentence" ? type : "sentence";
  });
  const [units, setUnits] = useState<AlignmentUnit[]>([]);
  const [unitId, setUnitId] = useState<string | null>(null);
  const [direction, setDirection] = useState<SpeakingDirection>("forward");
  const [practice, setPractice] = useState<SpeakingPractice | null>(null);
  const [practiceError, setPracticeError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [rate, setRate] = useState(0.75);
  const [attempt, setAttempt] = useState<SpeakingAttempt | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [attemptError, setAttemptError] = useState<string | null>(null);
  const [retainAudio, setRetainAudio] = useState(false);
  const [uploadNotice, setUploadNotice] = useState<string | null>(null);
  const [selfRating, setSelfRating] = useState<number | null>(null);
  const [compareOpen, setCompareOpen] = useState(false);
  const [history, setHistory] = useState<SpeakingAttemptSummary[]>([]);
  const [historyCount, setHistoryCount] = useState(0);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [eventError, setEventError] = useState<string | null>(null);

  const [sessionId] = useState(() => crypto.randomUUID());
  const [anonymous] = useState(() => anonymousId());
  const scoreRef = useRef<HTMLElement | null>(null);
  const exposureRecorded = useRef(false);
  const guidanceHintedAttempt = useRef<string | null>(null);
  const recorder = useRecorder();
  const reverseFlag = useFeatureFlag("speaking.reverse", {
    enabled: envSpeakingReverse(),
    variant: "reverse_on",
  });

  const player = useClipPlayer({
    url: practice?.target.audio_url ?? null,
    startMs: practice?.target.start_ms ?? 0,
    endMs: practice?.target.end_ms ?? 1,
  });

  const sendEvent = useCallback(
    (eventType: SpeakingEventType, payload: Record<string, unknown> = {}) => {
      if (!practice) return;
      void api
        .speakingEvents({
          session_id: sessionId,
          anonymous_id: anonymous,
          events: [
            {
              client_event_id: crypto.randomUUID(),
              event_type: eventType,
              experiment_id: "exp-speaking-shadow",
              variant: direction,
              content_item_id: practice.target.unit_id,
              annotation_id: practice.target.unit_id,
              model_version: practice.model_version,
              payload,
            },
          ],
        })
        .catch((cause: unknown) => {
          if (!eventError) setEventError(cause instanceof Error ? cause.message : "事件写入失败");
        });
    },
    [anonymous, direction, eventError, practice, sessionId],
  );

  useEffect(() => {
    let cancelled = false;
    setSegments([]);
    setSegmentId(null);
    api
      .segments(contentLanguage)
      .then((items) => {
        if (cancelled) return;
        setSegments(items);
        const jump = jumpRef.current;
        const preferred = jump ? items.find((item) => item.id === jump.content_item_id) : undefined;
        setSegmentId((current) => current ?? preferred?.id ?? items[0]?.id ?? null);
      })
      .catch((cause: unknown) => {
        if (!cancelled) setPracticeError(cause instanceof Error ? cause.message : "加载素材失败");
      });
    return () => {
      cancelled = true;
    };
  }, [contentLanguage]);

  useEffect(() => {
    if (!segmentId) return;
    let cancelled = false;
    api
      .alignments(segmentId, level)
      .then((page) => {
        if (cancelled) return;
        setUnits(page.items);
        const jump = jumpRef.current;
        if (jump && jump.content_item_id === segmentId) {
          jumpRef.current = null;
          clearWritingJump();
          const target = jump.target_unit_id
            ? page.items.find((item) => item.id === jump.target_unit_id)
            : undefined;
          if (target) {
            setUnitId(target.id);
            window.setTimeout(() => window.scrollTo({ top: 0, behavior: "auto" }), 120);
            return;
          }
        }
        setUnitId((current) =>
          current && page.items.some((item) => item.id === current) ? current : page.items[0]?.id ?? null,
        );
      })
      .catch((cause: unknown) => {
        if (!cancelled) setPracticeError(cause instanceof Error ? cause.message : "加载对齐单元失败");
      });
    return () => {
      cancelled = true;
    };
  }, [level, segmentId]);

  useEffect(() => {
    if (!segmentId) return;
    let cancelled = false;
    setLoading(true);
    setPracticeError(null);
    api
      .speakingPractice(segmentId, direction, level, unitId ?? undefined)
      .then((payload) => {
        if (cancelled) return;
        setPractice(payload);
        setRate(payload.playback.default);
        setLoading(false);
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        setLoading(false);
        setPractice(null);
        setPracticeError(cause instanceof Error ? cause.message : "加载练习素材失败");
      });
    return () => {
      cancelled = true;
    };
  }, [direction, level, segmentId, unitId]);

  const refreshHistory = useCallback(
    async (targetUnitId: string) => {
      try {
        const payload = await api.speakingHistory(targetUnitId, anonymous);
        setHistory(payload.items);
        setHistoryCount(payload.count);
        setHistoryError(null);
      } catch (cause: unknown) {
        setHistoryError(cause instanceof Error ? cause.message : "加载历史失败");
      }
    },
    [anonymous],
  );

  useEffect(() => {
    if (!practice) return;
    void refreshHistory(practice.target.unit_id);
  }, [practice, refreshHistory]);

  useEffect(() => {
    if (!practice) return;
    sendEvent("speaking_practice_open", {
      level: practice.target.level,
      start_ms: practice.target.start_ms,
      end_ms: practice.target.end_ms,
    });
    // The event should fire once per selected practice target, not on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [practice?.target.unit_id, practice?.direction]);

  useEffect(() => {
    if (!practice || exposureRecorded.current || reverseFlag.loading) return;
    exposureRecorded.current = true;
    reverseFlag.recordExposure("speaking.practice", {
      level: practice.target.level,
      flag_source: reverseFlag.source,
      flag_variant: reverseFlag.variant,
    });
  }, [practice, reverseFlag.loading, reverseFlag.recordExposure, reverseFlag.source, reverseFlag.variant]);

  function resetAttempt() {
    setAttempt(null);
    setCompareOpen(false);
    setSelfRating(null);
    setAttemptError(null);
    setUploadNotice(null);
  }

  function changeSegment(next: string) {
    setSegmentId(next);
    setUnitId(null);
    setUnits([]);
    resetAttempt();
    recorder.discard();
    player.stop();
    sendEvent("speaking_target_select", { segment_id: next, level });
  }

  function changeLevel(next: Level) {
    setLevel(next);
    setUnitId(null);
    resetAttempt();
    recorder.discard();
    player.stop();
    sendEvent("speaking_target_select", { level: next });
  }

  function changeUnit(next: string) {
    setUnitId(next);
    resetAttempt();
    recorder.discard();
    player.stop();
    sendEvent("speaking_target_select", { unit_id: next, level });
  }

  function changeDirection(next: SpeakingDirection) {
    if (next === direction) return;
    setDirection(next);
    resetAttempt();
    recorder.discard();
    player.stop();
    sendEvent("speaking_direction_change", { from: direction, to: next });
  }

  async function startRecording() {
    if (!practice) return;
    resetAttempt();
    setUploadNotice(null);
    sendEvent("speaking_record_start", { direction });
    await recorder.start();
  }

  function stopRecording() {
    sendEvent("speaking_record_stop", {
      direction,
      elapsed_ms: Math.round(recorder.elapsedMs),
    });
    recorder.stop();
  }

  async function submitAttempt() {
    if (!practice || !recorder.result || submitting) return;
    setSubmitting(true);
    setAttemptError(null);
    setUploadNotice(null);
    try {
      const created = await api.speakingAttempt({
        session_id: sessionId,
        client_attempt_id: crypto.randomUUID(),
        anonymous_id: anonymous,
        target_unit_id: practice.target.unit_id,
        direction,
        playback_rate: rate,
        duration_ms: recorder.result.features.duration_ms,
        rubric_version: practice.rubric.version,
        retention: retainAudio ? "saved" : "ephemeral",
        experiment_id: "exp-speaking-shadow",
        variant: direction,
        features: recorder.result.features,
      });
      let next = created;
      if (retainAudio) {
        try {
          const uploaded = await api.speakingAudio(created.id, anonymous, recorder.result.blob);
          next = await api.speakingAttemptById(created.id, anonymous);
          setUploadNotice(`原始录音已按显式选择保存（${Math.round(uploaded.bytes / 1024)} KB，仅对象键寻址）。`);
        } catch (cause: unknown) {
          setUploadNotice(
            cause instanceof Error ? `评分已完成，但录音保存失败：${cause.message}` : "评分已完成，但录音保存失败。",
          );
        }
      }
      setAttempt(next);
      setSelfRating(null);
      setCompareOpen(false);
      await refreshHistory(practice.target.unit_id);
      requestAnimationFrame(() => scoreRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    } catch (cause: unknown) {
      const message =
        cause instanceof ApiError && cause.status === 409
          ? "评分标准版本已更新，请刷新页面后重试。"
          : cause instanceof Error
            ? cause.message
            : "提交评分失败";
      setAttemptError(message);
    } finally {
      setSubmitting(false);
    }
  }

  async function act(
    action: "retry" | "accept" | "dismiss" | "skip" | "self_rate" | "compare_open",
    options: { feedbackId?: string; rating?: number } = {},
  ) {
    if (!attempt) return;
    try {
      await api.speakingAction(attempt.id, anonymous, {
        client_action_id: crypto.randomUUID(),
        action,
        feedback_id: options.feedbackId,
        self_rating: options.rating,
      });
      if (action === "accept" || action === "dismiss") {
        setAttempt({
          ...attempt,
          feedback: attempt.feedback.map((item) =>
            item.id === options.feedbackId
              ? { ...item, status: action === "accept" ? "accepted" : "dismissed" }
              : item,
          ),
        });
      }
    } catch (cause: unknown) {
      setEventError(cause instanceof Error ? cause.message : "学习动作写入失败");
    }
  }

  async function rateSelf(rating: number) {
    if (!attempt) return;
    setSelfRating(rating);
    await act("self_rate", { rating, feedbackId: attempt.feedback[0]?.id });
  }

  async function openCompare() {
    if (!attempt || selfRating === null) return;
    setCompareOpen(true);
    await act("compare_open", { feedbackId: attempt.feedback[0]?.id });
  }

  function retry() {
    void act("retry", { feedbackId: attempt?.feedback[0]?.id });
    recorder.discard();
    resetAttempt();
  }

  function skip() {
    void act("skip", { feedbackId: attempt?.feedback[0]?.id });
    recorder.discard();
    resetAttempt();
  }

  async function openHistory(item: SpeakingAttemptSummary) {
    try {
      const detail = await api.speakingAttemptById(item.id, anonymous);
      setAttempt(detail);
      setSelfRating(null);
      setCompareOpen(false);
      setRetainAudio(false);
      setUploadNotice(null);
      requestAnimationFrame(() => scoreRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    } catch (cause: unknown) {
      setHistoryError(cause instanceof Error ? cause.message : "加载历史尝试失败");
    }
  }

  const displayFrames = useMemo(() => {
    const frames = practice?.reference?.frames ?? [];
    return direction === "reverse" ? [...frames].reverse() : frames;
  }, [direction, practice]);

  const targetAnchor = (): GuidanceAnchor | null => {
    if (!practice) return null;
    return {
      type: practice.target.level,
      id: practice.target.unit_id,
      sentence_id: practice.target.unit_id,
      text: practice.target.text,
      start_ms: practice.target.start_ms,
      end_ms: practice.target.end_ms,
      annotation_id: practice.target.unit_id,
    };
  };

  useEffect(() => {
    if (!practice) return;
    guidance.configure({
      moduleId: "speaking",
      contentItemId: practice.segment_id,
      anchor: targetAnchor(),
      layer: level,
      foldState: {
        direction,
        playback_rate: rate,
        retention: retainAudio ? "saved" : "ephemeral",
      },
      lastAttempt: attempt
        ? {
            attempt_id: attempt.id,
            score: attempt.overall,
            confidence: attempt.confidence,
            dimension: attempt.scores[0]?.dimension,
          }
        : null,
    });
  }, [practice, attempt, level, direction, rate, retainAudio, guidance.configure]);

  useEffect(() => {
    if (!practice || !attempt || attempt.overall === null || attempt.overall >= 60) return;
    if (guidanceHintedAttempt.current === attempt.id) return;
    guidanceHintedAttempt.current = attempt.id;
    const anchor = targetAnchor();
    if (!anchor) return;
    void guidance.evaluateHint(
      [{ kind: "low_score", value: attempt.overall, at_ms: practice.target.start_ms }],
      anchor,
    );
  }, [attempt, practice, guidance.evaluateHint]);

  const recordSummary = recorder.result ? featureSummary(recorder.result.features) : null;
  const activeFeedback = attempt?.feedback[0] ?? null;
  const maxRate = direction === "reverse" ? 1 : 2;
  const practiceAnchor = targetAnchor();

  return (
    <div className="domain-page study-page speaking-page">
      <header className="page-hero study-hero">
        <div className="hero-copy">
          <p className="eyebrow">SPEAKING · STAGE 3 MVP</p>
          <h1>{t("page.speaking.title")}</h1>
          <p className="hero-summary">
            {t("page.speaking.subtitle")} {t("page.speaking.summary")}
          </p>
          <div className="hero-meta">
            <span className="chip">任意 word / chunk / sentence / 现象</span>
            <span className="chip">正放 · 倒放共用 rubric</span>
            <span className="chip chip-warn">倒放为实验模式</span>
          </div>
        </div>
      </header>

      <OnboardingCard moduleId="speaking" controller={onboarding} />

      <details className="study-meta-drawer study-contract-drawer" data-testid="speaking-contract">
        <summary>
          <span className="eyebrow">DOMAIN CONTRACT · 模块边界</span>
          <span>能力清单、成熟度与数据表</span>
        </summary>
        <CapabilityCard
          capability={capability}
          title={t("speaking.domain_title")}
          description={t("speaking.domain_description")}
        />
      </details>

      <section className="panel speaking-toolbar">
        <label>
          <span>素材</span>
          <select value={segmentId ?? ""} onChange={(event) => changeSegment(event.target.value)}>
            {segments.map((segment) => (
              <option key={segment.id} value={segment.id}>
                {segment.source_title}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>层级</span>
          <select value={level} onChange={(event) => changeLevel(event.target.value as Level)}>
            {LEVELS.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
        <label className="unit-select">
          <span>单元</span>
          <select value={unitId ?? ""} onChange={(event) => changeUnit(event.target.value)}>
            {units.map((unit) => (
              <option key={unit.id} value={unit.id}>
                {unit.text}
              </option>
            ))}
          </select>
        </label>
        <div className="direction-switch" role="group" aria-label="播放方向">
          <button
            type="button"
            className={direction === "forward" ? "mode-btn active" : "mode-btn"}
            onClick={() => changeDirection("forward")}
          >
            正放
          </button>
          {reverseFlag.enabled ? (
            <button
              type="button"
              className={direction === "reverse" ? "mode-btn active" : "mode-btn"}
              onClick={() => changeDirection("reverse")}
            >
              倒放 <small>实验</small>
            </button>
          ) : null}
        </div>
      </section>

      {practiceError ? <p className="empty-note panel">{practiceError}</p> : null}
      {eventError ? <p className="panel-footnote">{eventError}</p> : null}

      <div className="speaking-grid">
        <section className="panel speaking-clip-panel study-sticky-panel">
          <header className="panel-head">
            <div>
              <p className="eyebrow">REFERENCE CLIP · {direction === "reverse" ? "REVERSED" : "FORWARD"}</p>
              <h3>{practice ? formatSeconds(practice.target.duration_ms) : "加载中"}</h3>
            </div>
            <span className="chip chip-quiet">
              {practice?.target.level ?? level} · {practice?.target.verification ?? "…"}
            </span>
          </header>

          {loading ? <p className="empty-note">正在准备参考音频与特征…</p> : null}
          {practice ? (
            <>
              <p className="practice-text" lang="en">
                {practice.target.text}
              </p>
              <div className="practice-anchor-row">
                {practiceAnchor ? <GuidanceAnchorButton anchor={practiceAnchor} /> : null}
              </div>
              {practice.target.spoken_text && practice.target.spoken_text !== practice.target.text ? (
                <p className="practice-spoken" lang="en">
                  口语形式：{practice.target.spoken_text}
                </p>
              ) : null}
              {practice.verification_warning ? (
                <p className="verification-note">{practice.verification_warning}</p>
              ) : null}
              <div className="player-controls">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={player.state !== "ready"}
                  onClick={() => void player.play(direction === "reverse", rate, player.loop)}
                >
                  {player.playing ? "重新播放" : direction === "reverse" ? "播放倒放参考" : "播放参考"}
                </button>
                <button type="button" className="btn btn-secondary" onClick={player.stop} disabled={!player.playing}>
                  停止
                </button>
                <label className="loop-toggle">
                  <input
                    type="checkbox"
                    checked={player.loop}
                    onChange={(event) => player.setLoop(event.target.checked)}
                  />
                  A-B 循环
                </label>
                <div className="rate-chips" aria-label="播放速度">
                  {[0.5, 0.75, 1, 1.5, 2].map((value) => (
                    <button
                      key={value}
                      type="button"
                      className={rate === value ? "rate-chip active" : "rate-chip"}
                      disabled={value > maxRate}
                      onClick={() => setRate(value)}
                    >
                      {value}x
                    </button>
                  ))}
                </div>
              </div>
              {player.error ? <p className="empty-note">{player.error}</p> : null}
              <ReferenceChart frames={displayFrames} position={player.position} duration={player.duration} />
              <div className="word-strip">
                {practice.words.map((word, index) => (
                  <span key={`${word.text}-${index}`} className="word-chip" title={`${word.start_ms}–${word.end_ms} ms`}>
                    {word.text}
                  </span>
                ))}
              </div>
              <p className="panel-footnote">
                倒放只改变帧序，不做语义识别；正放与倒放共用同一 rubric 与置信度规则。
              </p>
            </>
          ) : null}
        </section>

        <section className="panel speaking-record-panel">
          <header className="panel-head">
            <div>
              <p className="eyebrow">RECORD · FEATURES ONLY</p>
              <h3>录下你的模仿</h3>
            </div>
            <span className={`record-badge ${recorder.status}`}>{STATUS_LABEL[recorder.status]}</span>
          </header>

          <div className="record-meter" aria-hidden="true">
            <span style={{ width: `${Math.min(100, (recorder.elapsedMs / recorder.maxMs) * 100)}%` }} />
          </div>
          <p className="record-time">
            {formatSeconds(recorder.elapsedMs)} / {formatSeconds(recorder.maxMs)}
            <span>最长 15 秒，自动停止</span>
          </p>

          {recorder.error ? <p className="empty-note">{recorder.error}</p> : null}

          <div className="record-actions">
            {recorder.status === "recording" ? (
              <button type="button" className="btn btn-primary record-stop" onClick={stopRecording}>
                停止录音
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-primary"
                disabled={!practice || recorder.status === "processing" || recorder.status === "requesting"}
                onClick={() => void startRecording()}
              >
                {recorder.status === "ready" ? "再录一次" : "开始录音"}
              </button>
            )}
            {recorder.result ? (
              <button type="button" className="btn btn-ghost" onClick={() => recorder.discard()}>
                丢弃录音
              </button>
            ) : null}
          </div>

          {recorder.result ? (
            <div className="record-preview">
              <audio controls src={recorder.result.url} preload="metadata" />
              <p className="panel-footnote">
                本地预览 · {formatSeconds(recorder.result.features.duration_ms)} ·{" "}
                {recorder.result.features.rms.length} 帧
                {recordSummary ? ` · 有声比例 ${(recordSummary.voicedRatio * 100).toFixed(0)}%` : ""}
              </p>
            </div>
          ) : null}

          <label className="retention-toggle">
            <input
              type="checkbox"
              checked={retainAudio}
              onChange={(event) => setRetainAudio(event.target.checked)}
            />
            <span>
              显式保存原始录音到服务器
              <small>默认关闭；关闭时只上传派生特征，录音留在本机内存。</small>
            </span>
          </label>

          {attemptError ? <p className="empty-note">{attemptError}</p> : null}
          <button
            type="button"
            className="btn btn-primary submit-attempt"
            disabled={!practice?.scoring_available || !recorder.result || submitting}
            onClick={() => void submitAttempt()}
          >
            {submitting ? "评分中…" : "提交评分"}
          </button>
          {!practice?.scoring_available && practice ? (
            <p className="panel-footnote">该片段暂时没有可用的参考特征，评分不可用。</p>
          ) : null}
        </section>
      </div>

      {attempt ? (
        <section className="panel speaking-score-panel" ref={scoreRef}>
          <header className="panel-head score-head">
            <div>
              <p className="eyebrow">ATTEMPT {attempt.attempts_in_session} · {attempt.direction.toUpperCase()}</p>
              <h3>
                总体相似度 <b className="score-big">{attempt.overall?.toFixed(1) ?? "—"}</b>
              </h3>
            </div>
            <div className="score-badges">
              <span className="chip">置信度 {Math.round((attempt.confidence ?? 0) * 100)}%</span>
              {attempt.low_confidence ? <span className="chip chip-warn">低置信度</span> : null}
              <span className="chip chip-quiet">反馈 v{attempt.feedback_version.replace("feedback-", "")}</span>
              {attempt.duplicate ? <span className="chip chip-quiet">幂等复用</span> : null}
            </div>
          </header>

          {attempt.low_confidence ? (
            <p className="verification-note">
              样本太短或噪声较大，本次分数仅供参考；建议靠近麦克风重录，或换一个更长的片段。
            </p>
          ) : null}

          <div className="dimension-list">
            {attempt.scores.map((item) => (
              <div key={item.dimension} className="dimension-row">
                <span className="dimension-label">{DIMENSION_LABEL[item.dimension]}</span>
                <div className="dimension-track">
                  <span style={{ width: `${Math.max(2, Math.min(100, item.score))}%` }} />
                </div>
                <b>{item.score.toFixed(1)}</b>
                <small>权重 {Math.round(item.weight * 100)}%</small>
              </div>
            ))}
          </div>

          <div className="feedback-block">
            {activeFeedback ? (
              <div className={`feedback-card ${activeFeedback.severity}`}>
                <div>
                  <p className="eyebrow">ONE IMPROVEMENT POINT · {DIMENSION_LABEL[activeFeedback.dimension]}</p>
                  <p>{activeFeedback.suggestion}</p>
                </div>
                <div className="feedback-actions">
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={activeFeedback.status === "accepted"}
                    onClick={() => void act("accept", { feedbackId: activeFeedback.id })}
                  >
                    采纳建议
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost"
                    disabled={activeFeedback.status === "dismissed"}
                    onClick={() => void act("dismiss", { feedbackId: activeFeedback.id })}
                  >
                    先跳过
                  </button>
                </div>
              </div>
            ) : (
              <p className="feedback-hold">
                {attempt.feedback_hold_message ??
                  `反馈每 4 次汇总一次；再练 ${attempt.next_feedback_in} 次可看到改进点。`}
              </p>
            )}
          </div>

          <div className="self-assess">
            <p>
              先自评：这次模仿像参考吗？
              <span className="panel-footnote">1 = 完全不像，5 = 很接近。自评后才打开对比。</span>
            </p>
            <div className="rating-row" role="group" aria-label="自评 1 到 5">
              {[1, 2, 3, 4, 5].map((rating) => (
                <button
                  key={rating}
                  type="button"
                  className={selfRating === rating ? "rating-btn active" : "rating-btn"}
                  onClick={() => void rateSelf(rating)}
                >
                  {rating}
                </button>
              ))}
            </div>
            <button
              type="button"
              className="btn btn-primary"
              disabled={selfRating === null}
              onClick={() => void openCompare()}
            >
              {compareOpen ? "对比已打开" : "看对比"}
            </button>
          </div>

          <div className="attempt-actions">
            <button type="button" className="btn btn-secondary" onClick={retry}>
              再录一次
            </button>
            <button type="button" className="btn btn-ghost" onClick={skip}>
              跳过本次
            </button>
            {uploadNotice ? <span className="panel-footnote">{uploadNotice}</span> : null}
          </div>
        </section>
      ) : null}

      {attempt && compareOpen ? <CompareView attempt={attempt} /> : null}

      <div className="speaking-lower-grid">
        <section className="panel">
          <header className="panel-head">
            <div>
              <p className="eyebrow">ATTEMPT HISTORY</p>
              <h3>这个片段的尝试记录</h3>
            </div>
            <span className="chip chip-quiet">{historyCount} 次</span>
          </header>
          {historyError ? <p className="empty-note">{historyError}</p> : null}
          {history.length === 0 ? (
            <p className="empty-note">还没有完成评分。第一次尝试会立即给出一条改进点。</p>
          ) : (
            <div className="history-list">
              {history.map((item, index) => (
                <button
                  key={item.id}
                  type="button"
                  className="history-row"
                  onClick={() => void openHistory(item)}
                >
                  <span className="history-index">{String(history.length - index).padStart(2, "0")}</span>
                  <span className="history-main">
                    <b>{item.overall?.toFixed(1) ?? "—"}</b>
                    <small>
                      {item.direction === "reverse" ? "倒放" : "正放"} · {formatSeconds(item.duration_ms)} ·{" "}
                      {formatWhen(item.created_at)}
                    </small>
                  </span>
                  <span className="history-meta">
                    置信度 {Math.round((item.confidence ?? 0) * 100)}%
                    {item.low_confidence ? " · 低" : ""}
                  </span>
                </button>
              ))}
            </div>
          )}
        </section>

        <details className="study-meta-drawer" data-testid="speaking-details">
          <summary>
            <span className="eyebrow">BASELINE &amp; LIMITS · 详情</span>
            <span>评分方法与限制</span>
          </summary>
          <aside className="speaking-baseline-body">
            <p className="eyebrow">BASELINE &amp; LIMITS</p>
            <h3>这版评分做了什么</h3>
          <dl className="anchor-list">
            <div>
              <dt>音段</dt>
              <dd>16 个对数频带 + DTW，比较音色与发音位置</dd>
            </div>
            <div>
              <dt>韵律</dt>
              <dd>F0 半音轮廓相关 + 重音能量相关</dd>
            </div>
            <div>
              <dt>流利</dt>
              <dd>时长/语速/停顿统计，不评估口音好坏</dd>
            </div>
            <div>
              <dt>完整</dt>
              <dd>有声覆盖与句尾收束，短录音会明确降置信度</dd>
            </div>
          </dl>
          <p className="panel-footnote">
            没有 ASR 音素强制对齐；分数不可与人工评分直接互换。固定小测试集的标定误差见
            docs/architecture/v0.3-stage3-implementation.md。
          </p>
          <p className="panel-footnote">
            隐私：默认只发送特征数组（约 250 帧 × 18 个数）；勾选保存时才上传原始音频，并记录在
            speaking.attempts.audio_object_key。
          </p>
          </aside>
        </details>
      </div>
    </div>
  );
}
