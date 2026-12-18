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
