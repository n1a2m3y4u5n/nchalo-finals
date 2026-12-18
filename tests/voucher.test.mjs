// 금액권(#698): 화면 계산(web/js/voucher.js)이 서버 engine/voucher.apply_faces 와 같은 값을 낸다.
// 실행: node --test tests/voucher.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;
globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [] };

const V = await import('../web/js/voucher.js');

const VC = { face: 15000, options: [10000, 15000, 20000], kind: 'restaurant', line: '금액권 · 메뉴는 가게에서 자유롭게 골라요' };
const PKG = {
  id: 'pkg-v',
  stops: [
    { order: 1, kind: 'anchor', name: '출발' },
    { order: 2, kind: 'alley', poi_kind: 'restaurant', name: '새마을상회', item: { name: '금액권 1.5만 원', list: 15000, package: 11200, discount_rate: 0.25, shop_rate: 0.1, split: { shop: 1500, partner: 2300 }, voucher: VC } },
    { order: 3, kind: 'alley', poi_kind: 'escape_room', activity: true, name: '방탈출', item: { name: '방탈출 1인', list: 22000, package: 19800, discount_rate: 0.1 } },
  ],
  price: { list_total: 38500, package_total: 32500, saving: 6000, breakdown: [
    { name: '새마을상회 · 금액권 1.5만 원', list: 15000, package: 11200, order: 2, voucher: VC },
    { name: '방탈출 · 방탈출 1인', list: 22000, package: 19800 },
    { name: '서비스 이용료', list: 0, package: 1500 },
  ] },
};

test('액면 표기', () => {
  assert.equal(V.faceLabel(15000), '금액권 1.5만 원');
  assert.equal(V.faceLabel(20000), '금액권 2만 원');
  assert.equal(V.faceLabel(8000), '금액권 8,000원');
});

test('액면을 바꾸면 그 정거장과 합계만 바뀐다(서버와 같은 계산)', () => {
  const q = V.withFaces(PKG, { 2: 20000 });
  const it = q.stops[1].item;
  assert.equal(it.list, 20000);
  assert.equal(it.package, 15000);            // 20,000 × 0.75
  assert.equal(it.split.shop + it.split.partner, 5000);
  assert.equal(q.price.list_total, 43500);
  assert.equal(q.price.package_total, 36300);
  assert.equal(q.price.breakdown[0].package, 15000);
  assert.equal(q.stops[2].item.list, 22000);   // 놀거리는 그대로
});

test('선택지에 없는 값·놀거리는 무시', () => {
  assert.equal(V.withFaces(PKG, { 2: 12345 }), PKG);
  assert.equal(V.withFaces(PKG, { 3: 10000 }), PKG);
});

test('상세 select: 칩·배지 없이 기본 select, 고른 값 표시', () => {
  const html = V.faceSelectHTML(PKG.stops[1]);
  assert.match(html, /<select class="vc-pick" data-voucher="2"/);
  assert.match(html, /value="15000" selected/);
  assert.doesNotMatch(html, /chip|badge|pill|세트/);
});
