// 오늘 밤 할 일 (#538): 분석 화면 열 개의 결론을 오늘(없으면 다음) 행사 하나에 맞춰 세 장으로.
//   ① 언제 내보낼까  — 퇴장 파동(/api/exit-waves): 구역별 출발 시각, 한꺼번에 vs 나눠서 역 앞 최대 줄
//   ② 어디에 사람을 둘까 — 같은 계산의 출구별 인원, 역 처리량, 다 빠지는 시간, 막차
//   ③ 어디로 보낼까  — 골목 잠재력(/api/frontier): 밤 매출 여력이 큰 곳
//   아래: 지금 사람이 많은 곳(/api/places, 모델 예측) — 지수는 장소마다 '평소 하루 최고' 기준이라 인원으로 줄 세운다.
// 운영자 코드 없이 읽기만 한다. 실제로 출발 시각을 보내는 일은 '오늘 운영'에서.
import { esc, num, pct, isNum, hm, md, L, src, viaChip, viewHead, skel, emptyHTML, wonShort } from './shared.js';
import { AREA_DEFAULTS, settle, getEvents, getExitWaves, getFrontier, getPlaces, exitParts, frontierParts } from './data.js';

const STYLE_ID = 'cx-tonight-css';
const CSS = `
.tn-strip{display:flex;flex-wrap:wrap;gap:6px 18px;align-items:baseline;padding:14px 0 4px;font-size:15px;color:var(--cx-text-sub,#555)}
.tn-strip b{font-size:17px;color:var(--cx-text,#111);font-weight:700}
.tn-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin-top:16px}
@media (max-width:1100px){.tn-grid{grid-template-columns:1fr}}
.tn-card{border:1px solid var(--cx-border,#e5e7eb);border-radius:16px;padding:20px;background:var(--cx-surface,#fff);display:flex;flex-direction:column;gap:12px;min-width:0}
.tn-no{display:inline-flex;width:28px;height:28px;border-radius:50%;align-items:center;justify-content:center;background:var(--cx-c1,#2563eb);color:#fff;font-weight:700;font-size:15px;flex:none}
.tn-h{display:flex;gap:10px;align-items:center;font-size:18px;font-weight:700;margin:0}
.tn-do{font-size:17px;line-height:1.5;font-weight:600;margin:0;word-break:keep-all}
.tn-do strong{color:var(--cx-c1,#2563eb)}
.tn-list{list-style:none;margin:0;padding:0;display:grid;gap:6px;font-size:15px}
.tn-list li{display:flex;justify-content:space-between;gap:12px;border-bottom:1px dashed var(--cx-border,#e5e7eb);padding-bottom:6px}
.tn-list li span:last-child{font-variant-numeric:tabular-nums;white-space:nowrap;color:var(--cx-text-sub,#555)}
.tn-why{font-size:14px;line-height:1.55;color:var(--cx-text-sub,#555);margin:0}
.tn-why b{color:var(--cx-text,#111)}
.tn-foot{margin-top:auto;display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between}
.tn-foot>span:first-child{display:inline-flex;flex-wrap:wrap;gap:4px 12px}
.tn-go{font-size:14px;font-weight:600;color:var(--cx-c1,#2563eb);text-decoration:none;min-height:44px;display:inline-flex;align-items:center}
.tn-now{margin-top:24px}
.tn-now h3{font-size:17px;margin:0 0 4px}
.tn-now .tn-list{grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
@media (max-width:800px){.tn-now .tn-list{grid-template-columns:1fr}}
.tn-now .tn-list li{flex-direction:column;border:1px solid var(--cx-border,#e5e7eb);border-radius:12px;padding:12px}
`;
function ensureStyle() {
  if (document.getElementById(STYLE_ID)) return;
  const s = document.createElement('style');
  s.id = STYLE_ID;
  s.textContent = CSS;
  document.head.appendChild(s);
}

const ymd = (iso) => (iso ? String(iso).slice(0, 10) : '');
const todayKst = () => new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);

/** 오늘 행사(관객 많은 것) → 없으면 앞으로 가장 가까운 행사. 관객 수를 모르는 소규모 공연(150명 가정)보다 큰 행사를 먼저. */
export function pickEvent(events, today = todayKst()) {
  const ok = (events || []).filter((e) => e && e.end && e.venue_code);
  const big = (e) => (isNum(e.expected_attendance) ? e.expected_attendance : 0);
  const todays = ok.filter((e) => ymd(e.start) === today || ymd(e.end) === today).sort((a, b) => big(b) - big(a));
  if (todays.length) return { ev: todays[0], when: 'today' };
  const next = ok.filter((e) => ymd(e.end) > today && big(e) >= 1000).sort((a, b) => String(a.end).localeCompare(String(b.end)));
  if (next.length) return { ev: next[0], when: 'next' };
  return { ev: null, when: null };
}

/** 퇴장 구역을 출구별로 묶는다: [{ name, people, first, last }] (먼저 여는 출구 순). */
export function exitsOf(sections) {
  const by = new Map();
  (sections || []).forEach((s) => {
    const nm = (s.exit && (s.exit.name || s.exit.short)) || s.id;
    const g = by.get(nm) || { name: nm, people: 0, first: null, last: null, approx: false };
    g.people += isNum(s.size) ? s.size : 0;
    if (s.release_time && (!g.first || s.release_time < g.first)) g.first = s.release_time;
    if (s.release_time && (!g.last || s.release_time > g.last)) g.last = s.release_time;
    g.approx = g.approx || !!(s.exit && s.exit.approx);
    by.set(nm, g);
  });
  // 먼저 문이 열리는 출구부터(사람이 처음 몰리는 곳). 같은 시각이면 사람 많은 곳
  return [...by.values()].sort((a, b) => String(a.first).localeCompare(String(b.first)) || b.people - a.people);
}

const card = (n, title, body, foot) => `<section class="tn-card" aria-labelledby="tn-h${n}">
  <h3 class="tn-h" id="tn-h${n}"><span class="tn-no" aria-hidden="true">${n}</span>${esc(title)}</h3>${body}
  <div class="tn-foot">${foot}</div></section>`;
const go = (view, label) => `<a class="tn-go" href="#/dashboard/${view}" data-go-view="${view}">${esc(label)} →</a>`;

export async function mount(el, ctx) {
  ensureStyle();
  const def = AREA_DEFAULTS[ctx.area] || AREA_DEFAULTS.jamsil;
  el.innerHTML = `${viewHead(L('오늘 밤 할 일', 'Tonight, in three steps'))}
    <div data-role="strip">${skel(24)}</div>
    <div class="tn-grid" data-role="cards">${skel(260)}${skel(260)}${skel(260)}</div>
    <section class="tn-now" data-role="now" aria-labelledby="tn-now-h"></section>`;
  const $ = (s) => el.querySelector(s);
  const answer = (h) => { const a = $('[data-role="answer"]'); if (a) a.innerHTML = h; };
  el.addEventListener('click', (e) => {
    const a = e.target.closest('[data-go-view]');
    if (a && ctx.goto) { e.preventDefault(); ctx.goto(a.dataset.goView); }
  });

  const evEnv = await getEvents(ctx.area).catch(() => null);
  if (!el.isConnected) return () => {};
  const events = evEnv && Array.isArray(evEnv.data) ? evEnv.data : [];
  const { ev, when } = pickEvent(events);
  if (!ev) {
    answer(esc(L(`${ctx.areaName}에 오늘이나 앞으로 잡힌 큰 행사가 없어요.`, `No large event today or ahead in ${ctx.areaName}.`)));
    $('[data-role="strip"]').innerHTML = '';
    $('[data-role="cards"]').innerHTML = emptyHTML(L('행사가 잡히면 여기에 할 일이 나와요.', 'Steps appear here once an event is scheduled.'));
    return () => {};
  }
  const R = await settle({
    exit: getExitWaves({ venue_code: ev.venue_code || def.venue, attendance: ev.expected_attendance, end_time: ev.end, sections: 6, event_id: ev.id }),
    front: getFrontier(ctx.area),
    places: getPlaces(ctx.area),
  });
  if (!el.isConnected) return () => {};
  Object.values(R).forEach((env) => ctx.note && ctx.note(env));

  const x = exitParts(R.exit.data);
  const st = (x && x.station) || {};
  const lasts = Array.isArray(st.last_trains) ? st.last_trains.filter((t) => t && t.time).slice().sort((a, b) => a.time.localeCompare(b.time)) : [];
  const first = lasts[0];
  const venue = ev.venue_name || (x && x.venue) || '';
  const att = isNum(ev.expected_attendance) ? ev.expected_attendance : x && x.attendance;

  $('[data-role="strip"]').innerHTML = `<div class="tn-strip">
    <span>${esc(when === 'today' ? L('오늘', 'Today') : L('다음 행사', 'Next event'))} · ${esc(md(ev.end))}</span>
    <b>${esc(ev.title || '')}</b>
    <span>${esc(venue)} · ${esc(L('끝', 'ends'))} <b>${esc(hm(ev.end))}</b></span>
    ${isNum(att) ? `<span>${esc(L('관객', 'Audience'))} <b>${esc(num(att))}${esc(L('명', ''))}</b> ${src('sample', [ev.source_dataset || ev.source].filter(Boolean).map(String), typeof ev.attendance_basis === 'string' ? ev.attendance_basis : L('관객 수는 행사 자료 기준', 'Audience from event data'))}</span>` : ''}
    ${first ? `<span>${esc(L('첫 막차', 'Earliest last train'))} <b>${esc(first.time)}</b> (${esc(st.name || '')} → ${esc(first.to)})</span>` : ''}
  </div>`;

  // ① 언제 내보낼까
  const secs = x ? x.sections.filter((s) => s.release_time).sort((a, b) => String(a.release_time).localeCompare(String(b.release_time))) : [];
  const lastRel = secs.reduce((m, s) => (!m || s.release_time > m ? s.release_time : m), null);
  const aao = x && x.allAtOnce;
  const wv = x && x.waves;
  const exq = x && x.expected;
  const red = x && x.reduction;
  const c1 = !secs.length ? card(1, L('언제 내보낼까', 'When to release'), errOr(R.exit), '') : card(1, L('언제 내보낼까', 'When to release'), `
    <p class="tn-do">${L(`<strong>${esc(hm(ev.end))}</strong>부터 관객을 <strong>${num(secs.length)}구역</strong>으로 나눠 <strong>${esc(hm(lastRel))}</strong>까지 차례로 내보내세요.`,
      `Release the audience in <strong>${num(secs.length)} sections</strong> from <strong>${esc(hm(ev.end))}</strong> to <strong>${esc(hm(lastRel))}</strong>.`)}</p>
    <ul class="tn-list">${secs.map((s) => `<li><span>${esc(s.id)} · ${esc((s.exit && (s.exit.name || s.exit.short)) || '')}</span><span>${esc(hm(s.release_time))} · ${esc(num(s.size))}${esc(L('명', ''))}</span></li>`).join('')}</ul>
    ${aao && wv ? `<p class="tn-why">${L(`한꺼번에 나오면 역 앞 줄이 최대 <b>${num(aao.queue_max)}명</b>, 나눠 내보내면 <b>${num(wv.queue_max)}명</b>(${pct(red && red.queue_max_pct, 0)} 짧음, 전원 따를 때). 쿠폰만 주고 맡기면 ${exq ? `<b>${num(exq.queue_max)}명</b>` : '—'}이에요.`,
      `All at once: station queue peaks at <b>${num(aao.queue_max)}</b>; in sections: <b>${num(wv.queue_max)}</b> (${pct(red && red.queue_max_pct, 0)} shorter, full compliance). Coupons only: ${exq ? `<b>${num(exq.queue_max)}</b>` : '—'}.`)}</p>` : ''}`,
    `<span>${src('sim', ['engine.exitwave'], L('관객 전원이 한 역으로 간다는 스트레스 시나리오', 'Stress scenario: everyone heads to one station'))}${viaChip(R.exit)}</span>${go('exit', L('퇴장 파동 자세히', 'Exit waves'))}`);

  // ② 어디에 사람을 둘까
  const exits = exitsOf(secs);
  const c2 = !secs.length ? card(2, L('어디에 사람을 둘까', 'Where to put staff'), errOr(R.exit), '') : card(2, L('어디에 사람을 둘까', 'Where to put staff'), `
    <p class="tn-do">${L(`안내 인력은 <strong>${esc(st.name || '')}역</strong> 입구와 <strong>${esc(exits[0].name)}</strong>에 먼저 두세요(가장 먼저 문이 열려요).`,
      `Put staff first at <strong>${esc(st.name || '')} station</strong> and <strong>${esc(exits[0].name)}</strong>.`)}</p>
    <ul class="tn-list">${exits.map((g) => `<li><span>${esc(g.name)}${g.approx ? ` <small>${esc(L('(위치 근사)', '(approx.)'))}</small>` : ''}</span><span>${esc(num(g.people))}${esc(L('명', ''))} · ${esc(hm(g.first))}${g.last !== g.first ? `~${esc(hm(g.last))}` : ''}</span></li>`).join('')}</ul>
    <p class="tn-why">${L(`${esc(st.name || '')}역(${esc((st.lines || []).join('·'))}호선)은 1분에 약 <b>${num(st.capacity_per_min)}명</b>을 태워요. 한꺼번에 나오면 줄이 다 빠지는 데 <b>${num(aao && aao.clear_min)}분</b>, 나눠 내보내면 <b>${num(wv && wv.clear_min)}분</b>.${lasts.length ? ` 막차 ${lasts.slice(0, 3).map((t) => `${esc(t.to)} ${esc(t.time)}`).join(', ')}.` : ''}`,
      `${esc(st.name || '')} station (lines ${esc((st.lines || []).join(', '))}) boards about <b>${num(st.capacity_per_min)}</b>/min. Queue clears in <b>${num(aao && aao.clear_min)} min</b> all at once, <b>${num(wv && wv.clear_min)} min</b> in sections.${lasts.length ? ` Last trains: ${lasts.slice(0, 3).map((t) => `${esc(t.to)} ${esc(t.time)}`).join(', ')}.` : ''}`)}</p>`,
    `<span>${src('sim', ['engine.exitwave'])}${src('real', ['transit.json'], L('막차 시간표', 'Last-train timetable'))}</span>${go('dissolve', L('해산 시뮬레이션', 'Dispersal'))}`);

  // ③ 어디로 보낼까
  const fr = frontierParts(R.front.data);
  const top = fr.alleys.filter((a) => isNum(a.headroom_sales_won) && a.headroom_sales_won > 0).sort((a, b) => b.headroom_sales_won - a.headroom_sales_won).slice(0, 3);
  const c3 = !top.length ? card(3, L('어디로 보낼까', 'Where to send them'), errOr(R.front), '') : card(3, L('어디로 보낼까', 'Where to send them'), `
    <p class="tn-do">${L(`2차 코스는 밤 매출 여력이 큰 <strong>${esc(top.map((a) => a.name).join(', '))}</strong> 쪽으로 보내세요.`,
      `Route second stops toward <strong>${esc(top.map((a) => a.name).join(', '))}</strong>, where night sales have the most room.`)}</p>
    <ul class="tn-list">${top.map((a) => `<li><span>${esc(a.name)}</span><span>${esc(L('밤 매출 비중', 'Night share'))} ${esc(pct(a.actual, 1))} → ${esc(pct(a.achievable, 1))}</span></li>`).join('')}</ul>
    <p class="tn-why">${L(`같은 구조 상권 상위 10% 만큼 밤 매출 비중을 올리면 세 곳 합쳐 분기 <b>${esc(wonShort(top.reduce((s, a) => s + a.headroom_sales_won, 0)))}</b> 여력(총매출은 그대로라고 가정).`,
      `Matching the top 10% of similar districts adds <b>${esc(wonShort(top.reduce((s, a) => s + a.headroom_sales_won, 0)))}</b> a quarter across these three (total sales held fixed).`)}</p>`,
    `<span>${src('model', ['frontier-qgbm-v1', 'OA-15572'], L('분위수 GBM', 'Quantile GBM'))}${viaChip(R.front)}</span>${go('frontier', L('골목 잠재력', 'Alley potential'))}`);

  $('[data-role="cards"]').innerHTML = c1 + c2 + c3;

  // 지금 사람이 많은 곳
  const pl = (Array.isArray(R.places.data) ? R.places.data : []).filter((p) => p.congestion && isNum(p.congestion.people_est))
    .sort((a, b) => b.congestion.people_est - a.congestion.people_est).slice(0, 3);
  $('[data-role="now"]').innerHTML = pl.length ? `<h3 id="tn-now-h">${esc(L('지금 사람이 많은 곳', 'Busiest right now'))}</h3>
    <p class="tn-why">${esc(L('예상 인원 순이에요. 붐빔 단계는 장소마다 평소 하루 중 가장 붐비는 때와 견준 값이에요.', 'Sorted by estimated people. The level compares each place with its own usual daily peak.'))} ${src('model', ['congestion-profile-v1'])}</p>
    <ul class="tn-list">${pl.map((p) => `<li><span><b>${esc(L(p.name, p.name_en || p.name))}</b></span><span>${esc(L(`약 ${num(p.congestion.people_est)}명`, `about ${num(p.congestion.people_est)}`))} · ${esc(p.congestion.level || '')}</span></li>`).join('')}</ul>
    <div class="tn-foot">${go('live', L('실시간 현황', 'Live'))}</div>` : '';

  answer(secs.length
    ? L(`${esc(md(ev.end))} ${esc(ev.title || '')}: <strong>${esc(hm(ev.end))}~${esc(hm(lastRel))}</strong> 나눠 퇴장, 안내 인력은 <strong>${esc(st.name || '')}역·${esc(exits[0].name)}</strong>, 2차는 <strong>${esc(top[0] ? top[0].name : '—')}</strong> 쪽.`,
      `${esc(md(ev.end))} ${esc(ev.title || '')}: release <strong>${esc(hm(ev.end))}–${esc(hm(lastRel))}</strong>, staff at <strong>${esc(st.name || '')}·${esc(exits[0].name)}</strong>, second stops toward <strong>${esc(top[0] ? top[0].name : '—')}</strong>.`)
    : esc(L('퇴장 계산을 받지 못했어요.', 'Exit plan unavailable.')));
  return () => {};
}

function errOr(env) {
  const why = env && env.error ? (env.error.message || String(env.error)) : '';
  return emptyHTML(L(`계산 결과를 받지 못했어요${why ? ` (${why})` : ''}.`, `No result${why ? ` (${why})` : ''}.`));
}
