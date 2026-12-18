// 확인 29 · B안 근거 차트 (오늘 밤 할 일 · 퇴장 파동 · 실시간 현황).
// 작은 인라인 SVG/HTML만 쓴다(차트 라이브러리 없음). 규칙: 글자 15px 이상(눈금 수를 줄여서 지킨다), 실선만,
// 파랑(--cx-c1) = 나눠서·추천, 회색 = 지금·한꺼번에, 숫자는 tabular. 모든 값은 호출하는 쪽이 서버 응답으로 넘긴다.
import { esc, num, isNum, hm } from './shared.js';

const FS = 15; // 글자 크기 하한
const BLUE = 'var(--cx-c1, #1f5bff)';
const GREY = 'var(--cx-c2, #8a8d93)';
const GREY_D = 'var(--cx-sub, #4e5968)';
const LINE = 'var(--cx-border, #e5e8eb)';
const TXT = 'var(--cx-text, #191f28)';

const f1 = (n) => (Math.round(n * 10) / 10).toString();
const svgOpen = (w, h, label) => `<svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="${esc(label)}" font-family="inherit" style="display:block;max-width:100%">`;
const text = (x, y, s, { anchor = 'start', fill = TXT, weight = 400 } = {}) => `<text x="${f1(x)}" y="${f1(y)}" font-size="${FS}" fill="${fill}" text-anchor="${anchor}" font-weight="${weight}" style="font-variant-numeric:tabular-nums">${esc(s)}</text>`;

/** 5분 간격 시계열에서 값이 남아 있는 마지막 칸 뒤 한 칸까지만 자른다(최소 min칸). */
export function trimTimeline(tl, keys, min = 8) {
  let last = -1;
  tl.forEach((p, i) => { if (keys.some((k) => (p[k] || 0) > 0)) last = i; });
  return tl.slice(0, Math.min(tl.length, Math.max(min, last + 2)));
}

/** 구역별 퇴장 간트. rows: [{label, startMin, lenMin}] t0: 기준 ISO. 막대 = 퇴장 시작부터 egress 분. */
export function ganttHTML(rows, t0, span, { label = '구역별 퇴장 시각', tips = [] } = {}) {
  if (!rows.length) return '';
  const p = (m) => `${Math.max(0, Math.min(100, (m / span) * 100)).toFixed(2)}%`;
  const base = new Date(t0).getTime();
  const at = (m) => hm(new Date(base + m * 60000).toISOString());
  const step = span > 45 ? 15 : span > 24 ? 15 : 10;
  const ticks = [];
  for (let m = 0; m <= span; m += step) ticks.push(m);
  // 눈금은 최대 3개: 글자가 겹치지 않게 첫·가운데·끝만
  const pick = ticks.length > 3 ? [ticks[0], ticks[Math.floor(ticks.length / 2)], ticks[ticks.length - 1]] : ticks;
  return `<div class="c29-gantt" role="img" aria-label="${esc(label)}: ${esc(rows.map((r) => `${r.label} ${at(r.startMin)}`).join(', '))}">
    ${rows.map((r, i) => `<div class="g-row${r.after ? ' has-a' : ''}"><span class="g-l">${esc(r.label)}</span><span class="g-t"><span class="g-b" style="left:${p(r.startMin)};width:${p(r.lenMin)}"${tips[i] ? ` data-tip="${esc(tips[i])}" tabindex="0"` : ''}></span>${r.after ? ((r.startMin + r.lenMin) / span > 0.6 ? `<span class="g-a g-a-l" style="--x:${p(r.startMin)}">${esc(r.after)}</span>` : `<span class="g-a g-a-r" style="--x:${p(r.startMin + r.lenMin)}">${esc(r.after)}</span>`) : ''}</span></div>`).join('')}
    <div class="g-row g-ax" aria-hidden="true"><span class="g-l"></span><span class="g-t">${pick.map((m, i) => `<span class="g-k" style="left:${p(m)};${i === pick.length - 1 ? 'transform:translateX(-100%)' : i ? 'transform:translateX(-50%)' : ''}">${esc(at(m))}</span>`).join('')}</span></div>
  </div>`;
}

/**
 * 역 도착 인원(5분마다) 두 칸: 위 = 한꺼번에(회색), 아래 = 나눠서(파랑). 같은 눈금, 처리용량은 가는 실선 + 글자.
 * tl: [{t, a, w}] cap: 5분 처리용량.
 */
export function arrivalsSVG(width, tl, cap, { labelA = '한꺼번에', labelW = '나눠서', total = 0 } = {}) {
  const W = Math.max(280, width);
  const lw = 84; // 왼쪽 이름 칸
  const px = W - lw;
  const ph = 84; // 칸 높이
  const gap = 26;
  const top = 22;
  const H = top + ph * 2 + gap + 28;
  const n = tl.length;
  const bw = px / n;
  const maxA = Math.max(...tl.map((r) => r.a), 1);
  const maxW = Math.max(...tl.map((r) => r.w), 1);
  const mx = Math.max(maxA, maxW, cap || 0, 1);
  const hh = (v) => (v / mx) * (ph - 4);
  let g = '';
  const panel = (y0, key, color, name, maxV) => {
    let s = '';
    tl.forEach((r, i) => {
      const h = Math.max(r[key] > 0 ? 2 : 0, hh(r[key]));
      s += `<rect x="${f1(lw + i * bw + bw * 0.12)}" y="${f1(y0 + ph - h)}" width="${f1(bw * 0.76)}" height="${f1(h)}" fill="${color}" rx="1"/>`;
    });
    s += `<line x1="${lw}" x2="${W}" y1="${y0 + ph}" y2="${y0 + ph}" stroke="${LINE}"/>`;
    if (cap) s += `<line x1="${lw}" x2="${W}" y1="${f1(y0 + ph - hh(cap))}" y2="${f1(y0 + ph - hh(cap))}" stroke="${GREY}" stroke-width="1"/>`;
    s += text(0, y0 + ph - 6, name, { fill: color === BLUE ? BLUE : GREY_D, weight: 700 });
    return s;
  };
  g += panel(top, 'a', GREY, labelA, maxA);
  g += panel(top + ph + gap, 'w', BLUE, labelW, maxW);
  // 값 표시: 각 칸의 최대치
  const ia = tl.findIndex((r) => r.a === maxA);
  const iw = tl.findIndex((r) => r.w === maxW);
  const lab = (i, v, y0, color) => {
    const x = lw + i * bw + bw / 2;
    const s = `${num(v)}명`;
    const right = x > W - 90;
    return text(right ? x + bw / 2 : x - bw / 2 + (right ? 0 : 0), Math.max(FS - 2, y0 + ph - hh(v) - 5), s, { anchor: right ? 'end' : 'start', fill: color, weight: 700 });
  };
  g += lab(ia, maxA, top, GREY_D);
  g += lab(iw, maxW, top + ph + gap, BLUE);
  if (cap) g += text(W, top + ph - hh(cap) - 5 < FS ? top + FS : top + ph - hh(cap) - 5, `처리용량 ${num(cap)}명`, { anchor: 'end', fill: GREY_D });
  // 시각 눈금: 처음·가운데·끝
  const y = top + ph * 2 + gap + 22;
  const t0 = lw + bw / 2;
  const t1 = lw + (n - 1) * bw + bw / 2;
  g += text(t0, y, hm(tl[0].t), { anchor: 'start', fill: GREY_D });
  if (n > 7) g += text((t0 + t1) / 2, y, hm(tl[Math.floor((n - 1) / 2)].t), { anchor: 'middle', fill: GREY_D });
  g += text(t1, y, hm(tl[n - 1].t), { anchor: 'end', fill: GREY_D });
  const desc = `역 도착 인원(5분마다). ${labelA} 최대 ${num(maxA)}명, ${labelW} 최대 ${num(maxW)}명${cap ? `, 처리용량 ${num(cap)}명` : ''}.`;
  return `${svgOpen(W, H, desc)}${g}</svg>`;
}

/** 역 앞 줄 길이 꺾은선: 한꺼번에(회색) · 쿠폰만(진한 회색) · 나눠서(파랑). 글자는 선 옆에 바로. */
export function queueLineSVG(width, tl, s, { height = 190 } = {}) {
  // s: [{key, label, color, widthPx}] 값은 tl[i][key]
  const W = Math.max(260, width);
  const padL = 4;
  const padR = 4;
  const top = 30;
  const bot = 26;
  const H = height;
  const pw = W - padL - padR;
  const ph = H - top - bot;
  const n = tl.length;
  const mx = Math.max(1, ...s.flatMap((x) => tl.map((r) => r[x.key] || 0)));
  const X = (i) => padL + (n === 1 ? 0 : (i / (n - 1)) * pw);
  const Y = (v) => top + ph - (v / mx) * ph;
  let g = `<line x1="${padL}" x2="${W - padR}" y1="${top + ph}" y2="${top + ph}" stroke="${LINE}"/>`;
  const maxes = [];
  s.forEach((x) => {
    const pts = tl.map((r, i) => `${f1(X(i))},${f1(Y(r[x.key] || 0))}`).join(' ');
    g += `<polyline points="${pts}" fill="none" stroke="${x.color}" stroke-width="${x.widthPx || 2}" stroke-linejoin="round" stroke-linecap="round"/>`;
    let im = 0;
    tl.forEach((r, i) => { if ((r[x.key] || 0) > (tl[im][x.key] || 0)) im = i; });
    maxes.push({ x, i: im, v: tl[im][x.key] || 0 });
  });
  // 이름표: 최대점 옆에. 오른쪽이 모자라면 왼쪽. 같은 높이로 겹치면 아래로 비켜 놓는다.
  const used = [];
  maxes.sort((a, b) => b.v - a.v).forEach((m) => {
    const lbl = `${m.x.label} ${num(isNum(m.x.val) ? m.x.val : m.v)}명`;
    const wEst = lbl.length * 9.2 + 4;
    const flat = m.v / mx < 0.08; // 거의 바닥인 선은 오른쪽 끝, 선 바로 위에 이름표
    const px = flat ? W - padR - wEst - 10 : X(m.i);
    const right = flat || px + 10 + wEst < W - padR;
    let y = Y(m.v) - 12;
    if (flat) y = top + ph - 12;
    y = Math.max(top - 8, y);
    while (used.some((u) => Math.abs(u - y) < FS + 1)) y += FS + 2;
    used.push(y);
    g += text(flat ? W - padR : right ? px + 10 : px - 10, y + 4, lbl, { anchor: flat ? 'end' : right ? 'start' : 'end', fill: m.x.label === s[s.length - 1].label ? BLUE : GREY_D, weight: 700 });
  });
  const yy = H - 6;
  g += text(padL, yy, hm(tl[0].t), { fill: GREY_D });
  g += text(W - padR, yy, hm(tl[n - 1].t), { anchor: 'end', fill: GREY_D });
  const desc = `역 앞 줄 길이 변화. ${maxes.slice().sort((a, b) => b.v - a.v).map((m) => `${m.x.label} 최대 ${num(isNum(m.x.val) ? m.x.val : m.v)}명`).join(', ')}.`;
  return `${svgOpen(W, H, desc)}${g}</svg>`;
}

/** 가로 막대 목록(HTML). rows: [{label, value, text, note, on}] — 값 글자는 막대 끝 바로 옆. */
export function hbarsHTML(rows, { max = 0, ticks = null, label = '', selectable = false } = {}) {
  if (!rows.length) return '';
  const mx = max || Math.max(...rows.map((r) => r.value), 1);
  const li = rows.map((r, i) => {
    const p = Math.max(0, Math.min(1, r.value / mx));
    const inner = `<span class="b-l">${esc(r.label)}</span><span class="b-t" style="--p:${p.toFixed(4)}"><span class="b-b"></span><span class="b-v">${esc(r.text)}</span></span>${r.note !== undefined ? `<span class="b-n">${esc(r.note)}</span>` : ''}`;
    return `<li class="b-row${r.on ? ' on' : ''}${r.note !== undefined ? ' has-n' : ''}">${selectable ? `<button type="button" class="b-in" data-pick="${esc(r.id ?? i)}" aria-pressed="${!!r.on}">${inner}</button>` : `<span class="b-in">${inner}</span>`}</li>`;
  }).join('');
  const axis = ticks ? `<div class="b-ax${rows[0].note !== undefined ? ' has-n' : ''}" aria-hidden="true"><span></span><span class="b-t">${ticks.map((t) => `<span class="b-k" style="--p:${(t.v / mx).toFixed(4)}">${esc(t.text)}</span>`).join('')}</span>${rows[0].note !== undefined ? '<span></span>' : ''}</div>` : '';
  return `<ul class="c29-bars" aria-label="${esc(label)}">${li}</ul>${axis}`;
}

/** 0 / 중간 / 끝 세 눈금(글자 겹침 방지로 눈금 수를 줄임). 만 단위로 읽기 쉽게. */
export function niceAxis(maxV) {
  const steps = [1, 2, 2.5, 5, 10];
  const mag = 10 ** Math.floor(Math.log10(Math.max(maxV, 1)));
  const top = steps.map((s) => s * mag).find((v) => v >= maxV) || mag * 10;
  const fmt = (v) => (v === 0 ? '0명' : v >= 10000 ? `${f1(v / 10000)}만명` : `${num(v)}명`);
  return { max: top, ticks: [0, top / 2, top].map((v) => ({ v, text: fmt(v) })) };
}

/** 시간대별 막대(세로, HTML). rows: [{label, value, on, tip}] */
export function hourBarsHTML(rows, { label = '' } = {}) {
  if (!rows.length) return '';
  const mx = Math.max(...rows.map((r) => r.value), 1);
  return `<div class="c29-hours" role="img" aria-label="${esc(label)}: ${esc(rows.map((r) => `${r.label} ${num(r.value)}명`).join(', '))}" style="--n:${rows.length}">${rows.map((r) => `<span class="h-c${r.on ? ' on' : ''}"><span class="h-b" style="height:${Math.max(3, (r.value / mx) * 100).toFixed(1)}%"></span><span class="h-l">${esc(r.label)}</span></span>`).join('')}</div>`;
}

export { isNum };
