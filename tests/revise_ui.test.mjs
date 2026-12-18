// 코스 고치기 화면 마크업(web/js/revise.js): 입력 문구·되돌리기 활성·대화 그리기. 실행: node --test tests/revise_ui.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const mem = new Map();
const store = { getItem: (k) => (mem.has(k) ? mem.get(k) : null), setItem: (k, v) => mem.set(k, String(v)), removeItem: (k) => mem.delete(k) };
globalThis.localStorage = store;
globalThis.sessionStorage = store;
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], visibilityState: 'visible' };
globalThis.addEventListener = () => {};
globalThis.matchMedia = () => ({ matches: false });
const RS = await import('../web/js/revise-state.js');
const { chatHTML, reviseSlotHTML } = await import('../web/js/revise.js');

const pkg = (id) => ({ id, plan_id: `plan-${id}`, stops: [] });

test('빈 대화: 입력칸 문구와 예시 줄, 되돌리기는 꺼짐, 대화 목록은 숨김', () => {
  const h = chatHTML(RS.createStack(pkg('a')));
  assert.match(h, /placeholder="어디를 바꿀까요\?"/);
  assert.match(h, /AI에게 바꿔 달라고 하기/);
  assert.match(h, /data-role="undo" disabled>되돌리기/);
  assert.match(h, /data-role="log" aria-live="polite" hidden/);
  assert.match(h, /rvs-eg/);
});

test('고친 뒤: 대화가 그려지고 되돌리기가 켜지며 예시 줄은 사라진다', () => {
  let s = RS.createStack(pkg('a'));
  s = RS.applyReply(s, { changed: true, plan_id: 'p2', package: pkg('b'), reply: '2차를 <A>에서 B로 바꿨어요.', changes: [{ order: 2, from: { ref: 'x' } }] }, '2차는 카페로').stack;
  const h = chatHTML(s);
  assert.doesNotMatch(h, /data-role="undo" disabled/);
  assert.match(h, /rvs-mine">2차는 카페로</);
  assert.match(h, /2차를 &lt;A&gt;에서 B로 바꿨어요\./); // 글은 이스케이프한다
  assert.doesNotMatch(h, /rvs-eg/);
  assert.doesNotMatch(h, /data-role="log"[^>]*shidden/);
});

test('기다리는 중: 입력·보내기·되돌리기가 모두 잠긴다', () => {
  let s = RS.createStack(pkg('a'));
  s = RS.pushVersion(s, pkg('b'), 'p2');
  const h = chatHTML(s, true);
  assert.match(h, /rvs-wait/);
  assert.match(h, /data-role="undo" disabled/);
  assert.match(h, /data-role="input" disabled|disabled data-role="input"|data-role="input"[^>]*disabled/);
  assert.match(h, /data-role="send"[^>]*disabled/);
});

test('이모지·점선 없음, 자리 마크업은 한 곳', () => {
  const h = chatHTML(RS.createStack(pkg('a')));
  assert.doesNotMatch(h, /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u);
  assert.match(reviseSlotHTML(), /data-role="revise"/);
});
