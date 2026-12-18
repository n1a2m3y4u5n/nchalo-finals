// 예약 상세·AI 상담 탭 "내 일정 AI에게 묻기" 순수 도우미(web/js/trip-chat.js) 단위 테스트.
// 실행: node --test tests/trip_chat.test.mjs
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
  getElementById: () => null,
  querySelector: () => null,
  querySelectorAll: () => [],
  visibilityState: 'visible',
};

const TC = await import('../web/js/trip-chat.js');

const NOW = new Date('2026-12-18T19:00:00+09:00').getTime();

function mkBooking(id, {
  status = 'confirmed',
  courseDate = '2026-12-18',
  leaveAt = '2026-12-18T21:50:00+09:00',
  homeName = '마곡역',
  homeArrive = '2026-12-19T00:15:00+09:00',
  area = 'jamsil',
  lastTrain = '00:20',
  station = '잠실',
} = {}) {
  return {
    booking_id: id,
    status,
    course_date: courseDate,
    party_size: 2,
    event_id: 'ev-1',
    code: 'K7P3XM',
    checkins: [],
    package: {
      package_id: 'p1',
      area,
      leave_at: leaveAt,
      origin: { name: 'KSPO DOME', lat: 37.519, lng: 127.127 },
      stops: [
        { index: 0, name: '방이 비스트로', category: '식당', eta: leaveAt.replace('21:50', '22:00'), lat: 37.51, lng: 127.10 },
        { index: 1, name: '만리성', category: '중식', eta: leaveAt.replace('21:50', '23:00'), lat: 37.511, lng: 127.101 },
      ],
      home: homeName ? { name: homeName, arrive_iso: homeArrive } : null,
      home_plan: lastTrain ? {
        mode: 'subway',
        station,
        last_train: lastTrain,
        leave_by: leaveAt.replace('21:50', '23:45'),
        walk_min: 8,
        detail: { lines: ['2'] },
      } : null,
    },
  };
}

test('PRE_TRIP_ASKS: 출발 전 빠른 질문 4개가 한국어 평문으로 있다', () => {
  assert.equal(TC.PRE_TRIP_ASKS.length, 4);
  assert.deepEqual(
    TC.PRE_TRIP_ASKS.map((x) => x[1]),
    ['몇 시에 어디서 출발해요?', '막차는 몇 시예요?', '비 오면 어떻게 해요?', '한 곳만 바꾸고 싶어요'],
  );
});

test('isFutureBooking / shouldUsePosition: 미래 날짜 예약은 실시간 위치를 쓰지 않는다', () => {
  const today = mkBooking('b-today', { courseDate: '2026-12-18', leaveAt: '2026-12-18T21:50:00+09:00' });
  const future = mkBooking('b-future', { courseDate: '2026-12-19', leaveAt: '2026-12-19T21:50:00+09:00', homeArrive: '2026-12-20T00:15:00+09:00' });
  assert.equal(TC.isFutureBooking(today, NOW), false);
  assert.equal(TC.shouldUsePosition(today, NOW), true);
  assert.equal(TC.isFutureBooking(future, NOW), true);
  assert.equal(TC.shouldUsePosition(future, NOW), false);
});

test('bookingPinnedData / bookingPinnedHTML: 이동 중 모델 없이 예약만으로 상단 요약을 만든다', () => {
  const future = mkBooking('b-future', { courseDate: '2026-12-19', leaveAt: '2026-12-19T21:50:00+09:00', homeArrive: '2026-12-20T00:15:00+09:00' });
  const data = TC.bookingPinnedData(future, NOW);
  assert.equal(data.future, true);
  assert.match(data.left, /12월 19일/);
  assert.match(data.left, /21:50 출발/);
  assert.match(data.right, /00:15/);
  assert.ok(data.parts.some((p) => p.includes('비스트로')));
  assert.ok(data.parts.some((p) => p.includes('00:20 막차')));
  const html = TC.bookingPinnedHTML(future, NOW);
  assert.match(html, /class="ai-pin"/);
  assert.doesNotMatch(html, /mv-bar/);
  assert.doesNotMatch(html, /지금 /);
});

test('detailAiButtonHTML: 활성 예약에는 "AI에게 내 일정 묻기" 단추를 내고, 취소 예약에는 숨긴다', () => {
  const active = mkBooking('b1', { status: 'confirmed' });
  const cancelled = mkBooking('b2', { status: 'cancelled' });
  const html = TC.detailAiButtonHTML(active);
  assert.match(html, /data-ai-open/);
  assert.match(html, /AI에게 내 일정 묻기/);
  assert.equal(TC.detailAiButtonHTML(cancelled), '');
});

test('pickActiveBooking: 지난 예약·취소 예약은 건너뛰고 오늘/다가오는 활성 예약 중 가장 가까운 것을 고른다', () => {
  const past = mkBooking('b-past', { status: 'completed', courseDate: '2026-12-10', leaveAt: '2026-12-10T21:50:00+09:00', homeArrive: '2026-12-11T00:15:00+09:00' });
  const cancelled = mkBooking('b-cx', { status: 'cancelled', courseDate: '2026-12-18' });
  const pending = mkBooking('b-pend', { status: 'pending_payment', courseDate: '2026-12-18' });
  const later = mkBooking('b-later', { status: 'confirmed', courseDate: '2026-12-20', leaveAt: '2026-12-20T21:50:00+09:00', homeArrive: '2026-12-21T00:15:00+09:00' });
  const sooner = mkBooking('b-soon', { status: 'confirmed', courseDate: '2026-12-19', leaveAt: '2026-12-19T21:50:00+09:00', homeArrive: '2026-12-20T00:15:00+09:00' });
  assert.equal(TC.pickActiveBooking([past, cancelled, pending], NOW), null);
  assert.equal(TC.pickActiveBooking([past, later, sooner, cancelled], NOW).booking_id, 'b-soon');
});

test('bookingBannerSummary / conciergeTripBarHTML: "예약한 일정에 대해 물어볼까요? 12월 19일 잠실 → 마곡" 및 복귀 단추', () => {
  const b = mkBooking('b-19', { courseDate: '2026-12-19', leaveAt: '2026-12-19T21:50:00+09:00', homeName: '마곡' });
  assert.equal(TC.bookingBannerSummary(b), '12월 19일 잠실 → 마곡');
  assert.equal(TC.bookingBannerText(b), '예약한 일정에 대해 물어볼까요? 12월 19일 잠실 → 마곡');
  const enterHtml = TC.conciergeTripBarHTML(b, { activeMode: false });
  assert.match(enterHtml, /data-role="trip-enter"/);
  assert.match(enterHtml, /예약한 일정에 대해 물어볼까요\?/);
  assert.match(enterHtml, /12월 19일 잠실 → 마곡/);
  const exitHtml = TC.conciergeTripBarHTML(b, { activeMode: true });
  assert.match(exitHtml, /data-role="trip-exit"/);
  assert.match(exitHtml, /새 동선 짜기/);
});
