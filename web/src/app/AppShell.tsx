import { useEffect, useMemo, useState } from "react";
import { api } from "../core/api";
import { ModuleHost } from "../core/modules/ModuleHost";
import { getModules } from "../core/modules/registry";
import type { ModuleId, ModuleManifestItem, ModuleStatus } from "../core/modules/types";
import type { Capability, Domain } from "../core/types";
import { useModuleRoute } from "../core/useModuleRoute";

const LEARNING_MODULES: ModuleId[] = ["listening", "speaking", "reading", "writing"];

const STATUS_LABEL: Record<ModuleStatus, string> = {
  mvp: "MVP",
  skeleton: "骨架",
  placeholder: "占位",
};

export function AppShell() {
  const [route, navigate] = useModuleRoute();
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
            <small>语言实验室 · v0.3</small>
          </span>
        </button>

        <nav className="domain-nav" aria-label="学习与支持模块">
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
                  {module.nav.label}
                  <small>{module.nav.english}</small>
                </span>
                <span className={`nav-badge ${status}`}>{STATUS_LABEL[status]}</span>
              </button>
            );
          })}
        </nav>

        <div className="topbar-note">
          <span className="live-dot" />
          {modules.length} 模块 · 本地演示
        </div>
      </header>

      <main className="page">
        <ModuleHost moduleId={route} capability={capability} manifest={activeManifest} />
      </main>

      <footer className="site-footer">
        <p>
          演示素材：HQTS 播客片段（Listening · Segment 01）。许可状态为 unknown_public，
          仅在本地用于研究型演示，不对外分发；正式上线前须替换为已授权素材。
        </p>
        <p>
          v0.3 阶段 3：六个模块由注册表组合，听力与口语评分为 MVP，字幕包独立驱动听力与阅读三层占位；
          完整阅读数据、LLM 反馈与生产级评分模型不在本轮范围。
        </p>
      </footer>
    </div>
  );
}
