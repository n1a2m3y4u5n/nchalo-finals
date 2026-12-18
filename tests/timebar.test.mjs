// 상세 진행 막대(timebar.js): 가게(아이콘·짧은 이름·시작 시각·머무는 시간), 이동(아이콘·분), 귀가 선택 반영, 막차·지금 표시.
// 실행: node --test tests/timebar.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;
globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [] };

const { timeBarHTML, shortShopName } = await import('../web/js/timebar.js');
const { withHomePick } = await import('../web/js/course-b.js');

const SAMPLE_PKG = {
  id: 'pkg-test-1',
  stops: [
    { order: 1, kind: 'anchor', name: '올림픽공원', depart: '2026-12-18T21:10:00+09:00' },
    { order: 2, kind: 'alley', poi_kind: 'restaurant', name: '비스트로 베네토 송파점', arrive: '2026-12-18T21:26:00+09:00', depart: '2026-12-18T22:26:00+09:00', dwell_min: 60 },
    { order: 3, kind: 'alley', poi_kind: 'cafe', name: '이디야(성산점)', arrive: '2026-12-18T22:30:00+09:00', depart: '2026-12-18T23:05:00+09:00', dwell_min: 35 },
    { order: 4, kind: 'home', name: '마곡나루역', arrive: '2026-12-19T00:38:00+09:00' },
  ],
  legs: [
    { from: 1, to: 2, mode: 'walk', minutes: 16 },
    { from: 2, to: 3, mode: 'bike', minutes: 4 },
    { from: 3, to: 4, mode: 'subway', minutes: 93 },
  ],
  home_plan: {
    mode: 'subway',
    last_train: '23:59',
    home_options: [
      {
        kind: 'fastest', default: true, depart_at: '2026-12-18T23:05:00+09:00', arrive_at: '2026-12-19T00:38:00+09:00',
        total_min: 93, last_departure: '23:59', sections: [{ mode: 'subway', minutes: 93, line: '9호선' }],
      },
    ],
    taxi: { minutes: 45, fare_won: 32000 },
    car: { minutes: 40, fuel_won: 4000, toll_won: 0 },
  },
};

test('shortShopName: 괄호·지점 꼬리를 덜어낸다', () => {
  assert.equal(shortShopName({ name: '이디야(성산점)' }), '이디야');
  assert.equal(shortShopName({ name: '비스트로 베네토 송파점' }), '비스트로 베네토');
  assert.equal(shortShopName({ name: '플러디' }), '플러디');
});

test('진행 막대: 가게(아이콘·짧은 이름·시작 시각·머무는 시간), 이동, 귀가, 막차 표시를 모두 그린다', () => {
  const h = timeBarHTML(SAMPLE_PKG, { now: Date.parse('2026-12-18T18:00:00+09:00') });
  assert.match(h, /21:10 출발/);
  assert.match(h, /00:38 집/);
  assert.match(h, /pin-meat\.svg/);
  assert.match(h, /pin-dessert\.svg/);
  assert.match(h, /비스트로 베네토/);
  assert.doesNotMatch(h, /송파점/);
  assert.match(h, /이디야/);
  assert.doesNotMatch(h, /성산점/);
  assert.match(h, /21:26/);
  assert.match(h, /1시간/);
  assert.match(h, /22:30/);
  assert.match(h, /35분/);
  assert.match(h, /16분/);
  assert.match(h, /4분/);
  assert.match(h, /1시간 33분/);
  assert.match(h, /has-last/);
  assert.match(h, /막차 23:59/);
  assert.doesNotMatch(h, /has-now/);
});

test('지금 시각이 코스 시간 안이면 지금 표시가 들어간다', () => {
  const h = timeBarHTML(SAMPLE_PKG, { now: Date.parse('2026-12-18T22:00:00+09:00') });
  assert.match(h, /has-now/);
  assert.match(h, /tb-tick is-now/);
  assert.match(h, />지금</);
});

test('집까지 가는 방법에서 택시·자차를 고르면 귀가 구간 수단과 시간·도착 시각이 바뀐다', () => {
  const taxiPkg = withHomePick(SAMPLE_PKG, 1); // synth taxi: 45분, 23:50 도착
  const ht = timeBarHTML(taxiPkg, { now: Date.parse('2026-12-18T18:00:00+09:00') });
  assert.match(ht, /tb-seg-home m-taxi/);
  assert.match(ht, /45분/);
  assert.match(ht, /23:50 집/);

  const carPkg = withHomePick(SAMPLE_PKG, 2); // synth car: 40분, 23:45 도착
  const hc = timeBarHTML(carPkg, { now: Date.parse('2026-12-18T18:00:00+09:00') });
  assert.match(hc, /tb-seg-home m-car/);
  assert.match(hc, /40분/);
  assert.match(hc, /23:45 집/);
});

test('home_options 가 없어도 기존 귀가 구간(legs) 정보로 귀가 막대를 그린다', () => {
  const bare = { ...SAMPLE_PKG, home_plan: null };
  const h = timeBarHTML(bare, { now: Date.parse('2026-12-18T18:00:00+09:00') });
  assert.match(h, /tb-seg-home m-subway/);
  assert.match(h, /1시간 33분/);
  assert.match(h, /00:38 집/);
  assert.doesNotMatch(h, /has-last/);
});
