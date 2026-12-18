// 정책·상권 콘솔 (v3). Four sections, each with one or more views, deep-linkable as #/dashboard/<view>.
//   개요          overview
//   혼잡 분산      dispersion · discount · exit     (#/dashboard/flow opens the first)
//   골목·체류      frontier · linger                (#/dashboard/alleys)
//   데이터·모델    live · models                    (#/dashboard/data)
// v2's eight tab ids are the view ids, so every old link still lands on the same content.
//
// Routing note: main.js routes "/dashboard/<x>" to this view. The shim below also keeps working on an older router
// that only knew "#/dashboard": it remembers <x> before the router reads the hash, then puts the full URL back.

import { MOCK, mockHref } from '../api-console.js';
import { demoWhoami, demoExit } from '../booking.js';
import { esc, bindTips, legendLine, AREA_NAMES, areaName, hideTip, L, seg, onSeg } from './console/shared.js';
import { attachConsoleAi } from './console/ai-panel.js';

const VIEWS = {
  tonight: { label: () => L('오늘 밤 할 일', 'Tonight at a glance'), load: () => import('./console/tonight.js') },
  ops: { label: () => L('오늘 운영', 'Tonight'), load: () => import('./console/ops.js') },
  overview: { label: () => L('개요', 'Overview'), load: () => import('./console/overview.js') },
  dispersion: { label: () => L('분산', 'Dispersion'), load: () => import('./console/dispersion.js') },
  discount: { label: () => L('역혼잡 할인', 'Off-peak discount'), load: () => import('./console/discount.js') },
  exit: { label: () => L('퇴장 파동', 'Exit waves'), load: () => import('./console/exitwave.js') },
  dissolve: { label: () => L('해산 시뮬레이션', 'Dispersal simulation'), load: () => import('./console/dissolve.js') },
  frontier: { label: () => L('골목 잠재력', 'Alley potential'), load: () => import('./console/frontier.js') },
  linger: { label: () => L('체류 전환', 'Linger rate'), load: () => import('./console/linger.js') },
  live: { label: () => L('실시간 현황', 'Live'), load: () => import('./console/live.js') },
  models: { label: () => L('모델·출처', 'Models & sources'), load: () => import('./console/models.js') },
};
const SECTIONS = [
  { id: 'ops', label: () => L('오늘 운영', 'Tonight'), views: ['tonight', 'ops'] },
  { id: 'analysis', label: () => L('분석', 'Analysis'), views: ['overview', 'dispersion', 'discount', 'exit', 'dissolve', 'frontier', 'linger', 'live', 'models'] },
];
// v3 had four analysis sections; their ids still open the first view they used to hold
const OLD_SECTIONS = { flow: 'dispersion', alleys: 'frontier', data: 'live' };
const SECTION_OF = Object.fromEntries(SECTIONS.flatMap((s) => s.views.map((v) => [v, s])));
const BY_ID = Object.fromEntries(SECTIONS.map((s) => [s.id, s]));
const C29 = new Set(['tonight', 'exit', 'live']);
const AREA_KEY = 'nchalo.console.area';

/** "#/dashboard/<x>" -> a view id (section ids open their first view). */
function viewFrom(h) {
  const m = /^#\/dashboard\/([\w-]+)/.exec(h || '');
  if (!m) return null;
  if (VIEWS[m[1]]) return m[1];
  if (BY_ID[m[1]]) return BY_ID[m[1]].views[0];
  if (OLD_SECTIONS[m[1]]) return OLD_SECTIONS[m[1]];
  return null;
}
let pendingView = null;
function shim() {
  const v = viewFrom(location.hash);
  if (v) pendingView = v;
}
shim();
window.addEventListener('hashchange', shim);

let cssDone = false;
function ensureCss() {
  if (cssDone || document.querySelector('link[data-console-css], link[href$="css/console.css"]')) { cssDone = true; return; }
  const l = document.createElement('link');
  l.rel = 'stylesheet';
  l.href = 'css/console.css';
  l.dataset.consoleCss = '';
  document.head.appendChild(l);
  cssDone = true;
}

function readArea() {
  try { const a = localStorage.getItem(AREA_KEY); if (a && AREA_NAMES[a]) return a; } catch (_) { /* blocked */ }
  return 'jamsil';
}
function saveArea(a) { try { localStorage.setItem(AREA_KEY, a); } catch (_) { /* blocked */ } }

/** ARIA tablist keyboard model (manual activation, because each view fetches data): ←/→ move, Home/End jump, Enter/Space open. */
function tabKeys(list, open) {
  list.addEventListener('keydown', (e) => {
    const tabs = [...list.querySelectorAll('[role="tab"]')];
    const i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    let j = null;
    if (e.key === 'ArrowRight') j = (i + 1) % tabs.length;
    else if (e.key === 'ArrowLeft') j = (i - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') j = 0;
    else if (e.key === 'End') j = tabs.length - 1;
    else if (e.key === ' ' || e.key === 'Spacebar') { e.preventDefault(); open(tabs[i]); return; }
    if (j === null) return;
    e.preventDefault();
    tabs.forEach((t, k) => { t.tabIndex = k === j ? 0 : -1; });
    tabs[j].focus();
  });
}

export async function render(root) {
  ensureCss();
  let view = pendingView || viewFrom(location.hash) || 'tonight';
  pendingView = null;
  let area = readArea();
  let viewCleanup = null;
  let mountSeq = 0;
  let alive = true;
  const offs = [];

  const menu = SECTIONS.flatMap((s) => s.views);
  root.innerHTML = `
    <div class="cx cx-app" data-console>
      <aside class="cx-side" aria-label="${esc(L('콘솔 메뉴', 'Console menu'))}">
        <h1 class="cx-side-t">${esc(L('정책·상권 콘솔', 'Policy & commerce console'))}</h1>
        <label class="cx-find"><span class="sr-only">${esc(L('메뉴 찾기', 'Find a menu'))}</span><i class="cx-find-i" aria-hidden="true"></i><input type="search" class="cx-find-in" data-role="find" placeholder="${esc(L('메뉴 찾기', 'Find a menu'))}" autocomplete="off"></label>
        <nav class="cx-menu" data-role="menu" aria-label="${esc(L('콘솔 화면', 'Console views'))}">
          ${menu.map((v) => `<a class="cx-mi" href="#/dashboard/${v}" data-view="${v}"><i class="cx-ico" data-ico="${v}" aria-hidden="true"></i><span>${esc(VIEWS[v].label())}</span></a>`).join('')}
        </nav>
        <p class="cx-find-none" data-role="find-none" hidden>${esc(L('찾는 메뉴가 없어요.', 'No matching menu.'))}</p>
        <div class="cx-user"><span class="cx-avatar" aria-hidden="true">${esc(L('주', 'O'))}</span><span>${esc(L('주최사', 'Organizer'))}</span></div>
      </aside>
      <div class="cx-main">
        <p class="demo-line cx-demo-line" data-role="demo-line" hidden>${esc(L('데모로 보는 중', 'Viewing the demo'))} · <button type="button" data-role="demo-exit">${esc(L('나가기', 'Leave'))}</button></p>
        <header class="cx-head">
          <div>
            <h1>${esc(L('정책·상권 콘솔', 'Policy & commerce console'))}</h1>
            <p class="cx-lede">${esc(L('행사 밤 인파, 골목 매출, 할인 예산을 서울 8.20 야간경제 계획의 지표로 봐요.', 'Event-night crowds, alley sales and discount budgets, measured against Seoul’s 8.20 night-economy plan.'))}</p>
          </div>
        </header>
        <div class="cx-tabs" role="tablist" aria-label="${esc(L('콘솔 섹션', 'Console sections'))}" data-role="tabs">
          ${SECTIONS.map((s) => `<a href="#/dashboard/${s.views[0]}" role="tab" id="cx-tab-${s.id}" aria-controls="cx-panel" aria-selected="false" tabindex="-1" data-sec="${s.id}">${esc(s.label())}</a>`).join('')}
        </div>
        <div class="cx-top" data-role="top">
          <p class="cx-top-t" data-role="top-title"></p>
          <div class="cx-top-slot" data-role="top-slot"></div>
          <div class="cx-head-ctl" data-role="area-ctl">
            <span class="sr-only" id="cx-area-lb">${esc(L('지역', 'Area'))}</span>
            ${seg({ role: 'area', labelledby: 'cx-area-lb', options: Object.keys(AREA_NAMES).map((id) => [id, areaName(id)]), value: area })}
          </div>
          <button type="button" class="cxai-btn" data-role="ai-open">AI 상담</button>
        </div>
        <div class="cx-body">
          <p class="cx-mode" data-role="mode" ${MOCK ? '' : 'hidden'}>${MOCK ? `<b>${esc(L('목 데이터', 'Mock data'))}</b><span>${esc(L('엔진으로 미리 계산해 저장한 결과를 보여 줘요.', 'Showing engine results saved in advance.'))}</span><a href="${esc(mockHref(false))}">${esc(L('실제 서버로 보기', 'Use the live server'))}</a>` : ''}</p>
          <div id="cx-panel" role="tabpanel" data-role="panel" tabindex="-1">
            <div class="cx-views" role="tablist" data-role="views" hidden></div>
            <div id="cx-view" data-role="view"></div>
          </div>
          <div class="sr-only" aria-live="polite" data-role="announce"></div>
          ${legendLine()}
        </div>
      </div>
      <aside class="cx-ai-slot" data-role="cx-ai-slot"></aside>
    </div>`;

  const cx = root.querySelector('[data-console]');
  const slot = cx.querySelector('[data-role="view"]');
  const tabsEl = cx.querySelector('[data-role="tabs"]');
  const viewsEl = cx.querySelector('[data-role="views"]');
  const panel = cx.querySelector('[data-role="panel"]');
  const menuEl = cx.querySelector('[data-role="menu"]');
  const topSlot = cx.querySelector('[data-role="top-slot"]');
  const topEl = cx.querySelector('[data-role="top"]');
  offs.push(bindTips(cx));
  offs.push(attachConsoleAi(cx, cx.querySelector('[data-role="ai-open"]'))); // AI 상담(확인 29): 오른쪽 칸 슬롯이 있으면 그 안, 없으면 서랍
  // 1280px보다 좁으면 오른쪽 칸은 서랍으로 열고 닫는다(차트가 읽을 수 없게 좁아지지 않게). 넓으면 CSS가 늘 열어 둔다.
  {
    const aiBtn = cx.querySelector('[data-role="ai-open"]');
    const aiSlot = cx.querySelector('[data-role="cx-ai-slot"]');
    const setAi = (open) => { cx.classList.toggle('cx-ai-open', open); if (aiBtn) aiBtn.setAttribute('aria-expanded', String(open)); };
    if (aiBtn) { aiBtn.setAttribute('aria-expanded', 'false'); aiBtn.addEventListener('click', () => setAi(!cx.classList.contains('cx-ai-open'))); }
    let x = null;
    if (aiSlot) {
      x = document.createElement('button');
      x.type = 'button';
      x.className = 'cxai-x';
      x.textContent = '닫기';
      x.addEventListener('click', () => { setAi(false); if (aiBtn) aiBtn.focus(); });
      aiSlot.appendChild(x);
    }
    const onEsc = (e) => { if (e.key === 'Escape' && cx.classList.contains('cx-ai-open')) { setAi(false); if (aiBtn) aiBtn.focus(); } };
    document.addEventListener('keydown', onEsc);
    offs.push(() => { document.removeEventListener('keydown', onEsc); if (x) x.remove(); });
  }
  // 데모 콘솔(코드 없이 들어온 2시간 세션)이면 맨 위에 한 줄. 게이트에서 데모로 들어오면 nchalo:demo 로 다시 본다.
  const demoLine = cx.querySelector('[data-role="demo-line"]');
  const checkDemo = () => { if (!MOCK) demoWhoami().then((w) => { if (alive) demoLine.hidden = !(w && w.org_demo); }).catch(() => {}); };
  checkDemo();
  window.addEventListener('nchalo:demo', checkDemo);
  offs.push(() => window.removeEventListener('nchalo:demo', checkDemo));
  demoLine.querySelector('[data-role="demo-exit"]').addEventListener('click', async (e) => {
    e.currentTarget.disabled = true;
    try { await demoExit('org'); } catch (_) { /* 이미 끝났으면 그대로 */ }
    location.reload();
  });

  function markNav() {
    const sec = SECTION_OF[view];
    tabsEl.querySelectorAll('[role="tab"]').forEach((a) => {
      const on = a.dataset.sec === sec.id;
      a.setAttribute('aria-selected', String(on));
      a.tabIndex = on ? 0 : -1;
      // a section tab reopens the view last seen in that section
      if (on) a.setAttribute('href', `#/dashboard/${view}`);
    });
    panel.setAttribute('aria-labelledby', `cx-tab-${sec.id}`);
    menuEl.querySelectorAll('.cx-mi').forEach((a) => { if (a.dataset.view === view) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
    cx.querySelector('[data-role="top-title"]').textContent = VIEWS[view].label();
    cx.querySelector('[data-role="area-ctl"]').hidden = view === 'ops' || view === 'dissolve'; // 오늘 운영은 행사 자체가, 해산 시뮬레이션은 고정 시나리오가 지역을 정한다
    topEl.dataset.view = view;
    cx.classList.toggle('cx-c29', C29.has(view)); // 확인 29 · B안 화면(오늘 밤 할 일·퇴장 파동·실시간 현황): 흰 바탕, 표시 범례 없음
    slot.classList.toggle('cx-pane', view !== 'ops' && view !== 'dissolve'); // 분석 화면은 데스크톱에서 흰 판 하나에 담는다(해산 시뮬레이션은 카드 여러 장)
    if (sec.views.length > 1) {
      viewsEl.hidden = false;
      viewsEl.setAttribute('aria-label', `${sec.label()} ${L('보기', 'views')}`);
      viewsEl.innerHTML = sec.views.map((v) => `<a href="#/dashboard/${v}" role="tab" id="cx-vtab-${v}" aria-controls="cx-view" aria-selected="${v === view}" tabindex="${v === view ? 0 : -1}" data-view="${v}">${esc(VIEWS[v].label())}</a>`).join('');
      slot.setAttribute('role', 'tabpanel');
      slot.setAttribute('aria-labelledby', `cx-vtab-${view}`);
    } else {
      viewsEl.hidden = true;
      viewsEl.innerHTML = '';
      slot.removeAttribute('role');
      slot.removeAttribute('aria-labelledby');
    }
  }

  function setUrl(push) {
    const url = `${location.pathname}${location.search}#/dashboard/${view}`;
    try { if (push) history.pushState({ cxView: view }, '', url); else history.replaceState({ cxView: view }, '', url); } catch (_) { /* sandboxed */ }
  }

  function showModeNote(env) {
    // In live mode, say once at the top when any panel had to fall back to saved files.
    if (MOCK || !env || env.via !== 'fallback') return;
    const box = cx.querySelector('[data-role="mode"]');
    if (!box.hidden) return;
    box.hidden = false;
    box.innerHTML = `<b>${esc(L('일부 목 데이터', 'Partly mock'))}</b><span>${esc(L('서버가 답하지 않은 패널은 저장된 결과로 그렸어요. 해당 값에는 목 데이터 표시가 붙어요.', 'Panels the server did not answer use saved results and carry a Mock marker.'))}</span>`;
  }

  const lastOf = {}; // section -> last view seen, so a section tab reopens it
  async function mount(next, { push = false, focus = false } = {}) {
    const my = ++mountSeq;
    view = VIEWS[next] ? next : 'overview';
    lastOf[SECTION_OF[view].id] = view;
    markNav();
    setUrl(push);
    hideTip();
    if (typeof viewCleanup === 'function') { try { viewCleanup(); } catch (e) { console.warn(e); } }
    viewCleanup = null;
    topSlot.innerHTML = '';
    slot.innerHTML = '<span class="cx-skel" style="height:32px;width:36%" aria-hidden="true"></span><div class="cx-skel-kpis" style="margin-top:20px" aria-hidden="true"><span class="cx-skel"></span><span class="cx-skel"></span><span class="cx-skel"></span><span class="cx-skel"></span></div>';
    const def = VIEWS[view];
    let mod;
    try {
      mod = await def.load();
    } catch (err) {
      console.error(err);
      if (my === mountSeq) slot.innerHTML = `<div class="cx-err" role="alert">${esc(L('이 화면을 불러오지 못했어요', 'Could not load this view'))} (${esc(err.message || err)})</div>`;
      return;
    }
    if (my !== mountSeq || !alive) return;
    slot.innerHTML = '';
    // 화면마다 자기 상자를 준다: 빨리 다른 화면으로 넘어가면 이 상자가 떨어져 나가 isConnected 가 false 가 되고,
    // 늦게 도착한 응답이 새 화면의 칸을 건드려 콘솔에 TypeError 를 내는 일이 없다.
    const host = document.createElement('div');
    host.style.display = 'contents';
    slot.appendChild(host);
    const ctx = {
      area,
      areaName: areaName(area),
      top: topSlot,
      goto: (id) => mount(id, { push: true, focus: true }),
      note: showModeNote,
    };
    slot.classList.remove('cx-enter');
    void slot.offsetWidth;
    slot.classList.add('cx-enter');
    try {
      const c = await mod.mount(host, ctx);
      if (my === mountSeq && alive) viewCleanup = c; else if (typeof c === 'function') c();
      if (my === mountSeq) cx.querySelector('[data-role="announce"]').textContent = `${def.label()} ${L('화면을 불러왔어요.', 'loaded.')}`;
    } catch (err) {
      console.error(err);
      if (my === mountSeq) slot.innerHTML = `<div class="cx-err" role="alert">${esc(L('이 화면을 그리다 오류가 났어요', 'This view failed to draw'))} (${esc(err.message || err)})</div>`;
    }
    if (focus && my === mountSeq) {
      const h = slot.querySelector('h2');
      if (h) h.focus({ preventScroll: true });
      const anchor = tabsEl.offsetParent ? tabsEl : topEl; // 데스크톱은 탭 대신 왼쪽 메뉴라 상단 바 기준
      const top = anchor.getBoundingClientRect().top + window.scrollY - 72;
      if (window.scrollY > top) window.scrollTo({ top, behavior: 'instant' in window ? 'instant' : 'auto' });
    }
  }

  // In-console navigation: tabs, view chips and any in-console link switch in place.
  const onClick = (e) => {
    const a = e.target.closest('a[href^="#/dashboard/"]');
    if (!a || !cx.contains(a) || e.metaKey || e.ctrlKey || e.shiftKey || e.button > 0) return;
    let id = viewFrom(a.getAttribute('href'));
    if (!id) return;
    e.preventDefault();
    if (a.dataset.sec) id = lastOf[a.dataset.sec] || BY_ID[a.dataset.sec].views[0];
    const fromTab = a.getAttribute('role') === 'tab' || !!a.closest('.cx-side');
    if (id !== view) mount(id, { push: true, focus: !fromTab });
  };
  cx.addEventListener('click', onClick);
  const openTab = (t) => {
    const id = t.dataset.view || lastOf[t.dataset.sec] || BY_ID[t.dataset.sec].views[0];
    if (id !== view) mount(id, { push: true });
  };
  tabKeys(tabsEl, openTab);
  // 메뉴 찾기: 글자가 들어간 메뉴만 남긴다. Enter는 첫 번째 남은 메뉴를 연다.
  const findIn = cx.querySelector('[data-role="find"]');
  const findNone = cx.querySelector('[data-role="find-none"]');
  const visibleItems = () => [...menuEl.querySelectorAll('.cx-mi:not([hidden])')];
  findIn.addEventListener('input', () => {
    const q = findIn.value.trim().toLowerCase();
    menuEl.querySelectorAll('.cx-mi').forEach((a) => { a.hidden = !!q && !a.textContent.toLowerCase().includes(q); });
    findNone.hidden = visibleItems().length > 0;
  });
  findIn.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { const a = visibleItems()[0]; if (a) { e.preventDefault(); a.click(); } }
    if (e.key === 'Escape' && findIn.value) { findIn.value = ''; findIn.dispatchEvent(new Event('input')); }
  });
  tabKeys(viewsEl, openTab);
  offs.push(onSeg(cx.querySelector('[data-role="area"]'), (v) => {
    area = v;
    saveArea(area);
    mount(view);
  }));

  const onPop = () => {
    const v = viewFrom(location.hash);
    if (v && v !== view && alive) mount(v);
  };
  window.addEventListener('popstate', onPop);

  await mount(view);

  return () => {
    alive = false;
    mountSeq += 1;
    if (typeof viewCleanup === 'function') { try { viewCleanup(); } catch (e) { console.warn(e); } }
    viewCleanup = null;
    window.removeEventListener('popstate', onPop);
    offs.forEach((f) => f());
  };
}
