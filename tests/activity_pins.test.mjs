// 놀거리 종류(web/js/activity-kinds.js): 새 종류의 한국어 이름·핀 아이콘 파일·취향 보기. 실행: node --test tests/activity_pins.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
const mem = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) }; };
globalThis.localStorage = mem();
globalThis.sessionStorage = mem();
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], visibilityState: 'visible' };
globalThis.addEventListener = () => {};
const { ACT_PIN, ACT_KO, ACT_WORD, isActivity, actWord } = await import('../web/js/activity-kinds.js');
const { PLAYS } = await import('../web/js/taste.js');

const NEW = { climbing: '클라이밍', vr: 'VR방', screen_baseball: '스크린야구', crane: '인형뽑기', craft: '공방 체험', pingpong: '탁구장' };

test('새 놀거리 종류는 한국어 이름과 핀 아이콘이 있다', () => {
  for (const [k, ko] of Object.entries(NEW)) {
    assert.ok(isActivity(k), k);
    assert.equal(ACT_KO[k], ko);
    assert.equal(actWord({ poi_kind: k }), ko);
    assert.ok(ACT_WORD[k][1], `${k} 영문`);
    const f = new URL(`../web/assets/icons/pin-${ACT_PIN[k]}.svg`, import.meta.url);
    assert.ok(existsSync(f), `pin-${ACT_PIN[k]}.svg`);
    const svg = readFileSync(f, 'utf8');
    assert.match(svg, /viewBox="0 0 24 24"/);
    assert.match(svg, /stroke="white" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/);
  }
});

test('모든 놀거리 종류의 핀 아이콘 파일이 있다', () => {
  for (const [k, name] of Object.entries(ACT_PIN)) {
    assert.ok(existsSync(new URL(`../web/assets/icons/pin-${name}.svg`, import.meta.url)), `${k} -> pin-${name}.svg`);
  }
});

test('취향 설문 놀거리 보기에 새 종류가 있고 한글 이름이다', () => {
  const keys = PLAYS.map((r) => r[0]);
  for (const k of ['climbing', 'vr', 'screen_baseball', 'craft', 'pingpong']) assert.ok(keys.includes(k), k);
  for (const r of PLAYS) assert.match(r[1], /[가-힣]/);
});
