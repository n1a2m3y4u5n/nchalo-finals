// 개요: four KPIs, one per promise of Seoul's 8.20 night-economy plan ("24시간 활력경제도시 서울", 2026-08-20),
// one primary chart (the effect against the adoption rate, so the size of every simulated number stays honest),
// and the rest folded: every v2 tile by plan direction, the measured event-night facts, and the notes.
import { esc, num, pct, won, wonShort, isNum, L, venueName, kpi, kpis, goalBar, src, viaChip, srcs, skel, skelKpis, viewHead, fold, folds, table, twin, ensureLib, errorHTML, emptyHTML } from './shared.js';
import { lineChart, destroyAll } from '../../charts.js';
import {
  AREA_DEFAULTS, settle, getHiddenShare, getLinger, getSim, getBench, getExternality, getExitWaves, getBuzz, getFrontier, getTrash, getEvents, getAdoption,
  lingerParts, eliHeadline, simParts, benchParts, extParts, exitParts, buzzParts, frontierParts,
} from './data.js';

const ELI_GOAL = 0.06; // N차로 목표(가정): 행사 관객의 체류 전환을 3% → 6%로 두 배

// Facts computed by agent F from public data (research/evidence/evidence.md). Static on purpose: they are the
// study's results, not something an endpoint recomputes.
const FACTS = [
  { v: ['167일', '167 nights'], l: ['2025년 행사장 역 승차가 평소의 1.5배를 넘은 밤', 'Nights in 2025 when venue-station boardings passed 1.5× normal'], s: ['4개 행사장 역, 연중 46%, 그중 51%가 화~목', '4 venue stations, 46% of the year, 51% of them Tue–Thu'], ids: ['OA-12921'] },
  { v: ['10.6배', '10.6×'], l: ['야구 시즌 화~금 밤 종합운동장역 21~23시 승차, 비시즌 대비', 'Baseball-season Tue–Fri boardings at 21–23h vs off-season'], s: ['9,279명 vs 878명', '9,279 vs 878 riders'], ids: ['OA-12921'] },
  { v: ['3.5건', '3.5'], l: ['행사장 역 늘어난 승차 100건당 근처 역 늦은 밤(23~01시) 늘어난 승차', 'Extra late-night (23–01h) boardings nearby per 100 extra venue-station boardings'], s: ['잠실 행사 밤 604일, 같은 사람을 따라간 값 아님', '604 Jamsil event nights; not the same people tracked'], ids: ['OA-12921'] },
];

export async function mount(el, ctx) {
  const charts = [];
  const def = AREA_DEFAULTS[ctx.area] || AREA_DEFAULTS.jamsil;
  el.innerHTML = `
    ${viewHead(L('8.20 계획 네 방향으로 본 N차로', 'N-charo against the four goals of the 8.20 plan'))}
    <div data-role="kpis">${skelKpis(4)}</div>
    <section class="cx-card" aria-labelledby="ov-ad-h">
      <div class="cx-card-head"><div><h3 id="ov-ad-h">${esc(L('이용률이 오를수록 역 혼잡이 줄어요', 'The higher the adoption, the less crowded the station'))}</h3>
        <p class="cx-take" data-role="ad-take"></p></div><span data-role="ad-src"></span></div>
      <div class="cx-keys"><span><i style="--k:var(--cx-c1)"></i>${esc(L('역 15분 최대 승차 감소 (시드 5개 평균)', 'Cut in peak 15-min station boardings (mean of 5 seeds)'))}</span><span><i class="band" style="--k:var(--cx-c1)"></i>${esc(L('시드 최소~최대', 'Seed min–max'))}</span></div>
      <div data-role="ad">${skel(300)}</div>
    </section>
    <div data-role="folds"></div>`;
  const $ = (s) => el.querySelector(s);

  const ev0 = await getEvents(ctx.area).catch(() => null);
  const events = (ev0 && Array.isArray(ev0.data)) ? ev0.data : [];
  const ev = events.find((e) => e.id === def.event) || events[0] || { id: def.event };
  const R = await settle({
    linger: getLinger(),
    sim: getSim(ctx.area, ev.id),
    bench: getBench(ctx.area, ev.id),
    ext: getExternality(ctx.area, ev.id),
    exit: getExitWaves({ venue_code: ev.venue_code || def.venue, attendance: ev.expected_attendance, end_time: ev.end, sections: 6, event_id: ev.id }),
    buzz: getBuzz(ctx.area),
    front: getFrontier(ctx.area),
    trash: getTrash(ctx.area),
    adopt: getAdoption(ctx.area, ev.id),
    hidden: getHiddenShare(ctx.area),
  });
  if (!el.isConnected) return () => {};
  Object.values(R).forEach((env) => ctx.note(env));
  const chip = (env) => viaChip(env);

  // ---- 체류
  const lp = lingerParts(R.linger.data);
  const head = eliHeadline(lp);
  const jam = head.find((h) => h.venue_code === 'POI109') || head[0] || null;
  const areaVenue = head.find((h) => h.venue_code === def.venue) || jam;
  const buzz = buzzParts(R.buzz.data);
  const nextHot = buzz.alleys.filter((a) => a.next_hot);
  const hs = R.hidden.data || {};   // 숨은 핫플로 가는 손님·지출(엔진 추천 표본, 추정)
  const fr = frontierParts(R.front.data);
  const headroom = fr.alleys.reduce((s, a) => s + (isNum(a.headroom_sales_won) && a.headroom_sales_won > 0 ? a.headroom_sales_won : 0), 0);
  // ---- 질서
  const sim = simParts(R.sim.data);
  const comp = sim && isNum(sim.params.compliance) ? sim.params.compliance : 0.75;
  const stDrop = sim && isNum(sim.delta.station_peak_15min_pct) ? sim.delta.station_peak_15min_pct
    : sim && sim.base.station_peak_15min ? (sim.nch.station_peak_15min - sim.base.station_peak_15min) / sim.base.station_peak_15min : null;
  const adData = R.adopt.data || {};
  const adRows = Array.isArray(adData.rows) ? adData.rows : [];
  const adAt = (a) => adRows.find((r) => Math.abs(r.adoption - a) < 1e-9);
  const red = (r) => (r && r.station_peak_pct && isNum(r.station_peak_pct.mean) ? -r.station_peak_pct.mean : null);
  const lo3 = red(adAt(0.03));
  const hi30 = red(adAt(0.3));
  const ex = exitParts(R.exit.data);
  const qmax = ex && ex.reduction && isNum(ex.reduction.queue_max_pct) ? ex.reduction.queue_max_pct : null;
  const trash = Array.isArray(R.trash.data) ? R.trash.data : [];
  const hot = trash.filter((t) => isNum(t.risk) && t.risk >= 0.4).length;
  const scale = sim && isNum(sim.params.scale_people_per_agent) ? sim.params.scale_people_per_agent : null;
  const ppl = (agents) => (isNum(agents) ? (scale ? `${num(Math.round(agents * scale))}${L('명', '')}` : `${num(agents)} ${L('(에이전트)', '(agents)')}`) : '—');
  // ---- 풍요
  const bp = benchParts(R.bench.data);
  const g = bp ? bp.get('gfbr', 'ride_match_rate') : null;
  const rt = bp ? bp.get('realtime_pooling', 'ride_match_rate') : null;
  const saving = bp ? bp.get('gfbr', 'avg_saving_won') : null;
  const benchAdopt = bp && isNum(bp.params.adoption) ? bp.params.adoption : 0.3;
  // ---- 지속가능
  const xp = extParts(R.ext.data);
  const bud = (xp && xp.budget) || {};
  const prim = bud.primary;
  const ratio = prim && isNum(prim.ratio_pigouvian_vs_heuristic) ? prim.ratio_pigouvian_vs_heuristic : null;
  const same = bud.same_social_cost;
  const sameP = same && same.pigouvian && isNum(same.pigouvian.budget_won) ? same.pigouvian.budget_won : null;
  const sameH = same && same.heuristic && isNum(same.heuristic.budget_won) ? same.heuristic.budget_won : null;
  const sameRatio = isNum(sameP) && isNum(sameH) && sameH > 0 ? sameP / sameH : null;
  const asIs = bud.heuristic_as_is;
  const baseSocial = (bud.baseline_no_shift && bud.baseline_no_shift.social_cost_won) || (xp && xp.reference && xp.reference.baseline && xp.reference.baseline.social_cost_total_won);

  // ---------------------------------------------------------------- answer line
  const ans = [];
  if (areaVenue && isNum(areaVenue.eli)) ans.push(L(`${esc(areaVenue.venue || '')} 역의 행사 밤 늘어난 승차 100건당 근처 역 늦은 밤 늘어난 승차는 <strong>${num(areaVenue.eli * 100, 1)}건</strong>이에요(같은 사람을 따라간 값 아님)`, `For every 100 extra event-night boardings at ${esc(venueName(areaVenue.venue_code, areaVenue.venue))}, nearby stations see <strong>${num(areaVenue.eli * 100, 1)}</strong> extra late-night boardings (not the same people tracked)`));
  if (isNum(lo3) && isNum(hi30)) ans.push(L(`N차로 이용률이 3%면 역 피크가 <strong>${pct(lo3, 1)}</strong>, 30%면 <strong>${pct(hi30, 1)}</strong> 줄어요(시뮬레이션)`, `at 3% adoption the station peak falls <strong>${pct(lo3, 1)}</strong>, at 30% <strong>${pct(hi30, 1)}</strong> (simulation)`));
  $('[data-role="answer"]').innerHTML = ans.length ? `${ans.join(L('. ', '; '))}.` : esc(L('지표를 불러오지 못했어요. 각 화면에서 다시 시도해 주세요.', 'Could not load the figures. Try again in each view.'));

  // ---------------------------------------------------------------- KPI row: one per 8.20 direction
  const k = [];
  k.push(jam && isNum(jam.eli) ? kpi({
    label: L(`체류 전환 지수 · ${jam.venue || '잠실종합운동장'}`, `Linger rate (ELI) · ${venueName(jam.venue_code, jam.venue)}`),
    value: num(jam.eli * 100, 1), unit: '%', key: true,
    goal: goalBar({ value: jam.eli, goal: ELI_GOAL, max: 0.08, lo: jam.ci && jam.ci[0], hi: jam.ci && jam.ci[1], label: L(`현재 ${pct(jam.eli)}, 95% 구간 ${pct(jam.ci && jam.ci[0])}~${pct(jam.ci && jam.ci[1])}, 목표 6%`, `Now ${pct(jam.eli)}, 95% CI ${pct(jam.ci && jam.ci[0])}–${pct(jam.ci && jam.ci[1])}, goal 6%`) }),
    base: L(`늘어난 승차 100건당 근처 역 늦은 밤 승차 · 행사 밤 ${num(jam.n_nights)}일`, `Late-night nearby boardings per 100 extra · ${num(jam.n_nights)} event nights`),
    ev: src('real', ['OA-12921'], L('행사장 역 21~23시 초과 승차 대비 인근 역 23~01시 초과 승차', 'Nearby 23–01h excess boardings over venue 21–23h excess')) + src('assumed', [], L('목표 6%는 N차로 목표', 'The 6% goal is N-charo’s target')) + chip(R.linger),
  }) : kpi({ label: L('체류 전환 지수', 'Linger rate (ELI)'), value: '—', base: L('불러오지 못했어요', 'Not loaded') }));
  k.push(isNum(lo3) && isNum(hi30) ? kpi({
    label: L('역 15분 최대 승차 감소', 'Cut in peak station boardings'),
    value: `${num(lo3 * 100, 1)}~${num(hi30 * 100, 0)}`, unit: '%',
    base: L(`이용률 3~30% · 따르는 비율 ${pct(comp, 0)} 가정`, `At 3–30% adoption · ${pct(comp, 0)} compliance assumed`),
    ev: src('sim', ['engine.simulate', 'OA-12921']) + src('sample', ['events.json'], L('행사 자료', 'Event data')) + chip(R.adopt),
  }) : isNum(stDrop) ? kpi({
    label: L('역 15분 최대 승차 감소', 'Cut in peak station boardings'), value: num(Math.abs(stDrop) * 100, 1), unit: '%',
    base: L(`이용률 30% · 따르는 비율 ${pct(comp, 0)} 가정`, `At 30% adoption · ${pct(comp, 0)} compliance assumed`),
    ev: src('sim', ['engine.simulate']) + chip(R.sim),
  }) : '');
  k.push(g && isNum(g.mean) ? kpi({
    label: L('귀가 동승 조 편성률 (GFBR, 모의)', 'Ride-home grouping (GFBR, simulated)'), value: num(g.mean * 100, 0), unit: '%',
    delta: rt && isNum(rt.mean) ? { text: `▲ ${((g.mean - rt.mean) * 100).toFixed(0)}%p`, tone: 'good' } : null,
    base: L(`실시간 동승 호출 ${pct(rt && rt.mean, 0)} 대비 · 이용률 ${pct(benchAdopt, 0)}`, `vs ${pct(rt && rt.mean, 0)} for live pooling · ${pct(benchAdopt, 0)} adoption`),
    ev: src('sim', ['engine.bench'], L('시드 20개 평균', 'Mean of 20 seeds')) + chip(R.bench),
  }) : '');
  if (isNum(sameRatio)) {
    k.push(kpi({
      label: L('같은 사회적 비용에 드는 할인 예산', 'Discount budget for the same social cost'), value: num(sameRatio * 100, 0), unit: '%',
      delta: { text: L(`▼ ${num((1 - sameRatio) * 100)}% 절감`, `▼ ${num((1 - sameRatio) * 100)}% less`), tone: 'good' },
      base: L(`피구형 ${wonShort(sameP)} vs 현행 ${wonShort(sameH)}`, `Pigouvian ${wonShort(sameP)} vs current ${wonShort(sameH)}`),
      ev: src('sim', ['engine.externality']) + src('assumed', [], L('시간가치 12,000원/시간 등', 'Value of time ₩12,000/h etc.')) + chip(R.ext),
    }));
  } else if (isNum(ratio)) {
    k.push(kpi({
      label: L('역혼잡 할인 예산, 현행 = 100', 'Off-peak discount budget, current = 100'), value: num(ratio * 100),
      delta: { text: L(`▼ ${num((1 - ratio) * 100)}% 절감`, `▼ ${num((1 - ratio) * 100)}% less`), tone: 'good' },
      base: L(`역 피크 ${pct(prim.target_reduction_pct, 0)} 감소 기준`, `For a ${pct(prim.target_reduction_pct, 0)} cut in station peak`),
      ev: src('sim', ['engine.externality']) + src('assumed', [], L('시간가치 등', 'Value of time etc.')) + chip(R.ext),
    }));
  } else if (isNum(qmax)) {
    k.push(kpi({
      label: L('퇴장 파동: 역 최대 대기 줄 감소', 'Exit waves: cut in peak station queue'), value: num(qmax * 100), unit: '%',
      base: L('관리형 구역별 퇴장', 'Managed section release'), ev: src('sim', ['engine.exitwave']) + chip(R.exit),
    }));
  }
  $('[data-role="kpis"]').innerHTML = kpis(k);

  // ---------------------------------------------------------------- primary chart: effect vs adoption
  $('[data-role="ad-src"]').innerHTML = srcs(src('sim', ['engine.simulate'], adData.method || ''), chip(R.adopt));
  const adBox = $('[data-role="ad"]');
  if (!adRows.length) {
    adBox.innerHTML = R.adopt.error ? errorHTML(R.adopt.error, { retry: false }) : emptyHTML(L('이용률별 결과가 없어요.', 'No results by adoption rate.'));
  } else {
    const labels = adRows.map((r) => [`${num(r.adoption * 100)}%`, `${num(r.buyers_people)}${L('명', ' buyers')}`]);
    const st = adRows.map((r) => red(r));
    const stLo = adRows.map((r) => (r.station_peak_pct && isNum(r.station_peak_pct.max) ? -r.station_peak_pct.max : null));
    const stHi = adRows.map((r) => (r.station_peak_pct && isNum(r.station_peak_pct.min) ? -r.station_peak_pct.min : null));
    const r3 = adAt(0.03);
    $('[data-role="ad-take"]').innerHTML = r3 && isNum(hi30)
      ? L(`시범 규모인 이용률 3%(구매자 약 ${num(r3.buyers_people)}명)에서는 <strong>${pct(lo3, 1)}</strong>, 30%에서는 <strong>${pct(hi30, 1)}</strong> 줄어요. 효과는 이용률에 거의 비례해요. 따르는 비율 ${pct(comp, 0)} 가정.`,
        `At pilot scale (3%, about ${num(r3.buyers_people)} buyers) the peak falls <strong>${pct(lo3, 1)}</strong>; at 30%, <strong>${pct(hi30, 1)}</strong>. The effect grows almost in proportion. Assumes ${pct(comp, 0)} compliance.`)
      : '';
    adBox.innerHTML = `<div class="cx-chart"><canvas role="img" aria-label="${esc(L('이용률별 역 15분 최대 승차 감소율. 값은 아래 표에 있어요.', 'Cut in peak station boardings by adoption rate. Values are in the table below.'))}"></canvas></div>`
      + twin(L('표로 보기', 'Show as table'), table([
        { key: 'a', label: L('이용률', 'Adoption'), num: true, fmt: (v) => `${num(v * 100)}%` }, { key: 'b', label: L('구매자(명)', 'Buyers'), num: true, fmt: (v) => num(v) },
        { key: 's', label: L('역 피크 감소', 'Station peak cut'), num: true, fmt: (v, r) => `${pct(v, 1)} <span class="muted">(${pct(r.sl, 1)}~${pct(r.sh, 1)})</span>` },
      ], adRows.map((r, i) => ({ a: r.adoption, b: r.buyers_people, s: st[i], sl: stLo[i], sh: stHi[i] })), { label: L('이용률별 효과 표', 'Effect by adoption rate') }));
    if (await ensureLib('Chart') && adBox.isConnected) {
      const c1 = getComputedStyle(el).getPropertyValue('--cx-c1').trim();
      charts.push(lineChart(adBox.querySelector('canvas'), {
        labels, series: [{ label: L('역 피크 감소', 'Station peak cut'), data: st, color: c1, points: true, width: 2.5 }],
        band: { lo: stLo, hi: stHi, color: c1, label: L('시드 범위', 'Seed range') },
        yFmt: (v) => `${Math.round(v * 100)}%`, tipFmt: (v) => pct(v, 1), xTicks: 6,
      }));
    }
  }

  // ---------------------------------------------------------------- folds
  const row = (label, value, base, ev, href) => ({ label, value, base, ev, href });
  const cols = [
    { t: L('더 오래 머무르는 밤', 'Nights people stay longer'), g: L('9시~자정 체류·소비를 골목으로', 'Move 9pm–midnight spending into alleys'), rows: [
      jam && isNum(jam.eli) ? row(L('체류 전환 지수 (잠실)', 'Linger rate (Jamsil)'), pct(jam.eli), L(`목표 6% · 95% ${pct(jam.ci && jam.ci[0])}~${pct(jam.ci && jam.ci[1])}`, `Goal 6% · 95% ${pct(jam.ci && jam.ci[0])}–${pct(jam.ci && jam.ci[1])}`), src('real', ['OA-12921']), 'linger') : null,
      isNum(hs.guest_share) ? row(L('숨은 핫플로 가는 손님 · 지출 (추정)', 'Guests · spend at hidden gems (estimate)'), `${pct(hs.guest_share, 0)} · ${pct(hs.spend_share, 0)}`, L(`엔진 추천 ${num((hs.scenario || {}).samples)}개 표본 · 핫플과 섞인 코스 ${pct(hs.mix_rate, 0)} · 실제 예약 아님`, `${num((hs.scenario || {}).samples)} engine picks · mixed with a hot spot ${pct(hs.mix_rate, 0)} · not bookings`), src('model', hs.sources || ['OA-15568', 'OA-15572'], L('모델 추정', 'Model estimate')) + chip(R.hidden), 'frontier') : null,
      buzz.alleys.length ? row(L('다음에 뜰 골목', 'Alleys about to take off'), `${num(nextHot.length)}${L('곳', '')}`, L(`${buzz.quarter ? `${buzz.quarter.slice(0, 4)}년 ${buzz.quarter.slice(4)}분기 ` : ''}야간 매출 비중 상승`, `Night-sales share rising${buzz.quarter ? ` (${buzz.quarter.slice(0, 4)} Q${buzz.quarter.slice(4)})` : ''}`), src('real', ['OA-15572']) + chip(R.buzz), 'frontier') : null,
      headroom > 0 ? row(L('프론티어까지 야간 매출 여력', 'Night-sales headroom to the frontier'), esc(wonShort(headroom)), L(`${ctx.areaName} ${num(fr.alleys.filter((a) => a.gap > 0).length)}곳 합, 분기`, `${num(fr.alleys.filter((a) => a.gap > 0).length)} areas in ${ctx.areaName}, per quarter`), src('model', ['frontier-qgbm-v1']) + chip(R.front), 'frontier') : null,
    ] },
    { t: L('질서 있는 밤', 'Orderly nights'), g: L('혼잡·안전·청결', 'Crowding, safety, litter'), rows: [
      isNum(lo3) && isNum(hi30) ? row(L('역 15분 최대 승차 감소', 'Cut in peak station boardings'), `${num(lo3 * 100, 1)}~${num(hi30 * 100, 0)}%`, isNum(stDrop) && sim ? L(`이용률 3~30% · 30%면 ${ppl(sim.base.station_peak_15min)} → ${ppl(sim.nch.station_peak_15min)}`, `3–30% adoption · at 30%: ${ppl(sim.base.station_peak_15min)} → ${ppl(sim.nch.station_peak_15min)}`) : L('이용률 3~30%', '3–30% adoption'), src('sim', ['engine.simulate']) + src('sample', ['events.json']), 'dispersion') : null,
      isNum(qmax) ? row(L('퇴장 파동: 역 최대 대기 줄 감소 (스트레스 시나리오·가정)', 'Exit waves: cut in peak queue (stress scenario, assumed)'), `${isNum(ex.reduction.queue_max_pct_expected) ? `${num(ex.reduction.queue_max_pct_expected * 100)}~` : ''}${num(qmax * 100)}%`, L(`쿠폰 자발형~관리형 · 동시 퇴장 ${num(ex.allAtOnce && ex.allAtOnce.queue_max)}명 기준 · 쿠폰 예상 ${wonShort(ex.budget)}`, `Coupon-led to managed · vs ${num(ex.allAtOnce && ex.allAtOnce.queue_max)} all-at-once · coupons ${wonShort(ex.budget)}`), src('sim', ['engine.exitwave']) + src('assumed', [], L('승강장 처리용량·도보 속도', 'Platform capacity, walking speed')) + chip(R.exit), 'exit') : null,
      trash.length ? row(L('야간 쓰레기 위험 지점', 'Night litter hotspots'), `${num(hot)}${L('곳', '')}`, L(`위험도 0.4 이상 · ${num(trash.length)}곳 중`, `Risk ≥ 0.4 · of ${num(trash.length)}`), src('model', ['trash-hotspot-v1'], L('휴리스틱 지수', 'Heuristic index')) + chip(R.trash), 'live') : null,
    ] },
    { t: L('더 풍요로운 밤', 'Richer nights'), g: L('시민이 받는 혜택', 'What residents get'), rows: [
      g && isNum(g.mean) ? row(L('귀가 동승 조 편성률 (GFBR, 모의)', 'Ride-home grouping (GFBR, simulated)'), pct(g.mean, 0), L(`실시간 동승 호출 ${pct(rt && rt.mean, 0)} · 이용률 ${pct(benchAdopt, 0)} · 시드 20개`, `Live pooling ${pct(rt && rt.mean, 0)} · ${pct(benchAdopt, 0)} adoption · 20 seeds`), src('sim', ['engine.bench']) + chip(R.bench), 'dispersion') : null,
      saving && isNum(saving.mean) ? row(L('패키지 이용자 1인 평균 절감', 'Average saving per package user'), esc(won(saving.mean)), L(`±${num(saving.sd)}원 · 시드 20개`, `±₩${num(saving.sd)} · 20 seeds`), src('sim', ['engine.bench', 'engine.pricing']) + src('assumed', [], L('가게 할인율·택시 요금 규칙', 'Shop discounts, taxi fares')), 'dispersion') : null,
    ] },
    { t: L('지속가능한 밤', 'Sustainable nights'), g: L('같은 효과, 더 적은 예산', 'Same effect, smaller budget'), rows: [
      isNum(sameRatio) ? row(L('같은 사회적 비용에 드는 할인 예산', 'Budget for the same social cost'), `${num(sameRatio * 100)}%`, L(`피구형 ${wonShort(sameP)} vs 현행 ${wonShort(sameH)}`, `Pigouvian ${wonShort(sameP)} vs current ${wonShort(sameH)}`), src('sim', ['engine.externality']) + src('assumed', []), 'discount') : null,
      isNum(ratio) ? row(L('역혼잡 할인 예산, 현행 = 100', 'Off-peak discount budget, current = 100'), num(ratio * 100), L(`역 피크 ${pct(prim.target_reduction_pct, 0)} 감소 기준`, `For a ${pct(prim.target_reduction_pct, 0)} cut in station peak`), src('sim', ['engine.externality']), 'discount') : null,
      asIs && isNum(asIs.social_cost_won) ? row(L('현행 할인을 그대로 주면: 사회적 비용', 'Current discount as is: social cost'), esc(wonShort(asIs.social_cost_won)), L(`할인 없을 때 ${wonShort(baseSocial)} · 예산 ${wonShort(asIs.budget_won)}`, `No discount ${wonShort(baseSocial)} · budget ${wonShort(asIs.budget_won)}`), src('sim', ['engine.externality']) + chip(R.ext), 'discount') : null,
    ] },
  ];
  const planBody = `<div class="cx-pair">${cols.map((c) => `<div><p class="cx-sub-h">${esc(c.t)} <span class="muted">· ${esc(c.g)}</span></p>
      ${c.rows.filter(Boolean).length ? table([
        { key: 'label', label: L('지표', 'Metric'), fmt: (v, r) => `<a href="#/dashboard/${r.href}">${esc(v)}</a><br><span class="small muted">${esc(r.base)}</span><br>${srcs(r.ev)}` },
        { key: 'value', label: L('값', 'Value'), num: true, fmt: (v) => `<b>${v}</b>` },
      ], c.rows.filter(Boolean), { label: c.t }) : emptyHTML(L('아직 지표가 없어요', 'No figures yet'))}</div>`).join('')}</div>`;
  const factsBody = table([
    { key: 'l', label: L('사실', 'Fact'), fmt: (v, r) => `${esc(v)}<br><span class="small muted">${esc(r.s)}</span><br>${srcs(src('real', r.ids))}` },
    { key: 'v', label: L('값', 'Value'), num: true, fmt: (v) => `<b>${esc(v)}</b>` },
  ], FACTS.map((f) => ({ l: L(f.l[0], f.l[1]), s: L(f.s[0], f.s[1]), v: L(f.v[0], f.v[1]), ids: f.ids })), { label: L('실측으로 본 행사 밤', 'Event nights, measured') });
  const notes = `<p class="cx-note">${esc(L('8.20 계획: 서울시 「24시간 활력경제도시 서울」(2026-08-20). 네 방향 이름은 서울시 미디어허브 표현을 따랐어요.', '8.20 plan: Seoul’s “24-hour vibrant economy city” plan (2026-08-20). The four direction names follow the city’s media hub.'))}</p>
    <p class="cx-note">${esc(L(`시뮬레이션 값은 행사(${ev.title || ev.id || ''}) 관객 500명 기준이에요. 시뮬레이션 1명은 실제 ${scale ? num(scale) : '—'}명으로 환산해요.`, `Simulated values use 500 fans of the event (${ev.title || ev.id || ''}); one simulated fan stands for ${scale ? num(scale) : '—'} people.`))}</p>
    <p class="cx-note">${esc(L('시범 사업은 고전 ELI가 아니라 N차로 골목 귀가역 기준 체류(eli_dest)와 귀가 승차 비율로 재요. 골목·체류 > 체류 전환에서 볼 수 있어요.', 'The pilot is measured with eli_dest (lingering counted at the stations N-charo routes people home from), not the classic ELI. See Alleys & lingering > Linger rate.'))}</p>`;
  $('[data-role="folds"]').innerHTML = folds([
    fold({ title: L('8.20 계획 방향별 지표', 'Figures by 8.20 plan direction'), sub: esc(L('네 방향 · 지표 10개 · 각 화면으로 이동', 'Four directions · 10 figures · links to each view')), body: planBody }),
    fold({ title: L('실측으로 본 행사 밤', 'Event nights, measured'), sub: esc(L('2025년 승하차·상권 매출로 팀이 직접 계산', 'Computed by the team from 2025 boardings and sales')), body: factsBody }),
    fold({ title: L('기준과 읽는 법', 'Basis and how to read'), sub: esc(L('8.20 계획 · 행사 자료 · 시범 지표', '8.20 plan · event data · pilot metric')), body: notes }),
  ]);
  return () => destroyAll(charts);
}
