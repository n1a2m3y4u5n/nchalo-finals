// 할인 가격 표시(format.js priceHTML): 취소선 정가 → 결제가 → 할인율·할인액. 정가가 없거나 결제가 이하이면 결제가만.
// 실행: node --test tests/price_html.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;
globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [] };

// 홈 지도 가게 표시(layoutCaps): 줄여도 모든 동선의 가게 아이콘이 남고, 고르지 않은 동선도 이름(작은 알약)이 붙는다.
const { layoutCaps } = await import('../web/js/routes-map.js');
const cap = (named = true) => ({ className: 'rcap is-bare', dataset: { cap: named ? '1' : '0' } });
const pins = () => [
  { i: 0, cap: cap(), c: { x: 200, y: 200 } },
  { i: 0, cap: cap(), c: { x: 200, y: 320 } },
  { i: 1, cap: cap(), c: { x: 500, y: 200 } },
  { i: 2, cap: cap(), c: { x: 500, y: 450 } },
  { i: 2, cap: cap(), c: { x: 505, y: 455 } }, // 바로 옆에 겹친 가게
].map((x) => ({ ...x, z: 0, setZ(n) { this.z = n; } }));
const run = (z, cur = 0) => { const l = pins(); layoutCaps(l, { z, size: { x: 900, y: 700 }, cur, count: 3, width: (c) => (/is-sub/.test(c.className) ? 110 : 170) }); return l; };

test('확대 13: 점이 아니라 아이콘, 고른 동선은 알약, 나머지는 이름만 작은 알약', () => {
  const l = run(13);
  assert.equal(l[0].cap.className, 'rcap');
  assert.equal(l[2].cap.className, 'rcap is-sub');
  assert.equal(l[3].cap.className, 'rcap is-sub');
  assert.equal(l[4].cap.className, 'rcap is-dot'); // 겹친 덜 중요한 핀만 점
  assert.ok(l[0].z > l[2].z);
});
test('확대 12: 이름 없이 아이콘(고른 동선은 크게, 나머지는 작게)', () => {
  const l = run(12);
  assert.equal(l[0].cap.className, 'rcap is-bare');
  assert.equal(l[2].cap.className, 'rcap is-mini');
});
test('확대 11 이하만 점', () => {
  assert.ok(run(11).every((x) => x.cap.className === 'rcap is-dot'));
});
test('겹치는 이름표는 덜 중요한 쪽이 아이콘만 남는다', () => {
  const l = pins();
  l[2].c = { x: 230, y: 200 }; // 고른 동선 알약 자리 위
  layoutCaps(l, { z: 16, size: { x: 900, y: 700 }, cur: 0, count: 3, width: () => 170 });
  assert.equal(l[0].cap.className, 'rcap');
  assert.match(l[2].cap.className, /is-(bare|dot)/);
});
