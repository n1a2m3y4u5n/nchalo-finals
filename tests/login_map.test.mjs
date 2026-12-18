// 로그인 왼쪽 경로 지도(web/js/login-map.js)와 미리 만든 경로(web/assets/login-routes.json) 검증.
// 실행: node --test tests/login_map.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
globalThis.document = {
  documentElement: { lang: 'ko', dataset: {} },
  head: { appendChild() {} },
  querySelector: () => null,
  querySelectorAll: () => [],
  addEventListener() {},
  removeEventListener() {},
  hidden: false,
};
globalThis.getComputedStyle = () => ({ getPropertyValue: () => '' });

const { keepPins, loginRouteColor } = await import('../web/js/login-map.js');
const { PIN_ICON } = await import('../web/js/routes-map.js');

const ROOT = path.resolve(import.meta.dirname, '..');
const read = (...p) => fs.readFileSync(path.join(ROOT, ...p), 'utf8');

test('login-routes.json: 홍대·연남 실제 보행망 경로 10~14개, 좌표 소수 5자리, 작은 파일', () => {
  const size = fs.statSync(path.join(ROOT, 'web', 'assets', 'login-routes.json')).size;
  assert.ok(size > 1000 && size <= 60 * 1024, `size ${size}`);
  const d = JSON.parse(read('web', 'assets', 'login-routes.json'));
  assert.equal(d.area, 'mapo');
  assert.ok(d.routes.length >= 10 && d.routes.length <= 14, `routes ${d.routes.length}`);
  const [[s, w], [n, e]] = d.bounds;
  const dec = (v) => (String(v).split('.')[1] || '').length <= 5;
  const starts = new Set(d.routes.map((r) => r.start.join(',')));
  assert.ok(starts.size >= 4, `starts ${starts.size}`);
  for (const r of d.routes) {
    assert.ok(r.lines.length >= 1 && r.pins.length >= 1);
    for (const ln of r.lines) {
      assert.ok(ln.length >= 5, '보행망 선은 직선(점 2개)이 아니다');
      for (const [la, lg] of ln) {
        assert.ok(la >= s && la <= n && lg >= w && lg <= e);
        assert.ok(dec(la) && dec(lg));
      }
    }
    for (const p of r.pins) {
      const icon = PIN_ICON[p.kind];
      if (icon) assert.ok(fs.existsSync(path.join(ROOT, 'web', 'assets', 'icons', `pin-${icon}.svg`)), icon);
    }
  }
});

test('keepPins: 화면에서 가까운 핀은 앞의 것 하나만', () => {
  assert.deepEqual(keepPins([{ x: 0, y: 0 }, { x: 10, y: 0 }, { x: 100, y: 0 }], 30), [true, false, true]);
});

test('loginRouteColor: 0번만 파랑, 나머지는 파랑이 다시 나오지 않는다', () => {
  const blue = loginRouteColor(0);
  for (let i = 1; i < 20; i += 1) assert.notEqual(loginRouteColor(i), blue);
});

test('로그인 화면: 움직임 없음, 계획 API 안 부름, 금지 장식 없음', () => {
  const js = read('web', 'js', 'login-map.js') + read('web', 'js', 'views', 'login.js');
  assert.doesNotMatch(js, /requestAnimationFrame|setInterval|drawPath|popIn|\/api\/plan/);
  const css = read('web', 'css', 'login.css');
  assert.doesNotMatch(css, /gradient|dashed|dotted|dasharray|@keyframes|animation:/);
});
