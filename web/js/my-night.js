// 내 예약 확인 27 B "오늘 밤 진행형" (Figma 350:2 · B1 353:41 목록 · B2 353:135 타임라인 · PC 354:198 · A3 352:230 QR 크게 · B4 353:303 빈 상태).
// 맨 위: 지금 어디에 언제까지(남은 시간 막대) · 다음 가게 · 막차. 아래: 끊기지 않는 세로 코스(확인 25 B 타임라인), 결제와 관리.
// 시각은 예약(서버 값)과 지금 시각으로만 셈한다. 가게 사이 걷는 시간은 /api/route 값이 오면 그 값, 오기 전에는 직선 거리로 어림한다.
import { openPlaceSheet, bookingSheetPkg } from './place-sheet.js';
import { courseName } from './course-name.js';
import { tt } from './i18n.js';
import { esc, hm, won, fmtDur, priceHTML, people, fixJosa, dayKey, euro } from './format.js';
import { ICON } from './ui.js';
import { api, goodRoute } from './api.js';
import { stageMap, frame, distM } from './stage.js';
import { routeArrows } from './route-arrows.js';
import { timelineHTML, homeMapOf, homeOptions, pickedIndex, terminalEnd } from './course-b.js';
import { sectionMarks, addMarks } from './mode-marks.js';
import { lineColor } from './line-color.js';
import { ordinal, startNameOf, departOf, homeArriveOf, shortPlace, courseDateOf } from './trip.js';
import { isCourseNight, whenText } from './date-pick.js';
import { lastTrainBlock, lastTrainAt, homePlanOf, dayText } from './my-ticket.js';
import { qrSvg } from './qr.js';
import { loadMove, canUndo } from './my-move.js';
import { attachDot, mountLocCtl, isNear } from './live-loc.js';
import { partnerPinHTML, dismissPin } from './partner-ads.js';
import { isRide, rideMin } from './ride-choice.js';
import { mountPerkPins, mountPerkFloat } from './route-perks.js';

const MIN = 60000;
const ms = (x) => (x ? new Date(x).getTime() : NaN);
const ok = Number.isFinite;
const isoOf = (t) => (ok(t) ? new Date(t).toISOString() : null);
const llOk = (s) => s && typeof s.lat === 'number' && typeof s.lng === 'number';
export const isLive = (b) => b.status === 'confirmed' || b.status === 'in_progress';

export const QR_ICON = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><path d="M14 14h2.5v2.5H14zM18 18h2M18 14v2M14 19v1"/></svg>';
const NAV = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 4 4 11l7 2 2 7z"/></svg>';
const BACK_ICO = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>';

// ------------------------------------------------------------------ 걷는 시간
const legCache = new Map(); // `${booking_id}|${k}` -> 분. k=0 은 출발지 -> 1차, k 는 (k-1)차 -> k차
const asked = new Set();
const legEnds = (b, k) => {
  const p = b.package || {};
  const s = (p.stops || []);
  return [k === 0 ? p.origin : s[k - 1], s[k]];
};
/** 출발지·가게 사이 이동 분. 지쿠 킥보드를 고른 구간(#710)이면 킥보드 분. */
export function legMin(b, k) {
  const w = walkMin(b, k);
  return b && isRide(b.booking_id, k) ? rideMin(w) : w;
}
/** 출발지·가게 사이 걷는 분. 경로 값이 오기 전에는 직선 거리 × 1.3 ÷ 분당 70m. */
export function walkMin(b, k) {
  const c = legCache.get(`${b.booking_id}|${k}`);
  if (ok(c)) return c;
  const [a, z] = legEnds(b, k);
  if (!llOk(a) || !llOk(z)) return 5;
  return Math.max(1, Math.round((distM(a, z) * 1.3) / 70));
}
/** 경로 API로 걷는 분을 한 번만 채운다. 값이 바뀌면 onDone(). */
export function refineLegs(b, onDone) {
  if (!b || asked.has(b.booking_id)) return;
  asked.add(b.booking_id);
  const n = (b.package.stops || []).length;
  const jobs = [];
  for (let k = 0; k < n; k += 1) {
    const [a, z] = legEnds(b, k);
    if (!llOk(a) || !llOk(z)) continue;
    jobs.push(api.route(b.package.area || 'jamsil', a, z, 'walk').then((r) => {
      if (r && ok(r.minutes)) { legCache.set(`${b.booking_id}|${k}`, Math.max(1, Math.round(r.minutes))); return true; }
      return false;
    }).catch(() => false));
  }
  Promise.all(jobs).then((xs) => { if (xs.some(Boolean)) onDone(); });
}

// ------------------------------------------------------------------ 오늘 밤 상태
/** 마지막 가게를 나설 시각: 고른 귀가 길 출발 → 막차 마감(binding) → home_plan. */
function lastLeave(b) {
  const p = b.package;
  const o = homeOptions(p)[pickedIndex(p, null)];
  const hp = homePlanOf(b) || {};
  return ms((o && o.depart_at) || (hp.binding && hp.binding.leave_by) || hp.leave_by || hp.depart);
}
/** 막차 시각(ms)과 이름 한 줄. 모르면 null. */
function trainOf(b) {
  const lt = lastTrainBlock(b);
  if (!lt || !lt.time) return lt && !lt.time ? { title: lt.title, set: true } : null;
  const hp = homePlanOf(b) || {};
  const at = ms((hp.binding && hp.binding.last_train_iso) || lastTrainAt(hp));
  return { title: lt.title.replace(/\s*막차$/, ''), time: lt.time, at };
}

/**
 * 지금 이 예약의 밤이 어디쯤인지. phase: before(출발 전) · go(k차로 걷는 중) · stay(k차에 있음) · home(집에 가는 중) · past(끝).
 * stops[k] = { s, at(도착 ms), out(나설 ms) }.
 */
export function nightOf(b, now = Date.now()) {
  const p = b.package || {};
  const raw = (p.stops || []).filter((s) => ok(ms(s.eta)));
  const t0 = ms(departOf(b));
  const stops = raw.map((s, i) => ({ s, i, at: ms(s.eta), out: NaN }));
  stops.forEach((x, i) => {
    const nx = stops[i + 1];
    x.out = nx ? nx.at - legMin(b, i + 1) * MIN : lastLeave(b);
    if (!ok(x.out) || x.out <= x.at) x.out = x.at + (nx ? Math.max(15, (nx.at - x.at) / MIN - 5) : 60) * MIN;
  });
  const last = stops[stops.length - 1];
  const end = ms(homeArriveOf(b)) || (trainOf(b) || {}).at || (last ? last.out + 60 * MIN : (ok(t0) ? t0 + 4 * 60 * MIN : NaN));
  const base = { t0, stops, end };
  if (b.status === 'cancelled' || b.status === 'completed') return { ...base, phase: 'past' };
  if (ok(end) && now >= end) return { ...base, phase: 'past' };
  if (!ok(t0) || now < t0) return { ...base, phase: 'before' };
  for (let k = 0; k < stops.length; k += 1) {
    const x = stops[k];
    const from = k ? stops[k - 1].out : t0;
    if (now < x.at) return { ...base, phase: 'go', k, from };
    if (now < x.out) return { ...base, phase: 'stay', k };
  }
  return { ...base, phase: 'home', from: last ? last.out : t0 };
}

/**
 * 지금 어느 일정인지(nightOf + 기록). 기록이 앞선다: 가게 QR 체크인(서버) > 이 기기에서 누른 도착·출발 > 시계 어림.
 * src: checkin | manual | clock. 출발 전에 누른 "출발했어요"는 left 에 -1 로 남는다.
 */
export function nightNow(b, now = Date.now()) {
  const m = nightOf(b, now);
  if (!isCourseNight(courseDateOf(b), now)) return { ...m, src: 'clock' }; // 예약한 날이 오기 전에는 이 기기에서 누른 도착·출발 기록을 따르지 않는다(#633)
  if (m.phase === 'past' || !m.stops.length) return { ...m, src: 'clock' };
  const st = loadMove(b.booking_id);
  const idx = (x) => (x.s.index != null ? x.s.index : x.i);
  const server = new Set((b.checkins || []).map((c) => c.stop_index));
  const reached = new Set([...server, ...st.arrived.map((a) => a.i)]);
  const left = new Set(st.left);
  const pos = m.stops.map((x, k) => (reached.has(idx(x)) ? k : -1)).filter((k) => k >= 0);
  const maxR = pos.length ? Math.max(...pos) : -1;
  if (maxR < 0) {
    if (left.has(-1)) return { ...m, phase: 'go', k: 0, from: Math.min(now, ok(m.t0) ? m.t0 : now), src: 'manual' };
    return { ...m, src: 'clock' };
  }
  const x = m.stops[maxR];
  if (left.has(idx(x))) {
    const k = maxR + 1;
    return k < m.stops.length ? { ...m, phase: 'go', k, from: x.out, src: 'manual' } : { ...m, phase: 'home', k: undefined, from: x.out, src: 'manual' };
  }
  return { ...m, phase: 'stay', k: maxR, src: server.has(idx(x)) ? 'checkin' : 'manual' };
}

/** GPS가 켜져 있고 다음 가게 80m 안이면 그 가게(위치 k). 출발 전·가는 중은 k번째, 머무는 중은 다음 가게. */
export function nearOf(m) {
  const k = m.phase === 'before' ? 0 : m.phase === 'go' ? m.k : m.phase === 'stay' ? m.k + 1 : -1;
  const x = k >= 0 ? m.stops[k] : null;
  return x && isNear(x.s) ? { k, x } : null;
}

const shopName = (x) => (x.s.pickup ? `${tt('픽업', 'Pickup')} ${x.s.name}` : `${ordinal(x.i)} ${x.s.name}`); // 픽업 정거장(#697)은 'N차'로 세지 않는다
const leftMin = (t, now) => Math.max(0, Math.round((t - now) / MIN));
const bar = (a, z, now) => (ok(a) && ok(z) && z > a ? Math.min(100, Math.max(0, ((now - a) / (z - a)) * 100)) : 0);
const isToday = (t, now) => ok(t) && dayKey(isoOf(t)) === dayKey(isoOf(now));
const startName = (b) => startNameOf({ event_id: b.event_id, area: b.package.area, venue: b.package.origin && b.package.origin.name });

/** "오늘 밤 · 잠실 2명" / "12월 27일 토 · 잠실 2명" */
export function nightTitle(b, now = Date.now()) {
  const t0 = ms(departOf(b));
  const day = isToday(t0, now) ? tt('오늘 밤', 'Tonight') : dayText(isoOf(t0));
  return [day, `${startName(b)} ${b.party_size ? people(b.party_size) : ''}`.trim()].filter(Boolean).join(' · ');
}

const kvRow = (k, v, right = '', cls = '') => `<div class="mn-kv${cls ? ` ${cls}` : ''}"><span class="mn-k">${esc(k)}</span><span class="mn-v">${esc(v)}</span>${right ? `<b class="mn-kv-r num">${esc(right)}</b>` : ''}</div>`;

/** 지금 칸(B1 353:49): 큰 두 줄 · 남은 시간 막대 · 다음 · 막차. */
export function nowHTML(b, m, now = Date.now()) {
  let l1 = '';
  let l2 = '';
  let meter = '';
  const meterHTML = (a, z, left, right) => `<div class="mn-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(bar(a, z, now))}" aria-label="${esc(tt('남은 시간', 'Time left'))}"><i style="width:${bar(a, z, now).toFixed(1)}%"></i></div>
    <p class="mn-meta num"><span>${esc(left)}</span><b>${esc(right)}</b></p>`;
  const st = m.stops;
  if (m.phase === 'before') {
    const left = leftMin(m.t0, now);
    if (isToday(m.t0, now)) { l1 = tt(`오늘 ${hm(isoOf(m.t0))} 출발까지`, `Leaving at ${hm(isoOf(m.t0))}`); l2 = left > 0 ? fmtDur(left) : tt('곧 출발해요', 'Leaving soon'); }
    else { l1 = dayText(isoOf(m.t0)); l2 = tt(`${hm(isoOf(m.t0))} 출발`, `Leave ${hm(isoOf(m.t0))}`); }
  } else if (m.phase === 'go') {
    const x = st[m.k];
    l1 = tt(`${shopName(x)}${euro(x.s.name)} 가는 중`, `Heading to ${shopName(x)}`);
    l2 = tt(`${hm(isoOf(x.at))} 도착`, `Arrive ${hm(isoOf(x.at))}`);
    meter = meterHTML(m.from, x.at, tt(`${hm(isoOf(m.from))} 출발`, `Left ${hm(isoOf(m.from))}`), tt(`${fmtDur(leftMin(x.at, now))} 남음`, `${fmtDur(leftMin(x.at, now))} left`));
  } else if (m.phase === 'stay') {
    const x = st[m.k];
    l1 = tt(`지금 ${shopName(x)}`, `Now at ${shopName(x)}`);
    l2 = tt(`${hm(isoOf(x.out))}까지`, `until ${hm(isoOf(x.out))}`);
    meter = meterHTML(x.at, x.out, tt(`${hm(isoOf(x.at))} 들어감`, `In at ${hm(isoOf(x.at))}`), tt(`${fmtDur(leftMin(x.out, now))} 남음`, `${fmtDur(leftMin(x.out, now))} left`));
  } else if (m.phase === 'home') {
    l1 = tt('집으로 가는 길', 'On the way home');
    l2 = tt(`${hm(isoOf(m.end))} 도착`, `Home ${hm(isoOf(m.end))}`);
    meter = meterHTML(m.from, m.end, tt(`${hm(isoOf(m.from))} 출발`, `Left ${hm(isoOf(m.from))}`), tt(`${fmtDur(leftMin(m.end, now))} 남음`, `${fmtDur(leftMin(m.end, now))} left`));
  } else if (m.phase === 'past') {
    if (b.status === 'cancelled') {
      l1 = tt('취소한 예약이에요', 'Booking cancelled');
      l2 = b.cancelled_at ? tt(`${dayText(b.cancelled_at)} ${hm(b.cancelled_at)} 취소`, `Cancelled ${dayText(b.cancelled_at)} ${hm(b.cancelled_at)}`) : '';
    } else {
      l1 = tt('일정이 끝났어요', 'Night finished');
      l2 = departOf(b) ? dayText(departOf(b)) : '';
    }
  }
  // 다음 가게
  const nk = m.phase === 'before' ? 0 : m.phase === 'go' ? m.k + 1 : m.phase === 'stay' ? m.k + 1 : -1;
  const nx = nk >= 0 ? st[nk] : null;
  const rows = [];
  if (nx) rows.push(kvRow(tt('다음', 'Next'), `${shopName(nx)} ${hm(isoOf(nx.at))} · ${isRide(b.booking_id, nk) ? tt(`킥보드로 ${fmtDur(legMin(b, nk))}`, `${fmtDur(legMin(b, nk))} by scooter`) : tt(`걸어서 ${fmtDur(legMin(b, nk))}`, `${fmtDur(legMin(b, nk))} walk`)}`));
  const tr = trainOf(b);
  if (tr && tr.set) rows.push(`<a class="mn-kv mn-kv-a" data-sethome href="#/start"><span class="mn-k">${esc(tt('막차', 'Last train'))}</span><span class="mn-v">${esc(tr.title)}</span>${ICON.chevR}</a>`);
  else if (tr && tr.time) rows.push(kvRow(tt('막차', 'Last train'), `${tr.title} ${tr.time}`, ok(tr.at) && tr.at > now ? tt(`${fmtDur(leftMin(tr.at, now))} 남음`, `${fmtDur(leftMin(tr.at, now))} left`) : ''));
  return `<div class="mn-now" data-mn-now="${esc(m.phase)}${m.k != null ? m.k : ''}">
    <p class="mn-big">${esc(l1)}<br><span class="num">${esc(l2)}</span></p>
    ${meter}
    ${rows.length ? `<div class="mn-kvs">${rows.join('')}</div>` : ''}
  </div>`;
}

// ------------------------------------------------------------------ 코스 타임라인 (확인 25 B)
/** 예약을 코스 모양(plan)으로 바꿔 확인 25 B 타임라인 하나로 그린다. 출발지는 탑승권과 같은 기준(공연 끝 · 공연장), 가게는 1차부터. */
function planOf(b, m) {
  const p = b.package;
  const startLabel = (p.origin && p.origin.name) || startName(b);
  const stops = [{ kind: 'anchor', order: 0, name: startLabel, depart: isoOf(m.t0), arrive: isoOf(m.t0), lat: p.origin && p.origin.lat, lng: p.origin && p.origin.lng }];
  const legs = [];
  m.stops.forEach((x, i) => {
    stops.push({ kind: 'alley', order: i + 1, name: shopName(x), biz: x.s.category || '', arrive: isoOf(x.at), depart: isoOf(x.out), lat: x.s.lat, lng: x.s.lng });
    legs.push({ from: i, to: i + 1, mode: isRide(b.booking_id, i) ? 'scooter' : 'walk', minutes: legMin(b, i) });
  });
  const h = p.home;
  const arr = homeArriveOf(b);
  if (h && ok(ms(arr))) stops.push({ kind: 'home', order: stops.length, name: h.name, arrive: arr, lat: h.lat, lng: h.lng });
  return { id: b.booking_id, event_id: b.event_id, mode: p.mode, area: p.area, origin: p.origin, stops, legs, home_plan: p.home_plan, home_choice: p.home_choice, ride_home: p.ride_home, exit_wave: p.exit_wave || null, price: null };
}

/** 지금 줄 아래: "지금" 한 줄(또는 근처 안내) + 넘기는 단추 + 되돌리기. */
function hereHTML(b, m, near) {
  const st = m.stops;
  let line = m.phase === 'before' ? tt('지금 · 출발 전', 'Now · before you leave') : m.phase === 'go' ? tt('지금 · 가는 중', 'Now · on the way') : m.src === 'checkin' ? tt('지금 · 가게에서 체크인했어요', 'Now · checked in by the shop') : tt('지금', 'Now');
  let btn = '';
  if (near) {
    line = tt(`${near.x.s.name} 근처예요 · 도착했어요?`, `Near ${near.x.s.name} · are you there?`);
    btn = `<button type="button" class="btn btn-primary mn-adv-b" data-where-adv="arrive" data-k="${near.k}">${esc(tt('도착했어요', "I'm here"))}</button>`;
  } else if (m.phase === 'before') btn = `<button type="button" class="btn btn-secondary mn-adv-b" data-where-adv="depart">${esc(tt('출발했어요', "I've left"))}</button>`;
  else if (m.phase === 'go') btn = `<button type="button" class="btn btn-primary mn-adv-b" data-where-adv="arrive" data-k="${m.k}">${esc(tt('도착했어요', "I'm here"))}</button>`;
  else if (m.phase === 'stay') btn = `<button type="button" class="btn btn-secondary mn-adv-b" data-where-adv="leave" data-k="${m.k}">${esc(st[m.k + 1] ? tt('다음 일정으로', 'Next stop') : tt('집으로 출발', 'Head home'))}</button>`;
  const undo = canUndo(b.booking_id) ? `<button type="button" class="mn-undo" data-where-undo>${esc(tt('되돌리기', 'Undo'))}</button>` : '';
  return `<p class="mn-here${near ? ' is-near' : ''}">${esc(line)}</p>${btn || undo ? `<div class="mn-adv">${btn}${undo}</div>` : ''}`;
}

/** 코스 타임라인 + 지금 위치(확인 25 B 위에). 지난 줄은 옅은 회색 실선, 지금 줄은 파란 표시와 "지금", 남은 줄은 그대로. */
export function courseHTML(b, m, { compact = false, near = null } = {}) {
  const parts = timelineHTML(planOf(b, m), null, { compact }).split(/(?=<li class="cb-r )/);
  const head = parts.shift();
  // 줄 번호: 0 = 출발 줄, 1.. = 가게 줄(data-place). 나머지(구간·귀가 줄)는 null.
  let n = -1;
  const rowK = parts.map((li) => (/^<li class="cb-r is-stop/.test(li) && (n < 0 || / data-place=/.test(li)) ? (n += 1) : null));
  const onDay = isCourseNight(courseDateOf(b)); // 예약한 날이 오기 전에는 "지금" 표시와 넘기는 단추를 두지 않는다(#633)
  const live = m.phase !== 'past' && onDay;
  const target = m.phase === 'before' ? 0 : (m.phase === 'go' || m.phase === 'stay') ? m.k + 1 : -1;
  const cur = target >= 0 && onDay ? rowK.indexOf(target) : -1;
  const lastShop = rowK.lastIndexOf(n);
  // 지난 줄: 지금 줄 앞(가는 중이면 바로 앞 구간 줄은 걷는 중이라 뺀다). 집에 가는 중이면 마지막 가게까지.
  const doneTo = !live ? -1 : cur >= 0 ? (m.phase === 'go' ? cur - 1 : cur) : m.phase === 'home' ? lastShop + 1 : -1;
  let seenStop = -1;
  const out = parts.map((li, i) => {
    const cls = i === cur ? ' is-now' : i < doneTo ? ' is-done' : '';
    let r = cls ? li.replace(/^<li class="cb-r ([^"]*)"/, (a, c) => `<li class="cb-r ${c}${cls}"`) : li;
    if (!compact) {
      let mapKey = '';
      if (rowK[i] === 0) { seenStop = 0; mapKey = 'origin'; }
      else if (rowK[i] != null && rowK[i] > 0) { seenStop = rowK[i]; mapKey = `stop:${rowK[i] - 1}`; }
      else if (/mk-home/.test(li)) mapKey = 'home';
      else if (seenStop >= 0 && seenStop < n && /^<li class="cb-r is-move/.test(li) && !/is-ride/.test(li)) mapKey = `leg:${seenStop}`;
      else if (seenStop >= n || /mk-(?:stn|xfer|off)|is-ride/.test(li)) mapKey = 'home-leg';
      if (mapKey) r = r.replace(/^<li /, `<li data-map-key="${esc(mapKey)}" `);
    }
    if (i === cur) r = r.replace(/<div class="cb-b">([\s\S]*?)<\/div>/, (a, body) => `<div class="cb-b">${body}${hereHTML(b, m, near)}</div>`);
    return r;
  });
  const tail = live && m.phase === 'home' && canUndo(b.booking_id) ? `<div class="mn-adv mn-adv-end"><button type="button" class="mn-undo" data-where-undo>${esc(tt('되돌리기', 'Undo'))}</button></div>` : '';
  return (head + out.join('')).replace(/ data-place="\d+"/g, '') + tail; // 내 예약에서는 가게 시트를 열지 않는다
}

// ------------------------------------------------------------------ 결제와 관리
const canCancel = (b) => b.status === 'confirmed' && !(b.checkins || []).length;
/** 취소 마감: 출발 시각(출발 전까지). */
export const cancelBy = (b) => departOf(b);

export function payHTML(b) {
  const pr = b.price || {};
  const n = b.party_size || 1;
  const per = ok(pr.per_person) ? pr.per_person : (ok(pr.package_total) ? Math.round(pr.package_total / n) : null);
  const list = ok(pr.list_total) && pr.list_total > 0 ? Math.round(pr.list_total / n) : null;
  const by = cancelBy(b);
  return `<section class="mn-sec" aria-labelledby="mn-pay-${esc(b.booking_id)}"><h2 class="mn-h" id="mn-pay-${esc(b.booking_id)}">${esc(tt('결제와 관리', 'Payment'))}</h2>
    <div class="mn-list">
      ${per != null ? `<div class="mn-li mn-li-pay"><span class="mn-li-l num">${esc(people(n))} · ${priceHTML({ list, pay: per, per: tt('1인', 'Each'), off: false })}</span><b class="mn-li-r num">${esc(won(pr.package_total))}</b></div>` : ''}
      <div class="mn-li"><span class="mn-li-l">${esc(tt('예약 번호', 'Booking no.'))}</span><b class="mn-li-r num mn-code">${esc(b.code)}</b></div>
      <button type="button" class="mn-li" data-mn-receipt="${esc(b.booking_id)}"><span class="mn-li-l">${esc(tt('영수증 보기', 'Receipt'))}</span>${ICON.chevR}</button>
      ${canCancel(b) ? `<button type="button" class="mn-li" data-cancel="${esc(b.booking_id)}"><span class="mn-li-l">${esc(tt('예약 취소·환불', 'Cancel and refund'))}</span>${by && ms(by) > Date.now() ? `<span class="mn-li-r num">${esc(tt(`${hm(by)} 출발 전까지`, `until ${hm(by)}`))}</span>` : ''}${ICON.chevR}</button>` : ''}
    </div></section>`;
}

/** 영수증 시트 본문. */
export function receiptHTML(b) {
  const pr = b.price || {};
  const r = (k, v) => `<div class="mn-rc"><dt>${esc(k)}</dt><dd class="num">${esc(v)}</dd></div>`;
  const day = courseDateOf(b);
  return `<dl class="mn-rcs">${[
    day ? r(tt('이용 날짜', 'Date'), whenText(day)) : '',
    b.paid_at ? r(tt('결제 시각', 'Paid at'), `${dayText(b.paid_at)} ${hm(b.paid_at)}`) : '',
    r(tt('예약 번호', 'Booking no.'), b.code),
    b.party_size ? r(tt('인원', 'People'), people(b.party_size)) : '',
    ok(pr.list_total) && pr.list_total > 0 ? r(tt('정가', 'List price'), won(pr.list_total)) : '',
    pr.saving ? r(tt('할인', 'Savings'), `−${won(pr.saving)}`) : '',
    ok(pr.package_total) ? r(tt('결제 금액', 'Paid'), won(pr.package_total)) : '',
    b.status === 'cancelled' && ok(pr.package_total) ? r(tt('환불', 'Refunded'), won(pr.package_total)) : '',
  ].join('')}</dl>`;
}

// ------------------------------------------------------------------ 화면
/** 주최 측 안내 한 줄(필요할 때만): 출발 배정 문장, 또는 오늘 밤 출발 전에 배정 전 안내. */
function noticeText(b, m, now) {
  if (m.phase !== 'before') return '';
  if (b.departure && b.departure.message) return fixJosa(b.departure.message);
  return isToday(m.t0, now) ? tt('출발 시각과 출구는 공연 끝나기 전에 주최 측이 정해 알려 드려요.', 'The organiser sets the exact time and exit before the show ends.') : '';
}

/** 오늘 밤 예약 상세: PC는 stage 배치(가운데 큰 지도 · 오른쪽 패널), 모바일은 기존 세로 흐름 + 하단 QR·길 안내 유지. */
export function nightHTML(b, { guide = '', warn = '', now = Date.now(), back = true, review = '' } = {}) {
  const m = nightNow(b, now);
  const note = noticeText(b, m, now);
  const live = isLive(b);
  const payBtn = b.status === 'pending_payment' && b.package && b.package.package_id
    ? `<a class="btn btn-primary mn-btn" href="#/book/${encodeURIComponent(b.package.package_id)}/pay/${encodeURIComponent(b.booking_id)}">${esc(tt('결제하기', 'Pay now'))}</a>`
    : '';
  const qrInline = live && b.qr ? `<button type="button" class="mn-qr-inline" data-mn-qr="${esc(b.booking_id)}" data-tour="my-qr" aria-label="${esc(tt('체크인 QR 크게 보기', 'Show large check-in QR'))}">
    <span class="mn-qr-thumb" data-qr="${esc(b.qr.url)}" aria-hidden="true"></span>
    <span class="mn-qr-info">
      <span class="mn-qr-k">${esc(tt('체크인 QR · 예약 번호', 'Check-in QR · Booking no.'))}</span>
      <b class="mn-qr-num num">${esc(b.code)}</b>
      <span class="mn-qr-cta"><span>${esc(tt('누르면 크게 보여요', 'Tap to enlarge'))}</span>${ICON.chevR}</span>
    </span>
  </button>` : '';
  const qrBtn = live && b.qr ? `<button type="button" class="btn btn-primary mn-btn mn-btn-qr" data-mn-qr="${esc(b.booking_id)}" data-tour="my-qr">${QR_ICON}${esc(tt('QR 보여 주기', 'Show QR'))}</button>` : '';
  const guideBtn = live && guide ? `<button type="button" class="btn btn-secondary mn-btn mn-btn-2" ${guide}>${NAV}${esc(tt('길 안내', 'Directions'))}</button>` : '';
  const actInner = `${payBtn}${qrBtn}${guideBtn}`;
  const btns = actInner ? `<div class="mn-btns">${actInner}</div>` : '';
  return `<div class="scr scr-my mn" data-id="${esc(b.booking_id)}">
    <div class="stage stage-my">
      <div class="stage-el mn-map" data-mn-map aria-label="${esc(tt('오늘 동선 지도', 'Map of tonight'))}"></div>
      <div class="mn-map-bar" data-mn-bar>
        <div class="mn-loc" data-mn-loc></div>
        <button type="button" class="mn-fit-btn" data-mn-fit hidden>${esc(tt('전체 동선 보기', 'Show full route'))}</button>
      </div>
    </div>
    <div class="panel mn-panel">
      <div class="mn-head">
        ${back ? `<a class="my-back" href="#/my">${BACK_ICO}<span>${esc(tt('내 예약 목록', 'My bookings'))}</span></a>` : ''}
        <h1 class="mn-title">${esc(tt('내 예약', 'My bookings'))}</h1>
      </div>
      <div class="mn-top">
        <h2 class="mn-h">${esc(nightTitle(b, now))}</h2>
        ${nowHTML(b, m, now)}
        ${note ? `<p class="mn-note">${esc(note)}</p>` : ''}
        ${warn}
        ${qrInline}
        ${btns}
        ${review ? `<div data-role="review" class="pz-review">${review}</div>` : ''}
      </div>
      <section class="mn-sec mn-course-sec" aria-labelledby="mn-course-h"><h2 class="mn-h" id="mn-course-h">${esc(tt('코스', 'Course'))}</h2>
        <div class="mn-course" data-mn-course>${courseHTML(b, m, { near: nearOf(m) })}</div></section>
      <div class="mn-pay-sec">${payHTML(b)}</div>
    </div>
  </div>`;
}

/** 다가오는 예약이 없을 때(지난 예약만 있음) 위 칸. */
export function noneHTML({ review = '' } = {}) {
  return `<div class="mn mn-none">
    <h1 class="mn-title">${esc(tt('내 예약', 'My bookings'))}</h1>
    <div class="mn-none-in"><p class="mn-none-h">${esc(tt('다가오는 예약이 없어요', 'Nothing booked ahead'))}</p>
      <a class="btn btn-primary mn-btn mn-none-go" href="#/start">${esc(tt('공연 고르고 코스 만들기', 'Pick a show and plan'))}</a></div>
    ${review ? `<div data-role="review" class="pz-review">${review}</div>` : ''}
  </div>`;
}

/** 다가오는 예약·지난 예약 한 줄씩. 누르면 그 밤의 코스와 결제가 펼쳐진다. */
export function rowsHTML(title, list, { now = Date.now() } = {}) {
  if (!list.length) return '';
  const row = (b) => {
    const m = nightOf(b, now);
    const pr = b.price || {};
    const day = dayText(departOf(b) || b.created_at);
    const what = b.status === 'cancelled' ? tt('취소됨', 'Cancelled') : b.status === 'pending_payment' ? tt('결제 전', 'Not paid') : (b.party_size ? people(b.party_size) : '');
    const money = ok(pr.package_total) ? `${won(pr.package_total)}${b.status === 'cancelled' ? tt(' 환불', ' refunded') : ''}` : '';
    const live = isLive(b) && m.phase !== 'past';
    const acts = [
      b.status === 'pending_payment' ? `<a class="btn btn-primary mn-btn" href="#/book/${encodeURIComponent(b.package.package_id)}/pay/${encodeURIComponent(b.booking_id)}">${esc(tt('결제하기', 'Pay now'))}</a>` : '',
      live && b.qr ? `<button type="button" class="btn btn-secondary mn-btn" data-mn-qr="${esc(b.booking_id)}">${QR_ICON}${esc(tt('QR 보여 주기', 'Show QR'))}</button>` : '',
    ].filter(Boolean).join('');
    return `<details class="mn-item"><summary class="mn-li"><span class="mn-d num">${esc(day)}</span><span class="mn-w">${esc([courseName(b.package) || startName(b), what].filter(Boolean).join(' · '))}</span><span class="mn-li-r num">${esc(money)}</span>${ICON.chevR}</summary>
      <div class="mn-more">${m.stops.length ? `<div class="mn-course">${courseHTML(b, m, { compact: true })}</div>` : ''}${acts ? `<div class="mn-btns mn-btns-in">${acts}</div>` : ''}${payHTML(b)}</div></details>`;
  };
  const id = title === 'up' ? 'mn-up-h' : 'mn-past-h';
  const name = title === 'up' ? tt('다가오는 예약', 'Upcoming') : tt('지난 예약', 'Past');
  return `<section class="mn-sec mn-rows" aria-labelledby="${id}"><h2 class="mn-h" id="${id}">${esc(name)}</h2><div class="mn-list">${list.map(row).join('')}</div></section>`;
}

// ------------------------------------------------------------------ 빈 상태 (B4 353:303 개선)
export function emptyHTML() {
  const step = (k, v, last) => `<li class="mn-st${last ? ' is-last' : ''}"><i aria-hidden="true"></i><b>${esc(k)}</b><span>${esc(v)}</span></li>`;
  return `<div class="mn mn-empty">
    <h1 class="mn-title">${esc(tt('내 예약', 'My bookings'))}</h1>
    <div class="mn-e-grid">
      <div class="mn-e-main">
        <h2 class="mn-e-h">${esc(tt('예약한 밤이 아직 없어요', 'No nights booked yet'))}</h2>
        <p class="mn-e-p">${esc(tt('공연을 고르면 끝난 뒤 들를 가게와 막차까지 한 번에 짜 드려요.', 'Pick a show and we plan the stops after it, up to the last train.'))}</p>
        <ol class="mn-steps" aria-label="${esc(tt('예약하면 이렇게 진행돼요', 'How the night goes'))}">
          ${step(tt('공연 끝', 'Show ends'), tt('공연장 앞에서 출발', 'Leave from the venue'))}
          ${step(tt('1차·2차', 'Stops'), tt('자리 잡아 둔 가게', 'Seats held for you'))}
          ${step(tt('막차까지', 'Last train'), tt('30분 전에 알려 드려요', 'Alert 30 min before'), true)}
        </ol>
        <a class="btn btn-primary mn-btn mn-e-go" href="#/start">${esc(tt('공연 고르고 코스 만들기', 'Pick a show and plan'))}</a>
      </div>
      <section class="mn-soon" data-role="soon" aria-labelledby="mn-soon-h" hidden><h2 class="mn-h" id="mn-soon-h">${esc(tt('곧 있는 공연', 'Coming up'))}</h2><div class="mn-list" data-role="soon-list"></div></section>
    </div>
  </div>`;
}

/** 곧 있는 공연 3개(지금 이후 끝나는 공연, 끝나는 순). 없으면 빈 배열. */
export function soonEvents(events, now = Date.now()) {
  const seen = new Set();
  return (events || []).filter((e) => e && e.id && ok(ms(e.end)) && ms(e.end) > now && !seen.has(e.id) && seen.add(e.id))
    .sort((a, z) => ms(a.end) - ms(z.end)).slice(0, 3);
}
export function soonRowsHTML(list) {
  return list.map((e) => {
    const venue = String(e.venue_name || e.venue || e.hall || '').replace(/\([^)]*\)/g, '').trim();
    return `<div class="mn-li mn-ev"><span class="mn-ev-t num"><span class="mn-d">${esc(dayText(e.end))}</span><span class="mn-ev-v">${esc(venue)}</span><span class="mn-ev-e">${esc(tt(`${hm(e.end)} 끝`, `ends ${hm(e.end)}`))}</span></span>
      <button type="button" class="mn-ev-go" data-mn-event="${esc(e.id)}" aria-label="${esc(tt(`${venue} 공연으로 코스 만들기`, `Plan for ${venue}`))}">${esc(tt('코스 만들기', 'Plan'))}</button></div>`;
  }).join('');
}

// ------------------------------------------------------------------ QR 크게 (A3 352:230)
let wake = null;
/** 큰 QR 모달. PC는 화면 가운데 떠서 Esc·바깥 클릭·닫기로 닫히고, 모바일은 전체 화면으로 보여 준다. */
export function openBigQr(b, { guide = '' } = {}) {
  if (!b || !b.qr) return null;
  const m = nightNow(b);
  const here = m.phase === 'stay' ? m.stops[m.k] : m.phase === 'go' ? m.stops[m.k] : m.stops[0];
  const nx = m.phase === 'stay' ? m.stops[m.k + 1] : m.phase === 'go' ? m.stops[m.k + 1] : m.stops[1];
  let dlg = document.querySelector('dialog.mn-qr');
  if (!dlg) {
    dlg = document.createElement('dialog');
    dlg.className = 'mn-qr';
    document.body.appendChild(dlg);
    dlg.addEventListener('close', () => { document.documentElement.style.overflow = ''; if (wake) { wake.release().catch(() => {}); wake = null; } });
    dlg.addEventListener('click', (e) => {
      if (e.target === dlg || (e.target.closest && e.target.closest('[data-qr-close]'))) dlg.close();
    });
    dlg.addEventListener('keydown', (e) => { if (e.key === 'Escape' && dlg.open) { e.preventDefault(); dlg.close(); } });
  }
  dlg.setAttribute('aria-labelledby', 'mn-qr-h');
  dlg.innerHTML = `<div class="mn-qr-card">
    <div class="mn-qr-top"><button type="button" class="mn-qr-x" data-qr-close aria-label="${esc(tt('닫기', 'Close'))}">${ICON.close}</button></div>
    <div class="mn-qr-body">
      <h2 class="mn-qr-h" id="mn-qr-h">${esc(here ? tt(`${here.s.name}에서 보여 주세요`, `Show this at ${here.s.name}`) : tt('가게에서 보여 주세요', 'Show this at the shop'))}</h2>
      <p class="mn-qr-p">${esc(tt(`직원이 찍으면 ${people(b.party_size || 1)}이 함께 체크인돼요`, `One scan checks in all ${b.party_size || 1}`))}</p>
      <div class="mn-qr-img" data-big-qr></div>
      <p class="mn-qr-code num">${esc(b.code)}</p>
      <p class="mn-qr-p">${esc(tt('스캔이 안 되면 화면 밝기를 가장 밝게 올려 주세요', 'If it will not scan, turn the screen brightness all the way up'))}</p>
    </div>
    ${nx ? `<div class="mn-qr-next"><p class="num">${esc(tt(`다음 ${shopName(nx)} ${hm(isoOf(nx.at))}`, `Next ${shopName(nx)} ${hm(isoOf(nx.at))}`))}</p>${guide ? `<button type="button" class="btn btn-secondary mn-btn mn-btn-2" data-qr-close ${guide}>${NAV}${esc(tt('길 안내', 'Directions'))}</button>` : ''}</div>` : ''}
  </div>`;
  qrSvg(b.qr.url, tt('체크인 QR', 'Check-in QR')).then((svg) => { const el = dlg.querySelector('[data-big-qr]'); if (el) el.innerHTML = svg; })
    .catch(() => { const el = dlg.querySelector('[data-big-qr]'); if (el) el.innerHTML = `<p class="mn-qr-p">${esc(tt('QR을 그리지 못했어요. 예약 번호를 알려 주세요.', 'Could not draw the QR. Read out the booking number.'))}</p>`; });
  if (!dlg.open) { dlg.showModal(); document.documentElement.style.overflow = 'hidden'; }
  try { if (navigator.wakeLock && !wake) navigator.wakeLock.request('screen').then((w) => { wake = w; }).catch(() => {}); } catch (_) { /* 지원 안 함 */ }
  return dlg;
}
export const closeBigQr = () => { const d = document.querySelector('dialog.mn-qr'); if (d && d.open) d.close(); };

// ------------------------------------------------------------------ PC 지도: 코스 전체 동선 · 지금 가게 강조 · 귀가 구간 · 타임라인 연동
const FAR_KM = 15;
const kmBetween = (a, b) => Math.hypot((a[0] - b[0]) * 111, (a[1] - b[1]) * 88.2);
const reducedMotion = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);

/**
 * 예약에서 지도에 표시할 지점·구간·지금 강조 대상을 계산하는 순수 함수(단위 테스트 가능).
 * 반환: { origin, stops, home, legs, homeSections, homePts, allPts, focusPts, nowKey }
 */
export function nightMapModel(b, now = Date.now()) {
  const p = (b && b.package) || {};
  const m = nightNow(b, now);
  const o = llOk(p.origin) ? { lat: p.origin.lat, lng: p.origin.lng, name: shortPlace(p.origin.name) || startName(b) } : null;
  const stops = (p.stops || []).filter(llOk).map((s, i) => {
    const isNow = (m.phase === 'stay' || m.phase === 'go') && m.k === i;
    const isDone = m.phase === 'past' || m.phase === 'home' || ((m.phase === 'stay' || m.phase === 'go') && i < m.k);
    return { k: i, lat: s.lat, lng: s.lng, name: s.name, label: s.pickup ? `${tt('픽업', 'Pickup')} ${s.name}` : `${ordinal(i)} ${s.name}`, pickup: !!s.pickup, isNow, isDone };
  });
  const legs = [];
  if (o && stops[0]) legs.push({ key: 'leg:0', from: o, to: stops[0], pts: [[o.lat, o.lng], [stops[0].lat, stops[0].lng]] });
  for (let k = 0; k < stops.length - 1; k += 1) {
    legs.push({ key: `leg:${k + 1}`, from: stops[k], to: stops[k + 1], pts: [[stops[k].lat, stops[k].lng], [stops[k + 1].lat, stops[k + 1].lng]] });
  }
  const hm0 = homeMapOf(p, null);
  const homeSections = [];
  const homePts = [];
  const te = terminalEnd(p); // 지방 집(#750): 귀가 끝은 집이 아니라 방면 터미널(서울역 등)
  let home = te ? { lat: te.lat, lng: te.lng, name: te.name, terminal: true }
    : llOk(p.home) ? { lat: p.home.lat, lng: p.home.lng, name: p.home.name || tt('집', 'Home') } : null;
  const lastShop = stops[stops.length - 1] || null;
  if (hm0 && Array.isArray(hm0.sections)) {
    const secs = hm0.sections;
    secs.forEach((sec, idx) => {
      let path = Array.isArray(sec.path) && sec.path.length >= 2 ? sec.path : null;
      let follow = false;
      if (!path && sec.mode === 'walk' && idx < secs.length - 1) {
        const prev = secs[idx - 1];
        const next = secs[idx + 1];
        const a = idx === 0 ? (lastShop ? [lastShop.lat, lastShop.lng] : null) : prev && Array.isArray(prev.path) && prev.path.length >= 2 ? prev.path[prev.path.length - 1] : null;
        const z = next && Array.isArray(next.path) && next.path.length >= 2 ? next.path[0] : null;
        if (a && z) { path = [a, z]; follow = true; }
      }
      if (!path) return;
      homeSections.push({ sec, path, follow, color: sec.mode === 'walk' ? '#1f5bff' : sec.mode === 'taxi' || sec.mode === 'car' ? '#111827' : lineColor(sec) });
      path.forEach((pt) => homePts.push(pt));
    });
    if (!home && homePts.length) {
      const end = homePts[homePts.length - 1];
      home = { lat: end[0], lng: end[1], name: (p.home && p.home.name) || tt('집', 'Home') };
    }
    const lastSec = homeSections[homeSections.length - 1];
    if (lastSec && lastSec.sec.mode !== 'taxi' && lastSec.sec.mode !== 'car' && home) {
      const end = lastSec.path[lastSec.path.length - 1];
      if (Math.hypot(end[0] - home.lat, (end[1] - home.lng) * 0.8) > 0.0003) {
        homeSections.push({ sec: { mode: 'walk' }, path: [end, [home.lat, home.lng]], follow: false, color: '#1f5bff' });
      }
    }
  }
  if (home) homePts.push([home.lat, home.lng]);
  const coursePts = [...(o ? [[o.lat, o.lng]] : []), ...stops.map((s) => [s.lat, s.lng])];
  const allPts = [...coursePts, ...homePts];
  const ref = o ? [o.lat, o.lng] : coursePts[0] || null;
  const farHome = !!(ref && home && kmBetween(ref, [home.lat, home.lng]) > FAR_KM);
  const firstHomeStn = hm0 && hm0.label && Array.isArray(hm0.label.ll) ? hm0.label.ll : null;
  const focusPts = farHome ? [...coursePts, ...(firstHomeStn ? [firstHomeStn] : [])] : allPts;
  const nowKey = m.phase === 'before' ? 'origin' : (m.phase === 'stay' || m.phase === 'go') ? `stop:${m.k}` : m.phase === 'home' ? 'home-leg' : '';
  return { m, origin: o, stops, home, legs, hm0, homeSections, homePts, coursePts, allPts, focusPts, farHome, nowKey };
}

/**
 * 타임라인 줄 클릭 → 지도 이동·강조, 지도 핀 클릭 → 타임라인 해당 줄 스크롤·강조를 묶는다(단위 테스트 가능).
 * 반환: { onPinClick(key), setRowFocus(key), dispose() }
 */
export function bindTimelineMapSync(root, mapCtl) {
  if (!root || !mapCtl) return { onPinClick() {}, setRowFocus() {}, dispose() {} };
  const clearRowFocus = () => {
    root.querySelectorAll('.cb-r.is-focus').forEach((el) => el.classList.remove('is-focus'));
  };
  const setRowFocus = (key, { scroll = false } = {}) => {
    clearRowFocus();
    if (!key) return null;
    const row = root.querySelector(`[data-mn-course] .cb-r[data-map-key="${key}"]`);
    if (row) {
      row.classList.add('is-focus');
      if (scroll && typeof row.scrollIntoView === 'function') {
        row.scrollIntoView({ behavior: reducedMotion() ? 'auto' : 'smooth', block: 'center' });
      }
    }
    return row;
  };
  const onClick = (e) => {
    if (e.target && e.target.closest && e.target.closest('button, a, input, summary')) return;
    const row = e.target && e.target.closest ? e.target.closest('[data-mn-course] .cb-r[data-map-key]') : null;
    if (!row) return;
    const key = row.dataset.mapKey;
    if (!key) return;
    setRowFocus(key, { scroll: false });
    mapCtl.focus(key);
  };
  root.addEventListener('click', onClick);
  const onPinClick = (key) => {
    mapCtl.focus(key);
    setRowFocus(key, { scroll: true });
  };
  return {
    onPinClick,
    setRowFocus,
    clearRowFocus,
    dispose: () => { root.removeEventListener('click', onClick); },
  };
}

export function mountNightMap(root, b, { now = Date.now() } = {}) {
  const el = root.querySelector('[data-mn-map]');
  const ctl = root.querySelector('[data-mn-loc]');
  const bar = root.querySelector('[data-mn-bar]');
  const fitBtn = root.querySelector('[data-mn-fit]');
  const scr = root.querySelector('.scr-my');
  if (!el || !window.matchMedia('(min-width: 1024px)').matches) { if (ctl) ctl.hidden = true; return () => {}; }
  const model = nightMapModel(b, now);
  if (model.coursePts.length < 2 && model.allPts.length < 2) {
    if (scr) scr.classList.add('no-map');
    if (ctl) ctl.hidden = true;
    return () => {};
  }
  const map = stageMap(el, { zoom: 15 });
  const L = window.L;
  if (!map || !L) {
    if (scr) scr.classList.add('no-map');
    if (ctl) ctl.hidden = true;
    return () => {};
  }
  if (bar && L.DomEvent && L.DomEvent.disableClickPropagation) L.DomEvent.disableClickPropagation(bar);
  const p = b.package || {};
  const perkPins = mountPerkPins(map, b); // 지쿠·배라 말풍선(#720)
  const perkFloat = mountPerkFloat(el.parentElement, b); // 지쿠 제안을 지도 위에 띄워 묻는다(패널 아래까지 내려야 보이던 것)
  const dot = attachDot(map, { pin: () => partnerPinHTML(p), onPinClose: dismissPin }); // 내 위치(누른 뒤에만): 파란 점 + 정확도 원 + 점 위 작은 제휴 광고(#645)
  const onDay = isCourseNight(courseDateOf(b)); // 내 위치는 예약한 날에만(#633)
  if (!onDay && ctl) ctl.hidden = true;
  const loc = onDay ? mountLocCtl(ctl, map) : () => {};
  let alive = true;
  const PAD = { top: 64, under: 84, side: 76, maxZoom: 16 };
  const markers = new Map(); // key -> { marker, ll, baseZ }
  const legPolys = new Map(); // leg:k -> { halo, line, pts }
  let activeKey = '';
  let sync = null;
  let lblTimer = 0;

  /** 지도 라벨이 오른쪽 가장자리를 넘으면 왼쪽으로 돌리고, 우선순위 낮은 겹침 라벨은 숨긴다(지금·선택 라벨은 항상 표시). */
  const layoutLabels = () => {
    if (!alive || !map || !map._loaded || !map._mapPane) return;
    const size = map.getSize();
    const W = size.x;
    const H = size.y;
    const taken = [];
    const hit = (a, b) => a.x < b.x + b.w + 4 && a.x + a.w + 4 > b.x && a.y < b.y + b.h + 4 && a.y + a.h + 4 > b.y;
    const list = [...markers.entries()].map(([key, rec]) => {
      const rootEl = rec.marker.getElement && rec.marker.getElement();
      const pin = rootEl ? rootEl.querySelector('.mn-pin') : null;
      const lbl = pin ? pin.querySelector('.mn-pin-lbl') : null;
      const prio = key === activeKey ? 3 : pin && pin.classList.contains('is-now') ? 2 : key === 'home' ? 1 : 0;
      return { key, rec, pin, lbl, prio, c: map.latLngToContainerPoint(rec.ll) };
    }).sort((a, b) => b.prio - a.prio);
    // 핀 점 자체를 먼저 차지된 영역으로 등록
    list.forEach((x) => taken.push({ x: x.c.x - 20, y: x.c.y - 20, w: 40, h: 40 }));
    list.forEach((x) => {
      if (!x.lbl) return;
      x.lbl.classList.remove('is-hide', 'is-left');
      const lw = x.lbl.offsetWidth || 100;
      const lh = x.lbl.offsetHeight || 30;
      const rightRect = { x: x.c.x + 24, y: x.c.y - lh / 2, w: lw, h: lh };
      const leftRect = { x: x.c.x - 24 - lw, y: x.c.y - lh / 2, w: lw, h: lh };
      const fits = (r) => r.x >= 8 && r.x + r.w <= W - 12 && r.y >= 8 && r.y + r.h <= H - 44;
      const clear = (r) => !taken.some((q) => hit(r, q));
      if (fits(rightRect) && clear(rightRect)) {
        taken.push(rightRect);
      } else if (fits(leftRect) && clear(leftRect)) {
        x.lbl.classList.add('is-left');
        taken.push(leftRect);
      } else if (x.prio >= 2) {
        // 지금/선택 라벨은 겹쳐도 화면 안에 들어가는 쪽으로 반드시 표시
        if (!fits(rightRect) && fits(leftRect)) { x.lbl.classList.add('is-left'); taken.push(leftRect); }
        else taken.push(rightRect);
      } else if (fits(leftRect) && !fits(rightRect)) {
        x.lbl.classList.add('is-hide');
      } else {
        x.lbl.classList.add('is-hide');
      }
    });
  };

  const pinMarkup = ({ cls, badge, label }) => `<span class="mn-pin ${cls}"><span class="mn-pin-dot">${badge}</span>${label ? `<span class="mn-pin-lbl">${esc(label)}</span>` : ''}</span>`;
  const addPin = (key, ll, { cls, badge, label, z = 1000 }) => {
    const mk = L.marker(ll, {
      icon: L.divIcon({ className: 'mn-pin-wrap', html: pinMarkup({ cls, badge, label }), iconSize: [40, 40], iconAnchor: [20, 20] }),
      interactive: true,
      keyboard: true,
      zIndexOffset: z,
    }).addTo(map);
    mk.on('click', () => { if (sync) sync.onPinClick(key); });
    markers.set(key, { marker: mk, ll, baseZ: z });
    return mk;
  };

  if (model.origin) {
    const isNow = model.m.phase === 'before';
    addPin('origin', [model.origin.lat, model.origin.lng], {
      cls: `is-origin${isNow ? ' is-now' : ''}`,
      badge: esc(tt('출', 'S')),
      label: `${isNow ? tt('출발 · ', 'Start · ') : ''}${model.origin.name}`,
      z: isNow ? 1400 : 900,
    });
  }
  model.stops.forEach((s) => {
    const prefix = s.isNow ? (model.m.phase === 'go' ? tt('가는 중 · ', 'Next · ') : tt('지금 · ', 'Now · ')) : '';
    addPin(`stop:${s.k}`, [s.lat, s.lng], {
      cls: `is-stop${s.isNow ? ' is-now' : s.isDone ? ' is-done' : ''}`,
      badge: s.pickup ? 'P' : String(s.k + 1), // 픽업 정거장(#697)
      label: `${prefix}${s.label}`,
      z: s.isNow ? 1500 : 1000 + s.k,
    });
  });

  // 걷는 구간: 직선 초기 표시 후 실제 보행 경로(/api/route)로 교체
  const walkLayer = L.layerGroup().addTo(map);
  model.legs.forEach((lg) => {
    const halo = L.polyline(lg.pts, { className: 'rt-halo', color: '#fff', weight: 10, opacity: 0.9, interactive: false }).addTo(walkLayer);
    const line = L.polyline(lg.pts, { className: 'rt', color: '#1f5bff', weight: 5, opacity: 0.75, interactive: false }).addTo(walkLayer);
    const rec = { halo, line, pts: lg.pts };
    legPolys.set(lg.key, rec);
    // 서버가 직선 근사(approximate·fallback)로 답하면 그 선은 쓰지 않고 4·12·30초 뒤 다시 묻는다(map.js 와 같은 방식, #710).
    // 임시 지역 보행망을 아직 받는 중이거나 외부 라우터가 잠깐 실패한 때다. 끝내 못 받으면 처음 그린 직선이 남는다.
    const area = p.area || 'jamsil';
    const apply = (r) => {
      if (!alive || !map._mapPane || !goodRoute(r)) return;
      rec.pts = r.line;
      halo.setLatLngs(r.line);
      line.setLatLngs(r.line);
      line.setStyle({ opacity: 1 });
      arrows.update();
    };
    api.route(area, lg.from, lg.to, 'walk').then((r) => {
      if (goodRoute(r)) return apply(r);
      if (!alive) return null;
      return api.routeRetry(area, lg.from, lg.to, 'walk', { alive: () => alive && !!map._mapPane }).then(apply);
    }).catch(() => {});
  });
  const arrows = routeArrows(map, () => [...legPolys.values()].map((x) => ({ pts: x.pts, gap: 110 })), {
    avoid: () => model.coursePts,
  });

  // 귀가 구간: 고른 귀가 선택지의 탄 구간을 노선 색 실선으로, 갈아타는 자리에 탈것 표지 + 집 핀
  const homeLayer = L.layerGroup().addTo(map);
  const homePolys = [];
  if (model.hm0) {
    model.homeSections.forEach((item) => {
      const style = { interactive: false, lineCap: 'round', lineJoin: 'round' };
      const halo = L.polyline(item.path, { ...style, color: '#fff', weight: 9, opacity: 0.95 }).addTo(homeLayer);
      const line = L.polyline(item.path, { ...style, color: item.color, weight: item.sec.mode === 'walk' ? 4.5 : 6, opacity: 1 }).addTo(homeLayer);
      homePolys.push({ halo, line, baseW: item.sec.mode === 'walk' ? 4.5 : 6 });
      if (item.follow) {
        const [a, z] = [item.path[0], item.path[item.path.length - 1]];
        const meters = Math.hypot(a[0] - z[0], (a[1] - z[1]) * 0.8) * 111000;
        if (meters >= 60 && meters <= 5500) {
          const from = { lat: a[0], lng: a[1] };
          const to = { lat: z[0], lng: z[1] };
          const apply = (r) => {
            if (!alive || !map._mapPane || !goodRoute(r)) return;
            halo.setLatLngs(r.line);
            line.setLatLngs(r.line);
          };
          api.route('auto', from, to, 'walk').then((r) => {
            if (goodRoute(r)) return apply(r);
            if (!alive) return null;
            return api.routeRetry('auto', from, to, 'walk', { alive: () => alive && !!map._mapPane }).then(apply);
          }).catch(() => {});
        }
      }
    });
    const taxi = model.hm0.sections.some((x) => x.mode === 'taxi' || x.mode === 'car');
    if (!taxi) {
      try { addMarks(L, map, homeLayer, sectionMarks(model.hm0.sections, { home: false }), { avoid: model.stops.map((s) => [s.lat, s.lng]) }); } catch (_) { /* 표지 없이 */ }
    }
  }
  if (model.home) {
    addPin('home', [model.home.lat, model.home.lng], {
      cls: 'is-home',
      badge: model.home.terminal ? ICON.train : ICON.home,
      label: model.home.terminal ? model.home.name : tt('집', 'Home'),
      z: 950,
    });
  }

  const clearMapFocus = () => {
    markers.forEach(({ marker, baseZ }) => {
      const elPin = marker.getElement && marker.getElement();
      if (elPin) elPin.querySelector('.mn-pin')?.classList.remove('is-focus');
      marker.setZIndexOffset(baseZ);
    });
    legPolys.forEach(({ halo, line }) => {
      halo.setStyle({ weight: 10 });
      line.setStyle({ weight: 5, opacity: 1 });
    });
    homePolys.forEach(({ halo, line, baseW }) => {
      halo.setStyle({ weight: 9 });
      line.setStyle({ weight: baseW });
    });
    activeKey = '';
  };

  const scheduleLabels = (delay = 120) => { clearTimeout(lblTimer); lblTimer = setTimeout(layoutLabels, delay); };
  // 가게 줄·핀을 누르면 그 가게 정보(이름·가격·도착·다음 곳·리뷰 링크)를 지도 오른쪽 위에 띄운다
  let placeHost = null;
  const closePlace = () => { if (placeHost) placeHost.innerHTML = ''; };
  const showPlace = (key) => {
    const m = /^stop:(\d+)$/.exec(key || '');
    if (!m) { closePlace(); return; }
    const k = Number(m[1]);
    const pk = bookingSheetPkg(b);   // 예약 가게 → 시트 모양(도착·머묾·다음 곳·가격·리뷰, 12-19: 이름만 나오던 것)
    const list = pk.stops;
    const stop = list[k];
    if (!stop) { closePlace(); return; }
    if (!placeHost) { placeHost = document.createElement('div'); placeHost.className = 'pk-place-host mn-place-host'; el.parentElement.appendChild(placeHost); }
    openPlaceSheet(stop, { anchor: placeHost, pkg: pk, idx: 0, party: b.party_size || 1, pick: false, onNext: () => { const nk = `stop:${(k + 1) % list.length}`; focus(nk); if (sync) sync.setRowFocus(nk, { scroll: true }); } });
  };
  const focus = (key) => {
    clearMapFocus();
    activeKey = key;
    if (fitBtn) fitBtn.hidden = false;
    showPlace(key);
    if (markers.has(key)) {
      const { marker, ll } = markers.get(key);
      const elPin = marker.getElement && marker.getElement();
      if (elPin) elPin.querySelector('.mn-pin')?.classList.add('is-focus');
      marker.setZIndexOffset(2200);
      const targetZoom = Math.max(map.getZoom ? map.getZoom() : 15, key === 'home' ? 15 : 16);
      map.setView(ll, targetZoom, { animate: !reducedMotion() });
      scheduleLabels(120);
      return;
    }
    if (legPolys.has(key)) {
      const rec = legPolys.get(key);
      rec.halo.setStyle({ weight: 13 });
      rec.line.setStyle({ weight: 7.5, opacity: 1 });
      rec.halo.bringToFront();
      rec.line.bringToFront();
      frame(map, rec.pts, PAD);
      scheduleLabels(220);
      return;
    }
    if (key === 'home-leg' && model.homePts.length) {
      homePolys.forEach(({ halo, line, baseW }) => {
        halo.setStyle({ weight: 12 });
        line.setStyle({ weight: baseW + 2 });
        halo.bringToFront();
        line.bringToFront();
      });
      const pts = model.stops.length ? [[model.stops[model.stops.length - 1].lat, model.stops[model.stops.length - 1].lng], ...model.homePts] : model.homePts;
      frame(map, pts, PAD);
      scheduleLabels(220);
    }
  };

  const fitAll = () => {
    clearMapFocus();
    if (sync) sync.clearRowFocus();
    frame(map, model.allPts, PAD);
    if (fitBtn) fitBtn.hidden = true;
    scheduleLabels(220);
  };
  if (fitBtn) {
    fitBtn.hidden = !model.farHome;
    fitBtn.addEventListener('click', fitAll);
  }
  map.on('moveend zoomend', layoutLabels);
  frame(map, model.focusPts, PAD);
  scheduleLabels(260);
  sync = bindTimelineMapSync(root, { focus });

  return () => {
    alive = false;
    clearTimeout(lblTimer);
    map.off('moveend zoomend', layoutLabels);
    if (sync) sync.dispose();
    if (fitBtn) fitBtn.removeEventListener('click', fitAll);
    arrows.remove();
    dot();
    perkPins();
    perkFloat();
    if (placeHost) placeHost.remove();
    loc();
    try { if (map.stop) map.stop(); map.remove(); } catch (_) { /* 이미 지워짐 */ }
  };
}
