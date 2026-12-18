import { test } from 'node:test';
import assert from 'node:assert/strict';
globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], getElementById: () => null, visibilityState: 'visible' };
const { isOver, justEnded, eventsOn, ENDED_GRACE_MIN } = await import('../web/js/date-pick.js');

const now = Date.parse('2026-12-18T21:55:00+09:00');
const ev = (id, end, extra = {}) => ({ id, end, ...extra });

test('끝난 지 30분 넘은 공연은 빠지고, 방금 끝난 공연과 아직 안 끝난 공연은 남는다', () => {
  const old = ev('a', '2026-12-18T18:50:00+09:00');
  const recent = ev('b', '2026-12-18T21:40:00+09:00');
  const later = ev('c', '2026-12-18T23:00:00+09:00');
  assert.equal(ENDED_GRACE_MIN, 30);
  assert.equal(isOver(old, now), true);
  assert.equal(isOver(recent, now), false);
  assert.equal(justEnded(recent, now), true);
  assert.equal(justEnded(later, now), false);
  assert.deepEqual(eventsOn([old, recent, later], '2026-12-18', now).map((e) => e.id), ['b', 'c']);
});

test('시연 행사와 끝 시각을 모르는 공연은 빼지 않는다', () => {
  assert.equal(isOver(ev('d', '2026-12-18T18:00:00+09:00', { is_demo: true }), now), false);
  assert.equal(isOver(ev('k', '2026-12-18T18:00:00+09:00', { times_known: false, source: 'kopis' }), now), false);
});
