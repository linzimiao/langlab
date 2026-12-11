import { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { LanguageProvider } from "./core/i18n";
import "./core/styles.css";
import "./core/v03.css";

const WorkbenchPage = lazy(() =>
  import("./features/workbench/WorkbenchPage").then((module) => ({ default: module.WorkbenchPage })),
);
const AppShell = lazy(() =>
  import("./app/AppShell").then((module) => ({ default: module.AppShell })),
);

const root = document.getElementById("root");
if (!root) throw new Error("root element missing");
const isWorkbench = window.location.pathname.replace(/\/+$/, "").endsWith("/workbench");
createRoot(root).render(
  <Suspense
    fallback={
      <div className="boot-splash" role="status">
        <span className="boot-splash-mark" aria-hidden="true" />
        <p>正在打开 LangLab…</p>
      </div>
    }
  >
    {isWorkbench ? (
      <WorkbenchPage />
    ) : (
      <LanguageProvider>
        <AppShell />
      </LanguageProvider>
    )}
  </Suspense>,
);
