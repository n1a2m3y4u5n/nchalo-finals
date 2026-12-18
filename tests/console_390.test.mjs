// 콘솔 모바일·가정 문구(web/js/views/console/exitwave.js, cx-charts.js): 원시 영문 식별자 제거와 간트 행 마크업.
// 실행: node --test tests/console_390.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], getElementById: () => null, visibilityState: 'visible' };

const { cleanAssumption } = await import('../web/js/views/console/exitwave.js');
const { ganttHTML } = await import('../web/js/views/console/cx-charts.js');

test('cleanAssumption: 예전 목 응답의 영문 파일명·키·수식을 한국어로 정리한다', () => {
  const samples = [
    '배차 간격(가정): 2호선 5분·10량; 막차 이후 해당 방향 0 (transit.json last_trains)',
    '평소 승차 = transit.json 시간대별 승하차 × 0.5 (주말/평일 구분)',
    '여러 호선 역의 유효 처리용량 = min(호선 용량 / 행사 서지 호선 몫): 종합운동장 2호선 96%(E2, linger v2)',
    '쿠폰 후보 0, 2,000원, 수용률 = 1 − 0.96·exp(−금액/4,559원)',
    '무보상 수용률을 4%로 낮춘 민감도는 waves_expected_compliance.no_reward_uptake_sensitivity 에 있다',
    "'모두 동시에 퇴장'(all_at_once)은 스트레스 시험 입력이다",
    '연속 완화(lp_bound)는 이상화 비교값이다',
  ];
  const forbidden = ['transit.json', 'last_trains', 'all_at_once', 'lp_bound', 'uptake_sensitivity', 'expected_compliance', 'exp(', 'min(', 'linger v2'];
  for (const s of samples) {
    const out = cleanAssumption(s);
    for (const bad of forbidden) {
      assert.equal(out.includes(bad), false, `${bad} remained in: ${out}`);
    }
  }
});

test('ganttHTML: 쿠폰 라벨이 있는 행에 has-a 클래스와 위치 방향 클래스를 붙인다', () => {
  const html = ganttHTML(
    [
      { label: '1구역 남쪽', startMin: 0, lenMin: 8, after: '' },
      { label: '6구역 동쪽', startMin: 10, lenMin: 8, after: '삼전역 1번 골목상권 2,000원' },
      { label: '4구역 서쪽', startMin: 20, lenMin: 8, after: '삼성역 골목상권 2,000원' },
    ],
    '2026-12-19T20:30:00+09:00',
    35,
  );
  assert.match(html, /class="g-row has-a"/);
  assert.match(html, /class="g-a g-a-r"/);
  assert.match(html, /class="g-a g-a-l"/);
});
