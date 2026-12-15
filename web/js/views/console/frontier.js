// 골목·체류 > 골목 잠재력: efficiency frontier (O3) + alleys about to take off (night-sales momentum).
// GET /api/frontier?area=, /api/alleys?area=, /api/external/buzz?area=
// KPI row → one primary card (map + ranked list + the selected alley) → folds (actual vs achievable, momentum, model card).
import { esc, num, pct, pp, isNum, wonShort, wonParts, L, src, srcs, viaChip, table, twin, skel, skelKpis, emptyHTML, makeMap, fitTo, fitSvg, kpi, kpis, viewHead, fold, folds, seg, onSeg } from './shared.js';
import { dotWhisker, rgba } from '../../charts.js';
import { settle, getFrontier, getAlleys, getBuzz, frontierParts, buzzParts } from './data.js';

const TIERS = [
  { t: 0, max: 0, label: () => L('프론티어 위', 'At or above frontier') },
  { t: 1, max: 0.02, label: () => L('2%p 미만', 'Under 2pp') },
  { t: 2, max: 0.05, label: () => '2~5%p' },
  { t: 3, max: 0.1, label: () => '5~10%p' },
  { t: 4, max: Infinity, label: () => L('10%p 이상', '10pp or more') },
];
const tierOf = (gap) => (!isNum(gap) || gap <= 0 ? 0 : TIERS.find((x) => gap < x.max || x.max === Infinity).t);
const POS = {
  below_median: ['중앙값 아래', 'Below median'], between: ['중앙값~상위 10%', 'Median to top 10%'],
  above_frontier: ['프론티어 위', 'Above frontier'], at_frontier: ['프론티어 근처', 'Near frontier'],
};
const posName = (p) => (POS[p] ? L(POS[p][0], POS[p][1]) : '');
const roleName = (r, long = false) => (r === 'anchor' ? (long ? L('앵커(이미 뜬 곳)', 'Anchor (already busy)') : L('앵커', 'Anchor')) : (long ? L('확산 골목', 'Dispersal alley') : L('확산', 'Dispersal')));
const qName = (q) => (q ? L(`${q.slice(0, 4)}년 ${q.slice(4)}분기`, `${q.slice(0, 4)} Q${q.slice(4)}`) : '');

export async function mount(el, ctx) {
  const offs = {};
  const segOffs = [];
  let map = null;
  let filter = 'dispersal';
  let selected = null;
  const layers = new Map();

  el.innerHTML = `
    ${viewHead(L('골목 잠재력', 'Alley potential'))}
    <div data-role="kpis">${skelKpis(4)}</div>
    <section class="cx-card" aria-labelledby="fr-map-h">
      <div class="cx-card-head"><div><h3 id="fr-map-h">${esc(L('프론티어까지 남은 야간 매출 비중', 'Night-sales share left to the frontier'))}</h3>
        <p class="cx-take" data-role="map-take"></p></div><span data-role="map-src"></span></div>
      <div class="cx-split" style="align-items:stretch">
        <div style="display:flex;flex-direction:column;min-width:0"><div class="cx-map" data-role="map" style="flex:1 1 auto;min-height:340px"></div><div class="cx-map-legend" data-role="map-legend"></div></div>
        <div>
          <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px 12px;margin-bottom:8px">
            <p class="cx-sub-h" id="fr-rank-h" style="margin:0">${esc(L('여력이 큰 골목', 'Most headroom'))}</p>
            ${seg({ role: 'role', label: L('골목 구분', 'Alley type'), options: [['dispersal', L('확산 골목', 'Dispersal')], ['anchor', L('앵커', 'Anchor')], ['all', L('전체', 'All')]], value: filter })}
          </div>
          <ul class="cx-rank" data-role="rank" aria-labelledby="fr-rank-h">${skel(240)}</ul>
          <p class="cx-note" style="margin-top:8px">${esc(L('금액 = 분기 야간 매출 여력(달성 가능 − 실제, × 분기 매출). 막대 = 효율(실제 ÷ 달성 가능).', 'Amount = quarterly night-sales headroom (achievable − actual, × quarterly sales). Bar = efficiency (actual ÷ achievable).'))}</p>
        </div>
      </div>
      <div data-role="sel" style="margin-top:24px;padding-top:20px;border-top:1px solid var(--cx-border)" aria-live="polite"><p class="cx-note">${esc(L('지도나 목록에서 골목을 고르세요.', 'Pick an alley on the map or in the list.'))}</p></div>
    </section>
    <div data-role="folds">${folds([
      fold({ title: L('실제 vs 달성 가능 야간 매출 비중', 'Actual vs achievable night-sales share'), subRole: 'dw-take', body: `<div data-role="dw-src"></div>
        <div class="cx-keys"><span><i class="dot" style="--k:var(--cx-c1)"></i>${esc(L('실제', 'Actual'))}</span><span><i style="--k:var(--cx-text)"></i>${esc(L('달성 가능 (q90)', 'Achievable (q90)'))}</span><span><i class="ring" style="--k:var(--cx-muted)"></i>${esc(L('중앙값 (q50)', 'Median (q50)'))}</span><span><i style="--k:var(--cx-muted)"></i>${esc(L('선 = 80% 예측 구간 (q10~q90)', 'Line = 80% interval (q10–q90)'))}</span></div>
        <div data-role="dw">${skel(300)}</div>
        <p class="cx-note">${esc(L('매출 여력이 큰 순서 14곳의 21~24시 매출 비중. 같은 구조 상권과 비교한 값이에요.', 'Night (21–24h) sales share for the 14 areas with the most headroom, compared with structurally similar areas.'))}</p>` }),
      fold({ title: L('다음에 뜰 골목', 'Alleys about to take off'), subRole: 'buzz-take', body: `<div data-role="buzz-src"></div>
        <div class="cx-keys"><span><i class="ring" style="--k:var(--cx-muted)"></i>${esc(L('작년', 'Last year'))}</span><span><i class="dot" style="--k:var(--cx-c1)"></i>${esc(L('올해 · 다음에 뜰 골목', 'This year · about to take off'))}</span><span><i class="dot" style="--k:var(--cx-c2)"></i>${esc(L('올해 · 그 밖', 'This year · other'))}</span></div>
        <div data-role="buzz">${skel(260)}</div>
        <p class="cx-note" data-role="buzz-sub">${esc(L('전년 같은 분기 대비 21~24시 매출 비중 변화', 'Change in 21–24h sales share vs the same quarter last year'))}</p>` }),
      fold({ title: L('모델 카드: 분위수 GBM 프론티어', 'Model card: quantile GBM frontier'), subRole: 'mc-take', body: `<div data-role="mc-src"></div><div data-role="mc">${skel(160)}</div>` }),
    ])}</div>`;
  const $ = (s) => el.querySelector(s);

  const R = await settle({ fr: getFrontier(ctx.area), al: getAlleys(ctx.area), bz: getBuzz(ctx.area) });
  if (!el.isConnected) return () => {};
  Object.values(R).forEach((env) => ctx.note(env));
  const fp = frontierParts(R.fr.data);
  const alleys = Array.isArray(R.al.data) ? R.al.data : [];
  const aBy = new Map(alleys.map((a) => [String(a.code), a]));
  const bp = buzzParts(R.bz.data);
  const bBy = new Map(bp.alleys.map((b) => [String(b.code), b]));
  const rows = fp.alleys.map((f) => {
    const a = aBy.get(String(f.code)) || {};
    // /api/frontier rows carry role ('anchor' | 'dispersal', null outside target areas); fall back to /api/alleys
    return { ...a, ...f, role: f.role || a.role || (a.anchor_eligible ? 'anchor' : 'dispersal'), polygon: a.polygon, reasons: a.reasons || [], potential: a.potential, nearest_anchor: a.nearest_anchor, buzz: bBy.get(String(f.code)) || null };
  });

  // ------------------------------------------------------------ answer + KPIs
  const below = rows.filter((r) => isNum(r.gap) && r.gap > 0);
  const head = below.reduce((s, r) => s + (isNum(r.headroom_sales_won) && r.headroom_sales_won > 0 ? r.headroom_sales_won : 0), 0);
  const topD = [...rows].filter((r) => r.role !== 'anchor' && isNum(r.headroom_sales_won)).sort((a, b) => b.headroom_sales_won - a.headroom_sales_won)[0];
  const anchorsN = rows.filter((r) => r.role === 'anchor').length;
  const hotN = bp.alleys.filter((a) => a.next_hot).length;
  const frEv = src('model', ['frontier-qgbm-v1', 'OA-15572'], L('분위수 GBM(q50·q90), 5겹 교차검증 + 보정', 'Quantile GBM (q50, q90), 5-fold CV + calibration')) + viaChip(R.fr);
  $('[data-role="answer"]').innerHTML = rows.length
    ? L(`${esc(ctx.areaName)} 상권 ${num(rows.length)}곳 중 <strong>${num(below.length)}곳</strong>이 같은 구조 상권 상위 10%보다 밤 매출 비중이 낮아요. 그 차이를 메우면 분기 야간 매출이 <strong>${esc(wonShort(head))}</strong> 늘 여지가 있어요(모델 추정).`,
      `<strong>${num(below.length)} of ${num(rows.length)}</strong> areas in ${esc(ctx.areaName)} sell less at night than the top 10% of similar areas. Closing the gap could add <strong>${esc(wonShort(head))}</strong> in night sales per quarter (model estimate).`)
    : esc(L('프론티어 점수를 불러오지 못했어요.', 'Could not load the frontier scores.'));
  const hp = wonParts(head);
  const tp = topD ? wonParts(topD.headroom_sales_won) : null;
  $('[data-role="kpis"]').innerHTML = rows.length ? kpis([
    kpi({ label: L('프론티어 아래 골목', 'Areas below the frontier'), value: num(below.length), unit: L(`/ ${num(rows.length)}곳`, ` of ${num(rows.length)}`),
      base: L('같은 구조 상권 상위 10%보다 밤 매출 비중이 낮은 곳', 'Night-sales share below the top 10% of similar areas'), ev: frEv }),
    kpi({ label: L('분기 야간 매출 여력', 'Quarterly night-sales headroom'), value: esc(hp.v), unit: hp.u, key: true,
      base: L(`${num(below.length)}곳 합 · 총매출은 그대로라고 가정`, `Sum of ${num(below.length)} areas · total sales held constant`),
      ev: frEv + src('assumed', [], L('분기 총매출 불변, 야간 비중만 변화', 'Quarterly total fixed; only the night share moves')) }),
    kpi({ label: L('다음에 뜰 골목', 'About to take off'), value: num(hotN), unit: L('곳', ''),
      base: L(`${qName(bp.quarter)} 밤 매출 비중이 빠르게 오르지만 아직 유형 중앙값 아래`, `Night share rising fast in ${qName(bp.quarter)} but still below the type median`),
      ev: src('real', ['OA-15572'], bp.definition) + viaChip(R.bz) }),
    topD && tp ? kpi({ label: L(`여력 1위 확산 골목 · ${topD.name}`, `Top dispersal alley · ${topD.name}`), value: esc(tp.v), unit: tp.u,
      base: L(`실제 ${pct(topD.actual)} → 달성 가능 ${pct(topD.achievable ?? topD.q90)}`, `Actual ${pct(topD.actual)} → achievable ${pct(topD.achievable ?? topD.q90)}`),
      ev: src('model', ['frontier-qgbm-v1']) }) : '',
  ]) : emptyHTML(L('프론티어 점수가 없어요.', 'No frontier scores.'));

  // ------------------------------------------------------------ map
  $('[data-role="map-take"]').textContent = rows.length
    ? L(`진한 파랑일수록 같은 구조 상권보다 밤 매출이 덜 나오는 골목이에요. 점선 테두리 ${num(anchorsN)}곳은 이미 밤 상권인 앵커예요.`,
      `The darker the blue, the more an alley lags similar areas at night. The ${num(anchorsN)} dashed outlines are anchors that are already busy.`)
    : '';
  $('[data-role="map-legend"]').innerHTML = `<span>${esc(L('여력', 'Headroom'))}</span>${TIERS.map((t) => `<span><i style="background:${t.t === 0 ? 'var(--cx-surface-2);box-shadow:inset 0 0 0 1px var(--cx-border-strong)' : `color-mix(in srgb, var(--cx-c1) ${[0, 22, 45, 70, 95][t.t]}%, transparent)${t.t === 4 ? ';box-shadow:inset 0 0 0 1.5px var(--cx-text)' : ''}`}"></i>${esc(t.label())}</span>`).join('')}<span><i style="border-radius:2px;background:transparent;box-shadow:inset 0 0 0 2px var(--cx-text)"></i>${esc(L('앵커', 'Anchor'))}</span>`;
  $('[data-role="map-src"]').innerHTML = srcs(frEv, viaChip(R.al));
  const center = { jamsil: [37.511, 127.095], mapo: [37.563, 126.912], yeouido: [37.522, 126.918] }[ctx.area] || [37.511, 127.095];
  makeMap($('[data-role="map"]'), { center, zoom: 13, label: L(`${ctx.areaName} 골목 프론티어 지도`, `${ctx.areaName} alley frontier map`) }).then((m) => {
    if (!m || !el.isConnected) { if (m) m.remove(); return; }
    map = m;
    const Lf = window.L;
    const cs = getComputedStyle(el);
    const accent = cs.getPropertyValue('--cx-c1').trim();
    const ink = cs.getPropertyValue('--cx-text').trim();
    const grey = cs.getPropertyValue('--cx-muted').trim();
    const g = Lf.featureGroup().addTo(map);
    for (const r of rows) {
      const t = tierOf(r.gap);
      const anchor = r.role === 'anchor';
      const fill = anchor ? rgba(ink, 0.06) : t === 0 ? rgba(grey, 0.08) : rgba(accent, [0, 0.22, 0.45, 0.7, 0.95][t]);
      const style = { color: anchor ? ink : t === 0 ? grey : t === 4 ? ink : accent, weight: anchor ? 2 : t === 4 ? 1.5 : 1, dashArray: anchor ? '4 3' : null, opacity: 0.9, fillColor: fill, fillOpacity: 1 };
      const shape = Array.isArray(r.polygon) && r.polygon.length > 2 ? Lf.polygon(r.polygon, style) : (isNum(r.lat) ? Lf.circleMarker([r.lat, r.lng], { ...style, radius: 8 }) : null);
      if (!shape) continue;
      shape.bindTooltip(`${esc(r.name)} · ${esc(roleName(r.role))} · ${esc(L('여력', 'headroom'))} ${pp(isNum(r.gap) ? r.gap * 100 : null)}`, { sticky: true });
      shape.on('click', () => select(r.code, false));
      shape.addTo(g);
      layers.set(String(r.code), shape);
    }
    fitTo(map, g.getBounds());
    if (selected) restyle();
  });

  // ------------------------------------------------------------ ranked list
  function drawRank() {
    const list = rows.filter((r) => filter === 'all' || r.role === filter)
      .sort((a, b) => (b.headroom_sales_won || 0) - (a.headroom_sales_won || 0)).slice(0, 8);
    const box = $('[data-role="rank"]');
    if (!list.length) { box.innerHTML = `<li>${emptyHTML(L('해당하는 골목이 없어요.', 'No alleys of this type.'))}</li>`; return; }
    box.innerHTML = list.map((r) => {
      const eff = isNum(r.efficiency) ? Math.max(0, Math.min(1, r.efficiency)) : 0;
      return `<li><button type="button" data-code="${esc(r.code)}" aria-pressed="${String(r.code) === String(selected)}">
        <span class="nm">${esc(r.name)}<small>${esc(r.type || '')}</small></span>
        <span class="v">${isNum(r.headroom_sales_won) && r.headroom_sales_won > 0 ? esc(wonShort(r.headroom_sales_won)) : '—'}</span>
        <span class="ln"><span class="cx-role${r.role === 'anchor' ? ' anchor' : ''}">${esc(roleName(r.role))}</span> · ${esc(L('실제', 'actual'))} ${pct(r.actual)} → ${esc(L('달성 가능', 'achievable'))} ${pct(r.achievable ?? r.q90)} · ${esc(L('효율', 'efficiency'))} ${pct(r.efficiency, 0)}${r.buzz && r.buzz.next_hot ? ` · <b>${esc(L('다음에 뜰 골목', 'about to take off'))}</b>` : ''}</span>
        <span class="share${r.role === 'anchor' ? ' cool' : ''}" aria-hidden="true"><span style="width:${(eff * 100).toFixed(1)}%"></span></span>
      </button></li>`;
    }).join('');
  }
  $('[data-role="rank"]').addEventListener('click', (e) => { const b = e.target.closest('[data-code]'); if (b) select(b.dataset.code, true); });
  segOffs.push(onSeg($('[data-role="role"]'), (v) => {
    filter = v;
    drawRank();
    drawDw();
  }));

  // ------------------------------------------------------------ actual vs achievable
  function drawDw() {
    const box = $('[data-role="dw"]');
    const list = rows.filter((r) => filter === 'all' || r.role === filter).filter((r) => isNum(r.actual))
      .sort((a, b) => (b.headroom_sales_won || 0) - (a.headroom_sales_won || 0)).slice(0, 14);
    if (!list.length) { box.innerHTML = emptyHTML(L('프론티어 점수가 없어요.', 'No frontier scores.')); $('[data-role="dw-take"]').textContent = ''; return; }
    const under = list.filter((r) => isNum(r.q50) && r.actual < r.q50).length;
    $('[data-role="dw-take"]').textContent = L(`여력 상위 ${num(list.length)}곳 중 ${num(under)}곳은 같은 구조 상권의 중앙값에도 못 미쳐요`, `${num(under)} of the top ${num(list.length)} are below even the median of similar areas`);
    const svgRows = list.map((r) => ({
      label: r.name, sub: `${roleName(r.role)} · ${posName(r.position) || r.type || ''}`,
      value: r.actual, lo: r.interval ? r.interval[0] : r.q10, hi: r.interval ? r.interval[1] : r.q90,
      color: r.role === 'anchor' ? 'var(--cx-c2)' : 'var(--cx-c1)', emph: String(r.code) === String(selected),
      marks: [{ v: r.q50, shape: 'ring' }, { v: r.achievable ?? r.q90, shape: 'tick' }],
      tip: `${r.name}\n${L('실제', 'Actual')} ${pct(r.actual)} · ${L('중앙값', 'median')} ${pct(r.q50)} · ${L('달성 가능', 'achievable')} ${pct(r.achievable ?? r.q90)}\n${L('여력', 'Headroom')} ${pp(isNum(r.gap) ? r.gap * 100 : null)} · ${L('효율', 'efficiency')} ${pct(r.efficiency, 0)}${isNum(r.headroom_sales_won) ? `\n${L('분기 야간 매출 여력', 'Quarterly night-sales headroom')} ${wonShort(r.headroom_sales_won)}` : ''}`,
    }));
    const max = Math.max(0.1, ...list.flatMap((r) => [r.actual, r.q90, r.achievable, r.interval && r.interval[1]]).filter(isNum));
    box.innerHTML = '<div class="cx-svgbox"></div>' + twin(L('표로 보기', 'Show as table'), table([
      { key: 'name', label: L('골목', 'Alley') }, { key: 'role', label: L('구분', 'Type'), fmt: (v) => esc(roleName(v)) },
      { key: 'actual', label: L('실제', 'Actual'), num: true, fmt: (v) => pct(v) }, { key: 'q50', label: L('중앙값', 'Median'), num: true, fmt: (v) => pct(v) },
      { key: 'q90', label: L('달성 가능', 'Achievable'), num: true, fmt: (v, r) => pct(r.achievable ?? v) }, { key: 'gap', label: L('여력', 'Headroom'), num: true, fmt: (v) => pp(isNum(v) ? v * 100 : null) },
      { key: 'efficiency', label: L('효율', 'Efficiency'), num: true, fmt: (v) => pct(v, 0) }, { key: 'headroom_sales_won', label: L('분기 매출 여력', 'Quarterly headroom'), num: true, fmt: (v) => esc(wonShort(v)) },
    ], list, { label: L('실제 vs 달성 가능 표', 'Actual vs achievable table') }));
    if (offs.dw) offs.dw();
    offs.dw = fitSvg(box.firstElementChild, (w) => dotWhisker(svgRows, { min: 0, max: Math.min(1, max * 1.05), fmt: (v) => pct(v, 1), labelW: w < 520 ? 130 : 180, rowH: 36, width: w, label: L('실제 vs 달성 가능 야간 매출 비중', 'Actual vs achievable night-sales share') }));
  }

  // ------------------------------------------------------------ selection
  function restyle() {
    layers.forEach((l, k) => { if (l.setStyle) l.setStyle({ weight: k === selected ? 3 : (rows.find((x) => String(x.code) === k) || {}).role === 'anchor' ? 2 : 1 }); });
  }
  function select(code, fly) {
    selected = String(code);
    const r = rows.find((x) => String(x.code) === selected);
    el.querySelectorAll('[data-code]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.code === selected)));
    if (!r) return;
    const b = r.buzz;
    const hw = wonParts(r.headroom_sales_won);
    $('[data-role="sel"]').innerHTML = `
      <div style="display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px;margin-bottom:12px">
        <p class="cx-sub-h" style="margin:0">${esc(L('선택한 골목', 'Selected alley'))}</p>
        <p class="cx-name">${esc(r.name)}</p><span class="cx-role${r.role === 'anchor' ? ' anchor' : ''}">${esc(roleName(r.role, true))}</span>
        <span style="margin-left:auto">${srcs(src('model', ['frontier-qgbm-v1']), src('real', ['OA-15572']))}</span>
      </div>
      <div class="cx-pair" style="align-items:start">
        <div class="cx-metrics">
          <div><span class="lb">${esc(L('실제', 'Actual'))}</span><span class="v">${pct(r.actual)}</span></div>
          <div><span class="lb">${esc(L('달성 가능', 'Achievable'))}</span><span class="v">${pct(r.achievable ?? r.q90)}</span></div>
          <div><span class="lb">${esc(L('효율', 'Efficiency'))}</span><span class="v">${pct(r.efficiency, 0)}</span></div>
          <div><span class="lb">${esc(L('분기 여력', 'Quarterly headroom'))}</span><span class="v">${esc(hw.v)}${hw.u ? `<small class="small muted"> ${esc(hw.u)}</small>` : ''}</span></div>
        </div>
        <div>
          <dl class="cx-dl">
            <dt>${esc(L('유형', 'Type'))}</dt><dd>${esc(r.type || '—')}${r.district ? ` · ${esc(r.district)}` : ''}</dd>
            ${isNum(r.potential) ? `<dt>${esc(L('잠재력 점수', 'Potential score'))}</dt><dd class="num">${num(r.potential, 1)} / 100 <span class="muted small">(alley-gbm-v2)</span></dd>` : ''}
            ${r.nearest_anchor ? `<dt>${esc(L('가까운 앵커', 'Nearest anchor'))}</dt><dd>${esc(r.nearest_anchor.name)} · ${esc(L('도보', 'walk'))} ${num(r.nearest_anchor.walk_min)}${esc(L('분', ' min'))}</dd>` : ''}
            ${b ? `<dt>${esc(L('야간 모멘텀', 'Night momentum'))}</dt><dd>${pct(b.prev_year)} → ${pct(b.night_share)} (${pp(b.momentum_pp)})${b.next_hot ? ` · <b>${esc(L('다음에 뜰 골목', 'about to take off'))}</b>` : ''}</dd>` : ''}
          </dl>
          ${r.reasons && r.reasons.length ? `<ul class="cx-list-plain" style="margin-top:8px">${r.reasons.slice(0, 4).map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
        </div>
      </div>`;
    const lyr = layers.get(selected);
    if (map && lyr && fly) {
      const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      try { map.flyToBounds(lyr.getBounds ? lyr.getBounds() : window.L.latLngBounds([lyr.getLatLng()]), { maxZoom: 15, duration: reduce ? 0 : 0.4, animate: !reduce }); } catch (_) { /* point */ }
      lyr.openTooltip();
    }
    restyle();
    drawDw();
  }

  // ------------------------------------------------------------ buzz (dumbbell)
  function drawBuzz() {
    const box = $('[data-role="buzz"]');
    $('[data-role="buzz-src"]').innerHTML = srcs(src('real', ['OA-15572'], bp.definition), viaChip(R.bz));
    if (bp.quarter) {
      $('[data-role="buzz-sub"]').textContent = L(`${bp.compare ? qName(bp.compare) : '작년'} → ${qName(bp.quarter)} 21~24시 매출 비중. 굵은 이름 = 다음에 뜰 골목(빠르게 오르지만 아직 유형 중앙값 아래).`,
        `${bp.compare ? qName(bp.compare) : 'Last year'} → ${qName(bp.quarter)}, 21–24h sales share. Bold = about to take off (rising fast, still below the type median).`);
    }
    const list = bp.alleys.filter((a) => isNum(a.momentum_pp) && !a.low_volume).sort((a, b) => b.momentum_pp - a.momentum_pp).slice(0, 10);
    if (!list.length) { box.innerHTML = emptyHTML(L('모멘텀 자료가 없어요.', 'No momentum data.')); $('[data-role="buzz-take"]').textContent = ''; return; }
    $('[data-role="buzz-take"]').textContent = hotN
      ? L(`${num(hotN)}곳이 조건을 채워요 · 가장 크게 오른 곳은 ${list[0].name}(${pp(list[0].momentum_pp)})`, `${num(hotN)} qualify · biggest rise: ${list[0].name} (${pp(list[0].momentum_pp)})`)
      : L(`이번 분기에는 조건을 채운 곳이 없어요 · 가장 크게 오른 곳은 ${list[0].name}(${pp(list[0].momentum_pp)})`, `None qualify this quarter · biggest rise: ${list[0].name} (${pp(list[0].momentum_pp)})`);
    const svgRows = list.map((a) => ({
      label: a.name, sub: `${a.type || ''} · ${pp(a.momentum_pp)}`, value: a.night_share,
      lo: Math.min(a.prev_year, a.night_share), hi: Math.max(a.prev_year, a.night_share),
      color: a.next_hot ? 'var(--cx-c1)' : 'var(--cx-c2)', emph: !!a.next_hot, marks: [{ v: a.prev_year, shape: 'ring' }], tip: `${a.name}\n${a.why || ''}`,
    }));
    const max = Math.max(0.1, ...list.flatMap((a) => [a.night_share, a.prev_year]).filter(isNum));
    box.innerHTML = '<div class="cx-svgbox"></div>' + twin(L('표로 보기', 'Show as table'), table([
      { key: 'name', label: L('골목', 'Alley') }, { key: 'type', label: L('유형', 'Type') }, { key: 'prev_year', label: L('작년', 'Last year'), num: true, fmt: (v) => pct(v) },
      { key: 'night_share', label: L('올해', 'This year'), num: true, fmt: (v) => pct(v) }, { key: 'momentum_pp', label: L('변화', 'Change'), num: true, fmt: (v) => pp(v) },
      { key: 'type_percentile', label: L('유형 내 백분위', 'Type percentile'), num: true, fmt: (v) => (isNum(v) ? num(v * 100) : '—') }, { key: 'next_hot', label: L('다음에 뜰 골목', 'About to take off'), fmt: (v) => (v ? esc(L('예', 'Yes')) : '') },
    ], list, { emph: (r) => r.next_hot, label: L('야간 매출 비중 전년 대비 표', 'Night-sales share vs last year') }));
    if (offs.bz) offs.bz();
    offs.bz = fitSvg(box.firstElementChild, (w) => dotWhisker(svgRows, { min: 0, max: Math.min(1, max * 1.08), fmt: (v) => pct(v, 1), labelW: w < 520 ? 130 : 190, width: w, label: L('야간 매출 비중 전년 대비', 'Night-sales share vs last year') }));
  }

  // ------------------------------------------------------------ model card
  function drawModel() {
    const m = fp.model;
    $('[data-role="mc-src"]').innerHTML = srcs(src('model', [m && m.id ? m.id : 'frontier-qgbm-v1']), viaChip(R.fr));
    if (!m) { $('[data-role="mc"]').innerHTML = emptyHTML(L('모델 지표가 아직 없어요.', 'No model metrics yet.')); $('[data-role="mc-take"]').textContent = ''; return; }
    const f = (v, d = 3) => (isNum(v) ? v.toFixed(d) : '—');
    $('[data-role="mc-take"]').textContent = L(`q90 기술 점수 ${f(m.skill_q90, 2)} · 적중률 ${f(m.coverage_q90_calibrated, 2)} · ${num(m.cv_folds)}겹 교차검증`, `q90 skill ${f(m.skill_q90, 2)} · coverage ${f(m.coverage_q90_calibrated, 2)} · ${num(m.cv_folds)}-fold CV`);
    $('[data-role="mc"]').innerHTML = `
      <div class="cx-metrics">
        <div data-tip="${esc(L('q90 분위수 손실이 기준(전체 q90 상수) 대비 줄어든 비율', 'Drop in q90 quantile loss vs a constant q90 baseline'))}" tabindex="0"><span class="lb">${esc(L('q90 기술 점수', 'q90 skill'))}</span><span class="v">${f(m.skill_q90, 2)}</span></div>
        <div data-tip="${esc(L('실제 값이 q90 아래에 있는 비율(목표 0.90)', 'Share of actual values below q90 (target 0.90)'))}" tabindex="0"><span class="lb">${esc(L('q90 적중률(보정)', 'q90 coverage (calibrated)'))}</span><span class="v">${f(m.coverage_q90_calibrated, 2)}</span></div>
        <div><span class="lb">${esc(L('q90 적중률(원본)', 'q90 coverage (raw)'))}</span><span class="v">${f(m.coverage_q90_raw, 2)}</span></div>
        <div><span class="lb">${esc(L('핀볼 손실 q50', 'Pinball loss q50'))}</span><span class="v">${f(m.pinball_q50)}</span></div>
        <div><span class="lb">${esc(L('핀볼 손실 q90', 'Pinball loss q90'))}</span><span class="v">${f(m.pinball_q90)}</span></div>
        <div><span class="lb">${esc(L('학습 상권', 'Training areas'))}</span><span class="v">${num(m.n_samples)}</span></div>
      </div>
      <dl class="cx-dl" style="margin-top:16px">
        <dt>${esc(L('방법', 'Method'))}</dt><dd>${esc(L('상권 구조(점포·업종·유동·주거 비율 등)로 야간 매출 비중의 50%·90% 분위수를 학습해요. 달성 가능 = 보정한 q90.', 'Learns the 50% and 90% quantiles of night-sales share from area structure (shops, mix, footfall, residents). Achievable = calibrated q90.'))}</dd>
        <dt>${esc(L('검증', 'Validation'))}</dt><dd>${esc(L(`${num(m.cv_folds)}겹 교차검증(각 상권은 학습에 안 쓴 모델로 점수)`, `${num(m.cv_folds)}-fold cross-validation (each area scored by a model that never saw it)`))}</dd>
        <dt>${esc(L('입력', 'Inputs'))}</dt><dd>${esc((fp.sources || []).join(', ') || '—')}</dd>
        <dt>${esc(L('가정', 'Assumption'))}</dt><dd>${esc(L('분기 총매출이 그대로일 때 야간 비중만 바뀐다고 보고 매출 여력을 환산해요.', 'Headroom in won assumes the quarterly total stays the same and only the night share moves.'))}</dd>
      </dl>`;
  }

  $('[data-role="dw-src"]').innerHTML = srcs(src('model', ['frontier-qgbm-v1']), viaChip(R.fr));
  drawRank();
  drawBuzz();
  drawModel();
  const first = [...rows].filter((r) => r.role !== 'anchor').sort((a, b) => (b.headroom_sales_won || 0) - (a.headroom_sales_won || 0))[0];
  if (first) select(first.code, false); else drawDw();
  if (!rows.length && (R.fr.error || R.al.error)) $('[data-role="rank"]').innerHTML = `<li>${emptyHTML(L('프론티어 점수를 불러오지 못했어요.', 'Could not load the frontier scores.'))}</li>`;

  return () => {
    Object.values(offs).forEach((f) => f());
    segOffs.forEach((f) => f());
    if (map) { map.remove(); map = null; }
    layers.clear();
  };
}
