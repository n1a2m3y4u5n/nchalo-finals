// 이동 화면의 귀가 대중교통 경로 (Figma 145:700 아래 줄: 휴대폰 198:119 · 대략 계산 199:133 · PC 198:292 · 선 규칙 199:231).
// 값은 예약의 home_plan.route(서버 ODsay 경로, #296)에서 온다: sections[{mode, minutes, line, start, end, stations, path}].
// sections 가 없으면(approx: true, 또는 route 자체가 없음) 회색 파선 직선과 "대략 계산"으로 그린다. 없는 값은 지어내지 않는다.
import { tt } from './i18n.js';
import { esc, fmtDur } from './format.js';
import { api, goodRoute } from './api.js';
import { ICON } from './ui.js';
import { extMapsHTML, estimateNote } from './ext-maps.js';
import { WALK_BLUE, INK, GRAY, lineColor } from './line-color.js';
import { sectionMarks, addMarks } from './mode-marks.js';
import { walkSummary } from './trip.js';

export { GRAY, lineColor };

const ll = (p) => (p && typeof p.lat === 'number' && typeof p.lng === 'number' ? [p.lat, p.lng] : null);
const stn = (s) => { const t = String(s || '').replace(/\s*\(.*\)\s*$/, '').trim(); return t && !/역$/.test(t) ? `${t}역` : t; }; // 카카오 역 이름 꼬리표 '(평화의문)'은 뺀다(course-b.js 와 같은 규칙)
const mins = (m) => Math.max(1, Math.round(Number(m) || 0));
/** "9호선(급행)" -> "9호선 급행" (Figma 198:119 표기). */
export const lineText = (s) => String((s && s.line) || '').replace(/\((급행|일반|직행)\)/, ' $1');

/** 외부 지도 링크용 양 끝: 집(정거장 kind=home 또는 package.home) 바로 앞 가게 → 집. 없으면 null. */
function extEnds(pkg) {
  const stops = (pkg.stops || []).filter((s) => s && typeof s.lat === 'number' && typeof s.lng === 'number');
  const i = stops.map((s) => s.kind).lastIndexOf('home');
  const home = i >= 0 ? stops[i] : pkg.home;
  const from = i > 0 ? stops[i - 1] : stops[stops.length - 1];
  if (!home || typeof home.lat !== 'number' || !from) return null;
  return { from: { name: from.name, lat: from.lat, lng: from.lng }, to: { name: tt('집', 'Home'), lat: home.lat, lng: home.lng } };
}

/** 귀가 경로 상태: { real: sections 있음, sections, from(마지막 가게), to(집 좌표|null) } 또는 null(지하철 귀가가 아님). */
export function homeRoute(b, hp) {
  if (!hp) return null;
  const r = hp.route || null;
  const secs = r && !r.approx && Array.isArray(r.sections) ? r.sections.filter((s) => s && s.mode) : [];
  const transitHome = hp.mode === 'subway' || (hp.mode === 'intercity' && (hp.local_mode === 'subway' || secs.some((s) => s.mode === 'subway' || s.mode === 'bus')));
  if (!transitHome) return null;
  const stops = (b.package.stops || []).filter((s) => typeof s.lat === 'number');
  const last = stops[stops.length - 1];
  const real = secs.some((s) => s.mode !== 'walk' && Array.isArray(s.path) && s.path.length);
  const hs = hp.intercity && hp.intercity.hsr && hp.intercity.hsr.trip && (hp.intercity.hsr.options || [])[0] ? hp.intercity.hsr : null;   // 고속철도 귀가(#665)
  return { real, hsr: hs ? { trip: hs.trip, opt: hs.options[0] } : null, sections: real ? secs : [], from: ll(last), to: ll(b.package.home), name: (b.package.home && b.package.home.name) || '', lastMile: hp.last_mile || null, source: (r && r.source) || '', ext: extEnds(b.package) };
}

/** 내린 역 → 집 문 앞 한 줄(#375). last_mile 이 없으면 ''. */
function lastMileRow(lm) {
  if (!lm || !lm.mode) return '';
  const from = lm.from ? tt(`${lm.from}에서 집 앞까지`, `from ${lm.from} to your door`) : tt('내린 곳에서 집 앞까지', 'to your door');
  if (lm.mode === 'walk') {
    const ws = walkSummary({ rawMin: lm.minutes, rawDistM: typeof lm.distance_km === 'number' ? lm.distance_km * 1000 : null, alightName: lm.from || '' });
    if (ws.walkMin === 0) return `<li class="tr-leg walk"><span class="tr-rail" aria-hidden="true"><i class="tr-walk"></i></span><div class="tr-body"><p class="tr-w"><b>${esc(ws.subText || tt('집 바로 앞', 'Right at your door'))}</b></p></div></li>`;
    return `<li class="tr-leg walk"><span class="tr-rail" aria-hidden="true"><i class="tr-walk"></i></span><div class="tr-body"><p class="tr-w"><b>${esc(tt(`도보 ${fmtDur(mins(lm.minutes))}`, `Walk ${fmtDur(mins(lm.minutes))}`))}</b><span>${esc(from)}</span></p></div></li>`;
  }
  const fare = typeof lm.fare_won === 'number' ? tt(` · 약 ${lm.fare_won.toLocaleString('ko-KR')}원`, ` · about ₩${lm.fare_won.toLocaleString('en-US')}`) : '';
  return `<li class="tr-leg ride"><span class="tr-rail" aria-hidden="true"><i class="tr-bar" style="--c:${INK}"></i></span><div class="tr-body"><p class="tr-t"><b>${esc(tt('택시', 'Taxi'))}</b><span class="num">${esc(tt(`약 ${fmtDur(mins(lm.minutes))}`, `~${fmtDur(mins(lm.minutes))}`))}</span></p><p class="tr-s">${esc(from + fare)}</p>${lm.note ? `<p class="tr-s">${esc(lm.note)}</p>` : ''}</div></li>`;
}

/**
 * 코스 일정(상세 timeline)에 끼워 넣을 귀가 대중교통 구간들(12-19: "대중교통 길 순서"를 따로 두지 않고 한 타임라인으로).
 * [{ kind: 'walk'|'xfer'|'ride'|'taxi', title, sub, minutes, color }]. 실제 경로(real)가 없으면 [].
 */
// 걷는 거리 글자(12-19): 구간 distance_m(카카오·자체 길찾기) 있을 때만
const distText = (x) => { const m = Number(x && (x.distance_m != null ? x.distance_m : (x.distance_km != null ? x.distance_km * 1000 : NaN))); return Number.isFinite(m) && m > 0 ? (m < 1000 ? `${Math.max(10, Math.round(m / 10) * 10)}m` : `${(m / 1000).toFixed(1)}km`) : ''; };
const withDist = (text, x) => { const d = distText(x); return d ? `${text} · ${d}` : text; };

export function stepItems(hr) {
  if (!hr || !hr.real || hr.hsr) return [];
  const secs = hr.sections || [];
  const out = [];
  secs.forEach((s, i) => {
    const m = mins(s.minutes);
    if (s.mode === 'taxi') { out.push({ kind: 'taxi', title: tt('택시', 'Taxi'), sub: s.start ? tt(`${s.start}에서`, `from ${s.start}`) : '', minutes: m, color: INK }); return; }
    if (s.mode === 'walk') {
      const prev = secs.slice(0, i).reverse().find((x) => x.mode !== 'walk');
      const next = secs.slice(i + 1).find((x) => x.mode !== 'walk');
      if (prev && next) out.push({ kind: 'xfer', title: tt('환승', 'Transfer'), sub: tt(`${lineText(next)} 타는 곳으로`, `to ${lineText(next)}`), minutes: m, dist: distText(s), color: GRAY });
      else if (next) out.push({ kind: 'walk', title: tt('도보', 'Walk'), sub: next.mode === 'subway' ? tt(`${stn(next.start)}까지`, `to ${next.start}`) : tt(`${next.start} 정류장까지`, `to ${next.start} stop`), minutes: m, dist: distText(s), color: WALK_BLUE });
      else if (prev) out.push({ kind: 'walk', title: tt('도보', 'Walk'), sub: prev.mode === 'subway' ? tt(`${stn(prev.end)}에서 집까지`, `from ${prev.end} to home`) : tt('내린 곳에서 집까지', 'from the stop to home'), minutes: m, dist: distText(s), color: WALK_BLUE });
      return;
    }
    const dir = s.mode === 'subway' && s.direction ? tt(`${s.direction} 방면`, `towards ${s.direction}`) : '';
    const sub = [s.start && s.end ? `${s.start} → ${s.end}` : '', dir].filter(Boolean).join(' · ');
    out.push({ kind: 'ride', mode: s.mode, title: lineText(s) || tt('지하철', 'Subway'), sub, minutes: m, color: lineColor(s) });
  });
  const lm = hr.lastMile;
  if (lm && lm.mode && !secs.slice(-1).some((x) => x.mode === 'walk' || x.mode === 'taxi')) {
    out.push(lm.mode === 'walk'
      ? { kind: 'walk', title: tt('도보', 'Walk'), sub: tt('내린 곳에서 집까지', 'from the stop to home'), minutes: mins(lm.minutes), color: WALK_BLUE }
      : { kind: 'taxi', title: tt('택시', 'Taxi'), sub: lm.from ? tt(`${lm.from}에서 집 앞까지`, `from ${lm.from} to your door`) : '', minutes: mins(lm.minutes), color: INK });
  }
  return out;
}

/** 시트 구간 목록(세로 레일). approx: {walk, ride} 분(알 때만). */
export function legsHTML(hr, approx = {}) {
  const row = (rail, body, cls = '') => `<li class="tr-leg${cls}"><span class="tr-rail" aria-hidden="true">${rail}</span><div class="tr-body">${body}</div></li>`;
  const walk = (bold, rest, gray, xfer) => row(`<i class="tr-walk${gray ? ' gray' : ''}${xfer ? ' xfer' : ''}"></i>`, `<p class="tr-w"><b>${esc(bold)}</b>${rest ? `<span>${esc(rest)}</span>` : ''}</p>`, xfer ? ' walk xfer' : ' walk');
  const out = [];
  if (!hr.real) {
    out.push(walk(Number.isFinite(approx.walk) ? tt(`도보 약 ${fmtDur(mins(approx.walk))}`, `Walk ~${fmtDur(mins(approx.walk))}`) : tt('도보', 'Walk'), tt('가까운 역까지', 'to the nearest station'), true));
    out.push(row('<i class="tr-bar" style="--c:#C3C8D0"></i>', `<p class="tr-t"><b>${esc(Number.isFinite(approx.ride) ? tt(`지하철 약 ${fmtDur(mins(approx.ride))}`, `Subway ~${fmtDur(mins(approx.ride))}`) : tt('지하철', 'Subway'))}</b></p><p class="tr-s">${esc(tt('타는 역과 환승은 아직 몰라요', 'Boarding station and transfers are not known yet'))}</p>`, ' ride'));
    out.push(lastMileRow(hr.lastMile) || walk(tt('도보', 'Walk'), tt('내린 역에서 집까지', 'from the station to home'), true));
    return `<ol class="tr-legs approx">${out.join('')}</ol>
      <div class="tr-note">${ICON.info}<p>${esc(tt('실시간 경로를 못 받아 거리로 계산했어요', 'Live route unavailable, estimated by distance'))}<span>${esc(tt('잠시 뒤 다시 받아 볼게요', 'We will try again shortly'))}</span></p></div>${extLinks(hr, 'approx')}`;
  }
  const secs = hr.sections;
  secs.forEach((s, i) => {
    if (s.mode === 'taxi') { // 내린 역 → 집 문 앞이 멀면 택시 근사(#375)
      out.push(lastMileRow({ ...(hr.lastMile || {}), mode: 'taxi', from: s.start, minutes: s.minutes, fare_won: s.fare_won ?? (hr.lastMile || {}).fare_won }));
      return;
    }
    if (s.mode === 'walk') {
      const prev = secs.slice(0, i).reverse().find((x) => x.mode !== 'walk');
      const next = secs.slice(i + 1).find((x) => x.mode !== 'walk');
      const m = mins(s.minutes);
      if (prev && next) out.push(walk(withDist(tt(`환승 ${fmtDur(m)}`, `Transfer ${fmtDur(m)}`), s), tt(`${lineText(next)} 타는 곳으로`, `to ${lineText(next)}`), false, true));
      else if (next) out.push(walk(withDist(tt(`도보 ${fmtDur(m)}`, `Walk ${fmtDur(m)}`), s), next.mode === 'subway' ? tt(`${stn(next.start)}까지`, `to ${next.start}`) : tt(`${next.start} 정류장까지`, `to ${next.start} stop`)));
      else if (prev && hr.hsr) out.push(walk(withDist(tt(`도보 ${fmtDur(m)}`, `Walk ${fmtDur(m)}`), s), tt(`${hr.hsr.opt.origin_name} 타는 곳까지`, `to the ${hr.hsr.opt.origin_name} platform`)));
      else if (prev) out.push(walk(withDist(tt(`도보 ${fmtDur(m)}`, `Walk ${fmtDur(m)}`), s), prev.mode === 'subway' ? tt(`${stn(prev.end)}에서 집까지`, `from ${prev.end} to home`) : tt('내린 곳에서 집까지', 'from the stop to home')));
      return;
    }
    const c = lineColor(s);
    const unit = s.mode === 'bus' ? tt('정류장', ' stops') : tt('정거장', ' stops');
    const dir = s.mode === 'subway' && s.direction ? tt(`${s.direction} 방면`, `towards ${s.direction}`) : ''; // 방면(#495), 없으면 뺀다
    const sub = [s.start && s.end ? `${s.start} → ${s.end}` : '', dir, s.stations ? `${s.stations}${unit}` : ''].filter(Boolean).join(' · ');
    out.push(row(`<i class="tr-bar" style="--c:${c}"></i><i class="tr-st" style="--c:${c}"></i><i class="tr-st end" style="--c:${c}"></i>`,
      `<p class="tr-t"><b>${esc(lineText(s) || tt('지하철', 'Subway'))}</b><span class="num">${esc(fmtDur(mins(s.minutes)))}</span></p>${sub ? `<p class="tr-s">${esc(sub)}</p>` : ''}${liveBus(s) ? `<p class="tr-bus" data-bus-i="${i}" aria-live="polite" hidden></p>` : ''}`, ' ride'));
  });
  if (hr.hsr) { // 고속철도(#665): 대기 → 열차 → 도착역에서 집 앞까지
    const { opt, trip } = hr.hsr;
    const to = `${opt.dest_name}${/역$/.test(opt.dest_name) ? '' : '역'}`;
    if (trip.parts.wait_min > 0) out.push(walk(tt(`대기 ${fmtDur(trip.parts.wait_min)}`, `Wait ${fmtDur(trip.parts.wait_min)}`), tt(`${opt.origin_name}에서 ${opt.kind} ${opt.dep} 출발까지`, `until the ${opt.dep} ${opt.kind}`), true));
    out.push(row(`<i class="tr-bar" style="--c:#0B4EA2"></i><i class="tr-st" style="--c:#0B4EA2"></i><i class="tr-st end" style="--c:#0B4EA2"></i>`,
      `<p class="tr-t"><b>${esc(opt.kind)}</b><span class="num">${esc(fmtDur(opt.minutes))}</span></p><p class="tr-s">${esc(`${opt.origin_name} ${opt.dep} → ${to} ${opt.arr}`)}</p>`, ' ride'));
    out.push(lastMileRow(hr.lastMile) || walk(tt('도보', 'Walk'), tt(`${to}에서 집까지`, 'from the station to home'), true));
  }
  return `<ol class="tr-legs">${out.join('')}</ol>${hr.source === 'local' ? extLinks(hr, 'local') : ''}`;
}

/** 근사·자체 계산 경로 아래: 추정 안내와 카카오맵·네이버 지도 대중교통 길 링크(#433). */
function extLinks(hr, source) {
  return hr.ext ? extMapsHTML(hr.ext.from, hr.ext.to, source === 'local' ? estimateNote('local') : '') : '';
}

// ------------------------------------------------------------------ 버스 실시간 도착 (#321)
// 버스 구간에 서울 노선ID(bus_route_id)와 정류소 번호(ars_id|station_id)가 있으면 GET /api/bus/arrival 로
// "3분 후 도착 · 다음 12분"을 레일 줄 아래에 붙인다. 30초마다(화면이 보일 때만) 다시 받고, 실패·정보 없음이면 줄을 숨긴다.
const BUS_POLL_MS = 30000;
const liveBus = (s) => !!(s && s.mode === 'bus' && s.bus_route_id && (s.ars_id || s.station_id));

/** /api/bus/arrival 응답 → 한 줄 글. 보일 것이 없으면 ''. */
export function busArrivalText(d) {
  if (!d || d.fallback || !d.found || !Array.isArray(d.arrivals) || !d.arrivals.length) return '';
  const when = (a) => (a.minutes === 0 || a.status === 'arriving' ? tt('곧 도착', 'arriving now')
    : Number.isFinite(a.minutes) ? tt(`${fmtDur(a.minutes)} 후 도착`, `in ${fmtDur(a.minutes)}`) : (a.status === 'waiting' ? tt('출발 대기', 'waiting to depart') : ''));
  const [a, b] = d.arrivals;
  const first = when(a);
  if (!first) return '';
  const parts = [];
  if (a.is_last) parts.push(tt('막차 버스', 'Last bus'));
  parts.push(first);
  if (b && Number.isFinite(b.minutes)) parts.push(b.is_last ? tt(`다음 ${fmtDur(b.minutes)}(막차)`, `next ${fmtDur(b.minutes)} (last)`) : tt(`다음 ${fmtDur(b.minutes)}`, `next ${fmtDur(b.minutes)}`));
  return parts.join(' · ');
}

/** 레일 목록의 버스 줄을 살아 있게 한다. getRoot(): 지금 레일이 그려진 요소. 반환 { apply(): 다시 그린 뒤 부름, dispose() }. */
export function busLive(hr, getRoot, fetcher) {
  const legs = hr && hr.real ? hr.sections.map((s, i) => [s, i]).filter(([s]) => liveBus(s)) : [];
  const got = new Map();
  let timer = null;
  let dead = false;
  const apply = () => {
    const root = getRoot();
    if (!root) return;
    root.querySelectorAll('[data-bus-i]').forEach((el) => {
      const v = got.get(Number(el.dataset.busI));
      el.hidden = !v;
      el.classList.toggle('last', !!(v && v.last));
      el.textContent = v ? v.text : '';
    });
  };
  const one = async ([s, i]) => {
    const q = new URLSearchParams({ route: s.bus_route_id });
    if (s.ars_id) q.set('ars_id', s.ars_id);
    if (s.station_id) q.set('station_id', s.station_id);
    const name = String(s.line || (s.lines || [])[0] || '').replace(/번$/, '');
    if (name) q.set('name', name.slice(0, 16));
    try {
      const d = await fetcher(`/api/bus/arrival?${q}`);
      const text = busArrivalText(d);
      if (text) got.set(i, { text, last: !!(d.arrivals[0] && d.arrivals[0].is_last) });
      else got.delete(i);
    } catch (_) { got.delete(i); }
  };
  const tick = async () => {
    clearTimeout(timer);
    if (dead) return;
    if (document.visibilityState !== 'hidden') {
      await Promise.all(legs.map(one));
      if (dead) return;
      apply();
    }
    timer = setTimeout(tick, BUS_POLL_MS);
  };
  const onVis = () => { if (!dead && document.visibilityState === 'visible') tick(); };
  if (legs.length) {
    tick();
    document.addEventListener('visibilitychange', onVis);
  }
  return { apply, dispose() { dead = true; clearTimeout(timer); document.removeEventListener('visibilitychange', onVis); } };
}

/** 선(점 목록)에서 지금 화면 안쪽(가장자리 여백 제외)에 있는 마지막 지점. 화면 밖으로 나가는 선의 "방향" 글을 둔다. */
function lastInside(map, line, padPx = 48) {
  const size = map.getSize();
  const inside = (p) => { const q = map.latLngToContainerPoint(p); return q.x > padPx && q.y > padPx && q.x < size.x - padPx && q.y < size.y - padPx; };
  let best = null;
  for (let i = 0; i < line.length; i += 1) {
    const z = line[i];
    if (inside(z)) { best = z; continue; }
    const a = line[i - 1];
    if (!a || !inside(a)) continue;
    let lo = 0;
    let hi = 1;
    for (let k = 0; k < 24; k += 1) { // 화면 밖으로 나가는 지점을 반으로 나눠 찾는다
      const t = (lo + hi) / 2;
      if (inside([a[0] + (z[0] - a[0]) * t, a[1] + (z[1] - a[1]) * t])) lo = t; else hi = t;
    }
    best = [a[0] + (z[0] - a[0]) * lo, a[1] + (z[1] - a[1]) * lo];
  }
  return best;
}

/** 지도에 그린다. 반환: { pts: 화면 틀에 넣을 점(마지막 가게 → 타는 역), place(): 틀이 정해진 뒤 방향 글을 놓는다 }. */
// 버스 노선 좌표를 도로 모양으로(12-19): 카카오 버스 path 는 20km 노선도 점 7~8개라 점 사이가 직선이었다.
// 점 사이가 ROAD_GAP_KM 보다 먼 곳만 자동차 도로 경로(POST /api/route mode car, 서버 24시간 캐시)로 메운다. 크게 돌아가면 그 조각은 그대로.
const ROAD_GAP_KM = 0.3;
const gapKm = (p, q) => Math.hypot(p[0] - q[0], (p[1] - q[1]) * Math.cos((p[0] * Math.PI) / 180)) * 111.2;
const pathKm = (line) => line.reduce((s, p, i) => (i ? s + gapKm(line[i - 1], p) : 0), 0);
export async function roadifyBus(path, area = 'mapo') {
  if (!Array.isArray(path) || path.length < 2) return null;
  const pieces = await Promise.all(path.slice(1).map(async (q, i) => {
    const p = path[i];
    const d = gapKm(p, q);
    if (d < ROAD_GAP_KM) return null;
    const r = await api.route(area, { lat: p[0], lng: p[1] }, { lat: q[0], lng: q[1] }, 'car').catch(() => null);
    return goodRoute(r) && pathKm(r.line) <= d * 1.6 + 0.3 ? r.line.slice(1, -1) : null;
  }));
  if (!pieces.some(Boolean)) return null;
  const out = [path[0]];
  path.slice(1).forEach((q, i) => { if (pieces[i]) out.push(...pieces[i]); out.push(q); });
  return out;
}

export function drawHome(L, layer, hr, map, { home = true, avoid = [], labels = true } = {}) {
  const none = { pts: [], place() {} };
  if (!L || !layer || !hr || !hr.from) return none;
  const add = (x) => { layer.addLayer(x); return x; };
  const pane = { interactive: false, bubblingMouseEvents: false };
  const label = (p, text, color, cls = '') => !labels ? null : add(L.marker(p, { ...pane, keyboard: false, zIndexOffset: 300, icon: L.divIcon({ className: 'tr-lab-wrap', html: `<span class="tr-lab${cls}">${color ? `<i style="background:${color}"></i>` : ''}${esc(text)}</span>`, iconSize: [0, 0], iconAnchor: [-24, 14] }) }));
  const edge = [];
  const place = () => {
    edge.splice(0).forEach((x) => x && layer.removeLayer(x));
    if (!map) return;
    const side = (p) => (map.latLngToContainerPoint(p).x > map.getSize().x * 0.6 ? ' flip' : ''); // 오른쪽 끝이면 글을 점 왼쪽에
    if (!hr.real) {
      const line = [hr.from, hr.to];
      const p = lastInside(map, line) || hr.to;
      edge.push(label(p, tt(`${hr.name || '집'} 방향`, `Toward ${hr.name || 'home'}`), GRAY, side(p)));
      edge.push(label([(hr.from[0] + p[0]) / 2, (hr.from[1] + p[1]) / 2], tt('대략 계산', 'Estimate'), null, ' quiet'));
      return;
    }
    const lastRide = [...hr.sections].reverse().find((s) => s.mode !== 'walk' && s.mode !== 'taxi' && s.path && s.path.length > 1);
    if (!lastRide) return;
    const z = lastRide.path[lastRide.path.length - 1];
    const p = lastInside(map, lastRide.path);
    const shown = map.getBounds().contains(z);
    const at = shown || !p ? z : p;
    edge.push(label(at, shown ? (lastRide.mode === 'subway' ? stn(lastRide.end) : lastRide.end || '') : tt(`${lastRide.end} 방향`, `Toward ${lastRide.end}`), lineColor(lastRide), side(at)));
  };
  if (!hr.real) {
    if (!hr.to) return none;
    add(L.polyline([hr.from, hr.to], { ...pane, color: GRAY, weight: 3, opacity: 0.55, lineCap: 'round' }));
    // 직선이 화면에서 보이도록 출발에서 약 900m 앞 지점까지 틀에 담는다.
    const km = Math.hypot((hr.to[0] - hr.from[0]) * 111, (hr.to[1] - hr.from[1]) * 88);
    const k = km > 0 ? Math.min(1, 0.9 / km) : 0;
    return { pts: [hr.from, [hr.from[0] + (hr.to[0] - hr.from[0]) * k, hr.from[1] + (hr.to[1] - hr.from[1]) * k]], place };
  }
  const secs = hr.sections;
  // 도보 구간은 좌표가 없어 앞뒤 구간 끝점을 잇는다. 먼저 직선으로 그려 두고, 서버 길찾기(/api/route)로 길 따라 받으면 같은 모양(점선)을 그 길 위로 옮긴다(#404).
  const ends = secs.map((s) => (s.mode === 'walk' ? null : [s.path[0], s.path[s.path.length - 1]]));
  const rides = [];
  const follow = (polys, a, z, mode) => { // 걷는 길·택시 도로를 받으면 선들(둘레·본선)을 그 선으로 바꾼다. 못 받으면 직선 그대로(4·12·30초 뒤 다시 시도)
    const m = Math.hypot(a[0] - z[0], (a[1] - z[1]) * 0.8) * 111000;
    if (!polys.length || m < 60 || (mode === 'walk' && m > 5500)) return; // 60m 안(역 안 환승)은 따라갈 길이 없고, 5.5km 넘는 도보는 서버가 길을 찾지 않는다
    const apply = (r) => { if (goodRoute(r) && layer.hasLayer(polys[0])) polys.forEach((p) => p.setLatLngs(r.line)); };
    const ar = { lat: a[0], lng: a[1] };
    const zr = { lat: z[0], lng: z[1] };
    api.route('auto', ar, zr, mode).then((r) => {
      if (goodRoute(r)) { apply(r); return; }
      api.routeRetry('auto', ar, zr, mode, { alive: () => layer.hasLayer(polys[0]) }).then(apply);
    });
  };
  // 선 규칙(확인 23 A): 걷기 = 파랑 실선(5px, 흰 둘레 9px), 지하철·버스 = 노선 색 6.5px 실선 + 흰 테두리, 택시 = #111827 6px 실선 + 흰 테두리
  const solid = (path, color, weight, extra = {}) => {
    const cas = add(L.polyline(path, { ...pane, color: '#fff', weight: weight + 4, opacity: 1, lineCap: 'round', lineJoin: 'round' }));
    const ln = add(L.polyline(path, { ...pane, color, weight, opacity: 1, lineCap: 'round', lineJoin: 'round', ...extra }));
    return [cas, ln];
  };
  secs.forEach((s, i) => {
    if (s.mode === 'walk') {
      const a = i === 0 ? hr.from : (ends[i - 1] || [])[1];
      const z = i === secs.length - 1 ? hr.to : (ends[i + 1] || [])[0];
      if (a && z) {
        const solidWalk = { ...pane, opacity: 1, lineCap: 'round', lineJoin: 'round' };
        // 도보 = 파란 점선, 환승(탈것 사이 걷기) = 회색 점선(12-19 사장님)
        const xfer = i > 0 && i < secs.length - 1;
        const dash = xfer ? null : '1 10';   // 환승 = 회색 실선
        const cas = add(L.polyline([a, z], { ...solidWalk, color: '#fff', weight: xfer ? 9 : 8, opacity: 0.9, dashArray: dash }));
        const ln = add(L.polyline([a, z], { ...solidWalk, color: xfer ? GRAY : WALK_BLUE, weight: 5, opacity: 1, dashArray: dash }));
        follow([cas, ln], a, z, 'walk');
      }
      return;
    }
    if (s.path.length < 2) return;
    if (s.mode === 'taxi') {
      follow(solid(s.path, INK, 6.5), s.path[0], s.path[s.path.length - 1], 'car');
      return;
    }
    rides.push(s);
  });
  const rideW = (s) => (s.mode === 'bus' ? 8 : 6.5);   // 버스는 더 굵게(12-19)
  const cases = rides.map((s) => add(L.polyline(s.path, { ...pane, color: '#fff', weight: rideW(s) + 4.5, opacity: 1, lineCap: 'round', lineJoin: 'round' })));
  rides.forEach((s, i) => {
    const ln = add(L.polyline(s.path, { ...pane, color: lineColor(s), weight: rideW(s), opacity: 1, lineCap: 'round', lineJoin: 'round' }));
    if (s.mode === 'bus') roadifyBus(s.path, hr.area || 'mapo').then((p) => { if (p && ln._map) { ln.setLatLngs(p); cases[i].setLatLngs(p); } });
  });
  // 타는 곳 · 환승 · 내리는 곳: 내리는 곳은 흰 원 + 노선색 테두리, 타는 곳은 아래 이동수단 표지가 덮는다. 역 이름 15px
  rides.forEach((s, k) => {
    const c = lineColor(s);
    const a = s.path[0];
    const z = s.path[s.path.length - 1];
    add(L.circleMarker(z, { ...pane, radius: 5.5, color: c, weight: 3, fillColor: '#fff', fillOpacity: 1 }));
    if (k === 0) label(a, s.mode === 'subway' ? `${stn(s.start)} ${lineText(s)}`.trim() : s.start || '', null);
    else label(a, tt(`${s.start} 환승`, `Change at ${s.start}`), null);
  });
  // 이동수단 표지: 탈것이 바뀌는 자리마다(택시·지하철 타는 곳은 줌이 낮아도 남는다). 이름표는 위 역 이름 글이 대신해 표지 쪽에서는 뺀다.
  const marks = sectionMarks(secs, { to: home ? hr.to : null }).map((m) => ({ ...m, cap: labels && m.kind !== 'taxi' && m.kind !== 'home' ? '' : m.cap }));
  addMarks(L, map, layer, marks, { avoid: [hr.from, ...avoid] });
  return { pts: rides.length ? [hr.from, rides[0].path[0]] : [hr.from], place };
}
