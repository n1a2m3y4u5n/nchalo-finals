// 날짜 고르기(web/js/date-pick.js, #633): 날짜 줄, 그날 끝나는 공연 거르기, 시작 시각, 실시간 사용 범위, 폼 → 요청. 실행: node --test tests/date_pick.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], getElementById: () => null, visibilityState: 'visible' };
const D = await import('../web/js/date-pick.js');
const C = await import('../web/js/conditions.js');

const NOW = new Date('2026-12-18T21:06:00+09:00').getTime();   // 금요일 밤
const ev = (id, end, extra = {}) => ({ id, title: id, end, venue_name: '올림픽홀', gu: '송파구', ...extra });

test('날짜 줄: 오늘, 내일, 그다음 12일 = 14칸, 20일 토처럼', () => {
  const o = D.dateOptions(NOW);
  assert.equal(o.length, 14);
  assert.deepEqual(o.slice(0, 3).map((x) => [x.key, x.label, x.sub]), [['2026-12-18', '오늘', '금'], ['2026-12-19', '내일', '토'], ['2026-12-20', '20일', '일']]);
  assert.equal(o[13].key, '2026-12-31');
  assert.equal(o[13].label, '31일');
  assert.deepEqual(o.filter((x) => x.weekend).map((x) => x.key), ['2026-12-19', '2026-12-20', '2026-12-26', '2026-12-27']);
});

test('자정 직전·직후에도 한국 날짜로 센다', () => {
  assert.equal(D.todayKey(new Date('2026-12-18T23:59:00+09:00').getTime()), '2026-12-18');
  assert.equal(D.todayKey(new Date('2026-12-18T15:00:00Z').getTime()), '2026-12-19');   // UTC 15시 = 한국 0시
});

test('저장된 날짜가 지났거나 범위 밖이면 오늘', () => {
  assert.equal(D.activeDate({ date: '2026-12-20' }, NOW), '2026-12-20');
  assert.equal(D.activeDate({ date: '2026-12-10' }, NOW), '2026-12-18');
  assert.equal(D.activeDate({ date: '2027-02-01' }, NOW), '2026-12-18');
  assert.equal(D.activeDate({}, NOW), '2026-12-18');
  assert.equal(D.activeDate(null, NOW), '2026-12-18');
  assert.equal(D.isFuture('2026-12-19', NOW), true);
  assert.equal(D.isFuture('2026-12-18', NOW), false);
});

test('목록은 고른 날짜에 끝나는 공연만, 끝 시각 순', () => {
  const all = [ev('c', '2026-12-19T22:00:00+09:00'), ev('a', '2026-12-18T21:20:00+09:00'), ev('b', '2026-12-19T20:30:00+09:00'), ev('late', '2026-12-20T00:30:00+09:00')];
  assert.deepEqual(D.eventsOn(all, '2026-12-19', NOW).map((e) => e.id), ['b', 'c']);
  assert.deepEqual(D.eventsOn(all, '2026-12-18', NOW).map((e) => e.id), ['a']);
  assert.deepEqual(D.eventsOn(all, '2026-12-20', NOW).map((e) => e.id), ['late']);   // 자정 넘긴 공연은 끝나는 날
  assert.deepEqual(D.eventsOn(all, '2026-12-25', NOW), []);
});

test('찾기도 고른 날짜 안에서만', () => {
  const all = [ev('락 콘서트', '2026-12-19T22:00:00+09:00'), ev('재즈', '2026-12-19T21:00:00+09:00'), ev('락 페스티벌', '2026-12-20T22:00:00+09:00')];
  assert.deepEqual(D.searchOn(all, '2026-12-19', '락', undefined, NOW).map((e) => e.id), ['락 콘서트']);
  assert.deepEqual(D.searchOn(all, '2026-12-19', '', undefined, NOW).map((e) => e.id), ['재즈', '락 콘서트']);
  assert.equal(D.searchOn(all, '2026-12-19', '올림픽홀', undefined, NOW).length, 2);
  assert.equal(D.countByDay(all).get('2026-12-19'), 2);
});

test('시작 시각: 날짜+시각 ISO, 기본값, 지난 시각 올림', () => {
  assert.equal(D.startIso('2026-12-20', '19:30'), '2026-12-20T19:30:00+09:00');
  assert.equal(D.startIso('2026-12-20', '잘못'), '2026-12-20T21:00:00+09:00');
  assert.equal(D.defaultTime('2026-12-20', NOW), '21:00');          // 다른 날은 21:00
  assert.equal(D.defaultTime('2026-12-18', NOW), '21:10');          // 오늘은 지금 10분 올림
  assert.equal(D.clampTime('2026-12-18', '19:00', NOW), '21:10');   // 오늘 지난 시각은 지금으로
  assert.equal(D.clampTime('2026-12-18', '23:00', NOW), '23:00');
  assert.equal(D.clampTime('2026-12-20', '19:00', NOW), '19:00');
});

test('실시간 값은 시작 60분 안에서만', () => {
  assert.equal(D.liveOk('2026-12-18T21:50:00+09:00', NOW), true);
  assert.equal(D.liveOk('2026-12-18T22:10:00+09:00', NOW), false);   // 64분 뒤
  assert.equal(D.liveOk('2026-12-19T21:00:00+09:00', NOW), false);   // 내일
  assert.equal(D.liveOk('2026-12-18T20:00:00+09:00', NOW), true);    // 이미 시작
  assert.equal(D.liveOk('2026-12-17T10:00:00+09:00', NOW), false);   // 어제
  assert.equal(D.liveOk('abc', NOW), false);
});

test('예약한 날 밤인가: 미래 날짜만 막고 04시 전은 전날 밤', () => {
  assert.equal(D.isCourseNight('2026-12-19', NOW), false);
  assert.equal(D.isCourseNight('2026-12-18', NOW), true);
  assert.equal(D.isCourseNight('2026-12-10', NOW), true);
  assert.equal(D.isCourseNight(null, NOW), true);
  const at0030 = new Date('2026-12-19T00:30:00+09:00').getTime();    // 금요일 밤의 연장
  assert.equal(D.isCourseNight('2026-12-18', at0030), true);
  assert.equal(D.isCourseNight('2026-12-19', at0030), false);
});

test('토·일 밤 막차 어림은 04시 전이면 전날', () => {
  assert.equal(D.isWeekendNight('2026-12-19T22:00:00+09:00'), true);
  assert.equal(D.isWeekendNight('2026-12-20T00:30:00+09:00'), true);    // 토요일 밤의 연장
  assert.equal(D.isWeekendNight('2026-12-19T00:30:00+09:00'), false);   // 금요일 밤
  assert.equal(D.isWeekendNight('2026-12-21T01:00:00+09:00'), true);    // 일요일 밤의 연장
});

test('날짜 줄 HTML: 고른 날 한 칸만 aria-checked, 라디오 14개', () => {
  const html = D.dateRowHTML('2026-12-19', { now: NOW });
  assert.equal((html.match(/role="radio"/g) || []).length, 14);
  assert.equal((html.match(/aria-checked="true"/g) || []).length, 1);
  assert.match(html, /data-date="2026-12-19"[^>]*aria-label="12월 19일 \(토\)"/);
  assert.match(html, /is-sat/);
  assert.doesNotMatch(html, /chip|badge|pill/);
});

test('폼 → /api/plan: 공연 없이 미래 날짜는 start·date, 오늘은 그대로', () => {
  const today = D.todayKey();
  const far = D.dateOptions()[5].key;
  const r = C.requestFromForm({ ...C.DEFAULT_FORM, mode: 'daily', date: far, startTime: '20:30' }, []);
  assert.equal(r.start, `${far}T20:30:00+09:00`);
  assert.equal(r.date, far);
  assert.equal(r.event_id, null);
  const r2 = C.requestFromForm({ ...C.DEFAULT_FORM, mode: 'daily', date: today }, []);
  assert.equal(r2.start, undefined);       // 오늘·시각 없음: 서버가 지금으로
  assert.equal(r2.date, undefined);
  const r3 = C.requestFromForm({ ...C.DEFAULT_FORM, mode: 'daily', date: far }, []);
  assert.equal(r3.start, `${far}T21:00:00+09:00`);
  const old = C.requestFromForm({ ...C.DEFAULT_FORM, mode: 'daily', date: '2020-01-01' }, []);
  assert.equal(old.start, undefined);      // 지난 날짜는 오늘로 본다
});

test('폼 → /api/plan: 공연 모드는 그 공연의 끝 시각이 그날', () => {
  const e = ev('x1', '2026-12-26T21:20:00+09:00', { area: 'jamsil', lat: 37.5, lng: 127.1 });
  const r = C.requestFromForm({ ...C.DEFAULT_FORM, mode: 'event', event_id: 'x1', date: '2026-12-26' }, [e]);
  assert.equal(r.start, '2026-12-26T21:20:00+09:00');
  assert.equal(r.date, undefined);
});

test('AI 상담이 읽은 날짜·시각이 폼에 들어간다(오늘 이후 13일 안만)', () => {
  const far = D.dateOptions()[4].key;
  const f = C.formFromRequest({ mode: 'daily', start: `${far}T19:00:00+09:00`, party_size: 2 }, { ...C.DEFAULT_FORM });
  assert.equal(f.date, far);
  assert.equal(f.startTime, '19:00');
  const g = C.formFromRequest({ mode: 'daily', date: far }, { ...C.DEFAULT_FORM });
  assert.equal(g.date, far);
  const old = C.formFromRequest({ mode: 'daily', start: '2020-01-01T19:00:00+09:00' }, { ...C.DEFAULT_FORM, date: far });
  assert.equal(old.date, far);          // 범위 밖은 건드리지 않는다
});

test('확인 카드: 오늘이 아니면 날짜 줄이 맨 위', () => {
  const far = D.dateOptions()[3].key;
  const rows = C.conditionRows({ ...C.DEFAULT_FORM, mode: 'daily', date: far, startTime: '21:00' }, null, { events: [] });
  assert.equal(rows[0][0], '날짜');
  assert.match(rows[0][1], /\(.\)$/);
  const today = C.conditionRows({ ...C.DEFAULT_FORM, mode: 'daily', date: D.todayKey() }, null, { events: [] });
  assert.notEqual(today[0][0], '날짜');
});

// ---- 예약한 날이 오기 전: "지금" 표시·넘기는 단추·내 위치가 없다 (my-night.js, my-walk.js)
const futureBooking = (day) => ({
  booking_id: 'b_x', status: 'confirmed', party_size: 2, course_date: day, event_id: 'ev-102', checkins: [], departure: null, paid_at: `${day}T00:00:00+09:00`, code: 'ABC123', price: { package_total: 22900, per_person: 11450 },
  package: { area: 'mapo', leave_at: `${day}T22:20:00+09:00`, origin: { name: '홍대 관광특구', lat: 37.55, lng: 126.92 },
    stops: [{ index: 0, name: '왓더버거', category: '식당', eta: `${day}T22:31:00+09:00`, lat: 37.551, lng: 126.921 }], home_plan: null },
});

test('미래 날짜 예약: 코스에 지금 표시·출발했어요 단추가 없다', async () => {
  const N = await import('../web/js/my-night.js');
  const day = D.dateOptions()[3].key;
  const b = futureBooking(day);
  const m = N.nightNow(b, Date.now());
  assert.equal(m.phase, 'before');
  const html = N.courseHTML(b, m);
  assert.doesNotMatch(html, /data-where-adv|지금|is-now/);
  const today = D.todayKey();
  const tb = futureBooking(today);
  tb.package.leave_at = new Date(Date.now() - 10 * 60000).toISOString();
  tb.package.stops[0].eta = new Date(Date.now() + 10 * 60000).toISOString();
  assert.match(N.courseHTML(tb, N.nightNow(tb, Date.now())), /지금|is-now/);   // 오늘 밤 예약은 그대로
  assert.match(N.receiptHTML(b), new RegExp(D.whenText(day).replace(/[()]/g, '\$&')));
});

test('미래 날짜 예약: 이동 중 화면은 켜지지 않는다', async () => {
  const W = await import('../web/js/my-walk.js');
  const b = futureBooking(D.dateOptions()[3].key);
  b.status = 'in_progress';
  assert.equal(W.isWalking(b), false);
});
