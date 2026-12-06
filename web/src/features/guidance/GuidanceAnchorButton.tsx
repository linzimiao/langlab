import type { MouseEvent } from "react";
import { useLanguage } from "../../core/i18n";
import type { GuidanceAnchor } from "../../core/types";
import { useGuidance } from "./GuidanceProvider";

export function GuidanceAnchorButton({
  anchor,
  label,
}: {
  anchor: GuidanceAnchor;
  label?: string;
}) {
  const { explain } = useGuidance();
  const { t } = useLanguage();
  return (
    <button
      type="button"
      className="guidance-anchor-btn"
      data-testid="guidance-anchor"
      title={t("guidance.anchor_ask")}
      onClick={(event: MouseEvent<HTMLButtonElement>) => {
        event.stopPropagation();
        void explain(anchor);
      }}
    >
      <span aria-hidden="true">◎</span>
      {label ?? t("guidance.anchor_ask")}
    </button>
  );
}
