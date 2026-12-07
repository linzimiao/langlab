import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  PRACTICE_STEPS,
  selectHints,
  type ListeningHint,
  type ListeningHintAction,
  type ListeningHintSignal,
  type ListeningHintSnapshot,
} from "./hints";
import { useHintStates } from "./useHintStates";

interface Props {
  contentItemId: string | null;
  snapshot: ListeningHintSnapshot;
  blocked?: boolean;
  onAction: (action: ListeningHintAction) => void;
}

const SIGNAL_LABEL: Record<ListeningHintSignal, string> = {
  first_visit: "首次",
  replay: "回听",
  low_score: "小测",
  stalled: "停滞",
  error: "错误",
};

function HintCard({
  hint,
  onAct,
  onDismiss,
}: {
  hint: ListeningHint;
  onAct: (hint: ListeningHint) => void;
  onDismiss: (hint: ListeningHint) => void;
}) {
  return (
    <article
      className="hint-card"
      data-testid="hint-card"
      data-hint-key={hint.key}
      data-signal={hint.signal}
    >
      <div className="hint-card-head">
        <span className="hint-signal">{SIGNAL_LABEL[hint.signal]}</span>
        <button
          type="button"
          className="hint-dismiss"
          aria-label="不再提示这一条"
          title="不再提示这一条"
          onClick={() => onDismiss(hint)}
        >
          ×
        </button>
      </div>
      <h4>{hint.title}</h4>
      <p>{hint.body}</p>
      <div className="hint-card-actions">
        <button
          type="button"
          className="hint-action"
          data-testid="hint-action"
          onClick={() => onAct(hint)}
        >
          {hint.actionLabel}
        </button>
        <details className="hint-why">
          <summary>为什么</summary>
          <p>{hint.why}</p>
        </details>
      </div>
    </article>
  );
}

export function ListeningHintDock({ contentItemId, snapshot, blocked = false, onAction }: Props) {
  const {
    states,
    firstVisit,
    auto,
    closedAt,
    markSeen,
    markDismissed,
    markActed,
    markFirstSeen,
    markClosed,
    setAuto,
  } = useHintStates("listening", contentItemId);
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"hints" | "practice">("hints");
  const [shown, setShown] = useState<ListeningHint[]>([]);
  const autoOpened = useRef(false);

  const available = useMemo(
    () => selectHints(snapshot, states, firstVisit),
    [snapshot, states, firstVisit],
  );

  const closedRecently = useMemo(() => {
    if (!closedAt) return false;
    return Date.now() - Date.parse(closedAt) < 6 * 60 * 60 * 1000;
  }, [closedAt]);

  useEffect(() => {
    autoOpened.current = false;
    setOpen(false);
    setShown([]);
    setTab("hints");
  }, [contentItemId]);

  useEffect(() => {
    if (!snapshot.ready || blocked || open || !auto || autoOpened.current) return;
    if (closedRecently) return;
    const picks = available.slice(0, 3);
    if (picks.length === 0) return;
    const timer = window.setTimeout(() => {
      autoOpened.current = true;
      setShown(picks);
      setOpen(true);
      setTab("hints");
      markSeen(picks);
    }, 1400);
    return () => window.clearTimeout(timer);
  }, [available, auto, blocked, closedRecently, markSeen, open, snapshot.ready]);

  const close = useCallback(() => {
    setOpen(false);
    markClosed();
  }, [markClosed]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [close, open]);

  const openPanel = () => {
    const picks = available.slice(0, 3);
    autoOpened.current = true;
    setShown(picks);
    setOpen(true);
    setTab("hints");
    markFirstSeen();
    if (picks.length > 0) markSeen(picks);
  };

  const act = (hint: ListeningHint) => {
    markActed(hint);
    setOpen(false);
    onAction(hint.action);
  };

  const dismiss = (hint: ListeningHint) => {
    markDismissed(hint);
    setShown((current) => current.filter((item) => item.key !== hint.key));
  };

  return (
    <div className="hint-dock" data-testid="hint-dock">
      {open ? (
        <section
          className="hint-panel"
          role="dialog"
          aria-label="情境提示"
          id="listening-hint-panel"
          data-testid="hint-panel"
        >
          <header className="hint-head">
            <div>
              <p className="eyebrow">CONTEXT HINT · 情境</p>
              <h3>提示</h3>
            </div>
            <button
              type="button"
              className="hint-close"
              data-testid="hint-close"
              aria-label="关闭提示"
              title="关闭提示"
              onClick={close}
            >
              ×
            </button>
          </header>

          <nav className="hint-tabs" aria-label="提示栏目">
            <button
              type="button"
              className={tab === "hints" ? "active" : ""}
              data-testid="hint-tab-hints"
              aria-pressed={tab === "hints"}
              onClick={() => setTab("hints")}
            >
              情境提示{available.length > 0 ? ` ${available.length}` : ""}
            </button>
            <button
              type="button"
              className={tab === "practice" ? "active" : ""}
              data-testid="hint-tab-practice"
              aria-pressed={tab === "practice"}
              onClick={() => setTab("practice")}
            >
              怎么练
            </button>
          </nav>

          <div className="hint-body">
            {tab === "hints" ? (
              shown.length === 0 ? (
                <p className="hint-empty" data-testid="hint-empty">
                  当前没有新的提示。可以打开「怎么练」，或继续精听。
                </p>
              ) : (
                shown.map((hint) => (
                  <HintCard key={hint.key} hint={hint} onAct={act} onDismiss={dismiss} />
                ))
              )
            ) : (
              <div className="hint-practice" data-testid="hint-practice">
                {PRACTICE_STEPS.slice(0, 3).map((step) => (
                  <article className="hint-practice-step" key={step.key}>
                    <h4>{step.title}</h4>
                    <p>{step.body}</p>
                    <button
                      type="button"
                      className="hint-action"
                      data-testid="hint-practice-action"
                      onClick={() => {
                        setOpen(false);
                        onAction(step.action);
                      }}
                    >
                      {step.actionLabel}
                    </button>
                  </article>
                ))}
              </div>
            )}
          </div>

          <footer className="hint-foot">
            <label className="hint-toggle">
              <input
                type="checkbox"
                checked={auto}
                onChange={(event) => setAuto(event.target.checked)}
              />
              自动提示
            </label>
            <span>看过的不重复弹出</span>
          </footer>
        </section>
      ) : null}

      <button
        type="button"
        className="hint-fab"
        data-testid="hint-fab"
        aria-expanded={open}
        aria-controls="listening-hint-panel"
        aria-label="打开情境提示"
        onClick={() => (open ? close() : openPanel())}
      >
        <span className="hint-fab-icon" aria-hidden="true">
          ?
        </span>
        提示
        {available.length > 0 ? (
          <i className="hint-count" aria-hidden="true">
            {available.length}
          </i>
        ) : null}
      </button>
    </div>
  );
}
