import { getSlotModules } from "./registry";
import type { SlotId } from "./types";

interface Props {
  id: SlotId;
  className?: string;
}

export function Slot({ id, className }: Props) {
  const entries = getSlotModules(id);
  if (entries.length === 0) return null;
  return (
    <div className={className ? `module-slot ${className}` : "module-slot"} data-slot={id}>
      {entries.map(({ module, slot }) => {
        const Component = slot.component;
        return (
          <div key={module.id} className="module-slot-item" data-module={module.id}>
            <Component module={module} />
          </div>
        );
      })}
    </div>
  );
}
