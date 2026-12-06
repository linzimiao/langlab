import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { LanguageProvider, interpolate, useLanguage } from "./i18n";
import { getModules, registerModules, resetRegistry } from "./modules/registry";
import { languageModule } from "../modules/language";

function Probe() {
  const {
    language,
    baseLanguage,
    targetLanguage,
    explanationLanguage,
    contentLanguage,
    t,
    format,
  } = useLanguage();
  return (
    <span>
      {[
        language,
        baseLanguage,
        targetLanguage,
        explanationLanguage,
        contentLanguage,
        t("nav.language"),
        t("missing.demo", "fallback"),
        format("app.module_count", { count: 4 }),
      ].join("|")}
    </span>
  );
}

describe("language foundation i18n", () => {
  it("interpolates named placeholders and keeps unknown ones", () => {
    expect(interpolate("{count} 个模块", { count: 3 })).toBe("3 个模块");
    expect(interpolate("{missing} 保持", {})).toBe("{missing} 保持");
  });

  it("exposes the zh default settings and bootstrap fallbacks", () => {
    const markup = renderToStaticMarkup(
      <LanguageProvider>
        <Probe />
      </LanguageProvider>,
    );
    expect(markup).toContain("zh|zh|en|zh|en|语言|fallback|4 模块 · 本地演示");
  });

  it("registers the language settings module without module code changes", () => {
    resetRegistry();
    registerModules([languageModule]);
    const modules = getModules();
    expect(modules.map((module) => module.id)).toEqual(["language"]);
    expect(modules[0].nav.order).toBe(80);
    expect(modules[0].nav.english).toBe("Language");
    expect(modules[0].kind).toBe("support");
    expect(modules[0].requires).toEqual([]);
    resetRegistry();
  });
});
