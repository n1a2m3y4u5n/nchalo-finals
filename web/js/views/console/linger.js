// 골목·체류 > 체류 전환: linger index ELI (O1) + event nights detected without a schedule, and their forecast (O2).
// GET /api/linger, GET /api/linger/{venue}
// KPI row (selected venue) → one primary chart (ELI by venue with 95% intervals) → venue selector → folds.
import { esc, num, pct, isNum, josa, L, isEn, src, srcs, viaChip, table, twin, skel, skelKpis, errorHTML, emptyHTML, loader, ensureLib, fitSvg, rovingGrid, kpi, kpis, goalBar, viewHead, fold, folds, seg, onSeg } from './shared.js';
import { lineChart, dotWhisker, destroyAll } from '../../charts.js';
import { getLinger, getVenue, lingerParts, eliHeadline, venueReport, LINGER_VENUES } from './data.js';

const GOAL = 0.06; // N차로 목표(가정)
const WD = [['mon', '월', 'Mon'], ['tue', '화', 'Tue'], ['wed', '수', 'Wed'], ['thu', '목', 'Thu'], ['fri', '금', 'Fri'], ['sat', '토', 'Sat'], ['sun', '일', 'Sun']];
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const NAME = {
  POI109: ['잠실종합운동장', 'Jamsil Sports Complex'], POI106: ['서울월드컵경기장', 'Seoul World Cup Stadium'],
  POI127: ['올림픽공원 KSPO돔', 'Olympic Park KSPO Dome'], POI105: ['여의도한강공원', 'Yeouido Hangang Park'],
};
const SHORT = { POI109: ['잠실', 'Jamsil'], POI106: ['월드컵경기장', 'World Cup'], POI127: ['KSPO돔', 'KSPO Dome'], POI105: ['여의도', 'Yeouido'] };
const vName = (code, fallback = '') => (NAME[code] ? L(NAME[code][0], NAME[code][1]) : fallback || code);
const DEFAULT_VENUE = { jamsil: 'POI109', mapo: 'POI106', yeouido: 'POI105' };
const wdName = (k) => { const w = WD.find((x) => x[0] === k || x[1] === k); return w ? L(`${w[1]}요일`, w[2]) : k; };
const monthLabel = (period) => { const [y, m] = String(period).split('-'); return L(`${y}년 ${Number(m)}월`, `${MON[Number(m) - 1] || m} ${y}`); };

export async function mount(el, ctx) {
  const charts = [];
  const svgOff = {};
  const segOffs = [];
  const fit = (key, box, draw) => { if (svgOff[key]) svgOff[key](); svgOff[key] = fitSvg(box, draw); };
  let venue = DEFAULT_VENUE[ctx.area] || 'POI109';
  let year = '2025';
  let period = 'all';

  el.innerHTML = `
    ${viewHead(L('체류 전환 지수 (ELI)', 'Linger rate (ELI)'))}
    <div class="cx-bar">
      <div class="cx-field"><span id="eli-v-lb">${esc(L('행사장', 'Venue'))}</span>
        ${seg({ role: 'venue', labelledby: 'eli-v-lb', options: LINGER_VENUES.map((c) => [c, L(SHORT[c][0], SHORT[c][1])]), value: venue })}</div>
      <p class="cx-params" data-role="stations"></p>
    </div>
    <div data-role="kpis">${skelKpis(4)}</div>
    <section class="cx-card" aria-labelledby="eli-rank-h">
      <div class="cx-card-head"><div><h3 id="eli-rank-h">${esc(L('행사장별 ELI와 95% 구간', 'ELI by venue, with 95% intervals'))}</h3>
        <p class="cx-take" data-role="rank-take"></p></div>
        ${seg({ role: 'period', label: L('기간', 'Period'), options: [['all', '2023~25'], ['2025', '2025'], ['2024', '2024'], ['2023', '2023']], value: period })}</div>
      <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-start;gap:0 16px"><div class="cx-keys"><span><i class="dot" style="--k:var(--cx-c1)"></i>${esc(L('선택한 행사장', 'Selected venue'))}</span><span><i class="dot" style="--k:var(--cx-c2)"></i>${esc(L('그 밖', 'Others'))}</span><span><i style="--k:var(--cx-muted)"></i>${esc(L('선 = 부트스트랩 95% 구간', 'Line = bootstrap 95% interval'))}</span><span><i class="ring" style="--k:var(--cx-muted)"></i>${esc(L('무행사 밤 위약값', 'Placebo (no-event nights)'))}</span><span><i class="dash" style="--k:var(--cx-muted)"></i>${esc(L('목표 6% (가정)', 'Goal 6% (assumed)'))}</span></div><span data-role="rank-src"></span></div>
      <div data-role="rank">${skel(160)}</div>
    </section>
    ${folds([
      fold({ title: L('시범 지표: 귀가역 기준 체류 (eli_dest)', 'Pilot metric: lingering at home-route stations (eli_dest)'), subRole: 'dest-take', body: `<div data-role="dest">${skel(120)}</div>` }),
      fold({ title: L('월별 ELI 추이', 'ELI by month'), subRole: 'tr-take', body: `<div data-role="tr-src"></div>
        <div class="cx-keys"><span><i style="--k:var(--cx-c1)"></i>${esc(L('월별 ELI', 'Monthly ELI'))}</span><span><i class="band" style="--k:var(--cx-c1)"></i>${esc(L('95% 구간', '95% interval'))}</span><span><i class="dash" style="--k:var(--cx-muted)"></i>${esc(L('목표 6% (가정)', 'Goal 6% (assumed)'))}</span></div>
        <div data-role="trend">${skel(240)}</div>
        <p class="cx-note">${esc(L('감지된 행사 밤이 10일 미만인 달은 비워요. 띠 = 95% 구간.', 'Months with fewer than 10 detected event nights are left blank. Band = 95% interval.'))}</p>` }),
      fold({ title: L('요일별 ELI', 'ELI by weekday'), subRole: 'wd-take', body: `<div data-role="wd">${skel(200)}</div>
        <p class="cx-note">${esc(L('회색 = 표본이 적은 요일.', 'Grey = weekdays with few nights.'))}</p>` }),
      fold({ title: L('감지된 행사 밤', 'Detected event nights'), subRole: 'cal-take', body: `<div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px 12px">
          ${seg({ role: 'year', label: L('연도', 'Year'), options: ['2023', '2024', '2025'].map((y) => [y, y]), value: year })}<span data-role="cal-src"></span></div>
        <div data-role="cal">${skel(120)}</div>
        <p class="cx-note">${esc(L('행사장 대표 역 21~23시 승차가 같은 요일·월 기준선보다 크게 튄 밤(행사 확률 0.5 이상). 칸 크기와 진하기 = 평소 대비 배수.', 'Nights when 21–23h boardings at the venue’s main station jumped well above the same weekday-and-month baseline (event probability ≥ 0.5). Cell size and shade = multiple of normal.'))}</p>` }),
      fold({ title: L('모델 카드: 다음 행사 밤 예측', 'Model card: forecasting the next event night'), subRole: 'mc-take', body: `<div data-role="mc-src"></div><div data-role="mc">${skel(160)}</div>
        <p class="cx-note">${esc(L('일정표 없이 승차 급증만으로 감지한 행사 밤을 2024년으로 학습하고 2025년으로 검증했어요.', 'Trained on 2024 event nights detected from boarding spikes alone (no schedule), validated on 2025.'))}</p>` }),
    ])}`;

  const $ = (s) => el.querySelector(s);
  let parts = null;
  let envAll = null;
  let rep = null;
  let repEnv = null;

  const placeboOf = (code) => ((parts && parts.model && parts.model.eli && parts.model.eli.placebo) || {})[code] || null;
  const headOf = (code) => (parts ? eliHeadline(parts).find((x) => x.venue_code === code) : null);

  // ------------------------------------------------------------ KPIs + answer (follow the selected venue)
  function drawKpis() {
    const h = headOf(venue);
    const pl = placeboOf(venue);
    const d = rep && rep.venue && rep.venue.code === venue ? rep.dest : (rep && !rep.venue ? rep.dest : null);
    const dOk = d && isNum(d.eli);
    const arm = dOk && d.nights_per_arm && d.nights_per_arm.sd ? d.nights_per_arm.sd['+2pp'] : null;
    const sd = dOk && d.per_night_sd ? d.per_night_sd.sd : null;
    const name = vName(venue, h && h.venue);
    const evCount = rep ? rep.events.filter((e) => String(e.date).startsWith(year)).length : null;
    $('[data-role="kpis"]').innerHTML = kpis([
      h && isNum(h.eli) ? kpi({
        label: L(`체류 전환 지수 · ${name}`, `Linger rate · ${name}`), value: num(h.eli * 100, 1), unit: '%', key: true,
        goal: goalBar({ value: h.eli, goal: GOAL, max: 0.08, lo: h.ci && h.ci[0], hi: h.ci && h.ci[1], label: L(`현재 ${pct(h.eli)}, 95% 구간 ${pct(h.ci && h.ci[0])}~${pct(h.ci && h.ci[1])}, 목표 6%`, `Now ${pct(h.eli)}, 95% CI ${pct(h.ci && h.ci[0])}–${pct(h.ci && h.ci[1])}, goal 6%`) }),
        base: L(`늘어난 승차 100건당 ${num(h.eli * 100, 1)}건 · 행사 밤 ${num(h.n_nights)}일`, `${num(h.eli * 100, 1)} per 100 extra boardings · ${num(h.n_nights)} event nights`),
        ev: src('real', ['OA-12921', 'OA-12252'], L('행사장 역 21~23시 초과 승차 대비 인근 역 23~01시 초과 승차', 'Nearby 23–01h excess boardings over venue 21–23h excess')) + src('assumed', [], L('목표 6%는 N차로 목표', 'The 6% goal is N-charo’s target')) + viaChip(envAll),
      }) : kpi({ label: L(`체류 전환 지수 · ${name}`, `Linger rate · ${name}`), value: '—', base: L('값이 없어요', 'No value') }),
      kpi({
        label: L('무행사 밤 위약값', 'Placebo, no-event nights'), value: pl && isNum(pl.placebo_eli) ? num(pl.placebo_eli * 100, 2) : '—', unit: pl && isNum(pl.placebo_eli) ? '%' : '',
        base: pl ? L(`행사가 없는 밤 ${num(pl.n_nights)}일에 같은 계산 · 95% ${pct(pl.ci && pl.ci[0], 2)}~${pct(pl.ci && pl.ci[1], 2)}`, `Same calculation on ${num(pl.n_nights)} no-event nights · 95% ${pct(pl.ci && pl.ci[0], 2)}–${pct(pl.ci && pl.ci[1], 2)}`) : L('값이 없어요', 'No value'),
        ev: src('real', ['OA-12921']),
      }),
      kpi({
        label: L('시범 지표 eli_dest', 'Pilot metric eli_dest'), value: dOk ? num(d.eli * 100, 2) : '—', unit: dOk ? '%' : '',
        base: dOk ? L(`N차로 귀가역 기준 · 95% ${pct(d.ci && d.ci[0], 2)}~${pct(d.ci && d.ci[1], 2)}`, `At N-charo home-route stations · 95% ${pct(d.ci && d.ci[0], 2)}–${pct(d.ci && d.ci[1], 2)}`)
          : (rep ? L('이 행사장은 아직 값이 없어요', 'No value for this venue yet') : L('불러오는 중', 'Loading')),
        ev: dOk ? src('real', ['OA-12921']) + src('model', ['engine.router'], L('귀가역은 N차로 패키지 동선에서 도출', 'Home stations derived from N-charo package routes')) + viaChip(repEnv) : viaChip(repEnv),
      }),
      isNum(arm) ? kpi({
        label: L('+2%p를 확인하는 데 필요한 밤', 'Nights needed to detect +2pp'), value: num(arm), unit: L('밤', ' nights'),
        base: L(`시범·대조군 각각${isNum(sd) ? ` · 밤별 표준편차 ${pct(sd, 1)} 기준` : ''}`, `Per arm (pilot and control)${isNum(sd) ? ` · per-night SD ${pct(sd, 1)}` : ''}`),
        ev: src('real', ['OA-12921']) + src('assumed', [], L('효과 +2%p 가정', 'Assumes a +2pp effect')),
      }) : kpi({
        label: L(`${year}년 감지된 행사 밤`, `Event nights detected in ${year}`), value: isNum(evCount) ? num(evCount) : '—', unit: isNum(evCount) ? L('일', ' nights') : '',
        base: L('승차 급증으로 감지(행사 확률 0.5 이상)', 'From boarding spikes (event probability ≥ 0.5)'),
        ev: src('real', ['OA-12921']) + src('model', ['p_event ≥ 0.5']) + viaChip(repEnv),
      }),
    ]);
    const a = $('[data-role="answer"]');
    if (!h || !isNum(h.eli)) { a.textContent = L('행사장 ELI를 불러오지 못했어요.', 'Could not load the venue ELI.'); return; }
    a.innerHTML = L(
      `${esc(name)} 역의 행사 밤 늘어난 승차 100건당 근처 역 늦은 밤 늘어난 승차는 <strong>${num(h.eli * 100, 1)}건</strong>이에요. 같은 사람을 따라간 값은 아니에요.${pl && isNum(pl.placebo_eli) ? ` 행사가 없는 밤에 같은 계산을 하면 ${num(pl.placebo_eli * 100, 1)}건이에요.` : ''} 목표는 6건(가정)이에요.`,
      `For every 100 extra event-night boardings at ${esc(name)}, nearby stations see <strong>${num(h.eli * 100, 1)}</strong> extra late-night boardings. These are not the same people tracked.${pl && isNum(pl.placebo_eli) ? ` On no-event nights the same calculation gives ${num(pl.placebo_eli * 100, 1)}.` : ''} The goal is 6 (assumed).`);
  }

  // ------------------------------------------------------------ ranking (all venues)
  function drawRank() {
    if (!parts) return;
    const head = eliHeadline(parts);
    const rows = LINGER_VENUES.map((code) => {
      const r = period === 'all'
        ? parts.rows.find((x) => x.venue_code === code && x.period_type === 'all')
        : parts.rows.find((x) => x.venue_code === code && x.period_type === 'year' && String(x.period) === period);
      const h = head.find((x) => x.venue_code === code);
      return { code, name: vName(code, (r && r.venue) || (h && h.venue)), r, h, pl: placeboOf(code) };
    }).filter((x) => x.r || x.h);
    if (!rows.length) { $('[data-role="rank"]').innerHTML = emptyHTML(L('행사장 ELI가 없어요.', 'No venue ELI.')); return; }
    const svgRows = rows.map((x) => {
      const e = x.r ? x.r.eli : x.h.eli;
      const ci = x.r ? x.r.ci : x.h.ci;
      const n = x.r ? x.r.n_nights : x.h.n_nights;
      const cov = period === 'all' && x.h && isNum(x.h.coverage_adjusted) ? x.h.coverage_adjusted : null;
      return {
        label: isEn() && SHORT[x.code] ? SHORT[x.code][1] : x.name, sub: L(`행사 밤 ${num(n)}일${x.r && x.r.low_n ? ' · 표본 적음' : ''}`, `${num(n)} nights${x.r && x.r.low_n ? ' · few' : ''}`), value: e, lo: ci && ci[0], hi: ci && ci[1],
        color: x.code === venue ? 'var(--cx-c1)' : 'var(--cx-c2)', emph: x.code === venue,
        marks: [x.pl && isNum(x.pl.placebo_eli) ? { v: x.pl.placebo_eli, shape: 'ring' } : null].filter(Boolean),
        tip: `${x.name}\nELI ${pct(e)} (95% ${pct(ci && ci[0])} ~ ${pct(ci && ci[1])})\n${L(`행사 밤 ${num(n)}일`, `${num(n)} event nights`)}${x.pl ? `\n${L('무행사 밤 위약값', 'Placebo')} ${pct(x.pl.placebo_eli)}` : ''}${cov !== null ? `\n${L('9호선 누락 보정', 'Line 9 gap adjusted')} ${pct(cov)}` : ''}`,
      };
    });
    const lo = Math.min(-0.01, ...svgRows.map((r) => r.lo).filter(isNum));
    const ranked = svgRows.filter((r) => isNum(r.value)).sort((a, b) => b.value - a.value);
    if (ranked.length > 1) {
      const top = ranked[0];
      const low = ranked[ranked.length - 1];
      const lowRow = rows.find((x) => x.name === low.label || (SHORT[x.code] && SHORT[x.code][1] === low.label));
      const noise = lowRow && lowRow.pl && isNum(low.lo) && low.lo <= lowRow.pl.placebo_eli;
      $('[data-role="rank-take"]').textContent = L(
        `${josa(top.label, '이', '가')} 가장 높고(늘어난 승차 100건당 ${num(top.value * 100, 1)}건), ${josa(low.label, '은', '는')} ${num(low.value * 100, 1)}건${noise ? '으로 행사가 없는 밤과 구분되지 않아요' : '이에요'}. 네 곳 모두 목표 6%에 못 미쳐요.`,
        `${top.label} is highest (${num(top.value * 100, 1)} per 100 extra boardings) and ${low.label} lowest (${num(low.value * 100, 1)})${noise ? ', no different from no-event nights' : ''}. All four fall short of the 6% goal.`);
    }
    const box = $('[data-role="rank"]');
    box.innerHTML = '<div class="cx-svgbox"></div>'
      + twin(L('표로 보기', 'Show as table'), table([
        { key: 'name', label: L('행사장', 'Venue') },
        { key: 'eli', label: 'ELI', num: true, fmt: (v) => pct(v) },
        { key: 'lo', label: L('95% 하한', '95% low'), num: true, fmt: (v) => pct(v) },
        { key: 'hi', label: L('95% 상한', '95% high'), num: true, fmt: (v) => pct(v) },
        { key: 'n', label: L('행사 밤', 'Event nights'), num: true, fmt: (v) => num(v) },
        { key: 'pl', label: L('위약값', 'Placebo'), num: true, fmt: (v) => pct(v) },
        { key: 'vx', label: L('행사장 초과 승차', 'Venue excess'), num: true, fmt: (v) => num(v) },
        { key: 'nx', label: L('인근 초과 승차', 'Nearby excess'), num: true, fmt: (v) => num(v) },
      ], rows.map((x) => ({ name: x.name, eli: (x.r || x.h).eli, lo: ((x.r || x.h).ci || [])[0], hi: ((x.r || x.h).ci || [])[1], n: (x.r || x.h).n_nights, pl: x.pl && x.pl.placebo_eli, vx: x.r && x.r.venue_excess, nx: x.r && x.r.neighbour_excess })), { label: L('행사장별 ELI 표', 'ELI by venue table') }));
    fit('rank', box.firstElementChild, (w) => dotWhisker(svgRows, { min: Math.max(-0.06, lo), max: 0.08, fmt: (v) => pct(v, 1), refs: [{ v: GOAL, label: L('목표 6%', 'Goal 6%') }, { v: 0 }], labelW: w < 520 ? 130 : 190, rowH: 44, label: L('행사장별 ELI', 'ELI by venue'), width: w }));
  }

  // ------------------------------------------------------------ model card
  function drawModel() {
    const mc = parts && parts.model;
    const f = mc && mc.forecaster;
    if (!f) { $('[data-role="mc"]').innerHTML = emptyHTML(L('모델 카드가 아직 없어요.', 'No model card yet.')); return; }
    const deployed = (f.deployed && f.deployed.annual) || '';
    const val = f.validation && f.validation.annual;
    const bestId = (f.selection && f.selection.annual && f.selection.annual.best_overall) || '';
    const best = val && (val[bestId] || Object.values(val)[0]);
    // the server says which annual model it actually serves (#158: baseline beat the logistic in the 2025 validation)
    const sv = f.served || {};
    const sval = sv.annual_validation_2025 || {};
    const useBase = /baseline/.test(sv.annual || '') && sval.baseline;
    const shown = useBase ? sval.baseline : best;
    const atF1 = !useBase && best && best.at_f1_threshold;
    const m = (lb, v, d = 2, tip = '') => `<div${tip ? ` data-tip="${esc(tip)}" tabindex="0"` : ''}><span class="lb">${esc(lb)}</span><span class="v">${isNum(v) ? v.toFixed(d) : '—'}</span></div>`;
    const cv = f.selection && f.selection.annual && f.selection.annual.cv_logloss;
    const per = best && best.per_venue ? Object.entries(best.per_venue) : [];
    const thr = atF1 ? atF1.threshold : 0.5;
    const shownName = useBase ? L('기준선(작년 같은 요일×시즌 빈도)', 'baseline (last year, same weekday × season)') : L('로지스틱', 'logistic');
    $('[data-role="mc-take"]').textContent = shown && isNum(shown.auc)
      ? L(`연간 예측 ${shownName} AUC ${shown.auc.toFixed(2)} · ${f.train}년 학습, ${f.valid}년 검증`, `Annual forecast, ${shownName}: AUC ${shown.auc.toFixed(2)} · trained ${f.train}, validated ${f.valid}`) : '';
    $('[data-role="mc"]').innerHTML = `
      <div class="cx-metrics">
        ${m('AUC', shown && shown.auc, 2, L('2025년 검증, 행사 밤 vs 아닌 밤 순위 정확도', '2025 validation: ranking event vs non-event nights'))}
        ${m(L('평균 정밀도', 'Avg precision'), shown && shown.average_precision, 2)}
        ${m(L('정밀도', 'Precision'), atF1 ? atF1.precision : shown && shown.precision, 2, L(`임계값 ${thr}`, `Threshold ${thr}`))}
        ${m(L('재현율', 'Recall'), atF1 ? atF1.recall : shown && shown.recall, 2, L(`임계값 ${thr}`, `Threshold ${thr}`))}
        ${m('Brier', shown && shown.brier, 3, L('확률 예측 오차, 낮을수록 좋음', 'Probability error, lower is better'))}
        ${m(L('기저율', 'Base rate'), best && best.base_rate, 2, L('검증 기간 행사 밤 비율', 'Share of event nights in validation'))}
      </div>
      <dl class="cx-dl" style="margin-top:16px">
        <dt>${esc(L('배포 모델', 'Deployed'))}</dt><dd>${esc(sv.annual || deployed)} <span class="muted small">${esc(useBase ? L(`(참고: 로지스틱 ${bestId}, AUC ${isNum(best && best.auc) ? best.auc.toFixed(2) : '—'}·Brier ${isNum(best && best.brier) ? best.brier.toFixed(3) : '—'})`, `(reference: logistic ${bestId}, AUC ${isNum(best && best.auc) ? best.auc.toFixed(2) : '—'}, Brier ${isNum(best && best.brier) ? best.brier.toFixed(3) : '—'})`) : `(${bestId})`)}</span></dd>
        ${sv.note ? `<dt>${esc(L('서빙 근거', 'Why this model'))}</dt><dd>${esc(sv.note)}</dd>` : ''}
        ${mc.detector && mc.detector.use_note ? `<dt>${esc(L('행사 감지 용도', 'Event detector use'))}</dt><dd>${esc(L(mc.detector.use_note, mc.detector.use_note_en || mc.detector.use_note))}</dd>` : ''}
        <dt>${esc(L('학습 → 검증', 'Train → validate'))}</dt><dd class="num">${esc(f.train)} → ${esc(f.valid)} · ${esc(L(`검증 밤 ${num(best && best.n)}일, 행사 밤 ${num(best && best.positives)}일`, `${num(best && best.n)} validation nights, ${num(best && best.positives)} event nights`))}</dd>
        <dt>${esc(L('특징', 'Features'))}</dt><dd>${esc(L(`요일·공휴일·월(계절), 작년 같은 요일·시즌 행사 비율, 행사장 · ${num((f.features_annual || []).length)}개`, `Weekday, holiday, month (season), last year’s event share for the same weekday and season, venue · ${num((f.features_annual || []).length)} in all`))}</dd>
      </dl>
      ${per.length ? twin(L('행사장별 검증 지표', 'Validation by venue'), table([
        { key: 'v', label: L('행사장', 'Venue') }, { key: 'auc', label: 'AUC', num: true, fmt: (x) => (isNum(x) ? x.toFixed(2) : '—') },
        { key: 'p', label: L('정밀도', 'Precision'), num: true, fmt: (x) => (isNum(x) ? x.toFixed(2) : '—') }, { key: 'r', label: L('재현율', 'Recall'), num: true, fmt: (x) => (isNum(x) ? x.toFixed(2) : '—') },
        { key: 'pos', label: L('행사 밤', 'Event nights'), num: true, fmt: (x) => num(x) },
      ], per.map(([k, x]) => ({ v: vName(k, k), auc: x.auc, p: x.precision, r: x.recall, pos: x.positives })), { label: L('행사장별 검증 지표 표', 'Validation by venue table') })) : ''}
      ${cv ? twin(L('교차검증 로그손실 (낮을수록 좋음)', 'Cross-validated log loss (lower is better)'), table([{ key: 'k', label: L('모델', 'Model') }, { key: 'v', label: L('로그손실', 'Log loss'), num: true, fmt: (x) => (isNum(x) ? x.toFixed(4) : '—') }],
        Object.entries(cv).map(([k, x]) => ({ k, v: x })).sort((a, b) => a.v - b.v), { emph: (r) => r.k === bestId, label: L('교차검증 로그손실 표', 'Log loss table') })) : ''}
      ${Array.isArray(mc.limitations) && mc.limitations.length ? twin(L('한계', 'Limitations'), `<ul class="cx-list-plain">${mc.limitations.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`) : ''}`;
    $('[data-role="mc-src"]').innerHTML = srcs(src('model', [mc.id || 'linger-eli-v1', 'OA-12921']), viaChip(envAll));
  }

  const rankLoad = loader($('[data-role="rank"]'), { h: 160 });
  await rankLoad.run(() => getLinger(), (env) => {
    envAll = env;
    ctx.note(env);
    parts = lingerParts(env.data);
    drawRank();
    drawModel();
    drawKpis();
    $('[data-role="rank-src"]').innerHTML = srcs(src('real', ['OA-12921', 'OA-12252'], L('서울교통공사 역별 일별 시간대별 승하차, 2023~2025', 'Seoul Metro boardings by station, day and hour, 2023–2025')), viaChip(env));
  });
  if (!el.isConnected) return () => {};
  if (!parts) {
    $('[data-role="mc"]').innerHTML = errorHTML(new Error(L('모델 카드를 불러오지 못했어요', 'Could not load the model card')), { retry: false });
    $('[data-role="answer"]').textContent = L('ELI를 불러오지 못했어요.', 'Could not load the ELI.');
    $('[data-role="kpis"]').innerHTML = '';
  }

  segOffs.push(onSeg($('[data-role="period"]'), (v) => { period = v; drawRank(); }));

  // ------------------------------------------------------------ per-venue: trend, weekday, calendar, eli_dest
  async function drawTrend() {
    const box = $('[data-role="trend"]');
    destroyAll(charts);
    const rows = parts ? parts.rows.filter((r) => r.venue_code === venue && r.period_type === 'year_month').sort((a, b) => String(a.period).localeCompare(String(b.period))) : [];
    if (!rows.length) { box.innerHTML = emptyHTML(L('이 행사장의 월별 ELI가 없어요.', 'No monthly ELI for this venue.')); $('[data-role="tr-take"]').textContent = ''; return; }
    const ok = (r) => !r.low_n && isNum(r.eli) && (r.n_nights || 0) >= 10;
    const labels = rows.map((r) => String(r.period).replace('-', '.'));
    const mid = rows.map((r) => (ok(r) ? r.eli : null));
    const lo = rows.map((r) => (ok(r) && r.ci ? r.ci[0] : null));
    const hi = rows.map((r) => (ok(r) && r.ci ? r.ci[1] : null));
    const ys = [...lo, ...hi].filter(isNum);
    const okRows = rows.filter(ok);
    if (okRows.length) {
      const best = okRows.reduce((a, b) => (b.eli > a.eli ? b : a));
      const over = okRows.filter((r) => r.eli >= GOAL).length;
      $('[data-role="tr-take"]').textContent = L(`목표 6%를 넘은 달 ${num(over)}개월 / ${num(okRows.length)}개월 · 최고 ${monthLabel(best.period)} ${pct(best.eli)}`,
        `${num(over)} of ${num(okRows.length)} months above the 6% goal · best ${monthLabel(best.period)} at ${pct(best.eli)}`);
    } else $('[data-role="tr-take"]').textContent = '';
    box.innerHTML = `<div class="cx-chart"><canvas role="img" aria-label="${esc(L(`${vName(venue)} 월별 ELI, ${labels[0]}부터 ${labels[labels.length - 1]}까지. 값은 아래 표에 있어요.`, `${vName(venue)} ELI by month, ${labels[0]} to ${labels[labels.length - 1]}. Values are in the table below.`))}"></canvas></div>`
      + twin(L('표로 보기', 'Show as table'), table([{ key: 'p', label: L('월', 'Month') }, { key: 'n', label: L('행사 밤', 'Event nights'), num: true, fmt: (v) => num(v) }, { key: 'e', label: 'ELI', num: true, fmt: (v, r) => (r.low ? `<span class="muted">${pct(v)}</span>` : pct(v)) },
        { key: 'lo', label: L('95% 하한', '95% low'), num: true, fmt: (v) => pct(v) }, { key: 'hi', label: L('95% 상한', '95% high'), num: true, fmt: (v) => pct(v) }],
      rows.map((r) => ({ p: r.period, n: r.n_nights, e: r.eli, lo: r.ci && r.ci[0], hi: r.ci && r.ci[1], low: !ok(r) })), { label: L('월별 ELI 표', 'Monthly ELI table') }));
    if (!(await ensureLib('Chart')) || !box.isConnected) return;
    const cs = getComputedStyle(el);
    const c1 = cs.getPropertyValue('--cx-c1').trim();
    charts.push(lineChart(box.querySelector('canvas'), {
      labels,
      series: [{ label: 'ELI', data: mid, color: c1, width: 2.5 }],
      band: { lo, hi, color: c1, label: L('95% 구간', '95% interval'), showTip: true },
      refs: [{ y: GOAL, label: L('목표 6%', 'Goal 6%'), color: cs.getPropertyValue('--cx-muted').trim() }, { y: 0, color: cs.getPropertyValue('--cx-border-strong').trim(), dash: [] }],
      yFmt: (v) => `${(v * 100).toFixed(0)}%`, tipFmt: (v) => (isNum(v) ? pct(v) : '—'),
      yMin: Math.max(-0.1, Math.min(-0.02, ...ys)), yMax: Math.min(0.2, Math.max(0.08, ...ys)), beginAtZero: false, xTicks: 12,
    }));
  }

  function drawWeekday() {
    const box = $('[data-role="wd"]');
    const rows = parts ? parts.rows.filter((r) => r.venue_code === venue && r.period_type === 'weekday') : [];
    if (!rows.length) { box.innerHTML = emptyHTML(L('요일별 ELI가 없어요.', 'No weekday ELI.')); $('[data-role="wd-take"]').textContent = ''; return; }
    const svgRows = WD.map(([k, l, le]) => {
      const r = rows.find((x) => String(x.period) === k);
      if (!r) return { label: L(`${l}요일`, le), value: null };
      return { label: L(`${l}요일`, le), sub: L(`${num(r.n_nights)}일`, `${num(r.n_nights)} nights`), value: r.eli, lo: r.ci && r.ci[0], hi: r.ci && r.ci[1], color: r.low_n ? 'var(--cx-c2)' : 'var(--cx-c1)', emph: !r.low_n,
        tip: `${L(`${l}요일`, le)}\nELI ${pct(r.eli)} (95% ${pct(r.ci && r.ci[0])} ~ ${pct(r.ci && r.ci[1])})\n${L(`행사 밤 ${num(r.n_nights)}일`, `${num(r.n_nights)} event nights`)}${r.low_n ? `\n${L('표본 적음', 'Few nights')}` : ''}` };
    });
    const vals = svgRows.flatMap((r) => [r.lo, r.hi]).filter(isNum);
    const okd = svgRows.filter((r) => isNum(r.value) && r.emph);
    if (okd.length) {
      const hi = okd.reduce((a, b) => (b.value > a.value ? b : a));
      const lo2 = okd.reduce((a, b) => (b.value < a.value ? b : a));
      $('[data-role="wd-take"]').textContent = L(`${hi.label}이 가장 높고(${pct(hi.value)}), ${lo2.label}이 가장 낮아요(${pct(lo2.value)})`, `${hi.label} highest (${pct(hi.value)}), ${lo2.label} lowest (${pct(lo2.value)})`);
    } else $('[data-role="wd-take"]').textContent = '';
    box.innerHTML = '<div class="cx-svgbox"></div>';
    fit('wd', box.firstElementChild, (w) => dotWhisker(svgRows, { min: Math.max(-0.1, Math.min(-0.01, ...vals)), max: Math.min(0.2, Math.max(0.07, ...vals)), fmt: (v) => pct(v, 1), refs: [{ v: GOAL }, { v: 0 }], labelW: 80, rowH: 36, valueW: 56, label: L('요일별 ELI', 'ELI by weekday'), width: w }));
  }

  function tierOf(lift) {
    if (!isNum(lift)) return 1;
    if (lift >= 30) return 4;
    if (lift >= 10) return 3;
    if (lift >= 3) return 2;
    return 1;
  }

  let offCal = () => {};
  function drawCal() {
    const box = $('[data-role="cal"]');
    offCal();
    if (!rep) { box.innerHTML = emptyHTML(L('감지된 행사 밤이 없어요.', 'No detected event nights.')); $('[data-role="cal-take"]').textContent = ''; return; }
    const evs = rep.events.filter((e) => String(e.date).startsWith(year));
    const map = new Map(evs.map((e) => [e.date, e]));
    const y = Number(year);
    const jan1 = new Date(Date.UTC(y, 0, 1));
    const startDow = (jan1.getUTCDay() + 6) % 7; // Mon=0
    const days = (Date.UTC(y + 1, 0, 1) - jan1) / 864e5;
    const weeks = Math.ceil((days + startDow) / 7);
    const grid = Array.from({ length: 7 }, () => Array(weeks).fill(null));
    const monthAt = Array(weeks).fill('');
    const mLabel = (mi) => L(`${mi + 1}월`, MON[mi]);
    for (let i = 0; i < days; i++) {
      const d = new Date(jan1.getTime() + i * 864e5);
      const dow = (d.getUTCDay() + 6) % 7;
      const wk = Math.floor((i + startDow) / 7);
      const iso = d.toISOString().slice(0, 10);
      if (d.getUTCDate() === 1) monthAt[wk] = mLabel(d.getUTCMonth()); // one label per month, on the week holding the 1st
      grid[dow][wk] = iso;
    }
    let hottest = null;
    for (const e of evs) if (!hottest || (e.lift || 0) > (hottest.lift || 0)) hottest = e;
    const WDK = WD.map(([, l, le]) => L(l, le));
    const wdOf = (iso) => WDK[(new Date(`${iso}T00:00:00Z`).getUTCDay() + 6) % 7];
    const head = `<tr><th scope="col" class="corner"><span class="sr-only">${esc(L('요일', 'Weekday'))}</span></th>${monthAt.map((m, i) => `<th scope="col"><span aria-hidden="true">${esc(m)}</span><span class="sr-only">${esc(L(`${i + 1}주차`, `Week ${i + 1}`))}</span></th>`).join('')}</tr>`;
    const body = grid.map((row, r) => `<tr><th scope="row">${esc(WDK[r])}</th>${row.map((iso, c) => {
      if (!iso) return '<td class="d off" aria-hidden="true"></td>';
      const e = map.get(iso);
      if (!e) return `<td class="d" data-r="${r}" data-c="${c}" aria-label="${esc(`${iso} ${L('감지 안 됨', 'not detected')}`)}"></td>`;
      const tip = `${iso} (${isEn() ? wdOf(iso) : (e.weekday || WDK[r])})\n${L(`21~23시 승차 ${num(e.board_21_23)}명, 평소 ${num(e.baseline_21_23)}명`, `21–23h boardings ${num(e.board_21_23)}, normally ${num(e.baseline_21_23)}`)} (${isNum(e.lift) ? e.lift.toFixed(1) : '—'}${L('배', '×')})\n${L('행사 확률', 'Event probability')} ${isNum(e.p_event) ? e.p_event.toFixed(2) : '—'}${isNum(e.eli_night) ? ` · ${L('이 밤 ELI', 'ELI that night')} ${pct(e.eli_night)}` : ''}`;
      return `<td class="d" data-r="${r}" data-c="${c}" data-t="${tierOf(e.lift)}"${e === hottest ? ' data-hot' : ''} data-tip="${esc(tip)}" data-tip-strong aria-label="${esc(tip.replace(/\n/g, ', '))}"><i aria-hidden="true"></i></td>`;
    }).join('')}</tr>`).join('');
    const mid = evs.filter((e) => ['화', '수', '목'].includes(e.weekday)).length;
    const byWd = WD.map(([, l, le], i) => ({ l: L(l, le), n: evs.filter((e) => ((new Date(`${e.date}T00:00:00Z`).getUTCDay() + 6) % 7) === i).length }));
    const top = [...evs].sort((a, b) => (b.lift || 0) - (a.lift || 0));
    const st = (rep.venue && rep.venue.primary_station) || '';
    $('[data-role="cal-take"]').textContent = L(`${year}년 ${num(evs.length)}일 감지 · 화~목 ${num(mid)}일 (${pct(evs.length ? mid / evs.length : null, 0)})`, `${num(evs.length)} nights in ${year} · ${num(mid)} on Tue–Thu (${pct(evs.length ? mid / evs.length : null, 0)})`);
    box.innerHTML = `
      <p class="cx-take" style="margin:12px 0">${L(
        `${esc(year)}년 ${esc(st)}에서 행사 밤 <strong class="num">${num(evs.length)}</strong>일을 감지했고, 그중 <strong class="num">${num(mid)}</strong>일이 화~목요일이에요.${hottest ? ` 가장 크게 튄 밤은 ${esc(hottest.date)}(${isNum(hottest.lift) ? hottest.lift.toFixed(0) : '—'}배)예요.` : ''}`,
        `<strong class="num">${num(evs.length)}</strong> event nights detected at ${esc(st)} in ${esc(year)}, <strong class="num">${num(mid)}</strong> of them Tue–Thu.${hottest ? ` The biggest jump was ${esc(hottest.date)} (${isNum(hottest.lift) ? hottest.lift.toFixed(0) : '—'}×).` : ''}`)}</p>
      <div class="cx-cal-wrap"><table class="cx-cal" role="grid" aria-label="${esc(L(`${year}년 감지된 행사 밤 달력. 행 = 요일, 열 = 주. 방향키로 날짜를 옮길 수 있어요.`, `${year} detected event nights. Rows = weekdays, columns = weeks. Use the arrow keys to move between days.`))}"><thead>${head}</thead><tbody>${body}</tbody></table></div>
      <div class="cx-cal-legend"><span>${esc(L('평소 대비 (칸 크기와 진하기)', 'vs normal (cell size and shade)'))}</span><span><i></i>${esc(L('감지 안 됨', 'Not detected'))}</span><span><i data-t="1"></i>${esc(L('3배 미만', 'Under 3×'))}</span><span><i data-t="2"></i>${esc(L('3~10배', '3–10×'))}</span><span><i data-t="3"></i>${esc(L('10~30배', '10–30×'))}</span><span><i data-t="4"></i>${esc(L('30배 이상', '30× or more'))}</span></div>
      ${twin(L(`감지된 밤 ${num(evs.length)}일 전체 (표, 배수 큰 순)`, `All ${num(evs.length)} detected nights (table, largest jump first)`), table([
        { key: 'date', label: L('날짜', 'Date') }, { key: 'weekday', label: L('요일', 'Day'), fmt: (v, r) => esc(isEn() ? wdOf(r.date) : v) },
        { key: 'board_21_23', label: L('21~23시 승차', '21–23h boardings'), num: true, fmt: (v) => num(v) }, { key: 'baseline_21_23', label: L('평소', 'Normal'), num: true, fmt: (v) => num(v) },
        { key: 'lift', label: L('배수', 'Multiple'), num: true, fmt: (v) => (isNum(v) ? `${v.toFixed(1)}${L('배', '×')}` : '—') }, { key: 'p_event', label: L('행사 확률', 'Event prob.'), num: true, fmt: (v) => (isNum(v) ? v.toFixed(2) : '—') },
        { key: 'eli_night', label: L('이 밤 ELI', 'ELI that night'), num: true, fmt: (v) => pct(v) },
      ], top, { label: L('감지된 밤 표', 'Detected nights table') }))}
      ${twin(L('요일별 감지 일수', 'Detected nights by weekday'), table([{ key: 'l', label: L('요일', 'Day') }, { key: 'n', label: L('감지 일수', 'Nights'), num: true, fmt: (v) => num(v) }], byWd, { label: L('요일별 감지 일수 표', 'Nights by weekday table') }))}`;
    offCal = rovingGrid(box.querySelector('table.cx-cal'));
  }

  function drawDest() {
    const box = $('[data-role="dest"]');
    const d = rep && rep.dest;
    if (!d || !isNum(d.eli)) {
      box.innerHTML = emptyHTML(L('이 행사장은 귀가역 기준 체류 값이 아직 없어요.', 'No home-station lingering value for this venue yet.'));
      $('[data-role="dest-take"]').textContent = L('아직 값이 없어요', 'No value yet');
      return;
    }
    const w = Object.entries(d.station_weights || {}).filter(([, x]) => isNum(x)).sort((a, b) => b[1] - a[1]);
    const maxW = Math.max(...w.map(([, x]) => x), 0.0001);
    const arm = d.nights_per_arm && d.nights_per_arm.sd ? d.nights_per_arm.sd['+2pp'] : null;
    const sd = d.per_night_sd && d.per_night_sd.sd;
    const ci = Array.isArray(d.ci) ? d.ci : [];
    $('[data-role="dest-take"]').textContent = L(`${vName(venue)} ${pct(d.eli, 2)} · 귀가역 ${num(w.length)}곳${isNum(arm) ? ` · +2%p 확인에 군당 ${num(arm)}밤` : ''}`,
      `${vName(venue)} ${pct(d.eli, 2)} · ${num(w.length)} home stations${isNum(arm) ? ` · ${num(arm)} nights per arm for +2pp` : ''}`);
    box.innerHTML = `
      <p class="cx-take" style="margin-top:0">${esc(L('고전 ELI 대신, N차로 동선이 실제로 귀가시키는 역들의 23~01시 초과 승차로 재요. 행사장 선택을 따라요.', 'Instead of the classic ELI, this counts 23–01h excess boardings at the stations N-charo routes actually send people home from. Follows the venue picker.'))}</p>
      <div style="display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px"><span class="cx-big">${pct(d.eli, 2)}</span><span class="small muted">${esc(L(`지금 기준값 · 95% 구간 ${pct(ci[0], 2)}~${pct(ci[1], 2)} · 행사 밤 ${num(d.n_nights)}일`, `Current baseline · 95% CI ${pct(ci[0], 2)}–${pct(ci[1], 2)} · ${num(d.n_nights)} event nights`))}</span></div>
      ${w.length ? `<p class="cx-sub-h" style="margin-top:16px">${esc(L('귀가역과 가중치', 'Home stations and weights'))} <span class="muted">· ${esc(L('N차로 패키지가 그 역으로 귀가시키는 비율', 'share of N-charo packages that send people home via each'))}</span></p>
      <ul class="cx-rank">${w.map(([n, x]) => `<li><div class="row"><span class="nm">${esc(n)}</span><span class="v">${pct(x, 0)}</span><span class="share cool" aria-hidden="true"><span style="width:${((x / maxW) * 100).toFixed(1)}%"></span></span></div></li>`).join('')}</ul>` : ''}
      ${isNum(arm) ? `<p class="cx-callout" style="margin-top:12px">${L(`<strong>+2%p를 확인하려면 시범·대조군 각각 약 ${num(arm)}밤</strong>이 필요해요${isNum(sd) ? ` (밤별 표준편차 ${pct(sd, 1)} 기준)` : ''}.`, `<strong>About ${num(arm)} nights per arm</strong> are needed to detect +2pp${isNum(sd) ? ` (per-night SD ${pct(sd, 1)})` : ''}.`)}</p>` : ''}
      <div style="margin-top:12px">${srcs(src('real', ['OA-12921']), src('model', ['engine.router'], d.derivation && d.derivation.method ? d.derivation.method : L('귀가역은 N차로 패키지 동선에서 도출', 'Home stations derived from N-charo package routes')), viaChip(repEnv))}</div>`;
  }

  async function loadVenue() {
    const st = $('[data-role="stations"]');
    const cal = loader($('[data-role="cal"]'), { h: 120 });
    rep = null;
    drawTrend();
    drawWeekday();
    drawRank();
    drawKpis();
    const my = venue;
    await cal.run(() => getVenue(venue), (env) => {
      if (my !== venue) return undefined;
      repEnv = env;
      ctx.note(env);
      rep = venueReport(env.data);
      drawDest();
      const v = rep && rep.venue;
      st.textContent = v ? L(`행사장 역 ${(v.venue_stations || []).join(', ')} · 인근 역 ${(v.neighbour_stations || []).join(', ')}${(v.missing_stations || []).length ? ` · 자료 없음 ${v.missing_stations.join(', ')}` : ''}`,
        `Venue stations ${(v.venue_stations || []).join(', ')} · nearby ${(v.neighbour_stations || []).join(', ')}${(v.missing_stations || []).length ? ` · no data ${v.missing_stations.join(', ')}` : ''}`) : '';
      $('[data-role="cal-src"]').innerHTML = srcs(src('real', ['OA-12921']), src('model', ['p_event ≥ 0.5']), viaChip(repEnv));
      drawCal();
      drawKpis();
      return undefined;
    });
    if (!el.isConnected || my !== venue) return;
    if ($('[data-role="dest"]').querySelector('.cx-skel')) drawDest(); // venue report failed: show the empty state, not a skeleton
    if (!rep) drawKpis();
    $('[data-role="tr-src"]').innerHTML = srcs(src('real', ['OA-12921']), viaChip(envAll));
  }

  segOffs.push(onSeg($('[data-role="venue"]'), (v) => { venue = v; loadVenue(); }));
  segOffs.push(onSeg($('[data-role="year"]'), (v) => { year = v; drawCal(); if (!rep || !rep.dest || !rep.dest.nights_per_arm) drawKpis(); }));

  await loadVenue();
  return () => { destroyAll(charts); Object.values(svgOff).forEach((f) => f()); offCal(); segOffs.forEach((f) => f()); };
}
