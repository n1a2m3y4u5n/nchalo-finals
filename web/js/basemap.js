// 지도 바탕 한 곳: 기본은 네이버 지도 느낌으로 다듬은 'nc' 벡터 스타일(OpenFreeMap 기반, 키 없음, 무료).
// 주소에 ?basemap=liberty|positron|bright|nc|osm 을 붙이면 (nc = 네이버 지도 느낌, liberty 스타일을 코드로 다시 칠한 것) 바꾸고, 고른 값은 localStorage에 기억한다.
// 벡터를 못 불러오면 OSM 래스터가 그대로 남는다.
// 벡터는 maplibre-gl + maplibre-gl-leaflet 을 그때서야 불러오고, 실패하면 OSM이 그대로 남는다.
// 선·핀은 Leaflet 창(pane)이라 벡터 지도(tilePane 안) 위에 그대로 올라온다.
const KEY = 'nc.basemap';
const STYLES = ['liberty', 'positron', 'bright', 'nc'];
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
      try { localStorage.setItem(KEY, q); } catch (_) { /* private mode */ }
      return q;
    }
  }
  try {
    const s = localStorage.getItem(KEY);
    if (s && (s === 'osm' || STYLES.includes(s))) return s;
  } catch (_) { /* blocked storage */ }
  return 'nc';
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


// ---- nc: 네이버 지도 느낌(주간). OpenFreeMap liberty 스타일을 받아 색·글자·건물·POI를 코드로 덮어쓴다(키·유료 서비스 없음).
const NC = {
  land: '#F5F4F1', res: '#F2F0EC', water: '#A9D3F5', park: '#D6EAC9', wood: '#DDECD1', sand: '#F1ECDD',
  bldg: '#ECEAE5', bldgLine: '#D8D5CE',
  casing: '#E3E1DB', fill: '#FFFFFF', artFill: '#FFF4CB', artCase: '#E6CF92', expFill: '#FFD58E', expCase: '#EFA24A',
  text: '#333333', sub: '#666666', halo: '#FFFFFF',
};
const NC_DROP = /^(natural_earth|building-3d|poi_r7|poi_r1|road_one_way_arrow|road_area_pattern|park_outline|landuse_track|aeroway_runway|aeroway_taxiway)/;
function ncRoadColors(id) {
  const link = id.includes('link') ? 1 : 0;
  const cas = id.includes('casing');
  const tun = id.startsWith('tunnel_');
  let c;
  if (id.includes('motorway')) c = cas ? NC.expCase : NC.expFill;
  else if (id.includes('trunk_primary')) c = cas ? NC.artCase : NC.artFill;
  else if (id.includes('secondary_tertiary')) c = cas ? '#DAD7CF' : NC.fill;
  else if (id.includes('path_pedestrian')) c = cas ? NC.casing : '#FFFFFF';
  else c = cas ? NC.casing : NC.fill; // minor, street, service, link
  return { c, tun, link };
}
/** 줌별 값(interpolate/step의 값 자리)만 k배: 도로를 네이버처럼 조금 굵게. */
function ncScale(e, k) {
  if (typeof e === 'number') return +(e * k).toFixed(3);
  if (!Array.isArray(e)) return e;
  if (e[0] === 'interpolate') return e.map((x, i) => (i >= 3 && i % 2 === 0 ? ncScale(x, k) : x));
  return e;
}
function ncStyle(style) {
  style.layers = (style.layers || []).filter((l) => !NC_DROP.test(l.id));
  for (const l of style.layers) {
    const id = l.id;
    l.paint = l.paint || {};
    l.layout = l.layout || {};
    const P = l.paint;
    const set = (o) => Object.assign(P, o);
    if (id === 'background') set({ 'background-color': NC.land });
    else if (id === 'water' || id.startsWith('waterway')) {
      if (l.type === 'fill') set({ 'fill-color': NC.water });
      else if (l.type === 'line') set({ 'line-color': NC.water });
    } else if (id === 'park') set({ 'fill-color': NC.park, 'fill-opacity': 1, 'fill-outline-color': NC.park });
    else if (id === 'landcover_wood' || id === 'landcover_grass' || id === 'landuse_pitch') set({ 'fill-color': NC.wood, 'fill-opacity': 0.8 });
    else if (id === 'landcover_wetland' || id === 'landcover_sand') set({ 'fill-color': id === 'landcover_sand' ? NC.sand : NC.wood, 'fill-opacity': 0.7 });
    else if (id === 'landuse_cemetery') set({ 'fill-color': '#E3EBD9' });
    else if (id === 'landuse_hospital') set({ 'fill-color': '#F6E9E6' });
    else if (id === 'landuse_school') set({ 'fill-color': '#F3EEE4' });
    else if (id === 'landuse_residential') set({ 'fill-color': NC.res, 'fill-opacity': 1 });
    else if (id === 'aeroway_fill') set({ 'fill-color': '#EEECE7' });
    else if (id === 'building') {
      delete l.maxzoom;
      l.minzoom = 13.8;
      set({ 'fill-color': NC.bldg, 'fill-opacity': ['interpolate', ['linear'], ['zoom'], 13.8, 0, 14.6, 1], 'fill-outline-color': NC.bldgLine });
    } else if (/^(road|bridge|tunnel)_/.test(id) && l.type === 'line') {
      if (/rail/.test(id)) {
        set({ 'line-color': id.includes('hatching') ? '#C9C9C9' : '#B8B8B8' });
      } else {
        const { c, tun } = ncRoadColors(id);
        set({ 'line-color': c });
        if (P['line-width'] !== undefined) P['line-width'] = ncScale(P['line-width'], 1.3);
        if (tun) set({ 'line-opacity': 0.55 });
        if (id.includes('path_pedestrian') && !id.includes('casing')) { delete P['line-dasharray']; set({ 'line-color': '#E7E4DD' }); }
        if (id.includes('minor') && !id.includes('casing')) l.minzoom = Math.min(l.minzoom || 99, 13.5);
      }
    } else if (id.startsWith('boundary')) set({ 'line-color': '#C9C6BF' });
    else if (l.type === 'symbol') {
      const lay = l.layout;
      if (lay['text-font']) lay['text-font'] = [id.startsWith('label_') || id.startsWith('water') ? 'Noto Sans Bold' : 'Noto Sans Regular'];
      delete lay['text-transform'];
      delete lay['text-letter-spacing'];
      set({ 'text-color': NC.text, 'text-halo-color': NC.halo, 'text-halo-width': 1.6, 'text-halo-blur': 0.4 });
      if (id.startsWith('highway-name')) set({ 'text-color': NC.sub });
      if (id.startsWith('water') || id === 'waterway_line_label') set({ 'text-color': '#5B8DBF' });
      if (id === 'label_other') { l.minzoom = 11.5; l.filter = ['all', ['!=', ['slice', ['coalesce', ['get', 'name'], ''], -1], '가'], ['!=', ['get', 'class'], 'island']]; lay['text-size'] = ['interpolate', ['linear'], ['zoom'], 12, 12, 14, 14, 16, 17]; set({ 'text-color': '#505050' }); }
      if (id === 'label_village' || id === 'label_town') { lay['text-size'] = ['interpolate', ['linear'], ['zoom'], 9, 12, 14, 16]; }
      if (id === 'poi_transit') {
        l.filter = ['==', ['get', 'class'], 'rail'];
        l.minzoom = 13.5;
        lay['text-size'] = 12;
        set({ 'text-color': '#222222' });
      }
      if (id === 'poi_r20') { l.minzoom = 15.5; lay['text-size'] = 11.5; set({ 'text-color': NC.sub }); }
    }
  }
  return style;
}

async function addVector(map, osm, name) {
  await loadVectorLibs();
  const res = await fetch(`https://tiles.openfreemap.org/styles/${name === 'nc' ? 'liberty' : name}`);
  if (!res.ok) throw new Error(`style ${res.status}`);
  const raw = await res.json();
  const style = koreanLabels(name === 'nc' ? ncStyle(raw) : raw);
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
  if (map && map.__kakao) return L.tileLayer(); // 카카오 지도(kakao-leaflet.js): 바탕·출처는 카카오가 그린다
  const osm = L.tileLayer(OSM_URL, { maxZoom, attribution }).addTo(map);
  const name = basemapName();
  if (name !== 'osm') {
    addVector(map, osm, name).catch((e) => { try { console.warn('basemap: vector style unavailable, keeping OSM', e); } catch (_) { /* no console */ } });
  }
  return osm;
}
