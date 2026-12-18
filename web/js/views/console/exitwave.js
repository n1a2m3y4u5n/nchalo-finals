// 퇴장 파동 (확인 29 · B안, 행사 주최용). POST /api/exit-waves {venue_code, attendance, end_time, sections, event_id}
// 위에서부터: 한 줄 조건 → 한꺼번에 / 나눠서(추천) / 쿠폰만 비교표 → 구역별 퇴장 시각(쿠폰 골목 포함) → 5분마다 역 도착.
// 오른쪽 열은 콘솔 틀의 <aside data-role="cx-ai-slot">가 맡는다(AI 상담은 따로 만든다).
import { esc, num, pct, won, wonShort, isNum, hm, md, L, skel, emptyHTML, errorHTML, viewHead, fitSvg } from './shared.js';
import { AREA_DEFAULTS, getEvents, getExitWaves, exitParts } from './data.js';
import { pickEvent as pickTonight } from './tonight.js';
import { ganttHTML, arrivalsSVG, trimTimeline } from './cx-charts.js';

const mins = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 60000);
const short = (nm) => String(nm || '').replace(/\s*출입구$/, '');
const secNo = (id) => { const m = /(\d+)/.exec(String(id || '')); return m ? Number(m[1]) : id; };
const alleyOf = (nm) => (/골목/.test(nm) ? nm : `${nm} 골목상권`);
const f1 = (v) => (isNum(v) ? String(Math.round(v * 10) / 10).replace(/\.0$/, '') : null);
const wonCell = (n) => (isNum(n) ? (n === 0 ? '0원' : n >= 1e8 ? wonShort(n) : n >= 1e4 ? `${num(Math.round(n / 1e4))}만원` : won(n)) : '—');
// 저장된 목 응답이나 예전 서버 응답에 내부 파일명·영문 키·수식이 남아 있으면 한국어로 풀어 쓴다
export function cleanAssumption(s) {
  let t = String(s || '');
  if (!/(transit\.json|last_trains|all_at_once|lp_bound|uptake_sensitivity|expected_compliance|exp\(|min\(|linger|OA-\d+|Σ)/.test(t)) return t;
  if (/승강장 처리용량\s*=/.test(t)) {
    return '승강장 처리용량은 각 호선의 양방향 열차 횟수와 칸 수, 칸당 정원 160명, 열차당 추가로 탈 수 있는 비율 50%(혼잡도 한계 150%에서 도착 열차 탑승률 100%를 뺀 값)을 곱해 합산해요. 2호선(5분 간격·10량) 기준 시간당 19,200명이며, 종합운동장역 2호선 실측 최대 시간당 승차 인원(2023년 6월 30일 18,966명·2025년 5월 7일 14,818명) 이상이에요.';
  }
  if (/유효 처리용량\s*=\s*min\(/.test(t)) {
    return '환승역은 관객이 몰리는 호선 비율에 따라 가장 먼저 포화되는 호선을 기준으로 유효 처리용량을 계산해요. 올림픽공원역은 9호선 72%·5호선 28%, 종합운동장역은 2호선 96%·9호선 4% 비중을 적용했고, 호선별 혼잡 자료가 없는 역은 각 호선 처리용량을 더했어요.';
  }
  if (/수용률\s*=.*exp\(/.test(t)) {
    return '쿠폰 금액 후보는 0, 2,000, 3,000, 4,000, 5,000원이에요. 보상 없이 남는 비율은 4%로 두고, 금액이 커질수록 수용률이 완만하게 올라 약 4,600원(500엔)에서 65%에 이르도록 설정한 참고 시나리오예요(고베 설문 결과를 참고한 가정이며 원문 수식은 아니에요). 쿠폰 금액은 역 대기 비용(1인당 분당 400원, 시간당 12,000원에 대기 가중치 2배 적용)과 예상 쿠폰 지출을 합쳐 가장 적은 쪽으로 골라요.';
  }
  t = t
    .replace(/\s*\(transit\.json\s+last_trains\)/g, ' (저장된 역별 막차 시각 기준)')
    .replace(/transit\.json\s*시간대별\s*승하차\s*[×x]\s*0\.5/g, '저장된 시간대별 승하차 인원의 50%')
    .replace(/transit\.json/g, '저장된 지하철 시간표')
    .replace(/last_trains/g, '역별 막차 시각')
    .replace(/\(all_at_once\)/g, '')
    .replace(/all_at_once/g, '한꺼번에 퇴장')
    .replace(/\(lp_bound\)/g, '')
    .replace(/lp_bound/g, '연속 완화 비교값')
    .replace(/waves_expected_compliance\.no_reward_uptake_sensitivity\s*에\s*있다/g, '별도 민감도 항목으로 함께 계산해 두었어요')
    .replace(/expected_compliance_no_reward|no_reward_uptake_sensitivity|uptake_sensitivity/g, '무보상 수용률 민감도')
    .replace(/\(E2,\s*linger\s*v2\)/gi, '')
    .replace(/,\s*OA-\d+/g, '')
    .replace(/\(OA-\d+\)/g, '');
  return t.replace(/\s{2,}/g, ' ').trim();
}

export async function mount(el, ctx) {
  const def = AREA_DEFAULTS[ctx.area] || AREA_DEFAULTS.jamsil;
  const offs = [];
  el.innerHTML = `
    <div class="c29-top"><div class="c29-top-l">${viewHead('퇴장 파동', '')}</div><button type="button" class="c29-btn ghost" data-act="cond" aria-expanded="false" aria-controls="c29-cond">조건 바꾸기</button></div>
    <form class="c29-cond" id="c29-cond" data-role="form" aria-label="퇴장 계획 조건" hidden>
      <label>행사<select name="ev"><option>불러오는 중…</option></select></label>
      <label>관객 수<input name="att" type="number" inputmode="numeric" min="100" max="120000" step="500" required></label>
      <label>종료 시각<input name="end" type="time" required></label>
      <label>구역 수<select name="sec">${[4, 5, 6, 7, 8].map((n) => `<option value="${n}"${n === 6 ? ' selected' : ''}>${n}개</option>`).join('')}</select></label>
      <button type="submit" class="c29-btn pri">계산</button>
    </form>
    <div data-role="out" class="c29-out">${skel(120, 3)}</div>`;
  const $ = (s) => el.querySelector(s);
  const form = $('[data-role="form"]');
  const condBtn = $('[data-act="cond"]');
  condBtn.addEventListener('click', () => { const open = form.hidden; form.hidden = !open; condBtn.setAttribute('aria-expanded', String(open)); if (open) loadOrg(); });

  const evEnv = await getEvents(ctx.area).catch(() => null);
  if (!el.isConnected) return () => {};
  const events = (evEnv && Array.isArray(evEnv.data) ? evEnv.data : []).filter((e) => e.venue_code);
  const pk = pickTonight(events).ev || events.find((e) => e.id === def.event) || events[0] || null;
  const pickedId = pk ? pk.id : '';
  const fillOptions = () => {
    form.ev.innerHTML = events.length ? events.map((e) => `<option value="${esc(e.id)}"${e.id === pickedId ? ' selected' : ''}>${esc(e.title)} · ${esc(e.venue_name || e.venue_code)}</option>`).join('') : `<option value="">${esc(def.venue)}</option>`;
  };
  fillOptions();
  let orgId = null;
  let orgLoaded = false;
  // 주최사로 로그인해 있으면 오늘 운영에서 고른 행사(시연·동반 행사)도 고를 수 있게 한다(#95). 조건 창을 열 때만 물어본다.
  async function loadOrg() {
    if (orgLoaded) return;
    orgLoaded = true;
    try {
      const { loadOrgEvents, pickEvent, evName } = await import('./eventsel.js');
      const o = await loadOrgEvents();
      const id = pickEvent(o.events, o.defaultId);
      const e = o.events.find((x) => x.id === id);
      if (e && el.isConnected) {
        orgId = e.id;
        events.unshift({ id: e.id, title: evName(e), venue_name: e.venue, venue_code: e.venue_code, expected_attendance: e.attendance, end: e.end });
        fillOptions();
        form.ev.value = e.id;
        fillFromEvent();
      }
    } catch (_) { /* 로그인 전이면 저장된 행사만 */ }
  }
  function fillFromEvent() {
    const e = events.find((x) => x.id === form.ev.value);
    if (!e) return;
    form.att.value = e.expected_attendance || 10000;
    form.end.value = hm(e.end);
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

  function draw(x, env, b) {
    const a = x.allAtOnce || {};
    const w = x.waves || {};
    const ex = x.expected || {};
    const st = x.station || {};
    const qc = x.queueCost || {};
    const secs = x.sections.filter((s) => s.release_time).slice().sort((s1, s2) => String(s1.release_time).localeCompare(String(s2.release_time)));
    const wait = (v) => (isNum(v) ? `${f1(v)}분` : '막차 이후 처리 불가');
    const head = [['', ''], ['한꺼번에', ''], ['나눠서 (추천)', 'rec'], ['쿠폰만', '']];
    const rows = [
      ['역 앞 최대 줄', `${num(a.queue_max)}명`, `${num(w.queue_max)}명`, `${num(ex.queue_max)}명`],
      ['평균 대기', wait(a.avg_wait_min), wait(w.avg_wait_min), wait(ex.avg_wait_min)],
      ['다 빠지는 시간', `${num(a.clear_min)}분`, `${num(w.clear_min)}분`, isNum(ex.clear_min) ? `${num(ex.clear_min)}분` : '—'],
      ['대기 비용 (시간가치)', wonCell(qc.all_at_once), wonCell(qc.waves_full), wonCell(qc.waves_expected)],
      ['쿠폰 지출', '0원', '0원', wonCell(x.budget)],
    ];
    const table = `<table class="c29-cmp"><caption class="sr-only">한꺼번에, 나눠서, 쿠폰만 퇴장했을 때 비교</caption><thead><tr>${head.map(([t, c]) => `<th scope="col"${c ? ` class="${c}"` : ''}>${esc(t)}</th>`).join('')}</tr></thead>
      <tbody>${rows.map((r) => `<tr><th scope="row">${esc(r[0])}</th>${r.slice(1).map((v, i) => `<td data-col="${esc(head[i + 1][0])}"${i === 1 ? ' class="rec"' : ''}>${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table>`;

    const egress = (x.params && x.params.egress_min) || 8;
    const o = secs.map((s) => mins(x.end, s.release_time));
    const span = Math.max(30, Math.ceil((Math.max(0, ...o) + egress) / 5) * 5 + 5);
    const gantt = ganttHTML(secs.map((s, i) => ({ label: `${secNo(s.id)}구역 ${short(s.exit && (s.exit.name || s.exit.short))}`, startMin: o[i], lenMin: egress,
      after: s.coupon ? `${alleyOf(s.coupon.alley_name)} ${won(s.coupon.value_won)}` : '' })), x.end, span, {
      tips: secs.map((s) => `${secNo(s.id)}구역 · ${num(s.size)}명\n${hm(s.release_time)}부터 나가요${s.coupon ? `\n쿠폰 수용 예상 ${pct(s.coupon.expected_uptake, 0)}` : ''}`) });

    const tl = trimTimeline(x.timeline.map((p) => ({ t: p.t, a: p.arrivals_all_at_once || 0, w: p.arrivals_waves || 0, cap: p.capacity })), ['a', 'w']);
    const cap = Math.round(Math.max(0, ...tl.map((r) => r.cap || 0)));
    const lateN = secs.filter((s) => mins(x.end, s.release_time) > 0).length;
    $('[data-role="out"]').innerHTML = `
      <p class="c29-sub">관객 <b>${num(x.attendance)}명</b> · 공연 끝 <b>${esc(hm(x.end))}</b> · 구역 <b>${num(secs.length)}개</b>${x.params && x.params.max_hold_min ? ` · 최대 지연 <b>${num(x.params.max_hold_min)}분</b>` : ''}${st.name ? ` · ${esc(st.name)}역 ${esc((st.lines || []).join('·'))}호선` : ''}</p>
      <div class="c29-tablewrap" role="region" aria-label="퇴장 방식 비교" tabindex="0">${table}</div>
      <section class="c29-sec" aria-labelledby="c29-g-h"><h3 id="c29-g-h">구역별 퇴장 시각과 5분마다 역 도착</h3>
        <p class="c29-p">${num(secs.length)}개 구역 중 ${num(lateN)}개를 늦게 내보내고, 늦게 나가는 구역에는 근처 골목 쿠폰을 줘요.</p>
        <div class="c29-split">
          <div>${gantt}</div>
          <div data-role="arr" class="c29-arr"></div>
        </div>
      </section>
      <p class="c29-note">관객 전원이 몇 분 안에 한 역으로 몰릴 때를 가정한 계산이에요. 실측 대기열이 아니고, 쿠폰 수용률도 가정이에요.${env.via !== 'live' ? ' 서버가 답하지 않아 저장된 계산 결과를 보여 줘요.' : ''}</p>
      ${x.assumptions.length ? `<details class="c29-asm"><summary>계산에 쓴 가정 보기</summary><ul>${x.assumptions.map((s) => `<li>${esc(cleanAssumption(s))}</li>`).join('')}</ul></details>` : ''}`;
    const r = x.reduction || {};
    const ans = $('[data-role="answer"]');
    if (ans) { ans.className = 'c29-sr'; ans.textContent = `${num(x.attendance)}명을 ${num(secs.length)}개 구역으로 나눠 내보내면 역 최대 줄이 ${pct(r.queue_max_pct, 0)} 짧아져요.`; }
    const arr = $('[data-role="arr"]');
    stopCharts();
    if (arr && tl.length) offs.push(fitSvg(arr, (wd) => arrivalsSVG(wd, tl, cap)));
  }
  function stopCharts() { while (offs.length) { const f = offs.pop(); if (f) f(); } }

  async function run() {
    const b = body();
    const out = $('[data-role="out"]');
    out.classList.add('cx-stale');
    let env;
    try {
      env = await getExitWaves(b);
      ctx.note(env);
    } catch (err) {
      out.classList.remove('cx-stale');
      out.innerHTML = errorHTML(err, { retry: false });
      return;
    }
    if (!el.isConnected) return;
    out.classList.remove('cx-stale');
    const x = exitParts(env.data);
    if (!x || !x.sections.length) { out.innerHTML = emptyHTML('결과 형식을 읽지 못했어요.'); return; }
    draw(x, env, b);
  }
  form.ev.addEventListener('change', () => { fillFromEvent(); run(); });
  form.addEventListener('submit', (e) => { e.preventDefault(); run(); });
  await run();
  return () => stopCharts();
}
