import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, PointerEvent as ReactPointerEvent } from "react";
import {
  FLOW_PX_PER_MS,
  buildLocalStructure,
  flowPinOffset,
  flowScrollTop,
  localStructureShift,
  readingLinePx,
  virtualWindow,
} from "./flow";
import { activeToken } from "./timing";
import { visibleTranslation } from "./language";
import type {
  SentenceStatus,
} from "./timing";
import type { TimedToken, TranscriptSentence, TreeNode } from "./types";

interface FlowLayerProps {
  sentences: TranscriptSentence[];
  tokensBySentence: Map<string, TimedToken[]>;
  childrenByParent: Map<string, TreeNode[]>;
  currentSentenceUid: string | null;
  status: SentenceStatus;
  playheadMs: number;
  durationMs: number;
  follow: boolean;
  paused: boolean;
  selectedSentenceUid: string | null;
  selectedTokenUid: string | null;
  showTranslation: boolean;
  onSentencePress: (uid: string, shiftKey: boolean) => void;
  onSentenceLoop: (uid: string) => void;
  onTokenPress: (uid: string) => void;
  onNodePress: (uid: string) => void;
  onManualScroll: () => void;
  onResumeFollow: () => void;
  onClearSelection: () => void;
}

const REDUCED_MOTION =
  typeof window !== "undefined" && window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)")
    : null;

function sentenceStartValue(sentence: TranscriptSentence): number {
  return Number.isFinite(sentence.startMs) ? Number(sentence.startMs) : 0;
}

function speakerLabel(sentence: TranscriptSentence): string {
  return sentence.speakerLabel ?? sentence.speaker_label ?? "";
}

function colorToken(sentence: TranscriptSentence): string {
  return sentence.colorToken ?? sentence.color_token ?? "neutral";
}

export function FlowLayer({
  sentences,
  tokensBySentence,
  childrenByParent,
  currentSentenceUid,
  status,
  playheadMs,
  durationMs,
  follow,
  paused,
  selectedSentenceUid,
  selectedTokenUid,
  showTranslation,
  onSentencePress,
  onSentenceLoop,
  onTokenPress,
  onNodePress,
  onManualScroll,
  onResumeFollow,
  onClearSelection,
}: FlowLayerProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const [height, setHeight] = useState(0);
  const [manualAnchor, setManualAnchor] = useState<number | null>(null);
  const [focusedIndex, setFocusedIndex] = useState<number | null>(null);
  const [localShift, setLocalShift] = useState(0);
  const localRef = useRef<HTMLDivElement | null>(null);
  const followRef = useRef(follow);
  const playheadRef = useRef(playheadMs);
  const manualAtRef = useRef(0);
  const smoothUntilRef = useRef(0);
  const scrollRafRef = useRef(0);
  const pointerRef = useRef<{ x: number; y: number } | null>(null);
  const previousFollowRef = useRef(follow);
  const suppressClickRef = useRef(false);
  followRef.current = follow;
  playheadRef.current = playheadMs;

  const ordered = useMemo(
    () =>
      [...sentences].sort(
        (a, b) => a.ordinal - b.ordinal || sentenceStartValue(a) - sentenceStartValue(b),
      ),
    [sentences],
  );
  const activeIndex = useMemo(
    () => ordered.findIndex((sentence) => sentence.uid === currentSentenceUid),
    [ordered, currentSentenceUid],
  );
  const selectedIndex = useMemo(
    () => ordered.findIndex((sentence) => sentence.uid === selectedSentenceUid),
    [ordered, selectedSentenceUid],
  );
  const flowWindow = useMemo(
    () => virtualWindow(ordered.length, activeIndex >= 0 ? activeIndex : null, manualAnchor, selectedIndex >= 0 ? selectedIndex : null),
    [ordered.length, activeIndex, manualAnchor, selectedIndex],
  );
  const visible = ordered.slice(flowWindow.start, flowWindow.end);
  const maxStart = ordered.reduce(
    (max, sentence) => Math.max(max, sentenceStartValue(sentence)),
    0,
  );
  const contentHeight = Math.ceil(
    readingLinePx(height) + Math.max(durationMs, maxStart) * FLOW_PX_PER_MS + height,
  );

  const local = useMemo(
    () =>
      paused && currentSentenceUid
        ? buildLocalStructure(childrenByParent, currentSentenceUid, playheadMs)
        : { chunks: [], currentChunkUid: null, words: [], currentWordUid: null },
    [paused, currentSentenceUid, childrenByParent, playheadMs],
  );

  useLayoutEffect(() => {
    const element = scrollRef.current;
    const localElement = localRef.current;
    if (!paused || !element || !localElement || activeIndex < 0) {
      if (localShift !== 0) setLocalShift(0);
      return;
    }
    const compute = () => {
      const active = element.querySelector(
        `[data-wb='flow-sentence'][data-flow-index='${activeIndex}']`,
      );
      const localBox = localRef.current?.getBoundingClientRect();
      if (!active || !localBox) return;
      const following = [...element.querySelectorAll<HTMLElement>("[data-wb='flow-sentence']")]
        .map((node) => ({
          node,
          index: Number(node.getAttribute("data-flow-index")),
        }))
        .filter((item) => item.index > activeIndex);
      if (following.length === 0) {
        setLocalShift(0);
        return;
      }
      const nextTops = following.map(
        (item) => item.node.getBoundingClientRect().top - localShift,
      );
      const desired = localStructureShift(localBox.bottom, nextTops);
      setLocalShift((previous) =>
        Math.abs(previous - desired) > 0.5 ? desired : previous,
      );
    };
    compute();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(compute);
    observer.observe(localElement);
    observer.observe(element);
    return () => observer.disconnect();
  }, [
    paused,
    activeIndex,
    currentSentenceUid,
    playheadMs,
    showTranslation,
    height,
    localShift,
    local.chunks.length,
    local.words.length,
  ]);

  useEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    const update = () => setHeight(element.clientHeight);
    update();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const element = scrollRef.current;
    if (element) element.scrollTop = flowScrollTop(playheadMs);
    previousFollowRef.current = follow;
    // Only the first frame needs an explicit position; the rAF loop owns follow.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    if (follow && !previousFollowRef.current) {
      const target = flowScrollTop(playheadMs);
      if (REDUCED_MOTION?.matches) {
        element.scrollTop = target;
      } else {
        smoothUntilRef.current = performance.now() + 240;
        element.scrollTo({ top: target, behavior: "smooth" });
      }
    }
    previousFollowRef.current = follow;
  }, [follow, playheadMs]);

  useEffect(() => {
    let raf = 0;
    const tick = (now: number) => {
      const element = scrollRef.current;
      if (element && followRef.current && now >= smoothUntilRef.current) {
        const target = flowScrollTop(playheadRef.current);
        if (Math.abs(element.scrollTop - target) > 1 && now - manualAtRef.current > 300) {
          element.scrollTop = target;
        }
      }
      raf = window.requestAnimationFrame(tick);
    };
    raf = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(raf);
  }, []);

  const onScroll = () => {
    const element = scrollRef.current;
    if (!element) return;
    if (scrollRafRef.current) return;
    scrollRafRef.current = window.requestAnimationFrame(() => {
      scrollRafRef.current = 0;
      const scrollTop = element.scrollTop;
      if (!followRef.current) {
        const reading = readingLinePx(element.clientHeight);
        const time = (scrollTop + reading) / FLOW_PX_PER_MS;
        let index = 0;
        for (let i = 0; i < ordered.length; i += 1) {
          if (sentenceStartValue(ordered[i]) <= time) index = i;
          else break;
        }
        setManualAnchor(index);
        setFocusedIndex(index);
      }
    });
  };

  const markManual = () => {
    manualAtRef.current = performance.now();
    if (followRef.current) onManualScroll();
    const element = scrollRef.current;
    if (element) {
      const reading = readingLinePx(element.clientHeight);
      const time = (element.scrollTop + reading) / FLOW_PX_PER_MS;
      let index = 0;
      for (let i = 0; i < ordered.length; i += 1) {
        if (sentenceStartValue(ordered[i]) <= time) index = i;
        else break;
      }
      setManualAnchor(index);
      setFocusedIndex(index);
    }
  };

  const handlePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    pointerRef.current = { x: event.clientX, y: event.clientY };
    suppressClickRef.current = false;
  };

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const pointer = pointerRef.current;
    if (!pointer) return;
    if (Math.hypot(event.clientX - pointer.x, event.clientY - pointer.y) > 6) {
      suppressClickRef.current = true;
      markManual();
    }
  };

  const handlePointerUp = () => {
    pointerRef.current = null;
  };

  const focusSentence = (index: number) => {
    const bounded = Math.max(0, Math.min(ordered.length - 1, index));
    setFocusedIndex(bounded);
    if (bounded >= flowWindow.start && bounded < flowWindow.end) {
      const element = scrollRef.current?.querySelector<HTMLElement>(
        `[data-flow-index="${bounded}"]`,
      );
      element?.focus();
    } else {
      setManualAnchor(bounded);
    }
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const base = focusedIndex ?? (activeIndex >= 0 ? activeIndex : 0);
      focusSentence(base + (event.key === "ArrowDown" ? 1 : -1));
      return;
    }
    if (event.key === "PageDown" || event.key === "PageUp" || event.key === "Home" || event.key === "End") {
      if (followRef.current) markManual();
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      const index = focusedIndex ?? activeIndex;
      if (index >= 0 && ordered[index]) onSentencePress(ordered[index].uid, event.shiftKey);
    }
  };

  const translateFor = (sentence: TranscriptSentence, isActive: boolean, index: number) => {
    const start = sentenceStartValue(sentence);
    if (follow && isActive) {
      const offset = flowPinOffset(start, playheadMs);
      return `translateY(calc(-50% + ${offset}px))`;
    }
    if (!isActive && index > activeIndex && localShift > 0) {
      return `translateY(calc(-50% + ${localShift}px))`;
    }
    return "translateY(-50%)";
  };

  if (ordered.length === 0) {
    return (
      <section
        className="wb-flow"
        data-wb="flow"
        aria-label="歌词流"
      >
        <div className="wb-flow-empty" data-wb="flow-empty">
          暂无转写
        </div>
      </section>
    );
  }

  return (
    <section
      className="wb-flow"
      data-wb="flow"
      aria-label="歌词流"
      style={
        {
          "--flow-height": `${height}px`,
        } as CSSProperties
      }
    >
      <div
        ref={scrollRef}
        className={`wb-flow-scroll${follow ? " is-following" : ""}`}
        data-wb="flow-scroll"
        role="list"
        aria-label="歌词流句子"
        tabIndex={0}
        onScroll={onScroll}
        onTouchMove={() => {
          if (followRef.current) markManual();
        }}
        onWheel={(event) => {
          if (Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
          if (follow) markManual();
        }}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={handlePointerUp}
        onKeyDown={handleKeyDown}
        onMouseDown={(event) => {
          if (event.target === scrollRef.current) onClearSelection();
        }}
      >
        <div className="wb-flow-spacer" style={{ height: contentHeight }} aria-hidden="true" />
        {visible.map((sentence, offset) => {
          const index = flowWindow.start + offset;
          const isActive = sentence.uid === currentSentenceUid;
          const isSelected = sentence.uid === selectedSentenceUid;
          const isFocused = focusedIndex === index;
          const tokens = tokensBySentence.get(sentence.uid) ?? [];
          const currentToken = isActive
            ? activeToken(tokens, playheadMs)
            : null;
          const start = sentenceStartValue(sentence);
          return (
            <div
              key={sentence.uid}
              className={[
                "wb-flow-block",
                isActive ? "is-current" : "",
                isSelected ? "is-selected" : "",
                isFocused ? "is-focused" : "",
                status === "tail" && isActive ? "is-tail" : "",
              ]
                .filter(Boolean)
                .join(" ")}
              data-wb="flow-sentence"
              data-flow-uid={sentence.uid}
              data-flow-index={index}
              data-start-ms={start}
              data-end-ms={Number.isFinite(sentence.endMs) ? sentence.endMs : undefined}
              data-current={isActive ? "true" : undefined}
              data-status={isActive ? status : undefined}
              data-local-shift={!isActive && localShift > 0 ? Math.round(localShift) : undefined}
              aria-current={isActive ? "true" : undefined}
              role="listitem"
              tabIndex={isFocused || (focusedIndex === null && isActive) ? 0 : -1}
              style={{
                top: readingLinePx(height) + start * FLOW_PX_PER_MS,
                transform: translateFor(sentence, isActive, index),
              }}
              onClick={(event) => {
                if (suppressClickRef.current) {
                  suppressClickRef.current = false;
                  return;
                }
                onSentencePress(sentence.uid, event.shiftKey);
              }}
              onDoubleClick={(event) => {
                event.stopPropagation();
                onSentenceLoop(sentence.uid);
              }}
              onFocus={() => setFocusedIndex(index)}
            >
              <div className="wb-flow-meta">
                <span className={`wb-speaker-dot wb-speaker-${colorToken(sentence)}`} aria-hidden />
                {speakerLabel(sentence) && (
                  <span className="wb-flow-speaker">{speakerLabel(sentence)}</span>
                )}
                {isActive && status === "upcoming" && (
                  <span className="wb-flow-pending" data-wb="flow-pending">
                    待开始
                  </span>
                )}
                <span className="wb-time wb-flow-time">
                  句 {index + 1} · {formatFlowTime(start)}
                </span>
              </div>
              <p className="wb-flow-text">
                {tokens.length > 0
                  ? tokens.map((token, tokenIndex) => (
                      <span
                        key={`${token.uid}-${tokenIndex}`}
                        className={[
                          "wb-token",
                          "wb-flow-token",
                          isActive && token.uid === currentToken?.uid ? "is-current-token" : "",
                          token.uid === selectedTokenUid ? "is-selected-token" : "",
                          token.interpolated ? "is-interpolated" : "",
                        ]
                          .filter(Boolean)
                          .join(" ")}
                        data-wb="flow-token"
                        data-token-uid={token.uid}
                        data-start-ms={token.fromMs}
                        data-end-ms={token.toMs}
                        data-current={
                          isActive && token.uid === currentToken?.uid ? "true" : undefined
                        }
                        data-interpolated={token.interpolated ? "true" : undefined}
                        title={token.interpolated ? "按句内比例估算" : undefined}
                        onClick={(event) => {
                          event.stopPropagation();
                          if (suppressClickRef.current) return;
                          onTokenPress(token.uid);
                        }}
                      >
                        {token.text}
                        {tokenIndex < tokens.length - 1 ? " " : ""}
                      </span>
                    ))
                  : sentence.text}
              </p>
              {visibleTranslation(showTranslation, sentence) ? (
                <p className="wb-flow-translation" data-wb="flow-translation">
                  {visibleTranslation(showTranslation, sentence)}
                </p>
              ) : null}
              {isActive && paused && (local.chunks.length > 0 || local.words.length > 0) ? (
                <div ref={localRef} className="wb-flow-local" data-wb="flow-local" data-expanded="true">
                  <div className="wb-flow-chunks" role="group" aria-label="当前句语块">
                    {local.chunks.map((chunk) => (
                      <button
                        type="button"
                        key={chunk.uid}
                        className={chunk.uid === local.currentChunkUid ? "is-current" : ""}
                        data-wb="flow-chunk"
                        data-chunk-uid={chunk.uid}
                        data-start-ms={chunk.startMs ?? undefined}
                        data-end-ms={chunk.endMs ?? undefined}
                        data-current={chunk.uid === local.currentChunkUid ? "true" : undefined}
                        onClick={(event) => {
                          event.stopPropagation();
                          onNodePress(chunk.uid);
                        }}
                      >
                        {chunk.text ?? chunk.label ?? "语块"}
                      </button>
                    ))}
                  </div>
                  {local.words.length > 0 && (
                    <div className="wb-flow-words" role="group" aria-label="当前语块词">
                      {local.words.map((word) => (
                        <button
                          type="button"
                          key={word.uid}
                          className={word.uid === local.currentWordUid ? "is-current" : ""}
                          data-wb="flow-word"
                          data-word-uid={word.uid}
                          data-start-ms={word.startMs ?? undefined}
                          data-end-ms={word.endMs ?? undefined}
                          data-current={word.uid === local.currentWordUid ? "true" : undefined}
                          data-interpolated={
                            word.timingSource === "seed_interpolated" ? "true" : undefined
                          }
                          onClick={(event) => {
                            event.stopPropagation();
                            onNodePress(word.uid);
                          }}
                        >
                          {word.text ?? word.label ?? "词"}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ) : null}
            </div>
          );
        })}
      </div>
      {status === "gap" && (
        <div className="wb-flow-gap" data-wb="flow-gap" aria-hidden="true">
          …
        </div>
      )}
      <div className="wb-flow-reading-line" aria-hidden="true" />
      {!follow && (
        <button
          type="button"
          className="wb-flow-resume"
          data-wb="flow-follow-restore"
          onClick={onResumeFollow}
        >
          恢复跟随
        </button>
      )}
    </section>
  );
}

function formatFlowTime(ms: number): string {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}
