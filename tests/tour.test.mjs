// 첫 방문 소개(3장)와 단계별 안내 말풍선 단위 테스트(web/js/tour.js).
// 실행: node --test tests/tour.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

function makeStore() {
  const m = new Map();
  return {
    get length() { return m.size; },
    key: (i) => [...m.keys()][i] ?? null,
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
    clear: () => m.clear(),
  };
}

function makeFakeEl(tag, opts = {}) {
  const listeners = new Map();
  const attrs = new Map();
  const classes = new Set();
  const children = [];
  const el = {
    tagName: tag.toUpperCase(),
    className: opts.className || '',
    _html: '',
    get innerHTML() { return this._html; },
    set innerHTML(v) { this._html = String(v); },
    textContent: opts.textContent || '',
    open: false,
    hidden: false,
    isConnected: true,
    style: {},
    dataset: { ...(opts.dataset || {}) },
    _rect: opts.rect || { left: 40, top: 120, width: 300, height: 180, right: 340, bottom: 300 },
    classList: {
      add: (...cs) => cs.forEach((c) => classes.add(c)),
      remove: (...cs) => cs.forEach((c) => classes.delete(c)),
      contains: (c) => classes.has(c),
      toggle: (c, v) => (v ? classes.add(c) : classes.delete(c)),
    },
    setAttribute: (k, v) => attrs.set(k, String(v)),
    getAttribute: (k) => attrs.get(k) ?? null,
    addEventListener: (t, fn) => {
      if (!listeners.has(t)) listeners.set(t, []);
      listeners.get(t).push(fn);
    },
    removeEventListener: (t, fn) => {
      if (!listeners.has(t)) return;
      listeners.set(t, listeners.get(t).filter((f) => f !== fn));
    },
    dispatch: (t, ev = {}) => {
      (listeners.get(t) || []).slice().forEach((fn) => fn({ target: el, preventDefault() {}, ...ev }));
    },
    getBoundingClientRect() { return this._rect; },
    scrollIntoView() {},
    focus() { globalThis.document.activeElement = el; },
    showModal() { this.open = true; },
    close() { if (this.open) { this.open = false; this.dispatch('close'); } },
    remove() {
      this.isConnected = false;
      const idx = bodyChildren.indexOf(el);
      if (idx >= 0) bodyChildren.splice(idx, 1);
    },
    appendChild(child) { children.push(child); return child; },
    _roles: new Map(),
    querySelector(sel) {
      const m = sel.match(/\[data-role="([^"]+)"\]/);
      if (m) {
        if (!this._roles.has(m[1])) this._roles.set(m[1], makeFakeEl('button', { dataset: { role: m[1] } }));
        return this._roles.get(m[1]);
      }
      return null;
    },
    querySelectorAll() { return []; },
  };
  return el;
}

const bodyChildren = [];
const docListeners = new Map();
let targets = new Map();

globalThis.location = { search: '', hash: '#/login', href: 'http://x/#/login', pathname: '/' };
globalThis.window = globalThis;
globalThis.innerWidth = 390;
globalThis.innerHeight = 844;
globalThis.matchMedia = () => ({ matches: true }); // prefers-reduced-motion: reduce (즉시 닫힘)
globalThis.getComputedStyle = () => ({ display: 'block', visibility: 'visible', opacity: '1' });
globalThis.localStorage = makeStore();
globalThis.sessionStorage = makeStore();
globalThis.addEventListener = () => {};
globalThis.removeEventListener = () => {};
globalThis.requestAnimationFrame = (fn) => { fn(); return 1; };
globalThis.cancelAnimationFrame = () => {};
globalThis.document = {
  activeElement: null,
  documentElement: { lang: 'ko', dataset: {}, style: {} },
  body: {
    appendChild(el) { el.isConnected = true; bodyChildren.push(el); return el; },
  },
  createElement: (tag) => makeFakeEl(tag),
  addEventListener: (t, fn) => {
    if (!docListeners.has(t)) docListeners.set(t, []);
    docListeners.get(t).push(fn);
  },
  removeEventListener: (t, fn) => {
    if (!docListeners.has(t)) return;
    docListeners.set(t, docListeners.get(t).filter((f) => f !== fn));
  },
  querySelector: (sel) => (sel === 'dialog[open]' ? bodyChildren.find((x) => x.tagName === 'DIALOG' && x.open) || null : null),
  querySelectorAll: (sel) => {
    if (sel === 'dialog[open]') return bodyChildren.filter((x) => x.tagName === 'DIALOG' && x.open);
    const hit = targets.get(sel);
    return hit ? [hit] : [];
  },
};

const tour = await import('../web/js/tour.js');

function resetEnv({ search = '', auth = null, tourTargets = {}, seen = true } = {}) {
  tour.resetTour();
  bodyChildren.length = 0;
  globalThis.localStorage.clear();
  globalThis.sessionStorage.clear();
  globalThis.location.search = search;
  if (auth) globalThis.localStorage.setItem('nchalo.auth.v1', JSON.stringify(auth));
  if (seen) tour.writeState({ introDone: true, stopped: false, guided: false, steps: {} });   // 소개를 이미 본 손님(말풍선 시험용). 소개 시험은 seen:false
  targets = new Map();
  for (const [sel, rect] of Object.entries(tourTargets)) {
    targets.set(sel, makeFakeEl('div', { rect }));
  }
}

test('첫 방문 홈에 소개가 저절로 뜨지 않는다(N13), 다시 보기로는 열린다', () => {
  resetEnv({ seen: false });
  assert.equal(tour.maybeShow('/login'), false, '로그인 화면에는 소개를 띄우지 않는다(왼쪽 애니메이션)');
  assert.equal(tour.maybeShow('/start'), false, '첫 방문 홈에서도 소개를 저절로 띄우지 않는다');
  assert.equal(tour.readState().introDone, true);
  assert.equal(bodyChildren.find((x) => x.className === 'tour-intro'), undefined);
});

test('한 번 본 소개는 다시 뜨지 않는다', () => {
  resetEnv({ seen: false });
  assert.ok(tour.replay('/start'), '메뉴 사용법 다시 보기는 소개를 연다');
  const dlg = bodyChildren.find((x) => x.className === 'tour-intro');
  assert.ok(dlg && dlg.open, 'dialog로 열려야 한다');
  assert.equal(dlg.getAttribute('aria-modal'), 'true');

  // 건너뛰기 클릭
  dlg.querySelector('[data-role="skip"]').dispatch('click');
  assert.equal(dlg.open, false);
  assert.equal(tour.readState().introDone, true);

  // 다시 방문해도 뜨지 않는다
  assert.equal(tour.maybeShow('/start'), false, '한 번 본 뒤에는 다시 뜨지 않아야 한다');
});

test('한 번 본 단계 말풍선은 같은 화면에서 다시 뜨지 않는다', () => {
  resetEnv({ tourTargets: { '[data-tour="home-ticket"]': { left: 16, top: 200, width: 358, height: 220 } } });
  assert.equal(tour.maybeShow('/start'), true, '처음 진입한 홈에서는 말풍선이 떠야 한다');
  const layer = bodyChildren.find((x) => x.className === 'tour-layer');
  assert.ok(layer, '말풍선 레이어가 생성돼야 한다');
  assert.match(layer.innerHTML, /aria-live="polite"/);
  assert.match(layer.innerHTML, /여기서 출발·집을 정하면 코스가 바로 나와요/);

  // "다음" 클릭 → 해당 화면 완료
  layer.querySelector('[data-role="next"]').dispatch('click');
  assert.equal(tour.readState().steps.start, true);
  assert.equal(tour.maybeShow('/start'), false, '한 번 본 홈 말풍선은 다시 뜨지 않아야 한다');
});

test('?tour=0이면 소개도 말풍선도 뜨지 않는다', () => {
  resetEnv({
    search: '?tour=0',
    tourTargets: {
      '[data-tour="home-ticket"]': { left: 16, top: 200, width: 358, height: 220 },
      '[data-tour="packages-card"]': { left: 16, top: 200, width: 358, height: 140 },
    },
  });
  assert.equal(tour.maybeShow('/login'), false);
  assert.equal(tour.maybeShow('/start'), false);
  assert.equal(tour.maybeShow('/packages'), false);
  assert.equal(bodyChildren.length, 0);
});

test('시연 계정(데모) 자동 진입이나 ?nologin=1에서는 발표를 방해하지 않는다', () => {
  resetEnv({
    auth: { kind: 'demo', name: '데모 사용자', at: '2026-12-18T12:00:00Z' },
    tourTargets: { '[data-tour="home-ticket"]': { left: 16, top: 200, width: 358, height: 220 } },
  });
  tour.writeState({ introDone: true, stopped: false, guided: false, steps: {} });
  assert.equal(tour.maybeShow('/start'), false, '소개를 본 시연 계정은 말풍선이 자동으로 뜨지 않는다');

  resetEnv({ search: '?nologin=1' });
  assert.equal(tour.maybeShow('/start'), false, '?nologin=1에서는 소개가 뜨지 않는다');
  resetEnv({ auth: { kind: 'presenter', name: '발표', at: '2026-12-18T12:00:00Z' } });
  assert.equal(tour.maybeShow('/start'), false, '발표자 계정에서는 소개가 뜨지 않는다');
});

test('대상 요소가 화면에 없으면 조용히 건너뛴다', () => {
  resetEnv({ tourTargets: {} });
  assert.equal(tour.maybeShow('/start'), false);
  assert.equal(tour.maybeShow('/packages'), false);
  assert.equal(tour.maybeShow('/package/pkg-1'), false);
  assert.equal(tour.maybeShow('/my'), false);
  assert.equal(bodyChildren.length, 0);
  // 대상이 없어서 건너뛴 경우 steps 완료로 잘못 기록되지 않아야 한다
  assert.deepEqual(tour.readState().steps, {});
});

test('대상 요소의 크기가 0이면(숨김) 건너뛴다', () => {
  resetEnv({ tourTargets: { '[data-tour="my-qr"]': { left: 0, top: 0, width: 0, height: 0 } } });
  assert.equal(tour.maybeShow('/my'), false);
  assert.equal(bodyChildren.length, 0);
});

test('말풍선에서 "그만 보기"를 누르면 이후 다른 화면에서도 뜨지 않는다', () => {
  resetEnv({
    tourTargets: {
      '[data-tour="home-ticket"]': { left: 16, top: 200, width: 358, height: 220 },
      '[data-tour="packages-card"]': { left: 16, top: 200, width: 358, height: 140 },
    },
  });
  assert.equal(tour.maybeShow('/start'), true);
  const layer = bodyChildren.find((x) => x.className === 'tour-layer');
  layer.querySelector('[data-role="stop"]').dispatch('click');
  assert.equal(tour.readState().stopped, true);
  assert.equal(tour.maybeShow('/packages'), false);
});

test('소개 3장 끝까지 보고 "시작하기"를 누르면 데모 로그인 뒤에도 단계 안내가 이어진다', () => {
  resetEnv({
    seen: false,
    tourTargets: { '[data-tour="home-ticket"]': { left: 16, top: 200, width: 358, height: 220 } },
  });
  globalThis.localStorage.setItem('nchalo.auth.v1', JSON.stringify({ kind: 'demo', name: '데모 사용자', at: '2026-12-18T12:00:00Z' }));
  assert.equal(tour.maybeShow('/login'), false, '로그인 화면에는 소개가 없다');
  assert.ok(tour.replay('/start'), '메뉴 사용법 다시 보기로 소개를 연다(첫 홈에 저절로 뜨지는 않는다, N13)');
  const dlg = bodyChildren.find((x) => x.className === 'tour-intro');
  const next = dlg.querySelector('[data-role="next"]');
  next.dispatch('click'); // 1 -> 2
  next.dispatch('click'); // 2 -> 3
  assert.equal(next.textContent, '시작하기');
  next.dispatch('click'); // 시작하기
  assert.equal(tour.readState().introDone, true);
  assert.equal(tour.readState().guided, true);

  // 시작하기를 누르면 바로 홈 말풍선이 이어진다
  assert.ok(bodyChildren.some((x) => x.className !== 'tour-intro'), '홈 말풍선이 떠야 한다');
});

test('금지 표현(활성화되지 않은·비활성·죽은 상권)이 소개 문구에 없다', () => {
  const allText = tour.INTRO_SLIDES.map((s) => `${s.title} ${s.body} ${s.visual}`).join(' ');
  assert.doesNotMatch(allText, /활성화되지\s*않은|비활성|죽은\s*상권/);
});

test('localStorage 접근이 막혀도(예외) 크래시 없이 동작한다', () => {
  const orig = globalThis.localStorage;
  globalThis.localStorage = {
    getItem() { throw new Error('blocked'); },
    setItem() { throw new Error('blocked'); },
    removeItem() { throw new Error('blocked'); },
  };
  try {
    assert.deepEqual(tour.readState(), { introDone: false, stopped: false, guided: false, steps: {} });
    assert.doesNotThrow(() => tour.writeState({ introDone: true, stopped: false, guided: false, steps: {} }));
  } finally {
    globalThis.localStorage = orig;
  }
});

test('스와이프 오프셋은 가운데 카드에서 1:1, 양 끝에서는 부드러운 저항을 준다', () => {
  assert.equal(tour.calcSwipeOffset(-100, 1, 3, 360), -100);
  assert.equal(tour.calcSwipeOffset(120, 1, 3, 360), 120);
  assert.equal(tour.calcSwipeOffset(-500, 1, 3, 360), -360);
  // 첫 카드 오른쪽 / 마지막 카드 왼쪽 저항
  assert.equal(tour.calcSwipeOffset(100, 0, 3, 360), 28);
  assert.equal(tour.calcSwipeOffset(-100, 2, 3, 360), -28);
  assert.equal(tour.calcSwipeOffset(500, 0, 3, 360), 90);
});

test('스와이프 방향·임계값·빠른 플릭·세로 제스처 판정이 정확하다', () => {
  // 거리 임계값 초과 → 다음 / 이전
  assert.equal(tour.resolveSwipe({ dx: -90, dy: 5, dtMs: 300, width: 360, index: 0, total: 3 }), 1);
  assert.equal(tour.resolveSwipe({ dx: 90, dy: -4, dtMs: 300, width: 360, index: 1, total: 3 }), -1);
  // 짧은 느린 드래그 → 제자리
  assert.equal(tour.resolveSwipe({ dx: -30, dy: 0, dtMs: 400, width: 360, index: 0, total: 3 }), 0);
  // 짧은 빠른 플릭 → 이동
  assert.equal(tour.resolveSwipe({ dx: -30, dy: 2, dtMs: 50, width: 360, index: 0, total: 3 }), 1);
  // 세로 스크롤 우세 → 무시
  assert.equal(tour.resolveSwipe({ dx: -60, dy: 80, dtMs: 100, width: 360, index: 0, total: 3 }), 0);
  // 경계 밖 → 제자리
  assert.equal(tour.resolveSwipe({ dx: 120, dy: 0, dtMs: 100, width: 360, index: 0, total: 3 }), 0);
  assert.equal(tour.resolveSwipe({ dx: -120, dy: 0, dtMs: 100, width: 360, index: 2, total: 3 }), 0);
});

test('드래그 진행도에 따른 크로스페이드 투명도와 스크롤 필요 판정', () => {
  assert.deepEqual(tour.swipeOpacity(0, 360), { current: 1, neighbor: 0.25 });
  assert.deepEqual(tour.swipeOpacity(-360, 360), { current: 0.4, neighbor: 1 });
  assert.equal(tour.needsScrollIntoView({ top: 180, bottom: 420 }, { height: 844 }), false);
  assert.equal(tour.needsScrollIntoView({ top: 20, bottom: 200 }, { height: 844 }), true);
  assert.equal(tour.needsScrollIntoView({ top: 700, bottom: 820 }, { height: 844 }), true);
});

test('말풍선 배치는 대상을 가리지 않고 뷰포트 안에 머문다', () => {
  const tipSize = { width: 336, height: 120 };
  // 아래 공간 충분 → bottom
  const b = tour.computeTooltipLayout({ left: 16, top: 100, width: 358, height: 180 }, tipSize, { width: 390, height: 844 });
  assert.equal(b.tip.place, 'bottom');
  assert.ok(b.tip.top >= b.spot.top + b.spot.height);
  assert.ok(b.tip.left >= 12 && b.tip.left + tipSize.width <= 390 - 12);

  // 아래 공간 부족, 위 공간 충분 → top
  const t = tour.computeTooltipLayout({ left: 16, top: 420, width: 358, height: 340 }, tipSize, { width: 390, height: 844 });
  assert.equal(t.tip.place, 'top');
  assert.ok(t.tip.top + tipSize.height <= t.spot.top);
  assert.ok(t.tip.top >= 12);

  // PC 넓은 화면에서 위아래가 좁고 왼쪽이 넓음 → left
  const l = tour.computeTooltipLayout({ left: 900, top: 80, width: 480, height: 740 }, tipSize, { width: 1440, height: 900 });
  assert.equal(l.tip.place, 'left');
  assert.ok(l.tip.left + tipSize.width <= l.spot.left);
  assert.ok(l.tip.left >= 12);
});
