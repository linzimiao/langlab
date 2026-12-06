import type { ModuleComponentProps, ModuleDefinition } from "../../core/modules/types";
import { ReadingPage } from "../../features/reading/ReadingPage";

function ReadingModulePage({ capability }: ModuleComponentProps) {
  return <ReadingPage capability={capability} />;
}

export const readingModule: ModuleDefinition = {
  id: "reading",
  version: "0.3.0",
  kind: "learning",
  status: "skeleton",
  nav: { label: "阅读", english: "Reading", order: 30 },
  requires: ["listening"],
  Component: ReadingModulePage,
};
