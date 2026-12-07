import type { AlignmentUnit } from "../../core/types";
import { phenomenonLabel } from "../../core/lib";

export interface PronunciationProps {
  phenomena: AlignmentUnit[];
  onSeek: (unit: AlignmentUnit) => void;
  className?: string;
  emptyText?: string;
  testId?: string;
}

export function sentencePhenomena(units: AlignmentUnit[], sentenceId: string): AlignmentUnit[] {
  return units
    .filter((unit) => unit.level === "phenomenon" && unit.parent_id === sentenceId)
    .sort((left, right) => left.start - right.start);
}

export function phenomenaForChunk(
  phenomena: AlignmentUnit[],
  chunk: AlignmentUnit,
): AlignmentUnit[] {
  const words = new Set(chunk.word_occurrence_ids);
  return phenomena
    .filter((unit) => {
      if (unit.word_occurrence_ids.some((id) => words.has(id))) return true;
      return unit.start < chunk.end && chunk.start < unit.end;
    })
    .sort((left, right) => left.start - right.start);
}

export function PronunciationInline({
  phenomena,
  onSeek,
  className = "",
  emptyText = "本句暂未标注发音现象。",
  testId = "pron-inline",
}: PronunciationProps) {
  if (phenomena.length === 0) {
    return <p className="pron-empty">{emptyText}</p>;
  }
  return (
    <ul className={`pron-inline ${className}`.trim()} data-testid={testId}>
      {phenomena.map((unit) => (
        <li key={unit.id}>
          <button
            type="button"
            className="pron-item"
            data-phenomenon-id={unit.id}
            data-standard={unit.text}
            data-spoken={unit.spoken_text ?? ""}
            title={unit.note ?? "点击定位并循环这个发音现象"}
            aria-label={`发音现象 ${unit.spoken_text ?? unit.text} 对应 ${unit.text}，点击定位`}
            onClick={() => onSeek(unit)}
          >
            <em className={`pron-kind ${unit.phenomenon_kind ?? "other"}`}>
              {phenomenonLabel(unit.phenomenon_kind)}
            </em>
            <span className="pron-spoken" lang="en">
              {unit.spoken_text ?? unit.text}
            </span>
            <span className="pron-arrow" aria-hidden="true">
              ↔
            </span>
            <span className="pron-standard" lang="en">
              {unit.text}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
