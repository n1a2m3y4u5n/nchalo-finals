// 로그인 화면 왼쪽(PC 900px 이상): 홍대·연남의 패키지 경로 여러 개를 홈 지도와 같은 바탕·선·핀으로 그린 정지 장면.
// 지금은 그 장면을 찍은 이미지 한 장만 띄운다(12-19). 경로 원본은 assets/login-routes.json(tools/build_login_routes.py).
import { routeColor } from './routes-map.js';

/** i번째 경로 색: 0번은 홈의 고른 동선 파랑, 나머지는 홈의 다른 동선 색(2~8번)을 돌려 쓴다(파랑이 다시 나오지 않게). */
export function loginRouteColor(i) {
  return i === 0 ? routeColor(1) : routeColor(2 + ((i - 1) % 7));
}

/** 같은 자리(화면에서 minPx 안)에 겹친 핀은 앞의 것 하나만 남긴다. pts: [{x, y}], 돌려주는 값: 남길지 여부 배열. */
export function keepPins(pts, minPx = 30) {
  const kept = [];
  return pts.map((p) => {
    const dup = kept.some((q) => Math.hypot(q.x - p.x, q.y - p.y) < minPx);
    if (!dup) kept.push(p);
    return !dup;
  });
}

/**
 * .lg-art 안에 미리 찍어 둔 지도 이미지(assets/login-map.webp)를 붙인다(12-19: 지도·경로를 그때 그리면 로딩이 너무 길다).
 * 이미지는 운영 화면의 이 장면(카카오 바탕 + login-routes.json 경로·핀)을 1600×1800 으로 찍은 것이다.
 * PC 배치(왼쪽 영역이 보일 때)에서만 붙이고, 휴대폰 배치에서는 아무것도 하지 않는다. 돌려주는 함수를 부르면 정리한다.
 */
export const LOGIN_MAP_IMG = 'assets/login-map.webp';
export function mountLoginMap(artEl) {
  if (!artEl || typeof window === 'undefined') return () => {};
  const mq = window.matchMedia('(min-width: 900px)');
  let img = null;
  const build = () => {
    if (img || !mq.matches) return;
    img = document.createElement('img');
    img.className = 'lg-mapimg';
    img.src = LOGIN_MAP_IMG;
    img.alt = '';
    img.decoding = 'async';
    img.setAttribute('fetchpriority', 'high');
    artEl.prepend(img);
  };
  const onMq = () => { if (mq.matches) build(); };
  mq.addEventListener('change', onMq);
  build();
  return () => {
    mq.removeEventListener('change', onMq);
    if (img) img.remove();
    img = null;
  };
}
