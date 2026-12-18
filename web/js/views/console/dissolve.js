// 혼잡 분산 > 해산 시뮬레이션 (피그마 '확인 7' A안, #283). GET /api/dissolve-sim 한 번으로 그린다.
//   숫자 세 개(역 앞 최대 줄 · 90% 귀가 · 봉은사로 분산)와 그 아래 근거 그래프 세 개, 실측 대조 띠.
//   PC·태블릿은 숫자 줄과 근거 줄을 나누고, 폰은 숫자 칸과 근거 그래프를 한 카드로 붙인다(CSS 만으로).
// 그래프는 모두 인라인 SVG(fitSvg: 실제 폭으로 다시 그려 글자가 15px 그대로).
import { esc, num, isNum, L, fitSvg, errorHTML, viaChip } from './shared.js';
import { capi } from '../../api-console.js';

const C = { now: '#9aa1ad', bar: '#b4bac4', blue: '#1f5bff', ink: '#111827', sub: '#5a616d', grid: '#e6e8ec', axis: '#c5cad3', fill: '#eaf0ff' };
const FS = 15; // 그래프 글자 크기(px)

const one = (v) => (isNum(v) ? v.toFixed(1) : '—');
const min1 = (v) => `${one(v)}${L('분', ' min')}`;
const sharePct = (s) => `${Math.round(s * 100)}%`;
const txt = (x, y, s, { anchor = 'start', fill = C.sub, weight = 500, size = FS, halo = false } = {}) =>
  `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="${anchor}" fill="${fill}" font-size="${size}" font-weight="${weight}"${halo ? ' stroke="#fff" stroke-width="5" stroke-linejoin="round" paint-order="stroke"' : ''}>${esc(s)}</text>`;
const hline = (x0, x1, y, color, w = 1, dash = '') => `<line x1="${x0.toFixed(1)}" x2="${x1.toFixed(1)}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${color}" stroke-width="${w}"${dash ? ` stroke-dasharray="${dash}"` : ''}/>`;
const vline = (x, y0, y1, color, w = 1, dash = '') => `<line x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${y0.toFixed(1)}" y2="${y1.toFixed(1)}" stroke="${color}" stroke-width="${w}"${dash ? ` stroke-dasharray="${dash}"` : ''}/>`;
const dot = (x, y, r, color) => `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r}" fill="${color}" stroke="#fff" stroke-width="2"/>`;
const svg = (w, h, label, body) => `<svg class="dz-svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(label)}">${body}</svg>`;
const thousand = (v) => (v === 0 ? '0' : L(`${num(v / 1000)}천 명`, `${num(v / 1000)}k`));

let measureCtx = null;
/** 굵은 15px 글자 폭(px). 캔버스로 재고, 안 되면 글자 수로 어림한다. */
function textW(str, weight = 700, size = FS) {
  try {
    measureCtx = measureCtx || document.createElement('canvas').getContext('2d');
    measureCtx.font = `${weight} ${size}px ${getComputedStyle(document.body).fontFamily}`;
    return measureCtx.measureText(str).width;
  } catch (_) {
    return [...String(str)].reduce((a, ch) => a + (/[가-힣]/.test(ch) ? size : size * 0.6), 0);
  }
}
/** 꺾은선(화면 좌표 점 목록)이 사각형 [x0,y0,x1,y1] 을 지나는지. 구간마다 잘게 나눠 본다. */
function hitsLine(rect, pts) {
  const [x0, y0, x1, y1] = rect;
  for (let i = 1; i < pts.length; i += 1) {
    const [ax, ay] = pts[i - 1], [bx, by] = pts[i];
    if (Math.max(ax, bx) < x0 || Math.min(ax, bx) > x1 || Math.max(ay, by) < y0 || Math.min(ay, by) > y1) continue;
    for (let k = 0; k <= 12; k += 1) {
      const x = ax + ((bx - ax) * k) / 12, y = ay + ((by - ay) * k) / 12;
      if (x >= x0 && x <= x1 && y >= y0 && y <= y1) return true;
    }
  }
  return false;
}

/** 시간에 따른 역 앞 줄: 지금(회색) vs N차로(파랑, 아래 채움). 최고점 점선, 차이 괄호와 글자는 그래프 오른쪽 여백에. */
function queueChart(w, q) {
  const h = 340;
  const gapTop = `${num(q.fewer)}${L('명', '')}`, gapBot = L('적어요', 'fewer');
  const R = Math.ceil(Math.max(textW(gapTop), textW(gapBot))) + 20; // 괄호(2px) + 사이 8px + 글자 + 여유
  const L0 = 56, T = 12, B = 32;
  const pw = w - L0 - R, ph = h - T - B;
  const xEnd = L0 + pw;
  const sb = (q.baseline.series || []).filter((p) => p.min >= 0);
  const sn = (q.nchalo.series || []).filter((p) => p.min >= 0);
  const lastMin = Math.max(80, ...[...sb, ...sn].filter((p) => p.queue > 0).map((p) => p.min));
  const xMax = Math.ceil(lastMin / 20) * 20;
  // 맨 위 줄 위에 최고점 글자가 들어갈 자리(26px 이상)를 남긴다
  let yMax = Math.max(1000, Math.ceil(q.baseline.peak / 1000) * 1000);
  while (((yMax - q.baseline.peak) / yMax) * (h - T - B) < 26) yMax += 1000;
  const X = (m) => L0 + (Math.min(m, xMax) / xMax) * pw;
  const Y = (v) => T + ph - (v / yMax) * ph;
  const ptsOf = (s) => s.filter((p) => p.min <= xMax).map((p) => [X(p.min), Y(p.queue)]);
  const pb = ptsOf(sb), pnn = ptsOf(sn);
  const path = (pts) => pts.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join('');
  let g = '';
  for (let v = 1000; v <= yMax; v += 1000) g += hline(L0, xEnd, Y(v), C.grid) + txt(8, Y(v) + 5, thousand(v));
  g += hline(L0, xEnd, Y(0), C.axis);
  // 마지막 눈금 글자는 가운데 맞춤으로 오른쪽 여백(괄호 칸 아래, 비어 있음)까지 써서 앞 글자와 붙지 않게
  for (let m = 0; m <= xMax; m += 20) g += txt(X(m), h - 6, `${m}${L('분', 'm')}`, { anchor: 'middle' });
  const pn = path(pnn);
  if (pn) g += `<path d="${pn}L${pnn[pnn.length - 1][0].toFixed(1)},${Y(0).toFixed(1)}L${pnn[0][0].toFixed(1)},${Y(0).toFixed(1)}Z" fill="${C.fill}" opacity="0.8"/>`;
  g += `<path d="${path(pb)}" fill="none" stroke="${C.now}" stroke-width="2.5" stroke-linejoin="round"/>`;
  g += `<path d="${pn}" fill="none" stroke="${C.blue}" stroke-width="3" stroke-linejoin="round"/>`;
  const pk = (s) => s.reduce((a, p) => (p.queue > a.queue ? p : a), { min: 0, queue: 0 });
  const kb = pk(sb), kn = pk(sn);
  const yb = Y(q.baseline.peak), yn = Y(q.nchalo.peak);
  const xb = xEnd + 10; // 차이 괄호: 그래프 끝(마지막 눈금) 오른쪽
  g += hline(X(kb.min), xb, yb, C.now, 1.5, '4 4') + hline(X(kn.min), xb, yn, C.blue, 1.5, '4 4');
  g += `<rect x="${(xb - 1).toFixed(1)}" y="${yb.toFixed(1)}" width="2" height="${(yn - yb).toFixed(1)}" fill="${C.ink}"/>`;
  g += dot(X(kb.min), yb, 6, C.now) + dot(X(kn.min), yn, 6, C.blue);
  if (yn - yb > 50) {
    const ym = (yb + yn) / 2;
    g += txt(xb + 8, ym - 3, gapTop, { fill: C.ink, weight: 700 }) + txt(xb + 8, ym + 17, gapBot, { fill: C.ink, weight: 700 });
  }
  // 최고점 글자: 두 곡선·두 점선과 겹치지 않는 자리를 후보 중에서 고른다(점선 위 오른쪽 끝 → 점 오른쪽 → 점선 아래)
  const lines = [pb, pnn, [[X(kb.min), yb], [xb, yb]], [[X(kn.min), yn], [xb, yn]]];
  const placed = [];
  // parts: [한 줄] 이 안 들어가면 [윗줄, 아랫줄] 두 줄로도 본다
  const place = (parts, px, py, fill) => {
    const opts = [];
    for (const lines2 of [[parts.join(' ')], parts]) {
      const tw = Math.max(...lines2.map((t) => textW(t)));
      const hgt = 20 * lines2.length;
      for (const [x, yTop] of [
        [xEnd - tw, py - 8 - hgt + 5], [px + 10, py - 8 - hgt + 5], [Math.max(L0 + 4, px - tw - 10), py - 8 - hgt + 5],
        [xEnd - tw, py + 10], [px + 10, py + 10], [Math.max(L0 + 4, px - tw - 10), py + 10],
      ]) opts.push({ lines2, x, yTop, rect: [x - 3, yTop - 3, x + tw + 3, yTop + hgt + 1] });
    }
    const free = (r) => r[0] >= L0 && r[2] <= xEnd + 2 && r[1] >= 0 && r[3] <= T + ph
      && !lines.some((pts) => hitsLine(r, pts)) && !placed.some((o) => !(r[2] < o[0] || r[0] > o[2] || r[3] < o[1] || r[1] > o[3]));
    const pick = opts.find((o) => free(o.rect)) || opts[0];
    placed.push(pick.rect);
    pick.lines2.forEach((t, i) => { g += txt(pick.x, pick.yTop + 15 + i * 20, t, { fill, weight: 700, halo: true }); });
  };
  place(L(['지금 최고', `${num(q.baseline.peak)}명`], ['Now peak', num(q.baseline.peak)]), X(kb.min), yb, C.sub);
  place(L(['N차로 최고', `${num(q.nchalo.peak)}명`], ['N-chalo peak', num(q.nchalo.peak)]), X(kn.min), yn, C.blue);
  return svg(w, h, L(`역 앞 줄 최고: 지금 ${num(q.baseline.peak)}명, N차로 ${num(q.nchalo.peak)}명, ${num(q.fewer)}명 적어요`, `Peak queue: now ${num(q.baseline.peak)}, N-chalo ${num(q.nchalo.peak)}`), g);
}

/** 귀가까지 걸린 시간: 절반·90% 귀가, 지금(회색) vs N차로(파랑) 막대. */
function clearChart(w, c) {
  const h = 340;
  const L0 = 52, R = 0, T = 28, B = 60;
  const pw = w - L0 - R, ph = h - T - B;
  const vals = [c.baseline.t50_min, c.nchalo.t50_min, c.baseline.t90_min, c.nchalo.t90_min].filter(isNum);
  const yMax = Math.max(80, Math.ceil(Math.max(...vals) / 20) * 20);
  const Y = (v) => T + ph - (v / yMax) * ph;
  let g = '';
  for (let v = 20; v <= yMax; v += 20) g += hline(L0, w - R, Y(v), C.grid) + txt(13, Y(v) + 5, `${v}${L('분', 'm')}`);
  const groups = [
    [L('절반 귀가', 'Half home'), c.baseline.t50_min, c.nchalo.t50_min],
    [L('90% 귀가', '90% home'), c.baseline.t90_min, c.nchalo.t90_min],
  ];
  const bw = Math.min(44, pw / 7), gap = 8, slot = pw / 2;
  groups.forEach(([lab, a, b], i) => {
    const cx = L0 + slot * i + slot / 2;
    [[a, C.bar, C.sub, -1], [b, C.blue, C.blue, 1]].forEach(([v, fill, tc, side]) => {
      if (!isNum(v)) return;
      const x = side < 0 ? cx - gap / 2 - bw : cx + gap / 2;
      const y = Y(v);
      g += `<path d="M${x},${Y(0)}V${y + 6}q0,-6 6,-6h${bw - 12}q6,0 6,6V${Y(0)}Z" fill="${fill}"/>`;
      g += txt(x + bw / 2, y - 8, one(v), { anchor: 'middle', fill: tc, weight: 700 });
    });
    g += txt(cx, Y(0) + 26, lab, { anchor: 'middle', fill: C.ink, size: 16 });
    if (isNum(a) && isNum(b)) g += txt(cx, Y(0) + 50, a - b > 0.05 ? L(`${one(a - b)}분 빨라요`, `${one(a - b)} min sooner`) : L('같아요', 'Same'), { anchor: 'middle', fill: C.blue, weight: 700 });
  });
  g += hline(L0, w - R, Y(0), C.axis);
  return svg(w, h, L(`절반 귀가 ${min1(c.baseline.t50_min)}에서 ${min1(c.nchalo.t50_min)}, 90% 귀가 ${min1(c.baseline.t90_min)}에서 ${min1(c.nchalo.t90_min)}`, 'Time to get home'), g);
}

/** 봉은사역으로 보내는 몫별 줄이 다 빠지는 시각: 계단. sel = 고른 몫. */
function stepChart(w, alt, sel) {
  const h = 180;
  const L0 = 56, R = 10, T = 12, B = 32;
  const pw = w - L0 - R, ph = h - T - B;
  const rows = alt.rows || [];
  const capShare = alt.cap && isNum(alt.cap.share_max) ? alt.cap.share_max : 0.4;
  const xMax = Math.max(capShare, ...rows.map((r) => r.share));
  const vals = rows.map((r) => r.clear_min);
  const yLo = Math.floor((Math.min(...vals) - 8) / 20) * 20, yHi = Math.ceil((Math.max(...vals) + 4) / 20) * 20;
  const X = (s) => L0 + (s / xMax) * pw;
  const Y = (v) => T + ph - ((v - yLo) / (yHi - yLo)) * ph;
  let g = '';
  for (let v = yLo; v <= yHi; v += 20) g += hline(L0, w - R, Y(v), v === yLo ? C.axis : C.grid) + txt(8, Y(v) + 5, `${v}${L('분', 'm')}`);
  const ticks = [...rows.map((r) => r.share), xMax];
  ticks.forEach((s) => { g += txt(X(s), h - 6, sharePct(s), { anchor: s === xMax ? 'end' : 'middle' }); });
  let d = '';
  rows.forEach((r, i) => {
    d += `${i ? 'L' : 'M'}${X(r.share).toFixed(1)},${Y(r.clear_min).toFixed(1)}`;
    if (rows[i + 1]) d += `L${X(rows[i + 1].share).toFixed(1)},${Y(r.clear_min).toFixed(1)}`;
  });
  g += `<path d="${d}" fill="none" stroke="${C.blue}" stroke-width="2.5"/>`;
  const last = rows[rows.length - 1];
  if (last && last.share < xMax) g += hline(X(last.share), w - R, Y(last.clear_min), C.blue, 1.5, '5 5');
  rows.forEach((r, i) => {
    const on = Math.abs(r.share - sel) < 1e-6;
    g += dot(X(r.share), Y(r.clear_min), on ? 9 : 7, i === 0 ? C.now : C.blue);
    g += txt(X(r.share) + 14, Y(r.clear_min) + 24, `${r.clear_min}${L('분', 'm')}`, { fill: i === 0 ? C.sub : C.blue, weight: 700 });
  });
  return svg(w, h, rows.map((r) => `${sharePct(r.share)} ${r.clear_min}${L('분', 'm')}`).join(', '), g);
}

/** 실측 공연 밤 T90 점(같은 값은 위로 쌓음) + 실측 중앙선 + 엔진선. */
function stripChart(w, real) {
  const h = 124;
  const pad = 14, base = 92;
  const nights = real.nights || [];
  const t = nights.map((n) => n.T90_min);
  const lo = Math.min(30, Math.floor((Math.min(...t) - 10) / 20) * 20 + 10);
  const hi = Math.max(122, Math.ceil(Math.max(...t, real.engine_t90_min || 0) / 20) * 20 + 2);
  const X = (v) => pad + ((v - lo) / (hi - lo)) * (w - 2 * pad);
  let g = `<rect x="0" y="${base}" width="${w}" height="2" rx="1" fill="${C.grid}"/>`;
  const step = w < 520 ? 40 : 20; // 폰 폭에서는 눈금 글자가 붙지 않게 40분 간격
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) g += txt(Math.min(X(v), w - 2), base + 26, `${v}${L('분', 'm')}`, { anchor: X(v) > w - 30 ? 'end' : 'middle' });
  const stack = {};
  const md = real.median_t90_min, en = real.engine_t90_min;
  if (isNum(md)) g += `<rect x="${(X(md) - 1).toFixed(1)}" y="24" width="2" height="${base - 24}" fill="${C.ink}"/>`;
  if (isNum(en)) g += `<rect x="${(X(en) - 1.5).toFixed(1)}" y="24" width="3" height="${base - 24}" fill="${C.blue}"/>`;
  nights.forEach((n) => {
    const k = n.T90_min;
    stack[k] = (stack[k] || 0) + 1;
    g += dot(X(k), base - 9 - (stack[k] - 1) * 16, 7, C.now);
  });
  const close = isNum(md) && isNum(en) && Math.abs(X(en) - X(md)) < 150;
  if (isNum(md)) g += txt(X(md) + (close ? -8 : 0), 17, L(`실측 중앙 ${num(md)}분`, `Measured median ${num(md)} min`), { anchor: close ? 'end' : 'middle', fill: C.ink, weight: 700 });
  if (isNum(en)) g += txt(X(en) + (close ? 8 : 0), 17, L(`엔진 ${one(en)}분`, `Engine ${one(en)} min`), { anchor: close ? 'start' : 'middle', fill: C.blue, weight: 700 });
  return svg(w, h, L(`실측 ${nights.length}번 T90 중앙 ${num(md)}분, 엔진 ${one(en)}분`, 'Measured vs engine'), g);
}

export async function mount(el, ctx = {}) {
  if (ctx.top) {
    ctx.top.innerHTML = `<div class="dz-legend" aria-label="${esc(L('범례', 'Legend'))}"><span><i style="--k:${C.now}"></i>${esc(L('지금 (한꺼번에 퇴장)', 'Now (all at once)'))}</span><span><i style="--k:${C.blue}"></i>${esc(L('N차로', 'N-chalo'))}</span></div>`;
  }
  el.innerHTML = `<h2 class="sr-only" tabindex="-1">${esc(L('해산 시뮬레이션', 'Dispersal simulation'))}</h2><div class="dz" data-role="ds"><div class="dz-wait">${esc(L('시뮬레이션 결과를 불러오는 중이에요. 처음에는 1분쯤 걸려요.', 'Loading the simulation. The first run takes about a minute.'))}</div></div>`;
  const root = el.querySelector('[data-role="ds"]');
  const offs = [];
  let env;
  try {
    env = await capi.get('/api/dissolve-sim');
  } catch (err) {
    if (el.isConnected) root.innerHTML = errorHTML(err);
    return () => {};
  }
  if (!el.isConnected) return () => {};
  if (ctx.note) ctx.note(env);
  const d = env.data || {};
  const q = d.queue, c = d.clear, alt = d.alt, real = d.real;
  const rows = (alt && alt.rows) || [];
  let sel = rows.length ? rows[rows.length - 1].share : 0;
  const base0 = rows[0] ? rows[0].clear_min : null;
  const st = (q && q.station) || '';
  const altSt = (rows.find((r) => r.station) || {}).station || '';
  const altLine = ((rows.find((r) => r.lines) || {}).lines || [])[0] || '';
  const same = (alt && alt.same_line) || {};
  const cap = (alt && alt.cap) || null;
  const lastRow = rows[rows.length - 1] || {};
  const capSame = cap && cap.clear_min === lastRow.clear_min;
  const note = [
    capSame ? L(`${sharePct(lastRow.share)}를 넘겨도 ${lastRow.clear_min}분 그대로예요.`, `Beyond ${sharePct(lastRow.share)} it stays at ${lastRow.clear_min} min.`) : '',
    isNum(same.clear_min) ? L(`${(same.lines || [])[0] || ''}호선 옆 역으로 보내면 ${same.clear_min}분에서 줄지 않아요.`, `Sending people to a line ${(same.lines || [])[0] || ''} neighbour stays at ${same.clear_min} min.`) : '',
  ].filter(Boolean).join(' ');
  const sameLineNote = same.station ? L(`같은 호선 옆 역(${same.station})은 열차 빈자리를 나눠 써서 이득이 없어요.`, '') : '';

  const kpi = (n, label, value, unit, delta, role = '') => `
    <section class="dz-card dz-kpi" data-n="${n}">
      <p class="dz-kpi-l"${role ? ` data-role="${role}-l"` : ''}>${role ? label : esc(label)}</p>
      <p class="dz-kpi-v"><b${role ? ` data-role="${role}-v"` : ''}>${esc(value)}<small>${esc(unit)}</small></b><span class="dz-kpi-d"${role ? ` data-role="${role}-d"` : ''}>${esc(delta)}</span></p>
    </section>`;
  const t90b = c && c.baseline.t90_min, t90n = c && c.nchalo.t90_min;
  const altKpi = (s) => {
    const r = rows.find((x) => Math.abs(x.share - s) < 1e-6) || {};
    const gain = isNum(base0) && isNum(r.clear_min) ? base0 - r.clear_min : null;
    return {
      // 태블릿 폭에서는 역 이름(종합운동장)을 숨겨 한 줄로 둔다(피그마 태블릿 시안)
      l: `<span class="dz-venue">${esc(alt.station || '')} </span>${esc(s > 0 ? L(`${altSt}로 ${sharePct(s)} 분산`, `${sharePct(s)} to ${altSt}`) : L('분산 없음', 'No split'))}`,
      v: num(r.clear_min), d: gain > 0 ? L(`${num(gain)}분 빨라요`, `${num(gain)} min sooner`) : L('지금과 같아요', 'Same as now'),
    };
  };
  const a0 = altKpi(sel);

  root.innerHTML = `
    ${kpi(1, L(`${st} 역 앞 최대 줄`, `Peak queue at ${st}`), num(q.nchalo.peak), L('명', ''), L(`${Math.round(q.reduction_pct * 100)}% 줄어요`, `${Math.round(q.reduction_pct * 100)}% lower`))}
    <section class="dz-card dz-ev" data-n="1" aria-labelledby="dz-q-h"><h3 id="dz-q-h">${esc(L('시간에 따른 역 앞 줄', 'Station queue over time'))}</h3><p class="small muted" style="margin:2px 0 8px">${esc(L('역 처리용량은 보수적 가정(열차 빈자리를 넉넉히 보지 않음)이고, 줄 길이는 시뮬레이션 값이에요.', 'Station capacity is a conservative assumption (spare train room not counted); queue lengths are simulated.'))}</p><div class="dz-plot" data-role="q"></div></section>
    ${kpi(2, L(`${st} 90% 귀가`, `90% home at ${st}`), one(t90n), L('분', ' min'), isNum(t90b) && isNum(t90n) ? L(`${one(t90b - t90n)}분 빨라요`, `${one(t90b - t90n)} min sooner`) : '')}
    <section class="dz-card dz-ev" data-n="2" aria-labelledby="dz-c-h"><h3 id="dz-c-h">${esc(L('귀가까지 걸린 시간', 'Time to get home'))}</h3><div class="dz-plot" data-role="c"></div></section>
    ${kpi(3, a0.l, a0.v, L('분', ' min'), a0.d, 'alt')}
    <section class="dz-card dz-ev dz-alt" data-n="3" aria-labelledby="dz-a-h">
      <h3 id="dz-a-h">${esc(L(`${altSt}역(${altLine}호선)으로 몇 %`, `How much to ${altSt} (line ${altLine})`))}</h3>
      <div class="dz-pick" role="radiogroup" aria-labelledby="dz-a-h" data-role="pick">${rows.map((r) => `<button type="button" role="radio" aria-checked="${Math.abs(r.share - sel) < 1e-6}" data-share="${r.share}" class="num">${sharePct(r.share)}</button>`).join('')}</div>
      <div class="dz-plot" data-role="a"></div>
      <p class="dz-note">${esc(note)}</p>
    </section>
    <section class="dz-card dz-real" aria-labelledby="dz-r-h">
      <div class="dz-real-t"><h3 id="dz-r-h">${esc(L('실측과 맞춰 보기', 'Check against measurements'))}</h3>
        <p>${esc(L(`점 하나가 공연 밤 하루예요. ${num(real.n)}번 중 가운데가 ${num(real.median_t90_min)}분, 엔진은 ${one(real.engine_t90_min)}분이에요.`, `Each dot is one show night. The median of ${num(real.n)} is ${num(real.median_t90_min)} min; the engine says ${one(real.engine_t90_min)} min.`))}</p></div>
      <div class="dz-plot" data-role="r"></div>
    </section>
    ${viaChip(env) ? `<p class="dz-via">${viaChip(env)}</p>` : ''}`;
  root.querySelector('[data-role="a"]').title = sameLineNote;

  const $ = (s) => root.querySelector(s);
  offs.push(fitSvg($('[data-role="q"]'), (w) => queueChart(w, q)));
  offs.push(fitSvg($('[data-role="c"]'), (w) => clearChart(w, c)));
  offs.push(fitSvg($('[data-role="r"]'), (w) => stripChart(w, real)));
  const altBox = $('[data-role="a"]');
  let offAlt = fitSvg(altBox, (w) => stepChart(w, { ...alt, cap }, sel));
  const pick = $('[data-role="pick"]');
  const choose = (btn) => {
    sel = Number(btn.dataset.share);
    pick.querySelectorAll('button').forEach((b) => { const on = b === btn; b.setAttribute('aria-checked', String(on)); b.tabIndex = on ? 0 : -1; });
    const k = altKpi(sel);
    $('[data-role="alt-l"]').innerHTML = k.l;
    $('[data-role="alt-v"]').firstChild.textContent = k.v;
    $('[data-role="alt-d"]').textContent = k.d;
    offAlt();
    altBox.innerHTML = '';
    offAlt = fitSvg(altBox, (w) => stepChart(w, { ...alt, cap }, sel));
  };
  pick.querySelectorAll('button').forEach((b) => { if (b.getAttribute('aria-checked') !== 'true') b.tabIndex = -1; });
  pick.addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) choose(b); });
  pick.addEventListener('keydown', (e) => {
    const bs = [...pick.querySelectorAll('button')];
    const i = bs.indexOf(document.activeElement);
    if (i < 0) return;
    const j = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? (i + 1) % bs.length : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? (i - 1 + bs.length) % bs.length : null;
    if (j === null) return;
    e.preventDefault();
    bs[j].focus();
    choose(bs[j]);
  });
  return () => { offs.forEach((f) => f()); offAlt(); };
}
