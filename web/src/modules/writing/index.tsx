import type { ModuleComponentProps, ModuleDefinition } from "../../core/modules/types";
import { WritingPage } from "../../features/writing/WritingPage";

function WritingModulePage({ capability }: ModuleComponentProps) {
  return <WritingPage capability={capability} />;
}

export const writingModule: ModuleDefinition = {
  id: "writing",
  version: "0.3.0",
  kind: "learning",
  status: "skeleton",
  nav: { label: "写作", english: "Writing", order: 40 },
  requires: ["listening"],
  Component: WritingModulePage,
};
