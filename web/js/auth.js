// 시연용 로그인 상태. 실제 인증은 없다: localStorage nchalo.auth.v1 = { kind: 'demo', name, at } 하나만 기억한다.
// 청중 첫 화면(#/start, 맨 처음 /)만 이 값을 본다. 딥링크·체크인·콘솔·출처 화면은 막지 않는다.
export const AUTH_KEY = 'nchalo.auth.v1';
export const DEMO_NAME = '데모 사용자';

export function getAuth() {
  try {
    const a = JSON.parse(localStorage.getItem(AUTH_KEY));
    return a && a.kind === 'demo' ? a : null;
  } catch (_) { return null; }
}
export function setAuth() {
  const a = { kind: 'demo', name: DEMO_NAME, at: new Date().toISOString() };
  try { localStorage.setItem(AUTH_KEY, JSON.stringify(a)); } catch (_) { /* private mode: 이번 방문만 */ }
  return a;
}
export function clearAuth() { try { localStorage.removeItem(AUTH_KEY); } catch (_) { /* ignore */ } }

/** 시연 진행자용 건너뛰기: 주소에 ?nologin=1 이 있으면 데모 계정으로 바로 들어간 것으로 친다. */
function skipRequested() {
  try { return new URLSearchParams(location.search).has('nologin'); } catch (_) { return false; }
}
/** 청중 첫 화면에 들어가기 전에 로그인 화면을 거쳐야 하는가. */
export function needsLogin() {
  if (getAuth()) return false;
  if (skipRequested()) { setAuth(); return false; }
  return true;
}

// ---------------------------------------------------------------- 데모를 처음부터(#demo-fresh)
// 데모로 들어올 때와 로그아웃할 때 이 기기의 앱 기록(취향 설문, 집, 고르던 코스, 대화, 별명 등)을 지운다.
// 남기는 것: 기기 설정(언어 nchalo.lang, 지도 nc.map·nc.basemap)과 거점·정책 콘솔이 쓰는 값(nchalo.console.*, nchalo.shop.next).
// nchalo.visit(이번 탭 방문 표시, fresh-visit.js)도 남긴다: 지우면 데모로 들어가며 다시 읽을 때 '새 방문'으로 보고 로그인을 다시 물었다
const KEEP = /^(?:nchalo\.lang|nchalo\.console\.|nchalo\.shop\.next|nchalo\.visit$|nc\.)/;
const APP = /^(?:nchalo[.-]|nc_idem_)/;

function wipe(store) {
  try {
    const ks = [];
    for (let i = 0; i < store.length; i += 1) ks.push(store.key(i));
    ks.filter((k) => k && APP.test(k) && !KEEP.test(k)).forEach((k) => store.removeItem(k));
  } catch (_) { /* storage blocked */ }
}
/** 이 기기의 앱 기록을 지운다(기기 설정은 남긴다). 메모리 상태는 다시 불러와야 지워진다. */
export function resetAppData() { wipe(localStorage); wipe(sessionStorage); }

/** 해시만 바꾸고 페이지를 다시 읽는다: 모듈이 들고 있던 메모리 상태(코스·세션 약속 등)까지 비운다. */
export function reloadTo(hash) {
  try {
    const q = new URLSearchParams(location.search);
    q.delete('nologin'); // 로그아웃 뒤 바로 다시 들어가지 않게
    const qs = q.toString();
    history.replaceState(null, '', `${location.pathname}${qs ? `?${qs}` : ''}${hash}`);
  } catch (_) { location.hash = hash; }
  location.reload();
}

/** 로그인 화면 "데모로 둘러보기": 서버에서 새 데모 관객 세션을 받고(예약·취향이 비어 있다) 앱 기록을 지운 뒤 첫 진입부터 시작한다. */
export async function startFreshDemo() {
  resetAppData();
  try {
    await fetch('/api/demo/user', { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' }, body: '{}' });
  } catch (_) { /* 서버가 없어도(목 모드) 기기 기록은 이미 비웠다 */ }
  setAuth();
  reloadTo('#/start');
}

/** 로그인 화면에서 들어가기(#739): 이 기기가 전에 쓰던 계정이 있으면(다시 접속) 같은 세션으로 이어서 들어가고,
 *  없으면(처음·로그아웃 뒤) 새 데모 계정으로 시작한다. */
export function enterAccount() {
  let prev = null;
  try { prev = localStorage.getItem('nchalo.auth.prev'); localStorage.removeItem('nchalo.auth.prev'); } catch (_) { /* storage blocked */ }
  if (!prev) { startFreshDemo(); return; }
  setAuth();
  reloadTo('#/start');
}

/** 로그아웃: 앱 기록을 지우고 로그인 화면으로 돌아간다. */
export function logout() {
  clearAuth();
  resetAppData();
  reloadTo('#/login');
}
