// 홈 탑승권 시트 (휴대폰·태블릿, #660): 탑승권이 지도를 덮어 지도가 좁다는 사장님 말씀(12-18)에서.
// 탑승권 맨 위 손잡이(짧은 막대)를 끌거나 눌러 세 높이로 맞춘다.
//   peek    : 탑승권 머리줄 + "AI와 오늘 밤 정하기"만 남기고 지도를 크게(화면의 약 75%)
//   default : 지금 높이
//   full    : 탑승권을 위로 더 올려 지도를 작게(아래 "지금 뜨는 동선"까지 한 화면에)
// 놓으면 가까운 높이로 붙고(끈 속도 반영), 붙은 뒤 지도를 다시 맞춘다(relayout). 마지막 높이는 이 탭(세션) 동안 기억한다.
// PC(1024~)는 탑승권이 지도 옆 칸이라 손잡이를 쓰지 않는다. 코드는 start.js 에서 한 줄로 부른다.
import { tt } from './i18n.js';

const KEY = 'nc.home.sheet';
const STATES = ['peek', 'default', 'full'];
const PC = '(min-width: 1024px)';
const reduced = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

function saved() { try { const v = sessionStorage.getItem(KEY); return STATES.includes(v) ? v : 'default'; } catch (_) { return 'default'; } }
function save(v) { try { sessionStorage.setItem(KEY, v); } catch (_) { /* private mode */ } }

/**
 * @param {{ scr: HTMLElement, bp: HTMLElement, relayout: () => void }} o
 *   scr = .scr-home, bp = 탑승권 <section class="bp">, relayout = 지도 틀을 다시 재고 동선을 다시 맞추는 함수
 */
export function wireHomeSheet({ scr, bp, relayout }) {
  const stage = scr.querySelector('.stage-home');
  const face = bp.querySelector('.bp-face');
  const top = bp.querySelector('.bp-top');
  const route = bp.querySelector('.bp-route');
  const info = bp.querySelector('.bp-info');
  if (!stage || !face || !top || !route || !info) return { destroy() {}, state: () => 'default' };

  // 위쪽 머리줄은 그대로, 경로·정보 줄만 한 덩어리로 묶어 접는다
  const fold = document.createElement('div');
  fold.className = 'bp-fold';
  fold.id = 'bp-fold';
  route.before(fold);
  fold.append(route, info);

  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'hs-handle';
  btn.setAttribute('aria-controls', 'bp-fold');
  btn.innerHTML = '<span class="hs-bar" aria-hidden="true"></span>';
  face.prepend(btn);

  const mq = window.matchMedia ? matchMedia(PC) : { matches: false, addEventListener() {}, removeEventListener() {} };
  let state = saved();
  let snaps = { peek: 0, default: 0, full: 0 };
  let drag = null;
  let timer = 0;
  let noClick = false;

  const tabH = () => { const t = document.querySelector('.tabbar'); return t ? t.offsetHeight : 64; };
  const vh = () => (window.visualViewport ? window.visualViewport.height : window.innerHeight);

  /** 세 높이(지도 칸 px)를 잰다. default 는 CSS 가 정한 지금 높이를 그대로 읽는다. */
  function measure() {
    const keep = scr.dataset.sheet;
    scr.classList.add('hs-still');
    scr.dataset.sheet = 'default';
    scr.removeAttribute('data-hs-drag');
    const defH = Math.round(stage.getBoundingClientRect().height);
    const foldH = fold.scrollHeight;
    const topY = stage.getBoundingClientRect().top + window.scrollY;
    const peekTicket = bp.offsetHeight - fold.offsetHeight - 24 + 4; // 머리줄 + 떼는 칸 (접힌 칸의 위 틈 24 는 빠지고, 겹침 여백 4 는 접히며 사라진다)
    const overlap = Math.abs(parseFloat(getComputedStyle(bp).top)) || 0;
    const avail = vh() - topY - tabH();
    const peekH = Math.round(clamp(avail + overlap - peekTicket, defH + 60, avail + overlap));
    const fullH = Math.round(clamp(avail * 0.3, 120, Math.max(120, defH - 48)));
    scr.dataset.sheet = keep || 'default';
    void scr.offsetHeight;
    scr.classList.remove('hs-still');
    snaps = { peek: peekH, default: defH, full: fullH };
    scr.style.setProperty('--hs-peek-h', `${peekH}px`);
    scr.style.setProperty('--hs-full-h', `${fullH}px`);
    scr.style.setProperty('--hs-fold-h', `${foldH}px`);
  }

  function paint() {
    const pc = mq.matches;
    scr.dataset.sheet = state;
    btn.setAttribute('aria-expanded', String(state !== 'peek'));
    const label = state === 'peek' ? tt('티켓 펼치기', 'Show ticket') : tt('지도 크게 보기', 'Enlarge map');
    btn.setAttribute('aria-label', label);
    btn.title = label;
    btn.hidden = pc;
    fold.inert = !pc && state === 'peek';
    if (fold.inert) fold.setAttribute('aria-hidden', 'true'); else fold.removeAttribute('aria-hidden');
  }

  function settle() {
    clearTimeout(timer);
    // 높이 전환(220ms)이 끝난 뒤 한 번, 줄이면 바로 한 번 더: 동선이 새 높이에 맞게 다시 잡힌다
    timer = setTimeout(() => { try { relayout(); } catch (_) { /* 지도 없음 */ } }, reduced() ? 30 : 260);
  }

  function go(next, { remember = true, animate = true } = {}) {
    if (!STATES.includes(next)) return;
    if (!animate) scr.classList.add('hs-still');
    state = next;
    if (remember) save(state);
    paint();
    if (!animate) { void scr.offsetHeight; requestAnimationFrame(() => scr.classList.remove('hs-still')); }
    settle();
  }

  const step = (dir) => go(STATES[clamp(STATES.indexOf(state) + dir, 0, 2)]);

  // ------------------------------------------------------------ 누르기·키보드: peek ↔ default (full 에서 누르면 default)
  // 손잡이(24px)만으로는 눌리는 칸이 좁아(12-19) 머리줄의 'N차로 탑승권' 글자 칸도 같은 손잡이로 쓴다
  const brand = bp.querySelector('.bp-brand');
  const zones = [btn, brand].filter(Boolean);
  if (brand) brand.classList.add('hs-zone');
  zones.forEach((z) => z.addEventListener('click', () => {
    if (noClick) { noClick = false; return; }
    if (mq.matches) return;
    go(state === 'peek' ? 'default' : state === 'full' ? 'default' : 'peek');
  }));
  btn.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowUp') { e.preventDefault(); step(1); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); step(-1); }
  });

  // ------------------------------------------------------------ 끌기: 손가락을 따라 지도 칸이 늘고 줄고, 놓으면 가까운 높이로 붙는다
  const nearest = (h) => STATES.reduce((a, b) => (Math.abs(snaps[b] - h) < Math.abs(snaps[a] - h) ? b : a), 'default');
  zones.forEach((z) => z.addEventListener('pointerdown', (e) => {
    if (e.button || mq.matches) return;
    measure();
    e.currentTarget.setPointerCapture(e.pointerId);
    const h0 = Math.round(stage.getBoundingClientRect().height);
    drag = { id: e.pointerId, y0: e.clientY, h0, h: h0, moved: false, s: [{ y: e.clientY, t: e.timeStamp }] };
  }));
  zones.forEach((z) => z.addEventListener('pointermove', (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    const dy = e.clientY - drag.y0;
    if (!drag.moved && Math.abs(dy) < 6) return;
    if (!drag.moved) { drag.moved = true; scr.setAttribute('data-hs-drag', ''); }
    drag.h = clamp(drag.h0 + dy, snaps.full, snaps.peek);
    scr.style.setProperty('--hs-drag-h', `${drag.h}px`);
    drag.s.push({ y: e.clientY, t: e.timeStamp });
    if (drag.s.length > 5) drag.s.shift();
    const near = nearest(drag.h); // 지나가는 중에도 접힌 칸이 따라 열고 닫힌다
    if (scr.dataset.sheet !== near) { state = near; paint(); }
  }));
  const end = (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    const d = drag;
    drag = null;
    if (!d.moved) return; // 누르기는 click 이 맡는다
    noClick = true;
    setTimeout(() => { noClick = false; }, 50);
    const a = d.s[0];
    const b = d.s[d.s.length - 1];
    const v = b.t > a.t ? (b.y - a.y) / (b.t - a.t) : 0; // px/ms, 아래로 +
    const target = e.type === 'pointercancel' ? STATES.find((s) => s === d.from) || state : nearest(clamp(d.h + v * 140, snaps.full, snaps.peek));
    scr.removeAttribute('data-hs-drag'); // 지도 칸이 손 놓은 높이에서 붙는 높이로 부드럽게 간다
    go(target);
  };
  zones.forEach((z) => { z.addEventListener('pointerup', end); z.addEventListener('pointercancel', end); });

  // ------------------------------------------------------------ 크기가 바뀔 때: 다시 잰다
  let rt = 0;
  const remeasure = () => { clearTimeout(rt); rt = setTimeout(() => { if (!drag) { measure(); paint(); } }, 120); };
  window.addEventListener('resize', remeasure);
  if (window.visualViewport) window.visualViewport.addEventListener('resize', remeasure);
  mq.addEventListener && mq.addEventListener('change', () => { paint(); settle(); });
  // 접는 칸 높이는 글자가 바뀌면(긴 이름, 날짜 줄) 달라지므로 따라간다
  let ro = null;
  if (window.ResizeObserver) {
    ro = new ResizeObserver(() => { const h = route.offsetHeight + info.offsetHeight + 24; if (h > 24) scr.style.setProperty('--hs-fold-h', `${h}px`); });
    ro.observe(route);
    ro.observe(info);
  }

  measure();
  paint();
  scr.classList.add('hs-still'); // 저장한 높이로 바로 시작(움직임 없이)
  requestAnimationFrame(() => requestAnimationFrame(() => { scr.classList.remove('hs-still'); if (state !== 'default') settle(); }));

  return {
    state: () => state,
    set: (s) => go(s),
    destroy() {
      clearTimeout(timer);
      clearTimeout(rt);
      window.removeEventListener('resize', remeasure);
      if (window.visualViewport) window.visualViewport.removeEventListener('resize', remeasure);
      if (ro) ro.disconnect();
    },
  };
}
