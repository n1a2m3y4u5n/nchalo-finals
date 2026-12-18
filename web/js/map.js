// Leaflet helpers (Leaflet is lazy-loaded by the router for screens that need it).
// Tiles: OpenStreetMap standard tiles with attribution. Light mode desaturates them so route colours
// stand out; dark mode inverts them (OSM has no dark style).
// Legs are drawn straight first, then upgraded to real walking routes from POST /api/route when the
// server has it (SPEC-v2 O7). Straight lines stay solid-thin to read as "approximate".
import { t, tt } from './i18n.js';
import { esc, hm, won, mins, km } from './format.js';
import { legLabel, ICON } from './ui.js';
import { api, goodRoute } from './api.js';
import { addBasemap } from './basemap.js';
import { homeRoute, drawHome, roadifyBus } from './move-transit.js';
import { mark, addMarks } from './mode-marks.js';
import { lineColor } from './line-color.js';
import { routeArrows } from './route-arrows.js';

export const leafletReady = () => typeof window.L !== 'undefined';

export function isDark() {
  return false; // light only: N차로 has no dark theme
}

export function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/**
 * 지도가 아직 쓸 수 있는 상태인가. Leaflet 의 map.remove() 는 _loaded 를 그대로 두고 _mapPane 만 지워서,
 * 뒤늦게 도는 타이머·ResizeObserver·비동기 경로가 invalidateSize/latLngToContainerPoint 를 부르면 `_leaflet_pos` 로 터진다(#649).
 * 컨테이너가 화면에서 떨어져 나간 뒤(다시 그리기)도 쓰지 않는다.
 */
export function mapAlive(map) {
  return !!(map && map._loaded && map._mapPane && (!map._container || map._container.isConnected));
}

/** remove() 뒤에는 _loaded 도 꺼서, _loaded 만 보는 코드(routes-map endpoints 등)가 죽은 지도를 건드리지 않게 한다. */
export function sealMap(map) {
  if (!map || map.__sealed) return map;
  map.__sealed = true;
  const rm = map.remove.bind(map);
  map.remove = function remove() { const r = rm(); map._loaded = false; return r; };
  return map;
}

/** Create a map in `el`, or show a fallback sentence and return null when Leaflet failed to load. */
export function createMap(el, { center = [37.511, 127.098], zoom = 14, label, interactive = true } = {}) {
  el.setAttribute('role', 'region');
  // the panel's <section> already carries the plain name; the map region says what it is, so landmarks stay unique
  el.setAttribute('aria-label', `${label || t('detail.map')} · ${tt('움직이는 지도, 같은 내용은 아래 목록에 있어요', 'interactive map; the list below has the same stops')}`);
  if (!leafletReady()) {
    el.innerHTML = `<div class="map-fallback"><p>${esc(t('common.mapUnavailable'))}</p></div>`;
    return null;
  }
  const L = window.L;
  const map = sealMap(L.map(el, {
    scrollWheelZoom: false, zoomControl: interactive, attributionControl: true,
    dragging: interactive, tap: interactive, doubleClickZoom: interactive, keyboard: interactive,
    // 두 손가락 확대는 작은 지도(AI 상담)에서도 켠다: 끌기는 꺼 두어 한 손가락은 화면 스크롤, 두 손가락은 지도 확대
    touchZoom: true,
  }));
  el.__ncmap = map; // 시험·점검용
  el.classList.toggle('map-dark', isDark());
  addBasemap(map);
  map.attributionControl.setPrefix(false);
  map.setView(center, zoom);
  // Leaflet measures its box once; measure again after layout settles and on resize.
  const t80 = setTimeout(() => { if (mapAlive(map)) map.invalidateSize(); }, 80);
  map.on('unload', () => clearTimeout(t80));
  if ('ResizeObserver' in window) {
    const ro = new ResizeObserver(() => { if (mapAlive(map)) map.invalidateSize(); });
    ro.observe(el);
    map.on('unload', () => ro.disconnect());
  }
  return map;
}

/** Fit now and again once layout has settled. */
export function fit(map, bounds, opts = {}) {
  if (!map || !bounds || !bounds.isValid()) return;
  const o = { padding: [28, 28], maxZoom: 16, ...opts };
  if (!mapAlive(map)) return;
  map.fitBounds(bounds, o);
  const t = setTimeout(() => { if (!mapAlive(map)) return; try { map.invalidateSize(); map.fitBounds(bounds, o); } catch (_) { /* map removed */ } }, 160);
  map.on('unload', () => clearTimeout(t));
}

export function stopIcon(n, kind, dx = 0) {
  const inner = kind === 'home' ? ICON.home : kind === 'anchor' ? `<em class="sr-only">${esc(n)}</em>` : esc(n);
  return window.L.divIcon({
    className: `stop-marker k-${kind}`, html: `<span>${inner}</span>`,
    iconSize: [30, 30], iconAnchor: [15 - dx, 15], popupAnchor: [dx, -16],
  });
}

/** Small labelled square for course amenities (bins, toilets, water); decorative, never focusable. */
export function amenityIcon(label, kind = '') {
  return window.L.divIcon({
    className: `amen${kind ? ` ${kind}` : ''}`, html: `<span>${esc(label)}</span>`,
    iconSize: [24, 20], iconAnchor: [12, 10],
  });
}

/**
 * Horizontal pixel offsets so markers closer than ~150 m sit side by side instead of on top of
 * each other (keeps every marker a 30px target with clear space).
 */
export function spreadOffsets(points, meters = 260) {
  const placed = [];
  const CANDIDATES = [0, 34, -34, 68, -68, 102, -102];
  return points.map((p) => {
    const near = placed.filter((q) => distKm([p.lat, p.lng], [q.lat, q.lng]) * 1000 < meters);
    const taken = near.map((q) => q.dx);
    // push away from the neighbour, not always to the right: a stop just west of another moves further west
    const west = near.length && p.lng < near[0].lng ? -1 : 1;
    const dx = CANDIDATES.map((c) => c * west).find((c) => !taken.includes(c)) ?? 0;
    placed.push({ lat: p.lat, lng: p.lng, dx });
    return dx;
  });
}

function distKm(a, b) {
  const R = 6371;
  const toR = (d) => (d * Math.PI) / 180;
  const dLat = toR(b[0] - a[0]);
  const dLng = toR(b[1] - a[1]);
  const x = Math.sin(dLat / 2) ** 2 + Math.cos(toR(a[0])) * Math.cos(toR(b[0])) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(x));
}

/** 구간 목록 -> 이동수단 표지. 구간 안 조각(parts)이 있으면 조각마다. 같은 수단이 이어지면 처음에만, 걷기는 탈것 뒤에서만 놓는다. */
function legMarks(legs, skip, hp) {
  const ln0 = hp && hp.detail && Array.isArray(hp.detail.lines) ? String(hp.detail.lines[0] || '') : '';
  const homeLine = /^\d+$/.test(ln0) ? `${ln0}호선` : ln0; // 구간 정보가 없을 때 귀가 지하철 노선
  const out = [];
  let prev = 'walk';
  legs.forEach((leg) => {
    const given = Array.isArray(leg.line) && leg.line.length >= 2 ? leg.line : null;
    if (!given || leg === skip) return;
    const parts = Array.isArray(leg.parts) && leg.parts.length ? leg.parts : [{ mode: leg.mode, i: [leg.mode === 'subway' && given.length >= 3 ? 1 : 0, given.length - 1] }]; // 가게→역→집 세 점이면 역에서 탄다
    parts.forEach((part) => {
      const k = part.mode === 'taxi_share' ? 'taxi' : (part.mode === 'run' ? 'walk' : part.mode);
      const p = given[part.i[0]];
      if (!p || k === prev) return;
      prev = k;
      if (k === 'walk') { out.push(mark('walk', p)); return; }
      if (k === 'bike') out.push(mark('bike', p, { cap: leg.bike_from ? tt(`따릉이 ${leg.bike_from}`, `Bike dock ${leg.bike_from}`) : tt('따릉이 대여소', 'Bike dock'), key: false }));
      else if (k === 'taxi') out.push(mark('taxi', p, { cap: tt('택시 타는 곳', 'Taxi pickup') }));
      else if (k === 'subway') out.push(mark('subway', p, { color: lineColor({ mode: 'subway', line: homeLine }), tag: (/^(\d)호선/.exec(homeLine) || [])[1] || '', cap: leg.station ? `${leg.station}역${homeLine ? ` ${homeLine}` : ''}` : '' }));
      else if (k === 'bus') out.push(mark('bus', p, { key: false }));
    });
  });
  return out;
}

/** 귀가 지하철 노선 번호(1~9): 구간(sections) 첫 지하철 → 세부(detail.lines). 근사 선도 노선 색으로 칠하는 데 쓴다(CSS .leg-subway.ln-N). */
function subwayNo(hp) {
  const sec = ((hp && hp.route && hp.route.sections) || []).find((s) => s && s.mode === 'subway');
  const name = String((sec && (sec.line || (sec.lines || [])[0])) || (hp && hp.detail && Array.isArray(hp.detail.lines) ? hp.detail.lines[0] : '') || '');
  const m = /(\d)호선/.exec(name) || /^(\d)$/.exec(name);
  return m ? m[1] : '';
}

/** 1~9호선 밖 노선(신분당·수인분당·공항철도 등)의 공식 노선 색. */
function subwayStroke(leg, hp) {
  const fromSeg = ((leg && leg.segments) || []).find((s) => s && s.mode === 'subway' && s.line);
  const fromRoute = (((hp && hp.route && hp.route.sections) || []).find((s) => s && s.mode === 'subway' && (s.line || (s.lines && s.lines[0]))));
  const ln0 = hp && hp.detail && Array.isArray(hp.detail.lines) ? String(hp.detail.lines[0] || '') : '';
  const fromDetail = /^\d+$/.test(ln0) ? `${ln0}호선` : ln0;
  const line = (fromSeg && fromSeg.line) || (fromRoute && (fromRoute.line || fromRoute.lines[0])) || fromDetail;
  return lineColor({ mode: 'subway', line });
}

const ROUTE_MODE = { walk: 'night_safe', bike: 'walk', run: 'run', bus: 'car' }; // 버스는 자동차 도로 모양(12-19, 보행망 밖도 된다)
// 버스 구간: 엔진이 대중교통 경로(카카오·ODsay, 계획당 호출 한도)를 못 받으면 두 점 직선만 온다.
// 직선 대신 도로를 따라 그리도록 보행 경로망의 길 모양만 빌린다(시간·거리는 버스 값 그대로, 근사 표시는 남김).
const SHAPE_ONLY = new Set(['bus']);

/**
 * Draw a Package: legs coloured by mode, numbered stops.
 * Returns { group, localBounds, allBounds, routed } — `routed` resolves to the number of legs that got real paths.
 */
export function drawPackage(map, pkg, { onRouted } = {}) {
  const L = window.L;
  const stops = pkg.stops || [];
  const byOrder = new Map(stops.map((s) => [s.order, s]));
  const group = L.featureGroup().addTo(map);
  const all = [];
  const upgrades = [];
  let realGiven = 0;
  let straightLeft = 0;
  const arrowSrc = []; // 방향 화살표를 올릴 본선들
  // 귀가 지하철·버스 경로가 구간(sections)으로 있으면 노선마다 색·표지로 따로 그린다(move-transit.js drawHome). 그 구간의 한 덩어리 선은 건너뛴다.
  const shops = stops.filter((s) => s.kind !== 'home' && typeof s.lat === 'number');
  const homeStop = stops.find((s) => s.kind === 'home' && typeof s.lat === 'number');
  const hp = pkg.home_plan || (pkg.ride_home && pkg.ride_home.home_plan) || null;
  const hr = hp && homeStop && shops.length ? homeRoute({ package: { ...pkg, stops: shops, home: pkg.home || homeStop } }, hp) : null;
  const lnNo = subwayNo(hp);
  const lnCls = (mode) => (mode === 'subway' && lnNo ? ` ln-${lnNo}` : '');
  const homeLeg = hr && hr.real ? (pkg.legs || []).find((l) => byOrder.get(l.to) === homeStop) : null;
  for (const leg of pkg.legs || []) {
    const a = byOrder.get(leg.from);
    const b = byOrder.get(leg.to);
    const given = Array.isArray(leg.line) && leg.line.length >= 2 ? leg.line : (a && b ? [[a.lat, a.lng], [b.lat, b.lng]] : null);
    if (!given) continue;
    all.push(...given);
    if (leg === homeLeg) { realGiven += 1; continue; }
    // 서버가 구간을 조각(parts: 도보·따릉이·지하철, 직선 근사 여부)으로 주면(#302) 조각마다 그리고, 근사 조각은 점선이다.
    if (Array.isArray(leg.parts) && leg.parts.length) {
      const tip = `${legLabel(leg.mode)} · ${mins(leg.minutes)} · ${km(leg.distance_km)}`;
      leg.parts.forEach((part) => {
        const seg = given.slice(part.i[0], part.i[1] + 1);
        if (seg.length < 2) return;
        const namedSub = part.mode === 'subway' && !lnNo;
        const op = part.approx && leg.mode !== 'taxi_share' ? 0.55 : 1;
        const ln = namedSub
          ? L.polyline(seg, { color: subwayStroke(leg, hp), weight: part.approx ? 3 : 6.5, opacity: op, lineCap: 'round', lineJoin: 'round' })
          : L.polyline(seg, { className: `leg leg-${part.mode}${lnCls(part.mode)}${part.approx && leg.mode !== 'taxi_share' ? ' leg-approx' : ''}`, weight: 5, opacity: 1 });
        const hl = namedSub
          ? L.polyline(seg, { color: '#fff', weight: part.approx ? 5 : 10.5, opacity: op, lineCap: 'round', lineJoin: 'round', interactive: false }).addTo(group)
          : L.polyline(seg, { className: `leg-halo h-${part.mode}${part.approx && leg.mode !== 'taxi_share' ? ' h-approx' : ''}`, weight: 9, opacity: 1, interactive: false }).addTo(group);
        if (part.mode === 'bus') roadifyBus(seg, pkg.area || 'mapo').then((p) => { if (p && ln._map) { ln.setLatLngs(p); hl.setLatLngs(p); } }); // 버스 노선 점 사이를 도로 모양으로(12-19)
        ln.bindTooltip(`${tip}${part.approx ? tt(' · 직선 근사', ' · straight-line estimate') : ''}`, { sticky: true }).addTo(group);
        arrowSrc.push(ln);
        const pe = ln.getElement && ln.getElement();
        if (pe) pe.setAttribute('tabindex', '-1');
      });
      if (leg.line_approx) straightLeft += 1; else if (leg.mode !== 'taxi_share') realGiven += 1;
      continue;
    }
    const straight = leg.line_approx === true || (leg.line_approx == null && given.length <= 2);
    if (!straight && leg.mode !== 'taxi_share') realGiven += 1;
    if (straight && leg.mode !== 'taxi_share') straightLeft += 1;
    const namedSub = leg.mode === 'subway' && !lnNo;
    const cls = `leg leg-${leg.mode}${lnCls(leg.mode)}${straight && leg.mode !== 'taxi_share' ? ' leg-approx' : ''}`;
    const halo = namedSub
      ? L.polyline(given, { color: '#fff', weight: straight ? 5 : 10.5, opacity: straight ? 0.55 : 1, lineCap: 'round', lineJoin: 'round', interactive: false }).addTo(group)
      : L.polyline(given, { className: `leg-halo h-${leg.mode}${straight && leg.mode !== 'taxi_share' ? ' h-approx' : ''}`, weight: 9, opacity: 1, interactive: false }).addTo(group);
    const line = (namedSub
      ? L.polyline(given, { color: subwayStroke(leg, hp), weight: straight ? 3 : 6.5, opacity: straight ? 0.55 : 1, lineCap: 'round', lineJoin: 'round' })
      : L.polyline(given, { className: cls, weight: leg.mode === 'taxi_share' ? 4 : 5, opacity: 1 }))
      .bindTooltip(`${legLabel(leg.mode)} · ${mins(leg.minutes)} · ${km(leg.distance_km)}${straight ? tt(' · 직선 근사', ' · straight-line estimate') : ''}`, { sticky: true })
      .addTo(group);
    arrowSrc.push(line);
    // the timetable lists every leg; keep the lines out of the Tab order (hover still shows the tooltip)
    const el = line.getElement && line.getElement();
    if (el) el.setAttribute('tabindex', '-1');
    if (straight && a && b && ROUTE_MODE[leg.mode]) {
      const apply = (r) => {
        if (!r || !map._loaded || !goodRoute(r)) return 0;
        halo.setLatLngs(r.line);
        line.setLatLngs(r.line);
        ar.update();
        if (SHAPE_ONLY.has(leg.mode)) { // 길 모양만 빌렸다: 근사 표시·버스 시간은 그대로
          line.setTooltipContent(`${legLabel(leg.mode)} · ${mins(leg.minutes)} · ${km(leg.distance_km)}${tt(' · 도로를 따라 그린 근사 경로', ' · road-following estimate')}`);
          return 0;
        }
        straightLeft -= 1;
        const el = line.getElement && line.getElement();
        if (el) el.classList.remove('leg-approx');
        const he = halo.getElement && halo.getElement();
        if (he) he.classList.remove('h-approx');
        line.setTooltipContent(`${legLabel(leg.mode)} · ${mins(r.minutes ?? leg.minutes)} · ${km(r.distance_km ?? leg.distance_km)}${typeof r.lit_ratio === 'number' ? tt(` · 밝은 길 ${Math.round(r.lit_ratio * 100)}%`, ` · ${Math.round(r.lit_ratio * 100)}% lit`) : ''}`);
        return 1;
      };
      upgrades.push(api.route(pkg.area || 'jamsil', a, b, ROUTE_MODE[leg.mode]).then((r) => {
        if (goodRoute(r)) return apply(r);
        // 외부 라우터가 잠깐 실패했으면 4·12·30초 뒤에 다시 묻는다(화면을 막지 않고 뒤에서, #404)
        api.routeRetry(pkg.area || 'jamsil', a, b, ROUTE_MODE[leg.mode], { alive: () => map._loaded && group._map }).then(apply);
        return 0;
      }));
    }
  }
  // 이동수단 표지: 탈것이 바뀌는 자리마다. 가게 위에서 출발하면 옆으로 비켜 놓고, 가게 핀 아래에 깔린다.
  addMarks(L, map, group, legMarks(pkg.legs || [], homeLeg, hp), { avoid: shops.map((s) => [s.lat, s.lng]) });
  if (homeLeg) {
    const hd = drawHome(L, group, hr, map, { home: false, labels: false, avoid: shops.map((s) => [s.lat, s.lng]) });
    const place = () => { try { hd.place(); } catch (_) { /* 지도 틀이 아직 없다 */ } };
    map.on('moveend', place);
    group.on('remove', () => map.off('moveend', place));
    place();
  }
  // the map fits the local stops into ~330px on a phone, so "too close" scales with how spread out they are:
  // markers nearer than ~34px at that zoom sit side by side (keeps each 30px target clear, WCAG 2.5.8)
  const nearStops = stops.filter((s) => s.kind !== 'home' && typeof s.lat === 'number');
  let spanM = 0;
  nearStops.forEach((a) => nearStops.forEach((b) => { spanM = Math.max(spanM, distKm([a.lat, a.lng], [b.lat, b.lng]) * 1000); }));
  const offsets = spreadOffsets(stops, Math.max(260, spanM / 9));
  stops.forEach((s, i) => {
    all.push([s.lat, s.lng]);
    const label = `${s.order}. ${s.name}`;
    const n = s.kind === 'home' ? 'H' : s.order;
    // 지도는 role="img"인 판이고 같은 정거장이 아래 목록에 있어 Tab 자리에서 뺀다(#74). 누르면 여전히 말풍선이 뜬다.
    L.marker([s.lat, s.lng], { icon: stopIcon(n, s.kind, offsets[i]), keyboard: false, title: label, alt: label })
      .bindPopup(`<h4>${esc(label)}</h4><p class="num">${hm(s.arrive)}${s.kind !== 'home' ? ` – ${hm(s.depart)}` : ''}</p>${s.item ? `<p>${esc(s.item.name)} · <b>${esc(won(s.item.package))}</b></p>` : ''}`)
      .addTo(group);
  });
  const ar = routeArrows(map, () => arrowSrc.map((p) => ({ pts: p.getLatLngs() })), { gap: 110, avoid: () => stops.filter((s) => typeof s.lat === 'number').map((s) => [s.lat, s.lng]) });
  group.on('remove', () => ar.remove());
  // "Local" view = the night out itself: every stop except a far-away home, and the legs between them.
  const first = stops[0] ? [stops[0].lat, stops[0].lng] : null;
  const isFarHome = (s) => s && s.kind === 'home' && first && distKm(first, [s.lat, s.lng]) > 4;
  const local = stops.filter((s) => !isFarHome(s)).map((s) => [s.lat, s.lng]);
  for (const leg of pkg.legs || []) {
    if (isFarHome(byOrder.get(leg.to)) || !Array.isArray(leg.line)) continue;
    local.push(...leg.line);
  }
  const routed = Promise.all(upgrades).then((xs) => {
    const n = xs.reduce((sum, x) => sum + x, 0) + realGiven;
    if (onRouted) onRouted(n, straightLeft);
    return { real: n, straight: Math.max(0, straightLeft) };
  });
  return { group, localBounds: L.latLngBounds(local.length ? local : all), allBounds: L.latLngBounds(all), routed };
}

export function modeLegend(modes, { approx = false } = {}) {
  const uniq = [...new Set(modes)];
  return `<ul class="legend">${uniq.map((m) => `<li class="m-${esc(m)}"><span class="sw-line"></span>${esc(legLabel(m))}</li>`).join('')}${approx ? `<li class="m-approx"><span class="sw-line"></span>${esc(tt('직선 근사', 'Straight-line estimate'))}</li>` : ''}</ul>`;
}
