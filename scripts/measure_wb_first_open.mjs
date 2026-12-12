#!/usr/bin/env node
/* Measure workbench first-open time, cold vs warm, and media-download pressure.
 *
 * Ready time = navigation start until flow tokens are loaded and the first
 * flow sentence is rendered. Cold runs use a fresh browser context (empty HTTP
 * cache); warm runs reload the same context. A third control group aborts the
 * 926 MB mp4 so the data/UI path can be compared without media competition.
 */
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const BASE = process.env.WB_BASE || "http://43.128.39.133";
const API = process.env.WB_API || BASE;
const MATERIAL =
  process.env.WB_MATERIAL || "d9987643-59a9-5608-b225-c6f3aedf3378";
const OUT =
  process.env.WB_OUT ||
  "/data/shared/langlab/artifacts/cut-2-2026-12-12/audit-2.1/first-open";
const RUNS = Number(process.env.WB_RUNS || 3);
const BLOCK_MEDIA = process.env.WB_BLOCK_MEDIA !== "0";
const OBSERVE_MS = Number(process.env.WB_OBSERVE_MS || 5000);

fs.mkdirSync(OUT, { recursive: true });

const MEDIA_RE = /\.(mp4|mp3|m4a|webm)(\?|$)/i;

function median(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2
    ? sorted[middle]
    : (sorted[middle - 1] + sorted[middle]) / 2;
}

function interval(values) {
  return { min: Math.min(...values), max: Math.max(...values) };
}

function summarize(runs) {
  const ready = runs.map((run) => run.readyMs);
  return {
    runs: runs.length,
    readyMs: ready,
    medianMs: median(ready),
    intervalMs: interval(ready),
    domContentLoadedMs: runs.map((run) => run.domContentLoadedMs),
    loadEventMs: runs.map((run) => run.loadEventMs),
    mediaBytesAtReady: runs.map((run) => run.mediaBytesAtReady),
    mediaBytesDuringObserve: runs.map((run) => run.mediaBytesDuringObserve),
    mediaRequests: runs.map((run) => run.mediaRequests.length),
  };
}

async function api(pathname) {
  const response = await fetch(`${API}${pathname}`);
  if (!response.ok) throw new Error(`${pathname} ${response.status}`);
  return response.json();
}

await api(`/api/workbench/materials/${MATERIAL}/transcript`);

async function measure({ label, context, page, blockMedia }) {
  let mediaBytes = 0;
  let mediaBytesAtReady = 0;
  const mediaRequests = new Map();
  let blocked = 0;

  if (blockMedia) {
    await page.route("**/*.mp4", (route) => {
      blocked += 1;
      return route.abort();
    });
  }

  const cdp = await context.newCDPSession(page);
  await cdp.send("Network.enable");
  cdp.on("Network.requestWillBeSent", (event) => {
    if (!MEDIA_RE.test(event.request.url)) return;
    const item = {
      id: event.requestId,
      url: event.request.url,
      range: event.request.headers.Range ?? event.request.headers.range ?? null,
      startedAt: Date.now(),
      status: null,
      contentRange: null,
      finishedAt: null,
      bytes: 0,
    };
    mediaRequests.set(event.requestId, item);
  });
  cdp.on("Network.responseReceived", (event) => {
    const item = mediaRequests.get(event.requestId);
    if (!item) return;
    item.status = event.response.status;
    item.contentRange =
      event.response.headers["content-range"] ??
      event.response.headers["Content-Range"] ??
      null;
  });
  cdp.on("Network.dataReceived", (event) => {
    const item = mediaRequests.get(event.requestId);
    if (!item) return;
    item.bytes += event.dataLength;
    mediaBytes += event.dataLength;
  });
  cdp.on("Network.loadingFinished", (event) => {
    const item = mediaRequests.get(event.requestId);
    if (!item) return;
    item.finishedAt = Date.now();
    item.encodedDataLength = event.encodedDataLength;
  });

  const viewer = crypto.randomUUID();
  const navigationStart = Date.now();
  await page.goto(
    `${BASE}/workbench?viewer=${viewer}&material=${MATERIAL}`,
    { waitUntil: "domcontentloaded" },
  );
  await page.waitForSelector("[data-wb='flow']", { timeout: 60000 });
  await page.waitForFunction(
    () =>
      (window.__wbDebug?.stats?.tokens ?? 0) > 0 &&
      Boolean(document.querySelector("[data-wb='flow-sentence']")),
    { timeout: 60000 },
  );
  const readyMs = await page.evaluate(() => performance.now());
  const readyAt = Date.now();
  mediaBytesAtReady = mediaBytes;
  const apiResources = await page.evaluate(() =>
    performance
      .getEntriesByType("resource")
      .filter((entry) => entry.name.includes("/api/workbench/"))
      .map((entry) => ({
        name: entry.name.replace(location.origin, ""),
        startMs: Math.round(entry.startTime),
        durationMs: Math.round(entry.duration),
        transferSize: entry.transferSize,
      })),
  );
  await page.waitForTimeout(OBSERVE_MS);
  const observedBytes = mediaBytes - mediaBytesAtReady;
  const navigation = await page.evaluate(() => {
    const entry = performance.getEntriesByType("navigation")[0];
    return {
      domContentLoadedMs: entry?.domContentLoadedEventEnd ?? null,
      loadEventMs: entry?.loadEventEnd ?? null,
      responseEndMs: entry?.responseEnd ?? null,
    };
  });

  const requests = [...mediaRequests.values()];
  const run = {
    label,
    readyMs,
    readyWallMs: readyAt - navigationStart,
    ...navigation,
    blockedMediaRequests: blocked,
    mediaBytesAtReady,
    mediaBytesDuringObserve: observedBytes,
    mediaBytesTotal: mediaBytes,
    observeMs: OBSERVE_MS,
    mediaRequests: requests,
    apiResources,
  };
  console.log(
    `${label}: ready=${readyMs.toFixed(0)}ms dcl=${run.domContentLoadedMs?.toFixed(0)}ms mediaAtReady=${(mediaBytesAtReady / 1e6).toFixed(2)}MB media+${(observedBytes / 1e6).toFixed(1)}MB/${OBSERVE_MS}ms requests=${requests.length} blocked=${blocked}`,
  );
  await page.unrouteAll({ behavior: "ignoreErrors" }).catch(() => undefined);
  await cdp.detach().catch(() => undefined);
  return run;
}

const browser = await chromium.launch();
const coldRuns = [];
const warmRuns = [];
const blockedRuns = [];

for (let index = 0; index < RUNS; index += 1) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await context.newPage();
  coldRuns.push(await measure({ label: `cold-${index + 1}`, context, page, blockMedia: false }));
  warmRuns.push(await measure({ label: `warm-${index + 1}`, context, page, blockMedia: false }));
  await context.close();
}

if (BLOCK_MEDIA) {
  for (let index = 0; index < RUNS; index += 1) {
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const page = await context.newPage();
    blockedRuns.push(
      await measure({ label: `media-blocked-${index + 1}`, context, page, blockMedia: true }),
    );
    await context.close();
  }
}

await browser.close();

const summary = {
  cold: summarize(coldRuns),
  warm: summarize(warmRuns),
  ...(BLOCK_MEDIA ? { mediaBlocked: summarize(blockedRuns) } : {}),
};
const report = {
  capturedAt: new Date().toISOString(),
  base: BASE,
  materialId: MATERIAL,
  metric: "navigation start to flow tokens loaded and first flow sentence rendered",
  cold: coldRuns,
  warm: warmRuns,
  mediaBlocked: blockedRuns,
  summary,
};
fs.writeFileSync(
  path.join(OUT, "first-open-results.json"),
  JSON.stringify(report, null, 2),
);

console.log("\nSummary");
console.log(
  `cold median=${summary.cold.medianMs.toFixed(0)}ms interval=${summary.cold.intervalMs.min.toFixed(0)}-${summary.cold.intervalMs.max.toFixed(0)}ms`,
);
console.log(
  `warm median=${summary.warm.medianMs.toFixed(0)}ms interval=${summary.warm.intervalMs.min.toFixed(0)}-${summary.warm.intervalMs.max.toFixed(0)}ms`,
);
if (summary.mediaBlocked) {
  console.log(
    `media-blocked median=${summary.mediaBlocked.medianMs.toFixed(0)}ms interval=${summary.mediaBlocked.intervalMs.min.toFixed(0)}-${summary.mediaBlocked.intervalMs.max.toFixed(0)}ms`,
  );
}
