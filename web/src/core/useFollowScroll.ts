import { useEffect, useRef } from "react";
import type { RefObject } from "react";

/**
 * Keep the active row/token inside its own scroll container.
 *
 * Auto-follow never calls scrollIntoView, so ancestors (the page) stay put.
 * Manual wheel, touch or pointer input pauses following; the caller owns the
 * "跟随播放" switch and can resume it at any time.
 */
export function useFollowScroll(
  containerRef: RefObject<HTMLElement | null>,
  activeId: string | null,
  follow: boolean,
  onManualInteract: () => void,
): void {
  const programmatic = useRef(false);
  const releaseTimer = useRef<number | undefined>(undefined);
  const manualRef = useRef(onManualInteract);

  useEffect(() => {
    manualRef.current = onManualInteract;
  }, [onManualInteract]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const pause = () => manualRef.current();
    const onScroll = () => {
      if (!programmatic.current) pause();
    };
    container.addEventListener("wheel", pause, { passive: true });
    container.addEventListener("touchmove", pause, { passive: true });
    container.addEventListener("pointerdown", pause);
    container.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      container.removeEventListener("wheel", pause);
      container.removeEventListener("touchmove", pause);
      container.removeEventListener("pointerdown", pause);
      container.removeEventListener("scroll", onScroll);
    };
  }, [containerRef]);

  useEffect(() => {
    if (!follow || !activeId) return;
    const container = containerRef.current;
    if (!container) return;
    const selector = `[data-follow-id="${activeId.replace(/"/g, '\\"')}"]`;
    const node = container.querySelector<HTMLElement>(selector);
    if (!node) return;

    const containerRect = container.getBoundingClientRect();
    const nodeRect = node.getBoundingClientRect();
    const target =
      container.scrollTop +
      (nodeRect.top - containerRect.top) -
      Math.max(0, (container.clientHeight - nodeRect.height) / 2);

    programmatic.current = true;
    container.scrollTo({ top: Math.max(0, target), behavior: "smooth" });
    if (releaseTimer.current !== undefined) window.clearTimeout(releaseTimer.current);
    releaseTimer.current = window.setTimeout(() => {
      programmatic.current = false;
    }, 520);
  }, [activeId, containerRef, follow]);

  useEffect(
    () => () => {
      if (releaseTimer.current !== undefined) window.clearTimeout(releaseTimer.current);
    },
    [],
  );
}
