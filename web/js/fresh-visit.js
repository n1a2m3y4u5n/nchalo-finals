// 다시 접속하면 처음처럼(#726): 새 탭·앱을 다시 열면(sessionStorage 표시가 없으면) 이 기기에 남은 것 중
// 계정(로그인)·언어·화면 설정과 '예약한 것'(진행 기록·픽업·킥보드·이 기기 예약)만 두고 나머지(집·취향·최근 본 것·고친 코스·닉네임 등)를 지운다.
// 집을 안 정한(마곡 예시) 홈 예시 동선(nchalo.home.routes.v4:magok:…)은 누구나 받는 공개 동선이라 둔다: 다시 들어오면 지도에 바로 그린다.
// 정한 집으로 받은 동선은 귀갓길이 담겨 있어 집과 함께 지운다.
// 예약 자체는 서버(세션 쿠키)에 있어서 그대로다. 같은 탭에서 새로 고침은 지우지 않는다.
// 다시 접속할 때마다 로그인 화면을 거친다(#739): 로그인 표시(nchalo.auth.v1)는 nchalo.auth.prev 로 옮겨 두고,
// 로그인 화면에서 들어가면 같은 계정(세션)으로 이어서 예약이 그대로 보인다. 로그아웃하면 둘 다 지운다.
const FLAG = 'nchalo.visit';
const AUTH = 'nchalo.auth.v1';
const PREV = 'nchalo.auth.prev';
const KEEP = [
  /^nchalo\.auth\.prev$/, /^nchalo\.lang$/, /^nchalo\.theme$/, /^nc\.basemap$/, /^nc\.home\.sheet$/, /^nc\.tour\.v1$/,
  /^nchalo\.move\.v1\./, /^nchalo\.fake\.v1$/, /^nchalo\.home\.routes\.v4:magok:/, /^nchalo\.console\./, /^nchalo\.partner\.apply\.v1$/,
];
const BY_BOOKING = ['nchalo.pickup.v1', 'nchalo.ride.v1']; // 예약 id 로 묶인 것: 예약 전('pkg:…') 것만 지운다

export function freshVisit(ls = globalThis.localStorage, ss = globalThis.sessionStorage) {
  try {
    if (!ls || !ss || ss.getItem(FLAG)) return false;
    ss.setItem(FLAG, '1');
    const auth = ls.getItem(AUTH);
    if (auth) { ls.setItem(PREV, auth); ls.removeItem(AUTH); }
    const keys = [];
    for (let i = 0; i < ls.length; i += 1) keys.push(ls.key(i));
    keys.forEach((k) => {
      if (!k || !/^(nchalo|nc)[.:_-]/.test(k)) return;
      if (BY_BOOKING.includes(k)) {
        try {
          const o = JSON.parse(ls.getItem(k) || '{}') || {};
          Object.keys(o).forEach((id) => { if (!/^b_/.test(id)) delete o[id]; });
          ls.setItem(k, JSON.stringify(o));
        } catch (_) { ls.removeItem(k); }
        return;
      }
      if (!KEEP.some((re) => re.test(k))) ls.removeItem(k);
    });
    return true;
  } catch (_) { return false; }
}

freshVisit();
