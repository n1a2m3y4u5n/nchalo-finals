// 코스 고치기 대화 상태(web/js/revise-state.js): 되돌리기 스택·대화 기록·화면 상태. 실행: node --test tests/revise_state.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import * as RS from '../web/js/revise-state.js';

const pkg = (id, extra = {}) => ({ id, plan_id: `plan-${id}`, stops: [], ...extra });
const reply = (id, order = 2, text = '2차를 A에서 B로 바꿨어요.') => ({ changed: true, plan_id: `plan-${id}`, package: pkg(id), reply: text, changes: [{ action: 'replaced', order, from: { ref: `old-${id}` }, to: { ref: `new-${id}` } }] });

test('새 스택은 지금 코스 하나만 갖고 되돌릴 수 없다', () => {
  const s = RS.createStack(pkg('a'));
  assert.equal(RS.current(s).pkg.id, 'a');
  assert.equal(RS.canUndo(s), false);
  assert.deepEqual(RS.undo(s).version.pkg.id, 'a');
});

test('고친 코스를 쌓고 한 단계씩 되돌린다', () => {
  let s = RS.createStack(pkg('a'));
  s = RS.applyReply(s, reply('b'), '2차는 카페로').stack;
  s = RS.applyReply(s, reply('c'), '좀 더 싸게').stack;
  assert.deepEqual(RS.idsOf(s), ['a', 'b', 'c']);
  assert.equal(RS.canUndo(s), true);
  let r = RS.undo(s);
  assert.equal(r.version.pkg.id, 'b');
  assert.equal(r.version.planId, 'plan-b');
  r = RS.undo(r.stack);
  assert.equal(r.version.pkg.id, 'a');
  assert.equal(RS.canUndo(r.stack), false);
  assert.equal(RS.undo(r.stack).version.pkg.id, 'a'); // 더 못 되돌린다
});

test('바뀐 게 없는 답은 버전을 쌓지 않고 말만 남긴다', () => {
  const s0 = RS.createStack(pkg('a'));
  const { stack, changed, flash } = RS.applyReply(s0, { changed: false, reply: '그대로 두었어요.', package: pkg('a'), changes: [] }, '노래방');
  assert.equal(changed, false);
  assert.deepEqual(flash, []);
  assert.equal(stack.versions.length, 1);
  assert.deepEqual(stack.msgs.map((m) => m.role), ['user', 'ai']);
});

test('같은 패키지 id 가 또 오면 쌓지 않는다', () => {
  let s = RS.createStack(pkg('a'));
  s = RS.pushVersion(s, pkg('a'), 'plan-a');
  assert.equal(s.versions.length, 1);
});

test('버전은 8개까지만 쌓고 오래된 것부터 버린다', () => {
  let s = RS.createStack(pkg('v0'));
  for (let i = 1; i <= 12; i += 1) s = RS.pushVersion(s, pkg(`v${i}`), `plan-v${i}`);
  assert.equal(s.versions.length, RS.MAX_VERSIONS);
  assert.equal(RS.current(s).pkg.id, 'v12');
  assert.equal(s.versions[0].pkg.id, 'v5');
});

test('바뀐 번호가 flash 로, 바뀌어 나간 가게가 refs 로 남는다', () => {
  const { stack, flash } = RS.applyReply(RS.createStack(pkg('a')), reply('b', 3), '3차를 바꿔');
  assert.deepEqual(flash, [3]);
  assert.equal(RS.lastOrder(stack), 3);
  assert.deepEqual(RS.avoidRefs(stack), ['old-b']);
});

test('서버로 보내는 앞선 대화는 마지막 6개이고 ai 는 assistant 가 된다', () => {
  let s = RS.createStack(pkg('a'));
  for (let i = 0; i < 5; i += 1) s = RS.applyReply(s, reply(`x${i}`), `말 ${i}`).stack;
  const h = RS.historyForServer(s);
  assert.equal(h.length, 6);
  assert.deepEqual(h.map((m) => m.role), ['user', 'assistant', 'user', 'assistant', 'user', 'assistant']);
  assert.ok(h.every((m) => m.content.length > 0 && m.content.length <= 400));
});

test('대화 기록은 30개를 넘지 않는다', () => {
  let s = RS.createStack(pkg('a'));
  for (let i = 0; i < 40; i += 1) s = RS.addMsg(s, { role: 'user', text: `m${i}` });
  assert.equal(s.msgs.length, RS.MAX_MSGS);
  assert.equal(s.msgs[s.msgs.length - 1].text, 'm39');
});

test('패키지 목록에서 옛 id 를 새 패키지로 같은 자리에 바꾼다', () => {
  const list = [pkg('a'), pkg('b'), pkg('c')];
  const next = RS.replaceIn(list, 'b', pkg('b2'));
  assert.deepEqual(next.map((p) => p.id), ['a', 'b2', 'c']);
  assert.equal(RS.replaceIn(list, 'zzz', pkg('q')), list);
  assert.deepEqual(RS.replaceIn(null, 'a', pkg('q')), []);
});

test('옛 id 로 들어와도 같은 줄기를 찾는다', () => {
  let s = RS.createStack(pkg('a'));
  s = RS.applyReply(s, reply('b'), 'x').stack;
  const all = { [s.id]: s, other: RS.createStack(pkg('zzz')) };
  assert.equal(RS.findStack(all, 'b').id, 'a');
  assert.equal(RS.findStack(all, 'a').id, 'a');
  assert.equal(RS.findStack(all, 'nope'), null);
});

test('저장과 읽기: 깨진 값은 빈 모음, 오래된 줄기는 6개 밖으로 버린다', () => {
  const mem = new Map();
  const store = { getItem: (k) => (mem.has(k) ? mem.get(k) : null), setItem: (k, v) => mem.set(k, v) };
  assert.deepEqual(RS.loadAll(store, 'k'), {});
  mem.set('k', '{깨짐');
  assert.deepEqual(RS.loadAll(store, 'k'), {});
  const all = {};
  for (let i = 0; i < 9; i += 1) all[`s${i}`] = RS.createStack(pkg(`s${i}`));
  const kept = RS.saveAll(store, 'k', all);
  assert.deepEqual(Object.keys(kept), ['s3', 's4', 's5', 's6', 's7', 's8']);
  assert.deepEqual(Object.keys(RS.loadAll(store, 'k')), Object.keys(kept));
  const full = { getItem: () => null, setItem: () => { throw new Error('quota'); } };
  assert.doesNotThrow(() => RS.saveAll(full, 'k', all));
});
