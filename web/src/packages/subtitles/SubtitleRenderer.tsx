import type { FoldGroup, LayerId, LayerState, RenderDocument, RenderMode, RenderToken, RenderVariant } from "./types";
import { LAYER_IDS } from "./types";
import { activateToken, documentSentences, formatMs, visibleEntries } from "./document";

export const LAYER_LABELS: Record<LayerId, string> = {
  tone: "语调",
  stress: "重音",
  pause: "停顿",
  filler: "填充词",
  repair: "修正",
  linking: "连读弱读",
  syntax: "句法层级",
};

export interface SubtitleRendererProps {
  document: RenderDocument;
  mode?: RenderMode;
  variant?: RenderVariant;
  layers?: LayerState;
  collapsedGroups?: readonly string[];
  activeTokenId?: string | null;
  sentenceId?: string | null;
  className?: string;
  showSpeakers?: boolean;
  showStats?: boolean;
  onTokenClick?: (token: RenderToken) => void;
  onAnchorClick?: (token: RenderToken) => void;
  onFoldToggle?: (group: FoldGroup) => void;
  onFoldSeek?: (group: FoldGroup) => void;
}

export function SubtitleRenderer({
  document,
  mode,
  variant = "standard",
  layers,
  collapsedGroups = [],
  activeTokenId,
  sentenceId,
  className,
  showSpeakers = true,
  showStats = false,
  onTokenClick,
  onAnchorClick,
  onFoldToggle,
  onFoldSeek,
}: SubtitleRendererProps) {
  if (document.contract_version !== "1.0.0") {
    return (
      <div className="subtitle-renderer contract-error" role="alert">
        字幕契约版本不兼容：{document.contract_version}
      </div>
    );
  }

  const effectiveMode = mode ?? document.mode;
  const sentences = documentSentences(document).filter((sentence) => !sentenceId || sentence.id === sentenceId);

  return (
    <div
      className={className ? `subtitle-renderer ${className}` : "subtitle-renderer"}
      data-document={document.document_id}
      data-contract={document.contract_version}
      data-mode={effectiveMode}
      dir={document.direction}
    >
      {showStats ? (
        <p className="sr-stats">
          {document.stats.tokens ?? document.tokens.length} tokens · {document.stats.sentences ?? sentences.length} 句 ·{" "}
          {document.fold_groups.length} 个折叠组 · contract {document.contract_version}
        </p>
      ) : null}

      {sentences.map((sentence) => {
        const entries = visibleEntries(document, {
          mode: effectiveMode,
          variant,
          sentenceId: sentence.id,
          collapsedGroups,
        });
        return (
          <div className="sr-sentence" data-sentence={sentence.id} key={sentence.id}>
            {showSpeakers ? <span className="sr-speaker">{sentence.speaker}</span> : null}
            <div className="sr-token-line" lang={document.language_tag}>
              {entries.map((entry) => {
                if (entry.kind === "fold") {
                  return (
                    <span className="sr-fold-wrap" key={`fold-${entry.group.id}`}>
                      <button
                        type="button"
                        className="sr-fold-chip"
                        aria-expanded={false}
                        title={`展开${entry.group.label}`}
                        onClick={() => onFoldToggle?.(entry.group)}
                      >
                        ＋{entry.group.label} ×{entry.count}
                      </button>
                      {onFoldSeek ? (
                        <button
                          type="button"
                          className="sr-fold-seek"
                          title={`跳到${entry.group.label}并循环`}
                          aria-label={`跳到${entry.group.label}并循环`}
                          onClick={() => onFoldSeek(entry.group)}
                        >
                          ↦
                        </button>
                      ) : null}
                    </span>
                  );
                }

                const token = entry.token;
                const flags = token.flags ?? [];
                const attrs: Record<string, string | number> = {};
                if (layers?.tone ?? true) attrs["data-tone"] = token.tone ?? "neutral";
                if (layers?.stress ?? true) attrs["data-stress"] = token.stress ?? "none";
                if ((layers?.pause ?? true) && (token.pause_after_ms ?? 0) >= 120) {
                  attrs["data-pause"] = token.pause_after_ms ?? 0;
                }
                if (layers?.filler ?? true) {
                  if (flags.includes("filler")) attrs["data-filler"] = "true";
                }
                if (layers?.repair ?? true) {
                  if (flags.includes("repair")) attrs["data-repair"] = "true";
                }
                if (layers?.linking ?? true) {
                  attrs["data-linking"] = token.linking ?? "none";
                }
                if (layers?.syntax ?? true) {
                  attrs["data-depth"] = token.syntax_depth ?? 1;
                }

                const classes = ["sr-token"];
                if (token.id === activeTokenId) classes.push("active");
                if (entry.folded) classes.push("folded");
                if ((layers?.filler ?? true) && flags.includes("filler")) classes.push("is-filler");
                if ((layers?.repair ?? true) && flags.includes("repair")) classes.push("is-repair");
                if ((layers?.linking ?? true) && (token.linking ?? "none") !== "none") classes.push("is-linking");

                return (
                  <span className="sr-token-wrap" key={token.id}>
                    <button
                      type="button"
                      className={classes.join(" ")}
                      data-token={token.id}
                      data-follow-id={token.id}
                      data-anchor={token.anchor.alignment_unit_id}
                      title={`${formatMs(token.start_ms)} – ${formatMs(token.end_ms)}${flags.length ? ` · ${flags.join(" / ")}` : ""}`}
                      aria-current={token.id === activeTokenId ? "true" : undefined}
                      onClick={() =>
                        activateToken(token, {
                          onTokenClick,
                          onAnchorClick,
                        })
                      }
                      {...attrs}
                    >
                      {entry.text}
                      {entry.secondary ? <span className="sr-secondary">{entry.secondary}</span> : null}
                      {layers?.tone ?? true ? (
                        token.tone === "rise" ? (
                          <span className="sr-tone" aria-hidden="true">
                            ↗
                          </span>
                        ) : token.tone === "fall" ? (
                          <span className="sr-tone" aria-hidden="true">
                            ↘
                          </span>
                        ) : null
                      ) : null}
                      {(layers?.pause ?? true) && (token.pause_after_ms ?? 0) >= 120 ? (
                        <span
                          className="sr-pause"
                          aria-hidden="true"
                          style={{ width: `${Math.min(34, 6 + (token.pause_after_ms ?? 0) / 28)}px` }}
                        />
                      ) : null}
                    </button>
                    {entry.group && entry.group.leader_token_id === token.id ? (
                      <span className="sr-fold-wrap">
                        <button
                          type="button"
                          className="sr-fold-mini"
                          title={`${entry.folded ? "展开" : "折叠"}${entry.group.label}`}
                          aria-label={`${entry.folded ? "展开" : "折叠"}${entry.group.label}`}
                          onClick={() => onFoldToggle?.(entry.group!)}
                        >
                          {entry.folded ? "＋" : "−"}
                        </button>
                        {onFoldSeek ? (
                          <button
                            type="button"
                            className="sr-fold-seek"
                            title={`跳到${entry.group.label}并循环`}
                            aria-label={`跳到${entry.group.label}并循环`}
                            onClick={() => onFoldSeek(entry.group!)}
                          >
                            ↦
                          </button>
                        ) : null}
                      </span>
                    ) : null}
                  </span>
                );
              })}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export interface LayerControlsProps {
  layers: LayerState;
  onToggle: (id: LayerId) => void;
  className?: string;
}

export function LayerControls({ layers, onToggle, className }: LayerControlsProps) {
  return (
    <div className={className ? `sr-layer-controls ${className}` : "sr-layer-controls"} role="group" aria-label="字幕视觉层">
      {LAYER_IDS.map((id) => (
        <button
          key={id}
          type="button"
          className={layers[id] ? "sr-layer active" : "sr-layer"}
          aria-pressed={layers[id]}
          onClick={() => onToggle(id)}
        >
          {LAYER_LABELS[id]}
        </button>
      ))}
    </div>
  );
}
