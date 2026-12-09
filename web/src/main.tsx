import { createRoot } from "react-dom/client";
import { AppShell } from "./app/AppShell";
import { LanguageProvider } from "./core/i18n";
import { registerModules } from "./core/modules/registry";
import { guidanceModule } from "./modules/guidance";
import { languageModule } from "./modules/language";
import { listeningModule } from "./modules/listening";
import { readingModule } from "./modules/reading";
import { researchModule } from "./modules/research";
import { speakingModule } from "./modules/speaking";
import { subtitlesModule } from "./modules/subtitles";
import { writingModule } from "./modules/writing";
import { WorkbenchPage } from "./features/workbench/WorkbenchPage";
import "./core/styles.css";
import "./core/v03.css";
import "./features/guidance/guidance.css";
import "./features/writing/writing.css";
import "./features/language/language.css";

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

const root = document.getElementById("root");
if (!root) throw new Error("root element missing");
const isWorkbench = window.location.pathname.replace(/\/+$/, "").endsWith("/workbench");
createRoot(root).render(
  isWorkbench ? (
    <WorkbenchPage />
  ) : (
    <LanguageProvider>
      <AppShell />
    </LanguageProvider>
  ),
);
