// 내 예약 목록(#/my) 정렬·묶음·진행 한 줄·id 라우팅 공용 로직.
// DOM·지도 없이 Node 단위 테스트로 검증할 수 있게 순수 함수로 둔다.
import { tt } from './i18n.js';
import { esc, hm, dayKey, euro } from './format.js';
import { ICON } from './ui.js';
import { ordinal, departOf } from './trip.js';
import { isLive, nightNow } from './my-night.js';
import { ticketHTML } from './ticket.js';

const ms = (x) => (x ? new Date(x).getTime() : NaN);
const ok = Number.isFinite;
const isoOf = (t) => (ok(t) ? new Date(t).toISOString() : null);
const isToday = (t, now) => ok(t) && dayKey(isoOf(t)) === dayKey(isoOf(now));

/**
 * 해시나 경로를 내 예약 화면 정보로 나눈다.
 * - #/my          -> { view: 'list', find: false, bookingId: '' }
 * - #/my/find     -> { view: 'list', find: true,  bookingId: '' }
 * - #/my/<id>     -> { view: 'detail', find: false, bookingId: '<id>' }
 */
export function parseMyRoute(hashOrPath) {
  const path = String(hashOrPath || '').replace(/^#/, '');
  if (/^\/my\/?$/.test(path)) return { view: 'list', find: false, bookingId: '' };
  if (/^\/my\/find\/?$/.test(path)) return { view: 'list', find: true, bookingId: '' };
  const m = path.match(/^\/my\/([^/]+)$/);
  if (m) return { view: 'detail', find: false, bookingId: decodeURIComponent(m[1]) };
  return null;
}

/** 예약 배열에서 id가 일치하는 예약 하나를 고른다. 못 찾으면 null(첫 번째 예약으로 대체하지 않는다). */
export function bookingById(bookings, bookingId) {
  if (!bookingId || !Array.isArray(bookings)) return null;
  return bookings.find((b) => b && b.booking_id === bookingId) || null;
}

/**
 * 진행 중인 티켓에 붙이는 한 줄 (예: "지금 2차 만리성 · 21:06까지").
 * 기존 진행 단계 계산(nightNow)을 그대로 재사용한다. 진행 중이 아니면 ''.
 */
export function liveLineText(b, now = Date.now()) {
  if (!b || !isLive(b)) return '';
  const m = nightNow(b, now);
  if (m.phase === 'stay') {
    const x = m.stops[m.k];
    if (!x) return '';
    const until = ok(x.out) ? hm(isoOf(x.out)) : '';
    return until
      ? tt(`지금 ${ordinal(x.i)} ${x.s.name} · ${until}까지`, `Now at ${ordinal(x.i)} ${x.s.name} · until ${until}`)
      : tt(`지금 ${ordinal(x.i)} ${x.s.name}`, `Now at ${ordinal(x.i)} ${x.s.name}`);
  }
  if (m.phase === 'go') {
    const x = m.stops[m.k];
    if (!x) return '';
    const arr = ok(x.at) ? hm(isoOf(x.at)) : '';
    return arr
      ? tt(`지금 ${ordinal(x.i)} ${x.s.name}${euro(x.s.name)} 가는 중 · ${arr} 도착`, `Heading to ${ordinal(x.i)} ${x.s.name} · arrive ${arr}`)
      : tt(`지금 ${ordinal(x.i)} ${x.s.name}${euro(x.s.name)} 가는 중`, `Heading to ${ordinal(x.i)} ${x.s.name}`);
  }
  if (m.phase === 'home') {
    const arr = ok(m.end) ? hm(isoOf(m.end)) : '';
    return arr ? tt(`지금 집으로 가는 길 · ${arr} 도착`, `Heading home · arrive ${arr}`) : tt('지금 집으로 가는 길', 'Heading home');
  }
  return '';
}

function startMs(b, m) {
  if (ok(m.t0)) return m.t0;
  const d = ms(departOf(b));
  if (ok(d)) return d;
  const c = ms(b.created_at);
  return ok(c) ? c : Number.MAX_SAFE_INTEGER;
}

function pastMs(b, m) {
  if (ok(m.t0)) return m.t0;
  const t = ms(b.cancelled_at || b.updated_at || b.created_at);
  return ok(t) ? t : 0;
}

/**
 * 예약 목록을 위쪽(진행 중 → 오늘 → 다가오는 예약, 날짜·시간 오름차순)과
 * 아래쪽 "지난 예약"(지난 예약·완료·취소, 최신순)으로 나눈다.
 */
export function partitionBookings(bookings, now = Date.now()) {
  const active = [];
  const past = [];
  for (const b of bookings || []) {
    if (!b) continue;
    const m = nightNow(b, now);
    const isPast = b.status === 'cancelled' || b.status === 'completed' || m.phase === 'past';
    if (isPast) {
      past.push({ b, m, t: pastMs(b, m), u: ms(b.updated_at || b.created_at) || 0 });
      continue;
    }
    const inProg = (isLive(b) && (m.phase === 'go' || m.phase === 'stay' || m.phase === 'home')) || b.status === 'in_progress';
    const t = startMs(b, m);
    const bucket = inProg ? 0 : isToday(m.t0, now) ? 1 : 2;
    active.push({ b, m, bucket, t });
  }
  active.sort((a, z) => (a.bucket - z.bucket) || (a.t - z.t) || String(a.b.booking_id || '').localeCompare(String(z.b.booking_id || '')));
  past.sort((a, z) => (z.t - a.t) || (z.u - a.u) || String(a.b.booking_id || '').localeCompare(String(z.b.booking_id || '')));
  return { active: active.map((x) => x.b), past: past.map((x) => x.b) };
}

/** 목록용 탑승권 1개: 공용 ticketHTML + 아래 "상세 보기" 버튼. 티켓 자체도 누르면 상세로 간다. */
export function ticketItemHTML(b, { now = Date.now() } = {}) {
  const href = `#/my/${encodeURIComponent(b.booking_id)}`;
  const liveText = liveLineText(b, now);
  const payBtn = b.status === 'pending_payment' && b.package && b.package.package_id
    ? `<a class="btn btn-primary my-tk-btn" href="#/book/${encodeURIComponent(b.package.package_id)}/pay/${encodeURIComponent(b.booking_id)}">${esc(tt('결제하기', 'Pay now'))}</a>`
    : '';
  // 결제 단추가 없으면 PC에서 상세 단추를 탑승권 오른쪽 아래(QR 칸 안)에 올린다(사장님 12-18)
  const over = payBtn ? '' : ' is-over';
  return `<div class="my-tk-item${over}" data-item-id="${esc(b.booking_id)}">
    ${ticketHTML(b, { liveText, href })}
    <div class="my-tk-foot">${payBtn}<a class="btn btn-secondary my-tk-btn" href="${href}">${esc(tt('상세 보기', 'View details'))}</a></div>
  </div>`;
}

/** 내 예약 목록 전체 HTML. 예약 0개면 한 줄("아직 예약이 없어요")과 홈 버튼 하나만. */
export function ticketListHTML(bookings, { now = Date.now(), pastOpen = false } = {}) {
  if (!bookings || !bookings.length) {
    return `<div class="my-empty is-none">
      <h1 class="mn-title">${esc(tt('내 예약', 'My bookings'))}</h1>
      <div class="my-empty-c">
        <img class="my-empty-malang" src="assets/mascot/malang-empty.svg" alt="" width="140" height="140">
        <p class="my-empty-h">${esc(tt('아직 예약이 없어요', 'No bookings yet'))}</p>
        <p class="my-empty-p">${esc(tt('홈에서 오늘 밤 코스를 골라 예약해 주세요', 'Pick tonight’s route on Home and book it'))}</p>
        <a class="btn btn-primary btn-cta my-empty-go" href="#/start">${esc(tt('홈에서 예약하기', 'Book from Home'))}</a>
      </div>
    </div>`;
  }
  const { active, past } = partitionBookings(bookings, now);
  const activeHTML = active.length
    ? `<div class="my-ls-cards">${active.map((b) => ticketItemHTML(b, { now })).join('')}</div>`
    : `<div class="my-none-line">
        <p class="my-empty-p">${esc(tt('다가오는 예약이 없어요', 'No upcoming bookings'))}</p>
        <a class="btn btn-primary btn-cta my-empty-go" href="#/start">${esc(tt('홈으로', 'Go home'))}</a>
      </div>`;
  const pastHTML = past.length
    ? `<details class="my-past" data-role="past-fold"${pastOpen ? ' open' : ''}>
        <summary class="my-past-sum"><span>${esc(tt('지난 예약', 'Past bookings'))}</span><span class="my-past-n num">${esc(tt(`${past.length}건`, `${past.length}`))}</span>${ICON.chevR}</summary>
        <div class="my-ls-cards my-past-cards">${past.map((b) => ticketItemHTML(b, { now })).join('')}</div>
      </details>`
    : '';
  return `<div class="my-ls">
    <h1 class="mn-title">${esc(tt('내 예약', 'My bookings'))}</h1>
    ${activeHTML}
    ${pastHTML}
  </div>`;
}
