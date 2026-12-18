// 콘솔 '오늘 밤 할 일'(web/js/views/console/tonight.js): 행사 고르기와 출구 묶기. 실행: node --test tests/tonight.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], getElementById: () => null, visibilityState: 'visible' };
const T = await import('../web/js/views/console/tonight.js');

const ev = (id, end, att, start = end) => ({ id, start, end, venue_code: 'POI109', expected_attendance: att });

test('오늘 행사가 있으면 관객 많은 오늘 행사', () => {
  const r = T.pickEvent([ev('small', '2026-12-18T21:00:00+09:00', 150), ev('big', '2026-12-18T22:00:00+09:00', 9000), ev('next', '2026-12-19T20:30:00+09:00', 7000)], '2026-12-18');
  assert.equal(r.ev.id, 'big'); assert.equal(r.when, 'today');
});

test('오늘이 없으면 앞으로 가장 가까운 큰 행사(지난 행사·150명 공연은 건너뜀)', () => {
  const r = T.pickEvent([ev('past', '2026-12-12T21:00:00+09:00', 11000), ev('tiny', '2026-12-19T12:00:00+09:00', 150), ev('e4', '2026-12-19T20:30:00+09:00', 7000), ev('e5', '2026-12-24T22:00:00+09:00', 30000)], '2026-12-18');
  assert.equal(r.ev.id, 'e4'); assert.equal(r.when, 'next');
});

test('행사가 없으면 null', () => {
  assert.deepEqual(T.pickEvent([], '2026-12-18'), { ev: null, when: null });
});

test('출구별로 인원을 더하고 먼저 여는 출구부터', () => {
  const s = (id, nm, t, n) => ({ id, size: n, release_time: `2026-12-19T${t}:00+09:00`, exit: { name: nm, approx: true } });
  const g = T.exitsOf([s('S3', '서쪽', '20:45', 100), s('S1', '남쪽', '20:30', 100), s('S2', '남쪽', '20:30', 100), s('S4', '서쪽', '20:50', 100)]);
  assert.deepEqual(g.map((x) => [x.name, x.people]), [['남쪽', 200], ['서쪽', 200]]);
  assert.equal(g[1].first.slice(11, 16), '20:45'); assert.equal(g[1].last.slice(11, 16), '20:50');
});

test('쿠폰 구역: 구역 인원 × 수용 예상을 더한다(없는 구역은 뺀다)', () => {
  const s = (size, up) => ({ size, coupon: up == null ? null : { expected_uptake: up } });
  const r = T.couponShift([s(1000, null), s(1000, 0.5), s(1000, 0.25)]);
  assert.equal(r.sections.length, 2); assert.equal(r.total, 2000); assert.equal(r.people, 750);
});
