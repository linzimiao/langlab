#!/usr/bin/env node
/* Online/offline check for the T translation toggle and viewer-state memory.
 *
 * A fresh viewer starts with translation off. Pressing T reveals the current
 * sentence translation, the viewer state remembers the flag, and a reload with
 * the same viewer renders the translation again without pressing T.
 */
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const ONLINE = process.env.WB_ONLINE === "1";
const BASE = process.env.WB_BASE || "http://127.0.0.1:5190";
const API = process.env.WB_API || "http://127.0.0.1:8020";
const OUT =
  process.env.WB_OUT ||
  "/data/shared/langlab/artifacts/cut-2-2026-12-12/audit-2.1/translation";
const MATERIAL = process.env.WB_MATERIAL || "";

fs.mkdirSync(OUT, { recursive: true });

const results = [];
function check(name, pass, detail) {
  results.push({ name, pass: Boolean(pass), detail });
  console.log(`${pass ? "PASS" : "FAIL"} ${name}${detail ? ` — ${detail}` : ""}`);
}

function normalize(value) {
  return String(value ?? "").replace(/\s+/g, " ").trim();
}

async function api(pathname) {
  const response = await fetch(`${API}${pathname}`);
  if (!response.ok) throw new Error(`${pathname} ${response.status}`);
  return response.json();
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

const materials = await api("/api/workbench/materials");
const material = MATERIAL
  ? materials.find((item) => item.id === MATERIAL)
  : materials.find((item) => String(item.title).includes("完整版")) ?? materials[0];
if (!material) throw new Error(`material ${MATERIAL || "(full)"} not found`);

const transcript = await api(`/api/workbench/materials/${material.id}/transcript`);
const sentences = new Map(transcript.sentences.map((sentence) => [sentence.uid, sentence]));

async function currentState(page) {
  return page.evaluate(() => {
    const debug = window.__wbDebug ?? {};
    const status = document.querySelector("[data-wb='translation-status']");
    const translation = document.querySelector("[data-wb='caption-translation']");
    return {
      currentSentenceUid: debug.currentSentenceUid ?? null,
      showTranslation: Boolean(debug.showTranslation),
      statusState: status?.getAttribute("data-state") ?? null,
      translationText: translation?.textContent ?? null,
    };
  });
}

async function waitForSentence(page) {
  await page.waitForFunction(
    () => Boolean(window.__wbDebug?.currentSentenceUid),
    { timeout: 30000 },
  );
  await page.waitForTimeout(300);
}

const viewer = crypto.randomUUID();
const url = `${BASE}/workbench?viewer=${viewer}&material=${material.id}`;
const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
const page = await context.newPage();
const consoleErrors = [];
page.on("console", (message) => {
  if (message.type() === "error") consoleErrors.push(message.text());
});
page.on("pageerror", (error) => consoleErrors.push(error.message));

try {
  await installRoutes(page);
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await page.waitForSelector("[data-wb='stage-captions']", { timeout: 30000 });
  await waitForSentence(page);
  await page.evaluate(() => document.activeElement?.blur?.());

  const initial = await currentState(page);
  const initialSentence = sentences.get(initial.currentSentenceUid);
  check("fresh viewer starts with translation off", !initial.showTranslation && initial.statusState === "off", `state=${initial.statusState}`);
  check("caption translation hidden while off", initial.translationText === null);

  await page.keyboard.press("t");
  await page.waitForFunction(
    () => Boolean(document.querySelector("[data-wb='caption-translation']")),
    { timeout: 8000 },
  );
  const enabled = await currentState(page);
  const enabledSentence = sentences.get(enabled.currentSentenceUid) ?? initialSentence;
  const expected = normalize(enabledSentence?.translationZh);
  check("T enables translation", enabled.showTranslation && enabled.statusState === "on", `state=${enabled.statusState}`);
  check(
    "caption translation matches current sentence",
    expected.length > 0 && normalize(enabled.translationText) === expected,
    `${JSON.stringify(normalize(enabled.translationText))} expected ${JSON.stringify(expected)}`,
  );
  await page.screenshot({ path: path.join(OUT, "translation-on.png") });

  await page.waitForTimeout(3200);
  const saved = await api(`/api/workbench/materials/${material.id}/viewer-state?viewerId=${viewer}`);
  check(
    "viewer state remembers T",
    saved.saved === true && saved.state?.showTranslation === true,
    `saved=${saved.saved} showTranslation=${saved.state?.showTranslation}`,
  );

  await page.reload({ waitUntil: "domcontentloaded" });
  await page.waitForSelector("[data-wb='stage-captions']", { timeout: 30000 });
  await waitForSentence(page);
  await page.waitForFunction(
    () => Boolean(document.querySelector("[data-wb='caption-translation']")),
    { timeout: 8000 },
  );
  const reloaded = await currentState(page);
  const reloadedSentence = sentences.get(reloaded.currentSentenceUid);
  const reloadedExpected = normalize(reloadedSentence?.translationZh);
  check("reload restores T from memory", reloaded.showTranslation && reloaded.statusState === "on", `state=${reloaded.statusState}`);
  check(
    "reloaded caption translation matches current sentence",
    reloadedExpected.length > 0 && normalize(reloaded.translationText) === reloadedExpected,
    `${JSON.stringify(normalize(reloaded.translationText))} expected ${JSON.stringify(reloadedExpected)}`,
  );
  await page.screenshot({ path: path.join(OUT, "translation-reloaded.png") });

  await page.keyboard.press("t");
  await page.waitForFunction(
    () => !document.querySelector("[data-wb='caption-translation']"),
    { timeout: 8000 },
  );
  const disabled = await currentState(page);
  check("T hides translation again", !disabled.showTranslation && disabled.statusState === "off", `state=${disabled.statusState}`);

  check("no console or page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" | "));
} finally {
  await page.unrouteAll({ behavior: "ignoreErrors" }).catch(() => undefined);
  await context.close();
  await browser.close();
}

const failed = results.filter((item) => !item.pass);
fs.writeFileSync(
  path.join(OUT, "translation-results.json"),
  JSON.stringify(
    {
      capturedAt: new Date().toISOString(),
      base: BASE,
      online: ONLINE,
      materialId: material.id,
      viewer,
      results,
      failed: failed.length,
    },
    null,
    2,
  ),
);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
if (failed.length) process.exitCode = 1;
