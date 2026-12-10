/* equity. — front end for the Stock Research Intelligence API. No build step, no dependencies. */
(() => {
'use strict';

/* ============================== utilities ============================== */
const NS = 'http://www.w3.org/2000/svg';
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'html') el.innerHTML = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid.nodeType ? kid : document.createTextNode(kid));
  }
  return el;
}
function icon(name, cls) {
  const s = document.createElementNS(NS, 'svg');
  if (cls) s.setAttribute('class', cls);
  s.innerHTML = `<use href="#i-${name}"/>`;
  return s;
}
function sv(tag, attrs, ...kids) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) el.setAttribute(k, v);
  for (const k of kids.flat()) if (k) el.append(k.nodeType ? k : document.createTextNode(k));
  return el;
}
const store = {
  get(k, d) { try { const v = localStorage.getItem('eq.' + k); return v == null ? d : v; } catch { return d; } },
  set(k, v) { try { localStorage.setItem('eq.' + k, v); } catch { /* private mode */ } },
};
const fmt = (n, d = 1) => n == null || Number.isNaN(n) ? '—' : Number(n).toLocaleString('en-IN', { maximumFractionDigits: d, minimumFractionDigits: 0 });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const safeUrl = u => /^https?:\/\//i.test(u || '') ? u : '';

function toast(msg, ms = 3200) {
  $('.toast')?.remove();
  const t = h('div', { class: 'toast', role: 'alert' }, msg);
  document.body.append(t);
  setTimeout(() => t.remove(), ms);
}

async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) {
    let d = r.statusText;
    try { const j = await r.json(); if (typeof j.detail === 'string') d = j.detail; } catch { /* not json */ }
    throw new Error(d);
  }
  return r.json();
}

/** POST JSON and consume a Server-Sent-Events response: on(eventName, data). */
async function stream(url, body, on) {
  const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!r.ok) {
    let d = r.statusText;
    try { const j = await r.json(); d = typeof j.detail === 'string' ? j.detail : 'Invalid request'; } catch { /* ignore */ }
    throw new Error(d);
  }
  const rd = r.body.getReader(), dec = new TextDecoder();
  let buf = '';
  for (;;) {
    const { done, value } = await rd.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const raw = buf.slice(0, i); buf = buf.slice(i + 2);
      let ev = 'message', data = '';
      for (const l of raw.split('\n')) {
        if (l.startsWith('event: ')) ev = l.slice(7);
        else if (l.startsWith('data: ')) data += l.slice(6);
      }
      if (data) on(ev, JSON.parse(data));
    }
  }
}

/* ============================== markdown (escaped first → safe) ============================== */
function inline(s) {
  s = esc(s);
  s = s.replace(/`([^`]+)`/g, '<code>$1</code>')
       .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
       .replace(/(^|[^*\w])\*([^*\n]+)\*(?!\*)/g, '$1<em>$2</em>')
       .replace(/(^|[^\w])_([^_\n]+)_(?![\w])/g, '$1<em>$2</em>')
       .replace(/\[(\d{1,2})\]/g, '<button class="cite" data-n="$1" aria-label="Source $1">$1</button>');
  return s;
}
function md(src) {
  const lines = String(src || '').replace(/\r/g, '').split('\n');
  const out = [];
  let i = 0;
  const isRow = l => /^\s*\|.*\|\s*$/.test(l);
  const cells = l => l.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
  while (i < lines.length) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    if (isRow(l) && i + 1 < lines.length && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(lines[i + 1]) && lines[i + 1].includes('-')) {
      const head = cells(l); i += 2;
      const rows = [];
      while (i < lines.length && isRow(lines[i])) rows.push(cells(lines[i++]));
      out.push(`<div class="tbl"><table><thead><tr>${head.map(c => `<th>${inline(c)}</th>`).join('')}</tr></thead><tbody>${
        rows.map(r => `<tr>${r.map(c => `<td>${inline(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
      continue;
    }
    let m;
    if ((m = l.match(/^(#{1,4})\s+(.*)$/))) { out.push(`<h${m[1].length < 3 ? 3 : 4}>${inline(m[2])}</h${m[1].length < 3 ? 3 : 4}>`); i++; continue; }
    if (/^\s*([-*•]|\d+[.)])\s+/.test(l)) {
      const ordered = /^\s*\d+[.)]\s+/.test(l), items = [];
      while (i < lines.length && /^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*•]|\d+[.)])\s+/, ''));
      out.push(`<${ordered ? 'ol' : 'ul'}>${items.map(t => `<li>${inline(t)}</li>`).join('')}</${ordered ? 'ol' : 'ul'}>`);
      continue;
    }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(l)) { out.push('<hr>'); i++; continue; }
    const para = [];
    while (i < lines.length && lines[i].trim() && !isRow(lines[i]) && !/^(#{1,4}\s|\s*([-*•]|\d+[.)])\s+)/.test(lines[i])) para.push(lines[i++]);
    out.push(`<p>${inline(para.join(' '))}</p>`);
  }
  return out.join('');
}

/* ============================== app state + status ============================== */
const S = { status: null, provider: store.get('provider', null) };
const views = {};

async function loadStatus() {
  try {
    S.status = await getJSON('/api/status');
  } catch {
    $('#status').innerHTML = '<i class="dot off"></i><span>Server offline</span>';
    return;
  }
  const st = S.status, sel = $('#provider');
  sel.replaceChildren(...st.providers.map(p => h('option', { value: p.id }, p.id + (p.configured ? '' : ' · no key'))));
  S.provider = st.providers.some(p => p.id === S.provider) ? S.provider : st.default_provider;
  sel.value = S.provider;
  sel.onchange = () => {
    S.provider = sel.value; store.set('provider', S.provider);
    if (!st.providers.find(p => p.id === S.provider)?.configured) toast(`No API key found for ${S.provider} — add it to .env and restart the server.`, 5000);
  };
  const el = $('#status');
  if (st.index_ready && st.stats) el.innerHTML = `<i class="dot"></i><span>${fmt(st.stats.chunks, 0)} passages · ${st.stats.documents} docs</span>`;
  else if (st.index_ready) el.innerHTML = '<i class="dot"></i><span>Index ready</span>';
  else el.innerHTML = '<i class="dot warn"></i><span>No index yet</span>';
}

/* ============================== source drawer ============================== */
let lastFocus = null;
function closeOverlay() {
  $('#overlay').replaceChildren();
  document.removeEventListener('keydown', escClose);
  lastFocus?.focus?.();
}
function escClose(e) { if (e.key === 'Escape') closeOverlay(); }

function openSource(s) {
  lastFocus = document.activeElement;
  const url = safeUrl(s.url);
  const drawer = h('aside', { class: 'drawer', role: 'dialog', 'aria-modal': 'true', 'aria-label': `Source ${s.n}` },
    h('div', { class: 'drawer-h' },
      h('div', { class: 'avatar', style: 'border-radius:12px;font-size:15px' }, String(s.n)),
      h('h3', {}, s.company),
      h('button', { class: 'icon-btn', 'aria-label': 'Close', onclick: closeOverlay }, icon('x'))),
    h('div', { class: 'drawer-b' },
      h('div', { class: 'chips' }, h('span', { class: 'tag' }, s.document), h('span', { class: 'tag gray' }, `Page ${s.page}`),
        ...(s.topics ? s.topics.split(',').map(t => h('span', { class: 'tag green' }, t)) : [])),
      h('blockquote', {}, s.text || s.snippet),
      h('dl', { class: 'kv' },
        h('dt', {}, 'Ticker'), h('dd', {}, s.ticker), h('dt', {}, 'Sector'), h('dd', {}, s.sector),
        h('dt', {}, 'File'), h('dd', {}, s.file), s.score != null && h('dt', {}, 'Similarity'), s.score != null && h('dd', {}, Number(s.score).toFixed(3)))),
    h('div', { class: 'drawer-foot' },
      url && h('a', { class: 'btn blue', href: url, target: '_blank', rel: 'noopener noreferrer' }, 'Open PDF', icon('ext')),
      h('button', { class: 'btn ghost', onclick: () => { navigator.clipboard?.writeText(s.text || s.snippet); toast('Passage copied'); } }, icon('copy'), 'Copy passage')));
  $('#overlay').replaceChildren(h('div', { class: 'scrim', onclick: closeOverlay }), drawer);
  document.addEventListener('keydown', escClose);
  drawer.querySelector('button').focus();
}

/* ============================== router ============================== */
function route() {
  const name = (location.hash.match(/^#\/(\w+)/) || [])[1];
  const view = views[name] ? name : 'ask';
  $$('.view').forEach(v => v.classList.toggle('on', v.id === 'v-' + view));
  $$('[data-view]').forEach(a => a.dataset.view === view ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  document.title = `${view[0].toUpperCase() + view.slice(1)} · equity.`;
  if (!views[view].ready) { views[view].ready = true; views[view].init(); }
  views[view].enter?.();
  window.scrollTo({ top: 0 });
}

/* ============================== AI message (live trace → cited answer) ============================== */
function nearBottom() { return document.documentElement.scrollHeight - window.scrollY - window.innerHeight < 260; }
function follow() { if (nearBottom()) window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'smooth' }); }
const TOOL_ICON = { search_filings: 'search', compare_evidence: 'scale', list_corpus: 'db', get_snapshot: 'chart', get_price_performance: 'chart', get_annual_financials: 'chart', fetch: 'ext' };

function argChips(args) {
  return Object.entries(args || {}).filter(([, v]) => v != null && !(Array.isArray(v) && !v.length)).map(([k, v]) => {
    let t = Array.isArray(v) ? v.join(', ') : typeof v === 'object' ? JSON.stringify(v) : String(v);
    return h('span', { title: `${k}: ${t}` }, h('b', {}, k + ' '), t);
  });
}

function AiMsg(kind) {
  const t0 = performance.now();
  let nSteps = 0, nTools = 0, cur = null, done = false;
  const sumText = h('span', {}, kind === 'agent' ? 'Connecting to MCP servers…' : 'Planning…');
  const sumIcon = h('i', { class: 'dot', style: 'background:var(--blue)' });
  const sum = h('button', { class: 'trace-sum', 'aria-expanded': 'false', onclick: () => {
    trace.dataset.open = trace.dataset.open === 'true' ? 'false' : 'true';
    sum.setAttribute('aria-expanded', trace.dataset.open);
  } }, sumIcon, sumText, icon('down', 'chev'));
  const steps = h('div', { class: 'steps' });
  const trace = h('div', { class: 'trace live', 'data-open': 'false' }, sum, steps);
  const head = h('div', { class: 'ai-head' });
  const body = h('div', { class: 'ai-body' }, head, trace);
  const el = h('article', { class: 'msg-ai' }, h('div', { class: 'avatar', 'aria-hidden': 'true' }, 'e'), body);
  let payload = null;

  const doneBadge = () => { const b = $('.b', cur); if (b) b.replaceChildren(icon('check')); cur.classList.remove('cur'); };
  const api = {
    el,
    get done() { return done; },
    addStep(text) {
      if (cur) doneBadge();
      nSteps++;
      const i = text.indexOf(':');
      cur = h('div', { class: 'step cur' }, h('span', { class: 'b' }, icon('check')),
        h('span', { class: 't' }, i > 0 ? [h('span', { class: 'n' }, text.slice(0, i)), text.slice(i + 1).trim()] : text));
      steps.append(cur);
      sumText.textContent = `${text.slice(0, i > 0 ? i : 12)}… · ${nSteps} step${nSteps > 1 ? 's' : ''}`;
      follow();
    },
    connected(d) {
      sumText.textContent = `Connected: ${d.servers.join(', ') || 'none'}`;
      head.append(...d.servers.map(n => h('span', { class: 'tag green' }, h('i', { class: 'dot', style: 'width:6px;height:6px;animation:none' }), n)));
      (d.warnings || []).forEach(w => steps.append(h('div', { class: 'err', style: 'margin:6px 0' }, w)));
    },
    toolCall(d) {
      nTools++;
      const card = h('div', { class: 'tool run', id: 'tc-' + d.id, 'data-open': 'false' },
        h('button', { class: 'tool-h', onclick: () => { if (!card.classList.contains('run')) card.dataset.open = card.dataset.open === 'true' ? 'false' : 'true'; } },
          h('span', { class: 'tool-ic' }, icon(TOOL_ICON[d.tool] || 'spark')),
          h('span', { style: 'min-width:0;flex:1' }, h('div', { class: 'tool-n' }, d.tool), h('div', { class: 'tool-args' }, argChips(d.args))),
          h('span', { class: 'tag gray tstat' }, 'running…')),
        h('div', { class: 'tool-body' }, h('pre', {}, '')));
      steps.append(card);
      sumText.textContent = `Calling ${d.tool}… · ${nTools} tool call${nTools > 1 ? 's' : ''}`;
      follow();
    },
    toolResult(d) {
      const card = document.getElementById('tc-' + d.id); if (!card) return;
      card.classList.remove('run');
      const st = $('.tstat', card); st.textContent = 'done'; st.className = 'tag green tstat';
      let txt = d.preview; try { txt = JSON.stringify(JSON.parse(d.preview), null, 2); } catch { /* keep raw */ }
      $('pre', card).textContent = txt;
      sumText.textContent = 'Reasoning over results…';
    },
    finish(d) {
      done = true; payload = d;
      if (cur) doneBadge();
      trace.classList.remove('live');
      sumIcon.replaceWith(icon('check', 'ok-ic'));
      const secs = ((performance.now() - t0) / 1000).toFixed(1);
      if (kind === 'agent') {
        sumText.textContent = `${nTools} tool call${nTools === 1 ? '' : 's'} · ${secs}s`;
        trace.dataset.open = nTools ? 'true' : 'false';
        if (!nTools) trace.hidden = true;
      } else {
        sumText.textContent = `${nSteps} graph step${nSteps === 1 ? '' : 's'} · ${secs}s`;
        trace.dataset.open = 'false';
        head.append(h('span', { class: 'tag' }, d.mode === 'compare' ? 'Comparison' : 'Q&A'));
      }
      const ans = h('div', { class: 'answer', html: md(d.text) });
      body.append(ans);
      const sources = d.sources || [];
      ans.addEventListener('click', e => {
        const c = e.target.closest('.cite'); if (!c) return;
        const s = sources.find(x => x.n === +c.dataset.n); if (s) openSource(s);
      });
      ans.addEventListener('mouseover', e => {
        const c = e.target.closest('.cite'); if (!c) return;
        $$('.src', body).forEach(x => x.classList.toggle('hl', x.dataset.n === c.dataset.n));
      });
      ans.addEventListener('mouseout', () => $$('.src.hl', body).forEach(x => x.classList.remove('hl')));
      const meta = h('div', { class: 'meta' });
      if (kind === 'ask') {
        meta.append(h('span', { class: 'tag' }, `${((d.total_ms || 0) / 1000).toFixed(2)}s`),
          h('span', { class: 'tag' }, `retrieval ${d.retrieval_ms} ms`), h('span', { class: 'tag' }, `${sources.length} passage${sources.length === 1 ? '' : 's'}`));
      }
      meta.append(h('button', { class: 'icon-btn', 'aria-label': 'Copy answer', title: 'Copy answer', onclick: () => { navigator.clipboard?.writeText(d.text); toast('Answer copied'); } }, icon('copy')));
      body.append(meta);
      if (sources.length) {
        body.append(h('div', { class: 'sources', role: 'list', 'aria-label': 'Sources' }, sources.map(s =>
          h('button', { class: 'src', role: 'listitem', 'data-n': String(s.n), onclick: () => openSource(s) },
            h('div', { class: 'top' }, h('span', { class: 'num' }, s.n), h('b', {}, s.company)),
            h('small', {}, `${s.document} · p.${s.page}`), h('p', {}, s.snippet)))));
      }
      follow();
    },
    fail(msg) {
      done = true;
      if (cur) cur.classList.remove('cur');
      trace.classList.remove('live');
      if (!nSteps && !nTools) trace.hidden = true;
      const keyIssue = /api[_ ]?key|auth|401|credential/i.test(msg);
      body.append(h('div', { class: 'err', role: 'alert' }, msg,
        keyIssue && h('small', {}, 'Looks like the model API key is missing or invalid — add it to .env, restart the server, or switch provider in the top bar.')));
      follow();
    },
  };
  return api;
}

/* ============================== generic chat (Ask + Agent) ============================== */
const EXAMPLES = {
  ask: [
    { tag: 'Banking', q: "What drove ICICI Bank's net interest margin in FY26?" },
    { tag: 'Pharma · risk', q: 'What are the key USFDA-related risks Sun Pharma discloses?' },
    { tag: 'Automobile', q: 'How did Maruti Suzuki describe the demand outlook in the latest earnings call?' },
  ],
  agent: [
    { tag: 'Filings + market', q: 'Is HDFC Bank cheaper than ICICI Bank on P/B, and what do the filings say about their NIM outlook?' },
    { tag: 'Market data', q: 'Which IT Services company returned more over the last year, TCS or Infosys?' },
    { tag: 'Cross-check', q: 'What does the latest TCS annual report say about margins, and how does its current ROE compare?' },
  ],
};

function createChat(root, cfg) {
  const kind = cfg.kind;
  let busy = false, started = false;
  const F = { tickers: new Set(), topic: null, docs: new Set(), k: 6 };

  const hero = h('div', { class: 'hero' },
    h('div', { class: 'eyebrow' }, cfg.eyebrow), h('h1', {}, cfg.title), h('p', { class: 'sub' }, cfg.sub), h('div', { class: 'hero-stats' }));
  const notice = h('div');
  const suggest = h('div', { class: 'suggest' }, EXAMPLES[kind].map(e =>
    h('button', { class: 'sg', onclick: () => send(e.q) }, h('span', { class: 'tag' }, e.tag), h('b', {}, e.q), h('span', { class: 'go' }, 'Ask this', icon('arrow')))));
  const convo = h('div', { class: 'convo', 'aria-live': 'polite' });
  const top = h('div', { class: 'convo-top', hidden: true }, h('h2', {}, kind === 'agent' ? 'Agent session' : 'Conversation'),
    h('button', { class: 'btn ghost', onclick: reset }, icon('plus'), 'New chat'));

  const ta = h('textarea', { rows: 1, placeholder: cfg.placeholder, 'aria-label': 'Your question', maxlength: 2000 });
  const sendBtn = h('button', { class: 'send', 'aria-label': 'Send question', disabled: true, onclick: () => send() }, icon('up'));
  const active = h('div', { class: 'chips', style: 'padding:2px 6px 0' });
  const filterPanel = h('div', { class: 'filters', id: kind + '-filters' });
  const filterBtn = cfg.filters && h('button', { class: 'chip', 'aria-pressed': 'false', 'aria-controls': kind + '-filters', onclick: () => {
    const open = filterPanel.classList.toggle('open'); filterBtn.setAttribute('aria-pressed', open);
  } }, icon('filter', 'x'), 'Filters');
  const composer = h('div', { class: 'composer' }, ta, active,
    h('div', { class: 'composer-bar' }, filterBtn, h('span', { class: 'muted', style: 'font-size:12.5px' }, cfg.hint), h('div', { class: 'grow' }), sendBtn), filterPanel);
  const wrap = h('div', { class: 'composer-wrap' }, composer);

  root.append(hero, notice, wrap, suggest, top, convo);

  const grow = () => { ta.style.height = 'auto'; ta.style.height = Math.min(ta.scrollHeight, 180) + 'px'; sendBtn.disabled = busy || !ta.value.trim(); };
  ta.addEventListener('input', grow);
  ta.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });

  function renderFilters() {
    const st = S.status; if (!st || !cfg.filters) return;
    const chip = (label, on, fn) => { const c = h('button', { class: 'chip', 'aria-pressed': String(on), onclick: () => { fn(); renderFilters(); } }, label); return c; };
    const comp = h('div', {}, h('span', { class: 'field-label' }, 'Companies (blank = all)'),
      st.sectors.map(sec => [h('div', { class: 'sector-label' }, sec), h('div', { class: 'chips' },
        st.companies.filter(c => c.sector === sec).map(c => chip(c.name.replace(/ (India|Limited|Industries|Laboratories|Consultancy Services)$/, ''), F.tickers.has(c.ticker),
          () => F.tickers.has(c.ticker) ? F.tickers.delete(c.ticker) : F.tickers.add(c.ticker))))]));
    const topics = [['All topics', null], ['Growth', 'growth'], ['Margins', 'margin'], ['Risks', 'risk']];
    const right = h('div', { style: 'display:flex;flex-direction:column;gap:18px' },
      h('div', {}, h('span', { class: 'field-label' }, 'Focus'), h('div', { class: 'seg', style: 'flex-wrap:wrap' }, topics.map(([l, v]) =>
        h('button', { 'aria-pressed': String(F.topic === v), onclick: () => { F.topic = v; renderFilters(); } }, l)))),
      h('div', {}, h('span', { class: 'field-label' }, 'Document types (blank = all)'), h('div', { class: 'chips' },
        Object.entries(st.doc_types).map(([k, l]) => chip(l, F.docs.has(k), () => F.docs.has(k) ? F.docs.delete(k) : F.docs.add(k))))),
      h('div', {}, h('span', { class: 'field-label' }, 'Passages to retrieve'), h('div', { class: 'stepper' },
        h('button', { 'aria-label': 'Fewer', onclick: () => { F.k = Math.max(3, F.k - 1); renderFilters(); } }, '−'), h('output', {}, F.k),
        h('button', { 'aria-label': 'More', onclick: () => { F.k = Math.min(12, F.k + 1); renderFilters(); } }, '+'))));
    filterPanel.replaceChildren(comp, right);
    const n = F.tickers.size + (F.topic ? 1 : 0) + F.docs.size;
    filterBtn.replaceChildren(icon('filter', 'x'), 'Filters', n ? h('span', { class: 'pickcount' }, n) : '');
    const pill = (t, fn) => h('button', { class: 'chip', 'aria-pressed': 'true', 'aria-label': `Remove ${t}`, onclick: () => { fn(); renderFilters(); } }, t, icon('x', 'x'));
    active.replaceChildren(...[...F.tickers].map(t => pill(t, () => F.tickers.delete(t))),
      ...(F.topic ? [pill(topics.find(x => x[1] === F.topic)[0], () => { F.topic = null; })] : []),
      ...[...F.docs].map(d => pill(st.doc_types[d], () => F.docs.delete(d))));
  }

  function setupFromStatus() {
    const st = S.status;
    const stats = $('.hero-stats', hero); stats.replaceChildren();
    if (st?.stats) stats.append(...[`${st.stats.documents} documents`, `${Object.keys(st.stats.companies).length} companies`, `${Object.keys(st.stats.sectors).length} sectors`, 'every claim cited'].map(t => h('span', {}, t)));
    if (kind === 'agent' && st) stats.append(...st.mcp_servers.map(m => h('span', {}, `MCP · ${m.name}`)));
    notice.replaceChildren();
    if (st && !st.index_ready) {
      notice.append(h('div', { class: 'banner', style: 'margin:16px 12px 0' }, icon('db', 'x'), h('div', {}, 'No index yet. Download the reports, then run ', h('code', {}, 'python ingest.py'), ' and restart the server.')));
      ta.disabled = true; ta.placeholder = 'Build the index first…';
    } else if (st) { ta.disabled = false; ta.placeholder = cfg.placeholder; }
    renderFilters();
  }

  function enterConvo() {
    started = true;
    hero.hidden = suggest.hidden = notice.hidden = true; top.hidden = false;
    wrap.className = 'dock';
  }
  function reset() {
    if (busy) return;
    convo.replaceChildren(); started = false; top.hidden = true;
    hero.hidden = suggest.hidden = notice.hidden = false; wrap.className = 'composer-wrap';
    cfg.onReset?.(); window.scrollTo({ top: 0 });
  }

  async function send(text) {
    const q = (text ?? ta.value).trim();
    if (!q || busy || ta.disabled) return;
    busy = true; sendBtn.classList.add('busy'); sendBtn.disabled = true;
    if (!started) enterConvo();
    convo.append(h('div', { class: 'msg-user' }, q));
    ta.value = ''; grow();
    const ai = AiMsg(kind);
    convo.append(ai.el); follow();
    try {
      await cfg.run(q, ai, F);
      if (!ai.done) ai.fail('The connection closed before an answer arrived. Check the server log.');
    } catch (e) { ai.fail(e.message || String(e)); }
    finally { busy = false; sendBtn.classList.remove('busy'); grow(); ta.focus({ preventScroll: true }); }
  }

  return { setupFromStatus, focus: () => ta.focus({ preventScroll: true }) };
}

/* ---------- Ask ---------- */
views.ask = {
  init() {
    this.chat = createChat($('#v-ask'), {
      kind: 'ask', filters: true, eyebrow: 'Research Q&A', title: 'Ask the filings.',
      sub: 'Annual reports, earnings calls and investor decks for 10 NSE companies. Every claim is cited to the page.',
      placeholder: 'Ask about growth, margins, risks…', hint: 'Enter to send · Shift+Enter for a new line',
      run: (question, ai, F) => stream('/api/ask', { question, tickers: [...F.tickers], topic: F.topic, doc_types: [...F.docs], k: F.k, provider: S.provider },
        (ev, d) => { if (ev === 'step') ai.addStep(d.text); else if (ev === 'answer') ai.finish(d); else if (ev === 'error') ai.fail(d.message); }),
    });
    this.chat.setupFromStatus();
  },
  enter() { this.chat.setupFromStatus(); },
};

/* ---------- Agent ---------- */
let agentThread = crypto.randomUUID?.() || String(Date.now());
views.agent = {
  init() {
    this.chat = createChat($('#v-agent'), {
      kind: 'agent', filters: false, eyebrow: 'Agent · MCP tools', title: 'Let the agent do the digging.',
      sub: 'A LangGraph agent chooses between filing search and live market data (via MCP servers), calls them, and combines the evidence.',
      placeholder: 'Ask something that needs filings and market data…', hint: 'It remembers this conversation',
      onReset: () => { agentThread = crypto.randomUUID?.() || String(Date.now()); },
      run: (question, ai) => stream('/api/agent', { question, thread_id: agentThread, provider: S.provider }, (ev, d) => {
        if (ev === 'connected') ai.connected(d); else if (ev === 'tool_call') ai.toolCall(d); else if (ev === 'tool_result') ai.toolResult(d);
        else if (ev === 'answer') { (d.warnings || []).forEach(w => toast(w, 5000)); ai.finish({ text: d.text, sources: [], mode: 'agent' }); }
        else if (ev === 'error') ai.fail(d.message);
      }),
    });
    this.chat.setupFromStatus();
  },
  enter() { this.chat.setupFromStatus(); },
};

/* ---------- Compare ---------- */
views.compare = {
  init() {
    const root = $('#v-compare'), st = S.status;
    const picked = new Set(['TCS', 'INFY']);
    let topic = null, kpc = 4;
    const q = h('textarea', { 'aria-label': 'Comparison question' }, 'Compare revenue growth, operating margin trends and the main risks flagged.');
    const run = h('button', { class: 'btn blue', onclick: go }, icon('scale'), 'Run comparison');
    const count = h('span', { class: 'pickcount' });
    const cfgEl = h('div', { class: 'card cfg' });
    const result = h('div', { class: 'result', 'aria-live': 'polite' });
    root.append(h('div', { class: 'eyebrow' }, 'Cross-company analysis'), h('h1', { style: 'margin:8px 0 10px' }, 'Compare, with receipts.'),
      h('p', { class: 'sub', style: 'margin-bottom:22px' }, 'Balanced retrieval pulls passages per company, so one big annual report can’t crowd out the rest.'), cfgEl, result);

    function draw() {
      if (!st) { cfgEl.replaceChildren(h('div', { class: 'empty' }, h('b', {}, 'Server offline'), 'Start it with python server.py')); return; }
      const chip = c => h('button', { class: 'chip', 'aria-pressed': String(picked.has(c.ticker)), onclick: () => {
        if (picked.has(c.ticker)) picked.delete(c.ticker);
        else if (picked.size >= 5) return toast('Pick at most 5 companies');
        else picked.add(c.ticker);
        draw();
      } }, c.name.replace(/ (India|Limited|Industries|Laboratories|Consultancy Services)$/, ''));
      count.textContent = `${picked.size} selected`;
      run.disabled = picked.size < 2 || !st.index_ready;
      const topics = [['All', null], ['Growth', 'growth'], ['Margins', 'margin'], ['Risks', 'risk']];
      cfgEl.replaceChildren(
        h('div', { class: 'col' },
          h('div', {}, h('span', { class: 'field-label' }, 'Quick pick a sector'), h('div', { class: 'chips' }, st.sectors.map(sec =>
            h('button', { class: 'chip', onclick: () => { picked.clear(); st.companies.filter(c => c.sector === sec).forEach(c => picked.add(c.ticker)); draw(); } }, sec)))),
          h('div', {}, h('span', { class: 'field-label' }, 'Companies (2–5)', count), st.sectors.map(sec => [h('div', { class: 'sector-label' }, sec),
            h('div', { class: 'chips' }, st.companies.filter(c => c.sector === sec).map(chip))]))),
        h('div', { class: 'col' },
          h('div', {}, h('span', { class: 'field-label' }, 'Question'), q),
          h('div', {}, h('span', { class: 'field-label' }, 'Focus'), h('div', { class: 'seg', style: 'flex-wrap:wrap' }, topics.map(([l, v]) =>
            h('button', { 'aria-pressed': String(topic === v), onclick: () => { topic = v; draw(); } }, l)))),
          h('div', {}, h('span', { class: 'field-label' }, 'Passages per company'), h('div', { class: 'stepper' },
            h('button', { 'aria-label': 'Fewer', onclick: () => { kpc = Math.max(2, kpc - 1); draw(); } }, '−'), h('output', {}, kpc),
            h('button', { 'aria-label': 'More', onclick: () => { kpc = Math.min(8, kpc + 1); draw(); } }, '+'))),
          run));
    }
    async function go() {
      const question = q.value.trim(); if (!question) return toast('Write a question first');
      run.disabled = true;
      const ai = AiMsg('ask');
      result.replaceChildren(h('div', { class: 'msg-user', style: 'margin:0 0 18px auto;width:fit-content' }, [...picked].join(' · ') + ' — ' + question), ai.el);
      ai.el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      try {
        await stream('/api/compare', { question, tickers: [...picked], topic, k_per_company: kpc, provider: S.provider },
          (ev, d) => { if (ev === 'step') ai.addStep(d.text); else if (ev === 'answer') ai.finish(d); else if (ev === 'error') ai.fail(d.message); });
        if (!ai.done) ai.fail('The connection closed before an answer arrived.');
      } catch (e) { ai.fail(e.message); } finally { run.disabled = picked.size < 2; }
    }
    this.draw = draw; draw();
  },
  enter() { this.draw?.(); },
};

/* ============================== charts (hand-rolled SVG) ============================== */
const PALETTE = ['#1F5EFF', '#0FA3B1', '#7C5CFC', '#F59E0B', '#E5484D', '#2FBF71', '#D946A8', '#64748B', '#0EA5E9', '#A16207'];
let tipEl = null;
function tip(html, x, y) {
  if (!html) { tipEl?.remove(); tipEl = null; return; }
  if (!tipEl) { tipEl = h('div', { class: 'tip' }); document.body.append(tipEl); }
  tipEl.innerHTML = html; tipEl.style.left = x + 'px'; tipEl.style.top = y + 'px';
}
function niceMax(v) { if (v <= 0) return 1; const p = 10 ** Math.floor(Math.log10(v)); const m = v / p; return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p; }

function barChart(items, { unit = '' } = {}) {
  const W = 760, H = 300, m = { t: 20, r: 12, b: 36, l: 48 };
  const svg = sv('svg', { class: 'chart', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Bar chart' });
  const vals = items.map(i => i.value), lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
  const top = niceMax(hi), bot = lo < 0 ? -niceMax(-lo) : 0;
  const y = v => m.t + (H - m.t - m.b) * (1 - (v - bot) / (top - bot));
  for (let i = 0; i <= 4; i++) {
    const v = bot + (top - bot) * i / 4;
    svg.append(sv('line', { class: 'gl', x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) }), sv('text', { x: m.l - 8, y: y(v) + 4, 'text-anchor': 'end' }, fmt(v, 1)));
  }
  const bw = (W - m.l - m.r) / items.length;
  items.forEach((it, i) => {
    const x = m.l + bw * i + bw * .16, w = bw * .68, y0 = y(0), y1 = y(it.value);
    const r = sv('rect', { class: 'bar', x, y: Math.min(y0, y1), width: w, height: Math.max(2, Math.abs(y1 - y0)), rx: 6, fill: it.color, style: `animation-delay:${i * 40}ms` });
    r.addEventListener('pointermove', e => tip(`<b>${esc(it.label)}</b><br>${esc(it.sub || '')}<br>${fmt(it.value, 2)}${unit}`, e.clientX, e.clientY - 8));
    r.addEventListener('pointerleave', () => tip());
    svg.append(r, sv('text', { x: x + w / 2, y: (it.value >= 0 ? y1 - 6 : y1 + 14), 'text-anchor': 'middle', style: 'fill:var(--ink);font-weight:600' }, fmt(it.value, 1)),
      sv('text', { x: x + w / 2, y: H - 14, 'text-anchor': 'middle' }, it.label.length > 9 ? it.label.slice(0, 8) + '…' : it.label));
  });
  return svg;
}

function lineChart(dates, series, colors, hidden) {
  const W = 800, H = 320, m = { t: 16, r: 14, b: 30, l: 44 };
  const svg = sv('svg', { class: 'chart', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Relative price performance' });
  const names = Object.keys(series).filter(k => !hidden.has(k));
  const all = names.flatMap(k => series[k]).filter(v => v != null);
  if (!all.length) return h('div', { class: 'empty' }, h('b', {}, 'Nothing selected'), 'Toggle a company in the legend.');
  let lo = Math.min(...all), hi = Math.max(...all); const pad = (hi - lo) * .08 || 1; lo -= pad; hi += pad;
  const x = i => m.l + (W - m.l - m.r) * i / Math.max(1, dates.length - 1), y = v => m.t + (H - m.t - m.b) * (1 - (v - lo) / (hi - lo));
  for (let i = 0; i <= 4; i++) {
    const v = lo + (hi - lo) * i / 4;
    svg.append(sv('line', { class: 'gl', x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) }), sv('text', { x: m.l - 8, y: y(v) + 4, 'text-anchor': 'end' }, fmt(v, 0)));
  }
  if (lo < 100 && hi > 100) svg.append(sv('line', { x1: m.l, x2: W - m.r, y1: y(100), y2: y(100), stroke: 'var(--line2)', 'stroke-dasharray': '4 4' }));
  [0, .25, .5, .75, 1].forEach(f => { const i = Math.round((dates.length - 1) * f); svg.append(sv('text', { x: x(i), y: H - 8, 'text-anchor': f === 0 ? 'start' : f === 1 ? 'end' : 'middle' }, dates[i]?.slice(0, 7))); });
  names.forEach(k => {
    let d = '', pen = false;
    series[k].forEach((v, i) => { if (v == null) { pen = false; return; } d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`; pen = true; });
    const p = sv('path', { class: 'ln', d, stroke: colors[k], style: '--len:3000' }); svg.append(p);
  });
  const guide = sv('line', { y1: m.t, y2: H - m.b, stroke: 'var(--line2)', style: 'display:none' });
  const hit = sv('rect', { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, fill: 'transparent' });
  hit.addEventListener('pointermove', e => {
    const r = svg.getBoundingClientRect(), px = (e.clientX - r.left) / r.width * W;
    const i = Math.max(0, Math.min(dates.length - 1, Math.round((px - m.l) / (W - m.l - m.r) * (dates.length - 1))));
    guide.setAttribute('x1', x(i)); guide.setAttribute('x2', x(i)); guide.style.display = '';
    tip(`<b>${dates[i]}</b><br>` + names.map(k => `<span style="color:${colors[k]}">●</span> ${esc(k)}: ${fmt(series[k][i], 1)}`).join('<br>'), e.clientX, e.clientY - 10);
  });
  hit.addEventListener('pointerleave', () => { guide.style.display = 'none'; tip(); });
  svg.append(guide, hit);
  return svg;
}

function groupedBars(rows) {
  const W = 760, H = 300, m = { t: 22, r: 12, b: 36, l: 56 };
  const svg = sv('svg', { class: 'chart', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Revenue and net income by year' });
  const top = niceMax(Math.max(...rows.flatMap(r => [r['Revenue (₹ Cr)'], r['Net Income (₹ Cr)']]).filter(v => v != null)));
  const y = v => m.t + (H - m.t - m.b) * (1 - v / top);
  for (let i = 0; i <= 4; i++) { const v = top * i / 4; svg.append(sv('line', { class: 'gl', x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) }), sv('text', { x: m.l - 8, y: y(v) + 4, 'text-anchor': 'end' }, fmt(v, 0))); }
  const gw = (W - m.l - m.r) / rows.length;
  rows.forEach((r, i) => {
    [['Revenue (₹ Cr)', PALETTE[0]], ['Net Income (₹ Cr)', '#9DB9FF']].forEach(([k, c], j) => {
      const v = r[k] ?? 0, x = m.l + gw * i + gw * (.14 + j * .36), w = gw * .33;
      const rect = sv('rect', { class: 'bar', x, y: y(v), width: w, height: Math.max(2, y(0) - y(v)), rx: 6, fill: c, style: `animation-delay:${i * 60 + j * 40}ms` });
      rect.addEventListener('pointermove', e => tip(`<b>${esc(r.year)}</b><br>${k}: ${fmt(v, 0)}<br>Net margin: ${fmt(r['Net Margin (%)'], 1)}%`, e.clientX, e.clientY - 8));
      rect.addEventListener('pointerleave', () => tip());
      svg.append(rect);
    });
    svg.append(sv('text', { x: m.l + gw * i + gw / 2, y: H - 14, 'text-anchor': 'middle' }, r.year));
  });
  return svg;
}

/* ============================== Markets ============================== */
const PCT = /ROE|Margin|Growth/, SKIP = new Set(['Ticker', 'Company', 'Sector']);
views.markets = {
  init() {
    const root = $('#v-markets'), st = S.status;
    this.st = { sectors: new Set(st?.sectors || []), period: '1y', metric: 'ROE', sort: null, hidden: new Set(), fin: 'TCS' };
    root.append(h('div', { class: 'eyebrow' }, 'Markets'), h('h1', { style: 'margin:8px 0 10px' }, 'Numbers, side by side.'),
      h('p', { class: 'sub' }, 'Valuation, profitability and growth from Yahoo Finance (can be delayed). Cross-check headline figures against the filings.'),
      h('div', { class: 'toolbar', id: 'mk-bar' }), h('div', { id: 'mk-body' }));
    this.load();
  },
  enter() {},
  tickers() { return S.status ? S.status.companies.filter(c => this.st.sectors.has(c.sector)).map(c => c.ticker) : []; },
  async load() {
    const st = S.status, s = this.st, body = $('#mk-body'), bar = $('#mk-bar');
    if (!st) { body.replaceChildren(h('div', { class: 'empty' }, h('b', {}, 'Server offline'), 'Start it with python server.py')); return; }
    bar.replaceChildren(h('div', { class: 'chips' }, st.sectors.map(sec => h('button', { class: 'chip', 'aria-pressed': String(s.sectors.has(sec)), onclick: () => {
      s.sectors.has(sec) ? s.sectors.delete(sec) : s.sectors.add(sec); this.load();
    } }, sec))));
    const ts = this.tickers();
    if (!ts.length) { body.replaceChildren(h('div', { class: 'empty' }, h('b', {}, 'No sector selected'), 'Pick at least one sector above.')); return; }
    body.replaceChildren(h('div', { class: 'kpis' }, [0, 1, 2].map(() => h('div', { class: 'kpi' }, h('div', { class: 'skeleton', style: 'height:48px' })))),
      h('div', { class: 'card', style: 'height:300px' }, h('div', { class: 'skeleton', style: 'height:100%' })));
    let snap;
    try { snap = await getJSON('/api/metrics/snapshot?tickers=' + ts.join(',')); }
    catch (e) { body.replaceChildren(h('div', { class: 'err' }, 'Could not load market data: ' + e.message)); return; }
    if (!snap.some(r => Object.entries(r).some(([k, v]) => !SKIP.has(k) && v != null))) {
      body.replaceChildren(h('div', { class: 'empty' }, h('b', {}, 'Yahoo Finance returned no data'), 'It may be rate-limiting or unreachable from this network. Try again in a minute.')); return;
    }
    this.render(snap, ts);
  },
  render(snap, ts) {
    const s = this.st, body = $('#mk-body'), cols = Object.keys(snap[0]).filter(k => !SKIP.has(k));
    if (!cols.includes(s.metric)) s.metric = cols.find(c => c === 'ROE') || cols[0];
    const med = k => { const v = snap.map(r => r[k]).filter(x => x != null).sort((a, b) => a - b); return v.length ? v[Math.floor(v.length / 2)] : null; };
    const big = [...snap].filter(r => r['Market Cap (₹ Cr)'] != null).sort((a, b) => b['Market Cap (₹ Cr)'] - a['Market Cap (₹ Cr)'])[0];
    const kpi = (v, l, d) => h('div', { class: 'kpi', style: `animation-delay:${d}ms` }, h('div', { class: 'v' }, v), h('div', { class: 'l' }, l));
    const secColor = sec => PALETTE[S.status.sectors.indexOf(sec) % PALETTE.length];

    /* table */
    let rows = [...snap];
    if (s.sort) rows.sort((a, b) => ((a[s.sort.k] ?? -Infinity) - (b[s.sort.k] ?? -Infinity)) * s.sort.d);
    const table = h('table', { class: 'dt' }, h('thead', {}, h('tr', {}, h('th', { style: 'cursor:default' }, 'Company'), cols.map(c =>
      h('th', { 'aria-sort': s.sort?.k === c ? (s.sort.d > 0 ? 'ascending' : 'descending') : null, onclick: () => { s.sort = { k: c, d: s.sort?.k === c ? -s.sort.d : -1 }; this.render(snap, ts); } },
        c + (s.sort?.k === c ? (s.sort.d > 0 ? ' ↑' : ' ↓') : ''))))),
      h('tbody', {}, rows.map(r => h('tr', {}, h('td', { class: 'co' }, h('b', {}, r.Ticker), h('small', {}, r.Company)), cols.map(c => {
        const v = r[c], growth = /Growth/.test(c);
        return h('td', { class: growth && v != null ? (v >= 0 ? 'pos' : 'neg') : '' }, v == null ? '—' : fmt(v, 2) + (PCT.test(c) ? '%' : ''));
      })))));

    /* metric bars */
    const barBox = h('div'), drawBars = () => {
      const items = snap.filter(r => r[s.metric] != null).sort((a, b) => b[s.metric] - a[s.metric])
        .map(r => ({ label: r.Ticker, value: r[s.metric], color: secColor(r.Sector), sub: r.Company }));
      barBox.replaceChildren(items.length ? barChart(items, { unit: PCT.test(s.metric) ? '%' : '' }) : h('div', { class: 'empty' }, 'No data for this metric.'),
        h('div', { class: 'legend' }, S.status.sectors.filter(x => s.sectors.has(x)).map(x => h('button', { 'aria-pressed': 'true', style: 'cursor:default' }, h('i', { style: `background:${secColor(x)}` }), x))));
    };
    const metricSel = h('div', { class: 'pill-select' }, h('select', { 'aria-label': 'Metric', onchange: e => { s.metric = e.target.value; drawBars(); } },
      cols.map(c => h('option', { value: c, selected: c === s.metric }, c))), icon('down'));

    /* prices */
    const pxBox = h('div', { class: 'skeleton', style: 'height:300px' });
    const periods = ['6mo', '1y', '2y', '5y'];
    const seg = h('div', { class: 'seg' }, periods.map(p => h('button', { 'aria-pressed': String(s.period === p), onclick: () => { s.period = p; this.render(snap, ts); } }, p)));
    getJSON(`/api/metrics/prices?tickers=${ts.join(',')}&period=${s.period}`).then(d => {
      const names = Object.keys(d.series);
      if (!names.length) { pxBox.replaceWith(h('div', { class: 'empty' }, h('b', {}, 'No price history'), 'Yahoo Finance returned nothing for this period.')); return; }
      const colors = Object.fromEntries(names.map((k, i) => [k, PALETTE[i % PALETTE.length]]));
      const holder = h('div'), draw = () => holder.replaceChildren(lineChart(d.dates, d.series, colors, s.hidden),
        h('div', { class: 'legend' }, names.map(k => h('button', { 'aria-pressed': String(!s.hidden.has(k)), onclick: () => { s.hidden.has(k) ? s.hidden.delete(k) : s.hidden.add(k); draw(); } }, h('i', { style: `background:${colors[k]}` }), k))));
      draw(); pxBox.replaceWith(holder);
    }).catch(e => pxBox.replaceWith(h('div', { class: 'err' }, e.message)));

    /* financials */
    if (!ts.includes(s.fin)) s.fin = ts[0];
    const finBox = h('div', { class: 'skeleton', style: 'height:300px' });
    const finSel = h('div', { class: 'pill-select' }, h('select', { 'aria-label': 'Company', onchange: e => { s.fin = e.target.value; loadFin(); } },
      ts.map(t => h('option', { value: t, selected: t === s.fin }, t))), icon('down'));
    const finHolder = h('div', {}, finBox);
    const loadFin = () => {
      finHolder.replaceChildren(h('div', { class: 'skeleton', style: 'height:300px' }));
      getJSON('/api/metrics/financials?ticker=' + s.fin).then(d => finHolder.replaceChildren(d.length ? h('div', {}, groupedBars(d), h('div', { class: 'legend' },
        h('button', { style: 'cursor:default' }, h('i', { style: 'background:#1F5EFF' }), 'Revenue (₹ Cr)'), h('button', { style: 'cursor:default' }, h('i', { style: 'background:#9DB9FF' }), 'Net income (₹ Cr)'))) :
        h('div', { class: 'empty' }, h('b', {}, 'No annual statements'), 'Yahoo Finance has none for this company.'))).catch(e => finHolder.replaceChildren(h('div', { class: 'err' }, e.message)));
    };
    loadFin();

    body.replaceChildren(
      h('div', { class: 'kpis' }, kpi(med('P/E (TTM)') == null ? '—' : fmt(med('P/E (TTM)'), 1) + '×', 'Median P/E (TTM)', 0), kpi(med('ROE') == null ? '—' : fmt(med('ROE'), 1) + '%', 'Median ROE', 60),
        kpi(big ? big.Ticker : '—', big ? `Largest · ₹${fmt(big['Market Cap (₹ Cr)'], 0)} Cr` : 'Largest by market cap', 120)),
      h('div', { class: 'card panel' }, h('div', { class: 'panel-h' }, h('h3', {}, 'Snapshot'), h('span', { class: 'muted', style: 'font-size:13px' }, 'Click a column to sort')), h('div', { class: 'scroll-x' }, table)),
      h('div', { class: 'card panel' }, h('div', { class: 'panel-h' }, h('h3', {}, 'Compare a metric'), metricSel), barBox),
      h('div', { class: 'card panel' }, h('div', { class: 'panel-h' }, h('h3', {}, 'Relative price performance'), h('span', { class: 'muted', style: 'font-size:13px' }, 'rebased to 100'), seg), pxBox),
      h('div', { class: 'card panel' }, h('div', { class: 'panel-h' }, h('h3', {}, 'Annual revenue & profit'), finSel), finHolder));
    drawBars();
  },
};

/* ============================== Library ============================== */
views.library = {
  async init() {
    const root = $('#v-library');
    root.append(h('div', { class: 'eyebrow' }, 'Library'), h('h1', { style: 'margin:8px 0 10px' }, 'What’s in the index.'),
      h('p', { class: 'sub' }, 'Every document in the manifest, whether it’s downloaded, and how many pages made it into the index.'), h('div', { id: 'lib-body', style: 'margin-top:20px' }));
    const body = $('#lib-body');
    body.append(h('div', { class: 'kpis' }, [0, 1, 2, 3].map(() => h('div', { class: 'kpi' }, h('div', { class: 'skeleton', style: 'height:48px' })))));
    let d;
    try { d = await getJSON('/api/corpus'); } catch (e) { body.replaceChildren(h('div', { class: 'err' }, e.message)); return; }
    const docs = d.documents, stats = d.stats || {};
    let q = '', tk = null;
    const downloaded = docs.filter(x => x.downloaded).length;
    const kpi = (v, l, i) => h('div', { class: 'kpi', style: `animation-delay:${i * 60}ms` }, h('div', { class: 'v' }, v), h('div', { class: 'l' }, l));
    const bars = (obj, colorOf) => {
      const max = Math.max(1, ...Object.values(obj));
      return h('div', { class: 'bars' }, Object.entries(obj).sort((a, b) => b[1] - a[1]).map(([k, v], i) => h('div', { class: 'hb' }, h('span', {}, k),
        h('div', { class: 'tr' }, h('div', { class: 'fill', style: `width:${v / max * 100}%;background:${colorOf(k, i)};animation-delay:${i * 60}ms` })), h('span', {}, fmt(v, 0)))));
    };
    const tableBox = h('div', { class: 'scroll-x' });
    const draw = () => {
      const rows = docs.filter(x => (!tk || x.ticker === tk) && (!q || `${x.company} ${x.ticker} ${x.doc_label} ${x.period}`.toLowerCase().includes(q)));
      tableBox.replaceChildren(rows.length ? h('table', { class: 'dt' }, h('thead', {}, h('tr', {}, ['Company', 'Document', 'Period', 'Status', 'Pages indexed', ''].map((c, i) => h('th', { style: 'cursor:default;text-align:' + (i < 3 ? 'left' : 'right') }, c)))),
        h('tbody', {}, rows.map(x => h('tr', {}, h('td', { class: 'co' }, h('b', {}, x.ticker), h('small', {}, x.company)), h('td', { style: 'text-align:left' }, x.doc_label), h('td', { style: 'text-align:left' }, x.period),
          h('td', {}, x.indexed_pages > 0 ? h('span', { class: 'tag green' }, 'Indexed') : x.downloaded ? h('span', { class: 'tag amber' }, 'Downloaded · not indexed') : h('span', { class: 'tag gray' }, 'Missing')),
          h('td', {}, x.indexed_pages || '—'), h('td', {}, safeUrl(x.url) ? h('a', { href: safeUrl(x.url), target: '_blank', rel: 'noopener noreferrer', 'aria-label': 'Open source PDF' }, icon('ext', 'x')) : ''))))) :
        h('div', { class: 'empty' }, h('b', {}, 'No documents match'), 'Try clearing the search or company filter.'));
    };
    const tickers = [...new Set(docs.map(x => x.ticker))];
    body.replaceChildren(
      h('div', { class: 'kpis' }, kpi(docs.length, 'In manifest', 0), kpi(downloaded, 'Downloaded', 1), kpi(fmt(stats.pages, 0), 'Indexed pages', 2), kpi(fmt(stats.chunks, 0), 'Passages (chunks)', 3)),
      stats.sectors && h('div', { class: 'grid', style: 'grid-template-columns:repeat(auto-fit,minmax(300px,1fr))' },
        h('div', { class: 'card' }, h('h3', { style: 'margin-bottom:14px' }, 'Passages by sector'), bars(stats.sectors, (k, i) => PALETTE[i % PALETTE.length])),
        h('div', { class: 'card' }, h('h3', { style: 'margin-bottom:14px' }, 'Passages tagged by topic'), bars(stats.topics || {}, () => '#1F5EFF'))),
      h('div', { class: 'card panel' }, h('div', { class: 'panel-h' }, h('h3', {}, 'Documents'),
        h('div', { class: 'pill-select', style: 'background:var(--surface)' }, h('input', { type: 'search', placeholder: 'Search documents', 'aria-label': 'Search documents', style: 'border:0;background:transparent;padding:9px 16px;border-radius:9999px;outline:0;width:200px',
          oninput: e => { q = e.target.value.trim().toLowerCase(); draw(); } }))),
        h('div', { class: 'chips', style: 'margin-bottom:14px' }, tickers.map(t => h('button', { class: 'chip', 'aria-pressed': 'false', onclick: e => {
          tk = tk === t ? null : t; $$('.chip', e.target.parentNode).forEach(c => c.setAttribute('aria-pressed', String(c.textContent === tk))); draw();
        } }, t))), tableBox));
    draw();
  },
  enter() {},
};

/* ============================== boot ============================== */
window.addEventListener('hashchange', route);
loadStatus().finally(route);
})();
