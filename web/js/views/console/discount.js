// 혼잡 분산 > 역(逆)혼잡 할인. GET /api/externality?area=&event_id=
// KPI row leads with the comparison the data supports (budget for the same social cost: Pigouvian vs the current
// heuristic discount), then the budget to hit the station-peak target, the external cost one person adds, and what
// the current discount costs as is. Primary chart: the budget each method needs for the same social cost (the
// comparison the data supports). Folds: minimum budget by target, the stop × 15-min heatmap, the as-is case, every
// method compared, assumptions.
import { esc, num, pct, won, wonShort, wonParts, isNum, isEn, L, hm, kpi, kpis, skelKpis, delta, src, srcs, viaChip, table, twin, skel, emptyHTML, errorHTML, ensureLib, loader, rovingGrid, viewHead, fold, folds, seg, onSeg } from './shared.js';
import { lineChart, barChart, destroyAll } from '../../charts.js';
import { AREA_DEFAULTS, getEvents, getExternality, extParts } from './data.js';

const MEC_T = [0, 1000, 5000, 10000]; // 원: 0 / <1천 / 1천~5천 / 5천~1만 / 1만 이상
const DSC_T = [0, 1000, 2500, 4000];
const tier = (v, th) => (!isNum(v) || v <= th[0] ? 0 : v < th[1] ? 1 : v < th[2] ? 2 : v < th[3] ? 3 : 4);

export async function mount(el, ctx) {
  const charts = [];
  const sameCharts = [];
  const segOffs = [];
  const def = AREA_DEFAULTS[ctx.area] || AREA_DEFAULTS.jamsil;
  const KIND = { station: L('역', 'Station'), anchor: L('출구 광장', 'Exit plaza'), alley: L('골목', 'Alley') };
  const METHODS = [
    { id: 'pigouvian', label: L('피구형 (한계 외부비용 기반)', 'Pigouvian (marginal external cost)'), short: L('피구형', 'Pigouvian'), color: '--cx-c1' },
    { id: 'pigouvian_cap5000', label: L('피구형, 상한 5,000원', 'Pigouvian, ₩5,000 cap'), short: L('피구형 상한 5천원', 'Pigouvian cap'), color: '--cx-c1', dash: [5, 4] },
    { id: 'heuristic', label: L('현행 동적 할인 (휴리스틱)', 'Current dynamic discount (heuristic)'), short: L('현행 동적 할인', 'Current discount'), color: '--cx-c2' },
    { id: 'flat', label: L('정액 (모두 같은 금액)', 'Flat (same amount for all)'), short: L('정액', 'Flat'), color: '--cx-c2', dash: [2, 3] },
  ];
  const mName = (id) => (METHODS.find((m) => m.id === id) || { short: id }).short;
  let scenario = 'nchalo';
  let metric = 'mec';
  let xp = null;
  let envX = null;

  el.innerHTML = `
    ${viewHead(L('역혼잡 할인', 'Off-peak discount'))}
    <div class="cx-bar" role="group" aria-label="${esc(L('조건', 'Settings'))}">
      <label class="cx-field">${esc(L('행사', 'Event'))}<select class="cx-select" data-role="ev"><option>${esc(L('불러오는 중…', 'Loading…'))}</option></select></label>
    </div>
    <div data-role="kpis">${skelKpis(4)}</div>
    <p class="cx-kpi-note" data-role="kpi-note" hidden></p>
    <section class="cx-card" aria-labelledby="dc-same-h">
      <div class="cx-card-head"><div><h3 id="dc-same-h">${esc(L('같은 사회적 비용에 드는 할인 예산', 'Discount budget for the same social cost'))}</h3><p class="cx-take" data-role="same-take"></p></div></div>
      <div class="cx-keys"><span><i class="sq" style="--k:var(--cx-c1)"></i>${esc(L('피구형 (덜어 준 외부비용만큼 돌려줌)', 'Pigouvian (refunds the external cost removed)'))}</span><span><i class="sq" style="--k:var(--cx-c2)"></i>${esc(L('현행 동적 할인 · 정액', 'Current dynamic discount · flat'))}</span></div>
      <div data-role="same">${skel(240)}</div>
      <div class="cx-card-foot"><span class="cx-note" data-role="same-note"></span><span data-role="same-src"></span></div>
    </section>
    ${folds([
      fold({ title: L('목표별 최소 할인 예산', 'Minimum discount budget by target'), subRole: 'bc-sub', body: `
        <p class="cx-take" data-role="bc-take"></p>
        <div class="cx-keys" data-role="bc-keys"></div>
        <div data-role="bc">${skel(300)}</div>
        <div class="cx-card-foot"><span class="cx-note">${esc(L('가로 = 행사장 역 15분 최대 승차를 줄이는 목표, 세로 = 그 목표를 맞추는 최소 할인 총액(격자 탐색)', 'x = target cut in peak 15-min venue-station boardings, y = smallest total discount that meets it (grid search)'))}</span><span data-role="bc-src"></span></div>` }),
      fold({ title: L('거점 × 15분 외부비용', 'External cost by stop × 15 min'), subRole: 'hm-sub', sub: '', body: `
        <div style="display:flex;flex-wrap:wrap;gap:12px 16px;align-items:flex-end">
          <div class="cx-field"><span id="dc-sc-lb">${esc(L('혼잡 상태', 'Crowding state'))}</span>${seg({ role: 'sc', labelledby: 'dc-sc-lb', options: [['baseline', L('기존 (패키지 없음)', 'Today (no package)')], ['nchalo', L('N차로 판매 후', 'After N-charo sales')]], value: scenario })}</div>
          <div class="cx-field"><span id="dc-mt-lb">${esc(L('칸에 표시', 'Cells show'))}</span>${seg({ role: 'mt', labelledby: 'dc-mt-lb', options: [['mec', L('한 명 더 올 때 남이 겪는 비용', 'Cost one more person adds')], ['discount', L('그 시각에 빠지면 받는 할인', 'Discount for leaving that slot')]], value: metric })}</div>
        </div>
        <p class="cx-take" data-role="hm-take"></p>
        <div data-role="hm">${skel(300)}</div>
        <p class="cx-note" data-role="hm-note"></p>
        <div data-role="hm-src"></div>` }),
      fold({ title: L('현행 할인을 그대로 주면', 'If the current discount is paid as is'), subRole: 'asis-sub', sub: '', body: '<div class="cx-stack" data-role="asis"></div>' }),
      fold({ title: L('방식별 예산·사회적 비용 비교', 'Budget and social cost by method'), sub: esc(L('같은 사회적 비용 · 역 피크 목표 · 사회적 비용 최소', 'Same social cost · station-peak target · lowest social cost')), body: '<div class="cx-stack" data-role="cmp"></div>' }),
      fold({ title: L('가정', 'Assumptions'), subRole: 'as-sub', sub: esc(L('시간가치 · 수용률 · 좌석 수', 'Value of time · uptake · seats')), body: '<div data-role="assume"></div>' }),
    ])}`;
  const $ = (s) => el.querySelector(s);
  const cs = getComputedStyle(el);
  const col = (n) => cs.getPropertyValue(n).trim();

  const evEnv = await getEvents(ctx.area).catch(() => null);
  const events = (evEnv && Array.isArray(evEnv.data) ? evEnv.data : []).filter((e) => !e.is_demo); // 시연 행사(demo-MMDD)는 엔진이 몰라 simulate 400·externality 404
  const sel = $('[data-role="ev"]');
  sel.innerHTML = events.length ? events.map((e) => `<option value="${esc(e.id)}"${e.id === def.event ? ' selected' : ''}>${esc(e.title)} · ${esc((e.start || '').slice(5, 10))}</option>`).join('') : `<option value="${esc(def.event)}">${esc(def.event)}</option>`;
  if (!el.isConnected) return () => {};

  const wonKpi = (n) => { const p = wonParts(n); return { value: esc(p.v), unit: p.u }; };
  const evSim = () => src('sim', ['engine.externality', 'engine.simulate']) + src('assumed', [], L('시간가치 12,000원/시간, 수용률(고베 설문 참고 가정), 좌석 수', 'Value of time ₩12,000/h, uptake (assumed from a Kobe survey), seats')) + viaChip(envX);

  // ------------------------------------------------------------ KPI row
  function drawKpis() {
    const b = xp.budget || {};
    const same = b.same_social_cost;
    const sp = same && same.pigouvian;
    const sh = same && same.heuristic;
    const prim = b.primary;
    const ref = xp.reference || {};
    const asIs = b.heuristic_as_is;
    const k = [];
    let have = 0;
    const none = (label) => kpi({ label, value: '—', base: L('이 행사는 예산 비교가 아직 없어요', 'No budget comparison for this event yet') });
    if (sp && sh && isNum(sp.budget_won) && isNum(sh.budget_won) && sh.budget_won > 0) {
      have += 1;
      const r = sp.budget_won / sh.budget_won;
      k.push(kpi({ label: L('같은 사회적 비용에 드는 할인 예산', 'Budget for the same social cost'), key: true, value: num(r * 100), unit: '%',
        delta: { text: L(`▼ ${num((1 - r) * 100)}% 절감`, `▼ ${num((1 - r) * 100)}% less`), tone: 'good' },
        base: L(`피구형 ${wonShort(sp.budget_won)} vs 현행 ${wonShort(sh.budget_won)} · 사회적 비용 ${wonShort(same.target_social_cost_won)} 기준`, `Pigouvian ${wonShort(sp.budget_won)} vs current ${wonShort(sh.budget_won)} · at ${wonShort(same.target_social_cost_won)} social cost`), ev: evSim() }));
    } else k.push(none(L('같은 사회적 비용에 드는 할인 예산', 'Budget for the same social cost')));
    if (prim && prim.heuristic && isNum(prim.heuristic.budget_won)) {
      have += 1;
      const pg = prim.pigouvian && isNum(prim.pigouvian.budget_won) ? prim.pigouvian : null;
      const w = wonKpi(prim.heuristic.budget_won);
      k.push(kpi({ label: L(`역 피크 ${pct(prim.target_reduction_pct, 1)} 감소에 드는 현행 할인`, `Current discount to cut the station peak ${pct(prim.target_reduction_pct, 1)}`), ...w,
        base: L(`목표 = 이용률 30% 시나리오의 감소폭 · 정액 ${wonShort(prim.flat && prim.flat.budget_won)}${pg ? ` · 피구형 ${wonShort(pg.budget_won)}` : ''}`, `Target = the 30%-adoption scenario’s cut · flat ${wonShort(prim.flat && prim.flat.budget_won)}${pg ? ` · Pigouvian ${wonShort(pg.budget_won)}` : ''}`), ev: evSim() }));
    } else k.push(none(L('역 피크 목표에 드는 현행 할인', 'Current discount for the station-peak target')));
    if (ref.baseline && isNum(ref.baseline.E_ref_won)) {
      have += 1;
      const nE = ref.nchalo && isNum(ref.nchalo.E_ref_won) ? ref.nchalo.E_ref_won : null;
      const w = isEn() ? { value: `₩${num(ref.baseline.E_ref_won)}`, unit: '' } : { value: num(ref.baseline.E_ref_won), unit: '원' };
      k.push(kpi({ label: L('기본 동선 1명이 끼치는 비용', 'Cost one default-route person adds'), ...w,
        delta: isNum(nE) ? delta(ref.baseline.E_ref_won, nE, { lowerIsBetter: true }) : null,
        base: isNum(nE) ? L(`N차로 판매 후 ${won(nE)} · 이용률 30%`, `After N-charo sales ${won(nE)} · 30% adoption`) : L('종료 직후 광장 → 행사장 역', 'Plaza → venue station right after the end'), ev: evSim() }));
    } else k.push(kpi({ label: L('기본 동선 1명이 끼치는 비용', 'Cost one default-route person adds'), value: '—', base: L('자료 없음', 'No data') }));
    if (asIs && isNum(asIs.budget_won)) {
      have += 1;
      const base0 = (b.baseline_no_shift && b.baseline_no_shift.social_cost_won) || (ref.baseline && ref.baseline.social_cost_total_won);
      const d = isNum(base0) && isNum(asIs.social_cost_won) ? delta(base0, asIs.social_cost_won, { lowerIsBetter: true }) : null;
      k.push(kpi({ label: L('현행 할인을 그대로 줄 때 예산', 'Current discount paid as is: budget'), ...wonKpi(asIs.budget_won),
        base: L(`1인 ${won(asIs.budget_per_shifter_won)} · ${pct(asIs.shift_share, 0)}가 골목으로 이동`, `${won(asIs.budget_per_shifter_won)} per person · ${pct(asIs.shift_share, 0)} move to alleys`)
          + (d ? ` · ${L('사회적 비용', 'social cost')} <span class="cx-delta ${d.tone}">${esc(d.text)}</span>` : ''), ev: evSim() }));
    } else k.push(none(L('현행 할인을 그대로 줄 때 예산', 'Current discount paid as is: budget')));
    $('[data-role="kpis"]').innerHTML = have ? kpis(k) : emptyHTML(L('이 행사는 예산 비교가 아직 없어요. 아래 외부비용 표는 볼 수 있어요.', 'No budget comparison for this event yet. The external-cost table below is available.'));
    const note = $('[data-role="kpi-note"]');
    if (prim && prim.heuristic && !(prim.pigouvian && isNum(prim.pigouvian.budget_won))) {
      note.hidden = false;
      note.textContent = L(`피구형 할인은 격자 탐색 범위 안에서 역 피크 ${pct(prim.target_reduction_pct, 1)} 감소 목표에 닿지 못해요. 덜어 준 외부비용만큼만 돌려주기 때문이에요. 같은 사회적 비용 기준으로는 비교할 수 있어요.`,
        `Within the grid search, the Pigouvian discount never reaches the ${pct(prim.target_reduction_pct, 1)} station-peak target, because it refunds only the external cost a person removes. It can be compared at the same social cost.`);
    } else note.hidden = true;
  }

  // ------------------------------------------------------------ heatmap (a real table used as a data grid)
  let offGrid = () => {};
  const kWon = (v) => (!isNum(v) || v <= 0 ? '' : v >= 9950 ? `${(v / 1000).toFixed(0)}` : `${(v / 1000).toFixed(1)}`);
  function drawHeat() {
    const box = $('[data-role="hm"]');
    offGrid();
    const rows = xp.table.filter((r) => (r.scenario || 'nchalo') === scenario);
    if (!rows.length) { box.innerHTML = emptyHTML(L('이 상태의 표가 없어요.', 'No table for this state.')); return; }
    const slots = [...new Set(rows.map((r) => r.slot_start))].sort();
    const order = { station: 0, anchor: 1, alley: 2 };
    const stops = [...new Map(rows.map((r) => [r.stop_ref, { ref: r.stop_ref, kind: r.kind, name: r.name }])).values()]
      .sort((a, b) => (order[a.kind] ?? 3) - (order[b.kind] ?? 3) || a.name.localeCompare(b.name, 'ko'));
    const key = new Map(rows.map((r) => [`${r.stop_ref}|${r.slot_start}`, r]));
    const th = metric === 'mec' ? MEC_T : DSC_T;
    const field = metric === 'mec' ? 'mec_won' : 'discount_won';
    const label = metric === 'mec' ? L('한 명 더 올 때 남이 겪는 비용', 'Cost one more person adds') : L('그 시각에 빠지면 받는 할인', 'Discount for leaving that slot');
    let hot = null;
    for (const r of rows) if (!hot || (r[field] || 0) > (hot[field] || 0)) hot = r;
    const head = `<tr><th scope="col" class="corner">${esc(L('거점', 'Stop'))} <span class="muted">(${esc(L('천원', '₩1,000'))})</span></th>${slots.map((s) => { const t = hm(s); const isH = t.endsWith(':00'); return `<th scope="col" class="ch${isH ? ' hour' : ''}"><span aria-hidden="true">${isH ? `${t.slice(0, 2)}${esc(L('시', 'h'))}` : t.slice(3)}</span><span class="sr-only">${t}</span></th>`; }).join('')}</tr>`;
    const body = stops.map((st, ri) => `<tr><th scope="row" class="rh"><b>${esc(st.name)}</b><span>${esc(KIND[st.kind] || st.kind)}</span></th>${slots.map((s, ci) => {
      const r = key.get(`${st.ref}|${s}`);
      if (!r) return `<td class="c empty" data-r="${ri}" data-c="${ci}" aria-label="${esc(`${st.name} ${hm(s)} ${L('자료 없음', 'no data')}`)}"></td>`;
      const v = r[field];
      const load = isNum(r.load) ? ` · ${L('부하', 'load')} ${pct(r.load, 0)}` : '';
      const extra = r.kind === 'station'
        ? L(`\n도착 ${num(r.arrivals)}명 · 평소 ${num(r.background)}명 · 처리 ${num(r.capacity)}명/15분${isNum(r.queue_avg) ? `\n평균 줄 ${num(r.queue_avg)}명 · 대기 ${num(r.wait_min, 1)}분` : ''}`,
          `\nArrivals ${num(r.arrivals)} · usual ${num(r.background)} · capacity ${num(r.capacity)}/15 min${isNum(r.queue_avg) ? `\nAvg queue ${num(r.queue_avg)} · wait ${num(r.wait_min, 1)} min` : ''}`)
        : L(`\n머무는 인원 ${num(r.present_avg)}명${isNum(r.background_avg) ? ` + 평소 ${num(r.background_avg)}명` : ''} · 정원 ${num(r.capacity)}명`, `\nPresent ${num(r.present_avg)}${isNum(r.background_avg) ? ` + usual ${num(r.background_avg)}` : ''} · capacity ${num(r.capacity)}`);
      const tip = `${won(v)}\n${st.name} ${hm(r.slot_start)}~${hm(r.slot_end)}${load}${extra}\n${metric === 'mec' ? `${L('이 시각에 빠지면 할인', 'Discount for leaving')} ${won(r.discount_won)}` : `${L('한 명 더 올 때 남이 겪는 비용', 'Cost one more person adds')} ${won(r.mec_won)}`}`;
      return `<td class="c" data-r="${ri}" data-c="${ci}" data-t="${tier(v, th)}"${r === hot ? ' data-hot' : ''} data-tip="${esc(tip)}" data-tip-strong aria-label="${esc(`${st.name} ${hm(r.slot_start)}, ${label} ${won(v)}`)}">${kWon(v)}</td>`;
    }).join('')}</tr>`).join('');
    const lg = metric === 'mec'
      ? ['0', L('1천원 미만', '< ₩1k'), L('1천~5천원', '₩1k–5k'), L('5천~1만원', '₩5k–10k'), L('1만원 이상', '≥ ₩10k')]
      : ['0', L('1천원 미만', '< ₩1k'), L('1천~2.5천원', '₩1k–2.5k'), L('2.5천~4천원', '₩2.5k–4k'), L('4천원 이상', '≥ ₩4k')];
    const busiest = hot && hot[field] > 0 ? `${hot.name} ${hm(hot.slot_start)}~${hm(hot.slot_end)} (${won(hot[field])})` : '';
    const take = metric === 'mec'
      ? (busiest ? L(`가장 비싼 칸은 ${busiest}이에요. 행사 직후 역에 비용이 몰리고, 골목은 거의 0원이에요.`, `The costliest cell is ${busiest}. Costs pile up at the station right after the show; alleys are near zero.`) : L('이 상태에서는 외부비용이 거의 없어요.', 'Almost no external cost in this state.'))
      : (busiest ? L(`할인이 가장 큰 칸은 ${busiest}이에요. 역이 붐비는 시각에 골목에 머무는 사람이 가장 많이 돌려받아요.`, `The largest discount is ${busiest}. People who stay in alleys while the station is busy get the most back.`) : L('이 상태에서는 할인이 거의 없어요.', 'Almost no discount in this state.'));
    $('[data-role="hm-take"]').textContent = take;
    $('[data-role="hm-sub"]').textContent = busiest ? L(`가장 비싼 칸 ${busiest}`, `Costliest cell ${busiest}`) : L('역·광장·골목의 15분 단위 비용', 'Cost per 15 min at stations, plazas and alleys');
    box.innerHTML = `<div class="cx-heat-legend" style="margin:12px 0 10px"><span>${esc(L('칸 숫자 = 천원', 'Cell = ₩1,000'))}</span>${lg.map((l, i) => `<span><i data-t="${i}"></i>${esc(l)}</span>`).join('')}</div>
      <div class="cx-heat-wrap"><table class="cx-heat" role="grid" style="--cols:${slots.length}" aria-label="${esc(L(`${label}, 거점별 15분 슬롯, 단위 천원. 방향키로 칸을 옮길 수 있어요.`, `${label} by stop and 15-minute slot, in ₩1,000. Use arrow keys to move between cells.`))}"><thead>${head}</thead><tbody>${body}</tbody></table></div>
      <p class="cx-note" style="margin-top:8px">${esc(L('표 안에서 방향키로 칸을 옮기면 자세한 값이 보여요.', 'Move between cells with the arrow keys to see the details.'))}</p>
      ${twin(L('값이 있는 칸만 목록으로 보기', 'List the cells that have a value'), table([
        { key: 'name', label: L('거점', 'Stop') }, { key: 'kind', label: L('구분', 'Type'), fmt: (v) => esc(KIND[v] || v) }, { key: 'slot_start', label: L('시각', 'Time'), fmt: (v, r) => `<span class="nw">${hm(v)}~${hm(r.slot_end)}</span>` },
        { key: 'load', label: L('부하', 'Load'), num: true, fmt: (v) => pct(v, 0) }, { key: 'mec_won', label: L('한계 외부비용', 'Marginal external cost'), num: true, fmt: (v) => esc(won(v)) }, { key: 'discount_won', label: L('할인', 'Discount'), num: true, fmt: (v) => esc(won(v)) },
      ], rows.filter((r) => (r.mec_won || 0) > 0 || (r.discount_won || 0) > 0).sort((a, b) => (b[field] || 0) - (a[field] || 0)), { max: 120, label: L('외부비용 목록', 'External cost list') }))}`;
    offGrid = rovingGrid(box.querySelector('table.cx-heat'));
    $('[data-role="hm-note"]').textContent = metric === 'mec'
      ? L('한 사람이 그 거점·시각에 더 왔을 때 다른 사람들이 더 겪는 대기·혼잡을 원으로 환산한 값이에요(시간가치 12,000원/시간 가정).', 'Extra waiting and crowding one more person causes others at that stop and time, in won (value of time ₩12,000/h assumed).')
      : L('할인 = min(0.5 × (기본 동선의 외부비용 − 이 거점·시각 이후의 외부비용), 5,000원)', 'Discount = min(0.5 × (external cost of the default route − external cost from this stop and time), ₩5,000)');
  }

  // ------------------------------------------------------------ primary: budget for the same social cost
  async function drawSame() {
    const box = $('[data-role="same"]');
    destroyAll(sameCharts);
    const same = (xp.budget || {}).same_social_cost;
    const ids = [['pigouvian', L('피구형', 'Pigouvian'), '--cx-c1'], ['pigouvian_default', L('피구형 기본값', 'Pigouvian default'), '--cx-c1'], ['heuristic', L('현행 동적 할인', 'Current discount'), '--cx-c2'], ['flat', L('정액', 'Flat'), '--cx-c2']];
    const rows = same ? ids.filter(([id]) => same[id] && isNum(same[id].budget_won)).map(([id, lb, c]) => ({ id, lb, c, ...same[id] })) : [];
    if (!rows.length) {
      box.innerHTML = emptyHTML(L('이 행사는 예산 비교가 아직 없어요. 아래 외부비용 표는 볼 수 있어요.', 'No budget comparison for this event yet. The external-cost table below is available.'));
      $('[data-role="same-take"]').textContent = '';
      $('[data-role="same-note"]').textContent = '';
      return;
    }
    const g = rows.find((r) => r.id === 'pigouvian');
    const h = rows.find((r) => r.id === 'heuristic');
    $('[data-role="same-take"]').innerHTML = g && h && h.budget_won > 0
      ? L(`사회적 비용을 ${esc(wonShort(same.target_social_cost_won))}로 맞출 때 피구형은 <strong>${esc(wonShort(g.budget_won))}</strong>, 현행 할인은 ${esc(wonShort(h.budget_won))}이 들어요. 현행의 <strong>${pct(g.budget_won / h.budget_won, 0)}</strong>예요.`,
        `To reach a social cost of ${esc(wonShort(same.target_social_cost_won))}, Pigouvian needs <strong>${esc(wonShort(g.budget_won))}</strong> and the current discount ${esc(wonShort(h.budget_won))}: <strong>${pct(g.budget_won / h.budget_won, 0)}</strong> of it.`)
      : '';
    $('[data-role="same-note"]').textContent = L('사회적 비용 = 역 줄 대기 + 출구 광장 + 골목 혼잡 비용의 합. 이용률 100% 공통 난수 시뮬레이션, 격자 탐색 중 최소 예산.', 'Social cost = station queueing + exit plaza + alley crowding. Common-random-number simulation at full adoption; smallest budget in the grid search.');
    $('[data-role="same-src"]').innerHTML = srcs(evSim());
    box.innerHTML = `<div class="cx-chart short"><canvas role="img" aria-label="${esc(L(`같은 사회적 비용에 드는 할인 예산, 방식 ${rows.length}개. 값은 아래 표에 있어요.`, `Discount budget for the same social cost, ${rows.length} methods. Values in the table below.`))}"></canvas></div>`
      + twin(L('표로 보기', 'Show as table'), table([
        { key: 'lb', label: L('방식', 'Method'), fmt: (v) => `<span class="nw">${esc(v)}</span>` },
        { key: 'budget_won', label: L('예산', 'Budget'), num: true, fmt: (v) => esc(wonShort(v)) },
        { key: 'budget_per_shifter_won', label: L('1인', 'Per person'), num: true, fmt: (v) => esc(won(v)) },
        { key: 'shift_share', label: L('옮긴 비율', 'Moved'), num: true, fmt: (v) => pct(v, 0) },
        { key: 'social_cost_won', label: L('사회적 비용', 'Social cost'), num: true, fmt: (v) => esc(wonShort(v)) },
      ], rows, { emph: (r) => r.id === 'pigouvian', label: L('같은 사회적 비용 비교 표', 'Same social cost table') }));
    if (!(await ensureLib('Chart')) || !box.isConnected) return;
    sameCharts.push(barChart(box.querySelector('canvas'), {
      labels: rows.map((r) => r.lb), horizontal: true,
      series: [{ label: L('할인 예산', 'Discount budget'), data: rows.map((r) => r.budget_won), color: rows.map((r) => col(r.c)) }],
      yFmt: (v) => (isEn() ? wonShort(v) : v >= 1e8 ? `${num(v / 1e8, 1)}억` : `${num(v / 1e4)}만`), tipFmt: (v) => wonShort(v),
    }));
  }

  // ------------------------------------------------------------ budget curve
  async function drawCurve() {
    const box = $('[data-role="bc"]');
    destroyAll(charts);
    const b = xp.budget || {};
    const targets = Array.isArray(b.targets) ? [...b.targets].sort((x, y) => x.target_reduction_pct - y.target_reduction_pct) : [];
    if (!targets.length) {
      box.innerHTML = emptyHTML(L('이 행사는 예산 비교 결과가 아직 없어요.', 'No budget comparison for this event yet.'));
      $('[data-role="bc-keys"]').innerHTML = '';
      $('[data-role="bc-take"]').textContent = '';
      $('[data-role="bc-sub"]').textContent = L('이 행사는 계산이 아직 없어요', 'Not computed for this event yet');
      return;
    }
    const labels = targets.map((t) => `−${(t.target_reduction_pct * 100).toFixed(0)}%`);
    const val = (t, id) => (t[id] && isNum(t[id].budget_won) ? t[id].budget_won : null);
    const methods = METHODS.filter((m) => targets.some((t) => isNum(val(t, m.id))));
    const missing = METHODS.filter((m) => !methods.includes(m));
    $('[data-role="bc-keys"]').innerHTML = methods.map((m) => `<span><i${m.dash ? ' class="dash"' : ''} style="--k:var(${m.color})"></i>${esc(m.label)}</span>`).join('');
    const wins = targets.filter((t) => isNum(t.ratio_pigouvian_vs_heuristic) && t.ratio_pigouvian_vs_heuristic < 1);
    const flatWins = targets.filter((t) => isNum(t.ratio_flat_vs_heuristic) && t.ratio_flat_vs_heuristic < 1);
    let take;
    if (methods.some((m) => m.id === 'pigouvian')) {
      take = L(`목표 ${num(targets.length)}단계 중 ${num(wins.length)}단계에서 피구형이 현행 할인보다 예산이 적게 들어요${wins.length ? `(최대 ${num((1 - Math.min(...wins.map((t) => t.ratio_pigouvian_vs_heuristic))) * 100)}% 절감)` : ''}.`,
        `Pigouvian needs less budget than the current discount at ${num(wins.length)} of ${num(targets.length)} targets${wins.length ? ` (up to ${num((1 - Math.min(...wins.map((t) => t.ratio_pigouvian_vs_heuristic))) * 100)}% less)` : ''}.`);
    } else {
      take = L(`이 행사에서는 피구형이 어떤 역 피크 목표에도 닿지 못해 현행 할인과 정액만 비교해요. 정액이 현행보다 싼 목표는 ${num(targets.length)}단계 중 ${num(flatWins.length)}단계예요.`,
        `For this event the Pigouvian discount reaches none of the station-peak targets, so only the current and flat discounts are compared. Flat is cheaper at ${num(flatWins.length)} of ${num(targets.length)} targets.`);
    }
    if (missing.length && methods.length) take += ` ${L(`선 없음: ${missing.map((m) => m.short).join(', ')}`, `No line: ${missing.map((m) => m.short).join(', ')}`)}`;
    $('[data-role="bc-take"]').textContent = take;
    $('[data-role="bc-sub"]').textContent = methods.some((m) => m.id === 'pigouvian') ? L(`피구형이 현행보다 싼 목표 ${num(wins.length)}/${num(targets.length)}단계`, `Pigouvian cheaper at ${num(wins.length)} of ${num(targets.length)} targets`) : L(`피구형은 역 피크 목표에 닿지 못해요 · 정액이 싼 목표 ${num(flatWins.length)}/${num(targets.length)}`, `Pigouvian reaches no station-peak target · flat cheaper at ${num(flatWins.length)} of ${num(targets.length)}`);
    box.innerHTML = `<div class="cx-chart"><canvas role="img" aria-label="${esc(L(`목표 감소율별 최소 할인 예산, 방식 ${methods.length}개 비교. 값은 아래 표에 있어요.`, `Minimum discount budget by target, ${methods.length} methods. Values in the table below.`))}"></canvas></div>`
      + twin(L('표로 보기', 'Show as table'), table([{ key: 't', label: L('역 피크 목표', 'Station-peak target'), fmt: (v) => `<span class="nw">${esc(v)}</span>` }, ...METHODS.map((m) => ({ key: m.id, label: m.short, num: true, fmt: (v) => (isNum(v) ? esc(wonShort(v)) : `<span class="muted">${esc(L('못 미침', 'not reached'))}</span>`) })),
        { key: 'r', label: L('피구 ÷ 현행', 'Pigouvian ÷ current'), num: true, fmt: (v) => (isNum(v) ? `${(v * 100).toFixed(0)}%` : '—') },
        { key: 'f', label: L('정액 ÷ 현행', 'Flat ÷ current'), num: true, fmt: (v) => (isNum(v) ? `${(v * 100).toFixed(0)}%` : '—') }],
      targets.map((t, i) => ({ t: labels[i], ...Object.fromEntries(METHODS.map((m) => [m.id, val(t, m.id)])), r: t.ratio_pigouvian_vs_heuristic, f: t.ratio_flat_vs_heuristic })), { label: L('목표별 예산 표', 'Budget by target') }));
    if (!methods.length || !(await ensureLib('Chart')) || !box.isConnected) return;
    charts.push(lineChart(box.querySelector('canvas'), {
      labels,
      series: methods.map((m) => ({ label: m.short, data: targets.map((t) => val(t, m.id)), color: col(m.color), dash: m.dash, points: true, width: m.id === 'pigouvian' ? 2.5 : 2 })),
      yFmt: (v) => wonShort(v).replace('원', ''), tipFmt: (v) => wonShort(v),
    }));
  }

  // ------------------------------------------------------------ as-is case
  function drawAsIs() {
    const b = xp.budget || {};
    const asIs = b.heuristic_as_is;
    const box = $('[data-role="asis"]');
    if (!asIs) { box.innerHTML = emptyHTML(L('이 행사는 현행 할인 계산이 없어요.', 'No as-is calculation for this event.')); $('[data-role="asis-sub"]').textContent = L('이 행사는 계산이 아직 없어요', 'Not computed for this event yet'); return; }
    const ref = xp.reference || {};
    const base0 = (b.baseline_no_shift && b.baseline_no_shift.social_cost_won) || (ref.baseline && ref.baseline.social_cost_total_won);
    const minH = b.min_social_cost && b.min_social_cost.heuristic;
    const vsBase = isNum(base0) && isNum(asIs.social_cost_won) ? asIs.social_cost_won / base0 - 1 : null;
    const vsMin = minH && isNum(minH.social_cost_won) && isNum(asIs.social_cost_won) ? asIs.social_cost_won / minH.social_cost_won - 1 : null;
    const dirBase = vsBase === null ? '' : vsBase < 0 ? L(`할인이 없을 때(${wonShort(base0)})보다 ${pct(-vsBase, 0)} 낮아요`, `${pct(-vsBase, 0)} lower than with no discount (${wonShort(base0)})`) : L(`할인이 없을 때(${wonShort(base0)})보다 ${pct(vsBase, 0)} 높아요`, `${pct(vsBase, 0)} higher than with no discount (${wonShort(base0)})`);
    const over = vsMin !== null && vsMin > 0;
    $('[data-role="asis-sub"]').textContent = L(`예산 ${wonShort(asIs.budget_won)} · ${pct(asIs.shift_share, 0)}가 골목으로`, `Budget ${wonShort(asIs.budget_won)} · ${pct(asIs.shift_share, 0)} move to alleys`);
    box.innerHTML = `
      <div class="cx-callout">${L(
        `<strong>현행 동적 할인을 그대로 주면</strong> 1인 평균 ${esc(won(asIs.budget_per_shifter_won))}, 총 ${esc(wonShort(asIs.budget_won))}이 들고 관객의 ${pct(asIs.shift_share, 0)}가 골목으로 옮겨 역 15분 피크가 ${num(asIs.station_peak_15min)}명까지 줄어요. 사회적 비용은 ${esc(wonShort(asIs.social_cost_won))}로 ${esc(dirBase)}.${over ? ` 다만 사회적 비용이 가장 낮아지는 할인 수준(${esc(wonShort(minH.social_cost_won))}, 예산 ${esc(wonShort(minH.budget_won))})보다 ${pct(vsMin, 0)} 높고 골목 혼잡 비용이 ${esc(wonShort(asIs.alley_crowding_cost_won))}로 늘어, 너무 많이 옮기는 과잉 분산이에요.` : ''}`,
        `<strong>Paying the current dynamic discount as is</strong> costs ${esc(won(asIs.budget_per_shifter_won))} per person, ${esc(wonShort(asIs.budget_won))} in total; ${pct(asIs.shift_share, 0)} of fans move to alleys and the 15-min station peak falls to ${num(asIs.station_peak_15min)}. Social cost is ${esc(wonShort(asIs.social_cost_won))}, ${esc(dirBase)}.${over ? ` But it is ${pct(vsMin, 0)} above the lowest reachable social cost (${esc(wonShort(minH.social_cost_won))} on a ${esc(wonShort(minH.budget_won))} budget) and alley crowding rises to ${esc(wonShort(asIs.alley_crowding_cost_won))}: too many people are moved.`
          : ''}`)}</div>
      <div class="cx-metrics">
        <div><span class="lb">${esc(L('예산', 'Budget'))}</span><span class="v">${esc(wonShort(asIs.budget_won))}</span></div>
        <div><span class="lb">${esc(L('골목으로 이동', 'Moved to alleys'))}</span><span class="v">${pct(asIs.shift_share, 0)}</span></div>
        <div><span class="lb">${esc(L('역 15분 피크', 'Station 15-min peak'))}</span><span class="v">${num(asIs.station_peak_15min)}</span></div>
        <div><span class="lb">${esc(L('사회적 비용', 'Social cost'))}</span><span class="v">${esc(wonShort(asIs.social_cost_won))}</span></div>
        <div><span class="lb">${esc(L('역 줄 비용', 'Station queue cost'))}</span><span class="v">${esc(wonShort(asIs.station_queue_cost_won))}</span></div>
        <div><span class="lb">${esc(L('골목 혼잡 비용', 'Alley crowding cost'))}</span><span class="v">${esc(wonShort(asIs.alley_crowding_cost_won))}</span></div>
      </div>
      ${srcs(src('sim', ['engine.externality']), viaChip(envX))}`;
  }

  // ------------------------------------------------------------ every method compared
  function drawCompare() {
    const b = xp.budget || {};
    const box = $('[data-role="cmp"]');
    const ref = xp.reference || {};
    const cols = [
      { key: 'm', label: L('방식', 'Method'), fmt: (v) => `<span class="nw">${esc(v)}</span>` },
      { key: 'budget_won', label: L('예산', 'Budget'), num: true, fmt: (v) => (isNum(v) ? esc(wonShort(v)) : `<span class="muted">${esc(L('못 미침', 'not reached'))}</span>`) },
      { key: 'budget_per_shifter_won', label: L('1인', 'Per person'), num: true, fmt: (v) => esc(won(v)) },
      { key: 'shift_share', label: L('옮긴 비율', 'Moved'), num: true, fmt: (v) => pct(v, 0) },
      { key: 'station_peak_15min', label: L('역 피크', 'Station peak'), num: true, fmt: (v) => num(v) },
      { key: 'social_cost_won', label: L('사회적 비용', 'Social cost'), num: true, fmt: (v) => esc(wonShort(v)) },
      { key: 'alley_crowding_cost_won', label: L('골목 혼잡', 'Alley crowding'), num: true, fmt: (v) => esc(wonShort(v)) },
    ];
    const rowsOf = (obj, ids) => ids.filter((id) => id in (obj || {})).map((id) => ({ m: id === 'pigouvian_default' ? L('피구형 기본(환급 0.5, 상한 5천원)', 'Pigouvian default (0.5 refund, ₩5k cap)') : mName(id), id, ...(obj[id] || {}) }));
    const parts = [];
    if (b.same_social_cost) parts.push(`<div><p class="cx-sub-h">${esc(L(`같은 사회적 비용 (${wonShort(b.same_social_cost.target_social_cost_won)}) 맞추기`, `Same social cost (${wonShort(b.same_social_cost.target_social_cost_won)})`))}</p>${table(cols, rowsOf(b.same_social_cost, ['pigouvian', 'pigouvian_default', 'heuristic', 'flat']), { emph: (r) => r.id === 'pigouvian', label: L('같은 사회적 비용 비교', 'Same social cost') })}</div>`);
    if (b.primary) parts.push(`<div><p class="cx-sub-h">${esc(b.primary.definition || L(`역 15분 피크 ${pct(b.primary.target_reduction_pct, 1)} 감소`, `Station peak −${pct(b.primary.target_reduction_pct, 1)}`))}</p>${table(cols, rowsOf(b.primary, ['pigouvian', 'pigouvian_cap5000', 'heuristic', 'flat']), { label: L('기준 목표 비교', 'Primary target') })}</div>`);
    if (b.min_social_cost) parts.push(`<div><p class="cx-sub-h">${esc(L('방식별로 사회적 비용이 가장 낮아지는 수준', 'Lowest social cost each method can reach'))}</p>${table(cols, rowsOf(b.min_social_cost, ['pigouvian', 'heuristic', 'flat']), { label: L('사회적 비용 최소', 'Lowest social cost') })}</div>`);
    const refs = [b.baseline_no_shift ? { m: L('할인 없음 (기존)', 'No discount (today)'), ...b.baseline_no_shift } : null, b.no_incentive ? { m: L('보상 없이 남는 사람만', 'Only people who stay unpaid'), ...b.no_incentive } : null].filter(Boolean);
    if (refs.length) parts.push(`<div><p class="cx-sub-h">${esc(L('기준', 'Reference'))}</p>${table(cols, refs, { label: L('기준 시나리오', 'Reference scenarios') })}</div>`);
    if (ref.baseline) {
      parts.push(`<div class="cx-metrics">
        <div><span class="lb">${esc(L('기본 동선 1명 외부비용 (기존)', 'External cost per default-route person (today)'))}</span><span class="v">${esc(won(ref.baseline.E_ref_won))}</span></div>
        ${ref.nchalo ? `<div><span class="lb">${esc(L('N차로 판매 후', 'After N-charo sales'))}</span><span class="v">${esc(won(ref.nchalo.E_ref_won))}</span></div>` : ''}
        <div><span class="lb">${esc(L('사회적 비용 합 (기존)', 'Total social cost (today)'))}</span><span class="v">${esc(wonShort(ref.baseline.social_cost_total_won))}</span></div>
        ${ref.nchalo ? `<div><span class="lb">${esc(L('사회적 비용 합 (N차로)', 'Total social cost (N-charo)'))}</span><span class="v">${esc(wonShort(ref.nchalo.social_cost_total_won))}</span></div>` : ''}
      </div>`);
    }
    if (b.method) parts.push(`<p class="cx-note">${esc(b.method)}</p>`);
    parts.push(srcs(src('sim', ['engine.externality']), src('assumed', [], L('시간가치·수용률·좌석 수', 'Value of time, uptake, seats')), viaChip(envX)));
    box.innerHTML = parts.length > 1 ? parts.join('') : emptyHTML(L('이 행사는 방식별 비교가 없어요.', 'No comparison by method for this event.'));
  }

  function drawAssume() {
    $('[data-role="assume"]').innerHTML = xp.assumptions.length
      ? `<ul class="cx-list-plain">${xp.assumptions.map((a) => `<li>${esc(a)}</li>`).join('')}</ul>`
      : emptyHTML(L('가정 목록이 없어요.', 'No assumptions listed.'));
  }

  function answer() {
    const base = xp.table.filter((r) => (r.scenario || 'baseline') === 'baseline').sort((a, c) => (c.mec_won || 0) - (a.mec_won || 0));
    const st = base.find((r) => r.kind === 'station' && r.mec_won > 0) || base[0];
    const b = xp.budget || {};
    const same = b.same_social_cost;
    const parts = [];
    if (st && st.mec_won > 0) parts.push(L(`패키지가 없을 때 ${esc(st.name)} ${hm(st.slot_start)}~${hm(st.slot_end)}에 한 명이 더 오면 남이 겪는 대기·혼잡 비용이 <strong>${esc(won(st.mec_won))}</strong>이에요`, `With no package, one more person at ${esc(st.name)} ${hm(st.slot_start)}–${hm(st.slot_end)} adds <strong>${esc(won(st.mec_won))}</strong> of waiting and crowding for others`));
    if (same && same.pigouvian && same.heuristic && isNum(same.pigouvian.budget_won) && same.heuristic.budget_won > 0) {
      parts.push(L(`같은 사회적 비용을 맞추는 데 그 비용만큼 돌려주는 할인은 현행 할인 예산의 <strong>${pct(same.pigouvian.budget_won / same.heuristic.budget_won, 0)}</strong>면 돼요`, `a discount that refunds exactly that cost reaches the same social cost on <strong>${pct(same.pigouvian.budget_won / same.heuristic.budget_won, 0)}</strong> of the current budget`));
    }
    if (!(same && same.pigouvian && same.heuristic) && parts.length) parts.push(L('이 행사는 예산 비교가 아직 없어요', 'there is no budget comparison for this event yet'));
    $('[data-role="answer"]').innerHTML = parts.length ? `${parts.join(L('. ', '; '))}${L('(시뮬레이션·가정).', ' (simulation and assumptions).')}` : esc(L('이 행사는 외부비용이 거의 없어요.', 'This event has almost no external cost.'));
  }

  const hmLoad = loader($('[data-role="hm"]'), { h: 300 });
  async function load() {
    const evId = sel.value || def.event;
    $('[data-role="kpis"]').classList.add('cx-stale');
    const env = await hmLoad.run(() => getExternality(ctx.area, evId), (e) => {
      envX = e;
      ctx.note(e);
      xp = extParts(e.data);
      if (!xp || !xp.table.length) return emptyHTML(L('이 행사의 외부비용 표가 없어요. 서버에 캐시된 행사만 계산돼요.', 'No external-cost table for this event. Only events cached on the server are computed.'));
      const chips = srcs(src('sim', ['engine.externality']), viaChip(envX));
      $('[data-role="hm-src"]').innerHTML = chips;
      $('[data-role="bc-src"]').innerHTML = chips;
      drawHeat();
      if (xp.event && xp.event !== evId) $('[data-role="hm-note"]').insertAdjacentHTML('afterend', `<p class="cx-note">${esc(L(`선택한 행사 대신 ${xp.title || xp.event} 결과예요.`, `Showing ${xp.title || xp.event} instead of the selected event.`))}</p>`);
      answer();
      return undefined;
    });
    $('[data-role="kpis"]').classList.remove('cx-stale');
    if (!env || !xp) {
      $('[data-role="kpis"]').innerHTML = '';
      $('[data-role="bc"]').innerHTML = errorHTML(new Error(L('예산 비교를 불러오지 못했어요', 'Could not load the budget comparison')), { retry: false });
      $('[data-role="same"]').innerHTML = errorHTML(new Error(L('예산 비교를 불러오지 못했어요', 'Could not load the budget comparison')), { retry: false });
      $('[data-role="answer"]').textContent = L('외부비용 표를 불러오지 못했어요.', 'Could not load the external-cost table.');
      return;
    }
    drawKpis();
    drawAsIs();
    drawCompare();
    drawAssume();
    await drawSame();
    await drawCurve();
  }

  sel.addEventListener('change', load);
  segOffs.push(onSeg($('[data-role="sc"]'), (v) => { scenario = v; if (xp && xp.table.length) drawHeat(); }));
  segOffs.push(onSeg($('[data-role="mt"]'), (v) => { metric = v; if (xp && xp.table.length) drawHeat(); }));

  await load();
  return () => { destroyAll(charts); destroyAll(sameCharts); offGrid(); segOffs.forEach((f) => f()); };
}
