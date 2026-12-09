#!/usr/bin/env node
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");

const BASE = process.env.WB_BASE || "http://127.0.0.1:5173";
const API = process.env.WB_API || "http://127.0.0.1:8000/api/workbench";
const OUT = process.env.WB_OUT || "/data/shared/langlab/artifacts/preview-slice";
const viewer = crypto.randomUUID();
const consoleErrors = [];
const pageErrors = [];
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

async function levelCounts(page) {
  return page.$$eval('[data-testid="wb-node"]', (nodes) => {
    const counts = {};
    for (const node of nodes) {
      const level = node.dataset.level || "unknown";
      counts[level] = (counts[level] || 0) + 1;
    }
    return counts;
  });
}

async function visibleBoxes(page, level) {
  const canvas = await page.locator('[data-testid="wb-canvas"]').boundingBox();
  const boxes = await page.$$eval(`[data-testid="wb-node"][data-level="${level}"]`, (nodes) =>
    nodes.map((node) => {
      const rect = node.getBoundingClientRect();
      return {
        uid: node.dataset.uid,
        x: rect.x,
        y: rect.y,
        w: rect.width,
        h: rect.height,
        cx: rect.x + rect.width / 2,
        cy: rect.y + rect.height / 2,
      };
    }),
  );
  const safe = boxes.filter(
    (box) =>
      box.w > 1 &&
      box.h > 1 &&
      box.cx > canvas.x + 70 &&
      box.cx < canvas.x + canvas.width - 130 &&
      box.cy > canvas.y + 60 &&
      box.cy < canvas.y + canvas.height - 90,
  );
  return { canvas, boxes, safe };
}

async function clickUid(page, uid) {
  const locator = page.locator(`[data-testid="wb-node"][data-uid="${uid}"]`);
  await locator.waitFor({ state: "attached", timeout: 10000 });
  const box = await locator.boundingBox();
  if (!box) throw new Error(`node ${uid} has no box`);
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await page.waitForTimeout(120);
}

async function clickVisibleLevel(page, level, predicate = () => true) {
  const { safe } = await visibleBoxes(page, level);
  const candidates = safe.filter((box) => predicate(box));
  if (!candidates.length) throw new Error(`no visible ${level} node`);
  const chosen = candidates[Math.floor(candidates.length / 2)];
  await page.mouse.click(chosen.cx, chosen.cy);
  await page.waitForTimeout(120);
  return chosen.uid;
}

async function clickTextRow(page, uid) {
  const row = page.locator(`[data-testid="wb-text-row"][data-uid="${uid}"]`);
  await row.waitFor({ state: "attached", timeout: 10000 });
  await row.locator(".wb-text-time").click();
  await page.waitForTimeout(200);
}

function ancestorsOf(uid, nodeMap) {
  const chain = [];
  let node = nodeMap.get(uid);
  while (node) {
    chain.unshift(node);
    node = node.parentUid ? nodeMap.get(node.parentUid) : null;
  }
  return chain;
}

function sentenceFor(uid, nodeMap) {
  return ancestorsOf(uid, nodeMap).find((node) => node.level === "sentence") || null;
}

function descendants(rootUid, nodes) {
  const children = new Map();
  for (const node of nodes) {
    if (!node.parentUid) continue;
    if (!children.has(node.parentUid)) children.set(node.parentUid, []);
    children.get(node.parentUid).push(node);
  }
  const out = [];
  const queue = [...(children.get(rootUid) || [])];
  while (queue.length) {
    const node = queue.shift();
    out.push(node);
    queue.push(...(children.get(node.uid) || []));
  }
  return out;
}

(async () => {
  const materials = await getJson(`${API}/materials`);
  check(materials.length > 0, "demo material exists");
  const material = materials[0];
  const initialTree = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`);
  const nodeMap = new Map(initialTree.nodes.map((node) => [node.uid, node]));
  check(initialTree.nodes.length === 1010, "seed structure has 1010 nodes");
  check(initialTree.version.versionNo === 1 && initialTree.isHistorical === false, "clean current structure v1");
  check(initialTree.overlays.length === 0 && initialTree.annotations.length === 0, "clean personal layer");

  const browser = await chromium.launch({ headless: true, executablePath: "/usr/bin/chromium" });
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    acceptDownloads: true,
    locale: "zh-CN",
  });
  const page = await context.newPage();
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text());
  });
  page.on("pageerror", (error) => pageErrors.push(error.message));

  try {
    await page.goto(`${BASE}/workbench?viewer=${viewer}`, { waitUntil: "domcontentloaded" });
    await waitApp(page);
    await waitSaved(page);

    note("P-01 结构画布优先");
    {
      const canvas = await page.locator('[data-testid="wb-canvas"]').boundingBox();
      const video = await page.locator('[data-testid="wb-video"]').boundingBox();
      const stage = await page.locator('[data-testid="wb-stage"]').boundingBox();
      const viewport = page.viewportSize();
      check(canvas.width / viewport.width >= 0.6, `canvas width ${Math.round(canvas.width)}px is >= 60% of viewport`);
      check(video.x > viewport.width * 0.6, "video is docked to the right, not centered");
      check(stage.x > canvas.x + canvas.width, "stage/dock is separate from the canvas");
      const counts = await levelCounts(page);
      check(counts.material === 1 && counts.summary === 1, "material root and summary visible");
      check(counts.chapter === 4 && counts.paragraph === 12, "four chapters and twelve paragraphs visible at L0");
      const edges = await page.locator(".wb-canvas-svg path").count();
      check(edges >= 17, "branch edges connect the tree");
      const chapterX = await page.locator('[data-testid="wb-node"][data-level="chapter"]').first().evaluate((el) => el.getBoundingClientRect().x);
      const paragraphX = await page.locator('[data-testid="wb-node"][data-level="paragraph"]').first().evaluate((el) => el.getBoundingClientRect().x);
      check(paragraphX > chapterX, "hierarchy advances by columns, not an indented list");
      const textRow = await page.locator('[data-testid="wb-text-row"]').first().boundingBox();
      check(textRow.x > viewport.width * 0.6, "subtitle list lives in the right dock, not the canvas");
      results.push(["P-01", "canvas-first branching tree", "pass"]);
    }

    note("P-02 连续语义缩放");
    {
      const targetChapterUid = await clickVisibleLevel(page, "chapter", (box) => (nodeMap.get(box.uid)?.startMs || 0) > 0);
      const selectedBefore = await selectionText(page);
      const urlBefore = page.url();
      check(selectedBefore.includes("章"), "chapter selected before zoom");
      check(nodeMap.get(targetChapterUid)?.level === "chapter", "selected node is a chapter");
      const counts = [await page.locator('[data-testid="wb-node"]').count()];
      const expectations = [
        ["wb-lod-L1", "sentence"],
        ["wb-lod-L2", "chunk"],
        ["wb-lod-L3", "word"],
        ["wb-lod-L4", "letter_cluster"],
      ];
      for (const [testid, level] of expectations) {
        await page.locator(`[data-testid="${testid}"]`).click();
        await page.waitForTimeout(220);
        const levelCount = await page.locator(`[data-testid="wb-node"][data-level="${level}"]`).count();
        check(levelCount > 0, `${level} appears at ${testid.slice(-2)}`);
        check((await selectionText(page)) === selectedBefore, `selection preserved at ${testid.slice(-2)}`);
        counts.push(await page.locator('[data-testid="wb-node"]').count());
      }
      check(counts.every((value, index) => index === 0 || value > counts[index - 1]), `visible nodes grow ${counts.join(" -> ")}`);
      check(page.url() === urlBefore, "no page navigation during zoom");
      await page.locator('[data-testid="wb-lod-L0"]').click();
      await page.waitForTimeout(150);
      const beforeWheel = await page.locator('[data-testid="wb-node"]').count();
      const canvas = await page.locator('[data-testid="wb-canvas"]').boundingBox();
      await page.mouse.move(canvas.x + canvas.width / 2, canvas.y + canvas.height / 2);
      await page.mouse.wheel(0, -1600);
      await page.waitForTimeout(350);
      const afterWheel = await page.locator('[data-testid="wb-node"]').count();
      check(afterWheel > beforeWheel, "wheel zoom continuously reveals deeper nodes");
      check((await selectionText(page)) === selectedBefore, "wheel zoom preserves selection");
      await page.locator('[data-testid="wb-lod-L0"]').click();
      results.push(["P-02", "continuous semantic zoom with selection preserved", "pass"]);
    }

    note("P-03 三处联动与任意对象定位");
    let chunkUid = null;
    let wordUid = null;
    let chunkSentence = null;
    {
      const chapterUid = await clickVisibleLevel(page, "chapter", (box) => (nodeMap.get(box.uid)?.startMs || 0) > 50000);
      check(nodeMap.get(chapterUid)?.startMs > 50000, "late chapter selected for seek test");
      await page.locator('[data-testid="wb-lod-L2"]').click();
      await page.waitForTimeout(250);
      const visible = await visibleBoxes(page, "chunk");
      const candidates = visible.safe.filter((box) => nodeMap.get(box.uid)?.startMs > 0);
      check(candidates.length > 0, "late chunk visible at L2");
      const candidate = candidates[Math.floor(candidates.length / 2)];
      await page.mouse.click(candidate.cx, candidate.cy);
      await page.waitForTimeout(200);
      chunkUid = candidate.uid;
      const chunk = nodeMap.get(chunkUid);
      chunkSentence = sentenceFor(chunkUid, nodeMap);
      check((await levelChip(page)) === "语块", "inspector shows chunk");
      check((await selectionText(page)).includes("语块"), "status bar shows chunk");
      check((await clockText(page)) !== "0:00 / 3:44", "click seeks the playhead");
      const selectedCanvas = await page.locator('[data-testid="wb-node"].selected').getAttribute("data-uid");
      check(selectedCanvas === chunkUid, "canvas highlights the same chunk");
      const selectedRow = await page.locator('[data-testid="wb-text-row"].selected').getAttribute("data-uid");
      check(selectedRow === chunkSentence.uid, "text track highlights the containing sentence");
      const strip = await page.locator('[data-testid="wb-text-selection"]').innerText();
      check(strip.includes("语块选中"), "text dock shows the selected chunk");
      await page.locator('[data-testid="wb-lod-L3"]').click();
      await page.waitForTimeout(250);
      const words = await visibleBoxes(page, "word");
      const underChunk = words.safe.filter((box) => ancestorsOf(box.uid, nodeMap).some((node) => node.uid === chunkUid));
      check(underChunk.length > 0, "word under selected chunk visible");
      const wordBox = underChunk[Math.floor(underChunk.length / 2)];
      await page.mouse.click(wordBox.cx, wordBox.cy);
      await page.waitForTimeout(200);
      wordUid = wordBox.uid;
      check((await levelChip(page)) === "词", "inspector switches to word");
      const rowAfterWord = await page.locator('[data-testid="wb-text-row"].selected').getAttribute("data-uid");
      check(rowAfterWord === chunkSentence.uid, "text track still highlights containing sentence at word level");
      check((await selectionText(page)).includes("词"), "status bar follows word selection");
      results.push(["P-03", "seek + canvas/text/inspector selection sync", "pass"]);
    }

    note("P-04 笔记锚点与徽标");
    let noteText = null;
    {
      await page.locator('[data-testid="wb-lod-L2"]').click();
      await page.waitForTimeout(250);
      let chunk = null;
      try {
        chunk = await clickVisibleLevel(page, "chunk", (box) => (nodeMap.get(box.uid)?.startMs || 0) > 0);
      } catch {
        await page.locator('[data-testid="wb-lod-L0"]').click();
        await clickVisibleLevel(page, "chapter", (box) => (nodeMap.get(box.uid)?.startMs || 0) > 0);
        await page.locator('[data-testid="wb-lod-L2"]').click();
        await page.waitForTimeout(250);
        chunk = await clickVisibleLevel(page, "chunk", (box) => (nodeMap.get(box.uid)?.startMs || 0) > 0);
      }
      chunkUid = chunk;
      chunkSentence = sentenceFor(chunkUid, nodeMap);
      check((await levelChip(page)) === "语块", "chunk selected for note");
      const node = page.locator(`[data-testid="wb-node"][data-uid="${chunkUid}"]`);
      const before = Number(await node.getAttribute("data-note-count") || 0);
      noteText = `验收笔记-${Date.now()}`;
      await page.locator('[data-testid="wb-note-input"]').fill(noteText);
      await page.locator('[data-testid="wb-note-save"]').click();
      await page.waitForFunction(
        (text) => [...document.querySelectorAll('[data-testid="wb-note"]')].some((el) => el.textContent?.includes(text)),
        noteText,
        { timeout: 12000 },
      );
      await page.waitForFunction(
        ({ uid, count }) => Number(document.querySelector(`[data-testid="wb-node"][data-uid="${uid}"]`)?.getAttribute("data-note-count") || 0) === count,
        { uid: chunkUid, count: before + 1 },
        { timeout: 12000 },
      );
      check(true, "note saved and canvas badge incremented");
      const foot = await page.locator(".wb-note-foot").first().innerText();
      check(foot.includes("锚点 v1"), "note foot shows anchor v1");
      const tree = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`);
      const annotation = tree.annotations.find((item) => item.kind === "note" && item.targets.some((target) => target.segmentUid === chunkUid));
      check(!!annotation, "note exists in API");
      check(annotation.targets[0].contentVersionId === initialTree.version.id, "note target binds canonical v1 id");
      await waitSaved(page);
      const clockBefore = await clockText(page);
      const stateBeforeReload = await getJson(`${API}/state?materialId=${material.id}&viewerId=${viewer}`);
      check(stateBeforeReload.playheadMs > 0, "playhead saved before reload");
      await page.reload({ waitUntil: "domcontentloaded" });
      await waitApp(page);
      await page.waitForSelector('[data-testid="wb-note"]', { timeout: 12000 });
      const savedText = await page.locator('[data-testid="wb-note"]').first().innerText();
      check(savedText.includes(noteText), "note survives reload");
      check((await levelChip(page)) === "语块", "selection restored after reload");
      check((await page.locator('[data-testid="wb-text-selection"]').innerText()).includes("语块选中"), "text dock restores chunk selection");
      const state = await getJson(`${API}/state?materialId=${material.id}&viewerId=${viewer}`);
      check(state.selection?.uid === chunkUid, "viewer state stores chunk selection");
      check(Math.abs(state.playheadMs - stateBeforeReload.playheadMs) < 50, "playhead restored after reload");
      check((await clockText(page)) !== "0:00 / 3:44" || clockBefore === "0:00 / 3:44", "clock reflects restored playhead");
      results.push(["P-04", "note anchor v1 + badge + reload persistence", "pass"]);
    }

    note("P-05 镜头状态保持与视角记忆");
    {
      const previewBand = bandOf(await statusText(page));
      const previewSelection = await selectionText(page);
      const previewClock = await clockText(page);
      for (let index = 0; index < 4; index += 1) {
        await page.locator('[data-testid="wb-zoom-in"]').click();
        await page.waitForTimeout(80);
      }
      const zoomedBand = bandOf(await statusText(page));
      check(zoomedBand !== previewBand, `preview zoom changes band ${previewBand} -> ${zoomedBand}`);
      await page.locator('[data-testid="wb-lens-learn"]').click();
      await page.waitForTimeout(150);
      check((await statusText(page)).includes("镜头 Learn"), "switched to Learn lens");
      await page.locator('[data-testid="wb-lod-L0"]').click();
      await page.waitForTimeout(200);
      const learnBand = bandOf(await statusText(page));
      check(learnBand === "L0", "Learn lens has its own L0 viewport");
      await page.locator('[data-testid="wb-lens-preview"]').click();
      await page.waitForTimeout(200);
      check(bandOf(await statusText(page)) === zoomedBand, "Preview viewport restored on lens switch");
      check((await selectionText(page)) === previewSelection, "selection preserved across lenses");
      check((await clockText(page)) === previewClock, "playhead preserved across lenses");
      check((await page.locator('[data-testid="wb-note"]').first().innerText()).includes(noteText), "note preserved across lenses");
      await waitSaved(page);
      const state = await getJson(`${API}/state?materialId=${material.id}&viewerId=${viewer}`);
      check(state.activeLens === "preview", "saved active lens is Preview");
      check(state.viewportByLens.preview?.zoom !== state.viewportByLens.learn?.zoom, "two lenses store distinct viewports");
      check(state.selection?.uid === chunkUid, "saved selection is chunk");
      check(state.playheadMs > 0, "saved playhead is non-zero");
      await page.reload({ waitUntil: "domcontentloaded" });
      await waitApp(page);
      await waitSaved(page);
      check(bandOf(await statusText(page)) === zoomedBand, "Preview viewport survives reload");
      check((await selectionText(page)) === previewSelection, "selection survives reload");
      check((await page.locator('[data-testid="wb-note"]').first().innerText()).includes(noteText), "note survives reload after lens switch");
      await page.locator('[data-testid="wb-lens-learn"]').click();
      await page.waitForTimeout(200);
      check(bandOf(await statusText(page)) === "L0", "Learn viewport memory survives reload");
      await page.locator('[data-testid="wb-lens-preview"]').click();
      await page.waitForTimeout(200);
      results.push(["P-05", "lens/state/viewport memory", "pass"]);
    }

    note("P-06 三轨独立与视频常驻");
    {
      await page.locator('[data-testid="wb-track-text"]').click();
      await page.waitForTimeout(120);
      check(await page.locator(".wb-text-track.off").count() === 1, "text track can be hidden");
      check(await page.locator(".wb-video-wrap.off").count() === 0, "hiding text does not auto-hide video");
      check((await page.locator('[data-testid="wb-stage"]').boundingBox()).height > 100, "stage remains docked");
      await page.locator('[data-testid="wb-track-text"]').click();
      await page.locator('[data-testid="wb-track-audio"]').click();
      await page.waitForTimeout(120);
      check(await page.locator(".wb-wave.off").count() === 1, "audio track can be hidden");
      check(await page.locator(".wb-video-wrap.off").count() === 0, "hiding audio does not auto-hide video");
      await page.locator('[data-testid="wb-track-audio"]').click();
      await page.locator('[data-testid="wb-track-video"]').click();
      await page.waitForTimeout(120);
      check(await page.locator(".wb-video-wrap.off").count() === 1, "video can be hidden manually");
      check(await page.locator('.wb-video-restore').isVisible(), "video restore control remains visible");
      check(await page.locator(".wb-text-track.off").count() === 0, "video off leaves text track on");
      check(await page.locator(".wb-wave.off").count() === 0, "video off leaves audio track on");
      await waitSaved(page);
      const stateBefore = await getJson(`${API}/state?materialId=${material.id}&viewerId=${viewer}`);
      check(stateBefore.tracks.video === false, "video-off persisted to viewer state");
      await page.reload({ waitUntil: "domcontentloaded" });
      await waitApp(page);
      await waitSaved(page);
      check(await page.locator(".wb-video-wrap.off").count() === 1, "video-off survives reload");
      check(await page.locator('.wb-video-restore').isVisible(), "restore button survives reload");
      check((await page.locator('[data-testid="wb-stage"]').boundingBox()).height > 100, "video panel was not auto-removed");
      await page.locator('.wb-video-restore').click();
      await waitSaved(page);
      check(await page.locator(".wb-video-wrap.off").count() === 0, "video restored manually");
      results.push(["P-06", "independent tracks + video panel persistence", "pass"]);
    }

    note("P-07 个人切分/合并与引用导出");
    {
      const tree = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`);
      const byUid = new Map(tree.nodes.map((node) => [node.uid, node]));
      const splitSentence = tree.nodes
        .filter((node) => node.level === "sentence" && !node.virtual)
        .sort((a, b) => a.ordinal - b.ordinal)
        .find((node) => {
          const children = tree.nodes.filter((child) => child.parentUid === node.uid && child.level === "chunk");
          return children.length >= 2;
        });
      check(!!splitSentence, "sentence with at least two canonical chunks");
      await clickTextRow(page, splitSentence.uid);
      check((await levelChip(page)) === "句", "sentence selected through text track");
      const options = await page.locator('[data-testid="wb-split-boundary"] option').count();
      check(options >= 3, "split boundaries offered from canonical children");
      await page.locator('[data-testid="wb-split-boundary"]').selectOption({ index: 1 });
      await page.locator('[data-testid="wb-split-apply"]').click();
      const splitTree = await poll(async () => {
        const value = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`);
        return value.overlays.length === 1 ? value : null;
      });
      check(splitTree.nodes.filter((node) => node.virtual).length === 2, "split renders two virtual nodes");
      check(splitTree.nodes.filter((node) => !node.virtual).length === 1010, "canonical node count unchanged after split");
      const overlay = splitTree.overlays[0];
      check(overlay.origin === "personal" && overlay.status === "draft", "overlay carries origin/status");
      check(overlay.baseVersionId === initialTree.version.id, "overlay keeps base_version_id");
      check(!JSON.stringify(overlay.proposedChange).toLowerCase().includes("text"), "overlay references only, no copied text");
      await page.waitForFunction(
        () => document.querySelectorAll('[data-testid="wb-overlay"]').length === 1,
        null,
        { timeout: 12000 },
      );
      check(await page.locator('[data-testid="wb-overlay"]').count() === 1, "overlay listed in inspector");
      const [download] = await Promise.all([
        page.waitForEvent("download", { timeout: 12000 }),
        page.locator('[data-testid="wb-overlay-export"]').click(),
      ]);
      const exportPath = path.join(OUT, "personal-overlay-export.json");
      await download.saveAs(exportPath);
      const exported = JSON.parse(fs.readFileSync(exportPath, "utf8"));
      check(exported.schema === "langlab.workbench.personal-overlay.v1", "exported JSON has schema");
      check(exported.overlays.length === 1 && exported.overlays[0].id === overlay.id, "exported JSON references the overlay");
      check(!JSON.stringify(exported).toLowerCase().includes("text_surface"), "exported JSON contains no text_surface");
      await page.locator('[data-testid="wb-overlay-delete"]').click();
      await poll(async () => (await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`)).overlays.length === 0);
      const restored = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`);
      check(restored.nodes.filter((node) => node.virtual).length === 0, "deleting overlay restores canonical tree");
      check(restored.nodes.filter((node) => !node.virtual).length === 1010, "canonical count still unchanged");

      await clickTextRow(page, splitSentence.uid);
      await page.locator('[data-testid="wb-lod-L2"]').click();
      await page.waitForTimeout(250);
      const firstChild = restored.nodes
        .filter((node) => node.parentUid === splitSentence.uid && node.level === "chunk")
        .sort((a, b) => a.ordinal - b.ordinal)[0];
      await clickUid(page, firstChild.uid);
      check((await levelChip(page)) === "语块", "chunk selected for merge");
      check(await page.locator('[data-testid="wb-merge-apply"]').isEnabled(), "adjacent sibling merge available");
      await page.locator('[data-testid="wb-merge-apply"]').click();
      const mergedTree = await poll(async () => {
        const value = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`);
        return value.overlays.length === 1 ? value : null;
      });
      const virtual = mergedTree.nodes.filter((node) => node.virtual);
      check(virtual.length === 1 && virtual[0].label === "个人合并", "merge renders one virtual merged node");
      check(mergedTree.nodes.filter((node) => !node.virtual).length === 1010, "canonical count unchanged after merge");
      await page.locator('[data-testid="wb-overlay-delete"]').click();
      await poll(async () => (await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`)).overlays.length === 0);
      check((await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`)).nodes.filter((node) => node.virtual).length === 0, "merge deletion restores canonical tree");
      results.push(["P-07", "personal split/merge/export/delete", "pass"]);
    }

    note("P-08 升版不静默改写旧引用");
    {
      const tree = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`);
      const splitSentence = tree.nodes
        .filter((node) => node.level === "sentence" && !node.virtual)
        .sort((a, b) => a.ordinal - b.ordinal)
        .find((node) => tree.nodes.filter((child) => child.parentUid === node.uid && child.level === "chunk").length >= 2);
      await clickTextRow(page, splitSentence.uid);
      await page.locator('[data-testid="wb-split-boundary"]').selectOption({ index: 1 });
      await page.locator('[data-testid="wb-split-apply"]').click();
      await poll(async () => (await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`)).overlays.length === 1);
      await page.locator('[data-testid="wb-track-video"]').click();
      await page.locator('[data-testid="wb-track-video"]').click();
      await page.locator('[data-testid="wb-simulate-version"]').click();
      await page.waitForTimeout(250);
      await page.locator('[data-testid="wb-simulate-version"]').click();
      await poll(async () => {
        const versions = await getJson(`${API}/versions?materialId=${material.id}`);
        return versions.length >= 2;
      });
      await page.waitForSelector('[data-testid="wb-stale-banner"]', { timeout: 15000 });
      const banner = await page.locator('[data-testid="wb-stale-banner"]').innerText();
      check(banner.includes("基于 v1"), "stale banner points at v1");
      check((await statusText(page)).includes("结构 v2"), "current structure advanced to v2");
      const v2 = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}`);
      check(v2.version.versionNo === 2 && !v2.isHistorical, "v2 is current");
      check(v2.nodes.filter((node) => node.virtual).length === 0, "v2 does not silently apply old split");
      const staleNote = v2.annotations.find((annotation) => annotation.kind === "note");
      check(staleNote.basedOnOldVersion === true, "old note flagged basedOnOldVersion");
      check(staleNote.targets[0].contentVersionId === initialTree.version.id, "old note still targets v1");
      const staleOverlay = v2.overlays.find((item) => item.basedOnOldVersion);
      check(!!staleOverlay, "old overlay flagged basedOnOldVersion");
      check(!JSON.stringify(staleOverlay.proposedChange).toLowerCase().includes("text"), "stale overlay still references only");
      check(await page.locator('[data-testid="wb-overlay-stale"]').count() === 1, "overlay shows 基于旧版本 badge");
      await page.locator('[data-testid="wb-stale-select"]').click();
      await page.waitForTimeout(250);
      check(await page.locator('[data-testid="wb-note-stale"]').isVisible(), "note shows 基于旧版本 badge");
      const versions = await getJson(`${API}/versions?materialId=${material.id}`);
      const v1 = versions.find((version) => version.versionNo === 1);
      await page.locator('[data-testid="wb-version-select"]').selectOption(v1.id);
      await page.waitForSelector('[data-testid="wb-history-flag"]', { timeout: 12000 });
      const v1Tree = await getJson(`${API}/materials/${material.id}/tree?viewerId=${viewer}&versionId=${v1.id}`);
      check(v1Tree.isHistorical === true, "v1 opens as historical read-only");
      check(v1Tree.nodes.filter((node) => node.virtual).length === 2, "v1 view restores old split references");
      check(v1Tree.annotations.find((annotation) => annotation.kind === "note").basedOnOldVersion === false, "note is current on v1");
      check(await page.locator('[data-testid="wb-note-stale"]').count() === 0, "no stale badge on v1");
      check(await page.locator(".wb-active-badge").count() >= 1, "overlay active on v1");
      check((await page.locator(".wb-note-hint").first().innerText()).includes("历史版本只读"), "v1 UI explains read-only");
      await page.locator('[data-testid="wb-version-select"]').selectOption("current");
      await page.waitForFunction(
        () => !document.querySelector('[data-testid="wb-history-flag"]') && document.querySelector('[data-testid="wb-status"]')?.textContent?.includes("结构 v2"),
        null,
        { timeout: 12000 },
      );
      check((await statusText(page)).includes("结构 v2"), "returned to current v2");
      results.push(["P-08", "canonical upgrade keeps old references", "pass"]);
    }

    check(consoleErrors.length === 0, `zero console errors (${consoleErrors.join(" | ") || "none"})`);
    check(pageErrors.length === 0, `zero page errors (${pageErrors.join(" | ") || "none"})`);

    const report = {
      viewer,
      materialId: material.id,
      generatedAt: new Date().toISOString(),
      results,
      consoleErrors,
      pageErrors,
    };
    fs.writeFileSync(path.join(OUT, "acceptance-results.json"), JSON.stringify(report, null, 2));
    console.log("\nALL ACCEPTANCE CHECKS PASSED");
    console.log(JSON.stringify(report, null, 2));
  } catch (error) {
    await page.screenshot({ path: path.join(OUT, "acceptance-failure.png"), fullPage: true }).catch(() => undefined);
    fs.writeFileSync(
      path.join(OUT, "acceptance-failure.json"),
      JSON.stringify({ viewer, results, consoleErrors, pageErrors, error: String(error.stack || error) }, null, 2),
    );
    console.error("\nACCEPTANCE FAILED:", error);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();
