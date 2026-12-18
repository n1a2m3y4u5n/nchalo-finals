// 로그인 화면 왼쪽(PC 900px 이상): 홍대·연남의 패키지 경로 여러 개를 홈 지도와 같은 바탕·선·핀으로 그린 정지 장면.
// 경로는 엔진으로 미리 만든 정적 파일(assets/login-routes.json, tools/build_login_routes.py)만 읽는다. 로그인 전에 계획 API를 부르지 않는다.
// 움직임이 없다: 선 그리기·핀 등장·반복 재생 없이 한 번 그리고 끝. 지도는 끌기·확대를 모두 끈 배경이다.
import { ensureLibs } from './ui.js';
import { useMapMode } from './map-mode.js';
import { addBasemap } from './basemap.js';
import { routeColor, PIN_ICON } from './routes-map.js';

const DATA_URL = 'assets/login-routes.json';
let cached = null;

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

async function loadData() {
  if (cached) return cached;
  const res = await fetch(DATA_URL);
  if (!res.ok) throw new Error(`login-routes HTTP ${res.status}`);
  cached = await res.json();
  return cached;
}

function pinIcon(L, kind, color) {
  const name = PIN_ICON[kind];
  return L.divIcon({
    className: 'rpin-wrap lgm-pin', iconSize: [36, 36], iconAnchor: [18, 18],
    html: `<span class="rpin" style="background:${color}">${name ? `<img src="assets/icons/pin-${name}.svg" alt="" width="18" height="18">` : '<i></i>'}</span>`,
  });
}

/**
 * .lg-art 안에 지도를 붙인다. PC 배치(왼쪽 영역이 보일 때)에서만 그리고, 휴대폰 배치에서는 아무것도 하지 않는다.
 * 돌려주는 함수를 부르면 지도와 감시를 정리한다.
 */
export function mountLoginMap(artEl) {
  if (!artEl || typeof window === 'undefined') return () => {};
  const mq = window.matchMedia('(min-width: 900px)');
  let disposed = false;
  let map = null;
  let ro = null;
  let busy = false;

  async function build() {
    if (disposed || map || busy || !mq.matches) return;
    busy = true;
    try {
      const [data] = await Promise.all([loadData(), ensureLibs(['leaflet'])]);
      if (disposed || !window.L) return;
      await useMapMode(); // 홈과 같은 바탕: 카카오(기본) 또는 Leaflet
      if (disposed) return;
      const L = window.L;
      const box = document.createElement('div');
      box.className = 'lg-mapbox';
      artEl.prepend(box);
      map = L.map(box, {
        zoomControl: false, attributionControl: true, dragging: false, scrollWheelZoom: false, doubleClickZoom: false,
        touchZoom: false, boxZoom: false, keyboard: false, tap: false, zoomSnap: 0.25, fadeAnimation: false, zoomAnimation: false,
      });
      if (map.attributionControl) map.attributionControl.setPrefix(false);
      addBasemap(map);
      const bounds = L.latLngBounds(data.bounds);
      const fit = () => { if (map) { map.invalidateSize(); map.fitBounds(bounds, { padding: [28, 28], animate: false }); } };
      map.setView(bounds.getCenter(), 15);
      fit();

      const opt = { interactive: false, lineCap: 'round', lineJoin: 'round' };
      const routes = data.routes || [];
      // 뒤 순서부터 깔고 0번(파랑)을 맨 위에: 홈에서 고른 동선이 위에 오는 것과 같다
      for (let i = routes.length - 1; i >= 0; i -= 1) {
        const on = i === 0;
        const color = loginRouteColor(i);
        L.polyline(routes[i].lines, { ...opt, color: '#fff', weight: on ? 12 : 10, opacity: 0.95 }).addTo(map);
        L.polyline(routes[i].lines, { ...opt, color, weight: on ? 8 : 6.5, opacity: 1 }).addTo(map);
      }
      // 가게 핀: 파랑 경로부터 우선, 화면에서 겹치는 핀은 하나만
      const pins = routes.flatMap((r, i) => (r.pins || []).map((p) => ({ ...p, i })));
      const placePins = () => {
        if (!map) return;
        if (map.__lgPins) map.__lgPins.forEach((m) => map.removeLayer(m));
        const xy = pins.map((p) => map.latLngToContainerPoint([p.lat, p.lng]));
        const keep = keepPins(xy, 30);
        map.__lgPins = pins.filter((_, k) => keep[k]).map((p) => L.marker([p.lat, p.lng], {
          icon: pinIcon(L, p.kind, loginRouteColor(p.i)), interactive: false, keyboard: false, zIndexOffset: 100 + (routes.length - p.i),
        }).addTo(map));
      };
      placePins();
      if ('ResizeObserver' in window) {
        let t = 0;
        ro = new ResizeObserver(() => { clearTimeout(t); t = setTimeout(() => { fit(); placePins(); }, 120); });
        ro.observe(box);
      }
    } catch (e) {
      try { console.warn('[login-map]', e); } catch (_) { /* no console */ }
    } finally {
      busy = false;
    }
  }

  const onMq = () => { if (mq.matches) build(); };
  mq.addEventListener('change', onMq);
  build();

  return () => {
    disposed = true;
    mq.removeEventListener('change', onMq);
    if (ro) ro.disconnect();
    if (map) { try { map.remove(); } catch (_) { /* already gone */ } }
    map = null;
  };
}
