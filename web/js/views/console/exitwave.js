// 혼잡 분산 > 퇴장 파동 (행사 주최용). POST /api/exit-waves {venue_code, attendance, end_time, sections, event_id}
// KPI row (managed release vs coupon-led release), one primary chart (station queue), and folds: the section
// release schedule with coupon alleys, station capacity, clearing time, assumptions.
import { esc, num, pct, won, wonParts, wonShort, isNum, isEn, L, hm, md, kpi, kpis, skelKpis, delta, src, srcs, viaChip, table, twin, skel, emptyHTML, errorHTML, ensureLib, viewHead, fold, folds } from './shared.js';
import { lineChart, destroyAll } from '../../charts.js';
import { AREA_DEFAULTS, getEvents, getExitWaves, exitParts } from './data.js';
import { loadOrgEvents, pickEvent, evName, stripHTML } from './eventsel.js';

export async function mount(el, ctx) {
  const charts = [];
  const def = AREA_DEFAULTS[ctx.area] || AREA_DEFAULTS.jamsil;

  el.innerHTML = `
    ${viewHead(L('퇴장 파동', 'Exit waves'))}
    <form class="cx-bar" data-role="form" aria-label="${esc(L('퇴장 계획 조건', 'Exit plan settings'))}">
      <label class="cx-field">${esc(L('행사', 'Event'))}<select class="cx-select" name="ev"><option>${esc(L('불러오는 중…', 'Loading…'))}</option></select></label>
      <label class="cx-field half">${esc(L('관객 수', 'Attendance'))}<input class="cx-input num" name="att" type="number" inputmode="numeric" min="100" max="120000" step="500" required></label>
      <label class="cx-field half">${esc(L('종료 시각', 'End time'))}<input class="cx-input num" name="end" type="time" required></label>
      <div style="display:flex;flex-wrap:nowrap;align-items:flex-end;gap:12px;flex:1 1 auto">
        <label class="cx-field">${esc(L('구역 수', 'Sections'))}<select class="cx-select" name="sec">${[4, 5, 6, 7, 8].map((n) => `<option value="${n}"${n === 6 ? ' selected' : ''}>${n}${esc(L('개', ''))}</option>`).join('')}</select></label>
        <button type="submit" class="cx-btn">${esc(L('퇴장 계획 계산', 'Plan the exit'))}</button>
      </div>
      <p class="cx-params" data-role="venue"></p>
    </form>
    <div data-role="ev-strip"></div>
    <div data-role="kpis">${skelKpis(4)}</div>
    <section class="cx-card" aria-labelledby="ex-q-h">
      <div class="cx-card-head"><div><h3 id="ex-q-h">${esc(L('역 승강장 대기 줄', 'Station platform queue'))}</h3><p class="cx-take" data-role="q-take"></p></div></div>
      <div class="cx-keys"><span><i style="--k:var(--cx-c2)"></i>${esc(L('동시 퇴장 (지금)', 'All at once (today)'))}</span><span><i style="--k:var(--cx-c1)"></i>${esc(L('구역별 퇴장 (관리형)', 'Section waves (managed)'))}</span><span><i class="dash" style="--k:var(--cx-c1)"></i>${esc(L('쿠폰으로 자발 대기 (예상)', 'Coupon-led waiting (expected)'))}</span></div>
      <div data-role="q">${skel(300)}</div>
      <div class="cx-card-foot"><span class="cx-note">${esc(L('5분 간격 값이라 최대치가 조금 낮게 보여요.', 'Values are every 5 minutes, so peaks look slightly lower.'))}</span><span data-role="q-src"></span></div>
    </section>
    ${folds([
      fold({ title: L('구역별 퇴장 시각과 쿠폰 골목', 'Release time and coupon alley by section'), subRole: 'g-sub', sub: '', body: '<div data-role="g"></div>' }),
      fold({ title: L('역 처리용량', 'Station capacity'), subRole: 'st-sub', sub: '', body: '<div class="cx-stack" data-role="st"></div>' }),
      fold({ title: L('줄이 다 빠지는 시간', 'Time to clear the queue'), subRole: 'cl-sub', sub: '', body: '<div class="cx-stack" data-role="cl"></div>' }),
      fold({ title: L('가정', 'Assumptions'), sub: esc(L('열차 배차·편성·승차 가능 비율, 도보 속도, 쿠폰 수용률', 'Train headways and cars, boarding share, walking speed, coupon uptake')), body: '<div data-role="as"></div>' }),
    ])}`;
  const $ = (s) => el.querySelector(s);
  const form = $('[data-role="form"]');
  const cs = getComputedStyle(el);
  const col = (n) => cs.getPropertyValue(n).trim();

  const evEnv = await getEvents(ctx.area).catch(() => null);
  const events = (evEnv && Array.isArray(evEnv.data) ? evEnv.data : []).filter((e) => e.venue_code);
  // 주최사로 로그인해 있으면 콘솔 맨 위에서 고른 행사(시연·동반 행사)를 맨 앞에 두고, 같은 밤 행사를 함께 계산한다(#95).
  let orgId = null;
  let orgArea = ctx.area;
  try {
    const o = await loadOrgEvents();
    const id = pickEvent(o.events, o.defaultId);
    const e = o.events.find((x) => x.id === id);
    if (e) { orgId = e.id; orgArea = o.area; events.unshift({ id: e.id, title: evName(e), venue_name: e.venue, venue_code: e.venue_code, expected_attendance: e.attendance, end: e.end }); }
  } catch (_) { /* 로그인 전이면 저장된 행사만 */ }
  if (!el.isConnected) return () => {};
  const pickedId = orgId || def.event;
  form.ev.innerHTML = events.length ? events.map((e) => `<option value="${esc(e.id)}"${e.id === pickedId ? ' selected' : ''}>${esc(e.title)} · ${esc(e.venue_name || e.venue_code)}</option>`).join('') : `<option value="">${esc(def.venue)}</option>`;
  function fillFromEvent() {
    const e = events.find((x) => x.id === form.ev.value);
    if (!e) return;
    form.att.value = e.expected_attendance || 10000;
    form.end.value = hm(e.end);
    $('[data-role="venue"]').textContent = `${e.venue_name || e.venue_code} · ${md(e.end)}`;
  }
  fillFromEvent();

  function body() {
    const e = events.find((x) => x.id === form.ev.value) || {};
    const date = (e.end || '2026-12-12T21:00:00+09:00').slice(0, 10);
    const [hh, mm] = String(form.end.value || '21:00').split(':');
    let d = date;
    if (Number(hh) < 5 && e.end && Number(hm(e.end).slice(0, 2)) >= 12) { const x = new Date(`${date}T00:00:00+09:00`); x.setDate(x.getDate() + 1); d = x.toISOString().slice(0, 10); }
    const org = !!orgId && e.id === orgId; // 시연·동반 행사는 서버가 기준 행사로 장소를 정하므로 venue_code 를 보내지 않는다
    return { ...(org ? {} : { venue_code: e.venue_code || def.venue }), attendance: Math.max(100, Math.min(120000, Number(form.att.value) || 10000)), end_time: `${d}T${hh.padStart(2, '0')}:${(mm || '00').padStart(2, '0')}:00+09:00`, sections: Number(form.sec.value) || 6, event_id: e.id || null, ...(org ? { with_concurrent: true } : {}) };
  }

  const P = () => L('명', '');
  function drawKpis(x, env) {
    const a = x.allAtOnce || {};
    const w = x.waves || {};
    const ex = x.expected || {};
    const ev = src('sim', ['engine.exitwave'], L('유체 대기행렬 + 선형계획(HiGHS)', 'Fluid queue + linear programme (HiGHS)')) + viaChip(env);
    const uptake = src('assumed', [], L('보상 r에 수용률 1 − 0.96·exp(−r/4,559원), 고베 설문(500엔 이하 보상에 65% 이상 수긍)을 참고한 가정', 'Uptake 1 − 0.96·exp(−r/₩4,559) for reward r, an assumption based on a Kobe survey (65%+ accepted ≤¥500)'));
    const bud = wonParts(x.budget);
    $('[data-role="kpis"]').innerHTML = kpis([
      kpi({ label: L('역 최대 대기 줄 · 구역별 퇴장', 'Peak station queue · section waves'), key: true, value: num(w.queue_max), unit: P(),
        delta: delta(a.queue_max, w.queue_max, { lowerIsBetter: true }), base: L(`동시 퇴장 ${num(a.queue_max)}명 · 관리형(모든 구역이 안내를 따름)`, `All at once ${num(a.queue_max)} · managed (every section follows the plan)`), ev }),
      kpi({ label: L('쿠폰 자발형 최대 줄 (예상)', 'Peak queue, coupon-led (expected)'), value: num(ex.queue_max), unit: P(),
        delta: delta(a.queue_max, ex.queue_max, { lowerIsBetter: true }), base: L('늦게 나가는 구역에 골목 쿠폰만 줄 때 · 수용률 가정', 'Only alley coupons for later sections · uptake assumed'), ev: src('sim', ['engine.exitwave']) + uptake + viaChip(env) }),
      // 막차 뒤로 넘어가면 서버가 대기 시간을 null 로 준다(#121·#122): 숫자 대신 '막차 이후 처리 불가'
      kpi({ label: L('평균 대기 시간 · 구역별 퇴장', 'Average wait · section waves'), value: isNum(w.avg_wait_min) ? num(w.avg_wait_min, 1) : L('막차 이후 처리 불가', 'Not cleared before last train'), unit: isNum(w.avg_wait_min) ? L('분', 'min') : '',
        delta: delta(a.avg_wait_min, w.avg_wait_min, { lowerIsBetter: true }), base: L(`동시 퇴장 ${num(a.avg_wait_min, 1)}분 · 관리형`, `All at once ${num(a.avg_wait_min, 1)} min · managed`), ev }),
      kpi({ label: L('쿠폰 예상 지출', 'Expected coupon spend'), value: esc(bud.v), unit: bud.u,
        base: x.queueCost ? L(`줄 대기 비용 ${wonShort(x.queueCost.all_at_once)} → ${wonShort(x.queueCost.waves_expected)} · 수용률 가정`, `Queue cost ${wonShort(x.queueCost.all_at_once)} → ${wonShort(x.queueCost.waves_expected)} · uptake assumed`) : L('수용률 가정', 'Uptake assumed'),
        ev: src('assumed', [], L(`대기 1분 = ${num(x.queueCost && x.queueCost.vot_wait_won_per_min)}원. 보상 r에 수용률 1 − 0.96·exp(−r/4,559원), 고베 설문(500엔 이하 보상에 65% 이상 수긍)을 참고한 가정`, `1 min of waiting = ₩${num(x.queueCost && x.queueCost.vot_wait_won_per_min)}. Uptake 1 − 0.96·exp(−r/₩4,559), an assumption based on a Kobe survey (65%+ accepted ≤¥500)`)) + viaChip(env) }),
    ]);
  }

  async function drawQueue(x, env) {
    const box = $('[data-role="q"]');
    destroyAll(charts);
    const tl = x.timeline;
    if (!tl.length) { box.innerHTML = emptyHTML(L('대기 줄 시계열이 없어요.', 'No queue time series.')); return; }
    let last = -1;
    tl.forEach((p, i) => { if ((p.queue_all_at_once || 0) > 0 || (p.queue_expected || 0) > 0) last = i; });
    const cut = Math.max(12, last + 3);
    const rows = tl.slice(0, Math.min(tl.length, cut));
    const labels = rows.map((p) => hm(p.t));
    const a = rows.map((p) => p.queue_all_at_once);
    const w = rows.map((p) => p.queue_waves);
    const e = rows.map((p) => p.queue_expected);
    const qa = x.allAtOnce && isNum(x.allAtOnce.queue_max) ? x.allAtOnce.queue_max : Math.max(...a.filter(isNum));
    const qw = x.waves && isNum(x.waves.queue_max) ? x.waves.queue_max : Math.max(...w.filter(isNum));
    const qe = x.expected && isNum(x.expected.queue_max) ? x.expected.queue_max : Math.max(...e.filter(isNum));
    $('[data-role="q-take"]').innerHTML = L(`동시에 내보내면 줄이 최대 ${num(qa)}명까지 늘지만, 구역별로 나눠 내보내면 <strong>${num(qw)}명</strong>에서 멈춰요. 쿠폰만 주면 ${num(qe)}명으로 예상해요.`,
      `Releasing everyone at once builds a queue of up to ${num(qa)}; section waves stop it at <strong>${num(qw)}</strong>. Coupons alone are expected to hold it at ${num(qe)}.`);
    $('[data-role="q-src"]').innerHTML = srcs(src('sim', ['engine.exitwave']), viaChip(env));
    box.innerHTML = `<div class="cx-chart"><canvas role="img" aria-label="${esc(L(`역 대기 줄 시간대별 변화. 동시 퇴장 최대 ${num(qa)}명, 구역별 퇴장 최대 ${num(qw)}명. 값은 아래 표에 있어요.`, `Station queue over time: all at once peaks at ${num(qa)}, section waves at ${num(qw)}. Values in the table below.`))}"></canvas></div>`
      + twin(L('표로 보기', 'Show as table'), table([{ key: 't', label: L('시각', 'Time'), fmt: (v) => `<span class="nw">${esc(v)}</span>` }, { key: 'a', label: L('동시 퇴장', 'All at once'), num: true, fmt: (v) => num(v) }, { key: 'w', label: L('구역별 퇴장', 'Section waves'), num: true, fmt: (v) => num(v) }, { key: 'e', label: L('쿠폰 자발형', 'Coupon-led'), num: true, fmt: (v) => num(v) }, { key: 'c', label: L('처리용량(5분)', 'Capacity (5 min)'), num: true, fmt: (v) => num(v) }],
        rows.map((p, i) => ({ t: labels[i], a: a[i], w: w[i], e: e[i], c: p.capacity })), { label: L('대기 줄 표', 'Queue table') }));
    if (!(await ensureLib('Chart')) || !box.isConnected) return;
    charts.push(lineChart(box.querySelector('canvas'), {
      labels,
      series: [
        { label: L('동시 퇴장', 'All at once'), data: a, color: col('--cx-c2') },
        { label: L('구역별 퇴장', 'Section waves'), data: w, color: col('--cx-c1'), width: 2.5 },
        { label: L('쿠폰 자발형(예상)', 'Coupon-led'), data: e, color: col('--cx-c1'), dash: [5, 4] },
      ],
      yFmt: (v) => num(v), tipFmt: (v) => `${num(v)}${P()}`, xTicks: 10,
    }));
  }

  function drawStation(x) {
    const s = x.station;
    const box = $('[data-role="st"]');
    if (!s) { box.innerHTML = emptyHTML(L('역 정보가 없어요.', 'No station data.')); $('[data-role="st-sub"]').textContent = ''; return; }
    const lines = s.capacity_per_line_per_min ? Object.entries(s.capacity_per_line_per_min) : [];
    const lineName = (l) => L(`${l}호선`, `Line ${l}`);
    $('[data-role="st-sub"]').textContent = L(`${s.name}역 · 15분에 ${num(s.capacity_per_15min)}명(보수적 가정) · 행사장에서 도보 ${num(s.walk_min_from_venue, 1)}분`, `${s.name} · ${num(s.capacity_per_15min)} per 15 min (conservative assumption) · ${num(s.walk_min_from_venue, 1)} min walk from the venue`);
    box.innerHTML = `
      <p class="cx-name">${esc(L(`${s.name}역`, s.name))} <span class="muted small">${esc((s.lines || []).map(lineName).join(' · '))}</span></p>
      <div class="cx-metrics">
        <div><span class="lb">${esc(L('처리용량', 'Capacity'))}</span><span class="v">${num(s.capacity_per_15min)}</span><span class="lb">${esc(L('명 / 15분', 'people / 15 min'))}</span></div>
        <div><span class="lb">${esc(L('평소 승차', 'Usual boardings'))}</span><span class="v">${num(s.background_per_min, 1)}</span><span class="lb">${esc(L('명 / 분', 'people / min'))}</span></div>
        <div><span class="lb">${esc(L('행사장에서 도보', 'Walk from venue'))}</span><span class="v">${num(s.walk_min_from_venue, 1)}</span><span class="lb">${esc(L('분', 'min'))}</span></div>
      </div>
      ${lines.length ? table([{ key: 'l', label: L('호선', 'Line') }, { key: 'c', label: L('분당 처리', 'Per minute'), num: true, fmt: (v) => `${num(v, 1)}${esc(L('명', ''))}` }], lines.map(([l, c]) => ({ l: lineName(l), c })), { label: L('호선별 처리용량 표', 'Capacity by line') }) : ''}
      ${(s.last_trains || []).length ? `<p class="cx-note">${esc(L('막차', 'Last trains'))}: ${s.last_trains.map((t) => `${esc(t.to)} ${esc(t.time)}`).join(', ')}</p>` : ''}
      ${x.lp ? `<div><p class="cx-note"><b>${esc(L(x.lp.label || '연속 완화 비교값', x.lp.label_en || x.lp.label || 'Continuous-relaxation reference value'))}${x.lp.is_guaranteed_lower_bound === false ? esc(L(' (최대 줄의 하한 아님)', ' (not a guaranteed lower bound)')) : ''}</b>: ${esc(L(`최대 줄 ${num(x.lp.queue_max)}명`, `peak queue ${num(x.lp.queue_max)}`))}${x.waves && isNum(x.waves.queue_max) ? esc(L(` (실제 운영안인 구역별 퇴장은 ${num(x.waves.queue_max)}명)`, ` (the operable section plan: ${num(x.waves.queue_max)})`)) : ''}</p>${x.lp.note ? `<p class="cx-note">${esc(x.lp.note)}</p>` : ''}</div>` : ''}
      ${srcs(src('real', ['OA-12921', 'transit.json']), src('assumed', [], L('열차 배차·편성·승차 가능 비율', 'Headways, cars, boarding share')))}`;
  }

  function drawClear(x, env) {
    const a = x.allAtOnce || {};
    const w = x.waves || {};
    const ex = x.expected || {};
    const f = x.feas;
    $('[data-role="cl-sub"]').textContent = L(`구역별 퇴장 ${num(w.clear_min)}분 · 동시 퇴장 ${num(a.clear_min)}분`, `Section waves ${num(w.clear_min)} min · all at once ${num(a.clear_min)} min`);
    $('[data-role="cl"]').innerHTML = `
      <div class="cx-metrics">
        <div><span class="lb">${esc(L('구역별 퇴장', 'Section waves'))}</span><span class="v">${num(w.clear_min)}</span><span class="lb">${esc(L('분', 'min'))}</span></div>
        <div><span class="lb">${esc(L('동시 퇴장', 'All at once'))}</span><span class="v">${num(a.clear_min)}</span><span class="lb">${esc(L('분', 'min'))}</span></div>
        ${isNum(ex.clear_min) ? `<div><span class="lb">${esc(L('쿠폰 자발형', 'Coupon-led'))}</span><span class="v">${num(ex.clear_min)}</span><span class="lb">${esc(L('분', 'min'))}</span></div>` : ''}
        ${f && isNum(f.min_clear_min_at_capacity) ? `<div><span class="lb">${esc(L('용량 한계', 'Capacity limit'))}</span><span class="v">${num(f.min_clear_min_at_capacity, 0)}</span><span class="lb">${esc(L('분', 'min'))}</span></div>` : ''}
      </div>
      ${f && f.note ? `<p class="cx-note">${esc(f.note)}${isNum(f.queue_free_possible) || typeof f.queue_free_possible === 'boolean' ? ` · ${esc(f.queue_free_possible ? L('줄 없이 보낼 수 있어요', 'a queue-free release is possible') : L('줄 없이 보낼 수는 없어요', 'a queue-free release is not possible'))}` : ''}</p>` : ''}
      ${isNum(w.queue_mean) || isNum(a.queue_mean) ? `<p class="cx-note">${esc(L(`평균 줄 ${num(a.queue_mean)}명 → ${num(w.queue_mean)}명`, `Average queue ${num(a.queue_mean)} → ${num(w.queue_mean)}`))}</p>` : ''}
      ${srcs(src('sim', ['engine.exitwave']), viaChip(env))}`;
  }

  function drawGantt(x, env) {
    const box = $('[data-role="g"]');
    const secs = x.sections;
    if (!secs.length) { box.innerHTML = emptyHTML(L('구역 계획이 없어요.', 'No section plan.')); $('[data-role="g-sub"]').textContent = ''; return; }
    const egress = (x.params && x.params.egress_min) || 8;
    const span = Math.max(30, ...secs.map((s) => (s.release_offset_min || 0) + egress + (s.walk_min || 0))) + 5;
    const p = (m) => `${Math.max(0, Math.min(100, (m / span) * 100)).toFixed(2)}%`;
    const t0 = new Date(x.end).getTime();
    const tAt = (m) => hm(new Date(t0 + m * 60000).toISOString());
    const ticks = [];
    for (let m = 0; m <= span; m += span > 60 ? 15 : 10) ticks.push(m);
    const late = secs.filter((s) => (s.release_offset_min || 0) > 0);
    const withCoupon = secs.filter((s) => s.coupon);
    const maxOff = Math.max(0, ...secs.map((s) => s.release_offset_min || 0));
    $('[data-role="g-sub"]').textContent = L(`${secs.length}개 구역 중 ${late.length}개를 최대 ${num(maxOff)}분 늦게, ${withCoupon.length}개 구역에 골목 쿠폰`, `${late.length} of ${secs.length} sections released up to ${num(maxOff)} min later; ${withCoupon.length} get alley coupons`);
    box.innerHTML = `
      <p class="cx-take" style="margin-bottom:16px">${esc(L(`${secs.length}개 구역 중 ${late.length}개 구역을 최대 ${num(maxOff)}분 늦게 내보내고, 늦게 나가는 ${withCoupon.length}개 구역에는 근처 골목 쿠폰을 줘요.`, `${late.length} of ${secs.length} sections leave up to ${num(maxOff)} minutes later; the ${withCoupon.length} later sections get a coupon for a nearby alley.`))}</p>
      <div class="cx-gantt" role="table" aria-label="${esc(L('구역별 퇴장 계획', 'Release plan by section'))}">
        <div role="row" style="display:contents"><span class="hd" role="columnheader">${esc(L('구역', 'Section'))}</span><span class="hd" role="columnheader">${esc(L(`퇴장 시각 (막대 = 퇴장 ${num(egress)}분 + 역까지 도보, 점선 = 지금처럼 동시 퇴장)`, `Release (bar = ${num(egress)} min egress + walk to the station, dashed = all at once as today)`))}</span><span class="hd cph" role="columnheader">${esc(L('쿠폰 골목', 'Coupon alley'))}</span></div>
        ${secs.map((s) => {
          const off = s.release_offset_min || 0;
          const c = s.coupon;
          const lbl = `${esc(hm(s.release_time))}${off ? ` · +${off}${esc(L('분', 'm'))}` : ''}`;
          return `<div role="row" style="display:contents">
            <span role="rowheader"><b>${esc(s.id)}</b><br><span class="small muted num nw">${num(s.size)}${esc(L('명', ''))}</span></span>
            <span class="lane" role="cell" data-tip="${esc(L(`${s.id} · ${num(s.size)}명\n${hm(s.release_time)} 퇴장 시작${off ? ` (${off}분 늦게)` : ''}\n역 도착 ${hm(s.station_arrival_from)}부터 · 도보 ${num(s.walk_min, 1)}분`, `${s.id} · ${num(s.size)} people\nLeaves ${hm(s.release_time)}${off ? ` (${off} min later)` : ''}\nAt the station from ${hm(s.station_arrival_from)} · ${num(s.walk_min, 1)} min walk`))}" data-tip-strong tabindex="0">
              <span class="bar base" style="left:0;width:${p(egress + (s.walk_min || 0))}" aria-hidden="true"></span>
              <span class="bar" style="left:${p(off)};width:${p(egress + (s.walk_min || 0))}" aria-hidden="true"></span>
              ${(off + egress + (s.walk_min || 0)) / span > 0.72
                ? `<span class="t l" style="right:calc(100% - ${p(off)} + 2px)">${lbl}</span>`
                : `<span class="t" style="left:calc(${p(off + egress + (s.walk_min || 0))} + 2px)">${lbl}</span>`}
            </span>
            <span class="cp" role="cell">${c ? `<b>${esc(c.alley_name)}</b> · ${esc(won(c.value_won))}<br><span class="small muted">${esc(L(`수용 예상 ${pct(c.expected_uptake, 0)} · 출구에서 ${num(c.walk_min_from_gate, 0)}분 · ${hm(c.valid_from)}~${hm(c.valid_until)}`, `uptake ${pct(c.expected_uptake, 0)} · ${num(c.walk_min_from_gate, 0)} min from the gate · ${hm(c.valid_from)}–${hm(c.valid_until)}`))}</span>` : `<span class="muted small">${esc(L('바로 퇴장 (쿠폰 없음)', 'Leaves right away (no coupon)'))}</span>`}</span>
          </div>`;
        }).join('')}
        <div class="axis" aria-hidden="true">${ticks.map((m) => `<span style="left:${p(m)}">${esc(tAt(m))}</span>`).join('')}</div>
      </div>
      ${twin(L('표로 보기', 'Show as table'), table([
        { key: 'id', label: L('구역', 'Section') }, { key: 'size', label: L('인원', 'People'), num: true, fmt: (v) => num(v) }, { key: 'release_time', label: L('퇴장 시작', 'Leaves'), fmt: (v) => `<span class="nw">${esc(hm(v))}</span>` },
        { key: 'release_offset_min', label: L('늦춤', 'Delay'), num: true, fmt: (v) => `${num(v || 0)}${esc(L('분', ' min'))}` }, { key: 'walk_min', label: L('역까지 도보', 'Walk to station'), num: true, fmt: (v) => `${num(v, 1)}${esc(L('분', ' min'))}` },
        { key: 'coupon', label: L('쿠폰 골목', 'Coupon alley'), fmt: (v) => (v ? `${esc(v.alley_name)} ${esc(won(v.value_won))}` : '—') }, { key: 'coupon', label: L('수용 예상', 'Uptake'), num: true, fmt: (v) => (v ? pct(v.expected_uptake, 0) : '—') },
      ], secs, { label: L('구역별 퇴장 계획 표', 'Release plan table') }))}
      <div style="margin-top:12px">${srcs(src('sim', ['engine.exitwave']), src('model', ['alley-gbm-v2'], L('쿠폰 골목 = 잠재력 점수 높은 확산 골목', 'Coupon alley = high-potential dispersal alley')), viaChip(env))}</div>`;
  }

  function drawAssume(x) {
    $('[data-role="as"]').innerHTML = x.assumptions.length
      ? `<ul class="cx-list-plain">${x.assumptions.map((a) => `<li>${esc(a)}</li>`).join('')}</ul>`
      : emptyHTML(L('가정 목록이 없어요.', 'No assumptions listed.'));
  }

  async function run() {
    const b = body();
    const btn = form.querySelector('button[type="submit"]');
    btn.disabled = true;
    ['kpis', 'q', 'g', 'st'].forEach((k) => $(`[data-role="${k}"]`).classList.add('cx-stale'));
    let env;
    try {
      env = await getExitWaves(b);
      ctx.note(env);
    } catch (err) {
      ['kpis', 'q', 'g', 'st'].forEach((k) => $(`[data-role="${k}"]`).classList.remove('cx-stale'));
      $('[data-role="kpis"]').innerHTML = errorHTML(err, { retry: false });
      $('[data-role="answer"]').textContent = L('퇴장 계획을 계산하지 못했어요.', 'Could not plan the exit.');
      btn.disabled = false;
      return;
    }
    btn.disabled = false;
    if (!el.isConnected) return;
    ['kpis', 'q', 'g', 'st'].forEach((k) => $(`[data-role="${k}"]`).classList.remove('cx-stale'));
    const x = exitParts(env.data);
    if (!x) { $('[data-role="kpis"]').innerHTML = emptyHTML(L('결과 형식을 읽지 못했어요.', 'Could not read the result.')); return; }
    const r = x.reduction || {};
    const mismatch = env.via !== 'live' && (env.data.attendance !== b.attendance || env.data.venue_code !== b.venue_code);
    $('[data-role="answer"]').innerHTML = L(
      `${esc(x.venue)} 관객 ${num(x.attendance)}명을 ${num(x.sections.length)}개 구역으로 나눠 내보내면 역 최대 대기 줄이 <strong>${pct(r.queue_max_pct, 0)}</strong> 짧아져요(관리형). 쿠폰만 주면 <strong>${pct(r.queue_max_pct_expected, 0)}</strong>로 예상해요. <span class="muted">관객 전원이 몇 분 안에 한 역으로 가는 가정 기반 스트레스 시나리오이며, 실측 대기열은 없어요.</span>`,
      `Releasing ${num(x.attendance)} fans of ${esc(x.venue)} in ${num(x.sections.length)} sections cuts the peak station queue by <strong>${pct(r.queue_max_pct, 0)}</strong> (managed). Coupons alone are expected to cut it by <strong>${pct(r.queue_max_pct_expected, 0)}</strong>. <span class="muted">An assumption-based stress scenario in which every attendee heads to one station within minutes; no queue was measured.</span>`)
      + (mismatch ? ` <span class="muted">${esc(L('입력한 조건 대신 저장된 계획을 보여 줘요.', 'Showing a saved plan instead of the entered settings.'))}</span>` : '');
    drawKpis(x, env);
    drawStation(x);
    drawClear(x, env);
    drawGantt(x, env);
    drawAssume(x);
    $('[data-role="ev-strip"]').innerHTML = b.with_concurrent ? stripHTML(env.data.concurrent_events, orgArea) : '';
    await drawQueue(x, env);
  }

  form.ev.addEventListener('change', () => { fillFromEvent(); run(); });
  form.addEventListener('submit', (e) => { e.preventDefault(); run(); });
  await run();
  return () => destroyAll(charts);
}
