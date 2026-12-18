// 공연장 오늘 밤 카드 (#374): 예측(2025 역 21~23시 승차 패턴, ml/venue_any)과 실측(서울시 실시간 도시데이터 지하철 승차,
// 평소 같은 칸 대비)을 나란히. 표는 web/data/*.json (python -m ml.export_web, python -m ml.train_realtime_usual 이 만든다).
// 서버 변경 없음: 실측은 /api/realtime/{code} 의 transit.subway["30min"].board 를 쓴다.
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
  const ts = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]) - 9 * 3600 * 1000;   // 서울(+09:00) 시각을 절대 시각으로
  return { now, min: b.min, max: b.max, ts, time: `${m[4]}:${m[5]}`, hour: +m[4], cells: usual && usual[kind] ? usual[kind] : null, usual: cell ? cell.s30 : null, n: cell ? cell.n : 0, ratio: cell && cell.s30 > 0 ? now / cell.s30 : null };
}

const x = (v) => `${v >= 10 ? Math.round(v) : v.toFixed(1)}배`;
const n0 = (v) => Math.round(v).toLocaleString('ko-KR');
const num = (s) => `<span class="vn-n">${esc(s)}</span>`;   // 숫자 한 덩어리는 줄바꿈하지 않는다
const STALE_MIN = 60;    // 이보다 오래된 실시간 값은 '지금'이라 부르지 않는다

/** 공연장 이름에서 층·호 같은 위치 꼬리를 뗀다("대학로스타릿홀 5층" → "대학로스타릿홀"). */
export function shortName(name) {
  return String(name || '').replace(/\s*(지하\s*)?B?\d+\s*(층|호).*$/i, '').replace(/\s*\(.*$/, '').trim();
}
const withYeok = (n) => (/(역|특구|궁|전|원|지)$/.test(n) ? n : `${n}역`);

/** 자료 시각(서울)이 지금보다 몇 분 전인지. 읽을 수 없으면 null. */
export function ageMin(lv, nowMs = Date.now()) {
  return lv && lv.ts != null ? Math.max(0, Math.round((nowMs - lv.ts) / 60000)) : null;
}

const HOT = 1.3;      // 이 배수부터 붉게
const CHART_H = 8;    // 막대 개수(시간)

/** 머리글 한 줄: 평소 대비. 오래된 값은 과거형으로. */
function liveHead(lv, stale) {
  const r = lv.ratio;
  let head;
  if (r == null) head = `승차 약 ${num(`${n0(lv.now)}명`)}`;
  else if (r >= 1.15) head = `평소보다 ${num(x(r))} ${stale ? '붐볐어요' : '붐벼요'}`;
  else if (r < 0.85) head = `평소보다 ${stale ? '한산했어요' : '한산해요'}`;
  else head = `평소와 ${stale ? '비슷했어요' : '비슷해요'}`;
  return `<p class="vn-v${r != null && r >= HOT ? ' is-hot' : ''}">${head}</p>`;
}

/** 평소 시간대 막대(회색) 위에 지금 값(파랑)을 겹쳐 그린다. 눈금은 세 곳만. 평소 표가 없으면 ''. */
function liveChart(lv, stale) {
  const cells = lv.cells;
  if (!cells) return '';
  const s0 = Math.min(24 - CHART_H, Math.max(0, 2 * Math.floor((lv.hour - 3) / 2)));
  const hrs = Array.from({ length: CHART_H }, (_, i) => s0 + i);
  const us = hrs.map((h) => (cells[String(h)] ? cells[String(h)].s30 : 0));
  const top = Math.max(1, ...us, lv.now);
  const cols = hrs.map((h, i) => {
    const on = h === lv.hour;
    const u = us[i];
    return `<span class="vn-c">${u ? `<i class="vn-u" style="height:${Math.max(3, (u / top) * 100)}%"></i>` : ''}${on ? `<i class="vn-l" style="height:${Math.max(3, (lv.now / top) * 100)}%"></i>` : ''}</span>`;
  }).join('');
  const lab = stale ? '그때' : '지금';
  const alt = `${lab} 최근 30분 승차 약 ${n0(lv.now)}명${lv.usual != null ? `, 평소 이 시간 ${n0(lv.usual)}명` : ''}. 막대는 평소 시간대별 승차`;
  return `<div class="vn-chart" role="img" aria-label="${esc(alt)}"><div class="vn-bars">${cols}</div>
    <div class="vn-ticks"><span>${s0}시</span><span>${s0 + CHART_H / 2}시</span><span>${s0 + CHART_H}시</span></div></div>`;
}

/** 제목 줄 오른쪽 범례: 파랑 = 지금, 회색 = 평소. */
const legend = (stale, hasUsual) => `<span class="vn-lg"><span class="vn-kl">${stale ? '그때' : '지금'}</span>${hasUsual ? ' <span class="vn-ku">평소</span>' : ''}</span>`;

/** 예측(2025 역 승하차 판정): 같은 요일·달 붐빈 밤 비율을 말로, 행사 밤 승차 배수. */
function predRows(pr) {
  const rows = [];
  const pct = Math.round(pr.p * 100);
  rows.push(pct === 0 ? '같은 요일·같은 달 밤에 붐빈 적이 거의 없어요' : `같은 요일·같은 달 밤 ${num(`${pct}%`)}가 붐볐어요`);
  if (pr.vs_med && pr.vs_med >= 1.05) rows.push(`행사가 있던 밤 21~23시엔 평소의 ${num(x(pr.vs_med))}${pr.vs_p90 && pr.vs_p90 > pr.vs_med ? `, 많을 땐 ${num(x(pr.vs_p90))}` : ''} 탔어요`);
  return rows;
}

/** 월간 통계 한 줄(월별 밤 승차 하루 평균, 전년 같은 달 대비). */
function monthRow(mo) {
  const m = `${Number(mo.month.slice(5))}월`;
  const yoy = mo.yoy == null ? '' : `, 1년 전보다 ${num(`${Math.abs(mo.yoy).toFixed(Math.abs(mo.yoy) < 10 ? 1 : 0)}%`)} ${mo.yoy < 0 ? '적어요' : '많아요'}(행사일 포함)`;
  const where = mo.nearby ? `인근 ${withYeok(mo.name)} ` : '';
  return `${where}${m} 밤 하루 평균 ${num(`${n0(mo.mean)}명`)}${yoy}`;
}

/** 최신 이용 통계(2026, 역별): 월간 자료가 없을 때만. */
function recentRow(s) {
  const r = s && s.recent;
  if (!r || r.vs_prev == null) return '';
  const pct = Math.abs(Math.round((r.vs_prev - 1) * 100));
  const m = (v) => Number(v.slice(5));
  const span = r.months[0] === r.months[1] ? `${m(r.months[0])}월` : `${m(r.months[0])}~${m(r.months[1])}월`;
  return `${span} 밤 평소 승차 ${num(`${n0(r.usual)}명`)}, 1년 전보다 ${num(`${pct}%`)} ${r.vs_prev < 1 ? '적어요' : '많아요'}`;
}

/** 조용한 출처. 실시간은 짧게, 예측·월간 자료의 출처는 '자세히' 안에서만. */
function sourceText(lv, stale, pr, mo, detail) {
  const s = [];
  if (lv && !detail) s.push(`서울시 실시간 ${num(lv.time)}${stale ? ' 자료' : ''}`);
  if (detail) {
    if (pr) {
      const a = pr.period[0].slice(0, 4);
      const b = pr.period[1].slice(0, 4);
      s.push(`역별 승하차 ${num(a === b ? a : `${a}~${b}`)}`);
    } else if (mo) s.push('서울 열린데이터 월별 승하차');
  }
  return s.join(' · ');
}

/** el 안에 카드를 그린다. at = {lat, lng, name?, code?}, day = Date. 하나도 못 그리면 비워 둔다. */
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
  if (!pr && !mo && !lv) return;
  const age = ageMin(lv);
  const stale = !!lv && (age == null || age > STALE_MIN);
  const name = (lv && place && place.name) || shortName(at.name) || (pr && pr.stations[0] && withYeok(pr.stations[0].name)) || (mo && withYeok(mo.name)) || '이 근처';
  const title = lv ? `${name} ${stale ? '최근 자료' : '지금'}` : `${name} 오늘 밤`;
  const rows = [];
  if (pr) rows.push(...predRows(pr));
  if (mo) rows.push(monthRow(mo));
  else if (pr) { const r = recentRow(pr.stations.find((s) => s.recent)); if (r) rows.push(r); }
  if (lv && lv.ratio != null) rows.unshift(`최근 30분 승차 약 ${num(`${n0(lv.now)}명`)}${lv.usual != null ? `, 평소 이 시간 ${num(`${n0(lv.usual)}명`)}` : ''}`);
  const more = rows.length ? `<div class="vn-rows">${rows.map((t) => `<p class="vn-row">${t}</p>`).join('')}</div><p class="vn-src">${sourceText(null, false, pr, mo, true)}</p>` : '';
  if (!lv) {   // 실시간이 없으면 말이 본문이다
    el.innerHTML = `<section class="vn" aria-label="${esc(title)}"><h2 class="vn-h">${esc(title)}</h2>${more}</section>`;
    return;
  }
  const src = sourceText(lv, stale, pr, mo, false);
  const foot = more
    ? `<details class="vn-more"><summary><span class="vn-src">${src}</span><span class="vn-tog"><b class="vn-to">자세히</b><b class="vn-tc">접기</b></span></summary>${more}</details>`
    : `<p class="vn-src vn-solo">${src}</p>`;
  el.innerHTML = `<section class="vn" aria-label="${esc(title)}"><div class="vn-top"><h2 class="vn-h">${esc(title)}</h2>${lv.cells ? legend(stale, lv.usual != null) : ''}</div>${liveHead(lv, stale)}${liveChart(lv, stale)}${foot}</section>`;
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
