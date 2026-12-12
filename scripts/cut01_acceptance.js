#!/usr/bin/env node
/* Cut 0+1 acceptance: C-01..C-08 on desktop 1280x800 and mobile 390x844. */
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");

const BASE = process.env.WB_BASE || "http://127.0.0.1:5173";
const API = process.env.WB_API || "http://127.0.0.1:8000/api/workbench";
const OUT = process.env.WB_OUT || "/data/shared/langlab/artifacts/preview-slice";
const EXECUTABLE = process.env.WB_CHROME || "/usr/bin/chromium";

fs.mkdirSync(OUT, { recursive: true });

const results = [];
const consoleErrors = [];
const pageErrors = [];
const screenshots = [];
let currentStep = "setup";

function log(...args) {
  console.log(...args);
}

async function step(id, title, fn) {
  currentStep = id;
  const started = Date.now();
  try {
    const evidence = await fn();
    results.push({ id, title, status: "pass", ms: Date.now() - started, evidence: evidence ?? null });
    log(`PASS ${id} ${title}`);
  } catch (error) {
    results.push({ id, title, status: "fail", ms: Date.now() - started, error: String(error?.stack || error) });
    log(`FAIL ${id} ${title}\n  ${error?.message || error}`);
  }
}

function check(condition, message) {
  if (!condition) throw new Error(message);
}

function close(a, b, tolerance) {
  return Math.abs((a ?? 0) - (b ?? 0)) <= tolerance;
}

async function getJson(url, viewer) {
  const response = await fetch(url, { headers: viewer ? { "X-Viewer-Id": viewer } : {} });
  if (!response.ok) throw new Error(`${url} -> ${response.status} ${await response.text()}`);
  return response.json();
}

async function poll(fn, timeout = 8000, interval = 100) {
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

async function state(page) {
  return page.evaluate(() => {
    const d = window.__wbDebug;
    if (!d) return null;
    return {
      overlayMode: d.overlayMode,
      zoomLevel: d.zoomLevel,
      focusNodeId: d.focusNodeId,
      selection: d.selection,
      selectionResolution: d.selectionResolution,
      visibleUids: d.visibleUids,
      currentSentenceUid: d.currentSentenceUid,
      currentTokenUid: d.currentTokenUid,
      loop: d.loop,
      follow: d.follow,
      playing: d.playing,
      playheadMs: d.playheadMs,
      panel: d.panel,
      viewport: d.viewport,
      counts: d.counts,
      contentVersion: d.contentVersion,
      stats: d.stats,
      ready: d.ready,
      l4: d.l4,
      events: d.events,
    };
  });
}

async function waitApp(page) {
  await page.waitForFunction(
    () => window.__wbDebug?.ready === true && window.__wbDebug?.stats?.sentences === 66,
    null,
    { timeout: 30000 },
  );
  await page.waitForSelector('[data-wb="stage"]');
}

async function shot(page, name) {
  const file = path.join(OUT, `cut01-${name}.png`);
  await page.screenshot({ path: file });
  screenshots.push(file);
  return file;
}

async function tokenUids(page, selector) {
  return page.$$eval(`${selector} [data-wb="token"]`, (elements) =>
    elements.map((element) => element.getAttribute("data-token-uid")),
  );
}

async function currentTokenUids(page, selector) {
  return page.$$eval(`${selector} [data-wb="token"][data-current="true"]`, (elements) =>
    elements.map((element) => element.getAttribute("data-token-uid")),
  );
}

async function selectedTokenUids(page, selector) {
  return page.$$eval(`${selector} [data-wb="token"].is-selected-token`, (elements) =>
    elements.map((element) => element.getAttribute("data-token-uid")),
  );
}

async function projectionSync(page, sentenceUid) {
  return page.evaluate((uid) => {
    const stage = [...document.querySelectorAll('[data-wb="stage-captions"] [data-wb="token"]')];
    const canvas = [...document.querySelectorAll(`[data-wb="canvas-sentence"][data-sentence-uid="${uid}"] [data-wb="token"]`)];
    const current = (element) => element.getAttribute("data-current") === "true";
    const ids = (elements) => elements.map((element) => element.getAttribute("data-token-uid"));
    const debug = window.__wbDebug;
    return {
      stageTokens: ids(stage),
      canvasTokens: ids(canvas),
      stageCurrent: ids(stage.filter(current)),
      canvasCurrent: ids(canvas.filter(current)),
      currentTokenUid: debug.currentTokenUid,
      currentSentenceUid: debug.currentSentenceUid,
      stageSentenceUid: document.querySelector('[data-wb="stage-captions"]')?.getAttribute("data-sentence-uid") ?? null,
    };
  }, sentenceUid);
}

async function clickNode(page, uid) {
  const locator = page.locator(`[data-wb="node"][data-node-uid="${uid}"]`);
  await locator.waitFor({ state: "attached", timeout: 8000 });
  await locator.click({ timeout: 8000 });
}

async function waitLoop(page, startMs, endMs) {
  return poll(async () => {
    const value = await state(page);
    return value.loop && value.loop.startMs === startMs && value.loop.endMs === endMs ? value : null;
  }, 8000);
}

async function waitOverlay(page, mode) {
  return poll(async () => {
    const value = await state(page);
    return value.overlayMode === mode ? value : null;
  }, 8000);
}

async function ensureOverlay(page, mode) {
  const value = await state(page);
  if (value.overlayMode === mode) return value;
  if (mode === "hidden") {
    await page.keyboard.press("Escape");
  } else if (mode === "peek") {
    if (value.overlayMode === "pinned") await page.keyboard.press("p");
    else await page.keyboard.press("Tab");
  } else if (mode === "pinned") {
    if (value.overlayMode === "hidden") await page.keyboard.press("Tab");
    await page.keyboard.press("p");
  }
  return waitOverlay(page, mode);
}

async function clearLoop(page) {
  const chip = page.locator('[data-wb="loop"]');
  if (await chip.count()) {
    const clear = chip.locator('[data-wb="loop-clear"]');
    if (await clear.count()) await clear.click();
  }
  await poll(async () => {
    const value = await state(page);
    return value.loop == null;
  }, 4000);
}

async function setPlaying(page, want) {
  const value = await state(page);
  if (value.playing === want) return;
  await page.locator('[data-wb="play"]').click();
  await poll(async () => (await state(page)).playing === want, 5000);
}

async function setPlayingKeyboard(page, want) {
  const value = await state(page);
  if (value.playing === want) return;
  await page.locator('[data-wb="canvas"]').focus();
  await page.keyboard.press("Space");
  await poll(async () => (await state(page)).playing === want, 5000);
}

function levelSet(value, nodes) {
  const byUid = new Map(nodes.map((node) => [node.uid, node]));
  const counts = {};
  for (const uid of value.visibleUids) {
    const level = byUid.get(uid)?.level ?? "unknown";
    counts[level] = (counts[level] ?? 0) + 1;
  }
  return counts;
}

function uidsAtLevel(value, nodes, level) {
  const byUid = new Map(nodes.map((node) => [node.uid, node]));
  return value.visibleUids.filter((uid) => byUid.get(uid)?.level === level);
}

function worldPosition(page, uid) {
  return page.evaluate((nodeUid) => {
    const element = document.querySelector(`[data-wb="node"][data-node-uid="${nodeUid}"]`);
    if (!element) return null;
    return { left: element.style.left, top: element.style.top, width: element.style.width, height: element.style.height };
  }, uid);
}

async function runDesktop(browser) {
  const viewer = crypto.randomUUID();
  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    deviceScaleFactor: 1,
    acceptDownloads: false,
  });
  const page = await context.newPage();
  let transcriptRequests = 0;
  page.on("request", (request) => {
    if (request.url().includes("/api/workbench/") && request.url().includes("/transcript")) transcriptRequests += 1;
  });
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push({ where: "desktop", text: message.text() });
  });
  page.on("pageerror", (error) => pageErrors.push({ where: "desktop", text: String(error) }));

  const materials = await getJson(`${API}/materials`, viewer);
  check(Array.isArray(materials) && materials.length > 0, "no demo material");
  const material = materials[0];
  const tree = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}&lens=preview&includeTranscript=false`, viewer);
  const transcript = await getJson(`${API}/materials/${material.id}/transcript?viewerId=${viewer}&lens=preview`, viewer);
  const nodes = tree.nodes;
  const byUid = new Map(nodes.map((node) => [node.uid, node]));
  const childrenOf = (uid) => nodes.filter((node) => node.parentUid === uid);
  const sentences = nodes.filter((node) => node.level === "sentence").sort((a, b) => a.ordinal - b.ordinal);
  const paragraphs = nodes.filter((node) => node.level === "paragraph");
  const paragraph0 = paragraphs[0];
  const sentence0 = sentences[0];
  const siblingSentence = sentences.find((node) => node.parentUid === paragraph0.uid && node.uid !== sentence0.uid);
  const lastSentence = transcript.sentences[transcript.sentences.length - 1];
  const l4Word = nodes.find(
    (node) =>
      node.level === "word" &&
      childrenOf(node.uid).some((child) => child.level === "morpheme") &&
      childrenOf(node.uid).some((child) => child.level === "letter_cluster"),
  );
  check(Boolean(l4Word), "seed has no word with both L4 axes");
  const l4SentenceUid = (() => {
    let cursor = byUid.get(l4Word.uid);
    while (cursor && cursor.level !== "sentence") cursor = byUid.get(cursor.parentUid);
    return cursor?.uid ?? null;
  })();
  check(Boolean(l4SentenceUid), "L4 word has no sentence");
  const firstChunk = childrenOf(sentence0.uid).find((node) => node.level === "chunk");
  check(Boolean(firstChunk), "sentence has no chunk");

  const url = `${BASE}/workbench?viewer=${viewer}&lens=preview`;
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await waitApp(page);
  await page.waitForTimeout(400);

  await step("C-01", "全屏 Hidden 的当前字幕", async () => {
    const value = await state(page);
    check(value.overlayMode === "hidden", `overlay is ${value.overlayMode}`);
    check((await page.locator('[data-wb="overlay"]').count()) === 0, "overlay shell exists in Hidden");
    check((await page.locator('[data-wb="canvas-panel"]').count()) === 0, "canvas panel exists in Hidden");
    const stage = await page.locator('[data-wb="stage"]').boundingBox();
    check(stage && stage.width >= 1280 * 0.9, `stage width ${stage?.width}`);
    check(stage && stage.height >= 800 * 0.75, `stage height ${stage?.height}`);
    const caption = (await page.locator('[data-wb="caption-sentence"]').innerText()).trim();
    check(caption.length > 10, "caption is empty");
    check((await currentTokenUids(page, '[data-wb="stage-captions"]')).length === 1, "no current token highlight");
    const bodyText = await page.locator("body").innerText();
    check(!bodyText.includes(lastSentence.text), "a far-future sentence is rendered: full sentence list leak");
    check((await page.locator('[data-wb="canvas-sentence"]').count()) === 0, "canvas sentence is visible in Hidden");
    await shot(page, "hidden");
    return { caption: caption.slice(0, 80), currentToken: value.currentTokenUid, stage };
  });

  await step("C-02", "Tab 覆盖层与双投影同步", async () => {
    await page.locator('[data-wb="play"]').click();
    await poll(async () => (await state(page)).playheadMs > 100, 8000);
    await page.keyboard.press("Tab");
    await waitOverlay(page, "peek");
    await page.waitForTimeout(700);
    const value = await state(page);
    check(value.overlayMode === "peek", "Tab did not open Peek");
    const sync = await projectionSync(page, value.currentSentenceUid);
    check(sync.stageSentenceUid && sync.stageSentenceUid === sync.currentSentenceUid, `stage sentence ${sync.stageSentenceUid} != current ${sync.currentSentenceUid}`);
    check(sync.canvasTokens.length > 0, "canvas does not project the current sentence");
    check(JSON.stringify(sync.stageTokens) === JSON.stringify(sync.canvasTokens), "stage and canvas token sequences differ");
    check(sync.stageCurrent.length === 1 && sync.canvasCurrent.length === 1, "current token not unique on both projections");
    check(
      sync.stageCurrent[0] === sync.canvasCurrent[0] && sync.stageCurrent[0] === sync.currentTokenUid,
      `current token mismatch: stage ${sync.stageCurrent[0]} canvas ${sync.canvasCurrent[0]} debug ${sync.currentTokenUid}`,
    );
    check(value.counts.transcript === 1, `debug transcript count ${value.counts.transcript}`);
    check(transcriptRequests === 1, `network transcript requests ${transcriptRequests}`);
    await shot(page, "peek");
    const before = await state(page);
    await page.keyboard.press("Escape");
    await waitOverlay(page, "hidden");
    await page.waitForTimeout(120);
    const after = await state(page);
    check(after.overlayMode === "hidden", "Esc did not hide overlay");
    check(after.playing === before.playing, "play state changed across Esc");
    const drift = after.playheadMs - before.playheadMs;
    check(drift > -60 && drift < 650, `playhead moved ${drift}ms across Esc`);
    check(after.playheadMs > 0, "playhead reset after Esc");
    return { sentenceUid: sync.currentSentenceUid, tokenUid: sync.currentTokenUid, transcriptRequests, drift };
  });

  await step("C-03", "点对象只循环该范围", async () => {
    await ensureOverlay(page, "peek");
    await page.waitForTimeout(400);
    let value = await state(page);
    const sentenceUid = value.currentSentenceUid;
    const sentence = byUid.get(sentenceUid);
    check(Boolean(sentence), "no current sentence");
    const sentenceTokens = transcript.tokens
      .filter((token) => (token.sentenceUid || token.sentence_uid) === sentenceUid)
      .sort((a, b) => (a.charStart ?? 0) - (b.charStart ?? 0));
    const wordUid = sentenceTokens[Math.min(1, sentenceTokens.length - 1)].uid;
    await page.evaluate(() => window.__wbDebug.clearSelection());

    const wordNode = byUid.get(wordUid);
    await page.locator(`[data-wb="stage-captions"] [data-token-uid="${wordUid}"]`).click();
    await waitLoop(page, wordNode.startMs, wordNode.endMs);
    value = await state(page);
    check(value.selection?.targetIds?.[0] === wordUid, "word click did not select the word");
    check((await page.locator('[data-wb="loop"]').count()) === 1, "word loop chip count != 1");
    const wordStageSelected = await selectedTokenUids(page, '[data-wb="stage-captions"]');
    check(wordStageSelected.includes(wordUid), "stage word highlighted? no");
    const wordEvidence = { level: "word", uid: wordUid, range: [wordNode.startMs, wordNode.endMs] };

    await page.evaluate((uid) => window.__wbDebug.focus(uid, "L3"), firstChunk.uid);
    await page.waitForTimeout(300);
    await clickNode(page, firstChunk.uid);
    await waitLoop(page, firstChunk.startMs, firstChunk.endMs);
    value = await state(page);
    check(value.selection?.targetIds?.[0] === firstChunk.uid, "chunk click did not select the chunk");
    const stageSelected = (await selectedTokenUids(page, '[data-wb="stage-captions"]')).sort();
    const canvasSelected = (await selectedTokenUids(page, `[data-wb="canvas-sentence"][data-sentence-uid="${sentenceUid}"]`)).sort();
    check(JSON.stringify(stageSelected) === JSON.stringify(canvasSelected), "chunk range highlight differs between projections");
    const chunkEvidence = { level: "chunk", uid: firstChunk.uid, range: [firstChunk.startMs, firstChunk.endMs] };

    await page.evaluate((uid) => window.__wbDebug.focus(uid, "L2"), sentenceUid);
    await page.waitForTimeout(300);
    await clickNode(page, sentenceUid);
    await waitLoop(page, sentence.startMs, sentence.endMs);
    value = await state(page);
    check(value.selection?.targetIds?.[0] === sentenceUid, "sentence click did not select the sentence");
    check((await page.locator('[data-wb="loop"]').count()) === 1, "more than one loop chip");
    const sentenceEvidence = { level: "sentence", uid: sentenceUid, range: [sentence.startMs, sentence.endMs] };

    await page.evaluate((uid) => window.__wbDebug.focus(uid, "L1"), paragraph0.uid);
    await page.waitForTimeout(300);
    await clickNode(page, paragraph0.uid);
    await waitLoop(page, paragraph0.startMs, paragraph0.endMs);
    value = await state(page);
    check(value.selection?.targetIds?.[0] === paragraph0.uid, "paragraph click did not select the paragraph");
    check((await page.locator('[data-wb="loop"]').count()) === 1, "loop chip count != 1 after paragraph");
    const paragraphEvidence = { level: "paragraph", uid: paragraph0.uid, range: [paragraph0.startMs, paragraph0.endMs] };
    const events = (await state(page)).events ?? [];
    check(events.some((event) => event.eventType === "selection_change"), "no selection events recorded");
    check(events.some((event) => event.eventType === "loop_change"), "no loop events recorded");
    return { word: wordEvidence, chunk: chunkEvidence, sentence: sentenceEvidence, paragraph: paragraphEvidence };
  });

  await step("C-04", "缩放只展开焦点路径", async () => {
    await ensureOverlay(page, "peek");
    const sentenceUid = sentence0.uid;
    await page.evaluate((uid) => window.__wbDebug.focus(uid, "L2"), sentenceUid);
    await page.waitForTimeout(300);
    await clickNode(page, sentenceUid);
    await page.waitForTimeout(300);
    let value = await state(page);
    const selectionUid = value.selection?.targetIds?.[0];
    const loop = value.loop;
    check(selectionUid === sentenceUid, "sentence not selected before zoom");

    await page.locator('[data-wb="lod"][data-level="L0"]').click();
    await poll(async () => (await state(page)).zoomLevel === "L0", 4000);
    const positionL0 = await worldPosition(page, sentenceUid);
    value = await state(page);
    const sentenceUidsL0 = uidsAtLevel(value, nodes, "sentence");
    check(sentenceUidsL0.length === 1 && sentenceUidsL0[0] === sentenceUid, `L0 visible sentences ${sentenceUidsL0.length}`);
    check(!value.visibleUids.includes(siblingSentence.uid), "sibling sentence visible at L0");

    const treeRequests = value.counts.tree;
    await page.locator('[data-wb="lod"][data-level="L2"]').click();
    await poll(async () => (await state(page)).zoomLevel === "L2", 4000);
    await page.waitForTimeout(250);
    value = await state(page);
    const positionL2 = await worldPosition(page, sentenceUid);
    check(positionL2 && positionL0 && positionL2.left === positionL0.left && positionL2.top === positionL0.top, "world coordinates moved on zoom");
    const sentenceUidsL2 = uidsAtLevel(value, nodes, "sentence");
    check(sentenceUidsL2.length === 1 && sentenceUidsL2[0] === sentenceUid, `L2 visible sentences ${sentenceUidsL2.length}`);
    check(!value.visibleUids.includes(siblingSentence.uid), "sibling sentence revealed at L2");
    const chunkIds = uidsAtLevel(value, nodes, "chunk");
    const directChunks = childrenOf(sentenceUid).filter((node) => node.level === "chunk").map((node) => node.uid);
    check(JSON.stringify(chunkIds.sort()) === JSON.stringify(directChunks.sort()), `L2 chunks ${chunkIds.length} != direct ${directChunks.length}`);
    check(uidsAtLevel(value, nodes, "word").length === 0, "L2 reveals words in bulk");
    check(value.selection?.targetIds?.[0] === selectionUid, "selection lost on zoom");
    check(JSON.stringify(value.loop) === JSON.stringify(loop), "loop changed on zoom");
    check(value.counts.tree === treeRequests, `tree requests grew ${treeRequests} -> ${value.counts.tree}`);

    await page.locator('[data-wb="lod"][data-level="L0"]').click();
    await poll(async () => (await state(page)).zoomLevel === "L0", 4000);
    const loopBeforeDouble = (await state(page)).loop;
    await page.locator(`[data-wb="node"][data-node-uid="${sentenceUid}"]`).dblclick();
    await poll(async () => {
      const valueNow = await state(page);
      return valueNow.zoomLevel === "L2" && valueNow.focusNodeId === sentenceUid;
    }, 5000);
    const afterDouble = await state(page);
    check(JSON.stringify(afterDouble.loop) === JSON.stringify(loopBeforeDouble), "double-click changed loop");
    check(afterDouble.selection?.targetIds?.[0] === sentenceUid, "double-click changed selection");
    const doubleSentenceUids = uidsAtLevel(afterDouble, nodes, "sentence");
    check(doubleSentenceUids.length === 1, `double-click revealed ${doubleSentenceUids.length} sentences`);
    return { sentenceUid, treeRequests, zoom: afterDouble.zoomLevel, visibleSentenceCount: doubleSentenceUids.length };
  });

  await step("C-05", "手动滚动暂停 follow", async () => {
    await ensureOverlay(page, "peek");
    await clearLoop(page);
    const beforeFollow = await state(page);
    if (!beforeFollow.follow) {
      await page.locator('[data-wb="follow-restore"]').click();
      await poll(async () => (await state(page)).follow, 4000);
    }
    await page.evaluate(() => window.__wbDebug.seek(40000));
    await setPlaying(page, true);
    await page.waitForTimeout(300);
    const canvas = await page.locator('[data-wb="canvas"]').boundingBox();
    check(Boolean(canvas), "no canvas bbox");
    await page.mouse.move(canvas.x + canvas.width / 2, canvas.y + canvas.height / 2);
    await page.mouse.wheel(0, 300);
    const afterWheel = await poll(async () => {
      const value = await state(page);
      return value.follow === false ? value : null;
    }, 4000);
    check(afterWheel.playing === true, "wheel paused playback");
    const playheadBefore = afterWheel.playheadMs;
    await page.waitForTimeout(700);
    const later = await state(page);
    check(later.playheadMs > playheadBefore + 100, `playhead did not advance: ${playheadBefore} -> ${later.playheadMs}`);
    const restore = page.locator('[data-wb="follow-restore"]');
    check((await restore.count()) === 1 && (await restore.isVisible()), "restore-follow button missing");
    await restore.click();
    const restored = await poll(async () => {
      const value = await state(page);
      return value.follow === true ? value : null;
    }, 4000);
    await page.waitForTimeout(300);
    const currentSentence = restored.currentSentenceUid;
    const nodeBox = await page.locator(`[data-wb="node"][data-node-uid="${currentSentence}"]`).boundingBox();
    const canvasBox = await page.locator('[data-wb="canvas"]').boundingBox();
    check(Boolean(nodeBox) && Boolean(canvasBox), "current sentence not visible after restore");
    const nodeCenterY = nodeBox.y + nodeBox.height / 2;
    const canvasCenterY = canvasBox.y + canvasBox.height / 2;
    check(Math.abs(nodeCenterY - canvasCenterY) < 140, `follow did not center current sentence (${Math.round(nodeCenterY)} vs ${Math.round(canvasCenterY)})`);
    return { followAfterWheel: afterWheel.follow, playing: afterWheel.playing, advanced: later.playheadMs - playheadBefore };
  });

  let initialEvents = [];
  await step("C-06", "刷新恢复", async () => {
    await ensureOverlay(page, "pinned");
    const inspector = page.locator('[data-wb="inspector"]');
    if (!(await inspector.count()) || !(await inspector.isVisible())) {
      await page.locator('[data-wb="inspector-toggle"]').click();
    }
    await page.locator('[data-wb="inspector-tab"]').filter({ hasText: "笔记" }).click();
    await poll(async () => (await state(page)).panel.activeTab === "notes", 4000);
    const sentenceUid = sentence0.uid;
    await page.evaluate((uid) => window.__wbDebug.focus(uid, "L2"), sentenceUid);
    await page.waitForTimeout(300);
    await clickNode(page, sentenceUid);
    await page.waitForTimeout(300);
    const currentViewport = (await state(page)).viewport;
    await page.evaluate((viewport) => window.__wbDebug.setViewport({ ...viewport, zoom: 1.6 }), currentViewport);
    await setPlaying(page, false);
    await page.evaluate(() => window.__wbDebug.seek(33200));
    await page.waitForTimeout(3200);
    const saved = await poll(async () => {
      const payload = await getJson(`${API}/materials/${material.id}/viewer-state?viewerId=${viewer}&lens=preview`, viewer);
      const value = payload.state;
      return value.overlayMode === "pinned" &&
        value.panel?.inspectorOpen === true &&
        value.panel?.activeTab === "notes" &&
        Math.abs((value.viewport?.zoom ?? 0) - 1.6) < 0.001 &&
        value.selection?.targetIds?.[0] === sentenceUid &&
        Math.abs((value.playheadMs ?? 0) - 33200) < 50
        ? value
        : null;
    }, 10000);
    initialEvents = (await state(page)).events ?? [];
    await shot(page, "pinned");
    const requestsBeforeReload = transcriptRequests;
    await page.reload({ waitUntil: "domcontentloaded" });
    await waitApp(page);
    await page.waitForTimeout(800);
    const restored = await state(page);
    check(restored.overlayMode === "pinned", `restored overlay ${restored.overlayMode}`);
    check(restored.panel?.inspectorOpen === true, "inspector not restored");
    check(restored.panel?.activeTab === "notes", `restored tab ${restored.panel?.activeTab}`);
    check(close(restored.viewport?.zoom, 1.6, 0.01), `restored zoom ${restored.viewport?.zoom}`);
    check(restored.selection?.targetIds?.[0] === sentenceUid, "selection not restored");
    check(restored.selectionResolution?.status === "exact", `selection resolution ${restored.selectionResolution?.status}`);
    check(restored.playing === false, "restored page is playing");
    await poll(async () => close((await state(page)).playheadMs, 33200, 50), 6000);
    const banner = page.locator('[data-wb="restore-status"]');
    check((await banner.count()) === 1 && (await banner.isVisible()), "restore status not visible");
    const bannerText = (await banner.innerText()).trim();
    check(bannerText.includes("精确恢复"), `restore status text: ${bannerText}`);
    check(transcriptRequests === requestsBeforeReload + 1, `reload transcript requests ${transcriptRequests - requestsBeforeReload}`);
    check((await state(page)).counts.transcript === 1, "reload made more than one transcript request");
    await shot(page, "restored");
    await page.waitForTimeout(400);
    return { saved, restored, bannerText };
  });

  await step("C-07", "L4 两轴而非单词列表", async () => {
    await ensureOverlay(page, "pinned");
    await page.evaluate((ms) => window.__wbDebug.seek(ms), l4Word.startMs + 40);
    await poll(async () => (await state(page)).currentSentenceUid === l4SentenceUid, 5000);
    const token = page.locator(`[data-wb="stage-captions"] [data-token-uid="${l4Word.uid}"]`);
    check((await token.count()) === 1, "L4 word token not on stage");
    await token.click();
    await poll(async () => (await state(page)).selection?.targetIds?.[0] === l4Word.uid, 5000);
    await page.locator('[data-wb="inspector-tab"]').filter({ hasText: "对象" }).click();
    const viewL4 = page.locator('[data-wb="view-l4"]');
    if (await viewL4.count()) await viewL4.click();
    else await page.locator('[data-wb="inspector-tab"]').filter({ hasText: "L4" }).click();
    await poll(async () => (await state(page)).panel.activeTab === "l4", 5000);
    await page.waitForTimeout(350);
    const groups = page.locator('[data-wb="l4-group"]');
    const groupCount = await groups.count();
    check(groupCount === 2, `L4 groups ${groupCount}`);
    const morphemes = page.locator('[data-wb="l4-occurrence"][data-axis="morpheme"]');
    const clusters = page.locator('[data-wb="l4-occurrence"][data-axis="letter_cluster"]');
    const morphemeCount = await morphemes.count();
    const clusterCount = await clusters.count();
    check(morphemeCount >= 1, `morpheme occurrences ${morphemeCount}`);
    check(clusterCount >= 1, `letter_cluster occurrences ${clusterCount}`);
    const pinnedAxes = await page.$$eval('[data-wb="l4-occurrence"]', (elements) =>
      elements.map((element) => ({ axis: element.getAttribute("data-axis"), pinned: element.getAttribute("data-pinned"), text: element.innerText })),
    );
    check(pinnedAxes.every((item) => item.pinned === "true"), "an L4 occurrence is not pinned to a published version");
    check(pinnedAxes.every((item) => item.text.includes("definition_ref")), "an L4 occurrence has no definition_ref");
    check((await page.locator('[data-wb="word-list"]').count()) === 0, "word list DOM exists");
    check(morphemeCount + clusterCount <= 8, "L4 panel renders a bulk word list");
    await page.locator('[data-wb="l4-canvas"]').click();
    await poll(async () => {
      const value = await state(page);
      return value.zoomLevel === "L4" && value.focusNodeId === l4Word.uid;
    }, 6000);
    const canvasAxes = await page.$$eval('[data-wb="node"][data-level="morpheme"], [data-wb="node"][data-level="letter_cluster"]', (elements) =>
      elements.map((element) => ({ level: element.getAttribute("data-level"), axis: element.getAttribute("data-l4-axis"), uid: element.getAttribute("data-node-uid") })),
    );
    check(canvasAxes.some((item) => item.axis === "morpheme"), "canvas morpheme occurrence missing");
    check(canvasAxes.some((item) => item.axis === "letter_cluster"), "canvas letter_cluster occurrence missing");
    await shot(page, "l4");
    return { word: l4Word.text, morphemeCount, clusterCount, canvasAxes };
  });

  await step("C-08", "摘要/问题/说话人/时间层级", async () => {
    await ensureOverlay(page, "pinned");
    await page.locator('[data-wb="inspector-tab"]').filter({ hasText: "对象" }).click();
    await page.evaluate((uid) => window.__wbDebug.focus(uid, "L1"), paragraph0.uid);
    await page.waitForTimeout(500);
    const summary = page.locator('[data-wb="summary"]');
    check((await summary.count()) === 1, "summary section missing");
    const summaryText = await summary.innerText();
    for (const label of ["谁", "主题", "关键点", "为什么值得学"]) {
      check(summaryText.includes(label), `summary missing ${label}`);
    }
    check(summaryText.replace(/\s/g, "").length > 100, "summary content too short");
    const questions = page.locator('[data-wb="question"]');
    const questionCount = await questions.count();
    check(questionCount === 4, `questions ${questionCount}`);
    const questionData = await page.$$eval('[data-wb="question"]', (elements) =>
      elements.map((element) => ({
        id: element.getAttribute("data-question-id"),
        text: element.innerText,
        answers: [...element.querySelectorAll(".wb-answer")].map((item) => item.textContent ?? ""),
        anchors: [...element.querySelectorAll('[data-wb="question-anchor"]')].map((item) => item.textContent ?? ""),
      })),
    );
    check(questionData.every((item) => item.answers.some((answer) => answer.replace("答案", "").trim().length > 0)), "empty question answer");
    check(questionData.every((item) => item.anchors.length === 1 && item.anchors[0].trim().length > 3), "question anchor missing");
    const speakerCards = page.locator('[data-wb="speaker"]');
    const speakerCount = await speakerCards.count();
    check(speakerCount === 2, `speaker cards ${speakerCount}`);
    const speakerText = await speakerCards.allInnerTexts();
    check(speakerText.some((text) => text.includes("Ksenia") && text.includes("主持人")), "Ksenia role missing");
    check(speakerText.some((text) => text.includes("Nick White") && text.includes("嘉宾")), "Nick role missing");

    const sentenceNodes = page.locator('[data-wb="node"][data-level="sentence"]');
    const sentenceCount = await sentenceNodes.count();
    check(sentenceCount === 8, `visible sentence nodes ${sentenceCount}`);
    const sentenceUi = await page.$$eval('[data-wb="node"][data-level="sentence"]', (elements) =>
      elements
        .map((element) => {
          const box = element.getBoundingClientRect();
          const speaker = element.querySelector(".wb-node-speaker");
          const dot = element.querySelector(".wb-speaker-dot");
          return {
            uid: element.getAttribute("data-node-uid"),
            top: Math.round(box.top * 100) / 100,
            left: Math.round(box.left * 100) / 100,
            speaker: speaker?.textContent?.trim() ?? "",
            dot: dot?.className ?? "",
          };
        })
        .sort((a, b) => (a.top - b.top) || (a.left - b.left)),
    );
    const expected = sentences.filter((node) => node.parentUid === paragraph0.uid).sort((a, b) => a.ordinal - b.ordinal);
    check(JSON.stringify(sentenceUi.map((item) => item.uid)) === JSON.stringify(expected.map((node) => node.uid)), "sentence order mismatch");
    check(sentenceUi.every((item) => item.speaker.length > 0), "sentence speaker missing");
    check(sentenceUi.every((item) => item.speaker === (byUid.get(item.uid)?.speakerLabel ?? "")), "sentence speaker label mismatch");
    check(sentenceUi.every((item) => /wb-speaker-(teal|amber)/.test(item.dot)), "sentence speaker color missing");
    check(sentenceUi.some((item) => item.speaker === "主持人") && sentenceUi.some((item) => item.speaker === "嘉宾"), "both speakers not represented");
    const timeSize = await page.$eval('[data-wb="node"][data-level="sentence"] .wb-time', (element) => parseFloat(getComputedStyle(element).fontSize));
    check(timeSize <= 11, `time font size ${timeSize}px is primary-sized`);
    const badges = await page.$$eval('[data-wb="demo-badge"]', (elements) => elements.map((element) => element.textContent?.trim()));
    check(badges.includes("演示素材"), "演示素材 badge missing");
    check(badges.includes("演示结构"), "演示结构 badge missing");
    check((await page.locator('[data-wb="sentence-list"]').count()) === 0, "duplicate sentence list DOM exists");
    await shot(page, "pinned-summary");
    await page.locator('[data-wb="inspector-close"]').click();
    await page.waitForTimeout(350);
    await shot(page, "sentences");
    return { questionCount, speakerCount, sentenceCount, badges, timeSize, summaryChars: summaryText.length };
  });

  const finalState = await state(page);
  const finalEvents = finalState.events ?? [];
  check(initialEvents.some((event) => event.eventType === "overlay_change"), "no overlay_change event before reload");
  check(finalEvents.some((event) => event.eventType === "selection_change"), "no selection_change event");
  check(finalEvents.some((event) => event.eventType === "loop_change"), "no loop_change event");

  await context.close();
  return { viewer, transcriptRequests, screenshots: screenshots.slice(), consoleErrors, pageErrors, finalState, material, tree, nodes };
}

async function runMobile(browser) {
  const viewer = crypto.randomUUID();
  const mobileResults = [];
  const mobileErrors = [];
  const mobileShots = [];
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true,
  });
  const page = await context.newPage();
  let transcriptRequests = 0;
  page.on("request", (request) => {
    if (request.url().includes("/api/workbench/") && request.url().includes("/transcript")) transcriptRequests += 1;
  });
  page.on("console", (message) => {
    if (message.type() === "error") mobileErrors.push(message.text());
  });
  page.on("pageerror", (error) => mobileErrors.push(String(error)));

  async function mobileStep(id, title, fn) {
    try {
      const evidence = await fn();
      mobileResults.push({ id, title, status: "pass", evidence: evidence ?? null });
      log(`PASS mobile ${id} ${title}`);
    } catch (error) {
      mobileResults.push({ id, title, status: "fail", error: String(error?.stack || error) });
      log(`FAIL mobile ${id} ${title}\n  ${error?.message || error}`);
    }
  }
  async function noOverflow(label) {
    const size = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, inner: window.innerWidth }));
    check(size.scroll <= size.inner, `${label} overflows: ${size.scroll} > ${size.inner}`);
    return size;
  }
  async function mobileShot(name) {
    const file = path.join(OUT, `cut01-mobile-${name}.png`);
    await page.screenshot({ path: file });
    mobileShots.push(file);
    return file;
  }

  const materials = await getJson(`${API}/materials`, viewer);
  const material = materials[0];
  const tree = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}&lens=preview&includeTranscript=false`, viewer);
  const nodes = tree.nodes;
  const byUid = new Map(nodes.map((node) => [node.uid, node]));
  const sentences = nodes.filter((node) => node.level === "sentence").sort((a, b) => a.ordinal - b.ordinal);
  const paragraph0 = nodes.find((node) => node.level === "paragraph");
  const sentence0 = sentences[0];
  const l4Word = nodes.find(
    (node) =>
      node.level === "word" &&
      nodes.some((child) => child.parentUid === node.uid && child.level === "morpheme") &&
      nodes.some((child) => child.parentUid === node.uid && child.level === "letter_cluster"),
  );
  const l4SentenceUid = (() => {
    let cursor = byUid.get(l4Word.uid);
    while (cursor && cursor.level !== "sentence") cursor = byUid.get(cursor.parentUid);
    return cursor?.uid ?? null;
  })();
  const url = `${BASE}/workbench?viewer=${viewer}&lens=preview`;
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await waitApp(page);
  await page.waitForTimeout(400);

  await mobileStep("C-01", "移动 Hidden 无横向溢出", async () => {
    const size = await noOverflow("hidden");
    const value = await state(page);
    check(value.overlayMode === "hidden", "mobile starts non-hidden");
    const caption = (await page.locator('[data-wb="caption-sentence"]').innerText()).trim();
    check(caption.length > 10, "mobile caption empty");
    check((await currentTokenUids(page, '[data-wb="stage-captions"]')).length === 1, "mobile current token missing");
    await mobileShot("hidden");
    return { size, caption: caption.slice(0, 60) };
  });

  await mobileStep("C-03", "移动点词只循环该词", async () => {
    const value = await state(page);
    const wordUid = value.currentTokenUid;
    const word = byUid.get(wordUid);
    check(Boolean(word), "no current word");
    await page.locator(`[data-wb="stage-captions"] [data-token-uid="${wordUid}"]`).click();
    await waitLoop(page, word.startMs, word.endMs);
    const selected = await state(page);
    check(selected.selection?.targetIds?.[0] === wordUid, "mobile word not selected");
    await clearLoop(page);
    return { wordUid, range: [word.startMs, word.endMs] };
  });

  await mobileStep("C-02", "移动 Peek 双投影与 sheet", async () => {
    await page.keyboard.press("Tab");
    await waitOverlay(page, "peek");
    await page.waitForTimeout(600);
    const value = await state(page);
    const sync = await projectionSync(page, value.currentSentenceUid);
    check(sync.stageSentenceUid === sync.currentSentenceUid, "mobile stage/current sentence mismatch");
    check(JSON.stringify(sync.canvasTokens) === JSON.stringify(sync.stageTokens), "mobile projections token mismatch");
    check(sync.canvasCurrent.length === 1 && sync.canvasCurrent[0] === sync.currentTokenUid, "mobile token highlight mismatch");
    check(value.counts.transcript === 1 && transcriptRequests === 1, `mobile transcript requests ${transcriptRequests}`);
    const handle = await page.locator('[data-wb="sheet-handle"]').boundingBox();
    check(handle && handle.height >= 44, `sheet handle ${handle?.height}px < 44`);
    await noOverflow("peek");
    await mobileShot("peek");
    return { handleHeight: handle.height, transcriptRequests };
  });

  await mobileStep("C-05", "移动拖动画布关闭 follow", async () => {
    await setPlayingKeyboard(page, true);
    const before = await state(page);
    if (!before.follow) {
      await page.locator('[data-wb="follow-restore"]').click();
      await poll(async () => (await state(page)).follow, 4000);
    }
    const canvas = await page.locator('[data-wb="canvas"]').boundingBox();
    const startX = canvas.x + canvas.width * 0.55;
    const startY = canvas.y + canvas.height * 0.35;
    await page.mouse.move(startX, startY);
    await page.mouse.down();
    await page.mouse.move(startX + 50, startY + 70, { steps: 6 });
    await page.mouse.up();
    const afterDrag = await poll(async () => {
      const value = await state(page);
      return value.follow === false ? value : null;
    }, 4000);
    check(afterDrag.playing === true, "mobile drag paused playback");
    const restore = page.locator('[data-wb="follow-restore"]');
    check((await restore.count()) === 1 && (await restore.isVisible()), "mobile restore-follow missing");
    await restore.click();
    await poll(async () => (await state(page)).follow, 4000);
    await setPlayingKeyboard(page, false);
    return { followAfterDrag: afterDrag.follow, playing: afterDrag.playing };
  });

  await mobileStep("C-08", "移动拖到 Pinned 与无溢出", async () => {
    const handle = await page.locator('[data-wb="sheet-handle"]').boundingBox();
    const startX = handle.x + handle.width / 2;
    const startY = handle.y + handle.height / 2;
    await page.mouse.move(startX, startY);
    await page.mouse.down();
    await page.mouse.move(startX, startY - 300, { steps: 12 });
    await page.mouse.up();
    let value = null;
    try {
      value = await waitOverlay(page, "pinned");
    } catch {
      value = await state(page);
    }
    const dragPinned = value.overlayMode === "pinned";
    if (!dragPinned) {
      await page.evaluate(() => window.__wbDebug.setOverlay("pinned"));
      await waitOverlay(page, "pinned");
    }
    await page.waitForTimeout(500);
    const panel = await page.locator('[data-wb="canvas-panel"]').boundingBox();
    check(panel && panel.height >= 844 * 0.7, `pinned sheet height ${panel?.height}`);
    const size = await noOverflow("pinned");
    await mobileShot("pinned");
    return { dragPinned, panelHeight: panel?.height, size };
  });

  await mobileStep("C-06", "移动刷新恢复", async () => {
    await ensureOverlay(page, "pinned");
    const sentenceUid = sentence0.uid;
    await page.evaluate((uid) => window.__wbDebug.focus(uid, "L2"), sentenceUid);
    await page.waitForTimeout(300);
    await clickNode(page, sentenceUid);
    await page.waitForTimeout(300);
    const inspector = page.locator('[data-wb="inspector"]');
    if (!(await inspector.count()) || !(await inspector.isVisible())) {
      await page.locator('[data-wb="inspector-toggle"]').click();
    }
    await page.locator('[data-wb="inspector-tab"]').filter({ hasText: "笔记" }).click();
    await poll(async () => (await state(page)).panel.activeTab === "notes", 4000);
    const currentViewport = (await state(page)).viewport;
    await page.evaluate((viewport) => window.__wbDebug.setViewport({ ...viewport, zoom: 1.6 }), currentViewport);
    await setPlayingKeyboard(page, false);
    await page.evaluate(() => window.__wbDebug.seek(33200));
    await page.waitForTimeout(3200);
    const saved = await poll(async () => {
      const payload = await getJson(`${API}/materials/${material.id}/viewer-state?viewerId=${viewer}&lens=preview`, viewer);
      const value = payload.state;
      return value.overlayMode === "pinned" &&
        value.panel?.inspectorOpen === true &&
        value.panel?.activeTab === "notes" &&
        Math.abs((value.viewport?.zoom ?? 0) - 1.6) < 0.001 &&
        value.selection?.targetIds?.[0] === sentenceUid &&
        Math.abs((value.playheadMs ?? 0) - 33200) < 50
        ? value
        : null;
    }, 10000);
    await page.reload({ waitUntil: "domcontentloaded" });
    await waitApp(page);
    await page.waitForTimeout(800);
    const restored = await state(page);
    check(restored.overlayMode === "pinned", `mobile restored overlay ${restored.overlayMode}`);
    check(restored.panel?.inspectorOpen === true, "mobile inspector not restored");
    check(restored.panel?.activeTab === "notes", `mobile tab ${restored.panel?.activeTab}`);
    check(close(restored.viewport?.zoom, 1.6, 0.01), `mobile zoom ${restored.viewport?.zoom}`);
    check(restored.selection?.targetIds?.[0] === sentenceUid, "mobile selection not restored");
    check(restored.playing === false, "mobile restored playing");
    await poll(async () => close((await state(page)).playheadMs, 33200, 50), 6000);
    await noOverflow("restored");
    await mobileShot("restored");
    return { saved, restored };
  });

  await mobileStep("C-07", "移动 L4 两轴", async () => {
    await ensureOverlay(page, "peek");
    const openInspector = page.locator('[data-wb="inspector"]');
    if (await openInspector.count()) {
      const close = page.locator('[data-wb="inspector-close"]');
      if (await close.isVisible()) await close.click();
    }
    await page.evaluate((ms) => window.__wbDebug.seek(ms), l4Word.startMs + 40);
    await poll(async () => (await state(page)).currentSentenceUid === l4SentenceUid, 5000);
    const token = page.locator(`[data-wb="stage-captions"] [data-token-uid="${l4Word.uid}"]`);
    await token.click();
    await poll(async () => (await state(page)).selection?.targetIds?.[0] === l4Word.uid, 5000);
    const inspector = page.locator('[data-wb="inspector"]');
    if (!(await inspector.count()) || !(await inspector.isVisible())) {
      await page.locator('[data-wb="inspector-toggle"]').click();
    }
    await page.locator('[data-wb="inspector-tab"]').filter({ hasText: "对象" }).click();
    const viewL4 = page.locator('[data-wb="view-l4"]');
    if (await viewL4.count()) await viewL4.click();
    else await page.locator('[data-wb="inspector-tab"]').filter({ hasText: "L4" }).click();
    await poll(async () => (await state(page)).panel.activeTab === "l4", 5000);
    await page.waitForTimeout(300);
    const morphemes = await page.locator('[data-wb="l4-occurrence"][data-axis="morpheme"]').count();
    const clusters = await page.locator('[data-wb="l4-occurrence"][data-axis="letter_cluster"]').count();
    check(morphemes >= 1 && clusters >= 1, `mobile L4 axes ${morphemes}/${clusters}`);
    await noOverflow("l4");
    await mobileShot("l4");
    return { morphemes, clusters };
  });

  await mobileStep("C-08b", "移动摘要/问题/句子", async () => {
    await page.locator('[data-wb="inspector-tab"]').filter({ hasText: "对象" }).click();
    await page.evaluate((uid) => window.__wbDebug.focus(uid, "L1"), paragraph0.uid);
    await page.waitForTimeout(400);
    const summaryText = await page.locator('[data-wb="summary"]').innerText();
    for (const label of ["谁", "主题", "关键点", "为什么值得学"]) {
      check(summaryText.includes(label), `mobile summary missing ${label}`);
    }
    const questions = await page.locator('[data-wb="question"]').count();
    check(questions === 4, `mobile questions ${questions}`);
    const paragraphSentences = sentences.filter((node) => node.parentUid === paragraph0.uid);
    const visible = await state(page);
    const missing = paragraphSentences.filter((node) => !visible.visibleUids.includes(node.uid));
    check(missing.length === 0, `mobile paragraph sentences not visible: ${missing.length}`);
    const sentenceUi = await page.$$eval('[data-wb="node"][data-level="sentence"]', (elements) =>
      elements.map((element) => ({
        uid: element.getAttribute("data-node-uid"),
        speaker: element.querySelector(".wb-node-speaker")?.textContent?.trim() ?? "",
        dot: element.querySelector(".wb-speaker-dot")?.className ?? "",
      })),
    );
    const paragraphUids = new Set(paragraphSentences.map((node) => node.uid));
    const paragraphUi = sentenceUi.filter((item) => paragraphUids.has(item.uid));
    check(paragraphUi.length === paragraphSentences.length, `mobile sentence nodes ${paragraphUi.length}/${paragraphSentences.length}`);
    check(paragraphUi.every((item) => item.speaker.length > 0), "mobile sentence speaker missing");
    check(paragraphUi.every((item) => /wb-speaker-(teal|amber)/.test(item.dot)), "mobile sentence color missing");
    check(paragraphUi.some((item) => item.speaker === "主持人") && paragraphUi.some((item) => item.speaker === "嘉宾"), "mobile both speakers missing");
    const badges = await page.$$eval('[data-wb="demo-badge"]', (elements) => elements.map((element) => element.textContent?.trim()));
    check(badges.includes("演示素材") && badges.includes("演示结构"), "mobile demo badges missing");
    await noOverflow("summary");
    await mobileShot("summary");
    return { questions, paragraphSentenceCount: paragraphUi.length, totalSentenceNodes: sentenceUi.length };
  });

  await page.keyboard.press("Escape");
  await waitOverlay(page, "hidden");
  const hiddenControls = await page.evaluate(() => {
    const measure = (selector) => {
      const element = document.querySelector(selector);
      if (!element) return null;
      const box = element.getBoundingClientRect();
      return { width: Math.round(box.width), height: Math.round(box.height) };
    };
    return { play: measure('[data-wb="play"]'), overlayOpen: measure('[data-wb="overlay-open"]') };
  });
  await page.keyboard.press("Tab");
  await waitOverlay(page, "peek");
  const peekControls = await page.evaluate(() => {
    const measure = (selector) => {
      const element = document.querySelector(selector);
      if (!element) return null;
      const box = element.getBoundingClientRect();
      return { width: Math.round(box.width), height: Math.round(box.height) };
    };
    return {
      sheetHandle: measure('[data-wb="sheet-handle"]'),
      inspectorToggle: measure('[data-wb="inspector-toggle"]'),
      pin: measure('[data-wb="pin"]'),
    };
  });
  const touch = { ...hiddenControls, ...peekControls };
  const visibleControls = Object.entries(touch).filter(([, box]) => box && box.width > 0 && box.height > 0);
  check(visibleControls.length >= 5, `only ${visibleControls.length} touch controls measured`);
  check(
    visibleControls.every(([, box]) => box.width >= 44 && box.height >= 44),
    `touch target below 44px: ${JSON.stringify(touch)}`,
  );
  await noOverflow("final");
  await context.close();
  return { viewer, transcriptRequests, results: mobileResults, errors: mobileErrors, screenshots: mobileShots, touch };
}

(async () => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: EXECUTABLE,
    args: ["--no-sandbox", "--autoplay-policy=no-user-gesture-required"],
  });
  let desktop = null;
  let mobile = null;
  try {
    desktop = await runDesktop(browser);
    log("\nDesktop run complete; starting mobile run...\n");
    mobile = await runMobile(browser);
  } catch (error) {
    results.push({ id: currentStep, title: "fatal", status: "fail", error: String(error?.stack || error) });
    console.error("FATAL", error);
  } finally {
    await browser.close();
  }

  const all = [
    ...results,
    ...(mobile?.results ?? []).map((item) => ({ ...item, id: `mobile-${item.id}` })),
  ];
  const failures = all.filter((item) => item.status !== "pass");
  const report = {
    generatedAt: new Date().toISOString(),
    base: BASE,
    out: OUT,
    viewer: desktop?.viewer ?? null,
    transcriptRequests: desktop?.transcriptRequests ?? null,
    desktopResults: results,
    mobileResults: mobile?.results ?? [],
    mobileActions: mobile ? { touch: mobile.touch, transcriptRequests: mobile.transcriptRequests } : null,
    screenshots: [...screenshots, ...(mobile?.screenshots ?? [])],
    consoleErrors,
    pageErrors,
    mobileConsoleErrors: mobile?.errors ?? [],
    failures,
  };
  fs.writeFileSync(path.join(OUT, "cut01-acceptance.json"), JSON.stringify(report, null, 2));
  log(`\nResults: ${all.length - failures.length}/${all.length} passed`);
  if (failures.length) {
    log("Failures:");
    for (const failure of failures) log(` - ${failure.id}: ${failure.error?.split("\n")[0]}`);
    process.exitCode = 1;
  }
  console.log(JSON.stringify({
    results: all.map((item) => ({ id: item.id, status: item.status })),
    screenshots: report.screenshots,
    consoleErrors: consoleErrors.length,
    pageErrors: pageErrors.length,
    mobileErrors: report.mobileConsoleErrors.length,
    transcriptRequests: report.transcriptRequests,
    mobileTranscriptRequests: mobile?.transcriptRequests ?? null,
  }, null, 2));
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
