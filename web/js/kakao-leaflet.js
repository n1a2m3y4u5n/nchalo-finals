// 카카오맵 위에 얹은 Leaflet 호환 층(이 앱이 실제로 쓰는 L.* 만). map-mode.js 가 카카오 모드일 때 window.L 을 이것으로 바꾼다.
// 화면 코드는 그대로 L.map / L.polyline / L.marker(divIcon) / L.layerGroup·featureGroup / L.circleMarker / L.polygon /
// L.latLngBounds / L.point 를 부르고, 이름표 자리 계산(latLngToContainerPoint·containerPointToLatLng)도 같은 값을 받는다.
// 선 모양은 Leaflet 처럼 CSS 클래스(path.leg-walk 같은)가 정한다: 지도 안 숨은 SVG 에 같은 클래스의 path 를 두고 계산된 색·굵기·투명도를 읽는다.
// 카카오는 정수 확대 단계만 있다(Leaflet 확대 = 20 - 카카오 level). 바탕 지도 출처 표기는 카카오 로고가 대신한다.
const K = () => window.kakao.maps;
const lvl = (z) => Math.max(1, Math.min(14, Math.round(20 - z)));
const SVGNS = 'http://www.w3.org/2000/svg';

class Evented {
  constructor() { this._ev = {}; }
  on(types, fn, ctx) {
    if (typeof types === 'object') { Object.entries(types).forEach(([t, f]) => this.on(t, f)); return this; }
    String(types).split(/\s+/).filter(Boolean).forEach((t) => { (this._ev[t] = this._ev[t] || []).push({ fn, ctx }); });
    return this;
  }
  off(types, fn) {
    if (!types) { this._ev = {}; return this; }
    String(types).split(/\s+/).filter(Boolean).forEach((t) => { this._ev[t] = fn ? (this._ev[t] || []).filter((x) => x.fn !== fn && x.fn._orig !== fn) : []; });
    return this;
  }
  once(types, fn) {
    String(types).split(/\s+/).filter(Boolean).forEach((t) => { const w = (e) => { this.off(t, w); fn.call(this, e); }; w._orig = fn; this.on(t, w); });
    return this;
  }
  fire(t, e = {}) { (this._ev[t] || []).slice().forEach((x) => { try { x.fn.call(x.ctx || this, { type: t, target: this, ...e }); } catch (err) { console.warn('[kmap]', t, err); } }); return this; }
  listens(t) { return !!(this._ev[t] && this._ev[t].length); }
}

export class Point {
  constructor(x, y) { this.x = +x; this.y = +y; }
  clone() { return new Point(this.x, this.y); }
  add(p) { p = pt(p); return new Point(this.x + p.x, this.y + p.y); }
  subtract(p) { p = pt(p); return new Point(this.x - p.x, this.y - p.y); }
  multiplyBy(k) { return new Point(this.x * k, this.y * k); }
  divideBy(k) { return new Point(this.x / k, this.y / k); }
  distanceTo(p) { p = pt(p); return Math.hypot(p.x - this.x, p.y - this.y); }
  round() { return new Point(Math.round(this.x), Math.round(this.y)); }
  equals(p) { p = pt(p); return p.x === this.x && p.y === this.y; }
}
const pt = (p) => (p instanceof Point ? p : Array.isArray(p) ? new Point(p[0], p[1]) : new Point(p.x, p.y));

export class LatLng {
  constructor(lat, lng) { this.lat = +lat; this.lng = +lng; }
  equals(o) { o = ll(o); return Math.abs(o.lat - this.lat) < 1e-9 && Math.abs(o.lng - this.lng) < 1e-9; }
  distanceTo(o) {
    o = ll(o);
    const R = 6371000; const r = (d) => (d * Math.PI) / 180;
    const x = Math.sin(r(o.lat - this.lat) / 2) ** 2 + Math.cos(r(this.lat)) * Math.cos(r(o.lat)) * Math.sin(r(o.lng - this.lng) / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(x));
  }
  toString() { return `LatLng(${this.lat}, ${this.lng})`; }
}
const ll = (a, b) => {
  if (a instanceof LatLng) return a;
  if (typeof b === 'number') return new LatLng(a, b);
  if (Array.isArray(a)) return new LatLng(a[0], a[1]);
  if (a && typeof a.getLat === 'function') return new LatLng(a.getLat(), a.getLng());
  if (a && typeof a.lat === 'number') return new LatLng(a.lat, a.lng != null ? a.lng : a.lon);
  return null;
};
const kll = (p) => { const q = ll(p); return new (K().LatLng)(q.lat, q.lng); };
const isFlat = (a) => !a.length || !Array.isArray(a[0]) || typeof a[0][0] === 'number';
const isPt = (a) => a instanceof LatLng || (Array.isArray(a) && typeof a[0] === 'number') || (a && typeof a.lat === 'number');
/** [[lat,lng]...] 또는 [[[lat,lng]...], ...] -> 선 조각 목록 */
const pieces = (a) => (!a || !a.length ? [] : isPt(a[0]) ? [a.map((p) => ll(p))] : a.flatMap((x) => pieces(x)));

export class LatLngBounds {
  constructor(a, b) { this._sw = null; this._ne = null; if (b) { this.extend(a); this.extend(b); } else if (a) (Array.isArray(a) && !isPt(a) ? a : [a]).forEach((p) => this.extend(p)); }
  extend(p) {
    if (!p) return this;
    if (p instanceof LatLngBounds) { if (p.isValid()) { this.extend(p._sw); this.extend(p._ne); } return this; }
    if (Array.isArray(p) && !isPt(p)) { p.forEach((x) => this.extend(x)); return this; }
    const q = ll(p);
    if (!q || Number.isNaN(q.lat) || Number.isNaN(q.lng)) return this;
    if (!this._sw) { this._sw = new LatLng(q.lat, q.lng); this._ne = new LatLng(q.lat, q.lng); return this; }
    this._sw = new LatLng(Math.min(this._sw.lat, q.lat), Math.min(this._sw.lng, q.lng));
    this._ne = new LatLng(Math.max(this._ne.lat, q.lat), Math.max(this._ne.lng, q.lng));
    return this;
  }
  isValid() { return !!this._sw; }
  getSouthWest() { return this._sw; }
  getNorthEast() { return this._ne; }
  getNorthWest() { return new LatLng(this._ne.lat, this._sw.lng); }
  getSouthEast() { return new LatLng(this._sw.lat, this._ne.lng); }
  getNorth() { return this._ne.lat; } getSouth() { return this._sw.lat; } getEast() { return this._ne.lng; } getWest() { return this._sw.lng; }
  getCenter() { return new LatLng((this._sw.lat + this._ne.lat) / 2, (this._sw.lng + this._ne.lng) / 2); }
  contains(p) {
    if (p instanceof LatLngBounds) return this.contains(p._sw) && this.contains(p._ne);
    const q = ll(p);
    return !!this._sw && q.lat >= this._sw.lat && q.lat <= this._ne.lat && q.lng >= this._sw.lng && q.lng <= this._ne.lng;
  }
  intersects(b) { return this.isValid() && b.isValid() && !(b._sw.lat > this._ne.lat || b._ne.lat < this._sw.lat || b._sw.lng > this._ne.lng || b._ne.lng < this._sw.lng); }
  pad(r) { const h = (this._ne.lat - this._sw.lat) * r; const w = (this._ne.lng - this._sw.lng) * r; return new LatLngBounds([this._sw.lat - h, this._sw.lng - w], [this._ne.lat + h, this._ne.lng + w]); }
}
const toBounds = (b) => (b instanceof LatLngBounds ? b : new LatLngBounds(b));

// ------------------------------------------------------------------ 층
class Layer extends Evented {
  constructor(opts = {}) { super(); this.options = { ...opts }; this._map = null; this._groups = new Set(); }
  addTo(target) {
    if (target instanceof LayerGroup) { target.addLayer(this); return this; }
    if (target && target.__kakao) this._attach(target);
    return this;
  }
  _attach(map) {
    if (this._map === map) return;
    if (this._map) this._detach();
    this._map = map;
    map._layers.add(this);
    this._onAdd(map);
    this.fire('add');
  }
  _detach() {
    const m = this._map;
    if (!m) return;
    this._onRemove(m);
    m._layers.delete(this);
    this._map = null;
    this.fire('remove');
  }
  remove() { this._detach(); this._groups.forEach((g) => g._layers.delete(this)); this._groups.clear(); return this; }
  removeFrom(x) { if (x instanceof LayerGroup) x.removeLayer(this); else this.remove(); return this; }
  _onAdd() {} _onRemove() {}
  bindTooltip(text) { this._tip = text; this._applyTip(); return this; }
  setTooltipContent(text) { this._tip = text; this._applyTip(); return this; }
  unbindTooltip() { this._tip = null; this._applyTip(); return this; }
  openTooltip() { return this; } closeTooltip() { return this; }
  _applyTip() {}
  bindPopup(html, o) { this._popup = html; this._popupOpt = o || {}; if (!this._popBound) { this._popBound = true; this.on('click', () => this.openPopup()); } return this; }
  setPopupContent(html) { this._popup = html; return this; }
  openPopup() { if (this._map && this._popup != null) this._map._openPopup(this._popup, this.getLatLng ? this.getLatLng() : this.getBounds().getCenter(), this); return this; }
  closePopup() { if (this._map) this._map.closePopup(); return this; }
  getPane() { return this._map ? this._map._root : null; }
}

export class LayerGroup extends Layer {
  constructor(layers = [], opts) { super(opts); this._layers = new Set(); (layers || []).forEach((l) => this.addLayer(l)); }
  addLayer(l) { if (!l) return this; this._layers.add(l); l._groups.add(this); if (this._map) l._attach(this._map); return this; }
  removeLayer(l) { if (!l) return this; this._layers.delete(l); l._groups.delete(this); l._detach(); return this; }
  hasLayer(l) { return this._layers.has(l); }
  clearLayers() { [...this._layers].forEach((l) => this.removeLayer(l)); return this; }
  eachLayer(fn, ctx) { [...this._layers].forEach((l) => fn.call(ctx, l)); return this; }
  getLayers() { return [...this._layers]; }
  _onAdd(map) { this._layers.forEach((l) => l._attach(map)); }
  _onRemove() { this._layers.forEach((l) => l._detach()); }
  setStyle(s) { this._layers.forEach((l) => l.setStyle && l.setStyle(s)); return this; }
  bringToFront() { this._layers.forEach((l) => l.bringToFront && l.bringToFront()); return this; }
  getBounds() { const b = new LatLngBounds(); this._layers.forEach((l) => { if (l.getBounds) b.extend(l.getBounds()); else if (l.getLatLng) b.extend(l.getLatLng()); }); return b; }
}
export class FeatureGroup extends LayerGroup {}

// ------------------------------------------------------------------표시(divIcon)
class DivIcon { constructor(o = {}) { this.options = { iconSize: [12, 12], className: 'leaflet-div-icon', html: '', ...o }; } }

let zTop = 0;
export class Marker extends Layer {
  constructor(latlng, opts = {}) { super({ interactive: true, zIndexOffset: 0, opacity: 1, ...opts }); this._ll = ll(latlng); this._icon = null; }
  getLatLng() { return this._ll; }
  setLatLng(p) { this._ll = ll(p); if (this._ov) this._ov.setPosition(kll(this._ll)); this.fire('move', { latlng: this._ll }); return this; }
  setZIndexOffset(z) { this.options.zIndexOffset = z; if (this._ov) this._ov.setZIndex(5000 + (z || 0)); return this; }
  setOpacity(o) { this.options.opacity = o; if (this._icon) this._icon.style.opacity = o === 1 ? '' : String(o); return this; }
  setIcon(icon) { this.options.icon = icon; if (this._map) { const m = this._map; this._onRemove(m); this._onAdd(m); } return this; }
  getElement() { return this._icon; }
  getIcon() { return this.options.icon; }
  _build() {
    const io = (this.options.icon && this.options.icon.options) || { className: 'kmap-default-pin', iconSize: [14, 14], html: '' };
    const size = io.iconSize ? pt(io.iconSize) : null;
    const anchor = io.iconAnchor ? pt(io.iconAnchor) : size ? size.divideBy(2) : new Point(0, 0);
    const el = document.createElement('div');
    el.className = `leaflet-marker-icon ${io.className || ''}${this.options.interactive ? ' leaflet-interactive' : ''}`.trim();
    el.style.cssText = `position:absolute;left:0;top:0;margin-left:${-anchor.x}px;margin-top:${-anchor.y}px;${size ? `width:${size.x}px;height:${size.y}px;` : ''}pointer-events:${this.options.interactive ? 'auto' : 'none'};`;
    if (io.html instanceof Element) el.appendChild(io.html); else el.innerHTML = io.html || '';
    if (this.options.title) el.title = this.options.title;
    if (this.options.alt) el.setAttribute('aria-label', this.options.alt);
    if (this.options.opacity !== 1) el.style.opacity = String(this.options.opacity);
    if (this.options.interactive) {
      el.addEventListener('click', (e) => { e.stopPropagation(); this.fire('click', { latlng: this._ll, originalEvent: e }); });
      ['mouseover', 'mouseout'].forEach((t) => el.addEventListener(t, (e) => this.fire(t, { originalEvent: e })));
    }
    const wrap = document.createElement('div');
    wrap.className = 'kmap-ov';
    wrap.style.cssText = 'position:relative;width:0;height:0;';
    wrap.appendChild(el);
    return { el, wrap };
  }
  _onAdd(map) {
    const { el, wrap } = this._build();
    this._icon = el;
    this._applyTip();
    this._ov = new (K().CustomOverlay)({ position: kll(this._ll), content: wrap, xAnchor: 0, yAnchor: 0, zIndex: 5000 + (this.options.zIndexOffset || 0), clickable: !!this.options.interactive });
    this._ov.setMap(map._k);
  }
  _onRemove() { if (this._ov) this._ov.setMap(null); this._ov = null; this._icon = null; }
  _applyTip() { if (this._icon && this._tip != null) this._icon.title = String(this._tip).replace(/<[^>]+>/g, ''); }
  getBounds() { return new LatLngBounds([this._ll]); }
}

/** 반지름이 화면 px 인 원(circleMarker). */
export class CircleMarker extends Marker {
  constructor(latlng, opts = {}) { super(latlng, { radius: 10, color: '#3388ff', weight: 3, opacity: 1, fill: true, fillColor: null, fillOpacity: 0.2, interactive: true, ...opts }); }
  setRadius(r) { this.options.radius = r; this._paint(); return this; }
  getRadius() { return this.options.radius; }
  setStyle(s) { Object.assign(this.options, s); this._paint(); return this; }
  bringToFront() { return this.setZIndexOffset(++zTop); }
  bringToBack() { return this.setZIndexOffset(-1000); }
  _build() {
    const el = document.createElement('div');
    el.className = `kmap-circle${this.options.className ? ` ${this.options.className}` : ''}${this.options.interactive ? ' leaflet-interactive' : ''}`;
    if (this.options.interactive) el.addEventListener('click', (e) => { e.stopPropagation(); this.fire('click', { latlng: this._ll, originalEvent: e }); });
    const wrap = document.createElement('div');
    wrap.style.cssText = 'position:relative;width:0;height:0;';
    wrap.appendChild(el);
    this._el = el;
    this._paint();
    return { el, wrap };
  }
  _paint() {
    const el = this._el; const o = this.options;
    if (!el) return;
    const d = o.radius * 2;
    const fc = o.fillColor || o.color;
    el.style.cssText = `position:absolute;left:${-o.radius}px;top:${-o.radius}px;width:${d}px;height:${d}px;box-sizing:border-box;border-radius:50%;`
      + `border:${o.stroke === false ? 0 : o.weight}px solid ${o.color};${o.fill === false ? '' : `background:${fc};`}pointer-events:${o.interactive ? 'auto' : 'none'};`;
    if (o.stroke !== false && o.opacity !== 1) el.style.borderColor = withAlpha(o.color, o.opacity);
    if (o.fill !== false) el.style.background = withAlpha(fc, o.fillOpacity);
  }
}
function withAlpha(c, a) {
  if (a == null || a >= 1) return c;
  const p = document.createElement('span'); p.style.color = c; document.body.appendChild(p);
  const rgb = getComputedStyle(p).color; p.remove();
  const m = /rgba?\(([^)]+)\)/.exec(rgb);
  if (!m) return c;
  const [r, g, b, a0 = 1] = m[1].split(',').map((x) => parseFloat(x));
  return `rgba(${r},${g},${b},${a0 * a})`;
}

// ------------------------------------------------------------------ 선·면: 모양은 같은 클래스의 숨은 SVG path 에서 읽는다(CSS 가 Leaflet 과 똑같이 이긴다)
export class Polyline extends Layer {
  constructor(latlngs, opts = {}) { super({ color: '#3388ff', weight: 3, opacity: 1, interactive: true, lineCap: 'round', lineJoin: 'round', ...opts }); this._lls = latlngs || []; this._shapes = []; this._fill = false; }
  getLatLngs() { return this._lls; }
  setLatLngs(a) { this._lls = a || []; if (this._map) this._draw(); return this; }
  addLatLng(p) { if (Array.isArray(this._lls) && (this._lls.length === 0 || isPt(this._lls[0]))) this._lls.push(p); if (this._map) this._draw(); return this; }
  isEmpty() { return !pieces(this._lls).some((x) => x.length); }
  getBounds() { return new LatLngBounds(pieces(this._lls).flat()); }
  getCenter() { return this.getBounds().getCenter(); }
  setStyle(s) { Object.assign(this.options, s); this._probeAttrs(); this._paint(); return this; }
  getElement() { return this._probe; }
  bringToFront() { this._z = ++zTop; this._shapes.forEach((x) => x.setZIndex(this._z)); return this; }
  bringToBack() { this._z = -(++zTop); this._shapes.forEach((x) => x.setZIndex(this._z)); return this; }
  redraw() { if (this._map) this._draw(); return this; }
  _probeAttrs() {
    const p = this._probe; const o = this.options;
    if (!p) return;
    p.setAttribute('class', `${o.className || ''}${o.interactive ? ' leaflet-interactive' : ''}`.trim());
    p.setAttribute('stroke', o.stroke === false ? 'none' : (o.color || '#3388ff'));
    p.setAttribute('stroke-width', String(o.weight));
    p.setAttribute('stroke-opacity', String(o.opacity));
    p.setAttribute('fill', this._fill && o.fill !== false ? (o.fillColor || o.color || '#3388ff') : 'none');
    p.setAttribute('fill-opacity', String(o.fillOpacity != null ? o.fillOpacity : 0.2));
  }
  _style() {
    const cs = getComputedStyle(this._probe);
    const op = parseFloat(cs.opacity);
    const k = Number.isNaN(op) ? 1 : op;
    const hidden = cs.display === 'none'; // 틀(.kmap-probes)은 숨겨 두므로 visibility·부모 opacity 는 보지 않는다
    const sw = parseFloat(cs.strokeWidth);
    return {
      strokeColor: cs.stroke && cs.stroke !== 'none' ? cs.stroke : '#000000',
      strokeWeight: cs.stroke === 'none' ? 0 : (Number.isNaN(sw) ? this.options.weight : sw),
      strokeOpacity: hidden || cs.stroke === 'none' ? 0 : (parseFloat(cs.strokeOpacity) || 0) * k,
      fillColor: cs.fill && cs.fill !== 'none' ? cs.fill : '#000000',
      fillOpacity: hidden || cs.fill === 'none' ? 0 : (parseFloat(cs.fillOpacity) || 0) * k,
    };
  }
  _paint() { if (!this._probe || !this._shapes.length) return; const s = this._style(); this._shapes.forEach((x) => x.setOptions(this._fill ? s : { strokeColor: s.strokeColor, strokeWeight: s.strokeWeight, strokeOpacity: s.strokeOpacity })); }
  _draw() {
    this._shapes.forEach((x) => x.setMap(null));
    const s = this._style();
    const Ctor = this._fill ? K().Polygon : K().Polyline;
    this._shapes = pieces(this._lls).filter((x) => x.length >= (this._fill ? 3 : 2)).map((path) => {
      const o = { path: path.map((p) => new (K().LatLng)(p.lat, p.lng)), strokeStyle: 'solid', zIndex: this._z, ...(this._fill ? s : { strokeColor: s.strokeColor, strokeWeight: s.strokeWeight, strokeOpacity: s.strokeOpacity }) };
      const shape = new Ctor(o);
      shape.setMap(this._map._k);
      if (this.options.interactive) K().event.addListener(shape, 'click', (e) => this.fire('click', { latlng: e && e.latLng ? ll(e.latLng) : null }));
      return shape;
    });
  }
  _onAdd(map) {
    this._z = this._z != null ? this._z : ++zTop;
    const p = document.createElementNS(SVGNS, 'path');
    map._probes.appendChild(p);
    this._probe = p;
    this._probeAttrs();
    this._mo = new MutationObserver(() => this._paint());
    this._mo.observe(p, { attributes: true, attributeFilter: ['class', 'style'] });
    this._draw();
  }
  _onRemove() {
    this._shapes.forEach((x) => x.setMap(null));
    this._shapes = [];
    if (this._mo) this._mo.disconnect();
    if (this._probe) this._probe.remove();
    this._probe = null;
  }
}
export class Polygon extends Polyline {
  constructor(latlngs, opts = {}) { super(latlngs, { fill: true, fillOpacity: 0.2, ...opts }); this._fill = true; }
}

// ------------------------------------------------------------------ 지도
class Control {
  constructor(o = {}) { this.options = { position: 'topright', ...o }; }
  addTo(map) { this._map = map; this._el = map._zoomControl(this.options.position, this.options); return this; }
  remove() { if (this._el) this._el.remove(); return this; }
}

/** 카카오 지도 기본 축척(10px)만 숨기고 카카오 로고는 그대로 둔다. */
function hideKakaoScale(el) {
  const isScaleText = (s) => /^\d+(?:\.\d+)?\s*(?:m|km)$/i.test(String(s || '').trim());
  const hide = () => {
    el.querySelectorAll('div, span').forEach((n) => {
      if (n.querySelector('a, img') || !isScaleText(n.textContent)) return;
      const p = n.parentElement;
      const box = p && !p.querySelector('a, img') && isScaleText(p.textContent) ? p : n;
      box.style.display = 'none';
    });
  };
  hide();
  const mo = new MutationObserver(hide);
  mo.observe(el, { childList: true, subtree: true });
  return () => mo.disconnect();
}

export class KMap extends Evented {
  constructor(el, opts = {}) {
    super();
    if (typeof el === 'string') el = document.getElementById(el);
    this.__kakao = true;
    this.options = { zoomControl: true, dragging: true, scrollWheelZoom: true, doubleClickZoom: true, touchZoom: true, ...opts };
    this._container = el;
    el.__ncmap = this; // 시험·점검용
    this._layers = new Set();
    el.classList.add('kmap', 'leaflet-container');
    if (!document.getElementById('kmap-css')) {
      const st = document.createElement('style');
      st.id = 'kmap-css';
      st.textContent = '.kmap img, .kmap svg { max-width: none !important; max-height: none !important; } .kmap-default-pin { border-radius: 50%; background: #1f5bff; border: 2px solid #fff; box-sizing: border-box; } .kmap-pop { position: relative; transform: translate(-50%, calc(-100% - 14px)); } .kmap-pop .leaflet-popup-content-wrapper { box-shadow: 0 3px 14px rgba(0,0,0,.25); padding: 1px; text-align: left; } .kmap-pop .leaflet-popup-tip-container { position: absolute; left: 50%; margin-left: -20px; }';
      document.head.appendChild(st);
    }
    const center = opts.center ? kll(opts.center) : new (K().LatLng)(37.5665, 126.978);
    // 카카오의 scrollwheel 은 '휠 확대'와 '두 손가락 확대'를 한 스위치로 쥔다(false 면 휴대폰 핀치도 꺼진다, 12-18 실기기).
    // 그래서 확대(휠·터치·더블탭) 중 하나라도 켜져 있으면 켜 두고, 휠만 따로 막는다(페이지 스크롤을 지도가 가로채지 않게).
    const wheel = !!this.options.scrollWheelZoom;
    const pinch = this.options.touchZoom !== false;
    const zoomable = wheel || pinch || this.options.doubleClickZoom !== false;
    this._k = new (K().Map)(el, { center, level: opts.zoom != null ? lvl(opts.zoom) : 5, draggable: this.options.dragging !== false, scrollwheel: zoomable, disableDoubleClickZoom: this.options.doubleClickZoom === false });
    this._stopScale = hideKakaoScale(el);
    this._k.setZoomable(zoomable);
    if (zoomable && !wheel) el.addEventListener('wheel', (e) => e.stopPropagation(), { capture: true });
    // 끌어서 이동이 꺼진 작은 지도(AI 상담 미니 지도)는 한 손가락은 화면 스크롤, 두 손가락은 지도 확대로 나눈다
    if (this.options.dragging === false && el.firstElementChild) el.firstElementChild.style.touchAction = 'pan-x pan-y';
    this._root = el.firstElementChild || el;
    this._mapPane = this._root;
    // 선 모양을 읽는 숨은 SVG(.leaflet-pane 안이라 Leaflet 용 CSS 가 그대로 걸린다)
    const pane = document.createElement('div');
    pane.className = 'leaflet-pane leaflet-overlay-pane kmap-probes';
    pane.setAttribute('aria-hidden', 'true');
    pane.style.cssText = 'position:absolute;left:-10px;top:-10px;width:1px;height:1px;overflow:hidden;opacity:0;pointer-events:none;';
    const svg = document.createElementNS(SVGNS, 'svg');
    pane.appendChild(svg);
    el.appendChild(pane);
    this._probes = svg;
    this.attributionControl = { setPrefix() { return this; }, addAttribution() { return this; }, removeAttribution() { return this; }, addTo() { return this; }, remove() { return this; } };
    this.zoomControl = this.options.zoomControl ? new Control({ position: 'topleft' }).addTo(this) : null;
    this._lastZ = this.getZoom();
    this._kev = [];
    const on = (t, fn) => { K().event.addListener(this._k, t, fn); this._kev.push([t, fn]); };
    on('idle', () => { if (!this._loaded) return; const z = this.getZoom(); if (z !== this._lastZ) { this._lastZ = z; this.fire('zoomend'); } this.fire('moveend'); });
    on('zoom_start', () => this.fire('zoomstart'));
    on('dragstart', () => this.fire('movestart dragstart'));
    on('dragend', () => this.fire('dragend'));
    on('click', (e) => { this.closePopup(); this.fire('click', { latlng: e && e.latLng ? ll(e.latLng) : null }); });
    this._loaded = true;
    if (opts.center && opts.zoom != null) this.fire('load');
  }
  getContainer() { return this._container; }
  getPane() { return this._root; }
  getPanes() { return { mapPane: this._root, overlayPane: this._root, markerPane: this._root }; }
  whenReady(fn, ctx) { fn.call(ctx || this, { target: this }); return this; }
  getZoom() { return 20 - this._k.getLevel(); }
  getMinZoom() { return 6; } getMaxZoom() { return 19; }
  setZoom(z) { this._k.setLevel(lvl(z)); return this; }
  zoomIn(d = 1) { return this.setZoom(this.getZoom() + d); }
  zoomOut(d = 1) { return this.setZoom(this.getZoom() - d); }
  getCenter() { return ll(this._k.getCenter()); }
  getBounds() { const b = this._k.getBounds(); return new LatLngBounds(ll(b.getSouthWest()), ll(b.getNorthEast())); }
  getSize() { return new Point(this._container.clientWidth, this._container.clientHeight); }
  setView(c, z) { if (z != null) this._k.setLevel(lvl(z)); if (c) this._k.setCenter(kll(c)); if (!this._fired) { this._fired = true; this.fire('load'); } return this; }
  panTo(c) { this._k.setCenter(kll(c)); return this; }
  flyTo(c, z) { return this.setView(c, z); }
  panBy(off) { const o = pt(off); const s = this.getSize(); this._k.setCenter(kll(this.containerPointToLatLng([s.x / 2 + o.x, s.y / 2 + o.y]))); return this; }
  fitBounds(b, o = {}) {
    b = toBounds(b);
    if (!b.isValid()) return this;
    const p = o.padding ? pt(o.padding) : new Point(0, 0);
    const tl = o.paddingTopLeft ? pt(o.paddingTopLeft) : p;
    const br = o.paddingBottomRight ? pt(o.paddingBottomRight) : p;
    this._k.relayout();
    const kb = new (K().LatLngBounds)(kll(b.getSouthWest()), kll(b.getNorthEast()));
    if (b.getSouthWest().equals(b.getNorthEast())) this._k.setCenter(kll(b.getCenter()));
    else this._k.setBounds(kb, tl.y, br.x, br.y, tl.x);
    if (o.maxZoom != null && this.getZoom() > o.maxZoom) this._k.setLevel(lvl(o.maxZoom));
    if (!this._fired) { this._fired = true; this.fire('load'); }
    return this;
  }
  flyToBounds(b, o) { return this.fitBounds(b, o); }
  latLngToContainerPoint(p) { const q = this._k.getProjection().containerPointFromCoords(kll(p)); return new Point(q.x, q.y); }
  containerPointToLatLng(p) { const q = pt(p); return ll(this._k.getProjection().coordsFromContainerPoint(new (K().Point)(q.x, q.y))); }
  latLngToLayerPoint(p) { return this.latLngToContainerPoint(p); }
  layerPointToLatLng(p) { return this.containerPointToLatLng(p); }
  mouseEventToLatLng(e) { const r = this._container.getBoundingClientRect(); return this.containerPointToLatLng([e.clientX - r.left, e.clientY - r.top]); }
  invalidateSize() { if (this._loaded) this._k.relayout(); return this; }
  addLayer(l) { l.addTo(this); return this; }
  removeLayer(l) { if (l) l.remove(); return this; }
  hasLayer(l) { return !!l && l._map === this; }
  eachLayer(fn, ctx) { [...this._layers].forEach((l) => fn.call(ctx, l)); return this; }
  addControl(c) { c.addTo(this); return this; }
  removeControl(c) { c.remove(); return this; }
  closePopup() { if (this._pop) { this._pop.setMap(null); this._pop = null; } return this; }
  openPopup(html, at) { return this._openPopup(html, ll(at)); }
  _openPopup(html, at) {
    this.closePopup();
    const w = document.createElement('div');
    w.style.cssText = 'position:relative;width:0;height:0;';
    w.innerHTML = `<div class="leaflet-popup kmap-pop"><div class="leaflet-popup-content-wrapper"><div class="leaflet-popup-content">${html}</div></div><div class="leaflet-popup-tip-container"><div class="leaflet-popup-tip"></div></div><a class="leaflet-popup-close-button" role="button" aria-label="닫기" href="#">×</a></div>`;
    w.querySelector('.leaflet-popup-close-button').addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); this.closePopup(); });
    w.addEventListener('click', (e) => e.stopPropagation());
    this._pop = new (K().CustomOverlay)({ position: kll(at), content: w, xAnchor: 0, yAnchor: 0, zIndex: 20000, clickable: true });
    this._pop.setMap(this._k);
    return this;
  }
  /** +/− 단추(Leaflet 과 같은 클래스·자리라 stage.css 규칙을 그대로 받는다). */
  _zoomControl(position = 'topleft', o = {}) {
    const [v, h] = position.replace('top', 'top ').replace('bottom', 'bottom ').split(' ');
    const box = document.createElement('div');
    box.className = `leaflet-${v} leaflet-${h} kmap-ctl`;
    box.style.zIndex = '1000';
    box.innerHTML = `<div class="leaflet-control-zoom leaflet-bar leaflet-control"><a class="leaflet-control-zoom-in" href="#" title="${o.zoomInTitle || '확대'}" role="button" aria-label="${o.zoomInTitle || '확대'}">+</a><a class="leaflet-control-zoom-out" href="#" title="${o.zoomOutTitle || '축소'}" role="button" aria-label="${o.zoomOutTitle || '축소'}">&#x2212;</a></div>`;
    box.querySelector('.leaflet-control-zoom-in').addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); this._k.setLevel(Math.max(1, this._k.getLevel() - 1), { animate: true }); });
    box.querySelector('.leaflet-control-zoom-out').addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); this._k.setLevel(Math.min(14, this._k.getLevel() + 1), { animate: true }); });
    this._container.appendChild(box);
    return box;
  }
  remove() {
    if (!this._loaded) return this;
    this.fire('unload');
    [...this._layers].forEach((l) => l._detach());
    this.closePopup();
    this._kev.forEach(([t, fn]) => K().event.removeListener(this._k, t, fn));
    if (this._stopScale) { this._stopScale(); this._stopScale = null; }
    this._loaded = false;
    this._mapPane = null;
    this._container.innerHTML = '';
    this._container.classList.remove('kmap', 'leaflet-container');
    this._ev = {};
    return this;
  }
}

const stopAll = (el) => ['click', 'dblclick', 'mousedown', 'touchstart', 'pointerdown', 'wheel'].forEach((t) => el.addEventListener(t, (e) => e.stopPropagation()));

/** 카카오 SDK 가 뜬 뒤에 부른다. real: 진짜 Leaflet(브라우저 정보 등 빌려 쓸 것). */
export function makeKakaoL(real) {
  const coarse = !!(window.matchMedia && matchMedia('(pointer: coarse)').matches);
  const noop = { addTo() { return this; }, on() { return this; }, off() { return this; }, redraw() { return this; }, remove() { return this; }, setUrl() { return this; }, bringToBack() { return this; } };
  return {
    __kakao: true,
    version: 'kakao-shim',
    Browser: (real && real.Browser) || { mobile: coarse, touch: coarse },
    map: (el, o) => new KMap(el, o),
    marker: (p, o) => new Marker(p, o),
    circleMarker: (p, o) => new CircleMarker(p, o),
    polyline: (a, o) => new Polyline(a, o),
    polygon: (a, o) => new Polygon(a, o),
    layerGroup: (a, o) => new LayerGroup(a, o),
    featureGroup: (a, o) => new FeatureGroup(a, o),
    divIcon: (o) => new DivIcon(o),
    latLng: (a, b) => ll(a, b),
    latLngBounds: (a, b) => new LatLngBounds(a, b),
    point: (x, y) => (y == null ? pt(x) : new Point(x, y)),
    tileLayer: () => noop,
    maplibreGL: () => noop,
    control: { zoom: (o) => new Control(o), attribution: () => noop },
    DomEvent: { disableClickPropagation: stopAll, disableScrollPropagation: (el) => el.addEventListener('wheel', (e) => e.stopPropagation()), stopPropagation: (e) => e.stopPropagation(), preventDefault: (e) => e.preventDefault(), on: (el, t, fn) => t.split(/\s+/).forEach((x) => el.addEventListener(x, fn)), off: (el, t, fn) => t.split(/\s+/).forEach((x) => el.removeEventListener(x, fn)) },
    Util: (real && real.Util) || {},
    LatLng, LatLngBounds, Point, Map: KMap, Marker, Polyline, Polygon, CircleMarker, LayerGroup, FeatureGroup,
  };
}
