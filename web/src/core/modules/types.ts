import type { ComponentType } from "react";
import type { Capability } from "../types";

export type ModuleId =
  | "listening"
  | "speaking"
  | "reading"
  | "writing"
  | "guidance"
  | "subtitles"
  | "research"
  | "language";

export type ModuleKind = "learning" | "support";
export type ModuleStatus = "mvp" | "skeleton" | "placeholder";

export type SlotId =
  | "app.shell.aside"
  | "transcript.renderer"
  | "reading.margin"
  | "speaking.practice.panel"
  | "writing.editor.toolbar"
  | "output.composer.sidebar"
  | "settings.language"
  | "guidance.panel";

export interface ModuleNav {
  label: string;
  english: string;
  order: number;
}

export interface ModuleComponentProps {
  module: ModuleDefinition;
  capability?: Capability;
}

export interface SlotComponentProps {
  module: ModuleDefinition;
}

export interface SlotDefinition {
  id: SlotId;
  component: ComponentType<SlotComponentProps>;
  priority?: number;
}

export interface ModuleDefinition {
  id: ModuleId;
  version: string;
  kind: ModuleKind;
  status: ModuleStatus;
  nav: ModuleNav;
  requires: ModuleId[];
  Component: ComponentType<ModuleComponentProps>;
  slots?: SlotDefinition[];
}

export interface ModuleManifestItem {
  id: ModuleId;
  version: string;
  kind: ModuleKind;
  status: ModuleStatus;
  api_prefix: string;
  requires: ModuleId[];
  requires_ports: string[];
  enabled: boolean;
  degraded: boolean;
  missing: string[];
  contract_version: string;
  capabilities_url: string | null;
}

export interface ModuleManifest {
  contract_version: string;
  modules: ModuleManifestItem[];
}
