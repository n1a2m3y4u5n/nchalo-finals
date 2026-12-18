// 내 예약 탑승권 목록(web/js/my-list.js) · 공용 탑승권(web/js/ticket.js) 단위 테스트.
// 실행: node --test tests/my_list.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/', origin: 'http://x', pathname: '/' };
globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};
globalThis.document = {
  documentElement: { lang: 'ko', dataset: {} },
  addEventListener() {},
  querySelector: () => null,
  querySelectorAll: () => [],
  visibilityState: 'visible',
};

const L = await import('../web/js/my-list.js');
const TK = await import('../web/js/ticket.js');

function mkBooking(id, {
  status = 'confirmed',
  leaveAt = '2026-12-18T21:50:00+09:00',
  stops = [
    { index: 0, name: '비스트로', category: '식당', eta: '2026-12-18T22:00:00+09:00', lat: 37.51, lng: 127.10 },
    { index: 1, name: '만리성', category: '중식', eta: '2026-12-18T23:00:00+09:00', lat: 37.511, lng: 127.101 },
  ],
  homeArrive = '2026-12-19T00:32:00+09:00',
  leaveBy = '2026-12-18T23:45:00+09:00',
  checkins = [],
  cancelledAt = null,
  createdAt = '2026-12-18T18:00:00+09:00',
  updatedAt = '2026-12-18T18:05:00+09:00',
} = {}) {
  return {
    booking_id: id,
    code: 'K7P3XM',
    status,
    party_size: 2,
    nickname: '테스트',
    paid_at: status === 'pending_payment' ? null : createdAt,
    cancelled_at: cancelledAt,
    created_at: createdAt,
    updated_at: updatedAt,
    checkins,
    departure: null,
    qr: status === 'confirmed' || status === 'in_progress'
      ? { ticket_id: `t_${id}`, url: `http://x/#/checkin/t_${id}.sig` }
      : null,
    package: {
      package_id: `pkg_${id}`,
      area: 'jamsil',
      leave_at: leaveAt,
      origin: { name: '올림픽공원', lat: 37.52, lng: 127.12 },
      stops,
      home: { name: '마곡', arrive_iso: homeArrive },
      home_plan: { mode: 'subway', station: '한성백제', last_train: '00:51', leave_by: leaveBy },
    },
    price: { list_total: 60000, package_total: 50000, saving: 10000, per_person: 25000 },
  };
}

test('정렬: 진행 중 → 오늘 → 다가오는 날짜 순으로 위, 지난·취소는 지난 예약 묶음', () => {
  const now = Date.parse('2026-12-18T20:40:00+09:00');
  const bInProg = mkBooking('b_live', {
    status: 'in_progress',
    leaveAt: '2026-12-18T19:30:00+09:00',
    stops: [
      { index: 0, name: '비스트로', eta: '2026-12-18T19:40:00+09:00', lat: 37.51, lng: 127.10 },
      { index: 1, name: '만리성', eta: '2026-12-18T20:20:00+09:00', lat: 37.511, lng: 127.101 },
    ],
    leaveBy: '2026-12-18T21:06:00+09:00',
    homeArrive: '2026-12-18T22:00:00+09:00',
    checkins: [{ stop_index: 0, at: '2026-12-18T19:42:00+09:00' }, { stop_index: 1, at: '2026-12-18T20:22:00+09:00' }],
  });
  const bTodayLater = mkBooking('b_today', { leaveAt: '2026-12-18T21:50:00+09:00' });
  const bTomorrow = mkBooking('b_tom', {
    leaveAt: '2026-12-19T20:00:00+09:00',
    stops: [{ index: 0, name: '카페', eta: '2026-12-19T20:15:00+09:00', lat: 37.51, lng: 127.10 }],
    leaveBy: '2026-12-19T21:30:00+09:00',
    homeArrive: '2026-12-19T22:30:00+09:00',
  });
  const bDayAfter = mkBooking('b_after', {
    leaveAt: '2026-12-20T19:00:00+09:00',
    stops: [{ index: 0, name: '식당', eta: '2026-12-20T19:15:00+09:00', lat: 37.51, lng: 127.10 }],
    leaveBy: '2026-12-20T21:00:00+09:00',
    homeArrive: '2026-12-20T22:00:00+09:00',
  });
  const bCancelled = mkBooking('b_cancel', {
    status: 'cancelled',
    leaveAt: '2026-12-19T21:00:00+09:00',
    cancelledAt: '2026-12-18T19:00:00+09:00',
  });
  const bPastTime = mkBooking('b_past', {
    status: 'confirmed',
    leaveAt: '2026-12-17T19:00:00+09:00',
    stops: [{ index: 0, name: '어제가게', eta: '2026-12-17T19:15:00+09:00', lat: 37.51, lng: 127.10 }],
    leaveBy: '2026-12-17T21:00:00+09:00',
    homeArrive: '2026-12-17T22:00:00+09:00',
  });
  const bCompleted = mkBooking('b_done', {
    status: 'completed',
    leaveAt: '2026-12-16T20:00:00+09:00',
    stops: [{ index: 0, name: '완료가게', eta: '2026-12-16T20:15:00+09:00', lat: 37.51, lng: 127.10 }],
    leaveBy: '2026-12-16T21:30:00+09:00',
    homeArrive: '2026-12-16T22:10:00+09:00',
  });

  const { active, past } = L.partitionBookings([bDayAfter, bCancelled, bPastTime, bTodayLater, bCompleted, bTomorrow, bInProg], now);
  assert.deepEqual(active.map((b) => b.booking_id), ['b_live', 'b_today', 'b_tom', 'b_after']);
  assert.deepEqual(past.map((b) => b.booking_id), ['b_cancel', 'b_past', 'b_done']);
});

test('진행 중 한 줄 계산은 기존 nightNow 진행 단계를 재사용한다', () => {
  const now = Date.parse('2026-12-18T20:40:00+09:00');
  const bStay = mkBooking('b_stay', {
    status: 'in_progress',
    leaveAt: '2026-12-18T19:30:00+09:00',
    stops: [
      { index: 0, name: '비스트로', eta: '2026-12-18T19:40:00+09:00', lat: 37.51, lng: 127.10 },
      { index: 1, name: '만리성', eta: '2026-12-18T20:20:00+09:00', lat: 37.511, lng: 127.101 },
    ],
    leaveBy: '2026-12-18T21:06:00+09:00',
    homeArrive: '2026-12-18T22:00:00+09:00',
    checkins: [{ stop_index: 1, at: '2026-12-18T20:22:00+09:00' }],
  });
  assert.equal(L.liveLineText(bStay, now), '지금 2차 만리성 · 21:06까지');

  const bBefore = mkBooking('b_before', { leaveAt: '2026-12-18T21:50:00+09:00' });
  assert.equal(L.liveLineText(bBefore, now), '');

  const bCancelled = mkBooking('b_cx', { status: 'cancelled' });
  assert.equal(L.liveLineText(bCancelled, now), '');
});

test('id 라우팅 파싱과 bookingById는 첫 번째 예약으로 대체하지 않고 정확히 고른다', () => {
  assert.deepEqual(L.parseMyRoute('#/my'), { view: 'list', find: false, bookingId: '' });
  assert.deepEqual(L.parseMyRoute('/my'), { view: 'list', find: false, bookingId: '' });
  assert.deepEqual(L.parseMyRoute('#/my/find'), { view: 'list', find: true, bookingId: '' });
  assert.deepEqual(L.parseMyRoute('#/my/b_abc123'), { view: 'detail', find: false, bookingId: 'b_abc123' });
  assert.deepEqual(L.parseMyRoute('#/my/b%20space'), { view: 'detail', find: false, bookingId: 'b space' });
  assert.equal(L.parseMyRoute('#/start'), null);

  const b1 = mkBooking('b_1');
  const b2 = mkBooking('b_2');
  assert.equal(L.bookingById([b1, b2], 'b_2'), b2);
  assert.equal(L.bookingById([b1, b2], 'b_missing'), null);
});

test('목록 HTML: 빈 상태, 지난 예약 기본 접힘, 날짜·QR·상세 보기 링크', () => {
  const empty = L.ticketListHTML([]);
  assert.match(empty, /아직 예약이 없어요/);
  assert.match(empty, /href="#\/start"/);
  assert.doesNotMatch(empty, /my-past/);

  const now = Date.parse('2026-12-18T20:40:00+09:00');
  const active = mkBooking('b_tom', {
    leaveAt: '2026-12-19T20:00:00+09:00',
    stops: [{ index: 0, name: '카페', eta: '2026-12-19T20:15:00+09:00', lat: 37.51, lng: 127.10 }],
    leaveBy: '2026-12-19T21:30:00+09:00',
    homeArrive: '2026-12-19T22:30:00+09:00',
  });
  const cancelled = mkBooking('b_cx', {
    status: 'cancelled',
    leaveAt: '2026-12-19T21:00:00+09:00',
    cancelledAt: '2026-12-18T19:00:00+09:00',
  });
  const html = L.ticketListHTML([active, cancelled], { now });
  assert.match(html, /12월 19일 토/);
  assert.match(html, /data-qr="http:\/\/x\/#\/checkin\/t_b_tom\.sig"/);
  assert.match(html, /data-href="#\/my\/b_tom"/);
  assert.match(html, /href="#\/my\/b_tom"[^>]*>상세 보기</);
  assert.match(html, /<details class="my-past" data-role="past-fold">/);
  assert.doesNotMatch(html, /<details class="my-past" data-role="past-fold" open>/);
  assert.match(html, /지난 예약/);
  assert.match(html, /취소됨/);

  // 공용 ticketHTML은 취소 티켓에도 날짜를 함께 표시한다
  const cxHtml = TK.ticketHTML(cancelled);
  assert.match(cxHtml, /12월 19일 토/);
  assert.match(cxHtml, /취소됨/);
});
