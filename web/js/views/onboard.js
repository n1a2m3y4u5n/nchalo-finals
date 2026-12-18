// 첫 진입 (Figma 확인 9 · 첫 진입: 공연과 집 먼저, 페이지 207:2)
// ① 공연 고르기 211:203 → 카드 누름 ①-a 자세히 시트 217:941 (PC는 목록+지도 217:1088) → ② 집 고르기 211:292 → ③ 정했어요 211:499 → 홈.
// 공연 선택은 앱 상태(sessionStorage nchalo.state.v2 의 form: mode·event_id·picked)에, 집은 홈이 쓰던 localStorage nchalo.home.v1 에 둔다.
// 둘 다 있으면 바로 홈, 하나만 없으면 그 하나만(1/1) 묻는다. 화면은 전체 화면 <dialog>라 홈 화면 위에 떠서 초점이 안에 갇힌다.
// ④ 취향 설문(확인 14 · 2차, 259:18~259:495): 집 다음 셋째 단계. 메뉴 "내 취향 바꾸기"와 '왜?' 시트의 [취향 바꾸기]는 이 단계만 1/1로 연다.
// 값이 없는 자리(퇴장 인원 가정치, 출구 자료가 없는 공연장의 출구, 퇴장 흐름이 없는 공연장)는 숫자를 지어내지 않고 그 줄을 숨긴다.
import { tt, getLang } from '../i18n.js';
import { api } from '../api.js';
import { getState, setState, HOMES, nearestHome } from '../state.js';
import { esc, hm, dateLabel, dayKey, fmtDur } from '../format.js';
import { stageMap, distM } from '../stage.js';
import { courseName } from '../course-name.js';
import { loadSampleRoutes } from '../routes-map.js';
import { shortTitle } from './packages.js';
import { loadExits } from '../venue-exits.js';
import { evTitle, isNoShow, DEFAULT_FORM } from '../conditions.js';
import { stagger } from '../motion.js';
import { celebrate } from '../celebrate.js';
import { pickerHTML, sideHTML, wirePicker } from '../place-picker.js';
import { josaEul, josaRo, placeLabel, homeLabel, fitBig } from '../place-label.js';
import { tasteAsked, savedTaste, surveyHTML, readSurvey, settleSurvey, formatMoneyInput, reactionText, submitTaste, skipTaste, formPatch, rememberRows, icon, NOTE_MAX } from '../taste.js';
import { ACT_KO, ACT_WORD } from '../activity-kinds.js';
import { activeDate, dateRowHTML, wireDateRow, eventsOn, searchOn, isOver, justEnded, whenText, nightText, defaultTime, clampTime, startIso, todayKey, dateOptions } from '../date-pick.js';
const ACT_EN = Object.fromEntries(Object.entries(ACT_WORD).map(([k, v]) => [k, v[1]]));

const HOME_KEY = 'nchalo.home.v1';
const ICO = (n, w = 20, h = w) => `<img src="assets/icons/onb-${n}.svg" alt="" width="${w}" height="${h}">`;

// ------------------------------------------------------------------ 저장소 (홈과 같은 자리)
export function savedHome() { try { const h = JSON.parse(localStorage.getItem(HOME_KEY)); return h && typeof h.lat === 'number' ? h : null; } catch (_) { return null; } }
export function clearHome() { try { localStorage.removeItem(HOME_KEY); } catch (_) { /* blocked */ } }
export function saveHome(h) { try { localStorage.setItem(HOME_KEY, JSON.stringify(h)); } catch (_) { /* blocked */ } }
/** 무엇을 물어야 하나. 공연은 이번 세션에 직접 고른 적이 있으면(form.picked), 집은 저장돼 있거나 "나중에"를 눌렀으면 묻지 않는다. */
export function onboardNeeds() {
  const f = getState().form || {};
  return { event: !f.picked, home: !savedHome() && !f.homeLater, taste: !tasteAsked() };
}
function patchForm(patch) {
  const st = getState();
  setState({ form: { ...DEFAULT_FORM, ...(st.form || {}), ...patch } });
}

// ------------------------------------------------------------------ 오늘 밤 공연
/** 시연 행사, 오늘 끝나는 공연, 없으면 앞으로 가장 가까운 공연 몇 개(홈 공연 시트와 같은 규칙). */
export function tonightEvents(all, isDemo = (e) => !!e && (e.is_demo === true || e.source === 'demo')) {
  const today = dayKey(new Date().toISOString());
  const rest = all.filter((e) => !isDemo(e) && e.end);
  const tonight = rest.filter((e) => dayKey(e.end) === today && !isOver(e));
  const soon = rest.filter((e) => new Date(e.end).getTime() >= Date.now()).sort((a, b) => new Date(a.end) - new Date(b.end)).slice(0, 5);
  return [...all.filter(isDemo), ...(tonight.length ? tonight : soon)].slice(0, 6);
}
const isStreet = (e) => /거리|버스킹|busk/i.test(`${e.title || ''} ${e.kind || ''} ${e.venue_name || ''}`);
/** 끝 시각을 믿을 수 있나. 공연 목록(KOPIS 등)이 날짜만 준 공연은 아니다. 샘플 행사는 홈 탑승권처럼 끝 시각을 쓴다. */
const hasTime = (e) => !!(e && e.end) && !(e.times_known === false && e.source !== 'sample' && e.source !== 'demo' && !e.is_demo);
const shortDay = (iso) => (getLang() === 'en' ? dateLabel(iso) : dateLabel(iso).replace(/\s*\(.*\)$/, ''));   // 12월 20일
const venueOf = (e) => e.venue_name || e.hall || '';
const evSub = (e) => [venueOf(e), e.gu].filter(Boolean).join(' · ');
const isToday = (iso) => dayKey(iso) === dayKey(new Date().toISOString());
const AREA_SHORT = { jamsil: ['잠실', 'Jamsil'], mapo: ['마포', 'Mapo'], yeouido: ['여의도', 'Yeouido'] };

// ------------------------------------------------------------------ 집 동네
const QUICK = [['magok', '강서구', 'Gangseo-gu'], ['hongdae', '마포구', 'Mapo-gu'], ['gangnam', '강남구', 'Gangnam-gu'], ['jamsil', '송파구', 'Songpa-gu'], ['sillim', '관악구', 'Gwanak-gu']];
const SHORT = { hongdae: ['홍대', 'Hongdae'] };
const presetShort = (p) => (SHORT[p.id] ? SHORT[p.id][getLang() === 'en' ? 1 : 0] : (getLang() === 'en' ? p.en : p.ko).replace(/\s*\(.*\)$/, '').replace(/역$/, '').replace(/ Stn\.$/, ''));
const guOf = (id) => { const q = QUICK.find(([x]) => x === id); return q ? (getLang() === 'en' ? q[2] : q[1]) : ''; };

let stationsP = null;
/** 서울 지하철역 374곳(data/stations_seoul.json을 줄인 web/assets/stations.json): 이름, 노선, 좌표, 막차. */
function stations() {
  if (!stationsP) {
    // 받기에 한 번 실패해도 그 값(빈 목록)을 화면이 닫힐 때까지 붙들지 않는다: 다음 부름에서 다시 받는다
    const p = fetch('assets/stations.json').then((r) => (r.ok ? r.json() : null)).then((d) => (d && Array.isArray(d.rows) ? d.rows.map(([name, lines, lat, lng, last, lastWe]) => ({ name, lines, lat, lng, last, lastWe })) : null)).catch(() => null);
    stationsP = p.then((rows) => { if (!rows) stationsP = null; return rows || []; });
  }
  return stationsP;
}
const lineText = (lines) => (lines || []).map((l) => (/^\d+$/.test(l) ? tt(`${l}호선`, `Line ${l}`) : l)).join(' · ');
export async function nearestStation(p, maxM = 2000) {
  const rows = await stations();
  let best = null;
  for (const s of rows) { const d = distM(p, s); if (d <= maxM && (!best || d < best.d)) best = { ...s, d }; }
  return best;
}
/** 그날 밤(04시 전은 전날)이 토·일인가. 날짜를 모르면 오늘 밤. */
const weekendNight = (iso) => { const t = iso ? new Date(iso).getTime() : Date.now(); return [0, 6].includes(new Date((Number.isFinite(t) ? t : Date.now()) + 5 * 3600000).getUTCDay()); };
/** "00:20" 같은 막차 시각을 밤 기준 분으로(새벽 4시 전은 다음 날). */
const nightMin = (s) => { const [h, m] = String(s).split(':').map(Number); return (h < 4 ? h + 24 : h) * 60 + m; };

function askPosition() {
  return new Promise((ok) => {
    if (!navigator.geolocation) { ok(null); return; }
    navigator.geolocation.getCurrentPosition((p) => ok({ lat: p.coords.latitude, lng: p.coords.longitude }), () => ok(null), { timeout: 10000, maximumAge: 600000 });
  });
}

// ------------------------------------------------------------------ 숫자
function manText(n) {
  if (typeof n !== 'number' || !Number.isFinite(n)) return '';
  if (getLang() === 'en') return Math.round(n).toLocaleString('en-US');
  const r = n >= 10000 ? Math.round(n / 1000) * 1000 : Math.round(n / 100) * 100;
  const man = Math.floor(r / 10000);
  const cheon = Math.floor((r % 10000) / 1000);
  const baek = Math.round((r % 1000) / 100);
  return [man ? `${man}만` : '', cheon ? `${cheon}천` : '', !man && baek ? `${baek}백` : ''].filter(Boolean).join(' ') || '0';
}
const KST_HM = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const minOf = (iso) => { const d = new Date(iso); if (Number.isNaN(d.getTime())) return null; const [h, m] = KST_HM.format(d).split(':').map(Number); return h * 60 + m; };
const hhmm = (min) => { const m = ((min % 1440) + 1440) % 1440; return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`; };
const spanText = (min) => tt(`약 ${fmtDur(min)}`, `about ${fmtDur(min)}`);

// ------------------------------------------------------------------ 공연 자세히: 서버 값으로만 채운다
const detailCache = new Map();
/**
 * {attendance, station:{name, walk, lines}, last:{station, time, to}, flow:[{t, n}], routes:[...]}.
 * 퇴장 파동(POST /api/exit-waves)은 공연장 코드가 있는 공연만 계산된다. 없으면 가까운 역은 역 목록에서, 퇴장 흐름은 숨긴다.
 */
function eventDetail(ev) {
  if (detailCache.has(ev.id)) return detailCache.get(ev.id);
  const att = typeof ev.expected_attendance === 'number' && !(ev.attendance_basis && ev.attendance_basis.method === 'assumed_default') ? ev.expected_attendance : null;
  const waves = ev.venue_code && hasTime(ev)
    ? api.optional('POST', '/api/exit-waves', { venue_code: ev.venue_code, event_id: ev.id, end_time: ev.end, ...(att && att >= 100 ? { attendance: Math.min(120000, att) } : {}) }).catch(() => null)
    : Promise.resolve(null);
  const p = (async () => {
    const w = await waves;
    const out = { attendance: att, station: null, last: null, flow: null };
    const st = w && w.station;
    if (st && st.name) {
      out.station = { name: st.name, walk: typeof st.walk_min_from_venue === 'number' ? Math.round(st.walk_min_from_venue) : null, lines: st.lines || [] };
      const lt = (st.last_trains || []).filter((x) => x && x.time).sort((a, b) => nightMin(a.time) - nightMin(b.time))[0];
      if (lt) out.last = { station: st.name, time: lt.time, to: lt.to || null };
    } else if (typeof ev.lat === 'number') {
      const s = await nearestStation(ev, 1500);
      if (s) {
        out.station = { name: s.name, walk: Math.max(1, Math.round((s.d * 1.3) / 75)), lines: s.lines, rough: true };
        const t = weekendNight(ev.end) && s.lastWe ? s.lastWe : s.last;
        if (t) out.last = { station: s.name, time: t, to: null };
      }
    }
    // 공연장 실제 출구 이름(#348). 퇴장 계획에 없으면 좌표로 따로 묻고, 자료가 없으면 줄을 숨긴다.
    const vx = (w && w.venue_exits) || (typeof ev.lat === 'number' ? await loadExits(ev.lat, ev.lng, venueOf(ev)) : null);
    if (vx && Array.isArray(vx.exits) && vx.exits.length) out.exits = vx.exits.map((e) => e.name);
    // 서버가 공연장 규모로 셈한 인원(가정 기본값이 아닐 때)도 쓴다
    if (!out.attendance && w && typeof w.attendance === 'number' && !(ev.attendance_basis && ev.attendance_basis.method === 'assumed_default')) out.attendance = w.attendance;
    const tl = (w && Array.isArray(w.timeline) ? w.timeline : []).filter((x) => typeof x.arrivals_all_at_once === 'number');
    if (tl.length >= 4) {
      const buckets = [];
      for (const x of tl) {
        const k = Math.floor((x.min || 0) / 10);
        if (!buckets[k]) buckets[k] = { t: null, n: 0 };
        buckets[k].n += x.arrivals_all_at_once;
        if (!buckets[k].t) buckets[k].t = hhmm((minOf(tl[0].t) ?? 0) + k * 10);
      }
      const rows = buckets.filter(Boolean).slice(0, 6);
      if (rows.some((b) => b.n > 0)) out.flow = rows;
    }
    return out;
  })();
  detailCache.set(ev.id, p);
  p.catch(() => detailCache.delete(ev.id));
  return p;
}
const routesCache = new Map();
function eventRoutes(ev) {
  if (!routesCache.has(ev.id)) {
    const p = loadSampleRoutes(ev, { home: savedHome() }).then((rs) => rs.slice(0, 2)).catch(() => []);
    routesCache.set(ev.id, p);
  }
  return routesCache.get(ev.id);
}
const KIND_KO = { restaurant: '식당', food: '식당', meat: '고기', bar: '술집', pub: '술집', izakaya: '이자카야', cafe: '카페', dessert: '디저트', bakery: '디저트', alley: '골목', ...ACT_KO };
const KIND_EN = { restaurant: 'Dinner', food: 'Dinner', meat: 'BBQ', bar: 'Bar', pub: 'Bar', izakaya: 'Izakaya', cafe: 'Café', dessert: 'Dessert', bakery: 'Dessert', alley: 'Alley', ...ACT_EN };
function kindsText(kinds) {
  const en = getLang() === 'en';
  const names = (kinds || []).map((k) => (en ? KIND_EN : KIND_KO)[k]).filter(Boolean);
  if (names.length === 2 && names[0] === names[1]) return en ? `two ${names[0].toLowerCase()}s` : `${names[0]} 두 곳`;
  return names.join(' → ');
}
function wonShort(n) {
  if (typeof n !== 'number' || !Number.isFinite(n)) return '';
  if (getLang() === 'en') return `₩${Math.round(n).toLocaleString('en-US')}`;
  return `${manText(Math.round(n / 1000) * 1000)} 원`;
}

/** 시트·PC 카드 공통 내용. 비동기 자리는 data-role로 채운다. */
function detailHTML(ev, hid) {
  const time = !hasTime(ev) ? '' : `${ev.start ? `${hm(ev.start)} – ` : ''}${hm(ev.end)}`;
  const place = ev.address || (ev.gu ? tt(`서울 ${ev.gu}`, `${ev.gu}, Seoul`) : '');
  return `<div class="od-head">
      <div class="od-title"><h2 id="${hid}">${esc(evTitle(ev))}</h2><p>${esc([venueOf(ev), place].filter(Boolean).join(' · '))}</p></div>
      <button type="button" class="od-close" data-role="od-close" aria-label="${esc(tt('닫기', 'Close'))}">${ICO('close')}</button>
    </div>
    <div class="od-map" data-role="od-map" aria-label="${esc(tt(`${venueOf(ev)} 위치 지도`, `Map of ${venueOf(ev)}`))}"></div>
    <dl class="od-rows" data-role="od-rows">
      ${time ? `<div><dt>${esc(tt('시간', 'Time'))}</dt><dd class="num">${esc(time)}${isToday(ev.end) ? '' : ` <span class="od-day">${esc(dateLabel(ev.end))}</span>`}</dd></div>` : ''}
      <div data-row="att" hidden><dt>${esc(tt('퇴장 인원', 'Leaving'))}</dt><dd></dd></div>
      <div data-row="exits" hidden><dt>${esc(tt('출구', 'Exits'))}</dt><dd></dd></div>
      <div data-row="station" hidden><dt>${esc(tt('가까운 역', 'Nearest stn.'))}</dt><dd></dd></div>
      <div data-row="last" hidden><dt>${esc(isToday(ev.end) ? tt('오늘 막차', 'Last train tonight') : tt('막차', 'Last train'))}</dt><dd class="num"></dd></div>
    </dl>
    <section class="od-flow" data-role="od-flow" hidden aria-label="${esc(tt('퇴장 흐름, 10분마다', 'Exit flow, every 10 minutes'))}">
      <div class="od-sec-h"><h3>${esc(tt('퇴장 흐름', 'Exit flow'))}</h3><span class="od-peak num" data-role="od-peak"></span></div>
      <div class="od-bars" data-role="od-bars"></div>
    </section>
    <section class="od-routes" data-role="od-routes" aria-busy="true">
      <h3>${esc(tt('이 공연 끝나고 많이 가는 동선', 'Popular routes after this show'))}</h3>
      <ul data-role="od-route-list"><li class="od-route od-route-sk"><span class="sk"></span></li><li class="od-route od-route-sk"><span class="sk"></span></li></ul>
    </section>`;
}
/** 지도 위 공연장 핀: "출발 공연장" 알약 + 꼬리 + 점 (213:674). */
function venueMarker(map, ev) {
  const L = window.L;
  const html = `<span class="onb-vpin"><span class="onb-vpin-pill"><span>${esc(tt('출발', 'From'))}</span><b>${esc(venueOf(ev) || evTitle(ev))}</b></span><i></i></span>`;
  return L.marker([ev.lat, ev.lng], { icon: L.divIcon({ className: 'onb-vpin-wrap', html, iconSize: [0, 0], iconAnchor: [0, 0] }), interactive: false, keyboard: false }).addTo(map);
}
/** 자세히 내용을 서버 값으로 채운다. 값이 없는 줄·묶음은 숨긴 채 둔다. */
async function fillDetail(box, ev, alive) {
  const d = await eventDetail(ev).catch(() => null);
  if (!alive() || !d) { if (alive()) box.querySelector('[data-role="od-rows"]')?.classList.add('is-done'); }
  else {
    const row = (k, text) => { const r = box.querySelector(`[data-row="${k}"]`); if (r && text) { r.querySelector('dd').textContent = text; r.hidden = false; } };
    if (d.attendance) row('att', tt(`약 ${manText(d.attendance)} 명 퇴장 예상`, `About ${manText(d.attendance)} people`));
    if (d.exits) row('exits', d.exits.length > 4 ? tt(`${d.exits.slice(0, 4).join(', ')} 외 ${d.exits.length - 4}곳`, `${d.exits.slice(0, 4).join(', ')} +${d.exits.length - 4}`) : d.exits.join(', '));
    if (d.station) row('station', tt(`${d.station.name}역${d.station.walk ? ` · 걸어서 ${d.station.rough ? '약 ' : ''}${fmtDur(d.station.walk)}` : ''}`, `${d.station.name}${d.station.walk ? ` · ${fmtDur(d.station.walk)} walk` : ''}`));
    if (d.last) row('last', tt(`${d.last.station}역${d.last.to ? ` ${d.last.to} 방향` : ''} ${d.last.time}`, `${d.last.station}${d.last.to ? ` to ${d.last.to}` : ''} ${d.last.time}`));
    if (d.flow) {
      const max = Math.max(...d.flow.map((b) => b.n)) || 1;
      const peak = d.flow.findIndex((b) => b.n === max);
      const pk = d.flow[peak];
      box.querySelector('[data-role="od-peak"]').textContent = tt(`${pk.t}~${hhmm(nightMin(pk.t) + 10)} 가장 붐벼요`, `Busiest ${pk.t}–${hhmm(nightMin(pk.t) + 10)}`);
      box.querySelector('[data-role="od-bars"]').innerHTML = d.flow.map((b, i) => `<div class="od-bar${i === peak ? ' is-peak' : ''}">
        ${i === peak ? `<b class="od-bar-n num">${esc(tt(`약 ${manText(b.n)} 명`, `~${manText(b.n)}`))}</b>` : ''}
        <i style="height:${Math.max(6, Math.round((b.n / max) * 64))}px"></i><span class="num">${esc(b.t)}</span></div>`).join('');
      box.querySelector('[data-role="od-bars"]').setAttribute('aria-label', d.flow.map((b) => `${b.t} ${manText(b.n)}${tt('명', '')}`).join(', '));
      box.querySelector('[data-role="od-bars"]').setAttribute('role', 'img');
      box.querySelector('[data-role="od-flow"]').hidden = false;
    }
  }
  const rs = await eventRoutes(ev);
  if (!alive()) return;
  const sec = box.querySelector('[data-role="od-routes"]');
  sec.removeAttribute('aria-busy');
  if (!rs.length) { sec.hidden = true; return; }
  sec.querySelector('[data-role="od-route-list"]').innerHTML = rs.map((r, i) => {
    const kinds = kindsText(r.kinds);
    const name = courseName(r.pkg) || (r.alley ? `${r.alley}${kinds ? ` ${kinds}` : ''}` : shortTitle(r.names));
    const price = wonShort(r.price);
    return `<li class="od-route"><b class="od-rank r${i + 1} num">${i + 1}</b><span class="od-route-t"><b>${esc(name)}</b>${price ? `<span>${esc(tt(`1인 ${price}`, `${price} per person`))}</span>` : ''}</span></li>`;
  }).join('');
}

// ------------------------------------------------------------------ 화면 틀
const MQ_PC = '(min-width: 1024px)';
function headHTML({ n, total, back }) {
  const bars = Array.from({ length: total }, (_, i) => `<i class="${i < n ? 'on' : ''}"></i>`).join('');
  return `<div class="onb-head">
      <span class="onb-brand"><img src="assets/logo-ticket.svg" alt="" width="36" height="24"><b>${esc(tt('N차로', 'N-charo'))}</b></span>
      ${back ? `<button type="button" class="onb-back" data-role="back" aria-label="${esc(tt('뒤로', 'Back'))}">${ICO('back', 24)}</button>` : ''}
      <span class="onb-count num" aria-label="${esc(tt(`${total}단계 중 ${n}단계`, `Step ${n} of ${total}`))}"><b>${n}</b> / ${total}</span>
    </div>
    <div class="onb-bars" aria-hidden="true">${bars}</div>`;
}

/**
 * 첫 진입을 띄운다. need = {event, home}. single이면 홈 탑승권에서 연 집 고르기(1/1, 뒤로 = 닫기).
 * 끝나면 {done:true} 또는 {left:true}(다른 화면으로 떠남)로 풀린다.
 */
export function runOnboarding(need, { single = false } = {}) {
  return new Promise((resolve) => {
    const steps = [need.event && 'event', need.home && 'home', need.taste && 'taste'].filter(Boolean);
    if (!steps.length) { resolve({ done: true }); return; }
    let total = steps.length;
    let events = [];
    let areas = [];
    let picked = null; // 고른 공연(또는 null = 공연 없이)
    let chosenHome = null;
    let gone = false;
    let pcMap = null;
    let pcPin = null;
    let homeQuery = ''; // 집 검색칸에 쓴 글(다시 고르기에서 되살린다)
    let date = activeDate(getState().form); // 고른 날짜(#633, 'YYYY-MM-DD'). 처음엔 오늘
    const dlg = document.createElement('dialog');
    dlg.className = 'onb';
    dlg.setAttribute('aria-labelledby', 'onb-h');
    document.body.appendChild(dlg);
    document.documentElement.style.overflow = 'hidden';
    document.body.classList.add('onb-open');
    dlg.addEventListener('cancel', (e) => { e.preventDefault(); if (single) finish({ done: false }); });
    const onHash = () => finish({ left: true });
    window.addEventListener('hashchange', onHash);

    function finish(result) {
      if (gone) return;
      gone = true;
      window.removeEventListener('hashchange', onHash);
      closeSheet();
      if (pcMap) { pcMap.remove(); pcMap = null; }
      dlg.classList.add('is-leaving');
      const end = () => { if (dlg.open) dlg.close(); dlg.remove(); document.body.classList.remove('onb-open'); if (!document.querySelector('dialog[open]')) document.documentElement.style.overflow = ''; resolve(result); };
      if (result.left || matchMedia('(prefers-reduced-motion: reduce)').matches) end(); else setTimeout(end, 180);
    }
    const focusTitle = () => { const h = dlg.querySelector('#onb-h'); if (h) h.focus({ preventScroll: true }); };
    dlg.showModal();
    document.documentElement.classList.remove('onb-boot'); // 설문 창이 떴으니 가림을 푼다

    const loaded = Promise.all([
      api.events().then((x) => { events = Array.isArray(x) ? x : []; }).catch(() => { events = []; }),
      api.get('/api/areas').then((a) => { areas = Array.isArray(a) ? a : []; }).catch(() => { areas = []; }),
    ]);

    // 단계 전환(확인 12): 다음은 오른쪽 24px에서, 이전은 왼쪽에서 320ms emphasized로 들어온다(onboard.css .onb-page)
    const ORDER = ['event', 'start', 'home', 'done', 'taste', 'remember'];
    /** 지금 단계 다음: 취향 설문이 남았으면 그것, 아니면 끝. */
    const afterHome = () => { if (steps.includes('taste')) showTaste(); else finish({ done: true }); };
    function stepDir(next) {
      const cur = ORDER.indexOf(dlg.dataset.step);
      dlg.dataset.dir = cur > ORDER.indexOf(next) ? 'back' : 'fwd';
    }
    // -------------------------------------------------------------- ① 공연 고르기
    let listIn = false;
    function showEvent() {
      const n = steps.indexOf('event') + 1;
      stepDir('event');
      dlg.dataset.step = 'event';
      dlg.innerHTML = `<div class="onb-page onb-page-event">
        <div class="onb-col">
          ${headHTML({ n, total, back: false })}
          <h1 id="onb-h" class="onb-h" tabindex="-1">${esc(tt('언제 어떤 공연 보세요?', 'When and which show?'))}</h1>
          <p class="onb-lead"><span class="onb-lead-a">${esc(tt('날짜를 고르면 그날 끝나는 공연의 막차와 동선을 짜 드려요', 'Pick a date and we plan the route and last train for shows ending that day'))}</span><span class="onb-lead-b">${esc(tt('카드를 누르면 오른쪽 지도에서 위치와 자세한 내용을 보여 줘요', 'Pick a card to see where it is and more on the map'))}</span></p>
          ${dateRowHTML(date, { name: 'onb-date' })}
          <div class="onb-search"><label class="onb-search-in">${ICO('search', 22)}<input type="search" data-role="ev-q" placeholder="${esc(tt('공연 이름이나 공연장 찾기', 'Search shows or venues'))}" aria-label="${esc(tt('공연 이름이나 공연장 찾기', 'Search shows or venues'))}" autocomplete="off" enterkeyhint="search"></label></div>
          <h2 class="onb-sec" data-role="ev-sec"></h2>
          <ul class="onb-events" data-role="ev-list" aria-busy="true">${'<li><span class="onb-ev onb-ev-sk"><span class="sk"></span></span></li>'.repeat(4)}</ul>
          <p class="onb-empty" data-role="ev-empty" role="status" hidden></p>
          <div class="onb-foot"><button type="button" class="onb-btn2" data-role="no-show">${esc(tt('공연 없이 놀아요', 'No show tonight'))}</button></div>
        </div>
        <div class="onb-side" data-role="side" hidden>
          <div class="onb-side-map" data-role="side-map" aria-hidden="true"></div>
          <section class="onb-detail" data-role="side-detail" aria-labelledby="od-h-pc"></section>
        </div>
      </div>`;
      const list = dlg.querySelector('[data-role="ev-list"]');
      const q = dlg.querySelector('[data-role="ev-q"]');
      let selected = null;
      const isDemoEv = (e) => !!e && (e.is_demo === true || e.source === 'demo');
      const draw = () => {
        const s = q.value.trim().toLowerCase();
        const text = (e) => `${evTitle(e)} ${e.title || ''} ${venueOf(e)} ${e.gu || ''}`;
        const rows = [...searchOn(events, date, s, text)].sort((a, b) => Number(isDemoEv(b)) - Number(isDemoEv(a))).slice(0, 30);
        const today = date === todayKey();
        dlg.querySelector('[data-role="ev-sec"]').textContent = s ? tt(`${nightText(date)} 찾은 공연 ${rows.length}개`, `${rows.length} found`) : today ? tt('오늘 밤 서울 공연', 'Tonight in Seoul') : tt(`${whenText(date)} 서울 공연`, `Seoul shows on ${whenText(date)}`);
        list.removeAttribute('aria-busy');
        list.innerHTML = rows.map((e) => {
          const end = hasTime(e) ? hm(e.end) : '';
          const day = e.end && !isToday(e.end) ? shortDay(e.end) : '';
          return `<li><button type="button" class="onb-ev" data-ev="${esc(e.id)}" aria-haspopup="dialog"${selected === e.id ? ' aria-current="true"' : ''}>
            <span class="onb-ev-ico">${ICO(isStreet(e) ? 'mic' : 'music', 24)}</span>
            <span class="onb-ev-txt"><b>${esc(evTitle(e))}</b><span>${esc(evSub(e))}</span></span>
            ${end || day ? `<span class="onb-ev-end"><b class="num">${esc(end || day)}</b><span>${esc(end ? (day ? tt(`${day} 끝`, `ends ${day}`) : justEnded(e) ? tt('방금 끝남', 'just ended') : tt('오늘 끝', 'ends tonight')) : tt('공연일', 'date'))}</span></span>` : ''}</button></li>`;
        }).join('');
        if (!listIn) { listIn = true; stagger(list.children); } // 확인 12: 처음 그릴 때만 12px, 40ms 간격(찾기로 다시 그릴 때는 그대로)
        const empty = dlg.querySelector('[data-role="ev-empty"]');
        empty.hidden = rows.length > 0;
        if (rows.length) { empty.textContent = ''; return; }
        if (!events.length) { empty.textContent = tt('공연을 불러오지 못했어요. 공연 없이 날짜와 시작 시각을 정할 수 있어요.', 'Could not load shows. You can pick a date and start time without one.'); return; }
        const span = new Set(dateOptions().map((o) => o.key));
        const other = s ? events.filter((e) => e.end && span.has(dayKey(e.end)) && dayKey(e.end) !== date && text(e).toLowerCase().includes(s)).length : 0;
        empty.textContent = s
          ? (other ? tt(`${nightText(date)}에는 찾는 공연이 없어요. 다른 날짜에 ${other}개가 있어요.`, `No match on this date. ${other} on other dates.`) : tt('찾는 공연이 없어요. 이름을 줄여서 찾아보세요.', 'No match. Try a shorter name.'))
          : tt(`${nightText(date)}에 끝나는 공연이 없어요. 다른 날짜를 고르거나 공연 없이 정해요.`, 'No shows end on this date. Pick another date or start without one.');
      };
      loaded.then(() => { if (!gone && dlg.dataset.step === 'event') draw(); });
      q.addEventListener('input', draw);
      wireDateRow(dlg, (key) => { date = key; selected = null; draw(); });
      dlg.querySelector('[data-role="no-show"]').addEventListener('click', openNoShow);
      list.addEventListener('click', (e) => {
        const b = e.target.closest('[data-ev]');
        if (!b) return;
        const ev = events.find((x) => x.id === b.dataset.ev);
        if (!ev) return;
        if (matchMedia(MQ_PC).matches) { selected = ev.id; list.querySelectorAll('[data-ev]').forEach((x) => (x === b ? x.setAttribute('aria-current', 'true') : x.removeAttribute('aria-current'))); openSide(ev); }
        else openSheet(ev, b);
      });
      // PC: 나뉜 화면에서는 카드에 올리기만 해도 지도 핀이 그 공연장으로 간다
      list.addEventListener('mouseover', (e) => {
        const b = e.target.closest('[data-ev]');
        if (!b || !pcMap || !matchMedia(MQ_PC).matches) return;
        const ev = events.find((x) => x.id === b.dataset.ev);
        if (ev) pinOn(ev);
      });
      list.addEventListener('mouseleave', () => { const ev = selected && events.find((x) => x.id === selected); if (ev && pcMap) pinOn(ev); });
      focusTitle();
    }
    function pinOn(ev) {
      if (!pcMap || typeof ev.lat !== 'number') return;
      if (pcPin) pcPin.remove();
      pcPin = venueMarker(pcMap, ev);
      pcMap.setView([ev.lat, ev.lng], 16, { animate: false });
      // 오른쪽 자세히 카드에 가리지 않게 핀을 남은 지도 가운데로
      const card = dlg.querySelector('[data-role="side-detail"]');
      if (card && card.offsetWidth) pcMap.panBy([(card.offsetWidth + 24) / 2, 0], { animate: false });
    }
    function openSide(ev) {
      const page = dlg.querySelector('.onb-page-event');
      const side = dlg.querySelector('[data-role="side"]');
      page.classList.add('is-split');
      side.hidden = false;
      if (!pcMap) pcMap = stageMap(dlg.querySelector('[data-role="side-map"]'), { center: [ev.lat || 37.5665, ev.lng || 126.978], zoom: 16 });
      if (pcMap) { pcMap.invalidateSize(); pinOn(ev); }
      const box = dlg.querySelector('[data-role="side-detail"]');
      box.innerHTML = `${detailHTML(ev, 'od-h-pc')}<div class="od-dock"><button type="button" class="onb-btn1" data-role="od-pick">${esc(tt('이 공연으로 정하기', 'Choose this show'))}</button></div>`;
      box.querySelector('[data-role="od-map"]').remove(); // PC는 왼쪽 큰 지도가 대신한다
      box.querySelector('[data-role="od-close"]').addEventListener('click', () => {
        page.classList.remove('is-split'); side.hidden = true;
        if (pcMap) { pcMap.remove(); pcMap = null; pcPin = null; }
        const card = dlg.querySelector(`[data-ev="${CSS.escape(ev.id)}"]`);
        if (card) { card.removeAttribute('aria-current'); card.focus(); }
      });
      box.querySelector('[data-role="od-pick"]').addEventListener('click', () => pickEvent(ev));
      const token = (box._t = (box._t || 0) + 1);
      fillDetail(box, ev, () => !gone && box._t === token && box.isConnected);
    }

    // ①-a 휴대폰: 아래 시트(대화상자)
    let sheet = null;
    function openSheet(ev, opener) {
      closeSheet();
      sheet = document.createElement('dialog');
      sheet.className = 'onb-sheet';
      sheet.setAttribute('aria-labelledby', 'od-h');
      sheet.innerHTML = `<div class="onb-sheet-scroll"><div class="onb-grip" aria-hidden="true"></div>${detailHTML(ev, 'od-h')}</div>
        <div class="od-dock"><button type="button" class="onb-btn1" data-role="od-pick">${esc(tt('이 공연으로 정하기', 'Choose this show'))}</button></div>`;
      document.body.appendChild(sheet);
      const me = sheet;
      let map = null;
      const close = () => { if (me.open) me.close(); };
      me.addEventListener('close', () => { if (map) map.remove(); me.remove(); if (sheet === me) sheet = null; if (opener && opener.isConnected && !me._go) opener.focus({ preventScroll: true }); });
      me.addEventListener('click', (e) => { if (e.target === me) close(); });
      me.querySelector('[data-role="od-close"]').addEventListener('click', close);
      me.querySelector('[data-role="od-pick"]').addEventListener('click', () => { me._go = true; close(); pickEvent(ev); });
      me.showModal();
      me.querySelector('[data-role="od-close"]').focus();
      const mapEl = me.querySelector('[data-role="od-map"]');
      if (typeof ev.lat === 'number') {
        map = stageMap(mapEl, { center: [ev.lat, ev.lng], zoom: 16 });
        if (map) { venueMarker(map, ev); map.setView([ev.lat, ev.lng], 16); }
      } else mapEl.remove();
      fillDetail(me, ev, () => me.isConnected);
    }
    function closeSheet() { if (sheet && sheet.open) { sheet._go = true; sheet.close(); } }

    // ①-c 공연 없이: 날짜와 시작 시각을 묻는다(#633). 날짜는 위 날짜 줄과 같은 값이다.
    let noShowTime = null;
    function openNoShow() {
      closeSheet();
      const sh = document.createElement('dialog');
      sh.className = 'onb-sheet';
      sh.setAttribute('aria-labelledby', 'ns-h');
      let t = clampTime(date, noShowTime || defaultTime(date));
      const sum = () => tt(`${nightText(date)} ${t}에 시작해요`, `Starts ${nightText(date)} at ${t}`);
      sh.innerHTML = `<div class="onb-sheet-scroll"><div class="onb-grip" aria-hidden="true"></div>
        <div class="od-head"><div class="od-title"><h2 id="ns-h">${esc(tt('공연 없이 놀아요', 'No show'))}</h2></div>
          <button type="button" class="od-close" data-role="od-close" aria-label="${esc(tt('닫기', 'Close'))}">${ICO('close')}</button></div>
        ${dateRowHTML(date, { name: 'ns-date' })}
        <div class="dp-time"><label for="ns-time">${esc(tt('시작 시각', 'Start time'))}</label><input id="ns-time" type="time" step="600" value="${esc(t)}"></div>
        <p class="dp-sum" data-role="ns-sum" role="status">${esc(sum())}</p></div>
        <div class="od-dock"><button type="button" class="onb-btn1" data-role="ns-ok">${esc(tt('이 날짜와 시각으로 시작', 'Start with this'))}</button></div>`;
      document.body.appendChild(sh);
      sheet = sh;
      const upd = () => { sh.querySelector('[data-role="ns-sum"]').textContent = sum(); };
      const inp = sh.querySelector('#ns-time');
      let touched = !!noShowTime;
      inp.addEventListener('change', () => { touched = true; t = clampTime(date, inp.value || t); inp.value = t; upd(); });
      wireDateRow(sh, (key) => {
        date = key;
        t = clampTime(date, touched ? t : defaultTime(date));
        inp.value = t;
        upd();
        dlg.querySelectorAll('.dp .dp-d').forEach((b) => { const on = b.dataset.date === key; b.classList.toggle('is-on', on); b.setAttribute('aria-checked', String(on)); b.tabIndex = on ? 0 : -1; });
      });
      const close = () => { if (sh.open) sh.close(); };
      sh.addEventListener('close', () => { sh.remove(); if (sheet === sh) sheet = null; });
      sh.addEventListener('click', (e) => { if (e.target === sh) close(); });
      sh.querySelector('[data-role="od-close"]').addEventListener('click', close);
      sh.querySelector('[data-role="ns-ok"]').addEventListener('click', () => { noShowTime = clampTime(date, inp.value || t); sh._go = true; close(); pickEvent(null); });
      sh.showModal();
      sh.querySelector('[data-role="od-close"]').focus();
    }

    function pickEvent(ev) {
      picked = ev;
      if (ev) patchForm({ mode: 'event', event_id: ev.id, picked: true, startPlace: null, date: ev.end ? dayKey(ev.end) : date, startTime: null });
      else patchForm({ mode: 'daily', event_id: null, picked: true, date, startTime: noShowTime });
      if (pcMap) { pcMap.remove(); pcMap = null; pcPin = null; }
      // 공연 없이: 어디서 시작할지 묻는다(전국, #375). 공연을 고르면 그 단계를 뺀다.
      const si = steps.indexOf('start');
      if (!ev && si < 0) steps.splice(steps.indexOf('event') + 1, 0, 'start');
      if (ev && si >= 0) steps.splice(si, 1);
      total = steps.length;
      if (!ev) showStart(); else if (steps.includes('home')) showHome(); else afterHome();
    }
    const afterStart = () => { if (steps.includes('home')) showHome(); else afterHome(); };

    // -------------------------------------------------------------- ①-b 공연 없이: 어디서 시작할까요(#375)
    function showStart() {
      const n = steps.indexOf('start') + 1;
      stepDir('start');
      dlg.dataset.step = 'start';
      const ph = tt('역, 동네, 장소, 주소로 찾기', 'Search by station, area, place or address');
      const seoul = (gu) => tt(`서울 ${gu}`, gu);
      const popular = [
        ['홍대입구역', 'Hongik Univ. Stn.', 37.5572, 126.9245, seoul('마포구')], ['강남역', 'Gangnam Stn.', 37.4979, 127.0276, seoul('강남구')],
        ['성수역', 'Seongsu Stn.', 37.5446, 127.0559, seoul('성동구')], ['서면역', 'Seomyeon Stn.', 35.1579, 129.0598, tt('부산 부산진구', 'Busan')],
      ].map(([ko, en, lat, lng, sub]) => ({ title: tt(ko, en), sub, place: { lat, lng, name: tt(ko, en) } }));
      let pk = null;
      const pick = (pl) => { patchForm({ startPlace: pl }); afterStart(); };
      const top = [
        { icon: 'nav', accent: true, title: tt('지금 위치에서 시작', 'Start from my location'), run: async () => {
          pk.msg(tt('지금 위치를 찾고 있어요', 'Finding your location'));
          const p = await askPosition();
          if (gone) return;
          if (!p) { pk.msg(tt('위치를 받지 못했어요. 위에서 찾아 주세요.', 'Could not get your location. Search above.')); return; }
          pick({ lat: p.lat, lng: p.lng, name: tt('지금 위치', 'My location') });
        } },
        { icon: 'home', title: tt('잠실에서 시작', 'Start in Jamsil'), sub: tt('처음 정해 둔 곳', 'Default'), run: () => pick(null) },
      ];
      dlg.innerHTML = `<div class="onb-page onb-page-pick">
        <div class="onb-col">
          ${headHTML({ n, total, back: true })}
          <h1 id="onb-h" class="onb-h" tabindex="-1">${esc(tt('어디서 시작할까요?', 'Where do you start?'))}</h1>
          <p class="onb-lead">${esc(tt('전국 어디서나 그 동네 가게로 동선을 짜 드려요', 'We plan with local places anywhere in Korea'))}</p>
          ${pickerHTML({ tt, esc, placeholder: ph, quickTop: top, quickTitle: tt('많이 시작하는 곳', 'Popular starts'), quick: popular })}
        </div>
        ${sideHTML({ tt, esc, n, total })}
      </div>`;
      dlg.querySelector('.onb-col [data-role="back"]')?.addEventListener('click', () => showEvent());
      pk = wirePicker(dlg.querySelector('.onb-page-pick'), { tt, esc, isGone: () => gone, local: (s) => localRows(s), quick: popular, quickTop: top,
        copy: { title: (name) => tt(`${name}에서 시작해요`, `Start at ${name}`), cta: tt('여기서 시작', 'Start here') },
        onConfirm: (r) => pick(r.place) });
      focusTitle();
    }
    /** 동네 프리셋 + 서울 역(먼저 보여 줄 줄). */
    async function localRows(s) {
      const rows = await stations();
      const en = getLang() === 'en';
      const presets = HOMES.filter((h) => h.id !== 'custom' && (h.ko.includes(s) || h.en.toLowerCase().includes(s.toLowerCase()) || (h.kw || []).some((k) => k.includes(s))))
        .map((h) => ({ key: `p:${h.id}`, title: presetShort(h), sub: guOf(h.id) ? tt(`서울 ${guOf(h.id)}`, guOf(h.id)) : (en ? h.en : h.ko).replace(/^[^(]*\(?|\)$/g, ''), place: { lat: h.lat, lng: h.lng, name: presetShort(h) }, home: { id: h.id, lat: h.lat, lng: h.lng, name: presetShort(h), src: 'pick' } }));
      const sts = rows.filter((r) => r.name.includes(s)).sort((a, b) => (a.name.startsWith(s) ? 0 : 1) - (b.name.startsWith(s) ? 0 : 1) || a.name.length - b.name.length).slice(0, 6)
        .map((r) => ({ key: `s:${r.name}`, title: tt(`${r.name}역`, r.name), sub: tt('서울', 'Seoul'), lines: lineText(r.lines), place: { lat: r.lat, lng: r.lng, name: r.name } }));
      return [...presets, ...sts].slice(0, 6);
    }

    // -------------------------------------------------------------- ② 집 고르기
    function showHome(prefill = '') {
      const n = steps.indexOf('home') + 1;
      const back = single || steps.indexOf('home') > 0;
      stepDir('home');
      dlg.dataset.step = 'home';
      const ph = tt('역, 동네, 장소, 주소로 찾기', 'Search by station, area, place or address');
      const popular = QUICK.map(([id]) => HOMES.find((x) => x.id === id)).filter(Boolean).map((h) => ({ title: presetShort(h), sub: tt(`서울 ${guOf(h.id)}`, guOf(h.id)), place: { lat: h.lat, lng: h.lng, name: presetShort(h) }, home: { id: h.id, lat: h.lat, lng: h.lng, name: presetShort(h), src: 'pick' } }));
      let pk = null;
      const top = [{ icon: 'nav', accent: true, title: tt('지금 위치를 집으로', 'Use my location as home'), run: async () => {
        pk.msg(tt('지금 위치를 찾고 있어요', 'Finding your location'));
        const p = await askPosition();
        if (gone) return;
        if (!p) { pk.msg(tt('위치를 받지 못했어요. 위에서 찾아 주세요.', 'Could not get your location. Search above.')); return; }
        pk.msg('');
        const preset = nearestHome(p);
        const st = await nearestStation(p, 3000);
        const name = preset ? presetShort(preset) : st ? st.name : null;
        setHome({ id: preset ? preset.id : 'custom', lat: p.lat, lng: p.lng, name, src: 'geo' },
          st ? tt(`지금 위치 · ${st.name}역 근처`, `Your location · near ${st.name}`) : tt('지금 위치', 'Your location'));
      } }];
      dlg.innerHTML = `<div class="onb-page onb-page-pick">
        <div class="onb-col">
          ${headHTML({ n, total, back })}
          <h1 id="onb-h" class="onb-h" tabindex="-1">${esc(tt('끝나고 어디로 돌아가세요?', 'Where are you heading after?'))}</h1>
          <p class="onb-lead">${esc(tt('집 동네를 알면 막차와 택시비를 바로 계산해요', 'With your home area we can work out the last train and taxi fare'))}</p>
          ${pickerHTML({ tt, esc, placeholder: ph, quickTop: top, quickTitle: tt('많이 고르는 동네', 'Popular areas'), quick: popular })}
          <div class="onb-foot onb-foot-quiet"><button type="button" class="onb-quiet" data-role="later">${esc(tt('나중에 정할게요', 'Decide later'))}</button></div>
        </div>
        ${sideHTML({ tt, esc, n, total })}
      </div>`;
      const backBtn = dlg.querySelector('.onb-col [data-role="back"]');
      if (backBtn) backBtn.addEventListener('click', () => { if (single) finish({ done: false }); else if (steps.includes('start')) showStart(); else showEvent(); });
      dlg.querySelector('[data-role="later"]').addEventListener('click', () => { clearHome(); patchForm({ homeLater: true, home: null, customHome: null }); afterHome(); }); // 미정은 미정으로(#757): 앞서 누른 핀을 남기지 않는다
      // 동네·역을 먼저, 그 뒤 전국 장소·주소(카카오, #375). 장소를 고르면 그 좌표 그대로 집으로 둔다(문 앞까지 귀가).
      pk = wirePicker(dlg.querySelector('.onb-page-pick'), { tt, esc, isGone: () => gone, local: (s) => localRows(s), quick: popular, quickTop: top,
        copy: { title: (name) => tt(`${name}${josaEul(name)} 집으로 정할까요?`, `Set ${name} as home?`), cta: tt('여기를 집으로', 'Set as home') },
        onConfirm: async (r) => {
          homeQuery = (dlg.querySelector('[data-pp="q"]') || {}).value || '';
          const h = r.home || { id: 'custom', lat: r.place.lat, lng: r.place.lng, name: r.place.name, src: 'search' };
          // 큰 칸에 쓸 짧은 이름(가까운 역 → 주소의 시·구). 긴 장소 이름은 작은 줄에만 둔다.
          if (!h.label) h.label = await placeLabel({ name: h.name, addr: r.addr, lat: h.lat, lng: h.lng }, nearestStation);
          if (gone) return;
          setHome(h, r.home && r.sub ? `${r.title} · ${r.sub}` : r.title);
        } });
      if (prefill) { const qi = dlg.querySelector('[data-pp="q"]'); if (qi) { qi.value = prefill; qi.dispatchEvent(new Event('input', { bubbles: true })); } }
      focusTitle();
    }
    function setHome(h, where) {
      chosenHome = h;   // 확인을 누를 때 저장한다(#757): 다시 고르기·나중에 정하기 뒤에 이 핀이 남지 않게
      showDone(where);
    }
    function commitHome() {
      const h = chosenHome;
      if (!h) return;
      saveHome(h);
      patchForm({ home: h.id && h.id !== 'custom' ? h.id : 'custom', customHome: h.id && h.id !== 'custom' ? null : { lat: h.lat, lng: h.lng, name: h.name || tt('현재 위치', 'Current location') }, homeLater: false });
    }

    // -------------------------------------------------------------- ③ 정했어요
    async function showDone(where) {
      const n = steps.indexOf('home') + 1 || total;
      const name = chosenHome.name || tt('지금 위치', 'Your location');
      const label = homeLabel(chosenHome) || name; // 큰 글씨·제목용 짧은 이름. 전체 이름은 아래 한 줄에
      stepDir('done');
      dlg.dataset.step = 'done';
      await loaded;
      if (gone) return;
      const f = getState().form || {};
      const daily = isNoShow(f);
      const ev = picked || (daily ? null : events.find((e) => e.id === f.event_id) || null);
      const a = ev && areas.find((x) => x.id === ev.area);
      const from = daily ? ((f.startPlace && f.startPlace.name) || tt('잠실', 'Jamsil')) : ev ? ((a && a.name && String(a.name).split(/[·,]/)[0].trim()) || (AREA_SHORT[ev.area] && AREA_SHORT[ev.area][getLang() === 'en' ? 1 : 0]) || venueOf(ev)) : tt('공연장', 'Venue');
      const startMin = daily ? Math.ceil(minOf(new Date().toISOString()) / 10) * 10 : hasTime(ev) ? minOf(ev.end) : null;
      const span = (f.duration_min || 180) + 20;
      dlg.innerHTML = `<div class="onb-page onb-page-done">
        <div class="onb-col">
          ${headHTML({ n, total, back: false })}
          <div class="onb-done">
            <img class="onb-malang" src="assets/mascot/malang-home.svg" alt="" width="64" height="64">
            <h1 id="onb-h" class="onb-h" tabindex="-1">${esc(tt(`집을 ${label}${josaRo(label)} 정했어요`, `${label} is home`))}</h1>
            <p class="onb-where">${ICO('pin')}<span title="${esc(where || name)}">${esc(where || name)}</span></p>
            <p class="onb-lead">${esc(tt('이제 공연 끝나고 막차까지 남은 시간을 알려 드릴게요', 'We will show how long you have until the last train'))}</p>
            <div class="scr-bp onb-pass">
              <div class="bp"><div class="bp-face">
                <div class="bp-top">
                  <div class="bp-head"><span class="bp-brand"><img src="assets/mark-ticket-sm.svg" alt="" width="28" height="20"><b>${esc(tt('N차로 탑승권', 'N-charo boarding pass'))}</b></span>
                    <span class="bp-date num">${esc(dateLabel((ev && ev.end) || new Date().toISOString()).replace(/[()]/g, ''))}</span></div>
                  <div class="bp-route">
                    <div class="bp-end bp-from"><b class="bp-big">${esc(from)}</b><span class="bp-sub"><span>${esc(daily ? tt('공연 없이', 'No show') : ev ? venueOf(ev) : '')}</span></span></div>
                    <div class="bp-mid"><span class="bp-line" aria-hidden="true"><i></i><img src="assets/mark-ticket-sm.svg" alt="" width="28" height="20"><i></i></span><span class="bp-dur num">${startMin == null ? '' : esc(spanText(Math.ceil((startMin + span) / 10) * 10 - startMin))}</span></div>
                    <div class="bp-end bp-to"><b class="bp-big">${esc(chosenHome.name ? label : tt('집', 'Home'))}</b><span class="bp-sub"><span>${esc(chosenHome.name && label !== chosenHome.name ? chosenHome.name : tt('집', 'Home'))}</span></span></div>
                  </div>
                </div>
                <div class="bp-stub"><dl class="bp-info">
                  <div><dt>${esc(daily ? tt('시작', 'Starts') : tt('공연 끝', 'Show ends'))}</dt><dd class="num">${startMin == null ? '—' : hhmm(startMin)}</dd></div>
                  <div><dt>${esc(tt('경유', 'Via'))}</dt><dd class="bp-ai">${esc(tt('AI와 정해요', 'Pick with AI'))}</dd></div>
                  <div data-role="pass-last" hidden><dt>${esc(tt('막차', 'Last train'))}</dt><dd class="num"></dd></div>
                </dl></div>
              </div></div>
            </div>
          </div>
          <div class="onb-foot">
            <button type="button" class="onb-btn1" data-role="go">${esc(tt('확인', 'Confirm'))}</button>
            <button type="button" class="onb-btn2" data-role="change">${esc(tt('다시 고르기', 'Choose again'))}</button>
          </div>
        </div>
      </div>`;
      const bigs = () => dlg.querySelectorAll('.onb-pass .bp-big');
      const fit = () => { if (!gone && dlg.dataset.step === 'done') fitBig(bigs()); };
      // 핵심 지역 밖 공연이면 큰 글씨를 공연장 대신 가까운 역 이름으로(#401). 공연장은 아래 작은 줄에 있다.
      if (!daily && ev && from === venueOf(ev) && typeof ev.lat === 'number') {
        nearestStation(ev, 1500).then((st) => {
          const big = st && st.name && dlg.querySelector('.onb-pass .bp-from .bp-big');
          if (big) { big.textContent = st.name; fit(); }
        }).catch(() => {});
      }
      // 자동으로 넘기지 않는다: 확인을 눌러야 다음 단계, 다시 고르기는 방금 찾던 글을 채운 채 집 찾기로 돌아간다
      dlg.querySelector('[data-role="go"]').addEventListener('click', () => { commitHome(); afterHome(); });
      dlg.querySelector('[data-role="change"]').addEventListener('click', () => { chosenHome = null; showHome(homeQuery); });
      fit();
      if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);
      if (window.ResizeObserver) new ResizeObserver(fit).observe(dlg.querySelector('.onb-pass'));
      focusTitle();
      // 막차: 공연장에서 가까운 역의 오늘 막차(값이 있을 때만)
      if (ev) eventDetail(ev).then((d) => {
        if (gone || dlg.dataset.step !== 'done' || !d || !d.last) return;
        const box = dlg.querySelector('[data-role="pass-last"]');
        if (!box) return;
        box.querySelector('dd').textContent = d.last.time;
        box.hidden = false;
      }).catch(() => {});
    }

    // -------------------------------------------------------------- ④ 취향 설문 (259:18, 충돌 259:333, PC 262:1571)
    function showTaste() {
      const n = steps.indexOf('taste') + 1;
      const back = single || n > 1;
      stepDir('taste');
      dlg.dataset.step = 'taste';
      const init = savedTaste() || {};
      const bars = Array.from({ length: total }, (_, i) => `<i class="${i < n ? 'on' : ''}"></i>`).join('');
      dlg.innerHTML = `<div class="onb-page onb-page-taste">
        <div class="onb-col">
          <div class="onb-head tt-head">
            ${back ? `<button type="button" class="onb-back" data-role="back" aria-label="${esc(tt('뒤로', 'Back'))}">${ICO('back', 24)}</button>` : `<span class="onb-brand"><img src="assets/logo-ticket.svg" alt="" width="36" height="24"><b>${esc(tt('N차로', 'N-charo'))}</b></span>`}
            <button type="button" class="tt-skip" data-role="skip">${esc(single ? tt('닫기', 'Close') : tt('건너뛰기', 'Skip'))}</button>
          </div>
          ${total > 1 ? `<div class="onb-bars" aria-hidden="true">${bars}</div>` : ''}
          <div class="tt-grid">
            <div class="tt-intro">
              <h1 id="onb-h" class="onb-h" tabindex="-1">${esc(tt('어떤 밤을 좋아하세요?', 'What kind of night do you like?'))}</h1>
              <p class="tt-lead">${esc(tt('고른 만큼 코스에 반영해요. 안 골라도 괜찮아요', 'We use what you pick. Skipping is fine'))}</p>
              <p class="tt-react" data-role="react" aria-live="polite"></p>
            </div>
            <form class="tt-card" data-role="survey">
              ${surveyHTML(init)}
              <div class="onb-foot tt-foot"><button type="submit" class="onb-btn1" data-role="submit">${esc(tt('이대로 추천받기', 'Recommend with these'))}</button></div>
            </form>
          </div>
        </div>
      </div>`;
      const form = dlg.querySelector('[data-role="survey"]');
      const react = () => {
        const t = readSurvey(form);
        const r = reactionText(t);
        const el = dlg.querySelector('[data-role="react"]');
        el.textContent = r.text;
        el.classList.toggle('warn', r.warn);
        form.querySelectorAll('.tt-tile').forEach((x) => x.classList.toggle('on', x.querySelector('input').checked));
      };
      const money = form.querySelector('[data-role="money"]');
      const moneyBox = form.querySelector('[data-role="money-box"]');
      const moneyHint = form.querySelector('[data-role="money-hint"]');
      const hintText = moneyHint.textContent;
      const showMoney = (focus) => {
        const custom = (form.querySelector('input[name="tt-budget"]:checked') || {}).value === 'custom';
        moneyBox.hidden = !custom;
        if (custom && focus) money.focus();
      };
      const checkMoney = (strict) => {
        const t = readSurvey(form);
        const bad = t.budgetBad && (strict || money.value);
        money.setAttribute('aria-invalid', bad ? 'true' : 'false');
        moneyHint.classList.toggle('bad', !!bad);
        moneyHint.textContent = bad ? (money.value ? tt('5,000원 단위로 5,000원부터 300,000원까지 입력해 주세요', 'Enter 5,000 to 300,000 won in steps of 5,000') : tt('금액을 입력해 주세요', 'Enter an amount')) : hintText;
        return !t.budgetBad;
      };
      form.addEventListener('click', (e) => {
        const more = e.target.closest('.tt-more');
        if (!more) return;
        const grid = more.closest('.tt-row');
        grid.querySelectorAll('.tt-folded').forEach((x) => x.classList.remove('tt-folded'));
        more.remove();
      });
      form.addEventListener('change', (e) => {
        if (e.target.name === 'tt-budget') showMoney(true);
        else settleSurvey(form, e.target);
        react();
        if (e.target.name === 'tt-budget') checkMoney(false);
      });
      money.addEventListener('beforeinput', (e) => { money.dataset.del = e.inputType === 'deleteContentBackward' && money.selectionStart === money.value.length ? '1' : ''; });
      money.addEventListener('input', () => {
        const stuck = money.dataset.del === '1' && !money.value.endsWith('원') ? true : false;
        formatMoneyInput(money, stuck);
        money.dataset.del = '';
        checkMoney(false);
        react();
      });
      const note = form.querySelector('[data-role="note"]');
      note.addEventListener('input', () => { form.querySelector('[data-role="count"]').textContent = `${note.value.length}/${NOTE_MAX}`; react(); });
      note.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) e.preventDefault(); });
      react();
      const backBtn = dlg.querySelector('[data-role="back"]');
      if (backBtn) backBtn.addEventListener('click', () => { if (single) finish({ done: false }); else if (steps.includes('home') && chosenHome) showDone(); else if (steps.includes('home')) showHome(); else showEvent(); });
      dlg.querySelector('[data-role="skip"]').addEventListener('click', () => { if (!single) skipTaste(); finish({ done: !single }); });
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (!checkMoney(true)) { money.focus(); return; }
        const btn = dlg.querySelector('[data-role="submit"]');
        btn.disabled = true; btn.classList.add('is-busy');
        const t = readSurvey(form);
        const res = await submitTaste(t);
        if (gone) return;
        patchForm(formPatch(res.taste));
        showRemember(res.taste, res.seeded);
      });
      focusTitle();
    }

    // -------------------------------------------------------------- ④-a 이렇게 기억해 둘게요 (259:495)
    function showRemember(t, seeded) {
      stepDir('remember');
      dlg.dataset.step = 'remember';
      dlg.innerHTML = `<div class="onb-page onb-page-remember">
        <div class="onb-col">
          <div class="tt-done">
            <img class="tt-yay" src="assets/mascot/malang-yay.svg" alt="" width="112" height="112" aria-hidden="true">
            <h1 id="onb-h" class="onb-h" tabindex="-1">${esc(seeded ? tt('취향을 반영했어요', 'Got your taste') : tt('취향을 기억해 둘게요', 'Saved your taste'))}</h1>
            <p class="onb-lead">${esc(seeded ? tt('다음 추천부터 후보를 고르고 순서를 정할 때 써요', 'From the next search it shapes the options and their order') : tt('예산과 이동은 조건에 넣었어요', 'Budget and getting around went into your conditions'))}</p>
            <section class="tt-mem" aria-labelledby="tt-mem-h">
              <h2 id="tt-mem-h">${esc(tt('이렇게 기억해 둘게요', 'What we will remember'))}</h2>
              <dl>${rememberRows(t).map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${icon('check', 18)}<span>${esc(v)}</span></dd></div>`).join('')}</dl>
            </section>
            <p class="tt-note">${esc(tt('메뉴의 내 취향 바꾸기에서 언제든 고칠 수 있어요', 'Change it any time from 내 취향 바꾸기 in the menu'))}</p>
          </div>
          <div class="onb-foot"><button type="button" class="onb-btn1" data-role="go">${esc(single ? tt('확인', 'Done') : tt('추천 보러 가기', 'See recommendations'))}</button></div>
        </div>
      </div>`;
      const stopYay = celebrate(dlg.querySelector('.tt-yay'));
      dlg.querySelector('[data-role="go"]').addEventListener('click', () => { stopYay(); finish({ done: true, taste: true }); });
      focusTitle();
    }

    if (steps[0] === 'event') showEvent(); else if (steps[0] === 'home') showHome(); else showTaste();
  });
}
