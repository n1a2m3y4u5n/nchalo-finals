// "AI가 한 일" 줄 (Figma 확인 15, 컴포넌트 257:308 · 도구 이름 표 258:390).
// 서버 /api/concierge 의 tool_calls [{name, input_summary, ok, ms}] 를 AI 답 위에 한 줄로 보인다.
// - 접힘: "혼잡 예측 → 막차 확인 → 동선 계산   2.1초 ⌄". 누르면 단계 목록(이름, 걸린 시간)이 펼쳐진다.
// - 실패한 단계는 회색 "받지 못했어요"로 두고 개수·화살표 줄에서 뺀다.
// - fallback(규칙 기반 답)이거나 모든 ms 가 0(규칙 경로)이면 "규칙으로 계산했어요" 한 줄만. 없는 단계를 지어내지 않는다.
// - 도구를 하나도 안 쓴 AI 답이면 아무것도 그리지 않는다.
import { tt } from './i18n.js';
import { esc } from './format.js';

const A = 'assets/trace/';
const NAMES = {
  parse_request: ['요청 읽기', 'Reading the request'],
  plan_packages: ['동선 계산', 'Planning the route'],
  forecast_congestion: ['혼잡 예측', 'Crowd forecast'],
  list_alleys: ['골목 찾기', 'Finding alleys'],
  list_events: ['공연 찾기', 'Finding shows'],
  simulate_dispersion: ['분산 효과 계산', 'Dispersion effect'],
  get_weather: ['날씨 확인', 'Weather check'],
  subway_arrivals: ['막차 확인', 'Last train check'],
  web_search: ['웹 검색', 'Web search'],
  get_my_itinerary: ['내 일정 확인', 'Reading my plan'],
  replan_remaining: ['남은 일정 다시 짜기', 'Re-planning the rest'],
  compare_modes: ['이동 수단 비교', 'Comparing ways to go'],
  home_route: ['귀가 경로 찾기', 'Route home'],
};
const COUNT = ['', '한', '두', '세', '네', '다섯', '여섯', '일곱', '여덟', '아홉', '열'];

export const toolName = (n) => { const k = NAMES[n] || NAMES[String(n || '').toLowerCase()]; return k ? tt(k[0], k[1]) : tt('기타 계산', 'Other step'); };
const sec = (ms) => (ms < 100 ? tt('0.1초 미만', '<0.1 s') : tt(`${(ms / 1000).toFixed(1)}초`, `${(ms / 1000).toFixed(1)} s`));

/** 같은 도구를 여러 번 부르면 한 단계로 묶는다(처음 부른 순서, 시간은 더하고, 한 번이라도 성공이면 성공). */
export function traceSteps(calls) {
  const by = new Map();
  (Array.isArray(calls) ? calls : []).forEach((c) => {
    if (!c || !c.name) return;
    const k = String(c.name);
    const ms = Number(c.ms) > 0 ? Number(c.ms) : 0;
    const s = by.get(k) || { name: k, ms: 0, ok: false, parts: [] };
    s.ms += ms;
    s.ok = s.ok || c.ok !== false;
    (Array.isArray(c.parts) ? c.parts : []).forEach((x) => { if (x && !s.parts.includes(String(x))) s.parts.push(String(x)); }); // 동선 계산 안에서 한 계산(12-19)
    by.set(k, s);
  });
  return [...by.values()];
}

/** 규칙으로 계산한 답인가: fallback 이거나, 단계가 있는데 걸린 시간이 모두 0(규칙 경로는 ms 를 재지 않는다). */
export function isRuleTrace(res) {
  if (!res) return false;
  if (res.fallback) return true;
  const calls = Array.isArray(res.tool_calls) ? res.tool_calls : [];
  return calls.length > 0 && calls.every((c) => !(Number(c && c.ms) > 0));
}

/**
 * res: {tool_calls, fallback}. key: 펼침 상태를 기억할 id. open: 펼쳐 그릴지. verb: '답했어요' | '찾았어요'.
 * count: 줄에 '계산 세 가지를 거쳐 …'를 두고 목록 머리에 화살표 줄을 둔다(이동 중 257:2216·알림 257:2847). 기본은 반대(컨시어지 257:1566).
 * 그릴 것이 없으면 ''.
 */
export function traceHTML(res, { key = '0', open = false, verb = null, count = false } = {}) {
  if (!res) return '';
  if (isRuleTrace(res)) {
    return `<div class="tr"><p class="tr-line tr-rule"><img src="${A}rule.svg" alt="" width="20" height="20"><span>${esc(tt('규칙으로 계산했어요', 'Worked out by rules'))}</span></p></div>`;
  }
  const steps = traceSteps(res.tool_calls);
  if (!steps.length) return '';
  const done = steps.filter((s) => s.ok);
  const total = done.reduce((n, s) => n + s.ms, 0); // 디자인(257:273): 받지 못한 단계는 합계에서도 뺀다
  // 동선 계산 안에서 함께 한 계산(혼잡 예측·막차 확인·귀가 경로 …)도 단계로 센다. 따로 부른 도구와 겹치면 한 번만.
  const own = new Set(done.map((s) => s.name));
  const inner = [];
  done.forEach((s) => (s.parts || []).forEach((x) => { if (!own.has(x) && !inner.includes(x)) inner.push(x); }));
  const n = done.length + inner.length;
  const word = n < COUNT.length ? COUNT[n] : String(n);
  const head = n ? tt(`계산 ${word} 가지를 거쳐 ${verb || '답했어요'}`, `Answered after ${n} step${n > 1 ? 's' : ''}`) : tt('계산 결과를 받지 못했어요', 'No step came back');
  const chain = n ? [...inner.map(toolName), ...done.map((s) => toolName(s.name))].join(' → ') : head;
  const id = `tr-${String(key).replace(/[^\w-]/g, '')}`;
  return `<div class="tr${open ? ' is-open' : ''}">
    <button type="button" class="tr-line" data-trace="${esc(String(key))}" aria-expanded="${open}" aria-controls="${id}">
      <img src="${A}steps.svg" alt="" width="20" height="20"><span class="tr-chain">${esc(count ? head : chain)}</span><span class="tr-sec num">${esc(sec(total))}</span><img class="tr-chev" src="${A}${open ? 'up' : 'down'}.svg" alt="" width="20" height="20">
      <span class="sr-only">${esc(open ? tt('AI가 한 일 접기', 'Hide what the AI did') : tt('AI가 한 일 펼치기', 'Show what the AI did'))}</span>
    </button>
    <div class="tr-list" id="${id}"${open ? '' : ' hidden'}>
      <p class="tr-head">${esc(count ? chain : head)}</p>
      <ul>${inner.map((x) => `<li><img src="${A}dot-on.svg" alt="" width="8" height="8"><span>${esc(toolName(x))}</span><span class="num">${esc(tt('동선 계산 안에서', 'within planning'))}</span></li>`).join('')}${steps.map((s) => `<li class="${s.ok ? '' : 'is-off'}"><img src="${A}${s.ok ? 'dot-on' : 'dot-off'}.svg" alt="" width="8" height="8"><span>${esc(toolName(s.name))}</span><span class="num">${esc(s.ok ? sec(s.ms) : tt('받지 못했어요', 'No result'))}</span></li>`).join('')}</ul>
    </div>
  </div>`;
}

/** 위임 클릭: [data-trace] 를 누르면 그 자리에서 펼치고 접는다. 바뀐 상태를 onToggle(key, open)로 알린다. 처리했으면 true. */
export function onTraceClick(e, onToggle) {
  const btn = e.target.closest('[data-trace]');
  if (!btn) return false;
  const box = btn.closest('.tr');
  const list = box && box.querySelector('.tr-list');
  if (!list) return true;
  const open = list.hidden;
  list.hidden = !open;
  box.classList.toggle('is-open', open);
  btn.setAttribute('aria-expanded', String(open));
  const chev = btn.querySelector('.tr-chev');
  if (chev) chev.src = `${A}${open ? 'up' : 'down'}.svg`;
  const sr = btn.querySelector('.sr-only');
  if (sr) sr.textContent = open ? tt('AI가 한 일 접기', 'Hide what the AI did') : tt('AI가 한 일 펼치기', 'Show what the AI did');
  if (onToggle) onToggle(btn.dataset.trace, open);
  return true;
}
