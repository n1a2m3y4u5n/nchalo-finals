// 퇴장 순서 줄(web/js/trip.js exitWaveRowOf, #688). 실행: node --test tests/exit_wave_row.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], visibilityState: 'visible' };
globalThis.addEventListener = () => {};
const { exitWaveRowOf } = await import('../web/js/trip.js');
const { timelineHTML } = await import('../web/js/course-b.js');

const ew = { wave: 2, leave_at: '2026-12-18T22:25:00+09:00', station: '종합운동장', less_crowded: true, reward_won: 2000 };

test('퇴장 순서가 없으면 null(예전 그대로)', () => {
  assert.equal(exitWaveRowOf({ stops: [] }), null);
  assert.equal(exitWaveRowOf(null), null);
});

test('2번째 순서 · 역 덜 붐벼요 · 분산 보상', () => {
  const r = exitWaveRowOf({ exit_wave: ew });
  assert.equal(r.text, '퇴장 · 2번째 순서 · 종합운동장역 덜 붐벼요');
  assert.equal(r.t, ew.leave_at);
  assert.deepEqual(r.more, ['늦게 나가는 대신 분산 보상 2,000원']);
});

test('예약 모양(package.exit_wave)과 다 찬 순서에서 옮긴 말', () => {
  const r = exitWaveRowOf({ package: { exit_wave: { ...ew, wave: 1, reward_won: null, less_crowded: false, moved_from: 1, note: '1번째 순서는 다 찼어요 → 2번째 순서 22:25' } } });
  assert.equal(r.text, '퇴장 · 첫 번째 순서');
  assert.deepEqual(r.more, ['1번째 순서는 다 찼어요 → 2번째 순서 22:25']);
});

test('코스 타임라인 첫 줄이 퇴장 순서', () => {
  const p = { id: 'x', mode: 'event', exit_wave: ew, stops: [
    { order: 1, kind: 'anchor', name: '잠실종합운동장', arrive: '2026-12-18T18:00:00+09:00', depart: '2026-12-18T22:25:00+09:00' },
    { order: 2, kind: 'alley', name: '비스트로', arrive: '2026-12-18T22:40:00+09:00', depart: '2026-12-18T23:20:00+09:00' }], legs: [] };
  const html = timelineHTML(p, null);
  assert.match(html, /<b>퇴장<\/b> · 2번째 순서 · 종합운동장역 덜 붐벼요/);
  assert.match(html, /분산 보상 2,000원/);
  assert.match(html, />22:25</);
});
