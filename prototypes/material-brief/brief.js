(() => {
  'use strict';

  const DATA = window.BRIEF_DATA;
  if (!DATA || !DATA.meta) return;

  const M = DATA.meta;
  const TITLE_EN = 'Opening & the traits of a “good salesman”';
  const GUIDE_TITLE_EN = 'Understand first, listen second: a sales coach on “what makes a good salesman”';
  const CHAPTERS = DATA.chapters;
  const SENTENCES = DATA.sentences;
  const SENTENCE_BY_ID = new Map(SENTENCES.map((s) => [s.id, s]));
  const CHAPTER_BY_ID = new Map(CHAPTERS.map((c) => [c.id, c]));
  const PARAGRAPH_BY_ID = new Map();
  const CHAPTER_OF_SENTENCE = new Map();
  const PARAGRAPH_OF_SENTENCE = new Map();

  CHAPTERS.forEach((c) => {
    c.paragraphs.forEach((p) => {
      PARAGRAPH_BY_ID.set(p.id, { ...p, chapterId: c.id });
      p.sentenceIds.forEach((sid) => {
        CHAPTER_OF_SENTENCE.set(sid, c.id);
        PARAGRAPH_OF_SENTENCE.set(sid, p.id);
      });
    });
  });

  const PARAGRAPH_COUNT = CHAPTERS.reduce((n, c) => n + c.paragraphs.length, 0);
  const PREVIEW = { start: M.audio.start, end: M.audio.end };
  const TAG_ZH = { core: '核心', evidence: '证据', turn: '转折', qa: '问答' };
  const TAG_EN = { core: 'Core', evidence: 'Evidence', turn: 'Turn', qa: 'Q&A' };
  const TAG_CLASS = { core: 'tag-core', evidence: 'tag-evidence', turn: 'tag-turn', qa: 'tag-qa' };
  const INTENTS = [
    { id: 'overview', zh: '先了解大意', en: 'Get the gist' },
    { id: 'argument', zh: '抓论证结构', en: 'Argument structure' },
    { id: 'listening', zh: '练听力辨音', en: 'Listening decoding' },
    { id: 'vocab', zh: '记表达词汇', en: 'Vocabulary' },
    { id: 'discuss', zh: '准备讨论', en: 'Discussion prep' },
  ];
  const GLOSSARY_TERMS = M.glossary
    .map((g) => g.term)
    .sort((a, b) => b.length - a.length);

  const audio = document.getElementById('previewAudio');

  const state = {
    view: 'full',
    lang: 'zh',
    selected: new Set(),
    expanded: new Set(['c1']),
    paraExpanded: new Set(),
    filter: 'all',
    intents: new Set(),
    notes: [],
    panelId: null,
    modal: null,
    training: null,
    activeChapter: 'c1',
    loadingTimer: null,
    focusChapter: null,
  };

  const initialChapter = CHAPTER_BY_ID.get('c1');
  if (initialChapter) {
    initialChapter.paragraphs.forEach((p) => state.paraExpanded.add(p.id));
  }

  function esc(value) {
    return String(value).replace(/[&<>"']/g, (ch) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[ch]));
  }

  function tx(zh, en) {
    return state.lang === 'en' ? en : zh;
  }

  function pad(n) {
    return String(n).padStart(2, '0');
  }

  function fmt(seconds) {
    const t = Math.max(0, Number(seconds) || 0);
    return `${Math.floor(t / 60)}:${pad(Math.floor(t % 60))}`;
  }

  function fmtPrecise(seconds) {
    const t = Math.max(0, Number(seconds) || 0);
    const rest = (t % 60).toFixed(1).padStart(4, '0');
    return `${pad(Math.floor(t / 60))}:${rest}`;
  }

  function fmtRange(range) {
    return `${fmt(range.start)}–${fmt(range.end)}`;
  }

  function timeNow() {
    try {
      return new Date().toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
    } catch (err) {
      return '';
    }
  }

  function highlight(text) {
    let out = esc(text);
    GLOSSARY_TERMS.forEach((term) => {
      const safeTerm = term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const re = new RegExp(`\\b${safeTerm}\\b`, 'gi');
      out = out.replace(re, (match) => `<span class="hl">${match}</span>`);
    });
    return out;
  }

  function selectedSentences() {
    return [...state.selected]
      .map((id) => SENTENCE_BY_ID.get(id))
      .filter(Boolean)
      .sort((a, b) => a.start - b.start);
  }

  function selectedRange() {
    const list = selectedSentences();
    if (!list.length) return null;
    return {
      start: list[0].start,
      end: list.reduce((max, s) => Math.max(max, s.end), 0),
    };
  }

  function mergeBands(list) {
    const bands = [];
    list.forEach((s) => {
      const last = bands[bands.length - 1];
      if (last && s.start <= last.end + 0.08) {
        last.end = Math.max(last.end, s.end);
      } else {
        bands.push({ start: s.start, end: s.end });
      }
    });
    return bands;
  }

  function selectionBandsHTML() {
    const list = selectedSentences();
    if (!list.length) return '';
    return mergeBands(list)
      .map((band) => {
        const left = (band.start / M.duration) * 100;
        const width = ((band.end - band.start) / M.duration) * 100;
        return `<div class="selection-band" style="left:${left.toFixed(3)}%;width:${Math.max(width, 0.4).toFixed(3)}%"></div>`;
      })
      .join('');
  }

  function previewBandHTML() {
    const left = (PREVIEW.start / M.duration) * 100;
    const width = ((PREVIEW.end - PREVIEW.start) / M.duration) * 100;
    return `<div class="tl-preview" aria-hidden="true"><div class="tl-preview-band" style="left:${left.toFixed(3)}%;width:${width.toFixed(3)}%"></div></div>`;
  }

  function chaptersInRange(range) {
    return CHAPTERS.filter((c) => c.end > range.start + 0.01 && c.start < range.end - 0.01);
  }

  function chapterNames(range) {
    const list = chaptersInRange(range);
    if (!list.length) return tx('无', 'None');
    return list.map((c) => `${c.num} ${tx(c.titleZh, c.titleEn)}`).join(' · ');
  }

  function matchesFilter(s) {
    if (state.filter === 'all') return true;
    if (state.filter === 'speaker:Ksenia') return s.speaker === 'Ksenia';
    if (state.filter === 'speaker:Nick') return s.speaker === 'Nick White';
    return s.tag === state.filter;
  }

  function matchCount(items) {
    return items.filter(matchesFilter).length;
  }

  function filterLabel() {
    const map = {
      all: tx('全部', 'All'),
      core: tx('核心', 'Core'),
      evidence: tx('证据', 'Evidence'),
      turn: tx('转折', 'Turn'),
      qa: tx('问答', 'Q&A'),
      'speaker:Ksenia': 'Ksenia',
      'speaker:Nick': 'Nick',
    };
    return map[state.filter] || '';
  }

  function waveBarsHTML(count = 44) {
    let out = '';
    for (let i = 0; i < count; i += 1) {
      const h = 18 + Math.abs(Math.sin(i * 1.71) + Math.sin(i * 0.53)) * 24;
      out += `<i style="height:${Math.min(96, h).toFixed(1)}%"></i>`;
    }
    return out;
  }

  const ICON_PLAY = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>';
  const ICON_PAUSE = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 5h4v14H7zM13 5h4v14h-4z"/></svg>';
  const ICON_CHEVRON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>';

  let toastTimer = null;
  function toast(message) {
    const el = document.getElementById('toast');
    if (!el) return;
    el.textContent = message;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2800);
  }

  function heroHTML() {
    const chips = [
      `<span class="chip chip-accent">${esc(M.difficulty)} · ${tx('原型标注', 'annotated')}</span>`,
      `<span class="chip">${tx('时长', 'Duration')} ${esc(M.durationLabel)}</span>`,
      `<span class="chip">${M.sentenceCount} ${tx('句', 'sentences')} · ${M.wordCount} ${tx('词', 'words')}</span>`,
      `<span class="chip">${tx('语速', 'Rate')} ${esc(M.speechRate)}</span>`,
      `<span class="chip">${esc(M.accent)}</span>`,
    ].join('');

    return `
      <section class="hero">
        <div>
          <p class="eyebrow">MATERIAL BRIEF · ${esc(tx(M.title, TITLE_EN))}</p>
          <h1>${esc(tx(M.guideTitle, GUIDE_TITLE_EN))}</h1>
          <p class="hero-deck">${esc(tx(M.summaryZh, M.summaryEn))}</p>
          <div class="meta-chips">${chips}</div>
          <div class="source-row">
            <img class="source-poster" src="${esc(M.poster)}" alt="" />
            <div class="source-copy">
              <b>${esc(M.source)}</b>
              <span>${esc(M.channel)} · ${esc(M.durationLabel)} · seg01 · 2 ${tx('位说话人', 'speakers')}</span>
            </div>
            <span class="source-badge">${tx('真实语料', 'REAL DATA')}</span>
          </div>
          <p class="hero-note">${tx(
            '难度、口音为原型标注；语速按 701 词 ÷ 3:45 估算。下方结构树可多选句子，再决定学习范围。',
            'Difficulty and accent are prototype annotations; rate is 701 words ÷ 3:45. Multi-select sentences below to define your study range.'
          )}</p>
        </div>
        <div class="audio-card">
          <div class="audio-top">
            <button class="audio-play" type="button" id="audioToggle" data-act="audio-toggle" aria-label="${tx('播放试听', 'Play preview')}">${ICON_PLAY}</button>
            <div>
              <p class="audio-title">${tx('真实试听 · 承诺与勇气', 'Real preview · Commitment & courage')}</p>
              <p class="audio-sub">${fmt(PREVIEW.start)}–${fmt(PREVIEW.end)} · 27 ${tx('秒', 'sec')}</p>
            </div>
          </div>
          <div class="audio-track"><div class="audio-fill" id="audioFill"></div></div>
          <div class="audio-times"><span id="audioCur">00:00</span><span id="audioTotal">00:26</span></div>
          <div class="audio-wave" id="audioWave" aria-hidden="true">${waveBarsHTML()}</div>
          <p class="audio-note">${tx(
            '截取自 seg01 原始音轨 00:26–00:52；静态文件，不是 TTS。',
            'Excerpted from the original seg01 track 00:26–00:52; static file, not TTS.'
          )}</p>
          <div class="lang-note">
            <b>${tx('L1 中文辅助已开启', 'L1 English support on')}</b> · ${tx(
              '摘要、路径与逐句释义显示中文；英文原文保留。',
              'Summary and path are in English; Chinese translations are hidden.'
            )}
          </div>
        </div>
      </section>`;
  }

  function filterChip(value, label) {
    const active = state.filter === value;
    return `<button class="filter-chip ${active ? 'active' : ''}" type="button" data-act="filter" data-id="${value}" aria-pressed="${active}">${label}</button>`;
  }

  function timelineHTML() {
    return `
      <div class="timeline" role="list" aria-label="${tx('章节时间轴', 'Chapter timeline')}">
        ${CHAPTERS.map((c) => {
          const active = state.activeChapter === c.id;
          const flex = Math.max(c.end - c.start, 1);
          return `<button class="tl-block ${active ? 'active' : ''}" type="button" role="listitem" data-act="chapter-jump" data-id="${c.id}" style="flex:${flex.toFixed(1)}" title="${esc(c.num)} ${esc(tx(c.titleZh, c.titleEn))} · ${fmt(c.start)}">
            <span class="tl-num">${c.num}</span>
            <span class="tl-title">${esc(tx(c.titleZh, c.titleEn))}</span>
            <span class="tl-time">${fmt(c.start)}</span>
          </button>`;
        }).join('')}
        ${previewBandHTML()}
      </div>
      <div class="selection-track" id="selectionTrack" aria-hidden="true">${selectionBandsHTML()}</div>
      <div class="timeline-legend">
        <span><i class="legend-dot"></i>${tx('真实试听', 'Real preview')} ${fmt(PREVIEW.start)}–${fmt(PREVIEW.end)}</span>
        <span><i class="legend-dot accent"></i>${tx('已选片段', 'Selected')}</span>
        <span>${M.sentenceCount} ${tx('句', 'sentences')} · ${esc(M.durationLabel)}</span>
      </div>`;
  }

  function sentenceHTML(s) {
    const visible = matchesFilter(s);
    const selected = state.selected.has(s.id);
    const nick = s.speaker === 'Nick White';
    const tag = state.lang === 'en' ? TAG_EN[s.tag] : TAG_ZH[s.tag];
    return `<div class="sentence-row ${selected ? 'selected' : ''}" data-row-sid="${s.id}" ${visible ? '' : 'hidden'}>
      <label class="check" title="${tx('选择句子', 'Select sentence')} ${s.idx}">
        <input type="checkbox" data-check-sentence="${s.id}" ${selected ? 'checked' : ''} aria-label="${tx('选择第', 'Select sentence')} ${s.idx} ${tx('句', '')}" />
        <span>✓</span>
      </label>
      <div class="sentence-body" role="button" tabindex="0" data-act="sentence-open" data-id="${s.id}" aria-label="${tx('查看第', 'Open sentence')} ${s.idx} ${tx('句', '')}">
        <div class="sentence-top">
          <span class="sentence-idx">#${pad(s.idx)}</span>
          <span class="speaker-dot ${nick ? 'nick' : ''}"></span>
          <span class="speaker-name">${esc(nick ? 'Nick' : s.speaker)}</span>
          <span class="sentence-time">${fmtPrecise(s.start)}</span>
        </div>
        <p class="sentence-text">${highlight(s.text)}</p>
        ${state.lang === 'zh' ? `<p class="sentence-zh">${esc(s.zh)}</p>` : ''}
      </div>
      <span class="sentence-tag ${TAG_CLASS[s.tag] || 'tag-qa'}">${tag}</span>
    </div>`;
  }

  function paragraphHTML(p, chapter) {
    const items = p.sentenceIds.map((id) => SENTENCE_BY_ID.get(id)).filter(Boolean);
    const first = items[0];
    const last = items[items.length - 1];
    const nSel = items.filter((s) => state.selected.has(s.id)).length;
    const nMatch = matchCount(items);
    const dimmed = state.filter !== 'all' && nMatch === 0;
    const showBody = state.paraExpanded.has(p.id) || state.filter !== 'all';
    return `<div class="paragraph ${dimmed ? 'dimmed' : ''}" data-paragraph-id="${p.id}">
      <div class="paragraph-row">
        <label class="check" title="${tx('选择本段', 'Select paragraph')}">
          <input type="checkbox" data-check-paragraph="${p.id}" aria-label="${tx('选择本段', 'Select paragraph')} ${p.num}" />
          <span>✓</span>
        </label>
        <div class="paragraph-title" role="button" tabindex="0" data-act="paragraph-toggle" data-id="${p.id}">
          <b>${esc(tx(p.titleZh, p.titleEn))}</b><span>${p.num} · ${items.length} ${tx('句', 'sentences')}</span>
        </div>
        <span class="paragraph-meta" data-meta-paragraph="${p.id}">${first ? fmt(first.start) : ''}–${last ? fmt(last.end) : ''} · ${nSel} ${tx('已选', 'sel.')}</span>
      </div>
      <div class="paragraph-body" ${showBody ? '' : 'hidden'}>
        ${items.map(sentenceHTML).join('')}
      </div>
    </div>`;
  }

  function chapterHTML(c) {
    const items = c.paragraphs.flatMap((p) => p.sentenceIds.map((id) => SENTENCE_BY_ID.get(id)).filter(Boolean));
    const nSel = items.filter((s) => state.selected.has(s.id)).length;
    const nMatch = matchCount(items);
    const dimmed = state.filter !== 'all' && nMatch === 0;
    const expanded = state.expanded.has(c.id);
    const showBody = expanded || state.filter !== 'all';
    return `<div class="chapter ${expanded ? 'expanded' : ''} ${dimmed ? 'dimmed' : ''}" id="chapter-${c.id}" data-chapter-id="${c.id}">
      <div class="chapter-row">
        <label class="check" title="${tx('选择本章', 'Select chapter')}">
          <input type="checkbox" data-check-chapter="${c.id}" aria-label="${tx('选择第', 'Select chapter')} ${c.num} ${tx('章', '')}" />
          <span>✓</span>
        </label>
        <button class="chapter-toggle" type="button" data-act="chapter-toggle" data-id="${c.id}" aria-expanded="${expanded}" aria-label="${tx('展开或收起', 'Expand or collapse')} ${c.num} ${tx('章', '')}">${ICON_CHEVRON}</button>
        <div class="chapter-title-wrap" role="button" tabindex="0" data-act="chapter-open" data-id="${c.id}">
          <div class="chapter-title">
            <span class="chapter-num">${c.num}</span>
            <b>${esc(tx(c.titleZh, c.titleEn))}</b>
            <small>${fmt(c.start)}–${fmt(c.end)}</small>
          </div>
          <p class="chapter-gist">${esc(tx(c.gistZh, c.gistEn))}</p>
        </div>
        <div class="chapter-meta" data-meta-chapter="${c.id}"><span>${items.length} ${tx('句', 'sentences')}</span><span>${nSel} ${tx('已选', 'selected')}</span></div>
      </div>
      <div class="chapter-body" ${showBody ? '' : 'hidden'}>
        ${c.paragraphs.map((p) => paragraphHTML(p, c)).join('')}
      </div>
    </div>`;
  }

  function treeHTML() {
    return CHAPTERS.map(chapterHTML).join('');
  }

  function treeToolbarHTML() {
    return `<div class="tree-toolbar">
      <span class="tree-count" id="treeCount">${treeCountHTML()}</span>
      <span class="grow"></span>
      <button class="ghost-btn" type="button" data-act="expand-all">${tx('展开全部', 'Expand all')}</button>
      <button class="ghost-btn" type="button" data-act="collapse-all">${tx('收起全部', 'Collapse all')}</button>
      <button class="ghost-btn danger" type="button" data-act="clear-selection">${tx('清空选择', 'Clear selection')}</button>
    </div>`;
  }

  function treeCountHTML() {
    if (state.filter === 'all') {
      return `<b>${SENTENCES.length}</b> ${tx('句', 'sentences')} · ${CHAPTERS.length} ${tx('章', 'chapters')} · ${PARAGRAPH_COUNT} ${tx('段', 'paragraphs')}`;
    }
    return `<b>${matchCount(SENTENCES)}</b> / ${SENTENCES.length} ${tx('句匹配', 'sentences match')} · ${filterLabel()}`;
  }

  function structureCardHTML() {
    return `<section class="card" id="structureCard">
      <div class="card-head">
        <div>
          <p class="card-kicker">STRUCTURE MAP · ${tx('结构导览', 'STRUCTURE')}</p>
          <h2 class="card-title">${tx('先看骨架，再选范围', 'See the skeleton, then choose a range')}</h2>
          <p class="card-sub">${tx('点击句子看原文与释义；勾选句子或段落，组成你的学习片段。', 'Click a sentence for the original and translation; tick sentences or paragraphs to build a study range.')}</p>
        </div>
        <div class="head-actions">
          <span class="chip chip-teal">${M.sentenceCount} ${tx('句 · 6 章', 'sentences · 6 chapters')}</span>
          <span class="chip chip-quiet" id="headSelected">${state.selected.size} ${tx('已选', 'selected')}</span>
        </div>
      </div>
      <div class="filter-bar">
        <span class="filter-label">${tx('筛选', 'Filter')}</span>
        ${filterChip('all', tx('全部', 'All'))}
        ${filterChip('core', tx('核心', 'Core'))}
        ${filterChip('evidence', tx('证据', 'Evidence'))}
        ${filterChip('turn', tx('转折', 'Turn'))}
        ${filterChip('qa', tx('问答', 'Q&A'))}
        <span class="filter-sep"></span>
        ${filterChip('speaker:Ksenia', 'Ksenia')}
        ${filterChip('speaker:Nick', 'Nick')}
      </div>
      ${timelineHTML()}
      ${treeToolbarHTML()}
      <div class="tree" id="tree">${treeHTML()}</div>
    </section>`;
  }

  function railHTML() {
    const learn = state.lang === 'en' ? M.learnEn : M.learnZh;
    const path = state.lang === 'en' ? M.pathEn : M.pathZh;
    return `<aside class="rail">
      <div class="rail-card">
        <p class="rail-kicker">WHY THIS BRIEF</p>
        <h3 class="rail-title">${tx('这段在讲什么', 'What this is about')}</h3>
        <p class="summary-text">${esc(tx(M.summaryZh, M.summaryEn))}</p>
      </div>
      <div class="rail-card">
        <p class="rail-kicker">WHAT YOU WILL LEARN</p>
        <h3 class="rail-title">${tx('你会学到', 'What you will learn')}</h3>
        <ul class="learn-list">${learn.map((item) => `<li>${esc(item)}</li>`).join('')}</ul>
      </div>
      <div class="rail-card">
        <p class="rail-kicker">WHO IT IS FOR</p>
        <h3 class="rail-title">${tx('适合谁', 'Who it is for')}</h3>
        <p class="audience-text">${esc(tx(M.audienceZh, M.audienceEn))}</p>
      </div>
      <div class="rail-card">
        <p class="rail-kicker">SUGGESTED PATH</p>
        <h3 class="rail-title">${tx('建议路径', 'Suggested path')}</h3>
        <ol class="path-list">${path.map((item) => `<li>${esc(item)}</li>`).join('')}</ol>
      </div>
      <div class="rail-card">
        <p class="rail-kicker">GLOSSARY</p>
        <h3 class="rail-title">${tx('词汇表', 'Glossary')}</h3>
        <ul class="glossary-list">${M.glossary.map((g) => `<li>
          <div class="glossary-term"><b>${esc(g.term)}</b>${state.lang === 'zh' ? `<span>${esc(g.zh)}</span>` : ''}</div>
          <p class="gloss-note">${esc(state.lang === 'zh' ? g.noteZh : g.noteEn)}</p>
        </li>`).join('')}</ul>
      </div>
    </aside>`;
  }

  function notesHTML() {
    if (!state.notes.length) {
      return `<div class="note assistant">
        <div class="note-head"><b>${tx('导览助手 · AI 草稿（模拟）', 'Guide assistant · AI draft (mock)')}</b><span>READY</span></div>
        <p>${tx('试试问：order taker 和 rainmaker 有什么区别？原型会用本地规则模拟回答。', 'Try asking: what is the difference between an order taker and a rainmaker? The prototype replies with local rules.')}</p>
      </div>`;
    }
    return state.notes.map((n) => `<div class="note ${n.role === 'assistant' ? 'assistant' : ''} ${n.typing ? 'typing' : ''}">
      <div class="note-head"><b>${esc(n.label)}</b><span>${esc(n.time || '')}</span></div>
      <p>${n.typing ? tx('正在检索本段原文…', 'Searching the transcript…') : esc(n.text)}</p>
    </div>`).join('');
  }

  function composeCardHTML() {
    return `<section class="card compose-card" id="composeCard">
      <div class="card-head">
        <div>
          <p class="card-kicker">BEFORE YOU LISTEN</p>
          <h2 class="card-title">${tx('带着问题去听', 'Listen with a question')}</h2>
          <p class="card-sub">${tx('意图会带入听力交接；备注与问题只留在原型内存。', 'Intents are passed to the listening handoff; notes and questions stay in prototype memory.')}</p>
        </div>
        <div class="head-actions"><span class="chip chip-quiet" id="intentCount">${intentCountText()}</span></div>
      </div>
      <div class="compose-body">
        <div class="compose-label">${tx('学习意图', 'Study intent')} <small>${tx('可多选', 'multi-select')}</small></div>
        <div class="intent-chips">
          ${INTENTS.map((i) => `<button class="intent-chip ${state.intents.has(i.id) ? 'active' : ''}" type="button" data-act="intent" data-id="${i.id}" aria-pressed="${state.intents.has(i.id)}">${esc(tx(i.zh, i.en))}</button>`).join('')}
        </div>
        <div class="notes-grid">
          <div class="note-box">
            <div class="compose-label">${tx('写备注', 'Add a note')} <small>${tx('仅自己可见', 'private')}</small></div>
            <div class="composer">
              <textarea id="noteInput" placeholder="${tx('比如：03 章的健身房类比没听懂，精听时重点看。', 'e.g. I did not follow the gym analogy in chapter 03; focus there.')}"></textarea>
              <div class="composer-actions">
                <button class="mini-btn primary" type="button" data-act="save-note">${tx('保存备注', 'Save note')}</button>
                <button class="mini-btn" type="button" data-act="clear-note">${tx('清空', 'Clear')}</button>
              </div>
            </div>
          </div>
          <div class="note-box">
            <div class="compose-label">${tx('问导览助手', 'Ask the guide')} <small>${tx('原型模拟回复', 'mock reply')}</small></div>
            <div class="composer">
              <textarea id="askInput" placeholder="${tx('比如：order taker 和 rainmaker 有什么区别？', 'e.g. What is the difference between an order taker and a rainmaker?')}"></textarea>
              <div class="composer-actions">
                <button class="mini-btn primary" type="button" data-act="ask">${tx('提问', 'Ask')}</button>
              </div>
            </div>
            <div class="note-list" id="noteList">${notesHTML()}</div>
          </div>
        </div>
      </div>
    </section>`;
  }

  function selectionCopy() {
    const list = selectedSentences();
    if (!list.length) {
      return {
        title: tx('未选择片段 · 默认学习完整素材', 'No segment selected · full audio by default'),
        hint: tx('勾选句子可只学选中段；不勾选则从头开始。', 'Tick sentences to study a segment; otherwise start from the beginning.'),
      };
    }
    const range = selectedRange();
    return {
      title: `${list.length} ${tx('句', 'sentences')} · ${fmtRange(range)}`,
      hint: `${tx('从', 'From')} 「${list[0].text.slice(0, 48)}…」 ${tx('开始', '')}`,
    };
  }

  function actionbarHTML() {
    const copy = selectionCopy();
    const none = state.selected.size === 0;
    return `<div class="actionbar" id="actionbar">
      <div class="selection-summary">
        <b id="selectionTitle">${esc(copy.title)}</b>
        <span id="selectionHint">${esc(copy.hint)}</span>
      </div>
      <div class="action-buttons">
        <button class="btn btn-ghost" type="button" data-act="start-full">${tx('从头开始', 'Start from 0')}</button>
        <button class="btn btn-secondary" type="button" data-act="start-selected" ${none ? 'disabled' : ''}>${tx('只学选中段', 'Selected only')}</button>
        <button class="btn btn-primary" type="button" data-act="start-current">${tx('开始学习', 'Start learning')} →</button>
      </div>
    </div>`;
  }

  function fullHTML() {
    return `${heroHTML()}
      <div class="brief-layout">
        <div class="main-col">${structureCardHTML()}${composeCardHTML()}</div>
        ${railHTML()}
      </div>
      ${actionbarHTML()}
      <p class="footer-note">${tx(
        '交互原型 · 数据来自 seg01 的 player 快照；难度、语速、口音为原型标注；页面不调用后端。',
        'Interactive prototype · data from a seg01 player snapshot; difficulty, rate and accent are annotations; no backend calls.'
      )}</p>`;
  }

  function seenHTML() {
    const list = selectedSentences();
    const range = selectedRange();
    const last = SENTENCE_BY_ID.get('s25');
    const count = list.length || 8;
    const rangeText = range ? fmtRange(range) : '00:54–01:20';
    const replyCount = state.notes.filter((n) => n.role === 'assistant').length;
    return `<div class="resume-view">
      <div style="display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:14px">
        <div>
          <p class="eyebrow">WELCOME BACK · ${tx('已看过导览', 'BRIEF SEEN')}</p>
          <h1 style="margin:0;font-family:var(--font-serif);font-size:clamp(23px,2.6vw,32px);font-weight:600;line-height:1.2">${esc(tx(M.guideTitle, GUIDE_TITLE_EN))}</h1>
        </div>
        <div class="meta-chips" style="margin:0">
          <span class="chip chip-accent">${esc(M.difficulty)}</span>
          <span class="chip">${esc(M.durationLabel)}</span>
          <span class="chip">${M.sentenceCount} ${tx('句', 'sentences')}</span>
        </div>
      </div>
      <div class="resume-bar">
        <div class="resume-icon" aria-hidden="true">◷</div>
        <div class="resume-copy">
          <b>${tx('继续上次导览', 'Continue where you left off')}</b>
          <span>03 ${tx('痛苦与成长', 'Pain & growth')} · ${tx('第', 'sentence')} ${last ? last.idx : 25} ${tx('句', '')} · ${tx('上次 2 小时前', '2 hours ago')}</span>
        </div>
        <div class="resume-progress">
          <div class="bar"><i style="width:34%"></i></div>
          <span>34% · ${tx('已看 22 / 66 句', '22 / 66 sentences')}</span>
        </div>
        <div class="resume-actions">
          <button class="btn btn-primary" type="button" data-act="continue-brief">${tx('继续导览', 'Continue')}</button>
          <button class="btn btn-secondary" type="button" data-act="restart-brief">${tx('重看完整导览', 'Replay brief')}</button>
        </div>
      </div>
      <div class="resume-grid">
        <div class="resume-mini">
          <h3>${tx('上次停留', 'Last position')}</h3>
          <p>03 ${tx('痛苦与成长', 'Pain & growth')} · ${tx('第 25 句「健身房」类比', 'sentence 25, the gym analogy')}</p>
        </div>
        <div class="resume-mini">
          <h3>${tx('已选片段', 'Selected range')}</h3>
          <p><b>${count} ${tx('句', 'sentences')}</b> · ${rangeText}</p>
        </div>
        <div class="resume-mini">
          <h3>${tx('备注与问题', 'Notes & questions')}</h3>
          <p><b>${state.notes.filter((n) => n.role !== 'assistant').length} ${tx('条', 'items')}</b> · ${replyCount} ${tx('条 AI 草稿回复', 'AI draft replies')}</p>
        </div>
      </div>
      <p class="resume-note">${tx(
        '已看过导览后，页面收窄为一条继续条；完整结构、筛选与多选仍在「继续导览 / 重看完整导览」中。',
        'After the first visit, the page collapses into one continue bar; the full structure, filters and multi-select remain behind Continue / Replay.'
      )}</p>
      <p class="footer-note">${tx('交互原型 · 已看过状态为模拟数据。', 'Interactive prototype · seen state is simulated.')}</p>
    </div>`;
  }

  function loadingHTML() {
    return `<div class="skeleton-wrap" aria-busy="true">
      <div class="skeleton hero"></div>
      <div class="skeleton line"></div>
      <div class="skeleton card"></div>
    </div>
    <div class="generating-note"><span class="spinner" aria-hidden="true"></span>${tx(
      '正在生成素材导览：章节、摘要与逐句释义约需 20–40 秒（原型模拟）。',
      'Generating brief: chapters, summary and sentence translations take about 20–40 seconds (simulated).'
    )}</div>`;
  }

  function stateCardHTML(kind) {
    const config = {
      error: {
        icon: '!',
        title: tx('导览加载失败', 'Brief failed to load'),
        body: tx('网络中断或导览服务暂不可用。音频与字幕不受影响，可以先进入听力或重试。', 'The network or brief service is unavailable. Audio and subtitles are unaffected; retry or enter listening.'),
        actions: `<button class="btn btn-primary" type="button" data-act="retry">${tx('重试', 'Retry')}</button><button class="btn btn-secondary" type="button" data-act="top-back">${tx('先进入听力', 'Enter listening')}</button>`,
      },
      empty: {
        icon: '○',
        title: tx('这段素材还没有导览', 'No brief for this material yet'),
        body: tx('可以先进入听力；或让系统生成一份草稿，再由编辑复核结构与释义。', 'Enter listening now, or generate a draft brief for an editor to review.'),
        actions: `<button class="btn btn-primary" type="button" data-act="generate">${tx('生成导览（模拟）', 'Generate brief (mock)')}</button><button class="btn btn-secondary" type="button" data-act="top-back">${tx('直接进入听力', 'Skip to listening')}</button>`,
      },
    }[kind];
    return `<div class="card" style="margin-top:18px"><div class="state-card">
      <div class="state-icon" aria-hidden="true">${config.icon}</div>
      <h2>${config.title}</h2>
      <p>${config.body}</p>
      <div class="state-actions">${config.actions}</div>
    </div></div>`;
  }

  function syncAudioCard() {
    if (!audio) return;
    const total = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 26.64;
    const ratio = total ? Math.min(1, (audio.currentTime || 0) / total) : 0;
    const fill = document.getElementById('audioFill');
    const cur = document.getElementById('audioCur');
    const totalEl = document.getElementById('audioTotal');
    const wave = document.getElementById('audioWave');
    if (fill) fill.style.width = `${(ratio * 100).toFixed(2)}%`;
    if (cur) cur.textContent = fmt(audio.currentTime || 0);
    if (totalEl) totalEl.textContent = fmt(total);
    if (wave) {
      const bars = wave.querySelectorAll('i');
      const played = Math.floor(ratio * bars.length);
      bars.forEach((bar, i) => bar.classList.toggle('played', i < played));
    }
    setPlayIcon(!audio.paused);
  }

  function setPlayIcon(playing) {
    const btn = document.getElementById('audioToggle');
    if (btn) {
      btn.innerHTML = playing ? ICON_PAUSE : ICON_PLAY;
      btn.setAttribute('aria-label', playing ? tx('暂停试听', 'Pause preview') : tx('播放试听', 'Play preview'));
    }
  }

  function toggleAudio() {
    if (!audio) return;
    if (audio.paused) {
      audio.play().then(() => toast(tx('正在播放 27 秒真实试听', 'Playing the 27-second real preview'))).catch(() => {
        toast(tx('浏览器阻止了自动播放，请再点一次。', 'Autoplay was blocked; please tap again.'));
      });
    } else {
      audio.pause();
    }
  }

  function treeCountUpdate() {
    const el = document.getElementById('treeCount');
    if (el) el.innerHTML = treeCountHTML();
  }

  function chapterMetaText(c) {
    const items = c.paragraphs.flatMap((p) => p.sentenceIds.map((id) => SENTENCE_BY_ID.get(id)).filter(Boolean));
    const nSel = items.filter((s) => state.selected.has(s.id)).length;
    return `<span>${items.length} ${tx('句', 'sentences')}</span><span>${nSel} ${tx('已选', 'selected')}</span>`;
  }

  function paragraphMetaText(p) {
    const items = p.sentenceIds.map((id) => SENTENCE_BY_ID.get(id)).filter(Boolean);
    const first = items[0];
    const last = items[items.length - 1];
    const nSel = items.filter((s) => state.selected.has(s.id)).length;
    return `${first ? fmt(first.start) : ''}–${last ? fmt(last.end) : ''} · ${nSel} ${tx('已选', 'sel.')}`;
  }

  function updateSelectionMeta() {
    document.querySelectorAll('[data-meta-chapter]').forEach((el) => {
      const c = CHAPTER_BY_ID.get(el.dataset.metaChapter);
      if (c) el.innerHTML = chapterMetaText(c);
    });
    document.querySelectorAll('[data-meta-paragraph]').forEach((el) => {
      const p = PARAGRAPH_BY_ID.get(el.dataset.metaParagraph);
      if (p) el.textContent = paragraphMetaText(p);
    });
    const head = document.getElementById('headSelected');
    if (head) head.textContent = `${state.selected.size} ${tx('已选', 'selected')}`;
  }

  function updateSelectionUI() {
    const copy = selectionCopy();
    const title = document.getElementById('selectionTitle');
    const hint = document.getElementById('selectionHint');
    if (title) title.textContent = copy.title;
    if (hint) hint.textContent = copy.hint;
    const btn = document.querySelector('[data-act="start-selected"]');
    if (btn) btn.disabled = state.selected.size === 0;
    const track = document.getElementById('selectionTrack');
    if (track) track.innerHTML = selectionBandsHTML();
    updateSelectionMeta();
    treeCountUpdate();
  }

  function refreshSelectionUI() {
    document.querySelectorAll('[data-row-sid]').forEach((row) => {
      const id = row.dataset.rowSid;
      const selected = state.selected.has(id);
      row.classList.toggle('selected', selected);
      const cb = row.querySelector('[data-check-sentence]');
      if (cb) cb.checked = selected;
    });
    syncChecks();
    updateSelectionUI();
  }

  function syncChecks() {
    document.querySelectorAll('[data-check-paragraph]').forEach((cb) => {
      const p = PARAGRAPH_BY_ID.get(cb.dataset.checkParagraph);
      if (!p) return;
      const n = p.sentenceIds.filter((id) => state.selected.has(id)).length;
      cb.checked = n === p.sentenceIds.length;
      cb.indeterminate = n > 0 && n < p.sentenceIds.length;
    });
    document.querySelectorAll('[data-check-chapter]').forEach((cb) => {
      const c = CHAPTER_BY_ID.get(cb.dataset.checkChapter);
      if (!c) return;
      const ids = c.paragraphs.flatMap((p) => p.sentenceIds);
      const n = ids.filter((id) => state.selected.has(id)).length;
      cb.checked = n === ids.length;
      cb.indeterminate = n > 0 && n < ids.length;
    });
  }

  function renderTree(resetScroll = false) {
    const tree = document.getElementById('tree');
    if (!tree) return;
    const top = tree.scrollTop;
    tree.innerHTML = treeHTML();
    tree.scrollTop = resetScroll ? 0 : top;
    syncChecks();
    updateSelectionMeta();
    updateSelectionUI();
    updateTimelineActive();
  }

  function updateTimelineActive() {
    document.querySelectorAll('.tl-block').forEach((el) => {
      el.classList.toggle('active', el.dataset.id === state.activeChapter);
    });
  }

  function expandChapter(id) {
    state.expanded.add(id);
    const c = CHAPTER_BY_ID.get(id);
    if (c) c.paragraphs.forEach((p) => state.paraExpanded.add(p.id));
  }

  function toggleChapter(id) {
    if (state.expanded.has(id)) {
      state.expanded.delete(id);
    } else {
      expandChapter(id);
    }
    renderTree();
  }

  function toggleParagraph(id) {
    if (state.paraExpanded.has(id)) {
      state.paraExpanded.delete(id);
    } else {
      state.paraExpanded.add(id);
    }
    renderTree();
  }

  function jumpChapter(id) {
    state.activeChapter = id;
    expandChapter(id);
    renderTree();
    updateTimelineActive();
    setTimeout(() => {
      const el = document.getElementById(`chapter-${id}`);
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 60);
  }

  function setFilter(value) {
    state.filter = value;
    document.querySelectorAll('.filter-chip').forEach((chip) => {
      const active = chip.dataset.id === value;
      chip.classList.toggle('active', active);
      chip.setAttribute('aria-pressed', String(active));
    });
    if (value !== 'all') {
      CHAPTERS.forEach((c) => {
        if (matchCount(c.paragraphs.flatMap((p) => p.sentenceIds.map((id) => SENTENCE_BY_ID.get(id)))) > 0) {
          expandChapter(c.id);
        }
      });
    }
    renderTree(true);
  }

  function setAllExpanded(expanded) {
    if (expanded) {
      CHAPTERS.forEach((c) => {
        expandChapter(c.id);
      });
    } else {
      state.expanded.clear();
      state.paraExpanded.clear();
    }
    renderTree();
  }

  function clearSelection() {
    if (!state.selected.size) {
      toast(tx('还没有选中句子。', 'No sentences selected yet.'));
      return;
    }
    state.selected.clear();
    renderTree();
    toast(tx('已清空选择，恢复完整素材。', 'Selection cleared; full audio restored.'));
  }

  function renderNotes() {
    const host = document.getElementById('noteList');
    if (!host) return;
    host.innerHTML = notesHTML();
    host.scrollTop = host.scrollHeight;
  }

  function intentCountText() {
    return state.intents.size
      ? tx(`已选 ${state.intents.size} 个意图`, `${state.intents.size} intents`)
      : tx('未选择意图', 'No intent yet');
  }

  function toggleIntent(id) {
    if (state.intents.has(id)) state.intents.delete(id);
    else state.intents.add(id);
    document.querySelectorAll('.intent-chip').forEach((chip) => {
      const active = state.intents.has(chip.dataset.id);
      chip.classList.toggle('active', active);
      chip.setAttribute('aria-pressed', String(active));
    });
    const count = document.getElementById('intentCount');
    if (count) count.textContent = intentCountText();
  }

  function saveNote() {
    const input = document.getElementById('noteInput');
    if (!input) return;
    const text = input.value.trim();
    if (!text) {
      toast(tx('先写一条备注。', 'Write a note first.'));
      return;
    }
    state.notes.push({
      id: `n_${Date.now().toString(36)}`,
      role: 'note',
      label: tx('我的备注', 'My note'),
      text,
      time: timeNow(),
    });
    input.value = '';
    renderNotes();
    toast(tx('备注已保存（原型内存）。', 'Note saved (prototype memory).'));
  }

  function clearNoteInput() {
    const input = document.getElementById('noteInput');
    if (input) input.value = '';
  }

  function replyFor(question) {
    const q = question.toLowerCase();
    if (/rainmaker|order taker|接单|订单承接/.test(q)) {
      return tx(
        '05 章把两者对照：order taker 等线索、处理已有订单；rainmaker 主动开发客户、创造机会。Nick 说真正做销售的是 rainmaker。回答基于本段原文，正式版会给出句子锚点。',
        'Chapter 05 contrasts them: order takers wait for leads and process existing orders; rainmakers create opportunities and bring in revenue. Nick says true salespeople are rainmakers. This reply is grounded in the transcript; production will add sentence anchors.'
      );
    }
    if (/commitment|承诺|投入/.test(q)) {
      return tx(
        'commitment 是 Nick 说的第一特质：愿意为做到最好而投入。对应 02 章 00:28 左右；courage 排第二。',
        'Commitment is Nick\'s first trait: willingness to invest to be the best. It sits around 00:28 in chapter 02; courage is second.'
      );
    }
    if (/introvert|内向/.test(q)) {
      return tx(
        '04 章说性格有影响但不是决定因素：内向者可以通过脚本、电话、邮件和买方心理训练成为顶尖销售。',
        'Chapter 04 says personality matters but is not decisive: introverts can become top sellers through scripts, calls, email and buyer psychology.'
      );
    }
    if (/听力|怎么听|结构|结构|练习|listen/.test(q)) {
      return tx(
        '建议先按 02 → 03 → 05 抓住承诺、痛苦、rainmaker 三段论证，再勾选这三段做精听；选择会带入听力训练。',
        'Try 02 → 03 → 05 for commitment, pain and rainmaker, then tick those ranges for intensive listening. The selection is carried into training.'
      );
    }
    return tx(
      '已记下。这是原型回复：正式版本会检索本段对齐文本与词汇注释，并在回答上标注「AI 草稿 / 编辑复核」，同时给出句子锚点。',
      'Noted. This is a prototype reply: production will retrieve the aligned transcript and glossary, label the answer as AI draft or human-reviewed, and cite sentence anchors.'
    );
  }

  function askGuide() {
    const input = document.getElementById('askInput');
    if (!input) return;
    const question = input.value.trim();
    if (!question) {
      toast(tx('先写一个问题。', 'Write a question first.'));
      return;
    }
    state.notes.push({
      id: `q_${Date.now().toString(36)}`,
      role: 'user',
      label: tx('我的问题', 'My question'),
      text: question,
      time: timeNow(),
    });
    input.value = '';
    const typingId = `a_${Date.now().toString(36)}`;
    state.notes.push({
      id: typingId,
      role: 'assistant',
      label: tx('导览助手 · AI 草稿（模拟）', 'Guide assistant · AI draft (mock)'),
      text: '',
      typing: true,
      time: timeNow(),
    });
    renderNotes();
    setTimeout(() => {
      const note = state.notes.find((n) => n.id === typingId);
      if (!note) return;
      note.typing = false;
      note.text = replyFor(question);
      note.time = tx('AI 草稿 · 刚刚', 'AI draft · just now');
      renderNotes();
    }, 1200);
  }

  function openHandoff(mode) {
    if (mode === 'selected' && !state.selected.size) {
      toast(tx('先勾选至少一句，或选择「从头开始」。', 'Tick at least one sentence, or start from the beginning.'));
      return;
    }
    const list = mode === 'selected' ? selectedSentences() : SENTENCES.slice().sort((a, b) => a.start - b.start);
    const range = mode === 'selected' ? selectedRange() : { start: 0, end: M.duration };
    const intents = INTENTS.filter((i) => state.intents.has(i.id)).map((i) => tx(i.zh, i.en));
    const humanNotes = state.notes.filter((n) => n.role === 'note').length;
    const params = {
      segment_id: M.segmentId,
      mode,
      range: {
        start: Number(range.start.toFixed(2)),
        end: Number(range.end.toFixed(2)),
      },
      sentence_ids: mode === 'selected' ? list.map((s) => s.id) : null,
      sentence_count: list.length,
      intents,
      note_count: humanNotes,
      brief_session_id: `brief_${Date.now().toString(36)}`,
      source: 'prototype',
    };
    state.modal = {
      mode,
      list,
      range,
      chapters: chaptersInRange(range),
      intents,
      humanNotes,
      params,
    };
    state.panelId = null;
    state.training = null;
    renderOverlay();
  }

  function modalHTML() {
    const m = state.modal;
    if (!m) return '';
    const modeLabel = m.mode === 'selected'
      ? tx('只学选中段', 'Selected range only')
      : tx('从头开始 · 完整素材', 'From the beginning · full audio');
    const countLabel = m.mode === 'selected'
      ? `${m.list.length} ${tx('句', 'sentences')}`
      : `${M.sentenceCount} ${tx('句', 'sentences')}`;
    const intentText = m.intents.length ? m.intents.join(' · ') : tx('未选择', 'None');
    const noteText = `${m.humanNotes} ${tx('条备注', 'notes')}`;
    const paramsText = JSON.stringify(m.params, null, 2);
    return `<div class="modal-backdrop" data-act="modal-close"></div>
      <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="handoffTitle">
        <div class="modal-head">
          <div>
            <p class="card-kicker">HANDOFF TO LISTENING · ${tx('交接单', 'HANDOFF')}</p>
            <h2 id="handoffTitle">${tx('准备开始学习', 'Ready to start learning')}</h2>
            <p>${tx('这是从素材导览进入听力训练的交接摘要（原型模拟）。', 'This is the brief-to-listening handoff summary (simulated).')}</p>
          </div>
          <button class="panel-close" type="button" data-act="modal-close" aria-label="${tx('关闭', 'Close')}">×</button>
        </div>
        <div class="modal-body">
          <dl class="handoff-grid">
            <dt>${tx('素材', 'Material')}</dt><dd><b>${esc(tx(M.title, TITLE_EN))}</b><br>${esc(M.source)}</dd>
            <dt>${tx('范围', 'Range')}</dt><dd><b>${modeLabel}</b> · ${fmtRange(m.range)}</dd>
            <dt>${tx('覆盖章节', 'Chapters')}</dt><dd>${esc(chapterNames(m.range))}</dd>
            <dt>${tx('句数', 'Sentences')}</dt><dd>${countLabel}</dd>
            <dt>${tx('学习意图', 'Intent')}</dt><dd>${esc(intentText)}</dd>
            <dt>${tx('备注', 'Notes')}</dt><dd>${noteText}</dd>
            <dt>${tx('进入后', 'Next')}</dt><dd>${tx('听力训练 · 原句精听（模拟）', 'Listening training · sentence intensive (mock)')}</dd>
          </dl>
          <pre class="params" aria-label="${tx('交接参数', 'Handoff parameters')}">${esc(paramsText)}</pre>
        </div>
        <div class="modal-actions">
          <button class="btn btn-ghost" type="button" data-act="modal-close">${tx('取消', 'Cancel')}</button>
          <button class="btn btn-secondary" type="button" data-act="copy-params">${tx('复制参数', 'Copy params')}</button>
          <button class="btn btn-primary" type="button" data-act="enter-training">${tx('进入听力（模拟）', 'Enter listening (mock)')}</button>
        </div>
      </div>`;
  }

  function trainingHTML() {
    const t = state.training;
    if (!t) return '';
    const modeLabel = t.mode === 'selected'
      ? tx('只学选中段', 'Selected range only')
      : tx('从头开始 · 完整素材', 'From the beginning · full audio');
    const lines = (t.list.length ? t.list : SENTENCES).slice(0, 3);
    return `<div class="training-sim" role="dialog" aria-modal="true" aria-labelledby="trainingTitle">
      <div class="training-top">
        <b>LangLab ${tx('听力训练', 'Listening')}</b>
        <span>${tx('原型模拟 · 未离开素材导览', 'Prototype · still inside Material Brief')}</span>
        <button class="mini-btn" type="button" data-act="training-close" style="margin-left:auto">${tx('返回导览', 'Back to brief')}</button>
      </div>
      <div class="training-body">
        <div class="training-card">
          <p class="card-kicker">LISTENING · HANDOFF PREVIEW</p>
          <h2 id="trainingTitle">${esc(tx(M.title, TITLE_EN))}</h2>
          <p>${tx('已收到素材导览的交接', 'Handoff received')} · ${modeLabel} · ${fmtRange(t.range)} · ${t.list.length} ${tx('句', 'sentences')}</p>
          <div class="faux-player">
            <button class="faux-play" type="button" data-act="training-toast" aria-label="${tx('模拟播放', 'Mock play')}">▶</button>
            <div class="faux-wave" aria-hidden="true">${waveBarsHTML(60)}</div>
            <span class="chip">${tx('完整音轨', 'Full audio')}</span>
          </div>
          <div class="faux-lines">
            ${lines.map((s) => `<div class="faux-line"><b>#${pad(s.idx)}</b><span>${esc(s.text)}</span></div>`).join('')}
          </div>
          <div class="modal-actions" style="padding:0;justify-content:flex-start">
            <button class="btn btn-primary" type="button" data-act="training-close">${tx('返回导览', 'Back to brief')}</button>
            <button class="btn btn-secondary" type="button" data-act="training-toast">${tx('模拟播放', 'Mock play')}</button>
          </div>
          <p class="hero-note">${tx(
            '这是静态模拟：正式版会进入听力训练页，并带上 brief_session_id，便于回看导览对学习行为的影响。',
            'Static mock: production enters the listening page with brief_session_id so brief-to-training effects can be measured.'
          )}</p>
        </div>
      </div>
    </div>`;
  }

  function sentencePanelHTML() {
    const s = SENTENCE_BY_ID.get(state.panelId);
    if (!s) return '';
    const chapter = CHAPTER_BY_ID.get(CHAPTER_OF_SENTENCE.get(s.id));
    const paragraph = PARAGRAPH_BY_ID.get(PARAGRAPH_OF_SENTENCE.get(s.id));
    const selected = state.selected.has(s.id);
    const tag = state.lang === 'en' ? TAG_EN[s.tag] : TAG_ZH[s.tag];
    const spokenDiffers = s.spoken && s.spoken.replace(/[’']/g, "'") !== s.text.replace(/[’']/g, "'");
    return `<div class="panel-backdrop" data-act="panel-close"></div>
      <aside class="sentence-panel" role="dialog" aria-modal="true" aria-labelledby="panelTitle">
        <div class="panel-head">
          <div>
            <p class="card-kicker">${tx('句子', 'SENTENCE')} #${pad(s.idx)} · ${chapter ? chapter.num : ''} ${paragraph ? paragraph.num : ''}</p>
            <h2 id="panelTitle">${chapter ? esc(tx(chapter.titleZh, chapter.titleEn)) : ''}</h2>
            <p>${paragraph ? esc(tx(paragraph.titleZh, paragraph.titleEn)) : ''} · ${fmtPrecise(s.start)}–${fmtPrecise(s.end)}</p>
          </div>
          <button class="panel-close" type="button" data-act="panel-close" aria-label="${tx('关闭', 'Close')}">×</button>
        </div>
        <div class="panel-body">
          <div class="panel-block">
            <p class="panel-label">${tx('原文 · ORIGINAL', 'ORIGINAL')}</p>
            <p class="original-text">${highlight(s.text)}</p>
          </div>
          ${state.lang === 'zh' ? `<div class="panel-block">
            <p class="panel-label">${tx('中文释义 · L1', 'CHINESE · L1')}</p>
            <p class="translation-text">${esc(s.zh)}</p>
          </div>` : ''}
          ${spokenDiffers ? `<div class="panel-block">
            <p class="panel-label">${tx('口语连读提示 · SPOKEN', 'SPOKEN FORM')}</p>
            <p class="spoken-text">${esc(s.spoken)}</p>
          </div>` : ''}
          <div class="panel-block">
            <p class="panel-label">${tx('标签与位置', 'TAG & POSITION')}</p>
            <div class="time-card">
              <span class="time-chip">#${pad(s.idx)}</span>
              <span class="time-chip">${fmtPrecise(s.start)}–${fmtPrecise(s.end)}</span>
              <span class="time-chip">${esc(s.speaker)}</span>
              <span class="time-chip">${tag}</span>
            </div>
          </div>
          <div class="panel-actions">
            <button class="mini-btn primary" type="button" data-act="panel-check">${selected ? tx('取消勾选此句', 'Unselect this sentence') : tx('勾选此句', 'Select this sentence')}</button>
            <button class="mini-btn" type="button" data-act="panel-audio">${tx('从这句试听', 'Preview from here')}</button>
            <button class="mini-btn" type="button" data-act="panel-close">${tx('关闭', 'Close')}</button>
          </div>
        </div>
      </aside>`;
  }

  function renderOverlay() {
    const root = document.getElementById('overlayRoot');
    if (!root) return;
    if (state.training) {
      root.innerHTML = trainingHTML();
    } else if (state.modal) {
      root.innerHTML = modalHTML();
    } else if (state.panelId) {
      root.innerHTML = sentencePanelHTML();
    } else {
      root.innerHTML = '';
    }
    syncBodyLock();
  }

  function syncBodyLock() {
    const locked = Boolean(state.training || state.modal || state.panelId);
    document.body.style.overflow = locked ? 'hidden' : '';
  }

  function openSentence(id) {
    if (!SENTENCE_BY_ID.has(id)) return;
    state.panelId = id;
    state.modal = null;
    state.training = null;
    renderOverlay();
    const btn = document.querySelector('.sentence-panel .panel-close');
    if (btn) btn.focus();
  }

  function togglePanelSelection() {
    const s = SENTENCE_BY_ID.get(state.panelId);
    if (!s) return;
    if (state.selected.has(s.id)) {
      state.selected.delete(s.id);
      toast(tx('已取消勾选', 'Sentence unselected'));
    } else {
      state.selected.add(s.id);
      toast(tx('已勾选，可返回底部生成选中段', 'Selected; use the bottom bar to study this range'));
    }
    refreshSelectionUI();
    renderOverlay();
  }

  function previewSentence() {
    const s = SENTENCE_BY_ID.get(state.panelId);
    if (!s || !audio) return;
    if (s.start >= PREVIEW.start && s.start < PREVIEW.end) {
      audio.currentTime = Math.max(0, s.start - PREVIEW.start);
      audio.play().then(() => toast(tx('已定位到试听片段', 'Jumped to the preview clip'))).catch(() => {
        toast(tx('浏览器阻止了播放，请再点一次。', 'Playback blocked; please tap again.'));
      });
    } else {
      toast(tx('该句在 27 秒试听片段之外；正式版会定位完整音轨。', 'This sentence is outside the 27-second preview; production will seek the full track.'));
    }
  }

  function closeOverlays() {
    state.modal = null;
    state.panelId = null;
    state.training = null;
    renderOverlay();
  }

  function copyParams() {
    if (!state.modal) return;
    const text = JSON.stringify(state.modal.params, null, 2);
    const fallback = () => {
      try {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        const ok = document.execCommand('copy');
        document.body.removeChild(ta);
        toast(ok ? tx('交接参数已复制', 'Handoff parameters copied') : tx('复制失败，请手动选择上方 JSON。', 'Copy failed; select the JSON manually.'));
      } catch (err) {
        toast(tx('复制失败，请手动选择上方 JSON。', 'Copy failed; select the JSON manually.'));
      }
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(() => toast(tx('交接参数已复制', 'Handoff parameters copied'))).catch(fallback);
    } else {
      fallback();
    }
  }

  function enterTraining() {
    if (!state.modal) return;
    const m = state.modal;
    state.training = {
      mode: m.mode,
      list: m.list,
      range: m.range,
      chapters: m.chapters,
    };
    state.modal = null;
    state.panelId = null;
    renderOverlay();
    toast(tx('已模拟进入听力训练', 'Simulated entry into listening'));
  }

  function closeTraining() {
    state.training = null;
    renderOverlay();
    toast(tx('已返回素材导览（原型）', 'Back to Material Brief (prototype)'));
  }

  function setLang(lang) {
    if (lang === state.lang) return;
    state.lang = lang;
    const y = window.scrollY;
    renderAll();
    window.scrollTo(0, y);
  }

  function setView(view, opts = {}) {
    clearTimeout(state.loadingTimer);
    state.view = view;
    if (view === 'seen') {
      if (!state.selected.size) {
        ['s18', 's19', 's20', 's21', 's22', 's23', 's24', 's25'].forEach((id) => state.selected.add(id));
      }
    }
    if (view !== 'full') {
      state.panelId = null;
      state.modal = null;
      state.training = null;
      if (audio) audio.pause();
    }
    renderAll();
    if (opts.scroll !== false) window.scrollTo(0, 0);
  }

  function continueBrief() {
    state.view = 'full';
    state.activeChapter = 'c3';
    expandChapter('c3');
    renderAll();
    window.scrollTo(0, 0);
    setTimeout(() => {
      const el = document.getElementById('chapter-c3');
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      toast(tx('已回到上次停留的 03 章', 'Jumped back to chapter 03'));
    }, 120);
  }

  function replayBrief() {
    state.view = 'full';
    state.activeChapter = 'c1';
    state.expanded = new Set(['c1']);
    state.paraExpanded.clear();
    const c1 = CHAPTER_BY_ID.get('c1');
    if (c1) c1.paragraphs.forEach((p) => state.paraExpanded.add(p.id));
    renderAll();
    window.scrollTo(0, 0);
    toast(tx('已展开完整导览（首次进入视图）', 'Full brief restored (first-visit view)'));
  }

  function startMockGeneration() {
    setView('loading', { scroll: false });
    state.loadingTimer = setTimeout(() => {
      state.view = 'full';
      renderAll();
      toast(tx('导览草稿已生成（模拟）', 'Draft brief generated (mock)'));
    }, 2200);
  }

  function renderAll() {
    const app = document.getElementById('app');
    if (!app) return;
    if (state.view === 'full') {
      app.innerHTML = fullHTML();
      syncChecks();
      syncAudioCard();
      updateSelectionUI();
    } else if (state.view === 'seen') {
      app.innerHTML = seenHTML();
    } else if (state.view === 'loading') {
      app.innerHTML = loadingHTML();
    } else if (state.view === 'error') {
      app.innerHTML = stateCardHTML('error');
    } else if (state.view === 'empty') {
      app.innerHTML = stateCardHTML('empty');
    }
    const sw = document.getElementById('stateSwitch');
    if (sw) sw.value = state.view;
    document.querySelectorAll('[data-lang]').forEach((btn) => {
      const active = btn.dataset.lang === state.lang;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', String(active));
    });
    renderOverlay();
  }

  function handleAction(el) {
    const act = el.dataset.act;
    if (!act || el.disabled) return;
    switch (act) {
      case 'lang':
        setLang(el.dataset.lang || 'zh');
        break;
      case 'audio-toggle':
        toggleAudio();
        break;
      case 'chapter-toggle':
      case 'chapter-open':
        toggleChapter(el.dataset.id);
        break;
      case 'chapter-jump':
        jumpChapter(el.dataset.id);
        break;
      case 'paragraph-toggle':
        toggleParagraph(el.dataset.id);
        break;
      case 'sentence-open':
        openSentence(el.dataset.id);
        break;
      case 'filter':
        setFilter(el.dataset.id);
        break;
      case 'expand-all':
        setAllExpanded(true);
        break;
      case 'collapse-all':
        setAllExpanded(false);
        break;
      case 'clear-selection':
        clearSelection();
        break;
      case 'intent':
        toggleIntent(el.dataset.id);
        break;
      case 'save-note':
        saveNote();
        break;
      case 'clear-note':
        clearNoteInput();
        break;
      case 'ask':
        askGuide();
        break;
      case 'start-full':
        openHandoff('full');
        break;
      case 'start-selected':
        openHandoff('selected');
        break;
      case 'start-current':
        openHandoff(state.selected.size ? 'selected' : 'full');
        break;
      case 'modal-close':
      case 'panel-close':
        closeOverlays();
        break;
      case 'copy-params':
        copyParams();
        break;
      case 'enter-training':
        enterTraining();
        break;
      case 'training-close':
        closeTraining();
        break;
      case 'training-toast':
        toast(tx('正式版将在这里播放完整音轨并进入精听。', 'Production will play the full track and start intensive listening here.'));
        break;
      case 'panel-check':
        togglePanelSelection();
        break;
      case 'panel-audio':
        previewSentence();
        break;
      case 'continue-brief':
        continueBrief();
        break;
      case 'restart-brief':
        replayBrief();
        break;
      case 'retry':
        setView('loading', { scroll: false });
        state.loadingTimer = setTimeout(() => {
          state.view = 'full';
          renderAll();
          toast(tx('导览已恢复（模拟）', 'Brief restored (mock)'));
        }, 1200);
        break;
      case 'generate':
        startMockGeneration();
        break;
      case 'top-back':
        toast(tx('原型中不跳转；正式版会返回听力列表或直接进入听力。', 'Prototype does not navigate; production returns to the listening list.'));
        break;
      default:
        break;
    }
  }

  document.addEventListener('click', (event) => {
    const el = event.target.closest('[data-act]');
    if (!el) return;
    event.preventDefault();
    handleAction(el);
  });

  document.addEventListener('change', (event) => {
    const target = event.target;
    if (target.matches('[data-check-sentence]')) {
      const id = target.dataset.checkSentence;
      if (target.checked) state.selected.add(id);
      else state.selected.delete(id);
      refreshSelectionUI();
      return;
    }
    if (target.matches('[data-check-paragraph]')) {
      const p = PARAGRAPH_BY_ID.get(target.dataset.checkParagraph);
      if (!p) return;
      p.sentenceIds.forEach((id) => {
        if (target.checked) state.selected.add(id);
        else state.selected.delete(id);
      });
      renderTree();
      return;
    }
    if (target.matches('[data-check-chapter]')) {
      const c = CHAPTER_BY_ID.get(target.dataset.checkChapter);
      if (!c) return;
      c.paragraphs.flatMap((p) => p.sentenceIds).forEach((id) => {
        if (target.checked) state.selected.add(id);
        else state.selected.delete(id);
      });
      renderTree();
      return;
    }
    if (target.id === 'stateSwitch') {
      setView(target.value);
    }
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      if (state.training || state.modal || state.panelId) {
        closeOverlays();
        event.preventDefault();
      }
      return;
    }
    if ((event.key === 'Enter' || event.key === ' ') && event.target.matches('.sentence-body[role="button"]')) {
      event.preventDefault();
      openSentence(event.target.dataset.id);
    }
  });

  document.getElementById('simulateReturn')?.addEventListener('click', () => {
    setView('seen');
    toast(tx('已模拟「下次进入」：收窄为继续条', 'Simulated next visit: collapsed into a continue bar'));
  });

  document.getElementById('topBack')?.addEventListener('click', (event) => {
    event.preventDefault();
    toast(tx('原型中不跳转；正式版会返回听力列表。', 'Prototype does not navigate; production returns to the listening list.'));
  });

  if (audio) {
    audio.addEventListener('timeupdate', syncAudioCard);
    audio.addEventListener('loadedmetadata', syncAudioCard);
    audio.addEventListener('play', () => setPlayIcon(true));
    audio.addEventListener('pause', () => setPlayIcon(false));
    audio.addEventListener('ended', () => setPlayIcon(false));
  }

  renderAll();
})();
