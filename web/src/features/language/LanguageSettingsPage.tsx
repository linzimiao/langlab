import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../../core/api";
import { useLanguage } from "../../core/i18n";
import type {
  AssessmentAdapter,
  LanguageContent,
  LanguageRegistryEntry,
  LanguageSettings,
  LearnerLanguageInput,
  Proficiency,
} from "../../core/types";

const PROFICIENCIES: Proficiency[] = [
  "beginner",
  "elementary",
  "intermediate",
  "upper_intermediate",
  "advanced",
  "native",
];

const DEFAULT_PROFICIENCY: Record<"base" | "target", Proficiency> = {
  base: "native",
  target: "intermediate",
};

const PROFICIENCY_KEYS: Record<Proficiency, string> = {
  beginner: "language.proficiency.beginner",
  elementary: "language.proficiency.elementary",
  intermediate: "language.proficiency.intermediate",
  upper_intermediate: "language.proficiency.upper_intermediate",
  advanced: "language.proficiency.advanced",
  native: "language.native",
};

interface Draft {
  ui: string;
  explanation: string;
  content: string;
  base: LearnerLanguageInput[];
  target: LearnerLanguageInput[];
}

function draftFrom(settings: LanguageSettings): Draft {
  return {
    ui: settings.ui_language,
    explanation: settings.explanation_language,
    content: settings.content_language,
    base: settings.base_languages.map((item) => ({
      language: item.language,
      proficiency: item.proficiency,
      is_primary: item.is_primary,
    })),
    target: settings.target_languages.map((item) => ({
      language: item.language,
      proficiency: item.proficiency,
      is_primary: item.is_primary,
    })),
  };
}

function eventId(prefix: string): string {
  const random =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : Math.random().toString(36).slice(2);
  return `${prefix}-${random}`.slice(0, 80);
}

function primaryCode(items: LearnerLanguageInput[]): string {
  return (items.find((item) => item.is_primary) ?? items[0])?.language ?? "";
}

function toggleSelection(
  items: LearnerLanguageInput[],
  code: string,
  role: "base" | "target",
): LearnerLanguageInput[] {
  const exists = items.some((item) => item.language === code);
  if (exists) {
    if (items.length <= 1) return items;
    const remaining = items.filter((item) => item.language !== code);
    if (!remaining.some((item) => item.is_primary)) {
      remaining[0] = { ...remaining[0], is_primary: true };
    }
    return remaining;
  }
  return [
    ...items,
    {
      language: code,
      proficiency: DEFAULT_PROFICIENCY[role],
      is_primary: items.length === 0,
    },
  ];
}

function setPrimary(
  items: LearnerLanguageInput[],
  code: string,
): LearnerLanguageInput[] {
  return items.map((item) => ({ ...item, is_primary: item.language === code }));
}

function setProficiency(
  items: LearnerLanguageInput[],
  code: string,
  proficiency: Proficiency,
): LearnerLanguageInput[] {
  return items.map((item) =>
    item.language === code ? { ...item, proficiency } : item,
  );
}

function CapabilityBadge({ entry, capability }: { entry: LanguageRegistryEntry; capability: string }) {
  const level = entry.capabilities[capability]?.level ?? "none";
  return (
    <div className="lang-cap" data-capability={capability} data-level={level}>
      <dt>{capability}</dt>
      <dd className={`lang-level ${level}`}>{level}</dd>
    </div>
  );
}

function PackCard({
  entry,
  active,
  onSwitch,
  busy,
}: {
  entry: LanguageRegistryEntry;
  active: { ui: string; base: string; target: string; content: string };
  onSwitch: (role: "ui" | "base" | "target" | "content", code: string) => void;
  busy: string | null;
}) {
  const { t, registry } = useLanguage();
  const capabilities = registry?.capabilities ?? Object.keys(entry.capabilities);
  return (
    <article
      className={`lang-pack-card ${entry.status}`}
      data-testid={`pack-${entry.code}`}
      data-status={entry.status}
    >
      <header className="lang-pack-head">
        <div>
          <h3>{entry.native_name}</h3>
          <p>
            {entry.name} · <code>{entry.code}</code> · v{entry.version}
          </p>
        </div>
        <span className={`lang-status ${entry.status}`}>
          {t(`language.status.${entry.status}`)}
        </span>
      </header>
      <div className="lang-pack-meta">
        <span>
          {t("language.fallback")}: <code>{entry.fallback ?? entry.code}</code>
        </span>
        <span>{entry.ui_key_count} UI</span>
        <span>{entry.content_count} content</span>
        <span>{entry.adapter_count} adapter</span>
      </div>
      <dl className="lang-caps">
        {capabilities.map((capability) => (
          <CapabilityBadge key={capability} entry={entry} capability={capability} />
        ))}
      </dl>
      <div className="lang-quick" role="group" aria-label={t("language.quick_switch")}>
        {(["ui", "base", "target", "content"] as const).map((role) => (
          <button
            key={role}
            type="button"
            className={active[role] === entry.code ? "active" : ""}
            data-testid={`quick-${role}-${entry.code}`}
            disabled={busy !== null}
            onClick={() => onSwitch(role, entry.code)}
          >
            {t(
              role === "content"
                ? "language.content_language"
                : `language.${role}`,
            )}
          </button>
        ))}
      </div>
    </article>
  );
}

function RepertoireEditor({
  role,
  items,
  registry,
  onChange,
}: {
  role: "base" | "target";
  items: LearnerLanguageInput[];
  registry: LanguageRegistryEntry[];
  onChange: (next: LearnerLanguageInput[]) => void;
}) {
  const { t } = useLanguage();
  return (
    <div className="lang-repertoire" data-testid={`${role}-repertoire`}>
      {registry.map((entry) => {
        const selected = items.find((item) => item.language === entry.code);
        return (
          <div
            key={entry.code}
            className={`lang-row ${selected ? "selected" : ""}`}
            data-language={entry.code}
          >
            <label className="lang-check">
              <input
                type="checkbox"
                checked={Boolean(selected)}
                onChange={() => onChange(toggleSelection(items, entry.code, role))}
              />
              <span>
                <b>{entry.native_name}</b>
                <small>
                  {entry.name} · {entry.code}
                </small>
              </span>
            </label>
            <select
              aria-label={`${entry.native_name} ${t("language.proficiency")}`}
              value={selected?.proficiency ?? DEFAULT_PROFICIENCY[role]}
              disabled={!selected}
              onChange={(event) =>
                onChange(
                  setProficiency(items, entry.code, event.target.value as Proficiency),
                )
              }
            >
              {PROFICIENCIES.map((level) => (
                <option key={level} value={level}>
                  {t(PROFICIENCY_KEYS[level])}
                </option>
              ))}
            </select>
            <label className="lang-primary" title={t("language.primary")}>
              <input
                type="radio"
                name={`${role}-primary`}
                checked={Boolean(selected?.is_primary)}
                disabled={!selected}
                onChange={() => onChange(setPrimary(items, entry.code))}
              />
              <span>{t("language.primary")}</span>
            </label>
          </div>
        );
      })}
    </div>
  );
}

export function LanguageSettingsPage() {
  const {
    ready,
    offline,
    registry,
    settings,
    ui,
    language,
    baseLanguage,
    contentLanguage,
    targetLanguage,
    missingKeys,
    t,
    format,
    updateSettings,
    switchLanguage,
  } = useLanguage();
  const [draft, setDraft] = useState<Draft>(() => draftFrom(settings));
  const [content, setContent] = useState<LanguageContent | null>(null);
  const [adapters, setAdapters] = useState<AssessmentAdapter[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    setDraft(draftFrom(settings));
  }, [settings]);

  useEffect(() => {
    let cancelled = false;
    api
      .languageContent({ language: contentLanguage, limit: 12 })
      .then((payload) => {
        if (!cancelled) setContent(payload);
      })
      .catch(() => {
        if (!cancelled) setContent(null);
      });
    return () => {
      cancelled = true;
    };
  }, [contentLanguage]);

  useEffect(() => {
    let cancelled = false;
    api
      .languageAdapters()
      .then((payload) => {
        if (!cancelled) setAdapters(payload);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  const active = useMemo(
    () => ({
      ui: language,
      base: baseLanguage,
      target: targetLanguage,
      content: contentLanguage,
    }),
    [language, baseLanguage, targetLanguage, contentLanguage],
  );

  const save = useCallback(async () => {
    if (draft.base.length === 0 || draft.target.length === 0) {
      setError(t("language.base_hint"));
      return;
    }
    setBusy("save");
    setError(null);
    setNotice(null);
    const baseCodes = draft.base.map((item) => item.language);
    const explanation = baseCodes.includes(draft.explanation)
      ? draft.explanation
      : primaryCode(draft.base);
    try {
      await updateSettings({
        ui_language: draft.ui,
        base_languages: draft.base,
        target_languages: draft.target,
        explanation_language: explanation,
        content_language: draft.content,
        client_event_id: eventId("lang-save"),
      });
      setNotice(t("language.saved"));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("language.unavailable"));
    } finally {
      setBusy(null);
    }
  }, [draft, t, updateSettings]);

  const applySwitch = useCallback(
    async (role: "ui" | "base" | "target" | "content", code: string) => {
      setBusy(`switch-${role}`);
      setError(null);
      setNotice(null);
      try {
        const next = await switchLanguage(role, code);
        if (next) setNotice(`${t("language.updated")} · ${role} → ${code}`);
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : t("language.unavailable"));
      } finally {
        setBusy(null);
      }
    },
    [switchLanguage, t],
  );

  const demoKey = "language.demo.missing";
  const demoText = t(demoKey, t("language.missing_demo"));
  const demoSource = ui?.key_sources["app.title"] ?? "—";
  const chain = ui?.chain ?? settings.fallback_chain;

  if (!registry) {
    return (
      <div className="domain-page language-page">
        <header className="page-hero">
          <div className="hero-copy">
            <p className="eyebrow">LANGUAGE · PACKS v1</p>
            <h1>{t("language.title")}</h1>
            <p className="hero-summary">{t("language.subtitle")}</p>
          </div>
        </header>
        <section className="panel lang-loading">
          <p>{offline ? t("language.unavailable") : t("language.pack")}…</p>
        </section>
      </div>
    );
  }

  const baseEntries = registry.languages;
  const uiEntries = registry.languages;

  return (
    <div className="domain-page language-page" data-testid="language-settings-page">
      <header className="page-hero">
        <div className="hero-copy">
          <p className="eyebrow">LANGUAGE · PACKS v1</p>
          <h1>{t("language.title")}</h1>
          <p className="hero-summary">{t("language.subtitle")}</p>
          <div className="hero-meta">
            <span className="chip">
              {t("language.ui")}: {language}
            </span>
            <span className="chip chip-quiet">
              {t("language.base")}: {baseLanguage}
            </span>
            <span className="chip chip-quiet">
              {t("language.target")}: {targetLanguage}
            </span>
            <span className="chip chip-quiet">
              {t("language.fallback")}: {chain.join(" → ")}
            </span>
            {offline ? <span className="chip chip-warn">{t("language.unavailable")}</span> : null}
          </div>
        </div>
      </header>

      {error ? (
        <div className="lang-alert error" role="alert">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div className="lang-alert info" role="status">
          {notice}
        </div>
      ) : null}

      <section className="panel lang-settings-panel">
        <header className="panel-head">
          <div>
            <h3>{t("language.title")}</h3>
            <p className="panel-lede">{t("language.base_hint")}</p>
          </div>
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy !== null}
            data-testid="language-save"
            onClick={() => void save()}
          >
            {busy === "save" ? `${t("language.save")}…` : t("language.save")}
          </button>
        </header>

        <div className="lang-selects">
          <label>
            <span>{t("language.ui")}</span>
            <select
              value={draft.ui}
              data-testid="language-ui-select"
              onChange={(event) => setDraft((current) => ({ ...current, ui: event.target.value }))}
            >
              {uiEntries.map((entry) => (
                <option key={entry.code} value={entry.code}>
                  {entry.native_name} · {entry.code}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>{t("language.explanation")}</span>
            <select
              value={draft.explanation}
              data-testid="language-explanation-select"
              onChange={(event) =>
                setDraft((current) => ({ ...current, explanation: event.target.value }))
              }
            >
              {draft.base.map((item) => (
                <option key={item.language} value={item.language}>
                  {baseEntries.find((entry) => entry.code === item.language)?.native_name ??
                    item.language}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>{t("language.content_language")}</span>
            <select
              value={draft.content}
              data-testid="language-content-select"
              onChange={(event) =>
                setDraft((current) => ({ ...current, content: event.target.value }))
              }
            >
              {uiEntries.map((entry) => (
                <option key={entry.code} value={entry.code}>
                  {entry.native_name} · {entry.code}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="lang-repertoire-columns">
          <section>
            <h4>{t("language.base")}</h4>
            <p className="lang-hint">{t("language.base_hint")}</p>
            <RepertoireEditor
              role="base"
              items={draft.base}
              registry={baseEntries}
              onChange={(next) =>
                setDraft((current) => ({
                  ...current,
                  base: next,
                  explanation: next.some((item) => item.language === current.explanation)
                    ? current.explanation
                    : primaryCode(next),
                }))
              }
            />
          </section>
          <section>
            <h4>{t("language.target")}</h4>
            <p className="lang-hint">{t("language.target_hint")}</p>
            <RepertoireEditor
              role="target"
              items={draft.target}
              registry={baseEntries}
              onChange={(next) => setDraft((current) => ({ ...current, target: next }))}
            />
          </section>
        </div>

        {settings.warnings.length > 0 ? (
          <aside className="lang-warnings">
            <b>{t("language.warnings")}</b>
            <ul>
              {settings.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </aside>
        ) : null}
      </section>

      <div className="lang-columns">
        <section className="panel lang-packs-panel">
          <header className="panel-head">
            <div>
              <h3>{t("language.pack")}</h3>
              <p className="panel-lede">
                {registry.languages.filter((entry) => entry.status === "active").length} active ·{" "}
                {registry.languages.filter((entry) => entry.status === "stub").length} stub
              </p>
            </div>
          </header>
          <div className="lang-pack-grid">
            {registry.languages.map((entry) => (
              <PackCard
                key={entry.code}
                entry={entry}
                active={active}
                onSwitch={(role, code) => void applySwitch(role, code)}
                busy={busy}
              />
            ))}
          </div>
        </section>

        <div className="lang-side-column">
          <section className="panel lang-fallback-panel" data-testid="language-fallback">
            <header className="panel-head">
              <div>
                <h3>{t("language.fallback_chain")}</h3>
                <p className="panel-lede">{t("language.missing_hint")}</p>
              </div>
            </header>
            <div className="lang-chain">
              {chain.map((code, index) => (
                <span key={`${code}-${index}`} className="lang-chain-node">
                  {index > 0 ? <i aria-hidden="true">→</i> : null}
                  <code>{code}</code>
                </span>
              ))}
            </div>
            <dl className="lang-stats">
              <div>
                <dt>UI keys</dt>
                <dd>{ui?.key_count ?? "—"}</dd>
              </div>
              <div>
                <dt>fallback</dt>
                <dd>{ui?.fallback_count ?? "—"}</dd>
              </div>
              <div>
                <dt>app.title</dt>
                <dd>
                  <code>{demoSource}</code>
                </dd>
              </div>
            </dl>
            <div className="lang-missing-demo" data-testid="language-missing-demo">
              <p>
                <b>{t("language.missing_key")}</b> <code>{demoKey}</code>
              </p>
              <p className="lang-missing-value">{demoText}</p>
              <p className="lang-hint">
                {ready && !offline
                  ? format("language.recorded", { count: missingKeys.length })
                  : t("language.missing_hint")}
              </p>
            </div>
          </section>

          <section className="panel lang-content-panel" data-testid="language-content-preview">
            <header className="panel-head">
              <div>
                <h3>{t("language.content")}</h3>
                <p className="panel-lede">
                  {contentLanguage} ·{" "}
                  {content ? format("language.content_count", { count: content.total }) : "—"}
                </p>
              </div>
            </header>
            {content && Object.keys(content.counts).length > 0 ? (
              <div className="lang-count-chips">
                {Object.entries(content.counts).map(([type, count]) => (
                  <span key={type} className="chip chip-quiet">
                    {type} · {count}
                  </span>
                ))}
              </div>
            ) : null}
            {content && content.items.length > 0 ? (
              <ul className="lang-content-list">
                {content.items.slice(0, 8).map((item) => (
                  <li key={`${item.content_type}-${item.content_id}`}>
                    <span className="lang-content-type">{item.content_type}</span>
                    <b>{item.title ?? item.content_id.slice(0, 8)}</b>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="empty-note">{t("language.content_empty")}</p>
            )}
          </section>

          <section className="panel lang-adapter-panel">
            <header className="panel-head">
              <div>
                <h3>{t("language.adapters")}</h3>
                <p className="panel-lede">
                  {adapters.length > 0 ? `${adapters.length} registered` : t("language.adapter.none")}
                </p>
              </div>
            </header>
            <ul className="lang-adapter-list">
              {adapters.map((adapter) => (
                <li key={`${adapter.language}-${adapter.adapter_key}`}>
                  <b>{adapter.adapter_key}</b>
                  <span>
                    {adapter.language} · v{adapter.version}
                  </span>
                  <small>
                    {adapter.status} ·{" "}
                    {adapter.capabilities.length > 0
                      ? adapter.capabilities.join(", ")
                      : t("language.adapter.none")}
                  </small>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
}
