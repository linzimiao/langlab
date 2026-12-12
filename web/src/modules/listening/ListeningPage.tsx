import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../core/api";
import { anonymousId } from "../../core/anonymous";
import { useLanguage } from "../../core/i18n";
import {
  activeCueIndex,
  formatTime,
  levelLabel,
  subtitleLines,
  subtitleModeLabel,
  uniqueSpeakers,
} from "../../core/lib";
import type { AlignmentUnit, Cue, EventType, Level, PlayerData, SegmentListItem, SubtitleMode } from "../../core/types";
import type { GuidanceAnchor } from "../../core/types";
import { useMediaPlayer } from "../../core/useMediaPlayer";
import { activateSeek, rangeFromFold } from "../../core/seek";
import { useGuidance } from "../../features/guidance/GuidanceProvider";
import { OnboardingCard } from "../../features/onboarding/OnboardingCard";
import { useOnboarding } from "../../features/onboarding/useOnboarding";
import { clearWritingJump, readWritingJump, type WritingJump } from "../../features/writing/sourceJump";
import {
  LAYER_IDS,
  defaultCollapsedGroups,
  defaultLayerState,
  toggleLayer,
  useSubtitleTelemetry,
  type FoldGroup,
  type LayerId,
  type LayerState,
  type RenderDocument,
  type RenderToken,
} from "../../packages/subtitles";
import { AlignmentExplorer } from "./AlignmentExplorer";
import { CueDetailsPanel } from "./CueDetailsPanel";
import { DetailsDrawer } from "./DetailsDrawer";
import { ListeningHintDock } from "./ListeningHintDock";
import { MediaStage } from "./MediaStage";
import { PreviewGate } from "./PreviewGate";
import { sentencePhenomena } from "./PronunciationInline";
import { SentenceModule } from "./SentenceModule";
import type { ListeningHintAction, ListeningHintSnapshot } from "./hints";
import { useTracker, type PreviewMode } from "./useTracker";

interface SeekTarget {
  id: string;
  level: Level;
  text: string;
  start: number;
  end: number;
}

function cueTarget(cue: Cue): SeekTarget {
  return { id: cue.id, level: "sentence", text: cue.text, start: cue.start, end: cue.end };
}

function subtitleVariant(mode: SubtitleMode): string | null {
  if (mode === "standard" || mode === "spoken" || mode === "dual") return mode;
  return null;
}

export function ListeningPage() {
  const anon = useMemo(() => anonymousId(), []);
  const guidance = useGuidance();
  const { t, contentLanguage } = useLanguage();
  const tRef = useRef(t);
  tRef.current = t;
  const tracker = useTracker(anon);
  const subtitleTelemetry = useSubtitleTelemetry(anon, tracker.sessionId);
  const [segments, setSegments] = useState<SegmentListItem[]>([]);
  const [segmentId, setSegmentId] = useState<string | null>(null);
  const [data, setData] = useState<PlayerData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [previewVisible, setPreviewVisible] = useState(false);
  const [subtitleMode, setSubtitleMode] = useState<SubtitleMode>("dual");
  const [captionsVisible, setCaptionsVisible] = useState(true);
  const [level, setLevel] = useState<Level>("sentence");
  const [selectedUnitId, setSelectedUnitId] = useState<string | null>(null);
  const [feedbackGiven, setFeedbackGiven] = useState<string | null>(null);
  const [subtitleDoc, setSubtitleDoc] = useState<RenderDocument | null>(null);
  const [subtitleLayers, setSubtitleLayers] = useState<LayerState>(
    () => Object.fromEntries(LAYER_IDS.map((id) => [id, true])) as LayerState,
  );
  const [subtitleCollapsed, setSubtitleCollapsed] = useState<string[]>([]);
  const [follow, setFollow] = useState(true);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [detailsCueId, setDetailsCueId] = useState<string | null>(null);
  const [mediaError, setMediaError] = useState<string | null>(null);
  const [mediaRetryKey, setMediaRetryKey] = useState(0);
  const [quizResult, setQuizResult] = useState({ answered: 0, correct: 0 });
  const [replaySignal, setReplaySignal] = useState<{ count: number; text: string } | null>(null);
  const [stalled, setStalled] = useState(false);
  const [pronunciationRequest, setPronunciationRequest] = useState<{ cueId: string; nonce: number } | null>(
    null,
  );
  const onboarding = useOnboarding("listening", data?.segment.id ?? null);

  const jumpRef = useRef<WritingJump | null>(readWritingJump("listening"));
  const pendingSeek = useRef<number | null>(null);

  const previewOpenedAt = useRef(Date.now());
  const previewDecision = useRef<PreviewMode>("none");
  const completedCues = useRef<Set<string>>(new Set());
  const guidanceReplay = useRef<{ id: string; count: number }>({ id: "", count: 0 });
  const scrubFrom = useRef(0);
  const lastInteraction = useRef(Date.now());
  const stats = useRef({
    maxPosition: 0,
    loops: 0,
    units: new Set<string>(),
    rates: new Set<number>(),
    subtitleModes: new Set<string>(),
    previewQuizAnswered: 0,
  });

  const handleLoop = useCallback(
    (loop: { unitId: string; label: string; level: Level; start: number; end: number }, count: number) => {
      stats.current.loops = count;
      tracker.track("loop_complete", {
        alignment_unit_id: loop.unitId,
        level: loop.level,
        start_ms: Math.round(loop.start * 1000),
        end_ms: Math.round(loop.end * 1000),
        loop_count: count,
      });
    },
    [tracker.track],
  );

  const player = useMediaPlayer({
    videoUrl: data?.media.video_url ?? null,
    audioUrl: data?.media.audio_url ?? null,
    fallbackDuration: data?.media.duration_seconds ?? 0,
    onLoop: handleLoop,
  });

  const markInteraction = useCallback(() => {
    lastInteraction.current = Date.now();
    setStalled(false);
  }, []);

  useEffect(() => {
    let cancelled = false;
    setSegments([]);
    setSegmentId(null);
    setData(null);
    setSubtitleDoc(null);
    setError(null);
    setLoading(true);
    api
      .segments(contentLanguage)
      .then((items) => {
        if (cancelled) return;
        setSegments(items);
        const jump = jumpRef.current;
        const preferred = jump ? items.find((item) => item.id === jump.content_item_id) : undefined;
        if (preferred) setSegmentId(preferred.id);
        else if (items.length > 0) setSegmentId(items[0].id);
        else {
          setError(tRef.current("language.content_empty"));
          setLoading(false);
        }
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(cause instanceof Error ? cause.message : "无法加载听力素材");
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [contentLanguage]);

  useEffect(() => {
    if (!segmentId) return;
    let cancelled = false;
    setLoading(true);
    setData(null);
    setError(null);
    setSelectedUnitId(null);
    setFeedbackGiven(null);
    setLevel("sentence");
    setFollow(true);
    setDetailsOpen(false);
    setDetailsCueId(null);
    setMediaError(null);
    setQuizResult({ answered: 0, correct: 0 });
    setReplaySignal(null);
    setStalled(false);
    setPronunciationRequest(null);
    completedCues.current = new Set();
    stats.current = {
      maxPosition: 0,
      loops: 0,
      units: new Set(),
      rates: new Set(),
      subtitleModes: new Set(),
      previewQuizAnswered: 0,
    };
    api
      .player(segmentId)
      .then((payload) => {
        if (cancelled) return;
        setData(payload);
        setCaptionsVisible(!payload.media.captions_burned_in);
        setPreviewVisible(Boolean(payload.preview));
        previewOpenedAt.current = Date.now();
        const jump = jumpRef.current;
        if (jump && jump.content_item_id === payload.segment.id) {
          const unit =
            payload.units.find((item) => item.id === jump.anchor_id) ??
            payload.units.find(
              (item) =>
                jump.start_ms !== null &&
                jump.start_ms !== undefined &&
                Math.abs(item.start * 1000 - jump.start_ms) < 900,
            ) ??
            payload.units.find((item) => jump.text && item.text === jump.text) ??
            null;
          if (unit) {
            setLevel(unit.level);
            setSelectedUnitId(unit.id);
            pendingSeek.current = unit.start;
            window.setTimeout(() => window.scrollTo({ top: 0, behavior: "auto" }), 80);
          }
          jumpRef.current = null;
          clearWritingJump();
        }
        setLoading(false);
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "播放器数据加载失败");
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [segmentId]);

  useEffect(() => {
    if (!data) {
      setSubtitleDoc(null);
      return;
    }
    let cancelled = false;
    setSubtitleDoc(null);
    api
      .subtitleRender(data.segment.id, "faithful")
      .then((doc) => {
        if (cancelled) return;
        setSubtitleDoc(doc);
        setSubtitleLayers(defaultLayerState(doc));
        setSubtitleCollapsed(defaultCollapsedGroups(doc));
      })
      .catch(() => {
        if (!cancelled) setSubtitleDoc(null);
      });
    return () => {
      cancelled = true;
    };
  }, [data?.segment.id]);

  useEffect(() => {
    if (!previewVisible || !data?.preview) return;
    previewOpenedAt.current = Date.now();
    tracker.track("preview_open", {
      payload: { version: data.preview.version, segment_id: data.segment.id },
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [previewVisible, data?.preview?.version, data?.segment.id]);

  useEffect(() => {
    if (pendingSeek.current === null || !data || player.duration <= 0) return;
    const seconds = pendingSeek.current;
    pendingSeek.current = null;
    player.seek(seconds, { play: false });
  }, [data, player.duration, player.seek]);

  useEffect(() => {
    stats.current.maxPosition = Math.max(stats.current.maxPosition, player.time);
  }, [player.time]);

  useEffect(() => {
    if (!data || previewVisible) {
      setStalled(false);
      return;
    }
    const timer = window.setInterval(() => {
      if (!player.playing && Date.now() - lastInteraction.current > 45_000) setStalled(true);
    }, 5_000);
    return () => window.clearInterval(timer);
  }, [data, previewVisible, player.playing]);

  useEffect(() => {
    if (!player.playing) return;
    lastInteraction.current = Date.now();
    setStalled(false);
  }, [player.playing]);

  const timeTick = Math.floor(player.time * 4);
  useEffect(() => {
    if (!data || !player.playing) return;
    const cue = data.cues[activeCueIndex(data.cues, player.time)];
    if (!cue) return;
    if (player.time >= cue.end - 0.06 && !completedCues.current.has(cue.id)) {
      completedCues.current.add(cue.id);
      tracker.track("sentence_complete", {
        position_ms: Math.round(player.time * 1000),
        payload: { cue_id: cue.id, duration_ms: Math.round((cue.end - cue.start) * 1000) },
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [timeTick, player.playing, data]);

  useEffect(() => {
    const finalize = () => {
      const summary = {
        seconds_listened: Math.round(stats.current.maxPosition),
        loops: stats.current.loops,
        distinct_units: stats.current.units.size,
        rates_used: Array.from(stats.current.rates),
        subtitle_modes: Array.from(stats.current.subtitleModes),
        preview_mode: previewDecision.current,
      };
      tracker.finish(summary);
    };
    window.addEventListener("pagehide", finalize);
    return () => {
      window.removeEventListener("pagehide", finalize);
      finalize();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tracker.finish]);

  const currentCue = useMemo(() => {
    if (!data || data.cues.length === 0) return null;
    return data.cues[activeCueIndex(data.cues, player.time)];
  }, [data, player.time]);

  const guidanceAnchorFor = useCallback(
    (target: SeekTarget): GuidanceAnchor | null => {
      if (!data) return null;
      const cue =
        data.cues.find(
          (item) =>
            item.id === target.id ||
            item.utterance_id === target.id ||
            item.words.some((word) => word.id === target.id),
        ) ?? data.cues[0];
      if (!cue) return null;
      return {
        type:
          target.level === "word"
            ? "word"
            : target.level === "chunk"
              ? "chunk"
              : target.level === "phenomenon"
                ? "phenomenon"
                : "sentence",
        id: target.level === "word" ? target.id : cue.utterance_id,
        sentence_id: cue.utterance_id,
        text: target.text,
        ordinal: data.cues.findIndex((item) => item.id === cue.id) + 1,
        start_ms: Math.round(target.start * 1000),
        end_ms: Math.round(target.end * 1000),
        annotation_id: cue.id,
      };
    },
    [data],
  );

  useEffect(() => {
    if (!data) return;
    const cue = currentCue ?? data.cues[0];
    const ordinal = cue ? data.cues.findIndex((item) => item.id === cue.id) + 1 : undefined;
    guidance.configure({
      moduleId: "listening",
      contentItemId: data.segment.id,
      anchor: cue
        ? {
            type: "sentence",
            id: cue.utterance_id,
            sentence_id: cue.utterance_id,
            text: cue.text,
            ordinal,
            start_ms: Math.round(cue.start * 1000),
            end_ms: Math.round(cue.end * 1000),
            annotation_id: cue.id,
          }
        : null,
      layer: level,
      foldState: {
        subtitle_mode: subtitleMode,
        subtitle_layers: subtitleLayers,
        collapsed_groups: subtitleCollapsed,
      },
    });
  }, [
    data,
    currentCue,
    level,
    subtitleMode,
    subtitleLayers,
    subtitleCollapsed,
    guidance.configure,
  ]);

  const units = useMemo<AlignmentUnit[]>(() => {
    if (!data) return [];
    const words: AlignmentUnit[] = data.cues.flatMap((cue) =>
      cue.words.map((word) => ({
        id: word.id,
        level: "word" as const,
        parent_id: cue.id,
        ordinal: word.idx,
        start: word.start,
        end: word.end,
        text: word.surface,
        spoken_text: null,
        phenomenon_kind: null,
        source: "derived",
        confidence: word.confidence,
        is_verified: false,
        word_occurrence_ids: [word.occurrence_id],
        note: null,
      })),
    );
    return [...data.units, ...words];
  }, [data]);

  const hintSnapshot = useMemo<ListeningHintSnapshot>(
    () => ({
      ready: Boolean(data) && !loading,
      replayCount: replaySignal?.count ?? 0,
      replayText: replaySignal?.text ?? null,
      quizAnswered: quizResult.answered,
      quizCorrect: quizResult.correct,
      stalled,
      error: mediaError,
    }),
    [data, loading, replaySignal, quizResult, stalled, mediaError],
  );

  const nearestUnitId = useMemo(() => {
    if (!data) return null;
    let best: AlignmentUnit | null = null;
    for (const unit of units) {
      if (unit.level !== level) continue;
      if (unit.start <= player.time + 0.001 && (!best || unit.start > best.start)) best = unit;
    }
    return best?.id ?? null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [units, level, timeTick]);

  const activeUnitId = player.loop?.unitId ?? selectedUnitId ?? nearestUnitId;
  const subtitle = subtitleLines(currentCue, subtitleMode);

  const focusUnit = useMemo(
    () => units.find((unit) => unit.id === activeUnitId) ?? null,
    [units, activeUnitId],
  );

  const focusCue = useMemo(() => {
    if (!data) return null;
    if (!focusUnit) return currentCue ?? data.cues[0] ?? null;
    return (
      data.cues.find(
        (cue) =>
          cue.id === focusUnit.id ||
          cue.id === focusUnit.parent_id ||
          cue.utterance_id === focusUnit.id ||
          cue.words.some((word) => word.id === focusUnit.id),
      ) ??
      currentCue ??
      data.cues[0] ??
      null
    );
  }, [data, focusUnit, currentCue]);

  const detailsCue = useMemo(
    () => data?.cues.find((cue) => cue.id === detailsCueId) ?? focusCue,
    [data, detailsCueId, focusCue],
  );

  const focusLabel = focusUnit
    ? `${levelLabel(focusUnit.level)} · ${focusUnit.text}`
    : currentCue
      ? `句子 · ${currentCue.text}`
      : "尚未选择";
  const focusTime = focusUnit?.start ?? currentCue?.start ?? 0;

  const openDetails = useCallback((cue: Cue) => {
    setDetailsCueId(cue.id);
    setDetailsOpen(true);
  }, []);

  const pauseFollow = useCallback(() => {
    setFollow((current) => (current ? false : current));
  }, []);

  const ensureSession = useCallback(
    (mode: PreviewMode) => {
      if (!segmentId) return;
      if (!tracker.sessionId) void tracker.startSession(segmentId, mode);
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [segmentId, tracker.sessionId, tracker.startSession],
  );

  const startFromPreview = async () => {
    if (!data) return;
    const dwell = Date.now() - previewOpenedAt.current;
    previewDecision.current = "full";
    setPreviewVisible(false);
    await tracker.startSession(data.segment.id, "full");
    tracker.track("preview_complete", {
      payload: { dwell_ms: dwell, quiz_answered: stats.current.previewQuizAnswered },
    });
  };

  const skipPreview = async (reasonCode: string, reason: string) => {
    if (!data) return;
    const dwell = Date.now() - previewOpenedAt.current;
    previewDecision.current = "skipped";
    setPreviewVisible(false);
    await tracker.startSession(data.segment.id, "skipped");
    tracker.track("preview_skip", {
      reason_code: reasonCode,
      payload: { reason, dwell_ms: dwell },
    });
  };

  const seekTarget = (target: SeekTarget) => {
    markInteraction();
    if (previewVisible) {
      previewDecision.current = "skipped";
      setPreviewVisible(false);
      ensureSession("skipped");
      tracker.track("preview_skip", {
        reason_code: "jump_to_alignment",
        payload: { reason: "从文本标签直接开始", dwell_ms: Date.now() - previewOpenedAt.current },
      });
    } else {
      ensureSession("none");
    }
    activateSeek(player, {
      unitId: target.id,
      label: target.text,
      level: target.level,
      start: target.start,
      end: target.end,
    });
    setSelectedUnitId(target.id);
    const repeats = guidanceReplay.current.id === target.id ? guidanceReplay.current.count + 1 : 1;
    guidanceReplay.current = { id: target.id, count: repeats };
    setReplaySignal({ count: repeats, text: target.text });
    if (repeats >= 2) {
      const anchor = guidanceAnchorFor(target);
      if (anchor) {
        void guidance.evaluateHint(
          [{ kind: "replay", value: repeats, at_ms: Math.round(target.start * 1000) }],
          anchor,
        );
      }
    }
    stats.current.units.add(target.id);
    tracker.track("unit_click", {
      alignment_unit_id: target.id,
      level: target.level,
      start_ms: Math.round(target.start * 1000),
      end_ms: Math.round(target.end * 1000),
      position_ms: Math.round(player.time * 1000),
      payload: { text: target.text },
    });
    tracker.track("loop_start", {
      alignment_unit_id: target.id,
      level: target.level,
      start_ms: Math.round(target.start * 1000),
      end_ms: Math.round(target.end * 1000),
      loop_count: 1,
    });
  };

  const seekCue = (cue: Cue) => seekTarget(cueTarget(cue));

  const seekWord = (_cue: Cue, wordId: string, start: number, end: number, surface: string) => {
    seekTarget({ id: wordId, level: "word", text: surface, start, end });
  };

  const seekFold = (group: FoldGroup) => {
    const range = rangeFromFold(group, subtitleDoc?.tokens ?? []);
    if (range) {
      seekTarget({
        id: range.unitId,
        level: range.level,
        text: range.label,
        start: range.start,
        end: range.end,
      });
    }
  };

  const toggle = () => {
    if (!data) return;
    markInteraction();
    ensureSession("none");
    const position = Math.round(player.time * 1000);
    if (player.playing) {
      tracker.track("pause", { position_ms: position, playback_rate: player.rate });
      player.pause();
    } else {
      tracker.track("play", { position_ms: position, playback_rate: player.rate });
      void player.play();
    }
  };

  const changeRate = (rate: number) => {
    markInteraction();
    player.setRate(rate);
    stats.current.rates.add(rate);
    tracker.track("rate_change", { playback_rate: rate, position_ms: Math.round(player.time * 1000) });
  };

  const changeMode = (mode: SubtitleMode) => {
    markInteraction();
    setSubtitleMode(mode);
    stats.current.subtitleModes.add(mode);
    tracker.track("subtitle_mode", { subtitle_mode: mode, position_ms: Math.round(player.time * 1000) });
    subtitleTelemetry.track(
      "subtitle_mode",
      {
        mode,
        segment_id: data?.segment.id,
        document_id: subtitleDoc?.document_id,
        surface: "listening",
      },
      {
        content_item_id: data?.segment.id ?? null,
        variant: subtitleVariant(mode),
      },
    );
  };

  const seekToken = (token: RenderToken) => {
    seekTarget({
      id: token.anchor.alignment_unit_id,
      level: "word",
      text: token.text,
      start: token.start_ms / 1000,
      end: token.end_ms / 1000,
    });
    subtitleTelemetry.track(
      "subtitle_anchor_click",
      {
        document_id: subtitleDoc?.document_id,
        token_id: token.id,
        alignment_unit_id: token.anchor.alignment_unit_id,
        start_ms: token.start_ms,
        end_ms: token.end_ms,
        segment_id: data?.segment.id,
      },
      {
        content_item_id: data?.segment.id ?? null,
        annotation_id: token.id,
        variant: subtitleVariant(subtitleMode),
      },
    );
  };

  const toggleSubtitleFold = (group: FoldGroup) => {
    const collapsed = subtitleCollapsed.includes(group.id);
    setSubtitleCollapsed(
      collapsed ? subtitleCollapsed.filter((id) => id !== group.id) : [...subtitleCollapsed, group.id],
    );
    subtitleTelemetry.track(
      "subtitle_fold",
      {
        group_id: group.id,
        kind: group.kind,
        collapsed: !collapsed,
        document_id: subtitleDoc?.document_id,
        segment_id: data?.segment.id,
      },
      {
        content_item_id: data?.segment.id ?? null,
        annotation_id: group.id,
        variant: subtitleVariant(subtitleMode),
      },
    );
  };

  const changeSubtitleLayer = (id: LayerId) => {
    const next = toggleLayer(subtitleLayers, id);
    setSubtitleLayers(next);
    subtitleTelemetry.track(
      "subtitle_layer",
      {
        layer_id: id,
        enabled: next[id],
        document_id: subtitleDoc?.document_id,
        segment_id: data?.segment.id,
      },
      {
        content_item_id: data?.segment.id ?? null,
        variant: subtitleVariant(subtitleMode),
      },
    );
  };

  const changeLevel = (next: Level) => {
    markInteraction();
    setLevel(next);
    setSelectedUnitId(null);
    tracker.track("level_mode", { level_mode: next, position_ms: Math.round(player.time * 1000) });
  };

  const scrubStart = () => {
    markInteraction();
    scrubFrom.current = player.time;
  };

  const scrub = (seconds: number) => {
    player.seek(seconds, { loop: null });
  };

  const scrubEnd = (seconds: number) => {
    const from = scrubFrom.current;
    const position = Math.round(seconds * 1000);
    tracker.track("seek", {
      position_ms: position,
      payload: { from_ms: Math.round(from * 1000), delta_ms: position - Math.round(from * 1000) },
    });
    if (from - seconds > 2) {
      tracker.track("replay", {
        position_ms: position,
        payload: { from_ms: Math.round(from * 1000) },
      });
    }
  };

  const toggleLoop = (enabled: boolean) => {
    player.setLoopEnabled(enabled);
    if (!enabled) {
      setSelectedUnitId(null);
      tracker.track("loop_complete", {
        loop_count: player.loopCount | 0,
        payload: { cancelled: true },
      });
    }
  };

  const clearLoop = () => {
    player.clearLoop();
    setSelectedUnitId(null);
  };

  const source = (next: "video" | "audio") => player.switchSource(next);

  const handleHintAction = useCallback(
    (action: ListeningHintAction) => {
      markInteraction();
      switch (action) {
        case "play_current":
          if (!player.playing) toggle();
          break;
        case "slow_listen":
          changeRate(0.75);
          if (!player.playing) toggle();
          break;
        case "loop_sentence":
          if (currentCue) seekCue(currentCue);
          break;
        case "open_pronunciation": {
          const cue = focusCue ?? currentCue;
          if (!cue) break;
          if (sentencePhenomena(units, cue.id).length > 0) {
            setPronunciationRequest({ cueId: cue.id, nonce: Date.now() });
          } else {
            seekCue(cue);
          }
          break;
        }
        case "retry_media":
          setMediaError(null);
          setMediaRetryKey((current) => current + 1);
          if (player.source === "video" && data?.media.audio_url) source("audio");
          else if (data?.media.video_url) source("video");
          break;
        case "play_blind":
          setCaptionsVisible(false);
          if (!player.playing) toggle();
          break;
      }
    },
    [currentCue, data, focusCue, player.playing, player.source, units],
  );

  const feedback = (helpful: boolean) => {
    setFeedbackGiven(helpful ? "up" : "down");
    tracker.track("feedback", {
      position_ms: Math.round(player.time * 1000),
      payload: { helpful, segment_id: data?.segment.id, level },
    });
  };

  const trackFromGate = (type: EventType, payload?: Record<string, unknown>, reasonCode?: string) => {
    if (type === "preview_quiz_answer") stats.current.previewQuizAnswered += 1;
    tracker.track(type, { payload, reason_code: reasonCode ?? null });
  };

  if (loading) {
    return (
      <div className="page-state">
        <div className="spinner" />
        <p>正在加载 Segment 01 的媒体与多粒度对齐…</p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="page-state error">
        <p className="eyebrow">LOAD FAILED</p>
        <h2>无法打开听力播放器</h2>
        <p>{error ?? "未知错误"}</p>
        <p className="hint">
          确认数据库已迁移并执行 <code>make seed</code>，API 运行在 <code>127.0.0.1:8000</code>，媒体已通过{" "}
          <code>make demo-media</code> 复制。
        </p>
      </div>
    );
  }

  return (
    <div className="listening-page study-page">
      <header className="page-hero study-hero">
        <div className="hero-copy">
          <p className="eyebrow">
            {t("page.listening.title")} ·{" "}
            {data.segment.segment_label ??
              `SEGMENT ${String(Math.max(1, data.segment.idx)).padStart(2, "0")}`}
          </p>
          <h1>{data.segment.title ?? "Segment 01"}</h1>
          <p className="hero-summary">{data.segment.summary}</p>
          {data.segment.draft ? (
            <p className="listening-draft-note" data-listening="draft-note">
              {data.segment.draft_note ?? "草稿版 · 转写可能有个别误差"}
            </p>
          ) : null}
          <p className="study-hero-hint">
            舞台固定在顶部 · 右侧逐句稿 · 点选只在当前容器定位
          </p>
        </div>
        <div className="hero-actions">
          {data.preview ? (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => {
                previewDecision.current = "partial";
                setPreviewVisible(true);
              }}
            >
              重新打开预看
            </button>
          ) : null}
          {segments.length > 1 ? (
            <select
              className="segment-select"
              value={segmentId ?? ""}
              onChange={(event) => setSegmentId(event.target.value)}
            >
              {segments.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.title ?? `Segment ${item.idx}`}
                </option>
              ))}
            </select>
          ) : null}
        </div>
      </header>

      <OnboardingCard moduleId="listening" controller={onboarding} />

      <div className="study-workspace listen-workspace">
        <div className="study-main listen-main">
          <div className="stage-sticky">
            {previewVisible && data.preview ? (
              <PreviewGate
                preview={data.preview}
                onStart={() => void startFromPreview()}
                onSkip={(reasonCode, reason) => void skipPreview(reasonCode, reason)}
                onTrack={trackFromGate}
                onQuizResult={setQuizResult}
              />
            ) : (
              <>
                <MediaStage
                  data={data}
                  player={player}
                  activeCue={currentCue}
                  subtitle={subtitle}
                  subtitleLabel={`${subtitleModeLabel(subtitleMode)}字幕`}
                  captionsVisible={captionsVisible}
                  onCaptionsToggle={() => setCaptionsVisible((visible) => !visible)}
                  onToggle={toggle}
                  onScrubStart={scrubStart}
                  onScrub={scrub}
                  onScrubEnd={scrubEnd}
                  onRate={changeRate}
                  onSource={source}
                  onLoopToggle={toggleLoop}
                  onClearLoop={clearLoop}
                  onSeekCue={seekCue}
                  onSeekWord={seekWord}
                  onMediaError={setMediaError}
                  errorResetKey={mediaRetryKey}
                />
                <div className="stage-toolbar">
                  <div className="stage-focus" data-testid="selected-item">
                    <span className="eyebrow">NOW</span>
                    <b title={focusLabel}>{focusLabel}</b>
                    <span className="stage-focus-time">{formatTime(focusTime)}</span>
                  </div>
                  <div className="stage-tools">
                    <button
                      type="button"
                      className={follow ? "follow-status live" : "follow-status paused"}
                      data-testid="follow-status"
                      aria-pressed={follow}
                      onClick={() => setFollow((current) => !current)}
                      title="手动滚动或点选会暂停自动跟随；点此恢复"
                    >
                      {follow ? "跟随播放：开" : "跟随播放：关"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary btn-small"
                      data-testid="open-details"
                      disabled={!detailsCue}
                      onClick={() => detailsCue && openDetails(detailsCue)}
                    >
                      七层标注
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>

          <details className="study-meta-drawer" data-testid="details-feedback">
            <summary>
              <span className="eyebrow">DETAILS · 详情 / 反馈</span>
              <span>素材信息、会话遥测与材料反馈</span>
            </summary>
            <div className="study-meta-grid">
              <section className="meta-card">
                <p className="eyebrow">MATERIAL</p>
                <dl className="meta-list">
                  <div>
                    <dt>来源</dt>
                    <dd>{data.segment.source_title}</dd>
                  </div>
                  {data.segment.channel_name ? (
                    <div>
                      <dt>频道</dt>
                      <dd>{data.segment.channel_name}</dd>
                    </div>
                  ) : null}
                  <div>
                    <dt>时长</dt>
                    <dd>{formatTime(data.media.duration_seconds)}</dd>
                  </div>
                  <div>
                    <dt>说话人</dt>
                    <dd>{uniqueSpeakers(data.cues).join(" / ")}</dd>
                  </div>
                  <div>
                    <dt>许可</dt>
                    <dd>
                      {data.media.license_status} · {data.media.retention_policy}
                    </dd>
                  </div>
                </dl>
                <p className="meta-note">
                  临时视频仅用于验证三同步交互，不写入 media_assets。正式发布前需替换为已授权素材。
                </p>
              </section>

              <section className="telemetry-card">
                <p className="eyebrow">SESSION TELEMETRY</p>
                <div className="telemetry-rows">
                  <div>
                    <span>会话</span>
                    <b>{tracker.sessionId ? tracker.sessionId.slice(0, 8) : "尚未建立"}</b>
                  </div>
                  <div>
                    <span>当前层级</span>
                    <b>{levelLabel(level)}</b>
                  </div>
                  <div>
                    <span>循环次数</span>
                    <b>{player.loopCount}</b>
                  </div>
                  <div>
                    <span>预看决定</span>
                    <b>
                      {previewDecision.current === "none"
                        ? "未预看"
                        : previewDecision.current === "full"
                          ? "完整预看"
                          : "已跳过"}
                    </b>
                  </div>
                </div>
                <p className="telemetry-note">
                  事件按匿名 UUID 记录，不包含账号身份；用于复习调度、难度自适应与内容质量评估。
                </p>
                {tracker.error ? <p className="tracker-error">遥测暂不可用：{tracker.error}</p> : null}
              </section>

              <section className="feedback-card">
                <p className="eyebrow">FEEDBACK</p>
                <h3>这段材料对你有帮助吗？</h3>
                {feedbackGiven ? (
                  <p className="feedback-thanks">已记录，谢谢。你的反馈会进入内容质量评估。</p>
                ) : (
                  <div className="feedback-actions">
                    <button
                      type="button"
                      className="btn btn-secondary"
                      data-testid="feedback-helpful"
                      onClick={() => feedback(true)}
                    >
                      有帮助
                    </button>
                    <button type="button" className="btn btn-ghost" onClick={() => feedback(false)}>
                      不太适合
                    </button>
                  </div>
                )}
              </section>

              <section className="license-card">
                <p className="eyebrow">SOURCE &amp; LICENSE</p>
                <p>
                  素材：{data.segment.source_title}
                  {data.segment.channel_name ? ` · ${data.segment.channel_name}` : ""}
                </p>
                <p>
                  许可状态：{data.media.license_status}；
                  {data.media.license_note ?? "仅限本地研究演示，不对外分发。"}
                </p>
                <p>本页只记录匿名学习事件与聚合反馈，不包含账号身份或原始录音。</p>
              </section>
            </div>
          </details>
        </div>

        <aside className="study-side listen-side-scroll">
          <SentenceModule
            cues={data.cues}
            mode={subtitleMode}
            activeCueId={currentCue?.id ?? null}
            follow={follow}
            units={units}
            onModeChange={changeMode}
            onFollowChange={setFollow}
            onManualInteract={pauseFollow}
            onSeekCue={seekCue}
            onOpenDetails={openDetails}
            onSeekUnit={(unit) => seekTarget(unit)}
            pronunciationRequest={pronunciationRequest}
          />

          <AlignmentExplorer
            units={units}
            counts={data.levels}
            level={level}
            activeUnitId={activeUnitId}
            loopEnabled={player.loopEnabled}
            follow={follow}
            onManualInteract={pauseFollow}
            onLevelChange={changeLevel}
            onSelect={(unit) => seekTarget(unit)}
            onLoopToggle={toggleLoop}
          />
        </aside>
      </div>

      <DetailsDrawer
        open={detailsOpen}
        title={
          detailsCue
            ? `第 ${data.cues.findIndex((cue) => cue.id === detailsCue.id) + 1} 句 · ${detailsCue.speaker}`
            : "七层标注"
        }
        onClose={() => setDetailsOpen(false)}
      >
        <CueDetailsPanel
          cue={detailsCue}
          cues={data.cues}
          units={units}
          time={player.time}
          mode={subtitleMode}
          level={level}
          loopUnitId={player.loop?.unitId ?? null}
          document={subtitleDoc}
          layers={subtitleLayers}
          collapsedGroups={subtitleCollapsed}
          follow={follow}
          selectedUnitId={selectedUnitId}
          onManualInteract={pauseFollow}
          onSeekCue={seekCue}
          onSeekWord={seekWord}
          onSeekPhenomenon={(unit) => seekTarget(unit)}
          onTokenSeek={seekToken}
          onFoldSeek={seekFold}
          onFoldToggle={toggleSubtitleFold}
          onLayerToggle={changeSubtitleLayer}
        />
      </DetailsDrawer>

      {!guidance.open ? (
        <ListeningHintDock
          contentItemId={data.segment.id}
          snapshot={hintSnapshot}
          blocked={previewVisible}
          onAction={handleHintAction}
        />
      ) : null}
    </div>
  );
}
