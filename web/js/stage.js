// A안 "지도가 주인공": 화면 위쪽을 실제 지도(OpenStreetMap 표준 타일, 채도를 낮춤)로 채우고, 그 위에
// 시각·이름 라벨을 띄운다. 아래 내용은 지도 위로 겹쳐 올라오는 시트(.panel)에 둔다.
// 지도는 정보를 보여 주는 판이라 끌기·확대를 끈다(스크롤이 지도에 갇히지 않게).
// 실패할 때(#73): Leaflet을 못 불러오면 판을 줄이고 한 줄 안내 + 다시 불러오기, 타일만 못 불러오면 표시는 그대로 두고
// 지도 위에 한 줄 안내(인터넷이 돌아오면 타일을 다시 부른다).
import { esc } from './format.js';
import { tt } from './i18n.js';
import { leafletReady, sealMap } from './map.js';
import { addBasemap } from './basemap.js';

export const KSPO = { lat: 37.5199, lng: 127.1272, name: 'KSPO DOME' };

/** Stations around Olympic Park and Jamsil (public timetable coordinates). */
export const STATIONS = [
  { name: '한성백제역', en: 'Hanseongbaekje Stn.', lat: 37.51651, lng: 127.11615 },
  { name: '올림픽공원역', en: 'Olympic Park Stn.', lat: 37.51628, lng: 127.13069 },
  { name: '몽촌토성역', en: 'Mongchontoseong Stn.', lat: 37.51722, lng: 127.11267 },
  { name: '방이역', en: 'Bangi Stn.', lat: 37.50867, lng: 127.12614 },
  { name: '잠실역', en: 'Jamsil Stn.', lat: 37.51332, lng: 127.10013 },
];

/**
 * 그림 역할과 이름표를 지도 칸에서 지도 판(타일·선·표시)으로 옮긴다(#74). 지도 칸 전체가 그림이면 그 안의 OSM 출처
 * 링크를 화면 읽기가 읽지 못한다(axe nested-interactive). 옮기면 출처는 그림 밖 평범한 링크가 된다.
 * 화면이 나중에 지도 칸의 이름표를 바꿔도(주최사 지도: 대기 인원·체크인 수) 그림 쪽으로 옮긴다.
 */
function imageOnPane(map, el) {
  const pane = map.getPane('mapPane');
  const move = () => {
    for (const a of ['role', 'aria-label', 'aria-describedby']) {
      if (el.hasAttribute(a)) { pane.setAttribute(a, el.getAttribute(a)); el.removeAttribute(a); }
    }
  };
  move();
  const mo = new MutationObserver(move);
  mo.observe(el, { attributes: true, attributeFilter: ['role', 'aria-label', 'aria-describedby'] });
  map.on('unload', () => mo.disconnect());
}

export function stageMap(el, { center = [KSPO.lat, KSPO.lng], zoom = 15 } = {}) {
  el.classList.add('stage-map');
  if (!leafletReady()) { mapOff(el); return null; }
  const L = window.L;
  const map = sealMap(L.map(el, {
    // 확대·이동: 끌어서 이동은 휴대폰·PC 모두(사장님 12-18: 이동이 안 된다), 두 손가락 확대 + 오른쪽 위 +/− 버튼.
    // 휠 확대는 PC만(휴대폰은 화면 스크롤과 겹친다). 휴대폰 지도는 화면 62% 높이라 지도 밖을 밀면 화면이 스크롤된다.
    zoomControl: false, attributionControl: true, dragging: true, touchZoom: true, scrollWheelZoom: !L.Browser.mobile,
    doubleClickZoom: true, boxZoom: false, keyboard: true, tap: false, zoomSnap: 0.25,
    zoomAnimation: false, markerZoomAnimation: false, // a view that leaves mid-zoom must not throw (_leaflet_pos)
  }));
  el.__ncmap = map; // 시험·점검용: 컨테이너에서 지도를 집어 확대 단계를 읽는다
  const tiles = addBasemap(map);
  watchTiles(map, tiles, el);
  map.on('moveend zoomend', () => declutter(map));
  map.attributionControl.setPrefix(false);
  L.control.zoom({ position: 'topright', zoomInTitle: '확대', zoomOutTitle: '축소' }).addTo(map);
  map.setView(center, zoom);
  el.setAttribute('role', 'img');
  const boot = setTimeout(() => { if (map._mapPane) map.invalidateSize(); }, 80); // 그 사이 화면이 지도를 지웠으면 건너뛴다
  map.on('unload', () => { clearTimeout(boot); clearTimeout(map._frameT); clearTimeout(map._refitT); }); // 지도가 지워진 뒤에는 어떤 타이머도 지도를 만지지 않는다
  if ('ResizeObserver' in window) {
    // 크기가 크게 바뀌면(화면 회전, PC 창을 폰 폭으로 줄임) 마지막 틀을 다시 맞춘다: 바뀐 칸에서 핀이 밖으로 나가지 않게
    let last = null;
    const ro = new ResizeObserver(() => {
      if (!map._mapPane) return;
      map.invalidateSize();
      const r = el.getBoundingClientRect();
      const big = last && (Math.abs(r.width - last.w) > 40 || Math.abs(r.height - last.h) > 40);
      if (!last || big) last = { w: r.width, h: r.height };
      if (big && map._lastFrame) { clearTimeout(map._refitT); map._refitT = setTimeout(() => { if (map._mapPane && map._lastFrame) frame(map, ...map._lastFrame); }, 120); }
    });
    ro.observe(el);
    map.on('unload', () => ro.disconnect());
  }
  imageOnPane(map, el);
  return map;
}

/** Leaflet failed to load (CDN blocked, offline): a short sentence and a retry instead of an empty grey board. */
function mapOff(el) {
  el.classList.add('stage-off');
  const stage = el.closest('.stage');
  if (stage) stage.classList.add('is-off');
  el.removeAttribute('role');
  el.innerHTML = `<div class="stage-off-in" role="status"><p>${esc(tt('지도를 불러오지 못했어요. 동선과 예약은 그대로 쓸 수 있어요.', 'The map could not load. Routes and bookings still work.'))}</p><button type="button" class="btn-text so-retry">${esc(tt('다시 불러오기', 'Try again'))}</button></div>`;
  el.querySelector('.so-retry').addEventListener('click', () => location.reload());
}

/** Tiles failing (offline, tile server blocked) leave the marks on a plain board; say so, and retry when back online. */
function watchTiles(map, tiles, el) {
  let ok = 0;
  let timer = null;
  const note = () => {
    if (ok || !map._loaded || el.querySelector('.tiles-note')) return;
    el.classList.add('tiles-off');
    el.insertAdjacentHTML('beforeend', `<p class="tiles-note" role="status">${esc(tt('지도 그림을 불러오지 못했어요. 위치 표시는 그대로예요.', 'Map tiles did not load. The marks are still right.'))}</p>`);
  };
  tiles.on('tileload', () => {
    ok += 1;
    if (el.classList.contains('tiles-off')) { el.classList.remove('tiles-off'); const n = el.querySelector('.tiles-note'); if (n) n.remove(); }
  });
  tiles.on('tileerror', () => { if (!ok) { clearTimeout(timer); timer = setTimeout(note, 1200); } });
  const online = () => { ok = 0; tiles.redraw(); };
  window.addEventListener('online', online);
  map.on('unload', () => { clearTimeout(timer); window.removeEventListener('online', online); });
}

/** A label floating on the map. tone: 'ink' (dark), 'blue', '' (white). side: where the text sits from the point. */
export function chip(map, ll, text, { tone = '', side = 'r', dot = false, group = '' } = {}) {
  if (!map) return null;
  const L = window.L;
  const html = `<span class="chip-in t-${tone || 'w'} s-${side}" data-side="${side}"${group ? ` data-group="${esc(group)}"` : ''}>${dot ? '<i class="chip-dot"></i>' : ''}<b>${esc(text)}</b></span>`;
  const m = L.marker(ll, { icon: L.divIcon({ className: 'mchip', html, iconSize: [0, 0], iconAnchor: [0, 0] }), interactive: false, keyboard: false, zIndexOffset: 500 }).addTo(map);
  m.on('add', () => requestAnimationFrame(() => declutter(map)));
  return m;
}

const SIDES = ['r', 'l', 'b', 't'];
/**
 * Labels must never cover each other, the marks or run off the map. In the order they were added
 * (= priority), each label tries its own side first, then the others; a label with no free side is hidden.
 */
export function declutter(map) {
  if (!map || !map._loaded) return;
  const box = map.getContainer().getBoundingClientRect();
  const taken = [];
  // 이동수단 표지(역 이름표 포함)도 피한다: "3차 카페 21:02" 같은 시각 칩이 역 이름을 덮지 않게(확인 25). 숨은 것(크기 0)은 뺀다.
  map.getContainer().querySelectorAll('.mk span, .stop-marker span, .rpin, .mm-dot, .mm-cap').forEach((el) => { const r = el.getBoundingClientRect(); if (r.width && r.height) taken.push(r); });
  const hit = (r) => taken.some((q) => r.left < q.right + 4 && r.right > q.left - 4 && r.top < q.bottom + 4 && r.bottom > q.top - 4);
  const inside = (r) => r.left >= box.left + 4 && r.right <= box.right - 4 && r.top >= box.top + 4 && r.bottom <= box.bottom - 34;
  map.getContainer().querySelectorAll('.chip-in').forEach((el) => {
    const first = el.dataset.side || 'r';
    const order = [first, ...SIDES.filter((x) => x !== first)];
    el.style.visibility = '';
    let ok = false;
    for (const side of order) {
      el.classList.remove('s-r', 's-l', 's-b', 's-t');
      el.classList.add(`s-${side}`);
      const r = el.getBoundingClientRect();
      if (inside(r) && !hit(r)) { taken.push(r); ok = true; break; }
    }
    if (!ok) { el.classList.remove('s-r', 's-l', 's-b', 's-t'); el.classList.add(`s-${first}`); el.style.visibility = 'hidden'; }
  });
  // a group of labels (the numbered stops) is all or nothing: a few labelled stops among unlabelled ones reads as a mistake
  const groups = new Map();
  map.getContainer().querySelectorAll('.chip-in[data-group]').forEach((el) => { const g = el.dataset.group; groups.set(g, [...(groups.get(g) || []), el]); });
  groups.forEach((els) => { if (els.some((el) => el.style.visibility === 'hidden')) els.forEach((el) => { el.style.visibility = 'hidden'; }); });
}

/** Point marks: 'venue' (black ring), 'pin' (blue dot with halo), 'num' (numbered blue disc), 'station' (white ring). */
export function mark(map, ll, kind = 'pin', label = '') {
  if (!map) return null;
  const L = window.L;
  const size = kind === 'venue' ? 34 : kind === 'num' ? 32 : 22;
  return L.marker(ll, {
    icon: L.divIcon({ className: `mk mk-${kind}`, html: `<span>${esc(label)}</span>`, iconSize: [size, size], iconAnchor: [size / 2, size / 2] }),
    interactive: false, keyboard: false,
  }).addTo(map);
}

export function line(map, pts, cls = 'rt') {
  if (!map || !pts || pts.length < 2) return null;
  const L = window.L;
  L.polyline(pts, { className: `${cls}-halo`, weight: 10, interactive: false }).addTo(map);
  return L.polyline(pts, { className: cls, weight: 5, interactive: false }).addTo(map);
}

const reducedMotion = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);

/** Fit points into the visible part of the map (the panel covers the bottom `under` px). */
/** 지도 아래를 덮는 시트(같은 화면의 .panel)가 지도 칸을 얼마나 가리는지(px). 옆에 놓인 패널(넓은 화면)은 0. */
function coveredBelow(map) {
  try {
    const el = map.getContainer();
    const scr = el.closest('.scr');
    const panel = scr && scr.querySelector(':scope .panel');
    if (!panel) return 0;
    const m = el.getBoundingClientRect();
    const p = panel.getBoundingClientRect();
    const across = Math.min(m.right, p.right) - Math.max(m.left, p.left) > m.width * 0.6;
    if (!across || p.top <= m.top + 80 || p.top >= m.bottom) return 0;
    return Math.round(m.bottom - p.top);
  } catch (_) { return 0; }
}

export function frame(map, pts, opts = {}) {
  if (!map || !pts.length) return;
  map._lastFrame = [pts, opts];
  const { top = 96, side = 40, maxZoom = 16 } = opts;
  const h = map.getSize ? map.getSize().y : 0;
  const under = Math.min(Math.max(opts.under == null ? 40 : opts.under, coveredBelow(map) + 24), Math.max(40, h - top - 120)); // 시트가 덮은 만큼은 보이는 칸이 아니다
  const L = window.L;
  const b = L.latLngBounds(pts);
  const o = { paddingTopLeft: [side, top], paddingBottomRight: [side, under], maxZoom, animate: !reducedMotion() };
  map.fitBounds(b, o);
  clearTimeout(map._frameT);
  map._frameT = setTimeout(() => { if (!map._loaded || !map._mapPane) return; try { map.invalidateSize(); map.fitBounds(b, o); declutter(map); } catch (_) { /* removed */ } }, 180);
}

export function distM(a, b) {
  const R = 6371000;
  const r = (d) => (d * Math.PI) / 180;
  const x = Math.sin(r(b.lat - a.lat) / 2) ** 2 + Math.cos(r(a.lat)) * Math.cos(r(b.lat)) * Math.sin(r(b.lng - a.lng) / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(x));
}
