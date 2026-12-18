// 홈 탑승권: 큰 글씨를 줄여도(is-long, is-xlong) 가운데 표·이음선과 같은 가운데 줄에 서야 한다.
// 기본 큰 글씨는 줄 높이 48px, 줄인 것은 줄 높이 + 위아래 여백 = 48px 이어야 첫 줄 가운데가 같다.
// 실행: node --test tests/home_ticket_align.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const css = readFileSync(new URL('../web/css/home-ticket.css', import.meta.url), 'utf8');
const rule = (sel) => {
  const m = css.match(new RegExp(`${sel.replace(/[.]/g, '\\.')}\\s*\\{([^}]*)\\}`));
  assert.ok(m, `${sel} 규칙이 있어야 한다`);
  return m[1];
};
const px = (decl, prop) => { const m = decl.match(new RegExp(`(?:^|[;\\s])${prop}:\\s*([^;]+)`)); return m ? m[1].trim() : null; };
const rowHeight = (decl) => {
  const lh = parseFloat(px(decl, 'line-height'));
  const pad = px(decl, 'padding');
  const v = pad ? parseFloat(pad.split(/\s+/)[0]) : 0; // "9px 0" = 위아래 9px
  return lh + 2 * v;
};

test('큰 글씨 기본 줄 높이는 48px', () => {
  assert.equal(parseFloat(px(rule('.bp-big'), 'line-height')), 48);
});
test('줄인 큰 글씨도 줄 높이 + 위아래 여백이 48px', () => {
  assert.equal(rowHeight(rule('.bp-big.is-long')), 48);
  assert.equal(rowHeight(rule('.bp-big.is-xlong')), 48);
});
test('가운데 표 줄은 위 여백 14px + 20px 높이로 48px 줄의 가운데(24px)', () => {
  assert.equal(parseFloat(px(rule('.bp-mid'), 'padding-top')) + 20 / 2, 48 / 2);
});
