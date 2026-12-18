// 고속철도 귀가(#628): ui.js homePlan/homePlanHTML 이 intercity.hsr 의 막차 줄을 그대로 그린다.
// 실행: node --test tests/hsr_home.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;
globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [] };

const { homePlan, homePlanHTML } = await import('../web/js/ui.js');

const opt = (o) => ({ origin_name: '수서역', kind: 'KTX', dest_name: '부산역', text: '수서역 KTX 22:40 → 부산 01:08 · 47,800원 · 막차', ...o });
const pkg = (hsr, message) => ({ home_plan: { mode: 'intercity', intercity: { terminal: '수서역', kind: 'KTX', lines: '경부선', message, hsr } } });

test('막차를 탈 수 있으면 제목·막차 줄·안내 문장', () => {
  const p = pkg({ catchable: true, dest_name: '부산역', options: [opt(), opt({ origin_name: '서울역', text: '서울역 KTX 22:28 → 부산 01:04 · 54,400원 · 막차' })] }, '수서역에 22:10까지 도착하면 KTX 막차(22:40)를 탈 수 있어요.');
  const h = homePlan(p);
  assert.equal(h.v, '수서역에서 KTX로 부산역까지');
  assert.equal(h.rows.length, 2);
  const html = homePlanHTML(p);
  assert.match(html, /수서역 KTX 22:40 → 부산 01:08 · 47,800원 · 막차/);
  assert.match(html, /탈 수 있어요/);
  assert.doesNotMatch(html, /class="home-plan hsr warn"/);
});

test('놓치면 경고 모양, 운임이 없으면 그 칸을 뺀 줄 그대로', () => {
  const p = pkg({ catchable: false, dest_name: '강릉역', options: [opt({ dest_name: '강릉역', text: '청량리역 KTX-이음 22:34 → 강릉 00:05 · 막차' })] }, '막차를 놓쳐요.');
  const html = homePlanHTML(p);
  assert.match(html, /home-plan hsr warn/);
  assert.match(html, /청량리역 KTX-이음 22:34 → 강릉 00:05 · 막차/);
  assert.doesNotMatch(html, /원 · 막차/);
});

test('고속철도 자료가 없으면 기존 터미널 안내', () => {
  const h = homePlan({ home_plan: { mode: 'intercity', intercity: { terminal: '동서울터미널', kind: '시외·고속버스', message: 'x' } } });
  assert.match(h.v, /동서울터미널까지/);
  assert.equal(h.rows, undefined);
});

// ---- #665: 대중교통 카드는 전체 시간, 걷기 1분 미만이면 "역 바로 앞"
const { homeModes } = await import('../web/js/home-modes.js');
const { walkSummary } = await import('../web/js/trip.js');

const hpOf = (extra = {}) => ({ mode: 'intercity', route: { route_minutes: 31, fare_won: 1550 }, last_mile: { mode: 'walk', from: '부산역', distance_km: 0, minutes: 0 },
  intercity: { terminal: '수서역', kind: 'KTX', hsr: { options: [opt()], catchable: true, trip: { total_min: 250, fare_won: 49350, local_fare_won: 1550, ktx_fare_won: 47800 } } }, ...extra });

test('대중교통 카드: 역까지 31분이 아니라 전체 시간과 KTX 포함 운임', () => {
  const m = homeModes(hpOf()).find((x) => x.key === 'transit');
  assert.equal(m.time, '약 4시간 10분');
  assert.equal(m.cost, '49,350원');
  assert.equal(m.note, 'KTX 포함');
});

test('KTX 운임을 모르면 별도라고 적는다, 막차를 놓치면 그 사실', () => {
  const h = hpOf();
  h.intercity.hsr.trip = { total_min: 250, local_fare_won: 1550 };
  assert.equal(homeModes(h).find((x) => x.key === 'transit').note, 'KTX 운임은 별도');
  const miss = hpOf();
  delete miss.intercity.hsr.trip;
  miss.intercity.hsr.catchable = false;
  const m = homeModes(miss).find((x) => x.key === 'transit');
  assert.equal(m.time, '31분');
  assert.match(m.note, /막차를 놓쳐요/);
});

test('걷기 1분 미만·100m 미만은 "바로 앞", 택시·긴 걷기는 그대로', () => {
  assert.equal(walkSummary({ rawMin: 0, rawDistM: 0, alightName: '부산역' }).subText, '부산역 바로 앞');
  assert.equal(walkSummary({ rawMin: 3, rawDistM: 60, alightName: '부산역' }).walkMin, 0);
  assert.match(walkSummary({ rawMin: 6, rawDistM: 450, alightName: '부산역' }).subText, /걸어서 6분/);
});
