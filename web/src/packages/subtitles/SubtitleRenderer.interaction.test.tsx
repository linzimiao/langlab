// @vitest-environment jsdom
import { act, type ReactElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SubtitleRenderer } from "./SubtitleRenderer";
import { buildReadingDemoDocuments, defaultCollapsedGroups } from "./document";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const documents = buildReadingDemoDocuments();

let container: HTMLDivElement | null = null;
let root: Root | null = null;

function render(element: ReactElement) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => root!.render(element));
  return container;
}

afterEach(() => {
  if (root) act(() => root?.unmount());
  root = null;
  container?.remove();
  container = null;
});

describe("SubtitleRenderer seek interactions", () => {
  it("seeks to a folded group from its jump button", () => {
    const onFoldSeek = vi.fn();
    const scope = render(
      <SubtitleRenderer
        document={documents.clean}
        collapsedGroups={defaultCollapsedGroups(documents.clean)}
        onFoldSeek={onFoldSeek}
      />,
    );

    const seekButtons = scope.querySelectorAll<HTMLButtonElement>(".sr-fold-seek");
    expect(seekButtons.length).toBeGreaterThan(0);
    act(() => seekButtons[0].click());

    expect(onFoldSeek).toHaveBeenCalledTimes(1);
    const group = onFoldSeek.mock.calls[0][0] as { id: string; label: string };
    expect(documents.clean.fold_groups.some((candidate) => candidate.id === group.id)).toBe(true);
    expect(group.label.length).toBeGreaterThan(0);
  });

  it("omits the jump button when no seek handler is wired", () => {
    const scope = render(
      <SubtitleRenderer document={documents.clean} collapsedGroups={defaultCollapsedGroups(documents.clean)} />,
    );
    expect(scope.querySelector(".sr-fold-seek")).toBeNull();
    expect(scope.querySelector(".sr-fold-chip")).not.toBeNull();
  });

  it("offers a jump button next to expanded fold handles", () => {
    const onFoldSeek = vi.fn();
    const scope = render(<SubtitleRenderer document={documents.faithful} onFoldSeek={onFoldSeek} />);

    const mini = scope.querySelector<HTMLButtonElement>(".sr-fold-mini");
    if (!mini) throw new Error("missing fold handle");
    const seek = mini.parentElement?.querySelector<HTMLButtonElement>(".sr-fold-seek");
    if (!seek) throw new Error("missing fold jump next to handle");
    act(() => seek.click());
    expect(onFoldSeek).toHaveBeenCalledTimes(1);
    expect(onFoldSeek.mock.calls[0][0].leader_token_id).toBe(mini.closest(".sr-token-wrap")?.querySelector(".sr-token")?.getAttribute("data-token"));
  });

  it("passes the clicked token to the shared activation rule", () => {
    const onTokenClick = vi.fn();
    const scope = render(<SubtitleRenderer document={documents.faithful} onTokenClick={onTokenClick} />);

    const token = scope.querySelector<HTMLButtonElement>(".sr-token");
    if (!token) throw new Error("missing token");
    act(() => token.click());

    expect(onTokenClick).toHaveBeenCalledTimes(1);
    expect(onTokenClick.mock.calls[0][0].id).toBe(token.dataset.token);
  });
});
