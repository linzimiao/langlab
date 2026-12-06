import type { ModuleDefinition } from "../../core/modules/types";
import { ListeningPage } from "./ListeningPage";

export const listeningModule: ModuleDefinition = {
  id: "listening",
  version: "0.3.0",
  kind: "learning",
  status: "mvp",
  nav: { label: "听力", english: "Listening", order: 10 },
  requires: [],
  Component: ListeningPage,
};
