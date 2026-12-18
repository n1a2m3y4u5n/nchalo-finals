// 따릉이 구간 한 줄(web/js/format.js bikeDockText): 대여소 이름은 늘, 대수는 알고 15분 안일 때만. 실행: node --test tests/bike_dock_text.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = globalThis;
globalThis.location = { search: '', hash: '', href: 'http://x/' };
const mem = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) }; };
globalThis.localStorage = mem();
globalThis.sessionStorage = mem();
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [] };
const { bikeDockText } = await import('../web/js/format.js');

const leg = (o) => ({ mode: 'bike', bike_from: '혜화역 3번출구 앞', ...o });

test('대수를 모르면 대여소 이름만', () => {
  assert.equal(bikeDockText(leg({})), '혜화역 3번출구 앞 대여소');
});
test('대수를 알고 방금 받았으면 지금 자전거 N대', () => {
  assert.equal(bikeDockText(leg({ bike_from_avail: 7, as_of: new Date().toISOString() })), '혜화역 3번출구 앞 대여소 · 지금 자전거 7대');
});
test('15분 넘게 지난 대수는 숨긴다', () => {
  assert.equal(bikeDockText(leg({ bike_from_avail: 7, as_of: new Date(Date.now() - 20 * 60000).toISOString() })), '혜화역 3번출구 앞 대여소');
});
test('따릉이가 아니면 빈 문자열', () => {
  assert.equal(bikeDockText({ mode: 'walk', bike_from: 'x' }), '');
  assert.equal(bikeDockText(null), '');
});
