// 홈 지도의 카카오맵판(기본). 주소에 ?map=leaflet 이면 Leaflet 으로 돌아가고 localStorage nc.map 에 기억한다(?map=kakao 로 다시 켬).
// 그리는 것은 Leaflet 홈 지도(routes-map.js drawRoutes, labels 모드)와 같다: 흰 테두리 실선 동선, 가게 알약 핀,
// "출발 · 이름 시각"·"역 · 막차 hh:mm" 이름표, 고른 동선의 진행 방향 화살표, 틀 맞추기, 오른쪽 위 +/− 단추.
// 키는 서버 GET /api/config/map 에서 받는다(도메인 제한 JS 키). 키가 없거나 SDK 가 4초 안에 안 뜨면 null → 화면은 Leaflet 지도를 쓴다.
// 다른 화면은 모두 Leaflet 그대로다.
import { esc } from './format.js';
import { ICON } from './ui.js';
import { pillText } from './display-name.js';
import { routeColor, PIN_ICON, APPROX_W, APPROX_O, flat, solidOf, roughOf, kindOf, looksAddress, shortName, endOf, startText } from './routes-map.js';

const PREF = 'nc.map';
const WAIT = 4000;

/** 주소의 ?map=kakao|leaflet 을 기억하고, 카카오 지도를 쓸지 돌려준다. 기본은 카카오, leaflet 을 고른 경우만 아니다. */
export function kakaoWanted() {
  let q = null;
  try {
    q = new URLSearchParams(location.search).get('map');
    if (!q) { const h = location.hash.split('?')[1]; if (h) q = new URLSearchParams(h).get('map'); }
  } catch (_) { /* 주소를 못 읽으면 기억한 값만 */ }
  try {
    if (q === 'kakao' || q === 'leaflet') localStorage.setItem(PREF, q);
    return (q || localStorage.getItem(PREF)) !== 'leaflet';
  } catch (_) { return q !== 'leaflet'; }
}

let sdk = null;
function loadSdk(key) {
  if (window.kakao && window.kakao.maps && window.kakao.maps.Map) return Promise.resolve();
  if (sdk) return sdk;
  sdk = new Promise((ok, no) => {
    const s = document.createElement('script');
    s.src = `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${encodeURIComponent(key)}&autoload=false`;
    s.async = true;
    s.onload = () => { try { window.kakao.maps.load(() => ok()); } catch (e) { no(e); } };
    s.onerror = () => no(new Error('kakao sdk'));
    document.head.appendChild(s);
  });
  sdk.catch(() => { sdk = null; });
  return sdk;
}
async function mapKey() {
  try {
    const r = await fetch('/api/config/map', { headers: { Accept: 'application/json' } });
    if (!r.ok) return null;
    const j = await r.json();
    return (j && typeof j.kakao_js_key === 'string' && j.kakao_js_key) || null;
  } catch (_) { return null; }
}

let ready = null;
/** 키를 받고 SDK 를 4초 안에 띄우면 true. 한 번 정해지면 이 탭에서는 다시 묻지 않는다(실패 뒤 매번 4초를 기다리지 않게). */
export function kakaoReady() {
  if (ready) return ready;
  let timer = 0;
  const late = new Promise((ok) => { timer = setTimeout(() => ok(false), WAIT); });
  ready = Promise.race([(async () => { const key = await mapKey(); if (!key) return false; await loadSdk(key); return true; })().catch(() => false), late])
    .then((v) => { clearTimeout(timer); return v; });
  return ready;
}

const mobile = () => !!(window.matchMedia && matchMedia('(pointer: coarse)').matches);
const reduced = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
const node = (cls, html, css = '') => { const d = document.createElement('div'); d.className = cls; if (css) d.style.cssText = css; d.innerHTML = html; return d; };
const hit = (a, b) => a.x < b.x + b.w + 4 && a.x + a.w + 4 > b.x && a.y < b.y + b.h + 4 && a.y + a.h + 4 > b.y;
const ARROW = (deg) => `<svg viewBox="-8 -8 16 16" width="16" height="16" style="transform:rotate(${deg}deg)" aria-hidden="true"><path d="M-3 -3.6 L2 0 L-3 3.6" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

function pinHTML(kind, color, n = 0) {
  const name = PIN_ICON[kind];
  return `<span class="rpin" style="background:${color}">${name ? `<img src="assets/icons/pin-${name}.svg" alt="" width="18" height="18">` : '<i></i>'}${n ? `<em class="rpin-n" style="background:${color}">${n}</em>` : ''}</span>`;
}
function capHTML(pin, stop, color, n) {
  const addr = stop && stop.real_place && stop.real_place.address;
  const raw = kindOf(stop, pin);
  const pt = looksAddress(pin.name, addr) ? { name: '', kind: raw } : pillText(pin.name, raw);
  const text = pt.name ? `<b>${esc(pt.name)}</b>${pt.kind ? `<span class="rcap-k"> · ${esc(pt.kind)}</span>` : ''}` : (raw ? `<b>${esc(raw)}</b>` : '');
  return `<span class="rcap is-bare" data-cap="${text ? 1 : 0}">${pinHTML(pin.kind, color, n)}${text ? `<span class="rcap-t">${text}</span>` : ''}</span>`;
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

/**
 * 카카오 지도를 el 에 띄운다. 키가 없거나 SDK 가 4초 안에 안 뜨면 null(부르는 쪽이 Leaflet 으로).
 * 돌려주는 것: { setView, frame, venuePin, exits, drawRoutes, relayout, remove } — start.js 홈이 Leaflet 지도 대신 쓴다.
 */
export async function kakaoHomeMap(el, { center = [37.5199, 127.1272], zoom = 15 } = {}) {
  let timer = 0;
  const late = new Promise((ok) => { timer = setTimeout(() => ok('late'), WAIT); });
  const got = await Promise.race([(async () => { const key = await mapKey(); if (!key) return null; await loadSdk(key); return 'ok'; })().catch(() => null), late]);
  clearTimeout(timer);
  if (got !== 'ok' || !el.isConnected) return null;
  const K = window.kakao.maps;
  el.classList.add('stage-map', 'kmap');
  if (!document.getElementById('kmap-css')) { // app.css 의 img, svg { max-width: 100% } 가 카카오 선(svg)을 0 폭으로 접는다(Leaflet 은 자체 CSS 로 막는다)
    const st = document.createElement('style');
    st.id = 'kmap-css';
    st.textContent = '.kmap img, .kmap svg { max-width: none !important; max-height: none !important; }';
    document.head.appendChild(st);
  }
  const LL = (p) => new K.LatLng(p[0], p[1]);
  const level = (z) => Math.max(1, Math.min(14, Math.round(20 - z)));
  let map;
  try {
    // scrollwheel 은 카카오에서 '휠·터치 확대' 한 스위치다. 휴대폰에서 false 로 두면 두 손가락 확대가 통째로 꺼진다(12-18 실기기) → 항상 true
    map = new K.Map(el, { center: LL(center), level: level(zoom), scrollwheel: true, disableDoubleClickZoom: false });
    map.setZoomable(true);
  } catch (_) { return null; }
  const stopScale = hideKakaoScale(el);
  const zoomOf = () => 20 - map.getLevel();
  const pt = (p) => { const q = map.getProjection().containerPointFromCoords(LL(p)); return { x: q.x, y: q.y }; };
  const toLL = (x, y) => { const c = map.getProjection().coordsFromContainerPoint(new K.Point(x, y)); return [c.getLat(), c.getLng()]; };
  const size = () => ({ x: el.clientWidth, y: el.clientHeight });
  const overlay = (p, content, { z = 0, ax = 0.5, ay = 0.5, click = null } = {}) => {
    const o = new K.CustomOverlay({ position: LL(p), content, xAnchor: ax, yAnchor: ay, zIndex: z, clickable: !!click });
    if (click) content.addEventListener('click', (e) => { e.stopPropagation(); click(); });
    o.setMap(map);
    return o;
  };
  const listeners = [];
  const on = (ev, fn) => { K.event.addListener(map, ev, fn); listeners.push([ev, fn]); return () => K.event.removeListener(map, ev, fn); };
  on('idle', () => { el.dataset.zoom = String(zoomOf()); }); // 확대 단계(Leaflet 단계로 환산)를 틀에 적어 둔다: 검수·CSS 용
  /** DOM 에 아직 안 붙은 이름표의 크기를 잰다(지도 틀 안에서 안 보이게). */
  const measure = (n) => {
    const box = n.isConnected ? null : node('', '', 'position:absolute;left:-9999px;top:0;visibility:hidden');
    if (box) { box.appendChild(n); el.appendChild(box); }
    const r = { w: n.offsetWidth, h: n.offsetHeight };
    if (box) { box.remove(); }
    return r;
  };

  // +/− 단추: Leaflet 홈과 같은 자리·같은 모양(같은 클래스를 써서 stage.css 규칙을 그대로 받는다)
  const ctl = node('leaflet-top leaflet-right kmap-ctl', `<div class="leaflet-control-zoom leaflet-bar leaflet-control"><a class="leaflet-control-zoom-in" href="#" title="확대" role="button" aria-label="확대">+</a><a class="leaflet-control-zoom-out" href="#" title="축소" role="button" aria-label="축소">&#x2212;</a></div>`, 'z-index:1000');
  ctl.querySelector('.leaflet-control-zoom-in').addEventListener('click', (e) => { e.preventDefault(); map.setLevel(Math.max(1, map.getLevel() - 1), { animate: !reduced() }); });
  ctl.querySelector('.leaflet-control-zoom-out').addEventListener('click', (e) => { e.preventDefault(); map.setLevel(Math.min(14, map.getLevel() + 1), { animate: !reduced() }); });
  el.appendChild(ctl);

  let ro = null;
  if ('ResizeObserver' in window) { ro = new ResizeObserver(() => { try { map.relayout(); } catch (_) { /* 지워짐 */ } }); ro.observe(el); }
  let alive = true;
  let frameT = 0;

  const api = {
    kakao: true,
    zoom: zoomOf,
    relayout() { if (alive) map.relayout(); },
    /** 마지막 틀 맞추기를 다시(티켓 시트 높이가 바뀐 뒤 동선이 보이게). */
    refit() { if (alive && api._last) api.frame(api._last[0], api._last[1]); },
    setView(p, z) { map.setLevel(level(z)); map.setCenter(LL(p)); },
    /** stage.js frame 과 같은 뜻: pts 가 위 top, 아래 under, 옆 side px 를 비운 보이는 칸에 들어오게, 최대 확대 maxZoom. */
    frame(pts, { top = 96, under = 40, side = 40, maxZoom = 16 } = {}) {
      if (!pts.length) return;
      api._last = [pts, { top, under, side, maxZoom }];
      const fit = () => {
        if (!alive) return;
        const b = new K.LatLngBounds();
        pts.forEach((p) => b.extend(LL(p)));
        map.relayout();
        map.setBounds(b, top, side, under, side);
        if (zoomOf() > maxZoom) map.setLevel(level(maxZoom));
      };
      fit();
      clearTimeout(frameT);
      frameT = setTimeout(fit, 180);
    },
    venuePin(p) {
      const o = overlay(p, node('rpin-wrap', pinHTML('venue', routeColor(7)), 'width:36px;height:36px;position:relative'), { z: 600 });
      return { remove: () => o.setMap(null) };
    },
    /** 공연장 출구 점(venue-exits.js 와 같은 모양). 배정 출구 강조·걷는 선은 Leaflet 쪽에만 있다. */
    exits(doc, { assigned = null } = {}) {
      const list = ((doc && doc.exits) || []).map((e) => overlay([e.lat, e.lng], node('vx-wrap', `<span class="vx-dot${assigned && assigned.id === e.id ? ' on' : ''}" title="${esc(e.name || '')}">${esc((e.short || e.name || '').slice(0, 4))}</span>`, 'width:0;height:0;position:relative'), { z: 300, ax: 0, ay: 0 }));
      return { remove: () => list.forEach((o) => o.setMap(null)) };
    },
    drawRoutes(routes, opts) { return drawRoutes(routes, opts); },
    remove() {
      alive = false;
      clearTimeout(frameT);
      stopScale();
      if (ro) ro.disconnect();
      listeners.forEach(([ev, fn]) => K.event.removeListener(map, ev, fn));
      el.innerHTML = '';
      el.classList.remove('kmap');
    },
  };

  /** routes-map.js drawRoutes(labels: true) 의 카카오판. select/sync/points/remove 가 같다. */
  function drawRoutes(routes, { selected = -1, onPin = null, start = null, showEnds = true, bottom = 10 } = {}) {
    const items = [];
    let current = selected;
    const styleOf = (i) => {
      const onSel = i === current;
      const dim = current >= 0 && !onSel;
      return {
        line: { strokeWeight: onSel ? 8 : 6.5, strokeOpacity: dim ? 0.35 : 1 },
        halo: { strokeWeight: onSel ? 12 : 10, strokeOpacity: dim ? 0.35 : 0.95 },
        approx: { strokeWeight: onSel ? 3.5 : APPROX_W, strokeOpacity: dim ? 0.25 : APPROX_O },
        z: onSel ? 50 : 10 + (routes.length - i),
        pinOpacity: dim ? '0.45' : '',
      };
    };
    function drawLines(it) {
      [...it.halos, ...it.lines, ...it.approx].forEach((l) => l.setMap(null));
      const s = styleOf(it.i);
      const mk = (path, o, z) => { const l = new K.Polyline({ path: path.map(LL), strokeColor: o.color, strokeWeight: o.strokeWeight, strokeOpacity: o.strokeOpacity, strokeStyle: 'solid', zIndex: z }); l.setMap(map); return l; };
      it.halos = solidOf(it.r).filter((p) => p.length >= 2).map((p) => mk(p, { color: '#ffffff', ...s.halo }, s.z * 3));
      it.lines = solidOf(it.r).filter((p) => p.length >= 2).map((p) => mk(p, { color: it.color, ...s.line }, s.z * 3 + 1));
      it.approx = roughOf(it.r).filter((p) => p.length >= 2).map((p) => mk(p, { color: it.color, ...s.approx }, s.z * 3 + 2)); // 끝내 길을 못 받은 직선 근사: 점선 대신 얇고 옅은 실선
      it.path = flat(it.r);
    }
    [...routes.keys()].reverse().forEach((i) => {
      const r = routes[i];
      const color = routeColor(i + 1);
      const it = { i, r, color, halos: [], lines: [], approx: [], path: [], pins: [] };
      drawLines(it);
      it.pins = r.pins.map((p, k) => {
        const stop = r.pkg ? (r.pkg.stops || []).find((x) => x.order === p.order) : null;
        const content = node('rpin-wrap', capHTML(p, stop, color, k + 1), 'width:36px;height:36px;position:relative');
        const o = overlay([p.lat, p.lng], content, { z: 100 + (routes.length - i), click: onPin ? () => onPin(r, k) : null });
        return { o, el: content, ll: [p.lat, p.lng] };
      });
      items[i] = it;
    });

    /** 가게 표시: 16 이상 알약, 14~15 아이콘(고른·첫 동선만 알약), 13 이하 점. 겹치면 뒤집고, 그래도 겹치면 아이콘만(routes-map capLayout 과 같은 규칙). */
    function capLayout() {
      const z = zoomOf();
      const sz = size();
      const cur = current >= 0 ? current : items.findIndex((it) => it);
      const order = items.map((_, i) => i).filter((i) => items[i]).sort((a, b) => (a === cur ? -1 : b === cur ? 1 : a - b));
      const list = [];
      order.forEach((i) => items[i].pins.forEach((m) => { const cap = m.el.querySelector('.rcap'); if (cap) list.push({ i, m, cap, c: pt(m.ll), dot: false }); }));
      const icons = [];
      list.forEach((x) => { x.dot = z <= 13 || icons.some((q) => Math.hypot(q.c.x - x.c.x, q.c.y - x.c.y) < 36); if (!x.dot) icons.push(x); }); // 핀 지름(36px)보다 가까우면 겹친다
      const pills = [];
      list.forEach((x) => {
        let state = x.dot ? 'is-dot' : 'is-bare';
        const allow = !x.dot && x.cap.dataset.cap === '1' && (z >= 16 || (z >= 14 && x.i === cur));
        if (allow) {
          x.cap.className = 'rcap';
          const w = x.cap.offsetWidth || measure(x.cap).w;
          const others = icons.filter((q) => q !== x).map((q) => ({ x: q.c.x - 20, y: q.c.y - 20, w: 40, h: 40 }));
          for (const flip of [false, true]) {
            const rect = { x: flip ? x.c.x + 18 - w : x.c.x - 18, y: x.c.y - 18, w, h: 36 };
            const out = rect.x < 4 || rect.x + w > sz.x - 56 || rect.y < 4 || rect.y + 36 > sz.y - 10;
            if (!out && ![...pills, ...others].some((q) => hit(rect, q))) { state = flip ? 'is-flip' : ''; pills.push(rect); break; }
          }
        }
        const cls = `rcap ${state}`.trim();
        if (x.cap.className !== cls) x.cap.className = cls;
        x.m.o.setZIndex((x.i === cur ? 400 : 0) + (state === 'is-dot' ? 50 : state === 'is-bare' ? 150 : 300) + (items.length - x.i));
      });
    }

    // ---- 진행 방향 화살표: 고른 동선(없으면 전부)의 선 위에 화면 간격마다 흰 쉐브론
    let arrowOs = [];
    function arrows() {
      arrowOs.forEach((o) => o.setMap(null));
      arrowOs = [];
      const pins = items.flatMap((it) => (it ? it.pins.map((p) => pt(p.ll)) : []));
      items.forEach((it, i) => {
        if (!it || (current >= 0 && i !== current)) return;
        const step = current >= 0 ? 100 : 160;
        it.r.legs.forEach((l) => {
          const pts = l.line;
          if (!pts || pts.length < 2) return;
          const P = pts.map(pt);
          const cum = [0];
          for (let k = 1; k < P.length; k += 1) cum.push(cum[k - 1] + Math.hypot(P[k].x - P[k - 1].x, P[k].y - P[k - 1].y));
          const total = cum[cum.length - 1];
          if (total < 40) return;
          let k = 1;
          for (let s = Math.min(step / 2, total / 2); s < total - 14; s += step) {
            while (k < P.length - 1 && cum[k] < s) k += 1;
            const seg = cum[k] - cum[k - 1] || 1;
            const f = (s - cum[k - 1]) / seg;
            const x = P[k - 1].x + (P[k].x - P[k - 1].x) * f;
            const y = P[k - 1].y + (P[k].y - P[k - 1].y) * f;
            if (pins.some((q) => Math.hypot(q.x - x, q.y - y) < 26)) continue;
            const deg = Math.round((Math.atan2(P[k].y - P[k - 1].y, P[k].x - P[k - 1].x) * 180) / Math.PI);
            arrowOs.push(overlay(toLL(x, y), node('rarrow', ARROW(deg), 'width:16px;height:16px'), { z: 60 }));
          }
        });
      });
    }

    // ---- 출발·도착 이름표: 한 자리 한 이름표, 오른쪽·왼쪽·위·아래 순으로 빈 자리(routes-map endpoints 와 같은 규칙)
    let epOs = [];
    function endpoints() {
      epOs.forEach((o) => o.setMap(null));
      epOs = [];
      const first = items.findIndex((it) => it);
      const cur = current >= 0 ? current : -1;
      const base = items[cur >= 0 ? cur : first];
      if (!base) return;
      const sz = size();
      const box = el.getBoundingClientRect();
      const taken = [];
      items.forEach((it) => it && it.pins.forEach((m) => {
        const c = pt(m.ll);
        taken.push({ x: c.x - 22, y: c.y - 22, w: 44, h: 44 });
        const cp = m.el.querySelector('.rcap');
        if (cp) { const q = cp.getBoundingClientRect(); if (q.width > 60) taken.push({ x: q.left - box.left, y: q.top - box.top, w: q.width, h: q.height }); }
      }));
      const label = (ll, html, color) => {
        const span = node('rlbl', html, `--c:${color}`);
        span.className = 'rlbl';
        const { w, h } = measure(span);
        const c = pt(ll);
        const spots = [[24, -h / 2], [-24 - w, -h / 2], [-w / 2, -h - 24], [-w / 2, 24], [24, -h - 20], [-24 - w, 20], [24, 20], [-24 - w, -h - 20]];
        let best = null;
        for (const [dx, dy] of spots) {
          const rect = { x: c.x + dx, y: c.y + dy, w, h };
          const out = rect.x < 4 || rect.x + w > sz.x - 56 || rect.y < 4 || rect.y + h > sz.y - bottom;
          const n = (out ? 1000 : 0) + taken.filter((q) => hit(rect, q)).length;
          if (!best || n < best.n) best = { dx, dy, rect, n };
          if (n === 0) break;
        }
        const cx = Math.max(4, Math.min(best.rect.x, sz.x - 56 - w));
        const cy = Math.max(4, Math.min(best.rect.y, sz.y - bottom - h));
        best.dx += cx - best.rect.x; best.dy += cy - best.rect.y; best.rect.x = cx; best.rect.y = cy;
        span.style.transform = `translate(${best.dx}px, ${best.dy}px)`;
        const wrap = node('rend-wrap', '', 'width:0;height:0;position:relative');
        wrap.appendChild(span);
        epOs.push(overlay(ll, wrap, { z: 2500, ax: 0, ay: 0 }));
        taken.push(best.rect);
      };
      const ends = items.map((it) => (it ? endOf(it.r) : null));
      const curEnd = showEnds && cur >= 0 ? ends[cur] : null;
      if (curEnd) {
        const html = curEnd.kind === 'station' ? `<span class="rlbl-i">${ICON.train}</span>${esc(curEnd.text)}` : esc(curEnd.text);
        label(curEnd.ll, html, items[cur].color);
      }
      const so = start && start.ll ? start.ll : base.r.origin ? [base.r.origin.lat, base.r.origin.lng] : null;
      if (so) label(so, esc(startText(base.r, start && start.name)), '#111827');
      if (showEnds) items.forEach((it, i) => {
        if (!it || i === cur) return;
        const e = ends[i];
        if (!e || !(e.kind === 'station' || cur < 0)) return;
        epOs.push(overlay(e.ll, node('rend-wrap', `<span class="rend-dot" style="background:${it.color};opacity:${cur >= 0 ? 0.4 : 1}"></span>`, 'width:0;height:0;position:relative'), { z: 120, ax: 0, ay: 0 }));
      });
    }

    let t = 0;
    const relabel = () => { clearTimeout(t); t = setTimeout(() => { if (!alive) return; capLayout(); arrows(); endpoints(); }, 60); };
    const offIdle = on('idle', relabel);
    function restyle() {
      items.forEach((it) => {
        if (!it) return;
        const s = styleOf(it.i);
        it.halos.forEach((l) => { l.setOptions({ strokeWeight: s.halo.strokeWeight, strokeOpacity: s.halo.strokeOpacity }); l.setZIndex(s.z * 3); });
        it.lines.forEach((l) => { l.setOptions({ strokeWeight: s.line.strokeWeight, strokeOpacity: s.line.strokeOpacity }); l.setZIndex(s.z * 3 + 1); });
        it.approx.forEach((l) => { l.setOptions({ strokeWeight: s.approx.strokeWeight, strokeOpacity: s.approx.strokeOpacity }); l.setZIndex(s.z * 3 + 2); });
        it.pins.forEach((p) => { p.el.style.opacity = s.pinOpacity; });
      });
    }
    function select(sel) {
      current = sel;
      restyle();
      capLayout();
      arrows();
      endpoints();
    }
    function sync(route) {
      items.forEach((it) => { if (it && (!route || it.r === route)) drawLines(it); });
      restyle();
      relabel();
    }
    select(selected);
    const later = setTimeout(() => { if (alive) { capLayout(); endpoints(); } }, 600); // 핀 크기가 잡힌 뒤 한 번 더
    return {
      select, sync,
      points: () => [...items.flatMap((it) => (it ? it.path : [])), ...items.flatMap((it) => (it ? it.r.pins.map((p) => [p.lat, p.lng]) : []))],
      layout() {}, skip() {},
      remove() {
        clearTimeout(t); clearTimeout(later); offIdle();
        arrowOs.forEach((o) => o.setMap(null)); epOs.forEach((o) => o.setMap(null));
        items.forEach((it) => { if (!it) return; [...it.halos, ...it.lines, ...it.approx].forEach((l) => l.setMap(null)); it.pins.forEach((p) => p.o.setMap(null)); });
      },
    };
  }
  return api;
}
