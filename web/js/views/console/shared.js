// Shared pieces for the console views: escaping, number formats (ko/en), evidence markers, KPI cards, folds,
// segmented controls (radiogroup), async states, the one tooltip, and lazy Chart.js / Leaflet loading.
// Every value that came from an API goes through esc().
import { tt, getLang } from '../../i18n.js';

export const L = tt; // L('한국어', 'English')
export const isEn = () => getLang() === 'en';

// ------------------------------------------------------------------ escaping & formats
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);
export const isNum = (n) => typeof n === 'number' && Number.isFinite(n);
export const nz = (...vals) => vals.find((v) => v !== undefined && v !== null);

export function num(n, d = 0) {
  if (!isNum(n)) return '—';
  return minus(n.toLocaleString('ko-KR', { minimumFractionDigits: d, maximumFractionDigits: d }));
}
export function pct(r, d = 1) {
  if (!isNum(r)) return '—';
  const v = r * 100;
  if (v !== 0 && Math.abs(v) < 0.1 && d <= 1) return v > 0 ? '<0.1%' : '>−0.1%';
  return `${minus(v.toFixed(d))}%`;
}
export function pp(v, d = 1) {
  if (!isNum(v)) return '—';
  return `${v > 0 ? '+' : ''}${minus(v.toFixed(d))}%p`;
}
export const minus = (s) => String(s).replace(/^-/, '−');
/** Korean particle by final consonant: josa('잠실종합운동장', '이', '가') -> '잠실종합운동장이'. Ignores a trailing (…). */
export function josa(word, withBatchim, without) {
  const w = String(word ?? '');
  const core = w.replace(/\s*\([^)]*\)\s*$/, '').trim();
  const c = core.charCodeAt(core.length - 1);
  if (!(c >= 0xac00 && c <= 0xd7a3)) return `${w}${withBatchim}`;
  return `${w}${(c - 0xac00) % 28 ? withBatchim : without}`;
}
export function won(n) {
  if (!isNum(n)) return '—';
  const s = minus(Math.round(n).toLocaleString('ko-KR'));
  return isEn() ? `₩${s}` : `${s}원`;
}
/** ko: 1,234,567,890 -> "12.3억원", 45,600 -> "4.6만원"; en: "₩1.2B", "₩45.6K" */
export function wonShort(n) {
  if (!isNum(n)) return '—';
  const a = Math.abs(n);
  if (isEn()) {
    if (a >= 1e9) return `₩${minus(num(n / 1e9, 1))}B`;
    if (a >= 1e6) return `₩${minus(num(n / 1e6, a >= 1e8 ? 0 : 1))}M`;
    if (a >= 1e4) return `₩${minus(num(n / 1e3, 0))}K`;
    return won(n);
  }
  if (a >= 1e8) return `${minus(num(n / 1e8, a >= 1e10 ? 0 : 1))}억원`;
  if (a >= 1e4) return `${minus(num(n / 1e4, a >= 1e6 ? 0 : 1))}만원`;
  return won(n);
}
/** wonShort split into number + unit for KPI cards. */
export function wonParts(n) {
  const s = wonShort(n);
  if (s === '—') return { v: s, u: '' };
  if (isEn()) return { v: s, u: '' };
  const m = /^(.*?)(억원|만원|원)$/.exec(s);
  return m ? { v: m[1], u: m[2] } : { v: s, u: '' };
}
export const P = () => L('명', '');
export function people(n) { return isNum(n) ? `${num(Math.round(n))}${L('명', '')}` : '—'; }
export function compact(n) {
  if (!isNum(n)) return '—';
  const a = Math.abs(n);
  if (isEn()) { if (a >= 1e3) return `${minus((n / 1e3).toFixed(1))}K`; return num(n); }
  if (a >= 1e4) return `${minus((n / 1e4).toFixed(a >= 1e5 ? 0 : 1))}만`;
  if (a >= 1e3) return `${minus((n / 1e3).toFixed(1))}천`;
  return num(n);
}
export function signedPct(r, d = 0) {
  if (!isNum(r)) return '—';
  const v = (r * 100).toFixed(d);
  return `${r > 0 ? '+' : r < 0 ? '−' : ''}${String(v).replace('-', '')}%`;
}

function kst(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const f = new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Seoul', hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', weekday: 'short' });
  const o = {};
  for (const p of f.formatToParts(d)) o[p.type] = p.value;
  return o;
}
const WD = { Sun: '일', Mon: '월', Tue: '화', Wed: '수', Thu: '목', Fri: '금', Sat: '토' };
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export function hm(iso) { const p = iso && kst(iso); return p ? `${p.hour === '24' ? '00' : p.hour}:${p.minute}` : '—'; }
export function md(iso) {
  const p = iso && kst(iso);
  if (!p) return '—';
  return isEn() ? `${MON[Number(p.month) - 1]} ${p.day} (${p.weekday})` : `${p.month}월 ${p.day}일 (${WD[p.weekday] || p.weekday})`;
}
export function mdhm(iso) { const p = iso && kst(iso); return p ? `${p.month}/${p.day} ${p.hour === '24' ? '00' : p.hour}:${p.minute}` : '—'; }

// ------------------------------------------------------------------ evidence markers
const KIND_TXT = {
  real: ['실측', 'Measured', '공공데이터 실측값 또는 그것으로 직접 계산한 값', 'Measured public data, or computed directly from it'],
  model: ['모델 추정', 'Model', '학습한 모델의 예측·추정값', 'Prediction or estimate from a trained model'],
  sim: ['시뮬레이션', 'Simulation', '가상 이용자 시뮬레이션 결과(실측 아님)', 'Simulated users, not measured'],
  sample: ['샘플', 'Sample', '샘플(가상) 데이터, 실제 일정·수치 아님', 'Sample (made-up) data, not a real schedule'],
  assumed: ['가정', 'Assumption', '가정치·정책 목표치', 'Assumed value or policy target'],
  mock: ['목 데이터', 'Mock', '백엔드 대신 web/mock/console 파일에서 읽은 값', 'Read from web/mock/console instead of the server'],
  missing: ['자료 없음', 'No data', '이 값을 만들 데이터가 아직 없음', 'No data for this value yet'],
};
export const KINDS = new Proxy({}, {
  get: (_, k) => (KIND_TXT[k] ? { label: L(KIND_TXT[k][0], KIND_TXT[k][1]), title: L(KIND_TXT[k][2], KIND_TXT[k][3]) } : undefined),
});

/**
 * Evidence marker: a caption-sized glyph + word. Dataset IDs and the note go to the tooltip (and to screen readers
 * as hidden text), so the face stays quiet. ids: string | string[]
 */
export function src(kind, ids = [], title = '') {
  const k = KIND_TXT[kind] ? kind : 'real';
  const kk = KINDS[k];
  const list = (Array.isArray(ids) ? ids : [ids]).filter(Boolean).map(String);
  const from = list.length ? `${L('출처', 'Source')}: ${list.join(', ')}` : '';
  const tip = [kk.title, title, from].filter(Boolean).join('\n');
  const sr = [title, from].filter(Boolean).join('. ');
  return `<span class="cx-src" data-kind="${k}" data-tip="${esc(tip)}" tabindex="0"><i aria-hidden="true"></i>${esc(kk.label)}${sr ? `<span class="sr-only">. ${esc(sr)}</span>` : ''}</span>`;
}
/** Marker for how the data reached us (only when the server did not answer and a saved file stood in). */
export function viaChip(env) {
  // In ?mock=1 mode the page header already says every value is mock; markers flag only live-mode fallbacks.
  if (!env || env.via === 'live' || env.via === 'mock') return '';
  const why = `${env.reason || L('서버 응답 없음', 'No server answer')} → ${L('목 데이터로 대체', 'mock file used')}`;
  return src('mock', env.file ? [`mock/console/${env.file}.json`] : [], why);
}
export function srcs(...chips) {
  const c = chips.filter(Boolean);
  return c.length ? `<span class="cx-srcs">${c.join('')}</span>` : '';
}
/** One legend line for the whole console. */
export function legendLine() {
  return `<footer class="cx-legend" aria-label="${esc(L('표시 범례', 'Marker legend'))}"><span class="lb">${esc(L('표시', 'Markers'))}</span>${['real', 'model', 'sim', 'sample', 'assumed', 'mock']
    .map((k) => `<span class="cx-src" data-kind="${k}"><i aria-hidden="true"></i>${esc(KINDS[k].label)}</span>`).join('')}
    <p>${esc(L('시뮬레이션 수치에는 이용률(관객 중 패키지 구매 비율)과 따르는 비율 가정을 함께 적었어요. 표시에 마우스를 올리거나 초점을 두면 데이터 ID가 나와요.',
      'Simulated figures always state the adoption rate (share of the audience that buys a package) and the assumed compliance. Hover or focus a marker for dataset IDs.'))}</p></footer>`;
}

// ------------------------------------------------------------------ KPI cards
/**
 * KPI card. value is safe HTML (escape API text before passing). delta: {text, tone:'good'|'bad'|'flat'}; the
 * direction is carried by ▲▼ and a word, never by colour alone. ev: evidence markers (src() HTML).
 */
export function kpi({ label, value, unit = '', base = '', delta = null, ev = '', href = '', key = false, goal = '', tip = '' }) {
  const tag = href ? 'a' : 'div';
  const d = delta && delta.text ? `<span class="cx-delta ${esc(delta.tone || 'flat')}">${esc(delta.text)}</span> ` : '';
  return `<${tag} class="cx-kpi${key ? ' key' : ''}"${href ? ` href="${esc(href)}" data-nav` : ''}${tip ? ` data-tip="${esc(tip)}"${href ? '' : ' tabindex="0"'}` : ''}>
    <span class="lb">${esc(label)}</span>
    <span class="v">${value}${unit ? `<small>${esc(unit)}</small>` : ''}</span>
    <span class="bs">${d}${base || ''}</span>
    <span class="gl">${goal || ''}</span>
    <span class="ev">${ev ? srcs(ev) : ''}</span>
  </${tag}>`;
}
export function kpis(list) {
  const items = list.filter(Boolean);
  return `<div class="cx-kpis" style="--n:${Math.max(1, Math.min(4, items.length))}">${items.join('')}</div>`;
}
/** v2 signature kept for older call sites: tile({label, value, unit, base, delta, chips, href, hero, goal, tip}). */
export function tile(o) { return kpi({ ...o, ev: o.ev ?? o.chips ?? '', key: o.key ?? o.hero }); }
export const tiles = kpis;
export function skelKpis(n = 4) { return `<div class="cx-skel-kpis" aria-hidden="true">${'<span class="cx-skel"></span>'.repeat(n)}</div>`; }

/** Goal bar: value (+ optional CI) against a goal tick on a 0..max scale. */
export function goalBar({ value, goal, max, lo = null, hi = null, fmt = (v) => pct(v), label = '' }) {
  if (!isNum(value) || !isNum(max) || max <= 0) return '';
  const p = (v) => `${Math.max(0, Math.min(100, (v / max) * 100)).toFixed(2)}%`;
  const ci = isNum(lo) && isNum(hi) ? `<span class="ci" style="left:${p(Math.max(0, lo))};width:calc(${p(hi)} - ${p(Math.max(0, lo))})"></span>` : '';
  return `<span class="cx-goal" role="img" aria-label="${esc(label || `${L('현재', 'Now')} ${fmt(value)}, ${L('목표', 'goal')} ${fmt(goal)}`)}">
    <span class="bar">${ci}<span style="width:${p(value)}"></span>${isNum(goal) ? `<em style="left:calc(${p(goal)} - 1px)"></em>` : ''}</span>
    <span class="scale"><span>0</span>${isNum(goal) ? `<span>${esc(L('목표', 'Goal'))} ${esc(fmt(goal))}</span>` : ''}<span>${esc(fmt(max))}</span></span>
  </span>`;
}

export function delta(base, now, { lowerIsBetter = false, rate = false, d = 0 } = {}) {
  if (!isNum(base) || !isNum(now)) return null;
  const diff = now - base;
  if (diff === 0) return { text: L('변화 없음', 'No change'), tone: 'flat' };
  const good = lowerIsBetter ? diff < 0 : diff > 0;
  const arrow = diff > 0 ? '▲' : '▼';
  let text;
  if (rate) text = `${arrow} ${Math.abs(diff * 100).toFixed(d || 1)}%p`;
  else if (Math.abs(base) < 5) text = `${arrow} ${num(Math.abs(diff), d || 2)}`;
  else text = `${arrow} ${Math.abs((diff / base) * 100).toFixed(d)}%`;
  // Direction is the arrow, meaning is the word: colour never carries good/bad alone (and red ≠ "down" in Korea).
  return { text: `${text} ${good ? L('개선', 'better') : L('악화', 'worse')}`, tone: good ? 'good' : 'bad' };
}

/**
 * Render an SVG at the box's real pixel width (so 12px text stays 12px) and redraw when the box resizes.
 * draw(width) returns the SVG string. Returns a disconnect function.
 */
export function fitSvg(box, draw) {
  let w = 0;
  let raf = 0;
  const paint = () => {
    raf = 0;
    if (!box.isConnected) return;
    const nw = Math.round(box.clientWidth);
    if (!nw || Math.abs(nw - w) < 6) return;
    w = nw;
    box.innerHTML = draw(nw);
  };
  paint();
  if (!('ResizeObserver' in window)) return () => {};
  const ro = new ResizeObserver(() => { if (!raf) raf = requestAnimationFrame(paint); });
  ro.observe(box);
  return () => { ro.disconnect(); if (raf) cancelAnimationFrame(raf); };
}

// ------------------------------------------------------------------ layout blocks
/** View header: h2 + one answer line (filled later through [data-role="answer"]). */
export function viewHead(title, q = '') {
  return `<div class="cx-vh"><h2 tabindex="-1">${esc(title)}</h2><p class="cx-q" data-role="answer">${q || skel(18)}</p></div>`;
}
const CHEV = '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 5l5 5-5 5"/></svg>';
/** One list row that opens in place. sub may be a [data-role] slot filled later. */
export function fold({ title, sub = '', body = '', open = false, role = '', subRole = '' }) {
  return `<details class="cx-fold"${open ? ' open' : ''}${role ? ` data-fold="${esc(role)}"` : ''}>
    <summary><span class="t">${esc(title)}</span><span class="s"${subRole ? ` data-role="${esc(subRole)}"` : ''}>${sub}</span>${CHEV}</summary>
    <div class="cx-fold-body">${body}</div></details>`;
}
export function folds(list, label = '') {
  return `<div class="cx-folds"${label ? ` role="group" aria-label="${esc(label)}"` : ''}>${list.filter(Boolean).join('')}</div>`;
}
/** Card with a head (h3 + takeaway slot + right-side tools) and a body. */
export function card({ id = '', title, take = '', takeRole = '', tools = '', body = '', foot = '', cls = '' }) {
  return `<section class="cx-card${cls ? ` ${cls}` : ''}"${id ? ` aria-labelledby="${esc(id)}-h"` : ''}>
    <div class="cx-card-head"><div><h3${id ? ` id="${esc(id)}-h"` : ''}>${esc(title)}</h3>${take || takeRole ? `<p class="cx-take"${takeRole ? ` data-role="${esc(takeRole)}"` : ''}>${take}</p>` : ''}</div>${tools}</div>
    ${body}
    ${foot ? `<div class="cx-card-foot">${foot}</div>` : ''}
  </section>`;
}

/** columns: [{key, label, num?:bool, fmt?:(v,row)=>string(already-safe HTML)}]. Cell values are escaped unless fmt returns HTML. */
export function table(columns, rows, { caption = '', emph = null, max = 400, label = '' } = {}) {
  const head = columns.map((c) => `<th scope="col"${c.num ? ' class="n"' : ''}>${esc(c.label)}</th>`).join('');
  const body = rows.slice(0, max).map((r) => `<tr${emph && emph(r) ? ' class="em"' : ''}>${columns.map((c) => {
    const raw = r[c.key];
    const v = c.fmt ? c.fmt(raw, r) : esc(raw ?? '—');
    return `<td${c.num ? ' class="n"' : ''}>${v}</td>`;
  }).join('')}</tr>`).join('');
  // The wrapper scrolls sideways on narrow screens, so it is a focusable, labelled region (keyboard users can scroll it).
  return `<div class="cx-tablewrap" tabindex="0" role="region" aria-label="${esc(caption || label || L('표', 'Table'))}"><table class="cx-table">${caption ? `<caption>${esc(caption)}</caption>` : ''}<thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}
/** "표로 보기": the data behind a chart, folded. */
export function twin(label, html) {
  const lb = esc(label || L('표로 보기', 'Show as table'));
  return `<details class="cx-twin"><summary>${lb}</summary>${String(html).replace(`aria-label="${esc(L('표', 'Table'))}"`, `aria-label="${lb}"`)}</details>`;
}

// ------------------------------------------------------------------ segmented control (radiogroup)
/**
 * options: [[value, label], ...]. Renders role=radiogroup with roving tabindex. Wire with onSeg().
 * label: accessible name (or labelledby id).
 */
export function seg({ role, label = '', labelledby = '', options, value }) {
  return `<div class="cx-seg" role="radiogroup" data-role="${esc(role)}"${labelledby ? ` aria-labelledby="${esc(labelledby)}"` : ` aria-label="${esc(label)}"`}>${options.map(([v, l]) => {
    const on = String(v) === String(value);
    return `<button type="button" role="radio" data-v="${esc(v)}" aria-checked="${on}" tabindex="${on ? 0 : -1}">${esc(l)}</button>`;
  }).join('')}</div>`;
}
/** Click / arrow keys select (radio pattern: arrows move and select, Home/End jump). cb(value, button). */
export function onSeg(group, cb) {
  if (!group) return () => {};
  const btns = () => [...group.querySelectorAll('[role="radio"]')];
  const pick = (b, focus) => {
    if (!b || b.disabled) return;
    const changed = b.getAttribute('aria-checked') !== 'true';
    btns().forEach((x) => { const on = x === b; x.setAttribute('aria-checked', String(on)); x.tabIndex = on ? 0 : -1; });
    if (focus) b.focus();
    if (changed) cb(b.dataset.v, b);
  };
  const click = (e) => { const b = e.target.closest('[role="radio"]'); if (b && group.contains(b)) pick(b, false); };
  const key = (e) => {
    const list = btns();
    const i = list.indexOf(document.activeElement);
    if (i < 0) return;
    let j = null;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') j = (i + 1) % list.length;
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') j = (i - 1 + list.length) % list.length;
    else if (e.key === 'Home') j = 0;
    else if (e.key === 'End') j = list.length - 1;
    else if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); pick(list[i], false); return; }
    if (j === null) return;
    e.preventDefault();
    pick(list[j], true);
  };
  group.addEventListener('click', click);
  group.addEventListener('keydown', key);
  return () => { group.removeEventListener('click', click); group.removeEventListener('keydown', key); };
}

// ------------------------------------------------------------------ async states
export function skel(h = 120, n = 1) {
  return Array.from({ length: n }, (_, i) => `<span class="cx-skel" style="height:${i ? 14 : h}px;${i ? `width:${80 - i * 12}%` : ''}" aria-hidden="true"></span>`).join('');
}
export function errorHTML(err, { retry = true } = {}) {
  const why = err && err.path ? `${err.path}${err.status ? ` · HTTP ${err.status}` : ''}` : '';
  return `<div class="cx-err" role="alert"><span>${esc(err && err.message ? err.message : L('데이터를 불러오지 못했어요', 'Could not load the data'))}</span>${retry ? `<button type="button" class="cx-btn ghost" data-retry>${esc(L('다시 불러오기', 'Try again'))}</button>` : ''}${why ? `<span class="why">${esc(why)}</span>` : ''}</div>`;
}
export function emptyHTML(msg) { return `<div class="cx-empty">${esc(msg)}</div>`; }

/**
 * Load into an element: skeleton on first load, dim (stale) on reload, ignore out-of-order responses,
 * error with retry. render(env) receives the envelope and returns HTML or nothing (it may write el itself).
 */
export function loader(el, { h = 160 } = {}) {
  let seq = 0;
  let loaded = false;
  async function run(fetcher, render) {
    const my = ++seq;
    if (loaded) el.classList.add('cx-stale'); else el.innerHTML = skel(h, 3);
    el.setAttribute('aria-busy', 'true');
    try {
      const env = await fetcher();
      if (my !== seq || !el.isConnected) return null;
      el.classList.remove('cx-stale');
      el.removeAttribute('aria-busy');
      const html = await render(env);
      if (typeof html === 'string') el.innerHTML = html;
      loaded = true;
      return env;
    } catch (err) {
      if (my !== seq || !el.isConnected) return null;
      console.warn('[console]', err);
      el.classList.remove('cx-stale');
      el.removeAttribute('aria-busy');
      el.innerHTML = errorHTML(err);
      const b = el.querySelector('[data-retry]');
      if (b) b.addEventListener('click', () => run(fetcher, render));
      return null;
    }
  }
  return { run };
}

// ------------------------------------------------------------------ tooltip (one per page)
let tipEl = null;
let tipOwner = null;
function ensureTip() {
  if (tipEl && tipEl.isConnected) return tipEl;
  tipEl = document.createElement('div');
  tipEl.className = 'cx-tip';
  tipEl.setAttribute('role', 'tooltip');
  tipEl.hidden = true;
  // inside <main> so the tooltip text sits in a landmark (axe: region); position: fixed keeps it on the pointer
  (document.getElementById('view') || document.body).appendChild(tipEl);
  return tipEl;
}
function showTip(target) {
  const text = target.getAttribute('data-tip');
  if (!text) return;
  const el = ensureTip();
  tipOwner = target;
  const [first, ...rest] = text.split('\n');
  el.textContent = '';
  if (target.hasAttribute('data-tip-strong')) {
    const s = document.createElement('strong');
    s.textContent = first;
    el.appendChild(s);
    el.appendChild(document.createTextNode(rest.join('\n')));
  } else {
    el.textContent = text;
  }
  el.hidden = false;
  const r = target.getBoundingClientRect();
  const w = el.offsetWidth;
  const hgt = el.offsetHeight;
  let x = r.left + r.width / 2 - w / 2;
  x = Math.max(8, Math.min(window.innerWidth - w - 8, x));
  let y = r.top - hgt - 8;
  if (y < 8) y = r.bottom + 8;
  el.style.left = `${Math.round(x)}px`;
  el.style.top = `${Math.round(y)}px`;
}
export function hideTip() { if (tipEl) tipEl.hidden = true; tipOwner = null; }
/** Delegated tooltip for every [data-tip] inside root. Returns a cleanup function. */
export function bindTips(root) {
  const over = (e) => { const t = e.target.closest && e.target.closest('[data-tip]'); if (t && root.contains(t)) showTip(t); };
  const out = (e) => { const t = e.target.closest && e.target.closest('[data-tip]'); if (t && t === tipOwner && !t.contains(e.relatedTarget)) hideTip(); };
  const key = (e) => { if (e.key === 'Escape') hideTip(); };
  root.addEventListener('pointerover', over);
  root.addEventListener('pointerout', out);
  root.addEventListener('focusin', over);
  root.addEventListener('focusout', hideTip);
  window.addEventListener('scroll', hideTip, { passive: true, capture: true });
  document.addEventListener('keydown', key);
  return () => {
    root.removeEventListener('pointerover', over);
    root.removeEventListener('pointerout', out);
    root.removeEventListener('focusin', over);
    root.removeEventListener('focusout', hideTip);
    window.removeEventListener('scroll', hideTip, { capture: true });
    document.removeEventListener('keydown', key);
    hideTip();
    if (tipEl) { tipEl.remove(); tipEl = null; }
  };
}

// ------------------------------------------------------------------ libraries (index.html loads them deferred; load ourselves if absent)
const LIBS = {
  Chart: { js: 'https://cdn.jsdelivr.net/npm/chart.js@4.4.4/dist/chart.umd.min.js' },
  L: { js: 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js', css: 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css' },
};
const libWait = {};
export function ensureLib(name, timeout = 6000) {
  if (window[name]) return Promise.resolve(true);
  if (libWait[name]) return libWait[name];
  libWait[name] = new Promise((resolve) => {
    const t0 = performance.now();
    let injected = false;
    const tick = () => {
      if (window[name]) { resolve(true); return; }
      const dt = performance.now() - t0;
      if (!injected && dt > 1500) {
        injected = true;
        const spec = LIBS[name];
        if (spec.css && !document.querySelector(`link[href="${spec.css}"]`)) {
          const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = spec.css; l.crossOrigin = ''; document.head.appendChild(l);
        }
        if (!document.querySelector(`script[src="${spec.js}"]`) || dt > 3000) {
          const s = document.createElement('script'); s.src = spec.js; s.crossOrigin = ''; document.head.appendChild(s);
        }
      }
      if (dt > timeout) { resolve(false); return; }
      setTimeout(tick, 80);
    };
    tick();
  });
  libWait[name].then((ok) => { if (!ok) delete libWait[name]; });
  return libWait[name];
}

export function isDark() {
  const forced = document.documentElement.dataset.theme;
  if (forced) return forced === 'dark';
  return !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
}
export function cssVar(el, name) { return getComputedStyle(el).getPropertyValue(name).trim(); }

/** Leaflet map with OSM tiles, or a fallback sentence. Returns the map or null. */
export async function makeMap(el, { center = [37.511, 127.098], zoom = 13, label = '' } = {}) {
  el.setAttribute('role', 'region');
  el.setAttribute('aria-label', label || L('지도', 'Map'));
  const ok = await ensureLib('L');
  if (!ok || !el.isConnected) {
    el.innerHTML = `<div class="fallback">${esc(L('지도를 불러오지 못했어요. 옆 목록에 같은 정보가 있어요.', 'The map did not load. The list has the same information.'))}</div>`;
    return null;
  }
  const Lf = window.L;
  const map = Lf.map(el, { scrollWheelZoom: false, zoomControl: true, attributionControl: true, keyboard: true });
  el.classList.toggle('is-dark', isDark());
  Lf.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);
  map.attributionControl.setPrefix(false);
  map.setView(center, zoom);
  setTimeout(() => { if (el.isConnected) map.invalidateSize(); }, 80);
  if ('ResizeObserver' in window) {
    const ro = new ResizeObserver(() => { if (el.isConnected) map.invalidateSize(); });
    ro.observe(el);
    map.on('unload', () => ro.disconnect());
  }
  return map;
}
export function fitTo(map, bounds, opts = {}) {
  if (!map || !bounds || !bounds.isValid()) return;
  const o = { padding: [20, 20], maxZoom: 15, ...opts };
  map.fitBounds(bounds, o);
  setTimeout(() => { try { map.invalidateSize(); map.fitBounds(bounds, o); } catch (_) { /* removed */ } }, 180);
}

/**
 * Arrow-key navigation for a table used as a data grid (role="grid"): one tab stop, arrows/Home/End move between
 * td[data-r][data-c] cells, focus shows the cell's tooltip. Returns a cleanup function.
 */
export function rovingGrid(tableEl) {
  if (!tableEl) return () => {};
  const cells = tableEl.querySelectorAll('td[data-r]');
  cells.forEach((c, i) => { c.tabIndex = i === 0 ? 0 : -1; });
  const first = tableEl.querySelector('td[data-r][data-hot]');
  if (first) { cells.forEach((c) => { c.tabIndex = -1; }); first.tabIndex = 0; }
  let maxR = 0;
  let maxC = 0;
  cells.forEach((c) => { maxR = Math.max(maxR, +c.dataset.r); maxC = Math.max(maxC, +c.dataset.c); });
  const at = (r, c) => tableEl.querySelector(`td[data-r="${r}"][data-c="${c}"]`);
  const onKey = (e) => {
    const td = e.target.closest && e.target.closest('td[data-r]');
    if (!td) return;
    let r = +td.dataset.r;
    let c = +td.dataset.c;
    switch (e.key) {
      case 'ArrowRight': c += 1; break;
      case 'ArrowLeft': c -= 1; break;
      case 'ArrowDown': r += 1; break;
      case 'ArrowUp': r -= 1; break;
      case 'Home': c = 0; if (e.ctrlKey) r = 0; break;
      case 'End': c = maxC; if (e.ctrlKey) r = maxR; break;
      default: return;
    }
    let next = at(r, c);
    // skip holes (e.g. days outside the year) in the direction of travel
    let guard = 0;
    while (!next && guard++ < 8 && r >= 0 && r <= maxR && c >= 0 && c <= maxC) {
      if (e.key === 'ArrowRight') c += 1; else if (e.key === 'ArrowLeft') c -= 1; else if (e.key === 'ArrowDown') r += 1; else if (e.key === 'ArrowUp') r -= 1; else break;
      next = at(r, c);
    }
    if (!next) return;
    e.preventDefault();
    td.tabIndex = -1;
    next.tabIndex = 0;
    next.focus();
  };
  tableEl.addEventListener('keydown', onKey);
  return () => tableEl.removeEventListener('keydown', onKey);
}

/** Group events by key. */
export function by(rows, keyFn) {
  const m = new Map();
  for (const r of rows || []) { const k = keyFn(r); if (!m.has(k)) m.set(k, []); m.get(k).push(r); }
  return m;
}
export const AREA_NAMES = { jamsil: '잠실·송파', mapo: '마포·상암', yeouido: '여의도·영등포' };
const AREA_EN = { jamsil: 'Jamsil', mapo: 'Mapo', yeouido: 'Yeouido' };
export const areaName = (id) => L(AREA_NAMES[id] || id, AREA_EN[id] || id);
const VENUE_EN = { POI109: 'Jamsil Sports Complex', POI106: 'Seoul World Cup Stadium', POI127: 'Olympic Park KSPO Dome', POI105: 'Yeouido Hangang Park' };
/** Venue display name: the API's Korean name, or an English one for the four event venues. */
export const venueName = (code, ko = '') => L(ko || code, VENUE_EN[code] || ko || code);
export const LEVEL_TIER = { 여유: 1, 보통: 2, '약간 붐빔': 3, 붐빔: 4 };
const LEVEL_EN = { 여유: 'Quiet', 보통: 'Normal', '약간 붐빔': 'Busy', 붐빔: 'Crowded' };
export const levelName = (lv) => L(lv, LEVEL_EN[lv] || lv);
export function congPill(level, extra = '') {
  if (!level) return '';
  const t = LEVEL_TIER[level] || 2;
  return `<span class="cx-pill lv-${t}">${esc(levelName(level))}${extra ? ` ${esc(extra)}` : ''}</span>`;
}
