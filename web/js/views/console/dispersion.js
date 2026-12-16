// 혼잡 분산 > 분산 시뮬레이션. POST /api/simulate (기존 vs N차로), POST /api/bench (사후 매칭 vs 실시간 동승 vs GFBR).
// KPI row (이용률 30% 시나리오, always captioned with adoption + compliance), one primary chart (timeline), and
// folds: effect by adoption rate, alley visits, the three ride-home strategies (GFBR benchmark), run conditions.
import { esc, num, pct, won, isNum, isEn, L, kpi, kpis, skelKpis, delta, src, srcs, viaChip, table, twin, skel, emptyHTML, errorHTML, ensureLib, fitSvg, hm, viewHead, fold, folds, seg, onSeg } from './shared.js';
import { lineChart, barChart, dotWhisker, destroyAll } from '../../charts.js';
import { AREA_DEFAULTS, getEvents, getSim, getBench, getAdoption, simParts, benchParts, STRATS } from './data.js';

const STRAT_EN = { independent_posthoc: ['Independent routes + post-hoc pooling', 'Post-hoc'], realtime_pooling: ['Live ride pooling', 'Live pooling'], gfbr: ['GFBR (N-charo)', 'GFBR'] };
const sLabel = (s) => L(s.label, (STRAT_EN[s.id] || [])[0] || s.label);
const sShort = (s) => L(s.short, (STRAT_EN[s.id] || [])[1] || s.short);
const CALIBRATION = { 'fitted-2023-25': ['2023~25 승하차로 보정', 'fitted to 2023–25 boardings'], 'fitted-concert': ['공연 퇴장 곡선으로 보정', 'fitted to concert exit curves'], legacy: ['이전 규칙', 'legacy rule'] };

function metricsDef() {
  return [
    { id: 'ride_match_rate', short: L('조 편성률(전체)', 'Grouping (all)'), label: L('동승 조 편성률 (전체 관객, 모의)', 'Ride grouping rate (all fans, simulated)'), fmt: (v) => pct(v, 1), better: 'high', unit: 'rate' },
    { id: 'match_rate_requesters', short: L('조 편성률(구매자)', 'Grouping (buyers)'), label: L('동승 조 편성률 (가상 구매자, 모의)', 'Ride grouping rate (simulated buyers)'), fmt: (v) => pct(v, 0), better: 'high', unit: 'rate' },
    { id: 'avg_saving_won', short: L('1인 절감', 'Saving'), label: L('1인 평균 절감', 'Average saving per person'), fmt: (v) => won(v), better: 'high' },
    { id: 'station_peak_15min', short: L('역 피크', 'Station peak'), label: L('역 15분 최대 승차', 'Peak 15-min station boardings'), fmt: (v) => num(v), better: 'low', agents: true },
    { id: 'alley_gini', short: L('지니', 'Gini'), label: L('골목 방문 지니 (낮을수록 고르게)', 'Alley-visit Gini (lower is more even)'), fmt: (v) => (isNum(v) ? v.toFixed(3) : '—'), better: 'low' },
    { id: 'compute_ms', short: L('계산', 'Compute'), label: L('배정·매칭 계산 시간', 'Assignment and matching time'), fmt: (v) => (isNum(v) ? `${v.toFixed(0)}ms` : '—'), better: 'low' },
  ];
}

export async function mount(el, ctx) {
  const charts = [];
  const offs = [];
  const segOffs = [];
  const def = AREA_DEFAULTS[ctx.area] || AREA_DEFAULTS.jamsil;
  const METRICS = metricsDef();
  const SERIES = [['station', L('행사장 역', 'Venue station')], ['anchor', L('출구 광장', 'Exit plaza')], ['alleys', L('골목', 'Alleys')]];
  const COMPLIANCE = [[0.75, L('75% 기본', '75% default')], [0.43, L('43% 낮은 경우(가정)', '43% low case (assumed)')]];
  let series = 'station';
  let compliance = 0.75;
  let sim = null;
  let simEnv = null;

  el.innerHTML = `
    ${viewHead(L('분산 시뮬레이션', 'Dispersion simulation'))}
    <div class="cx-bar" role="group" aria-label="${esc(L('시뮬레이션 조건', 'Simulation settings'))}">
      <label class="cx-field">${esc(L('행사 (샘플)', 'Event (sample)'))}<select class="cx-select" data-role="ev"><option>${esc(L('불러오는 중…', 'Loading…'))}</option></select></label>
      <div class="cx-field"><span id="ds-comp-l">${esc(L('따르는 비율 (가정)', 'Compliance (assumed)'))}</span>${seg({ role: 'comp', labelledby: 'ds-comp-l', options: COMPLIANCE, value: compliance })}</div>
      <div style="display:flex;flex-wrap:nowrap;align-items:flex-end;gap:12px;flex:1 1 auto">
        <label class="cx-field">${esc(L('가상 관객 수', 'Virtual fans'))}<select class="cx-select" data-role="n">${[200, 500, 1000].map((n) => `<option value="${n}"${n === 500 ? ' selected' : ''}>${num(n)}${esc(L('명', ''))}</option>`).join('')}</select></label>
        <button type="button" class="cx-btn" data-role="run">${esc(L('다시 계산', 'Recalculate'))}</button>
      </div>
      <p class="cx-params" data-role="params"></p>
    </div>
    <div data-role="kpis">${skelKpis(4)}</div>
    <p class="cx-kpi-note" data-role="kpi-note"></p>
    <section class="cx-card" aria-labelledby="ds-tl-h">
      <div class="cx-card-head"><div><h3 id="ds-tl-h">${esc(L('시간대별 인원: 기존 vs N차로', 'People over time: today vs N-charo'))}</h3><p class="cx-take" data-role="tl-take"></p></div>
        <div class="cx-field"><span id="ds-series-l" class="sr-only">${esc(L('장소', 'Place'))}</span>${seg({ role: 'series', labelledby: 'ds-series-l', options: SERIES, value: series })}</div></div>
      <div class="cx-keys"><span><i style="--k:var(--cx-c2)"></i>${esc(L('기존 (모두 한꺼번에 퇴장)', 'Today (everyone leaves at once)'))}</span><span><i style="--k:var(--cx-c1)"></i><span data-role="tl-key">${esc(L('N차로', 'N-charo'))}</span></span></div>
      <div data-role="tl">${skel(300)}</div>
      <div class="cx-card-foot"><span data-role="tl-src"></span></div>
    </section>
    ${folds([
      fold({ role: 'adoption', title: L('이용률에 따라 달라지는 효과', 'Effect by adoption rate'), subRole: 'ad-sub', sub: esc(L('이용률 1~30%, 시드 5개', '1–30% adoption, 5 seeds')), body: `
        <p class="cx-take" data-role="ad-take"></p>
        <div class="cx-keys" style="margin-top:12px"><span><i style="--k:var(--cx-c1)"></i>${esc(L('시드 5개 평균', 'Mean of 5 seeds'))}</span><span><i class="band" style="--k:var(--cx-c1)"></i>${esc(L('최소~최대', 'Min–max'))}</span></div>
        <div class="cx-pair">
          <div><p class="cx-sub-h">${esc(L('행사장 역 15분 최대 승차 감소', 'Cut in peak 15-min venue-station boardings'))}</p><div data-role="ad1">${skel(200)}</div></div>
          <div><p class="cx-sub-h">${esc(L('가상 구매자 귀가 동승 조 편성률 (모의, 실제 탑승 아님)', 'Ride-home grouping rate for simulated buyers (not actual rides)'))}</p><div data-role="ad2">${skel(200)}</div></div>
        </div>
        <div data-role="ad-tb"></div>
        <p class="cx-note">${esc(L('가로 = 패키지 이용률(관객 중 구매 비율)과 그때 구매자 수. 따르는 비율은 75% 가정.', 'x = adoption rate (share of the audience buying a package) and the number of buyers. Compliance assumed 75%.'))}</p>
        <div data-role="ad-src"></div>` }),
      fold({ title: L('골목별 방문', 'Visits by alley'), subRole: 'bars-sub', sub: '', body: `
        <div class="cx-metrics" data-role="alley-m"></div>
        <div class="cx-keys" style="margin-top:16px"><span><i class="sq" style="--k:var(--cx-c2)"></i>${esc(L('기존', 'Today'))}</span><span><i class="sq" style="--k:var(--cx-c1)"></i>${esc(L('N차로', 'N-charo'))}</span></div>
        <div data-role="bars">${skel(260)}</div>` }),
      fold({ title: L('세 가지 귀가 동승 방식 비교 (GFBR)', 'Three ride-home strategies (GFBR benchmark)'), subRole: 'bench-sub', sub: esc(L('사후 매칭 · 실시간 동승 호출 · GFBR', 'Post-hoc · live pooling · GFBR')), body: `
        <p class="cx-take" data-role="bench-take"></p>
        <p class="cx-note" data-role="bench-q"></p>
        <div class="cx-stack" data-role="bench">${skel(200)}</div>
        <div data-role="bench-src"></div>` }),
      fold({ title: L('계산 조건', 'Run conditions'), subRole: 'cond-sub', sub: '', body: '<div class="cx-stack" data-role="cond"></div>' }),
    ])}`;
  const $ = (s) => el.querySelector(s);
  const cs = getComputedStyle(el);
  const col = (n) => cs.getPropertyValue(n).trim();

  // Charts drawn inside a closed fold get their real size when it opens.
  const onToggle = (e) => {
    if (!(e.target instanceof HTMLDetailsElement) || !e.target.open) return;
    charts.forEach((c) => { if (e.target.contains(c.canvas)) { try { c.resize(); } catch (_) { /* gone */ } } });
  };
  el.addEventListener('toggle', onToggle, true);

  // ------------------------------------------------------------ events
  const evEnv = await getEvents(ctx.area).catch(() => null);
  const events = evEnv && Array.isArray(evEnv.data) ? evEnv.data : [];
  const sel = $('[data-role="ev"]');
  sel.innerHTML = events.length ? events.map((e) => `<option value="${esc(e.id)}"${e.id === def.event ? ' selected' : ''}>${esc(e.title)} · ${esc((e.start || '').slice(5, 10))}</option>`).join('') : `<option value="${esc(def.event)}">${esc(def.event)}</option>`;
  if (!el.isConnected) return () => {};

  const scale = () => (sim && isNum(sim.params.scale_people_per_agent) ? sim.params.scale_people_per_agent : null);
  const ppl = (a) => (isNum(a) ? (scale() ? Math.round(a * scale()) : a) : null);
  const unitP = () => (scale() ? L('명', '') : '');
  const pplTxt = (a) => (isNum(a) ? `${num(ppl(a))}${unitP()}` : '—');
  const adoptOf = () => (sim && isNum(sim.params.adoption) ? sim.params.adoption : 0.3);
  const compOf = () => (sim && isNum(sim.params.compliance) ? sim.params.compliance : compliance);
  const cond = () => L(`이용률 ${pct(adoptOf(), 0)} · 따르는 비율 ${pct(compOf(), 0)} 가정`, `${pct(adoptOf(), 0)} adoption · ${pct(compOf(), 0)} compliance assumed`);
  const condS = () => L(`이용률 ${pct(adoptOf(), 0)} · 따르는 비율 ${pct(compOf(), 0)}`, `${pct(adoptOf(), 0)} adoption · ${pct(compOf(), 0)} compliance`);

  function drawKpis() {
    const b = sim.base;
    const n = sim.nch;
    const ev = src('sim', ['engine.simulate']) + viaChip(simEnv);
    const buyers = isNum(n.n_adopters_people) ? n.n_adopters_people : ppl(n.n_adopters);
    $('[data-role="kpis"]').innerHTML = kpis([
      kpi({ label: L('행사장 역 15분 최대 승차', 'Peak 15-min venue-station boardings'), key: true, value: num(ppl(n.station_peak_15min)), unit: unitP(),
        delta: delta(b.station_peak_15min, n.station_peak_15min, { lowerIsBetter: true, d: 1 }), base: `${L('기존', 'Today')} ${pplTxt(b.station_peak_15min)} · ${condS()}`, ev }),
      kpi({ label: L('출구 광장 최대 인원', 'Peak crowd at the exit plaza'), value: num(ppl(n.anchor_peak)), unit: unitP(),
        delta: delta(b.anchor_peak, n.anchor_peak, { lowerIsBetter: true, d: 1 }), base: `${L('기존', 'Today')} ${pplTxt(b.anchor_peak)} · ${condS()}`, ev }),
      kpi({ label: L('귀가 동승 조 편성률 (전체 관객, 모의)', 'Ride-home grouping (all fans, simulated)'), value: num((n.ride_match_rate || 0) * 100, 0), unit: '%',
        delta: delta(b.ride_match_rate, n.ride_match_rate, { rate: true, d: 0 }), base: `${L('기존', 'Today')} ${pct(b.ride_match_rate, 0)} · ${condS()}`, ev }),
      kpi({ label: L('패키지 이용자 1인 절감', 'Saving per package user'), value: isEn() ? `₩${num(n.avg_saving_won)}` : num(n.avg_saving_won), unit: L('원', ''),
        base: `${L('구매자', 'Buyers')} ${num(buyers)}${L('명(가상)', ' (virtual)')} · ${condS()}`,
        ev: src('sim', ['engine.pricing']) + src('assumed', [], L('가게 할인율·택시 요금 규칙', 'Shop discounts, taxi fare rules')) + viaChip(simEnv) }),
    ]);
    $('[data-role="kpi-note"]').innerHTML = `${esc(L(`이용률 ${pct(adoptOf(), 0)}는 가정이에요. 시범 규모(1~5%)에서는 효과가 몇 % 수준이에요.`, `${pct(adoptOf(), 0)} adoption is an assumption. At pilot scale (1–5%) the effect is a few percent.`))} <button type="button" data-role="to-adoption">${esc(L('이용률별 효과 보기', 'See effect by adoption'))}</button>`;
    const p = sim.params;
    const cal = p.calibration ? (CALIBRATION[p.calibration] ? L(...CALIBRATION[p.calibration]) : p.calibration) : null;
    $('[data-role="params"]').textContent = [
      `${L('이용률', 'Adoption')} ${pct(p.adoption, 0)}`,
      isNum(p.compliance) ? L(`따르는 비율 ${pct(p.compliance, 0)} 가정${isNum(p.compliance_realized) ? ` (실현 ${pct(p.compliance_realized, 0)})` : ''}`, `${pct(p.compliance, 0)} compliance assumed${isNum(p.compliance_realized) ? ` (realised ${pct(p.compliance_realized, 0)})` : ''}`) : null,
      cal ? `${L('보정', 'Calibration')}: ${cal}` : null,
      `${L('시드', 'Seed')} ${p.seed ?? '—'}`,
      p.venue_station ? L(`${p.venue_station}역`, `${p.venue_station} station`) : null,
    ].filter(Boolean).join(' · ');
    $('[data-role="tl-key"]').textContent = L(`N차로 (이용률 ${pct(adoptOf(), 0)})`, `N-charo (${pct(adoptOf(), 0)} adoption)`);
    drawCond();
  }

  function drawCond() {
    const p = sim.params;
    const cal = p.calibration ? (CALIBRATION[p.calibration] ? L(...CALIBRATION[p.calibration]) : p.calibration) : '—';
    $('[data-role="cond-sub"]').textContent = cond();
    $('[data-role="cond"]').innerHTML = `
      <dl class="cx-dl">
        <dt>${esc(L('행사', 'Event'))}</dt><dd>${esc(p.event_title || p.event_id || '—')}</dd>
        <dt>${esc(L('이용률 (구매율)', 'Adoption'))}</dt><dd class="num">${pct(p.adoption, 0)}</dd>
        <dt>${esc(L('따르는 비율', 'Compliance'))}</dt><dd>${isNum(p.compliance) ? `${pct(p.compliance, 0)} ${esc(L('가정', 'assumed'))}${isNum(p.compliance_realized) ? ` · ${esc(L('실현', 'realised'))} ${pct(p.compliance_realized, 0)}` : ''}` : '—'}${p.compliance_assumption ? `<br><span class="small muted">${esc(p.compliance_assumption)}</span>` : ''}</dd>
        <dt>${esc(L('보정', 'Calibration'))}</dt><dd>${esc(cal)}</dd>
        <dt>${esc(L('가상 관객', 'Virtual fans'))}</dt><dd class="num">${num(p.n_users)}${esc(L('명', ''))}${scale() ? ` · ${esc(L(`1명 = 실제 ${num(scale())}명`, `1 = ${num(scale())} people`))}` : ''}</dd>
        <dt>${esc(L('시드', 'Seed'))}</dt><dd class="num">${esc(p.seed ?? '—')}</dd>
        <dt>${esc(L('기존 시나리오 근처 잔류', 'Baseline stay-nearby share'))}</dt><dd class="num">${pct(p.drop_share_baseline, 0)}</dd>
        ${p.venue_station ? `<dt>${esc(L('행사장 역', 'Venue station'))}</dt><dd>${esc(p.venue_station)}</dd>` : ''}
        ${p.busiest_alley ? `<dt>${esc(L('가장 붐빈 골목', 'Busiest alley'))}</dt><dd>${esc(p.busiest_alley)}</dd>` : ''}
      </dl>
      ${sim.notes.length ? `<ul class="cx-list-plain">${sim.notes.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
      ${srcs(src('sim', ['engine.simulate']), src('sample', ['events.json']), src('real', ['OA-12921'], L('기존 시나리오: 경기 후 근처 잔류 약 3~4%', 'Baseline: about 3–4% stay nearby after a game')))}`;
  }

  async function drawTimeline() {
    const box = $('[data-role="tl"]');
    destroyAll(charts.filter((c) => c.$cx === 'tl'));
    charts.splice(0, charts.length, ...charts.filter((c) => c.$cx !== 'tl'));
    const b = sim.base.timeline || [];
    const n = sim.nch.timeline || [];
    if (!b.length) { box.innerHTML = emptyHTML(L('시간대별 결과가 없어요.', 'No results over time.')); return; }
    const labels = b.map((p) => hm(p.t));
    const sb = b.map((p) => ppl(p[series]));
    const sn = n.map((p) => ppl(p[series]));
    const name = SERIES.find(([k]) => k === series)[1];
    const mb = Math.max(...sb.filter(isNum));
    const mn = Math.max(...sn.filter(isNum));
    $('[data-role="tl-take"]').innerHTML = series === 'alleys'
      ? L(`5분 단위로 보면 골목에 머무는 인원은 최대 ${num(mb)}명에서 <strong>${num(mn)}명</strong>으로 늘고, 늦은 시간까지 나뉘어 이어져요.`, `People staying in alleys rise from ${num(mb)} to <strong>${num(mn)}</strong> at peak and spread into later hours.`)
      : L(`5분 단위로 보면 ${esc(name)} 최대 인원이 ${num(mb)}명에서 <strong>${num(mn)}명</strong>으로 줄고(${pct(mb ? (mb - mn) / mb : null, 1)}), 남은 인원은 늦은 시각으로 나뉘어요.`, `In 5-minute bins, the peak at the ${esc(name.toLowerCase())} falls from ${num(mb)} to <strong>${num(mn)}</strong> (${pct(mb ? (mb - mn) / mb : null, 1)}); the rest move to later slots.`);
    box.innerHTML = `<div class="cx-chart"><canvas role="img" aria-label="${esc(L(`${name} 시간대별 인원, 기존 최대 ${num(mb)}, N차로 최대 ${num(mn)}. 값은 아래 표에 있어요.`, `${name}, people over time: today peaks at ${num(mb)}, N-charo at ${num(mn)}. Values in the table below.`))}"></canvas></div>`
      + twin(L('표로 보기', 'Show as table'), table([{ key: 't', label: L('시각', 'Time'), fmt: (v) => `<span class="nw">${esc(v)}</span>` }, { key: 'b', label: L('기존', 'Today'), num: true, fmt: (v) => num(v) }, { key: 'n', label: L('N차로', 'N-charo'), num: true, fmt: (v) => num(v) }],
        labels.map((t, i) => ({ t, b: sb[i], n: sn[i] })), { label: L('시간대별 인원 표', 'People over time') }));
    if (!(await ensureLib('Chart')) || !box.isConnected) return;
    const c = lineChart(box.querySelector('canvas'), {
      labels,
      series: [{ label: L('기존', 'Today'), data: sb, color: col('--cx-c2') }, { label: L('N차로', 'N-charo'), data: sn, color: col('--cx-c1'), width: 2.5 }],
      yFmt: (v) => num(v), tipFmt: (v) => `${num(v)}${unitP()}`, xTicks: 10,
    });
    c.$cx = 'tl';
    charts.push(c);
  }

  async function drawBars() {
    const box = $('[data-role="bars"]');
    destroyAll(charts.filter((c) => c.$cx === 'bars'));
    charts.splice(0, charts.length, ...charts.filter((c) => c.$cx !== 'bars'));
    const bv = sim.base.alley_visits || {};
    const nv = sim.nch.alley_visits || {};
    const visits = (m) => Object.values(m || {}).reduce((s, x) => s + x, 0);
    const b = sim.base;
    const n = sim.nch;
    const bN = Object.keys(bv).length;
    const nN = Object.keys(nv).length;
    $('[data-role="bars-sub"]').textContent = L(`기존 ${num(bN)}곳 → N차로 ${num(nN)}곳으로 나뉘어요`, `Spread from ${num(bN)} to ${num(nN)} alleys`);
    const d = delta(b.alley_gini, n.alley_gini, { lowerIsBetter: true, d: 2 });
    $('[data-role="alley-m"]').innerHTML = `
      <div><span class="lb">${esc(L('골목 방문 (N차로)', 'Alley visits (N-charo)'))}</span><span class="v">${num(ppl(visits(nv)))}${esc(unitP())}</span><span class="lb">${esc(L('기존', 'Today'))} ${num(ppl(visits(bv)))}${esc(unitP())} · ${num(nN)}${esc(L('곳', ' alleys'))}</span></div>
      <div><span class="lb">${esc(L('골목 방문 지니', 'Alley-visit Gini'))}</span><span class="v">${isNum(n.alley_gini) ? n.alley_gini.toFixed(2) : '—'}</span><span class="lb">${esc(L('기존', 'Today'))} ${isNum(b.alley_gini) ? b.alley_gini.toFixed(2) : '—'}${d ? ` · <span class="cx-delta ${d.tone}">${esc(d.text)}</span>` : ''} · ${esc(L('낮을수록 고르게', 'lower is more even'))}</span></div>
      <div><span class="lb">${esc(L('조건', 'Setting'))}</span><span class="v" style="font-size:var(--nc-fs-s)">${esc(cond())}</span>${srcs(src('sim', ['engine.simulate']), viaChip(simEnv))}</div>`;
    const codes = [...new Set([...Object.keys(bv), ...Object.keys(nv)])].sort((x, y) => (nv[y] || 0) + (bv[y] || 0) - (nv[x] || 0) - (bv[x] || 0)).slice(0, 8);
    if (!codes.length) { box.innerHTML = emptyHTML(L('골목 방문이 없어요.', 'No alley visits.')); return; }
    const labels = codes.map((c) => sim.names[c] || c);
    const rows = codes.map((c, i) => ({ nm: labels[i], b: ppl(bv[c] || 0), n: ppl(nv[c] || 0) }));
    box.innerHTML = `<p class="cx-sub-h">${esc(L('상위 8곳', 'Top 8 alleys'))}</p><div class="cx-chart tall"><canvas role="img" aria-label="${esc(L('골목별 방문 인원, 기존과 N차로 비교. 값은 아래 표에 있어요.', 'Visits by alley, today vs N-charo. Values in the table below.'))}"></canvas></div>`
      + twin(L('표로 보기', 'Show as table'), table([{ key: 'nm', label: L('골목', 'Alley') }, { key: 'b', label: L('기존', 'Today'), num: true, fmt: (v) => num(v) }, { key: 'n', label: L('N차로', 'N-charo'), num: true, fmt: (v) => num(v) }], rows, { label: L('골목별 방문 표', 'Visits by alley') }));
    if (!(await ensureLib('Chart')) || !box.isConnected) return;
    const c = barChart(box.querySelector('canvas'), {
      labels: labels.map((l) => (l.length > 11 ? `${l.slice(0, 10)}…` : l)), horizontal: true,
      series: [{ label: L('기존', 'Today'), data: rows.map((r) => r.b), color: col('--cx-c2') }, { label: L('N차로', 'N-charo'), data: rows.map((r) => r.n), color: col('--cx-c1') }],
      tipFmt: (v) => `${num(v)}${unitP()}`,
    });
    c.$cx = 'bars';
    charts.push(c);
  }

  // ------------------------------------------------------------ adoption sensitivity
  let adKey = '';
  async function drawAdoption(evId) {
    if (adKey === evId) return;
    adKey = evId;
    let env;
    try { env = await getAdoption(ctx.area, evId); ctx.note(env); } catch (err) {
      $('[data-role="ad1"]').innerHTML = errorHTML(err, { retry: false }); $('[data-role="ad2"]').innerHTML = ''; return;
    }
    if (!el.isConnected || adKey !== evId) return;
    const d = env.data || {};
    const rows = Array.isArray(d.rows) ? d.rows : [];
    $('[data-role="ad-src"]').innerHTML = srcs(src('sim', ['engine.simulate'], d.method || ''), viaChip(env));
    if (!rows.length) { $('[data-role="ad1"]').innerHTML = emptyHTML(L('이용률별 결과가 없어요.', 'No results by adoption rate.')); $('[data-role="ad2"]').innerHTML = ''; return; }
    const labels = rows.map((r) => [`${num(r.adoption * 100)}%`, `${num(r.buyers_people)}${L('명', '')}`]);
    const red = (x) => (x && isNum(x.mean) ? -x.mean : null);
    const st = rows.map((r) => red(r.station_peak_pct));
    const stLo = rows.map((r) => (r.station_peak_pct && isNum(r.station_peak_pct.max) ? -r.station_peak_pct.max : null));
    const stHi = rows.map((r) => (r.station_peak_pct && isNum(r.station_peak_pct.min) ? -r.station_peak_pct.min : null));
    const mb = rows.map((r) => (r.match_rate_buyers ? r.match_rate_buyers.mean : null));
    const mbLo = rows.map((r) => (r.match_rate_buyers ? r.match_rate_buyers.min : null));
    const mbHi = rows.map((r) => (r.match_rate_buyers ? r.match_rate_buyers.max : null));
    const at = (a) => rows.find((r) => Math.abs(r.adoption - a) < 1e-9);
    const r3 = at(0.03);
    const r30 = at(0.3);
    const other = d.event_id && d.event_id !== evId;
    if (r3 && r30) {
      $('[data-role="ad-sub"]').textContent = L(`이용률 3%면 역 피크 −${pct(red(r3.station_peak_pct), 1)}, 30%면 −${pct(red(r30.station_peak_pct), 1)}`, `Station peak −${pct(red(r3.station_peak_pct), 1)} at 3%, −${pct(red(r30.station_peak_pct), 1)} at 30%`);
      $('[data-role="ad-take"]').innerHTML = L(`시범 규모인 이용률 3%(구매자 약 ${num(r3.buyers_people)}명)에서는 역 15분 최대 승차가 <strong>${pct(red(r3.station_peak_pct), 1)}</strong>, 30%에서는 <strong>${pct(red(r30.station_peak_pct), 1)}</strong> 줄어 효과가 이용률에 거의 비례해요. 동승 조 편성률(모의)은 구매자가 많을수록 올라 30%에서 ${pct(r30.match_rate_buyers && r30.match_rate_buyers.mean, 0)}예요.${other ? ' 선택한 행사의 곡선이 없어 기본 행사 곡선을 보여 줘요.' : ''}`,
        `At pilot scale (3%, about ${num(r3.buyers_people)} buyers) the station peak falls <strong>${pct(red(r3.station_peak_pct), 1)}</strong>; at 30%, <strong>${pct(red(r30.station_peak_pct), 1)}</strong>, almost in proportion. The simulated ride grouping rate rises with more buyers, to ${pct(r30.match_rate_buyers && r30.match_rate_buyers.mean, 0)} at 30%.${other ? ' No curve for the selected event, so the default event is shown.' : ''}`);
    }
    const draw = async (box, data, lo, hi, label) => {
      box.innerHTML = `<div class="cx-chart short"><canvas role="img" aria-label="${esc(L(`${label}, 이용률 1%에서 30%까지. 값은 아래 표에 있어요.`, `${label}, adoption 1% to 30%. Values in the table below.`))}"></canvas></div>`;
      if (!(await ensureLib('Chart')) || !box.isConnected) return;
      const c = lineChart(box.querySelector('canvas'), {
        labels, series: [{ label, data, color: col('--cx-c1'), points: true, width: 2.5 }], band: { lo, hi, color: col('--cx-c1'), label: L('시드 범위', 'Seed range') },
        yFmt: (v) => `${Math.round(v * 100)}%`, tipFmt: (v) => pct(v, 1), xTicks: 6,
      });
      c.$cx = 'ad';
      charts.push(c);
    };
    destroyAll(charts.filter((c) => c.$cx === 'ad'));
    charts.splice(0, charts.length, ...charts.filter((c) => c.$cx !== 'ad'));
    await draw($('[data-role="ad1"]'), st, stLo, stHi, L('역 15분 최대 승차 감소율', 'Cut in peak station boardings'));
    await draw($('[data-role="ad2"]'), mb, mbLo, mbHi, L('가상 구매자 동승 조 편성률', 'Ride grouping rate, simulated buyers'));
    $('[data-role="ad-tb"]').innerHTML = twin(L('표로 보기', 'Show as table'), table([
      { key: 'a', label: L('이용률', 'Adoption'), num: true, fmt: (v) => `${num(v * 100)}%` }, { key: 'b', label: L('구매자(명)', 'Buyers'), num: true, fmt: (v) => num(v) },
      { key: 's', label: L('역 피크 감소', 'Station peak cut'), num: true, fmt: (v, r) => `${pct(v, 1)} <span class="muted">(${pct(r.sl, 1)}~${pct(r.sh, 1)})</span>` },
      { key: 'x', label: L('출구 광장 감소', 'Plaza peak cut'), num: true, fmt: (v) => pct(v, 1) },
      { key: 'm', label: L('조 편성률(가상 구매자)', 'Grouping rate (simulated buyers)'), num: true, fmt: (v, r) => `${pct(v, 0)} <span class="muted">(${pct(r.ml, 0)}~${pct(r.mh, 0)})</span>` },
      { key: 'w', label: L('1인 절감', 'Saving'), num: true, fmt: (v) => esc(won(v)) },
    ], rows.map((r, i) => ({ a: r.adoption, b: r.buyers_people, s: st[i], sl: stLo[i], sh: stHi[i], x: red(r.anchor_peak_pct), m: mb[i], ml: mbLo[i], mh: mbHi[i], w: r.avg_saving_won && r.avg_saving_won.mean })), { label: L('이용률별 효과 표', 'Effect by adoption rate') }));
  }

  async function runSim() {
    const evId = sel.value || def.event;
    const n = Number($('[data-role="n"]').value) || 500;
    const btn = $('[data-role="run"]');
    btn.disabled = true;
    ['kpis', 'tl', 'bars'].forEach((k) => $(`[data-role="${k}"]`).classList.add('cx-stale'));
    try {
      simEnv = await getSim(ctx.area, evId, n, { compliance });
      ctx.note(simEnv);
      if (!el.isConnected) return;
      sim = simParts(simEnv.data);
      ['kpis', 'tl', 'bars'].forEach((k) => $(`[data-role="${k}"]`).classList.remove('cx-stale'));
      if (!sim) { $('[data-role="kpis"]').innerHTML = emptyHTML(L('시뮬레이션 결과 형식을 읽지 못했어요.', 'Could not read the simulation result.')); return; }
      $('[data-role="tl-src"]').innerHTML = srcs(src('sim', ['engine.simulate']), src('sample', ['events.json'], L('샘플 행사', 'Sample event')), viaChip(simEnv));
      drawKpis();
      await Promise.all([drawTimeline(), drawBars()]);
      const d = sim.delta;
      const st = isNum(d.station_peak_15min_pct) ? d.station_peak_15min_pct : null;
      const an = isNum(d.anchor_peak_pct) ? d.anchor_peak_pct : null;
      const ad = pct(adoptOf(), 0);
      $('[data-role="answer"]').innerHTML = L(
        `샘플 행사에서 관객의 ${ad}가 N차로 동선을 따르면 행사장 역 피크가 <strong>${st !== null ? pct(Math.abs(st), 1) : '—'}</strong>, 출구 광장 피크가 <strong>${an !== null ? pct(Math.abs(an), 1) : '—'}</strong> 줄어요. 효과는 이용률에 거의 비례해요(시뮬레이션).`,
        `If ${ad} of a sample event’s fans follow N-charo routes, the venue-station peak falls <strong>${st !== null ? pct(Math.abs(st), 1) : '—'}</strong> and the exit-plaza peak <strong>${an !== null ? pct(Math.abs(an), 1) : '—'}</strong>. The effect scales almost with adoption (simulation).`);
    } catch (err) {
      ['kpis', 'tl', 'bars'].forEach((k) => $(`[data-role="${k}"]`).classList.remove('cx-stale'));
      $('[data-role="kpis"]').innerHTML = errorHTML(err, { retry: false });
      $('[data-role="answer"]').textContent = L('시뮬레이션을 불러오지 못했어요.', 'Could not load the simulation.');
    } finally {
      btn.disabled = false;
    }
    await drawAdoption(evId);
    runBench(evId, n);
  }

  // ------------------------------------------------------------ bench
  let benchKey = '';
  async function runBench(evId, n) {
    const key = `${evId}|${n}`;
    if (key === benchKey) return;
    benchKey = key;
    const box = $('[data-role="bench"]');
    box.classList.add('cx-stale');
    let env;
    try {
      env = await getBench(ctx.area, evId, n);
      ctx.note(env);
    } catch (err) {
      box.classList.remove('cx-stale');
      box.innerHTML = errorHTML(err, { retry: false });
      return;
    }
    if (!el.isConnected || key !== benchKey) return;
    box.classList.remove('cx-stale');
    const bp = benchParts(env.data);
    if (!bp) { box.innerHTML = emptyHTML(L('벤치마크 결과가 없어요.', 'No benchmark results.')); return; }
    const same = bp.params && bp.params.event_id && bp.params.event_id !== evId;
    const nSeeds = (bp.params.seeds || []).length || 20;
    const bAdopt = isNum(bp.params.adoption) ? bp.params.adoption : 0.3;
    $('[data-role="bench-src"]').innerHTML = srcs(src('sim', ['engine.bench'], L(`이용률 ${pct(bAdopt, 0)}`, `${pct(bAdopt, 0)} adoption`)), viaChip(env));
    $('[data-role="bench-q"]').textContent = L(
      `같은 시뮬레이터·이용자·패키지에서 배정 방식만 바꿨어요. ${bp.title ? `「${bp.title}」, ` : ''}가상 관객 ${num(bp.params.n_users)}명, 이용률 ${pct(bAdopt, 0)}, 시드 ${num(nSeeds)}개. 점 = 평균, 선 = ±1 표준편차, 작은 점 = 시드별 값.${same ? ' 선택한 행사의 결과가 없어 기본 행사 결과를 보여 줘요.' : ''}${env.data && env.data.capped ? ' 서버 계산 한도로 시드 수를 줄였어요.' : ''}`,
      `Same simulator, users and packages; only the assignment changes. ${bp.title ? `“${bp.title}”, ` : ''}${num(bp.params.n_users)} virtual fans, ${pct(bAdopt, 0)} adoption, ${num(nSeeds)} seeds. Dot = mean, line = ±1 SD, small dots = each seed.${same ? ' No result for the selected event, so the default event is shown.' : ''}${env.data && env.data.capped ? ' Seeds were reduced by the server limit.' : ''}`);
    offs.splice(0).forEach((f) => f());
    const perSeed = (s, m) => bp.perSeed.map((r) => r[s] && r[s][m]).filter(isNum);
    const sc = scale();
    const g = bp.get('gfbr', 'ride_match_rate');
    const p = bp.get('independent_posthoc', 'ride_match_rate');
    const r = bp.get('realtime_pooling', 'ride_match_rate');
    let take = '';
    if (g && p && r && isNum(g.mean)) {
      const sp = STRATS.map((x) => bp.get(x.id, 'station_peak_15min')).filter((x) => x && isNum(x.mean)).map((x) => x.mean);
      const flat = sp.length === 3 && Math.max(...sp) - Math.min(...sp) < 1;
      take = L(`GFBR의 동승 조 편성률(모의, 전원 준수, <strong>${pct(g.mean, 1)}</strong>)은 사후 매칭(${pct(p.mean, 1)})의 ${num(g.mean / p.mean, 1)}배, 실시간 동승 호출(${pct(r.mean, 1)})의 ${num(g.mean / r.mean, 1)}배예요.${flat ? ' 역 15분 피크는 세 방식이 같아, 차이는 귀가 동승에서 나요.' : ''}`,
        `GFBR’s simulated ride grouping rate (all comply, <strong>${pct(g.mean, 1)}</strong>) is ${num(g.mean / p.mean, 1)}× post-hoc matching (${pct(p.mean, 1)}) and ${num(g.mean / r.mean, 1)}× live pooling (${pct(r.mean, 1)}).${flat ? ' The station peak is the same for all three; the difference is in the ride home.' : ''}`);
      $('[data-role="bench-sub"]').textContent = L(`GFBR 조 편성률(모의) ${pct(g.mean, 0)}, 실시간 동승 호출의 ${num(g.mean / r.mean, 1)}배 · 이용률 ${pct(bAdopt, 0)}`, `GFBR grouping (sim.) ${pct(g.mean, 0)}, ${num(g.mean / r.mean, 1)}× live pooling · ${pct(bAdopt, 0)} adoption`);
    }
    $('[data-role="bench-take"]').innerHTML = take;
    const strats = STRATS.filter((s) => bp.has(s.id));
    // party-level study (server #159): parties are never split; all-show vs 60% attendance + fare/detour recheck
    const ps = env.data && env.data.party_study && env.data.party_study.summary ? env.data.party_study : null;
    const psRate = (sc, id) => { const x = ps && ps.summary[sc] && ps.summary[sc][id] && ps.summary[sc][id].rate; return x && isNum(x.mean) ? x.mean : null; };
    const psRows = ps ? [
      { id: 'gfbr', name: 'GFBR (N차로)', en: 'GFBR (N-Chalo)' },
      { id: 'independent_posthoc', name: '사후 매칭', en: 'Post-hoc matching' },
      { id: 'realtime_pooling', name: '실시간 동승', en: 'Live pooling' },
    ].filter((r) => isNum(psRate('A', r.id))) : [];
    const psHtml = psRows.length ? `<div class="cx-card"><div class="cx-card-head" style="margin-bottom:8px"><div><h4>${esc(L('일행 단위 조 편성률', 'Ride grouping by party'))} <span class="cx-pill">${esc(ps.label || L('모의, 실측 아님', 'Simulated, not measured'))}</span></h4>
        <p class="cx-note">${esc(ps.unit || '')}${ps.params && ps.params.seeds ? esc(L(` · 시드 ${num(ps.params.seeds.length)}개 평균`, ` · mean of ${num(ps.params.seeds.length)} seeds`)) : ''}</p></div></div>
        ${table([
          { key: 'name', label: L('방식', 'Strategy'), fmt: (v) => `<span class="nw">${esc(v)}</span>` },
          { key: 'a', label: L('전원 출석', 'All show up'), num: true },
          { key: 'b', label: L('출석 60% + 호출료·우회 재검사', '60% attendance + fare/detour recheck'), num: true },
        ], psRows.map((r) => ({ name: L(r.name, r.en), gfbr: r.id === 'gfbr', a: isNum(psRate('A', r.id)) ? pct(psRate('A', r.id), 1) : '—', b: isNum(psRate('B_recheck', r.id)) ? pct(psRate('B_recheck', r.id), 1) : '—' })), { emph: (row) => row.gfbr, label: L('일행 단위 조 편성률 표', 'Party-level grouping rate table') })}
        ${Array.isArray(ps.assumptions) && ps.assumptions.length ? twin(L('가정과 읽는 법', 'Assumptions and how to read'), `<ul class="cx-list-plain">${ps.assumptions.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`) : ''}
        ${srcs(src('sim', ['engine.bench', 'data/scores/gfbr_benchmark.json'], L('party_study: 모의, 가정은 위 목록', 'party_study: simulated, assumptions listed above')))}</div>` : '';
    if (psRows.length && isNum(psRate('A', 'gfbr')) && isNum(psRate('B_recheck', 'gfbr'))) {
      $('[data-role="bench-take"]').innerHTML += ` ${L(`일행 단위로 다시 세면 GFBR는 전원 출석 <strong>${pct(psRate('A', 'gfbr'), 0)}</strong>, 출석 60%에 호출료·우회를 다시 검사하면 <strong>${pct(psRate('B_recheck', 'gfbr'), 0)}</strong>예요(모의, 실측 아님).`, `Counted by party, GFBR is <strong>${pct(psRate('A', 'gfbr'), 0)}</strong> if everyone shows up and <strong>${pct(psRate('B_recheck', 'gfbr'), 0)}</strong> at 60% attendance with the fare/detour recheck (simulated, not measured).`)}`;
    }
    box.innerHTML = `<div class="cx-trio">${METRICS.map((m) => `<section class="cx-card" aria-label="${esc(m.label)}">
        <div class="cx-card-head" style="margin-bottom:8px"><div><h4>${esc(m.label)}</h4><p class="cx-note">${esc(m.better === 'high' ? L('높을수록 좋음', 'Higher is better') : L('낮을수록 좋음', 'Lower is better'))}${m.agents ? ` · ${esc(L('에이전트', 'agents'))}` : ''}</p></div></div>
        <div class="cx-svgbox" data-m="${m.id}"></div></section>`).join('')}</div>
      ${psHtml}
      <div><p class="cx-sub-h">${esc(L(`평균 ± 표준편차 (시드 ${num(nSeeds)}개)`, `Mean ± SD (${num(nSeeds)} seeds)`))}</p>${table(
        [{ key: 'label', label: L('방식', 'Strategy'), fmt: (v) => `<span class="nw">${esc(v)}</span>` }, ...METRICS.filter((m) => m.id !== 'compute_ms').map((m) => ({ key: m.id, label: m.short, num: true, fmt: (v) => v }))],
        strats.map((s) => {
          const row = { label: sShort(s), gfbr: s.id === 'gfbr' };
          for (const m of METRICS) { const x = bp.get(s.id, m.id); row[m.id] = x && isNum(x.mean) ? `${esc(m.fmt(x.mean))}${isNum(x.sd) ? ` <span class="muted">±${esc(m.fmt(x.sd).replace(/[원%ms]+$/, ''))}</span>` : ''}` : '—'; }
          return row;
        }), { emph: (row) => row.gfbr, label: L('벤치마크 평균과 표준편차 표', 'Benchmark mean and SD') })}</div>
      <div><p class="cx-sub-h">${esc(L('기준선이 현실적인가', 'Is the baseline realistic?'))}</p>
        ${bp.sanity ? `<p class="cx-take">${esc(bp.sanity.verdict || (bp.sanity.pilot && bp.sanity.pilot.source) || '')}</p>` : emptyHTML(L('검증 정보가 없어요.', 'No check available.'))}
        ${srcs(src('real', ['일본 2019 택시 동승 실증'], 'concept-package.md §6-3'))}
        ${bp.notes.length ? twin(L('계산 메모', 'Calculation notes'), `<ul class="cx-list-plain">${bp.notes.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`) : ''}
        ${Object.keys(bp.desc).length ? twin(L('세 방식 정의', 'The three strategies'), `<dl class="cx-dl">${STRATS.map((s) => `<dt>${esc(sLabel(s))}</dt><dd>${esc(bp.desc[s.id] || '')}</dd>`).join('')}</dl>`) : ''}</div>`;
    for (const m of METRICS) {
      const holder = box.querySelector(`[data-m="${m.id}"]`);
      const rows = strats.map((s) => {
        const x = bp.get(s.id, m.id) || {};
        const isG = s.id === 'gfbr';
        return { label: sShort(s), value: x.mean, lo: isNum(x.sd) ? x.mean - x.sd : null, hi: isNum(x.sd) ? x.mean + x.sd : null, points: perSeed(s.id, m.id), color: isG ? 'var(--cx-c1)' : 'var(--cx-c2)', emph: isG,
          tip: `${sLabel(s)}\n${m.fmt(x.mean)}${isNum(x.sd) ? ` ± ${m.fmt(x.sd)}` : ''}${isNum(x.min) ? `\n${L('시드 범위', 'Seed range')} ${m.fmt(x.min)} ~ ${m.fmt(x.max)}` : ''}${m.agents && sc ? `\n(×${num(sc)} ≈ ${num(Math.round(x.mean * sc))}${L('명', ' people')})` : ''}` };
      });
      const vals = rows.flatMap((rr) => [rr.lo, rr.hi, ...rr.points]).filter(isNum);
      const lo = Math.min(...vals);
      const hi = Math.max(...vals);
      const zero = m.unit === 'rate' || m.id === 'avg_saving_won' || m.id === 'compute_ms';
      offs.push(fitSvg(holder, (w) => dotWhisker(rows, { min: zero ? 0 : lo - (hi - lo) * 0.25, max: hi + (hi - lo) * 0.15 || 1, fmt: m.fmt, labelW: 84, valueW: 64, rowH: 32, width: w, label: m.label })));
    }
  }

  $('[data-role="run"]').addEventListener('click', runSim);
  // compliance is an explicit assumption: switching it recomputes the scenario
  segOffs.push(onSeg($('[data-role="comp"]'), (v) => { compliance = Number(v); runSim(); }));
  segOffs.push(onSeg($('[data-role="series"]'), (v) => { series = v; if (sim) drawTimeline(); }));
  sel.addEventListener('change', runSim);
  $('[data-role="n"]').addEventListener('change', runSim);
  $('[data-role="kpi-note"]').addEventListener('click', (e) => {
    if (!e.target.closest('[data-role="to-adoption"]')) return;
    const d = el.querySelector('[data-fold="adoption"]');
    if (!d) return;
    d.open = true;
    const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    d.scrollIntoView({ block: 'start', behavior: reduce ? 'auto' : 'smooth' });
    d.querySelector('summary').focus({ preventScroll: true });
  });

  await runSim();
  return () => { destroyAll(charts); offs.splice(0).forEach((f) => f()); segOffs.forEach((f) => f()); el.removeEventListener('toggle', onToggle, true); };
}
