import { useMemo, useRef, useState } from "react";
import { formatTime, formatTimePrecise, levelLabel, phenomenonLabel } from "../../core/lib";
import { useFollowScroll } from "../../core/useFollowScroll";
import type { AlignmentUnit, Level, LevelCounts } from "../../core/types";
import { phenomenaForChunk } from "./PronunciationInline";

interface Props {
  units: AlignmentUnit[];
  counts: LevelCounts;
  level: Level;
  activeUnitId: string | null;
  loopEnabled: boolean;
  follow: boolean;
  onManualInteract: () => void;
  onLevelChange: (level: Level) => void;
  onSelect: (unit: AlignmentUnit) => void;
  onLoopToggle: (enabled: boolean) => void;
}

const LEVELS: Level[] = ["word", "chunk", "sentence", "phenomenon"];

export function AlignmentExplorer({
  units,
  counts,
  level,
  activeUnitId,
  loopEnabled,
  follow,
  onManualInteract,
  onLevelChange,
  onSelect,
  onLoopToggle,
}: Props) {
  const [query, setQuery] = useState("");
  const listRef = useRef<HTMLDivElement | null>(null);
  useFollowScroll(listRef, activeUnitId, follow, onManualInteract);

  const items = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return units
      .filter((unit) => unit.level === level)
      .filter((unit) => {
        if (!needle) return true;
        return (
          unit.text.toLowerCase().includes(needle) ||
          (unit.spoken_text ?? "").toLowerCase().includes(needle) ||
          (unit.phenomenon_kind ?? "").toLowerCase().includes(needle)
        );
      })
      .sort((left, right) => left.start - right.start);
  }, [level, query, units]);

  const phenomena = useMemo(
    () => units.filter((unit) => unit.level === "phenomenon"),
    [units],
  );

  return (
    <section className="alignment-panel" aria-label="多粒度文本标签">
      <header className="panel-head">
        <div>
          <p className="eyebrow">ALIGNMENT · 文本即标签</p>
          <h3>词 / 语块 / 句子 / 发音现象</h3>
        </div>
        <label className="loop-toggle compact">
          <input type="checkbox" checked={loopEnabled} onChange={(event) => onLoopToggle(event.target.checked)} />
          <span>循环</span>
        </label>
      </header>

      <div className="level-tabs" role="tablist" aria-label="对齐层级">
        {LEVELS.map((item) => (
          <button
            key={item}
            type="button"
            role="tab"
            aria-selected={level === item}
            className={level === item ? "level-tab active" : "level-tab"}
            onClick={() => {
              setQuery("");
              onLevelChange(item);
            }}
          >
            <span>{levelLabel(item)}</span>
            <b>{counts[item]}</b>
          </button>
        ))}
      </div>

      <div className="alignment-search">
        <input
          type="search"
          value={query}
          placeholder={`在 ${counts[level]} 个${levelLabel(level)}标签中筛选…`}
          onChange={(event) => setQuery(event.target.value)}
        />
        <span>{items.length}</span>
      </div>

      <div className="alignment-list" ref={listRef}>
        {items.length === 0 ? <p className="empty-note">当前筛选没有匹配的标签。</p> : null}
        {items.map((unit) => {
          const active = unit.id === activeUnitId;
          const matched = unit.level === "chunk" ? phenomenaForChunk(phenomena, unit) : [];
          return (
            <button
              key={unit.id}
              type="button"
              data-follow-id={unit.id}
              data-unit={unit.id}
              data-phenomenon-id={unit.level === "phenomenon" ? unit.id : undefined}
              data-standard={unit.level === "phenomenon" ? unit.text : undefined}
              data-spoken={unit.level === "phenomenon" ? unit.spoken_text ?? undefined : undefined}
              className={active ? "align-row active" : "align-row"}
              onClick={() => onSelect(unit)}
            >
              <span className="align-time">
                {unit.level === "word" ? formatTimePrecise(unit.start) : formatTime(unit.start)}
              </span>
              <span className="align-body">
                <span className="align-text" lang="en">
                  {unit.level === "phenomenon" && unit.spoken_text ? (
                    <>
                      <b className="align-spoken">{unit.spoken_text}</b>
                      <span className="align-arrow" aria-hidden="true">
                        ↔
                      </span>
                      {unit.text}
                    </>
                  ) : (
                    unit.text
                  )}
                </span>
                {unit.level !== "phenomenon" && unit.spoken_text && unit.spoken_text !== unit.text ? (
                  <span className="align-spoken" lang="en">
                    {unit.spoken_text}
                  </span>
                ) : null}
                {matched.length > 0 ? (
                  <span className="align-pron-summary">
                    {matched
                      .slice(0, 2)
                      .map((item) => `${item.spoken_text ?? item.text} ↔ ${item.text}`)
                      .join(" · ")}
                    {matched.length > 2 ? ` +${matched.length - 2}` : ""}
                  </span>
                ) : null}
              </span>
              <span className="align-tags">
                {unit.level === "phenomenon" ? (
                  <em className="tag tag-phenomenon">{phenomenonLabel(unit.phenomenon_kind)}</em>
                ) : null}
                {unit.is_verified ? <em className="tag tag-verified">已校对</em> : null}
                {unit.confidence !== null && unit.confidence < 0.8 ? (
                  <em className="tag tag-low">{Math.round(unit.confidence * 100)}%</em>
                ) : null}
              </span>
            </button>
          );
        })}
      </div>

      <p className="panel-footnote">
        文本是导航层：每个标签都有起止时间。点击后播放器会 seek 到起点并按区间循环；人工校对会保留并优先于规则生成。
      </p>
    </section>
  );
}
