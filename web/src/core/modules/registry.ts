import type { ModuleDefinition, ModuleId, SlotDefinition, SlotId } from "./types";

const registry = new Map<ModuleId, ModuleDefinition>();

export function registerModule(module: ModuleDefinition): void {
  if (registry.has(module.id)) throw new Error(`module already registered: ${module.id}`);
  registry.set(module.id, module);
}

export function registerModules(modules: ModuleDefinition[]): void {
  modules.forEach(registerModule);
}

export function resetRegistry(): void {
  registry.clear();
}

export function getModules(): ModuleDefinition[] {
  return Array.from(registry.values()).sort((a, b) => a.nav.order - b.nav.order || a.id.localeCompare(b.id));
}

export function getModule(id: string): ModuleDefinition | undefined {
  return registry.get(id as ModuleId);
}

export interface SlotEntry {
  module: ModuleDefinition;
  slot: SlotDefinition;
}

export function getSlotModules(slotId: SlotId): SlotEntry[] {
  return getModules()
    .flatMap((module) =>
      (module.slots ?? []).filter((slot) => slot.id === slotId).map((slot) => ({ module, slot })),
    )
    .sort((a, b) => (a.slot.priority ?? 100) - (b.slot.priority ?? 100) || a.module.id.localeCompare(b.module.id));
}

export function validateRegistry(): string[] {
  const ids = new Set(registry.keys());
  const issues: string[] = [];
  for (const module of registry.values()) {
    for (const dependency of module.requires) {
      if (!ids.has(dependency)) issues.push(`${module.id} requires missing module ${dependency}`);
    }
  }
  return issues;
}
