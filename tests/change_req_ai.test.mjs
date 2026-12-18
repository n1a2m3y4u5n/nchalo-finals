// 시간 변경 요청을 AI 비서로(web/js/change-req.js, #703). 실행: node --test tests/change_req_ai.test.mjs ("type":"module" 필요)
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
globalThis.addEventListener = () => {};
const mem = new Map();
globalThis.localStorage = { getItem: (k) => (mem.has(k) ? mem.get(k) : null), setItem: (k, v) => mem.set(k, String(v)), removeItem: (k) => mem.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;
globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
Object.defineProperty(globalThis, 'navigator', { value: { language: 'ko' }, configurable: true, writable: true });
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], getElementById: () => ({}), createElement: () => ({ style: {}, setAttribute() {}, appendChild() {} }), head: { appendChild() {} }, body: { appendChild() {}, classList: { add() {}, remove() {}, toggle() {} } }, visibilityState: 'visible' };
const C = await import('../web/js/change-req.js');

const B = (checkins = []) => ({ booking_id: 'b1', status: 'confirmed', checkins, package: { stops: [
  { index: 0, shop_id: 's1', name: '유니넷(개롱역)', eta: '2026-12-19T22:46:00+09:00' },
  { index: 1, shop_id: 's2', name: '플러디', eta: '2026-12-19T23:49:00+09:00' },
  { index: 900, pickup: true, name: '배스킨라빈스' },
] } });

test('시간 변경 말 읽기: 분·시간·일찍·가게 이름·N차·시각', () => {
  assert.deepEqual(C.parseShift('30분 늦게 가도 될까?', B()), { stop_index: null, minutes: 30 });
  assert.deepEqual(C.parseShift('2차 한 시간 미뤄 줘', B()), { stop_index: 1, minutes: 60 });
  assert.deepEqual(C.parseShift('유니넷 15분 일찍 갈게요', B()), { stop_index: 0, minutes: -15 });
  assert.deepEqual(C.parseShift('플러디 12시 15분으로 바꿔 줘', B()), { stop_index: 1, minutes: 25 });
  assert.deepEqual(C.parseShift('1차 23:30으로 시간 변경', B()), { stop_index: 0, minutes: 45 });
});

test('시간 변경이 아닌 말은 지나간다', () => {
  assert.equal(C.parseShift('길이 막혀요. 늦어질 것 같아요', B()), null);
  assert.equal(C.parseShift('막차 시간 바꿔서 다시 짜 줘', B()), null);
  assert.equal(C.parseShift('술집 한 곳 더 가고 싶어', B()), null);
  assert.equal(C.parseShift('30분 늦게', B([{ stop_index: 0 }, { stop_index: 1 }])), null); // 다 체크인했으면 물을 가게가 없다
});

test('확인 카드: 체크인 전 가게만, 읽은 값이 골라져 있고, 손님 말을 사장님께 같이 보낸다', () => {
  const h = C.shiftCardHTML(B([{ stop_index: 0 }]), { stop_index: 1, minutes: 25 }, '공연이 늦게 끝나요');
  assert.doesNotMatch(h, /유니넷/); assert.doesNotMatch(h, /배스킨/);
  assert.match(h, /value="1" checked>플러디/);
  assert.match(h, /value="25" checked>25분 늦게/);
  assert.match(h, /data-note="공연이 늦게 끝나요"/);
  assert.match(h, /사장님께 요청 보내기/);
});

test('내 예약 칸은 요청이 있을 때만', () => {
  assert.equal(C.customerHTML(B(), []), '');
  const h = C.customerHTML(B(), [{ stop_index: 1, status: 'pending', minutes: 30, eta: '2026-12-19T23:49:00+09:00', want_at: '2026-12-20T00:19:00+09:00' }]);
  assert.match(h, /플러디/); assert.match(h, /사장님 답을 기다려요/); assert.doesNotMatch(h, /data-cr-open/);
});
