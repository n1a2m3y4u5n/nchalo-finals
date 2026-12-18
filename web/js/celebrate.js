// 축하 폭죽(사장님 요청 12-18): 취향 저장 같은 "다 됐어요" 순간에만 한 번 터진다.
// 두 곳에서 차례로 터져 퍼졌다가 떨어지고 1.6초 안에 사라진다. 클릭을 막지 않는다.
// prefers-reduced-motion이면 아무것도 하지 않는다.
import { reduced } from './motion.js';

const COLORS = ['#1F5BFF', '#FFC400', '#00B86B', '#FF5A4E', '#1B2333'];

function burst(layer, x, y, n, delay) {
  for (let i = 0; i < n; i++) {
    const p = document.createElement('i');
    const round = i % 3 === 0;
    const w = round ? 8 : 6 + (i % 3) * 2;
    const h = round ? 8 : 12 + (i % 4) * 2;
    p.style.cssText = `position:absolute;left:${x}px;top:${y}px;width:${w}px;height:${h}px;margin:${-h / 2}px 0 0 ${-w / 2}px;background:${COLORS[i % COLORS.length]};border-radius:${round ? '50%' : '2px'};opacity:0`;
    layer.appendChild(p);
    const a = (Math.PI * 2 * i) / n + (Math.random() - 0.5) * 0.5;
    const r = 70 + Math.random() * 90;
    const dx = Math.cos(a) * r;
    const dy = Math.sin(a) * r;
    const spin = (Math.random() < 0.5 ? -1 : 1) * (180 + Math.random() * 360);
    p.animate([
      { transform: 'translate(0,0) rotate(0deg) scale(.6)', opacity: 1 },
      { transform: `translate(${dx}px,${dy}px) rotate(${spin / 2}deg) scale(1)`, opacity: 1, offset: 0.45 },
      { transform: `translate(${dx * 1.1}px,${dy + 120}px) rotate(${spin}deg) scale(.9)`, opacity: 0 },
    ], { duration: 1300 + Math.random() * 300, delay, easing: 'cubic-bezier(0.2, 0.6, 0.4, 1)', fill: 'forwards' });
  }
}

/** anchor(보통 마스코트) 주변 양쪽에서 폭죽 두 번. 돌려주는 함수를 부르면 바로 치운다. */
export function celebrate(anchor) {
  if (reduced() || !anchor || !anchor.isConnected || typeof anchor.animate !== 'function') return () => {};
  const box = anchor.getBoundingClientRect();
  const layer = document.createElement('div');
  layer.setAttribute('aria-hidden', 'true');
  layer.style.cssText = 'position:fixed;inset:0;pointer-events:none;overflow:hidden;z-index:2147483000';
  document.body.appendChild(layer);
  const cx = box.left + box.width / 2;
  const cy = box.top + box.height / 2;
  burst(layer, cx - Math.min(150, window.innerWidth * 0.3), cy - 10, 22, 80);
  burst(layer, cx + Math.min(150, window.innerWidth * 0.3), cy - 30, 22, 320);
  burst(layer, cx, cy - 60, 16, 560);
  const t = setTimeout(() => layer.remove(), 2600);
  return () => { clearTimeout(t); layer.remove(); };
}
