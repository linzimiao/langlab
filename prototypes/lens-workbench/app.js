(function () {
  "use strict";

  const DATA = window.WORKBENCH_DATA;
  if (!DATA) return;

  const LENSES = ["preview", "learn", "review", "recite", "create"];
  const LENS_LABEL = {
    preview: "Preview · 预览",
    learn: "Learn · 学习",
    review: "Review · 复习",
    recite: "Recite · 复述",
    create: "Create · 创作",
  };
  const TAG_LABEL = { core: "核心", evidence: "例证", detail: "细节" };
  const ZOOM_LEVELS = [0.85, 1, 1.2, 1.4];
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.prototype.slice.call((root || document).querySelectorAll(sel));
  const clamp = (n, min, max) => Math.min(max, Math.max(min, n));

  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  function stripWord(token) {
    return String(token || "")
      .toLowerCase()
      .replace(/^[^a-z']+/, "")
      .replace(/[^a-z']+$/, "");
  }

  function fmt(seconds) {
    const value = clamp(Number(seconds) || 0, 0, DATA.meta.duration);
    const m = Math.floor(value / 60);
    const s = Math.floor(value % 60);
    return String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0");
  }

  function clock(seconds) {
    const value = Math.max(0, Number(seconds) || 0);
    const m = Math.floor(value / 60);
    const s = Math.floor(value % 60);
    return String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0");
  }

  function buildWords(sentence) {
    const tokens = sentence.text.trim().split(/\s+/);
    const weights = tokens.map(function (token) {
      return Math.max(2, stripWord(token).length) + 1;
    });
    const total = weights.reduce(function (sum, weight) {
      return sum + weight;
    }, 0);
    let cursor = sentence.start;
    return tokens.map(function (token, index) {
      const duration = ((sentence.end - sentence.start) * weights[index]) / total;
      const word = {
        text: token,
        key: stripWord(token),
        index: index,
        start: cursor,
        end: cursor + duration,
      };
      cursor += duration;
      return word;
    });
  }

  const sentences = [];
  DATA.chapters.forEach(function (chapter, chapterIndex) {
    chapter.sentences.forEach(function (raw) {
      const words = buildWords(raw);
      const item = Object.assign({}, raw, {
        words: words,
        heat: words.length >= 13 ? 3 : words.length >= 9 ? 2 : 1,
        chapterId: chapter.id,
        chapterTitle: chapter.title,
        chapterIndex: chapterIndex,
        globalIndex: sentences.length,
      });
      sentences.push(item);
    });
  });
  const byId = new Map(sentences.map(function (sentence) {
    return [sentence.id, sentence];
  }));

  const state = {
    lens: "preview",
    sel: { type: "sentence", sentenceId: "s2" },
    time: byId.get("s2") ? byId.get("s2").start : 0,
    playing: false,
    speed: 1,
    loop: false,
    loopKind: "sentence",
    loopRange: null,
    loopSentenceId: null,
    zoom: 1,
    tracks: { text: true, audio: true, video: true },
    layers: { tree: true, subtitle: true, inspector: true, translation: true, heat: false },
    split: false,
    playlist: [],
    review: {
      sid: null,
      blankIndex: 0,
      revealed: false,
      feedback: null,
      draft: "",
      attempts: 0,
      reveals: 0,
      correct: 0,
      log: [],
    },
    recording: { on: false, secs: 0, timer: null, score: null },
    exportJson: "",
    toastTimer: null,
    lastActiveId: null,
  };

  const els = {
    body: document.body,
    media: $("#media"),
    stage: $("#stage"),
    tree: $("#tree"),
    minimapTrack: $("#minimapTrack"),
    minimapPlayhead: $("#minimapPlayhead"),
    sentenceStrip: $("#sentenceStrip"),
    subtitleLayer: $("#subtitleLayer"),
    inspector: $("#inspector"),
    dock: $("#lensDock"),
    playBtn: $("#playBtn"),
    playIcon: $("#playIcon"),
    timeLabel: $("#timeLabel"),
    seekBar: $("#seekBar"),
    speedSel: $("#speedSel"),
    loopBtn: $("#loopBtn"),
    trackBtn: $("#trackBtn"),
    layerBtn: $("#layerBtn"),
    aiBtn: $("#aiBtn"),
    trackPop: $("#trackPop"),
    layerPop: $("#layerPop"),
    trackText: $("#trackText"),
    trackAudio: $("#trackAudio"),
    trackVideo: $("#trackVideo"),
    layerTree: $("#layerTree"),
    layerSubtitle: $("#layerSubtitle"),
    layerInspector: $("#layerInspector"),
    layerTranslation: $("#layerTranslation"),
    layerHeat: $("#layerHeat"),
    resetTracks: $("#resetTracks"),
    zoomOut: $("#zoomOut"),
    zoomIn: $("#zoomIn"),
    zoomLabel: $("#zoomLabel"),
    videoRestore: $("#videoRestore"),
    reciteCover: $("#reciteCover"),
    trackStatus: $("#trackStatus"),
    statePill: $("#statePill"),
    stateBadge: $("#stateBadge"),
    toast: $("#toast"),
    aiDrawer: $("#aiDrawer"),
    aiClose: $("#aiClose"),
    aiThread: $("#aiThread"),
    aiForm: $("#aiForm"),
    aiInput: $("#aiInput"),
    capBadge: $("#capBadge"),
    metaLine: $("#metaLine"),
    sentenceCount: $("#sentenceCount"),
  };

  let subWordEls = [];
  let lastSubId = null;
  let lastPillSecond = -1;
  let mediaObjectUrl = null;

  /* ---------- data helpers ---------- */

  function selectedSentence() {
    return byId.get(state.sel.sentenceId) || null;
  }

  function sentenceAt(time) {
    let current = sentences[0];
    for (let i = 0; i < sentences.length; i += 1) {
      if (time + 0.06 >= sentences[i].start) current = sentences[i];
      else break;
    }
    return current;
  }

  function displaySentence() {
    if (!state.playing) {
      const selected = selectedSentence();
      if (selected) return selected;
    }
    return sentenceAt(state.time) || selectedSentence() || sentences[0];
  }

  function glossaryFor(word) {
    const key = stripWord(word);
    return DATA.glossary[key] || null;
  }

  function tagLabel(tag) {
    return TAG_LABEL[tag] || "内容";
  }

  function sentenceRange(sentence) {
    return { start: sentence.start, end: sentence.end };
  }

  function updateReciteCover(sentence) {
    if (!sentence || !els.reciteCover) return;
    const prompt = $(".recite-prompt", els.reciteCover);
    const sub = $(".recite-sub", els.reciteCover);
    if (prompt) prompt.textContent = "看中文，用英文复述第 " + sentence.idx + " 句";
    if (sub) sub.textContent = sentence.zh;
  }

  /* ---------- render: structure ---------- */

  function renderTree() {
    els.tree.innerHTML = DATA.chapters
      .map(function (chapter) {
        const items = chapter.sentences
          .map(function (raw) {
            const sentence = byId.get(raw.id);
            return (
              '<button type="button" class="tree-item" role="treeitem" data-sid="' +
              sentence.id +
              '" data-heat="' +
              sentence.heat +
              '" aria-selected="false">' +
              '<span class="tree-idx">' +
              String(sentence.idx).padStart(2, "0") +
              "</span>" +
              '<span class="tree-copy"><span class="tree-en">' +
              escapeHtml(sentence.text) +
              '</span><span class="tree-zh">' +
              escapeHtml(sentence.zh) +
              "</span></span>" +
              '<span class="tree-tag">' +
              tagLabel(sentence.tag) +
              "</span></button>"
            );
          })
          .join("");
        return (
          '<div class="tree-chapter"><button type="button" class="tree-chapter-head" data-chapter="' +
          chapter.id +
          '"><b>' +
          escapeHtml(chapter.title) +
          "</b><small>" +
          fmt(chapter.start) +
          "–" +
          fmt(chapter.end) +
          "</small></button>" +
          items +
          "</div>"
        );
      })
      .join("");
    updateActiveMarks(sentenceAt(state.time).id);
    updateSelectionMarks();
  }

  function renderMinimap() {
    els.minimapTrack.innerHTML = sentences
      .map(function (sentence) {
        const duration = sentence.end - sentence.start;
        return (
          '<button type="button" class="mini-seg" data-sid="' +
          sentence.id +
          '" title="第 ' +
          sentence.idx +
          " 句 · " +
          fmt(sentence.start) +
          '" style="flex:' +
          duration.toFixed(2) +
          ' 1 0"></button>'
        );
      })
      .join("");
    updatePlayhead(state.time);
  }

  function renderStrip() {
    let html = "";
    DATA.chapters.forEach(function (chapter, chapterIndex) {
      if (chapterIndex > 0) html += '<span class="strip-divider" aria-hidden="true"></span>';
      chapter.sentences.forEach(function (raw) {
        const sentence = byId.get(raw.id);
        html +=
          '<button type="button" class="strip-chip" data-sid="' +
          sentence.id +
          '"><span class="strip-top"><span>' +
          String(sentence.idx).padStart(2, "0") +
          "</span><span>" +
          tagLabel(sentence.tag) +
          "</span><span>" +
          fmt(sentence.start) +
          '</span></span><span class="strip-en">' +
          escapeHtml(sentence.text) +
          "</span></button>";
      });
    });
    els.sentenceStrip.innerHTML = html;
    updateActiveMarks(sentenceAt(state.time).id);
    updateSelectionMarks();
  }

  function updateActiveMarks(activeId) {
    $$(".tree-item", els.tree).forEach(function (el) {
      el.classList.toggle("active", el.dataset.sid === activeId);
    });
    $$(".strip-chip", els.sentenceStrip).forEach(function (el) {
      el.classList.toggle("active", el.dataset.sid === activeId);
    });
    $$(".mini-seg", els.minimapTrack).forEach(function (el) {
      el.classList.toggle("active", el.dataset.sid === activeId);
    });
  }

  function updateSelectionMarks() {
    const sid = state.sel.sentenceId;
    $$(".tree-item", els.tree).forEach(function (el) {
      const on = el.dataset.sid === sid;
      el.classList.toggle("selected", on);
      el.setAttribute("aria-selected", on ? "true" : "false");
    });
    $$(".strip-chip", els.sentenceStrip).forEach(function (el) {
      el.classList.toggle("selected", el.dataset.sid === sid);
    });
    $$(".sub-word", els.subtitleLayer).forEach(function (el) {
      const on =
        state.sel.type === "word" &&
        el.dataset.sid === sid &&
        Number(el.dataset.word) === state.sel.wordIndex;
      el.classList.toggle("selected", on);
    });
  }

  function updatePlayhead(time) {
    const ratio = clamp(time / DATA.meta.duration, 0, 1);
    els.minimapPlayhead.style.left = (ratio * 100).toFixed(3) + "%";
  }

  function scrollActiveIntoView(id) {
    const chip = $('.strip-chip[data-sid="' + id + '"]', els.sentenceStrip);
    if (chip) {
      const left = chip.offsetLeft;
      const right = left + chip.offsetWidth;
      if (left < els.sentenceStrip.scrollLeft || right > els.sentenceStrip.scrollLeft + els.sentenceStrip.clientWidth) {
        els.sentenceStrip.scrollTo({
          left: Math.max(0, left - els.sentenceStrip.clientWidth / 2 + chip.offsetWidth / 2),
          behavior: "smooth",
        });
      }
    }
    const item = $('.tree-item[data-sid="' + id + '"]', els.tree);
    if (item && document.body.classList.contains("layer-tree-off") === false) {
      item.scrollIntoView({ block: "nearest" });
    }
  }

  /* ---------- render: subtitle ---------- */

  function renderSubtitle(force) {
    const sentence = displaySentence();
    if (!sentence) {
      els.subtitleLayer.innerHTML = "";
      return;
    }
    if (force || sentence.id !== lastSubId) {
      els.subtitleLayer.innerHTML =
        '<div class="sub-en">' +
        sentence.words
          .map(function (word, index) {
            const selected =
              state.sel.type === "word" &&
              state.sel.sentenceId === sentence.id &&
              state.sel.wordIndex === index;
            return (
              '<button type="button" class="sub-word' +
              (selected ? " selected" : "") +
              '" data-sid="' +
              sentence.id +
              '" data-word="' +
              index +
              '">' +
              escapeHtml(word.text) +
              "</button>"
            );
          })
          .join(" ") +
        '</div><div class="sub-zh">' +
        escapeHtml(sentence.zh) +
        "</div>";
      lastSubId = sentence.id;
      subWordEls = $$(".sub-word", els.subtitleLayer);
    }
    updateWordHighlight();
  }

  function updateWordHighlight() {
    if (!subWordEls.length || lastSubId !== displaySentence().id) return;
    const sentence = byId.get(lastSubId);
    if (!sentence) return;
    let activeIndex = -1;
    if (state.time >= sentence.start - 0.05 && state.time <= sentence.end + 0.12) {
      for (let i = 0; i < sentence.words.length; i += 1) {
        const word = sentence.words[i];
        if (state.time >= word.start - 0.02 && state.time < word.end + 0.02) {
          activeIndex = i;
          break;
        }
      }
      if (activeIndex === -1 && state.time >= sentence.end - 0.02) {
        activeIndex = sentence.words.length - 1;
      }
    }
    subWordEls.forEach(function (el, index) {
      el.classList.toggle("active", index === activeIndex);
    });
  }

  /* ---------- render: inspector ---------- */

  function renderInspector() {
    if (state.sel.type === "word") {
      const sentence = byId.get(state.sel.sentenceId);
      const word = sentence ? sentence.words[state.sel.wordIndex] : null;
      if (sentence && word) {
        renderWordInspector(sentence, word);
        return;
      }
    }
    const sentence = selectedSentence();
    if (sentence) renderSentenceInspector(sentence);
    else renderMetaInspector();
  }

  function renderSentenceInspector(sentence) {
    const words = sentence.words
      .map(function (word, index) {
        const entry = glossaryFor(word.key);
        const selected =
          state.sel.type === "word" &&
          state.sel.sentenceId === sentence.id &&
          state.sel.wordIndex === index;
        return (
          '<button type="button" class="word-chip' +
          (entry ? " has-entry" : "") +
          (selected ? " selected" : "") +
          '" data-sid="' +
          sentence.id +
          '" data-word="' +
          index +
          '">' +
          escapeHtml(word.text) +
          "</button>"
        );
      })
      .join("");

    els.inspector.innerHTML =
      '<div class="insp-head"><span class="insp-kicker">SENTENCE ' +
      String(sentence.idx).padStart(2, "0") +
      '</span><span class="tag-pill' +
      (sentence.tag === "evidence" ? " amber" : "") +
      '">' +
      tagLabel(sentence.tag) +
      "</span></div>" +
      '<h2 class="insp-title">' +
      escapeHtml(sentence.text) +
      "</h2>" +
      '<p class="insp-zh">' +
      escapeHtml(sentence.zh) +
      "</p>" +
      '<div class="insp-meta"><span>' +
      escapeHtml(sentence.speaker) +
      "</span><span>" +
      fmt(sentence.start) +
      "–" +
      fmt(sentence.end) +
      "</span><span>" +
      escapeHtml(sentence.chapterTitle) +
      "</span></div>" +
      '<div class="insp-section"><div class="insp-label">单词 · 点击查看释义</div><div class="word-cloud">' +
      words +
      "</div></div>" +
      '<div class="insp-actions">' +
      '<button type="button" class="insp-btn primary" data-insp="play">播放本句</button>' +
      '<button type="button" class="insp-btn" data-insp="loop">循环本句</button>' +
      '<button type="button" class="insp-btn" data-insp="split">拆分意群</button>' +
      '<button type="button" class="insp-btn" data-insp="add">加入片单</button>' +
      '<button type="button" class="insp-btn" data-insp="say">朗读本句</button>' +
      '<button type="button" class="insp-btn" data-insp="ai">问 AI</button>' +
      "</div>" +
      '<p class="insp-hint">选中对象在五个镜头间保持；树、字幕、检查器三处联动。</p>';
  }

  function renderWordInspector(sentence, word) {
    const entry = glossaryFor(word.key);
    const display = entry ? entry.word : word.text;
    const phonetic = entry ? entry.phonetic : "—";
    const pos = entry ? entry.pos : "";
    const meaning = entry ? entry.zh : "该词暂无词条（原型只录入了关键词）。";
    const note = entry ? entry.note : "可以点击朗读，或打开「问 AI」按上下文提问。";
    const context = sentence.words
      .map(function (item, index) {
        const text = escapeHtml(item.text);
        return index === word.index ? "<b>" + text + "</b>" : text;
      })
      .join(" ");

    els.inspector.innerHTML =
      '<div class="insp-head"><span class="insp-kicker">WORD · ' +
      sentence.id.toUpperCase() +
      '</span><span class="tag-pill amber">' +
      (entry ? "词条" : "未收录") +
      "</span></div>" +
      '<div class="meaning-card"><div class="meaning-word"><b>' +
      escapeHtml(display) +
      '</b><span class="ipa">' +
      escapeHtml(phonetic) +
      '</span><span class="pos">' +
      escapeHtml(pos) +
      '</span></div><p class="meaning-zh">' +
      escapeHtml(meaning) +
      '</p><p class="meaning-note">' +
      escapeHtml(note) +
      "</p></div>" +
      '<div class="insp-section"><div class="insp-label">上下文 · 第 ' +
      sentence.idx +
      " 句</div><blockquote class=\"insp-blockquote\">" +
      context +
      "</blockquote></div>" +
      '<div class="insp-actions">' +
      '<button type="button" class="insp-btn primary" data-insp="play-word">播放本词</button>' +
      '<button type="button" class="insp-btn" data-insp="loop-word">循环本词</button>' +
      '<button type="button" class="insp-btn" data-insp="say-word">朗读</button>' +
      '<button type="button" class="insp-btn" data-insp="save-word">加入生词本</button>' +
      '<button type="button" class="insp-btn" data-insp="word-sentence">返回整句</button>' +
      '<button type="button" class="insp-btn" data-insp="ask-word">问 AI</button>' +
      "</div>" +
      '<p class="insp-hint">点击字幕中的其他单词可连续查看；选中状态不会被镜头切换重置。</p>';
  }

  function renderMetaInspector() {
    els.inspector.innerHTML =
      '<div class="insp-head"><span class="insp-kicker">MATERIAL</span><span class="tag-pill">A 级</span></div>' +
      '<h2 class="insp-title">' +
      escapeHtml(DATA.meta.title) +
      "</h2>" +
      '<p class="insp-zh">' +
      escapeHtml(DATA.meta.summaryZh) +
      "</p>" +
      '<div class="meta-grid">' +
      '<div class="meta-item"><span>难度</span><b>' +
      escapeHtml(DATA.meta.difficulty) +
      "</b></div>" +
      '<div class="meta-item"><span>版本</span><b>' +
      escapeHtml(DATA.meta.version) +
      "</b></div>" +
      '<div class="meta-item"><span>时长</span><b>00:27</b></div>' +
      '<div class="meta-item"><span>口音</span><b>' +
      escapeHtml(DATA.meta.accent) +
      "</b></div></div>" +
      '<div class="insp-actions"><button type="button" class="insp-btn primary" data-insp="meta-play">播放样片</button>' +
      '<button type="button" class="insp-btn" data-insp="meta-ai">问 AI</button></div>';
  }

  /* ---------- render: lens dock ---------- */

  function renderDock() {
    const renderers = {
      preview: dockPreview,
      learn: dockLearn,
      review: dockReview,
      recite: dockRecite,
      create: dockCreate,
    };
    const renderer = renderers[state.lens] || dockPreview;
    els.dock.innerHTML = renderer();
  }

  function dockPreview() {
    const keypoints = DATA.meta.keyPoints
      .map(function (point) {
        return (
          '<li class="keypoint"><span class="kp-label">' +
          escapeHtml(point.label) +
          "</span><span>" +
          escapeHtml(point.text) +
          '</span><span class="kp-time">' +
          escapeHtml(point.time) +
          "</span></li>"
        );
      })
      .join("");
    return (
      '<div class="dock-grid">' +
      '<div class="dock-card"><div class="dock-kicker">Preview · 30 秒判断</div>' +
      '<p class="dock-zh">' +
      escapeHtml(DATA.meta.summaryZh) +
      "</p>" +
      '<p class="dock-en">' +
      escapeHtml(DATA.meta.summaryEn) +
      "</p>" +
      '<div class="chip-row"><span class="chip accent">' +
      escapeHtml(DATA.meta.badge) +
      '</span><span class="chip">' +
      escapeHtml(DATA.meta.version) +
      '</span><span class="chip">' +
      escapeHtml(DATA.meta.difficulty) +
      '</span><span class="chip">00:27 样片段</span></div></div>' +
      '<div class="dock-card"><div class="dock-kicker">结构速览</div><ul class="keypoints">' +
      keypoints +
      "</ul>" +
      '<div class="dock-actions"><button type="button" class="action-btn primary" data-action="sample-play">▶ 播放 27 秒样片</button>' +
      '<button type="button" class="action-btn" data-action="open-ai">问 AI</button>' +
      '<button type="button" class="action-btn" data-action="preview-core">定位核心句</button></div>' +
      '<p class="dock-hint">按 <kbd>1</kbd>–<kbd>5</kbd> 切镜头；三轨默认全开，底部可分别遮罩。</p></div></div>'
    );
  }

  function chunksFor(sentence) {
    const groups = [];
    let current = [];
    sentence.words.forEach(function (word, index) {
      current.push(word);
      const isLast = index === sentence.words.length - 1;
      if (/[,.;:!?]$/.test(word.text) || current.length >= 3 || isLast) {
        groups.push(current);
        current = [];
      }
    });
    if (current.length) groups.push(current);
    return groups.map(function (group) {
      return {
        text: group
          .map(function (word) {
            return word.text;
          })
          .join(" "),
        start: group[0].start,
        end: group[group.length - 1].end,
      };
    });
  }

  function dockLearn() {
    const sentence = selectedSentence() || sentences[0];
    const loopingThis =
      state.loop && state.loopKind === "sentence" && state.loopSentenceId === sentence.id;
    const chunks = chunksFor(sentence);
    const chunkHtml = state.split
      ? '<div class="chunk-row">' +
        chunks
          .map(function (chunk, index) {
            return (
              '<button type="button" class="chunk-btn" data-action="play-chunk" data-start="' +
              chunk.start +
              '" data-end="' +
              chunk.end +
              '">' +
              escapeHtml(chunk.text) +
              "<small>" +
              (index + 1) +
              "</small></button>"
            );
          })
          .join("") +
        "</div>"
      : '<p class="split-empty">拆分后可逐个意群循环，适合影子跟读。</p>';

    return (
      '<div class="dock-card"><div class="dock-kicker">Learn · 三轨精听</div>' +
      '<div class="learn-line"><span class="learn-sentence">' +
      escapeHtml(sentence.text) +
      '</span><span class="chip accent">' +
      fmt(sentence.start) +
      "–" +
      fmt(sentence.end) +
      "</span></div>" +
      '<div class="learn-zh">' +
      escapeHtml(sentence.zh) +
      "</div>" +
      '<div class="chip-row"><span class="chip">当前 ' +
      state.speed +
      '×</span><span class="chip">' +
      (state.split ? "已拆分 " + chunks.length + " 个意群" : "整句循环 + 意群拆分") +
      "</span></div>" +
      chunkHtml +
      '<div class="dock-actions"><button type="button" class="action-btn primary" data-action="loop-select">' +
      (loopingThis ? "停止循环" : "循环本句") +
      '</button><button type="button" class="action-btn" data-action="slow-toggle">' +
      (state.speed < 1 ? "恢复 1.0×" : "0.75× 慢放") +
      '</button><button type="button" class="action-btn" data-action="split">' +
      (state.split ? "收起拆分" : "拆分意群") +
      '</button><button type="button" class="action-btn" data-action="toggle-translation">' +
      (state.layers.translation ? "隐藏翻译" : "显示翻译") +
      "</button></div>" +
      '<p class="dock-hint">点任意意群会单独循环；三轨显隐在底部「轨道」，按 <kbd>2</kbd> 进入 Learn。</p></div>'
    );
  }

  function pickBlankIndex(sentence) {
    let best = -1;
    sentence.words.forEach(function (word, index) {
      if (!word.key) return;
      const hasEntry = !!DATA.glossary[word.key];
      if (best === -1) best = index;
      const bestWord = sentence.words[best];
      const bestHasEntry = !!DATA.glossary[bestWord.key];
      if (hasEntry && !bestHasEntry) best = index;
      else if (hasEntry === bestHasEntry && word.key.length > bestWord.key.length) best = index;
    });
    return Math.max(0, best);
  }

  function ensureReview(sentence) {
    if (state.review.sid !== sentence.id) {
      state.review.sid = sentence.id;
      state.review.blankIndex = pickBlankIndex(sentence);
      state.review.revealed = false;
      state.review.feedback = null;
      state.review.draft = "";
    }
  }

  function clozeHtml(sentence) {
    const blankIndex = clamp(state.review.blankIndex, 0, sentence.words.length - 1);
    const answer = sentence.words[blankIndex];
    const answerCore = answer.text.replace(/[.,;:!?]+$/, "");
    const trailing = answer.text.slice(answerCore.length);
    return sentence.words
      .map(function (word, index) {
        if (index !== blankIndex) return escapeHtml(word.text);
        return (
          '<span class="cloze-blank">' +
          (state.review.revealed ? escapeHtml(answerCore) : "____") +
          "</span>" +
          escapeHtml(trailing)
        );
      })
      .join(" ");
  }

  function dockReview() {
    const sentence = selectedSentence() || sentences[0];
    ensureReview(sentence);
    const blankIndex = clamp(state.review.blankIndex, 0, sentence.words.length - 1);
    const answer = sentence.words[blankIndex];
    const answerKey = stripWord(answer.text);
    const entry = DATA.glossary[answerKey];
    const answerZh = entry ? entry.zh : "该词未收录";
    const feedback = state.review.feedback;
    const feedbackHtml = feedback
      ? '<div class="review-feedback ' +
        (feedback.type === "ok" ? "ok" : feedback.type === "no" ? "no" : "") +
        '">' +
        escapeHtml(feedback.text) +
        "</div>"
      : "";
    const log = state.review.log.slice(-3).reverse();
    const logHtml = log.length
      ? '<div class="review-log">' +
        log
          .map(function (item) {
            return escapeHtml(item);
          })
          .join("<br>") +
        "</div>"
      : "";

    return (
      '<div class="review-grid"><div class="dock-card"><div class="dock-kicker">Review · 先想再揭晓</div>' +
      '<p class="review-prompt">看中文，先自己想，再填空或直接揭晓：</p>' +
      '<p class="dock-zh">' +
      escapeHtml(sentence.zh) +
      "</p>" +
      '<div class="cloze">' +
      clozeHtml(sentence) +
      "</div>" +
      '<div class="review-form"><textarea class="review-input review-draft" id="reviewInput" rows="2" autocomplete="off" spellcheck="false" placeholder="先在这里写下你的答案（草稿），再提交…">' +
      escapeHtml(state.review.draft) +
      '</textarea><button type="button" class="action-btn primary" data-action="review-submit">提交尝试</button></div>' +
      '<div class="dock-actions"><button type="button" class="action-btn warn" data-action="review-reveal">直接揭晓</button>' +
      '<button type="button" class="action-btn" data-action="review-next">换一句</button></div>' +
      feedbackHtml +
      '<p class="dock-hint">先尝试会记一次「主动回忆」；直接揭晓单独计数，不当作尝试。</p></div>' +
      '<div class="dock-card"><div class="dock-kicker">本次记录</div><div class="review-stats">' +
      '<div class="stat accent"><b>' +
      state.review.attempts +
      "</b><span>主动尝试</span></div>" +
      '<div class="stat amber"><b>' +
      state.review.reveals +
      "</b><span>直接揭晓</span></div></div>" +
      '<div class="review-log">正确 ' +
      state.review.correct +
      " 次 · 答案：" +
      (state.review.revealed ? escapeHtml(answerKey) + "（" + escapeHtml(answerZh) + "）" : "未揭晓") +
      "</div>" +
      logHtml +
      '<p class="dock-hint">统计只在当前页面会话内累计，刷新会重置。</p></div></div>'
    );
  }

  function recTimeText(seconds) {
    return clock(seconds);
  }

  function scoreHtml() {
    const score = state.recording.score;
    if (!score) return "";
    const rows = [
      ["发音", score.pron],
      ["流利", score.fluency],
      ["完整", score.complete],
      ["综合", score.overall],
    ];
    return (
      '<div class="score-grid">' +
      rows
        .map(function (row) {
          return (
            '<div class="score-item"><b>' +
            row[1] +
            '</b><span>' +
            row[0] +
            '</span><div class="score-bar"><i style="width:' +
            row[1] +
            '%"></i></div></div>'
          );
        })
        .join("") +
      '</div><p class="score-note">演示评分 · 本地模拟 · 未采集真实录音</p>'
    );
  }

  function waveHtml() {
    let bars = "";
    for (let i = 0; i < 30; i += 1) {
      const height = 16 + ((i * 37) % 62);
      bars += '<i style="--h:' + height + ";--i:" + (i % 10) + '"></i>';
    }
    return '<div class="wave" aria-hidden="true">' + bars + "</div>";
  }

  function dockRecite() {
    const sentence = selectedSentence() || sentences[0];
    const rec = state.recording;
    return (
      '<div class="recite-target"><div class="recite-target-main"><div class="dock-kicker">Recite · 先想再说</div>' +
      '<p class="recite-zh">看中文，用英文说出这句；字幕已按 Recite 规则隐藏。</p>' +
      '<p class="recite-en">' +
      escapeHtml(sentence.zh) +
      "</p>" +
      '<div class="chip-row"><span class="chip amber">目标句 ' +
      sentence.idx +
      '</span><span class="chip">' +
      fmt(sentence.start) +
      "–" +
      fmt(sentence.end) +
      '</span><span class="chip">' +
      (rec.on ? "录音计时中" : rec.score ? "已生成评分" : "等待开始") +
      "</span></div></div></div>" +
      '<div class="recorder' +
      (rec.on ? " recording" : "") +
      '"><span class="rec-dot"></span>' +
      waveHtml() +
      '<span class="rec-time" id="recTime">' +
      recTimeText(rec.secs) +
      "</span></div>" +
      '<div class="dock-actions">' +
      (rec.on
        ? '<button type="button" class="action-btn primary" data-action="record-stop">停止并评分</button>'
        : '<button type="button" class="action-btn primary" data-action="record-start">开始录音（模拟）</button>') +
      '<button type="button" class="action-btn" data-action="recite-play">听原句</button>' +
      '<button type="button" class="action-btn" data-action="record-reset">重置</button></div>' +
      scoreHtml() +
      '<p class="dock-hint">演示：计时与波形真实运行；评分是本地模拟数据，不调用麦克风、不上传音频。</p>'
    );
  }

  function playlistRows() {
    return state.playlist
      .map(function (sid, index) {
        const sentence = byId.get(sid);
        if (!sentence) return "";
        return (
          '<div class="playlist-row"><span class="pl-index">' +
          String(index + 1).padStart(2, "0") +
          '</span><span class="pl-copy">' +
          escapeHtml(sentence.text) +
          '</span><span class="pl-time">' +
          fmt(sentence.start) +
          '</span><div class="pl-tools">' +
          '<button type="button" class="icon-btn" data-action="pl-up" data-index="' +
          index +
          '" title="上移">↑</button>' +
          '<button type="button" class="icon-btn" data-action="pl-down" data-index="' +
          index +
          '" title="下移">↓</button>' +
          '<button type="button" class="icon-btn danger" data-action="pl-remove" data-index="' +
          index +
          '" title="移除">×</button></div></div>'
        );
      })
      .join("");
  }

  function dockCreate() {
    const sentence = selectedSentence() || sentences[0];
    const inPlaylist = state.playlist.indexOf(sentence.id) !== -1;
    const rows = playlistRows();
    return (
      '<div class="create-grid"><div class="dock-card"><div class="dock-kicker">Create · 片单组装</div>' +
      '<div class="learn-line"><span class="learn-sentence">' +
      sentence.idx +
      ". " +
      escapeHtml(sentence.text) +
      '</span><span class="chip">' +
      fmt(sentence.start) +
      "–" +
      fmt(sentence.end) +
      "</span></div>" +
      '<div class="dock-actions"><button type="button" class="action-btn primary" data-action="pl-add" data-sid="' +
      sentence.id +
      '"' +
      (inPlaylist ? " disabled" : "") +
      ">" +
      (inPlaylist ? "已加入片单" : "+ 加入片单") +
      '</button><button type="button" class="action-btn" data-action="pl-play">▶ 从片单播放</button>' +
      '<button type="button" class="action-btn" data-action="pl-export">导出 JSON</button>' +
      (state.playlist.length
        ? '<button type="button" class="action-btn" data-action="pl-clear">清空</button>'
        : "") +
      "</div>" +
      (rows
        ? '<div class="playlist">' + rows + "</div>"
        : '<div class="empty-state">片单为空：选中任意句，点「加入片单」。</div>') +
      '<p class="dock-hint">这里只演示组装与导出，不会写入正式内容库。</p></div>' +
      '<div class="dock-card"><div class="dock-kicker">输出预览</div>' +
      (state.exportJson
        ? '<pre class="export-box">' +
          escapeHtml(state.exportJson) +
          '</pre><div class="dock-actions"><button type="button" class="action-btn" data-action="pl-copy">复制 JSON</button></div>'
        : '<div class="empty-state">导出后在这里预览。片单只存在当前页面，刷新即重置。</div>') +
      "</div></div>"
    );
  }

  /* ---------- lens / layers / tracks ---------- */

  function syncLensButtons() {
    $$(".lens-btn").forEach(function (btn) {
      const on = btn.dataset.lens === state.lens;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });
    $$(".mobile-tabs button").forEach(function (btn) {
      btn.classList.toggle("active", btn.dataset.lens === state.lens);
    });
  }

  function setLens(lens, force) {
    if (!LENS_LABEL[lens]) return;
    if (lens === state.lens && !force) {
      syncLensButtons();
      return;
    }
    if (state.recording.on && lens !== "recite") {
      clearInterval(state.recording.timer);
      state.recording.timer = null;
      state.recording.on = false;
      showToast("已停止录音计时（切换镜头）");
    }
    state.lens = lens;
    els.body.dataset.lens = lens;
    syncLensButtons();
    els.reciteCover.hidden = lens !== "recite";
    renderDock();
    updateStatePill();
  }

  function applyTrackState() {
    const tracks = state.tracks;
    els.body.classList.toggle("track-text-off", !tracks.text);
    els.body.classList.toggle("track-audio-off", !tracks.audio);
    els.stage.classList.toggle("video-mini", !tracks.video);
    els.videoRestore.hidden = tracks.video;
    els.trackText.checked = tracks.text;
    els.trackAudio.checked = tracks.audio;
    els.trackVideo.checked = tracks.video;
    els.media.muted = !tracks.audio;
    els.media.volume = tracks.audio ? 1 : 0;
    els.trackStatus.textContent =
      "三轨同场 · 文字" +
      (tracks.text ? "开" : "关") +
      " · 音频" +
      (tracks.audio ? "开" : "静音") +
      " · 视频" +
      (tracks.video ? "展开" : "小窗");
    updateStatePill();
  }

  function applyLayerState() {
    const layers = state.layers;
    els.body.classList.toggle("layer-tree-off", !layers.tree);
    els.body.classList.toggle("layer-subtitle-off", !layers.subtitle);
    els.body.classList.toggle("layer-inspector-off", !layers.inspector);
    els.body.classList.toggle("layer-translation-off", !layers.translation);
    els.body.classList.toggle("layer-heat", layers.heat);
    els.layerTree.checked = layers.tree;
    els.layerSubtitle.checked = layers.subtitle;
    els.layerInspector.checked = layers.inspector;
    els.layerTranslation.checked = layers.translation;
    els.layerHeat.checked = layers.heat;
    updateStatePill();
  }

  function setZoomIndex(index) {
    state.zoom = ZOOM_LEVELS[clamp(index, 0, ZOOM_LEVELS.length - 1)];
    els.body.style.setProperty("--zoom", state.zoom);
    els.zoomLabel.textContent = Math.round(state.zoom * 100) + "%";
    updateStatePill();
  }

  function zoomBy(delta) {
    const current = ZOOM_LEVELS.indexOf(state.zoom);
    setZoomIndex((current === -1 ? 1 : current) + delta);
  }

  function updateStatePill() {
    const sentence = selectedSentence();
    const zoom = Math.round(state.zoom * 100);
    const tracks =
      "T" + (state.tracks.text ? "1" : "0") + " A" + (state.tracks.audio ? "1" : "0") + " V" + (state.tracks.video ? "1" : "0");
    els.statePill.textContent =
      (sentence ? "S" + sentence.idx : "—") +
      " · " +
      fmt(state.time) +
      " · " +
      zoom +
      "% · " +
      tracks;
    els.stateBadge.textContent =
      "Selection / Playback / Zoom / Mask 保持 · " + state.lens;
  }

  /* ---------- transport / playback ---------- */

  function playMedia() {
    const promise = els.media.play();
    if (promise && typeof promise.catch === "function") {
      promise.catch(function () {
        showToast("浏览器阻止了播放，请再点一次播放按钮");
      });
    }
  }

  function togglePlay() {
    if (els.media.paused) playMedia();
    else els.media.pause();
  }

  function updatePlayUi() {
    const playing = !els.media.paused;
    state.playing = playing;
    els.playIcon.textContent = playing ? "❚❚" : "▶";
    els.playBtn.setAttribute("aria-label", playing ? "暂停" : "播放");
    if (!playing) renderSubtitle(true);
    updateStatePill();
  }

  function setMediaTime(time, options) {
    const opts = options || {};
    const target = clamp(time, 0, DATA.meta.duration - 0.01);
    state.time = target;
    try {
      els.media.currentTime = target;
    } catch (error) {
      /* metadata not ready; state is still updated for the seek bar */
    }
    els.seekBar.value = String(target);
    els.timeLabel.textContent = fmt(target) + " / " + fmt(DATA.meta.duration);
    updatePlayhead(target);
    if (opts.syncSelection) syncSelectionToTime(target);
    renderSubtitle(true);
    onTime();
  }

  function syncSelectionToTime(time) {
    const sentence = sentenceAt(time);
    if (!sentence) return;
    if (state.sel.sentenceId !== sentence.id || state.sel.type !== "sentence") {
      state.sel = { type: "sentence", sentenceId: sentence.id };
      if (state.loop && state.loopKind === "sentence") {
        state.loopRange = sentenceRange(sentence);
        state.loopSentenceId = sentence.id;
      }
      renderInspector();
      renderDock();
      updateSelectionMarks();
    }
  }

  function seekBy(delta) {
    setMediaTime(state.time + delta, { syncSelection: true });
  }

  function onTime() {
    const time = state.time;
    els.seekBar.value = String(time);
    els.timeLabel.textContent = fmt(time) + " / " + fmt(DATA.meta.duration);
    updatePlayhead(time);

    const active = sentenceAt(time);
    if (active && active.id !== state.lastActiveId) {
      state.lastActiveId = active.id;
      updateActiveMarks(active.id);
      renderSubtitle(true);
      scrollActiveIntoView(active.id);
    } else {
      updateWordHighlight();
    }

    if (state.loop && state.loopRange && time > state.loopRange.end - 0.02) {
      try {
        els.media.currentTime = Math.max(0, state.loopRange.start);
      } catch (error) {
        /* ignore */
      }
      state.time = state.loopRange.start;
      if (els.media.paused) playMedia();
      renderSubtitle(true);
      updatePlayhead(state.loopRange.start);
    }

    const second = Math.floor(time);
    if (second !== lastPillSecond) {
      lastPillSecond = second;
      updateStatePill();
    }
  }

  function syncFromMedia() {
    if (state.dragging) return;
    const time = els.media.currentTime;
    if (Number.isFinite(time)) state.time = time;
    onTime();
  }

  function toggleLoop() {
    if (state.loop) {
      state.loop = false;
      state.loopRange = null;
      state.loopSentenceId = null;
      els.loopBtn.setAttribute("aria-pressed", "false");
      showToast("已关闭循环");
      renderDock();
      updateStatePill();
      return;
    }
    const sentence = selectedSentence() || sentenceAt(state.time);
    enableLoopForSentence(sentence);
  }

  function enableLoopForSentence(sentence) {
    if (!sentence) return;
    state.loop = true;
    state.loopKind = "sentence";
    state.loopRange = sentenceRange(sentence);
    state.loopSentenceId = sentence.id;
    els.loopBtn.setAttribute("aria-pressed", "true");
    setMediaTime(sentence.start, { syncSelection: false });
    playMedia();
    renderDock();
    updateStatePill();
    showToast("循环本句：" + fmt(sentence.start) + "–" + fmt(sentence.end));
  }

  function enableLoopRange(start, end, label) {
    state.loop = true;
    state.loopKind = "range";
    state.loopRange = { start: start, end: end };
    state.loopSentenceId = null;
    els.loopBtn.setAttribute("aria-pressed", "true");
    setMediaTime(start, { syncSelection: false });
    playMedia();
    renderDock();
    updateStatePill();
    showToast("循环：" + (label || fmt(start) + "–" + fmt(end)));
  }

  function disableLoop(silent) {
    state.loop = false;
    state.loopRange = null;
    state.loopSentenceId = null;
    els.loopBtn.setAttribute("aria-pressed", "false");
    if (!silent) showToast("已关闭循环");
    renderDock();
    updateStatePill();
  }

  /* ---------- selection ---------- */

  function selectSentence(sid, options) {
    const sentence = byId.get(sid);
    if (!sentence) return;
    const opts = options || {};
    state.sel = { type: "sentence", sentenceId: sid };
    updateReciteCover(sentence);
    if (state.loop && state.loopKind === "sentence") {
      state.loopRange = sentenceRange(sentence);
      state.loopSentenceId = sentence.id;
    }
    if (opts.seek !== false) {
      state.time = sentence.start;
      try {
        els.media.currentTime = sentence.start;
      } catch (error) {
        /* ignore */
      }
      els.seekBar.value = String(sentence.start);
      els.timeLabel.textContent = fmt(sentence.start) + " / " + fmt(DATA.meta.duration);
      updatePlayhead(sentence.start);
    }
    if (opts.play) playMedia();
    updateSelectionMarks();
    renderInspector();
    renderDock();
    renderSubtitle(true);
    onTime();
    updateStatePill();
  }

  function selectWord(sid, wordIndex) {
    const sentence = byId.get(sid);
    if (!sentence || !sentence.words[wordIndex]) return;
    state.sel = { type: "word", sentenceId: sid, wordIndex: wordIndex };
    updateSelectionMarks();
    renderInspector();
    updateWordHighlight();
    updateStatePill();
  }

  function speak(text, label) {    if (!("speechSynthesis" in window)) {
      showToast("当前浏览器不支持语音朗读");
      return;
    }
    try {
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = "en-US";
      utterance.rate = 0.94;
      window.speechSynthesis.speak(utterance);
      showToast(label || "朗读中（浏览器语音）");
    } catch (error) {
      showToast("朗读启动失败");
    }
  }

  /* ---------- review ---------- */

  function reviewLog(type) {
    const now = new Date();
    const stamp = [now.getHours(), now.getMinutes(), now.getSeconds()]
      .map(function (n) {
        return String(n).padStart(2, "0");
      })
      .join(":");
    state.review.log.push(stamp + " · " + type);
    if (state.review.log.length > 12) state.review.log.shift();
  }

  function submitReview(reveal) {
    const sentence = selectedSentence() || sentences[0];
    ensureReview(sentence);
    const blankIndex = clamp(state.review.blankIndex, 0, sentence.words.length - 1);
    const answerWord = sentence.words[blankIndex];
    const answer = stripWord(answerWord.text);
    const entry = DATA.glossary[answer];
    const answerZh = entry ? entry.zh : "该词未收录";

    if (reveal) {
      state.review.revealed = true;
      state.review.reveals += 1;
      state.review.feedback = {
        type: "neutral",
        text: "已直接揭晓：" + answer + " = " + answerZh + "。本次不计作主动尝试。",
      };
      reviewLog("直接揭晓 " + answer);
      renderDock();
      updateStatePill();
      return;
    }

    const input = $("#reviewInput");
    const value = ((input && input.value) || state.review.draft || "").trim();
    if (!value) {
      showToast("先写下你的答案，再提交尝试");
      if (input) input.focus();
      return;
    }
    state.review.draft = value;
    state.review.attempts += 1;
    const correct = stripWord(value) === answer;
    if (correct) {
      state.review.correct += 1;
      state.review.revealed = true;
      state.review.feedback = {
        type: "ok",
        text: "✓ 正确：" + answer + " = " + answerZh + "。这一次记为主动回忆。",
      };
      reviewLog("主动尝试 ✓ " + answer);
    } else {
      state.review.feedback = {
        type: "no",
        text:
          "还差一点：首字母 " +
          answer.charAt(0).toUpperCase() +
          "，共 " +
          answer.length +
          " 个字母。再试一次，或直接揭晓。",
      };
      reviewLog("主动尝试 × " + stripWord(value));
    }
    renderDock();
    updateStatePill();
  }

  function nextReviewSentence() {
    const current = selectedSentence() || sentences[0];
    const index = sentences.findIndex(function (sentence) {
      return sentence.id === current.id;
    });
    const next = sentences[(index + 1) % sentences.length];
    selectSentence(next.id);
  }

  /* ---------- recording ---------- */

  function startRecording() {
    if (state.recording.timer) clearInterval(state.recording.timer);
    state.recording.on = true;
    state.recording.secs = 0;
    state.recording.score = null;
    renderDock();
    state.recording.timer = setInterval(function () {
      state.recording.secs = Math.min(599, state.recording.secs + 0.1);
      const el = document.getElementById("recTime");
      if (el) el.textContent = recTimeText(state.recording.secs);
    }, 100);
    showToast("录音计时开始（演示，不采集真实音频）");
  }

  function scoreFor(sentence, seconds) {
    const target = Math.max(1, sentence.end - sentence.start);
    const ratio = seconds / target;
    const complete = clamp(Math.round(94 - Math.abs(1 - ratio) * 30), 45, 97);
    const fluency = clamp(Math.round(64 + Math.min(26, seconds * 1.4)), 50, 96);
    const pron = clamp(74 + ((sentence.idx * 7) % 19), 60, 95);
    const overall = Math.round((complete + fluency + pron) / 3);
    return { complete: complete, fluency: fluency, pron: pron, overall: overall };
  }

  function stopRecording() {
    if (!state.recording.on && !state.recording.timer) return;
    if (state.recording.timer) clearInterval(state.recording.timer);
    state.recording.timer = null;
    state.recording.on = false;
    const sentence = selectedSentence() || sentences[0];
    state.recording.score = scoreFor(sentence, state.recording.secs);
    renderDock();
    showToast("AI 评分已生成（演示数据）");
  }

  function resetRecording() {
    if (state.recording.timer) clearInterval(state.recording.timer);
    state.recording.timer = null;
    state.recording.on = false;
    state.recording.secs = 0;
    state.recording.score = null;
    renderDock();
    showToast("录音演示已重置");
  }

  /* ---------- playlist ---------- */

  function addToPlaylist(sid) {
    const sentence = byId.get(sid);
    if (!sentence) return;
    if (state.playlist.indexOf(sid) !== -1) {
      showToast("该句已在片单中");
      return;
    }
    state.playlist.push(sid);
    state.exportJson = "";
    renderDock();
    updateStatePill();
    showToast("已加入片单：第 " + sentence.idx + " 句（切到 Create 查看）");
  }

  function movePlaylist(index, delta) {
    const target = index + delta;
    if (target < 0 || target >= state.playlist.length) return;
    const item = state.playlist.splice(index, 1)[0];
    state.playlist.splice(target, 0, item);
    state.exportJson = "";
    renderDock();
  }

  function removePlaylist(index) {
    if (index < 0 || index >= state.playlist.length) return;
    state.playlist.splice(index, 1);
    state.exportJson = "";
    renderDock();
  }

  function exportPlaylist() {
    if (!state.playlist.length) {
      showToast("片单还是空的");
      return;
    }
    const payload = {
      title: DATA.meta.title,
      source: DATA.meta.source,
      createdAt: new Date().toISOString(),
      items: state.playlist.map(function (sid, index) {
        const sentence = byId.get(sid);
        return {
          order: index + 1,
          sentenceId: sentence.id,
          text: sentence.text,
          zh: sentence.zh,
          start: Number(sentence.start.toFixed(2)),
          end: Number(sentence.end.toFixed(2)),
        };
      }),
    };
    state.exportJson = JSON.stringify(payload, null, 2);
    renderDock();
    showToast("已生成片单 JSON");
  }

  function playPlaylist() {
    if (!state.playlist.length) {
      showToast("先往片单里加句子");
      return;
    }
    const first = byId.get(state.playlist[0]);
    state.sel = { type: "sentence", sentenceId: first.id };
    renderInspector();
    updateSelectionMarks();
    setMediaTime(first.start, { syncSelection: false });
    playMedia();
    renderDock();
    showToast("从片单第一句开始播放");
  }

  function copyText(text) {
    if (!text) return;
    const done = function () {
      showToast("已复制到剪贴板");
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () {
        fallbackCopy(text);
      });
    } else {
      fallbackCopy(text);
    }
  }

  function fallbackCopy(text) {
    try {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "readonly");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      area.remove();
      showToast("已复制到剪贴板");
    } catch (error) {
      showToast("复制失败，请手动选择 JSON 文本");
    }
  }

  /* ---------- popovers / toast / AI ---------- */

  function closePopovers() {
    els.trackPop.hidden = true;
    els.layerPop.hidden = true;
    els.trackBtn.setAttribute("aria-expanded", "false");
    els.layerBtn.setAttribute("aria-expanded", "false");
  }

  function togglePopover(pop, button) {
    const willOpen = pop.hidden;
    closePopovers();
    if (willOpen) {
      pop.hidden = false;
      button.setAttribute("aria-expanded", "true");
    }
  }

  function showToast(message, duration) {
    els.toast.textContent = message;
    els.toast.classList.add("show");
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(function () {
      els.toast.classList.remove("show");
    }, duration || 2300);
  }

  function openAi() {
    els.aiDrawer.classList.add("open");
    els.aiDrawer.setAttribute("aria-hidden", "false");
    window.setTimeout(function () {
      els.aiInput.focus();
    }, 220);
  }

  function closeAi() {
    els.aiDrawer.classList.remove("open");
    els.aiDrawer.setAttribute("aria-hidden", "true");
  }

  function appendAiMessage(role, html) {
    const node = document.createElement("div");
    node.className = "ai-msg " + role;
    node.innerHTML = html;
    els.aiThread.appendChild(node);
    els.aiThread.scrollTop = els.aiThread.scrollHeight;
  }

  function aiAnswerFor(question) {
    const sentence = selectedSentence() || sentences[0];
    const lower = question.toLowerCase();
    if (lower.indexOf("commitment") !== -1 || lower.indexOf("承诺") !== -1) {
      return (
        "Nick 把 <b>commitment</b> 放在第一位：先愿意投入，才谈得上试新策略。缺少承诺的人进入销售，他预测会失败。可以对照第 2、3、4 句看论证顺序。" +
        '<button class="citation" type="button" data-cite="s2">引用 00:02–00:07</button>' +
        '<button class="citation" type="button" data-cite="s4">引用 00:12–00:14</button>' +
        '<span class="ai-note">AI 草稿 · 演示回复 · 可点击引用核对原文</span>'
      );
    }
    if (lower.indexOf("courage") !== -1 || lower.indexOf("勇气") !== -1) {
      return (
        "<b>courage</b> 是 Nick 说的第二特质：敢试 new strategies / new tactics，不随大流。对应第 6–8 句。" +
        '<button class="citation" type="button" data-cite="s6">引用 00:16–00:17</button>' +
        '<button class="citation" type="button" data-cite="s7">引用 00:18–00:23</button>' +
        '<span class="ai-note">AI 草稿 · 演示回复 · 可点击引用核对原文</span>'
      );
    }
    if (lower.indexOf("策略") !== -1 || lower.indexOf("strategy") !== -1 || lower.indexOf("战术") !== -1) {
      return (
        "<b>strategies</b> 偏长期打法，<b>tactics</b> 偏具体动作；Nick 把两者并列，强调敢试新东西。第 7 句是原文。" +
        '<button class="citation" type="button" data-cite="s7">引用 00:18–00:23</button>' +
        '<span class="ai-note">AI 草稿 · 演示回复 · 可点击引用核对原文</span>'
      );
    }
    return (
      "就当前选中的第 " +
      sentence.idx +
      " 句：中文意思是「" +
      escapeHtml(sentence.zh) +
      "」。关键词可以看 <b>" +
      escapeHtml(mostImportantWord(sentence)) +
      "</b>；如果要展开，可以点下方引用回到原句。" +
      '<button class="citation" type="button" data-cite="' +
      sentence.id +
      '">引用 ' +
      fmt(sentence.start) +
      "–" +
      fmt(sentence.end) +
      "</button>" +
      '<span class="ai-note">AI 草稿 · 演示回复 · 可点击引用核对原文</span>'
    );
  }

  function mostImportantWord(sentence) {
    const entries = sentence.words.filter(function (word) {
      return !!DATA.glossary[word.key];
    });
    if (entries.length) return entries[0].key;
    return sentence.words[0] ? sentence.words[0].key : "";
  }

  /* ---------- events ---------- */

  function bindEvents() {
    $$(".lens-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        setLens(btn.dataset.lens);
      });
    });
    $$(".mobile-tabs button").forEach(function (btn) {
      btn.addEventListener("click", function () {
        setLens(btn.dataset.lens);
      });
    });

    els.playBtn.addEventListener("click", togglePlay);
    els.loopBtn.addEventListener("click", toggleLoop);
    els.trackBtn.addEventListener("click", function (event) {
      event.stopPropagation();
      togglePopover(els.trackPop, els.trackBtn);
    });
    els.layerBtn.addEventListener("click", function (event) {
      event.stopPropagation();
      togglePopover(els.layerPop, els.layerBtn);
    });
    els.aiBtn.addEventListener("click", openAi);

    els.seekBar.addEventListener("input", function () {
      state.dragging = true;
      const value = parseFloat(els.seekBar.value);
      state.time = value;
      try {
        els.media.currentTime = value;
      } catch (error) {
        /* ignore */
      }
      onTime();
      renderSubtitle(true);
    });
    els.seekBar.addEventListener("change", function () {
      state.dragging = false;
      const value = parseFloat(els.seekBar.value);
      setMediaTime(value, { syncSelection: true });
    });

    els.speedSel.addEventListener("change", function () {
      state.speed = parseFloat(els.speedSel.value) || 1;
      els.media.playbackRate = state.speed;
      if (state.lens === "learn") renderDock();
      updateStatePill();
      showToast("播放速度 " + state.speed + "×");
    });

    els.trackText.addEventListener("change", function () {
      state.tracks.text = els.trackText.checked;
      applyTrackState();
    });
    els.trackAudio.addEventListener("change", function () {
      state.tracks.audio = els.trackAudio.checked;
      applyTrackState();
    });
    els.trackVideo.addEventListener("change", function () {
      state.tracks.video = els.trackVideo.checked;
      applyTrackState();
    });
    els.resetTracks.addEventListener("click", function () {
      state.tracks = { text: true, audio: true, video: true };
      applyTrackState();
      showToast("三轨已全部恢复");
    });
    els.videoRestore.addEventListener("click", function () {
      state.tracks.video = true;
      applyTrackState();
      showToast("视频轨已展开");
    });

    els.layerTree.addEventListener("change", function () {
      state.layers.tree = els.layerTree.checked;
      applyLayerState();
    });
    els.layerSubtitle.addEventListener("change", function () {
      state.layers.subtitle = els.layerSubtitle.checked;
      applyLayerState();
    });
    els.layerInspector.addEventListener("change", function () {
      state.layers.inspector = els.layerInspector.checked;
      applyLayerState();
    });
    els.layerTranslation.addEventListener("change", function () {
      state.layers.translation = els.layerTranslation.checked;
      applyLayerState();
      if (state.lens === "learn") renderDock();
    });
    els.layerHeat.addEventListener("change", function () {
      state.layers.heat = els.layerHeat.checked;
      applyLayerState();
      showToast(state.layers.heat ? "掌握度热力已开启（演示）" : "掌握度热力已关闭");
    });

    els.zoomOut.addEventListener("click", function () {
      zoomBy(-1);
    });
    els.zoomIn.addEventListener("click", function () {
      zoomBy(1);
    });

    els.capBadge.addEventListener("click", function () {
      showToast(
        "A 级 = 自有 / 已授权素材，可公开演示；B 级需要署名与来源标注；C 级仅站内学习。本原型使用 A 级本地样片。",
        4500
      );
    });

    els.tree.addEventListener("click", function (event) {
      const item = event.target.closest(".tree-item");
      if (item) {
        selectSentence(item.dataset.sid);
        return;
      }
      const head = event.target.closest(".tree-chapter-head");
      if (head) {
        const chapter = DATA.chapters.find(function (item) {
          return item.id === head.dataset.chapter;
        });
        if (chapter && chapter.sentences[0]) selectSentence(chapter.sentences[0].id);
      }
    });

    els.minimapTrack.addEventListener("click", function (event) {
      const segment = event.target.closest(".mini-seg");
      if (!segment) return;
      selectSentence(segment.dataset.sid);
    });

    els.sentenceStrip.addEventListener("click", function (event) {
      const chip = event.target.closest(".strip-chip");
      if (chip) selectSentence(chip.dataset.sid);
    });

    els.subtitleLayer.addEventListener("click", function (event) {
      const word = event.target.closest(".sub-word");
      if (!word) return;
      selectWord(word.dataset.sid, Number(word.dataset.word));
    });

    els.inspector.addEventListener("click", function (event) {
      const chip = event.target.closest(".word-chip");
      if (chip) {
        selectWord(chip.dataset.sid, Number(chip.dataset.word));
        return;
      }
      const button = event.target.closest("[data-insp]");
      if (!button) return;
      handleInspectorAction(button.dataset.insp);
    });

    els.dock.addEventListener("click", handleDockClick);
    els.dock.addEventListener("input", function (event) {
      if (event.target && event.target.id === "reviewInput") {
        state.review.draft = event.target.value;
      }
    });
    els.dock.addEventListener("keydown", function (event) {
      if (event.target && event.target.id === "reviewInput" && event.key === "Enter") {
        event.preventDefault();
        submitReview(false);
      }
    });

    els.aiClose.addEventListener("click", closeAi);
    els.aiForm.addEventListener("submit", function (event) {
      event.preventDefault();
      const question = els.aiInput.value.trim();
      if (!question) return;
      appendAiMessage("user", escapeHtml(question));
      els.aiInput.value = "";
      window.setTimeout(function () {
        appendAiMessage("bot", aiAnswerFor(question));
      }, 320);
    });
    els.aiThread.addEventListener("click", function (event) {
      const citation = event.target.closest("[data-cite]");
      if (!citation) return;
      const sentence = byId.get(citation.dataset.cite);
      if (!sentence) return;
      selectSentence(sentence.id);
      closeAi();
      showToast("已定位到第 " + sentence.idx + " 句");
    });

    document.addEventListener("click", function (event) {
      if (event.target.closest(".popover")) return;
      if (event.target.closest("#trackBtn") || event.target.closest("#layerBtn")) return;
      closePopovers();
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        closePopovers();
        closeAi();
        return;
      }
      const target = event.target;
      if (
        target &&
        (target.matches("input, textarea, select") || target.isContentEditable)
      ) {
        return;
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (/^[1-5]$/.test(event.key)) {
        event.preventDefault();
        setLens(LENSES[Number(event.key) - 1]);
        return;
      }
      if (event.code === "Space") {
        event.preventDefault();
        togglePlay();
        return;
      }
      if (event.key === "ArrowLeft") {
        event.preventDefault();
        seekBy(-2);
        return;
      }
      if (event.key === "ArrowRight") {
        event.preventDefault();
        seekBy(2);
        return;
      }
      if (event.key === "l" || event.key === "L") {
        toggleLoop();
      }
    });

    els.media.addEventListener("play", updatePlayUi);
    els.media.addEventListener("pause", updatePlayUi);
    els.media.addEventListener("ended", function () {
      updatePlayUi();
      if (state.loop && state.loopRange) {
        setMediaTime(state.loopRange.start, { syncSelection: false });
        playMedia();
      }
    });
    els.media.addEventListener("seeked", function () {
      syncFromMedia();
      renderSubtitle(true);
    });
    els.media.addEventListener("loadedmetadata", function () {
      els.media.playbackRate = state.speed;
      try {
        els.media.currentTime = state.time;
      } catch (error) {
        /* ignore */
      }
      onTime();
    });
    els.media.addEventListener("error", function () {
      showToast("样片加载失败：请确认 /proto/lens-workbench/assets/sample.mp4 可访问");
    });
  }

  function handleInspectorAction(action) {
    const sentence = selectedSentence() || sentences[0];
    if (!sentence) return;
    switch (action) {
      case "play":
        selectSentence(sentence.id, { play: true });
        break;
      case "loop":
        enableLoopForSentence(sentence);
        break;
      case "split":
        state.split = true;
        setLens("learn");
        renderDock();
        showToast("已进入 Learn，展示意群拆分");
        break;
      case "add":
        addToPlaylist(sentence.id);
        break;
      case "say":
        speak(sentence.text, "朗读本句（浏览器语音）");
        break;
      case "ai":
      case "ask-word":
        openAi();
        break;
      case "play-word": {
        const word = sentence.words[state.sel.wordIndex];
        if (word) {
          setMediaTime(word.start, { syncSelection: false });
          playMedia();
          showToast("播放单词：" + stripWord(word.text));
        }
        break;
      }
      case "loop-word": {
        const word = sentence.words[state.sel.wordIndex];
        if (word) enableLoopRange(word.start, word.end, stripWord(word.text));
        break;
      }
      case "say-word": {
        const word = sentence.words[state.sel.wordIndex];
        if (word) speak(stripWord(word.text), "朗读单词：" + stripWord(word.text));
        break;
      }
      case "save-word": {
        const word = sentence.words[state.sel.wordIndex];
        if (word) showToast("已加入生词本（演示）：" + stripWord(word.text));
        break;
      }
      case "word-sentence":
        selectSentence(sentence.id, { seek: false });
        break;
      case "meta-play":
        setMediaTime(0, { syncSelection: true });
        playMedia();
        break;
      case "meta-ai":
        openAi();
        break;
      default:
        break;
    }
  }

  function handleDockClick(event) {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const action = button.dataset.action;

    switch (action) {
      case "sample-play":
        disableLoop(true);
        setLens("preview");
        setMediaTime(0, { syncSelection: true });
        playMedia();
        showToast("播放 27 秒本地样片");
        break;
      case "open-ai":
        openAi();
        break;
      case "preview-core":
        selectSentence("s2", { play: true });
        break;
      case "loop-select": {
        const sentence = selectedSentence() || sentences[0];
        const loopingThis =
          state.loop && state.loopKind === "sentence" && state.loopSentenceId === sentence.id;
        if (loopingThis) disableLoop(false);
        else enableLoopForSentence(sentence);
        break;
      }
      case "slow-toggle": {
        state.speed = state.speed === 0.75 ? 1 : 0.75;
        els.speedSel.value = String(state.speed);
        els.media.playbackRate = state.speed;
        renderDock();
        showToast("播放速度 " + state.speed + "×");
        break;
      }
      case "split":
        state.split = !state.split;
        renderDock();
        showToast(state.split ? "已拆分意群，点任意块单独循环" : "已收起意群拆分");
        break;
      case "play-chunk": {
        const start = parseFloat(button.dataset.start);
        const end = parseFloat(button.dataset.end);
        enableLoopRange(start, end, "意群 " + fmt(start) + "–" + fmt(end));
        break;
      }
      case "toggle-translation":
        state.layers.translation = !state.layers.translation;
        applyLayerState();
        renderDock();
        showToast(state.layers.translation ? "翻译已显示" : "翻译已隐藏");
        break;
      case "review-submit":
        submitReview(false);
        break;
      case "review-reveal":
        submitReview(true);
        break;
      case "review-next":
        nextReviewSentence();
        break;
      case "record-start":
        startRecording();
        break;
      case "record-stop":
        stopRecording();
        break;
      case "record-reset":
        resetRecording();
        break;
      case "recite-play": {
        const sentence = selectedSentence() || sentences[0];
        setMediaTime(sentence.start, { syncSelection: false });
        playMedia();
        showToast("听原句（字幕仍隐藏）");
        break;
      }
      case "pl-add":
        addToPlaylist(button.dataset.sid || (selectedSentence() || {}).id);
        break;
      case "pl-up":
        movePlaylist(Number(button.dataset.index), -1);
        break;
      case "pl-down":
        movePlaylist(Number(button.dataset.index), 1);
        break;
      case "pl-remove":
        removePlaylist(Number(button.dataset.index));
        break;
      case "pl-play":
        playPlaylist();
        break;
      case "pl-export":
        exportPlaylist();
        break;
      case "pl-copy":
        copyText(state.exportJson);
        break;
      case "pl-clear":
        state.playlist = [];
        state.exportJson = "";
        renderDock();
        showToast("片单已清空");
        break;
      default:
        break;
    }
  }

  /* ---------- init ---------- */

  function useSeekableSource() {
    if (!window.fetch || !window.URL || !window.URL.createObjectURL) return;
    window
      .fetch(DATA.meta.media, { cache: "force-cache" })
      .then(function (response) {
        return response.ok ? response.blob() : null;
      })
      .then(function (blob) {
        if (!blob || blob.size < 1024) return;
        mediaObjectUrl = window.URL.createObjectURL(blob);
        els.media.src = mediaObjectUrl;
        els.media.load();
      })
      .catch(function () {
        /* keep the plain /proto asset as fallback */
      });
  }

  function init() {
    if (els.sentenceCount) els.sentenceCount.textContent = sentences.length + " 句";
    if (els.metaLine) {
      els.metaLine.textContent =
        DATA.meta.subtitle + " · " + DATA.meta.sampleLabel + " · " + DATA.meta.difficulty;
    }
    els.seekBar.max = String(DATA.meta.duration);
    els.seekBar.value = String(state.time);
    els.timeLabel.textContent = fmt(state.time) + " / " + fmt(DATA.meta.duration);
    if (els.capBadge) els.capBadge.textContent = DATA.meta.badge;

    renderTree();
    renderMinimap();
    renderStrip();
    renderSubtitle(true);
    renderInspector();
    renderDock();
    updateReciteCover(selectedSentence() || sentences[0]);
    setZoomIndex(1);
    applyLayerState();
    applyTrackState();
    setLens("preview", true);
    updatePlayhead(state.time);
    updateStatePill();
    bindEvents();
    useSeekableSource();

    try {
      els.media.currentTime = state.time;
      els.media.playbackRate = state.speed;
    } catch (error) {
      /* ignore */
    }

    if (els.media.readyState >= 1) onTime();

    window.addEventListener("pagehide", function () {
      if (mediaObjectUrl) {
        window.URL.revokeObjectURL(mediaObjectUrl);
        mediaObjectUrl = null;
      }
    });

    function frame() {
      if (!els.media.paused) syncFromMedia();
      window.requestAnimationFrame(frame);
    }
    window.requestAnimationFrame(frame);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();
