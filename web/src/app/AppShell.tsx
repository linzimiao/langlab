import { useEffect, useMemo, useState } from "react";
import { api } from "../core/api";
import { useLanguage } from "../core/i18n";
import { ModuleHost } from "../core/modules/ModuleHost";
import { getModules, registerModules } from "../core/modules/registry";
import type { ModuleId, ModuleManifestItem, ModuleStatus } from "../core/modules/types";
import type { Capability, Domain } from "../core/types";
import { useModuleRoute } from "../core/useModuleRoute";
import { GuidanceProvider } from "../features/guidance/GuidanceProvider";
import { GuidanceSidebar } from "../features/guidance/GuidanceSidebar";
import { guidanceModule } from "../modules/guidance";
import { languageModule } from "../modules/language";
import { listeningModule } from "../modules/listening";
import { readingModule } from "../modules/reading";
import { researchModule } from "../modules/research";
import { speakingModule } from "../modules/speaking";
import { subtitlesModule } from "../modules/subtitles";
import { writingModule } from "../modules/writing";
import "../features/guidance/guidance.css";
import "../features/writing/writing.css";
import "../features/language/language.css";

registerModules([
  listeningModule,
  speakingModule,
  readingModule,
  writingModule,
  subtitlesModule,
  guidanceModule,
  researchModule,
  languageModule,
]);

const LEARNING_MODULES: ModuleId[] = ["listening", "speaking", "reading", "writing"];
const GUIDANCE_ROUTES: ModuleId[] = ["listening", "speaking", "reading", "writing"];

const STATUS_KEY: Record<ModuleStatus, string> = {
  mvp: "status.mvp",
  skeleton: "status.skeleton",
  placeholder: "status.placeholder",
};

export function AppShell() {
  const [route, navigate] = useModuleRoute();
  const { t, format } = useLanguage();
  const [caps, setCaps] = useState<Partial<Record<Domain, Capability>>>({});
  const [manifest, setManifest] = useState<ModuleManifestItem[]>([]);

  useEffect(() => {
    let cancelled = false;
    (LEARNING_MODULES as Domain[]).forEach((domain) => {
      api
        .capability(domain)
        .then((capability) => {
          if (!cancelled) setCaps((current) => ({ ...current, [domain]: capability }));
        })
        .catch(() => undefined);
    });
    api
      .modules()
      .then((payload) => {
        if (!cancelled) setManifest(payload.modules);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  const manifestById = useMemo(() => new Map(manifest.map((item) => [item.id, item])), [manifest]);
  const modules = getModules();
  const activeManifest = manifestById.get(route);
  const capability = (LEARNING_MODULES as Domain[]).includes(route as Domain)
    ? caps[route as Domain]
    : undefined;

  return (
    <GuidanceProvider>
      <div className="app-shell">
        <header className="topbar">
          <button type="button" className="brand" onClick={() => navigate(modules[0]?.id ?? "listening")}>
            <span className="brand-mark" aria-hidden="true">
              <i />
              <i />
              <i />
              <i />
            </span>
            <span className="brand-copy">
              <b>LangLab</b>
              <small>{t("app.brand_subtitle")}</small>
            </span>
          </button>

          <nav className="domain-nav" aria-label={t("app.nav_aria")}>
            {modules.map((module) => {
              const status = manifestById.get(module.id)?.status ?? module.status;
              const enabled = manifestById.get(module.id)?.enabled ?? true;
              return (
                <button
                  key={module.id}
                  type="button"
                  className={route === module.id ? "nav-item active" : "nav-item"}
                  data-kind={module.kind}
                  data-enabled={enabled}
                  title={`${module.nav.english} · ${module.id} ${module.version}`}
                  onClick={() => navigate(module.id)}
                >
                  <span className="nav-label">
                    {t(`nav.${module.id}`, module.nav.label)}
                    <small>{module.nav.english}</small>
                  </span>
                  <span className={`nav-badge ${status}`}>{t(STATUS_KEY[status])}</span>
                </button>
              );
            })}
          </nav>

          <div className="topbar-note">
            <span className="live-dot" />
            {format("app.module_count", { count: modules.length })}
          </div>

          {GUIDANCE_ROUTES.includes(route) ? (
            <button
              type="button"
              className="topbar-guide"
              data-testid="replay-onboarding"
              onClick={() => window.dispatchEvent(new CustomEvent("langlab:replay-onboarding"))}
            >
              重新看引导
            </button>
          ) : null}
        </header>

        <div className={GUIDANCE_ROUTES.includes(route) ? "shell-body with-guidance" : "shell-body"}>
          <main className="page">
            <ModuleHost moduleId={route} capability={capability} manifest={activeManifest} />
          </main>
          {GUIDANCE_ROUTES.includes(route) ? <GuidanceSidebar hideFabWhenClosed={route === "listening"} /> : null}
        </div>

        <footer className="site-footer">
          <p>{t("app.footer_demo")}</p>
          <p>{t("app.footer_stage")}</p>
        </footer>
      </div>
    </GuidanceProvider>
  );
}
