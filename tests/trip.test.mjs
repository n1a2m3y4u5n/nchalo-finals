// 탑승권 공용 값(web/js/trip.js): 차수, 출발지 이름, 출발·귀가·소요 시간. 실행: node --test tests/trip.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const store = new Map();
const sstore = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = { getItem: (k) => (sstore.has(k) ? sstore.get(k) : null), setItem: (k, v) => sstore.set(k, String(v)), removeItem: (k) => sstore.delete(k) };
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], visibilityState: 'visible' };
globalThis.addEventListener = () => {};
const T = await import('../web/js/trip.js');
const { ticketHTML, lastTrainBlock } = await import('../web/js/my-ticket.js');
const { nightOf, courseHTML } = await import('../web/js/my-night.js');
const { arriveAt } = await import('../web/js/course-b.js');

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

const stripTags = (html) => html.replace(/<[^>]+>/g, '').replace(/\s+/g, ' ').trim();

test('탑승권과 내 예약이 같은 귀가 시각·마지막 도보 분·거리·첫 줄 문구를 낸다', () => {
  const bk = {
    booking_id: 'b_same_1', code: 'ABC234', status: 'confirmed', party_size: 2, event_id: 'ev-daehangno',
    checkins: [], departure: null, qr: { url: 'http://x/#/checkin/t_1.sig' },
    package: {
      package_id: 'pkg-1', area: 'auto', mode: 'event',
      leave_at: '2026-12-18T20:20:00+09:00',
      origin: { name: '대학로스타릿홀 5층', lat: 37.582, lng: 127.002 },
      stops: [
        { index: 0, name: '혜화식당', category: '한식', eta: '2026-12-18T20:30:00+09:00', lat: 37.583, lng: 127.001 },
        { index: 1, name: '혜화카페', category: '카페', eta: '2026-12-18T21:20:00+09:00', lat: 37.584, lng: 127.000 },
      ],
      // 의도적으로 home.arrive_iso(22:27)·walk_min(7)이 home_options 실제 구간(22:28, 5분·440m)과 어긋난 예전/소수점 상태
      home: { name: '성수', label: '집', lat: 37.546, lng: 127.058, station: '성수', walk_min: 7, arrive: '22:27', arrive_iso: '2026-12-18T22:27:36+09:00' },
      home_plan: {
        mode: 'subway', station: '혜화', last_train: '00:49', leave_by: '2026-12-18T21:55:00+09:00',
        home_options: [
          {
            kind: 'fastest', default: true,
            depart_at: '2026-12-18T21:55:00+09:00', arrive_at: '2026-12-18T22:28:00+09:00', total_min: 33,
            sections: [
              { mode: 'walk', minutes: 4.0, distance_m: 300, to_name: '혜화' },
              { mode: 'subway', line: '4호선', from_name: '혜화', to_name: '동대문역사문화공원', minutes: 6.0, stops: 2 },
              { mode: 'subway', line: '2호선', from_name: '동대문역사문화공원', to_name: '성수', minutes: 12.0, stops: 5 },
              { mode: 'walk', minutes: 5.4, distance_m: 440, from_name: '성수', to_name: '집' },
            ],
          },
          {
            kind: 'taxi', default: false,
            depart_at: '2026-12-18T21:55:00+09:00', arrive_at: '2026-12-18T22:13:00+09:00', total_min: 18, fare_won: 14200,
            sections: [{ mode: 'taxi', minutes: 18, from_name: '혜화카페', to_name: '집' }],
          },
        ],
      },
    },
  };

  const hs = T.homeSummaryOf(bk);
  assert.equal(hs.arriveIso, '2026-12-18T22:28:00+09:00');
  assert.equal(hs.walkMin, 5);
  assert.equal(hs.walkDistM, 440);
  assert.equal(hs.alightName, '성수역');
  assert.equal(arriveAt(bk.package, null), hs.arriveIso);

  const tk = stripTags(ticketHTML(bk));
  const my = stripTags(courseHTML(bk, nightOf(bk, Date.parse('2026-12-18T19:00:00+09:00'))));
  assert.ok(tk.includes('22:28'), `탑승권 도착 시각 불일치: ${tk}`);
  assert.ok(!tk.includes('22:27'), `탑승권에 예전 22:27 이 남아 있음: ${tk}`);
  assert.ok(tk.includes('성수역에서 걸어서 5분 · 440m'), `탑승권 도보 문구 불일치: ${tk}`);
  assert.ok(!tk.includes('7분'), `탑승권에 직선 어림 7분이 남아 있음: ${tk}`);
  assert.ok(my.includes('22:28 집 · 도착'), `내 예약 도착 시각 불일치: ${my}`);
  assert.ok(my.includes('22:23 성수역 · 내려요'), `내 예약 하차 시각이 22:28-5분=22:23 이어야 함: ${my}`);
  assert.ok(my.includes('걷기 5분 · 440m'), `내 예약 도보 문구 불일치: ${my}`);

  // 첫 줄 표현: 공연이 있는 코스는 두 화면 모두 "공연 끝 · 대학로스타릿홀"
  assert.equal(T.startRowOf(bk).text, '공연 끝 · 대학로스타릿홀');
  assert.ok(tk.includes('공연 끝 · 대학로스타릿홀'), `탑승권 첫 줄 불일치: ${tk}`);
  assert.ok(my.includes('공연 끝 · 대학로스타릿홀'), `내 예약 첫 줄 불일치: ${my}`);
});

test('자차·택시 귀가를 고르면 두 화면 모두 그 선택을 따르고 역 도보를 붙이지 않는다', () => {
  const base = {
    booking_id: 'b_car_1', code: 'CAR234', status: 'confirmed', party_size: 2, event_id: 'free-mapo-2026-12-18',
    checkins: [], departure: null, qr: null,
    package: {
      package_id: 'pkg-c', area: 'mapo', mode: 'daily',
      leave_at: '2026-12-18T20:00:00+09:00',
      origin: { name: '홍대입구역 2호선', lat: 37.557, lng: 126.924 },
      stops: [{ index: 0, name: '연남식당', category: '식당', eta: '2026-12-18T20:10:00+09:00', lat: 37.56, lng: 126.925 }],
      home: { name: '성수', label: '집', lat: 37.546, lng: 127.058, station: '성수', walk_min: 7, arrive: '22:28', arrive_iso: '2026-12-18T22:28:00+09:00' },
      home_choice: { index: 1, kind: 'car', mode: 'car' },
      home_plan: {
        mode: 'subway', station: '홍대입구', last_train: '00:40',
        home_options: [
          { kind: 'fastest', default: false, depart_at: '2026-12-18T21:40:00+09:00', arrive_at: '2026-12-18T22:28:00+09:00', total_min: 48,
            sections: [{ mode: 'subway', line: '2호선', from_name: '홍대입구', to_name: '성수', minutes: 35 }, { mode: 'walk', minutes: 5.4, distance_m: 440, from_name: '성수', to_name: '집' }] },
          { kind: 'car', default: true, depart_at: '2026-12-18T21:40:00+09:00', arrive_at: '2026-12-18T22:08:00+09:00', total_min: 28, cost_won: 2400,
            sections: [{ mode: 'car', minutes: 28, from_name: '연남식당', to_name: '집' }] },
        ],
      },
    },
  };

  const hs = T.homeSummaryOf(base);
  assert.equal(hs.mode, 'car');
  assert.equal(hs.arriveIso, '2026-12-18T22:08:00+09:00');
  assert.equal(hs.walkMin, null);
  assert.equal(lastTrainBlock(base), null);

  const tk = stripTags(ticketHTML(base));
  const my = stripTags(courseHTML(base, nightOf(base, Date.parse('2026-12-18T19:00:00+09:00'))));
  assert.ok(tk.includes('22:08') && tk.includes('자차 · 약 28분') && !tk.includes('걸어서'), tk);
  assert.ok(my.includes('22:08 집 · 도착') && my.includes('자차 · 약 28분'), my);
  // 공연 없는 코스는 두 화면 모두 "출발 · 홍대입구역"
  assert.equal(T.startRowOf(base).text, '출발 · 홍대입구역');
  assert.ok(tk.includes('출발 · 홍대입구역') && !tk.includes('공연 끝'), tk);
  assert.ok(my.includes('출발 · 홍대입구역') && !my.includes('공연 끝'), my);
});

test('homeSummaryOf: 걷기가 1분 미만이거나 100m 미만이면 0분 대신 "역 바로 앞"으로 쓴다', () => {
  const mk = (pkgPatch) => ({
    booking_id: 'b_near_1', code: 'MAGOK1', status: 'confirmed', party_size: 2, event_id: 'ev-1',
    checkins: [], departure: null, qr: null,
    package: {
      package_id: 'pkg-m', area: 'jamsil', mode: 'event',
      leave_at: '2026-12-18T21:00:00+09:00',
      origin: { name: '올림픽공원', lat: 37.52, lng: 127.12 },
      stops: [{ index: 0, name: '비스트로', category: '식당', eta: '2026-12-18T21:10:00+09:00', lat: 37.51, lng: 127.10 }],
      home: { name: '마곡', arrive_iso: '2026-12-18T23:00:00+09:00' },
      ...pkgPatch,
    },
  });

  // 1) sections 마지막 도보가 0분 · 40m
  const b1 = mk({
    home_plan: {
      mode: 'subway', station: '한성백제', last_train: '00:51',
      home_options: [{
        kind: 'fastest', default: true, depart_at: '2026-12-18T22:10:00+09:00', arrive_at: '2026-12-18T23:00:00+09:00', total_min: 50,
        sections: [
          { mode: 'subway', line: '9호선', from_name: '한성백제', to_name: '마곡', minutes: 45 },
          { mode: 'walk', minutes: 0, distance_m: 40, from_name: '마곡', to_name: '집' },
        ],
      }],
    },
  });
  assert.equal(T.homeSummaryOf(b1).subText, '마곡역 바로 앞');
  assert.equal(T.homeSummaryOf(b1).walkMin, 0);
  assert.ok(stripTags(ticketHTML(b1)).includes('마곡역 바로 앞'));
  assert.ok(!stripTags(ticketHTML(b1)).includes('0분'));

  // 2) sections 마지막 도보가 1분이지만 80m (< 100m)
  const b2 = mk({
    home_plan: {
      mode: 'subway', station: '한성백제', last_train: '00:51',
      home_options: [{
        kind: 'fastest', default: true, depart_at: '2026-12-18T22:10:00+09:00', arrive_at: '2026-12-18T23:00:00+09:00', total_min: 50,
        sections: [
          { mode: 'subway', line: '5호선', from_name: '여의도', to_name: '마곡', minutes: 30 },
          { mode: 'walk', minutes: 1, distance_m: 80, from_name: '마곡', to_name: '집' },
        ],
      }],
    },
  });
  assert.equal(T.homeSummaryOf(b2).subText, '마곡역 바로 앞');

  // 3) sections 없이 예전 home.walk_min = 0.4 (반올림하면 0분 되던 경로)
  const b3 = mk({
    home: { name: '마곡', station: '마곡', walk_min: 0.4, walk_m: 30, arrive_iso: '2026-12-18T23:00:00+09:00' },
    home_plan: { mode: 'subway', station: '한성백제', last_train: '00:51' },
  });
  assert.equal(T.homeSummaryOf(b3).subText, '마곡역 바로 앞');
  assert.ok(!stripTags(ticketHTML(b3)).includes('걸어서 0분'));

  // 4) last_mile walk 0.5분 · 0.05km
  const b4 = mk({
    home_plan: {
      mode: 'subway', station: '한성백제', last_train: '00:51',
      last_mile: { mode: 'walk', from: '마곡역', minutes: 0.5, distance_km: 0.05 },
    },
  });
  assert.equal(T.homeSummaryOf(b4).subText, '마곡역 바로 앞');

  // 5) sections가 지하철 하차로 끝남(도보 구간 없음)
  const b5 = mk({
    home_plan: {
      mode: 'subway', station: '한성백제', last_train: '00:51',
      home_options: [{
        kind: 'fastest', default: true, depart_at: '2026-12-18T22:10:00+09:00', arrive_at: '2026-12-18T23:00:00+09:00', total_min: 50,
        sections: [{ mode: 'subway', line: '5호선', from_name: '여의도', to_name: '마곡', minutes: 30 }],
      }],
    },
  });
  assert.equal(T.homeSummaryOf(b5).subText, '마곡역 바로 앞');
});
