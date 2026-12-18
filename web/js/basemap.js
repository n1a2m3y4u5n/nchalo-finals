// 지도 바탕 한 곳: 기본은 OSM 래스터 타일(지금과 같음). 주소에 ?basemap=liberty|positron|bright 를 붙이면
// OpenFreeMap 벡터 스타일(키 없음, 무료)로 바꾼다. 고른 값은 localStorage에 기억하고, ?basemap=osm 으로 되돌린다.
// 벡터는 maplibre-gl + maplibre-gl-leaflet 을 그때서야 불러오고, 실패하면 OSM이 그대로 남는다.
// 선·핀은 Leaflet 창(pane)이라 벡터 지도(tilePane 안) 위에 그대로 올라온다.
const KEY = 'nc.basemap';
const STYLES = ['liberty', 'positron', 'bright'];
const ML_JS = 'https://cdn.jsdelivr.net/npm/maplibre-gl@5.9.0/dist/maplibre-gl.js';
const ML_CSS = 'https://cdn.jsdelivr.net/npm/maplibre-gl@5.9.0/dist/maplibre-gl.css';
const PLUGIN_JS = 'https://cdn.jsdelivr.net/npm/@maplibre/maplibre-gl-leaflet@0.1.4/leaflet-maplibre-gl.js';
const OSM_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const VEC_ATTR = '&copy; <a href="https://openmaptiles.org/" target="_blank" rel="noopener">OpenMapTiles</a> &copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>';

/** 지금 쓸 바탕 이름: 'osm' 또는 STYLES 중 하나. 주소 값이 우선이고, 올바른 값이면 기억해 둔다. */
export function basemapName() {
  let q = null;
  try { q = new URLSearchParams(location.search).get('basemap'); } catch (_) { /* no URL API */ }
  if (q) {
    q = q.toLowerCase();
    const ok = q === 'osm' || STYLES.includes(q);
    if (ok) {
      try { if (q === 'osm') localStorage.removeItem(KEY); else localStorage.setItem(KEY, q); } catch (_) { /* private mode */ }
      return q;
    }
  }
  try {
    const s = localStorage.getItem(KEY);
    if (s && STYLES.includes(s)) return s;
  } catch (_) { /* blocked storage */ }
  return 'osm';
}

const loaded = {};
function loadOnce(tag, url) {
  if (loaded[url]) return loaded[url];
  loaded[url] = new Promise((resolve, reject) => {
    const el = document.createElement(tag);
    if (tag === 'link') { el.rel = 'stylesheet'; el.href = url; } else { el.src = url; }
    el.crossOrigin = '';
    el.onload = () => resolve();
    el.onerror = () => { delete loaded[url]; reject(new Error(`load ${url}`)); };
    document.head.appendChild(el);
  });
  return loaded[url];
}
async function loadVectorLibs() {
  await Promise.all([loadOnce('link', ML_CSS), loadOnce('script', ML_JS)]);
  await loadOnce('script', PLUGIN_JS); // maplibre-gl 이 먼저 있어야 한다
  if (!window.L || !window.L.maplibreGL) throw new Error('maplibre-gl-leaflet missing');
}

/** 글자는 한글 이름(name:ko)을 먼저, 없으면 원래 이름. */
function koreanLabels(style) {
  for (const l of style.layers || []) {
    const tf = l.layout && l.layout['text-field'];
    if (tf === undefined) continue;
    const s = JSON.stringify(tf);
    if (s.includes('name') && !s.includes('"ref"')) l.layout['text-field'] = ['coalesce', ['get', 'name:ko'], ['get', 'name']];
  }
  return style;
}

async function addVector(map, osm, name) {
  await loadVectorLibs();
  const res = await fetch(`https://tiles.openfreemap.org/styles/${name}`);
  if (!res.ok) throw new Error(`style ${res.status}`);
  const style = koreanLabels(await res.json());
  if (!map._mapPane) return; // 그 사이 화면이 지도를 지웠다
  if (!map._loaded) await new Promise((r) => map.once('load', r));
  if (!map._mapPane) return;
  const L = window.L;
  const gl = L.maplibreGL({ style, attributionControl: { customAttribution: VEC_ATTR } }).addTo(map);
  map.getContainer().classList.add('bm-vector'); // 래스터용 채도 필터를 벡터에는 쓰지 않는다(css)
  const glMap = gl.getMaplibreMap();
  glMap.once('load', () => { if (map.hasLayer(osm)) map.removeLayer(osm); });
}

/**
 * 지도에 바탕을 깐다. 항상 OSM 래스터를 먼저 깔고(즉시 보임), 벡터를 골랐으면 준비되는 대로 그 위에 올린 뒤 OSM을 걷는다.
 * 돌려주는 값은 OSM 타일 층(stage.js의 타일 실패 감시가 쓴다).
 */
export function addBasemap(map, { maxZoom = 19, attribution = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' } = {}) {
  const L = window.L;
  const osm = L.tileLayer(OSM_URL, { maxZoom, attribution }).addTo(map);
  const name = basemapName();
  if (name !== 'osm') {
    addVector(map, osm, name).catch((e) => { try { console.warn('basemap: vector style unavailable, keeping OSM', e); } catch (_) { /* no console */ } });
  }
  return osm;
}
