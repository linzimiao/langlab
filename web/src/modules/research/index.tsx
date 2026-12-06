import type { ModuleComponentProps, ModuleDefinition } from "../../core/modules/types";
import { ResearchPage } from "../../features/research/ResearchPage";

function ResearchModulePage({ module }: ModuleComponentProps) {
  return <ResearchPage module={module} />;
}

export const researchModule: ModuleDefinition = {
  id: "research",
  version: "0.4.0",
  kind: "support",
  status: "mvp",
  nav: { label: "研究", english: "Research", order: 70 },
  requires: [],
  Component: ResearchModulePage,
};
