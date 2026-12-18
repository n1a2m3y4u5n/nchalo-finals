// 내 예약 상세 PC stage 배치·QR 모달·타임라인↔지도 연동 단위 테스트.
// 실행: node --test tests/my_detail_stage.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.location = { search: '', hash: '', href: 'http://x/', origin: 'http://x', pathname: '/' };
globalThis.window = globalThis;
const store = new Map();
const sstore = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};
globalThis.sessionStorage = {
  getItem: (k) => (sstore.has(k) ? sstore.get(k) : null),
  setItem: (k, v) => sstore.set(k, String(v)),
  removeItem: (k) => sstore.delete(k),
};
globalThis.addEventListener = () => {};

// 최소 가짜 DOM(dialog.mn-qr 열기/닫기와 이벤트 위임 검증용)
function makeFakeEl(tag) {
  const listeners = new Map();
  const attrs = new Map();
  const classes = new Set();
  const el = {
    tagName: tag.toUpperCase(),
    className: '',
    innerHTML: '',
    open: false,
    style: {},
    dataset: {},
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
    showModal() { this.open = true; },
    close() { if (this.open) { this.open = false; this.dispatch('close'); } },
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  return el;
}

const bodyChildren = [];
globalThis.document = {
  documentElement: { lang: 'ko', dataset: {}, style: {} },
  body: {
    appendChild(el) { bodyChildren.push(el); return el; },
  },
  createElement: (tag) => makeFakeEl(tag),
  addEventListener() {},
  querySelector: (sel) => (sel === 'dialog.mn-qr' ? bodyChildren.find((x) => x.className === 'mn-qr') || null : null),
  querySelectorAll: () => [],
  visibilityState: 'visible',
};

const L = await import('../web/js/my-list.js');
const N = await import('../web/js/my-night.js');

function sampleBooking({ status = 'in_progress', checkins = [{ stop_index: 0, at: '2026-12-18T19:42:00+09:00' }, { stop_index: 1, at: '2026-12-18T20:22:00+09:00' }] } = {}) {
  return {
    booking_id: 'b_stage_1',
    code: 'STG991',
    status,
    party_size: 2,
    nickname: '테스터',
    paid_at: '2026-12-18T18:00:00+09:00',
    created_at: '2026-12-18T18:00:00+09:00',
    updated_at: '2026-12-18T20:22:00+09:00',
    checkins,
    departure: null,
    qr: status === 'confirmed' || status === 'in_progress'
      ? { ticket_id: 't_stage', url: 'http://x/#/checkin/t_stage.sig' }
      : null,
    package: {
      package_id: 'pkg_stage',
      area: 'jamsil',
      mode: 'event',
      leave_at: '2026-12-18T19:30:00+09:00',
      origin: { name: '올림픽공원 KSPO DOME', lat: 37.5199, lng: 127.1272 },
      stops: [
        { index: 0, name: '비스트로', category: '식당', eta: '2026-12-18T19:40:00+09:00', lat: 37.515, lng: 127.122 },
        { index: 1, name: '만리성', category: '중식', eta: '2026-12-18T20:20:00+09:00', lat: 37.512, lng: 127.118 },
      ],
      home: { name: '마곡', lat: 37.5602, lng: 126.8273, arrive_iso: '2026-12-18T22:00:00+09:00' },
      home_plan: {
        mode: 'subway',
        station: '한성백제',
        last_train: '00:51',
        leave_by: '2026-12-18T21:06:00+09:00',
        home_options: [{
          kind: 'fastest',
          default: true,
          depart_at: '2026-12-18T21:06:00+09:00',
          arrive_at: '2026-12-18T22:00:00+09:00',
          total_min: 54,
          sections: [
            { mode: 'walk', minutes: 5, distance_m: 350, from_name: '만리성', to_name: '한성백제' },
            { mode: 'subway', line: '9호선', from_name: '한성백제', to_name: '마곡', minutes: 45, path: [[37.5165, 127.1161], [37.5602, 126.8273]] },
            { mode: 'walk', minutes: 4, distance_m: 280, from_name: '마곡', to_name: '집' },
          ],
        }],
      },
    },
    price: { list_total: 60000, package_total: 50000, saving: 10000, per_person: 25000 },
  };
}

test('라우팅 #/my/<id> 진입 파싱과 대상 예약 선택', () => {
  const r = L.parseMyRoute('#/my/b_stage_1');
  assert.deepEqual(r, { view: 'detail', find: false, bookingId: 'b_stage_1' });
  const b = sampleBooking();
  assert.equal(L.bookingById([b], r.bookingId), b);
  assert.equal(L.bookingById([b], 'b_other'), null);
});

test('nightHTML: stage 배치와 오른쪽 패널 순서(상태 → QR → 길 안내 → 타임라인 → 결제와 관리)', () => {
  const now = Date.parse('2026-12-18T20:40:00+09:00');
  const b = sampleBooking();
  const html = N.nightHTML(b, { guide: 'data-walk-open', now, back: true });

  assert.match(html, /class="scr scr-my mn"/);
  assert.match(html, /class="stage stage-my"/);
  assert.match(html, /data-mn-map/);
  assert.match(html, /data-mn-loc/);
  assert.match(html, /class="panel mn-panel"/);
  assert.match(html, /class="mn-qr-inline"[^>]*data-mn-qr="b_stage_1"/);
  assert.match(html, /data-qr="http:\/\/x\/#\/checkin\/t_stage\.sig"/);
  assert.match(html, /STG991/);

  // 오른쪽 패널 위에서 아래 순서 확인
  const iNow = html.indexOf('data-mn-now=');
  const iQr = html.indexOf('class="mn-qr-inline"');
  const iGuide = html.indexOf('data-walk-open');
  const iCourse = html.indexOf('data-mn-course');
  const iPay = html.indexOf('결제와 관리');
  assert.ok(iNow > 0 && iNow < iQr && iQr < iGuide && iGuide < iCourse && iCourse < iPay,
    `패널 순서 어긋남: now=${iNow}, qr=${iQr}, guide=${iGuide}, course=${iCourse}, pay=${iPay}`);

  // 타임라인 줄에 data-map-key 부여 확인
  assert.match(html, /data-map-key="origin"/);
  assert.match(html, /data-map-key="leg:0"/);
  assert.match(html, /data-map-key="stop:0"/);
  assert.match(html, /data-map-key="leg:1"/);
  assert.match(html, /data-map-key="stop:1"/);
  assert.match(html, /data-map-key="home-leg"/);
  assert.match(html, /data-map-key="home"/);

  // 끝난 예약에는 인라인 QR·길 안내가 나오지 않는다
  const doneHtml = N.nightHTML(sampleBooking({ status: 'completed' }), { guide: '', now });
  assert.doesNotMatch(doneHtml, /class="mn-qr-inline"/);
  assert.match(doneHtml, /일정이 끝났어요/);
});

test('QR 모달 열고 닫기: 닫기 버튼, Esc, 바깥 클릭 모두 닫힌다', () => {
  const b = sampleBooking();
  const dlg = N.openBigQr(b, { guide: 'data-walk-open' });
  assert.ok(dlg && dlg.open, 'QR 모달이 열려야 한다');
  assert.match(dlg.innerHTML, /class="mn-qr-card"/);
  assert.match(dlg.innerHTML, /STG991/);

  // Esc 키로 닫기
  dlg.dispatch('keydown', { key: 'Escape' });
  assert.equal(dlg.open, false, 'Esc로 닫혀야 한다');

  // 다시 열고 바깥(dialog 자체) 클릭으로 닫기
  N.openBigQr(b);
  assert.equal(dlg.open, true);
  dlg.dispatch('click', { target: dlg });
  assert.equal(dlg.open, false, '바깥 클릭으로 닫혀야 한다');

  // 다시 열고 카드 내부 클릭은 닫히지 않아야 하며, 닫기 버튼 클릭은 닫혀야 한다
  N.openBigQr(b);
  assert.equal(dlg.open, true);
  dlg.dispatch('click', { target: { closest: () => null } });
  assert.equal(dlg.open, true, '카드 안쪽 클릭으로 닫히면 안 된다');
  dlg.dispatch('click', { target: { closest: (s) => (s === '[data-qr-close]' ? {} : null) } });
  assert.equal(dlg.open, false, '닫기 버튼으로 닫혀야 한다');

  // closeBigQr 헬퍼 검증
  N.openBigQr(b);
  assert.equal(dlg.open, true);
  N.closeBigQr();
  assert.equal(dlg.open, false);
});

test('nightMapModel: 지금 가게 강조, 지난 가게, 걷기 구간, 귀가 구간 계산', () => {
  const now = Date.parse('2026-12-18T20:40:00+09:00');
  const b = sampleBooking();
  const m = N.nightMapModel(b, now);
  assert.equal(m.origin.name, '올림픽공원 KSPO DOME');
  assert.equal(m.stops.length, 2);
  assert.equal(m.stops[0].isDone, true);
  assert.equal(m.stops[0].isNow, false);
  assert.equal(m.stops[1].isNow, true);
  assert.equal(m.nowKey, 'stop:1');
  assert.deepEqual(m.legs.map((x) => x.key), ['leg:0', 'leg:1']);
  assert.ok(m.homeSections.length >= 2);
  assert.equal(m.home.name, '마곡');
  assert.equal(m.farHome, true); // 잠실 → 마곡 > 15km

  // 시작 전에는 출발지(origin)가 nowKey
  const before = N.nightMapModel(sampleBooking({ status: 'confirmed', checkins: [] }), Date.parse('2026-12-18T19:00:00+09:00'));
  assert.equal(before.nowKey, 'origin');
  assert.equal(before.stops.every((s) => !s.isNow && !s.isDone), true);
});

test('타임라인 ↔ 지도 연동: 줄 클릭 시 지도 이동, 지도 핀 클릭 시 타임라인 스크롤·강조', () => {
  const rows = new Map();
  for (const key of ['origin', 'stop:0', 'stop:1', 'home']) {
    const r = makeFakeEl('li');
    r.dataset.mapKey = key;
    r.scrolled = 0;
    r.scrollIntoView = () => { r.scrolled += 1; };
    rows.set(key, r);
  }
  const root = makeFakeEl('div');
  root.querySelectorAll = (sel) => (sel === '.cb-r.is-focus' ? [...rows.values()].filter((r) => r.classList.contains('is-focus')) : []);
  root.querySelector = (sel) => {
    const m = sel.match(/data-map-key="([^"]+)"/);
    return m ? rows.get(m[1]) || null : null;
  };

  const focused = [];
  const sync = N.bindTimelineMapSync(root, { focus: (k) => focused.push(k) });

  // 1) 타임라인 stop:0 클릭 → 지도 focus('stop:0'), 줄 강조
  root.dispatch('click', {
    target: {
      closest: (s) => (s.includes('data-map-key') ? rows.get('stop:0') : null),
    },
  });
  assert.deepEqual(focused, ['stop:0']);
  assert.equal(rows.get('stop:0').classList.contains('is-focus'), true);
  assert.equal(rows.get('stop:0').scrolled, 0);

  // 2) 타임라인 안의 진행 버튼 클릭 → 지도 포커스로 가로채지 않는다
  root.dispatch('click', {
    target: {
      closest: (s) => (s.includes('button') ? {} : rows.get('stop:1')),
    },
  });
  assert.deepEqual(focused, ['stop:0']);

  // 3) 지도 핀(home) 클릭 → 지도 focus('home') + 타임라인 home 줄 스크롤·강조
  sync.onPinClick('home');
  assert.deepEqual(focused, ['stop:0', 'home']);
  assert.equal(rows.get('stop:0').classList.contains('is-focus'), false);
  assert.equal(rows.get('home').classList.contains('is-focus'), true);
  assert.equal(rows.get('home').scrolled, 1);

  sync.dispose();
});
