// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DetailsDrawer } from "./DetailsDrawer";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement | null = null;
let root: Root | null = null;

function render(open: boolean, onClose = vi.fn()) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() =>
    root!.render(
      <DetailsDrawer open={open} title="第 1 句" onClose={onClose}>
        <p>详情内容</p>
      </DetailsDrawer>,
    ),
  );
  return onClose;
}

afterEach(() => {
  if (root) act(() => root?.unmount());
  root = null;
  container?.remove();
  container = null;
});

describe("DetailsDrawer", () => {
  it("renders nothing while closed", () => {
    render(false);
    expect(container?.querySelector("[data-testid=details-drawer]")).toBeNull();
  });

  it("renders an accessible dialog and closes on Escape", () => {
    const onClose = render(true);
    const drawer = container?.querySelector("[data-testid=details-drawer]");
    expect(drawer?.getAttribute("role")).toBe("dialog");
    expect(drawer?.textContent).toContain("详情内容");
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("closes from the backdrop", () => {
    const onClose = render(true);
    act(() => container?.querySelector<HTMLButtonElement>(".details-backdrop")?.click());
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
