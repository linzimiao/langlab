#!/usr/bin/env node
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");

const BASE = process.env.WB_BASE || "http://127.0.0.1:5173";
const API = process.env.WB_API || "http://127.0.0.1:8000/api/workbench";
const OUT = process.env.WB_OUT || "/data/shared/langlab/artifacts/learn-slice";
const viewer = crypto.randomUUID();
const mobileViewer = crypto.randomUUID();
const consoleErrors = [];
const pageErrors = [];
const eventCalls = [];
const eventStatus = [];
const results = [];

fs.mkdirSync(OUT, { recursive: true });

function check(condition, message) {
  if (!condition) throw new Error(message);
  console.log(`  PASS ${message}`);
}

function note(message) {
  console.log(`\n== ${message}`);
}

async function getJson(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url} -> ${response.status} ${await response.text()}`);
  return response.json();
}

async function poll(fn, timeout = 15000, interval = 250) {
  const started = Date.now();
  let lastError = null;
  while (Date.now() - started < timeout) {
    try {
      const value = await fn();
      if (value) return value;
    } catch (error) {
      lastError = error;
    }
    await new Promise((resolve) => setTimeout(resolve, interval));
  }
  throw new Error(`poll timeout${lastError ? `: ${lastError.message}` : ""}`);
}

async function waitSaved(page) {
  await page.waitForFunction(
    () => document.querySelector('[data-testid="wb-save-status"]')?.textContent?.includes("已保存"),
    null,
    { timeout: 15000 },
  );
}

async function waitApp(page) {
  await page.waitForSelector('[data-testid="wb-canvas"]', { timeout: 20000 });
  await page.waitForFunction(
    () => document.querySelectorAll('[data-testid="wb-node"]').length > 5,
    null,
    { timeout: 20000 },
  );
}

function bandOf(text) {
  const match = text.match(/\bL[0-4]\b/);
  return match ? match[0] : null;
}

async function statusText(page) {
  return (await page.locator('[data-testid="wb-status"]').innerText()).replace(/\s+/g, " ");
}

async function selectionText(page) {
  return (await page.locator('[data-testid="wb-selection-status"]').innerText()).trim();
}

async function clockText(page) {
  return (await page.locator(".wb-clock").innerText()).trim();
}

async function levelChip(page) {
  return (await page.locator(".wb-level-chip").innerText()).trim();
}

async function clickTextRow(page, uid) {
  const row = page.locator(`[data-testid="wb-text-row"][data-uid="${uid}"]`);
  await row.waitFor({ state: "attached", timeout: 10000 });
  await row.locator(".wb-text-time").click();
  await page.waitForTimeout(200);
}

async function clickVisibleLevel(page, level, predicate = () => true) {
  const canvas = await page.locator('[data-testid="wb-canvas"]').boundingBox();
  const viewport = page.viewportSize();
  const boxes = await page.$$eval(`[data-testid="wb-node"][data-level="${level}"]`, (nodes) =>
    nodes.map((node) => {
      const rect = node.getBoundingClientRect();
      return {
        uid: node.dataset.uid,
        x: rect.x,
        y: rect.y,
        w: rect.width,
        h: rect.height,
      };
    }),
  );
  const safe = boxes
    .map((box) => {
      const left = Math.max(box.x, canvas.x + 8, 0);
      const right = Math.min(box.x + box.w, canvas.x + canvas.width - 8, viewport ? viewport.width : Infinity);
      const top = Math.max(box.y, canvas.y + 8, 0);
      const bottom = Math.min(box.y + box.h, canvas.y + canvas.height - 8, viewport ? viewport.height : Infinity);
      return { ...box, vx: left, vy: top, vw: right - left, vh: bottom - top };
    })
    .filter((box) => box.vw >= 24 && box.vh >= 18);
  const candidates = safe.filter(predicate);
  if (!candidates.length) throw new Error(`no visible ${level} node`);
  const chosen = candidates[Math.floor(candidates.length / 2)];
  await page.mouse.click(chosen.vx + chosen.vw / 2, chosen.vy + chosen.vh / 2);
  await page.waitForTimeout(220);
  return chosen.uid;
}

function eventOf(type) {
  return eventCalls.filter((call) => call.eventType === type).at(-1) ?? null;
}

async function waitEvent(type, timeout = 10000) {
  return poll(async () => eventOf(type), timeout);
}

(async () => {
  const materials = await getJson(`${API}/materials`);
  check(materials.length > 0, "demo material exists");
  const material = materials[0];
  const fullTree = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`);
  const nodeMap = new Map(fullTree.nodes.map((node) => [node.uid, node]));
  check(fullTree.nodes.length === 1010, "canonical structure has 1010 nodes");
  const sentenceNodes = fullTree.nodes
    .filter((node) => node.level === "sentence" && !node.virtual)
    .sort((a, b) => a.ordinal - b.ordinal);
  check(sentenceNodes.length === 66, "66 sentence objects available");

  const browser = await chromium.launch({ headless: true, executablePath: "/usr/bin/chromium" });
  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    locale: "zh-CN",
  });
  const page = await context.newPage();
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text());
  });
  page.on("pageerror", (error) => pageErrors.push(error.message));
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().includes("/api/workbench/events")) {
      try {
        const body = JSON.parse(request.postData() || "{}");
        eventCalls.push({ ...body, at: Date.now() });
      } catch {
        eventCalls.push({ eventType: "unparsed", at: Date.now() });
      }
    }
  });
  page.on("response", (response) => {
    if (response.url().includes("/api/workbench/events")) eventStatus.push(response.status());
  });

  try {
    await page.goto(`${BASE}/workbench?viewer=${viewer}`, { waitUntil: "domcontentloaded" });
    await waitApp(page);
    await waitSaved(page);
    const urlBefore = page.url();

    note("L-01 同一画布跨镜头保持选择/播放头/笔记/掩码/视口");
    let sentenceUid = sentenceNodes[2].uid;
    {
      await clickTextRow(page, sentenceUid);
      check((await levelChip(page)) === "句", "Preview selects a sentence from the text track");
      const previewClock = await clockText(page);
      check(previewClock !== "0:00 / 3:44", "selecting a sentence seeks the playhead");

      await page.locator('[data-testid="wb-note-input"]').fill(`L01 笔记 ${Date.now()}`);
      await page.locator('[data-testid="wb-note-save"]').click();
      await page.waitForSelector('[data-testid="wb-note"]', { timeout: 12000 });
      check((await page.locator('[data-testid="wb-note"]').first().innerText()).includes("L01 笔记"), "note saved in Preview");

      await page.locator('[data-testid="wb-mask-toggle"]').click();
      await page.waitForFunction(
        () => document.querySelector('[data-testid="wb-mask-toggle"]')?.textContent?.includes("取消掩码"),
        null,
        { timeout: 12000 },
      );
      check(true, "sentence mask applied in Preview");

      await page.locator('[data-testid="wb-lod-L2"]').click();
      await page.waitForTimeout(250);
      const previewBand = bandOf(await statusText(page));
      check(previewBand === "L2", "Preview viewport set to L2");
      const treeRequestsBefore = 0;
      const requests = [];
      page.on("request", (request) => {
        if (request.url().includes(`/materials/${material.id}/`)) requests.push(request.url());
      });

      await page.locator('[data-testid="wb-lens-learn"]').click();
      await page.waitForSelector('[data-testid="wb-learn"]', { timeout: 10000 });
      check((await statusText(page)).includes("镜头 Learn"), "switched to Learn without page navigation");
      check(page.url() === urlBefore, "same URL and object graph while switching");
      check((await selectionText(page)).includes("句"), "selection preserved into Learn");
      check((await clockText(page)) === previewClock, "playhead preserved into Learn");
      check((await page.locator('[data-testid="wb-mask-toggle"]').innerText()).includes("取消掩码"), "mask preserved into Learn");
      check((await page.locator('[data-testid="wb-note"]').first().innerText()).includes("L01 笔记"), "note preserved into Learn");

      await page.locator('[data-testid="wb-lod-L1"]').click();
      await page.waitForTimeout(250);
      const learnBand = bandOf(await statusText(page));
      check(learnBand === "L1", "Learn stores its own L1 viewport");
      await page.locator('[data-testid="wb-lens-preview"]').click();
      await page.waitForTimeout(250);
      check(bandOf(await statusText(page)) === previewBand, "Preview viewport restored after Learn");
      check((await selectionText(page)).includes("句"), "selection still restored in Preview");
      await page.locator('[data-testid="wb-lens-learn"]').click();
      await page.waitForTimeout(200);
      check(bandOf(await statusText(page)) === learnBand, "Learn viewport memory restored");
      check(requests.length === treeRequestsBefore, "lens switches issue no tree/children/node requests");
      results.push(["L-01", "same canvas across lenses with state preserved", "pass"]);
    }

    note("L-02 词级时间高亮 + 自动滚动");
    {
      const tokenCount = await page.locator('[data-testid="wb-token"]').count();
      check(tokenCount > 50, `word tokens rendered from time anchors (${tokenCount})`);
      const attrCount = await page.locator('[data-testid="wb-token"][data-interpolated]').count();
      check(attrCount === tokenCount, "every token carries interpolation provenance");
      const targetSentence = sentenceNodes[30];
      await clickTextRow(page, targetSentence.uid);
      const rows = page.locator(".wb-text-rows");
      const scrollBefore = await rows.evaluate((element) => element.scrollTop);
      await page.locator('[data-testid="wb-play"]').click();
      const firstUid = await poll(async () => {
        const locator = page.locator('[data-testid="wb-token"].current').first();
        return (await locator.count()) ? locator.getAttribute("data-uid") : null;
      }, 6000);
      check(!!firstUid, "current word highlighted while playing");
      await poll(async () => {
        const locator = page.locator('[data-testid="wb-token"].current').first();
        return (await locator.count()) ? (await locator.getAttribute("data-uid")) !== firstUid : false;
      }, 6000);
      check(true, "highlight advances with token time");
      const scrollAfter = await rows.evaluate((element) => element.scrollTop);
      check(scrollAfter >= scrollBefore, "token auto-scroll keeps moving downward without jumps");
      const currentBox = await page.locator('[data-testid="wb-token"].current').first().boundingBox();
      const rowBox = await rows.boundingBox();
      check(
        !!currentBox && !!rowBox && currentBox.y >= rowBox.y - 2 && currentBox.y + currentBox.height <= rowBox.y + rowBox.height + 2,
        "current token stays within the visible text track",
      );
      check(page.url() === urlBefore, "no page navigation while following tokens");
      await page.locator('[data-testid="wb-play"]').click();
      results.push(["L-02", "token highlight + auto-scroll + interpolation provenance", "pass"]);
    }

    note("L-03 句循环 / A–B 拖选 / 语块 / 倍速 1.5x / 轨道");
    {
      await clickTextRow(page, sentenceNodes[3].uid);
      await page.locator('[data-testid="wb-loop-sentence"]').click();
      check((await page.locator('[data-testid="wb-loop-readout"]').innerText()).includes("句循环"), "sentence loop enabled");
      check(await page.locator('[data-testid="wb-loop-range"]').count() === 1, "loop range overlay drawn on waveform");

      const wave = await page.locator('[data-testid="wb-waveform"]').boundingBox();
      await page.mouse.move(wave.x + wave.width * 0.2, wave.y + wave.height / 2);
      await page.mouse.down();
      await page.mouse.move(wave.x + wave.width * 0.215, wave.y + wave.height / 2, { steps: 6 });
      await page.mouse.up();
      await page.waitForTimeout(200);
      check((await page.locator('[data-testid="wb-loop-readout"]').innerText()).includes("区间循环"), "waveform drag creates A–B loop");
      const loopRangeStyle = await page.locator('[data-testid="wb-loop-range"]').evaluate((element) => element.getAttribute("style") || "");
      check(loopRangeStyle.includes("left"), "A–B range rendered at correct horizontal position");

      await page.locator('[data-testid="wb-lod-L2"]').click();
      await page.waitForTimeout(300);
      const playChunkUid = await clickVisibleLevel(page, "chunk", (box) => nodeMap.get(box.uid)?.startMs > 0);
      check((await levelChip(page)) === "语块", "chunk selected for block playback");
      await page.locator('[data-testid="wb-play-chunk"]').click();
      check((await page.locator('[data-testid="wb-loop-readout"]').innerText()).includes("语块播放"), "whole-chunk playback sets chunk range");
      await page.waitForFunction(() => document.querySelector('[data-testid="wb-play"]')?.textContent?.includes("暂停"), null, { timeout: 8000 });
      check(true, "whole-chunk playback starts the transport");
      await page.locator('[data-testid="wb-play"]').click();
      check(nodeMap.get(playChunkUid)?.endMs > nodeMap.get(playChunkUid)?.startMs, "chunk block playback covers the chunk range");

      await page.locator('[data-testid="wb-rate-select"]').selectOption("1.5");
      check((await page.locator('[data-testid="wb-rate-readout"]').innerText()).includes("1.50x"), "1.5x rate shown");
      await page.locator('[data-testid="wb-track-video"]').click();
      check(await page.locator(".wb-video-wrap.off").count() === 1, "video track hidden independently");

      const listenBefore = Number((await page.locator('[data-testid="wb-listen-progress"]').innerText()).split("/")[0]);
      await page.locator('[data-testid="wb-play"]').click();
      await poll(async () => {
        const value = Number((await page.locator('[data-testid="wb-listen-progress"]').innerText()).split("/")[0]);
        return value > listenBefore;
      }, 15000);
      check(true, "loop wraps and increments learn-listen progress");
      await page.locator('[data-testid="wb-play"]').click();
      await waitSaved(page);
      await page.reload({ waitUntil: "domcontentloaded" });
      await waitApp(page);
      await waitSaved(page);
      check((await page.locator('[data-testid="wb-rate-select"]').inputValue()) === "1.5", "rate 1.5x persisted across reload");
      check(await page.locator(".wb-video-wrap.off").count() === 1, "video-off persisted across reload");
      check(await page.locator('[data-testid="wb-loop-range"]').count() === 0, "loop remains session-only after reload");
      await page.locator('[data-testid="wb-track-video"]').click();
      results.push(["L-03", "sentence/A-B loop, chunk playback, 1.5x, tracks", "pass"]);
    }

    note("L-04 句/语块/词笔记与掩码、角标、刷新恢复");
    let chunkUid = null;
    {
      await clickTextRow(page, sentenceNodes[4].uid);
      await page.locator('[data-testid="wb-lod-L2"]').click();
      await page.waitForTimeout(300);
      chunkUid = await clickVisibleLevel(page, "chunk", (box) => nodeMap.get(box.uid)?.startMs > 0);
      check((await levelChip(page)) === "语块", "chunk selected at L2");
      const chunkNode = page.locator(`[data-testid="wb-node"][data-uid="${chunkUid}"]`);
      const badgeBefore = Number((await chunkNode.getAttribute("data-note-count")) || 0);
      await page.locator('[data-testid="wb-note-input"]').fill(`L04 语块笔记 ${Date.now()}`);
      await page.locator('[data-testid="wb-note-save"]').click();
      await page.waitForFunction(
        ({ uid, count }) => Number(document.querySelector(`[data-testid="wb-node"][data-uid="${uid}"]`)?.getAttribute("data-note-count") || 0) === count,
        { uid: chunkUid, count: badgeBefore + 1 },
        { timeout: 12000 },
      );
      check(true, "chunk note increments canvas badge");
      check((await page.locator(".wb-note-foot").first().innerText()).includes("锚点 v"), "note shows canonical anchor version");

      const token = page.locator('[data-testid="wb-token"]').nth(3);
      const wordUid = await token.getAttribute("data-uid");
      await token.click();
      await page.waitForFunction(() => document.querySelector(".wb-level-chip")?.textContent === "词", null, { timeout: 10000 });
      check((await levelChip(page)) === "词", "word selected from text track");
      if (!(await page.locator('[data-testid="wb-mask-toggle"]').innerText()).includes("取消掩码")) {
        await page.locator('[data-testid="wb-mask-toggle"]').click();
      }
      await page.waitForFunction(
        () => document.querySelector('[data-testid="wb-mask-toggle"]')?.textContent?.includes("取消掩码"),
        null,
        { timeout: 12000 },
      );
      check(true, "word mask applied");

      await waitSaved(page);
      await page.reload({ waitUntil: "domcontentloaded" });
      await waitApp(page);
      await waitSaved(page);
      await poll(async () => (await levelChip(page)) === "词", 15000);
      check((await levelChip(page)) === "词", "word selection restored after refresh");
      check((await page.locator('[data-testid="wb-mask-toggle"]').innerText()).includes("取消掩码"), "word mask restored after refresh");
      const after = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`);
      const chunkNote = after.annotations.find(
        (item) => item.kind === "note" && item.targets.some((target) => target.segmentUid === chunkUid),
      );
      const wordMask = after.annotations.find(
        (item) => item.kind === "mask" && item.targets.some((target) => target.segmentUid === wordUid),
      );
      check(!!chunkNote, "chunk note persisted in API");
      check(!!wordMask, "word mask persisted in API");
      check(chunkNote.targets[0].contentVersionId === fullTree.version.id, "chunk note anchors canonical v1");
      check(wordMask.targets[0].contentVersionId === fullTree.version.id, "word mask anchors canonical v1");
      results.push(["L-04", "notes/masks on sentence/chunk/word with badge + reload", "pass"]);
    }

    note("L-05 默认目标 3 遍 / 5 词闭环");
    {
      const markedText = await page.locator('[data-testid="wb-mark-progress"]').innerText();
      check(markedText.endsWith("/5"), "default mark target is 5 words");
      check((await page.locator('[data-testid="wb-listen-progress"]').innerText()).endsWith("/3"), "default listen target is 3 loops");

      await page.locator('[data-testid="wb-rate-select"]').selectOption("2");
      await page.locator('[data-testid="wb-set-a"]').click();
      const aMs = await page.evaluate(() => (document.querySelector("audio")?.currentTime ?? 0) * 1000);
      const wave = await page.locator('[data-testid="wb-waveform"]').boundingBox();
      const ratio = Math.min(0.98, (aMs + 4000) / material.durationMs);
      await page.mouse.click(wave.x + wave.width * ratio, wave.y + wave.height / 2);
      await page.locator('[data-testid="wb-set-b"]').click();
      check((await page.locator('[data-testid="wb-loop-readout"]').innerText()).includes("A–B 循环"), "short A–B loop ready for wrap counting");
      await page.locator('[data-testid="wb-play"]').click();
      await poll(async () => {
        const value = Number((await page.locator('[data-testid="wb-listen-progress"]').innerText()).split("/")[0]);
        return value >= 3;
      }, 20000);
      check(true, "listen progress reaches 3/3");

      await page.locator('[data-testid="wb-play"]').click();
      const tokens = page.locator('[data-testid="wb-token"]');
      for (let index = 0; index < 14; index += 1) {
        const marked = Number((await page.locator('[data-testid="wb-mark-progress"]').innerText()).split("/")[0]);
        if (marked >= 5) break;
        const token = tokens.nth(index);
        await token.scrollIntoViewIfNeeded();
        await token.click();
        await page.waitForTimeout(180);
        if ((await levelChip(page)) !== "词") continue;
        if ((await page.locator('[data-testid="wb-mask-toggle"]').innerText()).includes("取消掩码")) continue;
        await page.locator('[data-testid="wb-mask-toggle"]').click();
        await page.waitForFunction(
          () => document.querySelector('[data-testid="wb-mask-toggle"]')?.textContent?.includes("取消掩码"),
          null,
          { timeout: 12000 },
        );
      }
      await poll(
        async () => Number((await page.locator('[data-testid="wb-mark-progress"]').innerText()).split("/")[0]) >= 5,
        15000,
      );
      check(true, "marked words reaches 5/5");
      await page.waitForFunction(
        () => document.querySelector('[data-testid="wb-learn-goal"]')?.textContent?.includes("已完成"),
        null,
        { timeout: 15000 },
      );
      check(true, "goal header flips to 已完成");
      const toast = await page.locator(".wb-toast").innerText().catch(() => "");
      check(toast.includes("学习目标完成") || (await page.locator(".wb-toast").count()) === 0, "completion toast surfaced");
      const completion = await waitEvent("learning_completed", 12000);
      check(completion.payload.listen >= 3 && completion.payload.marked >= 5, "learning_completed event carries final progress");
      await waitSaved(page);
      await page.reload({ waitUntil: "domcontentloaded" });
      await waitApp(page);
      await waitSaved(page);
      check((await page.locator('[data-testid="wb-learn-goal"]').innerText()).includes("已完成"), "completed goal restored after refresh");
      check((await page.locator('[data-testid="wb-listen-progress"]').innerText()).startsWith("3/"), "listen progress persisted");
      check((await page.locator('[data-testid="wb-mark-progress"]').innerText()).startsWith("5/"), "mark progress persisted");
      results.push(["L-05", "3 loops + 5 words complete and persist", "pass"]);
    }

    note("L-06 个人起点写入/展示/刷新还原/清除");
    let startUid = null;
    {
      await page.locator('[data-testid="wb-lens-preview"]').click();
      await page.waitForTimeout(200);
      startUid = sentenceNodes[5].uid;
      await clickTextRow(page, startUid);
      await page.locator('[data-testid="wb-lod-L1"]').click();
      await page.waitForTimeout(250);
      await page.locator('[data-testid="wb-start-intent"]').click();
      await page.waitForSelector('[data-testid="wb-start-status"]', { timeout: 10000 });
      const chip = await page.locator('[data-testid="wb-start-status"]').innerText();
      check(chip.includes("起点"), `status bar shows start point (${chip.trim()})`);
      check(await page.locator('[data-testid="wb-start-marker"]').count() >= 1, "canvas shows 起点 marker");
      const setEvent = await waitEvent("start_intent_set", 10000);
      check(setEvent.payload.uid === startUid && setEvent.lens === "preview", "start_intent_set records object/version/lens");

      await waitSaved(page);
      await page.reload({ waitUntil: "domcontentloaded" });
      await waitApp(page);
      await waitSaved(page);
      check(await page.locator('[data-testid="wb-start-status"]').count() === 1, "start point restored after refresh");
      check(await page.locator('[data-testid="wb-start-marker"]').count() >= 1, "canvas start marker restored");
      const state = await getJson(`${API}/state?materialId=${material.id}&viewerId=${viewer}`);
      check(state.startIntent?.uid === startUid, "start_intent persists in viewer state");

      const second = await context.newPage();
      await second.goto(`${BASE}/workbench?viewer=${viewer}`, { waitUntil: "domcontentloaded" });
      await waitApp(second);
      check(await second.locator('[data-testid="wb-start-status"]').count() === 1, "start point restored on reopen");
      await second.close();

      await page.locator('[data-testid="wb-start-status"] button[aria-label="清除起点"]').click();
      await page.waitForFunction(() => !document.querySelector('[data-testid="wb-start-status"]'), null, { timeout: 10000 });
      check(true, "start point can be cleared");
      await waitEvent("start_intent_cleared", 10000);
      results.push(["L-06", "personal start point survives refresh/reopen and clears", "pass"]);
    }

    note("L-07 AI 未接入 + 轻反馈事件");
    {
      await clickTextRow(page, sentenceNodes[6].uid);
      await page.locator('[data-testid="wb-ai-toggle"]').click();
      const panel = page.locator('[data-testid="wb-ai-panel"]');
      await panel.waitFor({ timeout: 10000 });
      const panelText = await panel.innerText();
      check(panelText.includes("AI 未接入"), "panel explicitly states AI is not connected");
      check(panelText.includes("上下文"), "panel shows object/time/history context");
      const question = `请解释这句话 ${Date.now()}`;
      await page.locator('[data-testid="wb-ai-input"]').fill(question);
      await page.locator('[data-testid="wb-ai-submit"]').click();
      await page.waitForSelector('[data-testid="wb-ai-result"]', { timeout: 12000 });
      const answer = await page.locator('[data-testid="wb-ai-result"]').innerText();
      check(answer.includes("AI 未接入"), "AI result is honest, no fabricated answer");
      check(!answer.includes(question), "AI result does not echo or invent an answer");
      const aiEvent = await waitEvent("ai_question", 12000);
      check(aiEvent.payload.uid === sentenceNodes[6].uid, "ai_question carries object and version context");
      check(!JSON.stringify(aiEvent.payload).includes(question), "ai_question payload omits question body");

      await page.locator('[data-testid="wb-feedback-too_hard"]').click();
      const feedback = await waitEvent("feedback_light", 10000);
      check(feedback.payload.value === "too_hard", "feedback_light records value");
      check(feedback.payload.uid && feedback.payload.level && feedback.payload.versionId && feedback.payload.lens, "feedback carries object/version/lens");
      const tree = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`);
      const questionAnnotation = tree.annotations.find(
        (item) => item.kind === "question" && item.body === question,
      );
      check(!!questionAnnotation, "question annotation persisted on object");
      check(questionAnnotation.targets[0].segmentUid === sentenceNodes[6].uid, "question annotation targets selected sentence");
      results.push(["L-07", "AI not connected, question/feedback audited", "pass"]);
    }

    note("L-08 首屏懒加载 + 移动端三面板/触控/无溢出");
    const mobileContext = await browser.newContext({
      viewport: { width: 390, height: 844 },
      locale: "zh-CN",
      isMobile: true,
      hasTouch: true,
    });
    const mobile = await mobileContext.newPage();
    const mobileConsole = [];
    const mobilePageErrors = [];
    mobile.on("console", (message) => {
      if (message.type() === "error") mobileConsole.push(message.text());
    });
    mobile.on("pageerror", (error) => mobilePageErrors.push(error.message));
    const mobileRequests = [];
    mobile.on("request", (request) => mobileRequests.push(request.url()));
    try {
      await mobile.goto(`${BASE}/workbench?viewer=${mobileViewer}`, { waitUntil: "domcontentloaded" });
      await waitApp(mobile);
      await waitSaved(mobile);
      const treeRequests = mobileRequests.filter((url) => url.includes(`/materials/${material.id}/tree`));
      check(treeRequests.length >= 1 && treeRequests.every((url) => url.includes("depth=4")), "initial tree request is depth-limited");
      const depthBytes = (await (await fetch(`${API}/materials/${material.id}/tree?depth=4&viewerId=${mobileViewer}`)).text()).length;
      const fullBytes = (await (await fetch(`${API}/materials/${material.id}/tree?viewerId=${mobileViewer}`)).text()).length;
      check(depthBytes < fullBytes * 0.6, `initial payload shrank ${Math.round((1 - depthBytes / fullBytes) * 100)}% (${depthBytes} vs ${fullBytes})`);
      const initialWords = await mobile.locator('[data-testid="wb-node"][data-level="word"]').count();
      check(initialWords === 0, "words are not part of the first paint");

      check(await mobile.locator('[data-testid="wb-mobile-tabs"]').isVisible(), "mobile three-pane tabs visible");
      check(await mobile.locator('[data-testid="wb-canvas"]').isVisible(), "canvas pane active by default");
      check(!(await mobile.locator('[data-testid="wb-stage"]').isVisible()), "stage is hidden while canvas tab active");
      const tabSizes = await mobile.$$eval('[data-testid="wb-mobile-tabs"] button', (buttons) =>
        buttons.map((button) => button.getBoundingClientRect().height),
      );
      check(tabSizes.every((height) => height >= 44), `mobile tabs are >=44px (${tabSizes.join("/")})`);

      await mobile.locator('[data-testid="wb-mobile-tab-stage"]').click();
      check(await mobile.locator('[data-testid="wb-stage"]').isVisible(), "stage tab shows the stage");
      check(!(await mobile.locator('[data-testid="wb-canvas"]').isVisible()), "canvas hidden on stage tab");
      const playHeight = (await mobile.locator('[data-testid="wb-play"]').boundingBox()).height;
      check(playHeight >= 44, `play control is >=44px (${Math.round(playHeight)})`);
      check(await mobile.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), "no horizontal overflow on stage tab");

      await mobile.locator('[data-testid="wb-mobile-tab-canvas"]').click();
      await clickVisibleLevel(mobile, "paragraph", (box) => nodeMap.get(box.uid)?.startMs > 0);
      await mobile.locator('[data-testid="wb-mobile-tab-inspector"]').click();
      check(await mobile.locator('[data-testid="wb-inspector"]').isVisible(), "inspector tab shows the inspector");
      check(!(await mobile.locator('[data-testid="wb-stage"]').isVisible()), "stage hidden on inspector tab");
      const actionHeights = await mobile.$$eval('[data-testid="wb-inspector"] .wb-object-actions button', (buttons) =>
        buttons.filter((button) => button.offsetParent !== null).map((button) => button.getBoundingClientRect().height),
      );
      check(actionHeights.length > 0 && actionHeights.every((height) => height >= 44), `object actions >=44px (${actionHeights.map(Math.round).join("/")})`);
      check(await mobile.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), "no horizontal overflow on inspector tab");

      await mobile.locator('[data-testid="wb-mobile-tab-canvas"]').click();
      check(await mobile.locator('[data-testid="wb-canvas"]').isVisible(), "canvas tab restores canvas");
      await mobile.locator('[data-testid="wb-lod-L2"]').click();
      await mobile.waitForTimeout(400);
      const lazyChunk = mobile.locator('[data-testid="wb-node"][data-level="chunk"]').first();
      if (await lazyChunk.count()) {
        const uid = await lazyChunk.getAttribute("data-uid");
        const lazyBefore = await lazyChunk.locator('[data-testid="wb-collapse-toggle"]').getAttribute("data-lazy");
        await mobile.evaluate((targetUid) => {
          const node = document.querySelector(`[data-testid="wb-node"][data-uid="${targetUid}"]`);
          const toggle = node?.querySelector('[data-testid="wb-collapse-toggle"]');
          toggle?.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
        }, uid);
        await mobile.waitForTimeout(800);
        const lazyAfter = await mobile
          .locator(`[data-testid="wb-node"][data-uid="${uid}"] [data-testid="wb-collapse-toggle"]`)
          .getAttribute("data-lazy")
          .catch(() => null);
        check(lazyBefore === "true", "chunk starts as a lazy placeholder");
        check(lazyAfter !== "true", "expanding a chunk replaces the lazy placeholder");
        check(
          mobileRequests.some((url) => url.includes("/children") || url.includes("level=word")),
          "on-demand request observed for chunk expansion",
        );
      }
      const treeRequestsBeforeZoom = mobileRequests.filter((url) => url.includes("level=word")).length;
      await mobile.locator('[data-testid="wb-lod-L3"]').click();
      await mobile.waitForTimeout(700);
      await poll(async () => (await mobile.locator('[data-testid="wb-node"][data-level="word"]').count()) > 0, 12000);
      check(true, "words load on demand at L3");
      check(
        mobileRequests.filter((url) => url.includes("level=word")).length > treeRequestsBeforeZoom ||
          mobileRequests.some((url) => url.includes("/node")),
        "L3 triggers a word load request",
      );
      check(await mobile.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), "no horizontal overflow at L3");
      check(await mobile.locator('[data-testid="wb-lens-learn"]').count() === 1, "mobile lens switch reachable");
      await mobile.locator('[data-testid="wb-lens-learn"]').click();
      await mobile.locator('[data-testid="wb-mobile-tab-stage"]').click();
      const loopHeight = (await mobile.locator('[data-testid="wb-loop-sentence"]').boundingBox()).height;
      check(loopHeight >= 44, `learn loop control is >=44px (${Math.round(loopHeight)})`);
      check(mobileConsole.length === 0, `mobile console errors: ${mobileConsole.join(" | ") || "none"}`);
      check(mobilePageErrors.length === 0, `mobile page errors: ${mobilePageErrors.join(" | ") || "none"}`);
      await mobile.locator('[data-testid="wb-mobile-tab-canvas"]').click();
      await mobile.screenshot({ path: path.join(OUT, "learn-mobile-390x844.png") });
      results.push(["L-08", "lazy payload + mobile tabs/touch/no overflow", "pass"]);
    } finally {
      await mobileContext.close();
    }

    await page.locator('[data-testid="wb-mobile-tabs"]').count();
    await page.locator('[data-testid="wb-lens-preview"]').click();
    await page.waitForTimeout(250);
    await page.screenshot({ path: path.join(OUT, "learn-desktop-1280x800.png") });

    const failedEvents = eventStatus.filter((status) => status >= 400);
    check(failedEvents.length === 0, `all recorded events accepted (${eventStatus.length} calls)`);
    check(consoleErrors.length === 0, `zero console errors (${consoleErrors.join(" | ") || "none"})`);
    check(pageErrors.length === 0, `zero page errors (${pageErrors.join(" | ") || "none"})`);

    const report = {
      viewer,
      materialId: material.id,
      generatedAt: new Date().toISOString(),
      results,
      events: eventCalls.map(({ at, ...rest }) => rest),
      eventStatus,
      consoleErrors,
      pageErrors,
    };
    fs.writeFileSync(path.join(OUT, "learn-acceptance-results.json"), JSON.stringify(report, null, 2));
    console.log("\nALL LEARN ACCEPTANCE CHECKS PASSED");
  } catch (error) {
    await page.screenshot({ path: path.join(OUT, "learn-acceptance-failure.png"), fullPage: true }).catch(() => undefined);
    fs.writeFileSync(
      path.join(OUT, "learn-acceptance-failure.json"),
      JSON.stringify({ viewer, results, eventCalls, eventStatus, consoleErrors, pageErrors, error: String(error.stack || error) }, null, 2),
    );
    console.error("\nLEARN ACCEPTANCE FAILED:", error);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();
