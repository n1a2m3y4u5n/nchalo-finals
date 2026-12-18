// 옛 탭 새로 고침(web/js/version-check.js). 실행: node --test tests/version_check.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
globalThis.__VC_NO_AUTOSTART__ = true;
const { buildOf, isBusy, startVersionCheck } = await import('../web/js/version-check.js');

function env(html) {
  const wl = {}, dl = {}; let reloads = 0, markup = html;
  const doc = { visibilityState: 'visible', body: { prepend() {} }, getElementById: () => null,
    addEventListener: (t, f) => { dl[t] = f; }, querySelector: () => null, createElement: () => ({ addEventListener() {}, style: {} }) };
  const win = { location: { hash: '#/start' }, addEventListener: (t, f) => { wl[t] = f; } };
  const e = { win, doc, current: 'aaa', pollMs: 1e9, reload: () => { reloads++; },
    fetch: async () => ({ ok: true, text: async () => markup }) };
  return { e, win, doc, wl, dl, reloads: () => reloads, set: (m) => { markup = m; } };
}
test('buildOf', () => { assert.equal(buildOf('<script src="/b/ab12cd/js/main.js">'), 'ab12cd'); assert.equal(buildOf('x'), null); });
test('isBusy', () => { assert.ok(isBusy('#/book/p1', null, false)); assert.ok(isBusy('#/start', null, true)); assert.ok(!isBusy('#/start', { querySelector: () => null }, false)); });
test('같은 빌드면 새로 고치지 않는다', async () => {
  const c = env('<script src="/b/aaa/js/main.js">'); const v = startVersionCheck(c.e);
  await v.check(); c.wl.hashchange(); assert.equal(c.reloads(), 0); v.stop();
});
test('새 빌드: 다음 이동에서 새로 고친다, 결제에서는 미룬다', async () => {
  const c = env('<script src="/b/bbb/js/main.js">'); const v = startVersionCheck(c.e);
  await v.check(); assert.ok(v.st.stale);
  c.win.location.hash = '#/book/p1'; c.wl.hashchange(); assert.equal(c.reloads(), 0);
  c.win.location.hash = '#/start'; c.wl.hashchange(); assert.equal(c.reloads(), 1); v.stop();
});
test('입력 중이면 미룬다', async () => {
  const c = env('<script src="/b/bbb/js/main.js">'); const v = startVersionCheck(c.e);
  await v.check(); c.dl.input({ target: { matches: () => true } });
  c.wl.hashchange(); assert.equal(c.reloads(), 0); c.wl.hashchange(); assert.equal(c.reloads(), 1); v.stop();
});
test('이동 중 화면이면 미룬다', async () => {
  const c = env('<script src="/b/bbb/js/main.js">'); const v = startVersionCheck(c.e);
  await v.check(); c.doc.querySelector = () => ({}); c.wl.hashchange(); assert.equal(c.reloads(), 0); v.stop();
});
test('가져오기 실패는 조용하다', async () => {
  const c = env(''); c.e.fetch = async () => { throw new Error('x'); }; const v = startVersionCheck(c.e);
  await v.check(); assert.ok(!v.st.stale); v.stop();
});
