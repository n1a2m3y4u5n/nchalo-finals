// 움직임 도우미(12-16). 값(시간·곡선)은 css/tokens.css의 --nc-dur-*, --nc-ease-*를 읽는다.
// 바운스·글로·컨페티·슬롯 숫자 없음. prefers-reduced-motion이면 모든 함수가 움직임 없이 마지막 모습을 바로 그린다
// (app.css의 reduced-motion 규칙은 CSS 애니메이션만 멈추므로, JS 움직임은 반드시 reduced()를 본다).

export const reduced = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);

/** 토큰 시간(ms). "120ms" 같은 값을 숫자로, 없으면 기본값. */
export const dur = (name, fallback) => {
  const n = parseFloat(getComputedStyle(document.documentElement).getPropertyValue(name));
  return Number.isFinite(n) ? n : fallback;
};
const OUT = 'cubic-bezier(0.2, 0, 0, 1)';
const INOUT = 'cubic-bezier(0.65, 0, 0.35, 1)';
const NOOP = { skip() {}, done: Promise.resolve(), ms: 0 };

/**
 * Leaflet 선(polyline)을 stroke-dashoffset으로 그어 나가게 한다. 끝나면 dasharray를 원래대로(실선은 none) 돌린다.
 * 돌려주는 것: skip()(바로 마지막 모습으로), done(끝나면 풀리는 Promise), ms(걸리는 시간).
 * 지도가 확대·재투영하면 길이가 달라지므로 부르는 쪽에서 그때 skip() 한다.
 */
export function drawPath(poly, { delay = 0 } = {}) {
  const el = poly && poly._path;
  if (!el || reduced() || !el.animate || !el.getTotalLength) return NOOP;
  let len = 0;
  try { len = el.getTotalLength(); } catch (_) { return NOOP; }
  if (!(len > 1)) return NOOP;
  const ms = dur('--nc-dur-draw', 900);
  const keep = el.style.strokeDasharray;
  el.style.strokeDasharray = String(len);
  const a = el.animate([{ strokeDashoffset: len }, { strokeDashoffset: 0 }], { duration: ms, delay, easing: INOUT, fill: 'backwards' });
  const end = () => { el.style.strokeDasharray = keep; };
  a.onfinish = end;
  a.oncancel = end;
  return { skip() { a.cancel(); }, done: a.finished.then(() => {}, () => {}), ms };
}

/** 요소를 투명에서 나타나게(delay 뒤). 지도 핀처럼 위치를 transform으로 쓰는 요소를 위해 opacity만 움직인다. */
export function fadeIn(el, { delay = 0, ms } = {}) {
  if (!el || reduced() || !el.animate) return;
  el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: ms || dur('--nc-dur-2', 200), delay, easing: OUT, fill: 'backwards' });
}

/** 숫자를 from에서 to로 센다. fmt(n)이 돌려주는 HTML을 el에 넣는다. 끝값은 항상 fmt(to). 돌려주는 함수는 바로 끝값으로 보낸다. */
export function countUp(el, from, to, fmt = String, { ms: total } = {}) {
  if (!el) return () => {};
  const final = () => { el.innerHTML = fmt(to); };
  if (reduced() || from === to || !Number.isFinite(from) || !Number.isFinite(to)) { final(); return () => {}; }
  const ms = total || dur('--nc-dur-4', 640);
  const t0 = performance.now();
  let raf = 0;
  const f = (x) => 1 - (1 - x) ** 3; // ease-out cubic (토큰 곡선과 같은 느낌)
  const step = (now) => {
    if (!el.isConnected) return;
    const k = Math.min(1, (now - t0) / ms);
    if (k >= 1) { final(); return; }
    el.innerHTML = fmt(Math.round(from + (to - from) * f(k)));
    raf = requestAnimationFrame(step);
  };
  el.innerHTML = fmt(from);
  raf = requestAnimationFrame(step);
  return () => { cancelAnimationFrame(raf); final(); };
}

/** 값이 바뀔 때 6px 미끄러지며 새 글자로. 같은 글자면 아무것도 안 한다. */
export function tick(el, text) {
  if (!el || el.textContent === text) return;
  el.textContent = text;
  slide(el);
}
export function slide(el) {
  if (!el || reduced() || !el.animate) return;
  el.animate([{ opacity: 0, transform: 'translateY(6px)' }, { opacity: 1, transform: 'none' }], { duration: dur('--nc-dur-2', 200), easing: OUT });
}
/**
 * 다시 그린 화면에서 값만 미끄러뜨린다. [data-tick="키"] 요소의 글자를 store(Map)의 지난 값과 비교해
 * 바뀐 것만 slide, 처음 보는 키는 기록만 한다. 갱신마다 부르면 된다.
 */
export function tickScan(scope, store) {
  scope.querySelectorAll('[data-tick]').forEach((el) => {
    const k = el.dataset.tick;
    const now = el.textContent;
    if (store.has(k) && store.get(k) !== now) slide(el);
    store.set(k, now);
  });
}

/** 줄을 40ms씩 늦춰 차례로 올라오게(최대 6줄). 움직임은 app.css의 .m-rise가 맡고, 여기서는 지연만 준다. */
export function stagger(nodes) {
  if (reduced()) return;
  const step = dur('--nc-stagger', 40);
  [...nodes].slice(0, 6).forEach((n, i) => {
    n.style.setProperty('--m-delay', `${i * step}ms`);
    n.classList.add('m-rise');
    n.addEventListener('animationend', (e) => { if (e.target !== n) return; n.classList.remove('m-rise'); n.style.removeProperty('--m-delay'); });
  });
}

/** 지도 핀 팝(확인 12): 0.6→1, 200ms, pop 곡선. Leaflet 핀은 바깥 요소의 transform이 위치라서 안쪽 첫 자식을 키운다. */
export function popIn(el, { delay = 0 } = {}) {
  const t = el && (el.firstElementChild || el);
  if (!t || reduced() || !t.animate) return;
  t.animate([{ opacity: 0, transform: 'scale(0.6)' }, { opacity: 1, transform: 'scale(1)' }], { duration: dur('--nc-dur-2', 200), delay, easing: 'cubic-bezier(0.34, 1.56, 0.64, 1)', fill: 'backwards' });
}

/** 한 요소를 8px 올라오며 나타나게. */
export function enter(el) {
  if (!el || reduced() || !el.animate) return;
  el.animate([{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }], { duration: dur('--nc-dur-2', 200), easing: OUT });
}

/**
 * 기다리는 동안 상태 문구를 단계별로 바꾼다(every ms마다 다음 문구, 마지막에서 멈춤). 처음 문구는 바로 보인다.
 * 돌려주는 함수를 부르면 멈춘다(문구는 부르는 쪽이 비운다).
 */
export function stages(el, texts, { every = 900 } = {}) {
  if (!el || !texts.length) return () => {};
  let i = 0;
  tick(el, texts[0]);
  const id = setInterval(() => { if (i < texts.length - 1) { i += 1; tick(el, texts[i]); } else clearInterval(id); }, every);
  return () => clearInterval(id);
}
