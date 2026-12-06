import { beforeEach, describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { Slot } from "./Slot";
import {
  getModule,
  getModules,
  getSlotModules,
  registerModule,
  registerModules,
  resetRegistry,
  validateRegistry,
} from "./registry";
import type { ModuleDefinition, ModuleId } from "./types";

function makeModule(id: ModuleId, order: number, requires: ModuleDefinition["requires"] = []): ModuleDefinition {
  return {
    id,
    version: "0.3.0",
    kind: id === "listening" ? "learning" : "support",
    status: "skeleton",
    nav: { label: id, english: id, order },
    requires,
    Component: () => null,
  };
}

describe("module registry", () => {
  beforeEach(() => resetRegistry());

  it("registers modules and exposes deterministic navigation order", () => {
    registerModules([makeModule("writing", 40), makeModule("listening", 10), makeModule("subtitles", 50)]);
    expect(getModules().map((module) => module.id)).toEqual(["listening", "writing", "subtitles"]);
    expect(getModule("writing")?.nav.order).toBe(40);
    expect(getModule("missing")).toBeUndefined();
  });

  it("rejects duplicate module ids", () => {
    registerModule(makeModule("listening", 10));
    expect(() => registerModule(makeModule("listening", 10))).toThrow(/already registered/);
  });

  it("reports missing module dependencies", () => {
    registerModule(makeModule("subtitles", 50, ["listening"]));
    expect(validateRegistry()).toEqual(["subtitles requires missing module listening"]);
  });

  it("orders slots by priority and module id", () => {
    registerModules([
      makeModule("subtitles", 50),
      { ...makeModule("reading", 30), slots: [{ id: "reading.margin", component: () => null, priority: 20 }] },
      { ...makeModule("writing", 40), slots: [{ id: "reading.margin", component: () => null, priority: 10 }] },
    ]);
    expect(getSlotModules("reading.margin").map((entry) => entry.module.id)).toEqual(["writing", "reading"]);
  });

  it("renders every registered slot component", () => {
    registerModule({
      ...makeModule("subtitles", 50),
      slots: [
        {
          id: "reading.margin",
          priority: 10,
          component: ({ module }) => <span data-testid={`slot-${module.id}`}>package</span>,
        },
      ],
    });
    const markup = renderToStaticMarkup(<Slot id="reading.margin" className="extra" />);
    expect(markup).toContain('data-slot="reading.margin"');
    expect(markup).toContain('data-module="subtitles"');
    expect(markup).toContain("package");
    expect(markup).toContain("module-slot extra");
  });

  it("renders nothing for a slot without contributors", () => {
    expect(renderToStaticMarkup(<Slot id="guidance.panel" />)).toBe("");
  });
});
