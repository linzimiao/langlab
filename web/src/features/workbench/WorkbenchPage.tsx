import { useEffect, useMemo, useRef, useState } from "react";
import type {
  CSSProperties,
  PointerEvent as ReactPointerEvent,
} from "react";
import {
  LOD_BANDS,
  LEVEL_LABEL,
  LEVEL_RANK,
  MAX_ZOOM,
  MIN_ZOOM,
  ZOOM_LEVELS,
  buildWorld,
  boundsOf,
  fitViewport,
  formatClock,
  mainZoomForLevel,
  nodeTitle,
  projectWorld,
  type LayoutNode,
} from "./layout";
import { PlaybackController, usePlayback } from "./playback";
import { FlowLayer } from "./FlowLayer";
import { AudioTrack } from "./AudioTrack";
import { BurnedInMask } from "./BurnedInMask";
import {
  DEFAULT_CALIBRATION,
  calibrationLabel,
  normalizeCalibration,
  OFFSET_MAX_MS,
  OFFSET_MIN_MS,
  type TimingCalibration,
} from "./calibration";
import { toggleTranslation, translationFlag, visibleTranslation } from "./language";
import { canLoop, canSeek, nodeTiming, resolveSelectionLoop } from "./selection";
import { buildTimedTokens, activeSentence, activeToken } from "./timing";
import {
  centerViewportOn,
  clampFrameFactor,
  isLayoutVisible,
  normalizeWheelDelta,
  zoomAt,
  zoomFactor,
} from "./zoom";
import type {
  Annotation,
  DemoQuestion,
  Lens,
  LoopState,
  Material,
  OverlayMode,
  PanelTab,
  RangeSnapshot,
  SelectionResolution,
  SelectionSource,
  SelectionState,
  Speaker,
  StructureWarning,
  SummaryAttachment,
  SubtitleMode,
  CaptionPlacement,
  MediaSource,
  TranscriptPayload,
  TranscriptSentence,
  TranscriptToken,
  TimedToken,
  TreeResponse,
  TreeNode,
  ViewerStateResponse,
  Viewport,
  ZoomLevel,
} from "./types";
import "./workbench.css";

const VIEWER_KEY = "langlab.workbench.viewer";
const SUBTITLE_SIZE_KEY = "langlab.workbench.subtitleSize";
const RATES = [0.5, 0.75, 1, 1.25, 1.5, 2] as const;
const LENSES: Lens[] = ["preview", "learn", "review", "recite", "create"];

type SubtitleSize = 0 | 1 | 2;
type LoadStage = "materials" | "structure" | "transcript" | "detail" | "ready";
const LOAD_STAGE_COPY: Record<LoadStage, string> = {
  materials: "正在连接素材库",
  structure: "正在载入结构与字幕",
  transcript: "正在载入逐词时间",
  detail: "正在载入词汇层",
  ready: "就绪",
};
const LOAD_STAGE_PROGRESS: Record<LoadStage, number> = {
  materials: 12,
  structure: 55,
  transcript: 78,
  detail: 92,
  ready: 100,
};
type TranscriptResponse = TranscriptPayload & {
  content_version: string;
  contentVersion?: string;
  stale: boolean;
};

interface RequestCounts {
  materials: number;
  viewerState: number;
  tree: number;
  transcript: number;
  annotations: number;
  events: number;
}

function randomUuid(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (char) => {
    const value = (Math.random() * 16) | 0;
    const digit = char === "x" ? value : (value & 0x3) | 0x8;
    return digit.toString(16);
  });
}

function isViewerId(value: string): boolean {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value);
}

function ensureViewer(): string {
  const query = new URLSearchParams(window.location.search);
  const requested = query.get("viewer");
  if (requested && isViewerId(requested)) {
    window.localStorage.setItem(VIEWER_KEY, requested);
    return requested;
  }
  const stored = window.localStorage.getItem(VIEWER_KEY);
  if (stored && isViewerId(stored)) return stored;
  const generated = randomUuid();
  window.localStorage.setItem(VIEWER_KEY, generated);
  return generated;
}

function readLens(): Lens {
  const value = new URLSearchParams(window.location.search).get("lens") as Lens | null;
  return value && LENSES.includes(value) ? value : "preview";
}

function readSubtitleSize(): SubtitleSize {
  const raw = Number(window.localStorage.getItem(SUBTITLE_SIZE_KEY));
  return raw === 1 || raw === 2 ? raw : 0;
}

async function request<T>(
  viewer: string,
  path: string,
  init?: RequestInit & { timeoutMs?: number },
): Promise<T> {
  const timeoutMs = init?.timeoutMs ?? 30000;
  const external = init?.signal;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort("timeout"), timeoutMs);
  const forwardAbort = () => controller.abort("external");
  external?.addEventListener("abort", forwardAbort);
  try {
    const response = await fetch(`/api/workbench${path}`, {
      ...init,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        "X-Viewer-Id": viewer,
        ...(init?.headers ?? {}),
      },
    });
    if (!response.ok) {
      let detail = `${response.status} ${response.statusText}`;
      try {
        const payload = (await response.json()) as {
          detail?: unknown;
          error?: { message?: string };
        };
        if (typeof payload.detail === "string") detail = payload.detail;
        else if (payload.detail && typeof payload.detail === "object") {
          const nested = payload.detail as { error?: { message?: string } };
          detail = nested.error?.message || JSON.stringify(payload.detail);
        } else if (payload.error?.message) detail = payload.error.message;
      } catch {
        // keep status text
      }
      throw new Error(detail);
    }
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  } catch (error) {
    if (controller.signal.aborted && !external?.aborted) {
      throw new Error(`请求超时（${Math.round(timeoutMs / 1000)}s），请检查网络后重试`);
    }
    if (error instanceof TypeError) {
      throw new Error("网络请求失败，请检查连接后重试");
    }
    throw error;
  } finally {
    window.clearTimeout(timer);
    external?.removeEventListener("abort", forwardAbort);
  }
}

function sentenceStart(sentence: TranscriptSentence): number {
  return sentence.startMs ?? sentence.start_ms ?? 0;
}

function sentenceEnd(sentence: TranscriptSentence): number {
  return sentence.endMs ?? sentence.end_ms ?? sentenceStart(sentence);
}

const DEFAULT_BURNED_IN_MASK = { topPct: 69, heightPct: 28.5 };
const DEBUG_OPEN_KEY = "langlab.workbench.debug";
const SURFACE_OPTIONS: Array<{ id: SubtitleMode; label: string }> = [
  { id: "flow", label: "歌词流" },
  { id: "caption", label: "字幕卡" },
  { id: "original", label: "原字幕" },
  { id: "off", label: "关" },
];

function normalizeBurnedInMask(
  raw: { topPct: number; heightPct: number } | undefined,
): { topPct: number; heightPct: number } {
  if (!raw) return DEFAULT_BURNED_IN_MASK;
  const top = Number(raw.topPct);
  const height = Number(raw.heightPct);
  if (
    !Number.isFinite(top) ||
    !Number.isFinite(height) ||
    top < 0 ||
    top > 100 ||
    height <= 0 ||
    height > 100 ||
    top + height > 100
  ) {
    console.warn("workbench: invalid burnedInMask, falling back to 69/28.5", raw);
    return DEFAULT_BURNED_IN_MASK;
  }
  return { topPct: top, heightPct: height };
}

function normalizeSubtitleMode(raw: unknown): SubtitleMode {
  if (raw === "caption" || raw === "original" || raw === "off") return raw;
  return "flow";
}

function normalizeSelection(raw: unknown): SelectionState | null {
  if (!raw || typeof raw !== "object") return null;
  const value = raw as Record<string, unknown>;
  const ids = value.targetIds ?? value.target_ids;
  if (!Array.isArray(ids) || ids.length === 0) return null;
  const targetIds = ids.filter((id): id is string => typeof id === "string").slice(0, 1);
  if (targetIds.length === 0) return null;
  const rawRanges = (value.ranges ?? {}) as Record<string, unknown>;
  const ranges: Record<string, RangeSnapshot> = {};
  for (const id of targetIds) {
    const range = rawRanges[id];
    if (!range || typeof range !== "object") continue;
    const item = range as Record<string, unknown>;
    ranges[id] = {
      startMs: Number(item.startMs ?? item.start_ms ?? 0),
      endMs: Number(item.endMs ?? item.end_ms ?? 0),
      startTokenOrdinal:
        item.startTokenOrdinal !== undefined && item.startTokenOrdinal !== null
          ? Number(item.startTokenOrdinal)
          : item.start_token_ordinal !== undefined && item.start_token_ordinal !== null
            ? Number(item.start_token_ordinal)
            : undefined,
      endTokenOrdinal:
        item.endTokenOrdinal !== undefined && item.endTokenOrdinal !== null
          ? Number(item.endTokenOrdinal)
          : item.end_token_ordinal !== undefined && item.end_token_ordinal !== null
            ? Number(item.end_token_ordinal)
            : undefined,
      charStart:
        item.charStart !== undefined && item.charStart !== null
          ? Number(item.charStart)
          : item.char_start !== undefined && item.char_start !== null
            ? Number(item.char_start)
            : undefined,
      charEnd:
        item.charEnd !== undefined && item.charEnd !== null
          ? Number(item.charEnd)
          : item.char_end !== undefined && item.char_end !== null
            ? Number(item.char_end)
            : undefined,
    };
  }
  const rawVersion = value.contentVersionId ?? value.content_version_id ?? "";
  return {
    targetIds,
    ranges,
    mode: "single",
    contentVersionId: String(rawVersion),
    source: "restore",
  };
}

function definitionText(node: TreeNode): string {
  const definition = node.definition;
  if (!definition) return "（缺定义）";
  const text = definition.gloss ?? definition.definition ?? definition.key;
  return text ? String(text) : "（缺定义）";
}

function cleanWord(value: string | null | undefined): string {
  return (value || "").toLowerCase().replace(/[^a-z]/g, "");
}

function shortId(value: string | null | undefined): string {
  if (!value) return "—";
  return value.length > 12 ? `${value.slice(0, 8)}…` : value;
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target.tagName === "INPUT" ||
    target.tagName === "TEXTAREA" ||
    target.tagName === "SELECT" ||
    target.isContentEditable
  );
}

function clamp(value: number, minimum: number, maximum: number): number {
  return Math.max(minimum, Math.min(maximum, value));
}

interface SavedViewerState {
  state: ViewerStateResponse["state"];
  saved: boolean;
}

export function WorkbenchPage() {
  const viewer = useMemo(() => ensureViewer(), []);
  const lens = useMemo<Lens>(() => readLens(), []);
  const requestedMaterial = useMemo(
    () => new URLSearchParams(window.location.search).get("material"),
    [],
  );

  const controllerRef = useRef<PlaybackController | null>(null);
  if (!controllerRef.current) controllerRef.current = new PlaybackController();
  const controller = controllerRef.current;
  const playback = usePlayback(controller);

  const [tree, setTree] = useState<TreeResponse | null>(null);
  const [transcript, setTranscript] = useState<TranscriptResponse | null>(null);
  const [ready, setReady] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadStage, setLoadStage] = useState<LoadStage>("materials");
  const [detailLoaded, setDetailLoaded] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [loadElapsed, setLoadElapsed] = useState(0);
  const [staleContent, setStaleContent] = useState(false);

  const [overlayMode, setOverlayMode] = useState<OverlayMode>("hidden");
  const [isMobile, setIsMobile] = useState(() => window.matchMedia("(max-width: 760px)").matches);
  const [panel, setPanel] = useState<{ inspectorOpen: boolean; activeTab: PanelTab }>({
    inspectorOpen: true,
    activeTab: "object",
  });
  const [viewport, setViewport] = useState<Viewport>({ cx: 0, cy: 0, zoom: 1 });
  const [zoomLevel, setZoomLevel] = useState<ZoomLevel>("L0");
  const [expandedNodeIds, setExpandedNodeIds] = useState<string[]>([]);
  const [focusNodeId, setFocusNodeId] = useState<string | null>(null);
  const [selection, setSelection] = useState<SelectionState | null>(null);
  const [selectionResolution, setSelectionResolution] = useState<SelectionResolution>({
    status: "none",
  });
  const [restoreNotice, setRestoreNotice] = useState(false);
  const [follow, setFollow] = useState(true);

  const [notes, setNotes] = useState<Annotation[]>([]);
  const [noteDraft, setNoteDraft] = useState("");
  const [noteBusy, setNoteBusy] = useState(false);
  const [l4WordUid, setL4WordUid] = useState<string | null>(null);

  const [subtitleMode, setSubtitleMode] = useState<SubtitleMode>("flow");
  const [subtitleSize, setSubtitleSize] = useState<SubtitleSize>(() => readSubtitleSize());
  const [showTranslation, setShowTranslation] = useState(false);
  const [captionPlacement, setCaptionPlacement] = useState<CaptionPlacement>("overlay");
  const [calibration, setCalibration] = useState<TimingCalibration>(DEFAULT_CALIBRATION);
  const [mediaSource, setMediaSource] = useState<MediaSource>("video");
  const classicMode = useMemo(
    () => new URLSearchParams(window.location.search).get("classic") === "1",
    [],
  );
  const devMode = useMemo(
    () => new URLSearchParams(window.location.search).get("dev") === "1",
    [],
  );
  const [debugOpen, setDebugOpen] = useState(
    () => devMode || window.localStorage.getItem(DEBUG_OPEN_KEY) === "1",
  );
  const [helpOpen, setHelpOpen] = useState(false);
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [splitPct, setSplitPct] = useState(45);
  const [sheetPct, setSheetPct] = useState<number | null>(null);
  const [summaryFocusUid, setSummaryFocusUid] = useState<string | null>(null);
  const [canvasSize, setCanvasSize] = useState({ width: 0, height: 0 });
  const [captionHeight, setCaptionHeight] = useState(0);

  const media = tree?.material.media;
  const hasAudio = Boolean(media?.audio);
  const burnedIn = Boolean(media?.captionsBurnedIn);
  const surface: SubtitleMode =
    classicMode && subtitleMode === "flow" ? "caption" : subtitleMode;
  const flowVisible = surface === "flow";
  const captionVisible = surface === "caption";
  const captionStack = captionVisible ? captionHeight + 8 : 0;
  const waveVisible = hasAudio && surface !== "original";
  const waveStack = waveVisible ? 56 : 0;
  const burnedInMask = useMemo(
    () => normalizeBurnedInMask(media?.burnedInMask),
    [media?.burnedInMask],
  );
  const offsetLabel = calibrationLabel(calibration);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const captionRef = useRef<HTMLDivElement | null>(null);
  const playButtonRef = useRef<HTMLButtonElement | null>(null);
  const canvasElRef = useRef<HTMLDivElement | null>(null);
  const loopTimerRef = useRef<number | null>(null);
  const loopBeforePointerRef = useRef<LoopState | null>(null);
  const hydratedRef = useRef(false);
  const dirtyRef = useRef(false);
  const cameraKeyRef = useRef<string | null>(null);
  const followRef = useRef(follow);
  followRef.current = follow;
  const showTranslationRef = useRef(showTranslation);
  showTranslationRef.current = showTranslation;
  const selectionRef = useRef(selection);
  selectionRef.current = selection;
  const focusRef = useRef(focusNodeId);
  focusRef.current = focusNodeId;
  const viewportRef = useRef(viewport);
  viewportRef.current = viewport;
  const canvasSizeRef = useRef(canvasSize);
  canvasSizeRef.current = canvasSize;
  const treeRef = useRef(tree);
  treeRef.current = tree;
  const currentSentenceRef = useRef<string | null>(null);
  const requestCounts = useRef<RequestCounts>({
    materials: 0,
    viewerState: 0,
    tree: 0,
    transcript: 0,
    annotations: 0,
    events: 0,
  });
  const eventsRef = useRef<Array<{ eventType: string; at: number; payload: Record<string, unknown> }>>(
    [],
  );
  const dragRef = useRef<{ x: number; y: number; cx: number; cy: number; moved: boolean } | null>(
    null,
  );
  const suppressBlankClickRef = useRef(false);
  const sheetDragRef = useRef<{ startY: number; startPct: number } | null>(null);
  const splitDragRef = useRef(false);
  const zoomFrameRef = useRef<number | null>(null);
  const pendingZoomRef = useRef<{ x: number; y: number; factor: number } | null>(null);
  const activePointersRef = useRef(new Map<number, { x: number; y: number }>());
  const pinchRef = useRef<{ distance: number; midX: number; midY: number } | null>(null);
  const ghostTimerRef = useRef<number | null>(null);
  const previousVisibleRef = useRef<LayoutNode[]>([]);
  const lastZoomRef = useRef<ZoomLevel>(zoomLevel);
  const [ghostLayouts, setGhostLayouts] = useState<LayoutNode[]>([]);
  const saveRef = useRef<() => void>(() => undefined);
  const wheelHandlerRef = useRef<(event: WheelEvent) => void>(() => undefined);
  const keyHandlerRef = useRef<(event: KeyboardEvent) => void>(() => undefined);

  useEffect(() => {
    const abort = new AbortController();
    let cancelled = false;

    const hydrate = (
      saved: SavedViewerState,
      loadedTree: TreeResponse,
      loadedTranscript: TranscriptResponse | null,
    ) => {
      const previous = saved.state;
      setOverlayMode(previous.overlayMode ?? "hidden");
      setPanel({
        inspectorOpen: saved.saved ? previous.panel?.inspectorOpen ?? false : false,
        activeTab: (previous.panel?.activeTab as PanelTab) ?? "object",
      });
      if (
        saved.saved &&
        previous.viewport &&
        Number.isFinite(previous.viewport.zoom) &&
        previous.viewport.zoom > 0
      ) {
        setViewport({
          cx: Number(previous.viewport.cx) || 0,
          cy: Number(previous.viewport.cy) || 0,
          zoom: clamp(Number(previous.viewport.zoom), MIN_ZOOM, MAX_ZOOM),
        });
      }
      setZoomLevel(previous.zoomLevel ?? "L0");
      setExpandedNodeIds(previous.expandedNodeIds ?? []);
      if (
        saved.saved &&
        previous.layout &&
        Number.isFinite(previous.layout.splitPct) &&
        previous.layout.splitPct >= 30 &&
        previous.layout.splitPct <= 70
      ) {
        setSplitPct(previous.layout.splitPct);
      }
      setFollow(previous.follow ?? true);
      setShowTranslation(translationFlag(previous.showTranslation));
      const burnedIn = Boolean(loadedTree.material.media.captionsBurnedIn);
      const restoredMode = normalizeSubtitleMode(previous.subtitleMode);
      setSubtitleMode(
        restoredMode === "original" && !burnedIn ? "flow" : restoredMode,
      );
      const restoredPlacement =
        (saved.saved && previous.captionPlacement) ||
        loadedTree.material.media.captionPlacementDefault;
      setCaptionPlacement(restoredPlacement === "below" ? "below" : "overlay");
      const restoredCalibration = normalizeCalibration(previous.timingCalibration);
      setCalibration(restoredCalibration);
      controller.setCalibration(restoredCalibration);
      const hasAudio = Boolean(loadedTree.material.media.audio);
      setMediaSource(previous.mediaSource === "audio" && hasAudio ? "audio" : "video");
      controller.setFollow(previous.follow ?? true);
      controller.bindRemote(previous.playheadMs ?? 0, previous.follow ?? true, 1);

      const restoredSelection = normalizeSelection(previous.selection);
      if (restoredSelection) {
        setSelection(restoredSelection);
        setRestoreNotice(true);
      } else {
        setSelectionResolution({ status: "none" });
        setRestoreNotice(false);
      }

      const restoredFocus = previous.focusNodeId ?? null;
      const focusKnown = restoredFocus
        ? loadedTree.nodes.some((node) => node.uid === restoredFocus)
        : false;
      setFocusNodeId(
        (previous.follow ?? true) || !focusKnown ? null : restoredFocus,
      );
      setNotes(loadedTree.annotations ?? []);
      setStaleContent(Boolean(loadedTree.stale || loadedTranscript?.stale));
      hydratedRef.current = true;
    };

    const load = async () => {
      setReady(false);
      setLoadError(null);
      setLoadStage("materials");
      setLoadElapsed(0);
      setTree(null);
      setTranscript(null);
      setDetailLoaded(false);
      hydratedRef.current = false;
      try {
        requestCounts.current.materials += 1;
        const materials = await request<Material[]>(viewer, "/materials", {
          signal: abort.signal,
        });
        if (cancelled) return;
        const material =
          materials.find((item) => item.id === requestedMaterial) ?? materials[0] ?? null;
        if (!material) {
          setLoadError("没有可用的演示素材。");
          return;
        }

        setLoadStage("structure");
        requestCounts.current.viewerState += 1;
        requestCounts.current.tree += 1;
        requestCounts.current.transcript += 1;
        const statePromise = request<ViewerStateResponse>(
          viewer,
          `/materials/${material.id}/viewer-state?viewerId=${viewer}&lens=${lens}`,
          { signal: abort.signal },
        ).catch(() => null);
        const treePromise = request<TreeResponse>(
          viewer,
          `/materials/${material.id}/tree?viewerId=${viewer}&lens=${lens}&includeTranscript=false&depth=3&selection_token=1`,
          { signal: abort.signal },
        );
        const transcriptPromise = request<TranscriptResponse>(
          viewer,
          `/materials/${material.id}/transcript?viewerId=${viewer}&lens=${lens}&selection_token=1&includeSentenceTokens=false`,
          { signal: abort.signal, timeoutMs: 45000 },
        );

        const [stateResponse, treeResponse] = await Promise.all([statePromise, treePromise]);
        if (cancelled) return;
        setTree(treeResponse);
        hydrate(
          stateResponse
            ? { state: stateResponse.state, saved: stateResponse.saved }
            : { state: {} as ViewerStateResponse["state"], saved: false },
          treeResponse,
          null,
        );
        setReady(true);

        void transcriptPromise
          .then((transcriptResponse) => {
            if (cancelled) return;
            setTranscript(transcriptResponse);
          })
          .catch(() => undefined);

        window.setTimeout(() => {
          if (cancelled) return;
          setLoadStage("detail");
          request<TreeResponse>(
            viewer,
            `/materials/${material.id}/tree?viewerId=${viewer}&lens=${lens}&includeTranscript=false&depth=6&selection_token=1`,
            { signal: abort.signal, timeoutMs: 45000 },
          )
            .then((fullTree) => {
              if (cancelled) return;
              setTree((previousTree) =>
                previousTree
                  ? {
                      ...previousTree,
                      nodes: fullTree.nodes,
                      totalCount: fullTree.totalCount,
                      loadedCount: fullTree.loadedCount,
                      levelCounts: fullTree.levelCounts,
                      depth: fullTree.depth,
                      warnings: fullTree.warnings ?? previousTree.warnings,
                    }
                  : fullTree,
              );
            })
            .catch(() => undefined)
            .finally(() => {
              if (!cancelled) {
                setDetailLoaded(true);
                setLoadStage("ready");
              }
            });
        }, 250);
      } catch (error) {
        if (!cancelled && !(error instanceof DOMException && error.name === "AbortError")) {
          setLoadError(errorMessage(error, "工作台加载失败"));
        }
      } finally {
        if (!cancelled) setReady(true);
      }
    };

    void load();
    return () => {
      cancelled = true;
      abort.abort();
    };
  }, [controller, lens, requestedMaterial, retryKey, viewer]);

  useEffect(() => {
    if (ready) return;
    const timer = window.setInterval(() => setLoadElapsed((value) => value + 1), 1000);
    return () => window.clearInterval(timer);
  }, [ready]);

  useEffect(() => {
    const active = mediaSource === "audio" ? audioRef.current : videoRef.current;
    controller.attach(active);
  }, [controller, tree?.material.media.video, tree?.material.media.audio, mediaSource]);

  useEffect(() => () => controller.detach(), [controller]);

  useEffect(() => {
    controller.setCalibration(calibration);
  }, [controller, calibration]);

  useEffect(() => {
    if (!hasAudio && mediaSource === "audio") setMediaSource("video");
  }, [hasAudio, mediaSource]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 3200);
    return () => window.clearTimeout(timer);
  }, [toast]);

  useEffect(() => {
    if (!summaryFocusUid) return;
    const target = document.querySelector(`[data-summary-uid="${summaryFocusUid}"]`);
    if (target && typeof target.scrollIntoView === "function") {
      target.scrollIntoView({ block: "nearest" });
    }
  }, [summaryFocusUid]);

  useEffect(() => {
    window.localStorage.setItem(SUBTITLE_SIZE_KEY, String(subtitleSize));
  }, [subtitleSize]);

  useEffect(() => {
    const query = window.matchMedia("(max-width: 760px)");
    const update = () => setIsMobile(query.matches);
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  const nodes = tree?.nodes ?? [];
  const nodeByUid = useMemo(() => new Map(nodes.map((node) => [node.uid, node])), [nodes]);
  const childrenByParent = useMemo(() => {
    const map = new Map<string, TreeNode[]>();
    for (const node of nodes) {
      if (!node.parentUid) continue;
      const list = map.get(node.parentUid) ?? [];
      list.push(node);
      map.set(node.parentUid, list);
    }
    return map;
  }, [nodes]);

  useEffect(() => {
    if (!tree || !selection) return;
    const targetUid = selection.targetIds[0];
    const node = nodeByUid.get(targetUid);
    if (!node) {
      if (detailLoaded) setSelectionResolution({ status: "missing", uid: targetUid });
      return;
    }
    if (
      selection.contentVersionId &&
      tree.content_version &&
      selection.contentVersionId !== tree.content_version
    ) {
      setSelectionResolution({ status: "stale", uid: targetUid });
      return;
    }
    const range = selection.ranges[targetUid];
    if (
      range &&
      (Math.abs(range.startMs - (node.startMs ?? -1)) > 1 ||
        Math.abs(range.endMs - (node.endMs ?? -1)) > 1)
    ) {
      setSelectionResolution({ status: "moved", uid: targetUid });
      return;
    }
    setSelectionResolution({ status: "exact", uid: targetUid });
  }, [detailLoaded, nodeByUid, selection, tree]);
  const tokens = useMemo(() => transcript?.tokens ?? [], [transcript]);
  const transcriptSentences = useMemo(() => transcript?.sentences ?? [], [transcript]);
  const speakers: Speaker[] = tree?.speakers ?? [];
  const sentenceNodes = useMemo(
    () => nodes.filter((node) => node.level === "sentence"),
    [nodes],
  );
  const translationBySentence = useMemo(() => {
    const map = new Map<string, string>();
    for (const node of sentenceNodes) {
      const raw = node.metadata?.translation_zh;
      if (typeof raw === "string" && raw.trim()) map.set(node.uid, raw.trim());
    }
    return map;
  }, [sentenceNodes]);
  const fallbackSentences = useMemo<TranscriptSentence[]>(
    () =>
      [...sentenceNodes]
        .sort((a, b) => a.ordinal - b.ordinal || (a.startMs ?? 0) - (b.startMs ?? 0))
        .map((node) => ({
          uid: node.uid,
          ordinal: node.ordinal,
          speakerId: node.speakerId ?? null,
          speaker_id: node.speakerId ?? null,
          speaker_label: node.speakerLabel ?? null,
          speakerLabel: node.speakerLabel ?? null,
          color_token: node.speakerColorToken ?? null,
          colorToken: node.speakerColorToken ?? null,
          overlap: Boolean(node.overlap),
          start_ms: node.startMs,
          end_ms: node.endMs,
          startMs: node.startMs,
          endMs: node.endMs,
          text: node.text ?? node.label ?? "",
          translationZh: translationBySentence.get(node.uid) ?? null,
          tokens: [],
        })),
    [sentenceNodes, translationBySentence],
  );
  const sentences = useMemo(() => {
    if (transcriptSentences.length === 0) return fallbackSentences;
    return transcriptSentences.map((sentence) => {
      if (sentence.translationZh) return sentence;
      const translation = translationBySentence.get(sentence.uid);
      return translation ? { ...sentence, translationZh: translation } : sentence;
    });
  }, [transcriptSentences, fallbackSentences, translationBySentence]);
  const sentenceTiming = useMemo(
    () =>
      new Map(
        sentenceNodes.map((node) => [
          node.uid,
          { startMs: node.startMs, endMs: node.endMs, text: node.text },
        ]),
      ),
    [sentenceNodes],
  );
  const timedTokens = useMemo(
    () => buildTimedTokens(tokens, sentenceTiming),
    [tokens, sentenceTiming],
  );
  const tokensBySentence = useMemo(() => {
    const map = new Map<string, typeof timedTokens>();
    for (const token of timedTokens) {
      const sentenceUid = token.sentenceUid || token.sentence_uid || "";
      if (!sentenceUid) continue;
      const list = map.get(sentenceUid) ?? [];
      list.push(token);
      map.set(sentenceUid, list);
    }
    return map;
  }, [timedTokens]);
  const sentenceOrder = useMemo(
    () =>
      [...sentences].sort(
        (a, b) => a.ordinal - b.ordinal || sentenceStart(a) - sentenceStart(b),
      ),
    [sentences],
  );
  const sentenceByUid = useMemo(
    () => new Map(sentences.map((sentence) => [sentence.uid, sentence])),
    [sentences],
  );
  const waveSentences = useMemo(
    () =>
      sentenceOrder.map((sentence) => ({
        uid: sentence.uid,
        startMs: sentence.startMs ?? sentence.start_ms ?? null,
        endMs: sentence.endMs ?? sentence.end_ms ?? null,
      })),
    [sentenceOrder],
  );
  const waveChunks = useMemo(
    () =>
      nodes
        .filter((node) => node.level === "chunk" && node.startMs !== null && node.endMs !== null)
        .map((node) => ({ uid: node.uid, startMs: node.startMs, endMs: node.endMs })),
    [nodes],
  );

  const current = useMemo(() => {
    if (sentenceOrder.length === 0) {
      return {
        state: { sentence: null, status: "gap" as const },
        sentenceUid: null as string | null,
        tokenUid: null as string | null,
      };
    }
    const state = activeSentence(sentenceOrder, playback.playheadMs);
    if (state.status === "gap" || !state.sentence) {
      return { state, sentenceUid: null as string | null, tokenUid: null as string | null };
    }
    const token =
      state.status === "active"
        ? activeToken(tokensBySentence.get(state.sentence.uid) ?? [], playback.playheadMs)
        : null;
    return { state, sentenceUid: state.sentence.uid, tokenUid: token?.uid ?? null };
  }, [playback.playheadMs, sentenceOrder, tokensBySentence]);
  const sentenceStatus = current.state.status;
  const currentSentenceUid = current.sentenceUid;
  const currentTokenUid = current.tokenUid;
  currentSentenceRef.current = currentSentenceUid;
  const currentSentence = currentSentenceUid ? sentenceByUid.get(currentSentenceUid) ?? null : null;
  const currentSpeaker = currentSentence
    ? speakers.find((speaker) => speaker.id === (currentSentence.speakerId ?? currentSentence.speaker_id)) ??
      null
    : null;
  const stageTokens = currentSentenceUid ? tokensBySentence.get(currentSentenceUid) ?? [] : [];
  const selectionTargetUid = selection?.targetIds[0] ?? null;
  const selectedNode = selectionTargetUid ? nodeByUid.get(selectionTargetUid) ?? null : null;
  const selectedRange = selectionTargetUid ? selection?.ranges[selectionTargetUid] : undefined;
  const selectionMissing = Boolean(selection && !selectedNode);
  const selectedSentenceUid = selectedNode?.level === "sentence" ? selectedNode.uid : null;
  const selectedTokenUid = selectedNode?.level === "word" ? selectedNode.uid : null;

  useEffect(() => {
    const node = captionRef.current;
    if (!node || !captionVisible || typeof ResizeObserver === "undefined") {
      setCaptionHeight(0);
      return;
    }
    const observer = new ResizeObserver((entries) => {
      const height = entries[0]?.contentRect.height;
      if (typeof height === "number") setCaptionHeight(height);
    });
    observer.observe(node);
    setCaptionHeight(node.getBoundingClientRect().height);
    return () => observer.disconnect();
  }, [captionVisible, currentSentence?.uid, showTranslation, subtitleSize]);

  const world = useMemo(() => (tree ? buildWorld(tree.nodes) : null), [tree]);
  const expandedSet = useMemo(() => new Set(expandedNodeIds), [expandedNodeIds]);
  const visibleLayouts = useMemo(
    () =>
      world
        ? projectWorld(world, {
            zoomLevel,
            focusUid: focusNodeId,
            expanded: expandedSet,
            currentUid: currentSentenceUid,
          })
        : [],
    [world, zoomLevel, focusNodeId, expandedSet, currentSentenceUid],
  );
  const renderedLayouts = useMemo(() => {
    if (overlayMode === "hidden" || canvasSize.width === 0 || canvasSize.height === 0) {
      return visibleLayouts;
    }
    const margin = 260;
    const halfW = canvasSize.width / 2 / viewport.zoom;
    const halfH = canvasSize.height / 2 / viewport.zoom;
    const minX = viewport.cx - halfW - margin;
    const maxX = viewport.cx + halfW + margin;
    const minY = viewport.cy - halfH - margin;
    const maxY = viewport.cy + halfH + margin;
    return visibleLayouts.filter((layout) => {
      const left = layout.x;
      const right = layout.x + layout.w;
      const top = layout.y - layout.h / 2;
      const bottom = layout.y + layout.h / 2;
      return right >= minX && left <= maxX && bottom >= minY && top <= maxY;
    });
  }, [
    canvasSize.height,
    canvasSize.width,
    overlayMode,
    viewport.cx,
    viewport.cy,
    viewport.zoom,
    visibleLayouts,
  ]);
  const renderedSet = useMemo(
    () => new Set(renderedLayouts.map((layout) => layout.node.uid)),
    [renderedLayouts],
  );
  const cameraTargetUid = playback.follow
    ? currentSentenceUid
    : focusNodeId ?? currentSentenceUid;
  const cameraLayout =
    cameraTargetUid && world ? world.byUid.get(cameraTargetUid) ?? null : null;
  const locateTargetUid =
    selectionTargetUid &&
    (selectionResolution.status === "exact" || selectionResolution.status === "moved")
      ? selectionTargetUid
      : null;
  const locateLayout =
    locateTargetUid && world ? world.byUid.get(locateTargetUid) ?? null : null;
  const locateOnScreen = Boolean(
    locateLayout &&
      visibleLayouts.some((layout) => layout.node.uid === locateLayout.node.uid) &&
      isLayoutVisible(locateLayout, viewport, canvasSize.width, canvasSize.height),
  );
  const showLocateAnchor = Boolean(
    locateLayout && !locateOnScreen && overlayMode !== "hidden" && canvasSize.width > 0,
  );

  useEffect(() => {
    const next = visibleLayouts;
    const nextSet = new Set(next.map((layout) => layout.node.uid));
    const zoomChanged = lastZoomRef.current !== zoomLevel;
    lastZoomRef.current = zoomLevel;
    const removed = zoomChanged
      ? previousVisibleRef.current.filter((layout) => !nextSet.has(layout.node.uid))
      : [];
    previousVisibleRef.current = next;
    if (!removed.length) {
      setGhostLayouts((value) => (value.length ? [] : value));
      return;
    }
    if (ghostTimerRef.current !== null) window.clearTimeout(ghostTimerRef.current);
    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    if (reduceMotion) {
      setGhostLayouts([]);
      return;
    }
    setGhostLayouts(removed);
    ghostTimerRef.current = window.setTimeout(() => {
      ghostTimerRef.current = null;
      setGhostLayouts([]);
    }, 120);
  }, [visibleLayouts, zoomLevel]);

  useEffect(
    () => () => {
      if (ghostTimerRef.current !== null) window.clearTimeout(ghostTimerRef.current);
      if (zoomFrameRef.current !== null) window.cancelAnimationFrame(zoomFrameRef.current);
    },
    [],
  );
  const focusPath = useMemo(() => {
    if (!world || !focusNodeId) return [] as TreeNode[];
    const path: TreeNode[] = [];
    let cursor = world.byUid.get(focusNodeId);
    while (cursor) {
      path.unshift(cursor.node);
      cursor = cursor.node.parentUid ? world.byUid.get(cursor.node.parentUid) : undefined;
    }
    return path;
  }, [world, focusNodeId]);

  const materialNode = useMemo(() => nodes.find((node) => node.level === "material") ?? null, [nodes]);
  const summaries: SummaryAttachment[] = tree?.summaries ?? [];
  const headerSummary =
    summaries.find((item) => item.scope === "material") ?? summaries[0] ?? null;
  const questions: DemoQuestion[] = tree?.questions ?? [];
  const warnings: StructureWarning[] = tree?.warnings ?? [];
  const l4ExampleWords = useMemo(() => {
    const withAxes = (word: TreeNode) => {
      const children = world?.children.get(word.uid) ?? [];
      return {
        morpheme: children.filter((child) => child.level === "morpheme").length,
        letter: children.filter((child) => child.level === "letter_cluster").length,
      };
    };
    const pick = (target: string) =>
      nodes.find((node) => {
        if (node.level !== "word" || cleanWord(node.text) !== target) return false;
        const counts = withAxes(node);
        return counts.morpheme > 0 && counts.letter > 0;
      }) ?? null;
    const question = pick("question");
    const information = pick("information");
    const fallback =
      nodes.find((node) => {
        if (node.level !== "word") return false;
        const counts = withAxes(node);
        return counts.morpheme > 0 || counts.letter > 0;
      }) ?? null;
    return { question: question ?? fallback, information: information ?? fallback };
  }, [nodes, world]);
  const selectedWord = selectedNode?.level === "word" ? selectedNode : null;
  const selectedWordChildren = selectedWord && world ? world.children.get(selectedWord.uid) ?? [] : [];
  const selectedWordMorphemes = selectedWordChildren.filter((node) => node.level === "morpheme");
  const selectedWordClusters = selectedWordChildren.filter(
    (node) => node.level === "letter_cluster",
  );
  const l4Word =
    (l4WordUid ? nodeByUid.get(l4WordUid) ?? null : null) ??
    (selectedWord && selectedWordMorphemes.length > 0 && selectedWordClusters.length > 0
      ? selectedWord
      : null) ??
    l4ExampleWords.question ??
    selectedWord ??
    null;
  const l4Children = l4Word && world ? world.children.get(l4Word.uid) ?? [] : [];
  const l4Morphemes = l4Children.filter((node) => node.level === "morpheme");
  const l4Clusters = l4Children.filter((node) => node.level === "letter_cluster");

  const durationMs = Math.max(
    playback.durationMs,
    tree?.material.durationMs ?? 0,
    1,
  );
  const speakerColor = (sentence: TranscriptSentence | null): string =>
    sentence?.colorToken ?? sentence?.color_token ?? "neutral";
  const isTokenCurrent = (token: TranscriptToken): boolean => token.uid === currentTokenUid;
  const isTokenSelected = (token: TimedToken): boolean => {
    if (!selectedRange) return false;
    return (
      token.uid === selectionTargetUid ||
      (token.fromMs >= selectedRange.startMs - 1 && token.toMs <= selectedRange.endMs + 1)
    );
  };

  const worldTransform = `translate(${canvasSize.width / 2 - viewport.cx * viewport.zoom}px, ${
    canvasSize.height / 2 - viewport.cy * viewport.zoom
  }px) scale(${viewport.zoom})`;

  const emitEvent = (eventType: string, payload: Record<string, unknown>) => {
    const loadedTree = treeRef.current;
    if (!loadedTree) return;
    const item = { eventType, at: Date.now(), payload };
    eventsRef.current.push(item);
    if (eventsRef.current.length > 240) eventsRef.current.shift();
    (window as unknown as { __wbEvents?: unknown }).__wbEvents = eventsRef.current;
    requestCounts.current.events += 1;
    void fetch("/api/workbench/events", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Viewer-Id": viewer },
      body: JSON.stringify({
        materialId: loadedTree.material.id,
        viewerId: viewer,
        versionId: loadedTree.content_version,
        lens,
        eventType,
        payload,
        clientEventId: `${Date.now()}-${Math.round(Math.random() * 1e6)}`,
      }),
    }).catch(() => undefined);
  };

  const setFollowMode = (next: boolean) => {
    if (followRef.current === next) {
      controller.setFollow(next);
      return;
    }
    followRef.current = next;
    setFollow(next);
    controller.setFollow(next);
    emitEvent("follow_change", { follow: next });
  };

  const markFollowOff = () => {
    if (followRef.current) setFollowMode(false);
  };

  const focusToNode = (uid: string, nextZoom?: ZoomLevel) => {
    const layout = world?.byUid.get(uid);
    if (!layout) return;
    setFocusNodeId(uid);
    setZoomLevel(nextZoom ?? mainZoomForLevel(layout.node.level));
    if (canvasSizeRef.current.width > 0) {
      const children = (world?.children.get(uid) ?? [])
        .map((child) => world?.byUid.get(child.uid))
        .filter((child): child is LayoutNode => Boolean(child));
      const targets =
        children.length > 0 && children.length <= 8 ? [layout, ...children] : [layout];
      setViewport(
        fitViewport(
          boundsOf(targets),
          canvasSizeRef.current.width,
          canvasSizeRef.current.height,
          36,
          1.15,
        ),
      );
    }
  };

  const selectNode = (node: TreeNode, source: SelectionSource, play: boolean) => {
    if (!tree) return;
    const timing = nodeTiming(node);
    const startMs = node.startMs ?? 0;
    const endMs = node.endMs ?? startMs;
    const range: RangeSnapshot = {
      startMs,
      endMs,
      startTokenOrdinal: node.startTokenOrdinal ?? undefined,
      endTokenOrdinal: node.endTokenOrdinal ?? undefined,
      charStart: node.charStart ?? undefined,
      charEnd: node.charEnd ?? undefined,
    };
    const nextSelection: SelectionState = {
      targetIds: [node.uid],
      ranges: { [node.uid]: range },
      mode: "single",
      contentVersionId: tree.content_version,
      source,
    };
    setSelection(nextSelection);
    setSelectionResolution({ status: "exact", uid: node.uid });
    setRestoreNotice(false);
    if (!followRef.current && source !== "restore") setFocusNodeId(node.uid);
    emitEvent("selection_change", {
      targetUid: node.uid,
      level: node.level,
      startMs,
      endMs,
      timingKind: timing.kind,
      source,
      play,
    });

    if (!play) return;
    if (!canSeek(timing)) {
      setToast("派生节点无独立时间，无法循环。");
      return;
    }
    const parentWord = timing.parentWordUid ? nodeByUid.get(timing.parentWordUid) : undefined;
    const seekMs =
      timing.kind === "inherited"
        ? parentWord?.startMs ?? timing.startMs
        : timing.startMs ?? startMs;
    if (seekMs === null) {
      setToast("该节点没有可用时间，无法定位。");
      return;
    }
    if (loopTimerRef.current !== null) window.clearTimeout(loopTimerRef.current);
    // Drop the previous range before seeking: otherwise the old loop snaps the
    // playhead back as soon as the new target sits outside it.
    controller.setLoop(null);
    controller.seek(seekMs);
    void controller.play();
    if (!canLoop(timing)) {
      setToast(
        timing.kind === "inherited"
          ? "词素/字母组合继承词时间，不单独循环。"
          : "派生节点无独立时间，无法循环。",
      );
      return;
    }
    const nextLoop: LoopState = { startMs: timing.startMs as number, endMs: timing.endMs as number };
    loopTimerRef.current = window.setTimeout(() => {
      controller.setLoop(nextLoop);
      emitEvent("loop_change", {
        targetUid: node.uid,
        level: node.level,
        startMs: nextLoop.startMs,
        endMs: nextLoop.endMs,
      });
    }, 200);
  };

  const flowSentencePress = (uid: string, shiftKey: boolean) => {
    const node = nodeByUid.get(uid);
    if (!node) return;
    selectNode(node, "stage", false);
    if (shiftKey) return;
    if (loopTimerRef.current !== null) window.clearTimeout(loopTimerRef.current);
    controller.setLoop(null);
    if (node.startMs === null) return;
    controller.seek(node.startMs);
    emitEvent("playback_seek", { source: "lyrics", playheadMs: node.startMs });
  };

  const flowSentenceLoop = (uid: string) => {
    const node = nodeByUid.get(uid);
    if (node) selectNode(node, "stage", true);
  };

  const flowTokenPress = (uid: string) => {
    const node = nodeByUid.get(uid);
    if (node) selectNode(node, "stage", true);
  };

  const flowNodePress = (uid: string) => {
    const node = nodeByUid.get(uid);
    if (node) selectNode(node, "stage", true);
  };

  const changeSurface = (next: SubtitleMode) => {
    if (next === surface) return;
    setSubtitleMode(next);
    emitEvent("subtitle_mode_change", { subtitleMode: next });
  };

  const toggleDebug = () => {
    const next = !debugOpen;
    setDebugOpen(next);
    window.localStorage.setItem(DEBUG_OPEN_KEY, next ? "1" : "0");
  };

  const rebindSelection = () => {
    if (!currentSentenceUid) return;
    const node = nodeByUid.get(currentSentenceUid);
    if (!node) return;
    selectNode(node, "stage", false);
    setRestoreNotice(false);
    emitEvent("selection_rebind", { targetUid: node.uid });
  };

  const clearSelection = () => {
    if (!selectionRef.current) return;
    setSelection(null);
    setSelectionResolution({ status: "none" });
    setRestoreNotice(false);
    emitEvent("selection_change", { cleared: true });
    if (controller.getSnapshot().loop) {
      setToast("已清除选择；循环仍在进行，按 R 或点循环条 × 退出。");
    }
  };

  const repeatSelection = () => {
    const activeLoop = controller.getSnapshot().loop;
    if (activeLoop) {
      controller.setLoop(null);
      emitEvent("loop_change", { cleared: true, keyboard: true });
      setToast("已退出循环。");
      return;
    }
    const resolution = resolveSelectionLoop(selectionRef.current, nodeByUid);
    if (!resolution.ok) {
      if (resolution.reason === "empty") {
        setToast("先选择一个句子、语块、词或段落。");
      } else if (resolution.reason === "missing") {
        setToast("当前选择不在当前内容版本中，无法循环。");
      } else if (resolution.reason === "inherited") {
        setToast("词素/字母组合继承词时间，不单独循环。");
      } else {
        setToast("派生节点无独立时间，无法循环。");
      }
      return;
    }
    controller.setLoop({ startMs: resolution.startMs, endMs: resolution.endMs });
    controller.seek(resolution.startMs);
    void controller.play();
    emitEvent("loop_change", {
      targetUid: resolution.uid,
      startMs: resolution.startMs,
      endMs: resolution.endMs,
      keyboard: true,
    });
  };

  const changeOverlay = (next: OverlayMode) => {
    if (next === overlayMode) return;
    if (next === "peek" && overlayMode === "hidden" && isMobile) next = "pinned";
    if (next !== "hidden") {
      window.requestAnimationFrame(() => canvasElRef.current?.focus());
    } else {
      window.requestAnimationFrame(() => playButtonRef.current?.focus());
    }
    setOverlayMode(next);
    if (next !== "hidden" && isMobile) {
      setPanel((value) => (value.inspectorOpen ? { ...value, inspectorOpen: false } : value));
    }
    emitEvent("overlay_change", { overlayMode: next });
  };

  const openSummary = (scopeUid: string) => {
    if (overlayMode === "hidden") changeOverlay("peek");
    setPanel((value) => ({ ...value, inspectorOpen: true, activeTab: "object" }));
    setSummaryFocusUid(scopeUid);
    emitEvent("panel_change", { panel: "object", summaryScopeUid: scopeUid });
  };

  const togglePin = () => {
    if (overlayMode === "hidden") changeOverlay("pinned");
    else changeOverlay(overlayMode === "pinned" ? "peek" : "pinned");
  };

  const applyZoomLevel = (level: ZoomLevel) => {
    setZoomLevel(level);
  };

  const queueZoom = (x: number, y: number, factor: number) => {
    const pending = pendingZoomRef.current;
    pendingZoomRef.current = { x, y, factor: (pending?.factor ?? 1) * factor };
    if (zoomFrameRef.current !== null) return;
    zoomFrameRef.current = window.requestAnimationFrame(() => {
      zoomFrameRef.current = null;
      const current = pendingZoomRef.current;
      pendingZoomRef.current = null;
      if (!current) return;
      const { width, height } = canvasSizeRef.current;
      if (width === 0 || height === 0) return;
      const frameFactor = clampFrameFactor(current.factor);
      setViewport((value) => zoomAt(value, current.x, current.y, width, height, frameFactor));
    });
  };

  const zoomBy = (factor: number) => {
    const { width, height } = canvasSizeRef.current;
    if (width === 0 || height === 0) {
      setViewport((value) => ({
        ...value,
        zoom: clamp(value.zoom * factor, MIN_ZOOM, MAX_ZOOM),
      }));
      return;
    }
    queueZoom(width / 2, height / 2, factor);
  };

  const applyDockZoom = (zoom: number) => {
    const { width, height } = canvasSizeRef.current;
    const current = viewportRef.current;
    if (!cameraLayout || width === 0 || height === 0) {
      setViewport({ ...current, zoom: clamp(zoom, MIN_ZOOM, MAX_ZOOM) });
      return;
    }
    if (zoom === 1 && isLayoutVisible(cameraLayout, current, width, height)) {
      setViewport({ ...current, zoom: 1 });
      return;
    }
    setViewport(centerViewportOn(cameraLayout, zoom));
  };

  const resetZoom = () => {
    const { width, height } = canvasSizeRef.current;
    if (!cameraLayout || width === 0 || height === 0) {
      setViewport((value) => ({ ...value, zoom: 1 }));
      return;
    }
    setViewport(centerViewportOn(cameraLayout, 1));
  };

  const fitMaterial = () => {
    if (!world || canvasSizeRef.current.width === 0) return;
    const base = world.nodes.filter((layout) => layout.rank <= 2);
    setViewport(
      fitViewport(
        boundsOf(base),
        canvasSizeRef.current.width,
        canvasSizeRef.current.height,
        40,
        0.9,
      ),
    );
  };

  const fitSelection = () => {
    if (!world || canvasSizeRef.current.width === 0) return;
    const uid =
      locateTargetUid ?? focusRef.current ?? currentSentenceUid;
    const layout = uid ? world.byUid.get(uid) : null;
    if (!layout) return;
    const children = (world.children.get(layout.node.uid) ?? [])
      .map((child) => world.byUid.get(child.uid))
      .filter((child): child is LayoutNode => Boolean(child));
    const targets = children.length > 0 && children.length <= 8 ? [layout, ...children] : [layout];
    setViewport(
      fitViewport(
        boundsOf(targets),
        canvasSizeRef.current.width,
        canvasSizeRef.current.height,
        40,
        2,
      ),
    );
  };

  const locateAnchor = () => {
    if (!locateLayout || canvasSizeRef.current.width === 0) return;
    const rendered = visibleLayouts.some((layout) => layout.node.uid === locateLayout.node.uid);
    if (!rendered) {
      focusToNode(locateLayout.node.uid, zoomLevel);
      return;
    }
    setViewport(centerViewportOn(locateLayout, viewportRef.current.zoom));
  };

  const wheelHandler = (event: WheelEvent) => {
    if (event.ctrlKey || event.metaKey) return;
    const element = canvasElRef.current;
    if (!element) return;
    const { width, height } = canvasSizeRef.current;
    if (width === 0 || height === 0) return;
    const deltaY = normalizeWheelDelta(event.deltaY, event.deltaMode, height);
    if (deltaY === 0) return;
    event.preventDefault();
    const rect = element.getBoundingClientRect();
    queueZoom(event.clientX - rect.left, event.clientY - rect.top, zoomFactor(deltaY));
  };
  wheelHandlerRef.current = wheelHandler;

  useEffect(() => {
    if (overlayMode === "hidden") return;
    const element = canvasElRef.current;
    if (!element) return;
    const listener = (event: WheelEvent) => wheelHandlerRef.current(event);
    element.addEventListener("wheel", listener, { passive: false });
    return () => element.removeEventListener("wheel", listener);
  }, [overlayMode]);

  useEffect(() => {
    if (overlayMode === "hidden") return;
    const element = canvasElRef.current;
    if (!element) return;
    const observer = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (rect) setCanvasSize({ width: rect.width, height: rect.height });
    });
    observer.observe(element);
    const rect = element.getBoundingClientRect();
    setCanvasSize({ width: rect.width, height: rect.height });
    return () => observer.disconnect();
  }, [overlayMode]);

  const fitVisibleAncestors = (uid: string | null) => {
    if (!world || !uid) return;
    const layout = world.byUid.get(uid);
    if (!layout) return;
    const { width, height } = canvasSizeRef.current;
    if (width === 0 || height === 0) return;
    const path: LayoutNode[] = [];
    let cursor: LayoutNode | undefined = layout;
    while (cursor) {
      path.push(cursor);
      cursor = cursor.node.parentUid
        ? world.byUid.get(cursor.node.parentUid)
        : undefined;
    }
    const paragraph = path.find((item) => item.node.level === "paragraph") ?? null;
    const root = path[path.length - 1] ?? null;
    const targets: LayoutNode[] = [layout];
    if (paragraph && paragraph !== layout) targets.push(paragraph);
    if (
      root &&
      root !== layout &&
      root !== paragraph &&
      Math.abs(root.y - layout.y) < 2400
    ) {
      targets.push(root);
    }
    const fitted = fitViewport(boundsOf(targets), width, height, 48, 1.2);
    if (fitted.zoom <= MIN_ZOOM + 0.01 && targets.length > 1) {
      setViewport(fitViewport(boundsOf([layout]), width, height, 48, 1.2));
      return;
    }
    setViewport(fitted);
  };

  useEffect(() => {
    cameraKeyRef.current = null;
  }, [overlayMode]);

  useEffect(() => {
    if (overlayMode === "hidden" || !world || canvasSize.width === 0) return;
    const target = playback.follow
      ? currentSentenceUid
      : focusNodeId ?? currentSentenceUid;
    if (!target) return;
    const key = `${target}|${playback.follow ? "follow" : "free"}|${canvasSize.width}x${canvasSize.height}`;
    if (cameraKeyRef.current === key) return;
    if (cameraKeyRef.current === null || playback.follow) {
      fitVisibleAncestors(target);
      cameraKeyRef.current = key;
      return;
    }
    if (!playback.follow && focusNodeId) {
      const layout = world.byUid.get(focusNodeId);
      if (layout) {
        setViewport((value) => ({
          ...value,
          cx: layout.x + layout.w / 2,
          cy: layout.y,
        }));
      }
      cameraKeyRef.current = key;
    }
  }, [
    overlayMode,
    playback.follow,
    currentSentenceUid,
    focusNodeId,
    world,
    canvasSize.width,
    canvasSize.height,
  ]);

  useEffect(() => {
    if (overlayMode === "hidden" || !playback.follow || !currentSentenceUid) return;
    if (focusNodeId !== currentSentenceUid) setFocusNodeId(currentSentenceUid);
  }, [overlayMode, playback.follow, currentSentenceUid, focusNodeId]);

  const saveViewerState = () => {
    const loadedTree = treeRef.current;
    if (!loadedTree || !hydratedRef.current) return;
    const snapshot = controller.getSnapshot();
    const payload = {
      viewerId: viewer,
      lens,
      contentVersionId: loadedTree.content_version,
      overlayMode,
      panel,
      viewport: {
        cx: Number(viewport.cx.toFixed(3)),
        cy: Number(viewport.cy.toFixed(3)),
        zoom: Number(viewport.zoom.toFixed(4)),
      },
      zoomLevel,
      expandedNodeIds,
      focusNodeId,
      selection,
      playheadMs: Math.max(0, Math.round(snapshot.playheadMs)),
      follow,
      showTranslation,
      layout: { splitPct: Math.round(splitPct * 100) / 100 },
      subtitleMode,
      captionPlacement,
      timingCalibration: calibration,
      mediaSource,
    };
    void fetch(`/api/workbench/materials/${loadedTree.material.id}/viewer-state`, {
      method: "PUT",
      headers: { "Content-Type": "application/json", "X-Viewer-Id": viewer },
      body: JSON.stringify(payload),
      keepalive: true,
    })
      .then((response) => {
        if (!response.ok) throw new Error(`viewer-state ${response.status}`);
        dirtyRef.current = false;
        emitEvent("viewer_state_saved", {
          overlayMode,
          zoomLevel,
          selected: selection?.targetIds[0] ?? null,
        });
      })
      .catch(() => undefined);
  };
  saveRef.current = saveViewerState;

  useEffect(() => {
    if (!hydratedRef.current) return;
    dirtyRef.current = true;
    const timer = window.setTimeout(() => saveRef.current(), 2400);
    return () => window.clearTimeout(timer);
  }, [overlayMode, panel, viewport, zoomLevel, expandedNodeIds, focusNodeId, selection, follow, showTranslation, splitPct, subtitleMode, captionPlacement, calibration, mediaSource]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (hydratedRef.current && (dirtyRef.current || controller.getSnapshot().playing)) {
        saveRef.current();
      }
    }, 2400);
    return () => window.clearInterval(timer);
  }, [controller]);

  useEffect(() => {
    const flush = () => saveRef.current();
    const onVisibility = () => {
      if (document.visibilityState === "hidden") flush();
    };
    window.addEventListener("pagehide", flush);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.removeEventListener("pagehide", flush);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);

  const saveNote = async () => {
    const loadedTree = treeRef.current;
    const target = selectedNode ?? materialNode;
    const body = noteDraft.trim();
    if (!loadedTree || !target || !body || noteBusy) return;
    setNoteBusy(true);
    requestCounts.current.annotations += 1;
    try {
      const response = await request<{ annotation: Partial<Annotation> }>(
        viewer,
        `/materials/${loadedTree.material.id}/annotations`,
        {
          method: "POST",
          body: JSON.stringify({
            materialId: loadedTree.material.id,
            viewerId: viewer,
            kind: "note",
            body,
            payload: {},
            target: {
              segmentUid: target.uid,
              level: target.level,
              startMs: target.startMs,
              endMs: target.endMs,
              charStart: target.charStart,
              charEnd: target.charEnd,
              surface: target.text,
            },
            contentVersionId: loadedTree.content_version,
          }),
        },
      );
      const saved = response.annotation;
      const nextNote: Annotation = {
        id: saved.id ?? randomUuid(),
        kind: "note",
        body,
        payload: {},
        status: "active",
        createdAt: new Date().toISOString(),
        contentVersionId: saved.contentVersionId ?? loadedTree.content_version,
        basedOnOldVersion: false,
        targets: [
          {
            segmentUid: target.uid,
            contentVersionId: loadedTree.content_version,
            level: target.level,
            startMs: target.startMs,
            endMs: target.endMs,
            charStart: target.charStart,
            charEnd: target.charEnd,
            surface: target.text,
          },
        ],
      };
      setNotes((previous) => [nextNote, ...previous]);
      setNoteDraft("");
      setToast("笔记已保存，并绑定当前内容版本。");
    } catch (error) {
      setToast(errorMessage(error, "笔记保存失败"));
    } finally {
      setNoteBusy(false);
    }
  };

  const keyboardHandler = (event: KeyboardEvent) => {
    const key = event.key;
    const target = event.target;
    const editable = isEditableTarget(target);
    if (editable) return;
    const inButton = target instanceof HTMLElement && target.tagName === "BUTTON";
    if (helpOpen) {
      if (key === "Escape" || key === "?") {
        event.preventDefault();
        setHelpOpen(false);
      }
      return;
    }
    if (key === "Tab") {
      if (overlayMode === "pinned") return;
      event.preventDefault();
      changeOverlay(overlayMode === "hidden" ? "peek" : "hidden");
      return;
    }
    if (key === "Escape") {
      event.preventDefault();
      if (overlayMode !== "hidden") changeOverlay("hidden");
      return;
    }
    if (key === "?" || (key === "/" && event.shiftKey)) {
      event.preventDefault();
      setHelpOpen(true);
      return;
    }
    if (key === " " || key === "Spacebar") {
      if (inButton) return;
      event.preventDefault();
      controller.toggle();
      return;
    }
    if (key.toLowerCase() === "p") {
      event.preventDefault();
      togglePin();
      return;
    }
    if (key.toLowerCase() === "v") {
      event.preventDefault();
      if (!hasAudio) {
        setToast("该素材没有独立音频轨。");
        return;
      }
      const next: MediaSource = mediaSource === "audio" ? "video" : "audio";
      setMediaSource(next);
      emitEvent("media_source_change", { mediaSource: next });
      return;
    }
    if (key.toLowerCase() === "r") {
      event.preventDefault();
      repeatSelection();
      return;
    }
    if (key.toLowerCase() === "f") {
      event.preventDefault();
      if (event.shiftKey) {
        const uid = selectionRef.current?.targetIds[0] ?? focusRef.current ?? currentSentenceUid;
        if (uid) focusToNode(uid, mainZoomForLevel(nodeByUid.get(uid)?.level ?? "sentence"));
      } else {
        setFollowMode(!followRef.current);
      }
      return;
    }
    if (key.toLowerCase() === "t" && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault();
      const next = toggleTranslation(showTranslationRef.current);
      setShowTranslation(next);
      emitEvent("translation_toggle", { showTranslation: next });
      return;
    }
    if ((event.ctrlKey || event.metaKey) && key === "0") {
      event.preventDefault();
      resetZoom();
      return;
    }
    if (!event.ctrlKey && !event.metaKey && key === "0") {
      event.preventDefault();
      fitMaterial();
      return;
    }
    if (!event.ctrlKey && !event.metaKey && (key === "+" || key === "=")) {
      event.preventDefault();
      zoomBy(1.2);
      return;
    }
    if (!event.ctrlKey && !event.metaKey && key === "-") {
      event.preventDefault();
      zoomBy(1 / 1.2);
      return;
    }
    if (key === "ArrowLeft" || key === "ArrowRight") {
      event.preventDefault();
      if (event.shiftKey) {
        controller.seekBy(key === "ArrowLeft" ? -1000 : 1000);
        return;
      }
      const canvasFocused = canvasElRef.current?.contains(target as Node | null) ?? false;
      if (canvasFocused && !event.altKey && focusRef.current) {
        const uid = focusRef.current;
        const layout = world?.byUid.get(uid);
        if (!layout) return;
        if (key === "ArrowLeft" && layout.node.parentUid) {
          focusToNode(layout.node.parentUid, zoomLevel);
        } else if (key === "ArrowRight") {
          const first = world?.children.get(uid)?.[0];
          if (first) focusToNode(first.uid, zoomLevel);
        }
        return;
      }
      controller.seekBy(key === "ArrowLeft" ? -5000 : 5000);
      return;
    }
    if (key === "ArrowUp" || key === "ArrowDown") {
      const canvasFocused = canvasElRef.current?.contains(target as Node | null) ?? false;
      if (!canvasFocused) return;
      event.preventDefault();
      const uid = focusRef.current;
      const layout = uid && world ? world.byUid.get(uid) : null;
      if (!layout) return;
      const parentUid = layout.node.parentUid;
      const siblings = parentUid
        ? (world?.children.get(parentUid) ?? []).map((node) => world!.byUid.get(node.uid)).filter(Boolean)
        : (world?.nodes ?? []).filter((item) => item.node.parentUid === null);
      const index = siblings.findIndex((item) => item?.node.uid === uid);
      const next = siblings[index + (key === "ArrowDown" ? 1 : -1)];
      if (next) focusToNode(next.node.uid, zoomLevel);
      return;
    }
    if (key.toLowerCase() === "e") {
      const canvasFocused = canvasElRef.current?.contains(target as Node | null) ?? false;
      if (!canvasFocused) return;
      event.preventDefault();
      const uid = focusRef.current;
      if (!uid) return;
      setExpandedNodeIds((previous) =>
        previous.includes(uid) ? previous.filter((id) => id !== uid) : [...previous, uid],
      );
    }
  };
  keyHandlerRef.current = keyboardHandler;

  useEffect(() => {
    const listener = (event: KeyboardEvent) => keyHandlerRef.current(event);
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);

  const applySplit = (nextPct: number) => {
    const bounded = clamp(nextPct, 30, 70);
    const canvasPx = (window.innerWidth * bounded) / 100;
    const stagePx = window.innerWidth - canvasPx;
    if (canvasPx < 320 || stagePx < 280) {
      changeOverlay("peek");
      return;
    }
    setSplitPct(bounded);
  };

  const nudgeSplit = (delta: number) => {
    applySplit(splitPct + delta);
  };

  const beginSplitDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    splitDragRef.current = true;
    const onMove = (moveEvent: PointerEvent) => {
      if (!splitDragRef.current) return;
      const pct = (moveEvent.clientX / window.innerWidth) * 100;
      applySplit(pct);
    };
    const cleanup = () => {
      splitDragRef.current = false;
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", cleanup);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", cleanup);
  };

  const beginSheetDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    event.stopPropagation();
    const currentPct = sheetPct ?? (overlayMode === "pinned" ? 40 : 30);
    sheetDragRef.current = { startY: event.clientY, startPct: currentPct };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const moveSheetDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = sheetDragRef.current;
    if (!drag) return;
    const delta = ((drag.startY - event.clientY) / window.innerHeight) * 100;
    setSheetPct(clamp(drag.startPct + delta, 8, 92));
  };

  const endSheetDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = sheetDragRef.current;
    if (!drag) return;
    sheetDragRef.current = null;
    const pct = sheetPct ?? drag.startPct;
    setSheetPct(null);
    if (pct < 20) changeOverlay("hidden");
    else if (pct < 52) changeOverlay("peek");
    else changeOverlay("pinned");
    event.currentTarget.releasePointerCapture?.(event.pointerId);
  };

  const handleCanvasPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.pointerType === "touch") {
      activePointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (activePointersRef.current.size === 2) {
        dragRef.current = null;
        const [first, second] = [...activePointersRef.current.values()];
        pinchRef.current = {
          distance: Math.max(1, Math.hypot(first.x - second.x, first.y - second.y)),
          midX: (first.x + second.x) / 2,
          midY: (first.y + second.y) / 2,
        };
        event.currentTarget.setPointerCapture(event.pointerId);
        return;
      }
    }
    if (event.button !== 0) return;
    if ((event.target as Element).closest("[data-wb='node']")) return;
    dragRef.current = {
      x: event.clientX,
      y: event.clientY,
      cx: viewportRef.current.cx,
      cy: viewportRef.current.cy,
      moved: false,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const handleCanvasPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.pointerType === "touch" && activePointersRef.current.has(event.pointerId)) {
      activePointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
      const pinch = pinchRef.current;
      if (pinch && activePointersRef.current.size >= 2) {
        const [first, second] = [...activePointersRef.current.values()];
        const distance = Math.max(1, Math.hypot(first.x - second.x, first.y - second.y));
        const midX = (first.x + second.x) / 2;
        const midY = (first.y + second.y) / 2;
        const element = canvasElRef.current;
        if (element && distance !== pinch.distance) {
          const rect = element.getBoundingClientRect();
          queueZoom(midX - rect.left, midY - rect.top, distance / pinch.distance);
        }
        pinch.distance = distance;
        pinch.midX = midX;
        pinch.midY = midY;
        return;
      }
    }
    const drag = dragRef.current;
    if (!drag) return;
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    if (Math.abs(dx) > 3 || Math.abs(dy) > 3) {
      drag.moved = true;
      markFollowOff();
    }
    setViewport((value) => ({
      ...value,
      cx: drag.cx - dx / value.zoom,
      cy: drag.cy - dy / value.zoom,
    }));
  };

  const handleCanvasPointerUp = (event: ReactPointerEvent<HTMLDivElement>) => {
    activePointersRef.current.delete(event.pointerId);
    if (activePointersRef.current.size < 2) {
      if (pinchRef.current) suppressBlankClickRef.current = true;
      pinchRef.current = null;
    }
    if (pinchRef.current) return;
    const drag = dragRef.current;
    dragRef.current = null;
    if (drag?.moved) suppressBlankClickRef.current = true;
    event.currentTarget.releasePointerCapture?.(event.pointerId);
  };

  const handleCanvasClick = () => {
    if (suppressBlankClickRef.current) {
      suppressBlankClickRef.current = false;
      return;
    }
    clearSelection();
  };

  const relatedNotes = selectedNode
    ? notes.filter((note) =>
        (note.targets ?? []).some((target) => target.segmentUid === selectedNode.uid),
      )
    : notes;

  const renderSpeakerBadge = (sentence: TranscriptSentence | null) => {
    if (!sentence) return null;
    const speaker = speakers.find(
      (candidate) => candidate.id === (sentence.speakerId ?? sentence.speaker_id),
    );
    const color = speakerColor(sentence);
    return (
      <span className={`wb-speaker-chip wb-speaker-${color}`} data-wb="speaker-label">
        <span className="wb-speaker-dot" aria-hidden />
        <span>{speaker?.name ?? sentence.speakerLabel ?? sentence.speaker_label ?? "说话人"}</span>
        {(speaker?.role || sentence.speakerLabel || sentence.speaker_label) && (
          <span className="wb-speaker-role">
            {speaker?.role ?? sentence.speakerLabel ?? sentence.speaker_label}
          </span>
        )}
        {sentence.overlap && <span className="wb-overlap-badge">重叠</span>}
      </span>
    );
  };

  const renderStageTokens = () => {
    if (stageTokens.length === 0) {
      return <span>{currentSentence?.text ?? ""}</span>;
    }
    return stageTokens.map((token, index) => (
      <span
        key={`${token.uid}-${index}`}
        className={[
          "wb-token",
          isTokenCurrent(token) ? "is-current-token" : "",
          isTokenSelected(token) ? "is-selected-token" : "",
          token.interpolated ? "is-interpolated" : "",
        ]
          .filter(Boolean)
          .join(" ")}
        data-wb="token"
        data-token-uid={token.uid}
        data-node-uid={token.uid}
        data-start-ms={token.fromMs}
        data-end-ms={token.toMs}
        data-current={isTokenCurrent(token) ? "true" : undefined}
        data-interpolated={token.interpolated ? "true" : undefined}
        title={token.interpolated ? "按句内比例估算" : undefined}
        onClick={(event) => {
          event.stopPropagation();
          const word = nodeByUid.get(token.uid);
          if (word) selectNode(word, "stage", !event.shiftKey);
        }}
      >
        {token.text}
        {index < stageTokens.length - 1 ? " " : ""}
      </span>
    ));
  };

  const renderSentenceNode = (node: TreeNode) => {
    const list = tokensBySentence.get(node.uid) ?? [];
    if (list.length === 0) {
      return <div className="wb-node-title wb-sentence-title">{node.text}</div>;
    }
    return (
      <div
        className="wb-sentence-tokens"
        data-wb="canvas-sentence"
        data-sentence-uid={node.uid}
      >
        {list.map((token, index) => (
          <span
            key={`${token.uid}-${index}`}
            className={[
              "wb-token",
              isTokenCurrent(token) ? "is-current-token" : "",
              isTokenSelected(token) ? "is-selected-token" : "",
              token.interpolated ? "is-interpolated" : "",
            ]
              .filter(Boolean)
              .join(" ")}
            data-wb="token"
            data-token-uid={token.uid}
            data-node-uid={token.uid}
            data-current={isTokenCurrent(token) ? "true" : undefined}
            data-interpolated={token.interpolated ? "true" : undefined}
            title={token.interpolated ? "按句内比例估算" : undefined}
            onClick={(event) => {
              event.stopPropagation();
              const word = nodeByUid.get(token.uid);
              if (word) selectNode(word, event.shiftKey ? "canvas" : "canvas", !event.shiftKey);
            }}
          >
            {token.text}
            {index < list.length - 1 ? " " : ""}
          </span>
        ))}
      </div>
    );
  };

  const renderNode = (layout: LayoutNode) => {
    const node = layout.node;
    const isSelected = selectionTargetUid === node.uid;
    const isCurrent = currentSentenceUid === node.uid;
    const isFocus = focusNodeId === node.uid;
    const hasChildren = (world?.children.get(node.uid)?.length ?? 0) > 0;
    const isL4 = node.level === "morpheme" || node.level === "letter_cluster";
    const axis = node.level === "morpheme" ? "morpheme" : node.level === "letter_cluster" ? "letter_cluster" : undefined;
    const ghost =
      isSelected &&
      (selectionResolution.status === "missing" || selectionResolution.status === "stale");
    return (
      <div
        key={node.uid}
        className={[
          "wb-node",
          `wb-node-${node.level}`,
          isSelected ? "is-selected" : "",
          isCurrent ? "is-current" : "",
          isFocus ? "is-focus" : "",
          node.virtual ? "is-virtual" : "",
          ghost ? "is-ghost" : "",
        ]
          .filter(Boolean)
          .join(" ")}
        data-wb="node"
        data-node-uid={node.uid}
        data-level={node.level}
        data-selected={isSelected ? "true" : undefined}
        data-current={isCurrent ? "true" : undefined}
        data-focus={isFocus ? "true" : undefined}
        data-l4-axis={axis}
        data-virtual={node.virtual ? "true" : undefined}
        role="treeitem"
        aria-level={LEVEL_RANK[node.level] + 1}
        aria-selected={isSelected}
        aria-expanded={hasChildren ? expandedSet.has(node.uid) : undefined}
        tabIndex={-1}
        style={{
          left: layout.x,
          top: layout.y - layout.h / 2,
          width: layout.w,
          height: layout.h,
        }}
        onPointerDown={() => {
          loopBeforePointerRef.current = controller.getSnapshot().loop;
        }}
        onClick={(event) => {
          event.stopPropagation();
          selectNode(node, "canvas", !event.shiftKey);
        }}
        onDoubleClick={(event) => {
          event.stopPropagation();
          const previousLoop = loopBeforePointerRef.current;
          if (previousLoop !== controller.getSnapshot().loop) {
            controller.setLoop(previousLoop);
            emitEvent("loop_change", { restored: true, targetUid: node.uid });
          }
          focusToNode(node.uid);
        }}
      >
        <div className="wb-node-head">
          <span className="wb-node-level">{LEVEL_LABEL[node.level]}</span>
          {node.virtual && <span className="wb-node-flag">个人</span>}
          {node.overlap && <span className="wb-node-flag">重叠</span>}
          {node.speakerColorToken && (
            <span
              className={`wb-speaker-dot wb-speaker-${node.speakerColorToken}`}
              aria-hidden
            />
          )}
          {node.speakerLabel && <span className="wb-node-speaker">{node.speakerLabel}</span>}
          {hasChildren && (
            <span className="wb-node-count" aria-hidden>
              {world?.children.get(node.uid)?.length ?? node.childCount ?? 0}
            </span>
          )}
        </div>
        {node.level === "sentence" ? (
          renderSentenceNode(node)
        ) : (
          <div className="wb-node-title">{nodeTitle(node)}</div>
        )}
        {isL4 && <div className="wb-node-gloss">{definitionText(node)}</div>}
        <div className="wb-node-foot">
          {node.level !== "material" && (
            <span className="wb-time">{formatClock(node.startMs)}</span>
          )}
          {(node.noteCount ?? 0) > 0 && <span className="wb-node-note">笔记 {node.noteCount}</span>}
          {isL4 && <span className="wb-l4-pin">钉版本</span>}
        </div>
      </div>
    );
  };

  const renderGhostNode = (layout: LayoutNode) => {
    const node = layout.node;
    return (
      <div
        key={`layer-ghost-${node.uid}`}
        className={`wb-node wb-node-${node.level} is-layer-ghost`}
        data-wb="node-ghost"
        data-node-uid={node.uid}
        data-level={node.level}
        aria-hidden="true"
        style={{
          left: layout.x,
          top: layout.y - layout.h / 2,
          width: layout.w,
          height: layout.h,
        }}
      >
        <div className="wb-node-head">
          <span className="wb-node-level">{LEVEL_LABEL[node.level]}</span>
        </div>
        <div className="wb-node-title">{nodeTitle(node)}</div>
      </div>
    );
  };

  const renderSummary = () => {
    const scopeLabel: Record<SummaryAttachment["scope"], string> = {
      material: "素材",
      chapter: "章",
      paragraph: "段",
    };
    return (
      <section className="wb-summary" data-wb="summary" aria-labelledby="wb-summary-title">
        <header className="wb-section-head">
          <h3 id="wb-summary-title">摘要</h3>
          <span className="wb-badge">派生</span>
          <span className="wb-badge">{summaries.length}</span>
        </header>
        {summaries.length === 0 ? (
          <p className="wb-empty">当前版本未提供摘要。</p>
        ) : (
          <div className="wb-summary-list">
            {summaries.map((item) => {
              const scopeNode = nodeByUid.get(item.scopeUid) ?? null;
              const focused = summaryFocusUid === item.scopeUid;
              return (
                <article
                  className={`wb-summary-card${focused ? " is-focused" : ""}`}
                  data-wb="summary-attachment"
                  data-summary-uid={item.scopeUid}
                  data-summary-scope={item.scope}
                  key={`${item.scope}:${item.scopeUid}`}
                >
                  <button
                    type="button"
                    className="wb-summary-open"
                    data-wb="summary-open"
                    aria-pressed={focused}
                    onClick={() => openSummary(item.scopeUid)}
                  >
                    <span className="wb-badge">摘要</span>
                    <span className="wb-badge">派生</span>
                    <span className="wb-summary-scope">{scopeLabel[item.scope]}</span>
                    <span className="wb-time">
                      {scopeNode
                        ? `${formatClock(scopeNode.startMs)}–${formatClock(scopeNode.endMs)}`
                        : "—"}
                    </span>
                  </button>
                  {item.title && <h4 className="wb-summary-title">{item.title}</h4>}
                  <div className="wb-summary-body">
                    {item.body
                      .split(/\n+/)
                      .filter((line) => line.trim())
                      .map((line, index) => (
                        <p className="wb-copy" key={`${item.scopeUid}-${index}`}>
                          {line}
                        </p>
                      ))}
                  </div>
                  <button
                    type="button"
                    className="wb-secondary-action"
                    data-wb="summary-locate"
                    disabled={!scopeNode}
                    onClick={() => {
                      if (scopeNode) selectNode(scopeNode, "keyboard", false);
                    }}
                  >
                    定位作用域
                  </button>
                </article>
              );
            })}
          </div>
        )}
        <p className="wb-derivation-note">摘要为派生对象，无独立时间，不进入选择、不启用循环。</p>
      </section>
    );
  };

  const renderQuestions = () =>
    questions.length > 0 && (
      <section className="wb-questions" aria-labelledby="wb-questions-title">
        <header className="wb-section-head">
          <h3 id="wb-questions-title">问题树</h3>
          <span className="wb-badge">有答案</span>
        </header>
        <div className="wb-question-list">
          {questions.map((question) => {
            const anchor = nodeByUid.get(question.anchor_uid) ?? null;
            return (
              <article
                className="wb-question"
                data-wb="question"
                data-question-id={question.id}
                key={question.id}
              >
                <div className="wb-question-head">
                  <span className="wb-question-id">{question.id}</span>
                  <p>{question.question}</p>
                </div>
                <p className="wb-answer">
                  <span>答案</span>
                  {question.answer}
                </p>
                <div className="wb-question-foot">
                  <button
                    type="button"
                    className="wb-link-button"
                    data-wb="question-anchor"
                    onClick={() => {
                      if (anchor) selectNode(anchor, "keyboard", true);
                      else setToast("锚点对象不在当前内容版本中。");
                    }}
                  >
                    锚点：{anchor ? nodeTitle(anchor) : shortId(question.answer_source_segment_uid)}
                  </button>
                  {typeof question.confidence === "number" && (
                    <span className="wb-time">置信度 {question.confidence.toFixed(2)}</span>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      </section>
    );

  const renderSpeakers = () =>
    speakers.length > 0 && (
      <section className="wb-speakers" aria-labelledby="wb-speakers-title">
        <header className="wb-section-head">
          <h3 id="wb-speakers-title">说话人</h3>
          <span className="wb-badge">双通道标签</span>
        </header>
        <div className="wb-speaker-list">
          {speakers.map((speaker) => (
            <span
              className={`wb-speaker-card wb-speaker-${speaker.color_token ?? speaker.colorToken ?? "neutral"}`}
              data-wb="speaker"
              data-speaker-id={speaker.id}
              key={speaker.id}
            >
              <span className="wb-speaker-dot" aria-hidden />
              <strong>{speaker.name}</strong>
              <span className="wb-speaker-role">{speaker.role ?? speaker.label}</span>
            </span>
          ))}
        </div>
      </section>
    );

  const renderObjectTab = () => (
    <div className="wb-inspector-scroll">
      {selectedNode ? (
        <section className="wb-object-card" data-wb="selection-detail">
          <header className="wb-object-head">
            <span className={`wb-level-tag wb-level-${selectedNode.level}`}>
              {LEVEL_LABEL[selectedNode.level]}
            </span>
            <h2>{nodeTitle(selectedNode)}</h2>
          </header>
          <div className="wb-object-meta">
            {selectedNode.speakerLabel && (
              <span>
                说话人 <strong>{selectedNode.speakerLabel}</strong>
              </span>
            )}
            <span className="wb-time">
              {formatClock(selectedNode.startMs)}–{formatClock(selectedNode.endMs)}
            </span>
            <span>范围 {(selectedNode.endMs ?? 0) - (selectedNode.startMs ?? 0)}ms</span>
            <span>子对象 {world?.children.get(selectedNode.uid)?.length ?? 0}</span>
          </div>
          {selectedNode.virtual && (
            <p className="wb-derivation-note">个人结构派生节点；不复制正文。</p>
          )}
          {selectedNode.level === "word" && (
            <button
              type="button"
              className="wb-secondary-action"
              data-wb="view-l4"
              onClick={() => {
                setL4WordUid(selectedNode.uid);
                setPanel((value) => ({ ...value, activeTab: "l4" }));
              }}
            >
              查看 L4 两轴 occurrence
            </button>
          )}
        </section>
      ) : (
        <p className="wb-empty">
          未选择对象。{selectionMissing ? "旧选择对象已不在当前版本中。" : "单击画布中的句子、语块、词或段落。"}
        </p>
      )}
      {renderSummary()}
      {renderQuestions()}
      {renderSpeakers()}
      {warnings.length > 0 && (
        <section className="wb-warnings" data-wb="warnings">
          <h3>个人结构提示</h3>
          {warnings.map((warning, index) => (
            <p key={`${warning.code}-${warning.parentUid}-${index}`}>
              {warning.code === "gap" ? "空洞" : "重叠"}：{formatClock(warning.fromMs)}–
              {formatClock(warning.toMs)}
            </p>
          ))}
        </section>
      )}
    </div>
  );

  const renderNotesTab = () => (
    <div className="wb-inspector-scroll">
      <section className="wb-note-section" aria-labelledby="wb-notes-title">
        <header className="wb-section-head">
          <h3 id="wb-notes-title">笔记</h3>
          <span className="wb-badge">绑定版本</span>
        </header>
        <p className="wb-copy">
          {selectedNode ? `对象：${nodeTitle(selectedNode)}` : "对象：素材"} · 当前内容版本 v
          {tree?.currentVersionNo ?? tree?.version.versionNo}
        </p>
        <label className="wb-field">
          <span>写一条笔记</span>
          <textarea
            data-wb="note-editor"
            value={noteDraft}
            maxLength={4000}
            rows={4}
            placeholder="记录观察、例句或问题…"
            onChange={(event) => setNoteDraft(event.target.value)}
          />
        </label>
        <button
          type="button"
          className="wb-primary-action"
          data-wb="note-save"
          disabled={!noteDraft.trim() || noteBusy}
          onClick={() => void saveNote()}
        >
          {noteBusy ? "保存中…" : "保存笔记"}
        </button>
        <div className="wb-note-list">
          {relatedNotes.length === 0 ? (
            <p className="wb-empty">尚无笔记。写入后 append，不重新请求转写。</p>
          ) : (
            relatedNotes.map((note) => (
              <article className="wb-note" data-wb="note" key={note.id}>
                <p>{note.body}</p>
                <footer>
                  <span className="wb-time">{new Date(note.createdAt).toLocaleTimeString()}</span>
                  <span>v{tree?.currentVersionNo ?? tree?.version.versionNo}</span>
                </footer>
              </article>
            ))
          )}
        </div>
      </section>
    </div>
  );

  const renderL4Group = (axis: "morpheme" | "letter_cluster", items: TreeNode[]) => (
    <section className="wb-l4-group" data-wb="l4-group" data-axis={axis}>
      <header className="wb-section-head">
        <h3>{axis === "morpheme" ? "词素 occurrence" : "字母组合 occurrence"}</h3>
        <span className="wb-badge">{items.length}</span>
      </header>
      {items.length === 0 ? (
        <p className="wb-empty">该词没有{axis === "morpheme" ? "词素" : "字母组合"}切分。</p>
      ) : (
        <div className="wb-l4-list">
          {items.map((node) => (
            <article
              className="wb-l4-occurrence"
              data-wb="l4-occurrence"
              data-axis={axis}
              data-occurrence-uid={node.uid}
              data-pinned={node.definition?.published ? "true" : "false"}
              key={node.uid}
            >
              <div className="wb-l4-head">
                <strong>{node.text}</strong>
                <span className="wb-axis-tag">
                  {axis === "morpheme" ? "词素" : "字母组合"}
                </span>
              </div>
              <p>{definitionText(node)}</p>
              <footer>
                <span className="wb-time">definition_ref {shortId(node.definitionRef)}</span>
                <span>
                  {node.definition?.published ? "已发布 · 钉版本" : "未发布"}
                  {node.definition?.versionNo ? ` v${node.definition.versionNo}` : ""}
                </span>
              </footer>
            </article>
          ))}
        </div>
      )}
    </section>
  );

  const renderL4Tab = () => (
    <div className="wb-inspector-scroll">
      <section className="wb-l4-section">
        <header className="wb-section-head">
          <h3>L4 · 两轴</h3>
          <span className="wb-badge">occurrence</span>
        </header>
        <p className="wb-copy">
          词素（词根/词缀）与字母组合是两套独立轴；这里只显示 occurrence 与定义，不生成单词列表。
        </p>
        {!detailLoaded && (
          <p className="wb-empty" data-wb="l4-loading" role="status">
            词汇层仍在载入；L4 occurrence 稍后出现，不影响播放。
          </p>
        )}
        <div className="wb-l4-picker" role="group" aria-label="L4 示例词">
          {l4ExampleWords.question && (
            <button
              type="button"
              className={l4Word?.uid === l4ExampleWords.question.uid ? "is-active" : ""}
              data-wb="l4-pick"
              onClick={() => {
                setL4WordUid(l4ExampleWords.question!.uid);
                focusToNode(l4ExampleWords.question!.uid, "L4");
              }}
            >
              question
            </button>
          )}
          {l4ExampleWords.information && (
            <button
              type="button"
              className={l4Word?.uid === l4ExampleWords.information.uid ? "is-active" : ""}
              data-wb="l4-pick"
              onClick={() => {
                setL4WordUid(l4ExampleWords.information!.uid);
                focusToNode(l4ExampleWords.information!.uid, "L4");
              }}
            >
              information
            </button>
          )}
          {selectedWord && (
            <button
              type="button"
              className={l4Word?.uid === selectedWord.uid ? "is-active" : ""}
              data-wb="l4-pick"
              onClick={() => setL4WordUid(selectedWord.uid)}
            >
              当前选词 {selectedWord.text}
            </button>
          )}
        </div>
        {l4Word ? (
          <>
            <div className="wb-l4-word-head">
              <span>当前词</span>
              <strong>{l4Word.text}</strong>
              <span className="wb-time">
                {formatClock(l4Word.startMs)}–{formatClock(l4Word.endMs)}
              </span>
            </div>
            {renderL4Group("morpheme", l4Morphemes)}
            {renderL4Group("letter_cluster", l4Clusters)}
            <button
              type="button"
              className="wb-secondary-action"
              data-wb="l4-canvas"
              onClick={() => {
                changeOverlay(overlayMode === "hidden" ? "peek" : overlayMode);
                focusToNode(l4Word.uid, "L4");
              }}
            >
              在画布查看两轴
            </button>
          </>
        ) : (
          <p className="wb-empty">选择含 L4 的单词后显示两轴 occurrence。</p>
        )}
      </section>
    </div>
  );

  const renderInspector = () => (
    <aside className="wb-inspector" data-wb="inspector" aria-label="检查器">
      <header className="wb-inspector-head">
        <div className="wb-tabs" role="tablist" aria-label="检查器视图">
          {(["object", "notes", "l4"] as PanelTab[]).map((tab) => (
            <button
              type="button"
              key={tab}
              role="tab"
              aria-selected={panel.activeTab === tab}
              data-wb="inspector-tab"
              data-tab={tab}
              className={panel.activeTab === tab ? "is-active" : ""}
              onClick={() => setPanel((value) => ({ ...value, activeTab: tab }))}
            >
              {tab === "object" ? "对象" : tab === "notes" ? "笔记" : "L4"}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="wb-icon-button"
          aria-label="关闭检查器"
          data-wb="inspector-close"
          onClick={() => setPanel((value) => ({ ...value, inspectorOpen: false }))}
        >
          ×
        </button>
      </header>
      {panel.activeTab === "object" && renderObjectTab()}
      {panel.activeTab === "notes" && renderNotesTab()}
      {panel.activeTab === "l4" && renderL4Tab()}
    </aside>
  );

  const debugPayload = {
    overlayMode,
    zoomLevel,
    focusNodeId,
    selection,
    selectionResolution,
    visibleUids: visibleLayouts.map((layout) => layout.node.uid),
    renderedUids: renderedLayouts.map((layout) => layout.node.uid),
    currentSentenceUid,
    currentTokenUid,
    loop: controller.getSnapshot().loop,
    follow,
    playing: controller.getSnapshot().playing,
    playheadMs: controller.getSnapshot().playheadMs,
    subtitleMode,
    captionPlacement,
    calibration,
    mediaSource,
    showTranslation,
    panel,
    viewport,
    warnings,
    l4: { morpheme: l4Morphemes.length, letterCluster: l4Clusters.length },
    counts: requestCounts.current,
    events: eventsRef.current,
    ready,
    contentVersion: tree?.content_version ?? null,
    staleContent,
    stats: {
      nodes: nodes.length,
      sentences: sentences.length,
      tokens: tokens.length,
    },
  };

  useEffect(() => {
    (window as unknown as { __wbDebug?: unknown }).__wbDebug = {
      ...debugPayload,
      select: (uid: string) => {
        const node = nodeByUid.get(uid);
        if (node) selectNode(node, "keyboard", true);
      },
      selectOnly: (uid: string) => {
        const node = nodeByUid.get(uid);
        if (node) selectNode(node, "keyboard", false);
      },
      focus: (uid: string) => focusToNode(uid),
      setOverlay: (mode: OverlayMode) => changeOverlay(mode),
      setZoomLevel: (level: ZoomLevel) => applyZoomLevel(level),
      setViewport: (value: Viewport) => setViewport(value),
      seek: (ms: number) => controller.seek(ms),
      clearSelection,
    };
    (window as unknown as { __wbEvents?: unknown }).__wbEvents = eventsRef.current;
  });

  const inspectorVisible = panel.inspectorOpen;

  return (
    <div
      className="wb-root"
      data-wb="root"
      data-overlay={overlayMode}
      data-ready={ready ? "true" : "false"}
      data-size={subtitleSize}
      style={
        {
          "--split": `${splitPct}%`,
          ...(sheetPct !== null ? { "--sheet-h": `${sheetPct}dvh` } : {}),
        } as CSSProperties
      }
    >
      {!ready && !loadError && (
        <div
          className="wb-boot"
          data-wb="loading"
          data-load-stage={loadStage}
          data-load-elapsed={loadElapsed}
          role="status"
          aria-live="polite"
        >
          <div className="wb-boot-stage" aria-hidden="true">
            <div className="wb-boot-topbar">
              <span className="wb-boot-pill" />
              <span className="wb-boot-line is-short" />
            </div>
            <div className="wb-boot-title">
              <span className="wb-boot-line is-title" />
              <span className="wb-boot-line is-sub" />
            </div>
            <div className="wb-boot-caption">
              <span />
              <span />
            </div>
            <div className="wb-boot-transport">
              <span className="wb-boot-round" />
              <span className="wb-boot-track" />
              <span className="wb-boot-chip" />
            </div>
          </div>
          <div className="wb-boot-card">
            <span className="wb-boot-spinner" aria-hidden="true" />
            <div className="wb-boot-copy">
              <strong data-wb="loading-stage">{LOAD_STAGE_COPY[loadStage]}</strong>
              <p>先显示结构骨架，词与逐词时间随后补载；无需等待全部对象。</p>
              {loadElapsed >= 4 && (
                <p className="wb-boot-hint" data-wb="loading-elapsed">
                  已等待 {loadElapsed} 秒；网络较慢时仍会分段载入，无需刷新。
                </p>
              )}
              {loadElapsed >= 20 && (
                <p className="wb-boot-hint">超过 30 秒会自动超时并给出重试按钮。</p>
              )}
            </div>
            <div className="wb-boot-progress" aria-hidden="true">
              <span style={{ width: `${LOAD_STAGE_PROGRESS[loadStage]}%` }} />
            </div>
          </div>
        </div>
      )}
      {loadError && (
        <div className="wb-fatal" data-wb="error" role="alert">
          <h1>工作台加载失败</h1>
          <p>{loadError}</p>
          <div className="wb-fatal-actions">
            <button
              type="button"
              className="wb-primary-action"
              onClick={() => setRetryKey((value) => value + 1)}
            >
              重试
            </button>
            <button
              type="button"
              className="wb-secondary-action"
              onClick={() => window.location.reload()}
            >
              刷新页面
            </button>
          </div>
        </div>
      )}

      {tree && (
        <>
          <section
            className="wb-stage"
            data-wb="stage"
            aria-label="舞台"
            data-captions={captionVisible ? "app" : "off"}
            data-subtitle-mode={subtitleMode}
            data-subtitle-surface={surface}
            data-caption-placement={captionPlacement}
            data-media-source={mediaSource}
            style={
              {
                "--wb-wave-h": `${waveStack}px`,
                "--wb-caption-h": `${captionHeight}px`,
                "--wb-caption-stack": `${captionStack}px`,
              } as CSSProperties
            }
          >
            <video
              ref={videoRef}
              className="wb-video"
              data-wb="media"
              data-visible={mediaSource === "video" ? "true" : "false"}
              data-active={mediaSource === "video" ? "true" : "false"}
              src={tree.material.media.video}
              poster={tree.material.media.poster || undefined}
              playsInline
              muted={mediaSource !== "video"}
              preload="metadata"
              onClick={() => controller.toggle()}
            />
            {hasAudio && (
              <audio
                ref={audioRef}
                className="wb-audio-engine"
                data-wb="audio"
                data-active={mediaSource === "audio" ? "true" : "false"}
                src={tree.material.media.audio}
                muted={mediaSource !== "audio"}
                preload="metadata"
                aria-hidden="true"
              />
            )}
            {burnedIn && mediaSource === "video" && (
              <BurnedInMask
                videoRef={videoRef}
                mask={burnedInMask}
                enabled={surface !== "original"}
              />
            )}

            {flowVisible && (
              <FlowLayer
                sentences={sentences}
                tokensBySentence={tokensBySentence}
                childrenByParent={childrenByParent}
                currentSentenceUid={currentSentenceUid}
                status={sentenceStatus}
                playheadMs={playback.playheadMs}
                follow={follow}
                paused={!playback.playing && playback.playheadMs > 0}
                selectedSentenceUid={selectedSentenceUid}
                selectedTokenUid={selectedTokenUid}
                showTranslation={showTranslation}
                subtitleSize={subtitleSize}
                compact={isMobile}
                onSentencePress={flowSentencePress}
                onSentenceLoop={flowSentenceLoop}
                onTokenPress={flowTokenPress}
                onNodePress={flowNodePress}
                onManualScroll={markFollowOff}
                onResumeFollow={() => setFollowMode(true)}
                onClearSelection={clearSelection}
              />
            )}

            {waveVisible && (
              <AudioTrack
                url={tree.material.media.audio}
                revision={media?.revision ?? tree.material.versionId}
                durationMs={tree.material.durationMs}
                playheadMs={playback.playheadMs}
                sentences={waveSentences}
                chunks={waveChunks}
                currentSentenceUid={currentSentenceUid}
                onSeek={(ms) => {
                  controller.seek(ms);
                  markFollowOff();
                }}
              />
            )}

            <header className="wb-topbar">
              <div className="wb-title-block">
                <div className="wb-demo-row">
                  {tree.material.draft ? (
                    <span className="wb-demo-badge is-draft" data-wb="draft-badge">
                      草稿版
                    </span>
                  ) : tree.material.demoStructure ? (
                    <span className="wb-demo-badge" data-wb="demo-badge">
                      演示素材
                    </span>
                  ) : (
                    <span className="wb-demo-badge" data-wb="demo-badge">
                      正式素材
                    </span>
                  )}
                  {(tree.version?.demoStructure ?? tree.material.demoStructure) && (
                    <span className="wb-demo-badge is-structure" data-wb="demo-badge">
                      演示结构
                    </span>
                  )}
                  {tree.material.draft && tree.material.draftNote ? (
                    <span className="wb-draft-note" data-wb="draft-note">
                      {tree.material.draftNote}
                    </span>
                  ) : null}
                  {media?.captionsBurnedIn ? (
                    <span
                      className="wb-draft-note"
                      data-wb="burned-in-note"
                      data-state={surface}
                    >
                      {surface === "original"
                        ? "正在显示原字幕"
                        : surface === "off"
                          ? "App 字幕已关闭 · 原字幕已遮罩"
                          : "画面已烧录中英字幕 · App 字幕已开启（遮罩）"}
                    </span>
                  ) : null}
                  {headerSummary && (
                    <button
                      type="button"
                      className="wb-summary-chip"
                      data-wb="summary-chip"
                      data-summary-scope={headerSummary.scope}
                      onClick={() => openSummary(headerSummary.scopeUid)}
                    >
                      摘要 · 派生 ·{" "}
                      {headerSummary.scope === "material"
                        ? "素材"
                        : headerSummary.scope === "chapter"
                          ? "章"
                          : "段"}
                    </button>
                  )}
                </div>
                <h1>{tree.material.title}</h1>
                <p className="wb-subtitle-line">
                  {tree.material.segmentLabel ?? "Segment 01"} ·{" "}
                  {tree.material.videoTitle ?? "访谈片段"} ·{" "}
                  <span className="wb-time">{formatClock(tree.material.durationMs)}</span>
                </p>
                <div className="wb-status-row" data-wb="topbar-status" aria-label="工作台状态">
                  <div className="wb-surface-switch" role="group" aria-label="字幕面">
                    {SURFACE_OPTIONS.map((option) => (
                      <button
                        type="button"
                        key={option.id}
                        className={`wb-surface-button${surface === option.id ? " is-active" : ""}`}
                        data-wb="surface-option"
                        data-surface={option.id}
                        aria-pressed={surface === option.id}
                        onClick={() => changeSurface(option.id)}
                      >
                        {option.label}
                      </button>
                    ))}
                  </div>
                  {burnedIn && captionVisible && (
                    <button
                      type="button"
                      className="wb-status-chip"
                      data-wb="caption-placement"
                      data-state={captionPlacement}
                      aria-pressed={captionPlacement === "below"}
                      onClick={() => {
                        const next: CaptionPlacement =
                          captionPlacement === "below" ? "overlay" : "below";
                        setCaptionPlacement(next);
                        emitEvent("caption_placement_change", {
                          captionPlacement: next,
                        });
                      }}
                    >
                      {captionPlacement === "below" ? "字幕放回画面" : "字幕移到下方"}
                    </button>
                  )}
                  <button
                    type="button"
                    className="wb-status-chip"
                    data-wb="translation-status"
                    data-state={showTranslation ? "on" : "off"}
                    aria-pressed={showTranslation}
                    onClick={() => {
                      const next = toggleTranslation(showTranslationRef.current);
                      setShowTranslation(next);
                      emitEvent("translation_toggle", { showTranslation: next });
                    }}
                  >
                    译文 {showTranslation ? "开" : "关"}
                  </button>
                  <button
                    type="button"
                    className="wb-status-chip"
                    data-wb="follow-status"
                    data-state={follow ? "on" : "off"}
                    aria-pressed={follow}
                    onClick={() => setFollowMode(!followRef.current)}
                  >
                    {follow ? "跟随中" : "跟随关闭"}
                  </button>
                </div>
              </div>
              <div className="wb-top-actions">
                <span className={`wb-follow-pill ${follow ? "is-on" : "is-off"}`} aria-live="polite">
                  {follow ? "跟随中" : "跟随关闭"}
                </span>
                <button
                  type="button"
                  className={`wb-ghost-button${debugOpen ? " is-active" : ""}`}
                  data-wb="debug-toggle"
                  aria-expanded={debugOpen}
                  aria-controls="wb-debug-popover"
                  onClick={toggleDebug}
                >
                  调试
                </button>
                <button
                  type="button"
                  className="wb-icon-button"
                  data-wb="help"
                  aria-label="快捷键帮助"
                  onClick={() => setHelpOpen(true)}
                >
                  ?
                </button>
                <button
                  type="button"
                  className="wb-ghost-button"
                  data-wb="overlay-open"
                  aria-expanded={overlayMode !== "hidden"}
                  onClick={() =>
                    changeOverlay(overlayMode === "hidden" ? "peek" : "hidden")
                  }
                >
                  {overlayMode === "hidden" ? "结构 · Tab" : "收起 · Esc"}
                </button>
              </div>
            </header>

            {debugOpen && (
              <div
                className="wb-debug-popover"
                id="wb-debug-popover"
                data-wb="debug-popover"
                role="dialog"
                aria-label="调试控件"
              >
                <div className="wb-debug-section">
                  <span className="wb-debug-label">结构镜头</span>
                  <div className="wb-lod-group" role="group" aria-label="语义缩放">
                    {ZOOM_LEVELS.map((level) => (
                      <button
                        type="button"
                        key={level}
                        data-wb="lod"
                        data-level={level}
                        className={zoomLevel === level ? "is-active" : ""}
                        aria-pressed={zoomLevel === level}
                        title={LOD_BANDS.find((band) => band.id === level)?.label}
                        onClick={() => applyZoomLevel(level)}
                      >
                        {level}
                      </button>
                    ))}
                  </div>
                  <span className="wb-zoom-readout" data-wb="zoom-readout">
                    {Math.round(viewport.zoom * 100)}%
                  </span>
                </div>
                <div className="wb-debug-section">
                  <span className="wb-debug-label">画布缩放</span>
                  <button
                    type="button"
                    className="wb-round-small"
                    data-wb="zoom-out"
                    aria-label="缩小画布"
                    onClick={() => zoomBy(1 / 1.2)}
                  >
                    −
                  </button>
                  {[
                    { id: "1", label: "100%", run: () => applyDockZoom(1) },
                    { id: "fit", label: "适配选择", run: fitSelection },
                    { id: "1.5", label: "150%", run: () => applyDockZoom(1.5) },
                    { id: "2", label: "200%", run: () => applyDockZoom(2) },
                  ].map((dock) => (
                    <button
                      type="button"
                      key={dock.id}
                      className="wb-debug-button"
                      data-wb="zoom-dock"
                      data-zoom={dock.id}
                      onClick={dock.run}
                    >
                      {dock.label}
                    </button>
                  ))}
                  <button
                    type="button"
                    className="wb-round-small"
                    data-wb="zoom-in"
                    aria-label="放大画布"
                    onClick={() => zoomBy(1.2)}
                  >
                    +
                  </button>
                </div>
                <div className="wb-debug-section">
                  <span className="wb-debug-label">画布视图</span>
                  <button
                    type="button"
                    className="wb-debug-button"
                    data-wb="fit"
                    onClick={fitMaterial}
                  >
                    适配 0
                  </button>
                  <button
                    type="button"
                    className={`wb-debug-button${outlineOpen ? " is-active" : ""}`}
                    data-wb="outline-toggle"
                    aria-pressed={outlineOpen}
                    onClick={() => setOutlineOpen((value) => !value)}
                  >
                    句子索引 · {sentenceNodes.length}
                  </button>
                  <button
                    type="button"
                    className={`wb-debug-button${inspectorVisible ? " is-active" : ""}`}
                    data-wb="inspector-toggle"
                    aria-pressed={inspectorVisible}
                    onClick={() =>
                      setPanel((value) => ({ ...value, inspectorOpen: !value.inspectorOpen }))
                    }
                  >
                    检查器
                  </button>
                </div>
                <div className="wb-debug-section">
                  <span className="wb-debug-label">字幕字号</span>
                  <div className="wb-size-group" role="group" aria-label="字幕字号">
                    {([0, 1, 2] as SubtitleSize[]).map((size) => (
                      <button
                        type="button"
                        key={size}
                        className={`wb-size-button ${subtitleSize === size ? "is-active" : ""}`}
                        data-wb="subtitle-size"
                        data-size={size}
                        aria-pressed={subtitleSize === size}
                        aria-label={`字幕字号 ${size + 1}`}
                        onClick={() => setSubtitleSize(size)}
                      >
                        A{size === 0 ? "" : size === 1 ? "+" : "++"}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {captionVisible && (
              <div
                ref={captionRef}
                className="wb-caption-wrap"
                data-wb="stage-captions"
                data-subtitle-mode={subtitleMode}
                data-subtitle-surface={surface}
                data-caption-placement={captionPlacement}
                data-sentence-uid={currentSentenceUid ?? undefined}
                data-start-ms={currentSentence ? sentenceStart(currentSentence) ?? undefined : undefined}
                data-end-ms={currentSentence ? sentenceEnd(currentSentence) ?? undefined : undefined}
                data-status={sentenceStatus}
              >
                <div className="wb-caption" data-wb="caption-sentence" data-status={sentenceStatus}>
                  <div className="wb-caption-meta">
                    {renderSpeakerBadge(currentSentence)}
                    {sentenceStatus === "upcoming" && (
                      <span className="wb-caption-pending" data-wb="caption-pending">
                        待开始
                      </span>
                    )}
                    <span className="wb-time wb-caption-time">
                      {formatClock(currentSentence ? sentenceStart(currentSentence) : null)}–
                      {formatClock(currentSentence ? sentenceEnd(currentSentence) : null)}
                    </span>
                  </div>
                  {sentenceStatus === "gap" ? (
                    <p
                      className="wb-caption-text wb-caption-gap"
                      data-wb="caption-gap"
                      aria-live="polite"
                    >
                      …
                    </p>
                  ) : (
                    <p className="wb-caption-text" aria-live="polite">
                      {renderStageTokens()}
                    </p>
                  )}
                  {sentenceStatus !== "gap" &&
                    currentSentence &&
                    visibleTranslation(showTranslation, currentSentence) && (
                      <p className="wb-caption-translation" data-wb="caption-translation">
                        {visibleTranslation(showTranslation, currentSentence)}
                      </p>
                    )}
                </div>
              </div>
            )}

            <div className="wb-transport" data-wb="transport" aria-label="播放控制">
              <button
                ref={playButtonRef}
                type="button"
                className="wb-play-button"
                data-wb="play"
                aria-label={playback.playing ? "暂停" : "播放"}
                onClick={() => controller.toggle()}
              >
                {playback.playing ? "❚❚" : "▶"}
              </button>
              <input
                className="wb-seek"
                data-wb="seek"
                type="range"
                min={0}
                max={durationMs}
                step={10}
                value={clamp(playback.playheadMs, 0, durationMs)}
                aria-label="播放进度"
                onChange={(event) => {
                  controller.seek(Number(event.target.value));
                  markFollowOff();
                }}
              />
              <span className="wb-time wb-time-current">
                {formatClock(playback.playheadMs)} / {formatClock(durationMs)}
              </span>
              <select
                className="wb-rate"
                data-wb="rate"
                aria-label="播放速度"
                value={playback.rate}
                onChange={(event) => {
                  const rate = Number(event.target.value);
                  controller.setRate(rate);
                  emitEvent("rate_change", { rate });
                }}
              >
                {RATES.map((rate) => (
                  <option value={rate} key={rate}>
                    {rate}×
                  </option>
                ))}
              </select>
              <div className="wb-sync" data-wb="timing-calibration" title="正值让字幕与结构提前">
                <span className="wb-sync-label">同步</span>
                <input
                  className="wb-offset-slider"
                  data-wb="offset-slider"
                  type="range"
                  min={OFFSET_MIN_MS}
                  max={OFFSET_MAX_MS}
                  step={10}
                  value={calibration.offsetMs}
                  aria-label="字幕同步偏移"
                  onChange={(event) => {
                    const next = normalizeCalibration({
                      ...calibration,
                      offsetMs: Number(event.target.value),
                    });
                    setCalibration(next);
                    emitEvent("timing_calibration_change", {
                      offsetMs: next.offsetMs,
                      scale: next.scale,
                    });
                  }}
                />
                <span
                  className="wb-offset-value"
                  data-wb="offset-value"
                  data-offset-ms={calibration.offsetMs}
                >
                  {offsetLabel}
                </span>
                <button
                  type="button"
                  className="wb-offset-reset"
                  data-wb="offset-reset"
                  aria-label="重置同步偏移"
                  disabled={calibration.offsetMs === 0}
                  onClick={() => {
                    const next = normalizeCalibration({
                      ...calibration,
                      offsetMs: 0,
                    });
                    setCalibration(next);
                    emitEvent("timing_calibration_change", {
                      offsetMs: next.offsetMs,
                      scale: next.scale,
                    });
                  }}
                >
                  归零
                </button>
              </div>
              <button
                type="button"
                className={`wb-control-button ${surface !== "off" ? "is-active" : ""}`}
                data-wb="subtitles"
                data-state={surface}
                aria-pressed={surface !== "off"}
                aria-label="字幕开关"
                onClick={() => changeSurface(surface === "off" ? "flow" : "off")}
              >
                字幕
              </button>
              {hasAudio && (
                <button
                  type="button"
                  className={`wb-control-button ${mediaSource === "audio" ? "is-active" : ""}`}
                  data-wb="media-source"
                  data-state={mediaSource}
                  aria-pressed={mediaSource === "audio"}
                  aria-label="切换视频 / 音频"
                  onClick={() => {
                    const next: MediaSource = mediaSource === "audio" ? "video" : "audio";
                    setMediaSource(next);
                    emitEvent("media_source_change", { mediaSource: next });
                  }}
                >
                  {mediaSource === "audio" ? "音频" : "视频"}
                </button>
              )}
              {playback.loop && (
                <div className="wb-loop-chip" data-wb="loop" data-loop-start={playback.loop.startMs} data-loop-end={playback.loop.endMs}>
                  <span>
                    循环 {formatClock(playback.loop.startMs)}–{formatClock(playback.loop.endMs)}
                  </span>
                  <button
                    type="button"
                    aria-label="关闭循环"
                    data-wb="loop-clear"
                    onClick={() => {
                      controller.setLoop(null);
                      emitEvent("loop_change", { cleared: true });
                    }}
                  >
                    ×
                  </button>
                </div>
              )}
              {!follow && !isMobile && (
                <button
                  type="button"
                  className="wb-follow-restore"
                  data-wb="follow-restore"
                  onClick={() => setFollowMode(true)}
                >
                  跟随关闭 · 恢复
                </button>
              )}
            </div>

            {!follow && isMobile && (
              <button
                type="button"
                className="wb-follow-restore is-floating"
                data-wb="follow-restore"
                onClick={() => setFollowMode(true)}
              >
                跟随关闭 · 恢复
              </button>
            )}

            {selection && restoreNotice && selectionResolution.status !== "none" && (
              <div
                className="wb-restore-banner"
                data-wb="restore-status"
                data-status={selectionResolution.status}
                role="status"
              >
                <span>
                  {selectionResolution.status === "exact" && "选择已精确恢复"}
                  {selectionResolution.status === "moved" && "选择已恢复，范围随内容更新"}
                  {selectionResolution.status === "missing" && "旧选择对象不在当前版本（ghost），未自动重绑"}
                  {selectionResolution.status === "stale" && "选择来自旧内容版本，未自动重绑"}
                </span>
                {(selectionResolution.status === "missing" ||
                  selectionResolution.status === "stale") && (
                  <>
                    <button
                      type="button"
                      className="wb-banner-action"
                      data-wb="selection-rebind"
                      disabled={!currentSentenceUid}
                      onClick={rebindSelection}
                    >
                      重绑当前句
                    </button>
                    <button
                      type="button"
                      className="wb-banner-action"
                      data-wb="selection-clear"
                      onClick={clearSelection}
                    >
                      清除
                    </button>
                  </>
                )}
                <button
                  type="button"
                  className="wb-banner-close"
                  aria-label="关闭恢复提示"
                  onClick={() => setRestoreNotice(false)}
                >
                  ×
                </button>
              </div>
            )}
            {staleContent && (
              <div className="wb-stale-banner" data-wb="stale-content" role="status">
                内容指针已变化；本页保留请求时的版本，未静默重绑。
              </div>
            )}
            {toast && (
              <div className="wb-toast" data-wb="toast" role="status">
                {toast}
              </div>
            )}
          </section>

          {overlayMode !== "hidden" && (
            <div className="wb-overlay-shell" data-wb="overlay" data-mode={overlayMode}>
              {overlayMode === "pinned" && (
                <div
                  className="wb-divider"
                  data-wb="divider"
                  role="separator"
                  aria-orientation="vertical"
                  aria-label="拖拽调整画布与舞台宽度"
                  aria-valuemin={30}
                  aria-valuemax={70}
                  aria-valuenow={Math.round(splitPct * 10) / 10}
                  tabIndex={0}
                  onPointerDown={beginSplitDrag}
                  onKeyDown={(event) => {
                    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
                      event.preventDefault();
                      event.stopPropagation();
                      nudgeSplit(event.key === "ArrowLeft" ? -2 : 2);
                    } else if (event.key === "Home") {
                      event.preventDefault();
                      event.stopPropagation();
                      applySplit(30);
                    } else if (event.key === "End") {
                      event.preventDefault();
                      event.stopPropagation();
                      applySplit(70);
                    }
                  }}
                  onDoubleClick={() => applySplit(45)}
                />
              )}
              <section className="wb-canvas-panel" data-wb="canvas-panel" aria-label="结构画布">
                <div
                  className="wb-sheet-handle"
                  data-wb="sheet-handle"
                  role="slider"
                  aria-label="拖拽调整画布高度"
                  aria-valuemin={0}
                  aria-valuemax={92}
                  aria-valuenow={overlayMode === "pinned" ? 40 : 30}
                  onPointerDown={beginSheetDrag}
                  onPointerMove={moveSheetDrag}
                  onPointerUp={endSheetDrag}
                >
                  <span />
                </div>
                <header className="wb-canvas-head">
                  <div className="wb-canvas-title">
                    <span className="wb-canvas-kicker">结构画布</span>
                    <h2>{focusPath.length ? focusPath[focusPath.length - 1].label || focusPath[focusPath.length - 1].text || "素材" : "素材"}</h2>
                    <p className="wb-breadcrumb">
                      {focusPath.length
                        ? focusPath.map((node) => LEVEL_LABEL[node.level]).join(" / ")
                        : "素材 / 段 / 句"}
                    </p>
                  </div>
                  <div className="wb-canvas-actions">
                    {!detailLoaded && (
                      <span className="wb-detail-chip" data-wb="detail-loading" role="status">
                        词汇层载入中…
                      </span>
                    )}
                    <button
                      type="button"
                      className="wb-control-button"
                      data-wb="pin"
                      aria-pressed={overlayMode === "pinned"}
                      onClick={togglePin}
                    >
                      {overlayMode === "pinned" ? "已固定 · P" : "固定 · P"}
                    </button>
                    <button
                      type="button"
                      className="wb-icon-button"
                      data-wb="overlay-close"
                      aria-label="收起画布"
                      onClick={() => changeOverlay("hidden")}
                    >
                      ×
                    </button>
                  </div>
                </header>
                <div className="wb-path-rail" data-wb="path-rail" aria-label="对象路径">
                  {focusPath.map((node) => (
                    <button
                      type="button"
                      key={node.uid}
                      data-wb="path-node"
                      data-node-uid={node.uid}
                      data-level={node.level}
                      title={nodeTitle(node)}
                      onClick={() => selectNode(node, "canvas", true)}
                    >
                      <span>{LEVEL_LABEL[node.level]}</span>
                      <strong>{nodeTitle(node)}</strong>
                    </button>
                  ))}
                </div>
                <div className="wb-canvas-body">
                  {outlineOpen && (
                    <aside className="wb-outline" data-wb="outline" aria-label="句子索引">
                      <header className="wb-outline-head">
                        <div>
                          <strong>句子索引</strong>
                          <span>
                            {sentenceNodes.length} 句 · {formatClock(tree?.material.durationMs ?? null)}
                          </span>
                        </div>
                        <button
                          type="button"
                          className="wb-icon-button"
                          aria-label="关闭句子索引"
                          data-wb="outline-close"
                          onClick={() => setOutlineOpen(false)}
                        >
                          ×
                        </button>
                      </header>
                      <ol className="wb-outline-list">
                        {[...sentenceNodes]
                          .sort(
                            (a, b) =>
                              a.ordinal - b.ordinal || (a.startMs ?? 0) - (b.startMs ?? 0),
                          )
                          .map((node, index) => (
                            <li key={node.uid}>
                              <button
                                type="button"
                                data-wb="outline-item"
                                data-node-uid={node.uid}
                                data-current={currentSentenceUid === node.uid ? "true" : undefined}
                                className={
                                  currentSentenceUid === node.uid ? "is-current" : undefined
                                }
                                onClick={() => {
                                  selectNode(node, "canvas", true);
                                  if (isMobile) setOutlineOpen(false);
                                }}
                              >
                                <span className="wb-outline-idx">{index + 1}</span>
                                <span className="wb-outline-text">{node.text}</span>
                                <span className="wb-outline-meta">
                                  {node.speakerLabel ?? "—"} · {formatClock(node.startMs)}
                                </span>
                              </button>
                            </li>
                          ))}
                      </ol>
                    </aside>
                  )}
                  <div
                    ref={canvasElRef}
                    className="wb-canvas-viewport"
                    data-wb="canvas"
                    role="tree"
                    aria-label="结构画布树"
                    tabIndex={0}
                    onPointerDown={handleCanvasPointerDown}
                    onPointerMove={handleCanvasPointerMove}
                    onPointerUp={handleCanvasPointerUp}
                    onPointerCancel={handleCanvasPointerUp}
                    onClick={handleCanvasClick}
                  >
                    <div
                      className="wb-world"
                      style={{
                        width: (world?.bounds.maxX ?? 1000) + 120,
                        height: (world?.bounds.maxY ?? 800) + 120,
                        transform: worldTransform,
                      }}
                    >
                      <svg className="wb-edges" aria-hidden="true">
                        {renderedLayouts.map((layout) => {
                          const parentUid = layout.node.parentUid;
                          const parent = parentUid ? world?.byUid.get(parentUid) : null;
                          if (!parent || !renderedSet.has(parent.node.uid)) return null;
                          const x1 = parent.x + parent.w;
                          const y1 = parent.y;
                          const x2 = layout.x;
                          const y2 = layout.y;
                          const mid = (x1 + x2) / 2;
                          return (
                            <path
                              key={`edge-${layout.node.uid}`}
                              d={`M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`}
                              className={`wb-edge wb-edge-${layout.node.level}`}
                            />
                          );
                        })}
                      </svg>
                      {renderedLayouts.map(renderNode)}
                      {ghostLayouts.map(renderGhostNode)}
                    </div>
                    {showLocateAnchor && (
                      <button
                        type="button"
                        className="wb-locate-anchor"
                        data-wb="locate-anchor"
                        data-target-uid={locateLayout?.node.uid}
                        onPointerDown={(event) => event.stopPropagation()}
                        onClick={(event) => {
                          event.stopPropagation();
                          locateAnchor();
                        }}
                      >
                        定位{selectionTargetUid ? "选择" : currentSentenceUid ? "当前句" : "对象"}
                      </button>
                    )}
                  </div>
                  {inspectorVisible && renderInspector()}
                </div>
              </section>
            </div>
          )}
        </>
      )}

      <p className="wb-live-region" aria-live="polite">
        {currentSentence ? `${currentSpeaker?.name ?? currentSentence.speakerLabel ?? ""}：${currentSentence.text}` : ""}
      </p>

      {devMode && (
        <details className="wb-dev-panel" data-wb="dev-panel">
          <summary>开发</summary>
          <div className="wb-dev-body">
            <p>
              viewer {viewer.slice(0, 8)}… · lens {lens} · nodes {nodes.length} · tokens{" "}
              {tokens.length}
            </p>
            <p>
              选中 uid：{selectionTargetUid ?? "—"}{" "}
              <button
                type="button"
                data-wb="dev-copy-uid"
                disabled={!selectionTargetUid}
                onClick={() => {
                  if (selectionTargetUid) {
                    void navigator.clipboard?.writeText(selectionTargetUid).catch(() => undefined);
                  }
                }}
              >
                复制 uid
              </button>
            </p>
            <p>性能读数：{Math.round(performance.now())} ms since navigation</p>
            <pre data-wb="dev-viewer-state">
              {JSON.stringify(
                {
                  overlayMode,
                  zoomLevel,
                  focusNodeId,
                  selection,
                  playheadMs: playback.playheadMs,
                  follow,
                  showTranslation,
                  splitPct,
                },
                null,
                2,
              )}
            </pre>
            <pre data-wb="dev-events">
              {JSON.stringify(eventsRef.current.slice(-20), null, 2)}
            </pre>
          </div>
        </details>
      )}

      {helpOpen && (
        <div className="wb-modal-backdrop" onClick={() => setHelpOpen(false)}>
          <div
            className="wb-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="wb-help-title"
            onClick={(event) => event.stopPropagation()}
          >
            <header>
              <h2 id="wb-help-title">快捷键</h2>
              <button
                type="button"
                className="wb-icon-button"
                aria-label="关闭帮助"
                onClick={() => setHelpOpen(false)}
              >
                ×
              </button>
            </header>
            <dl className="wb-shortcuts">
              <div><dt>Tab</dt><dd>Hidden ↔ Peek；Pinned 内按焦点顺序循环</dd></div>
              <div><dt>P</dt><dd>Pinned；再按回到 Peek</dd></div>
              <div><dt>Esc</dt><dd>回到 Hidden；播放继续</dd></div>
              <div><dt>Space</dt><dd>播放 / 暂停</dd></div>
              <div><dt>← / →</dt><dd>后退 / 前进 5 秒</dd></div>
              <div><dt>Shift + ← / →</dt><dd>后退 / 前进 1 秒</dd></div>
              <div><dt>画布 ↑ / ↓</dt><dd>上一 / 下一兄弟</dd></div>
              <div><dt>画布 ← / →</dt><dd>父 / 第一个子节点</dd></div>
              <div><dt>E</dt><dd>展开 / 折叠焦点子树</dd></div>
              <div><dt>F</dt><dd>跟随开 / 关</dd></div>
              <div><dt>Shift + F</dt><dd>聚焦选中对象</dd></div>
              <div><dt>T</dt><dd>中文译文开 / 关</dd></div>
              <div><dt>0</dt><dd>适配素材</dd></div>
              <div><dt>+ / −</dt><dd>以画布中心缩放</dd></div>
              <div><dt>Ctrl / ⌘ + 0</dt><dd>重置 100% 并居中当前对象</dd></div>
              <div><dt>R</dt><dd>循环当前选择 / 再按退出循环</dd></div>
              <div><dt>V</dt><dd>切换视频 / 音频</dd></div>
              <div><dt>?</dt><dd>打开本帮助</dd></div>
            </dl>
            <p className="wb-modal-note">
              单击对象只循环该对象范围；Shift+单击只选择；双击聚焦到主 LOD。
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
