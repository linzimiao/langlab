import type { ModuleDefinition } from "../../core/modules/types";
import { LanguageSettingsPage } from "../../features/language/LanguageSettingsPage";

export const languageModule: ModuleDefinition = {
  id: "language",
  version: "0.7.0",
  kind: "support",
  status: "mvp",
  nav: { label: "语言", english: "Language", order: 80 },
  requires: [],
  Component: LanguageSettingsPage,
};
