// 오늘 밤 할 일 (#538, 확인 29 · B안): 분석 화면 열 개의 결론을 오늘(없으면 다음) 행사 하나에 맞춰 세 줄로, 줄마다 근거 차트.
//   ① 언제 내보낼까   — 퇴장 파동(/api/exit-waves): 구역별 출발 시각, 역 도착 인원, 역 앞 줄 길이 비교
//   ② 어디에 사람을 둘까 — 같은 계산의 출구별 인원, 역 처리량, 다 빠지는 시간, 막차
//   ③ 어디로 보낼까   — 늦게 나가는 구역의 골목 쿠폰(수용 예상 인원) + 골목 잠재력(/api/frontier)
//   아래: 지금 사람이 많은 거점(/api/places?scale=area_night, 모델 예측)을 예상 인원 순으로.
// 운영자 코드 없이 읽기만 한다. 출발 시각 보내기는 운영자 세션이 있을 때만 서버가 받아 준다(데모는 403 + 안내 문장).
import { esc, num, pct, isNum, hm, md, L, viewHead, skel, emptyHTML, wonShort, won, fitSvg } from './shared.js';
import { AREA_DEFAULTS, settle, getEvents, getExitWaves, getFrontier, getPlaces, exitParts, frontierParts } from './data.js';
import { ganttHTML, arrivalsSVG, queueLineSVG, hbarsHTML, niceAxis, trimTimeline } from './cx-charts.js';

const ymd = (iso) => (iso ? String(iso).slice(0, 10) : '');
const todayKst = () => new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);
const round10 = (n) => Math.round(n / 10) * 10;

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

const short = (nm) => String(nm || '').replace(/\s*출입구$/, '');
const secNo = (id) => { const m = /(\d+)/.exec(String(id || '')); return m ? Number(m[1]) : null; };
const secLabel = (s) => `${secNo(s.id) ?? s.id}구역 ${short(s.exit && (s.exit.name || s.exit.short))}`.trim();
const alleyOf = (nm) => (/골목/.test(nm) ? nm : `${nm} 골목상권`);
const minsBetween = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 60000);

/** 쿠폰을 받는 구역과 역 대신 골목으로 갈 인원(구역 인원 × 수용 예상). */
export function couponShift(sections) {
  const cs = (sections || []).filter((s) => s.coupon && isNum(s.size));
  const people = cs.reduce((t, s) => t + s.size * (isNum(s.coupon.expected_uptake) ? s.coupon.expected_uptake : 0), 0);
  return { sections: cs, people, total: cs.reduce((t, s) => t + s.size, 0) };
}

const row = (n, title, line, effect, body, { open = false, id }) => `<section class="c29-row" aria-labelledby="c29-h${n}" data-row="${n}">
  <div class="c29-head">
    <span class="c29-no" aria-hidden="true">${n}</span>
    <div class="c29-ttl"><h3 id="c29-h${n}">${esc(title)}</h3><p>${line}</p></div>
    <div class="c29-eff">${effect}</div>
    <button type="button" class="c29-tg" data-toggle="${id}" aria-expanded="${open}" aria-controls="${id}"><span>${open ? '접기' : '근거 보기'}</span><i aria-hidden="true"></i></button>
  </div>
  <div class="c29-ev" id="${id}"${open ? '' : ' hidden'}>${body}</div>
</section>`;
const eff = (label, html) => `<span class="c29-el">${esc(label)}</span><span class="c29-ev-v">${html}</span>`;
const go = (view, label) => `<a class="c29-go" href="#/dashboard/${view}" data-go-view="${view}">${esc(label)} →</a>`;
const errOr = (env) => emptyHTML(`계산 결과를 받지 못했어요${env && env.error ? ` (${env.error.message || env.error})` : ''}.`);

export async function mount(el, ctx) {
  const def = AREA_DEFAULTS[ctx.area] || AREA_DEFAULTS.jamsil;
  const offs = [];
  el.innerHTML = `${viewHead('오늘 밤 할 일', '')}
    <div class="c29-rows" data-role="cards">${skel(180, 3)}</div>
    <section class="c29-now" data-role="now" aria-labelledby="c29-now-h"></section>`;
  const $ = (s) => el.querySelector(s);
  const answer = (h) => { const a = $('[data-role="answer"]'); if (a) { a.className = 'c29-sub'; a.innerHTML = h; } };
  const onClick = (e) => {
    const a = e.target.closest('[data-go-view]');
    if (a && ctx.goto) { e.preventDefault(); ctx.goto(a.dataset.goView); return; }
    const t = e.target.closest('[data-toggle]');
    if (t) {
      const box = el.querySelector(`#${t.dataset.toggle}`);
      const open = t.getAttribute('aria-expanded') !== 'true';
      t.setAttribute('aria-expanded', String(open));
      t.firstElementChild.textContent = open ? '접기' : '근거 보기';
      if (box) box.hidden = !open;
    }
  };
  el.addEventListener('click', onClick);

  const evEnv = await getEvents(ctx.area).catch(() => null);
  if (!el.isConnected) return () => {};
  const events = evEnv && Array.isArray(evEnv.data) ? evEnv.data : [];
  const { ev, when } = pickEvent(events);
  if (!ev) {
    answer(esc(`${ctx.areaName}에 오늘이나 앞으로 잡힌 큰 행사가 없어요.`));
    $('[data-role="cards"]').innerHTML = emptyHTML('행사가 잡히면 여기에 할 일이 나와요.');
    return () => el.removeEventListener('click', onClick);
  }
  const R = await settle({
    exit: getExitWaves({ venue_code: ev.venue_code || def.venue, attendance: ev.expected_attendance, end_time: ev.end, sections: 6, event_id: ev.id }),
    front: getFrontier(ctx.area),
    places: getPlaces(ctx.area, 'area_night'),
  });
  if (!el.isConnected) return () => {};
  Object.values(R).forEach((env) => ctx.note && ctx.note(env));

  const x = exitParts(R.exit.data);
  const st = (x && x.station) || {};
  const lasts = Array.isArray(st.last_trains) ? st.last_trains.filter((t) => t && t.time).slice().sort((a, b) => a.time.localeCompare(b.time)) : [];
  const firstTrain = lasts[0];
  const venue = ev.venue_name || (x && x.venue) || '';
  const att = isNum(ev.expected_attendance) ? ev.expected_attendance : x && x.attendance;

  answer(`${esc(when === 'today' ? '오늘' : md(ev.end))} <b>${esc(ev.title || '')}</b> · ${esc(venue)} · 공연 끝 <b>${esc(hm(ev.end))}</b>${isNum(att) ? ` · 관객 <b>${esc(num(att))}명</b>` : ''}${firstTrain ? ` · 첫 막차 <b>${esc(firstTrain.time)}</b> ${esc(firstTrain.to)}행` : ''}`);

  const secs = x ? x.sections.filter((s) => s.release_time).sort((a, b) => String(a.release_time).localeCompare(String(b.release_time))) : [];
  const aao = x && x.allAtOnce;
  const wv = x && x.waves;
  const exq = x && x.expected;
  const red = x && x.reduction;
  const tlAll = x ? x.timeline.map((p) => ({ t: p.t, a: p.arrivals_all_at_once || 0, w: p.arrivals_waves || 0, qa: p.queue_all_at_once || 0, qw: p.queue_waves || 0, qe: p.queue_expected || 0, cap: p.capacity })) : [];
  const tl = trimTimeline(tlAll.map((r) => ({ ...r, v: r.a + r.w + r.qa + r.qw + r.qe })), ['a', 'w', 'qa', 'qw', 'qe']);
  const cap = tl.length ? Math.round(tl.reduce((m, r) => Math.max(m, r.cap || 0), 0)) : 0;
  const maxW = Math.max(0, ...tl.map((r) => r.w));
  let html = '';

  // ① 언제 내보낼까
  if (!secs.length || !aao || !wv) {
    html += row(1, '언제 내보낼까', '', '', errOr(R.exit), { open: true, id: 'c29-e1' });
  } else {
    const dts = [...new Set(secs.map((s) => s.release_time))];
    const steps = dts.slice(1).map((t, i) => minsBetween(dts[i], t));
    const even = steps.length && steps.every((m) => m === steps[0]) ? steps[0] : null;
    const egress = (x.params && x.params.egress_min) || 8;
    const offs0 = secs.map((s) => minsBetween(x.end, s.release_time));
    const span = Math.max(30, Math.ceil((Math.max(...offs0) + egress) / 5) * 5 + 5);
    const gantt = ganttHTML(secs.map((s, i) => ({ label: secLabel(s), startMin: offs0[i], lenMin: egress })), x.end, span, {
      tips: secs.map((s) => `${secLabel(s)} · ${num(s.size)}명\n${hm(s.release_time)}부터 나가요`),
    });
    const redQ = red && isNum(red.queue_max_pct_expected) ? red.queue_max_pct_expected : null;
    const halfWord = redQ !== null && redQ >= 0.45 && redQ <= 0.55 ? '반' : redQ !== null ? `${Math.round(redQ * 100)}%` : '';
    const dirFirst = short(secs[0].exit && (secs[0].exit.name || secs[0].exit.short));
    const arrTitle = cap && maxW <= cap ? `나눠 내보내면 처리용량 ${num(cap)}명 안쪽이에요` : cap ? `나눠 내보내면 처리용량 ${num(cap)}명 근처로 줄어요` : '나눠 내보내면 역 도착이 고르게 퍼져요';
    const body = `<div class="c29-charts">
        <figure class="c29-fig"><h4>${esc(`${dirFirst}부터 ${even ? `${even}분씩 ` : ''}엇갈려 내보내요`)}</h4>${gantt}</figure>
        <figure class="c29-fig"><h4>${esc(arrTitle)}</h4><div data-role="arr"></div></figure>
        <figure class="c29-fig"><h4>${esc(redQ !== null ? `쿠폰만 주면 줄이 ${halfWord === '반' ? '반만' : `${halfWord}`} 줄어요` : '역 앞 줄이 이렇게 달라져요')}</h4><div data-role="qline"></div></figure>
      </div>
      <div class="c29-foot"><span class="c29-send"><button type="button" class="c29-btn" data-act="send">관객에게 출발 시각 보내기</button><span class="c29-send-note" data-role="send-note">운영자 코드로 들어오면 보낼 수 있어요. 데모에서는 보내지 않아요.</span></span>${go('exit', '퇴장 파동 자세히')}</div>`;
    html += row(1, '언제 내보낼까', `${num(secs.length)}개 구역을 <b>${esc(hm(secs[0].release_time))}</b>부터 ${even ? `<b>${even}분</b> 간격으로` : '차례로'} 내보내기`,
      eff('역 앞 최대 줄', `<s>${esc(num(aao.queue_max))}명</s> <span class="to" aria-hidden="true">→</span> <b>${esc(num(wv.queue_max))}명</b>`), body, { open: true, id: 'c29-e1' });
  }

  // ② 어디에 사람을 둘까
  const exits = exitsOf(secs);
  if (!secs.length) {
    html += row(2, '어디에 사람을 둘까', '', '', errOr(R.exit), { open: false, id: 'c29-e2' });
  } else {
    const ppl = exits.map((g) => g.people);
    const avg = ppl.reduce((a, b) => a + b, 0) / ppl.length;
    const even2 = Math.max(...ppl) - Math.min(...ppl) <= avg * 0.1;
    const names = exits.map((g, i) => `${i ? short(g.name) : g.name} ${hm(g.first)}`).join(', ');
    const mxp = Math.max(...ppl, 1);
    const bars = hbarsHTML(exits.map((g) => ({ label: g.name, value: g.people, text: `${num(g.people)}명`, note: `${hm(g.first)}${g.last !== g.first ? `~${hm(g.last)}` : ''}` })), { max: mxp * 1.0, label: '출구별 인원과 나가는 시각' });
    const stLine = st.name ? `<p class="c29-p">${esc(st.name)}역(${esc((st.lines || []).join('·'))}호선)은 1분에 약 <b>${esc(num(st.capacity_per_min))}명</b>을 태워요. 줄이 다 빠지는 데 한꺼번에는 <b>${esc(num(aao && aao.clear_min))}분</b>, 나눠 내보내면 <b>${esc(num(wv && wv.clear_min))}분</b>이 걸려요.${lasts.length ? ` 막차는 ${lasts.slice(0, 3).map((t) => `${esc(t.to)}행 ${esc(t.time)}`).join(', ')}.` : ''}</p>` : '';
    const body = `<div class="c29-bars-wrap">${bars}</div>${stLine}<div class="c29-foot"><span></span>${go('dissolve', '해산 시뮬레이션')}</div>`;
    html += row(2, '어디에 사람을 둘까', `${esc(names)}에 안내 인력 먼저`,
      eff('출구마다 몰리는 인원', `<b>${esc(num(round10(even2 ? avg : Math.max(...ppl))))}명${even2 ? '씩' : ''}</b>`), body, { open: false, id: 'c29-e2' });
  }

  // ③ 어디로 보낼까
  const shift = couponShift(secs);
  const fr = frontierParts(R.front.data);
  const top = fr.alleys.filter((a) => isNum(a.headroom_sales_won) && a.headroom_sales_won > 0).sort((a, b) => b.headroom_sales_won - a.headroom_sales_won).slice(0, 3);
  const frTxt = top.length ? `<p class="c29-p">골목 잠재력으로 보면 <b>${esc(top.map((a) => a.name).join(', '))}</b> 쪽이 밤 매출 여력이 커요. 같은 구조 상권 상위 10%만큼 밤 매출 비중을 올리면 세 곳 합쳐 분기 <b>${esc(wonShort(top.reduce((s, a) => s + a.headroom_sales_won, 0)))}</b> 여력이에요(총매출은 그대로라고 가정).</p>` : '';
  if (shift.sections.length) {
    const nos = shift.sections.map((s) => secNo(s.id)).filter((n) => n !== null).sort((a, b) => a - b);
    const vals = shift.sections.map((s) => s.coupon.value_won).filter(isNum);
    const same = vals.length && vals.every((v) => v === vals[0]);
    const list = shift.sections.slice().sort((a, b) => String(a.release_time).localeCompare(String(b.release_time)));
    const cb = hbarsHTML(list.map((s) => ({ label: `${secLabel(s)}`, value: s.size * (s.coupon.expected_uptake || 0), text: `약 ${num(Math.round(s.size * (s.coupon.expected_uptake || 0)))}명`, note: `${alleyOf(s.coupon.alley_name)} · ${won(s.coupon.value_won)}` })), { max: Math.max(...list.map((s) => s.size * (s.coupon.expected_uptake || 0)), 1), label: '구역별 골목으로 갈 인원' });
    const up = list[0].coupon.expected_uptake;
    const body = `<div class="c29-bars-wrap">${cb}</div><p class="c29-p">쿠폰을 받는 ${num(shift.sections.length)}개 구역은 ${num(shift.total)}명이고, 쿠폰을 받으면 약 ${isNum(up) ? `<b>${esc(pct(up, 0))}</b>` : ''}가 역 대신 골목으로 간다고 봤어요(수용률은 가정). 합쳐서 약 <b>${esc(num(round10(shift.people)))}명</b>이에요.</p>${frTxt}<div class="c29-foot"><span></span>${go('frontier', '골목 잠재력')}</div>`;
    html += row(3, '어디로 보낼까', `늦게 나가는 <b>${esc(nos.join('·'))}구역</b>에 골목 쿠폰 ${same ? `<b>${esc(won(vals[0]))}</b>` : '(구역마다 금액 다름)'}`,
      eff('역 대신 골목으로', `<b>약 ${esc(num(round10(shift.people)))}명</b>`), body, { open: false, id: 'c29-e3' });
  } else if (top.length) {
    const sum = top.reduce((s, a) => s + a.headroom_sales_won, 0);
    const body = `${hbarsHTML(top.map((a) => ({ label: a.name, value: a.headroom_sales_won, text: wonShort(a.headroom_sales_won), note: `밤 매출 비중 ${pct(a.actual, 1)} → ${pct(a.achievable, 1)}` })), { label: '밤 매출 여력' })}${frTxt}<div class="c29-foot"><span></span>${go('frontier', '골목 잠재력')}</div>`;
    html += row(3, '어디로 보낼까', `밤 매출 여력이 큰 <b>${esc(top.map((a) => a.name).join(', '))}</b> 쪽으로 보내세요`, eff('분기 매출 여력', `<b>${esc(wonShort(sum))}</b>`), `<div class="c29-bars-wrap">${body}</div>`, { open: false, id: 'c29-e3' });
  } else {
    html += row(3, '어디로 보낼까', '', '', errOr(R.front), { open: false, id: 'c29-e3' });
  }
  $('[data-role="cards"]').innerHTML = html;

  // 차트: 실제 칸 너비로 그려서 15px 글자가 그대로 15px로 보이게 한다
  const arr = $('[data-role="arr"]');
  if (arr && tl.length) offs.push(fitSvg(arr, (w) => arrivalsSVG(w, tl, cap)));
  const ql = $('[data-role="qline"]');
  if (ql && tl.length) {
    const hasE = tl.some((r) => r.qe > 0);
    offs.push(fitSvg(ql, (w) => queueLineSVG(w, tl, [
      { key: 'qa', label: '한꺼번에', val: aao.queue_max, color: 'var(--cx-c2, #8a8d93)', widthPx: 2 },
      ...(hasE ? [{ key: 'qe', label: '쿠폰만', val: exq && exq.queue_max, color: 'var(--cx-sub, #4e5968)', widthPx: 2 }] : []),
      { key: 'qw', label: '나눠서', val: wv.queue_max, color: 'var(--cx-c1, #1f5bff)', widthPx: 3 },
    ])));
  }

  // 출발 시각 보내기: 운영자 세션이 있어야 한다. 데모 세션이면 서버가 403(demo_readonly)을 주고 그 문장을 그대로 보여 준다.
  const send = $('[data-act="send"]');
  if (send) {
    let armed = null;
    const note = $('[data-role="send-note"]');
    const say = (t, cls) => { note.textContent = t; note.className = `c29-send-note${cls ? ` ${cls}` : ''}`; note.setAttribute('role', 'status'); };
    send.addEventListener('click', async () => {
      if (!armed) {
        send.textContent = '한 번 더 누르면 보내요';
        say(`예약한 관객에게 구역별 출발 시각을 알려요. 4초 안에 한 번 더 눌러 주세요.`);
        armed = setTimeout(() => { armed = null; send.textContent = '관객에게 출발 시각 보내기'; }, 4000);
        return;
      }
      clearTimeout(armed); armed = null;
      send.disabled = true;
      send.textContent = '관객에게 출발 시각 보내기';
      try {
        const [{ loadOrgEvents, pickEvent: pickOrg }, { orgDepartures }] = await Promise.all([import('./eventsel.js'), import('../../booking.js')]);
        const o = await loadOrgEvents();
        const id = pickOrg(o.events, o.defaultId);
        if (!id) { say('보낼 행사를 찾지 못했어요.'); return; }
        const r = await orgDepartures(id, secs.length);
        say(`예약 ${num(r.assigned)}팀에 출발 시각을 보냈어요.`, 'ok');
      } catch (err) {
        if (err && err.code === 'demo_readonly') say(err.message, 'why');
        else if (err && (err.code === 'forbidden' || err.status === 403 || err.status === 401)) say('운영자 코드로 들어와야 보낼 수 있어요. 오늘 운영 화면에서 들어올 수 있어요.', 'why');
        else say((err && err.message) || '보내지 못했어요. 잠시 뒤 다시 눌러 주세요.', 'why');
      } finally { if (send.isConnected) send.disabled = false; }
    });
    offs.push(() => { if (armed) clearTimeout(armed); });
  }

  // 지금 사람이 많은 거점
  const pl = (Array.isArray(R.places.data) ? R.places.data : []).filter((p) => p.congestion && isNum(p.congestion.people_est))
    .sort((a, b) => b.congestion.people_est - a.congestion.people_est).slice(0, 10);
  if (pl.length) {
    const mx = pl[0].congestion.people_est;
    const col = (list) => hbarsHTML(list.map((p) => ({ label: p.name, value: p.congestion.people_est, text: `${num(p.congestion.people_est)}명` })), { max: mx, label: '지금 사람이 많은 거점' });
    const half = Math.ceil(pl.length / 2);
    const at = pl[0].congestion.t || pl[0].congestion.time;
    $('[data-role="now"]').innerHTML = `<div class="c29-now-h"><h3 id="c29-now-h">지금 사람이 많은 거점</h3>${go('live', '실시간 현황')}</div>
      <div class="c29-two">${col(pl.slice(0, half))}${col(pl.slice(half))}</div>
      <p class="c29-note">예상 인원 순 · 예측 모델 값${at ? ` · ${esc(hm(at))} 기준` : ''}</p>`;
  }
  return () => { el.removeEventListener('click', onClick); offs.forEach((f) => f && f()); };
}
