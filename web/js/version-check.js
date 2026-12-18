// 열어 둔 탭이 옛 빌드로 남지 않게 한다. 3분마다(탭이 보일 때)·다시 보일 때 '/'를 no-store로 받아 /b/<빌드>/ 를 비교하고,
// 달라졌으면 다음 화면 이동(hashchange)에서 새로 고친다. 결제(#/book)·입력 중·이동 중 화면에서는 떠난 뒤로 미룬다.
// 새 빌드를 찾은 뒤 한 화면에 10분 넘게 머물면 맨 위에 '새 버전이 있어요 · 새로고침' 한 줄만 보인다. 실패는 조용히 넘긴다.
const BUILD_RE = /\/b\/([A-Za-z0-9_-]+)\//;
export const POLL_MS = 3 * 60 * 1000;
export const NOTICE_MS = 10 * 60 * 1000;
const TIMEOUT_MS = 5000;

export function buildOf(text) { const m = BUILD_RE.exec(String(text || '')); return m ? m[1] : null; }

/** 지금 새로 고치면 안 되는 화면인가: 결제, 입력 중, 이동 중(미리보기 제외). */
export function isBusy(hash, doc, dirty) {
  if (/^#\/book(\/|$)/.test(hash || '')) return true;
  if (dirty) return true;
  return !!doc?.querySelector?.('.wk.mv:not(.is-preview)');
}

/** 새 빌드를 찾으면 열린 화면의 CSS 를 새로고침 없이 새 빌드 것으로 바꾼다(12-19: 대화·결제 화면에 오래 머물면 화면 고친 게 안 보였다).
 *  새 link 를 먼저 붙이고 다 받은 뒤 옛 link 를 뗀다(깜빡임 없이). 바꾼 개수를 돌려준다. */
export function swapStyles(doc, cur, next) {
  let n = 0;
  doc?.querySelectorAll?.('link[rel="stylesheet"]').forEach((old) => {
    const href = old.href || old.getAttribute('href') || '';   // 상대 경로(css/chat.css)도 base(/b/<빌드>/)로 푼 주소
    if (!href.includes(`/b/${cur}/`)) return;
    const nu = old.cloneNode();
    nu.setAttribute('href', href.split(`/b/${cur}/`).join(`/b/${next}/`));
    nu.addEventListener('load', () => old.remove(), { once: true });
    nu.addEventListener('error', () => nu.remove(), { once: true });
    old.after(nu);
    n += 1;
  });
  return n;
}

export function startVersionCheck(env = {}) {
  const win = env.win || window, doc = env.doc || document;
  const fetchFn = env.fetch || ((u, o) => fetch(u, o));
  const reload = env.reload || (() => win.location.reload());
  const cur = env.current !== undefined ? env.current : buildOf(import.meta.url);
  if (!cur) return null; // 빌드 경로로 받은 화면이 아니면(개발 서버 등) 끈다
  const st = { stale: false, dirty: false, since: 0, notice: null, busy: false };
  const hash = () => win.location.hash || '';

  async function check() {
    if (st.stale || st.busy || doc.visibilityState !== 'visible') return;
    st.busy = true;
    const ctl = typeof AbortController === 'function' ? new AbortController() : null;
    const timer = setTimeout(() => ctl?.abort(), TIMEOUT_MS);
    try {
      const r = await fetchFn('/', { cache: 'no-store', signal: ctl?.signal });
      if (!r.ok) return;
      const next = buildOf(await r.text());
      if (next && next !== cur) { st.stale = true; st.since = Date.now(); swapStyles(doc, cur, next); armNotice(); }
    } catch { /* 조용히 넘긴다 */ } finally { clearTimeout(timer); st.busy = false; }
  }

  function armNotice() {
    st.notice = setTimeout(showNotice, NOTICE_MS);
  }
  function showNotice() {
    if (!st.stale || doc.getElementById('ver-notice')) return;
    const b = doc.createElement('button');
    b.id = 'ver-notice'; b.type = 'button'; b.textContent = '새 버전이 있어요 · 새로고침';
    b.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:2147483000;margin:0;padding:10px 16px;border:0;background:transparent;font:inherit;font-size:15px;line-height:1.4;text-align:center;color:inherit;text-decoration:underline;cursor:pointer';
    b.addEventListener('click', () => reload());
    doc.body.prepend(b);
  }

  // main.js 의 hashchange 보다 먼저 등록되어야 하므로 이 모듈은 main.js 맨 위에서 가져온다.
  win.addEventListener('hashchange', () => {
    const wasDirty = st.dirty; st.dirty = false;
    if (!st.stale) return;
    if (isBusy(hash(), doc, false)) { st.dirty = wasDirty; return; }
    if (wasDirty) return; // 입력하던 화면을 떠나는 이동은 건너뛰고 다음 이동에서
    // 이동 중 화면을 떠나는 순간은 옛 화면이 아직 남아 있으므로 위 isBusy 가 막는다. 새 화면이 결제·이동 중이 아니면 새로 고친다.
    reload();
  });
  doc.addEventListener('input', (e) => { if (e.target?.matches?.('input,textarea,select')) st.dirty = true; }, true);
  doc.addEventListener('visibilitychange', () => { if (doc.visibilityState === 'visible') check(); });
  const iv = setInterval(check, env.pollMs || POLL_MS);
  return { st, check, showNotice, stop() { clearInterval(iv); clearTimeout(st.notice); } };
}

if (typeof window !== 'undefined' && !globalThis.__VC_NO_AUTOSTART__) startVersionCheck();
