// 숨은 핫플·핫플 표기(#651): 종류 줄에 글자로만 붙는다(칩·배지 없음), 결제 내역에 한 줄, 낙인 말 없음.
// 실행: node --test tests/tier_label.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;
globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [] };

const { tierWord, withTier } = await import('../web/js/tier-word.js');
const { timelineHTML, payListHTML } = await import('../web/js/course-b.js');
const { fundingParts } = await import('../web/js/price.js');
const { bookingFromPackage } = await import('../web/js/trip.js');

const PKG = {
  id: 'pkg-t',
  stops: [
    { order: 1, kind: 'anchor', name: '올림픽공원', depart: '2026-12-18T21:10:00+09:00' },
    { order: 2, kind: 'alley', poi_kind: 'karaoke', activity: true, activity_label: '코인노래방 1시간', name: '도깨비코인노래방', tier: 'hidden', arrive: '2026-12-18T21:26:00+09:00', depart: '2026-12-18T22:26:00+09:00', dwell_min: 60, item: { list: 10000, package: 7500 } },
    { order: 3, kind: 'alley', poi_kind: 'restaurant', name: '새마을상회', biz: '고깃집', tier: 'hot', arrive: '2026-12-18T22:35:00+09:00', depart: '2026-12-18T23:35:00+09:00', dwell_min: 60, item: { list: 15000, package: 13500 } },
    { order: 4, kind: 'home', name: '집', arrive: '2026-12-19T00:10:00+09:00' },
  ],
  legs: [],
  price: {
    list_total: 25000, package_total: 21000, saving: 4000, saving_rate: 0.16,
    tier_line: '숨은 핫플 도깨비코인노래방을 들러서 핫플 새마을상회도 10% 싸게',
    breakdown: [
      { name: '도깨비코인노래방 · 1시간', list: 10000, package: 7500, funded_by: '가게 5% · 제휴·정책 지원 20%', split: { shop: 500, partner: 2000 }, tier: 'hidden' },
      { name: '새마을상회 · 1인 식사 세트', list: 15000, package: 13500, funded_by: '가게 5% · 제휴·정책 지원 5%', split: { shop: 800, partner: 700 }, tier: 'hot' },
    ],
  },
};

const BANNED = /활성화되지 않은|비활성|죽은 상권|가상|class="[^"]*(chip|badge|pill)/;

test('등급 단어는 종류 줄 앞에 글자로만 붙는다', () => {
  assert.equal(tierWord({ tier: 'hidden' }), '숨은 핫플');
  assert.equal(tierWord({ tier: 'hot' }), '핫플');
  assert.equal(tierWord({ tier: 'normal' }), '');
  assert.equal(withTier({ tier: 'hidden' }, '노래방'), '숨은 핫플 · 노래방');
  assert.equal(withTier({ tier: 'hot' }, '고깃집'), '핫플 · 고깃집');
  assert.equal(withTier({}, '카페'), '카페');
});

test('진행 막대(코스 타임라인)에 "숨은 핫플 · 종류" 글자', () => {
  const html = timelineHTML(PKG, null);
  assert.match(html, /숨은 핫플 · /);
  assert.match(html, /핫플 · /);
  assert.doesNotMatch(html, BANNED);
});

test('결제 내역에 한 줄, 재원은 가게와 제휴·정책 지원으로 나뉜다', () => {
  const html = payListHTML(PKG, { list: 25000, pay: 21000, save: 4000 }, (v) => v, null);
  assert.match(html, /숨은 핫플 도깨비코인노래방을 들러서 핫플 새마을상회도 10% 싸게/);
  assert.doesNotMatch(html, BANNED);
  const parts = Object.fromEntries(fundingParts(PKG.price).map((p) => [p.cat, p.amount]));
  assert.equal(parts.shop, 1300);
  assert.equal(parts.partner, 2700);
  assert.equal(parts.shop + parts.partner, PKG.price.list_total - PKG.price.package_total);
});

test('내 예약(탑승권) 정거장에 등급이 실린다', () => {
  const b = bookingFromPackage(PKG);
  const shops = (b.package.stops || []).filter((s) => s.tier);
  assert.ok(shops.length >= 2);
  assert.deepEqual(shops.map((s) => s.tier), ['hidden', 'hot']);
});
