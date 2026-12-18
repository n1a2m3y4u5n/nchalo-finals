// 가는 길 제휴(web/js/route-perks.js, #686). 실행: node --test tests/route_perks.test.mjs ("type":"module" 필요)
import test from 'node:test';
import assert from 'node:assert/strict';

const mem = new Map();
globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
globalThis.addEventListener = () => {};
globalThis.localStorage = { getItem: (k) => (mem.has(k) ? mem.get(k) : null), setItem: (k, v) => mem.set(k, String(v)), removeItem: (k) => mem.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;
globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
Object.defineProperty(globalThis, 'navigator', { value: { language: 'ko' }, configurable: true, writable: true });   // Node 21+ 는 navigator 가 읽기 전용 getter
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], getElementById: () => ({}), createElement: () => ({ style: {}, setAttribute() {}, appendChild() {} }), head: { appendChild() {} }, body: { appendChild() {}, classList: { add() {}, remove() {}, toggle() {} } }, visibilityState: 'visible' };
const R = await import('../web/js/route-perks.js');

const B = (extra = {}) => ({ booking_id: 'b1', status: 'confirmed', package: { origin: { name: '공연장', lat: 37.5153, lng: 127.0731 },
  stops: [{ index: 0, shop_id: 's1', name: '1차', lat: 37.5153, lng: 127.1100 }, { index: 1, shop_id: 's2', name: '2차', lat: 37.5160, lng: 127.1110 }, { index: 2, kind: 'home', name: '집' }], ...extra } });

test('오래 걷는 구간: 15분 넘는 구간만, 킥보드가 더 빠르다', () => {
  const w = R.longWalks(B(), (b, k) => (k === 0 ? 40 : 3));
  assert.equal(w.length, 1);
  assert.equal(w[0].to, '1차'); assert.equal(w[0].from, '공연장'); assert.equal(w[0].walk, 40);
  assert.ok(w[0].ride < w[0].walk, `ride ${w[0].ride}`);
});

test('픽업 매장: 마지막 가게에서 900m 안의 배스킨라빈스 중 가장 가까운 곳', () => {
  const shop = R.lastShopOf(B());
  assert.equal(shop.name, '2차');
  const rows = [{ name: '배스킨라빈스 먼점', lat: 37.53, lng: 127.12 }, { name: '배스킨라빈스 가까운점', lat: 37.5165, lng: 127.1115 }, { name: '다른 가게', lat: 37.5161, lng: 127.1111 }];
  const s = R.nearestStore(rows, shop);
  assert.equal(s.name, '배스킨라빈스 가까운점'); assert.ok(s.walk >= 1 && s.walk <= 3);
  assert.equal(R.nearestStore([{ name: '배스킨라빈스 먼점', lat: 37.53, lng: 127.12 }], shop), null);
});

test('준비 시각: 예정이면 나서는 시각+걷기, 예정이 지나면 지금 기준으로 미루고, 출발을 누르면 그 시각에 고정', () => {
  const out = Date.parse('2026-12-19T23:00:00+09:00');
  const night = () => ({ stops: [{ s: { index: 0 }, out: out - 3600000 }, { s: { index: 1 }, out }] });
  const pk = { store: { name: '배스킨라빈스', walk: 6 } };
  const before = R.readyAt(B(), pk, out - 20 * 60000, night);
  assert.equal(before.at, out - 5 * 60000); assert.equal(before.shifted, false); // 마지막 가게를 6+5분 일찍 나서 원래 시각에 픽업을 마친다
  const late = R.readyAt(B(), pk, out + 20 * 60000, night);
  assert.equal(late.at, out + 26 * 60000); assert.equal(late.shifted, true);
  const left = R.readyAt(B(), { ...pk, leftAt: out + 5 * 60000 }, out + 30 * 60000, night);
  assert.equal(left.at, out + 11 * 60000); assert.equal(left.shifted, false);
});

test('칸: 광고·시연 예시 표시, 픽업 저장·취소', () => {
  const h = R.perksHTML(B(), { walks: [{ k: 0, from: '공연장', to: '1차', walk: 40, ride: 12 }], store: { name: '배스킨라빈스 가까운점', walk: 2 } });
  assert.match(h, /광고/); assert.match(h, /시연 예시\(제휴 전\)/); assert.match(h, /킥보드로 약 12분/); assert.match(h, /픽업 요청/); assert.doesNotMatch(h, /type="radio"/); // 메뉴 고르기 없음
  R.savePickup('b1', { store: { name: '배스킨라빈스 가까운점', walk: 2 } });
  assert.equal(R.loadPickup('b1').store.name, '배스킨라빈스 가까운점');
  R.savePickup('b1', null);
  assert.equal(R.loadPickup('b1'), null);
});

test('?ads=0 이면 이동 중 줄도 없다', () => {
  globalThis.location.search = '?ads=0';
  assert.equal(R.walkSheetPerksHTML(B(), { walking: true, walkCur: 30, next: B().package.stops[0] }), '');
  globalThis.location.search = '';
  assert.match(R.walkSheetPerksHTML(B(), { walking: true, walkCur: 30, next: B().package.stops[0] }), /킥보드로 약/);
});

test('픽업을 요청하면 마지막 가게 뒤 정거장으로 들어가고, 취소하면 빠진다', () => {
  const b = B();
  assert.equal(R.withPickup(b), b);
  R.savePickup('b1', { store: { name: '배스킨라빈스 가까운점', lat: 37.5165, lng: 127.1115, walk: 2 } });
  const v = R.withPickup(b, Date.parse('2026-12-19T22:00:00+09:00'));
  const names = v.package.stops.map((s) => s.name);
  assert.deepEqual(names, ['1차', '2차', '배스킨라빈스 가까운점', '집']);
  const p = v.package.stops[2];
  assert.ok(p.pickup && !p.shop_id && p.lat === 37.5165);
  assert.ok(Date.parse(p.depart) > Date.parse(p.eta));
  assert.equal(R.lastShopOf(v).name, '2차');          // 픽업 정거장은 가게로 세지 않는다
  assert.equal(R.bare(v).package.stops.length, 3);
  assert.equal(R.withPickup(v).package.stops.filter((s) => s.pickup).length, 1); // 두 번 넣지 않는다
  R.savePickup('b1', null);
  assert.equal(R.withPickup(b).package.stops.length, 3);
});

test('킥보드 탈게요: 그 구간 분이 줄고(앞 가게에 더 머묾), 예상 요금은 사람 수만큼, 걷기로 되돌리기', async () => {
  const RC = await import('../web/js/ride-choice.js');
  const N = await import('../web/js/my-night.js');
  const b = { ...B(), party_size: 2 };
  const walk = N.walkMin(b, 0);
  assert.equal(N.legMin(b, 0), walk);
  assert.equal(RC.toggleRide('b1', 0), true);
  assert.equal(N.legMin(b, 0), RC.rideMin(walk));
  assert.ok(N.legMin(b, 0) < walk || walk <= 3);
  const w = R.longWalks(b, () => 40);
  assert.equal(w[0].on, true); assert.equal(w[0].ride, RC.rideMin(40));
  const h = R.perksHTML(b, { walks: w, pk: { store: { name: '배스킨라빈스', walk: 3 } } });
  assert.match(h, /지쿠 킥보드 \d+분 · 코스에 넣었어요/); assert.match(h, /걸어갈게요/);
  assert.match(h, new RegExp(`예상 ${RC.rideFare(RC.rideMin(40), 2).toLocaleString('ko-KR')}원\\(2대\\)`));
  assert.match(h, /가는 길 예상 비용/); assert.match(h, /픽업 19,900원\(쿼터 기준\)/); assert.match(h, /출처/);
  assert.equal(RC.toggleRide('b1', 0), false);
  assert.equal(N.legMin(b, 0), walk);
  assert.equal(RC.rideFare(10, 2), 3600);
});
