// A안 "지도가 주인공": 화면 위쪽을 실제 지도(OpenStreetMap 표준 타일, 채도를 낮춤)로 채우고, 그 위에
// 시각·이름 라벨을 띄운다. 아래 내용은 지도 위로 겹쳐 올라오는 시트(.panel)에 둔다.
// 지도는 정보를 보여 주는 판이라 끌기·확대를 끈다(스크롤이 지도에 갇히지 않게). Leaflet이 없으면 빈 판만 남는다.
import { esc } from './format.js';
import { leafletReady } from './map.js';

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
  if (!leafletReady()) { el.classList.add('stage-off'); return null; }
  const L = window.L;
  const map = L.map(el, {
    zoomControl: false, attributionControl: true, dragging: false, touchZoom: false, scrollWheelZoom: false,
    doubleClickZoom: false, boxZoom: false, keyboard: false, tap: false, zoomSnap: 0.25,
    zoomAnimation: false, markerZoomAnimation: false, // a view that leaves mid-zoom must not throw (_leaflet_pos)
  });
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);
  map.on('moveend zoomend', () => declutter(map));
  map.attributionControl.setPrefix(false);
  map.setView(center, zoom);
  el.setAttribute('role', 'img');
  setTimeout(() => map.invalidateSize(), 80);
  if ('ResizeObserver' in window) {
    const ro = new ResizeObserver(() => map.invalidateSize());
    ro.observe(el);
    map.on('unload', () => ro.disconnect());
  }
  imageOnPane(map, el);
  return map;
}

/** A label floating on the map. tone: 'ink' (dark), 'blue', '' (white). side: where the text sits from the point. */
export function chip(map, ll, text, { tone = '', side = 'r', dot = false } = {}) {
  if (!map) return null;
  const L = window.L;
  const html = `<span class="chip-in t-${tone || 'w'} s-${side}" data-side="${side}">${dot ? '<i class="chip-dot"></i>' : ''}<b>${esc(text)}</b></span>`;
  const m = L.marker(ll, { icon: L.divIcon({ className: 'mchip', html, iconSize: [0, 0], iconAnchor: [0, 0] }), interactive: false, keyboard: false, zIndexOffset: 500 }).addTo(map);
  m.on('add', () => requestAnimationFrame(() => declutter(map)));
  return m;
}

const SIDES = ['r', 'l', 'b', 't'];
/**
 * Labels must never cover each other, the marks, the floating bar or run off the map. In the order they were added
 * (= priority), each label tries its own side first, then the others; a label with no free side is hidden.
 */
export function declutter(map) {
  if (!map || !map._loaded) return;
  const box = map.getContainer().getBoundingClientRect();
  const bar = map.getContainer().parentElement.querySelector('.float-bar');
  const taken = [];
  if (bar) taken.push(bar.getBoundingClientRect());
  map.getContainer().querySelectorAll('.mk span, .stop-marker span').forEach((el) => taken.push(el.getBoundingClientRect()));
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
export function frame(map, pts, { top = 96, under = 40, side = 40, maxZoom = 16 } = {}) {
  if (!map || !pts.length) return;
  const L = window.L;
  const b = L.latLngBounds(pts);
  const o = { paddingTopLeft: [side, top], paddingBottomRight: [side, under], maxZoom, animate: !reducedMotion() };
  map.fitBounds(b, o);
  setTimeout(() => { try { map.invalidateSize(); map.fitBounds(b, o); declutter(map); } catch (_) { /* removed */ } }, 180);
}

export function distM(a, b) {
  const R = 6371000;
  const r = (d) => (d * Math.PI) / 180;
  const x = Math.sin(r(b.lat - a.lat) / 2) ** 2 + Math.cos(r(a.lat)) * Math.cos(r(b.lat)) * Math.sin(r(b.lng - a.lng) / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(x));
}
