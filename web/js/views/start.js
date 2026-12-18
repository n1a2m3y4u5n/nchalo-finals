// 홈 (Figma 확인 6 A안, 휴대폰 190:313 · 태블릿 191:462 · PC 191:677): 지도 위에 N차로 탑승권 한 장.
// 출발 = 고른 공연의 동네·공연장(⌄로 공연 바꾸기), 도착 = 저장한 집 또는 현재 위치(권한이 있을 때만), 가운데는 공연 끝 → 도착 시각까지 걸리는 시간.
// 떼는 칸의 "AI와 오늘 밤 정하기"는 AI 상담(#/concierge)을 연다. 아래 "지금 뜨는 동선"은 같은 지도에 그린 동선을 하입 지수 순으로 보여 준다.
// 하입 지수를 주는 API는 아직 없어서, 동선(POST /api/plan 패키지)과 골목 야간 모멘텀(GET /api/external/buzz)으로 계산한다(trendItems).
import { tt, getLang } from '../i18n.js';
import { api, MOCK, isDemoEvent } from '../api.js';
import { getState, setState, HOMES, nearestHome } from '../state.js';
import { rememberStartName } from '../trip.js';
import { esc, hm, dayKey, dateLabel, fmtDur, priceHTML } from '../format.js';
import { stageMap, frame, distM, KSPO, STATIONS } from '../stage.js';
import { venuePin, drawRoutes, loadSampleRoutes, routesSig, prefetchSampleRoutes } from '../routes-map.js';
import { openPlaceSheet } from '../place-sheet.js';
import { shortTitle } from './packages.js';
import { uniqueCourseNames } from '../course-name.js';
import { resumeRowHTML } from '../flow.js';
import { ICON, openSheet, closeSheet } from '../ui.js';
import { venueNowForEvent, fillWhenReady } from '../venue-now.js';
import { DEFAULT_FORM, FALLBACK_EVENT, NO_SHOW, evTitle, isNoShow, dailyStartText, openConditions } from '../conditions.js';
import { savedHome, saveHome, onboardNeeds, runOnboarding, nearestStation } from './onboard.js';
import { homeLabel, placeLabel } from '../place-label.js';
import { kakaoWanted, kakaoHomeMap } from '../kakao-map.js';
import { loadExits, drawExits } from '../venue-exits.js';
import { myBookings } from '../booking.js';
import { stagger } from '../motion.js';
import { trendDetailHTML } from '../home-detail.js';
import { ACT_KO, ACT_WORD, isActivity } from '../activity-kinds.js';
import { partnerHomeBannerHTML } from '../partner-ads.js';
import { activeDate, dateRowHTML, wireDateRow, eventsOn, isOver, whenText, nightText, defaultTime, clampTime, startIso, isFuture, isWeekendNight } from '../date-pick.js';
import { wireHomeSheet } from '../home-sheet.js';
const ACT_EN = Object.fromEntries(Object.entries(ACT_WORD).map(([k, v]) => [k, v[1]]));

const evName = (e) => evTitle(e);

/** 오늘 밤 공연 고르기 목록: 시연 행사, 오늘 끝나는 공연, 없으면 앞으로 가장 가까운 공연 몇 개. */
function tonightEvents(all) {
  const today = dayKey(new Date().toISOString());
  const rest = all.filter((e) => !isDemoEvent(e) && e.end);
  const tonight = rest.filter((e) => dayKey(e.end) === today && !isOver(e));
  const soon = rest.filter((e) => new Date(e.end).getTime() >= Date.now()).sort((a, b) => new Date(a.end) - new Date(b.end)).slice(0, 5);
  return [...all.filter(isDemoEvent), ...(tonight.length ? tonight : soon)].slice(0, 6);
}

// ------------------------------------------------------------------ 집 (저장 → 현재 위치 → 정하지 않음)
const presetShort = (p) => (getLang() === 'en' ? p.en : p.ko).replace(/\s*\(.*\)$/, '');
function homeFromPoint(lat, lng, src) {
  const p = nearestHome({ lat, lng });
  return p ? { id: p.id, lat: p.lat, lng: p.lng, name: presetShort(p), src } : { id: 'custom', lat, lng, name: null, src };
}
/** 위치 권한이 이미 허락된 경우에만 조용히 현재 위치를 쓴다(묻지 않는다). */
async function grantedPosition() {
  try {
    if (!navigator.geolocation || !navigator.permissions) return null;
    const st = await navigator.permissions.query({ name: 'geolocation' });
    if (st.state !== 'granted') return null;
    return await askPosition();
  } catch (_) { return null; }
}
function askPosition() {
  return new Promise((ok) => {
    if (!navigator.geolocation) { ok(null); return; }
    navigator.geolocation.getCurrentPosition((p) => ok({ lat: p.coords.latitude, lng: p.coords.longitude }), () => ok(null), { timeout: 8000, maximumAge: 600000 });
  });
}

// ------------------------------------------------------------------ 시간
const KST_HM = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const minOf = (iso) => { const d = new Date(iso); if (Number.isNaN(d.getTime())) return null; const [h, m] = KST_HM.format(d).split(':').map(Number); return h * 60 + m; };
const hhmm = (min) => { const m = ((min % 1440) + 1440) % 1440; return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`; };
const spanText = (min) => (getLang() === 'en' ? `about ${fmtDur(min)}` : fmtDur(min));

// ------------------------------------------------------------------ 지금 뜨는 동선
const KIND_KO = { restaurant: '식당', food: '식당', meat: '고기', bar: '술집', pub: '술집', izakaya: '이자카야', cafe: '카페', dessert: '디저트', bakery: '디저트', alley: '골목', ...ACT_KO };
const KIND_EN = { restaurant: 'Dinner', food: 'Dinner', meat: 'BBQ', bar: 'Bar', pub: 'Bar', izakaya: 'Izakaya', cafe: 'Café', dessert: 'Dessert', bakery: 'Dessert', alley: 'Alley', ...ACT_EN };
function kindLine(kinds) {
  const en = getLang() === 'en';
  const names = kinds.map((k) => (en ? KIND_EN : KIND_KO)[k] || null).filter(Boolean);
  if (!names.length) return '';
  if (names.length === 2 && names[0] === names[1]) return en ? `Two ${names[0].toLowerCase()}s` : `${names[0]} 두 곳`;
  return names.join(' → ');
}
/** "49,000원" → "4만 9천 원". 영어는 ₩49,000. */
export function wonShort(n) {
  if (typeof n !== 'number' || !Number.isFinite(n)) return '';
  if (getLang() === 'en') return `₩${Math.round(n).toLocaleString('en-US')}`;
  const r = Math.round(n / 1000) * 1000;
  const man = Math.floor(r / 10000);
  const cheon = Math.round((r % 10000) / 1000);
  return `${man ? `${man}만` : ''}${man && cheon ? ' ' : ''}${cheon ? `${cheon}천` : ''} 원`.trim();
}
const hash = (s) => { let h = 2166136261; for (const c of String(s)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; };
/**
 * 하입 지수(0~100)와 오른 폭, 최근 3시간 흐름(7점), 오늘 예약 팀 수. 서버에 하입 API가 없어 이렇게 만든다:
 *  - 골목이 /api/external/buzz에 있으면 0.7 × 모멘텀 백분위 + 0.3 × 같은 유형 야간 비중 백분위, 오른 폭 = 모멘텀(%p) × 3
 *  - 없으면 플랜 순위와 할인율로 매긴다
 *  - 흐름과 예약 팀 수는 지수에서 정해지는 추정값이다(동선 id로 흔들림만 준다)
 */
function trendItems(routes, buzz) {
  const rows = (buzz && (buzz.alleys || buzz.rows)) || [];
  const find = (name) => (name ? rows.find((r) => r.name && (r.name === name || r.name.startsWith(name) || name.startsWith(r.name.replace(/\s*\d+번.*$/, '')))) : null);
  const seen = new Set();
  const items = [];
  const own = uniqueCourseNames(routes.map((r) => r.pkg)); // 패키지 이름(겹치면 한마디 덧붙인 이름)
  routes.forEach((r, i) => {
    const key = r.alley || shortTitle(r.names);
    if (seen.has(key)) return;
    seen.add(key);
    const b = find(r.alley);
    const h = hash(r.id);
    let score;
    let delta;
    if (b && typeof b.momentum_percentile === 'number') {
      score = Math.round(100 * (0.7 * b.momentum_percentile + 0.3 * (b.type_percentile ?? 0.5)));
      delta = Math.max(1, Math.round((b.momentum_pp || 0) * 3));
    } else {
      score = Math.round(92 - i * 6 + (r.savingRate || 0) * 20 - (h % 4));
      delta = Math.max(1, 18 - i * 4 - (h % 3));
    }
    score = Math.max(40, Math.min(99, score));
    const start = Math.max(10, score - delta);
    const series = Array.from({ length: 7 }, (_, k) => {
      const t = k / 6;
      const wob = k && k < 6 ? (((h >> (k * 3)) % 7) - 3) * 0.35 : 0;
      return start + (score - start) * t ** 1.6 + wob;
    });
    items.push({ route: i, name: own[i] || r.alley || shortTitle(r.names), kinds: kindLine(r.kinds || []), price: r.price, list: r.listPrice, score, delta, series, teams: Math.max(3, Math.round(score * 0.42) - (h % 5)) });
  });
  return pickVaried(items.sort((a, b) => b.score - a.score), routes);
}
/** 인기순 위 3개를 고르되 같은 종류 순서·같은 첫 종류가 겹치면 뒤로 미루고, 놀거리 코스가 있으면 하나는 넣는다(점수는 그대로 보인다). */
function pickVaried(items, routes) {
  const ks = (it) => (routes[it.route] && routes[it.route].kinds) || [];
  const hasAct = (it) => ks(it).some(isActivity);
  const pool = [...items];
  const out = [];
  while (out.length < 3 && pool.length) {
    let bi = 0;
    let bv = -Infinity;
    pool.forEach((it, j) => {
      let v = it.score;
      if (out.some((o) => ks(o).join('>') === ks(it).join('>'))) v -= 40;
      if (ks(it)[0] && out.some((o) => ks(o)[0] === ks(it)[0])) v -= 15;
      if (out.length === 2 && !out.some(hasAct) && hasAct(it)) v += 1000;
      if (v > bv) { bv = v; bi = j; }
    });
    out.push(pool.splice(bi, 1)[0]);
  }
  return out.sort((a, b) => b.score - a.score);
}
/** 면이 아래로 옅어지는 작은 흐름 그래프. 점은 그래프 밖(HTML)에 둬서 늘어나도 동그랗다. */
let sparkSeq = 0;
function sparkHTML(series) {
  const gid = `trf-${++sparkSeq}`;
  const lo = Math.min(...series) - 2;
  const hi = Math.max(...series) + 1;
  const y = (v) => (2 + (1 - (v - lo) / (hi - lo || 1)) * 30).toFixed(2);
  const x = (k) => ((k / (series.length - 1)) * 100).toFixed(2);
  const line = series.map((v, k) => `${k ? 'L' : 'M'}${x(k)} ${y(v)}`).join('');
  const end = y(series[series.length - 1]);
  return `<span class="trd-spark" aria-hidden="true"><svg viewBox="0 0 100 36" preserveAspectRatio="none">
    <defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="36" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#1f5bff" stop-opacity="0.14"/><stop offset="1" stop-color="#1f5bff" stop-opacity="0"/></linearGradient></defs>
    <path class="sp-base" d="M0 35.5H100"/><path class="sp-area" fill="url(#${gid})" d="${line}L100 35.5L0 35.5Z"/><path class="sp-line" d="${line}"/></svg><i style="top:${(Number(end) / 36 * 100).toFixed(1)}%"></i></span>`;
}
const PEOPLE = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3"/><path d="M3.5 19c.6-3 2.8-4.5 5.5-4.5s4.9 1.5 5.5 4.5"/><path d="M15.5 5.2a3 3 0 0 1 0 5.6M17.5 14.8c1.6.6 2.7 2 3 4.2"/></svg>';
function trendHTML(it, i) {
  const team = '';   // 예약 팀 수는 실제 값이 아닌 추정치라 보여 주지 않는다
  const price = priceHTML({ list: it.list, pay: it.price, per: tt('1인', 'each'), save: true });
  return `<li data-li="${it.route}"><button type="button" class="trd" data-trend="${it.route}" aria-expanded="false" aria-controls="trd-more-${it.route}">
    <b class="trd-rank num">${i + 1}</b>
    <span class="trd-name"><span class="trd-t">${esc(it.name)}</span>${it.kinds ? `<span class="trd-k"> · ${esc(it.kinds)}</span>` : ''}</span>
    <span class="trd-sub trd-sub-p">${esc(it.kinds)}</span>
    <span class="trd-sub trd-sub-d">${price}</span>
    <span class="trd-hype"><span class="trd-hl">${esc(tt('인기', 'Buzz'))}</span><b class="trd-score num">${it.score}</b><span class="trd-up num" aria-label="${esc(tt(`${it.delta} 올라감`, `up ${it.delta}`))}">▲${it.delta}</span></span>
    ${sparkHTML(it.series)}
    <span class="trd-foot">${price}</span>
  </button><div class="trd-more" id="trd-more-${it.route}" data-more="${it.route}" hidden></div></li>`;
}

export async function render(root) {
  // 첫 진입(Figma 확인 9): 고른 공연·저장한 집이 없으면 그것부터 묻는다(views/onboard.js). 다른 화면으로 떠나면 홈을 그리지 않는다.
  const need = onboardNeeds();
  if (need.event || need.home || need.taste) {
    root.innerHTML = '<div class="scr scr-onb-wait"></div>';
    const r = await runOnboarding(need);
    if (r.left) return undefined;
  }
  // 설문이 필요 없거나 끝났다: 이번 탭에서는 홈을 가리지 않는다(index.html onb-boot)
  try { sessionStorage.setItem('nchalo.onb.ok', '1'); } catch (_) { /* 막힌 저장소 */ }
  document.documentElement.classList.remove('onb-boot');
  const st = getState();
  const form = { ...DEFAULT_FORM, ...(st.form || {}), gender: st.gender ?? (st.form && st.form.gender) ?? null };
  let events = [];
  let areas = [];
  let gone = false;
  let home = savedHome();
  let labeling = false;
  let lastTrain = null; // { label, value }

  const resume = resumeRowHTML(); // 고르던 코스가 있으면 맨 위 한 줄(#/packages 로)
  root.innerHTML = `
  <div class="scr scr-home scr-bp${resume ? ' has-resume' : ''}">
    ${resume}
    <div class="stage stage-home">
      <div class="stage-el" data-role="map" aria-label="${esc(tt('공연장에서 갈 수 있는 동선 지도', 'Map of routes from the venue'))}"></div>
    </div>
    <div class="panel panel-home">
      <section class="bp" data-tour="home-ticket" aria-labelledby="bp-h">
        <div class="bp-face">
          <div class="bp-top">
            <div class="bp-head">
              <span class="bp-brand"><img src="assets/mark-ticket-sm.svg" alt="" width="28" height="20"><b id="bp-h">${esc(tt('N차로 탑승권', 'N-charo boarding pass'))}</b></span>
              <button type="button" class="bp-date num" data-role="bp-date" aria-haspopup="dialog"></button>
            </div>
            <div class="bp-route">
              <button type="button" class="bp-end bp-from" data-role="show" aria-haspopup="dialog">
                <b class="bp-big" data-role="from"><span class="sk" aria-hidden="true"></span></b>
                <span class="bp-sub"><span data-role="venue"></span><svg class="bp-chev" viewBox="0 0 16 16" aria-hidden="true"><path d="M4.5 6.5 8 10l3.5-3.5"/></svg></span>
              </button>
              <div class="bp-mid">
                <span class="bp-line" aria-hidden="true"><i></i><img src="assets/mark-ticket-sm.svg" alt="" width="28" height="20"><i></i></span>
                <span class="bp-dur num"><span class="bp-dur-pre">${esc(tt('공연 끝나고 ', 'After the show, '))}</span><span data-role="dur"></span></span>
              </div>
              <button type="button" class="bp-end bp-to" data-role="home" aria-haspopup="dialog">
                <b class="bp-big" data-role="to"><span class="sk" aria-hidden="true"></span></b>
                <span class="bp-sub"><span data-role="to-sub">${esc(tt('집', 'Home'))}</span><span class="bp-edit"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 13l.6-2.6L10.4 3.6a1.3 1.3 0 0 1 1.9 0l.1.1a1.3 1.3 0 0 1 0 1.9L5.6 12.4z"/></svg><u>${esc(tt('바꾸기', 'Change'))}</u></span></span>
                <span class="bp-add" aria-hidden="true"><span class="bp-add-plus"><img src="assets/icons/onb-plus.svg" alt="" width="14" height="14"></span><b>${esc(tt('집 정하기', 'Set home'))}</b></span>
              </button>
            </div>
            <dl class="bp-info">
              <div><dt data-role="end-k">${esc(tt('공연 끝', 'Show ends'))}</dt><dd class="num" data-role="end"></dd></div>
              <div><dt>${esc(tt('경유', 'Via'))}</dt><dd class="bp-ai">${esc(tt('AI와 정해요', 'Pick with AI'))}</dd></div>
              <div><dt>${esc(tt('도착', 'Arrive'))}</dt><dd class="num" data-role="arrive"></dd></div>
              <div class="bp-last"><dt data-role="last-k">${esc(tt('막차', 'Last train'))}</dt><dd class="num" data-role="last"></dd></div>
            </dl>
          </div>
          <div class="bp-stub">
            <button type="button" class="btn btn-primary btn-block bp-go" data-role="go"><img src="assets/icons/ai-pack-white.svg" alt="" width="20" height="20">${esc(tt('AI와 패키지 만들기', 'Build a package with AI'))}</button>
          </div>
        </div>
      </section>
      <section class="trend" data-role="trend" aria-labelledby="trend-h">
        <div class="trend-head"><h2 id="trend-h">${esc(tt('지금 뜨는 동선', 'Trending routes'))}</h2>
          <button type="button" class="trend-what" data-role="hype-what" aria-haspopup="dialog">${esc(tt('인기 점수란?', 'What is the buzz score?'))}</button></div>
        <ul class="trend-list" data-role="trend-list">${'<li><span class="trd trd-sk"><span class="sk"></span></span></li>'.repeat(3)}</ul>
      </section>
      ${partnerHomeBannerHTML()}
      ${MOCK ? `<p class="caption home-foot">${esc(tt('목 데이터 모드예요. 화면의 값은 web/mock 예시 파일에서 나와요.', 'Mock data mode: values come from web/mock sample files.'))}</p>` : ''}
    </div>
  </div>`;

  const $ = (sel) => root.querySelector(sel);
  const set = (role, text) => { const el = $(`[data-role="${role}"]`); if (el) el.textContent = text; };
  const currentEvent = () => (isNoShow(form) ? null : events.find((e) => e.id === form.event_id) || null);
  /** 탑승권의 날짜(#633): 공연이 있으면 그 공연이 끝나는 날, 공연 없이는 고른 날짜. */
  const curDate = () => { const ev = currentEvent(); return ev && ev.end ? dayKey(ev.end) : activeDate(form); };
  const dailyTime = () => clampTime(activeDate(form), form.startTime || defaultTime(activeDate(form)));
  const hmMin = (t) => { const [h, m] = String(t).split(':').map(Number); return h * 60 + m; };
  const areaShort = (id) => {
    const a = areas.find((x) => x.id === id);
    return a && a.name ? String(a.name).split(/[·,]/)[0].trim() : null;
  };

  // ---------------------------------------------------------------- 탑승권
  /** "대학로스타릿홀 5층", "서면역 부산1호선" 같은 이름을 큰 글씨용으로 줄인다(괄호·층·노선 꼬리 떼기). */
  const shortPlace = (name) => {
    const s = String(name || '').replace(/\([^)]*\)/g, ' ').replace(/\s+(?:지하\s*)?\d+층.*$/, '').replace(/\s+\S*\d*호선.*$/, '').replace(/\s+[·,].*$/, '').trim();
    return s || null;
  };
  const bigSize = (el, text) => { if (!el) return; const n = String(text || '').length; el.classList.toggle('is-long', n > 4 && n <= 6); el.classList.toggle('is-xlong', n > 6); };
  const fromStn = new Map(); // 공연 id → 가까운 역 이름('' = 없음)
  const fromBusy = new Set();
  function paintFrom(text) {
    set('from', text);
    bigSize($('[data-role="from"]'), text);
    $('[data-role="show"]').setAttribute('aria-label', tt(`출발 ${text}, 공연 바꾸기`, `Depart ${text}, change show`));
  }
  function drawTicket() {
    if (gone) return;
    const ev = currentEvent();
    drawVenueNow(ev);
    const daily = isNoShow(form);
    const endIso = ev && ev.end;
    // 출발: 공연 동네(큰 글씨)와 공연장(작은 글씨)
    // 큰 글씨는 짧은 동네 이름(#401): 핵심 지역이면 그 이름, 아니면 공연장에서 가까운 역 이름(혜화 등).
    // 공연장 이름은 아래 작은 줄에 한 번만 둔다.
    const area = ev && areaShort(ev.area);
    // 출발지 큰 글씨는 공연마다 한 번만 정한다: 공연 동네가 있으면 그 이름, 없으면 가까운 역(찾으면 fromStn 에 남겨 다시 그려도 그대로).
    const stn = ev && !area ? fromStn.get(ev.id) : undefined;
    const from = area || stn || (ev && shortPlace(ev.venue_name || ev.hall)) || (daily ? (shortPlace(form.startPlace && form.startPlace.name) || tt('지금 여기', 'Here')) : tt('공연장', 'Venue')); // 공연 없이: 고른 출발지(#375)
    paintFrom(from);
    if (ev) rememberStartName(ev.id, from); // 탑승권(결제 전·결제 완료·내 예약)이 같은 출발지 이름을 쓰게
    if (ev && !area && stn === undefined && typeof ev.lat === 'number' && !fromBusy.has(ev.id)) {
      const evId = ev.id;
      fromBusy.add(evId);
      nearestStation(ev, 1500).then((st) => st && st.name, () => '').then((name) => {
        fromBusy.delete(evId);
        fromStn.set(evId, name || '');
        if (name) rememberStartName(evId, name);
        if (!gone && name && (currentEvent() || {}).id === evId) paintFrom(name);
      });
    }
    set('venue', daily ? tt('공연 없이', 'No show') : ev ? (ev.venue_name || ev.hall || evName(ev)) : tt('공연 고르기', 'Pick a show'));
    // 날짜·공연 끝·도착
    const startMin = daily ? hmMin(dailyTime()) : (endIso ? minOf(endIso) : null);
    const dayText = whenText(curDate()).replace(/[()]/g, '');
    const dateBtn = $('[data-role="bp-date"]');
    dateBtn.innerHTML = `${esc(dayText)}<svg class="bp-chev" viewBox="0 0 16 16" aria-hidden="true"><path d="M4.5 6.5 8 10l3.5-3.5"/></svg>`;
    dateBtn.setAttribute('aria-label', tt(`날짜 ${dayText}, 바꾸기`, `Date ${dayText}, change`));
    const goBtn = $('[data-role="go"]');
    if (goBtn) goBtn.lastChild.textContent = tt('AI와 패키지 만들기', 'Build a package with AI'); // 날짜와 무관하게 같은 문구(#762)
    const trendH = $('#trend-h');
    if (trendH) trendH.textContent = isFuture(curDate()) ? tt('이 날 인기 동선', 'Popular routes that day') : tt('지금 뜨는 동선', 'Trending routes');
    set('end-k', daily ? tt('시작', 'Starts') : tt('공연 끝', 'Show ends'));
    set('end', startMin == null ? '—' : hhmm(startMin));
    const span = (form.duration_min || 180) + 20; // 동선 시간 + 귀가 여유 20분
    const arrive = startMin == null ? null : Math.ceil((startMin + span) / 10) * 10;
    set('arrive', !home ? tt('아직 몰라요', 'Not yet') : arrive == null ? '—' : tt(`${hhmm(arrive)}까지`, `by ${hhmm(arrive)}`));
    $('[data-role="arrive"]').classList.toggle('is-unknown', !home);
    set('dur', arrive == null ? '' : spanText(arrive - startMin));
    // 도착: 집
    const toBtn = $('[data-role="home"]');
    if (home) {
      if (home.name && home.label == null && !labeling) { // 예전에 저장한 긴 이름 집: 짧은 이름을 한 번 만들어 둔다
        labeling = true;
        const h0 = home;
        placeLabel({ name: h0.name, lat: h0.lat, lng: h0.lng }, nearestStation).then((l) => { labeling = false; if (gone || home !== h0) return; h0.label = l || h0.name; saveHome(h0); drawTicket(); }).catch(() => { labeling = false; });
      }
      const toBig = homeLabel(home) || tt('집', 'Home'); // 긴 장소 이름은 짧은 이름(역·시구)으로, 전체 이름은 aria-label에
      set('to', toBig);
      bigSize($('[data-role="to"]'), toBig);
      set('to-sub', home.name ? tt('집', 'Home') : tt('현재 위치 기준', 'From your location'));
      toBtn.classList.remove('is-unset');
    } else {
      set('to', '');
      set('to-sub', '');
      toBtn.classList.add('is-unset');
    }
    // 막차 (태블릿 이상)
    set('last-k', lastTrain ? lastTrain.label : tt('막차', 'Last train'));
    set('last', lastTrain ? lastTrain.value : '—');
    toBtn.setAttribute('aria-label', home ? tt(`도착 ${home.name || '집'}, 바꾸기`, `Arrive ${home.name || 'home'}, change`) : tt('집 정하기', 'Set home'));
  }

  /** 막차: 동선 플랜의 귀가 지하철(집 방향)이 있으면 그것, 없으면 공연장에서 가까운 역 시간표. */
  async function drawLast(v, routes) {
    const hp = (routes || []).map((r) => r.homePlan).find((x) => x && x.mode === 'subway' && x.last_train);
    if (hp) {
      const dir = home && home.name ? home.name : (hp.direction || '');
      lastTrain = { label: dir ? tt(`${dir} 방향 막차`, `Last train to ${dir}`) : tt('막차', 'Last train'), value: `${hp.station}${/역$/.test(hp.station) ? '' : tt('역', '')} ${hp.last_train}` };
      drawTicket();
      return;
    }
    // 이 목록은 올림픽공원·잠실 역뿐이라, 다른 동네 공연에 먼 역 막차를 보이지 않게 1.5km 안만(#308)
    const near = STATIONS.map((s) => ({ ...s, d: distM(v, s) })).filter((s) => s.d <= 1500).sort((a, b) => a.d - b.d).slice(0, 2);
    for (const s of near) {
      const r = await api.optional('GET', `/api/external/subway?station=${encodeURIComponent(s.name.replace(/역$/, ''))}`).catch(() => null);
      const t0 = (r && r.timetable) || {};
      const evNow = currentEvent();
      const last = isWeekendNight(evNow && evNow.end ? evNow.end : startIso(curDate(), dailyTime())) && t0.last_train_weekend ? t0.last_train_weekend : t0.last_train;
      if (!last) continue;
      lastTrain = { label: tt('가까운 역 막차', 'Nearest last train'), value: `${getLang() === 'en' ? s.en || s.name : s.name} ${last}` };
      drawTicket();
      return;
    }
  }

  // ---------------------------------------------------------------- data
  const areasReady = api.get('/api/areas').then((a) => { areas = Array.isArray(a) ? a : []; }).catch(() => { areas = []; });
  const buzzReady = (async () => {
    await eventsReadyGate;
    const ev = currentEvent();
    const area = (ev && ev.area) || form.area; // 3개 핵심 지역 밖(auto)은 골목 야간 지수가 없어 묻지 않는다(422 방지, #404)
    return area && ['jamsil', 'mapo', 'yeouido'].includes(area) ? api.optional('GET', `/api/external/buzz?area=${encodeURIComponent(area)}&limit=100`).catch(() => null) : null;
  });
  let eventsReadyGate = null;
  const eventsReady = (async () => {
    try {
      // KOPIS / 서울 문화 공연(서버에 있으면)과 샘플 행사를 합친 목록, 시연 행사가 맨 앞
      events = await api.events(form.area || undefined);
      if (!isNoShow(form) && !events.some((e) => e.id === form.event_id)) {
        const pick = tonightEvents(events)[0] || events.find((e) => e.id === FALLBACK_EVENT) || events[0];
        form.event_id = pick ? pick.id : null;
        setState({ form: { ...form } }); // AI 상담도 같은 공연으로 묻는다
      }
    } catch (_) { events = []; }
    await areasReady;
    drawTicket();
    drawStage();
  })();
  eventsReadyGate = eventsReady;

  // 집: 저장값이 없으면, 위치 권한이 이미 있을 때만 현재 위치로 채운다
  function applyHome(h, { save = false } = {}) {
    home = h;
    if (save && h) saveHome(h);
    if (h) {
      if (h.id && h.id !== 'custom') { form.home = h.id; form.customHome = null; } else { form.home = 'custom'; form.customHome = { lat: h.lat, lng: h.lng, name: h.name || tt('현재 위치', 'Current location') }; }
      setState({ form: { ...form } });
    }
    drawTicket();
  }
  if (!home) {
    grantedPosition().then((p) => { if (p && !gone && !savedHome()) { applyHome(homeFromPoint(p.lat, p.lng, 'geo')); drawStage(); } });
  } else applyHome(home);

  // ---------------------------------------------------------------- 지도: 공연장 핀 + 동선 여러 개
  // 카카오 지도가 기본(?map=leaflet 이면 Leaflet). 키가 없거나 4초 안에 안 뜨면 조용히 Leaflet 으로
  const mapEl = $('[data-role="map"]');
  let kmap = null;
  let map = kakaoWanted() ? null : stageMap(mapEl, { zoom: 15 });
  const mapReady = map ? Promise.resolve() : kakaoHomeMap(mapEl, { zoom: 15 }).then((k) => {
    if (gone) { if (k) k.remove(); return; }
    kmap = k;
    if (!k) map = stageMap(mapEl, { zoom: 15 });
  });
  // 휴대폰·태블릿: 탑승권 전체가 탭 바 위 첫 화면에 들어오도록 탑승권 높이를 재서 지도 높이 계산에 넘긴다
  const scr = $('.scr-home');
  const tk = $('.bp');
  const fit = () => { scr.style.setProperty('--home-bp-h', `${Math.ceil(tk.getBoundingClientRect().height)}px`); if (map) map.invalidateSize(); if (kmap) kmap.relayout(); };
  const ro = window.ResizeObserver ? new ResizeObserver(fit) : null;
  if (ro) ro.observe(tk); else fit();
  // 탑승권 시트(#660): 손잡이로 지도 칸을 peek·기본·full 로. 높이가 붙은 뒤 지도와 동선 틀을 다시 맞춘다
  const sheet = wireHomeSheet({ scr, bp: tk, relayout: () => { if (map) { map.invalidateSize(); if (map._lastFrame) frame(map, ...map._lastFrame); } if (kmap) { kmap.relayout(); if (kmap.refit) kmap.refit(); } } });
  let ctl = null;
  let venuePinMarker = null;
  let exitLayer = null;
  let routes = [];
  let picked = -1;
  let routeSeq = 0;
  let routesFailed = null; // null: 아직 묻는 중, true: 서버가 끝내 답하지 않음, false: 받았다(비었을 수 있음)
  let routesWhy = ''; // 서버가 거절한 이유(4xx, #760). 있으면 그 말을 그대로 보이고 다시 불러오기는 숨긴다

  async function drawTrend() {
    if (gone) return;
    const box = $('[data-role="trend"]');
    const list = $('[data-role="trend-list"]');
    if (!routes.length) { // 빈 지도로 조용히 두지 않는다: 한 줄 안내와 다시 불러오기
      if (routesFailed == null) { box.hidden = true; return; }
      box.hidden = false;
      list.innerHTML = `<li class="trend-empty"><p>${esc(routesWhy || (routesFailed ? tt('동선을 불러오지 못했어요.', 'Could not load routes.') : tt('이 근처는 아직 보여 드릴 동선이 없어요.', 'No routes near here yet.')))}</p>${routesWhy ? '' : `<button type="button" class="trend-what" data-role="routes-retry">${esc(tt('다시 불러오기', 'Try again'))}</button>`}</li>`;
      list.querySelector('[data-role="routes-retry"]')?.addEventListener('click', () => drawStage());
      return;
    }
    const buzz = await buzzReady();
    if (gone) return;
    const items = trendItems(routes, buzz);
    box.hidden = !items.length;
    list.innerHTML = items.map(trendHTML).join('');
    stagger(list.children); // 확인 12: 카드 목록 12px, 40ms 간격
    syncPicked();
  }
  function syncPicked() {
    root.querySelectorAll('[data-trend]').forEach((b) => {
      const on = Number(b.dataset.trend) === picked;
      b.setAttribute('aria-expanded', String(on));
      const li = b.closest('li');
      const more = li && li.querySelector('[data-more]');
      if (li) li.classList.toggle('is-open', on);
      if (more) { if (on && !more.innerHTML) more.innerHTML = trendDetailHTML(routes[picked]); more.hidden = !on; }
    });
  }
  /** 공연장 출구(#348). 이 공연에 출발 배정을 받은 예약이 있으면 그 출구를 파랗게, 첫 가게까지 점선. */
  async function drawVenueExits(ev, v) {
    if (exitLayer) { exitLayer.remove(); exitLayer = null; }
    const mine = ev && !MOCK ? await myBookings().then((r) => (r.bookings || []).find((b) => b.event_id === ev.id && b.departure && (b.status === 'confirmed' || b.status === 'in_progress'))).catch(() => null) : null;
    const ex = mine && mine.departure.exit;
    const doc = await loadExits(ex ? ex.lat : v.lat, ex ? ex.lng : v.lng, ev ? (ev.hall || ev.venue_name) : null);
    if (gone || !doc || !(map || kmap) || currentEvent() !== ev) return;
    if (kmap) { exitLayer = kmap.exits(doc, { assigned: ex }); return; }
    exitLayer = window.L.layerGroup().addTo(map);
    const s0 = mine && (mine.package.stops || []).find((s) => typeof s.lat === 'number');
    drawExits(window.L, exitLayer, doc, { assigned: ex, departAt: mine && mine.departure.depart_at, walkTo: s0 ? [s0.lat, s0.lng] : null, avoid: [v.lat, v.lng] });
  }
  /** 고른 공연장 주변 지하철 카드(#403): 공연을 바꾸면 비우고 다시 채운다(같은 공연은 한 번만 계산). */
  function drawVenueNow(ev) {
    const slot = $('[data-role="venue-now"]');
    if (!slot) return;
    if (!ev || isFuture(curDate())) { slot.innerHTML = ''; slot.removeAttribute('data-ev'); return; } // 실시간 지하철 카드는 오늘만(#633)
    const id = ev.id;
    slot.dataset.ev = id;
    fillWhenReady(() => { const el = $('[data-role="venue-now"]'); return el && el.dataset.ev === id ? el : null; }, venueNowForEvent(ev));
  }
  /** 지도 핀·이름표를 누르면 가게 시트(확인 16 A 3차의 place-sheet.js). 홈 예시 동선은 예약할 수 없으니 "정하기" 단추 없이 "다음 가게"만. */
  let placeHost = null;
  function closeHomePlace() { if (placeHost) placeHost.innerHTML = ''; }
  function openHomePlace(r, k) {
    const pin = r.pins[k];
    const pkg = r.pkg;
    const stop = pkg && pin && (pkg.stops || []).find((s) => s.order === pin.order);
    if (!stop) return;
    if (!placeHost) { placeHost = document.createElement('div'); placeHost.className = 'pk-place-host'; root.querySelector('.scr-home').appendChild(placeHost); }
    openPlaceSheet(stop, { anchor: placeHost, pkg, idx: Math.max(0, routes.indexOf(r)), party: 2, pick: false, onNext: () => openHomePlace(r, (k + 1) % r.pins.length) });
    placeHost.querySelector('.pp-x')?.focus({ preventScroll: true });
  }
  root.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeHomePlace(); });
  async function drawStage() {
    closeHomePlace();
    const ev = currentEvent();
    const sp = !ev && isNoShow(form) && form.startPlace && typeof form.startPlace.lat === 'number' ? form.startPlace : null; // #375
    const v = ev && typeof ev.lat === 'number' ? { lat: ev.lat, lng: ev.lng } : sp ? { lat: sp.lat, lng: sp.lng } : KSPO;
    routes = []; picked = -1; routesFailed = null; routesWhy = '';
    const my = ++routeSeq;
    // 동선 요청은 지도(카카오 SDK)를 기다리지 않고 바로 보낸다: 지도가 뜨는 동안 서버가 답한다
    const at = !ev && isNoShow(form) && (isFuture(curDate()) || form.startTime) ? startIso(curDate(), dailyTime()) : undefined; // 공연 없이: 고른 날짜·시각(#633)
    const rsP = loadSampleRoutes(ev, { home, start: sp, when: at, alive: () => my === routeSeq, onChange: (r) => { if (my === routeSeq && ctl) ctl.sync(r); } });
    await mapReady;
    if (gone || my !== routeSeq) return;
    const m = kmap || map;
    if (m) {
      if (ctl) ctl.remove();
      if (venuePinMarker) venuePinMarker.remove();
      venuePinMarker = kmap ? kmap.venuePin([v.lat, v.lng]) : venuePin(map, [v.lat, v.lng]);
      m.setView([v.lat, v.lng], 15);
      drawVenueExits(ev, v);
    }
    ctl = null;
    try {
      const rs = await rsP;
      if (my !== routeSeq) return;
      if (rs.done) await Promise.race([rs.done, new Promise((ok) => setTimeout(ok, 1500))]);
      if (my !== routeSeq) return;
      paintRoutes(rs, ev, sp, v, my);
      // 이 브라우저에 남긴 동선을 먼저 그렸으면, 뒤에서 새로 받은 것이 다를 때만 바꿔 그린다
      if (rs.refresh) rs.refresh.then((n) => { if (n && my === routeSeq && !gone && (rs.provisional || routesSig(n) !== routesSig(routes))) { if (ctl) ctl.remove(); ctl = null; picked = -1; paintRoutes(n, ev, sp, v, my); } });
    } catch (_) { routes = []; routesFailed = true; drawLast(v, []); drawTrend(); }
  }
  function paintRoutes(rs, ev, sp, v, my) {
    const opts = { top: 28, under: 64, side: 28, maxZoom: 17 };
    routes = rs;
    routesFailed = !!rs.failed;
    routesWhy = rs.failed && rs.reason ? String(rs.reason) : '';
    drawLast(v, rs);
    drawTrend();
    if (!map && !kmap) return;
    const startAt = { ll: [v.lat, v.lng], name: ev ? shortPlace(ev.venue_name || ev.hall) : sp ? shortPlace(sp.name) : '' };
    const fr = (pts) => (kmap ? kmap.frame(pts, opts) : frame(map, pts, opts));
    if (map) map.invalidateSize();
    // 처음 틀은 출발점과 가게 핀만으로 맞춘다(선·막차역·귀가 구간은 화면 밖으로 나가도 된다): 코스 묶음이 지도를 크게 채운다
    // 멀리 떨어진 핀(출발에서 핀 거리 중앙값의 1.25배, 적어도 500m 넘게 먼 곳)은 처음 틀에서 빼서 묶음을 한 단계 더 크게 보인다
    const pins = rs.flatMap((r) => r.pins.map((p) => [p.lat, p.lng]));
    const dist = (p) => Math.hypot(p[0] - v.lat, (p[1] - v.lng) * 0.8);
    const ds = pins.map(dist).sort((a, b) => a - b);
    const cut = ds.length >= 4 ? Math.max(0.0045, 1.25 * ds[Math.floor(ds.length / 2)]) : Infinity; // 0.0045° ≈ 500m
    const cluster = [[v.lat, v.lng], ...pins.filter((p) => dist(p) <= cut)];
    fr(cluster); // 그리기 전에 틀을 맞춰 두면 그리는 중 확대가 없다
    ctl = kmap ? kmap.drawRoutes(rs, { onPin: openHomePlace, start: startAt }) : drawRoutes(map, rs, { labels: true, onPin: openHomePlace, start: startAt, bottom: () => { const m = map.getContainer().getBoundingClientRect(); const t = tk.getBoundingClientRect(); return t.left < m.right && t.right > m.left && t.top < m.bottom && t.bottom > m.top ? Math.max(10, Math.round(m.bottom - t.top) + 10) : 10; } });
    const refit = () => fr(cluster);
    refit();
    rs.done?.then(() => { if (my === routeSeq && ctl) { ctl.sync(); refit(); } });
  }

  // ---------------------------------------------------------------- 어느 날, 어떤 공연이에요? (날짜 + 공연, #633)
  function openShowSheet() {
    let sdate = curDate();
    let pickId = isNoShow(form) ? NO_SHOW : form.event_id;
    let time = clampTime(sdate, form.startTime || defaultTime(sdate));
    const isDemoEv = (e) => !!e && isDemoEvent(e);
    const listHTML = () => {
      const list = [...eventsOn(events, sdate)].sort((a, b) => Number(isDemoEv(b)) - Number(isDemoEv(a)));
      if (pickId !== NO_SHOW && !list.some((e) => e.id === pickId)) pickId = list[0] ? list[0].id : NO_SHOW;
      return `<div class="show-list" role="radiogroup" aria-label="${esc(tt('공연', 'Show'))}">${list.map((e) => `<label class="show-opt"><input type="radio" name="show" value="${esc(e.id)}" ${e.id === pickId ? 'checked' : ''}><span class="so-t">${esc(evName(e))}${e.venue_name ? `<span class="so-v">${esc(e.venue_name)}</span>` : ''}</span>${e.end ? `<b class="so-end num">${esc(tt(`${hm(e.end)} 끝`, `${hm(e.end)} end`))}</b>` : ''}</label>`).join('')}
        <label class="show-opt"><input type="radio" name="show" value="${NO_SHOW}" ${pickId === NO_SHOW ? 'checked' : ''}><span class="so-t">${esc(list.length ? tt('공연 없이 이용', 'No show') : tt('이 날 끝나는 공연이 없어요. 공연 없이 이용', 'No shows end that day. Go without one'))}</span></label></div>`;
    };
    const dlg = openSheet({
      title: tt('어느 날, 어떤 공연이에요?', 'Which day and show?'),
      body: `${dateRowHTML(sdate, { name: 'home-date' })}<div data-role="show-box">${listHTML()}</div>
        <div class="dp-time" data-role="show-time"${pickId === NO_SHOW ? '' : ' hidden'}><label for="show-t">${esc(tt('시작 시각', 'Start time'))}</label><input id="show-t" type="time" step="600" value="${esc(time)}"></div>
        <button type="button" class="show-other" data-role="show-other">${esc(tt('목록에 없는 공연이에요', 'My show is not listed'))}</button>`,
      foot: `<button type="button" class="btn btn-primary btn-cta" data-role="show-go">${esc(tt('이걸로 시작', 'Start with this'))}</button>`,
    });
    const box = dlg.querySelector('[data-role="show-box"]');
    const trow = dlg.querySelector('[data-role="show-time"]');
    const tin = dlg.querySelector('#show-t');
    let touched = !!form.startTime;
    // 목록이 뜨는 순간 위의 공연 둘을 미리 받아 둔다(서버가 미리 계산해 둔 것이라 가볍다). 고른 공연은 누르자마자 받는다
    const listed = () => [...eventsOn(events, sdate)].sort((a, b) => Number(isDemoEv(b)) - Number(isDemoEv(a))).filter((e) => e.id !== (currentEvent() || {}).id);
    const warm = (evs, limit = 2) => { if (!MOCK) prefetchSampleRoutes(evs, { home, limit }); };
    warm(listed());
    box.addEventListener('change', (e) => { if (e.target.name === 'show') { pickId = e.target.value; trow.hidden = pickId !== NO_SHOW; const ev = events.find((x) => x.id === pickId); if (ev) warm([ev], 1); } });
    tin.addEventListener('change', () => { touched = true; time = clampTime(sdate, tin.value || time); tin.value = time; });
    wireDateRow(dlg, (key) => {
      sdate = key;
      box.innerHTML = listHTML();
      warm(listed());
      trow.hidden = pickId !== NO_SHOW;
      time = clampTime(sdate, touched ? time : defaultTime(sdate));
      tin.value = time;
    });
    dlg.querySelector('[data-role="show-go"]').addEventListener('click', () => {
      const sig = () => `${form.mode}:${form.event_id}:${form.date}:${form.startTime}`;
      const before = sig();
      form.date = sdate;
      if (pickId === NO_SHOW) { form.mode = 'daily'; form.event_id = null; form.startTime = clampTime(sdate, tin.value || time); }
      else { form.mode = 'event'; form.event_id = pickId; form.startTime = null; }
      form.picked = true;
      setState({ form: { ...form } });
      if (sig() !== before) { drawTicket(); drawStage(); }
      closeSheet();
    });
    dlg.querySelector('[data-role="show-other"]').addEventListener('click', () => { closeSheet(); editConditions(); });
  }
  function editConditions() {
    const sig = () => `${form.mode}:${form.event_id}:${form.date}:${form.startTime}`;
    const before = sig();
    openConditions({ form, events, onClose: () => { setState({ form: { ...form }, gender: form.gender || null }); if (sig() !== before) { drawTicket(); drawStage(); } } });
  }

  // ---------------------------------------------------------------- 집 정하기·바꾸기: 첫 진입의 ② 화면을 1/1로 연다
  async function openHomeStep() {
    const r = await runOnboarding({ home: true }, { single: true });
    if (gone || r.left || !r.done) return;
    const h = savedHome();
    if (h) { applyHome(h); drawStage(); }
  }

  // ---------------------------------------------------------------- 인기 점수란?
  function openHypeSheet() {
    openSheet({
      key: 'hype',
      title: tt('인기 점수란?', 'What is the buzz score?'),
      body: `<div class="hype-what">
        <p>${esc(tt('이 동선이 지나는 골목이 요즘 밤에 얼마나 뜨고 있는지를 0부터 100으로 나타낸 값이에요.', 'How fast the alleys on this route are heating up at night, from 0 to 100.'))}</p>
        <p>${esc(tt('서울시 상권 매출(OA-15572)에서 밤 9시~자정 매출 비중이 1년 전 같은 분기보다 얼마나 늘었는지(모멘텀)를 70%, 서울 같은 유형 상권 중 지금 밤 비중 순위를 30%로 합쳐요. ▲는 늘어난 폭이에요.', 'We blend momentum in the 9 pm to midnight sales share against the same quarter last year (Seoul commercial sales, OA-15572) at 70% with the current night-share rank among similar areas at 30%. ▲ shows the rise.'))}</p>
        <p>${esc(tt('골목 매출 자료가 없는 동선은 오늘 밤 추천 순위와 할인율로 매기고, 최근 3시간 흐름은 이 지수로 셈한 추정치예요.', 'Routes without alley sales data are ranked by tonight’s recommendation order and discount; the three-hour trend is an estimate from the score.'))}</p>
      </div>`,
    });
  }

  // ---------------------------------------------------------------- wiring
  $('[data-role="show"]').addEventListener('click', async () => { await eventsReady; openShowSheet(); });
  $('[data-role="bp-date"]').addEventListener('click', async () => { await eventsReady; openShowSheet(); });
  $('[data-role="home"]').addEventListener('click', openHomeStep);
  $('[data-role="hype-what"]').addEventListener('click', openHypeSheet);
  $('[data-role="go"]').addEventListener('click', () => { setState({ form: { ...form } }); location.hash = '#/concierge'; });
  root.addEventListener('click', (e) => {
    const row = e.target.closest('[data-trend]');
    if (!row) return;
    const i = Number(row.dataset.trend);
    picked = picked === i ? -1 : i;
    if (ctl) ctl.select(picked);
    syncPicked();
    if (picked >= 0) {
      const li = row.closest('li');
      const reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (li) requestAnimationFrame(() => li.scrollIntoView({ block: 'start', behavior: reduce ? 'auto' : 'smooth' }));
    }
  });
  // 이 동선 자세히 보기: 홈 동선은 상세·예약 화면이 찾는 현재 플랜에 없으니, 누르는 순간 그 동선과 요청을 현재 플랜으로 올려 둔다
  root.addEventListener('click', (e) => {
    const go = e.target.closest('[data-open]');
    const r = go && routes.find((x) => x.id === go.dataset.open);
    if (r && r.pkg) setState({ request: r.req || getState().request, packages: [r.pkg], planAt: 0 }); // 지금 뜨는 동선은 '고르던 코스'가 아니라서 이어 보기에 올리지 않는다
  });
  drawTicket();

  return () => { gone = true; sheet.destroy(); if (ro) ro.disconnect(); routeSeq += 1; closeSheet(); closeSheet('hype'); if (map) map.remove(); if (kmap) kmap.remove(); };
}
