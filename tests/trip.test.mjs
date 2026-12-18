// 탑승권 공용 값(web/js/trip.js): 차수, 출발지 이름, 출발·귀가·소요 시간. 실행: node --test tests/trip.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], visibilityState: 'visible' };
const T = await import('../web/js/trip.js');

const plan = {
  id: 'pkg-1', area: 'jamsil',
  stops: [
    { kind: 'anchor', name: '올림픽공원', depart: '2026-12-18T21:50:00+09:00', arrive: '2026-12-18T18:00:00+09:00' },
    { kind: 'alley', name: '비스트로', arrive: '2026-12-18T22:10:00+09:00' },
    { kind: 'alley', name: '플러디', arrive: '2026-12-18T23:00:00+09:00' },
    { kind: 'home', name: '집', arrive: '2026-12-19T00:32:00+09:00' },
  ],
  home_plan: { mode: 'subway', station: '한성백제', last_train: '00:51' },
};

test('차수는 가게만 1차부터 센다', () => {
  assert.equal(T.ordinal(0), '1차');
  const b = T.bookingFromPackage(plan, { party: 2, homeName: '마곡' });
  assert.deepEqual(b.package.stops.map((s) => s.index), [0, 1]); // 공연장·집은 가게가 아니다
  assert.equal(b.package.origin.name, '올림픽공원');
});

test('귀가 시각은 계획의 집 정거장 값 하나, 소요 시간은 공연 끝에서 집까지', () => {
  const b = T.bookingFromPackage(plan, { party: 2, homeName: '마곡' });
  assert.equal(T.homeArriveOf(b), '2026-12-19T00:32:00+09:00');
  assert.equal(T.departOf(b), '2026-12-18T21:50:00+09:00');
  assert.equal(T.tripSpan(b).min, 162);
  assert.equal(T.tripSpan(b).text, '공연 끝에서 집까지 2시간 42분');
  // 출발 배정이 있으면 그 값, 도착 시각이 없으면 소요 시간 문구도 없다
  assert.equal(T.departOf({ ...b, departure: { depart_at: '2026-12-18T22:00:00+09:00' } }), '2026-12-18T22:00:00+09:00');
  const noHome = T.bookingFromPackage({ ...plan, stops: plan.stops.slice(0, 3) }, {});
  assert.equal(T.tripSpan(noHome).text, '');
});

test('출발지 이름: 홈에서 정한 이름이 먼저, 없으면 동네, 그다음 공연장 줄임 이름', () => {
  assert.equal(T.startNameOf({ event_id: 'e1', area: 'jamsil', venue: '대학로스타릿홀 5층' }), '잠실');
  assert.equal(T.startNameOf({ event_id: 'e2', area: 'x', venue: '대학로스타릿홀 5층' }), '대학로스타릿홀');
  T.rememberStartName('e2', '혜화');
  assert.equal(T.startNameOf({ event_id: 'e2', area: 'x', venue: '대학로스타릿홀 5층' }), '혜화');
  assert.equal(T.startNameOf({ event_id: 'e2', area: 'jamsil', venue: '동숭동' }), '혜화'); // 화면마다 동네 이름이 바뀌지 않는다
});
