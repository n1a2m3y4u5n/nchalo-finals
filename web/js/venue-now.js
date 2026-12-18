// 공연장 오늘 밤 카드 (#374): 예측(2025 역 21~23시 승차 패턴, ml/venue_any)과 실측(서울시 실시간 도시데이터 지하철 승차,
// 평소 같은 칸 대비)을 나란히. 표는 web/data/*.json (python -m ml.export_web, python -m ml.train_realtime_usual 이 만든다).
// 서버 변경 없음: 실측은 /api/realtime/{code} 의 transit.subway["30min"].board 를 쓴다.
import { tt } from './i18n.js';
import { api } from './api.js';
import { esc } from './format.js';

const NEAR_M = 800;      // ml/venue_any.py RADIUS_M
const FALLBACK_M = 1500; // 이 안에 역이 없으면 예측을 보이지 않는다
const PLACE_M = 1500;
const NEARBY_M = 3000;   // 가장 가까운 역에 월간 자료가 없을 때(신분당 등) 참고할 역을 찾는 거리    // 실시간 장소(121곳) 찾는 거리
const tables = {};

function load(name, path = `/data/${name}.json`) {
  if (!tables[name]) tables[name] = fetch(path).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  return tables[name];
}

export function distM(a, b) {
  const r = Math.PI / 180;
  const h = Math.sin(((b.lat - a.lat) * r) / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(((b.lng - a.lng) * r) / 2) ** 2;
  return 2 * 6371000 * Math.asin(Math.sqrt(h));
}

/** ml/venue_any.py venue_profile 과 같은 계산(가까운 역들, p_event 최댓값, 초과 승차 합 → 평소 대비 배수). */
export function predict(model, at, day) {
  if (!model || !model.stations) return null;
  const rows = Object.entries(model.stations).map(([name, s]) => ({ name, s, d: distM(at, s) })).sort((a, b) => a.d - b.d);
  let near = rows.filter((x) => x.d <= NEAR_M);
  const fallback = !near.length;
  if (fallback) near = rows.slice(0, 2).filter((x) => x.d <= FALLBACK_M);
  if (!near.length) return null;
  const st = near.map(({ name, s, d }) => ({ name, lines: s.lines || [], distance_m: Math.round(d), recent: s.recent || null, p: s.p[(day.getDay() + 6) % 7][day.getMonth()], q: s.excess_q, base: s.base_median || 0 }));
  const withQ = st.filter((x) => x.q);
  const usual = withQ.reduce((a, x) => a + x.base, 0);
  const med = withQ.reduce((a, x) => a + x.q[0], 0);
  const p90 = withQ.reduce((a, x) => a + x.q[2], 0);
  return {
    p: Math.max(...st.map((x) => x.p)), stations: st, usual, fallback,
    vs_med: usual > 0 && withQ.length ? (usual + med) / usual : null,
    vs_p90: usual > 0 && withQ.length ? (usual + p90) / usual : null,
    period: model.period || ['2025-01-01', '2025-12-31'],
  };
}

/**
 * 월간 야간 승차(서울 열린데이터 OA-12252, web/data/night_monthly.json, #386): 가장 가까운 역(1.5km 안)의 21~23시 승차
 * 하루 평균과 전년 같은 달 대비. 그 역 자료가 없으면(신분당 등) 3km 안 자료 있는 가장 가까운 역을 '인근 역 참고'로.
 * 특정일 예측이 아니다. 역의 호선 줄들을 더한다(환승역은 원자료가 한 호선에 몰아 셀 수 있음).
 */
export function monthly(night, stations, at) {
  if (!night || !night.stations || !Array.isArray(stations)) return null;
  const rows = stations.map((s) => ({ ...s, d: distM(at, s) })).filter((s) => s.d <= NEARBY_M).sort((a, b) => a.d - b.d);
  if (!rows.length || rows[0].d > FALLBACK_M) return null;
  const has = (s) => night.stations[s.name] && Object.keys(night.stations[s.name]).length;
  const own = rows[0];
  const use = has(own) ? own : rows.find(has);
  if (!use) return null;
  const xs = Object.values(night.stations[use.name]);
  const mean = xs.reduce((a, r) => a + (r.mean || 0), 0);
  const tot = xs.reduce((a, r) => a + (r.total || 0), 0);
  const prev = xs.every((r) => r.previous_total) ? xs.reduce((a, r) => a + r.previous_total, 0) : null;
  return { name: use.name, lines: use.lines || [], distance_m: Math.round(use.d), mean, yoy: prev ? (tot / prev - 1) * 100 : null,
    month: night.month, nearby: use !== own ? { name: own.name, lines: own.lines || [] } : null };
}

const lineName = (l) => (/^\d$/.test(l) ? `${l}호선` : l);
const monthKo = (m) => `${m.slice(0, 4)}년 ${Number(m.slice(5))}월`;
const pctTxt = (v) => (v == null ? '' : `${v > 0 ? '+' : ''}${v.toFixed(Math.abs(v) < 10 ? 1 : 0)}%`);

/** 지금 승차(최근 30분 범위의 가운데)와 같은 장소·평일/주말·시의 평소 값. */
export function compareLive(rt, usual) {
  const sub = rt && rt.transit && rt.transit.subway;
  const b = sub && sub['30min'] && sub['30min'].board;
  const time = rt && rt.congestion && rt.congestion.time;
  if (!b || b.min == null || b.max == null || !time || rt.simulated !== false) return null;
  const now = (b.min + b.max) / 2;
  // 서울 시각 그대로 읽는다(브라우저 시간대와 무관): "2026-12-19 21:30" 또는 "2026-12-19T21:30:00+09:00"
  const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(String(time));
  if (!m) return null;
  const wd = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).getUTCDay();
  const kind = wd === 0 || wd === 6 ? 'we' : 'wd';
  const cell = usual && usual[kind] && usual[kind][String(+m[4])];
  return { now, min: b.min, max: b.max, time: `${m[4]}:${m[5]}`, usual: cell ? cell.s30 : null, n: cell ? cell.n : 0, ratio: cell && cell.s30 > 0 ? now / cell.s30 : null };
}

const x = (v) => `${v >= 10 ? Math.round(v) : v.toFixed(1)}${tt('배', '×')}`;
const n0 = (v) => Math.round(v).toLocaleString('ko-KR');

/** 최신 이용 통계(2026, 역별 승하차): 그 역 평소 밤 승차와 전년 같은 달 대비. 예측 표(2025)와 따로 보인다. */
function recentHTML(s) {
  const r = s && s.recent;
  if (!r || r.vs_prev == null) return '';
  const pct = Math.round((r.vs_prev - 1) * 100);
  const m = (x) => Number(x.slice(5));
  const span = r.months[0] === r.months[1] ? `${r.months[0].slice(0, 4)}년 ${m(r.months[0])}월` : `${r.months[0].slice(0, 4)}년 ${m(r.months[0])}~${m(r.months[1])}월`;
  const spanEn = r.months[0] === r.months[1] ? r.months[0] : `${r.months[0]}–${r.months[1]}`;
  const sign = pct > 0 ? `+${pct}` : `${pct}`;
  return `<p class="vn-new"><span class="vn-badge">${esc(tt('최신', 'Latest'))}</span>${esc(tt(`${span} ${s.name} 평소 밤 ${n0(r.usual)}명 · 전년 같은 달 ${sign}%`, `${spanEn} ${s.name}: ${n0(r.usual)} on a usual night · ${sign}% y/y`))}</p>`;
}

function monthlyLine(mo) {
  if (!mo) return '';
  return `<p class="vn-new"><span class="vn-badge">${esc(tt('최신', 'Latest'))}</span>${esc(tt(
    `${monthKo(mo.month)} ${mo.name} 밤 하루 평균 ${n0(mo.mean)}명${mo.yoy != null ? ` · 전년 같은 달 ${pctTxt(mo.yoy)}(행사일 포함)` : ''}`,
    `${mo.month} ${mo.name}: ${n0(mo.mean)} a night${mo.yoy != null ? ` · ${pctTxt(mo.yoy)} y/y` : ''}`))}</p>`;
}

/** 2025 역 판정 표가 없는 곳(9호선 1단계·신분당·공항철도·코레일 등): 월간 통계 단계. */
function monthlyHTML(mo) {
  const near = mo.nearby
    ? tt(`${mo.nearby.name}(${mo.nearby.lines.map(lineName).join('·')})은 자료가 없어 인근 ${mo.name}역(${mo.distance_m}m) 참고`, `No data for ${mo.nearby.name}; nearby ${mo.name} (${mo.distance_m} m) shown`)
    : tt(`${mo.name}역(${mo.distance_m}m, ${mo.lines.map(lineName).join('·')}) 21~23시 승차`, `${mo.name} (${mo.distance_m} m), boardings 21–23h`);
  return `<p class="vn-v">${esc(tt(`하루 ${n0(mo.mean)}명`, `${n0(mo.mean)} a night`))}</p>
    <p class="vn-s">${esc(near)}${mo.yoy != null ? esc(tt(` · 전년 같은 달 ${pctTxt(mo.yoy)}`, ` · ${pctTxt(mo.yoy)} y/y`)) : ''}</p>
    <p class="vn-src">${esc(tt(`${monthKo(mo.month)} 월평균 · 서울 열린데이터 OA-12252 · 특정 날짜 예측 아님`, `${mo.month} monthly average · Seoul Open Data OA-12252 · not a forecast for a date`))}</p>`;
}

function predHTML(pr, mo) {
  if (!pr && mo) return monthlyHTML(mo);
  if (!pr) return `<p class="vn-v">—</p><p class="vn-s">${esc(tt('근처 1.5km 안에 승차 기록이 있는 역이 없어요 (9호선 1단계·신분당·공항철도 등은 자료 없음)', 'No station with ridership data within 1.5 km'))}</p>`;
  const names = pr.stations.map((s) => `${s.name}(${s.distance_m}m)`).join(' · ');
  return `<p class="vn-v">${pr.vs_med ? esc(tt(`평소의 ${x(pr.vs_med)}`, `${x(pr.vs_med)} usual`)) : `${Math.round(pr.p * 100)}%`}</p>
    <p class="vn-s">${esc(pr.vs_med
    ? tt(`행사가 있던 밤 21~23시 승차 (많을 땐 ${x(pr.vs_p90)}) · 같은 요일·달에 붐빈 밤 ${Math.round(pr.p * 100)}%`, `21–23h boardings on event nights (up to ${x(pr.vs_p90)}) · ${Math.round(pr.p * 100)}% of same weekday·month nights`)
    : tt(`같은 요일·달에 붐빈 밤 비율`, 'Share of busy nights, same weekday·month'))}</p>
    ${mo ? monthlyLine(mo) : recentHTML(pr.stations.find((s) => s.recent))}
    <p class="vn-src">${esc(names)} · ${esc(tt(`${pr.period[0].slice(0, 7)}~${pr.period[1].slice(0, 7)} 역별 승하차`, `station ridership ${pr.period[0].slice(0, 7)}–${pr.period[1].slice(0, 7)}`))}</p>`;
}

function liveHTML(lv, place) {
  if (!place) return `<p class="vn-v">—</p><p class="vn-s">${esc(tt('근처에 서울시 실시간 도시데이터 장소가 없어요', 'No live city-data place nearby'))}</p>`;
  if (!lv) return `<p class="vn-v">—</p><p class="vn-s">${esc(tt(`${place.name}: 지금 실시간 값을 받지 못했어요`, `${place.name}: no live value right now`))}</p>`;
  const hot = lv.ratio != null && lv.ratio >= 1.5;
  return `<p class="vn-v${hot ? ' is-hot' : ''}">${lv.ratio != null ? esc(tt(`평소의 ${x(lv.ratio)}`, `${x(lv.ratio)} usual`)) : `${n0(lv.now)}${esc(tt('명', ''))}`}</p>
    <p class="vn-s">${esc(tt(`최근 30분 지하철 승차 ${n0(lv.min)}~${n0(lv.max)}명`, `Subway boardings, last 30 min: ${n0(lv.min)}–${n0(lv.max)}`))}${lv.usual != null ? esc(tt(` · 평소 이 시간 ${n0(lv.usual)}명`, ` · usually ${n0(lv.usual)}`)) : ''}</p>
    <p class="vn-src">${esc(place.name)} · ${esc(tt(`${lv.time} 기준(약 30분 늦게 공개) · 서울시 실시간 도시데이터`, `as of ${lv.time} (published ~30 min late) · Seoul real-time city data`))}</p>`;
}

/** el 안에 카드를 그린다. at = {lat, lng, name?, code?}, day = Date. 둘 다 못 그리면 비워 둔다. */
export async function renderVenueNow(el, at, day = new Date()) {
  if (!el || !at || typeof at.lat !== 'number' || typeof at.lng !== 'number') return;
  const [model, usual, night, stations] = await Promise.all([load('venue_any'), load('realtime_usual'), load('night_monthly'),
    load('stations', '/assets/stations.json').then((d) => (d && Array.isArray(d.rows) ? d.rows.map(([name, lines, lat, lng]) => ({ name, lines, lat, lng })) : null))]);
  const mo = monthly(night, stations, at);
  let pr = predict(model, at, day);
  // 800m 안에 판정 표 역이 없어 먼 역으로 대신했는데, 가까운 역(표 없는 노선)의 월간 자료가 있으면 그쪽을 보인다.
  if (pr && pr.fallback && mo && !mo.nearby && mo.distance_m <= NEAR_M) pr = null;
  const places = usual && usual.places ? Object.entries(usual.places).map(([code, p]) => ({ code, ...p, d: distM(at, p) })) : [];
  const place = (at.code && places.find((p) => p.code === at.code)) || places.filter((p) => p.d <= PLACE_M).sort((a, b) => a.d - b.d)[0] || null;
  let lv = null;
  if (place) {
    try { lv = compareLive(await api.get(`/api/realtime/${encodeURIComponent(place.code)}`), place); } catch { lv = null; }
  }
  if (!pr && !mo && !place) return;
  el.innerHTML = `<section class="vn" aria-label="${esc(tt('공연장 주변 오늘 밤', 'Around the venue tonight'))}">
    <h2 class="vn-h">${esc(tt(`${at.name ? `${at.name} ` : ''}주변 지하철, 오늘 밤`, `Subway near ${at.name || 'the venue'} tonight`))}</h2>
    <div class="vn-grid">
      <div class="vn-c"><span class="vn-tag">${esc(pr || !mo ? tt('예측', 'Forecast') : tt('월간 통계', 'Monthly stats'))}</span>${predHTML(pr, mo)}</div>
      <div class="vn-c"><span class="vn-tag is-live">${esc(tt('실측', 'Live'))}</span>${liveHTML(lv, place)}</div>
    </div></section>`;
}

// ---- 화면 여러 곳에서 같은 카드(#403): 홈(고른 공연), AI 상담(추천 코스 위), 결과 화면.
const htmlCache = new Map();

/** 행사 → 카드 자리(좌표·이름·실시간 장소 코드)와 날짜. 좌표가 없으면 null. */
export function eventAt(ev) {
  if (!ev || typeof ev.lat !== 'number' || typeof ev.lng !== 'number') return null;
  const start = ev.start && !Number.isNaN(new Date(ev.start).getTime()) ? new Date(ev.start) : new Date();
  return { at: { lat: ev.lat, lng: ev.lng, name: ev.venue_name || ev.place || null, code: ev.venue_code || null }, day: start };
}

function htmlFor(key, make) {
  if (!htmlCache.has(key)) htmlCache.set(key, make().catch(() => ''));
  return htmlCache.get(key);
}

async function htmlAt(x) {
  if (!x) return '';
  const tmp = document.createElement('div');
  await renderVenueNow(tmp, x.at, x.day);
  return tmp.innerHTML;
}

/** 카드 HTML(없으면 ''). 행사 하나당 한 번만 계산한다. */
export const venueNowForEvent = (ev) => htmlFor(`ev:${ev && ev.id}`, () => htmlAt(eventAt(ev)));

/** 계획 요청(event_id 또는 center) → 카드 HTML. */
export function venueNowForRequest(req) {
  const r = req || {};
  return htmlFor(`rq:${JSON.stringify([r.event_id || null, r.center || null])}`, async () => {
    if (r.event_id) {
      const evs = await api.events();
      const ev = (evs || []).find((e) => e.id === r.event_id);
      if (ev) return htmlAt(eventAt(ev));
    }
    const c = r.center;
    return c && typeof c.lat === 'number' ? htmlAt({ at: { lat: c.lat, lng: c.lng, name: c.name || null }, day: new Date() }) : '';
  });
}

/** 계산이 끝난 뒤 그 순간 화면에 있는 자리(getEl)에 넣는다: 기다리는 동안 화면이 다시 그려져도 카드가 사라지지 않게. */
export async function fillWhenReady(getEl, htmlP) {
  const h = await htmlP;
  const el = getEl();
  if (el) el.innerHTML = h || '';
}
