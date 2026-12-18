// 로그인 지도 동선 애니메이션(web/js/login-anim.js)과 오프라인 경로 데이터(web/assets/login-snakes.json) 검증.
// 실행: node --test tests/login_anim.test.mjs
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

const { projectPoint, measurePath, slicePolyline, nextRouteIndex } = await import('../web/js/login-anim.js');

const ROOT = path.resolve(import.meta.dirname, '..');
const DATA_PATH = path.join(ROOT, 'web', 'assets', 'login-snakes.json');
const ICONS_DIR = path.join(ROOT, 'web', 'assets', 'icons');
const CSS_PATH = path.join(ROOT, 'web', 'css', 'login-anim.css');

test('login-snakes.json: 크기 200KB 이하, 잠실 실제 도로 경로 8~12개, 아이콘 파일 존재', () => {
  const stat = fs.statSync(DATA_PATH);
  assert.ok(stat.size > 500 && stat.size <= 200 * 1024, `unexpected size: ${stat.size}`);
  const data = JSON.parse(fs.readFileSync(DATA_PATH, 'utf8'));
  assert.ok(data.proj?.wide && data.proj?.narrow, 'wide/narrow 투영 정보 필요');
  assert.ok(Array.isArray(data.routes), 'routes 배열 필요');
  assert.ok(data.routes.length >= 8 && data.routes.length <= 12, `route count=${data.routes.length}`);

  let stopCount = 0;
  for (const r of data.routes) {
    assert.ok(r.id && Array.isArray(r.pts) && r.pts.length >= 4, `route ${r.id} pts 부족`);
    for (const [lat, lng] of r.pts) {
      assert.ok(lat > 37.49 && lat < 37.53, `lat out of Jamsil: ${lat}`);
      assert.ok(lng > 127.06 && lng < 127.11, `lng out of Jamsil: ${lng}`);
    }
    for (const s of r.stops || []) {
      stopCount += 1;
      assert.ok(s.t > 0 && s.t < 1, `stop t out of range: ${s.t}`);
      const iconFile = path.join(ICONS_DIR, `pin-${s.icon}.svg`);
      assert.ok(fs.existsSync(iconFile), `아이콘 파일 없음: ${iconFile}`);
    }
  }
  assert.ok(stopCount >= 6, `가게 지점이 너무 적음: ${stopCount}`);
});

test('projectPoint: 중심 좌표가 viewBox 정중앙으로 투영된다', () => {
  const proj = { w: 1600, h: 1800, z: 15.4, lat0: 37.510886, lng0: 127.083495 };
  const [x, y] = projectPoint(proj.lat0, proj.lng0, proj);
  assert.ok(Math.abs(x - 800) < 0.01);
  assert.ok(Math.abs(y - 900) < 0.01);
});

test('measurePath + slicePolyline: 고정 길이 실선 조각과 머리 좌표를 정확히 자른다', () => {
  const pts = [[0, 0], [100, 0], [100, 100]];
  const { cum, total } = measurePath(pts);
  assert.equal(total, 200);

  const mid = slicePolyline(pts, cum, 50, 150);
  assert.ok(mid);
  assert.equal(mid.d, 'M50.0,0.0L100.0,0.0L100.0,50.0');
  assert.deepEqual(mid.head, [100, 50]);

  assert.equal(slicePolyline(pts, cum, 200, 260), null);
  assert.equal(slicePolyline(pts, cum, -50, 0), null);
});

test('nextRouteIndex: 다른 지렁이가 사용 중인 경로를 피한다', () => {
  const busy = new Set([0, 1, 2]);
  const pick = nextRouteIndex(6, 0, busy, 1);
  assert.equal(pick, 3);
  assert.notEqual(pick, 0);
});

test('login-anim.css: 점선·파선·그라데이션 없음 + reduced-motion 대응', () => {
  const css = fs.readFileSync(CSS_PATH, 'utf8');
  assert.doesNotMatch(css, /dashed|dotted|stroke-dasharray|gradient/i);
  assert.match(css, /prefers-reduced-motion:\s*reduce/);
});
