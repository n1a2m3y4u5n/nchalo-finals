// 제휴·광고 자리(web/js/partner-ads.js, #578). 실행: node --test tests/partner_ads.test.mjs ("type":"module" 필요)
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/' };
globalThis.window = globalThis;
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
globalThis.document = { documentElement: { lang: 'ko', dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], getElementById: () => ({}), visibilityState: 'visible' };
const A = await import('../web/js/partner-ads.js');

const pkg = (walk, extra = {}) => ({ stops: [{ kind: 'anchor', name: '공연장' }, { kind: 'alley', name: '코코스타디움' }, { kind: 'home', name: '집' }],
  home_plan: { mode: 'subway', taxi: { minutes: 76, fare_won: 37400 }, route: { sections: [{ mode: 'walk', minutes: walk }, { mode: 'subway', minutes: 40 }] } }, ...extra });

test('집까지 가는 방법: 택시를 골랐을 때만 택시 광고, 자차면 없음, 대중교통이면 역까지 10분 넘게 걸을 때 킥보드', () => {
  assert.match(A.partnerSlotHTML('home', pkg(13)), /지쿠/);
  assert.equal(A.partnerSlotHTML('home', pkg(4)), '');
  const t = A.partnerSlotHTML('home', pkg(4, { home_choice: { mode: 'taxi' } }));
  assert.match(t, /카카오 T 택시/); assert.match(t, /34,400원/);
  assert.equal(A.partnerSlotHTML('home', pkg(13, { home_choice: { mode: 'car' } })), '');
});

test('결제 완료: 택시를 골랐으면 택시, 아니면 마지막 가게 근처 프랜차이즈', () => {
  assert.match(A.partnerSlotHTML('done', pkg(4, { home_choice: { mode: 'taxi' } })), /카카오 T 택시/);
  assert.match(A.partnerSlotHTML('done', pkg(4)), /코코스타디움 근처/);
});

test('모든 카드에 "광고"와 "시연 예시(제휴 전)"', () => {
  for (const h of [A.partnerSlotHTML('home', pkg(13)), A.partnerSlotHTML('done', pkg(4))]) {
    assert.match(h, /class="pa-ad">광고</); assert.match(h, /시연 예시\(제휴 전\)/);
  }
});

test('코스 고르기: 택시를 고를 때만', () => {
  const opts = [{ kind: 'fastest', fare_won: 1850 }, { kind: 'taxi', fare_won: 37400 }];
  assert.equal(A.partnerPickHTML(opts, 0), '');
  assert.match(A.partnerPickHTML(opts, 1), /카카오 T로 택시 부르기/);
});

test('?ads=0 이면 끈다', () => {
  globalThis.location.search = '?ads=0';
  assert.equal(A.partnerSlotHTML('home', pkg(13)), '');
  globalThis.location.search = '';
});

test('#619 홈 띠: 광고 표기 + #/partners, 이동 중 still 은 애니메이션 끔', async () => {
  const m = await import('../web/js/partner-ads.js');
  const h = m.partnerHomeBannerHTML();
  assert.match(h, /href="#\/partners"/);
  assert.match(h, /광고/);
  const pkg = { home_choice: { mode: 'taxi' }, home_plan: { taxi: { fare_won: 20000 } } };
  assert.match(m.partnerSlotHTML('home', pkg, { still: true }), /class="pa pa-still"/);
  assert.doesNotMatch(m.partnerSlotHTML('home', pkg), /pa-still/);
});

test('지도 위 내 위치 말풍선(#645): 택시→택시, 역까지 10분 넘게→킥보드, 그 밖→프랜차이즈, 자차→없음, 닫으면 없음', () => {
  globalThis.location.search = '';
  const ss = new Map();
  globalThis.sessionStorage = { getItem: (k) => (ss.has(k) ? ss.get(k) : null), setItem: (k, v) => ss.set(k, v), removeItem: (k) => ss.delete(k) };
  assert.equal(A.pinKind(pkg(4, { home_choice: { mode: 'taxi' } })), 'taxi');
  assert.equal(A.pinKind(pkg(13)), 'scooter');
  assert.equal(A.pinKind(pkg(4)), 'franchise');
  assert.equal(A.pinKind(pkg(4, { home_choice: { mode: 'car' } })), null);
  const h = A.partnerPinHTML(pkg(4, { home_choice: { mode: 'taxi' } }));
  assert.match(h, /광고 · 카카오 T 택시/); assert.match(h, /3,000원 할인/); assert.match(h, /data-pin-x/); assert.match(h, /rel="noopener noreferrer sponsored"/);
  assert.equal(A.partnerPinHTML(pkg(4, { home_choice: { mode: 'car' } })), '');
  A.dismissPin();
  assert.equal(A.partnerPinHTML(pkg(13)), '');
  ss.clear();
  globalThis.location.search = '?ads=0';
  assert.equal(A.partnerPinHTML(pkg(13)), '');
  globalThis.location.search = '';
});
