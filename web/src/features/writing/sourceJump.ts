import type { WritingItemType, WritingSourceModule } from "../../core/types";

export interface WritingJump {
  source_module: WritingSourceModule;
  content_item_id: string;
  anchor_id: string;
  start_ms?: number | null;
  end_ms?: number | null;
  text?: string;
  item_type?: WritingItemType;
  sentence_id?: string | null;
  target_unit_id?: string | null;
  requested_at: number;
}

const STORAGE_KEY = "langlab.writing.jump";

export function requestSourceJump(jump: Omit<WritingJump, "requested_at">): void {
  try {
    window.sessionStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ ...jump, requested_at: Date.now() }),
    );
  } catch {
    /* storage can be unavailable in private mode; the hash still navigates */
  }
}

export function readWritingJump(module?: WritingSourceModule): WritingJump | null {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as WritingJump;
    if (!parsed || !parsed.source_module || !parsed.content_item_id) return null;
    if (module && parsed.source_module !== module) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function clearWritingJump(): void {
  try {
    window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    /* ignore */
  }
}
