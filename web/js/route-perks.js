// 가는 길 제휴 (#686): 내 예약 상세의 "가는 길 혜택" 칸.
//  1) 오래 걷는 구간(15분 이상): 지쿠 킥보드로 가면 몇 분인지 + 잠금 해제 무료(시연 예시).
//  2) 집 가는 길 픽업: 마지막 가게 근처 배스킨라빈스를 장소 검색(/api/geo/search, 카카오)으로 찾아, 마지막 가게에서 나서는 시각 +
//     매장까지 걷는 시간에 "포장돼 있어요" 시각을 잡는다. 늦게 나서면(예정 시각이 지났는데 아직 '집으로 출발'을 안 눌렀으면) 준비 시각도 같이 미룬다.
// 제휴 전이라 실제 주문은 매장으로 가지 않는다. 모든 줄에 '광고 · 시연 예시'를 붙이고 결제는 매장에서라고 적는다.
// 픽업 예약은 이 기기에만 남긴다(localStorage nchalo.pickup.v1). ?ads=0 이면 칸을 숨긴다.
// 픽업을 요청하면 withPickup() 이 마지막 가게와 집 사이에 '픽업' 정거장을 넣어, 타임라인·지도·이동 중 일정에 함께 보인다(#697). 맛·크기는 고르지 않는다.
import { tt } from './i18n.js';
import { esc, hm, won } from './format.js';
import { api } from './api.js';
import { distM } from './stage.js';
import { toast } from './ui.js';
import { nightOf, walkMin } from './my-night.js';
import { rideMin, rideFare, isRide, toggleRide, moveRides } from './ride-choice.js';
import { loadMove } from './my-move.js';
import { PARTNERS } from './partner-ads.js';

const MIN = 60000;
export const LONG_WALK_MIN = 15;       // 이만큼 걸으면 킥보드를 권한다
const PICKUP_STAY_MIN = 5; // 매장에서 받아 나오는 분
const PICKUP_MAX_M = 900;              // 마지막 가게에서 이보다 먼 매장은 '가는 길'이 아니다
const WALK_M_PER_MIN = 70;             // 걷기(legMin 과 같은 어림: 직선 × 1.3 ÷ 분당 70m)
// 픽업 예상 가격: 메뉴를 고르지 않으므로 쿼터 기준. 출처: SBS Biz 2026-10-06 "쿼터 1만8500원→1만9900원(10-12부터)". 공식 누리집 메뉴에는 값이 없다.
export const PICKUP_PRICE = 19900;
const KEY = 'nchalo.pickup.v1';

const adsOff = () => typeof location !== 'undefined' && /[?&]ads=0\b/.test(location.search || '');
const walkMinOf = (a, z) => Math.max(1, Math.round((distM(a, z) * 1.3) / WALK_M_PER_MIN));
/** 밤 11시~새벽 6시: 매장 영업시간을 모르니 확인하라고 적는다. */
const lateHour = (t) => { const h = new Date(t).getHours(); return h >= 23 || h < 6; };
const llOk = (p) => p && typeof p.lat === 'number' && typeof p.lng === 'number';

/** 오래 걷는 구간 [{k, from, to, walk, ride}] (가게까지 가는 길만). */
export function longWalks(b, leg = walkMin) {
  const p = (b && b.package) || {};
  const s = p.stops || [];
  const out = [];
  s.forEach((st, k) => {
    if (!st || !st.shop_id) return;
    const walk = leg(b, k);
    if (!(walk >= LONG_WALK_MIN)) return;
    const from = k === 0 ? (p.origin && p.origin.name) || tt('공연장', 'the venue') : (s[k - 1] && s[k - 1].name) || '';
    const a = k === 0 ? p.origin : s[k - 1];
    out.push({ k, from, to: st.name || '', walk, ride: rideMin(walk), on: isRide(b.booking_id, k) });
  });
  return out;
}

/** 마지막 가게(집 가기 전). 없으면 null. */
export function lastShopOf(b) {
  const s = ((b && b.package && b.package.stops) || []).filter((x) => x && x.shop_id && llOk(x));
  return s.length ? s[s.length - 1] : null;
}

/** 검색 결과 중 마지막 가게에서 가장 가까운 매장(PICKUP_MAX_M 안). */
export function nearestStore(rows, shop) {
  if (!shop) return null;
  let best = null;
  for (const r of rows || []) {
    if (!llOk(r) || !/배스킨|baskin/i.test(r.name || '')) continue;
    const d = distM(shop, r);
    if (d <= PICKUP_MAX_M && (!best || d < best.d)) best = { name: r.name, addr: r.addr || '', lat: r.lat, lng: r.lng, d };
  }
  return best ? { ...best, walk: walkMinOf(shop, best) } : null;
}

// ---------------------------------------------------------------- 픽업 예약(이 기기)
function loadAll() { try { return JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (_) { return {}; } }
export function loadPickup(id) { return loadAll()[id] || null; }
/** 예약 전(예약과 결제 화면)에 고른 픽업·킥보드를 만든 예약으로 옮긴다(#715). from = 'pkg:<package_id>'. */
export function adoptPerks(from, bookingId) {
  if (!from || !bookingId || from === bookingId) return;
  const pk = loadPickup(from);
  if (pk) { savePickup(bookingId, pk); savePickup(from, null); }
  moveRides(from, bookingId);
}
export function savePickup(id, v) {
  const all = loadAll();
  if (v) all[id] = v; else delete all[id];
  try { localStorage.setItem(KEY, JSON.stringify(all)); } catch (_) { /* 저장소가 막혀도 이번 화면에서는 보인다 */ }
}

/**
 * 포장 준비 시각(ms). 마지막 가게에서 나서는 시각 + 매장까지 걷는 분.
 * 나서는 시각: '집으로 출발'을 눌렀으면 그때(처음 본 시각을 leftAt 으로 고정), 아니면 예정 시각, 예정이 지났으면 지금(자동으로 미룸).
 */
export function readyAt(b0, pk, now = Date.now(), night = nightOf) {
  const b = bare(b0);
  const m = night(b, now);
  const shop = lastShopOf(b);
  const x = shop ? m.stops.find((y) => y.s === shop || (y.s && y.s.index === shop.index)) : null;
  // 막차 시각을 지키려고 마지막 가게를 '걷는 분 + 픽업 5분'만큼 일찍 나서는 것으로 잡는다(픽업을 마치면 원래 집으로 나설 시각).
  const walk = pk && pk.store ? pk.store.walk : 0;
  const planned = x && Number.isFinite(x.out) ? x.out - (walk + PICKUP_STAY_MIN) * MIN : NaN;
  let leave = planned;
  if (pk && Number.isFinite(pk.leftAt)) leave = pk.leftAt;
  else if (!Number.isFinite(planned) || now > planned) leave = now;
  return { at: leave + walk * MIN, planned, shifted: !(pk && Number.isFinite(pk.leftAt)) && Number.isFinite(planned) && now > planned };
}

/** 픽업 정거장을 뺀 원래 예약(준비 시각을 셀 때 자기 자신을 다시 세지 않게). */
export function bare(b) {
  const st = (b && b.package && b.package.stops) || [];
  return st.some((x) => x && x.pickup) ? { ...b, package: { ...b.package, stops: st.filter((x) => !(x && x.pickup)) } } : b;
}

/**
 * 픽업을 요청했으면 마지막 가게 바로 뒤에 '픽업' 정거장을 넣은 예약을 돌려준다(이 기기에서 보이는 일정만, 서버 예약은 그대로).
 * 정거장: {pickup:true, name, category:'포장 픽업', lat, lng, eta=준비 시각, depart=+5분, index 900}. 픽업이 없으면 b 그대로.
 */
export function withPickup(b, now = Date.now()) {
  if (!b || !b.package || adsOff() || !['confirmed', 'in_progress'].includes(b.status)) return b;
  const pk = loadPickup(b.booking_id);
  const shop = lastShopOf(b);
  if (!pk || !pk.store || !shop) return b;
  const base = bare(b);
  const st = base.package.stops || [];
  const at = readyAt(base, pk, now).at;
  const iso = (t) => new Date(t).toISOString();
  const stop = { index: 900, pickup: true, name: pk.store.name, category: tt('포장 픽업', 'Pickup'), poi_kind: 'pickup', lat: pk.store.lat, lng: pk.store.lng, eta: iso(at), arrive: iso(at), depart: iso(at + PICKUP_STAY_MIN * MIN), local: true };
  const k = st.indexOf(shop);
  return { ...base, package: { ...base.package, stops: [...st.slice(0, k + 1), stop, ...st.slice(k + 1)] } };
}

/** 픽업을 넣으면 집으로 나서야 할 시각(막차 기준)을 넘기는지. 넘기면 그 시각(ms), 아니면 null. */
export function pickupLate(b, pk, now = Date.now()) {
  const hp = (b && b.package && (b.package.home_plan || (b.package.ride_home && b.package.ride_home.home_plan))) || {};
  const by = Date.parse((hp.binding && hp.binding.leave_by) || hp.leave_by || '');
  if (!pk || !Number.isFinite(by)) return null;
  return readyAt(b, pk, now).at + PICKUP_STAY_MIN * MIN > by ? by : null;
}

/** '집으로 출발'을 눌렀으면(이동 기록 left 에 마지막 가게) 그 순간을 leftAt 으로 한 번만 남긴다. */
function noteLeft(b, pk, now = Date.now()) {
  if (!pk || Number.isFinite(pk.leftAt)) return pk;
  const shop = lastShopOf(b);
  if (!shop || !loadMove(b.booking_id).left.includes(shop.index)) return pk;
  const v = { ...pk, leftAt: now };
  savePickup(b.booking_id, v);
  return v;
}

// ---------------------------------------------------------------- 화면
const STYLE_ID = 'rp-css';
const CSS = `
.rp{margin:16px 0 0;padding:16px;border-radius:16px;background:var(--nc-surface);box-shadow:inset 0 0 0 1px var(--nc-border)}
.rp-h{margin:0;font-size:17px;font-weight:800;display:flex;gap:8px;align-items:baseline}
.rp-h small{font-size:14px;font-weight:600;color:#6b7684}
.rp-list{list-style:none;margin:12px 0 0;padding:0;display:grid;gap:10px}
.rp-row{display:grid;grid-template-columns:52px minmax(0,1fr);gap:10px;align-items:center;padding:12px;border-radius:14px;background:var(--rp-bg,#f2f4f6)}
.rp-row img{width:52px;height:39px;object-fit:contain}
.rp-t{display:grid;gap:2px;min-width:0}
.rp-t b{font-size:16px;line-height:1.35;word-break:keep-all}
.rp-t span{font-size:15px;color:#4e5968;word-break:keep-all}
.rp-row .btn{grid-column:1/-1;min-height:44px}
.rp-ready{font-size:19px;font-weight:800;color:#8a1c4f}
.rp-note{margin:10px 0 0;font-size:14px;color:#6b7684}
.rp-warn{color:#c0392b!important;font-weight:700}
.rp-acts{grid-column:1/-1;display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:8px}
.rp-acts .btn{grid-column:auto}
.rp-cost{margin:10px 0 0;font-size:15px;word-break:keep-all}
.rp-float{position:absolute;left:16px;top:16px;z-index:950;width:min(400px,calc(100% - 32px));display:grid;gap:8px;filter:drop-shadow(0 6px 18px rgba(25,31,40,.18))}
.rp-float .rp-list{margin:0}
.rp-float-x{position:absolute;right:8px;top:8px;z-index:1;width:32px;height:32px;border:0;border-radius:16px;background:rgba(255,255,255,.8);font-size:18px;line-height:1;color:#4e5968;cursor:pointer}
@media (min-width:1024px){.scr-my:not(.no-map) .mn-panel .rp-row-sc{display:none}.scr-my:not(.no-map) .mn-panel .rp:not(:has(.rp-row:not(.rp-row-sc))){display:none}}
.rp-float .rp-row{padding-right:44px}
.rp-form{display:grid;gap:14px}
.rp-form fieldset{border:0;margin:0;padding:0}
.rp-form legend{font-size:15px;font-weight:700;margin-bottom:8px}
`;
function ensureStyle() {
  if (typeof document === 'undefined' || document.getElementById(STYLE_ID)) return;
  const s = document.createElement('style');
  s.id = STYLE_ID;
  s.textContent = CSS;
  document.head.appendChild(s);
}
const imgUrl = (n) => { try { return new URL(`../assets/partners/${n}`, import.meta.url).href; } catch (_) { return `assets/partners/${n}`; } };

export function scooterRowHTML(w, party = 1, { live = false } = {}) {
  const th = PARTNERS.scooter.theme;
  const n = Math.max(1, party || 1);
  const fare = rideFare(w.ride, n);
  const save = Math.max(0, w.walk - w.ride);
  const head = w.on
    ? tt(`지쿠 타고 ${save}분 단축했어요`, `${save} min saved with GCOO`)
    : tt(`지쿠 타면 ${save}분 단축`, `Save ${save} min with GCOO`);
  const sub = tt(`${w.to}까지 걸어서 ${w.walk}분 → 킥보드 ${w.ride}분 · 예상 ${won(fare)}${n > 1 ? `(${n}대)` : ''}`, `${w.walk} → ${w.ride} min to ${w.to} · about ${won(fare)}`);
  const btn = live ? '' : `<button type="button" class="btn ${w.on ? 'btn-secondary' : 'btn-primary'}" data-rp-ride="${w.k}">${esc(w.on ? tt('걸어갈게요', 'I will walk') : tt('킥보드 탈게요', 'I will ride'))}</button>`;
  return `<li class="rp-row rp-row-sc" style="--rp-bg:${esc(th.bg)}"><img src="${esc(imgUrl(PARTNERS.scooter.img))}" alt="" width="52" height="39">
    <span class="rp-t"><b>${esc(head)}</b><span>${esc(sub)}</span></span>
    <span class="rp-acts">${btn}<a class="btn btn-secondary" href="https://gcoo.io" target="_blank" rel="noopener noreferrer sponsored">${esc(tt('지쿠 앱 열기', 'Open GCOO'))}</a></span></li>`;
}

/** 가는 길 예상 비용 한 줄: 고른 킥보드 + 픽업. 예약 결제와 따로(현장 결제). */
export function costLineHTML(b, walks, pk) {
  const n = Math.max(1, b.party_size || 1);
  const ride = walks.filter((w) => w.on).reduce((a, w) => a + rideFare(w.ride, n), 0);
  const parts = [];
  if (ride) parts.push(tt(`킥보드 약 ${won(ride)}`, `scooter ~${won(ride)}`));
  if (pk) parts.push(tt(`픽업 ${won(PICKUP_PRICE)}(쿼터 기준)`, `pickup ${won(PICKUP_PRICE)} (quart)`));
  if (!parts.length) return '';
  return `<p class="rp-cost"><b>${esc(tt('가는 길 예상 비용', 'Estimated extras'))}</b> <span class="num">${esc(parts.join(' + '))}</span> <span>${esc(tt('· 예약 결제와 별도, 현장에서 내요', '· paid on the spot, not in this booking'))}</span></p>`;
}

export function pickupRowHTML(b, store, pk, now = Date.now(), { compact = false } = {}) {
  const th = PARTNERS.franchise.theme;
  const head = `<li class="rp-row" style="--rp-bg:${esc(th.bg)}"><img src="${esc(imgUrl(PARTNERS.franchise.img))}" alt="" width="52" height="39">`;
  if (pk) {
    const r = readyAt(b, pk, now);
    const late = pickupLate(b, pk, now);
    return `${head}<span class="rp-t"><span>${esc(tt(`${pk.store.name} 픽업 · 코스에 넣었어요`, `Pickup at ${pk.store.name} · added to your course`))}</span>
      <b class="rp-ready num">${esc(tt(`${hm(new Date(r.at).toISOString())}에 포장돼 있어요`, `Ready at ${hm(new Date(r.at).toISOString())}`))}</b>
      <span>${esc(r.shifted ? tt('아직 마지막 가게에 계셔서 준비 시각을 같이 미뤘어요', 'You are still at the last stop, so pickup moved later too') : tt(`마지막 가게에서 나와 걸어서 ${pk.store.walk}분 · 쿼터 기준 ${won(PICKUP_PRICE)} · 결제는 매장에서`, `${pk.store.walk}-min walk from the last stop · quart ${won(PICKUP_PRICE)} · pay in store`))}</span>
      ${late ? `<span class="rp-warn">${esc(tt(`막차 타려면 ${hm(new Date(late).toISOString())}에는 나서야 해서 빠듯해요`, `Tight: you need to leave by ${hm(new Date(late).toISOString())} for the last train`))}</span>` : ''}
      ${lateHour(r.at) ? `<span>${esc(tt('늦은 시각이라 매장 영업 여부를 꼭 확인하세요', 'It is late: check the store is still open'))}</span>` : ''}</span>
      ${compact ? '' : `<button type="button" class="btn btn-secondary" data-rp-cancel>${esc(tt('픽업 취소', 'Cancel pickup'))}</button>`}</li>`;
  }
  return `${head}<span class="rp-t"><b>${esc(tt('집 가는 길에 아이스크림 픽업', 'Pick up ice cream on the way home'))}</b>
    <span>${esc(tt(`${store.name} · 마지막 가게에서 걸어서 ${store.walk}분 · 나서는 시각에 맞춰 포장 · 쿼터 기준 ${won(PICKUP_PRICE)}`, `${store.name} · ${store.walk}-min walk · packed when you leave · quart ${won(PICKUP_PRICE)}`))}</span></span>
    <button type="button" class="btn btn-primary" data-rp-order>${esc(tt('픽업 요청', 'Request pickup'))}</button></li>`;
}

export function perksHTML(b, { walks = [], store = null, pk = null, now = Date.now() } = {}) {
  ensureStyle();
  const rows = [...walks.map((w) => scooterRowHTML(w, b.party_size)), ...(store || pk ? [pickupRowHTML(b, store, pk, now)] : [])];
  if (!rows.length) return '';
  return `<section class="rp" aria-labelledby="rp-h-${esc(b.booking_id)}">
    <h2 class="rp-h" id="rp-h-${esc(b.booking_id)}">${esc(tt('가는 길 혜택', 'Perks on the way'))}<small>${esc(tt('광고', 'Ad'))}</small></h2>
    <ul class="rp-list">${rows.join('')}</ul>
  </section>`;
}

async function findStore(b) {
  const shop = lastShopOf(b);
  if (!shop) return null;
  const hp = (b.package && (b.package.home_plan || (b.package.ride_home && b.package.ride_home.home_plan))) || {};
  // 먼저 마지막 가게 좌표 반경 900m 안에서(#717), 안 되면(예전 서버) 이름으로
  const qs = [`/api/geo/search?q=${encodeURIComponent('배스킨라빈스')}&lat=${shop.lat}&lng=${shop.lng}&radius=${PICKUP_MAX_M}`];
  if (hp.station) qs.push(`/api/geo/search?q=${encodeURIComponent(`${String(hp.station).replace(/역$/, '')}역 배스킨라빈스`)}`);
  for (const url of qs) {
    try {
      const d = await api.get(url);
      const hit = nearestStore((d && (d.results || d.items || d.places)) || (Array.isArray(d) ? d : []), shop);
      if (hit) return hit;
    } catch (_) { /* 검색이 안 되면 픽업 줄 없이 */ }
  }
  return null;
}

/**
 * 이동 중 화면(my-walk) 시트에 넣을 줄. 지금 15분 넘게 걷는 중이면 킥보드, 마지막 가게(다음 가게 없음)에서 픽업을 잡아 뒀으면 준비 시각.
 * walkCur = 지금 걷는 구간의 남은 분, atLast = 마지막 가게에 있음.
 */
export function walkSheetPerksHTML(b, { walking = false, walkCur = null, next = null, atLast = false, now = Date.now() } = {}) {
  if (adsOff() || !b) return '';
  ensureStyle();
  const rows = [];
  const stops = (b.package && b.package.stops) || [];
  if (walking && next && next.shop_id && walkCur >= LONG_WALK_MIN) {
    rows.push(scooterRowHTML({ to: next.name || '', from: tt('지금 위치', 'where you are'), walk: Math.round(walkCur), ride: rideMin(Math.round(walkCur)) }, b.party_size, { live: true }));
  } else if (!walking && next && next.shop_id) { // 가게에 있거나 출발 전: 다음 구간이 오래 걸으면 미리
    const k = stops.indexOf(next);
    const w = k >= 0 ? walkMin(b, k) : 0;
    if (w >= LONG_WALK_MIN) rows.push(scooterRowHTML({ k, to: next.name || '', from: tt('여기', 'here'), walk: w, ride: rideMin(w), on: isRide(b.booking_id, k) }, b.party_size, { live: true }));
  }
  const pk0 = loadPickup(b.booking_id);
  const pk = pk0 ? (atLast ? noteLeft(b, pk0, now) : pk0) : null;
  if (pk) rows.push(pickupRowHTML(b, null, pk, now, { compact: true }));
  return rows.length ? `<ul class="rp-list">${rows.join('')}</ul>` : '';
}

const PIN_CSS_ID = 'rpp-css';
const PIN_CSS = `
.rpp-w{position:absolute;left:0;top:0;transform:translate(-50%,calc(-100% - 18px));pointer-events:auto;filter:drop-shadow(0 2px 6px rgba(25,31,40,.28))}
.rpp{display:flex;align-items:center;gap:6px;min-height:44px;padding:4px 12px 4px 6px;border:0;border-radius:22px;background:var(--rpp-bg,#fff);color:#191f28;font:inherit;white-space:nowrap;cursor:pointer}
.rpp img{width:34px;height:26px;object-fit:contain}
.rpp-t{display:grid;line-height:1.2;text-align:left}
.rpp-t small{font-size:12px;font-weight:600;color:#4e5968}
.rpp-t b{font-size:15px;font-weight:800}
.rpp.on{box-shadow:inset 0 0 0 2px #1f5bff}
.rpp-w::after{content:"";position:absolute;left:50%;bottom:-6px;width:12px;height:12px;margin-left:-6px;transform:rotate(45deg);background:var(--rpp-bg,#fff);z-index:-1}
`;
function bubble(kind, small, big, on) {
  const P = kind === 'scooter' ? PARTNERS.scooter : PARTNERS.franchise;
  return `<div class="rpp-w" style="--rpp-bg:${esc(P.theme.bg)}"><button type="button" class="rpp${on ? ' on' : ''}" data-rpp="${kind}"><img src="${esc(imgUrl(P.img))}" alt=""><span class="rpp-t"><small>${esc(small)}</small><b>${esc(big)}</b></span></button></div>`;
}
const redraw = (id) => { try { window.dispatchEvent(new CustomEvent('nchalo:move', { detail: { id } })); } catch (_) { /* 무시 */ } };

/**
 * 지도 위 말풍선(#720): 오래 걷는 구간의 출발점에 "지쿠 타면 N분 단축", 마지막 가게 근처 배라에 "픽업 요청".
 * 누르면 바로 적용(킥보드 탈게요 / 픽업 요청)하고 화면을 다시 그린다. 반환: 떼는 함수.
 */
/**
 * 지도 위에 떠서 묻는 지쿠 카드(PC 내 예약 상세): 패널 아래로 스크롤해야 보이던 "지쿠 타면 N분 단축"을 지도 왼쪽 위에 띄운다.
 * host = 지도를 담은 칸(position 있는 곳). 닫으면 이 화면에서만 숨긴다. 반환: 떼는 함수.
 */
export function mountPerkFloat(host, b0) {
  if (!host || !b0 || adsOff() || !['confirmed', 'in_progress'].includes(b0.status)) return () => {};
  const b = bare(b0);
  const walks = longWalks(b);
  if (!walks.length) return () => {};
  ensureStyle();
  const box = document.createElement('div');
  box.className = 'rp-float';
  // 한 번에 하나만: 아직 안 고른 첫 구간(다 골랐으면 첫 구간). 나머지는 지도 말풍선·패널에서 고른다
  const w0 = walks.find((w) => !w.on) || walks[0];
  box.innerHTML = `<button type="button" class="rp-float-x" aria-label="${esc(tt('닫기', 'Close'))}">×</button><ul class="rp-list">${scooterRowHTML(w0, b.party_size)}</ul>`;
  const onClick = (e) => {
    if (e.target.closest('.rp-float-x')) { box.remove(); return; }
    const rd = e.target.closest('[data-rp-ride]');
    if (!rd) return;
    const on = toggleRide(b.booking_id, Number(rd.dataset.rpRide));
    toast(on ? tt('킥보드로 바꿨어요. 코스 시간이 줄었어요.', 'Switched to scooter. Your course got shorter.') : tt('다시 걸어가는 것으로 바꿨어요', 'Back to walking'));
    redraw(b.booking_id);
  };
  box.addEventListener('click', onClick);
  ['mousedown', 'dblclick', 'wheel', 'touchstart'].forEach((t) => box.addEventListener(t, (e) => e.stopPropagation()));
  host.appendChild(box);
  return () => box.remove();
}

export function mountPerkPins(map, b0) {
  const L = typeof window !== 'undefined' && window.L;
  if (!map || !L || !b0 || adsOff() || !['confirmed', 'in_progress'].includes(b0.status)) return () => {};
  if (!document.getElementById(PIN_CSS_ID)) { const st = document.createElement('style'); st.id = PIN_CSS_ID; st.textContent = PIN_CSS; document.head.appendChild(st); }
  const b = bare(b0);
  const p = b.package || {};
  const stops = p.stops || [];
  const marks = [];
  let alive = true;
  const add = (ll, html, onClick) => {
    const m = L.marker([ll.lat, ll.lng], { icon: L.divIcon({ className: 'rpp-pin', html, iconSize: [0, 0], iconAnchor: [0, 0] }), interactive: true, keyboard: false, zIndexOffset: 2500 }).addTo(map);
    const el = m.getElement ? m.getElement() : null;
    if (el) {
      if (L.DomEvent && L.DomEvent.disableClickPropagation) L.DomEvent.disableClickPropagation(el);
      el.addEventListener('click', (e) => { if (e.target.closest('[data-rpp]')) { e.preventDefault(); onClick(); } });
    }
    marks.push(m);
  };
  longWalks(b).forEach((w) => {
    const a = w.k === 0 ? p.origin : stops[w.k - 1];
    if (!llOk(a)) return;
    const save = Math.max(0, w.walk - w.ride);
    add(a, bubble('scooter', w.on ? tt('지쿠 킥보드 탔어요', 'Riding GCOO') : tt('광고 · 지쿠', 'Ad · GCOO'), w.on ? tt(`${save}분 단축`, `${save} min saved`) : tt(`타면 ${save}분 단축`, `Save ${save} min`), w.on), () => {
      const on = toggleRide(b.booking_id, w.k);
      toast(on ? tt(`지쿠로 ${save}분 단축했어요`, `${save} min saved`) : tt('다시 걸어가는 것으로 바꿨어요', 'Back to walking'));
      redraw(b.booking_id);
    });
  });
  const pk = loadPickup(b.booking_id);
  const showStore = (s, ready) => {
    if (!alive || !s || !llOk(s)) return;
    add(s, bubble('franchise', ready ? tt('배라 픽업', 'Pickup') : tt('광고 · 배스킨라빈스', 'Ad · Baskin'), ready ? tt(`${hm(new Date(ready).toISOString())} 준비`, `Ready ${hm(new Date(ready).toISOString())}`) : tt(`픽업 요청 · 걸어서 ${s.walk}분`, `Pick up · ${s.walk}-min walk`), !!ready), () => {
      if (ready) return;
      savePickup(b.booking_id, { store: { name: s.name, addr: s.addr, lat: s.lat, lng: s.lng, walk: s.walk }, at: Date.now() });
      toast(tt('픽업을 요청했어요. 코스와 지도에 넣었어요.', 'Pickup requested and added to your course and map.'));
      redraw(b.booking_id);
    });
  };
  if (pk && pk.store) showStore(pk.store, readyAt(b, pk).at);
  else findStore(b).then((s) => showStore(s, null));
  return () => { alive = false; marks.forEach((m) => m.remove()); };
}

/** 내 예약 상세에 칸을 붙인다. onChange() = 픽업을 넣거나 빼서 일정(타임라인·지도)을 다시 그려야 할 때. 반환: 떼는 함수. */
export function mountRoutePerks(box, b0, { onChange = () => {} } = {}) {
  if (!box || !b0 || adsOff() || !['confirmed', 'in_progress'].includes(b0.status)) return () => {};
  const b = bare(b0);
  let alive = true;
  let store = null;
  const paint = () => {
    if (!alive || !box.isConnected) return;
    const pk = noteLeft(b, loadPickup(b.booking_id));
    box.innerHTML = perksHTML(b, { walks: longWalks(b), store, pk });
  };
  const onClick = (e) => {
    const rd = e.target.closest('[data-rp-ride]');
    if (rd) {
      const on = toggleRide(b.booking_id, Number(rd.dataset.rpRide));
      toast(on ? tt('킥보드로 바꿨어요. 코스 시간이 줄었어요.', 'Switched to scooter. Your course got shorter.') : tt('다시 걸어가는 것으로 바꿨어요', 'Back to walking'));
      onChange(); paint();
    } else if (e.target.closest('[data-rp-order]') && store) {
      savePickup(b.booking_id, { store: { name: store.name, addr: store.addr, lat: store.lat, lng: store.lng, walk: store.walk }, at: Date.now() });
      toast(tt('픽업을 요청했어요. 코스와 지도에 넣었어요.', 'Pickup requested and added to your course and map.'));
      onChange(); paint();
    } else if (e.target.closest('[data-rp-cancel]')) {
      savePickup(b.booking_id, null);
      toast(tt('픽업을 뺐어요', 'Pickup removed'));
      onChange(); paint();
    }
  };
  box.addEventListener('click', onClick);
  const onMove = () => paint();
  window.addEventListener('nchalo:move', onMove);
  const tick = setInterval(paint, 60000); // 예정 시각이 지나면 준비 시각을 1분마다 다시 센다
  paint();
  if (!loadPickup(b.booking_id)) findStore(b).then((s) => { store = s; paint(); });
  return () => { alive = false; clearInterval(tick); window.removeEventListener('nchalo:move', onMove); box.removeEventListener('click', onClick); };
}
