// 홈 지도(Figma 확정안 79:431·98:791): 여러 동선을 한 지도에 색깔별로 겹쳐 그린다.
// 선은 서버가 준 패키지의 걷기·따릉이 구간(필요하면 POST /api/route로 길 따라 다시 그림), 핀은 가게 종류 아이콘이다.
// 서버가 직선 근사(parts[].approx, line_approx)로 준 조각은 길 따라 다시 받아 오고(서버는 외부 도보 라우터까지 씀, #377),
// 끝내 못 받으면 점선 대신 얇고 옅은 실선으로 그린다(실제 길과 헷갈리지 않게 옅게만, #302·#377).
// 지도 뼈대(타일·틀 맞추기)는 stage.js, 한 패키지를 번호로 그리는 일은 map.js가 하고 여기서는 건드리지 않는다.
import { api, goodRoute } from './api.js';
import { esc, won } from './format.js';
import { getLang } from './i18n.js';
import { HOMES } from './state.js';
import { drawPath, fadeIn, popIn, reduced, dur } from './motion.js';
import { eventArea } from './conditions.js';
import { routeArrows } from './route-arrows.js';
import { displayName, pillText } from './display-name.js';
import { ICON } from './ui.js';
import { ACT_PIN, ACT_KO, isActivity, actWord } from './activity-kinds.js';

const FALLBACK = ['#1f5bff', '#e5484d', '#f76b15', '#d6409f', '#12a594', '#30a46c', '#1b2a4a', '#e09b00'];
/** 동선 색 n번(1부터). 토큰 --nc-route-n, 없으면 기본값. */
export function routeColor(n) {
  const i = ((n - 1) % FALLBACK.length + FALLBACK.length) % FALLBACK.length;
  const v = getComputedStyle(document.documentElement).getPropertyValue(`--nc-route-${i + 1}`).trim();
  return v || FALLBACK[i];
}
/** 색 위에 올릴 글자색: 흰색과 밤 남색 중 대비가 큰 쪽. */
export function inkOn(hex) {
  const lum = (h) => {
    const c = [1, 3, 5].map((k) => parseInt(h.slice(k, k + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  };
  const l = lum(hex);
  const night = lum('#1b2a4a');
  return (1.05) / (l + 0.05) >= (l + 0.05) / (night + 0.05) ? '#ffffff' : '#1b2a4a';
}

const PIN_ICON = { restaurant: 'meat', food: 'meat', bar: 'bar', pub: 'bar', izakaya: 'izakaya', cafe: 'dessert', dessert: 'dessert', bakery: 'dessert', venue: 'venue', ...ACT_PIN };
const ON_FOOT = { walk: 'night_safe', bike: 'walk', run: 'run' }; // 서버 /api/route 모드
const APPROX_W = 2.5;
const APPROX_O = 0.55;
const flat = (route) => route.legs.flatMap((l) => l.line);
const solidOf = (route) => route.legs.filter((l) => !l.rough).map((l) => l.line);
const roughOf = (route) => route.legs.filter((l) => l.rough).map((l) => l.line);
/** 서버 구간 하나 -> 그릴 조각들. parts(#302)가 있으면 line을 조각별로 자르고, 없으면(예전 서버) 점 4개 이하를 근사로 본다. */
function legPieces(leg, a, b) {
  const given = Array.isArray(leg.line) && leg.line.length >= 2 ? leg.line : [[a.lat, a.lng], [b.lat, b.lng]];
  if (Array.isArray(leg.parts) && leg.parts.length) {
    return leg.parts.map((p) => {
      const line = given.slice(p.i[0], p.i[1] + 1);
      const s = line[0];
      const e = line[line.length - 1];
      return { a: { lat: s[0], lng: s[1] }, b: { lat: e[0], lng: e[1] }, mode: p.mode, line, rough: !!p.approx };
    }).filter((x) => x.line.length >= 2);
  }
  const rough = leg.line_approx === true || (leg.line_approx == null && given.length <= 4);
  return [{ a: { lat: a.lat, lng: a.lng }, b: { lat: b.lat, lng: b.lng }, mode: leg.mode, line: given, rough }];
}

/** 1인 가격: 서버는 package_total을 1인 값으로 주고, per_person === false면 일행 합계다. */
export function perPerson(pkg, party = 2) {
  const p = pkg && pkg.price;
  if (!p || typeof p.package_total !== 'number') return null;
  return p.per_person === false ? Math.round(p.package_total / Math.max(1, party)) : p.package_total;
}

/** 1인 정가(따로 샀을 때). perPerson 과 같은 규칙이고, 서버가 정가를 안 주면 null. */
export function listPerPerson(pkg, party = 2) {
  const p = pkg && pkg.price;
  if (!p || typeof p.list_total !== 'number') return null;
  return p.per_person === false ? Math.round(p.list_total / Math.max(1, party)) : p.list_total;
}

/** 패키지 하나 -> 지도에 그릴 동선. 걸어서·자전거로 가는 구간만 잇는다(귀가 구간은 지도 밖이라 뺀다). */
export function routeOf(pkg) {
  const stops = pkg.stops || [];
  const by = new Map(stops.map((s) => [s.order, s]));
  const pt = (s) => ({ lat: s.lat, lng: s.lng });
  const legs = [];
  for (const leg of pkg.legs || []) {
    const a = by.get(leg.from);
    const b = by.get(leg.to);
    if (!a || !b || a.kind === 'home' || b.kind === 'home' || !ON_FOOT[leg.mode]) continue;
    legs.push(...legPieces(leg, a, b));
  }
  const pins = stops.filter((s, i) => i > 0 && s.kind !== 'home' && typeof s.lat === 'number')
    .map((s) => ({ lat: s.lat, lng: s.lng, kind: s.poi_kind || s.kind, name: (s.name_ko && getLang() !== 'en' ? s.name_ko : s.name) || '', order: s.order }));
  const origin = stops[0] ? pt(stops[0]) : null;
  if (!legs.length && origin && pins[0]) legs.push({ a: origin, b: pins[0], mode: 'walk', line: [[origin.lat, origin.lng], [pins[0].lat, pins[0].lng]], rough: true });
  const alleys = stops.filter((s, i) => i > 0 && s.kind !== 'home');
  return {
    id: pkg.id, pkg, req: null, area: pkg.area || 'jamsil', origin, legs, pins, price: perPerson(pkg), listPrice: listPerPerson(pkg), names: { title: pkg.title, title_ko: pkg.title_ko, title_en: pkg.title_en },
    // 홈 "지금 뜨는 동선"·탑승권이 쓰는 값: 골목 이름, 가게 종류 순서, 귀가 막차, 할인율
    alley: (alleys.find((s) => s.alley_name) || {}).alley_name || null,
    kinds: alleys.map((s) => s.poi_kind || s.kind).filter(Boolean),
    homePlan: pkg.home_plan || (pkg.ride_home && pkg.ride_home.home_plan) || null,
    savingRate: pkg.price && typeof pkg.price.saving_rate === 'number' ? pkg.price.saving_rate : null,
  };
}

/** 대충 그어 둔 구간(점 4개 이하)을 길 따라 다시 받아 온다. 하나 받을 때마다 onChange. 서버가 직선 근사(fallback)로 답하면 받지 않는다.
 * 첫 시도가 비면(외부 라우터가 잠깐 실패) 4·12·30초 뒤에 다시 묻는다(서버 캐시를 거치므로 공개 서버 부담 없음, #404).
 * 반환 promise 는 첫 시도까지만 기다린다(화면은 곧 그려진다). 다시 묻기까지 끝나면 반환값의 .all 이 끝난다. alive()가 false 면 그만둔다. */
// 받은 길이 곧은 거리보다 터무니없이 길면(밤길 모드가 큰길로 돌아 강변북로를 한 바퀴 도는 등, 30m 구간이 1km) 쓰지 않는다.
const kmOf = (p, q) => Math.hypot(p[0] - q[0], (p[1] - q[1]) * Math.cos((p[0] * Math.PI) / 180)) * 111.2;
const lineKm = (line) => line.reduce((s, p, i) => (i ? s + kmOf(line[i - 1], p) : 0), 0);
const sane = (l, r) => { const d = kmOf([l.a.lat, l.a.lng], [l.b.lat, l.b.lng]); return lineKm(r.line) <= Math.max(2.5 * d, d + 0.4); };
export function refineLegs(route, onChange, { alive = () => true } = {}) {
  const apply = (l, r) => { l.line = r.line; l.rough = false; if (onChange) onChange(route); };
  const keep = (l) => { l.rough = false; if (onChange) onChange(route); }; // 돌아가는 길뿐이면 받은 선(짧은 구간)을 그대로 확정
  const later = [];
  const first = Promise.all(route.legs.filter((l) => l.rough && ON_FOOT[l.mode]).map(async (l) => {
    const r = await api.route(route.area, l.a, l.b, ON_FOOT[l.mode]);
    if (goodRoute(r) && sane(l, r)) { apply(l, r); return; }
    if (goodRoute(r)) { // 밤길 모드가 크게 돌면 보통 걷기 길로 한 번 더
      const w = ON_FOOT[l.mode] !== 'walk' ? await api.route(route.area, l.a, l.b, 'walk') : null;
      if (goodRoute(w) && sane(l, w)) apply(l, w); else keep(l);
      return;
    }
    later.push(api.routeRetry(route.area, l.a, l.b, ON_FOOT[l.mode], { alive }).then((x) => { if (x && alive()) { if (sane(l, x)) apply(l, x); else keep(l); } }));
  })).then(() => undefined);
  first.all = first.then(() => Promise.all(later)).then(() => !route.legs.some((l) => l.rough));
  return first;
}

function pinIcon(kind, color, n = 0) {
  const name = PIN_ICON[kind];
  return window.L.divIcon({
    className: 'rpin-wrap', iconSize: [36, 36], iconAnchor: [18, 18],
    html: `<span class="rpin" style="background:${color}">${name ? `<img src="assets/icons/pin-${name}.svg" alt="" width="18" height="18">` : '<i></i>'}${n ? `<em class="rpin-n" style="background:${color}">${n}</em>` : ''}</span>`,
  });
}
const KIND_SHORT = { restaurant: '식당', food: '식당', bar: '술집', pub: '술집', izakaya: '이자카야', cafe: '카페', dessert: '디저트', bakery: '빵집', ...ACT_KO };
/** 가게 종류 한 단어: 카카오 분류의 마지막 마디(길면 쉼표·슬래시 앞), 없으면 poi_kind 로. */
function kindOf(stop, pin) {
  const rp = (stop && stop.real_place) || {};
  let w = String(rp.category || (stop && stop.biz) || '').split('>').pop().trim();
  if (w.length > 6) w = w.split(/[,/·]/)[0].trim();
  if (!w || w.length > 6) w = KIND_SHORT[pin.kind] || '';
  return w;
}
/** 가게 한 곳의 종류 한 단어("파스타", "디저트"). 지도 이름표·코스 시트가 같은 말을 쓴다. */
export function stopKind(stop) {
  if (!stop) return '';
  if (isActivity(stop.poi_kind)) return actWord(stop);   // 놀거리: '코인노래방'·'볼링장'(#activities)
  const name = String(stop.name_ko || stop.name || '').replace(/\s+/g, '');
  const tidy = (v) => { let w = String(v || '').split('>').pop().trim(); if (w.length > 6) w = w.split(/[,/·]/)[0].trim(); return w; };
  const ok = (w) => w && w.length <= 6 && !/기타/.test(w) && !name.includes(w.replace(/\s+/g, ''));
  const rp = stop.real_place || {};
  return [tidy(rp.category), tidy(stop.biz)].find(ok) || KIND_SHORT[stop.poi_kind || stop.kind] || '';
}
/** 주소·지번을 이름으로 쓴 가게("산1-1", "송파동 12-3")는 이름 대신 종류만 보인다. */
function looksAddress(name, addr) {
  const t = String(name || '').trim();
  if (!t) return true;
  if (/^(산\s*)?\d+(-\d+)*(번지)?$/.test(t)) return true;
  if (/[동가로길리]\s*(산\s*)?\d+(-\d+)*(번지)?$/.test(t)) return true;
  return !!addr && t === String(addr).trim();
}
const shortName = (n) => displayName(n, 14); // 말줄임표 없이: 지점 꼬리 제거·업종 말 줄이기·단어 끊기(display-name.js)
/** 홈 지도 가게 표시: 둥근 아이콘 + 이름 · 종류가 한 알약 안에. 알약 모양·점·아이콘만은 layout(capLayout)이 고른다. */
function capIcon(pin, stop, color, n = 0) {
  const name = PIN_ICON[pin.kind];
  const addr = stop && stop.real_place && stop.real_place.address;
  const raw = kindOf(stop, pin);
  const pt = looksAddress(pin.name, addr) ? { name: '', kind: raw } : pillText(pin.name, raw);
  const text = pt.name ? `<b>${esc(pt.name)}</b>${pt.kind ? `<span class="rcap-k"> · ${esc(pt.kind)}</span>` : ''}` : (raw ? `<b>${esc(raw)}</b>` : '');
  return window.L.divIcon({
    className: 'rpin-wrap', iconSize: [36, 36], iconAnchor: [18, 18],
    html: `<span class="rcap is-bare" data-cap="${text ? 1 : 0}"><span class="rpin" style="background:${color}">${name ? `<img src="assets/icons/pin-${name}.svg" alt="" width="18" height="18">` : '<i></i>'}${n ? `<em class="rpin-n" style="background:${color}">${n}</em>` : ''}</span>${text ? `<span class="rcap-t">${text}</span>` : ''}</span>`,
  });
}
/**
 * 홈 지도 가게 표시 규칙(Leaflet·카카오 공용). 모든 동선의 가게가 아이콘과 이름으로 보이고, 겹치면 덜 중요한 쪽을 줄인다.
 *  우선순위 = 고른 동선(없으면 첫 동선), 그다음 순위 순.
 *  아이콘: 고른 동선은 큰 아이콘(is-bare), 나머지는 15 미만에서 작은 아이콘(is-mini). 더 높은 우선순위 아이콘과 겹치거나 확대 11 이하면 점.
 *  이름: 고른 동선은 알약(아이콘 + 이름 · 종류), 나머지는 이름만 작은 알약(is-sub). 확대 13 이상, 다른 이름표·아이콘과 겹치면
 *  반대쪽으로 한 번 뒤집고, 그래도 겹치면 아이콘만 둔다. 확대할수록 화면 거리가 벌어져 더 많은 이름이 보인다.
 * list: [{ i, cap, c:{x,y}, setZ(n) }], 우선순위 순서로 넘긴다. 반환 없음(cap.className 과 setZ 로 반영).
 */
export function layoutCaps(list, { z, size, cur, count, width = (cap) => cap.offsetWidth }) {
  const R = { 'is-bare': 18, 'is-mini': 13 };
  const icons = [];
  list.forEach((x) => {
    const main = x.i === cur;
    const want = main || z >= 15 ? 'is-bare' : 'is-mini';
    const r = R[want];
    const dot = z <= 11 || icons.some((q) => Math.hypot(q.c.x - x.c.x, q.c.y - x.c.y) < q.r + r - 4);
    x.icon = dot ? 'is-dot' : want;
    x.r = dot ? 7 : r;
    if (!dot) icons.push(x);
  });
  const pills = [];
  const hit = (a, b) => a.x < b.x + b.w + 3 && a.x + a.w + 3 > b.x && a.y < b.y + b.h + 3 && a.y + a.h + 3 > b.y;
  list.forEach((x) => {
    let state = x.icon;
    const main = x.i === cur;
    if (x.icon !== 'is-dot' && x.cap.dataset.cap === '1' && z >= 13) {
      const base = main ? '' : 'is-sub';
      const h = main ? 36 : 28;
      x.cap.className = `rcap ${base}`.trim(); // 펼쳐서 폭을 잰다
      const w = width(x.cap);
      const others = icons.filter((q) => q !== x).map((q) => ({ x: q.c.x - q.r - 2, y: q.c.y - q.r - 2, w: 2 * q.r + 4, h: 2 * q.r + 4 }));
      for (const flip of [false, true]) {
        const rect = { x: flip ? x.c.x + h / 2 - w : x.c.x - h / 2, y: x.c.y - h / 2, w, h };
        const out = rect.x < 4 || rect.x + w > size.x - 56 || rect.y < 4 || rect.y + h > size.y - 10;
        if (!out && ![...pills, ...others].some((q) => hit(rect, q))) { state = `${base} ${flip ? 'is-flip' : ''}`.trim(); pills.push(rect); break; }
      }
    }
    const cls = `rcap ${state}`.trim();
    if (x.cap.className !== cls) x.cap.className = cls;
    const pill = !/is-(dot|bare|mini)/.test(state);
    x.setZ((main ? 400 : 0) + (state === 'is-dot' ? 50 : pill ? 300 : 150) + (count - x.i));
  });
}
const hhmm = (iso) => { const m = /T(\d\d:\d\d)/.exec(iso || ''); return m ? m[1] : ''; };
const stnName = (n) => (n ? (/역$/.test(n) ? n : `${n}역`) : '');
/** 동선의 도착점: 막차역(귀가 지하철이 있으면) 아니면 마지막 가게. 반환 { ll, kind: 'station'|'store', text } */
function endOf(r) {
  const hp = r.homePlan;
  const d = hp && hp.mode === 'subway' && hp.detail ? hp.detail : null;
  if (d && typeof d.lat === 'number' && typeof d.lng === 'number' && hp.last_train) return { ll: [d.lat, d.lng], kind: 'station', name: stnName(hp.station), time: hp.last_train, text: `${stnName(hp.station)} · ${getLang() === 'en' ? 'last train' : '막차'} ${hp.last_train}` };
  const p = r.pins[r.pins.length - 1];
  return p ? { ll: [p.lat, p.lng], kind: 'store', text: getLang() === 'en' ? 'End' : '끝' } : null;
}
/** 출발점 이름표 글: "출발 · 이름 21:20". */
function startText(r, name) {
  const s0 = r.pkg && (r.pkg.stops || [])[0];
  const nm = name ? (name.length > 14 ? shortName(name) : name) : (s0 ? shortName((s0.name_ko && getLang() !== 'en' ? s0.name_ko : s0.name) || '') : '');
  const t = s0 ? hhmm(s0.depart || s0.arrive) : '';
  return [getLang() === 'en' ? 'Start' : '출발', [nm, t].filter(Boolean).join(' ')].filter(Boolean).join(' · ');
}

/** 공연장 핀(밤 남색 + 음악 아이콘). */
export function venuePin(map, ll) {
  const m = window.L.marker(ll, { icon: pinIcon('venue', routeColor(7)), interactive: false, keyboard: false, zIndexOffset: 600 }).addTo(map);
  return m;
}

/** 동선들이 지나는 점(틀 맞출 때 쓴다): 선 위의 점과 핀. drawRoutes 전에 미리 틀을 맞춰 두면 선이 그려지는 동안 확대가 일어나지 않는다. */
export function pointsOf(routes) {
  return [...routes.flatMap((r) => flat(r)), ...routes.flatMap((r) => r.pins.map((p) => [p.lat, p.lng]))];
}

/** 선 위에서 길이의 f 지점. */
function along(path, f) {
  if (path.length < 2) return path[0] || null;
  const seg = [];
  let total = 0;
  for (let i = 1; i < path.length; i += 1) { const d = Math.hypot(path[i][0] - path[i - 1][0], (path[i][1] - path[i - 1][1]) * 0.8); seg.push(d); total += d; }
  let want = total * f;
  for (let i = 0; i < seg.length; i += 1) {
    if (want <= seg[i] || i === seg.length - 1) { const k = seg[i] ? Math.min(1, want / seg[i]) : 0; return [path[i][0] + (path[i + 1][0] - path[i][0]) * k, path[i][1] + (path[i + 1][1] - path[i][1]) * k]; }
    want -= seg[i];
  }
  return path[path.length - 1];
}

/**
 * routes 를 한 지도에 그린다. i번째 동선 색은 routeColor(i + 1), 먼저 온 동선이 위에 온다.
 * bubbles: 선 위에 "순위 + 1인 가격" 말풍선. 돌려주는 것: select(i)로 한 동선만 굵게·맨 위로, sync()로 다시 맞춤, points()로 틀 맞출 점들.
 */
export function drawRoutes(map, routes, { selected = -1, bubbles = false, intro = true, mute = null, labels = false, onPin = null, start = null, showEnds = true, bottom = 10 } = {}) {
  // mute {on, off}: 고른 동선만 on 색, 나머지는 off 색(회색)으로 그린다(확인 16 A 2차). 고르는 게 바뀌면 select()가 색을 다시 칠한다.
  const L = window.L;
  map.invalidateSize(); // 틀이 방금 자리 잡았으면 크기를 다시 재야 선이 잘리지 않는다
  const layer = L.layerGroup().addTo(map);
  const items = [];
  [...routes.keys()].reverse().forEach((i) => {
    const r = routes[i];
    const color = mute ? (i === selected ? mute.on : mute.off) : routeColor(i + 1);
    const path = flat(r);
    const opt = { interactive: false, lineCap: 'round', lineJoin: 'round' };
    const halo = L.polyline(solidOf(r), { ...opt, color: '#fff', weight: 10, opacity: 0.95 }).addTo(layer);
    const line = L.polyline(solidOf(r), { ...opt, color, weight: 6.5 }).addTo(layer);
    const approx = L.polyline(roughOf(r), { ...opt, color, weight: APPROX_W, opacity: APPROX_O }).addTo(layer); // 끝내 길을 못 받은 직선 근사: 점선 대신 얇고 옅은 실선(#377)
    const pins = r.pins.map((p, k) => {
      const stop = labels && r.pkg ? (r.pkg.stops || []).find((x) => x.order === p.order) : null;
      const m = L.marker([p.lat, p.lng], { icon: labels ? capIcon(p, stop, color, k + 1) : pinIcon(p.kind, color, k + 1), interactive: !!onPin, keyboard: false, zIndexOffset: 100 + (routes.length - i) }).addTo(layer);
      if (onPin) m.on('click', () => onPin(r, k)); // 핀을 누르면 가게 시트(place-sheet.js)
      return m;
    });
    let bubble = null;
    if (bubbles && r.price != null && path.length) {
      bubble = L.marker(path[0], {
        icon: L.divIcon({ className: 'rbub-wrap', iconSize: [0, 0], html: `<span class="rbub" style="border-color:${color}"><i style="background:${color};color:${inkOn(color)}">${i + 1}</i><b>${esc(won(r.price))}</b></span>` }),
        interactive: false, keyboard: false, zIndexOffset: 800,
      }).addTo(layer);
    }
    items[i] = { r, halo, line, approx, pins, bubble, path, color };
  });
  let current = selected;
  /** 같은 자리(화면에서 25px 안)에 겹친 핀은 하나만 보인다. 고른 동선, 그다음 순위 순으로 남긴다. */
  function dedupePins() {
    if (!map._loaded || labels) return; // 홈(labels)은 capLayout 이 가까운 핀을 점으로 바꾼다
    const seen = [];
    const order = items.map((_, i) => i).filter((i) => items[i]).sort((a, b) => (a === current ? -1 : b === current ? 1 : a - b));
    order.forEach((i) => items[i].pins.forEach((p) => {
      const c = map.latLngToContainerPoint(p.getLatLng());
      const dup = seen.some((q) => Math.hypot(q.x - c.x, q.y - c.y) < 25);
      const el = p.getElement();
      if (el) el.classList.toggle('is-dup', dup);
      if (!dup) seen.push(c);
    }));
  }
  /**
   * 홈 지도 가게 표시를 확대 단계와 화면 거리로 고른다(알약 = 아이콘 + 이름 · 종류가 한 덩어리, 핀에서 떨어지지 않는다).
   *  확대 16 이상: 알약. 14~15: 아이콘만(고른·첫 동선만 알약). 13 이하: 작은 색 점.
   *  우선순위 = 고른 동선, 그다음 순위 순. 화면에서 28px 안에 더 높은 우선순위가 있으면 점, 알약끼리·다른 아이콘과 겹치면 반대쪽으로 한 번 뒤집고 그래도 겹치면 아이콘만.
   */
  function capLayout() {
    if (!labels || !map._loaded) return;
    const cur = current >= 0 ? current : items.findIndex((it) => it); // 고른 동선이 없으면 첫 동선
    const order = items.map((_, i) => i).filter((i) => items[i]).sort((a, b) => (a === cur ? -1 : b === cur ? 1 : a - b));
    const list = [];
    order.forEach((i) => items[i].pins.forEach((m) => {
      const el = m.getElement();
      const cap = el && el.querySelector('.rcap');
      if (cap) list.push({ i, cap, c: map.latLngToContainerPoint(m.getLatLng()), setZ: (n) => m.setZIndexOffset(n) });
    }));
    // 타일 단계와 같게(틀 맞춤이 소수 확대를 쓴다)
    layoutCaps(list, { z: Math.round(map.getZoom()), size: map.getSize(), cur, count: items.length });
  }
  // ---- 출발·도착 이름표, 진행 방향 화살표
  const epLayer = L.layerGroup().addTo(map);
  const arrows = routeArrows(map, () => {
    const gap = current >= 0 ? 100 : 160;
    return items.flatMap((it, i) => (!it || (current >= 0 && i !== current) ? [] : it.r.legs.map((l) => ({ pts: l.line, gap }))));
  }, { avoid: () => items.flatMap((it) => (it ? it.pins.map((p) => p.getLatLng()) : [])) });
  function endpoints() {
    epLayer.clearLayers();
    if (!map._loaded) return;
    const first = items.findIndex((it) => it);
    const cur = current >= 0 ? current : -1;
    const base = items[cur >= 0 ? cur : first];
    if (!base) return;
    const box = map.getContainer().getBoundingClientRect();
    const size = map.getSize();
    const bot = Math.max(44, typeof bottom === 'function' ? bottom() : bottom); // 44px 이상: 지도 저작권 표시 위 // 지도 아래를 덮는 카드(탑승권·시트) 높이
    const taken = [];
    items.forEach((it) => it && it.pins.forEach((m) => { const c = map.latLngToContainerPoint(m.getLatLng()); taken.push({ x: c.x - 22, y: c.y - 22, w: 44, h: 44 }); const cp = m.getElement() && m.getElement().querySelector('.rcap'); if (cp) { const q = cp.getBoundingClientRect(); if (q.width > 60) taken.push({ x: q.left - box.left, y: q.top - box.top, w: q.width, h: q.height }); } }));
    // 이동수단 표지(mode-marks)의 점과 이름표도 피할 자리로 센다. 같은 자리 역 이름표는 아래에서 하나로 합친다.
    const rel = (el) => { const q = el.getBoundingClientRect(); return { x: q.left - box.left, y: q.top - box.top, w: q.width, h: q.height }; };
    const cont = map.getContainer();
    cont.querySelectorAll('[data-ep-hid]').forEach((e) => { e.style.visibility = ''; e.classList.remove('is-ep-hide'); delete e.dataset.epHid; });
    const hideEl = (e) => { if (e.classList.contains('rcap')) e.classList.add('is-ep-hide'); else e.style.visibility = 'hidden'; e.dataset.epHid = '1'; };
    const others = [...cont.querySelectorAll('.plab, .rtag, .rcap')].filter((e) => e.offsetParent !== null && (!e.classList.contains('rcap') || e.offsetWidth > 60)).map((e) => ({ e, rect: rel(e) })); // 다른 코드가 놓은 가게 이름표·코스 꼬리표
    others.forEach((o) => taken.push(o.rect));
    const marks = [...cont.querySelectorAll('.mm')];
    marks.forEach((m) => m.classList.remove('mm-merged'));
    const near = (ll, px, kind) => marks.find((m) => { if (kind && !m.classList.contains(kind)) return false; const a = (m.dataset.ll || '').split(',').map(Number); if (a.length < 2 || a.some(Number.isNaN)) return false; const c = map.latLngToContainerPoint(ll); const d = map.latLngToContainerPoint(a); return Math.hypot(c.x - d.x, c.y - d.y) < px; });
    const capOf = (m) => { const c = m && m.querySelector('.mm-cap'); return c ? c.textContent.trim() : ''; };
    const hit = (a, b) => a.x < b.x + b.w + 4 && a.x + a.w + 4 > b.x && a.y < b.y + b.h + 4 && a.y + a.h + 4 > b.y;
    /** 이름표 하나: 오른쪽·왼쪽·위·아래 순으로 비는 자리에 놓는다. force 가 아니면 자리가 없을 때 그리지 않는다(낮은 우선순위는 숨김). */
    const label = (ll, html, color, force) => {
      const m = L.marker(ll, { icon: L.divIcon({ className: 'rend-wrap', iconSize: [0, 0], html: `<span class="rlbl" style="--c:${color}">${html}</span>` }), interactive: false, keyboard: false, zIndexOffset: 2500 }).addTo(epLayer);
      const el = m.getElement() && m.getElement().firstElementChild;
      if (!el) return;
      const w = el.offsetWidth;
      const h = el.offsetHeight;
      const c = map.latLngToContainerPoint(ll);
      const spots = [[24, -h / 2], [-24 - w, -h / 2], [-w / 2, -h - 24], [-w / 2, 24], [24, -h - 20], [-24 - w, 20], [24, 20], [-24 - w, -h - 20]];
      let best = null;
      for (const [dx, dy] of spots) {
        const rect = { x: c.x + dx, y: c.y + dy, w, h };
        const out = rect.x < 4 || rect.x + w > size.x - 56 || rect.y < 4 || rect.y + h > size.y - bot;
        const n = (out ? 1000 : 0) + taken.filter((q) => hit(rect, q)).length;
        if (!best || n < best.n) best = { dx, dy, rect, n };
        if (n === 0) break;
      }
      if (best.n && !force) { epLayer.removeLayer(m); return; }
      // 보이는 지도(시트 위, 오른쪽 확대 단추 왼쪽) 안으로 밀어 넣는다: 어느 자리도 안에 안 들어가거나 앵커가 화면 밖이어도 잘리지 않게
      const cx = Math.max(4, Math.min(best.rect.x, size.x - 56 - w));
      const cy = Math.max(4, Math.min(best.rect.y, size.y - bot - h));
      best.dx += cx - best.rect.x; best.dy += cy - best.rect.y; best.rect.x = cx; best.rect.y = cy;
      el.style.transform = `translate(${best.dx}px, ${best.dy}px)`;
      taken.push(best.rect);
      others.forEach((o) => { if (hit(best.rect, o.rect)) { hideEl(o.e); } }); // 우선순위: 도착·출발 이름표가 가게 이름표보다 위, 겹치면 낮은 쪽을 숨긴다
    };
    // 우선순위: 도착(막차) > 출발 > 역 이름표 > 가게 핀 > 그 밖. 같은 역의 이름표는 검은 알약 하나로 합친다.
    const ends = items.map((it) => (it ? endOf(it.r) : null));
    // showEnds=false: 귀가 구간·도착 이름표는 부르는 쪽이 고른 귀가 선택지대로 그린다(코스 후보 시트)
    const curEnd = showEnds && cur >= 0 ? ends[cur] : null;
    if (curEnd && curEnd.kind === 'station' && curEnd.name) { // 같은 역을 가리키는 다른 이름표(코스 시트의 "역 · 막차")는 이 알약이 대신한다
      const ec = map.latLngToContainerPoint(curEnd.ll);
      others.forEach((o) => {
        if (!o.e.textContent.includes(curEnd.name) || Math.hypot(o.rect.x + o.rect.w / 2 - ec.x, o.rect.y + o.rect.h / 2 - ec.y) > 140) return;
        hideEl(o.e);
        const k = taken.indexOf(o.rect); if (k >= 0) taken.splice(k, 1);
      });
    }
    if (curEnd) {
      const on = items[cur];
      const m = curEnd.kind === 'station' ? near(curEnd.ll, 40, 'mm-subway') : null;
      let html;
      if (m) {
        const cap = capOf(m) || curEnd.name;
        m.classList.add('mm-merged');
        html = `<i class="rlbl-bar" style="background:${m.style.getPropertyValue('--c') || on.color}"></i>${esc(`${cap} · ${getLang() === 'en' ? 'last train' : '막차'} ${curEnd.time}`)}`;
      } else html = curEnd.kind === 'station' ? `<span class="rlbl-i">${ICON.train}</span>${esc(curEnd.text)}` : esc(curEnd.text);
      label(curEnd.ll, html, on.color, true);
    }
    marks.forEach((m) => { const c = m.querySelector('.mm-cap'); if (c && c.offsetParent && !m.classList.contains('mm-merged')) taken.push(rel(c)); const d = m.querySelector('.mm-dot'); if (d) taken.push(rel(d)); });
    const so = start && start.ll ? start.ll : base.r.origin ? [base.r.origin.lat, base.r.origin.lng] : null;
    const sc = so && map.latLngToContainerPoint(so);
    const dupStart = sc && others.some((o) => /^출발|^Start/.test(o.e.textContent.trim()) && Math.hypot(o.rect.x + o.rect.w / 2 - sc.x, o.rect.y + o.rect.h / 2 - sc.y) < 120); // 다른 코드가 이미 출발 이름표를 놓았으면 하나만
    if (so && !dupStart) {
      const sm = near(so, 40, 'mm-subway');
      const free = sm && !sm.classList.contains('mm-merged');
      if (free) sm.classList.add('mm-merged');
      label(so, esc(startText(base.r, free ? capOf(sm) || null : start && start.name)), '#111827', true);
    }
    if (showEnds) items.forEach((it, i) => {
      if (!it) return;
      const e = ends[i];
      if (!e) return;
      const on = i === cur;
      if (on) return;
      if (e.kind === 'station' || cur < 0) {
        L.marker(e.ll, { icon: L.divIcon({ className: 'rend-wrap', iconSize: [0, 0], html: `<span class="rend-dot" style="background:${it.color};opacity:${cur >= 0 ? 0.4 : 1}"></span>` }), interactive: false, keyboard: false, zIndexOffset: 120 }).addTo(epLayer);
      }
    });
  }
  let epTimer = 0;
  const epSoon = () => { clearTimeout(epTimer); epTimer = setTimeout(() => { if (map._loaded && map._mapPane) endpoints(); }, 80); };
  let capTimer = 0;
  const capSoon = () => { clearTimeout(capTimer); capTimer = setTimeout(() => { if (map._loaded && map._mapPane) capLayout(); }, 60); };
  function select(sel) {
    current = sel;
    items.forEach((it, i) => {
      const on = i === sel;
      const dim = sel >= 0 && !on;
      if (mute) { // 색 다시 칠하기: 고른 동선은 파랑, 나머지는 회색
        const c = on ? mute.on : mute.off;
        it.color = c;
        it.line.setStyle({ color: c });
        it.approx.setStyle({ color: c });
        it.pins.forEach((p) => { const el = p.getElement(); const dot = el && el.querySelector('.rpin'); if (dot) dot.style.background = c; const nb = el && el.querySelector('.rpin-n'); if (nb) nb.style.background = c; });
      }
      // mute(코스 후보 시트, 확인 25 B): 고르지 않은 코스는 가는 회색 선. 그 밖에는 고르지 않은 동선을 0.35로 흐리게
      const fade = mute ? 0.8 : 0.35;
      it.line.setStyle({ weight: on ? 8 : mute ? 3 : 6.5, opacity: dim ? fade : 1 });
      it.halo.setStyle({ weight: on ? 12 : mute ? 6 : 10, opacity: dim ? fade : 0.95 });
      it.approx.setStyle({ weight: on ? 3.5 : APPROX_W, opacity: dim ? 0.25 : APPROX_O });
      it.pins.forEach((p, k) => { p.setZIndexOffset((on ? 700 : 100) + k); const el = p.getElement(); if (el) { el.style.opacity = dim ? (labels ? '0.75' : '0.45') : ''; el.style.display = mute && !on ? 'none' : ''; } }); // mute: 고르지 않은 코스는 선만(확인 25 B)
      if (it.bubble) it.bubble.setZIndexOffset(on ? 900 : 800);
    });
    if (sel >= 0 && items[sel]) { items[sel].halo.bringToFront(); items[sel].line.bringToFront(); items[sel].approx.bringToFront(); }
    dedupePins();
    capLayout();
    arrows.update();
    endpoints();
  }
  /** 말풍선이 선·핀·다른 말풍선을 덮지 않게, 순위 순서대로 선 위 자리를 골라 위나 아래에 놓는다. */
  function layout() {
    if (!bubbles || !map._loaded) return;
    const size = map.getSize();
    const pt = (ll) => map.latLngToContainerPoint(ll);
    const taken = items.flatMap((it) => (it ? [...it.r.pins, ...(it.r.origin ? [it.r.origin] : [])] : [])).map((p) => { const c = pt([p.lat, p.lng]); return { x: c.x - 22, y: c.y - 22, w: 44, h: 44 }; });
    const hit = (a, b) => a.x < b.x + b.w + 4 && a.x + a.w + 4 > b.x && a.y < b.y + b.h + 4 && a.y + a.h + 4 > b.y;
    items.forEach((it) => {
      if (!it || !it.bubble || !it.path.length) return;
      const box = it.bubble.getElement() && it.bubble.getElement().firstElementChild;
      const w = (box && box.offsetWidth) || 130;
      const h = (box && box.offsetHeight) || 34;
      let best = null;
      for (const f of [0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8, 0.9]) {
        const ll = along(it.path, f);
        const c = pt(ll);
        for (const oy of [-(h / 2 + 10), h / 2 + 10, -(h * 1.5 + 14), h * 1.5 + 14]) {
          const rect = { x: c.x - w / 2, y: c.y + oy - h / 2, w, h };
          const out = rect.x < 4 || rect.x + w > size.x - 4 || rect.y < 4 || rect.y + h > size.y - 4;
          const score = (out ? 1e6 : 0) + taken.reduce((n, t) => n + (hit(rect, t) ? Math.max(1, Math.min(rect.x + w, t.x + t.w) - Math.max(rect.x, t.x)) * Math.max(1, Math.min(rect.y + h, t.y + t.h) - Math.max(rect.y, t.y)) : 0), 0);
          if (!best || score < best.score) best = { ll, oy, rect, score };
          if (score === 0) break;
        }
        if (best && best.score === 0) break;
      }
      it.bubble.setLatLng(best.ll);
      if (box) box.style.transform = `translate(-50%, calc(-50% + ${best.oy}px))`;
      taken.push(best.rect);
    });
  }
  function sync(route) {
    items.forEach((it) => {
      if (route && it.r !== route) return;
      const before = it.path;
      it.path = flat(it.r);
      if (before.length !== it.path.length) (it.anims || []).forEach((a) => a.skip()); // 선이 바뀌면 그리던 길이가 맞지 않으니 바로 끝 모습으로
      it.halo.setLatLngs(solidOf(it.r));
      it.line.setLatLngs(solidOf(it.r));
      it.approx.setLatLngs(roughOf(it.r));
    });
    dedupePins();
    layout();
    capLayout();
    arrows.update();
    endpoints();
  }
  map.on('moveend', dedupePins);
  map.on('moveend', epSoon);
  if (labels) map.on('moveend', capSoon);
  if (bubbles) { map.on('moveend', layout); layout(); }
  select(selected);
  { const t = setTimeout(() => { if (map._loaded && map._mapPane) endpoints(); }, 600); map.once('unload', () => { clearTimeout(t); clearTimeout(epTimer); clearTimeout(capTimer); }); } // 이동수단 표지가 이 뒤에 놓여도 같은 역 이름표를 합친다
  /** 등장: 동선을 순위 순으로 120ms 간격으로 그어 나가고, 핀은 선이 닿을 즈음 나타난다. 확대가 시작되면 바로 끝 모습. */
  const skipIntro = () => items.forEach((it) => it && (it.anims || []).forEach((a) => a.skip()));
  if (intro && !reduced()) {
    items.forEach((it, i) => {
      if (!it) return;
      const delay = i * 120;
      const h = drawPath(it.halo, { delay });
      const l = drawPath(it.line, { delay });
      it.anims = [h, l];
      if (it.approx._path) fadeIn(it.approx._path, { delay }); // 직선 근사 조각은 길이로 긋지 않고 옅게 나타낸다
      const ms = l.ms || dur('--nc-dur-draw', 900);
      it.pins.forEach((p, k) => { const el = p.getElement(); if (el && !el.classList.contains('is-dup')) popIn(el, { delay: delay + (ms * (k + 1)) / (it.pins.length + 1) + k * 80 }); }); // 확인 12: 선이 닿을 때 핀 팝, 80ms 간격
      const be = it.bubble && it.bubble.getElement();
      if (be) fadeIn(be, { delay: delay + ms * 0.5 });
    });
    map.once('zoomstart', skipIntro);
  }
  if (labels) { const t = setTimeout(() => { capLayout(); endpoints(); }, items.length * 120 + 1600); map.once('unload', () => clearTimeout(t)); } // 핀이 다 자란 뒤 이름표 자리를 한 번 더 맞춘다
  return {
    layer, select, sync,
    points: () => [...items.flatMap((it) => it.path), ...items.flatMap((it) => it.r.pins.map((p) => [p.lat, p.lng]))],
    layout,
    skip: skipIntro,
    remove: () => { clearTimeout(capTimer); clearTimeout(epTimer); map.off('moveend', epSoon); arrows.remove(); epLayer.remove(); map.off('moveend', capSoon); map.off('moveend', dedupePins); map.off('moveend', layout); map.off('zoomstart', skipIntro); layer.remove(); },
  };
}

// ------------------------------------------------------------------ 홈 ① 예시 동선: 이 공연으로 실제 /api/plan을 돌려 받은 동선들
// 받은 동선은 이 브라우저(localStorage)에 남긴다. 다시 들어오면 남긴 것을 바로 그리고, 10분이 지났으면 뒤에서 새로 받아 바꾼다.
// 서버도 같은 요청의 결과를 미리 계산해 두므로(server/home_routes.py) 새로 받는 것도 보통 1초 안이다.
const TTL = 10 * 60 * 1000;
const KEEP = 24 * 60 * 60 * 1000; // 하루 넘은 것은 쓰지 않는다
const KEEP_N = 8; // 공연·날짜 몇 개까지 남길지(용량)
const PREFIX = 'nchalo.home.routes.v4:';
const VARIANTS = [{ prefs: [], budget_per_person: 50000 }, { prefs: ['디저트'], budget_per_person: 30000 }, { prefs: ['야경'], budget_per_person: 80000 }]; // server/home_routes.py VARIANTS 와 같게
const store = () => { try { return window.localStorage; } catch (_) { return null; } };
function stash(k, v) {
  const ls = store();
  if (!ls) return;
  try {
    ls.setItem(k, JSON.stringify(v));
    const mine = [];
    for (let i = 0; i < ls.length; i += 1) { const x = ls.key(i); if (x && x.startsWith(PREFIX)) mine.push(x); }
    if (mine.length > KEEP_N) mine.map((x) => [x, (unstash(x) || { t: 0 }).t]).sort((p, q) => p[1] - q[1]).slice(0, mine.length - KEEP_N).forEach(([x]) => ls.removeItem(x));
  } catch (_) { try { ls.removeItem(k); } catch (__) { /* blocked */ } }
}
function unstash(k) { try { const ls = store(); return ls ? JSON.parse(ls.getItem(k)) : null; } catch (_) { return null; } }
const inflight = new Map();

function sampleArgs(ev, { home: at, start: sp, when: whenAt } = {}) {
  // 공연 없이(ev 없음): 고른 출발지(sp, 전국 #375)면 area:'auto'+좌표, 없으면 잠실에서 daily로 돌린다(코스 고르기 requestFromForm 과 같은 규칙)
  const from = !ev && sp && typeof sp.lat === 'number' && typeof sp.lng === 'number' ? sp : null;
  // 귀가지: 홈이 정한 집(저장·현재 위치), 없으면 마곡 기준 예시
  const home = at && typeof at.lat === 'number' ? at : HOMES.find((h) => h.id === 'magok');
  const who = ev ? ev.id : `daily@${from ? `${from.lat.toFixed(3)},${from.lng.toFixed(3)}` : 'jamsil'}${whenAt ? `@${whenAt}` : ''}`;
  const mine = at && typeof at.lat === 'number'; // 정한 집(귀갓길이 담긴다) — 새로 들어오면 fresh-visit.js 가 지운다. 마곡 예시는 남긴다
  const key = `${PREFIX}${mine ? `${home.lat.toFixed(3)},${home.lng.toFixed(3)}` : 'magok'}:${who}:${getLang()}`;
  const common = { duration_min: 180, party_size: 2, home: home ? { lat: home.lat, lng: home.lng } : null, gender: null, lang: getLang() };
  const evArea = ev && eventArea(ev); // 3개 지역 밖 공연은 area:'auto' + 공연장 좌표(서버 #309)
  const base = ev
    ? { ...(evArea || { area: ev.area || 'jamsil' }), mode: 'event', event_id: ev.id, start: ev.end || undefined, ...common }
    : { ...(from ? { area: 'auto', center: { lat: from.lat, lng: from.lng, ...(from.name ? { name: from.name } : {}) } } : { area: 'jamsil' }), mode: 'daily', event_id: null, ...(whenAt ? { start: whenAt } : {}), ...common }; // 시작 시각은 비워 엔진 규칙(21시 전 21:00, 뒤면 지금)
  return { key, base };
}

/** 서버에 세 가지(기본, 디저트 저예산, 야경)를 한꺼번에 묻는다. 같은 열쇠로 이미 묻는 중이면 그 약속을 같이 쓴다. */
// 서버가 '이 요청으로는 못 만든다'(4xx, 예: 그 동네 가게 정보 없음 422)고 답한 열쇠는 10분 동안 다시 묻지 않는다(#760, 사용성 시험 N07: 같은 422 를 72번 반복)
const refused = new Map();
const REFUSE_MS = 10 * 60 * 1000;
const isRefusal = (x) => x.status === 'rejected' && x.reason && Number(x.reason.status) >= 400 && Number(x.reason.status) < 500 && Number(x.reason.status) !== 429;
function fetchSample(key, base, { max = 8, onChange, alive } = {}) {
  if (inflight.has(key)) return inflight.get(key); // 미리 받기와 겹치면 같은 약속을 쓴다
  const no = refused.get(key);
  if (no && Date.now() - no.t < REFUSE_MS) {
    const empty = [];
    empty.failed = true;
    empty.reason = no.reason;
    empty.done = Promise.resolve();
    return Promise.resolve(empty);
  }
  const p = (async () => {
    // 서버가 잠깐 안 받을 때(배포 중 502, 시간 초과) 세 요청이 다 실패하면 2·5·10초 뒤 다시 묻는다. 빈 결과(그 동네에 동선 없음)는 다시 묻지 않는다.
    // 4xx 거절(같은 요청을 다시 보내도 같은 답)은 다시 묻지 않는다.
    let plans = [];
    for (const wait of [0, 2000, 5000, 10000]) {
      if (wait) { await new Promise((ok) => setTimeout(ok, wait)); if (alive && !alive()) break; }
      plans = await Promise.allSettled(VARIANTS.map((v) => api.post('/api/plan?k=5', { ...base, ...v })));
      if (plans.some((x) => x.status === 'fulfilled')) break;
      if (plans.every(isRefusal)) {
        refused.set(key, { t: Date.now(), reason: (plans[0].reason && plans[0].reason.message) || '' });
        break;
      }
    }
    const seen = new Set();
    const routes = [];
    for (const x of plans) {
      if (x.status !== 'fulfilled') continue;
      for (const pkg of (x.value && x.value.packages) || []) {
        const k = (pkg.stops || []).filter((st, i) => i > 0 && st.kind !== 'home').map((st) => st.ref || st.name).join('|');
        if (!k || seen.has(k) || routes.length >= max) continue;
        seen.add(k);
        const r = routeOf(pkg);
        r.req = x.value.request || null; // 이 동선 자세히 보기로 넘어갈 때 상세·예약 화면이 쓰는 요청
        routes.push(r);
      }
    }
    // 길을 못 받아 아직 직선인 구간이 남은 동선은 저장하지 않는다(직선이 굳는 것을 막는다). 다시 묻기까지 다 끝나 직선이 없어졌을 때만 저장한다(#404).
    const refined = routes.map((r) => refineLegs(r, onChange, { alive }));
    const settle = () => { if (routes.length && !routes.some((r) => r.legs.some((l) => l.rough))) stash(key, { t: Date.now(), routes: [...routes] }); };
    routes.failed = !plans.some((x) => x.status === 'fulfilled'); // 끝내 못 받음(빈 동네와 구분)
    if (routes.failed && plans.length && plans.every(isRefusal)) routes.reason = (plans[0].reason && plans[0].reason.message) || ''; // 서버가 알려 준 이유(#760)
    routes.done = Promise.all(refined).then(settle);
    Promise.all(refined.map((x) => x.all)).then(settle);
    return routes;
  })();
  inflight.set(key, p);
  p.finally(() => inflight.delete(key));
  return p;
}

/** 같은 동선 모음인지(가게 순서와 선 점 개수). 새로 받은 것이 같으면 다시 그리지 않는다. */
export function routesSig(rs) {
  return (rs || []).map((r) => `${(r.pins || []).map((p) => `${p.lat.toFixed(5)},${p.lng.toFixed(5)}`).join(';')}#${(r.legs || []).map((l) => (l.line || []).length).join(',')}`).join('|');
}

/**
 * 이 공연이 끝난 뒤(공연 없이면 start 출발지·잠실에서) 갈 수 있는 동선 최대 `max`개. 일행 2명·마곡 귀가로 플랜을 세 번(기본, 디저트 저예산, 야경) 돌려
 * 서로 다른 골목 조합만 모은다. 하나도 못 받으면 [].
 * 이 브라우저에 남긴 결과가 있으면 그것을 바로 돌려준다(routes.cached = true). 10분이 지났으면 routes.refresh 가 새로 받은 모음(또는 null)으로 끝난다.
 * onChange(route)는 길 따라 다시 그린 구간이 생길 때마다 불린다.
 */
export async function loadSampleRoutes(ev, { max = 8, onChange, home, alive, start, when } = {}) { // when: 공연 없이 고른 날짜·시각(ISO, #633)
  const { key, base } = sampleArgs(ev, { home, start, when });
  const hit = unstash(key);
  const age = hit && Array.isArray(hit.routes) && hit.routes.length ? Date.now() - hit.t : Infinity;
  if (age < KEEP) {
    const routes = hit.routes;
    routes.cached = true;
    routes.failed = false;
    if (age >= TTL) routes.refresh = fetchSample(key, base, { max, alive }).then((n) => (n && n.length && !n.failed ? n : null)).catch(() => null);
    return routes;
  }
  // 설문에서 정한 '내 집' 기준은 처음이면 서버가 새로 계산해 5~11초 걸린다(12-19).
  // 서버가 공연마다 미리 계산해 둔 기본 귀가지(마곡) 동선을 먼저 그리고, 내 집 기준은 뒤에서 받아 바꿔 그린다.
  if (home && typeof home.lat === 'number') {
    const d = sampleArgs(ev, { start, when });
    const dh = unstash(d.key);
    let quick = dh && Array.isArray(dh.routes) && dh.routes.length && Date.now() - dh.t < KEEP ? dh.routes : null;
    if (!quick) {
      quick = await Promise.race([fetchSample(d.key, d.base, { max, alive }).catch(() => null), new Promise((ok) => setTimeout(() => ok(null), QUICK_MS))]);
    }
    if (quick && quick.length && !quick.failed) {
      const hm = { lat: home.lat, lng: home.lng };
      const routes = quick.map((r) => ({ ...r, req: r.req ? { ...r.req, home: hm } : r.req })); // 자세히 보기는 내 집 기준으로 다시 짠다
      routes.cached = true;
      routes.failed = false;
      routes.provisional = true; // 내 집 기준이 오면 같은 가게여도 바꿔 그린다(귀갓길·막차가 다르다)
      routes.refresh = fetchSample(key, base, { max, alive }).then((n) => (n && n.length && !n.failed ? n : null)).catch(() => null);
      return routes;
    }
  }
  return fetchSample(key, base, { max, onChange, alive });
}
const QUICK_MS = 2500; // 기본 귀가지 동선을 이만큼만 기다린다(서버 캐시면 1초 안)

/** 드롭다운에 보이는 공연 몇 개를 미리 받아 둔다(남긴 것이 없을 때만, 한 번에 하나씩). 바꾸는 즉시 그릴 수 있다. */
export async function prefetchSampleRoutes(evs, { home, limit = 2 } = {}) {
  for (const ev of (evs || []).slice(0, limit)) {
    const { key, base } = sampleArgs(ev, { home });
    const hit = unstash(key);
    if (hit && Date.now() - hit.t < TTL) continue;
    try { const rs = await fetchSample(key, base); await rs.done; } catch (_) { /* 미리 받기는 덤 */ }
  }
}

// 카카오 홈 지도(kakao-map.js, ?map=kakao)가 같은 모양·같은 글을 쓰도록 내보낸다. Leaflet 쪽 동작은 그대로다.
export { PIN_ICON, APPROX_W, APPROX_O, flat, solidOf, roughOf, kindOf, looksAddress, shortName, endOf, startText };
