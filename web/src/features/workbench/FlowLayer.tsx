import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, PointerEvent as ReactPointerEvent } from "react";
import {
  FLOW_RADIUS_DESKTOP,
  FLOW_RADIUS_MOBILE,
  buildLocalStructure,
  clampScrollTop,
  flowScrollTarget,
  flowWindow,
  localGroupScrollTarget,
  pauseGapMs,
} from "./flow";
import { formatClock } from "./layout";
import { activeToken } from "./timing";
import { visibleTranslation } from "./language";
import type { SentenceStatus } from "./timing";
import type { TimedToken, TranscriptSentence, TreeNode } from "./types";

interface FlowLayerProps {
  sentences: TranscriptSentence[];
  tokensBySentence: Map<string, TimedToken[]>;
  childrenByParent: Map<string, TreeNode[]>;
  currentSentenceUid: string | null;
  status: SentenceStatus;
  playheadMs: number;
  follow: boolean;
  paused: boolean;
  selectedSentenceUid: string | null;
  selectedTokenUid: string | null;
  showTranslation: boolean;
  subtitleSize: number;
  compact: boolean;
  onSentencePress: (uid: string, shiftKey: boolean) => void;
  onSentenceLoop: (uid: string) => void;
  onTokenPress: (uid: string) => void;
  onNodePress: (uid: string) => void;
  onManualScroll: () => void;
  onResumeFollow: () => void;
  onClearSelection: () => void;
}

function sentenceStartValue(sentence: TranscriptSentence): number {
  return Number.isFinite(sentence.startMs) ? Number(sentence.startMs) : 0;
}

function sentenceEndValue(sentence: TranscriptSentence): number {
  return Number.isFinite(sentence.endMs) ? Number(sentence.endMs) : sentenceStartValue(sentence);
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
  follow,
  paused,
  selectedSentenceUid,
  selectedTokenUid,
  showTranslation,
  subtitleSize,
  compact,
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
  const [focusedIndex, setFocusedIndex] = useState<number | null>(null);
  const followRef = useRef(follow);
  const pointerRef = useRef<{ x: number; y: number } | null>(null);
  const suppressClickRef = useRef(false);
  const lastAutoScrollAtRef = useRef(0);
  const positionedRef = useRef(false);
  followRef.current = follow;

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
  const playheadIndex = useMemo(() => {
    let index = -1;
    for (let i = 0; i < ordered.length; i += 1) {
      if (sentenceStartValue(ordered[i]) <= playheadMs) index = i;
      else break;
    }
    return index;
  }, [ordered, playheadMs]);
  const centerIndex = activeIndex >= 0 ? activeIndex : focusedIndex ?? playheadIndex;
  const window = useMemo(
    () =>
      flowWindow(
        ordered.length,
        centerIndex,
        compact ? FLOW_RADIUS_MOBILE : FLOW_RADIUS_DESKTOP,
      ),
    [ordered.length, centerIndex, compact],
  );
  const visible = ordered.slice(window.start, window.end);

  const local = useMemo(
    () =>
      paused && currentSentenceUid
        ? buildLocalStructure(childrenByParent, currentSentenceUid, playheadMs)
        : {
            chunks: [],
            currentChunkUid: null,
            aboveChunks: [],
            belowChunks: [],
            words: [],
            currentWordUid: null,
          },
    [paused, currentSentenceUid, childrenByParent, playheadMs],
  );
  const localExpanded = Boolean(
    paused &&
      currentSentenceUid &&
      (local.aboveChunks.length > 0 ||
        local.belowChunks.length > 0 ||
        local.words.length > 0),
  );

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
    setFocusedIndex(null);
  }, [activeIndex]);

  useLayoutEffect(() => {
    const element = scrollRef.current;
    if (!element || height === 0) return;
    if (!follow && positionedRef.current && !localExpanded) return;
    const index = activeIndex >= 0 ? activeIndex : playheadIndex;
    if (index < 0) return;
    const node = element.querySelector<HTMLElement>(
      `[data-wb='flow-sentence'][data-flow-index='${index}']`,
    );
    if (!node) return;
    const scrollRect = element.getBoundingClientRect();
    const blockRect = node.getBoundingClientRect();
    const top = blockRect.top - scrollRect.top + element.scrollTop;
    const target = localExpanded
      ? localGroupScrollTarget(top, blockRect.height, height)
      : flowScrollTarget(top, blockRect.height, height);
    const next = clampScrollTop(target, element.scrollHeight, element.clientHeight);
    if (Math.abs(element.scrollTop - next) > 1) {
      lastAutoScrollAtRef.current = performance.now();
      element.scrollTop = next;
    }
    positionedRef.current = true;
  }, [
    activeIndex,
    playheadIndex,
    follow,
    paused,
    localExpanded,
    height,
    showTranslation,
    subtitleSize,
    local.currentChunkUid,
    local.chunks.length,
    local.words.length,
  ]);

  const markManual = () => {
    if (!followRef.current) return;
    lastAutoScrollAtRef.current = performance.now();
    onManualScroll();
  };

  const onScroll = () => {
    if (!followRef.current) return;
    if (performance.now() - lastAutoScrollAtRef.current < 250) return;
    onManualScroll();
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
    const bounded = Math.max(window.start, Math.min(window.end - 1, index));
    setFocusedIndex(bounded);
    const element = scrollRef.current?.querySelector<HTMLElement>(
      `[data-flow-index="${bounded}"]`,
    );
    element?.focus();
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const base = focusedIndex ?? (activeIndex >= 0 ? activeIndex : window.start);
      focusSentence(base + (event.key === "ArrowDown" ? 1 : -1));
      return;
    }
    if (event.key === "PageDown" || event.key === "PageUp" || event.key === "Home" || event.key === "End") {
      if (event.key === "Home") {
        event.preventDefault();
        focusSentence(window.start);
      } else if (event.key === "End") {
        event.preventDefault();
        focusSentence(window.end - 1);
      } else if (followRef.current) {
        markManual();
      }
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      const index = focusedIndex ?? activeIndex;
      if (index >= 0 && ordered[index]) onSentencePress(ordered[index].uid, event.shiftKey);
    }
  };

  const renderChunk = (chunk: TreeNode) => (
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
  );

  if (ordered.length === 0) {
    return (
      <section className="wb-flow" data-wb="flow" aria-label="歌词流">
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
      data-flow-count={visible.length}
      data-flow-total={ordered.length}
      data-flow-window-start={window.start}
      data-flow-window-end={window.end}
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
        onTouchMove={markManual}
        onWheel={(event) => {
          if (Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
          markManual();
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
        <div
          className="wb-flow-pad is-top"
          style={{ height: `${Math.max(0, height * 0.6)}px` }}
          aria-hidden="true"
        />
        {visible.map((sentence, offset) => {
          const index = window.start + offset;
          const previous = offset > 0 ? visible[offset - 1] : null;
          const gap = previous
            ? pauseGapMs(sentenceEndValue(previous), sentenceStartValue(sentence))
            : 0;
          const isActive = sentence.uid === currentSentenceUid;
          const isSelected = sentence.uid === selectedSentenceUid;
          const isFocused = focusedIndex === index;
          const tokens = tokensBySentence.get(sentence.uid) ?? [];
          const currentToken = isActive ? activeToken(tokens, playheadMs) : null;
          const start = sentenceStartValue(sentence);
          const showLocal = isActive && localExpanded;
          return (
            <Fragment key={sentence.uid}>
              {gap > 0 && (
                <div
                  className="wb-flow-pause"
                  data-wb="flow-pause"
                  data-gap-ms={Math.round(gap)}
                  aria-hidden="true"
                >
                  停 {formatClock(gap)}
                </div>
              )}
              <div
                className={[
                  "wb-flow-block",
                  isActive ? "is-current" : "",
                  isSelected ? "is-selected" : "",
                  isFocused ? "is-focused" : "",
                  status === "tail" && isActive ? "is-tail" : "",
                  showLocal ? "is-local-open" : "",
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
                aria-current={isActive ? "true" : undefined}
                role="listitem"
                tabIndex={isFocused || (focusedIndex === null && isActive) ? 0 : -1}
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
                    句 {index + 1} · {formatClock(start)}
                  </span>
                </div>
                {showLocal && local.aboveChunks.length > 0 && (
                  <div
                    className="wb-flow-local is-above"
                    data-wb="flow-local-above"
                    role="group"
                    aria-label="句前语块"
                  >
                    <div className="wb-flow-chunks">
                      {local.aboveChunks.map(renderChunk)}
                    </div>
                  </div>
                )}
                <p className="wb-flow-text" data-wb="flow-text">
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
                {showLocal &&
                  (local.belowChunks.length > 0 || local.words.length > 0) && (
                    <div
                      className="wb-flow-local is-below"
                      data-wb="flow-local"
                      data-expanded="true"
                    >
                      {local.belowChunks.length > 0 && (
                        <div className="wb-flow-chunks" role="group" aria-label="当前句语块">
                          {local.belowChunks.map(renderChunk)}
                        </div>
                      )}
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
                  )}
              </div>
            </Fragment>
          );
        })}
        <div
          className="wb-flow-pad is-bottom"
          style={{ height: `${Math.max(0, height - Math.max(0, height * 0.6))}px` }}
          aria-hidden="true"
        />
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
