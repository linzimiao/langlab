import { useEffect, useState } from "react";
import { api } from "../core/api";
import { DOMAIN_META, useHashRoute } from "../core/useHashRoute";
import type { Capability, Domain } from "../core/types";
import { ListeningPage } from "../features/listening/ListeningPage";
import { ReadingPage } from "../features/reading/ReadingPage";
import { SpeakingPage } from "../features/speaking/SpeakingPage";
import { WritingPage } from "../features/writing/WritingPage";

const DOMAINS: Domain[] = ["listening", "speaking", "reading", "writing"];

export function AppShell() {
  const [route, navigate] = useHashRoute();
  const [caps, setCaps] = useState<Partial<Record<Domain, Capability>>>({});

  useEffect(() => {
    let cancelled = false;
    DOMAINS.forEach((domain) => {
      api
        .capability(domain)
        .then((capability) => {
          if (!cancelled) setCaps((current) => ({ ...current, [domain]: capability }));
        })
        .catch(() => undefined);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="app-shell">
      <header className="topbar">
        <button type="button" className="brand" onClick={() => navigate("listening")}>
          <span className="brand-mark" aria-hidden="true">
            <i />
            <i />
            <i />
            <i />
          </span>
          <span className="brand-copy">
            <b>LangLab</b>
            <small>语言实验室 · v0.2</small>
          </span>
        </button>

        <nav className="domain-nav" aria-label="学习板块">
          {DOMAINS.map((domain) => {
            const meta = DOMAIN_META[domain];
            const status = caps[domain]?.status;
            return (
              <button
                key={domain}
                type="button"
                className={route === domain ? "nav-item active" : "nav-item"}
                onClick={() => navigate(domain)}
              >
                <span className="nav-label">
                  {meta.label}
                  <small>{meta.english}</small>
                </span>
                <span className={status === "mvp" ? "nav-badge mvp" : "nav-badge"}>
                  {status === "mvp" ? "MVP" : status === "skeleton" ? "骨架" : "…"}
                </span>
              </button>
            );
          })}
        </nav>

        <div className="topbar-note">
          <span className="live-dot" />
          本地演示
        </div>
      </header>

      <main className="page">
        {route === "listening" ? <ListeningPage /> : null}
        {route === "speaking" ? <SpeakingPage capability={caps.speaking} /> : null}
        {route === "reading" ? <ReadingPage capability={caps.reading} /> : null}
        {route === "writing" ? <WritingPage capability={caps.writing} /> : null}
      </main>

      <footer className="site-footer">
        <p>
          演示素材：HQTS 播客片段（{DOMAIN_META.listening.english} · Segment 01）。许可状态为 unknown_public，
          仅在本地用于研究型演示，不对外分发；正式上线前须替换为已授权素材。
        </p>
        <p>
          四板块共用 <code>core</code> 数据契约，各自拥有独立路由、服务层与 schema；听力板块当前为 MVP，其余为阶段 2 骨架。
        </p>
      </footer>
    </div>
  );
}
