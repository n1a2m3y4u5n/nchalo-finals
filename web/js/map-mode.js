// 지도 바탕 고르기: 기본은 카카오맵, 주소에 ?map=leaflet 이면 Leaflet(localStorage nc.map 에 기억).
// 지도를 쓰는 화면에 들어가기 전에 main.js 가 부른다. 카카오가 뜨면 window.L 을 카카오 위 Leaflet 호환 층(kakao-leaflet.js)으로,
// 아니면(키 없음, SDK 4초 실패, leaflet 선택) 진짜 Leaflet 으로 둔다. 화면 코드는 바꾸지 않고 window.L 만 바뀐다.
import { kakaoWanted, kakaoReady } from './kakao-map.js';
import { makeKakaoL } from './kakao-leaflet.js';

let real = null;
let shim = null;

/** 이 화면을 카카오로 그리면 true. */
export async function useMapMode() {
  if (window.L && !window.L.__kakao) real = window.L;
  const on = kakaoWanted() && await kakaoReady().catch(() => false);
  if (on) {
    if (!shim) shim = makeKakaoL(real);
    window.L = shim;
  } else if (real) window.L = real;
  document.documentElement.classList.toggle('map-kakao', !!on);
  return !!on;
}
