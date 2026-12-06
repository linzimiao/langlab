import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { GuidanceAnchorButton } from "./GuidanceAnchorButton";
import { GuidanceProvider } from "./GuidanceProvider";
import { GuidanceSidebar } from "./GuidanceSidebar";
import { guidanceModule } from "../../modules/guidance";

describe("guidance MVP surface", () => {
  it("registers guidance as an MVP support module", () => {
    expect(guidanceModule.id).toBe("guidance");
    expect(guidanceModule.version).toBe("0.5.0");
    expect(guidanceModule.status).toBe("mvp");
    expect(guidanceModule.requires).toContain("listening");
    expect(guidanceModule.slots).toBeUndefined();
  });

  it("renders the guidance workbench with the knowledge browser", () => {
    const markup = renderToStaticMarkup(<guidanceModule.Component module={guidanceModule} />);
    expect(markup).toContain("先看全局，再懂锚点，最后查词源");
    expect(markup).toContain("知识库浏览器");
    expect(markup).toContain("规则合成 · 不接云端 LLM");
    expect(markup).toContain("guidance-knowledge-base");
  });

  it("renders a persistent guidance rail with three layers", () => {
    const markup = renderToStaticMarkup(
      <GuidanceProvider>
        <GuidanceSidebar />
      </GuidanceProvider>,
    );
    expect(markup).toContain('data-testid="guidance-sidebar"');
    expect(markup).toContain("现在怎么练");
    expect(markup).toContain("打开听力、阅读、口语或写作页后");
  });

  it("renders an inline anchor button inside the provider", () => {
    const markup = renderToStaticMarkup(
      <GuidanceProvider>
        <GuidanceAnchorButton
          anchor={{ type: "sentence", id: "utterance-9", text: "commitment", ordinal: 9 }}
        />
      </GuidanceProvider>,
    );
    expect(markup).toContain('data-testid="guidance-anchor"');
    expect(markup).toContain("问引导");
  });
});
