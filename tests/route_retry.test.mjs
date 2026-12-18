// 지도 경로 재시도(#404): api.route 는 실패·직선 근사 답을 기억하지 않고, routeRetry 는 4·12·30초 뒤 다시 묻는다.
// 실행: node --test tests/route_retry.test.mjs (네트워크 없음: fetch 를 가짜로)
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], visibilityState: 'visible' };

const A = { lat: 37.5, lng: 127.0 };
const B = { lat: 37.502, lng: 127.004 };
const good = { line: [[37.5, 127.0], [37.501, 127.002], [37.502, 127.004]], distance_km: 0.4, minutes: 5, fallback: false, approximate: false };
const bad = { line: [[37.5, 127.0], [37.502, 127.004]], fallback: true, approximate: true };

let answers = [];
const calls = [];
globalThis.fetch = async (url, init) => {
  const path = String(url);
  const json = (o, status = 200) => ({ ok: status < 400, status, text: async () => JSON.stringify(o), json: async () => o, headers: { get: () => 'application/json' } });
  if (path.endsWith('/openapi.json')) return json({ paths: { '/api/route': {} } });
  if (path.endsWith('/api/route')) { calls.push(JSON.parse(init.body)); return json(answers.shift() || bad); }
  return json({}, 404);
};

const { api, goodRoute } = await import('../web/js/api.js');

test('goodRoute rejects straight fallbacks', () => {
  assert.equal(goodRoute(good), true);
  assert.equal(goodRoute(bad), false);
  assert.equal(goodRoute(null), false);
});

test('a failed or approximate answer is not remembered; the next call asks again', async () => {
  calls.length = 0;
  answers = [bad, good];
  const a = { lat: 37.51, lng: 127.01 };
  const b = { lat: 37.512, lng: 127.014 };
  assert.equal(goodRoute(await api.route('auto', a, b, 'walk')), false);
  assert.equal(goodRoute(await api.route('auto', a, b, 'walk')), true);
  assert.equal(calls.length, 2);
  await api.route('auto', a, b, 'walk');         // 진짜 선은 기억한다
  assert.equal(calls.length, 2);
});

test('routeRetry waits 4s, 12s, 30s and stops at the first real line', async () => {
  calls.length = 0;
  answers = [bad, bad, good];
  const waits = [];
  const realSet = globalThis.setTimeout;
  globalThis.setTimeout = (fn, ms) => { waits.push(ms); return realSet(fn, 0); };
  try {
    const r = await api.routeRetry('auto', { lat: 37.52, lng: 127.02 }, { lat: 37.522, lng: 127.024 }, 'walk');
    assert.equal(goodRoute(r), true);
  } finally { globalThis.setTimeout = realSet; }
  // http() 의 30초 제한 타이머도 섞여 들어오므로, 다시 묻기 사이 간격(4초, 12초)이 순서대로 있는지와 세 번 물었는지를 본다
  assert.ok(waits.indexOf(4000) >= 0 && waits.indexOf(12000) > waits.indexOf(4000));
  assert.ok(waits.filter((w) => w === 30000).length >= 3);
  assert.equal(calls.length, 3);
});

test('routeRetry gives null after the last try, and stops when alive() is false', async () => {
  calls.length = 0;
  answers = [];
  const realSet = globalThis.setTimeout;
  globalThis.setTimeout = (fn) => realSet(fn, 0);
  try {
    assert.equal(await api.routeRetry('auto', { lat: 37.53, lng: 127.03 }, { lat: 37.532, lng: 127.034 }, 'car'), null);
    assert.equal(calls.length, 3);
    assert.equal(calls[0].mode, 'car');
    calls.length = 0;
    assert.equal(await api.routeRetry('auto', { lat: 37.54, lng: 127.04 }, { lat: 37.542, lng: 127.044 }, 'walk', { alive: () => false }), null);
    assert.equal(calls.length, 0);
  } finally { globalThis.setTimeout = realSet; }
});
