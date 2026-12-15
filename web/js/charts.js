// Chart helpers (console v3). Chart.js for time series, hand-built SVG for dot-and-whisker rows.
// Mark specs: 2px lines (N차로 2.5px in brand blue --nc-chart-1; baseline grey --nc-chart-2), no point markers until
// hover, hairline grid in --nc-border, no axis lines except a hairline baseline, legends drawn by the view (HTML keys),
// one tooltip that lists every series at the hovered x. Colours are resolved from tokens at draw time, so light and
// dark both work (the view redraws on a theme switch).
//
// The first four exports keep the signatures the old dashboard used, so nothing else breaks.

const root = () => document.querySelector('.cx') || document.documentElement;
const v = (el, name) => getComputedStyle(el).getPropertyValue(name).trim();

export const chartReady = () => typeof window.Chart !== 'undefined';

export function chartTokens(el = root()) {
  const g = (a, b) => v(el, a) || v(document.documentElement, b) || '';
  return {
    text: g('--cx-text', '--nc-text'),
    sub: g('--cx-sub', '--nc-text-sub'),
    muted: g('--cx-muted', '--nc-text-muted'),
    grid: g('--cx-grid', '--nc-border'),
    border: g('--cx-border', '--nc-border'),
    surface: g('--cx-surface', '--nc-surface'),
    accent: g('--cx-c1', '--nc-chart-1'),
    base: g('--cx-c2', '--nc-chart-2'),
    c: [1, 2, 3, 4, 5, 6].map((i) => g(`--cx-c${i}`, `--nc-chart-${i}`)),
    good: g('--cx-good', '--nc-good'), bad: g('--cx-bad', '--nc-bad'), warn: g('--cx-warn', '--nc-warn'),
    font: g('--cx-font', '--nc-font-sans') || 'system-ui',
  };
}

/** Any CSS colour -> rgba() with alpha, via a 1px canvas (handles hex, rgb, named, color-mix where supported). */
const swatch = typeof document !== 'undefined' ? document.createElement('canvas').getContext('2d', { willReadFrequently: true }) : null;
export function rgba(color, a = 1) {
  if (!swatch || !color) return color;
  swatch.clearRect(0, 0, 1, 1);
  swatch.fillStyle = '#000';
  swatch.fillStyle = color;
  swatch.fillRect(0, 0, 1, 1);
  const [r, g, b] = swatch.getImageData(0, 0, 1, 1).data;
  return `rgba(${r}, ${g}, ${b}, ${a})`;
}

const reduced = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/** Vertical hairline at the hovered x (the crosshair finds the X). */
const crosshair = {
  id: 'cxCrosshair',
  afterDatasetsDraw(chart) {
    const a = chart.tooltip && chart.tooltip.getActiveElements ? chart.tooltip.getActiveElements() : [];
    if (!a.length) return;
    const x = a[0].element.x;
    const { top, bottom } = chart.chartArea;
    const ctx = chart.ctx;
    ctx.save();
    ctx.strokeStyle = chart.options.plugins.cxCrosshair?.color || 'rgba(0,0,0,.35)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(Math.round(x) + 0.5, top);
    ctx.lineTo(Math.round(x) + 0.5, bottom);
    ctx.stroke();
    ctx.restore();
  },
};

/** Direct labels at the right end of each line (text in ink, a short key in the series colour). */
const endLabels = {
  id: 'cxEnds',
  afterDatasetsDraw(chart, _args, opts) {
    if (!opts || !opts.on) return;
    const ctx = chart.ctx;
    const items = [];
    chart.data.datasets.forEach((ds, i) => {
      if (ds.cxHideTip || !chart.isDatasetVisible(i)) return;
      const meta = chart.getDatasetMeta(i);
      let k = ds.data.length - 1;
      while (k >= 0 && (ds.data[k] === null || ds.data[k] === undefined)) k -= 1;
      if (k < 0 || !meta.data[k]) return;
      items.push({ y: meta.data[k].y, x: meta.data[k].x, label: ds.label, color: ds.borderColor });
    });
    items.sort((a, b) => a.y - b.y);
    // Converging line ends: don't stack labels away from their lines — leave it to the legend (dataviz rule).
    for (let i = 1; i < items.length; i++) if (items[i].y - items[i - 1].y < 15) return;
    ctx.save();
    ctx.font = `600 14px ${opts.font || 'system-ui'}`;
    ctx.textBaseline = 'middle';
    for (const it of items) {
      const x = chart.chartArea.right + 8;
      ctx.strokeStyle = it.color;
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(x, it.y); ctx.lineTo(x + 10, it.y); ctx.stroke();
      ctx.fillStyle = opts.color;
      ctx.fillText(it.label, x + 14, it.y);
    }
    ctx.restore();
  },
};

/** Horizontal reference lines: refs [{y, label, color}] */
const refLines = {
  id: 'cxRefs',
  afterDraw(chart, _args, opts) {
    const refs = (opts && opts.lines) || [];
    if (!refs.length) return;
    const { left, right } = chart.chartArea;
    const y = chart.scales.y;
    const ctx = chart.ctx;
    for (const r of refs) {
      const py = y.getPixelForValue(r.y);
      if (!Number.isFinite(py) || py < chart.chartArea.top - 1 || py > chart.chartArea.bottom + 1) continue;
      ctx.save();
      ctx.strokeStyle = r.color;
      ctx.setLineDash(r.dash || [4, 4]);
      ctx.lineWidth = 1.25;
      ctx.beginPath(); ctx.moveTo(left, py); ctx.lineTo(right, py); ctx.stroke();
      if (r.label) {
        ctx.setLineDash([]);
        ctx.fillStyle = r.textColor || r.color;
        ctx.font = `600 14px ${opts.font || 'system-ui'}`;
        ctx.textAlign = 'right';
        ctx.textBaseline = 'bottom';
        ctx.fillText(r.label, right - 2, py - 3);
      }
      ctx.restore();
    }
  },
};

function base(T, { yFmt, tipFmt } = {}) {
  const f = yFmt || ((x) => Number(x).toLocaleString('ko-KR'));
  return {
    responsive: true,
    maintainAspectRatio: false,
    animation: reduced() ? false : { duration: 220 },
    interaction: { mode: 'index', intersect: false },
    plugins: {
      legend: { display: false },
      cxCrosshair: { color: rgba(T.muted, 0.45) },
      tooltip: {
        backgroundColor: T.text, titleColor: T.surface, bodyColor: T.surface, borderWidth: 0,
        padding: 12, cornerRadius: 10, boxWidth: 12, boxHeight: 3, boxPadding: 4, usePointStyle: false, caretSize: 0,
        titleFont: { family: T.font, size: 14, weight: '500' }, bodyFont: { family: T.font, size: 14, weight: '600' },
        filter: (item) => !item.dataset.cxHideTip,
        callbacks: { label: (c) => ` ${(tipFmt || f)(c.raw, c)}  ${c.dataset.label}` },
      },
    },
  };
}

function axes(T, { yFmt, yMin, yMax, xTicks = 8, beginAtZero = true } = {}) {
  return {
    x: { grid: { display: false }, border: { color: T.grid }, ticks: { color: T.sub || T.muted, maxRotation: 0, autoSkip: true, maxTicksLimit: xTicks, padding: 6, font: { family: T.font, size: 14 } } },
    y: {
      beginAtZero, min: yMin, max: yMax, grace: '6%', grid: { color: T.grid, lineWidth: 1, drawTicks: false }, border: { display: false },
      ticks: { color: T.sub || T.muted, maxTicksLimit: 5, padding: 8, font: { family: T.font, size: 14 }, callback: yFmt ? (x) => yFmt(x) : undefined },
    },
  };
}

/**
 * Lines over a shared x. series: [{label, data, color, width, dash, hideTip}]
 * band: {lo:[...], hi:[...], color, label} draws a translucent interval behind the series.
 * refs: [{y, label, color}] dashed reference lines.
 */
export function lineChart(canvas, { labels, series, band = null, refs = [], yFmt, tipFmt, yMin, yMax, xTicks, beginAtZero = true, stepped = false, direct = false, directWidth = 96 }) {
  const T = chartTokens();
  const C = window.Chart;
  const ds = [];
  if (band) {
    ds.push({ label: `${band.label || '구간'} 하한`, data: band.lo, borderWidth: 1, pointRadius: 0, pointHoverRadius: 0, fill: false, cxHideTip: !band.showTip, borderColor: rgba(band.color || T.accent, 0.45) });
    ds.push({ label: `${band.label || '구간'} 상한`, data: band.hi, borderWidth: 0, pointRadius: 0, pointHoverRadius: 0, fill: '-1', backgroundColor: rgba(band.color || T.accent, 0.12), cxHideTip: !band.showTip, borderColor: rgba(band.color || T.accent, 0.45), borderWidth: 1 });
  }
  for (const s of series) {
    ds.push({
      label: s.label, data: s.data, borderColor: s.color, backgroundColor: s.color,
      borderWidth: s.width || 2, pointRadius: s.points ? 3.5 : isolatedDots(s.data, s.dotR || 3), pointBackgroundColor: s.color, pointBorderColor: T.surface, pointBorderWidth: s.points ? 1.5 : 0, pointHoverRadius: 4, pointHoverBorderWidth: 2, pointHoverBorderColor: T.surface,
      tension: 0, fill: false, borderDash: s.dash || [], spanGaps: !!s.spanGaps, stepped, cxHideTip: !!s.hideTip, borderCapStyle: 'round', borderJoinStyle: 'round',
    });
  }
  const opts = base(T, { yFmt, tipFmt });
  opts.plugins.cxRefs = { lines: refs, font: T.font };
  opts.plugins.cxEnds = { on: direct && (canvas.parentElement ? canvas.parentElement.clientWidth > 420 : true), font: T.font, color: T.text };
  if (opts.plugins.cxEnds.on) opts.layout = { padding: { right: directWidth } };
  return new C(canvas, { type: 'line', data: { labels, datasets: ds }, options: { ...opts, scales: axes(T, { yFmt, yMin, yMax, xTicks, beginAtZero }) }, plugins: [crosshair, refLines, endLabels] });
}

/** Scriptable radius: draw a dot only where a point has no neighbour (so a value between gaps stays visible). */
function isolatedDots(data, r) {
  return (c) => {
    const d = data || [];
    const i = c.dataIndex;
    const ok = (k) => k >= 0 && k < d.length && d[k] !== null && d[k] !== undefined;
    return ok(i) && !ok(i - 1) && !ok(i + 1) ? r : 0;
  };
}

/** Grouped bars (vertical by default). series: [{label, data, color}] */
export function barChart(canvas, { labels, series, horizontal = false, yFmt, tipFmt, stacked = false }) {
  const T = chartTokens();
  const C = window.Chart;
  const opts = base(T, { yFmt, tipFmt });
  const sc = axes(T, { yFmt });
  if (horizontal) {
    opts.indexAxis = 'y';
    opts.interaction = { mode: 'index', intersect: false, axis: 'y' };
    const x = { ...sc.y, ticks: { ...sc.y.ticks } };
    const y = { grid: { display: false }, border: { color: T.grid }, ticks: { color: T.sub || T.text, font: { family: T.font, size: 14 }, autoSkip: false } };
    opts.scales = { x: { ...x, stacked }, y: { ...y, stacked } };
  } else {
    opts.scales = { x: { ...sc.x, stacked }, y: { ...sc.y, stacked } };
  }
  return new C(canvas, {
    type: 'bar',
    data: {
      labels,
      datasets: series.map((s) => ({
        label: s.label, data: s.data, backgroundColor: s.color, borderWidth: 0,
        borderRadius: { topLeft: horizontal ? 0 : 4, topRight: 4, bottomRight: horizontal ? 4 : 0, bottomLeft: 0 },
        borderSkipped: 'start', barPercentage: 0.9, categoryPercentage: 0.72, maxBarThickness: 16,
      })),
    },
    options: opts,
  });
}

/** Legacy signature (old dashboard). */
export function hbarChart(canvas, { labels, series }) { return barChart(canvas, { labels, series, horizontal: true }); }

/** Destroy every chart in a list (memory: canvases and listeners are released on tab switch). */
export function destroyAll(list) {
  for (const c of list.splice(0)) { try { c.destroy(); } catch (_) { /* already gone */ } }
}

// ------------------------------------------------------------------ SVG dot-and-whisker
const E = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => E[c]);

/**
 * Rows of point estimates with intervals, on one shared horizontal axis.
 * rows: [{label, sub, value, lo, hi, color, emph, points:[n], marks:[{v, label, shape:'tick'|'ring'}], tip}]
 * opts: {min, max, fmt, ticks, refs:[{v,label}], labelW, rowH, valueW}
 * Returns an SVG string with one focusable <g> per row (tooltip via data-tip).
 */
export function dotWhisker(rows, opts = {}) {
  const fmt = opts.fmt || ((x) => String(x));
  const W = opts.width ?? 640;
  const labelW = Math.min(opts.labelW ?? 150, Math.round(W * 0.34));
  const valueW = Math.min(opts.valueW ?? 64, Math.round(W * 0.16));
  const rowH = opts.rowH ?? 34;
  const top = 6;
  const axisH = 24;
  const H = top + rows.length * rowH + axisH;
  const vals = rows.flatMap((r) => [r.value, r.lo, r.hi, ...(r.points || []), ...((r.marks || []).map((m) => m.v))]).filter((x) => Number.isFinite(x));
  (opts.refs || []).forEach((r) => vals.push(r.v));
  let min = opts.min ?? Math.min(0, ...vals);
  let max = opts.max ?? Math.max(...vals);
  if (!(max > min)) max = min + 1;
  const pad = (max - min) * 0.04;
  if (opts.min === undefined) min -= pad;
  if (opts.max === undefined) max += pad;
  const x0 = labelW;
  const x1 = W - valueW;
  const X = (x) => x0 + ((x - min) / (max - min)) * (x1 - x0);
  const ticks = opts.ticks || niceTicks(min, max, 5);
  const muted = 'var(--cx-muted)';
  const out = [];
  out.push(`<svg class="cx-dw" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMinYMin meet" role="group" aria-label="${esc(opts.label || '')}">`);
  for (const t of ticks) {
    const x = X(t);
    out.push(`<line class="ax" x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${top}" y2="${top + rows.length * rowH}"/>`);
    out.push(`<text class="m v" x="${x.toFixed(1)}" y="${H - 6}" text-anchor="middle">${esc(fmt(t))}</text>`);
  }
  for (const r of opts.refs || []) {
    const x = X(r.v);
    out.push(`<line class="ref" x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${top - 2}" y2="${top + rows.length * rowH}"/>`);
    if (r.label) out.push(`<text class="m" x="${(x + 4).toFixed(1)}" y="${top + 9}">${esc(r.label)}</text>`);
  }
  rows.forEach((r, i) => {
    const cy = top + i * rowH + rowH / 2;
    const col = r.color || 'var(--cx-c1)';
    const tip = r.tip || `${r.label}\n${fmt(r.value)}${Number.isFinite(r.lo) ? ` (${fmt(r.lo)} ~ ${fmt(r.hi)})` : ''}`;
    out.push(`<g class="row" tabindex="0" data-tip="${esc(tip)}" data-tip-strong aria-label="${esc(tip.replace(/\n/g, ', '))}">`);
    out.push(`<rect class="hit" x="0" y="${(cy - rowH / 2 + 1).toFixed(1)}" width="${W}" height="${rowH - 2}" rx="6"/>`);
    out.push(`<text x="0" y="${(cy + (r.sub ? -2 : 4)).toFixed(1)}"${r.emph ? ' font-weight="700"' : ''}>${esc(clip(r.label, Math.floor(labelW / 13.5)))}</text>`);
    if (r.sub) out.push(`<text class="m" x="0" y="${(cy + 13).toFixed(1)}">${esc(clip(r.sub, Math.floor(labelW / 12)))}</text>`);
    if (Number.isFinite(r.lo) && Number.isFinite(r.hi)) {
      out.push(`<line class="wh" x1="${X(r.lo).toFixed(1)}" x2="${X(r.hi).toFixed(1)}" y1="${cy}" y2="${cy}" stroke="${col}" stroke-opacity="${r.emph === false ? 0.55 : 0.8}"/>`);
      out.push(`<line class="wh" x1="${X(r.lo).toFixed(1)}" x2="${X(r.lo).toFixed(1)}" y1="${cy - 5}" y2="${cy + 5}" stroke="${col}" stroke-opacity="0.8"/>`);
      out.push(`<line class="wh" x1="${X(r.hi).toFixed(1)}" x2="${X(r.hi).toFixed(1)}" y1="${cy - 5}" y2="${cy + 5}" stroke="${col}" stroke-opacity="0.8"/>`);
    }
    for (const p of r.points || []) {
      if (!Number.isFinite(p)) continue;
      out.push(`<circle cx="${X(p).toFixed(1)}" cy="${(cy + 8).toFixed(1)}" r="2" fill="${col}" fill-opacity="0.45"/>`);
    }
    for (const m of r.marks || []) {
      if (!Number.isFinite(m.v)) continue;
      const mx = X(m.v);
      if (m.shape === 'ring') out.push(`<circle cx="${mx.toFixed(1)}" cy="${cy}" r="5" fill="var(--cx-surface)" stroke="${m.color || muted}" stroke-width="2"/>`);
      else out.push(`<line x1="${mx.toFixed(1)}" x2="${mx.toFixed(1)}" y1="${cy - 8}" y2="${cy + 8}" stroke="${m.color || 'var(--cx-text)'}" stroke-width="2" stroke-linecap="round"/>`);
    }
    if (Number.isFinite(r.value)) {
      out.push(`<circle cx="${X(r.value).toFixed(1)}" cy="${cy}" r="${r.emph ? 6 : 5}" fill="${col}" stroke="var(--cx-surface)" stroke-width="2"/>`);
      out.push(`<text class="v" x="${W}" y="${cy + 4}" text-anchor="end"${r.emph ? ' font-weight="700"' : ''}>${esc(fmt(r.value))}</text>`);
    } else {
      out.push(`<text class="m" x="${W}" y="${cy + 4}" text-anchor="end">—</text>`);
    }
    out.push('</g>');
  });
  out.push('</svg>');
  return out.join('');
}

/** Clip to about n Hangul-width characters: Latin letters, digits and spaces count as ~0.58 of a Hangul glyph. */
function clip(s, n) {
  const t = String(s ?? '');
  const w = (ch) => (/[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af\u4e00-\u9fff]/.test(ch) ? 1 : 0.58);
  let sum = 0;
  for (let i = 0; i < t.length; i++) {
    sum += w(t[i]);
    if (sum > n) return `${t.slice(0, Math.max(1, i - 1))}…`;
  }
  return t;
}

export function niceTicks(min, max, n = 5) {
  const span = max - min;
  if (!(span > 0)) return [min];
  const raw = span / Math.max(1, n - 1);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => s >= raw) || raw;
  const out = [];
  for (let t = Math.ceil(min / step) * step; t <= max + 1e-9; t += step) out.push(Number(t.toFixed(10)));
  return out;
}
