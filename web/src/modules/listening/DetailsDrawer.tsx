import { useEffect, useRef } from "react";
import type { ReactNode } from "react";

interface Props {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
}

export function DetailsDrawer({ open, title, onClose, children }: Props) {
  const panelRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    panelRef.current?.focus({ preventScroll: true });
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  if (!open) return null;

  return (
    <div className="details-layer">
      <button
        type="button"
        className="details-backdrop"
        aria-label="关闭详情"
        onClick={onClose}
      />
      <aside
        className="details-drawer"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        data-testid="details-drawer"
        ref={panelRef}
        tabIndex={-1}
      >
        <header className="details-head">
          <div>
            <p className="eyebrow">SELECTED ITEM · 七层标注</p>
            <h3>{title}</h3>
          </div>
          <button type="button" className="guidance-close" onClick={onClose} aria-label="关闭详情">
            ×
          </button>
        </header>
        <div className="details-body">{children}</div>
      </aside>
    </div>
  );
}
