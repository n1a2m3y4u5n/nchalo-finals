// 내 예약 확인 27 B "오늘 밤 진행형" (Figma 350:2 · B1 353:41 목록 · B2 353:135 타임라인 · PC 354:198 · A3 352:230 QR 크게 · B4 353:303 빈 상태).
// 맨 위: 지금 어디에 언제까지(남은 시간 막대) · 다음 가게 · 막차. 아래: 끊기지 않는 세로 코스(확인 25 B 타임라인), 결제와 관리.
// 시각은 예약(서버 값)과 지금 시각으로만 셈한다. 가게 사이 걷는 시간은 /api/route 값이 오면 그 값, 오기 전에는 직선 거리로 어림한다.
import { courseName } from './course-name.js';
import { tt } from './i18n.js';
import { esc, hm, won, fmtDur, priceHTML, people, fixJosa, dayKey, euro } from './format.js';
import { ICON } from './ui.js';
import { api } from './api.js';
import { stageMap, frame, distM } from './stage.js';
import { timelineHTML, homeMapOf, homeOptions, pickedIndex } from './course-b.js';
import { sectionMarks, addMarks } from './mode-marks.js';
import { lineColor } from './line-color.js';
import { ordinal, startNameOf, departOf, homeArriveOf } from './trip.js';
import { lastTrainBlock, lastTrainAt, homePlanOf, dayText } from './my-ticket.js';
import { qrSvg } from './qr.js';
import { loadMove, canUndo } from './my-move.js';
import { attachDot, mountLocCtl, isNear } from './live-loc.js';
import { partnerPinHTML, dismissPin } from './partner-ads.js';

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
/** 출발지·가게 사이 걷는 분. 경로 값이 오기 전에는 직선 거리 × 1.3 ÷ 분당 70m. */
export function legMin(b, k) {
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

const shopName = (x) => `${ordinal(x.i)} ${x.s.name}`;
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
  if (nx) rows.push(kvRow(tt('다음', 'Next'), `${shopName(nx)} ${hm(isoOf(nx.at))} · ${tt(`걸어서 ${fmtDur(legMin(b, nk))}`, `${fmtDur(legMin(b, nk))} walk`)}`));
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
    legs.push({ from: i, to: i + 1, mode: 'walk', minutes: legMin(b, i) });
  });
  const h = p.home;
  const arr = homeArriveOf(b);
  if (h && ok(ms(arr))) stops.push({ kind: 'home', order: stops.length, name: h.name, arrive: arr, lat: h.lat, lng: h.lng });
  return { id: b.booking_id, event_id: b.event_id, mode: p.mode, area: p.area, origin: p.origin, stops, legs, home_plan: p.home_plan, home_choice: p.home_choice, ride_home: p.ride_home, price: null };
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
  const live = m.phase !== 'past';
  const target = m.phase === 'before' ? 0 : (m.phase === 'go' || m.phase === 'stay') ? m.k + 1 : -1;
  const cur = target >= 0 ? rowK.indexOf(target) : -1;
  const lastShop = rowK.lastIndexOf(n);
  // 지난 줄: 지금 줄 앞(가는 중이면 바로 앞 구간 줄은 걷는 중이라 뺀다). 집에 가는 중이면 마지막 가게까지.
  const doneTo = !live ? -1 : cur >= 0 ? (m.phase === 'go' ? cur - 1 : cur) : m.phase === 'home' ? lastShop + 1 : -1;
  const out = parts.map((li, i) => {
    const cls = i === cur ? ' is-now' : i < doneTo ? ' is-done' : '';
    let r = cls ? li.replace(/^<li class="cb-r ([^"]*)"/, (a, c) => `<li class="cb-r ${c}${cls}"`) : li;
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
  return `<dl class="mn-rcs">${[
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

/** 오늘 밤 예약 화면(가운데). guide = 길 안내 단추 속성('data-walk-preview' 등), warn = 막차 경고 HTML. */
export function nightHTML(b, { guide = '', warn = '', now = Date.now(), back = true, review = '' } = {}) {
  const m = nightNow(b, now);
  const note = noticeText(b, m, now);
  const live = isLive(b);
  const payBtn = b.status === 'pending_payment' && b.package && b.package.package_id
    ? `<a class="btn btn-primary mn-btn" href="#/book/${encodeURIComponent(b.package.package_id)}/pay/${encodeURIComponent(b.booking_id)}">${esc(tt('결제하기', 'Pay now'))}</a>`
    : '';
  const qrBtn = live && b.qr ? `<button type="button" class="btn btn-primary mn-btn" data-mn-qr="${esc(b.booking_id)}">${QR_ICON}${esc(tt('QR 보여 주기', 'Show QR'))}</button>` : '';
  const guideBtn = live && guide ? `<button type="button" class="btn btn-secondary mn-btn mn-btn-2" ${guide}>${NAV}${esc(tt('길 안내', 'Directions'))}</button>` : '';
  const actInner = `${payBtn}${qrBtn}${guideBtn}`;
  const btns = actInner ? `<div class="mn-btns">${actInner}</div>` : '';
  return `<div class="mn" data-id="${esc(b.booking_id)}">
    ${back ? `<a class="my-back" href="#/my">${BACK_ICO}<span>${esc(tt('내 예약 목록', 'My bookings'))}</span></a>` : ''}
    <h1 class="mn-title">${esc(tt('내 예약', 'My bookings'))}</h1>
    <div class="mn-grid">
      <div class="mn-l">
        <h2 class="mn-h">${esc(nightTitle(b, now))}</h2>
        ${nowHTML(b, m, now)}
        ${note ? `<p class="mn-note">${esc(note)}</p>` : ''}
        ${warn}
        ${btns}
        ${review ? `<div data-role="review" class="pz-review">${review}</div>` : ''}
        <div class="mn-pay-d">${payHTML(b)}</div>
      </div>
      <div class="mn-r">
        <section class="mn-sec" aria-labelledby="mn-course-h"><h2 class="mn-h" id="mn-course-h">${esc(tt('코스', 'Course'))}</h2>
          <div class="mn-course" data-mn-course>${courseHTML(b, m, { near: nearOf(m) })}</div></section>
        <div class="mn-map" data-mn-map aria-label="${esc(tt('오늘 동선 지도', 'Map of tonight'))}"></div>
        <div class="mn-loc" data-mn-loc></div>
        <div class="mn-pay-m">${payHTML(b)}</div>
      </div>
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
/** 화면 전체 QR. 가게 직원에게 보여 주는 화면이라 흰 바탕에 크게, 화면 꺼짐을 막는다. */
export function openBigQr(b, { guide = '' } = {}) {
  if (!b || !b.qr) return;
  const m = nightNow(b);
  const here = m.phase === 'stay' ? m.stops[m.k] : m.phase === 'go' ? m.stops[m.k] : m.stops[0];
  const nx = m.phase === 'stay' ? m.stops[m.k + 1] : m.phase === 'go' ? m.stops[m.k + 1] : m.stops[1];
  let dlg = document.querySelector('dialog.mn-qr');
  if (!dlg) {
    dlg = document.createElement('dialog');
    dlg.className = 'mn-qr';
    document.body.appendChild(dlg);
    dlg.addEventListener('close', () => { document.documentElement.style.overflow = ''; if (wake) { wake.release().catch(() => {}); wake = null; } });
    dlg.addEventListener('click', (e) => { if (e.target.closest('[data-qr-close]')) dlg.close(); });
  }
  dlg.setAttribute('aria-labelledby', 'mn-qr-h');
  dlg.innerHTML = `<div class="mn-qr-top"><button type="button" class="mn-qr-x" data-qr-close aria-label="${esc(tt('닫기', 'Close'))}">${ICON.close}</button></div>
    <div class="mn-qr-body">
      <h2 class="mn-qr-h" id="mn-qr-h">${esc(here ? tt(`${here.s.name}에서 보여 주세요`, `Show this at ${here.s.name}`) : tt('가게에서 보여 주세요', 'Show this at the shop'))}</h2>
      <p class="mn-qr-p">${esc(tt(`직원이 찍으면 ${people(b.party_size || 1)}이 함께 체크인돼요`, `One scan checks in all ${b.party_size || 1}`))}</p>
      <div class="mn-qr-img" data-big-qr></div>
      <p class="mn-qr-code num">${esc(b.code)}</p>
      <p class="mn-qr-p">${esc(tt('스캔이 안 되면 화면 밝기를 가장 밝게 올려 주세요', 'If it will not scan, turn the screen brightness all the way up'))}</p>
    </div>
    ${nx ? `<div class="mn-qr-next"><p class="num">${esc(tt(`다음 ${shopName(nx)} ${hm(isoOf(nx.at))}`, `Next ${shopName(nx)} ${hm(isoOf(nx.at))}`))}</p>${guide ? `<button type="button" class="btn btn-secondary mn-btn mn-btn-2" data-qr-close ${guide}>${NAV}${esc(tt('길 안내', 'Directions'))}</button>` : ''}</div>` : ''}`;
  qrSvg(b.qr.url, tt('체크인 QR', 'Check-in QR')).then((svg) => { const el = dlg.querySelector('[data-big-qr]'); if (el) el.innerHTML = svg; })
    .catch(() => { const el = dlg.querySelector('[data-big-qr]'); if (el) el.innerHTML = `<p class="mn-qr-p">${esc(tt('QR을 그리지 못했어요. 예약 번호를 알려 주세요.', 'Could not draw the QR. Read out the booking number.'))}</p>`; });
  if (!dlg.open) { dlg.showModal(); document.documentElement.style.overflow = 'hidden'; }
  try { if (navigator.wakeLock && !wake) navigator.wakeLock.request('screen').then((w) => { wake = w; }).catch(() => {}); } catch (_) { /* 지원 안 함 */ }
  return dlg;
}
export const closeBigQr = () => { const d = document.querySelector('dialog.mn-qr'); if (d && d.open) d.close(); };

// ------------------------------------------------------------------ PC 지도: 가게 핀 · 걷는 길 · 귀가 길(실선, 탈것 표지)
export function mountNightMap(root, b) {
  const el = root.querySelector('[data-mn-map]');
  const ctl = root.querySelector('[data-mn-loc]');
  if (!el || !window.matchMedia('(min-width: 1024px)').matches) { if (ctl) ctl.hidden = true; return () => {}; }
  const p = b.package;
  const stops = (p.stops || []).filter(llOk);
  const o = llOk(p.origin) ? p.origin : null;
  const pts = [...(o ? [[o.lat, o.lng]] : []), ...stops.map((s) => [s.lat, s.lng])];
  if (pts.length < 2) { el.hidden = true; if (ctl) ctl.hidden = true; return () => {}; }
  const map = stageMap(el, { zoom: 15 });
  const L = window.L;
  if (!map) { el.hidden = true; if (ctl) ctl.hidden = true; return () => {}; }
  const dot = attachDot(map, { pin: () => partnerPinHTML(p), onPinClose: dismissPin }); // 내 위치(누른 뒤에만): 파란 점 + 정확도 원 + 점 위 작은 제휴 광고(#645)
  const loc = mountLocCtl(ctl, map);
  let alive = true;
  const pin = (ll, i) => L.marker(ll, { icon: L.divIcon({ className: 'wk-mk', html: `<span class="${i < 0 ? 'night' : 'blue'}">${i < 0 ? '' : i + 1}</span>`, iconSize: [32, 32], iconAnchor: [16, 16] }), interactive: false, keyboard: false, zIndexOffset: 1000 }).addTo(map);
  if (o) pin([o.lat, o.lng], -1);
  stops.forEach((s, i) => pin([s.lat, s.lng], i));
  frame(map, pts, { top: 32, under: 32, side: 32, maxZoom: 16 });
  const legs = [];
  if (o && stops[0]) legs.push([o, stops[0]]);
  stops.slice(0, -1).forEach((s, k) => { if (stops[k + 1].kind !== 'home') legs.push([s, stops[k + 1]]); }); // 집 가는 길은 아래 귀가 길(고른 수단)이 맡는다
  legs.forEach(([a, z]) => {
    api.route(p.area || 'jamsil', a, z, 'walk').then((r) => {
      if (!alive || !r || !r.line) return;
      L.polyline(r.line, { className: 'rt-halo', weight: 10, interactive: false }).addTo(map);
      L.polyline(r.line, { className: 'rt', weight: 5, interactive: false }).addTo(map);
    }).catch(() => {});
  });
  // 귀가 길: 고른 귀가 선택지의 탄 구간을 노선 색 실선으로, 갈아타는 자리에 탈것 표지
  const hm0 = homeMapOf(p, null);
  if (hm0) {
    const layer = L.layerGroup().addTo(map);
    hm0.sections.forEach((s) => {
      if (!Array.isArray(s.path) || s.path.length < 2) return;
      const c = s.mode === 'walk' ? '#1f5bff' : s.mode === 'taxi' || s.mode === 'car' ? '#111827' : lineColor(s);
      L.polyline(s.path, { color: '#fff', weight: 9, opacity: 1, interactive: false }).addTo(layer);
      L.polyline(s.path, { color: c, weight: s.mode === 'walk' ? 4 : 6, opacity: 1, interactive: false }).addTo(layer);
    });
    try { addMarks(L, map, layer, sectionMarks(hm0.sections, { home: false }), { avoid: stops.map((s) => [s.lat, s.lng]) }); } catch (_) { /* 표지 없이 */ }
  }
  return () => { alive = false; dot(); loc(); try { map.remove(); } catch (_) { /* 이미 지워짐 */ } };
}
