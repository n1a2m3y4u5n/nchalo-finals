// Hash router and shell wiring. Views are ES modules loaded on first visit; Leaflet and Chart.js are
// loaded only for the routes that draw maps or charts. #/dashboard(정책 콘솔)는 12-18 메뉴에서 뺐다: 주소로만 열린다.
// v3 shell: one top bar (phone 56px, desktop 64px with the three sections inline), a 3-tab bar on phones (홈 · AI 상담 · 내 예약),
// and a menu sheet for data sources, language and mock mode.
import './fresh-visit.js'; // 맨 먼저: 다시 접속하면 예약·계정만 두고 초기화(#726)
import './version-check.js';
import { t, tt, getLang, setLang, onLang, applyI18n } from './i18n.js';
import { MOCK, mockHref, api } from './api.js';
import { errorBlock, ensureLibs, loadStyle, openSheet, ICON } from './ui.js';
import { useMapMode } from './map-mode.js';
import { esc } from './format.js';
import { tasteSummary } from './taste.js';
import { getAuth, needsLogin, logout } from './auth.js';
import { getState } from './state.js';
import { stepSummary } from './flow.js';
import * as tour from './tour.js';

const ROUTES = [
  { re: /^\/login$/, load: () => import('./views/login.js'), nav: 'login', css: ['css/login.css'], wide: true }, // 맨 앞 로그인(시연용, 확인 19)
  { re: /^\/?(?:start)?$/, load: () => import('./views/start.js'), nav: 'start', libs: ['leaflet'], stage: true },
  { re: /^\/how$/, load: () => import('./views/how.js'), nav: 'start', back: () => ({ href: '#/start', label: tt('홈으로', 'Back to home') }) },
  // 패키지는 탭이 아니라 흐름의 한 단계(조건 확정 → 코스 고르기 → 예약)다. 탭 강조는 부모인 홈(tab)에 준다. step: 휴대폰 위 바에 단계 제목과 요청 요약을 보인다.
  { re: /^\/packages$/, load: () => import('./views/packages.js'), nav: 'packages', tab: 'start', libs: ['leaflet'], stage: true, back: () => ({ href: '#/start', label: tt('뒤로', 'Back'), history: true, phoneOnly: true }),
    step: () => (getState().packages && getState().packages.length ? { title: tt('코스 고르기', 'Choose a route'), sub: stepSummary(getState().request) } : null) },
  { re: /^\/package\/(.+)$/, load: () => import('./views/detail.js'), nav: 'packages', tab: 'start', libs: ['leaflet'], stage: true, back: () => detailBack() },
  { re: /^\/book\/([^/]+)(?:\/pay\/([^/]+))?$/, load: () => import('./views/book.js'), nav: 'packages', tab: 'start', libs: ['leaflet'], css: ['css/book.css'], back: (p) => ({ href: `#/package/${p[0]}`, label: tt('패키지로 돌아가기', 'Back to the package') }) },
  { re: /^\/my(?:\/(find))?$/, load: () => import('./views/my.js'), nav: 'my', stage: true, back: (p) => (p[0] === 'find' ? { href: '#/my', label: tt('내 예약 목록으로', 'Back to My bookings'), phoneOnly: true } : { href: '#/start', label: tt('홈으로', 'Back to home'), phoneOnly: true }) },
  { re: /^\/my\/([^/]+)$/, load: () => import('./views/my.js'), nav: 'my', libs: ['leaflet'], stage: true, back: () => ({ href: '#/my', label: tt('내 예약 목록으로', 'Back to My bookings'), phoneOnly: true }) },
  { re: /^\/shop(?:\/(scan))?$/, load: () => import('./views/shop.js'), nav: 'shop' },
  { re: /^\/checkin\/(.+)$/, load: () => import('./views/shop.js').then((m) => ({ render: m.renderCheckin })), nav: 'shop' },
  { re: /^\/(?:concierge|chat)$/, load: () => import('./views/concierge.js'), nav: 'concierge', css: ['css/chat.css'] }, // AI 대화(#282): 홈 'AI와 오늘 밤 정하기'도 여기로. 지도(leaflet)는 화면이 답에 필요할 때 스스로 불러 와 입장을 막지 않는다
  { re: /^\/dashboard(?:\/(.*))?$/, load: () => import('./views/dashboard.js'), nav: 'dashboard', libs: ['leaflet', 'chart'], css: ['css/console.css'], wide: true },
  { re: /^\/sources$/, load: () => import('./views/sources.js'), nav: 'sources' },
  { re: /^\/partners$/, load: () => import('./views/partners.js'), nav: 'partners', back: () => ({ href: '#/start', label: tt('홈으로', 'Back to home'), history: true }) }, // 제휴·혜택(#615)
];

const view = document.getElementById('view');
view.addEventListener('animationend', (e) => { if (e.target === view) view.classList.remove('view-in'); });

// 문서 제목은 화면의 h1을 따른다. 화면 안에서 h1만 바뀌어도(거점 로그인 → 오늘 화면 등) 맞춘다(#74, WCAG 2.4.2).
function syncTitle() {
  const h1 = view.querySelector('h1');
  const want = h1 ? `${h1.textContent.trim()} · ${t('brand.name')}` : t('brand.name');
  if (document.title !== want) document.title = want;
}
new MutationObserver(syncTitle).observe(view, { childList: true, subtree: true, characterData: true });
let cleanup = null;
let token = 0;
let firstRender = true;

function match(hash) {
  const path = hash.replace(/^#/, '') || '/start';
  for (const r of ROUTES) {
    const m = path.match(r.re);
    if (m) return { ...r, params: m.slice(1).map((x) => x ?? '') };
  }
  return { ...ROUTES[0], params: [] };
}

// 일정 상세의 뒤로 가기는 들어온 곳으로 돌아간다(사장님 12-18: AI 대화에서 연 상세에서 대화로 못 돌아옴).
// 대화 → 상세면 대화로, 패키지 목록 → 상세면 목록으로, 그 밖(홈 등)은 홈으로. 상세 ↔ 예약 사이를 오가도 처음 들어온 곳을 기억한다.
const FROM_KEY = 'nchalo.detailFrom';
let curPath = location.hash.replace(/^#/, '') || '/';
function rememberFrom(prev, next) {
  if (!/^\/package\//.test(next) || /^\/(?:package|book)\//.test(prev)) return;
  const from = /^\/(?:concierge|chat)$/.test(prev) ? 'chat' : /^\/packages$/.test(prev) ? 'packages' : 'start';
  try { sessionStorage.setItem(FROM_KEY, from); } catch (_) { /* ignore */ }
}
function detailBack() {
  let from = '';
  try { from = sessionStorage.getItem(FROM_KEY) || ''; } catch (_) { /* ignore */ }
  if (from === 'chat') return { href: '#/concierge', label: tt('대화로 돌아가기', 'Back to chat') };
  if (from === 'packages') return { href: '#/packages', label: tt('코스 고르기로', 'Back to routes') };
  return { href: '#/start', label: tt('홈으로', 'Back to home') };
}

// 위쪽 공통 바의 뒤로 가기: 화면이 따로 뒤로 가기 단추를 두지 않고 이 한 곳만 쓴다(휴대폰·PC 모두 44px).
const backBtn = document.querySelector('.topbar [data-role="topback"]');
function markBack(r) {
  if (!backBtn) return;
  const b = r.back ? r.back(r.params) : null;
  backBtn.hidden = !b;
  backBtn.classList.toggle('tb-phone', !!(b && b.phoneOnly));
  if (!b) return;
  backBtn.href = b.href;
  backBtn.setAttribute('aria-label', b.label);
  backBtn.dataset.history = b.history ? '1' : '';
}
// 앱 안에서 몇 걸음 왔는지 기록(사용성 시험 N14): history.length 는 새 탭의 빈 페이지·다른 사이트도 세어서,
// 첫 화면에서 뒤로를 누르면 앱 밖(빈 탭)으로 나갔다. 앱 안의 앞 화면이 있을 때만 history.back(), 아니면 정해 둔 href 로 간다.
// 새 항목(push)이면 history.length 가 늘고, location.replace 면 그대로다: 늘었을 때만 한 걸음 더 들어온 것으로 센다.
let navIdx = 0;
let navLen = history.length;
function trackNav(first = false) {
  const st = history.state;
  if (st && typeof st.ncIdx === 'number') { navIdx = st.ncIdx; navLen = history.length; return; }
  if (!first && history.length > navLen) navIdx += 1;
  navLen = history.length;
  try { history.replaceState({ ...(st || {}), ncIdx: navIdx }, ''); } catch (_) { /* sandboxed */ }
}
trackNav(true);
setTimeout(() => document.documentElement.classList.remove('onb-boot'), 8000); // 무슨 일이 있어도 8초 뒤엔 가림을 푼다
window.addEventListener('hashchange', trackNav);
backBtn?.addEventListener('click', (e) => {
  if (backBtn.dataset.history === '1' && navIdx > 0) { e.preventDefault(); history.back(); }
});

function markNav(nav, tab = nav) {
  document.querySelectorAll('[data-route]').forEach((a) => {
    if (a.dataset.route === tab) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
}
// 화면 바깥(위 막대·아래 탭·여백)은 새 화면을 그리는 순간에 바꾼다. 불러오는 동안 먼저 바꾸면 아직 떠 있는 옛 화면이 한 번 깨져 보인다.
function applyChrome(r, keepFocus) {
  document.body.dataset.route = r.nav;
  document.body.classList.toggle('wide', !!r.wide);
  document.body.classList.toggle('staged', !!r.stage);
  if (!keepFocus) window.scrollTo(0, 0);
}

// 단계 화면(코스 고르기)의 위 바: 휴대폰은 [←] 제목 / 요청 요약, PC는 왼쪽 메뉴라 화면 안 제목만 쓴다(css/flow-step.css).
const stepEl = document.querySelector('.topbar [data-role="step"]');
let stepNow = null; // 지금 화면의 단계 정보를 다시 만드는 함수(인원을 바꿔 다시 계산하면 요약도 바뀐다)
window.addEventListener('nchalo:state', () => { if (stepNow) markStep(stepNow()); });
function markStep(info) {
  document.body.classList.toggle('has-step', !!info);
  if (!stepEl) return;
  stepEl.hidden = !info;
  if (!info) return;
  stepEl.querySelector('.tb-step-t').textContent = info.title;
  const sub = stepEl.querySelector('.tb-step-s');
  sub.textContent = info.sub || '';
  sub.hidden = !info.sub;
}

// 배포 뒤(#746): 열려 있던 페이지는 옛 빌드 주소(/b/<옛 해시>/)의 화면 파일을 부르다 실패한다.
// 그때는 오류 대신 '새 버전으로 바꾸는 중'을 보이고, 서버가 응답하면(배포 중 502 가 끝나면) 새 빌드로 새로 고침한다.
// 30초 안에 또 실패하면 무한 새로 고침을 막으려고 평소 오류 칸을 보인다.
const STALE_BUILD = /dynamically imported module|Importing a module script failed|error loading dynamically/i;
function reloadWhenUp() {
  let last = 0;
  try { last = Number(sessionStorage.getItem('nchalo.reload.at')) || 0; } catch (_) { /* ignore */ }
  if (Date.now() - last < 30000) { errorBlock(view, new Error(tt('새 버전을 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요.', 'Could not load the new version. Please try again shortly.')), () => location.reload()); return; }
  view.innerHTML = `<div class="state-empty" role="status"><p>${esc(tt('새 버전으로 바꾸는 중이에요. 잠시만 기다려 주세요.', 'Switching to the new version. One moment.'))}</p></div>`;
  let n = 0;
  const tick = () => fetch('/api/health', { cache: 'no-store', credentials: 'same-origin' }).then((r) => {
    if (!r.ok) throw new Error(String(r.status));
    try { sessionStorage.setItem('nchalo.reload.at', String(Date.now())); } catch (_) { /* ignore */ }
    location.reload();
  }).catch(() => { n += 1; if (n < 100) setTimeout(tick, 3000); });
  tick();
}

// 흰 화면 막기(#752): 화면 코드가 데이터를 기다리는 동안 내용이 비어 있으면(예: 결제 이어 하기가 예약 목록을 받는 동안)
// 0.4초 뒤 불러오는 중 표시를 얹고, 그리기가 끝나고 1.5초 뒤에도 비어 있으면 다시 시도 안내를 보인다.
function viewBlank() {
  if (view.querySelector('img, svg, canvas, iframe, video, .sk, .leaflet-container, [data-role="map"], .route-wait')) return false;
  return !(view.innerText || '').trim();
}
function showWait() {
  if (!viewBlank()) return;
  const w = document.createElement('div');
  w.className = 'route-wait state-empty';
  w.setAttribute('role', 'status');
  w.innerHTML = `<span class="sk sk-line" style="width:60%" aria-hidden="true"></span><span class="sk sk-line" style="width:40%" aria-hidden="true"></span><span class="sr-only">${esc(tt('불러오는 중', 'Loading'))}</span>`;
  view.appendChild(w);
}

async function route({ keepFocus = false } = {}) {
  // 청중 첫 화면(#/start, 맨 처음 /)만 로그인을 거친다. 딥링크·콘솔·체크인은 막지 않는다.
  if (/^#?\/?(?:start)?$/.test(location.hash) && needsLogin()) { location.replace('#/login'); return; }
  const my = ++token;
  const path = location.hash.replace(/^#/, '') || '/';
  if (!/^\/?(?:start)?$/.test(path)) document.documentElement.classList.remove('onb-boot'); // 홈이 아니면 가림을 풀어 둔다(로그인으로 보낼 때 등)
  if (path !== curPath) { rememberFrom(curPath, path); curPath = path; }
  const r = match(location.hash);
  markNav(r.nav, r.tab);
  markBack(r);
  stepNow = null;
  markStep(null);
  // 옛 화면은 새 화면이 준비될 때까지 그대로 둔다(정리·바깥 바꾸기를 불러온 뒤로 미룸): 빈 칸·지도 날아감이 보이지 않게
  const leave = () => {
    if (typeof cleanup === 'function') { try { cleanup(); } catch (e) { console.warn(e); } }
    cleanup = null;
    applyChrome(r, keepFocus);
  };
  view.setAttribute('aria-busy', 'true');
  try {
    const [mod] = await Promise.all([
      r.load(),
      r.libs ? ensureLibs(r.libs) : null,
      ...(r.css || []).map((href) => loadStyle(href)),
    ]);
    if (my !== token) return;
    if (r.libs && r.libs.includes('leaflet')) await useMapMode(); // 카카오(기본) 또는 Leaflet: window.L 을 고른다
    if (my !== token) return;
    leave();
    if (r.step) { stepNow = () => r.step(); markStep(stepNow()); }
    const waitT = setTimeout(() => { if (my === token) showWait(); }, 400);
    let c;
    try { c = await mod.render(view, { params: r.params }); } finally { clearTimeout(waitT); view.querySelectorAll('.route-wait').forEach((x) => x.remove()); }
    if (my === token) cleanup = c; else if (typeof c === 'function') c();
    if (my === token) {
      setTimeout(() => {
        if (my !== token) return;
        if (viewBlank()) errorBlock(view, new Error(tt('화면을 불러오지 못했어요.', 'Could not load this screen.')), route);
      }, 1500);
    }
  } catch (err) {
    console.error(err);
    document.documentElement.classList.remove('onb-boot'); // 오류 안내는 가리지 않는다
    if (my === token && STALE_BUILD.test(String(err && err.message))) { leave(); reloadWhenUp(); return; }
    if (my === token) { leave(); errorBlock(view, err, route); }
  }
  if (my === token) {
    view.removeAttribute('aria-busy');
    if (!keepFocus) { // 화면이 바뀔 때만: 200ms 페이드와 4px 올라옴(언어 전환 같은 다시 그리기는 제외)
      view.classList.remove('view-in');
      void view.offsetWidth;
      view.classList.add('view-in');
    }
    syncTitle();
    // move focus to the new screen for keyboard and screen-reader users (not on the first load)
    // (a theme or language switch redraws the screen but leaves focus on the control the reader just used)
    if (!firstRender && !keepFocus && !view.contains(document.activeElement)) view.focus({ preventScroll: true });
    firstRender = false;
    tour.maybeShow(path);
    prewarm();
  }
}

// 홈 같은 첫 화면이 그려지고 한가해지면 AI 상담 화면(코드·CSS·그림)을 미리 받아 둔다. 누르는 순간에는 불러올 것이 없어 바로 뜬다.
let warmed = false;
function prewarm() {
  if (warmed) return;
  warmed = true;
  const go = () => {
    loadStyle('css/chat.css');
    import('./views/concierge.js').then((m) => { if (m.prewarm) m.prewarm(); }).catch(() => { warmed = false; });
  };
  if (window.requestIdleCallback) requestIdleCallback(go, { timeout: 1500 }); else setTimeout(go, 1000);
}
// 한가해지기 전에 누르려는 손가락이 닿으면 그 순간 받기 시작한다(누르는 사이의 0.1초도 번다)
document.addEventListener('pointerdown', (e) => {
  if (!warmed && e.target.closest && e.target.closest('a[href="#/concierge"], .bp-go')) { warmed = true; loadStyle('css/chat.css'); import('./views/concierge.js').then((m) => { if (m.prewarm) m.prewarm(); }).catch(() => { warmed = false; }); }
}, { passive: true, capture: true });

function shell() {
  applyI18n(document);
  renderSide();
  document.querySelectorAll('[data-role="mock-flag"]').forEach((el) => {
    el.hidden = !MOCK;
    el.href = mockHref(false);
    el.title = t('common.useReal');
  });
}

// ------------------------------------------------------------------ theme: light only (no dark mode)
try { localStorage.removeItem('nchalo.theme'); } catch (_) { /* private mode */ }
delete document.documentElement.dataset.theme;
function syncTheme() {}

// ------------------------------------------------------------------ menu sheet
function menuBody() {
  const en = getLang() === 'en';
  const radio = (name, value, label, checked, lang) => `<label><input type="radio" name="${name}" value="${value}" ${checked ? 'checked' : ''}><span${lang ? ` lang="${lang}"` : ''}>${esc(label)}</span></label>`;
  return `
    <ul class="rows rows-flush">
      <li><button type="button" class="row row-taste" data-role="taste"><span class="row-ico">${ICON.chat}</span><span class="row-text"><span class="row-title">${esc(en ? 'Change my taste' : '내 취향 바꾸기')}</span></span>${tasteSummary() ? `<span class="row-val">${esc(tasteSummary())}</span>` : ''}${ICON.chevR}</button></li>
      <li><button type="button" class="row" data-role="tour"><span class="row-ico">${ICON.info}</span><span class="row-text"><span class="row-title">사용법 다시 보기</span></span>${ICON.chevR}</button></li>
      <li><a class="row" href="#/partners" data-go><span class="row-ico">${ICON.ticket}</span><span class="row-text"><span class="row-title">${esc(en ? 'Partners & perks' : '제휴·혜택')}</span></span>${ICON.chevR}</a></li>
      <li><a class="row" href="#/how" data-go><span class="row-ico">${ICON.coin}</span><span class="row-text"><span class="row-title">${esc(tt('어떻게 더 싸지나요', 'Why it costs less'))}</span></span>${ICON.chevR}</a></li>
      <li><a class="row" href="#/sources" data-go><span class="row-ico">${ICON.db}</span><span class="row-text"><span class="row-title">${esc(t('nav.sources'))}</span></span>${ICON.chevR}</a></li>
    </ul>
    ${getAuth() ? `<ul class="rows rows-flush"><li><button type="button" class="row" data-logout><span class="row-ico">${ICON.logout}</span><span class="row-text"><span class="row-title">${esc(tt('로그아웃', 'Log out'))}</span></span>${ICON.chevR}</button></li></ul>` : ''}`;
}
// PC 왼쪽 메뉴 아래 묶음: 시트와 같은 항목(≡ 버튼은 PC에서 없앴다)
function sideRow(href, ico, label, attr = '') {
  return href ? `<a class="side-row" href="${href}">${ico}<span>${esc(label)}</span></a>` : `<button type="button" class="side-row" ${attr}>${ico}<span>${esc(label)}</span></button>`;
}
function renderSide() {
  const host = document.querySelector('[data-role="side-more"]');
  if (!host) return;
  const en = getLang() === 'en';
  host.innerHTML = sideRow('', ICON.chat, en ? 'Change my taste' : '내 취향 바꾸기', 'data-side="taste"')
    + sideRow('', ICON.info, '사용법 다시 보기', 'data-side="tour"')
    + sideRow('#/partners', ICON.ticket, en ? 'Partners & perks' : '제휴·혜택')
    + sideRow('#/how', ICON.coin, tt('어떻게 더 싸지나요', 'Why it costs less'))
    + sideRow('#/sources', ICON.db, tt('N차로가 쓰는 데이터', 'The data behind N-charo'))
    + (getAuth() ? sideRow('', '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4M10 16l4-4-4-4M14 12H4"/></svg>', tt('로그아웃', 'Log out'), 'data-side="logout"') : '');
  host.querySelectorAll('.side-row').forEach((a) => {
    const href = a.getAttribute('href');
    if (href) a.toggleAttribute('aria-current', location.hash.startsWith(href)) ;
  });
  host.querySelector('[data-side="taste"]')?.addEventListener('click', openTaste);
  host.querySelector('[data-side="tour"]')?.addEventListener('click', () => tour.replay(curPath));
  host.querySelector('[data-side="logout"]')?.addEventListener('click', () => logout());
}
async function openTaste() {
  const { runOnboarding } = await import('./views/onboard.js');
  const r = await runOnboarding({ taste: true }, { single: true });
  if (r && r.done && r.taste) window.dispatchEvent(new CustomEvent('nchalo:taste'));
}
function wireMenu(dlg) {
  dlg.querySelectorAll('input[name="m-lang"]').forEach((r) => r.addEventListener('change', () => setLang(r.value)));
  dlg.querySelector('[data-logout]')?.addEventListener('click', () => { dlg._noReturn = true; dlg.close(); logout(); });
  dlg.querySelectorAll('[data-go]').forEach((a) => a.addEventListener('click', () => { dlg._noReturn = true; dlg.close(); }));
  // 내 취향 바꾸기(249:71): 설문만 1/1로 연다. 바꾸면 지금 목록 화면이 같은 요청으로 다시 찾는다(packages.js 가 nchalo:taste 를 듣는다)
  dlg.querySelector('[data-role="taste"]')?.addEventListener('click', async () => {
    dlg._noReturn = true; dlg.close();
    await openTaste();
  });
  dlg.querySelector('[data-role="tour"]')?.addEventListener('click', () => {
    dlg._noReturn = true;
    dlg.addEventListener('close', () => tour.replay(curPath), { once: true });
    dlg.close();
  });
}
function openMenu() {
  const dlg = openSheet({ key: 'menu', title: t('menu.title'), body: menuBody() });
  wireMenu(dlg);
}
function refreshMenu() {
  const dlg = document.querySelector('dialog.sheet[data-key="menu"]');
  if (!dlg || !dlg.open) return;
  const body = dlg.querySelector('.sheet-body');
  const focusedName = document.activeElement && document.activeElement.name;
  body.innerHTML = menuBody();
  dlg.querySelector(`#sheet-h-menu`).textContent = t('menu.title');
  body.setAttribute('aria-label', t('menu.title'));
  dlg.querySelector('[data-close]').setAttribute('aria-label', t('common.close'));
  wireMenu(dlg);
  if (focusedName) dlg.querySelector(`input[name="${focusedName}"]:checked`)?.focus();
}
document.querySelectorAll('[data-role="menu"]').forEach((b) => b.addEventListener('click', openMenu));

onLang(() => { shell(); syncTheme(); refreshMenu(); route({ keepFocus: true }); });
window.addEventListener('hashchange', () => { shell(); route(); });

shell();
syncTheme();
route();
// anonymous session cookie for bookings (contracts/api.md); a failure here must not block the screen
import('./booking.js').then((m) => m.ensureSession()).catch(() => {});

// hairline under the phone top bar once the page scrolls
const topbar = document.querySelector('.topbar');
if (topbar) {
  const onScroll = () => topbar.classList.toggle('scrolled', window.scrollY > 4);
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();
}

// In live mode, say early (once, quietly) if the API is not up yet.
// 운영에서 502·503 은 대개 배포 중 1~2분이다(#744): 손님에게 상태 코드·목 데이터 링크 대신 '잠시 업데이트 중'을 보이고,
// 5초마다 다시 확인해 서버가 돌아오면 안내를 지우고 지금 화면을 다시 그린다. 로컬 개발에서만 목 데이터 링크를 남긴다.
if (!MOCK) {
  const local = /^(localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname);
  let bar = null;
  let tries = 0;
  const check = () => api.get('/api/health').then(() => {
    if (bar) { bar.remove(); bar = null; route(); }
  }, (err) => {
    if (!bar) {
      bar = document.createElement('div');
      bar.className = 'notice notice-global';
      bar.setAttribute('role', 'status');
      bar.innerHTML = `<p>${esc(tt('잠시 서버를 업데이트하고 있어요. 곧 저절로 다시 연결돼요.', 'We are updating the server. It will reconnect by itself shortly.'))}${local ? ` (${esc(String(err.status || err.kind))}) <a href="${mockHref(true)}">${t('common.useMock')}</a>` : ''}</p>`;
      const slot = document.querySelector('[data-role="global-notice"]');
      if (slot) slot.appendChild(bar);
    }
    tries += 1;
    if (tries < 120) setTimeout(check, 5000); // 최대 10분
  });
  check();
}
