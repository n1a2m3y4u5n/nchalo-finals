// AI 답변 마크다운 일부(web/js/md.js). 실행: node --test tests/md.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { mdInline, mdLines } from '../web/js/md.js';

test('굵게와 코드, HTML 은 먼저 이스케이프', () => {
  assert.equal(mdInline('**가** 나 `x<y`'), '<strong>가</strong> 나 <code>x&lt;y</code>');
  assert.equal(mdInline('<img src=x onerror=alert(1)> **b**'), '&lt;img src=x onerror=alert(1)&gt; <strong>b</strong>');
  assert.ok(!/<a\b/.test(mdInline('[link](javascript:alert(1))')));
  assert.equal(mdInline('2 * 3 * 4'), '2 * 3 * 4');
});

test('순서 목록 안에 글머리 목록이 중첩된다', () => {
  const html = mdLines([
    '1. **마당너른집 → 슬로스텝**',
    '  - 마당너른집 21:22 (식사 세트)',
    '  - 슬로스텝 22:10',
    '2. **둘째 코스**',
    '  - 하나',
  ]);
  assert.equal((html.match(/<ol/g) || []).length, 1);
  assert.equal((html.match(/<ul/g) || []).length, 2);
  assert.equal((html.match(/<li>/g) || []).length, 5);
  assert.match(html, /<li><strong>마당너른집 → 슬로스텝<\/strong><ul class="ac-md-l"><li>마당너른집 21:22 \(식사 세트\)<\/li>/);
  assert.ok(!html.includes('**'));
});

test('목록이 아닌 줄은 문단, 빈 줄은 무시', () => {
  const html = mdLines(['안녕하세요', '', '- 하나', '- 둘', '끝']);
  assert.equal(html, '<p class="ac-say">안녕하세요</p><ul class="ac-md-l"><li>하나</li><li>둘</li></ul><p class="ac-say">끝</p>');
});

test('번호가 1이 아니면 start 를 남긴다', () => {
  assert.match(mdLines(['3. 셋', '4. 넷']), /<ol class="ac-md-l" start="3">/);
});
