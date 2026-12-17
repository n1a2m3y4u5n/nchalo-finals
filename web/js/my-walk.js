// 내 예약 "이동 중" 화면 (Figma 93:799): 전체 높이 지도, 길 안내 띠, 하나로 합친 아래 시트, 오늘 밤 한 줄 막대.
// 걸음 분은 /api/route, 가게 도착·체류는 예약의 정거장 시각에서 온다. 알 수 없는 값은 지어내지 않고 그 칸을 뺀다.
// 예약에는 회전 안내(turn-by-turn)가 없어 띠에는 "<가게>까지 걷는 중"을 쓴다.
import { tt } from './i18n.js';
import { esc, hm } from './format.js';
import { ICON, toast } from './ui.js';
import { api } from './api.js';
import { stageMap, frame } from './stage.js';
import { homePlanOf, lastTrainAt, destOf } from './my-ticket.js';
import { drawPath, fadeIn, countUp, tickScan, reduced, dur } from './motion.js';

const MIN = 60000;
const ms = (iso) => (iso ? new Date(iso).getTime() : NaN);
const doneSet = (b) => new Set((b.checkins || []).map((c) => c.stop_index));

export function nextStop(b) {
  const done = doneSet(b);
  return (b.package.stops || []).find((s) => !done.has(s.index) && typeof s.lat === 'number' && typeof s.lng === 'number') || null;
}
/** 진행 중이거나, 확정이어도 출발 시각이 지났고 아직 체크인한 가게가 없으면 걷는 중이다. */
export function isWalking(b) {
  if ((b.status !== 'in_progress' && b.status !== 'confirmed') || !nextStop(b)) return false;
  return b.status === 'in_progress' || !!(b.departure && Date.now() >= ms(b.departure.depart_at));
}
function startPoint(b) {
  const stops = b.package.stops || [];
  const last = [...(b.checkins || [])].sort((x, y) => y.stop_index - x.stop_index)[0];
  const s = last && stops.find((x) => x.index === last.stop_index);
  if (s && typeof s.lat === 'number') return { lat: s.lat, lng: s.lng };
  const o = b.package.origin;
  return o && typeof o.lat === 'number' ? { lat: o.lat, lng: o.lng } : null;
}

const g = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">${d}</svg>`;
const GLYPH = {
  fork: g('<path d="M7 3v7a2 2 0 0 0 4 0V3M9 3v18M16 21V3c-2.2 1.5-3 4-3 7 0 2 1 3 3 3"/>'),
  cup: g('<path d="M5 9h11v5a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4zM16 10h1.5a2 2 0 0 1 0 4H16M8 4v2M12 4v2"/>'),
  beer: g('<path d="M6 7h9v11a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1zM15 9h2.5a1.5 1.5 0 0 1 1.5 1.5v3a1.5 1.5 0 0 1-1.5 1.5H15M6 7c0-2 2-3 4.5-3S15 5 15 7"/>'),
  note: g('<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>'),
  pin: g('<path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>'),
  train: g('<rect x="6" y="3.5" width="12" height="13" rx="3"/><path d="M6 10h12M9 20l1.5-3.5M15 20l-1.5-3.5"/>'),
  car: g('<path d="M5 16v-4.5L7 7h10l2 4.5V16M3.5 16h17v2.5h-17zM5.5 11.5h13"/>'),
};
/** 정거장 업종(poi_kind, 없으면 이름)으로 핀 모양을 고른다. 읽을 수 없으면 일반 핀. */
const KIND_GLYPH = { restaurant: 'fork', bar: 'beer', pub: 'beer', cafe: 'cup', dessert: 'cup', bakery: 'cup' };
const glyphOf = (s) => (KIND_GLYPH[s.poi_kind] ? GLYPH[KIND_GLYPH[s.poi_kind]] : /식당|고깃집|밥/.test(s.name) ? GLYPH.fork : /주점|술|포차/.test(s.name) ? GLYPH.beer : /카페|디저트|빵집|커피/.test(s.name) ? GLYPH.cup : GLYPH.pin);

/** 남은 일정을 시간 순 구간으로. walkCur: 지금 걷는 구간(분), legs: 정거장 index -> 다음 정거장까지 걸음(분). */
function model(b, next, walkCur, legs, now) {
  const done = doneSet(b);
  const rem = (b.package.stops || []).filter((s) => !done.has(s.index) && s.index >= next.index);
  const hp = homePlanOf(b);
  const dest = destOf(b);
  const segs = [];
  let arrive = ms(next.eta);
  if (walkCur != null) arrive = Math.max(Number.isFinite(arrive) ? arrive : 0, now + walkCur * MIN);
  if (!Number.isFinite(arrive) || arrive < now) arrive = now + (walkCur || 0) * MIN;
  segs.push({ a: now, b: arrive, kind: 'walk', cur: true });
  let start = arrive;
  for (let k = 0; k < rem.length; k += 1) {
    const s = rem[k];
    const nx = rem[k + 1];
    const w = legs.get(s.index);
    const eta = nx ? ms(nx.eta) : NaN;
    if (nx && Number.isFinite(eta)) {
      const leave = Math.max(start, eta - (w || 0) * MIN);
      segs.push({ a: start, b: leave, kind: 'stay', s });
      if (w) segs.push({ a: leave, b: leave + w * MIN, kind: 'walk' });
      start = Math.max(eta, leave + (w || 0) * MIN);
    } else if (nx) { segs.push({ a: start, b: start, kind: 'stay', s }); break; } else {
      let leave = null;
      if (hp && hp.mode === 'subway' && hp.leave_by) leave = ms(hp.leave_by) - (hp.walk_min || 0) * MIN;
      else if (hp && hp.mode === 'taxi_share' && b.package.ride_home && b.package.ride_home.depart) leave = ms(b.package.ride_home.depart);
      leave = Number.isFinite(leave) ? Math.max(start, leave) : start;
      segs.push({ a: start, b: leave, kind: 'stay', s });
      start = leave;
    }
  }
  let train = null;
  if (hp && hp.mode === 'subway' && hp.station) {
    const lb = ms(hp.leave_by);
    if (Number.isFinite(lb) && lb > start && hp.walk_min) segs.push({ a: start, b: lb, kind: 'walk' });
    const lt = ms(lastTrainAt(hp));
    if (Number.isFinite(lt)) {
      train = { at: Math.max(lt, start), station: hp.station };
      const arr = dest && dest.kind === 'home' ? ms(dest.at) : NaN;
      segs.push({ a: train.at, b: Number.isFinite(arr) && arr > train.at ? arr : train.at, kind: 'ride', icon: GLYPH.train });
    }
  } else if (hp && hp.mode === 'taxi_share' && b.package.ride_home && b.package.ride_home.depart) {
    const d0 = Math.max(ms(b.package.ride_home.depart), start);
    segs.push({ a: d0, b: d0 + (b.package.ride_home.minutes || 0) * MIN, kind: 'ride', icon: GLYPH.car });
    train = { at: d0, taxi: true };
  }
  const end = Math.max(...segs.map((x) => x.b));
  return { segs, end, arrive, train, dest, now };
}

function barHTML(m, W) {
  const span = Math.max(m.end - m.now, MIN);
  const x = (t) => ((t - m.now) / span) * W;
  const items = [];
  const icons = [];
  m.segs.forEach((s) => {
    const x0 = x(s.a);
    const w = Math.max(x(s.b) - x0, s.cur ? 22 : s.kind === 'walk' ? 8 : 10);
    const cls = s.cur ? 'cur' : s.kind === 'walk' ? 'walk' : 'thick';
    items.push(`<i class="wk-seg ${cls}" style="left:${x0.toFixed(1)}px;width:${w.toFixed(1)}px"></i>`);
    if (s.kind === 'stay') { icons.push({ x: x0 + w / 2, html: glyphOf(s.s) }); }
    if (s.kind === 'ride') icons.push({ x: x0 + w / 2, html: s.icon });
  });
  if (m.train && !m.segs.some((s) => s.kind === 'ride')) icons.push({ x: x(m.train.at), html: GLYPH.train });
  let lastX = -99;
  const pins = icons.sort((a, c) => a.x - c.x).filter((p) => { if (p.x - lastX < 30) return false; lastX = p.x; return true; })
    .map((p) => `<span class="wk-pin" style="left:${Math.min(Math.max(p.x, 14), W - 14).toFixed(1)}px">${p.html}</span>`);
  const labels = [];
  m.segs.filter((s) => s.kind === 'stay' && (s.s.eta || s.a)).forEach((s) => labels.push({ x: x(s.a), t: hm(new Date(s.a).toISOString()) }));
  const endAt = new Date(m.end).toISOString();
  const trainIsEnd = m.train && !m.train.taxi && Math.abs(m.train.at - m.end) < MIN;
  if (m.train && !trainIsEnd) labels.push({ x: x(m.train.at), t: hm(new Date(m.train.at).toISOString()), acc: !m.train.taxi });
  labels.push({ x: W, t: hm(endAt), end: true, acc: trainIsEnd });
  const LW = 44;
  const out = [];
  let right = -99;
  const endLeft = W - LW;
  labels.sort((a, c) => a.x - c.x).forEach((l) => {
    if (l.end) { out.push(`<b class="wk-t end${l.acc ? ' acc' : ''}">${esc(l.t)}</b>`); return; }
    const left = Math.max(l.x, right + 6);
    if (left + LW > endLeft - 4) return;
    right = left + LW;
    out.push(`<b class="wk-t${l.acc ? ' acc' : ''}" style="left:${left.toFixed(1)}px">${esc(l.t)}</b>`);
  });
  return `${pins.join('')}${items.join('')}<span class="wk-now" aria-hidden="true"></span>${out.join('')}`;
}

function untilText(ms0) {
  const m = Math.floor(ms0 / MIN);
  if (m < 0) return '';
  return m >= 60 ? tt(`${Math.floor(m / 60)}시간 ${m % 60}분`, `${Math.floor(m / 60)} h ${m % 60} min`) : tt(`${m}분`, `${m} min`);
}

/** /api/route 의 선택 필드 transit(걸어서 30분 초과 구간): 분이 있을 때만 쓴다. 없으면 기존 걷기 화면 그대로. */
export const transitOf = (r) => (r && r.transit && r.transit.recommended && Number.isFinite(r.transit.minutes) ? r.transit : null);
const stnName = (s) => (/역$/.test(s.name) ? s.name : tt(`${s.name}역`, `${s.name} Stn`));

export function walkHTML(b, extra = '') {
  const next = nextStop(b);
  return `<section class="wk" aria-label="${esc(tt('이동 중', 'On the way'))}">
    <div class="wk-map" data-role="wk-map" aria-label="${esc(tt('오늘 동선 지도', 'Map of tonight'))}"></div>
    <div class="wk-banner" role="status"><span class="wk-go">${ICON.walk}</span><p data-role="wk-banner-text">${esc(tt(`${next.name}까지 걷는 중`, `Walking to ${next.name}`))}</p></div>
    <div class="wk-sheet">
      <button type="button" class="wk-fab wk-close" data-walk-close aria-label="${esc(tt('닫고 티켓 보기', 'Close and show the ticket'))}">${ICON.close}</button>
      <button type="button" class="wk-fab wk-loc" data-walk-loc aria-label="${esc(tt('내 위치', 'My location'))}"><svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="6.5"/><circle cx="12" cy="12" r="2"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3"/></svg></button>
      <span class="wk-grab" aria-hidden="true"></span>
      <div data-role="wk-body"></div>
      ${extra}
    </div>
  </section>`;
}

/** 지도·시트를 붙인다. 반환: 정리 함수와 시간이 흐를 때 부르는 refresh. */
export function mountWalk(el, b) {
  const next = nextStop(b);
  const start = startPoint(b);
  const area = b.package.area || 'jamsil';
  const body = el.querySelector('[data-role="wk-body"]');
  const bar = { W: 342 };
  let walkCur = null;
  let transit = null; // 걸어서 30분을 넘으면 서버가 주는 대중교통 제안(추정). 있으면 걷는 분 대신 이것을 보인다.
  const legs = new Map();
  let alive = true;
  const seen = new Map(); // 15초·20초 갱신에서 바뀐 값만 슬라이드하려고 지난 글자를 기억한다
  let cu = null; // 첫 분 표시의 count-up: 계획한 걸음(분)에서 남은 분으로
  let lineN = 0;
  const anims = [];

  const map = stageMap(el.querySelector('[data-role="wk-map"]'), { zoom: 16 });
  const L = window.L;
  const layer = map ? L.layerGroup().addTo(map) : null;
  const pad = () => {
    const ban = el.querySelector('.wk-banner');
    const sh = el.querySelector('.wk-sheet');
    return { top: (ban ? ban.getBoundingClientRect().bottom - el.getBoundingClientRect().top : 120) + 24, under: (sh ? sh.offsetHeight : 320) + 40 };
  };
  const pinIcon = (cls, html) => L.divIcon({ className: 'wk-mk', html: `<span class="${cls}">${html}</span>`, iconSize: [36, 36], iconAnchor: [18, 18] });
  const pts = [];
  if (map) {
    const done = doneSet(b);
    if (b.package.origin && typeof b.package.origin.lat === 'number') L.marker([b.package.origin.lat, b.package.origin.lng], { icon: pinIcon('night', GLYPH.note), interactive: false, keyboard: false }).addTo(layer);
    (b.package.stops || []).filter((s) => typeof s.lat === 'number').forEach((s) => {
      L.marker([s.lat, s.lng], { icon: pinIcon(done.has(s.index) ? 'night' : 'blue', glyphOf(s)), interactive: false, keyboard: false, zIndexOffset: 200 }).addTo(layer);
      pts.push([s.lat, s.lng]);
    });
    if (start) {
      pts.push([start.lat, start.lng]);
      L.marker([start.lat, start.lng], { icon: L.divIcon({ className: 'wk-me', html: '<span></span><i></i>', iconSize: [44, 44], iconAnchor: [22, 22] }), interactive: false, keyboard: false, zIndexOffset: 1000 }).addTo(layer);
    }
  }
  const fit = () => { if (map && pts.length) { const p = pad(); frame(map, pts, { top: p.top, under: p.under, side: 48, maxZoom: 17 }); } };
  if (map) map.on('zoomstart', () => anims.splice(0).forEach((a) => a.skip())); // 확대가 시작되면 바로 끝 모습
  const draw = (line, cls, weight) => {
    if (!map || !line) return;
    const halo = L.polyline(line, { className: 'rt-halo', weight: weight + 5, interactive: false });
    const ln = L.polyline(line, { className: cls, weight, interactive: false });
    layer.addLayer(halo);
    layer.addLayer(ln);
    if (/rest|approx/.test(cls)) { fadeIn(halo._path); fadeIn(ln._path); return; } // 점선은 길이로 그을 수 없어 옅게 나타낸다
    const delay = lineN * 120;
    lineN += 1;
    anims.push(drawPath(halo, { delay }), drawPath(ln, { delay }));
  };
  const minHTML = (n) => `${Math.max(1, n)}<span>${esc(tt('분', ' min'))}</span>`;
  /** 처음 남은 분이 나올 때만, 계획한 걸음에서 남은 분까지 센다. 다시 그려도 센 자리에서 이어 간다. */
  function countMin(el) {
    if (!el || walkCur == null) return;
    const to = Math.max(1, Math.round(walkCur));
    if (!cu && !reduced() && !transit) {
      const dep = b.departure ? ms(b.departure.depart_at) : NaN;
      const plan = Math.round((ms(next.eta) - dep) / MIN);
      cu = Number.isFinite(plan) && plan > to && plan <= 90 ? { from: plan, to, t0: performance.now() } : { done: true };
    }
    if (!cu || cu.done) return;
    const total = dur('--nc-dur-4', 640);
    const k = (performance.now() - cu.t0) / total;
    if (k >= 1) return;
    const now = Math.round(cu.from + (cu.to - cu.from) * (1 - (1 - k) ** 3));
    countUp(el, now, cu.to, minHTML, { ms: total * (1 - k) });
  }
  const paint = () => {
    if (!alive) return;
    const now = Date.now();
    const m = model(b, next, walkCur, legs, now);
    const arr = new Date(m.arrive).toISOString();
    const hp = homePlanOf(b);
    const dest = destOf(b);
    let line1 = '';
    let line2 = '';
    if (hp && hp.mode === 'subway' && m.train) {
      const stn = /역$/.test(hp.station) ? hp.station : tt(`${hp.station}역`, `${hp.station} Stn`);
      // 공연 날이 오늘이 아니면(시연·미리 보기) 남은 시간 대신 막차 시각만 보인다 — "막차까지 61시간" 방지
      const left = m.train.at - now <= 12 * 60 * MIN ? untilText(m.train.at - now) : '';
      if (left) line1 = tt(`${stn} 막차까지 ${left}`, `${left} to the last train at ${stn}`);
      else if (m.train.at > now) line1 = tt(`${stn} 막차 ${hm(new Date(m.train.at).toISOString())}`, `Last train at ${stn} ${hm(new Date(m.train.at).toISOString())}`);
    } else if (m.train && m.train.taxi) line1 = tt(`동승 택시 ${hm(new Date(m.train.at).toISOString())} 출발`, `Shared taxi leaves ${hm(new Date(m.train.at).toISOString())}`);
    let trHTML = '';
    if (transit) {
      const stn = transit.from_station && transit.to_station ? `${stnName(transit.from_station)} → ${stnName(transit.to_station)}` : '';
      const wm = Math.round(transit.walk_min);
      trHTML = `<div class="wk-line wk-tr"><p data-tick="tr1"><b>${esc(tt(`대중교통 약 ${Math.round(transit.minutes)}분 (추정)`, `Transit ~${Math.round(transit.minutes)} min (est.)`))}</b></p>`
        + `<p data-tick="tr2">${esc(stn ? tt(`도보 ${wm}분은 멀어요 · ${stn}`, `${wm} min on foot is far · ${stn}`) : tt(`도보 ${wm}분은 멀어요`, `${wm} min on foot is far`))}</p></div>`;
    }
    if (dest && dest.kind === 'home' && dest.at) line2 = tt(`${dest.full} ${hm(dest.at)} 도착`, `Arrive ${dest.full} ${hm(dest.at)}`);
    body.innerHTML = `<div class="wk-hero">
        ${walkCur != null ? `<p class="wk-min num" data-tick="min">${minHTML(Math.round(walkCur))}</p>` : ''}
        <div class="wk-where"><p>${esc(tt(`${next.name}까지`, `To ${next.name}`))}</p><p class="num" data-tick="arr">${esc(tt(`${hm(arr)} 도착 예정${transit ? ' (추정)' : ''}`, `Arrive ${hm(arr)}${transit ? ' (est.)' : ''}`))}</p></div>
      </div>
      ${trHTML}
      <hr class="wk-hr">
      <div class="wk-bar" data-role="wk-bar" aria-hidden="true">${barHTML(m, bar.W)}</div>
      <ol class="sr-only">${m.segs.filter((s) => s.kind === 'stay').map((s) => `<li>${esc(hm(new Date(s.a).toISOString()))} ${esc(s.s.name)}</li>`).join('')}</ol>
      ${line1 || line2 ? `<div class="wk-line">${line1 ? `<p data-tick="l1"><b>${esc(line1)}</b></p>` : ''}${line2 ? `<p data-tick="l2">${esc(line2)}</p>` : ''}</div>` : ''}`;
    tickScan(body, seen);
    countMin(body.querySelector('.wk-min'));
    const barEl = body.querySelector('[data-role="wk-bar"]');
    if (barEl && barEl.clientWidth && Math.abs(barEl.clientWidth - bar.W) > 2) { bar.W = barEl.clientWidth; barEl.innerHTML = barHTML(m, bar.W); }
  };
  paint();
  fit();

  const from = start || null;
  if (from) {
    api.route(area, from, next, 'walk').then((r) => {
      if (!alive) return;
      transit = transitOf(r);
      if (transit) {
        walkCur = transit.minutes;
        const bt = el.querySelector('[data-role="wk-banner-text"]');
        if (bt) bt.textContent = tt(`${next.name}까지 대중교통 추천`, `Take transit to ${next.name}`);
        const go = el.querySelector('.wk-go');
        if (go) go.innerHTML = ICON.train;
      } else if (r && Number.isFinite(r.minutes)) walkCur = r.minutes;
      (r ? r.line : []).forEach((p) => pts.push(p));
      paint(); fit();
      // 틀을 맞춘 뒤에 그어야 그리는 중 확대가 없다
      if (r) draw(r.line, 'rt', 5);
      else if (map) draw([[from.lat, from.lng], [next.lat, next.lng]], 'rt rt-approx', 4);
    }).catch(() => {});
  }
  const rem = (b.package.stops || []).filter((s) => !doneSet(b).has(s.index) && s.index >= next.index && typeof s.lat === 'number');
  rem.slice(0, -1).forEach((s, k) => {
    api.route(area, s, rem[k + 1], 'walk').then((r) => {
      if (!alive || !r) return;
      if (Number.isFinite(r.minutes)) legs.set(s.index, r.minutes);
      draw(r.line, 'rt rt-rest', 4);
      paint();
    }).catch(() => {});
  });

  const ro = 'ResizeObserver' in window ? new ResizeObserver(() => { const be = body.querySelector('[data-role="wk-bar"]'); if (be && be.clientWidth && Math.abs(be.clientWidth - bar.W) > 2) paint(); }) : null;
  if (ro) ro.observe(body);
  el.querySelector('[data-walk-loc]').addEventListener('click', () => {
    if (!navigator.geolocation) { toast(tt('이 기기에서는 위치를 쓸 수 없어요.', 'Location is not available on this device.')); return; }
    navigator.geolocation.getCurrentPosition((p) => { if (map) map.panTo([p.coords.latitude, p.coords.longitude]); },
      () => toast(tt('위치를 가져오지 못했어요. 위치 권한을 확인해 주세요.', 'Could not get your location. Check the location permission.')), { timeout: 8000, maximumAge: 30000 });
  });
  return { refresh: paint, dispose: () => { alive = false; if (ro) ro.disconnect(); if (map) map.remove(); } };
}
