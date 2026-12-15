// QR 그리기. qrcode-generator(MIT)로 칸을 계산하고 SVG는 직접 그린다. 색은 테마와 무관하게 흰 바탕에 검정이다.
import { loadScript } from './ui.js';
import { esc } from './format.js';

const SRC = 'https://cdn.jsdelivr.net/npm/qrcode-generator@1.4.4/qrcode.js';
const INTEGRITY = 'sha256-GK45n4EYK8nekW6cd7GV3yDMWNby1VpisIWimfG/F4A=';
const QUIET = 3; // 둘레 여백(칸)

export async function qrSvg(text, label) {
  await loadScript(SRC, INTEGRITY);
  const qr = window.qrcode(0, 'M');
  qr.addData(text);
  qr.make();
  const n = qr.getModuleCount();
  let d = '';
  for (let r = 0; r < n; r += 1) for (let c = 0; c < n; c += 1) if (qr.isDark(r, c)) d += `M${c + QUIET} ${r + QUIET}h1v1h-1z`;
  const size = n + QUIET * 2;
  return `<svg class="qr" viewBox="0 0 ${size} ${size}" role="img" aria-label="${esc(label)}" shape-rendering="crispEdges"><rect width="${size}" height="${size}" fill="#fff"/><path d="${d}" fill="#000"/></svg>`;
}
