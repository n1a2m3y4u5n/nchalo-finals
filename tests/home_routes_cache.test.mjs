// 홈 예시 동선을 이 브라우저(localStorage)에 남겨 다시 들어오면 바로 그리는지(web/js/routes-map.js loadSampleRoutes).
// 실행: node --test tests/home_routes_cache.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

class Mem {
  constructor() { this.m = new Map(); }
  get length() { return this.m.size; }
  key(i) { return [...this.m.keys()][i] ?? null; }
  getItem(k) { return this.m.has(k) ? this.m.get(k) : null; }
  setItem(k, v) { this.m.set(k, String(v)); }
  removeItem(k) { this.m.delete(k); }
  clear() { this.m.clear(); }
}
globalThis.location = { search: '', hash: '', href: 'http://x/', origin: 'http://x', pathname: '/' };
globalThis.window = globalThis;
globalThis.localStorage = new Mem();
globalThis.sessionStorage = new Mem();
globalThis.document = {
  documentElement: { lang: 'ko', dataset: {} },
  head: { appendChild() {} },
  querySelector: () => null,
  querySelectorAll: () => [],
  addEventListener() {},
  removeEventListener() {},
  hidden: false,
  cookie: '',
};
globalThis.getComputedStyle = () => ({ getPropertyValue: () => '' });

const pkg = (n) => ({
  id: `p${n}`, area: 'jamsil', title: `코스 ${n}`, price: { package_total: 30000, list_total: 40000 },
  stops: [{ order: 0, kind: 'origin', lat: 37.515, lng: 127.073 }, { order: 1, kind: 'poi', name: `가게${n}`, lat: 37.511 + n / 1000, lng: 127.08 }],
  legs: [{ from: 0, to: 1, mode: 'walk', line: [[37.515, 127.073], [37.514, 127.075], [37.513, 127.077], [37.512, 127.078], [37.511 + n / 1000, 127.08]], line_approx: false }],
});
let calls = 0;
globalThis.fetch = async (url, opts = {}) => {
  if (String(url).includes('/api/plan')) {
    calls += 1;
    const b = JSON.parse(opts.body);
    const n = b.prefs && b.prefs.length ? (b.prefs[0] === '디저트' ? 2 : 3) : 1;
    return new Response(JSON.stringify({ plan_id: `x${calls}`, request: b, packages: [pkg(n)] }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }
  return new Response('{}', { status: 404, headers: { 'Content-Type': 'application/json' } });
};

const { loadSampleRoutes, routesSig } = await import('../web/js/routes-map.js');
const { freshVisit } = await import('../web/js/fresh-visit.js');
const EV = { id: 'ev-x', area: 'jamsil', end: '2026-12-24T22:00:00+09:00', lat: 37.515, lng: 127.073 };

test('처음에는 서버에 세 가지를 묻고, 다시 들어오면 묻지 않고 남긴 동선을 바로 준다', async () => {
  calls = 0;
  const a = await loadSampleRoutes(EV);
  assert.equal(calls, 3);
  assert.equal(a.length, 3);
  await a.done;
  const b = await loadSampleRoutes(EV);
  assert.equal(calls, 3, '다시 묻지 않는다');
  assert.equal(b.cached, true);
  assert.equal(b.refresh, undefined, '10분 안이면 새로 받지 않는다');
  assert.equal(routesSig(a), routesSig(b));
});

test('10분이 지났으면 남긴 것을 먼저 주고 뒤에서 새로 받는다', async () => {
  const k = [...localStorage.m.keys()].find((x) => x.startsWith('nchalo.home.routes.v4:'));
  const v = JSON.parse(localStorage.getItem(k));
  v.t = Date.now() - 11 * 60 * 1000;
  localStorage.setItem(k, JSON.stringify(v));
  calls = 0;
  const b = await loadSampleRoutes(EV);
  assert.equal(b.cached, true);
  assert.ok(b.refresh, '새로 받기 약속');
  const n = await b.refresh;
  assert.equal(calls, 3);
  assert.equal(n.length, 3);
});

test('새로 들어오면(fresh-visit) 마곡 예시 동선은 남기고, 정한 집으로 받은 동선은 지운다', async () => {
  const r = await loadSampleRoutes(EV, { home: { lat: 37.501, lng: 127.002 } });
  assert.equal(r.provisional, true, '내 집 기준이 없으면 마곡 예시 동선을 먼저 준다');
  assert.equal(r[0].req.home.lat, 37.501, '자세히 보기는 내 집 기준');
  await (await r.refresh).done;
  const keys = () => [...localStorage.m.keys()].filter((x) => x.startsWith('nchalo.home.routes.v4:'));
  assert.ok(keys().some((x) => x.startsWith('nchalo.home.routes.v4:magok:')));
  assert.ok(keys().some((x) => x.startsWith('nchalo.home.routes.v4:37.501,127.002:')));
  sessionStorage.clear();
  assert.equal(freshVisit(localStorage, sessionStorage), true);
  assert.deepEqual(keys().map((x) => x.split(':')[1]), ['magok']);
});
