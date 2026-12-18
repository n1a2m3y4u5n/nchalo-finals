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

const { priceHTML, discountPct } = await import('../web/js/format.js');
const { listPerPerson, perPerson } = await import('../web/js/routes-map.js');

test('할인: 원래 가격(취소선) → 할인 가격 → 할인 정보 순서로 모두 그린다', () => {
  const h = priceHTML({ list: 31650, pay: 27150, per: '1인 기준' });
  assert.match(h, /<s class="pv-list"[^>]*>31,650원<\/s>/);
  assert.match(h, /<b class="pv-pay">27,150원<\/b>/);
  assert.match(h, /<b class="pv-rate"[^>]*>14% 할인<\/b>/);
  assert.match(h, /4,500원 할인/);
  assert.match(h, /pv-per">1인 기준</);
  assert.match(h, /정가 31,650원, 할인 가격 27,150원, 14% 할인, 4,500원 할인/);
  assert.ok(h.indexOf('pv-list') < h.indexOf('pv-pay'), '원래 가격이 할인 가격보다 먼저');
  assert.ok(h.indexOf('pv-pay') < h.indexOf('pv-rate'), '할인 가격이 할인율보다 먼저');
  assert.ok(h.indexOf('pv-rate') < h.indexOf('pv-off'), '할인율이 아낀 금액보다 먼저');
});

test('off:false 면 할인액 문구를 빼고, big 이면 pv-big', () => {
  const h = priceHTML({ list: 19000, pay: 15200, off: false, big: true });
  assert.doesNotMatch(h, /pv-off/);
  assert.doesNotMatch(h, /pv-deal-line/);
  assert.match(h, /pv-big/);
  assert.match(h, /20%/);
});

test('big:true 이고 off:true 면 할인 정보 줄(pv-deal-line)이 내려간다', () => {
  const h = priceHTML({ list: 29550, pay: 26950, per: '1인 기준', big: true, save: true });
  assert.match(h, /pv-deal-line/);
  assert.match(h, /8% 할인/);
  assert.match(h, /2,600원 아껴요/);
});

test('정가가 없거나 결제가 이하이면 결제가만', () => {
  for (const list of [undefined, null, NaN, 27150, 20000]) {
    const h = priceHTML({ list, pay: 27150 });
    assert.match(h, /27,150원/);
    assert.doesNotMatch(h, /pv-list|pv-rate|pv-off|<s[ >]/);
  }
});

test('결제가가 없으면 줄표', () => {
  assert.match(priceHTML({ list: 1000 }), /dash/);
  assert.match(priceHTML({}), /dash/);
});

test('1% 미만 할인은 퍼센트를 빼고 정가·할인액만', () => {
  const h = priceHTML({ list: 100000, pay: 99900 });
  assert.doesNotMatch(h, /pv-rate/);
  assert.match(h, /100원 할인/);
});

test('1인 정가: 서버가 합계(per_person false)로 주면 나눈다', () => {
  const pkg = { price: { list_total: 63300, package_total: 54300, per_person: false } };
  assert.equal(listPerPerson(pkg, 2), 31650);
  assert.equal(perPerson(pkg, 2), 27150);
  assert.equal(listPerPerson({ price: { package_total: 1 } }), null);
  assert.equal(listPerPerson({ price: { list_total: 39550, package_total: 32450 } }, 2), 39550);
});

test('save: 코스 합계는 "N원 아껴요"(순절약액), 가게 하나는 "N원 할인"', () => {
  const pkg = priceHTML({ list: 45050, pay: 40150, save: true });
  assert.match(pkg, /10% 할인/);
  assert.match(pkg, /4,900원 아껴요/);
  assert.doesNotMatch(pkg, /4,900원 할인/);
  assert.match(pkg, /정가 45,050원, 할인 가격 40,150원, 10% 할인, 4,900원 아껴요/);
  assert.match(priceHTML({ list: 7000, pay: 6000 }), /1,000원 할인/);
});

test('discountPct: 실제 금액에서 소수 버림, 같은 값을 모든 화면이 쓴다', () => {
  assert.equal(discountPct(7000, 6000), 14);          // 14.28
  assert.equal(discountPct(10000, 7100), 29);         // 부동소수 28.999… 로 틀리지 않는다
  assert.equal(discountPct(39550, 32450), 17);        // 17.95 → 18 로 부풀리지 않는다
  assert.equal(discountPct(1000, 1000), 0);
  assert.equal(discountPct(null, 500), 0);
  assert.match(priceHTML({ list: 7000, pay: 6000 }), /pv-rate"[^>]*>14% 할인</);
});
