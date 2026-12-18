import assert from 'node:assert/strict';
import test from 'node:test';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const mem = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) }; };
globalThis.localStorage = mem();
globalThis.sessionStorage = mem();
globalThis.dispatchEvent = () => true;
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], visibilityState: 'visible' };

const { lineColor, GRAY } = await import('../web/js/line-color.js');
const { homeRoute } = await import('../web/js/move-transit.js');

test('lineColor returns official subway line colors including Line 4 and Line 2', () => {
  assert.equal(lineColor({ mode: 'subway', line: '4호선' }), '#00A5DE');
  assert.equal(lineColor({ mode: 'subway', line: '수도권 4호선' }), '#00A5DE');
  assert.equal(lineColor({ mode: 'subway', line: '2호선' }), '#00A84D');
  assert.equal(lineColor({ mode: 'subway', line: '서해선' }), '#81A914');
  assert.equal(lineColor({ mode: 'subway', line: '알수없음' }), GRAY);
});

test('homeRoute keeps real subway sections for both subway and intercity return modes', () => {
  const pkg = {
    stops: [{ kind: 'alley', lat: 37.5829, lng: 127.0008 }],
    home: { lat: 37.5547, lng: 126.9707, name: '서울역 (KTX)' },
  };
  const hpIntercity = {
    mode: 'intercity',
    local_mode: 'subway',
    route: {
      approx: false,
      source: 'local',
      sections: [
        { mode: 'walk', minutes: 4 },
        { mode: 'subway', line: '4호선', start: '혜화', end: '서울', path: [[37.5823, 127.0018], [37.57, 127.01], [37.5549, 126.9716]] },
      ],
    },
  };
  const hr = homeRoute({ package: pkg }, hpIntercity);
  assert.ok(hr);
  assert.equal(hr.real, true);
  assert.equal(hr.sections.length, 2);
  assert.equal(lineColor(hr.sections[1]), '#00A5DE');

  // Taxi / car home plans still return null (existing rule unchanged)
  assert.equal(homeRoute({ package: pkg }, { mode: 'taxi' }), null);
  assert.equal(homeRoute({ package: pkg }, { mode: 'car' }), null);
});
