#!/usr/bin/env node
/* Computed-style assertion for the workbench caption/flow typography.
 *
 * Desktop 1280x800 must resolve 24/26/28px, mobile 390x844 18/20/22px for
 * subtitle sizes 0/1/2. Both reading surfaces must cap the text at 42ch and the
 * desktop caption box must stay below the old 980px width.
 */
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const ONLINE = process.env.WB_ONLINE === "1";
const BASE = process.env.WB_BASE || "http://127.0.0.1:5190";
const API = process.env.WB_API || "http://127.0.0.1:8020";
const OUT =
  process.env.WB_OUT ||
  "/data/shared/langlab/artifacts/cut-2-2026-12-12/audit-2.1/typography";
const MATERIAL = process.env.WB_MATERIAL || "";

fs.mkdirSync(OUT, { recursive: true });

const results = [];
function check(name, pass, detail) {
  results.push({ name, pass: Boolean(pass), detail });
  console.log(`${pass ? "PASS" : "FAIL"} ${name}${detail ? ` — ${detail}` : ""}`);
}

function installRoutes(page) {
  if (ONLINE) return Promise.resolve();
  return Promise.all([
    page.route("**/api/**", async (route) => {
      const url = new URL(route.request().url());
      url.protocol = "http:";
      url.hostname = "127.0.0.1";
      url.port = "8020";
      await route.fulfill({ response: await route.fetch({ url: url.toString() }) });
    }),
    page.route("**/media/**", async (route) => {
      const url = new URL(route.request().url());
      await route.continue({ url: `${API}${url.pathname}` });
    }),
  ]);
}

async function readTypography(page) {
  return page.evaluate(() => {
    const measure = (selector) => {
      const element = document.querySelector(selector);
      if (!element) return null;
      const style = getComputedStyle(element);
      const fontSize = Number.parseFloat(style.fontSize);
      const maxWidth = style.maxWidth === "none" ? null : Number.parseFloat(style.maxWidth);
      const canvas = document.createElement("canvas");
      const context = canvas.getContext("2d");
      context.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
      const zeroWidth = context.measureText("0").width;
      return {
        fontSize,
        maxWidth,
        zeroWidth,
        expected42ch: zeroWidth * 42,
      };
    };
    const captionWrap = document.querySelector("[data-wb='stage-captions']");
    const flow = document.querySelector("[data-wb='flow']");
    return {
      rootSize: document.querySelector("[data-wb='root']")?.getAttribute("data-size"),
      captionText: measure(".wb-caption-text"),
      flowText: measure(".wb-flow-text"),
      captionWidth: captionWrap ? captionWrap.getBoundingClientRect().width : null,
      flowWidth: flow ? flow.getBoundingClientRect().width : null,
    };
  });
}

async function setSize(page, size) {
  await page.evaluate((target) => {
    const button = document.querySelector(`[data-wb='subtitle-size'][data-size='${target}']`);
    if (!button) throw new Error(`subtitle size button ${target} missing`);
    button.click();
  }, size);
  await page.waitForFunction(
    (target) => document.querySelector("[data-wb='root']")?.getAttribute("data-size") === String(target),
    size,
    { timeout: 5000 },
  );
  await page.waitForTimeout(120);
}

const materials = await (await fetch(`${API}/api/workbench/materials`)).json();
const material = MATERIAL ? materials.find((item) => item.id === MATERIAL) : materials[0];
if (!material) throw new Error(`material ${MATERIAL || "(first)"} not found`);

const expected = {
  desktop: [24, 26, 28],
  mobile: [18, 20, 22],
};
const viewports = [
  { name: "desktop", width: 1280, height: 800, mobile: false },
  { name: "mobile", width: 390, height: 844, mobile: true },
];

const browser = await chromium.launch();
const report = [];
for (const viewport of viewports) {
  const context = await browser.newContext({
    viewport: { width: viewport.width, height: viewport.height },
    isMobile: viewport.mobile,
    hasTouch: viewport.mobile,
  });
  const page = await context.newPage();
  await installRoutes(page);
  const viewer = crypto.randomUUID();
  try {
    await page.goto(
      `${BASE}/workbench?viewer=${viewer}&material=${material.id}`,
      { waitUntil: "domcontentloaded" },
    );
    await page.waitForSelector("[data-wb='flow-text'], .wb-flow-text", { timeout: 30000 });
    await page.waitForTimeout(1800);
    await page.click("[data-wb='debug-toggle']");
    await page.waitForSelector("[data-wb='debug-popover']", { timeout: 5000 });

    const levels = { flow: [], caption: [] };
    for (const surface of ["flow", "caption"]) {
      await page.click(`[data-wb='surface-option'][data-surface='${surface}']`);
      await page.waitForSelector(
        surface === "flow" ? "[data-wb='flow-text']" : ".wb-caption-text",
        { timeout: 10000 },
      );
      for (const size of [0, 1, 2]) {
        await setSize(page, size);
        levels[surface].push({ size, ...(await readTypography(page)) });
        await page.screenshot({
          path: path.join(OUT, `typography-${viewport.name}-${surface}-size${size}.png`),
          fullPage: false,
        });
      }
    }
    const captionSizes = levels.caption.map((level) => level.captionText?.fontSize);
    const flowSizes = levels.flow.map((level) => level.flowText?.fontSize);
    check(
      `${viewport.name} caption font-size`,
      JSON.stringify(captionSizes) === JSON.stringify(expected[viewport.name]),
      `${captionSizes.join("/")} expected ${expected[viewport.name].join("/")}`,
    );
    check(
      `${viewport.name} flow font-size`,
      JSON.stringify(flowSizes) === JSON.stringify(expected[viewport.name]),
      `${flowSizes.join("/")} expected ${expected[viewport.name].join("/")}`,
    );

    for (const [surface, surfaceLevels] of Object.entries(levels)) {
      const key = surface === "flow" ? "flowText" : "captionText";
      for (const level of surfaceLevels) {
        const value = level[key];
        check(
          `${viewport.name}/${surface}/size${level.size} max-width 42ch`,
          value !== null &&
            value.maxWidth !== null &&
            Math.abs(value.maxWidth - value.expected42ch) <= 1.5,
          value
            ? `max-width=${value.maxWidth?.toFixed(2)} 42ch=${value.expected42ch.toFixed(2)}`
            : "missing element",
        );
      }
    }

    const base = levels.caption[0];
    const baseFlow = levels.flow[0];
    check(
      `${viewport.name} caption box is not 980px`,
      base.captionWidth !== null &&
        base.captionWidth < 980 &&
        base.captionWidth <= (base.captionText?.expected42ch ?? 0) + 58,
      `width=${base.captionWidth?.toFixed(2)} box42ch=${base.captionText?.expected42ch.toFixed(2)}`,
    );
    check(
      `${viewport.name} flow box is not 980px`,
      baseFlow.flowWidth !== null &&
        baseFlow.flowWidth < 980 &&
        baseFlow.flowWidth <= (baseFlow.flowText?.expected42ch ?? 0) + 58,
      `width=${baseFlow.flowWidth?.toFixed(2)} box42ch=${baseFlow.flowText?.expected42ch.toFixed(2)}`,
    );

    await page.click("[data-wb='surface-option'][data-surface='flow']");
    await setSize(page, 0);
    await page.screenshot({
      path: path.join(OUT, `typography-${viewport.name}.png`),
      fullPage: false,
    });
    report.push({ viewport, levels });
  } finally {
    await page.unrouteAll({ behavior: "ignoreErrors" }).catch(() => undefined);
    await context.close();
  }
}
await browser.close();

const failed = results.filter((item) => !item.pass);
fs.writeFileSync(
  path.join(OUT, "typography-results.json"),
  JSON.stringify(
    {
      capturedAt: new Date().toISOString(),
      base: BASE,
      online: ONLINE,
      materialId: material.id,
      results,
      failed: failed.length,
      report,
    },
    null,
    2,
  ),
);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
if (failed.length) process.exitCode = 1;
