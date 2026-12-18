// 길이 표기(web/js/format.js fmtDur). 실행: node --test tests/fmt_dur.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], visibilityState: 'visible' };
const { fmtDur } = await import('../web/js/format.js');

test('fmtDur ko', () => {
  assert.equal(fmtDur(0), '0분');
  assert.equal(fmtDur(59), '59분');
  assert.equal(fmtDur(60), '1시간');
  assert.equal(fmtDur(64), '1시간 4분');
  assert.equal(fmtDur(125), '2시간 5분');
  assert.equal(fmtDur(120), '2시간');
  assert.equal(fmtDur(59.6), '1시간');
  assert.equal(fmtDur(NaN), '—');
});
