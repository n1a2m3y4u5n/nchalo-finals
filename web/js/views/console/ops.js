// 오늘 운영 (주최사, contracts/api.md 3절). GET /api/organizer/live 를 15초마다 부른다.
// 역 앞 대기 그래프(최대 대기 숫자가 주인공) + 옆 숫자 세 줄(예약, 체크인, 출발 배정) -> 구역별 출발 배정과 "퇴장 배정 실행"
// -> 거점별 체크인 -> 시연 도구(시간 당기기, 시연 초기화). 운영자 코드로 로그인해야 보인다.
import { esc, num, L, hm, skelKpis, table, card, skel, emptyHTML, errorHTML, ensureLib, viewHead } from './shared.js';
import { lineChart, destroyAll } from '../../charts.js';
import { isLocal, orgLogin, orgLive, orgDepartures, demoReset, demoAdvance } from '../../booking.js';
import { openSheet, closeSheet, toast } from '../../ui.js';

const POLL_MS = 15000;
const EVENT_KEY = 'nchalo.ops.event';
/** 시연 행사 ID는 서버가 종료 날짜로 만든다: demo-MMDD (KST). */
function demoId() {
  const p = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', month: '2-digit', day: '2-digit' }).formatToParts(new Date());
  return `demo-${p.find((x) => x.type === 'month').value}${p.find((x) => x.type === 'day').value}`;
}
const saved = () => { try { return sessionStorage.getItem(EVENT_KEY); } catch (_) { return null; } };
const save = (id) => { try { sessionStorage.setItem(EVENT_KEY, id); } catch (_) { /* 무시 */ } };

export async function mount(el) {
  const charts = [];
  let alive = true;
  let timer = null;
  let eventId = saved() || demoId();
  let chartKey = '';
  el.innerHTML = `${viewHead(L('오늘 운영', 'Tonight'), ' ')}<div data-role="msg" aria-live="polite"></div><div data-role="body">${skelKpis(4)}</div>`;
  const $ = (s) => el.querySelector(s);
  const body = $('[data-role="body"]');
  const answer = (t) => { $('[data-role="answer"]').textContent = t; };
  const say = (html) => { $('[data-role="msg"]').innerHTML = html; };
  const stop = () => { clearInterval(timer); timer = null; destroyAll(charts); chartKey = ''; };

  if (await isLocal()) {
    answer(L('실제 서버에서만 볼 수 있어요.', 'Available on the live server only.'));
    body.innerHTML = emptyHTML(L('오늘 운영은 예약을 서버에 기록할 때만 동작해요. 목 데이터에서는 관객·거점 화면만 볼 수 있어요.', 'This screen needs bookings recorded on the server. Mock mode covers the visitor and shop screens only.'));
    return () => {};
  }

  // ---------------------------------------------------------------- 로그인, 시연 준비
  function drawLogin() {
    stop();
    answer(L('운영자 코드로 들어와 주세요.', 'Sign in with the operator code.'));
    body.innerHTML = `<form class="cx-bar" data-role="login"><label class="cx-field">${esc(L('운영자 코드', 'Operator code'))}<input class="cx-input" name="code" type="password" autocomplete="off" required style="width:14em"></label><button type="submit" class="cx-btn">${esc(L('들어가기', 'Sign in'))}</button></form>`;
    body.querySelector('form').addEventListener('submit', async (e) => {
      e.preventDefault();
      try { await orgLogin(e.target.code.value.trim()); say(''); start(); } catch (err) { say(errorHTML(err, { retry: false })); e.target.code.select(); }
    });
  }
  function drawSetup() {
    stop();
    answer(L('시연 행사가 아직 없어요.', 'There is no demo event yet.'));
    body.innerHTML = `<div class="cx-empty"><p>${esc(L('시연 행사를 만들면 가상 가게와 함께 "지금부터 20분 뒤 종료"로 준비돼요.', 'Creating the demo event sets it to end 20 minutes from now, with its virtual shops.'))}</p><p style="margin-top:12px"><button type="button" class="cx-btn" data-act="reset">${esc(L('시연 행사 만들기', 'Create the demo event'))}</button></p></div>`;
    body.querySelector('[data-act="reset"]').addEventListener('click', (e) => act(e.currentTarget, doReset));
  }

  // ---------------------------------------------------------------- 실행
  async function act(btn, fn) {
    btn.disabled = true;
    say('');
    try { const note = await fn(); if (note) toast(note); await load(); } catch (err) { if (err.code === 'forbidden') drawLogin(); else say(errorHTML(err, { retry: false })); }
    if (btn.isConnected) btn.disabled = false;
  }
  async function doReset() {
    const r = await demoReset(20);
    eventId = r.event_id;
    save(eventId);
    if (!timer) start();
    return L(`시연 행사를 새로 만들었어요. ${hm(r.end_time)} 종료.`, `Demo event reset. Ends at ${hm(r.end_time)}.`);
  }
  function askReset(btn) {
    const dlg = openSheet({
      title: L('시연을 초기화할까요?', 'Reset the demo?'),
      body: `<p>${esc(L('이 행사의 예약, 체크인, 출발 배정이 모두 지워지고 가게 PIN이 새로 나와요. 되돌릴 수 없어요.', 'All bookings, check-ins and departure slots of this event are deleted and shop PINs change. This cannot be undone.'))}</p>`,
      foot: `<button type="button" class="btn btn-secondary" data-close>${esc(L('그대로 두기', 'Keep it'))}</button><button type="button" class="btn btn-primary" data-role="do">${esc(L('초기화', 'Reset'))}</button>`,
    });
    dlg.querySelector('[data-role="do"]').addEventListener('click', () => { closeSheet(); act(btn, doReset); });
  }

  // ---------------------------------------------------------------- 그리기
  function frame() {
    body.innerHTML = `
      <div class="ops-top">
        <section class="ops-q" aria-labelledby="op-q-h">
          <div class="ops-q-head"><h3 id="op-q-h">${esc(L('역 앞 대기 예측', 'Forecast queue outside the station'))}</h3><p class="cx-take" data-role="q-take"></p></div>
          <p class="ops-peak num" data-role="peak"></p>
          <div data-role="q">${skel(300)}</div>
        </section>
        <dl class="ops-nums" data-role="kpis" aria-label="${esc(L('오늘 숫자', 'Tonight in numbers'))}">${skel(260)}</dl>
      </div>
      ${card({ id: 'op-dep', title: L('구역별 출발 배정', 'Departure slots by section'), takeRole: 'dep-take', tools: `<button type="button" class="cx-btn" data-act="depart">${esc(L('퇴장 배정 실행', 'Assign departures'))}</button>`, body: '<div data-role="dep"></div>' })}
      ${card({ id: 'op-shop', title: L('거점별 체크인', 'Check-ins by shop'), takeRole: 'shop-take', body: '<div data-role="shops"></div>' })}
      <div data-role="demo"></div>`;
    body.querySelector('[data-act="depart"]').addEventListener('click', (e) => act(e.currentTarget, async () => {
      const r = await orgDepartures(eventId);
      return L(`예약 ${num(r.assigned)}건에 출발 시각을 배정했어요.`, `Assigned departure times to ${num(r.assigned)} bookings.`);
    }));
  }

  async function drawChart(fc) {
    const box = $('[data-role="q"]');
    const pts = (fc && fc.points) || [];
    const key = JSON.stringify(pts);
    if (key === chartKey) return;
    chartKey = key;
    destroyAll(charts);
    if (!pts.length) { box.innerHTML = emptyHTML(L('예측 값이 없어요.', 'No forecast.')); return; }
    const top = Math.max(...pts.map((p) => p.queue_people));
    box.innerHTML = `<div class="cx-chart"><canvas role="img" aria-label="${esc(L(`역 앞 대기 인원 예측. ${hm(pts[0].t)}부터 ${hm(pts[pts.length - 1].t)}까지, 최대 ${num(Math.round(top))}명.`, `Forecast queue from ${hm(pts[0].t)} to ${hm(pts[pts.length - 1].t)}, peak ${num(Math.round(top))}.`))}"></canvas></div>`;
    if (!(await ensureLib('Chart')) || !alive || key !== chartKey || !box.isConnected) return;
    const band = pts.every((p) => typeof p.p10 === 'number' && typeof p.p90 === 'number');
    const color = getComputedStyle(el).getPropertyValue('--cx-c1').trim();
    box.classList.add('ops-chart');
    charts.push(lineChart(box.querySelector('canvas'), {
      labels: pts.map((p) => hm(p.t)),
      series: [{ label: L('대기 인원', 'People waiting'), data: pts.map((p) => p.queue_people), color, width: 2.5 }],
      band: band ? { lo: pts.map((p) => p.p10), hi: pts.map((p) => p.p90), color, label: L('p10~p90', 'p10–p90') } : null,
      yFmt: (v) => num(v), tipFmt: (v) => `${num(Math.round(v))}${L('명', '')}`,
    }));
  }

  function draw(d) {
    if (!$('[data-role="kpis"]')) frame();
    const { event: ev, bookings: bk, shops, departures: dep, station_forecast: fc } = d;
    answer(`${ev.title} · ${ev.venue_name} · ${L(`${hm(ev.end_time)} 종료`, `ends ${hm(ev.end_time)}`)}`);
    const pts = (fc && fc.points) || [];
    const peak = pts.reduce((a, p) => (!a || p.queue_people > a.queue_people ? p : a), null);
    const active = (bk.confirmed || 0) + (bk.checked_in_any || 0);
    const row = (k, v, unit, note, cls = '') => `<div class="${cls}"><dt>${esc(k)}</dt><dd><b class="num">${v}</b><small>${esc(unit)}</small>${note ? `<span class="note">${note}</span>` : ''}</dd></div>`;
    $('[data-role="kpis"]').innerHTML = [
      row(L('예약', 'Bookings'), esc(num(active)), L('건', ''), esc(L(`결제 대기 ${num(bk.pending_payment || 0)} · 취소 ${num(bk.cancelled || 0)}`, `${num(bk.pending_payment || 0)} unpaid · ${num(bk.cancelled || 0)} cancelled`))),
      row(L('체크인한 예약', 'Checked in'), esc(num(bk.checked_in_any || 0)), L('건', ''), esc(L(`마지막 거점까지 ${num(bk.completed || 0)}건`, `${num(bk.completed || 0)} finished`))),
      row(L('출발 배정', 'Departures set'), esc(num(dep.assigned)), L('건', ''), esc(dep.unassigned ? L(`아직 ${num(dep.unassigned)}건 미배정`, `${num(dep.unassigned)} not assigned yet`) : L('모두 배정됨', 'All assigned')), dep.unassigned ? 'todo' : ''),
    ].join('');
    $('[data-role="peak"]').innerHTML = peak
      ? `<b>${esc(num(Math.round(peak.queue_people)))}</b><small>${esc(L('명', ''))}</small><span>${esc(L(`최대 대기 · ${hm(peak.t)} · ${fc.station}역`, `peak · ${hm(peak.t)} · ${fc.station}`))}</span>`
      : `<span>${esc(L('아직 예측이 없어요', 'No forecast yet'))}</span>`;
    $('[data-role="q-take"]').textContent = fc ? `${fc.station}${L('역', ' Stn')} · ${fc.source === 'ml' ? L('예측 모델(베이스라인) 값', 'baseline model') : L('규칙 기반 계산 값', 'rule-based estimate')}${L('. 실측이 아니에요.', '. Not a measurement.')}` : '';
    drawChart(fc);
    $('[data-role="dep-take"]').textContent = dep.assigned ? L('다시 실행하면 지금 예약 기준으로 덮어써요.', 'Running it again overwrites with the current bookings.') : L('아직 실행하지 않았어요. 실행하면 관객 화면에 출발 알림이 가요.', 'Not run yet. Running it notifies visitors of their departure time.');
    $('[data-role="dep"]').innerHTML = dep.by_section.length
      ? table([{ key: 'section_id', label: L('구역', 'Section') }, { key: 'depart_at', label: L('출발 시각', 'Departs'), num: true, fmt: (v) => esc(hm(v)) }, { key: 'count', label: L('예약', 'Bookings'), num: true, fmt: (v) => esc(num(v)) }], dep.by_section, { label: L('구역별 출발 배정', 'Departure slots by section') })
      : emptyHTML(L('배정된 출발이 없어요.', 'No departures assigned.'));
    const inAll = shops.reduce((a, s) => a + s.checked_in, 0);
    $('[data-role="shop-take"]').textContent = L(`가게 ${num(shops.length)}곳 · 체크인 ${num(inAll)}건`, `${num(shops.length)} shops · ${num(inAll)} check-ins`);
    $('[data-role="shops"]').innerHTML = shops.length
      ? table([{ key: 'name', label: L('가게', 'Shop') }, { key: 'pin', label: 'PIN', num: true }, { key: 'expected', label: L('올 예약', 'Expected'), num: true }, { key: 'checked_in', label: L('체크인', 'Checked in'), num: true }, { key: 'closed_at', label: L('마감', 'Closed'), num: true, fmt: (v) => esc(v ? hm(v) : '—') }], shops, { label: L('거점별 체크인', 'Check-ins by shop') })
      : emptyHTML(L('이 행사에 가게가 없어요.', 'This event has no shops.'));
    const demo = $('[data-role="demo"]');
    if (!ev.is_demo) { demo.innerHTML = ''; return; }
    if (!demo.firstChild) {
      demo.innerHTML = card({ id: 'op-demo', title: L('시연 도구', 'Demo tools'), take: esc(L('시연 행사에서만 보여요. 관객 수 등은 실제 값이 아니에요.', 'Shown for the demo event only.')),
        body: `<div class="cx-bar" style="margin:0"><button type="button" class="cx-btn ghost" data-act="end">${esc(L('시간 당기기: 지금 공연 종료', 'Skip ahead: end the show now'))}</button><button type="button" class="cx-btn ghost" data-act="go">${esc(L('시간 당기기: 지금 첫 출발', 'Skip ahead: first departure now'))}</button><button type="button" class="cx-btn ghost" data-act="reset">${esc(L('시연 초기화', 'Reset the demo'))}</button></div>` });
      const adv = (to) => async () => { const r = await demoAdvance(to); return L(`종료 ${hm(r.end_time)}${r.first_depart_at ? `, 첫 출발 ${hm(r.first_depart_at)}` : ''}로 당겼어요.`, `Moved: ends ${hm(r.end_time)}${r.first_depart_at ? `, first departure ${hm(r.first_depart_at)}` : ''}.`); };
      demo.querySelector('[data-act="end"]').addEventListener('click', (e) => act(e.currentTarget, adv('end')));
      demo.querySelector('[data-act="go"]').addEventListener('click', (e) => act(e.currentTarget, adv('depart')));
      demo.querySelector('[data-act="reset"]').addEventListener('click', (e) => askReset(e.currentTarget));
    }
  }

  async function load(first = false) {
    try {
      const d = await orgLive(eventId);
      if (alive) draw(d);
    } catch (err) {
      if (!alive) return;
      if (err.code === 'forbidden') drawLogin();
      else if (err.code === 'not_found') drawSetup();
      else if (first) { stop(); body.innerHTML = errorHTML(err); body.querySelector('[data-retry]')?.addEventListener('click', start); }
    }
  }
  function start() {
    stop();
    body.innerHTML = skelKpis(4);
    timer = setInterval(() => { if (!document.hidden) load(); }, POLL_MS);
    load(true);
  }
  start();
  return () => { alive = false; stop(); closeSheet(); };
}
