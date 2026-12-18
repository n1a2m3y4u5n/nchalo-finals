// 코스 고르기 단계 도구(web/js/flow.js): 요청 요약 한 줄, 홈의 "고르던 코스 이어서 보기" 조건(6시간). 실행: node --test tests/flow.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const mem = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) }; };
globalThis.localStorage = mem();
globalThis.sessionStorage = mem();
globalThis.dispatchEvent = () => true;
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], visibilityState: 'visible' };
const { resumeInfo, resumeRowHTML, stepSummary, RESUME_MS } = await import('../web/js/flow.js');
const { setState, getState } = await import('../web/js/state.js');

const req = { area: 'jamsil', start: '2026-12-19T20:30:00+09:00', party_size: 2, party_ages: { adult: 2, teen: 0, child: 0 }, budget_per_person: 30000, home: { lat: 37.56, lng: 126.825, name: '마곡' } };
const pk = [{ id: 'a', stops: [{ name: '잠실종합운동장' }] }, { id: 'b', stops: [] }, { id: 'c', stops: [] }, { id: 'd', stops: [] }];

test('요청 요약: 날짜 · 인원 · 1인 예산 · 집 동네 귀가', () => {
  assert.equal(stepSummary(req), '12월 19일 · 2명 · 1인 3만 원 · 마곡 귀가');
  assert.equal(stepSummary(null), '');
});

test('코스를 새로 담으면 시각이 찍힌다', () => {
  setState({ request: req, packages: pk });
  assert.ok(Math.abs(getState().planAt - Date.now()) < 2000);
});

test('이어서 보기: 6시간 안이면 보이고, 지나면 숨는다', () => {
  const t0 = getState().planAt;
  const r = resumeInfo(t0 + 60 * 1000);
  assert.deepEqual(r, { from: '잠실', to: '마곡', n: 3 });
  assert.match(resumeRowHTML(), /href="#\/packages"[^>]*>.*고르던 코스 이어서 보기.*잠실 → 마곡 3개 코스/s);
  assert.equal(resumeInfo(t0 + RESUME_MS + 1), null);
});

test('이어서 보기: 시각이 없거나(planAt 0) 코스가 없으면 숨는다', () => {
  setState({ packages: pk, planAt: 0 });
  assert.equal(resumeInfo(), null);
  assert.equal(resumeRowHTML(), '');
  setState({ packages: [] });
  assert.equal(resumeInfo(), null);
});
