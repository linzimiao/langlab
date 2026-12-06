import type { ModuleComponentProps, ModuleDefinition } from "../../core/modules/types";
import { SpeakingPage } from "../../features/speaking/SpeakingPage";

function SpeakingModulePage({ capability }: ModuleComponentProps) {
  return <SpeakingPage capability={capability} />;
}

export const speakingModule: ModuleDefinition = {
  id: "speaking",
  version: "0.3.0",
  kind: "learning",
  status: "skeleton",
  nav: { label: "口语", english: "Speaking", order: 20 },
  requires: ["listening"],
  Component: SpeakingModulePage,
};
