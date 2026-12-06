import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import schemaJson from "../../../../contracts/subtitles/render-document.v1.json";
import { SubtitleRenderer } from "./SubtitleRenderer";
import {
  activateToken,
  buildReadingDemoDocuments,
  defaultCollapsedGroups,
  defaultLayerState,
  documentSentences,
  validateRenderDocument,
  visibleEntries,
} from "./document";
import type { RenderDocument } from "./types";

const documents = buildReadingDemoDocuments();

describe("RenderDocument contract", () => {
  it("keeps the JSON Schema and the TypeScript contract on 1.0.0", () => {
    const schema = schemaJson as unknown as {
      properties: { contract_version: { const: string } };
      required: string[];
      $defs: { layer: { properties: { id: { enum: string[] } } } };
    };
    expect(schema.properties.contract_version.const).toBe("1.0.0");
    expect(schema.required).toEqual(
      expect.arrayContaining(["contract_version", "tokens", "fold_groups", "layers", "source_module"]),
    );
    expect(schema.$defs.layer.properties.id.enum).toHaveLength(7);
  });

  it("validates each reading demo layer", () => {
    expect(Object.keys(documents)).toEqual(["faithful", "clean", "rewritten"]);
    for (const doc of Object.values(documents)) {
      expect(validateRenderDocument(doc)).toEqual([]);
    }
  });

  it("has deterministic sentences and anchors", () => {
    const sentences = documentSentences(documents.faithful);
    expect(sentences.map((sentence) => sentence.id)).toEqual(["rd-s1", "rd-s2", "rd-s3"]);
    const first = documents.faithful.tokens[0];
    expect(first.anchor.segment_id).toBe(documents.faithful.source_id);
    expect(first.start_ms).toBeLessThan(first.end_ms);
  });
});

describe("folding", () => {
  it("collapses fillers to a marker and hides members", () => {
    const collapsed = defaultCollapsedGroups(documents.clean);
    const entries = visibleEntries(documents.clean, { collapsedGroups: collapsed });
    const markers = entries.filter((entry) => entry.kind === "fold");
    expect(markers.length).toBeGreaterThanOrEqual(2);
    expect(markers.some((entry) => entry.kind === "fold" && entry.group.label === "填充词")).toBe(true);
    expect(entries.some((entry) => entry.kind === "token" && entry.token.id === "rd-s1-t01")).toBe(false);
  });

  it("expands fillers back into the token stream", () => {
    const entries = visibleEntries(documents.clean, { collapsedGroups: [] });
    expect(entries.some((entry) => entry.kind === "token" && entry.token.id === "rd-s1-t01")).toBe(true);
  });

  it("collapses contractions to their expanded text", () => {
    const collapsed = defaultCollapsedGroups(documents.clean);
    const entries = visibleEntries(documents.clean, { collapsedGroups: collapsed });
    const contraction = entries.find(
      (entry) => entry.kind === "token" && entry.group?.kind === "contraction",
    );
    expect(contraction?.kind).toBe("token");
    if (contraction?.kind === "token") expect(contraction.text).toBe("It is");
  });
});

describe("token interaction", () => {
  it("runs seek and anchor callbacks for the same token exactly once", () => {
    const token = documents.faithful.tokens[4];
    const onTokenClick = vi.fn();
    const onAnchorClick = vi.fn();
    activateToken(token, { onTokenClick, onAnchorClick });
    expect(onTokenClick).toHaveBeenCalledTimes(1);
    expect(onAnchorClick).toHaveBeenCalledTimes(1);
    expect(onTokenClick).toHaveBeenCalledWith(token);
    expect(onAnchorClick).toHaveBeenCalledWith(token);
  });
});

describe("SubtitleRenderer", () => {
  it("renders all seven visual encodings from data attributes", () => {
    const markup = renderToStaticMarkup(
      <SubtitleRenderer
        document={documents.faithful}
        layers={defaultLayerState(documents.faithful)}
        collapsedGroups={[]}
      />,
    );
    expect(markup).toContain('data-contract="1.0.0"');
    expect(markup).toContain('data-tone="fall"');
    expect(markup).toContain('data-stress="primary"');
    expect(markup).toContain('data-pause="420"');
    expect(markup).toContain('data-filler="true"');
    expect(markup).toContain('data-repair="true"');
    expect(markup).toContain('data-linking="weak"');
    expect(markup).toContain('data-depth="2"');
  });

  it("renders fold chips instead of folded filler tokens", () => {
    const markup = renderToStaticMarkup(
      <SubtitleRenderer
        document={documents.clean}
        collapsedGroups={defaultCollapsedGroups(documents.clean)}
      />,
    );
    expect(markup).toContain("sr-fold-chip");
    expect(markup).toContain("＋填充词");
    expect(markup).not.toContain(">Um,<");
  });

  it("rejects a document with a different contract version", () => {
    const future = { ...documents.faithful, contract_version: "2.0.0" } as unknown as RenderDocument;
    const markup = renderToStaticMarkup(<SubtitleRenderer document={future} />);
    expect(markup).toContain("字幕契约版本不兼容");
  });
});
