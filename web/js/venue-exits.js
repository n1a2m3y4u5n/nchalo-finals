// 공연장 실제 출구를 지도에 그린다(#348). 출구 자료: GET /api/venue-exits (data/venue_exits.json, OSM·공식 안내).
// 배정된 출구(예약 departure.exit)는 파란 칸으로 강조하고 "여기로 나가요 · 22:18" 라벨과 첫 가게까지 길 따라 걷는 선을 붙인다.
import { api, MOCK, goodRoute } from './api.js';
import { tt } from './i18n.js';
import { esc, hm } from './format.js';

const cache = new Map();

/** {venue_id, venue_name, source, exits:[{id, name, short, lat, lng, approx}]} 또는 null. */
export function loadExits(lat, lng, name) {
  if (MOCK || typeof lat !== 'number' || typeof lng !== 'number') return Promise.resolve(null);
  const key = `${lat.toFixed(5)},${lng.toFixed(5)},${name || ''}`;
  if (!cache.has(key)) {
    const q = `lat=${lat}&lng=${lng}${name ? `&name=${encodeURIComponent(name)}` : ''}`;
    const p = api.optional('GET', `/api/venue-exits?${q}`).catch(() => null);
    cache.set(key, p);
  }
  return cache.get(key);
}

/** 짧은 이름: 번호·이름(1-1, 남문) 그대로, 방향 이름은 한 글자(북·동·남·서). */
const shortOf = (e) => (e.short || e.name || '').slice(0, 4);

/**
 * 출구 표시를 layer 에 더한다.
 * opts.assigned: 배정 출구 {id, lat, lng, name}, opts.departAt: ISO, opts.walkTo: [lat, lng] 첫 경로 점, opts.area: 길찾기 지역(없으면 서버가 두 점으로 고른다).
 * 반환: 강조 출구 좌표(있으면) — 화면 틀 맞출 때 쓴다.
 */
export function drawExits(L, layer, doc, { assigned = null, departAt = null, walkTo = null, map = null, avoid = null, area = null } = {}) {
  const exits = (doc && doc.exits) || [];
  const mine = assigned && (exits.find((e) => e.id === assigned.id) || assigned);
  const dots = L.layerGroup().addTo(layer);
  // 지도 축척에서 출구끼리 가까워 겹치면(공연장이 작게 보이는 낮은 확대) 점을 작게 줄이고, 그래도 겹치는 것만 공연장 중심에서
  // 바깥쪽으로 조금(최대 24px) 민다. 예전에는 34px 점을 96px까지 밀어 출구가 건물에서 멀리 떨어져 보였다(#376). 확대·축소 때 다시 놓는다.
  const place = () => {
    dots.clearLayers();
    const m = map || layer._map;
    const real = m ? exits.map((e) => m.latLngToLayerPoint([e.lat, e.lng])) : [];
    const tight = real.some((a, i) => real.some((b, j) => j > i && a.distanceTo(b) < 36));
    const gap = tight ? 28 : 34;
    const taken = mine && m ? [m.latLngToLayerPoint([mine.lat, mine.lng])] : [];
    // 공연장 핀(점과 그 위 알약)과 겹치지 않게 그 자리도 피한다
    if (m && avoid) { const a = m.latLngToLayerPoint(avoid); taken.push(a, a.subtract(window.L.point(0, 30))); }
    const c = m && exits.length ? m.latLngToLayerPoint([exits.reduce((a, e) => a + e.lat, 0) / exits.length, exits.reduce((a, e) => a + e.lng, 0) / exits.length]) : null;
    exits.forEach((e, idx) => {
      if (mine && e.id === mine.id) return;
      let ll = [e.lat, e.lng];
      if (m) {
        let pt = real[idx];
        const d = pt.subtract(c);
        const len = Math.hypot(d.x, d.y) || 1;
        const u = len > 0.5 ? d.divideBy(len) : window.L.point(0, -1);
        for (let k = 0; k < 4 && taken.some((q) => q.distanceTo(pt) < gap); k += 1) pt = pt.add(u.multiplyBy(6));
        taken.push(pt);
        ll = m.layerPointToLatLng(pt);
      }
      const html = `<span class="vx-dot${tight ? ' sm' : ''}" title="${esc(e.name)}">${esc(shortOf(e))}</span>`;
      L.marker(ll, { icon: L.divIcon({ className: 'vx-wrap', html, iconSize: [0, 0], iconAnchor: [0, 0] }), interactive: false, keyboard: false, zIndexOffset: 300, alt: e.name }).addTo(dots);
    });
  };
  place();
  const m = map || layer._map;
  if (m) { m.on('zoomend', place); layer.on('remove', () => m.off('zoomend', place)); }
  if (!mine || typeof mine.lat !== 'number') return null;
  if (walkTo && typeof walkTo[0] === 'number') {
    // 첫 가게까지 길 따라 걷는 선(POST /api/route). 길을 못 받으면 점선 대신 얇은 직선으로 잇는다(#377).
    const a = { lat: mine.lat, lng: mine.lng };
    const b = { lat: walkTo[0], lng: walkTo[1] };
    const halo = L.polyline([], { weight: 8, color: '#fff', opacity: 0.9, lineCap: 'round', lineJoin: 'round', interactive: false }).addTo(layer);
    const ln = L.polyline([], { className: 'vx-walk', weight: 4, opacity: 0.9, lineCap: 'round', lineJoin: 'round', interactive: false }).addTo(layer);
    const paint = (r) => {
      if (!layer.hasLayer(ln)) return;
      const real = goodRoute(r);
      const path = real ? r.line : [[a.lat, a.lng], walkTo];
      ln.setLatLngs(path);
      halo.setLatLngs(real ? path : []);
      if (real) ln.setStyle({ weight: 4, opacity: 0.9 });
      else ln.setStyle({ weight: 2.5, opacity: 0.5 });
    };
    api.route(area || 'auto', a, b, 'walk').then((r) => {
      paint(r);
      // 외부 라우터가 잠깐 실패했으면 4·12·30초 뒤에 다시 묻는다(#404)
      if (!goodRoute(r)) api.routeRetry(area || 'auto', a, b, 'walk', { alive: () => layer.hasLayer(ln) }).then((x) => { if (x) paint(x); });
    });
  }
  const t = departAt ? hm(departAt) : '';
  const label = t ? tt(`여기로 나가요 · ${t}`, `Exit here · ${t}`) : tt('여기로 나가요', 'Exit here');
  // 라벨은 공연장 바깥쪽(배정 출구가 중심보다 서쪽이면 왼쪽)에 붙여 다른 출구를 가리지 않는다
  const cx = exits.length ? exits.reduce((a, e) => a + e.lng, 0) / exits.length : mine.lng;
  const side = mine.lng < cx - 1e-6 ? ' left' : '';
  const html = `<span class="vx-mine${side}"><span class="vx-dot on">${esc(shortOf(mine))}</span><b class="vx-tag num">${esc(label)}</b></span>`;
  L.marker([mine.lat, mine.lng], { icon: L.divIcon({ className: 'vx-wrap', html, iconSize: [0, 0], iconAnchor: [0, 0] }), interactive: false, keyboard: false, zIndexOffset: 900, alt: `${mine.name} ${label}` }).addTo(layer);
  return [mine.lat, mine.lng];
}
