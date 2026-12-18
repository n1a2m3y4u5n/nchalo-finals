// 대중교통 경로를 직접 못 구했을 때(근사·자체 계산) 카카오맵·네이버 지도의 대중교통 길찾기를 새 탭으로 연다(#433).
// 사용자가 누를 때만 열린다. 출발·도착은 구간의 두 끝 좌표이고, 집은 주소 대신 "집"으로 적는다.
import { tt } from './i18n.js';
import { esc } from './format.js';

const ok = (p) => p && Number.isFinite(Number(p.lat)) && Number.isFinite(Number(p.lng));
const nm = (p, d) => String((p && p.name) || d || '').trim().slice(0, 40) || d;

/** 카카오맵 대중교통: link/by/traffic/<출발>,<lat>,<lng>/<도착>,<lat>,<lng> */
export function kakaoTransitUrl(a, b) {
  const f = (p) => `${encodeURIComponent(nm(p, '출발'))},${Number(p.lat)},${Number(p.lng)}`;
  return `https://map.kakao.com/link/by/traffic/${f(a)}/${f({ ...b, name: nm(b, '도착') })}`;
}

/** 네이버 지도(웹) 대중교통: p/directions/<lng>,<lat>,<이름>,,/<lng>,<lat>,<이름>,,/-/transit */
export function naverTransitUrl(a, b) {
  const f = (p, d) => `${Number(p.lng)},${Number(p.lat)},${encodeURIComponent(nm(p, d))},,`;
  return `https://map.naver.com/p/directions/${f(a, '출발')}/${f(b, '도착')}/-/transit`;
}

/** 작은 글 링크 두 개. a·b = {name, lat, lng}. 좌표가 없으면 ''. note 가 있으면 한 줄 안내를 위에 붙인다. */
export function extMapsHTML(a, b, note = '') {
  if (!ok(a) || !ok(b)) return '';
  return `<div class="xm">${note ? `<p class="xm-note">${esc(note)}</p>` : ''}<p class="xm-links">`
    + `<a href="${esc(kakaoTransitUrl(a, b))}" target="_blank" rel="noopener noreferrer">${esc(tt('카카오맵에서 대중교통 길 보기', 'Transit directions on Kakao Map'))}</a>`
    + `<a href="${esc(naverTransitUrl(a, b))}" target="_blank" rel="noopener noreferrer">${esc(tt('네이버 지도로 보기', 'View on Naver Map'))}</a></p></div>`;
}

/** 추정 경로 안내 한 줄. source: 'local'(자체 계산) | 그 밖(근사). */
export const estimateNote = (source) => (source === 'local' ? tt('버스 구간은 추정이에요', 'Bus legs are estimated') : tt('경로 시간은 추정이에요', 'Route times are estimated'));
