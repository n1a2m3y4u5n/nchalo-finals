// 지도 알약 이름 줄이기. 실행: node --test tests/display_name.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { displayName, pillText, stripBranch, normalizeKind } from '../web/js/display-name.js';

test('지점 꼬리를 떼고 브랜드만', () => {
  assert.equal(displayName('뽑아핑 대학로로데오점'), '뽑아핑');
  assert.equal(displayName('나누미떡볶이 성대본점'), '나누미떡볶이');
  assert.equal(stripBranch('스타벅스 혜화역점'), '스타벅스');
  assert.equal(displayName('맘스터치 2호점'), '맘스터치');
  assert.equal(displayName('교보문고 본점'), '교보문고');
});
test('점으로 끝나는 보통 이름은 건드리지 않는다', () => {
  assert.equal(displayName('서점'), '서점');
  assert.equal(displayName('동네책방 서점'), '동네책방 서점');
});
test('긴 업종 말을 줄이고 띄운다', () => {
  assert.equal(normalizeKind('코인노래연습장'), '코인노래방');
  assert.equal(displayName('지르고코인노래연습장'), '지르고 코인노래방');
  assert.equal(displayName('행복노래연습장'), '행복 노래방');
});
test('길면 띄어쓰기에서 끊고 말줄임표를 쓰지 않는다', () => {
  const t = displayName('아주아주 긴이름의 가게 이름입니다 정말로');
  assert.ok(!t.includes('…') && t.length <= 12, t);
  assert.equal(displayName('매우긴한단어로된가게이름입니다'), '매우긴한단어로된가게이름입니다');
});
test('이름이 업종을 말하면 업종은 뺀다', () => {
  assert.deepEqual(pillText('지르고코인노래연습장', '코인노래방'), { name: '지르고 코인노래방', kind: '' });
  assert.deepEqual(pillText('뽑아핑 대학로로데오점', '뽑기방'), { name: '뽑아핑', kind: '뽑기방' });
  assert.deepEqual(pillText('열두글자짜리가게이름입니다', '뽑기방').kind, '');
});
