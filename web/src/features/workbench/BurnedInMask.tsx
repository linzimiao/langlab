import { useCallback, useEffect, useState, type RefObject } from "react";

interface BurnedInMaskProps {
  videoRef: RefObject<HTMLVideoElement | null>;
  mask: { topPct: number; heightPct: number };
  enabled: boolean;
}

interface MaskRect {
  left: number;
  top: number;
  width: number;
  height: number;
  contentWidth: number;
  contentHeight: number;
}

export function BurnedInMask({ videoRef, mask, enabled }: BurnedInMaskProps) {
  const [rect, setRect] = useState<MaskRect | null>(null);

  const update = useCallback(() => {
    const video = videoRef.current;
    const stage = video?.parentElement;
    if (!video || !stage) {
      setRect(null);
      return;
    }
    const box = video.getBoundingClientRect();
    const stageBox = stage.getBoundingClientRect();
    const videoWidth = video.videoWidth;
    const videoHeight = video.videoHeight;
    if (!box.width || !box.height || !videoWidth || !videoHeight) {
      setRect(null);
      return;
    }
    const scale = Math.min(box.width / videoWidth, box.height / videoHeight);
    const contentWidth = videoWidth * scale;
    const contentHeight = videoHeight * scale;
    const originX = box.left - stageBox.left + (box.width - contentWidth) / 2;
    const originY = box.top - stageBox.top + (box.height - contentHeight) / 2;
    const top = originY + (contentHeight * mask.topPct) / 100;
    const height = (contentHeight * mask.heightPct) / 100;
    setRect({
      left: Math.round(originX),
      top: Math.round(top),
      width: Math.round(contentWidth),
      height: Math.max(0, Math.round(height)),
      contentWidth: Math.round(contentWidth),
      contentHeight: Math.round(contentHeight),
    });
  }, [mask.heightPct, mask.topPct, videoRef]);

  useEffect(() => {
    if (!enabled) {
      setRect(null);
      return;
    }
    const video = videoRef.current;
    if (!video) return;
    update();
    video.addEventListener("loadedmetadata", update);
    video.addEventListener("resize", update);
    const stage = video.parentElement;
    const observer =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => update());
    if (observer) {
      observer.observe(video);
      if (stage) observer.observe(stage);
    }
    window.addEventListener("resize", update);
    return () => {
      video.removeEventListener("loadedmetadata", update);
      video.removeEventListener("resize", update);
      observer?.disconnect();
      window.removeEventListener("resize", update);
    };
  }, [enabled, update, videoRef]);

  if (!enabled || !rect) return null;

  return (
    <div
      className="wb-burned-mask"
      data-wb="burned-mask"
      data-top-pct={mask.topPct}
      data-height-pct={mask.heightPct}
      style={{
        left: rect.left,
        top: rect.top,
        width: rect.width,
        height: rect.height,
      }}
      aria-hidden="true"
    />
  );
}
