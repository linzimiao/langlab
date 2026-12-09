import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";
import {
  BRANCH_COLORS,
  LOD_BANDS,
  LEVEL_LABEL,
  LEVEL_RANK,
  MAX_ZOOM,
  MIN_ZOOM,
  ancestorsOf,
  bandFromZoom,
  buildLayout,
  fitViewport,
  formatTime,
  nodeTitle,
  screenToWorld,
  truncateByWidth,
  wrapByWidth,
  type Layout,
  type LayoutNode,
} from "./layout";
import type {
  Annotation,
  Lens,
  Material,
  Selection,
  StructureVersion,
  Tracks,
  TreeResponse,
  TreeNode,
  Viewport,
  ViewerState,
  Waveform,
} from "./types";
import "./workbench.css";

const VIEWER_KEY = "langlab.workbench.viewer";
const LENS_LABEL: Record<Lens, string> = {
  preview: "Preview",
  learn: "Learn",
  review: "Review",
  recite: "Recite",
  create: "Create",
};

function randomUuid(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (char) => {
    const value = (Math.random() * 16) | 0;
    const digit = char === "x" ? value : (value & 0x3) | 0x8;
    return digit.toString(16);
  });
}

function ensureViewer(): string {
  const fromQuery = new URLSearchParams(window.location.search).get("viewer");
  const stored = window.localStorage.getItem(VIEWER_KEY);
  const candidate = fromQuery || stored || "";
  if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(candidate)) {
    window.localStorage.setItem(VIEWER_KEY, candidate);
    return candidate;
  }
  const generated = randomUuid();
  window.localStorage.setItem(VIEWER_KEY, generated);
  return generated;
}

async function request<T>(viewer: string, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/workbench${path}`, {
    ...init,
    headers: { "X-Viewer-Id": viewer, ...(init?.headers ?? {}) },
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload.detail) detail = payload.detail;
    } catch {
      // keep status text
    }
    throw new Error(detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

function zoomForRank(rank: number): number {
  if (rank <= 2) return 0.52;
  if (rank === 3) return 0.8;
  if (rank === 4) return 1.6;
  if (rank === 5) return 3.2;
  return 6;
}

function byTreeOrder(a: TreeNode, b: TreeNode): number {
  return a.ordinal - b.ordinal || (a.startMs ?? 0) - (b.startMs ?? 0);
}

function shortId(value: string | null | undefined): string {
  if (!value) return "–";
  return value.length > 10 ? `${value.slice(0, 8)}…` : value;
}

function opsSummary(overlay: TreeResponse["overlays"][number]): string {
  const ops = overlay.proposedChange?.ops ?? [];
  return ops
    .map((op) => (op.op === "split" ? `切分 · 边界 ${formatTime(op.boundaryMs)}` : `合并 · ${(op.memberUids ?? []).length} 个对象`))
    .join(" / ");
}

export function WorkbenchPage() {
  const viewer = useMemo(ensureViewer, []);
  const [, setMaterials] = useState<Material[]>([]);
  const [material, setMaterial] = useState<Material | null>(null);
  const [treeData, setTreeData] = useState<TreeResponse | null>(null);
  const [versions, setVersions] = useState<StructureVersion[]>([]);
  const [viewVersionId, setViewVersionId] = useState<string | null>(null);
  const [activeLens, setActiveLens] = useState<Lens>("preview");
  const [viewport, setViewport] = useState<Viewport>({ cx: 500, cy: 400, zoom: 0.52 });
  const [viewports, setViewports] = useState<Record<string, Viewport>>({});
  const [selection, setSelection] = useState<Selection | null>(null);
  const [playhead, setPlayhead] = useState(0);
  const [tracks, setTracks] = useState<Tracks>({ video: true, audio: true, text: true });
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [canvasSize, setCanvasSize] = useState({ w: 0, h: 0 });
  const [hydrated, setHydrated] = useState(false);
  const [saveState, setSaveState] = useState<"saved" | "saving" | "dirty" | "error">("saved");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");
  const [playing, setPlaying] = useState(false);
  const [noteDraft, setNoteDraft] = useState("");
  const [boundaryMs, setBoundaryMs] = useState<number | null>(null);
  const [waveform, setWaveform] = useState<number[]>([]);
  const [focusMode, setFocusMode] = useState(false);
  const [followPlayhead, setFollowPlayhead] = useState(true);
  const [lastExport, setLastExport] = useState<Record<string, unknown> | null>(null);
  const [simulateArmed, setSimulateArmed] = useState(false);

  const canvasRef = useRef<HTMLDivElement>(null);
  const audioRef = useRef<HTMLAudioElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const dragRef = useRef<{ x: number; y: number; cx: number; cy: number; zoom: number; moved: boolean; pointerId: number } | null>(null);
  const pendingFitRef = useRef(true);
  const pendingSeekRef = useRef<number | null>(null);
  const hydratedRef = useRef(false);
  const dirtyRef = useRef(false);
  const textRowRefs = useRef<Map<string, HTMLButtonElement>>(new Map());

  const materialRef = useRef<Material | null>(null);
  const treeRef = useRef<TreeResponse | null>(null);
  const versionRef = useRef<StructureVersion | null>(null);
  const lensRef = useRef<Lens>("preview");
  const viewportRef = useRef<Viewport>(viewport);
  const viewportsRef = useRef<Record<string, Viewport>>({});
  const selectionRef = useRef<Selection | null>(null);
  const playheadRef = useRef(0);
  const tracksRef = useRef<Tracks>(tracks);
  const collapsedRef = useRef<Set<string>>(new Set());
  const canvasSizeRef = useRef(canvasSize);
  const saveRef = useRef<() => void>(() => undefined);

  materialRef.current = material;
  treeRef.current = treeData;
  versionRef.current = treeData?.version ?? null;
  lensRef.current = activeLens;
  viewportRef.current = viewport;
  viewportsRef.current = viewports;
  selectionRef.current = selection;
  playheadRef.current = playhead;
  tracksRef.current = tracks;
  collapsedRef.current = collapsed;
  canvasSizeRef.current = canvasSize;

  const notify = useCallback((message: string) => {
    setToast(message);
    window.setTimeout(() => setToast((current) => (current === message ? "" : current)), 2600);
  }, []);

  const logEvent = useCallback(
    (eventType: string, payload: Record<string, unknown> = {}) => {
      const currentMaterial = materialRef.current;
      if (!currentMaterial) return;
      void fetch("/api/workbench/events", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Viewer-Id": viewer },
        body: JSON.stringify({
          materialId: currentMaterial.id,
          viewerId: viewer,
          versionId: versionRef.current?.id ?? null,
          lens: lensRef.current,
          eventType,
          payload,
        }),
      }).catch(() => undefined);
    },
    [viewer],
  );

  const refreshTree = useCallback(
    async (versionId?: string | null): Promise<TreeResponse | null> => {
      const mid = materialRef.current?.id;
      if (!mid) return null;
      const query = new URLSearchParams({ viewerId: viewer });
      if (versionId) query.set("versionId", versionId);
      const data = await request<TreeResponse>(viewer, `/materials/${mid}/tree?${query.toString()}`);
      setTreeData(data);
      setMaterial(data.material);
      setViewVersionId(data.isHistorical ? data.version.id : null);
      return data;
    },
    [viewer],
  );

  const loadVersions = useCallback(
    async (materialId: string) => {
      const data = await request<StructureVersion[]>(
        viewer,
        `/versions?materialId=${materialId}&viewerId=${viewer}`,
      );
      setVersions(data);
    },
    [viewer],
  );

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const list = await request<Material[]>(viewer, "/materials");
        if (cancelled) return;
        setMaterials(list);
        if (!list.length) throw new Error("没有可用的演示素材");
        const requested = new URLSearchParams(window.location.search).get("material");
        const chosen = list.find((item) => item.id === requested) ?? list[0];
        const [state, tree, versionList] = await Promise.all([
          request<ViewerState>(viewer, `/state?materialId=${chosen.id}&viewerId=${viewer}`),
          request<TreeResponse>(viewer, `/materials/${chosen.id}/tree?viewerId=${viewer}`),
          request<StructureVersion[]>(viewer, `/versions?materialId=${chosen.id}&viewerId=${viewer}`),
        ]);
        if (cancelled) return;
        setMaterial(tree.material);
        setTreeData(tree);
        setVersions(versionList);
        setActiveLens(state.activeLens ?? "preview");
        setViewports(state.viewportByLens ?? {});
        setSelection(state.selection ?? null);
        setPlayhead(state.playheadMs ?? 0);
        pendingSeekRef.current = state.playheadMs ?? 0;
        setTracks({
          video: state.tracks?.video ?? true,
          audio: state.tracks?.audio ?? true,
          text: state.tracks?.text ?? true,
        });
        setCollapsed(new Set(state.collapsedUids ?? []));
        const preferred = state.viewportByLens?.[state.activeLens ?? "preview"];
        pendingFitRef.current = !preferred;
        if (preferred) setViewport(preferred);
        hydratedRef.current = true;
        setHydrated(true);
        logEvent("workbench_open", { versionId: tree.version.id });
      } catch (cause) {
        if (!cancelled) setError(cause instanceof Error ? cause.message : "工作台加载失败");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [viewer, logEvent]);

  useEffect(() => {
    if (!treeData || !hydrated) return;
    const element = canvasRef.current;
    if (!element) return;
    const resize = () => setCanvasSize({ w: element.clientWidth, h: element.clientHeight });
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    return () => observer.disconnect();
  }, [treeData, hydrated]);

  useEffect(() => {
    if (!treeData || !hydrated || canvasSize.w < 80 || canvasSize.h < 80) return;
    if (!pendingFitRef.current) return;
    const initial = buildLayout(treeData.nodes, collapsedRef.current, 0.52);
    const fitted = fitViewport(initial.bounds, canvasSize.w, canvasSize.h, 52, 0.52);
    if (canvasSize.w < 700) {
      const zoom = Math.max(fitted.zoom, 0.42);
      setViewport({
        zoom,
        cx: initial.bounds.minX + (canvasSize.w / 2 - 22) / zoom,
        cy: initial.bounds.minY + (canvasSize.h / 2 - 22) / zoom,
      });
    } else {
      setViewport(fitted);
    }
    pendingFitRef.current = false;
  }, [treeData, hydrated, canvasSize]);

  useEffect(() => {
    if (!material) return;
    const source = material.media.audio.replace(/[^/]+$/, "waveform.json");
    let cancelled = false;
    fetch(source)
      .then((response) => (response.ok ? (response.json() as Promise<Waveform>) : null))
      .then((data) => {
        if (!cancelled && data?.peaks) setWaveform(data.peaks);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [material]);

  const saveNow = useCallback(async () => {
    const currentMaterial = materialRef.current;
    if (!currentMaterial || !hydratedRef.current) return;
    const lens = lensRef.current;
    const snapshotViewports = { ...viewportsRef.current, [lens]: viewportRef.current };
    dirtyRef.current = false;
    setSaveState("saving");
    try {
      await request<{ saved: boolean }>(viewer, "/state", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          materialId: currentMaterial.id,
          viewerId: viewer,
          activeLens: lens,
          viewportByLens: snapshotViewports,
          selection: selectionRef.current,
          playheadMs: Math.max(0, Math.round(playheadRef.current)),
          tracks: tracksRef.current,
          collapsedUids: Array.from(collapsedRef.current),
        }),
      });
      setSaveState("saved");
    } catch {
      dirtyRef.current = true;
      setSaveState("error");
    }
  }, [viewer]);
  saveRef.current = saveNow;

  useEffect(() => {
    if (!hydrated || !material) return;
    dirtyRef.current = true;
    setSaveState("dirty");
  }, [viewport, selection, playhead, tracks, collapsed, activeLens, hydrated, material]);

  useEffect(() => {
    if (!hydrated || !material) return;
    const interval = window.setInterval(() => {
      if (dirtyRef.current) void saveNow();
    }, 2400);
    const onVisibility = () => {
      if (document.visibilityState === "hidden" && dirtyRef.current) void saveNow();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [hydrated, material, saveNow]);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    const onTime = () => {
      setPlayhead(audio.currentTime * 1000);
    };
    const onPlay = () => setPlaying(true);
    const onPause = () => {
      setPlaying(false);
      if (dirtyRef.current) void saveRef.current();
    };
    const onEnded = () => {
      setPlaying(false);
      videoRef.current?.pause();
    };
    const onLoaded = () => {
      if (pendingSeekRef.current !== null) {
        audio.currentTime = Math.max(0, pendingSeekRef.current / 1000);
        pendingSeekRef.current = null;
      }
    };
    audio.addEventListener("timeupdate", onTime);
    audio.addEventListener("play", onPlay);
    audio.addEventListener("pause", onPause);
    audio.addEventListener("ended", onEnded);
    audio.addEventListener("loadedmetadata", onLoaded);
    return () => {
      audio.removeEventListener("timeupdate", onTime);
      audio.removeEventListener("play", onPlay);
      audio.removeEventListener("pause", onPause);
      audio.removeEventListener("ended", onEnded);
      audio.removeEventListener("loadedmetadata", onLoaded);
    };
  }, [material]);

  const applyViewport = useCallback((next: Viewport) => {
    setViewport(next);
    setViewports((current) => ({ ...current, [lensRef.current]: next }));
  }, []);

  const pausePlayback = useCallback(() => {
    audioRef.current?.pause();
    videoRef.current?.pause();
    setPlaying(false);
  }, []);

  const seekTo = useCallback(
    (ms: number, pause = true) => {
      const audio = audioRef.current;
      const durationMs = materialRef.current?.durationMs ?? ms;
      const target = Math.min(Math.max(0, ms), durationMs);
      if (audio) {
        try {
          audio.currentTime = target / 1000;
        } catch {
          // metadata not ready yet; the pending seek is applied on load
        }
      }
      const video = videoRef.current;
      if (video) {
        try {
          video.currentTime = target / 1000;
        } catch {
          // ignore
        }
      }
      setPlayhead(target);
      if (pause) pausePlayback();
    },
    [pausePlayback],
  );

  const centerOnNode = useCallback(
    (uid: string, options?: { zoom?: number; collapsed?: Set<string> }) => {
      const data = treeRef.current;
      if (!data) return;
      const node = data.nodes.find((item) => item.uid === uid);
      if (!node) return;
      const effective = new Set(options?.collapsed ?? collapsedRef.current);
      let current: TreeNode | undefined = node;
      while (current?.parentUid) {
        effective.delete(current.parentUid);
        current = data.nodes.find((item) => item.uid === current?.parentUid);
      }
      if (!options?.collapsed) setCollapsed(effective);
      const zoom = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, options?.zoom ?? Math.max(viewportRef.current.zoom, zoomForRank(LEVEL_RANK[node.level]))));
      const target = buildLayout(data.nodes, effective, zoom).byUid.get(uid);
      if (!target) return;
      applyViewport({ cx: target.x + target.w / 2, cy: target.y, zoom });
    },
    [applyViewport],
  );

  const selectNode = useCallback(
    (uid: string, options?: { seek?: boolean; center?: boolean; from?: string }) => {
      const node = treeRef.current?.nodes.find((item) => item.uid === uid);
      if (!node) return;
      setSelection({ uid, level: node.level });
      if (options?.seek !== false && node.startMs !== null) seekTo(node.startMs, true);
      if (options?.center) centerOnNode(uid);
      logEvent("selection_change", { uid, level: node.level, from: options?.from ?? "canvas" });
    },
    [centerOnNode, logEvent, seekTo],
  );

  const handleNodeSelect = useCallback(
    (uid: string, alt: boolean) => {
      const node = treeRef.current?.nodes.find((item) => item.uid === uid);
      if (alt && node?.parentUid) {
        selectNode(node.parentUid, { seek: true, center: false, from: "canvas-parent" });
      } else {
        selectNode(uid, { seek: true, center: false, from: "canvas" });
      }
    },
    [selectNode],
  );

  const toggleCollapse = useCallback(
    (uid: string, nextCollapsed: boolean) => {
      const data = treeRef.current;
      if (!data) return;
      const next = new Set(collapsedRef.current);
      if (nextCollapsed) next.add(uid);
      else next.delete(uid);
      setCollapsed(next);
      if (!nextCollapsed) {
        const child = data.nodes.filter((item) => item.parentUid === uid).sort(byTreeOrder)[0];
        if (child) {
          const needed = zoomForRank(LEVEL_RANK[child.level]);
          if (LEVEL_RANK[child.level] > buildLayout(data.nodes, next, viewportRef.current.zoom).depth) {
            centerOnNode(uid, { collapsed: next, zoom: Math.max(viewportRef.current.zoom, needed) });
          }
        }
      }
      logEvent("object_action", { action: nextCollapsed ? "collapse" : "expand", uid });
    },
    [centerOnNode, logEvent],
  );

  const zoomIntoNode = useCallback(
    (uid: string) => {
      const data = treeRef.current;
      if (!data) return;
      const node = data.nodes.find((item) => item.uid === uid);
      if (!node) return;
      const rank = LEVEL_RANK[node.level];
      const bands = LOD_BANDS.filter((band) => band.depth > rank);
      const next = bands[0] ?? LOD_BANDS[LOD_BANDS.length - 1];
      centerOnNode(uid, { zoom: next.zoom });
    },
    [centerOnNode],
  );

  const jumpToDefinition = useCallback(() => {
    const node = treeRef.current?.nodes.find(
      (item) => (item.level === "letter_cluster" || item.level === "morpheme") && item.definitionRef,
    );
    if (!node) return;
    selectNode(node.uid, { seek: true, center: false, from: "definition-example" });
    centerOnNode(node.uid, { zoom: 6 });
  }, [centerOnNode, selectNode]);

  const zoomBy = useCallback(
    (factor: number, anchor?: { x: number; y: number }) => {
      const current = viewportRef.current;
      const zoom = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, current.zoom * factor));
      if (Math.abs(zoom - current.zoom) < 0.0001) return;
      const { w, h } = canvasSizeRef.current;
      const x = anchor?.x ?? w / 2;
      const y = anchor?.y ?? h / 2;
      const world = screenToWorld(x, y, current, w, h);
      applyViewport({ cx: world.x - (x - w / 2) / zoom, cy: world.y - (y - h / 2) / zoom, zoom });
    },
    [applyViewport],
  );

  const zoomToBand = useCallback(
    (band: (typeof LOD_BANDS)[number]) => {
      const data = treeRef.current;
      if (!data) return;
      const effective = new Set(collapsedRef.current);
      const selectedUid = selectionRef.current?.uid ?? null;
      let focusUid = selectedUid;
      if (selectedUid) {
        let current = data.nodes.find((item) => item.uid === selectedUid);
        while (current) {
          const children = data.nodes
            .filter((item) => item.parentUid === current?.uid && LEVEL_RANK[item.level] <= band.depth)
            .sort(byTreeOrder);
          const nextNode = children[0];
          if (!nextNode) break;
          current = nextNode;
          if (LEVEL_RANK[current.level] === band.depth) break;
        }
        if (current) focusUid = current.uid;
        let walker: TreeNode | undefined = current;
        while (walker?.parentUid) {
          effective.delete(walker.parentUid);
          walker = data.nodes.find((item) => item.uid === walker?.parentUid);
        }
      }
      setCollapsed(effective);
      const layout = buildLayout(data.nodes, effective, band.zoom);
      const focused = focusUid ? layout.byUid.get(focusUid) : null;
      applyViewport({
        cx: focused ? focused.x + focused.w / 2 : layout.bounds.minX + layout.bounds.width / 2,
        cy: focused ? focused.y : layout.bounds.minY + layout.bounds.height / 2,
        zoom: band.zoom,
      });
      logEvent("viewport_change", { lod: band.id, zoom: band.zoom });
    },
    [applyViewport, logEvent],
  );

  const fitCanvas = useCallback(() => {
    const data = treeRef.current;
    if (!data || !canvasSizeRef.current.w) return;
    const layout = buildLayout(data.nodes, collapsedRef.current, viewportRef.current.zoom);
    applyViewport(fitViewport(layout.bounds, canvasSizeRef.current.w, canvasSizeRef.current.h, 48, 1.4));
  }, [applyViewport]);

  useEffect(() => {
    const element = canvasRef.current;
    if (!element) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const rect = element.getBoundingClientRect();
      zoomBy(Math.exp(-event.deltaY * 0.0014), { x: event.clientX - rect.left, y: event.clientY - rect.top });
    };
    element.addEventListener("wheel", onWheel, { passive: false });
    return () => element.removeEventListener("wheel", onWheel);
  }, [zoomBy, treeData]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      if (event.key === "Escape") {
        setSelection(null);
        setFocusMode(false);
      }
      if (event.key === "+" || event.key === "=") zoomBy(1.25);
      if (event.key === "-" || event.key === "_") zoomBy(0.8);
      if (event.code === "Space") {
        event.preventDefault();
        void togglePlayRef.current();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [zoomBy]);

  const togglePlay = useCallback(async () => {
    const audio = audioRef.current;
    if (!audio) return;
    if (!audio.paused) {
      pausePlayback();
      return;
    }
    try {
      await audio.play();
      const video = videoRef.current;
      if (video && tracksRef.current.video) {
        video.currentTime = audio.currentTime;
        await video.play().catch(() => undefined);
      }
      logEvent("object_action", { action: "play" });
    } catch {
      notify("浏览器阻止了播放，请再点一次");
    }
  }, [logEvent, notify, pausePlayback]);
  const togglePlayRef = useRef(togglePlay);
  togglePlayRef.current = togglePlay;

  const toggleTrack = useCallback(
    (key: keyof Tracks) => {
      setTracks((current) => {
        const next = { ...current, [key]: !current[key] };
        const video = videoRef.current;
        const audio = audioRef.current;
        if (key === "video") {
          if (!next.video) video?.pause();
          else if (video && audio && !audio.paused) {
            video.currentTime = audio.currentTime;
            void video.play().catch(() => undefined);
          }
        }
        return next;
      });
      logEvent("track_visibility_change", { track: key });
    },
    [logEvent],
  );

  const switchLens = useCallback(
    (lens: Lens) => {
      if (lens === lensRef.current) return;
      const currentViewport = viewportRef.current;
      const currentLens = lensRef.current;
      const nextViewports = { ...viewportsRef.current, [currentLens]: currentViewport };
      setViewports(nextViewports);
      const target = nextViewports[lens] ?? currentViewport;
      setActiveLens(lens);
      setViewport(target);
      logEvent("lens_switch", { from: currentLens, to: lens });
    },
    [logEvent],
  );

  const openVersion = useCallback(
    async (versionId: string | null) => {
      setBusy(true);
      try {
        await refreshTree(versionId);
        logEvent("object_action", { action: "view_version", versionId: versionId ?? "current" });
        notify(versionId ? "正在查看历史版本（只读）" : "已回到当前版本");
      } catch (cause) {
        notify(cause instanceof Error ? cause.message : "版本切换失败");
      } finally {
        setBusy(false);
      }
    },
    [logEvent, notify, refreshTree],
  );

  const addNote = useCallback(async () => {
    const node = selectionRef.current ? treeRef.current?.nodes.find((item) => item.uid === selectionRef.current?.uid) : null;
    if (!node || !noteDraft.trim() || !material) return;
    if (node.virtual || treeRef.current?.isHistorical) return;
    setBusy(true);
    try {
      await request(viewer, "/annotations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          materialId: material.id,
          viewerId: viewer,
          kind: "note",
          body: noteDraft.trim(),
          payload: {},
          target: {
            segmentUid: node.uid,
            level: node.level,
            startMs: node.startMs,
            endMs: node.endMs,
            charStart: node.charStart,
            charEnd: node.charEnd,
            surface: node.text ?? node.label,
          },
        }),
      });
      setNoteDraft("");
      await refreshTree(viewVersionId);
      logEvent("annotation_created", { kind: "note", uid: node.uid });
      notify("笔记已保存，锚点绑定当前结构版本");
    } catch (cause) {
      notify(cause instanceof Error ? cause.message : "保存笔记失败");
    } finally {
      setBusy(false);
    }
  }, [logEvent, material, noteDraft, notify, refreshTree, viewer, viewVersionId]);

  const deleteAnnotation = useCallback(
    async (annotation: Annotation) => {
      setBusy(true);
      try {
        await request(viewer, `/annotations/${annotation.id}?viewerId=${viewer}`, { method: "DELETE" });
        await refreshTree(viewVersionId);
        logEvent("annotation_updated", { action: "delete", annotationId: annotation.id });
        notify(annotation.kind === "mask" ? "已取消掩码" : "笔记已删除");
      } catch (cause) {
        notify(cause instanceof Error ? cause.message : "删除失败");
      } finally {
        setBusy(false);
      }
    },
    [logEvent, notify, refreshTree, viewer, viewVersionId],
  );

  const toggleMask = useCallback(async () => {
    const node = selectionRef.current ? treeRef.current?.nodes.find((item) => item.uid === selectionRef.current?.uid) : null;
    if (!node || !material || node.virtual || treeRef.current?.isHistorical) return;
    const existing = treeRef.current?.annotations.find(
      (annotation) => annotation.kind === "mask" && annotation.targets.some((target) => target.segmentUid === node.uid),
    );
    if (existing) {
      await deleteAnnotation(existing);
      return;
    }
    setBusy(true);
    try {
      await request(viewer, "/annotations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          materialId: material.id,
          viewerId: viewer,
          kind: "mask",
          body: null,
          payload: {},
          target: {
            segmentUid: node.uid,
            level: node.level,
            startMs: node.startMs,
            endMs: node.endMs,
            charStart: node.charStart,
            charEnd: node.charEnd,
            surface: node.text ?? node.label,
          },
        }),
      });
      await refreshTree(viewVersionId);
      logEvent("mask_applied", { uid: node.uid, level: node.level });
      notify("已对任意对象加掩码");
    } catch (cause) {
      notify(cause instanceof Error ? cause.message : "掩码失败");
    } finally {
      setBusy(false);
    }
  }, [deleteAnnotation, logEvent, material, notify, refreshTree, viewer, viewVersionId]);

  const applySplit = useCallback(async () => {
    const node = selectionRef.current ? treeRef.current?.nodes.find((item) => item.uid === selectionRef.current?.uid) : null;
    if (!node || !material || boundaryMs === null) return;
    setBusy(true);
    try {
      await request(viewer, "/overlays/split", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ materialId: material.id, viewerId: viewer, parentUid: node.uid, boundaryMs }),
      });
      await refreshTree(viewVersionId);
      setBoundaryMs(null);
      logEvent("split_created", { uid: node.uid, boundaryMs });
      notify("个人切分已应用；canonical 结构未改变");
    } catch (cause) {
      notify(cause instanceof Error ? cause.message : "切分失败");
    } finally {
      setBusy(false);
    }
  }, [boundaryMs, logEvent, material, notify, refreshTree, viewer, viewVersionId]);

  const applyMerge = useCallback(async () => {
    const node = selectionRef.current ? treeRef.current?.nodes.find((item) => item.uid === selectionRef.current?.uid) : null;
    const data = treeRef.current;
    if (!node || !data || !material) return;
    const siblings = data.nodes.filter((item) => item.parentUid === node.parentUid && item.level === node.level).sort(byTreeOrder);
    const index = siblings.findIndex((item) => item.uid === node.uid);
    const next = siblings[index + 1];
    if (!next || next.ordinal - node.ordinal !== 1 || next.virtual) {
      notify("没有可合并的相邻同类对象");
      return;
    }
    setBusy(true);
    try {
      await request(viewer, "/overlays/merge", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ materialId: material.id, viewerId: viewer, memberUids: [node.uid, next.uid] }),
      });
      await refreshTree(viewVersionId);
      logEvent("merge_created", { uids: [node.uid, next.uid] });
      notify("个人合并已应用；canonical 结构未改变");
    } catch (cause) {
      notify(cause instanceof Error ? cause.message : "合并失败");
    } finally {
      setBusy(false);
    }
  }, [logEvent, material, notify, refreshTree, viewer, viewVersionId]);

  const exportOverlays = useCallback(async () => {
    if (!material) return;
    setBusy(true);
    try {
      const data = await request<Record<string, unknown>>(
        viewer,
        `/overlays/export?materialId=${material.id}&viewerId=${viewer}`,
      );
      setLastExport(data);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `langlab-personal-overlay-${material.id.slice(0, 8)}.json`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 2000);
      logEvent("personal_overlay_exported", { overlays: (data.overlays as unknown[] | undefined)?.length ?? 0 });
      notify("已导出个人层 JSON（只含 canonical 引用）");
    } catch (cause) {
      notify(cause instanceof Error ? cause.message : "导出失败");
    } finally {
      setBusy(false);
    }
  }, [logEvent, material, notify, viewer]);

  const deleteOverlay = useCallback(
    async (overlayId: string) => {
      if (!material) return;
      setBusy(true);
      try {
        await request(viewer, `/overlays/${overlayId}?viewerId=${viewer}`, { method: "DELETE" });
        await refreshTree(viewVersionId);
        logEvent("personal_overlay_deleted", { overlayId });
        notify("个人调整已删除，结构恢复 canonical");
      } catch (cause) {
        notify(cause instanceof Error ? cause.message : "删除失败");
      } finally {
        setBusy(false);
      }
    },
    [logEvent, material, notify, refreshTree, viewer, viewVersionId],
  );

  const simulateVersion = useCallback(async () => {
    if (!material) return;
    if (!simulateArmed) {
      setSimulateArmed(true);
      window.setTimeout(() => setSimulateArmed(false), 4000);
      return;
    }
    setSimulateArmed(false);
    setBusy(true);
    try {
      await request(viewer, `/materials/${material.id}/simulate-version`, { method: "POST" });
      const data = await refreshTree(null);
      await loadVersions(material.id);
      if (data) notify(`已模拟发布结构 v${data.version.versionNo}；旧引用保留并标记`);
      logEvent("object_action", { action: "simulate_version" });
    } catch (cause) {
      notify(cause instanceof Error ? cause.message : "模拟升版失败");
    } finally {
      setBusy(false);
    }
  }, [loadVersions, logEvent, material, notify, refreshTree, simulateArmed, viewer]);

  const layout = useMemo(
    () => (treeData ? buildLayout(treeData.nodes, collapsed, viewport.zoom) : null),
    [treeData, collapsed, viewport.zoom],
  );

  const band = bandFromZoom(viewport.zoom);
  const focusSet = useMemo(() => {
    if (!focusMode || !selection || !layout) return null;
    return ancestorsOf(selection.uid, layout.byUid);
  }, [focusMode, selection, layout]);

  const selectedNode = useMemo(
    () => (treeData && selection ? treeData.nodes.find((node) => node.uid === selection.uid) ?? null : null),
    [treeData, selection],
  );

  const ancestors = useMemo(() => {
    if (!treeData || !selectedNode) return [];
    const byUid = new Map(treeData.nodes.map((node) => [node.uid, node]));
    const chain: TreeNode[] = [];
    let current: TreeNode | undefined = selectedNode;
    while (current) {
      chain.push(current);
      current = current.parentUid ? byUid.get(current.parentUid) : undefined;
    }
    return chain.reverse();
  }, [treeData, selectedNode]);

  const nodeAnnotations = useMemo(() => {
    if (!treeData || !selection) return [];
    return treeData.annotations.filter((annotation) => annotation.targets.some((target) => target.segmentUid === selection.uid));
  }, [treeData, selection]);
  const notes = nodeAnnotations.filter((annotation) => annotation.kind === "note" || annotation.kind === "question");
  const maskAnnotation = nodeAnnotations.find((annotation) => annotation.kind === "mask");

  const directChildren = useMemo(() => {
    if (!treeData || !selectedNode) return [];
    return treeData.nodes.filter((node) => node.parentUid === selectedNode.uid).sort(byTreeOrder);
  }, [treeData, selectedNode]);

  const canSplit =
    !!selectedNode &&
    !!treeData &&
    activeLens === "preview" &&
    !treeData.isHistorical &&
    !selectedNode.virtual &&
    ["paragraph", "sentence", "chunk"].includes(selectedNode.level) &&
    directChildren.length >= 2 &&
    directChildren.every((child) => !child.virtual);

  const mergeSibling = useMemo(() => {
    if (!treeData || !selectedNode || selectedNode.virtual) return null;
    const siblings = treeData.nodes
      .filter((node) => node.parentUid === selectedNode.parentUid && node.level === selectedNode.level)
      .sort(byTreeOrder);
    const index = siblings.findIndex((node) => node.uid === selectedNode.uid);
    const next = siblings[index + 1];
    if (!next || next.virtual || next.ordinal - selectedNode.ordinal !== 1) return null;
    return next;
  }, [treeData, selectedNode]);

  const sentenceNodes = useMemo(() => {
    if (!treeData) return [];
    return treeData.nodes
      .filter((node) => node.level === "sentence" && !node.virtual && node.startMs !== null)
      .sort((a, b) => (a.startMs ?? 0) - (b.startMs ?? 0));
  }, [treeData]);

  const currentSentenceUid = useMemo(() => {
    const active = sentenceNodes.find((node) => {
      const start = node.startMs ?? 0;
      const end = node.endMs ?? Number.POSITIVE_INFINITY;
      return playhead >= start && playhead < end;
    });
    return active?.uid ?? null;
  }, [sentenceNodes, playhead]);

  const selectionSentenceUid = useMemo(() => {
    if (!treeData || !selectedNode) return null;
    if (selectedNode.level === "sentence") return selectedNode.uid;
    const byUid = new Map(treeData.nodes.map((node) => [node.uid, node]));
    let current: TreeNode | undefined = selectedNode;
    while (current?.parentUid) {
      current = byUid.get(current.parentUid);
      if (current?.level === "sentence") return current.uid;
    }
    return null;
  }, [treeData, selectedNode]);

  useEffect(() => {
    if (!followPlayhead || !playing || !currentSentenceUid) return;
    textRowRefs.current.get(currentSentenceUid)?.scrollIntoView({ block: "nearest" });
  }, [currentSentenceUid, followPlayhead, playing]);

  useEffect(() => {
    if (!selectionSentenceUid) return;
    textRowRefs.current.get(selectionSentenceUid)?.scrollIntoView({ block: "nearest" });
  }, [selectionSentenceUid]);

  const staleNotes = treeData?.annotations.filter(
    (annotation) => annotation.basedOnOldVersion && (annotation.kind === "note" || annotation.kind === "question"),
  ) ?? [];
  const staleOverlays = treeData?.overlays.filter((overlay) => overlay.basedOnOldVersion) ?? [];
  const staleCount = staleNotes.length + staleOverlays.length;

  const selectFirstStale = useCallback(() => {
    const firstNote = staleNotes[0];
    const uid = firstNote?.targets[0]?.segmentUid ?? (staleOverlays[0]?.proposedChange?.ops?.[0]?.parentUid ?? null);
    if (uid) selectNode(uid, { seek: true, center: true, from: "stale-banner" });
  }, [selectNode, staleNotes, staleOverlays]);

  const onCanvasPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    const target = event.target as Element;
    if (target.closest('button, select, textarea, input, [data-testid="wb-node"], .wb-minimap')) return;
    dragRef.current = {
      x: event.clientX,
      y: event.clientY,
      cx: viewportRef.current.cx,
      cy: viewportRef.current.cy,
      zoom: viewportRef.current.zoom,
      moved: false,
      pointerId: event.pointerId,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const onCanvasPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    if (Math.hypot(dx, dy) > 3) drag.moved = true;
    applyViewport({ cx: drag.cx - dx / drag.zoom, cy: drag.cy - dy / drag.zoom, zoom: drag.zoom });
  };

  const onCanvasPointerUp = () => {
    const drag = dragRef.current;
    dragRef.current = null;
    if (drag && !drag.moved) {
      setSelection(null);
      setFocusMode(false);
    }
  };

  if (error) {
    return (
      <div className="wb-loading">
        <div className="wb-loading-card">
          <h1>工作台加载失败</h1>
          <p>{error}</p>
          <button type="button" onClick={() => window.location.reload()}>
            重试
          </button>
        </div>
      </div>
    );
  }

  if (!treeData || !material || !layout) {
    return (
      <div className="wb-loading">
        <div className="wb-loading-card">
          <h1>LangLab Workbench</h1>
          <p>正在装载结构画布、舞台与查看状态…</p>
          <div className="wb-loading-bar" />
        </div>
      </div>
    );
  }

  return (
    <div className="wb-root">
      <header className="wb-topbar">
        <a className="wb-brand" href="/" title="返回 LangLab">
          <span className="wb-brand-mark" aria-hidden="true">
            <i />
            <i />
            <i />
            <i />
          </span>
          <span>
            <b>LangLab</b>
            <small>Workbench</small>
          </span>
        </a>
        <div className="wb-title-block">
          <strong>{material.title}</strong>
          <span className="wb-title-meta">
            {formatTime(material.durationMs)} · {treeData.nodes.filter((node) => node.level === "chapter").length} 章 ·{" "}
            {treeData.nodes.length} 个对象
          </span>
        </div>
        <div className="wb-demo-badges">
          <span className="wb-badge demo">演示素材</span>
          {treeData.version.demoStructure ? <span className="wb-badge demo">演示结构</span> : null}
        </div>
        <div className="wb-lens-switch" role="group" aria-label="镜头">
          {(["preview", "learn"] as Lens[]).map((lens) => (
            <button
              key={lens}
              type="button"
              data-testid={`wb-lens-${lens}`}
              className={activeLens === lens ? "active" : ""}
              onClick={() => switchLens(lens)}
            >
              {LENS_LABEL[lens]}
            </button>
          ))}
        </div>
        <div className="wb-version-control">
          <label>
            <span>结构</span>
            <select
              data-testid="wb-version-select"
              value={viewVersionId ?? "current"}
              onChange={(event) => void openVersion(event.target.value === "current" ? null : event.target.value)}
            >
              <option value="current">当前 v{treeData.currentVersionNo}</option>
              {versions
                .filter((version) => version.id !== treeData.currentVersionId)
                .map((version) => (
                  <option key={version.id} value={version.id}>
                    v{version.versionNo} · {version.status === "superseded" ? "已取代" : version.status}
                  </option>
                ))}
            </select>
          </label>
          <button
            type="button"
            className={simulateArmed ? "wb-simulate armed" : "wb-simulate"}
            data-testid="wb-simulate-version"
            disabled={busy || treeData.isHistorical}
            onClick={() => void simulateVersion()}
            title="演示用：复制当前结构并发版，验证旧引用标记"
          >
            {simulateArmed ? "确认升版" : "模拟升版"}
          </button>
        </div>
      </header>

      <div className="wb-main">
        <section className="wb-canvas-panel" aria-label="结构画布">
          <div
            className="wb-canvas"
            data-testid="wb-canvas"
            ref={canvasRef}
            onPointerDown={onCanvasPointerDown}
            onPointerMove={onCanvasPointerMove}
            onPointerUp={onCanvasPointerUp}
            onPointerCancel={onCanvasPointerUp}
          >
            <CanvasLayer
              layout={layout}
              viewport={viewport}
              width={canvasSize.w}
              height={canvasSize.h}
              selectionUid={selection?.uid ?? null}
              focusSet={focusSet}
              onSelect={handleNodeSelect}
              onToggle={toggleCollapse}
              onDouble={zoomIntoNode}
            />

            <div className="wb-canvas-top">
              <div className="wb-breadcrumb" data-testid="wb-breadcrumb">
                {ancestors.length ? (
                  ancestors.map((node, index) => (
                    <button
                      key={node.uid}
                      type="button"
                      onClick={() => selectNode(node.uid, { seek: true, center: true, from: "breadcrumb" })}
                      className={index === ancestors.length - 1 ? "current" : ""}
                    >
                      {node.level === "material" ? "素材" : nodeTitle(node)}
                    </button>
                  ))
                ) : (
                  <span className="wb-empty-path">素材 / 结构画布</span>
                )}
              </div>
              <div className="wb-canvas-actions">
                <button type="button" data-testid="wb-zoom-out" onClick={() => zoomBy(0.78)} title="缩小">
                  −
                </button>
                <span className="wb-zoom-readout">{Math.round(viewport.zoom * 100)}%</span>
                <button type="button" data-testid="wb-zoom-in" onClick={() => zoomBy(1.28)} title="放大">
                  +
                </button>
                <button type="button" onClick={fitCanvas} title="适应画布">
                  适应
                </button>
                <button
                  type="button"
                  data-testid="wb-focus"
                  className={focusMode ? "active" : ""}
                  onClick={() => setFocusMode((value) => !value)}
                  title="聚焦选中路径，其余节点降透明度"
                >
                  聚焦
                </button>
                <button type="button" data-testid="wb-jump-definition" onClick={jumpToDefinition} title="跳到 definition_ref 钉住的字母组合示例">
                  字母簇
                </button>
              </div>
            </div>

            <div className="wb-lod-rail" data-testid="wb-lod-rail">
              {LOD_BANDS.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  data-testid={`wb-lod-${item.id}`}
                  className={band.id === item.id ? "active" : ""}
                  onClick={() => zoomToBand(item)}
                >
                  <b>{item.id}</b>
                  <span>{item.label}</span>
                </button>
              ))}
            </div>

            <Minimap
              layout={layout}
              viewport={viewport}
              width={canvasSize.w}
              height={canvasSize.h}
              selectedUid={selection?.uid ?? null}
              onJump={(cx, cy) => applyViewport({ ...viewportRef.current, cx, cy })}
            />

            <div className="wb-canvas-hint">
              <span>滚轮缩放</span>
              <span>拖拽平移</span>
              <span>Alt + 点击上级</span>
              <span>双击下钻</span>
            </div>

            {treeData.isHistorical ? (
              <div className="wb-history-flag" data-testid="wb-history-flag">
                正在查看历史结构 v{treeData.version.versionNo} · 只读
                <button type="button" onClick={() => void openVersion(null)}>
                  回到当前 v{treeData.currentVersionNo}
                </button>
              </div>
            ) : null}
          </div>
        </section>

        <aside className="wb-dock">
          {treeData.isHistorical || staleCount > 0 ? (
            <div className="wb-version-banner" data-testid="wb-stale-banner">
              {treeData.isHistorical ? (
                <>
                  <strong>历史版本 v{treeData.version.versionNo}</strong>
                  <span>当前已发布 v{treeData.currentVersionNo}，此视图只读。</span>
                </>
              ) : (
                <>
                  <strong>旧引用未自动重挂</strong>
                  <span>
                    {staleNotes.length} 条笔记 / {staleOverlays.length} 项个人调整基于 v{treeData.currentVersionNo - 1}；
                    v{treeData.currentVersionNo} 保持 canonical。
                  </span>
                  <button type="button" data-testid="wb-stale-select" onClick={selectFirstStale}>
                    查看旧对象
                  </button>
                </>
              )}
            </div>
          ) : null}

          <section className="wb-stage" data-testid="wb-stage">
            <div className="wb-stage-head">
              <div>
                <strong>舞台</strong>
                <small>视频 + 音频波形 + 文字轨</small>
              </div>
              <div className="wb-track-toggles" role="group" aria-label="轨道显隐">
                <button
                  type="button"
                  data-testid="wb-track-video"
                  className={tracks.video ? "on" : "off"}
                  onClick={() => toggleTrack("video")}
                  title="视频轨"
                >
                  V
                </button>
                <button
                  type="button"
                  data-testid="wb-track-audio"
                  className={tracks.audio ? "on" : "off"}
                  onClick={() => toggleTrack("audio")}
                  title="音频轨"
                >
                  A
                </button>
                <button
                  type="button"
                  data-testid="wb-track-text"
                  className={tracks.text ? "on" : "off"}
                  onClick={() => toggleTrack("text")}
                  title="文字轨"
                >
                  T
                </button>
              </div>
            </div>

            <div className={tracks.video ? "wb-video-wrap" : "wb-video-wrap off"}>
              <video
                ref={videoRef}
                data-testid="wb-video"
                src={material.media.video}
                poster={material.media.poster}
                muted
                playsInline
                preload="metadata"
                onClick={() => void togglePlay()}
              />
              <div className="wb-video-tag">
                <span>{tracks.video ? "视频轨 · 手动开关" : "视频轨已手动关闭"}</span>
                <span>{formatTime(playhead)} / {formatTime(material.durationMs)}</span>
              </div>
              {!tracks.video ? (
                <button type="button" className="wb-video-restore" onClick={() => toggleTrack("video")}>
                  显示视频（不会自动隐藏）
                </button>
              ) : null}
            </div>

            <div className="wb-transport">
              <button type="button" data-testid="wb-play" className="wb-play" onClick={() => void togglePlay()}>
                {playing ? "暂停" : "播放"}
              </button>
              <div className="wb-scrub" aria-hidden="true">
                <span style={{ width: `${Math.min(100, (playhead / material.durationMs) * 100)}%` }} />
              </div>
              <span className="wb-clock">
                {formatTime(playhead)} / {formatTime(material.durationMs)}
              </span>
            </div>

            <div className={tracks.audio ? "wb-wave" : "wb-wave off"} data-testid="wb-waveform">
              {tracks.audio ? (
                <>
                  <canvas ref={(element) => drawWaveform(element, waveform)} aria-label="音频波形" />
                  <div className="wb-wave-playhead" style={{ left: `${Math.min(100, (playhead / material.durationMs) * 100)}%` }} />
                  <button
                    type="button"
                    className="wb-wave-hit"
                    aria-label="在波形上定位"
                    onClick={(event) => {
                      const rect = event.currentTarget.getBoundingClientRect();
                      const ratio = (event.clientX - rect.left) / rect.width;
                      seekTo(ratio * material.durationMs, true);
                      logEvent("playback_seek", { source: "waveform", ratio });
                    }}
                  />
                </>
              ) : (
                <div className="wb-track-placeholder">音频轨已关闭 · 波形暂不显示</div>
              )}
            </div>

            <div className={tracks.text ? "wb-text-track" : "wb-text-track off"} data-testid="wb-text-track">
              <div className="wb-text-head">
                <span>文字轨 · {sentenceNodes.length} 句</span>
                <button
                  type="button"
                  className={followPlayhead ? "active" : ""}
                  onClick={() => setFollowPlayhead((value) => !value)}
                >
                  跟随播放
                </button>
              </div>
              {selectedNode ? (
                <div className="wb-text-selection" data-testid="wb-text-selection">
                  <span>{LEVEL_LABEL[selectedNode.level]}选中</span>
                  <b>{truncateByWidth(nodeTitle(selectedNode), 260, 9)}</b>
                </div>
              ) : null}
              {tracks.text ? (
                <div className="wb-text-rows">
                  {sentenceNodes.map((node, index) => {
                    const selected = selection?.uid === node.uid || selectionSentenceUid === node.uid;
                    const current = currentSentenceUid === node.uid;
                    return (
                      <button
                        key={node.uid}
                        type="button"
                        ref={(element) => {
                          if (element) textRowRefs.current.set(node.uid, element);
                          else textRowRefs.current.delete(node.uid);
                        }}
                        data-testid="wb-text-row"
                        data-uid={node.uid}
                        className={`wb-text-row${selected ? " selected" : ""}${current ? " current" : ""}`}
                        onClick={() => selectNode(node.uid, { seek: true, center: true, from: "text-track" })}
                      >
                        <span className="wb-text-time">{formatTime(node.startMs)}</span>
                        <span className="wb-text-copy">{node.text}</span>
                        <span className="wb-text-index">{String(index + 1).padStart(2, "0")}</span>
                      </button>
                    );
                  })}
                </div>
              ) : (
                <div className="wb-track-placeholder">文字轨已关闭</div>
              )}
            </div>
          </section>

          <section className="wb-inspector" data-testid="wb-inspector">
            <div className="wb-inspector-head">
              <strong>检查器</strong>
              <span>{activeLens === "preview" ? "选中什么显示什么" : `${LENS_LABEL[activeLens]} 镜头（切片未开放）`}</span>
            </div>

            {!selectedNode ? (
              <div className="wb-empty-inspector">
                <p>点在画布任一对象上开始。</p>
                <p className="dim">
                  摘要、章、段、句、语块、词、字母组合都可选中、定位、记笔记、加掩码。无选择时不显示卡片墙。
                </p>
                <div className="wb-stat-row">
                  <span>{treeData.nodes.length} 个对象</span>
                  <span>{layout.visibleCount} 个当前可见</span>
                  <span>L{band.id.slice(1)} · {band.label}</span>
                </div>
              </div>
            ) : (
              <div className="wb-object">
                <div className="wb-object-head">
                  <span className={`wb-level-chip level-${selectedNode.level}`}>{LEVEL_LABEL[selectedNode.level]}</span>
                  <div>
                    <strong>{nodeTitle(selectedNode)}</strong>
                    <small>
                      {formatTime(selectedNode.startMs)} – {formatTime(selectedNode.endMs)} · {shortId(selectedNode.uid)}
                      {selectedNode.virtual ? " · 个人虚拟节点" : ""}
                    </small>
                  </div>
                </div>

                {selectedNode.virtual ? (
                  <p className="wb-note-hint">
                    这是个人切分/合并产生的虚拟节点，只引用 canonical 子对象，不复制文本；不能加笔记，删除个人调整后即消失。
                  </p>
                ) : null}

                <div className="wb-object-actions">
                  <button type="button" onClick={() => seekTo(selectedNode.startMs ?? 0, true)}>
                    定位
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      seekTo(selectedNode.startMs ?? 0, false);
                      void togglePlay();
                    }}
                  >
                    从此播放
                  </button>
                  <button
                    type="button"
                    data-testid="wb-mask-toggle"
                    className={maskAnnotation ? "active" : ""}
                    disabled={busy || treeData.isHistorical || selectedNode.virtual}
                    onClick={() => void toggleMask()}
                  >
                    {maskAnnotation ? "取消掩码" : "加掩码"}
                  </button>
                  <button type="button" disabled title="提问入口在切片中禁用">
                    提问（未开放）
                  </button>
                </div>

                {selectedNode.definition ? (
                  <div className="wb-definition" data-testid="wb-definition">
                    <div className="wb-definition-head">
                      <strong>{selectedNode.definition.key}</strong>
                      <span>
                        钉住 KnowledgeEntryVersion v{selectedNode.definition.versionNo}
                      </span>
                    </div>
                    <p>{selectedNode.definition.definition}</p>
                    <small>
                      {selectedNode.definition.gloss ? `${selectedNode.definition.gloss} · ` : ""}
                      {selectedNode.definition.type ?? "entry"} · {shortId(selectedNode.definition.versionId)} ·
                      知识库升级不静默改变本定义
                    </small>
                  </div>
                ) : null}

                <div className="wb-section">
                  <div className="wb-section-title">
                    <span>笔记</span>
                    <span className="wb-count">{notes.length}</span>
                  </div>
                  {treeData.isHistorical ? (
                    <p className="wb-note-hint">历史版本只读；切回当前版本后可继续记笔记。</p>
                  ) : selectedNode.virtual ? (
                    <p className="wb-note-hint">虚拟节点不可加笔记。</p>
                  ) : (
                    <div className="wb-note-compose">
                      <textarea
                        data-testid="wb-note-input"
                        value={noteDraft}
                        maxLength={4000}
                        placeholder={`给${LEVEL_LABEL[selectedNode.level]}写笔记…`}
                        onChange={(event) => setNoteDraft(event.target.value)}
                      />
                      <button
                        type="button"
                        data-testid="wb-note-save"
                        disabled={busy || !noteDraft.trim()}
                        onClick={() => void addNote()}
                      >
                        保存笔记
                      </button>
                    </div>
                  )}
                  <div className="wb-notes">
                    {notes.map((annotation) => (
                      <article key={annotation.id} className="wb-note" data-testid="wb-note">
                        <div className="wb-note-meta">
                          <span>{annotation.kind === "question" ? "问题" : "笔记"}</span>
                          <span>{new Date(annotation.createdAt).toLocaleString()}</span>
                          {annotation.basedOnOldVersion ? (
                            <span className="wb-stale-badge" data-testid="wb-note-stale">
                              基于旧版本
                            </span>
                          ) : null}
                        </div>
                        <p>{annotation.body}</p>
                        <div className="wb-note-foot">
                          <span>
                            锚点 v
                            {versions.find((version) => version.id === annotation.targets[0]?.contentVersionId)?.versionNo ??
                              shortId(annotation.targets[0]?.contentVersionId)}
                          </span>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void deleteAnnotation(annotation)}
                          >
                            删除
                          </button>
                        </div>
                      </article>
                    ))}
                    {!notes.length ? <p className="wb-muted">本对象还没有笔记。</p> : null}
                  </div>
                </div>

                {activeLens === "preview" && !treeData.isHistorical && !selectedNode.virtual ? (
                  <div className="wb-section">
                    <div className="wb-section-title">
                      <span>个人结构</span>
                      <span className="wb-count">{treeData.appliedEdits.filter((edit) => edit.parentUid === selectedNode.uid).length}</span>
                    </div>
                    {canSplit ? (
                      <div className="wb-split">
                        <label>
                          <span>切分边界</span>
                          <select
                            data-testid="wb-split-boundary"
                            value={boundaryMs ?? ""}
                            onChange={(event) => setBoundaryMs(event.target.value ? Number(event.target.value) : null)}
                          >
                            <option value="">选择边界…</option>
                            {directChildren.slice(0, -1).map((child, index) => (
                              <option key={child.uid} value={child.endMs ?? 0}>
                                {index + 1}/{directChildren.length} 后 · {formatTime(child.endMs)}
                              </option>
                            ))}
                          </select>
                        </label>
                        <button
                          type="button"
                          data-testid="wb-split-apply"
                          disabled={busy || boundaryMs === null}
                          onClick={() => void applySplit()}
                        >
                          应用个人切分
                        </button>
                      </div>
                    ) : (
                      <p className="wb-muted">
                        {["paragraph", "sentence", "chunk"].includes(selectedNode.level)
                          ? "该对象当前没有可切分的两个 canonical 子对象。"
                          : "切分仅开放给段/句/语块。"}
                      </p>
                    )}
                    <button
                      type="button"
                      className="wb-merge"
                      data-testid="wb-merge-apply"
                      disabled={busy || !mergeSibling}
                      onClick={() => void applyMerge()}
                    >
                      {mergeSibling ? `与下一同类合并（${truncateByWidth(nodeTitle(mergeSibling), 90, 12)}）` : "无可合并的相邻同类"}
                    </button>
                  </div>
                ) : null}

                <p className="wb-anchor-meta">
                  锚点：{selectedNode.stableKey} · {selectedNode.level} · v{treeData.version.versionNo}
                  {selectedNode.masked ? " · 已掩码" : ""}
                </p>
              </div>
            )}

            <div className="wb-section wb-overlays" data-testid="wb-overlays">
              <div className="wb-section-title">
                <span>个人层</span>
                <span className="wb-count">{treeData.overlays.length}</span>
                <button type="button" data-testid="wb-overlay-export" disabled={busy} onClick={() => void exportOverlays()}>
                  导出 JSON
                </button>
              </div>
              <p className="wb-muted">
                四字段：base_version_id / origin / status / proposed_change（仅引用 canonical UID）。
              </p>
              {treeData.overlays.map((overlay) => (
                <article key={overlay.id} className="wb-overlay" data-testid="wb-overlay">
                  <div className="wb-overlay-top">
                    <b>{overlay.proposedChange?.ops?.[0]?.op === "merge" ? "合并" : "切分"}</b>
                    <span>{overlay.origin}</span>
                    <span>{overlay.status}</span>
                    {overlay.basedOnOldVersion ? (
                      <span className="wb-stale-badge" data-testid="wb-overlay-stale">
                        基于旧版本
                      </span>
                    ) : (
                      <span className="wb-active-badge">已应用</span>
                    )}
                  </div>
                  <div className="wb-overlay-ops">{opsSummary(overlay)}</div>
                  <div className="wb-overlay-meta">
                    base {shortId(overlay.baseVersionId)} · {new Date(overlay.createdAt).toLocaleString()}
                  </div>
                  <div className="wb-overlay-actions">
                    <button
                      type="button"
                      data-testid="wb-overlay-delete"
                      disabled={busy}
                      onClick={() => void deleteOverlay(overlay.id)}
                    >
                      删除
                    </button>
                  </div>
                </article>
              ))}
              {!treeData.overlays.length ? <p className="wb-muted">暂无个人调整。</p> : null}
              {lastExport ? (
                <pre className="wb-export-json" data-testid="wb-export-json">
                  {JSON.stringify(lastExport, null, 2)}
                </pre>
              ) : null}
            </div>
          </section>
        </aside>
      </div>

      <footer className="wb-status" data-testid="wb-status">
        <span className="wb-status-brand">LangLab Workbench</span>
        <span>镜头 {LENS_LABEL[activeLens]}</span>
        <span>
          {band.id} · {band.label}
        </span>
        <span>可见 {layout.visibleCount}/{layout.totalCount}</span>
        <span data-testid="wb-selection-status">
          选择 {selectedNode ? `${LEVEL_LABEL[selectedNode.level]} · ${truncateByWidth(nodeTitle(selectedNode), 140, 11)}` : "无"}
        </span>
        <span>
          结构 v{treeData.version.versionNo}
          {treeData.isHistorical ? `（历史，当前 v${treeData.currentVersionNo}）` : ""}
        </span>
        {staleCount > 0 ? <span className="wb-status-stale">旧版标记 {staleCount}</span> : null}
        <span className={`wb-save ${saveState}`} data-testid="wb-save-status">
          {saveState === "saved" ? "已保存" : saveState === "saving" ? "保存中…" : saveState === "dirty" ? "未保存" : "保存失败"}
        </span>
      </footer>

      <audio
        ref={audioRef}
        src={material.media.audio}
        preload="metadata"
        onLoadedMetadata={(event) => {
          if (pendingSeekRef.current !== null) {
            event.currentTarget.currentTime = Math.max(0, pendingSeekRef.current / 1000);
            pendingSeekRef.current = null;
          }
        }}
      />

      {toast ? <div className="wb-toast">{toast}</div> : null}
    </div>
  );
}

interface CanvasLayerProps {
  layout: Layout;
  viewport: Viewport;
  width: number;
  height: number;
  selectionUid: string | null;
  focusSet: Set<string> | null;
  onSelect: (uid: string, alt: boolean) => void;
  onToggle: (uid: string, collapsed: boolean) => void;
  onDouble: (uid: string) => void;
}

const CanvasLayer = memo(function CanvasLayer({
  layout,
  viewport,
  width,
  height,
  selectionUid,
  focusSet,
  onSelect,
  onToggle,
  onDouble,
}: CanvasLayerProps) {
  const tx = width / 2 - viewport.cx * viewport.zoom;
  const ty = height / 2 - viewport.cy * viewport.zoom;
  return (
    <svg className="wb-canvas-svg" width={width} height={height} role="img" aria-label="结构树画布">
      <defs>
        <pattern id="wb-mask-pattern" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="8" height="8" fill="rgba(226,131,114,0.12)" />
          <line x1="0" y1="0" x2="0" y2="8" stroke="rgba(226,131,114,0.5)" strokeWidth="2" />
        </pattern>
        <pattern id="wb-grid" width="28" height="28" patternUnits="userSpaceOnUse">
          <circle cx="1" cy="1" r="1" fill="rgba(255,255,255,0.09)" />
        </pattern>
      </defs>
      <g transform={`translate(${tx} ${ty}) scale(${viewport.zoom})`}>
        {layout.edges.map((edge) => {
          const dim = focusSet ? !focusSet.has(edge.to.node.uid) && !focusSet.has(edge.from.node.uid) : false;
          const startX = edge.from.x + edge.from.w;
          const endX = edge.to.x;
          const midX = startX + (endX - startX) * 0.55;
          const path = `M ${startX} ${edge.from.y} C ${midX} ${edge.from.y}, ${midX} ${edge.to.y}, ${endX} ${edge.to.y}`;
          return (
            <path
              key={`${edge.from.node.uid}-${edge.to.node.uid}`}
              d={path}
              fill="none"
              stroke={BRANCH_COLORS[edge.branch]}
              strokeOpacity={dim ? 0.07 : 0.48}
              strokeWidth={1.3}
              vectorEffect="non-scaling-stroke"
            />
          );
        })}
        {layout.nodes.map((item) => (
          <CanvasNode
            key={item.node.uid}
            item={item}
            selected={selectionUid === item.node.uid}
            dimmed={focusSet ? !focusSet.has(item.node.uid) : false}
            onSelect={onSelect}
            onToggle={onToggle}
            onDouble={onDouble}
          />
        ))}
      </g>
    </svg>
  );
});

interface CanvasNodeProps {
  item: LayoutNode;
  selected: boolean;
  dimmed: boolean;
  onSelect: (uid: string, alt: boolean) => void;
  onToggle: (uid: string, collapsed: boolean) => void;
  onDouble: (uid: string) => void;
}

const CanvasNode = memo(function CanvasNode({ item, selected, dimmed, onSelect, onToggle, onDouble }: CanvasNodeProps) {
  const { node, x, y, w, h } = item;
  const color = BRANCH_COLORS[item.branch];
  const title = nodeTitle(node);
  const isSmall = node.level === "word" || node.level === "morpheme" || node.level === "letter_cluster";
  const fill =
    node.level === "material"
      ? "rgba(226,177,94,0.10)"
      : node.level === "summary"
        ? "rgba(127,201,183,0.08)"
        : node.level === "chapter"
          ? "rgba(255,255,255,0.045)"
          : node.level === "paragraph"
            ? "rgba(255,255,255,0.035)"
            : "rgba(10,12,16,0.72)";
  const radius = node.level === "letter_cluster" || node.level === "morpheme" || node.level === "word" ? h / 2 : 10;
  const masked = node.masked;
  const summaryLines = node.level === "summary" ? wrapByWidth(node.text, w - 34, 16, 3) : [];
  const fontSize =
    node.level === "material" ? 25 : node.level === "summary" ? 16 : node.level === "chapter" ? 19 : node.level === "paragraph" ? 16 : isSmall ? 12 : 13.5;

  return (
    <g
      transform={`translate(${x} ${y})`}
      data-testid="wb-node"
      data-uid={node.uid}
      data-level={node.level}
      data-title={title}
      data-masked={node.masked ? "true" : "false"}
      data-note-count={node.noteCount}
      className={`wb-node level-${node.level}${selected ? " selected" : ""}${node.virtual ? " virtual" : ""}`}
      opacity={dimmed ? 0.16 : 1}
      onClick={(event) => {
        event.stopPropagation();
        onSelect(node.uid, event.altKey);
      }}
      onDoubleClick={(event) => {
        event.stopPropagation();
        onDouble(node.uid);
      }}
    >
      <rect
        x={0}
        y={-h / 2}
        width={w}
        height={h}
        rx={radius}
        fill={fill}
        stroke={selected ? "#e2b15e" : color}
        strokeOpacity={selected ? 1 : node.level === "material" || node.level === "chapter" ? 0.55 : 0.32}
        strokeWidth={selected ? 2.4 : 1.1}
        vectorEffect="non-scaling-stroke"
        strokeDasharray={node.virtual ? "5 4" : undefined}
      />
      {node.level === "chapter" || node.level === "paragraph" ? (
        <rect x={0} y={-h / 2 + 8} width={3} height={h - 16} rx={2} fill={color} opacity={0.9} />
      ) : null}
      {masked ? <rect x={0} y={-h / 2} width={w} height={h} rx={radius} fill="url(#wb-mask-pattern)" /> : null}

      {node.level === "material" ? (
        <>
          <text x={18} y={-12} fontSize={25} fontWeight={620} fill="#eae6dc">
            {truncateByWidth(title, w - 36, 25)}
          </text>
          <text x={18} y={16} fontSize={12} fill="#aaa89f">
            {node.text ?? ""}
          </text>
          <text x={18} y={33} fontSize={11} fill="#7fc9b7">
            3:44 · 4 章 · 规则种子结构
          </text>
        </>
      ) : null}

      {node.level === "summary" ? (
        <>
          <text x={16} y={-h / 2 + 24} fontSize={11} letterSpacing={2} fill="#7fc9b7">
            素材摘要
          </text>
          {summaryLines.map((line, index) => (
            <text key={index} x={16} y={-h / 2 + 48 + index * 21} fontSize={16} fill="#eae6dc">
              {line}
            </text>
          ))}
        </>
      ) : null}

      {(node.level === "chapter" || node.level === "paragraph") && !masked ? (
        <>
          <text x={18} y={-2} fontSize={fontSize} fontWeight={node.level === "chapter" ? 600 : 500} fill="#eae6dc">
            {truncateByWidth(title, w - 36, fontSize)}
          </text>
          <text x={18} y={16} fontSize={11} fill="#9c9e96">
            {truncateByWidth(node.level === "chapter" ? "展开后看段落与句子" : item.preview, w - 36, 11)}
          </text>
        </>
      ) : null}

      {!isSmall && node.level !== "material" && node.level !== "summary" && node.level !== "chapter" && node.level !== "paragraph" ? (
        <text x={isSmall ? w / 2 : 14} y={masked ? 4 : 4} textAnchor={isSmall ? "middle" : "start"} fontSize={fontSize} fill={masked ? "#e28372" : "#eae6dc"}>
          {masked ? "已掩码" : truncateByWidth(node.text ?? title, w - 28, fontSize)}
        </text>
      ) : null}

      {isSmall ? (
        <text x={w / 2} y={masked ? 4 : 4} textAnchor="middle" fontSize={fontSize} fill={masked ? "#e28372" : "#eae6dc"}>
          {masked ? "•••" : truncateByWidth(node.text ?? title, w - 16, fontSize)}
        </text>
      ) : null}

      {node.level === "letter_cluster" && node.definitionRef ? (
        <circle cx={w - 8} cy={-h / 2 + 7} r={3} fill="#e2b15e" />
      ) : null}

      {node.noteCount > 0 ? (
        <g transform={`translate(${w - 9} ${-h / 2 + 9})`} data-testid="wb-note-badge">
          <circle r={8} fill="#e2b15e" stroke="#0a0c10" strokeWidth={1.5} />
          <text textAnchor="middle" y={3.2} fontSize={9} fontWeight={700} fill="#1a1206">
            {node.noteCount}
          </text>
        </g>
      ) : null}

      {node.virtual ? (
        <g transform={`translate(8 ${h / 2 - 3})`}>
          <rect x={0} y={-12} width={38} height={14} rx={7} fill="rgba(127,201,183,0.18)" stroke="#7fc9b7" strokeWidth={0.8} />
          <text x={19} y={-1} textAnchor="middle" fontSize={9} fill="#7fc9b7">
            个人
          </text>
        </g>
      ) : null}

      {item.childCount > 0 ? (
        <g
          transform={`translate(${w + 12} 0)`}
          className="wb-collapse"
          data-testid="wb-collapse-toggle"
          onPointerDown={(event) => event.stopPropagation()}
          onClick={(event) => {
            event.stopPropagation();
            onToggle(node.uid, !item.collapsed);
          }}
        >
          <circle r={9} fill="#12161d" stroke="#38404e" strokeWidth={1} vectorEffect="non-scaling-stroke" />
          <text textAnchor="middle" y={3.2} fontSize={11} fill="#e2b15e">
            {item.collapsed ? "+" : "−"}
          </text>
        </g>
      ) : null}
    </g>
  );
});

interface MinimapProps {
  layout: Layout;
  viewport: Viewport;
  width: number;
  height: number;
  selectedUid: string | null;
  onJump: (cx: number, cy: number) => void;
}

function Minimap({ layout, viewport, width, height, selectedUid, onJump }: MinimapProps) {
  const mapWidth = 168;
  const mapHeight = 104;
  const padding = 7;
  const scale = Math.min(
    (mapWidth - padding * 2) / Math.max(layout.bounds.width, 1),
    (mapHeight - padding * 2) / Math.max(layout.bounds.height, 1),
  );
  const offsetX = padding + (mapWidth - padding * 2 - layout.bounds.width * scale) / 2 - layout.bounds.minX * scale;
  const offsetY = padding + (mapHeight - padding * 2 - layout.bounds.height * scale) / 2 - layout.bounds.minY * scale;
  const viewWorldX = viewport.cx - width / (2 * viewport.zoom);
  const viewWorldY = viewport.cy - height / (2 * viewport.zoom);
  const viewWorldW = width / viewport.zoom;
  const viewWorldH = height / viewport.zoom;

  return (
    <div className="wb-minimap" data-testid="wb-minimap">
      <svg
        width={mapWidth}
        height={mapHeight}
        onClick={(event) => {
          const rect = event.currentTarget.getBoundingClientRect();
          const x = (event.clientX - rect.left - offsetX) / scale;
          const y = (event.clientY - rect.top - offsetY) / scale;
          onJump(x, y);
        }}
      >
        {layout.nodes.map((item) => (
          <rect
            key={item.node.uid}
            x={item.x * scale + offsetX}
            y={(item.y - item.h / 2) * scale + offsetY}
            width={Math.max(1.5, item.w * scale)}
            height={Math.max(1, item.h * scale)}
            fill={BRANCH_COLORS[item.branch]}
            opacity={selectedUid === item.node.uid ? 1 : item.rank <= 2 ? 0.42 : 0.2}
          />
        ))}
        <rect
          x={viewWorldX * scale + offsetX}
          y={viewWorldY * scale + offsetY}
          width={viewWorldW * scale}
          height={viewWorldH * scale}
          fill="rgba(226,177,94,0.08)"
          stroke="#e2b15e"
          strokeWidth={1.2}
        />
      </svg>
      <span>小地图 · 点击跳转</span>
    </div>
  );
}

function drawWaveform(canvas: HTMLCanvasElement | null, peaks: number[]) {
  if (!canvas) return;
  const width = canvas.clientWidth || 360;
  const height = canvas.clientHeight || 46;
  const ratio = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
  }
  const context = canvas.getContext("2d");
  if (!context) return;
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.clearRect(0, 0, width, height);
  if (!peaks.length) return;
  const count = peaks.length;
  const barWidth = Math.max(0.6, width / count - 0.25);
  context.fillStyle = "rgba(127,201,183,0.55)";
  peaks.forEach((peak, index) => {
    const x = (index / count) * width;
    const barHeight = Math.max(1, peak * (height - 6));
    context.fillRect(x, height - barHeight - 3, barWidth, barHeight);
  });
}
