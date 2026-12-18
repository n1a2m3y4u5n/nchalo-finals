// AI 상담 긴 답 줄이기·스크롤 위치 계산(web/js/concierge-compact.js). 실행: node --test tests/concierge_compact.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  calcReplyScrollTop,
  scrollBehavior,
  slicePackages,
  moreCoursesLabel,
  reviewToggleLabel,
  compactReplyLines,
  foldCardSummary,
} from '../web/js/concierge-compact.js';

test('긴 AI 답: 고정 머리말 높이+여백을 빼고 답의 첫 줄 위로 맞춘다', () => {
  const top = calcReplyScrollTop({
    replyTop: 620,
    scrollHeight: 2800,
    viewportHeight: 900,
    headHeight: 64,
    gap: 12,
  });
  assert.equal(top, 544); // 620 - 64 - 12
});

test('짧은 AI 답: 맨 아래로 내려도 첫 줄이 머리말 아래에 있으면 맨 아래(maxScroll)로 내린다', () => {
  const top = calcReplyScrollTop({
    replyTop: 1120,
    scrollHeight: 1400,
    viewportHeight: 900,
    headHeight: 64,
    gap: 12,
  });
  assert.equal(top, 500); // maxScroll = 1400 - 900 < 1120 - 76
});

test('문서 전체가 화면보다 짧거나 replyTop이 머리말보다 위면 0으로 고정한다', () => {
  assert.equal(calcReplyScrollTop({ replyTop: 120, scrollHeight: 700, viewportHeight: 900, headHeight: 64 }), 0);
  assert.equal(calcReplyScrollTop({ replyTop: 40, scrollHeight: 2000, viewportHeight: 900, headHeight: 64 }), 0);
  assert.equal(calcReplyScrollTop({ replyTop: null, scrollHeight: 1800, viewportHeight: 900, headHeight: 64 }), 900);
});

test('prefers-reduced-motion 이면 애니메이션 없이 이동한다', () => {
  assert.equal(scrollBehavior(true), 'auto');
  assert.equal(scrollBehavior(false), 'smooth');
});

test('패키지 카드 접기·펼치기: 처음 개수만 보이고 나머지는 코스 N개 더 보기', () => {
  const pkgs = [{ id: 'p1' }, { id: 'p2' }, { id: 'p3' }, { id: 'p4' }];
  const folded = slicePackages(pkgs, { expanded: false, initial: 2 });
  assert.equal(folded.visible.length, 2);
  assert.equal(folded.hiddenCount, 2);
  assert.equal(folded.expanded, false);
  assert.equal(moreCoursesLabel(folded.hiddenCount, folded.expanded), '코스 2개 더 보기');

  const opened = slicePackages(pkgs, { expanded: true, initial: 2 });
  assert.equal(opened.visible.length, 4);
  assert.equal(opened.hiddenCount, 0);
  assert.equal(opened.expanded, true);
  assert.equal(moreCoursesLabel(opened.hiddenCount, opened.expanded), '코스 접기');

  const small = slicePackages(pkgs.slice(0, 2), { expanded: false, initial: 2 });
  assert.equal(small.visible.length, 2);
  assert.equal(small.hiddenCount, 0);
  assert.equal(small.expanded, false);
});

test('가게 리뷰 접기·펼치기 단추 문구', () => {
  assert.equal(reviewToggleLabel(1, false), '가게 리뷰 보기');
  assert.equal(reviewToggleLabel(3, false), '가게 리뷰 보기 (3곳)');
  assert.equal(reviewToggleLabel(3, true), '가게 리뷰 접기');
});

test('코스 카드가 있을 때 가격·가게 이름을 되풀이한 목록 줄은 덜어낸다', () => {
  const pkgs = [
    { title: '한잔 패키지', stops: [{ name: '명품수제갈비' }, { name: '뽑고가냥 잠실새내점' }] },
  ];
  const lines = [
    '공연 끝나고 마곡 막차에 맞춰 들르기 좋은 코스를 골랐어요.',
    '1) 한잔 패키지 — 1인 32,550원 (정가 38,450원)',
    '- 명품수제갈비에서 저녁 먹고 이동',
    '막차 전에 여유 있게 귀가할 수 있어요.',
  ];
  assert.deepEqual(compactReplyLines(lines, pkgs), [
    '공연 끝나고 마곡 막차에 맞춰 들르기 좋은 코스를 골랐어요.',
    '막차 전에 여유 있게 귀가할 수 있어요.',
  ]);
  // 모든 줄이 지워질 상황이면 원래 문장을 보존한다
  const onlyList = ['1) 한잔 패키지 — 1인 32,550원'];
  assert.deepEqual(compactReplyLines(onlyList, pkgs), onlyList);
});

test('부가 정보 카드는 한 줄 요약 문구로 만든다', () => {
  assert.equal(
    foldCardSummary({ type: 'places', items: [{ name: '송리단길' }, { name: '방이먹자골목' }, { name: '석촌호수' }] }),
    '찾은 곳 3곳: 송리단길 · 방이먹자골목',
  );
  assert.equal(
    foldCardSummary({ type: 'sources', items: [{ title: '서울 열린데이터', url: 'https://data.seoul.go.kr' }] }),
    '출처 1곳: 서울 열린데이터',
  );
  assert.equal(
    foldCardSummary({ type: 'weather', summary: '맑고 선선해요' }),
    '날씨: 맑고 선선해요',
  );
  assert.equal(
    foldCardSummary({ type: 'last_train', station: '잠실새내', time: '23:54' }),
    '막차: 잠실새내역 23:54',
  );
  assert.equal(
    foldCardSummary({ type: 'tonight', event: { name: '잠실 콘서트' } }),
    '오늘 밤 상황: 잠실 콘서트',
  );
});
