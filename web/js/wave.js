// 파도 로딩(확인 12, web/proto/motion.html 승인본). 화면 아래에서 물결 3겹이 차오르고 말랑이가 앞 물결 마루에 떠 있다.
// 물이 60%에 닿으면 화면 한가운데에 흰 로고와 N차로가 뜨고, 요청이 끝나면 물이 위로 넘쳐 화면 밖으로 빠진다.
//
// 핵심 순간은 wave(work, kind, HOLD): 바로 띄우고 최소 1.2초(움직임 줄이기는 제외) 뒤에 결과를 보여 준다. 요청 자체는 늦추지 않는다.
// 쓰는 법: const res = await wave(() => api.post('/api/plan', req), 'plan');
//  - 350ms 안에 끝나는 요청은 아무것도 띄우지 않는다(깜빡임 없음).
//  - 끝나면 물이 덮는 600ms 뒤에 결과를 돌려주고, 물이 빠지는 600ms는 결과를 그린 화면 위에서 돈다.
//  - 실패하면 덮지 않고 200ms 만에 사라지며 오류를 그대로 던진다(부르는 쪽의 오류 화면이 받는다).
//  - transform·opacity만 움직이고, rAF 고리는 하나이며 숨으면 멈춘다. 움직임 줄이기면 멈춘 물결과 단계별 수위만.
import { getLang } from './i18n.js';
import { tasteKnown } from './taste.js';

const DELAY = 350;
const COVER_MS = 600;
const SLIDE_MS = 600;
const LOGO_AT = 0.6;
const HOLD_MS = 1200;
/** 핵심 순간(조건 확정, 인원·성별·취향 다시 계산, 결제)용 옵션: 요청이 350ms 안에 끝나도 띄우고, 물이 다 차오르는 때까지 최소 1.2초 보여 준다. */
export const HOLD = { minShow: HOLD_MS };

// 상태 문구: 그 종류의 요청이면 늘 참인 말만. 마지막 문구에서 멈춘다(되돌아가며 같은 말을 다시 하지 않는다).
const LINES = {
  concierge: [['말씀하신 조건을 읽고 있어요', 'Reading what you asked'], ['오늘 밤 동선을 맞춰 보고 있어요', 'Fitting tonight together'], ['답을 정리하고 있어요', 'Putting the answer together']],
  plan: [['고른 조건으로 동선을 짜고 있어요', 'Planning with your choices'], ['가게와 가격을 맞춰 보고 있어요', 'Matching places and prices']],
  replan: [['물어보신 내용을 읽고 있어요', 'Reading your question'], ['남은 동선에 맞춰 보고 있어요', 'Fitting it to the rest of your night']],
  book: [['예약을 확정하고 있어요', 'Confirming your booking']],
  pay: [['결제를 마치고 있어요', 'Finishing the payment']],
  photo: [['보내 주신 사진을 확인하고 있어요', 'Checking your photo']],
};
// 동선 찾기(/api/plan)의 단계 줄(확인 14 · 2차, 260:1390). 엔진이 막차·동선으로 후보를 찾고 추린 뒤, 취향 모델이 그 안에서 순서만 정한다.
// 취향 단계는 설문을 했거나 배운 기록이 있는 일행에게만 보인다(없으면 그 줄을 빼서 하지 않는 일을 한다고 말하지 않는다).
const STEPS = [
  { id: 'find', done: ['막차와 동선으로 갈 곳을 찾았어요', 'Found places that fit the last train and route'], now: ['막차와 동선으로 갈 곳을 찾는 중', 'Finding places that fit the last train and route'], at: 0 },
  { id: 'cut', done: ['그중 후보 3개를 추렸어요', 'Narrowed it to three options'], now: ['후보 3개를 추리는 중', 'Narrowing to three options'], at: 900 },
  { id: 'taste', done: ['취향·고른 코스·후기로 순서를 정했어요', 'Ordered by your taste, picks and reviews'], now: ['취향·고른 코스·후기로 순서를 정하는 중', 'Ordering by your taste, picks and reviews'], at: 1800 },
  { id: 'show', done: ['정리해서 보여 드릴게요', 'Putting it on screen'], now: ['정리해서 보여 드릴게요', 'Putting it on screen'], at: Infinity },
];
const CHECK = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11"/><path d="M7 12.5l3.2 3.2L17 9"/></svg>';

// 기다림 예상(ms): 수위가 이 시간 즈음 로고 높이에 닿는다. 100%는 응답이 와야만.
const EXPECT = { concierge: 4500, plan: 2600, replan: 4500, book: 1200, pay: 1200, photo: 3000 };

const MALANG = `<svg viewBox="0 0 200 200" aria-hidden="true"><path d="M28 164C28 112 58 74 100 74C142 74 172 112 172 164C172 180 150 186 100 186C50 186 28 180 28 164Z" fill="white" stroke-width="6" stroke-linejoin="round" stroke="#1B2333"/><path d="M78 144C81.3137 144 84 140.418 84 136C84 131.582 81.3137 128 78 128C74.6863 128 72 131.582 72 136C72 140.418 74.6863 144 78 144Z" fill="#1B2333"/><path d="M79.8 135.24C81.0592 135.24 82.08 134.219 82.08 132.96C82.08 131.701 81.0592 130.68 79.8 130.68C78.5408 130.68 77.52 131.701 77.52 132.96C77.52 134.219 78.5408 135.24 79.8 135.24Z" fill="white"/><path d="M122 144C125.314 144 128 140.418 128 136C128 131.582 125.314 128 122 128C118.686 128 116 131.582 116 136C116 140.418 118.686 144 122 144Z" fill="#1B2333"/><path d="M123.8 135.24C125.059 135.24 126.08 134.219 126.08 132.96C126.08 131.701 125.059 130.68 123.8 130.68C122.541 130.68 121.52 131.701 121.52 132.96C121.52 134.219 122.541 135.24 123.8 135.24Z" fill="white"/><path d="M119.941 45.3817L72.9899 55.3614C69.7487 56.0504 67.6796 59.2365 68.3685 62.4778L72.9426 83.997C73.6315 87.2383 76.8177 89.3074 80.0589 88.6184L127.01 78.6387C130.251 77.9497 132.32 74.7636 131.631 71.5223L127.057 50.0031C126.368 46.7618 123.182 44.6927 119.941 45.3817Z" fill="#1F5BFF" stroke-width="5" stroke="#1B2333"/><path d="M109.451 53.7456L109.832 55.5389M114.025 75.2649L113.644 73.4716M110.594 59.1254L111.357 62.712M112.119 66.2985L112.881 69.885" stroke-width="3" stroke="white"/><path d="M91.2581 73.9699C93.9592 73.3958 95.6834 70.7407 95.1093 68.0396C94.5351 65.3386 91.88 63.6143 89.179 64.1885C86.4779 64.7626 84.7536 67.4177 85.3278 70.1188C85.9019 72.8198 88.557 74.5441 91.2581 73.9699Z" fill="white"/></svg>`;
const LOGO = `<svg viewBox="0 0 36 24" fill="none" aria-hidden="true"><path d="M4.5 0H31.5C32.6935 0 33.8381 0.474106 34.682 1.31802C35.5259 2.16193 36 3.30653 36 4.5V8.25C35.0054 8.25 34.0516 8.64509 33.3484 9.34835C32.6451 10.0516 32.25 11.0054 32.25 12C32.25 12.9946 32.6451 13.9484 33.3484 14.6517C34.0516 15.3549 35.0054 15.75 36 15.75V19.5C36 20.6935 35.5259 21.8381 34.682 22.682C33.8381 23.5259 32.6935 24 31.5 24H4.5C3.30653 24 2.16193 23.5259 1.31802 22.682C0.474106 21.8381 0 20.6935 0 19.5L0 15.75C0.994562 15.75 1.94839 15.3549 2.65165 14.6517C3.35491 13.9484 3.75 12.9946 3.75 12C3.75 11.0054 3.35491 10.0516 2.65165 9.34835C1.94839 8.64509 0.994562 8.25 0 8.25L0 4.5C0 3.30653 0.474106 2.16193 1.31802 1.31802C2.16193 0.474106 3.30653 0 4.5 0Z" fill="#ffffff"/><path d="M10.5 15.75C15 15.75 19.5 8.25 25.5 8.25" stroke-width="2.4" stroke-linecap="round" stroke="#1f5bff"/><circle cx="10.5" cy="15.75" r="2.25" fill="#1f5bff"/><circle cx="25.5" cy="8.25" r="2.25" fill="#1f5bff"/></svg>`;

const reduced = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
const say = (pair) => (getLang() === 'en' ? pair[1] : pair[0]);

let ui = null;
/** 파도 덮개를 맨 위층에 올리고 내린다(popover를 못 쓰는 브라우저는 z-index만으로 둔다). */
function layer(on) {
  const r = ui && ui.root;
  if (!r || !r.showPopover) return;
  try { if (on !== r.matches(':popover-open')) (on ? r.showPopover() : r.hidePopover()); } catch (_) { /* 이미 그 상태 */ }
}
function build() {
  if (ui) return ui;
  const root = document.createElement('div');
  root.className = 'wave';
  root.setAttribute('aria-hidden', 'true');
  if (root.showPopover) root.setAttribute('popover', 'manual'); // 맨 위층(top layer): 인원 바꾸기 같은 시트(dialog) 위로도 물이 차오른다
  root.innerHTML = `<div class="wave-msg"><span></span></div>
    <div class="wave-sea"><svg class="wave-svg"><g class="wave-layer"><path fill="#c7d6ff"/></g><g class="wave-layer"><path fill="#6f95ff"/></g><g class="wave-layer"><path fill="#1f5bff"/></g></svg></div>
    <div class="wave-steps" hidden><ol></ol><p class="wave-steps-note"></p></div>
    <div class="wave-brand">${LOGO}<b>N차로</b></div>
    <div class="wave-malang">${MALANG}</div>`;
  const live = document.createElement('p');
  live.className = 'sr-only';
  live.setAttribute('role', 'status');
  live.setAttribute('aria-live', 'polite');
  document.body.append(root, live);
  const layers = [...root.querySelectorAll('.wave-layer')];
  ui = {
    root, live,
    msg: root.querySelector('.wave-msg'), text: root.querySelector('.wave-msg span'),
    steps: root.querySelector('.wave-steps'),
    sea: root.querySelector('.wave-sea'), svg: root.querySelector('.wave-svg'),
    brand: root.querySelector('.wave-brand'), malang: root.querySelector('.wave-malang'),
    // 뒤 9초, 가운데 6초, 앞 4초 주기. 서로 다른 방향·속도로 흐른다.
    layers: [
      { el: layers[0], period: 9, amp: 8, len: 260, dy: -18, dir: -1 },
      { el: layers[1], period: 6, amp: 9, len: 210, dy: -8, dir: 1 },
      { el: layers[2], period: 4, amp: 10, len: 240, dy: 0, dir: -1 },
    ],
  };
  addEventListener('resize', () => { if (state.on) paths(); });
  return ui;
}

const state = { on: false, phase: 'idle', level: 0, target: 0, raf: 0, t0: 0, W: 0, H: 0, M: 76, logo: false, kind: 'plan', line: 0, lineTimer: 0, hideTimer: 0 };

function paths() {
  const { svg, layers } = ui;
  state.W = innerWidth; state.H = innerHeight;
  state.M = state.W >= 1024 ? 108 : 76;
  ui.malang.style.width = ui.malang.style.height = `${state.M}px`;
  ui.malang.style.marginLeft = `${-state.M / 2}px`;
  const { W, H } = state;
  svg.setAttribute('width', W); svg.setAttribute('height', H * 2);
  for (const L of layers) {
    let d = `M${-L.len * 2} ${H * 2} L${-L.len * 2} ${L.dy}`;
    for (let x = -L.len * 2; x <= W + L.len * 2; x += 6) d += ` L${x} ${(L.dy + L.amp * Math.sin((x / L.len) * Math.PI * 2)).toFixed(2)}`;
    d += ` L${W + L.len * 2} ${H * 2} Z`;
    L.el.firstElementChild.setAttribute('d', d);
  }
  // 로고는 화면 한가운데(물이 60%면 이미 물속이라 흰색이 읽힌다)
  ui.brand.style.setProperty('--logo-y', `${Math.round(H * 0.5 - (ui.brand.offsetHeight || 110) / 2)}px`);
}

function frame(now) {
  const rm = reduced();
  const t = (now - state.t0) / 1000;
  if (state.phase === 'rise') {
    const p = 1 - Math.exp(-(now - state.t0) / (EXPECT[state.kind] || 3000));
    // 흉내 낸 진행은 응답이 오기 전에는 92%를 넘지 않는다. 움직임 줄이기면 10% 단위 계단.
    state.target = 0.04 + Math.min(p, 0.92) * 0.9;
    if (rm) state.target = Math.floor(state.target * 10) / 10 || 0.04;
  }
  state.level += rm && state.phase === 'rise' ? state.target - state.level : (state.target - state.level) * 0.08;
  const { W, H, M, level } = state;
  const baseY = H * (1 - level) + 10;
  ui.sea.style.transform = `translate3d(0, ${baseY.toFixed(2)}px, 0)`;
  let frontShift = 0;
  for (const L of ui.layers) {
    const shift = rm ? 0 : ((t / L.period) % 1) * L.len * L.dir;
    if (L === ui.layers[2]) frontShift = shift;
    L.el.style.transform = `translate3d(${shift.toFixed(2)}px, 0, 0)`;
  }
  // 말랑이: 앞 물결 마루 높이를 따라 떠 있고, 그 자리 기울기만큼(±4°) 기운다
  const F = ui.layers[2];
  const ph = ((W / 2 - frontShift) / F.len) * Math.PI * 2;
  const crest = F.amp * Math.sin(ph);
  const slope = F.amp * Math.cos(ph) * ((Math.PI * 2) / F.len);
  const bob = rm ? 0 : Math.sin(t * 1.7) * 2;
  const my = baseY + crest - M * 0.8 + bob;
  const rot = rm ? 0 : Math.max(-4, Math.min(4, ((Math.atan(slope) * 180) / Math.PI) * 0.9));
  ui.malang.style.transform = `translate3d(0, ${my.toFixed(2)}px, 0) rotate(${rot.toFixed(2)}deg)`;
  if (!state.logo && level >= LOGO_AT) { state.logo = true; ui.brand.classList.add('on'); ui.root.dataset.logo = '1'; }
  ui.msg.style.transform = `translate3d(0, ${Math.max(96, my - 52).toFixed(2)}px, 0)`;
  ui.root.dataset.level = level.toFixed(2);
  if (state.on && state.phase !== 'slide') state.raf = requestAnimationFrame(frame);
}

let stepTimers = [];
/** 단계 줄: 앞 단계는 시간에 맞춰 체크되고, 마지막 "정리해서 보여 드릴게요"는 응답이 와야 체크된다. */
function steps(on, finished = false) {
  stepTimers.forEach(clearTimeout);
  stepTimers = [];
  const box = ui.steps;
  if (!on) { if (!finished) box.hidden = true; return; }
  const list = STEPS.filter((x) => x.id !== 'taste' || tasteKnown());
  box.hidden = false;
  box.querySelector('.wave-steps-note').textContent = list.some((x) => x.id === 'taste')
    ? say(['AI는 후보 3개 안에서 순서만 정해요', 'AI only orders the three options']) : '';
  const ol = box.querySelector('ol');
  ol.innerHTML = list.map((x) => `<li data-s="${x.id}"><i>${CHECK}</i><span></span><b class="wave-bar" aria-hidden="true"><b></b></b></li>`).join('');
  const set = (k) => {
    list.forEach((x, i) => {
      const li = ol.children[i];
      const st = i < k ? 'done' : i === k ? 'now' : 'todo';
      li.className = st;
      li.querySelector('span').textContent = say(st === 'done' ? x.done : x.now);
    });
    const cur = list[k];
    if (cur) ui.live.textContent = say(cur.now);
  };
  set(0);
  list.forEach((x, i) => { if (i > 0 && Number.isFinite(x.at)) stepTimers.push(setTimeout(() => set(i), x.at)); });
  box._finish = () => { stepTimers.forEach(clearTimeout); set(list.length); };
}

function lines(on) {
  clearInterval(state.lineTimer);
  if (state.kind === 'plan') { steps(on); if (on) { ui.text.textContent = ''; } return; }
  if (!on) return;
  const list = LINES[state.kind] || LINES.plan;
  state.line = 0;
  ui.text.textContent = say(list[0]);
  ui.live.textContent = say(list[0]);
  state.lineTimer = setInterval(() => {
    if (state.line >= list.length - 1) { clearInterval(state.lineTimer); return; }
    state.line += 1;
    const next = say(list[state.line]);
    ui.live.textContent = next;
    if (reduced()) { ui.text.textContent = next; return; }
    ui.text.classList.add('swap');
    setTimeout(() => { ui.text.textContent = next; ui.text.classList.remove('swap'); }, 200);
  }, 2400);
}

function show(kind) {
  build();
  clearTimeout(state.hideTimer);
  cancelAnimationFrame(state.raf);
  Object.assign(state, { on: true, phase: 'rise', level: 0, target: 0.04, logo: false, kind });
  const r = ui.root;
  r.className = 'wave on';
  layer(true);
  delete r.dataset.logo;
  ui.sea.style.transition = 'none';
  ui.malang.style.opacity = ''; ui.msg.style.opacity = '';
  ui.steps.style.opacity = ''; ui.steps.style.transition = ''; ui.steps.hidden = true;
  ui.malang.style.transition = ui.msg.style.transition = '';
  ui.brand.classList.remove('on', 'leave');
  paths();
  document.body.classList.add('wave-open');
  lines(true);
  state.t0 = performance.now();
  state.raf = requestAnimationFrame(frame);
}

function hideNow() {
  state.on = false; state.phase = 'idle';
  cancelAnimationFrame(state.raf);
  lines(false);
  if (!ui) return;
  ui.steps.hidden = true;
  ui.root.className = 'wave';
  layer(false);
  ui.live.textContent = '';
  ui.sea.style.transition = 'none';
  ui.brand.classList.remove('on', 'leave');
  document.body.classList.remove('wave-open');
}

/** 성공: 물이 화면 위로 넘칠 때까지 차오른다(600ms). 다 덮으면 풀린다. 그 뒤 물이 빠지는 건 따로 돈다. */
function cover() {
  if (state.kind === 'plan' && ui.steps._finish) { ui.steps._finish(); ui.steps._finish = null; }
  clearInterval(state.lineTimer);
  stepTimers.forEach(clearTimeout);
  ui.root.dataset.progress = '1';
  if (reduced()) { hideNow(); return Promise.resolve(); }
  return new Promise((done) => {
    state.phase = 'cover';
    ui.malang.style.transition = 'opacity 200ms cubic-bezier(.2,0,0,1)'; ui.malang.style.opacity = '0';
    ui.msg.style.transition = 'opacity 120ms cubic-bezier(.2,0,0,1)'; ui.msg.style.opacity = '0';
    ui.steps.style.transition = 'opacity 200ms cubic-bezier(.2,0,0,1) 160ms'; ui.steps.style.opacity = '0';
    const from = state.level, start = performance.now();
    const ease = (x) => 1 - (1 - x) ** 3.2; // cubic-bezier(.3,0,0,1)에 가깝게
    cancelAnimationFrame(state.raf);
    const step = (now) => {
      if (!state.on) { done(); return; }
      const k = Math.min(1, (now - start) / COVER_MS);
      state.level = state.target = from + (1.25 - from) * ease(k);
      frame(now);
      cancelAnimationFrame(state.raf);
      if (k < 1) state.raf = requestAnimationFrame(step); else done();
    };
    state.raf = requestAnimationFrame(step);
  });
}

/** 다 덮은 물이 통째로 위로 빠지며 아래(이미 결과를 그린) 화면을 드러낸다. */
function slide() {
  if (!state.on) return;
  state.phase = 'slide';
  cancelAnimationFrame(state.raf);
  ui.root.classList.add('out');
  ui.sea.style.transition = `transform ${SLIDE_MS}ms cubic-bezier(.3,0,0,1)`;
  ui.sea.style.transform = `translate3d(0, ${-state.H * 2.2}px, 0)`;
  ui.brand.style.setProperty('--logo-y', `${-state.H * 0.4}px`);
  ui.brand.classList.add('leave');
  reveal();
  state.hideTimer = setTimeout(hideNow, SLIDE_MS + 20);
}

/** 실패: 덮지 않고 200ms 만에 걷힌다. 아래 오류 화면이 바로 보인다. */
function fail() {
  if (reduced()) { hideNow(); return; }
  state.phase = 'fail';
  lines(false);
  ui.root.classList.add('gone');
  state.hideTimer = setTimeout(hideNow, 220);
}

/** 물이 빠질 때 화면 내용이 8px 아래에서 떠오른다(화면 전환과 같은 움직임). */
function reveal() {
  const v = document.getElementById('view');
  if (!v || reduced()) return;
  v.classList.remove('view-in');
  void v.offsetWidth;
  v.classList.add('view-in');
}

let inflight = 0;
/**
 * work(함수 또는 Promise)를 기다리는 동안 파도 로딩을 띄운다. 결과·오류는 그대로 돌려준다.
 * 이미 다른 기다림이 로더를 띄우고 있으면 겹쳐 띄우지 않고 기다리기만 한다.
 */
export async function wave(work, kind = 'plan', { delay = DELAY, minShow = 0 } = {}) {
  const p = typeof work === 'function' ? Promise.resolve().then(work) : Promise.resolve(work);
  if (inflight > 0 || typeof document === 'undefined') return p;
  inflight += 1;
  let shown = false;
  const hold = minShow > 0 && !reduced();
  let timer = 0;
  if (hold) { if (!state.on) { shown = true; show(kind); } } else timer = setTimeout(() => { if (!state.on) { shown = true; show(kind); } }, delay);
  try {
    const res = await p;
    clearTimeout(timer);
    if (shown && state.on) {
      const left = minShow - COVER_MS - (performance.now() - state.t0); // 물이 다 차오르는 때가 최소 시간에 닿도록 덮기를 늦춘다
      if (hold && left > 0) await new Promise((r) => setTimeout(r, left));
      if (state.on) { await cover(); setTimeout(slide, 0); }
    }
    return res;
  } catch (err) {
    clearTimeout(timer);
    if (shown && state.on) fail();
    throw err;
  } finally {
    inflight -= 1;
  }
}

/** 확인용: 지금 로더가 떠 있는지. */
export const waveOpen = () => state.on;
