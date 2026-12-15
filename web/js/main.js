// Hash router and shell wiring. Views are ES modules loaded on first visit; Leaflet and Chart.js are
// loaded only for the routes that draw maps or charts. #/dashboard stays the policy console (W2).
// v3 shell: one top bar (phone 56px, desktop 64px with the four sections inline), a 4-tab bar on phones,
// and a menu sheet for data sources, theme, language and mock mode.
import { t, getLang, setLang, onLang, applyI18n } from './i18n.js';
import { MOCK, mockHref, api } from './api.js';
import { errorBlock, ensureLibs, loadStyle, openSheet, ICON } from './ui.js';
import { esc } from './format.js';

const ROUTES = [
  { re: /^\/?(?:start)?$/, load: () => import('./views/start.js'), nav: 'start' },
  { re: /^\/how$/, load: () => import('./views/how.js'), nav: 'start' },
  { re: /^\/packages$/, load: () => import('./views/packages.js'), nav: 'packages' },
  { re: /^\/package\/(.+)$/, load: () => import('./views/detail.js'), nav: 'packages', libs: ['leaflet'] },
  { re: /^\/book\/([^/]+)(?:\/pay\/([^/]+))?$/, load: () => import('./views/book.js'), nav: 'packages' },
  { re: /^\/my(?:\/(find))?$/, load: () => import('./views/my.js'), nav: 'my' },
  { re: /^\/shop(?:\/(scan))?$/, load: () => import('./views/shop.js'), nav: 'shop' },
  { re: /^\/checkin\/(.+)$/, load: () => import('./views/shop.js').then((m) => ({ render: m.renderCheckin })), nav: 'shop' },
  { re: /^\/concierge$/, load: () => import('./views/concierge.js'), nav: 'concierge' },
  { re: /^\/run$/, load: () => import('./views/run.js'), nav: 'run', libs: ['leaflet'] },
  { re: /^\/dashboard(?:\/(.*))?$/, load: () => import('./views/dashboard.js'), nav: 'dashboard', libs: ['leaflet', 'chart'], css: ['css/console.css'], wide: true },
  { re: /^\/sources$/, load: () => import('./views/sources.js'), nav: 'sources' },
];

const view = document.getElementById('view');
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

function markNav(nav) {
  document.querySelectorAll('[data-route]').forEach((a) => {
    if (a.dataset.route === nav) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  document.body.dataset.route = nav;
}

async function route({ keepFocus = false } = {}) {
  const my = ++token;
  if (typeof cleanup === 'function') { try { cleanup(); } catch (e) { console.warn(e); } }
  cleanup = null;
  const r = match(location.hash);
  markNav(r.nav);
  document.body.classList.toggle('wide', !!r.wide);
  if (!keepFocus) window.scrollTo(0, 0);
  view.setAttribute('aria-busy', 'true');
  try {
    const [mod] = await Promise.all([
      r.load(),
      r.libs ? ensureLibs(r.libs) : null,
      ...(r.css || []).map((href) => loadStyle(href)),
    ]);
    if (my !== token) return;
    const c = await mod.render(view, { params: r.params });
    if (my === token) cleanup = c; else if (typeof c === 'function') c();
  } catch (err) {
    console.error(err);
    if (my === token) errorBlock(view, err, route);
  }
  if (my === token) {
    view.removeAttribute('aria-busy');
    const h1 = view.querySelector('h1');
    document.title = h1 ? `${h1.textContent.trim()} · N차로` : 'N차로';
    // move focus to the new screen for keyboard and screen-reader users (not on the first load)
    // (a theme or language switch redraws the screen but leaves focus on the control the reader just used)
    if (!firstRender && !keepFocus && !view.contains(document.activeElement)) view.focus({ preventScroll: true });
    firstRender = false;
  }
}

function shell() {
  applyI18n(document);
  document.querySelectorAll('[data-role="mock-flag"]').forEach((el) => {
    el.hidden = !MOCK;
    el.href = mockHref(false);
    el.title = t('common.useReal');
  });
}

// ------------------------------------------------------------------ theme: system / light / dark
// Follows the OS until the reader picks one; the choice is remembered (index.html applies it before first paint).
// Maps and charts read the theme when they draw, so the screen is drawn again.
const darkMq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
const themeChoice = () => document.documentElement.dataset.theme || 'system';
const isDarkNow = () => (document.documentElement.dataset.theme ? document.documentElement.dataset.theme === 'dark' : !!(darkMq && darkMq.matches));
function syncTheme() {
  const dark = isDarkNow();
  // the phone status bar matches the white / dark top bar
  document.querySelectorAll('meta[name="theme-color"]').forEach((m) => {
    if (!m.dataset.base) m.dataset.base = m.content;
    const forced = document.documentElement.dataset.theme;
    m.content = forced ? (dark ? '#1a1f27' : '#ffffff') : m.dataset.base;
  });
}
function setTheme(choice) {
  if (choice === 'light' || choice === 'dark') document.documentElement.dataset.theme = choice;
  else delete document.documentElement.dataset.theme;
  try {
    if (choice === 'light' || choice === 'dark') localStorage.setItem('nchalo.theme', choice); else localStorage.removeItem('nchalo.theme');
  } catch (_) { /* private mode */ }
  syncTheme();
  route({ keepFocus: true });
}
if (darkMq && darkMq.addEventListener) darkMq.addEventListener('change', () => { if (!document.documentElement.dataset.theme) { syncTheme(); route({ keepFocus: true }); } });

// ------------------------------------------------------------------ menu sheet
function menuBody() {
  const en = getLang() === 'en';
  const radio = (name, value, label, checked, lang) => `<label><input type="radio" name="${name}" value="${value}" ${checked ? 'checked' : ''}><span${lang ? ` lang="${lang}"` : ''}>${esc(label)}</span></label>`;
  const theme = themeChoice();
  return `
    <ul class="rows rows-flush">
      <li><a class="row" href="#/run" data-go><span class="row-ico">${ICON.run}</span><span class="row-text"><span class="row-title">${esc(t('nav.run'))}</span><span class="row-sub">${esc(en ? 'Night running courses and plogging' : '밤 러닝 코스와 플로깅 인증')}</span></span>${ICON.chevR}</a></li>
      <li><a class="row" href="#/shop" data-go><span class="row-ico">${ICON.store}</span><span class="row-text"><span class="row-title">${esc(en ? 'Shop check-in' : '거점 체크인')}</span><span class="row-sub">${esc(en ? 'For shop staff: sign in and scan QR' : '가게 직원용: 로그인하고 QR 스캔')}</span></span>${ICON.chevR}</a></li>
      <li><a class="row" href="#/sources" data-go><span class="row-ico">${ICON.db}</span><span class="row-text"><span class="row-title">${esc(t('nav.sources'))}</span><span class="row-sub">${esc(t('menu.sourcesSub'))}</span></span>${ICON.chevR}</a></li>
      <li><a class="row" href="${esc(mockHref(!MOCK))}"><span class="row-ico">${ICON.refresh}</span><span class="row-text"><span class="row-title">${esc(MOCK ? t('common.useReal') : t('common.useMock'))}</span><span class="row-sub">${esc(MOCK ? t('menu.realSub') : t('menu.mockSub'))}</span></span>${ICON.chevR}</a></li>
    </ul>
    <fieldset class="menu-field">
      <legend>${esc(t('menu.theme'))}</legend>
      <div class="seg">${radio('m-theme', 'system', t('menu.themeSystem'), theme === 'system')}${radio('m-theme', 'light', t('menu.themeLight'), theme === 'light')}${radio('m-theme', 'dark', t('menu.themeDark'), theme === 'dark')}</div>
    </fieldset>
    <fieldset class="menu-field">
      <legend>${esc(t('menu.lang'))}</legend>
      <div class="seg">${radio('m-lang', 'ko', '한국어', !en, 'ko')}${radio('m-lang', 'en', 'English', en, 'en')}</div>
    </fieldset>
    <p class="caption">${esc(t('common.mapCredit'))}</p>`;
}
function wireMenu(dlg) {
  dlg.querySelectorAll('input[name="m-theme"]').forEach((r) => r.addEventListener('change', () => setTheme(r.value)));
  dlg.querySelectorAll('input[name="m-lang"]').forEach((r) => r.addEventListener('change', () => setLang(r.value)));
  dlg.querySelectorAll('[data-go]').forEach((a) => a.addEventListener('click', () => { dlg._noReturn = true; dlg.close(); }));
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
if (!MOCK) {
  api.get('/api/health').catch((err) => {
    const bar = document.createElement('div');
    bar.className = 'notice notice-global';
    bar.setAttribute('role', 'status');
    bar.innerHTML = `<p>${getLang() === 'en' ? 'The API is not reachable' : 'API에 연결하지 못했어요'} (${err.status || err.kind}). <a href="${mockHref(true)}">${t('common.useMock')}</a></p>`;
    const slot = document.querySelector('[data-role="global-notice"]');
    if (slot) slot.appendChild(bar);
  });
}
