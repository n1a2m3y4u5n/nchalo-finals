// 오늘 운영 (주최사, contracts/api.md 3절). GET /api/organizer/live 를 15초마다 부른다.
// Figma 96:897 (#178): 왼쪽 메뉴·상단 바(제목 + 행사 고르기)는 dashboard.js 가 그리고, 여기서는 내용 영역을 그린다.
// 지도 카드(핵심 숫자 띠: 공연 끝·관객·예약·체크인 + 지도) 옆에 "퇴장 진행" 판(단계, 구역별/시간순 출발, 출발 시각 보내기).
// 그 아래 역 앞 대기 예측 그래프, 거점 목록(PIN), 시연 도구. 운영자 코드로 로그인해야 보인다.
import { esc, num, L, hm, skelKpis, skel, emptyHTML, errorHTML, ensureLib } from './shared.js';
import { lineChart, destroyAll } from '../../charts.js';
import { isLocal, orgLogin, orgLive, orgDepartures, demoReset, demoAdvance, listShops, prefSeed, prefParty, demoOrgLogin } from '../../booking.js';
import { openSheet, closeSheet, toast } from '../../ui.js';
import { stageMap, mark, chip, declutter, frame as fitMap, distM, KSPO, STATIONS } from '../../stage.js';
import { loadOrgEvents, pickEvent, saveEvent, pickerHTML, stripHTML } from './eventsel.js';

const POLL_MS = 15000;
/** 시연 행사 ID는 서버가 종료 날짜로 만든다: demo-MMDD (KST). */
function demoId() {
  const p = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', month: '2-digit', day: '2-digit' }).formatToParts(new Date());
  return `demo-${p.find((x) => x.type === 'month').value}${p.find((x) => x.type === 'day').value}`;
}
const VIRTUAL = /\s*\(가상\)\s*$/; // 예전에 저장된 이름의 표식만 지운다
const isLL = (p) => p && typeof p.lat === 'number' && typeof p.lng === 'number';
/** 구역 출구(#88): 최상위 sections(배정 전에는 미리보기 계획) 또는 exit_plan.sections, gate는 [lat, lng]. */
function sectionsOf(d) {
  const xs = (Array.isArray(d.sections) && d.sections) || (d.exit_plan && Array.isArray(d.exit_plan.sections) && d.exit_plan.sections) || [];
  return xs.map((s, i) => ({ id: s.section_id || s.label || 'ABCDEFGH'[i] || String(i + 1), lat: s.gate && s.gate[0], lng: s.gate && s.gate[1], at: s.release_time })).filter(isLL);
}
/**
 * 출발 파동: 배정 뒤에는 구역 전부(예약 없는 구역도 관객은 나간다)를 시각순으로, 예약 수를 붙여서.
 * 시간 당기기는 배정 시각(by_section)만 옮기고 계획의 release_time은 그대로라, 배정된 구역에서 잰 시차(가운데값)를
 * 예약 없는 구역에도 더한다. 출구 좌표가 없는 서버면 by_section만.
 */
function wavesOf(d) {
  const by = Object.fromEntries((d.departures.by_section || []).map((x) => [x.section_id, x]));
  const gates = sectionsOf(d);
  const assigned = d.sections_assigned !== false && Object.keys(by).length > 0;
  const shifts = gates.filter((g) => by[g.id] && g.at).map((g) => Date.parse(by[g.id].depart_at) - Date.parse(g.at)).filter(Number.isFinite).sort((a, b) => a - b);
  const shift = shifts.length ? shifts[Math.floor(shifts.length / 2)] : 0;
  const atOf = (g) => (by[g.id] && by[g.id].depart_at) || (g.at ? new Date(Date.parse(g.at) + shift).toISOString() : null);
  const list = assigned && gates.length
    ? gates.map((g) => ({ ...g, at: atOf(g), count: by[g.id] ? by[g.id].count : 0 }))
    : (d.departures.by_section || []).map((x) => ({ id: x.section_id, at: x.depart_at, count: x.count }));
  list.sort((a, b) => (Date.parse(a.at) || 0) - (Date.parse(b.at) || 0));
  const now = Date.parse(d.server_time || '') || Date.now();
  const next = assigned ? list.find((w) => Date.parse(w.at) > now) || null : null;
  return { gates, assigned, list, next, now, atOf };
}
function stationOf(d) {
  const st = d.exit_plan && d.exit_plan.station;
  if (isLL(st)) return { name: st.name, lat: st.lat, lng: st.lng };
  const name = (st && st.name) || (d.station_forecast && d.station_forecast.station);
  const hit = name && STATIONS.find((x) => x.name === name || x.name === `${name}역`);
  return hit ? { name, lat: hit.lat, lng: hit.lng } : null;
}
function venueOf(d, gates) {
  if (isLL(d.event)) return { lat: d.event.lat, lng: d.event.lng };
  if (gates.length) return { lat: gates.reduce((a, g) => a + g.lat, 0) / gates.length, lng: gates.reduce((a, g) => a + g.lng, 0) / gates.length };
  return d.event && d.event.is_demo ? KSPO : null;
}

export async function mount(el, ctx = {}) {
  const charts = [];
  let alive = true;
  let timer = null;
  let eventId = demoId();
  let orgArea = 'jamsil';
  let stripKey = '';
  let chartKey = '';
  let map = null;
  let layer = null;
  let frameKey = '';
  let drawKey = '';
  let tab = 'sec'; // 퇴장 목록: sec 구역별, time 시간순
  const geo = new Map(); // shop_id -> {lat, lng}
  let geoWait = null;
  // 행사 고르기는 상단 바(ctx.top)에 둔다. 상단 바가 없으면 이 화면 맨 위에 둔다.
  if (ctx.top) ctx.top.innerHTML = '<span data-role="picker"></span>';
  el.innerHTML = `<div class="ops-vh"><h2 class="sr-only" tabindex="-1">${esc(L('오늘 운영', 'Tonight'))}</h2><p class="sr-only" data-role="answer" aria-live="polite"></p>${ctx.top ? '' : '<span data-role="picker"></span>'}</div><div data-role="strip"></div><div data-role="msg" aria-live="polite"></div><div data-role="body">${skelKpis(4)}</div>`;
  const $ = (s) => el.querySelector(s);
  const pickBox = () => (ctx.top || el).querySelector('[data-role="picker"]');
  const body = $('[data-role="body"]');
  /** 행사 이름·종료 시각 한 줄은 화면 읽기용(상단 바 드롭다운과 같은 내용). 로그인·준비 안내처럼 보여야 할 때만 show. */
  const answer = (t, show = false) => { const a = $('[data-role="answer"]'); a.textContent = t; a.className = show ? 'ops-ans' : 'sr-only'; body.classList.toggle('ops-state', show); };
  const say = (html) => { $('[data-role="msg"]').innerHTML = html; };
  const dropMap = () => { if (map) { try { map.remove(); } catch (_) { /* 이미 떨어짐 */ } } map = null; layer = null; frameKey = ''; drawKey = ''; };
  const stop = () => { clearInterval(timer); timer = null; destroyAll(charts); chartKey = ''; dropMap(); };

  if (await isLocal()) {
    answer(L('실제 서버에서만 볼 수 있어요.', 'Available on the live server only.'), true);
    body.innerHTML = emptyHTML(L('오늘 운영은 예약을 서버에 기록할 때만 동작해요. 목 데이터에서는 관객·거점 화면만 볼 수 있어요.', 'This screen needs bookings recorded on the server. Mock mode covers the visitor and shop screens only.'));
    return () => {};
  }

  // ---------------------------------------------------------------- 로그인, 시연 준비
  function drawLogin() {
    stop();
    answer(L('운영자 코드로 들어와 주세요.', 'Sign in with the operator code.'));
    body.innerHTML = `<section class="ops-gate" aria-labelledby="op-gate-h"><h3 id="op-gate-h">${esc(L('주최사 운영자 전용 화면이에요', 'Organizer-only screen'))}</h3>
      <p class="ops-gate-p">${esc(L('운영자 코드를 넣으면 오늘 행사의 퇴장·대기 현황과 거점 체크인을 볼 수 있어요.', 'Enter the operator code to see tonight’s exit progress, queues and shop check-ins.'))}</p>
      <form class="cx-bar" data-role="login"><label class="cx-field">${esc(L('운영자 코드', 'Operator code'))}<input class="cx-input" name="code" type="password" autocomplete="off" required style="width:14em"></label><button type="submit" class="cx-btn">${esc(L('들어가기', 'Sign in'))}</button></form>
      <div class="cx-demo"><button type="button" class="cx-btn ghost" data-act="demo-org">${esc(L('데모로 둘러보기', 'Explore the demo'))}</button>
      <p class="demo-note">${esc(L('보기와 시뮬레이션만 돼요. 실제 안내는 보내지 않아요', 'View and simulate only. Nothing is sent to visitors'))}</p></div>
      <div class="ops-gate-extra" data-role="gate-extra"></div>
      <p class="ops-gate-p ops-gate-sub">${esc(L('코드 없이도 ', 'Without a code you can still open '))}<a href="#/dashboard/overview">${esc(L('분석 화면(개요)', 'the analysis views (Overview)'))}</a>${esc(L('은 볼 수 있어요.', '.'))}</p></section>`;
    body.querySelector('form').addEventListener('submit', async (e) => {
      e.preventDefault();
      try { await orgLogin(e.target.code.value.trim()); say(''); boot(); } catch (err) { say(errorHTML(err, { retry: false })); e.target.code.select(); }
    });
    body.querySelector('[data-act="demo-org"]').addEventListener('click', async (e) => {
      e.currentTarget.disabled = true;
      try { await demoOrgLogin(); say(''); window.dispatchEvent(new CustomEvent('nchalo:demo')); boot(); } catch (err) { e.currentTarget.disabled = false; say(errorHTML(err, { retry: false })); }
    });
  }
  function drawSetup() {
    stop();
    answer(L('시연 행사가 아직 없어요.', 'There is no demo event yet.'), true);
    body.innerHTML = `<div class="cx-empty"><p>${esc(L('시연 행사를 만들면 가게와 함께 "지금부터 20분 뒤 종료"로 준비돼요.', 'Creating the demo event sets it to end 20 minutes from now, with its shops.'))}</p><p style="margin-top:12px"><button type="button" class="cx-btn" data-act="reset">${esc(L('시연 행사 만들기', 'Create the demo event'))}</button></p></div>`;
    body.querySelector('[data-act="reset"]').addEventListener('click', (e) => act(e.currentTarget, doReset));
  }

  // ---------------------------------------------------------------- 실행
  async function act(btn, fn) {
    btn.disabled = true;
    say('');
    try { const note = await fn(); if (note) toast(note); await load(); } catch (err) {
      if (err.code === 'demo_readonly') { whyAt(btn, err.message); } else if (err.code === 'forbidden') drawLogin(); else say(errorHTML(err, { retry: false }));
    }
    if (btn.isConnected) btn.disabled = false;
  }
  /** 데모 콘솔에서 막힌 실제 동작: 누른 버튼 바로 아래에 이유를 한 줄로. */
  function whyAt(btn, msg) {
    if (!btn.isConnected) { say(`<p class="demo-why" role="status">${esc(msg)}</p>`); return; }
    let p = btn.nextElementSibling;
    if (!p || !p.classList.contains('demo-why')) { p = document.createElement('p'); p.className = 'demo-why'; p.setAttribute('role', 'status'); btn.after(p); }
    p.textContent = msg;
  }
  async function doReset() {
    const r = await demoReset(20);
    eventId = r.event_id;
    saveEvent(eventId);
    await fetchEvents();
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
    dropMap();
    body.classList.remove('ops-state');
    body.innerHTML = `
      <div class="ops-top">
        <section class="ops-card ops-mapcard" aria-label="${esc(L('핵심 숫자와 지도', 'Key numbers and map'))}">
          <dl class="ops-keys" data-role="kpis" aria-label="${esc(L('오늘 숫자', 'Tonight in numbers'))}"></dl>
          <div class="ops-map" data-role="map" aria-label="${esc(L('오늘 운영 지도: 공연장, 구역 출구, 역 앞 대기, 거점 체크인. 같은 숫자가 옆과 아래 목록에 있어요.', 'Tonight map: venue, section exits, station queue, check-ins. The same numbers are in the lists beside and below.'))}"></div>
        </section>
        <section class="ops-card ops-exit" aria-labelledby="op-exit-h">
          <div class="ops-exit-top"><h3 id="op-exit-h">${esc(L('퇴장 진행', 'Exit progress'))}</h3><span class="num" data-role="asof"></span></div>
          <ol class="ops-steps" data-role="steps"></ol>
          <p class="ops-msg" data-role="exit-msg"></p>
          <p class="ops-peak" data-role="peak"></p>
          <p class="ops-peak ops-fc" data-role="exit-fc" hidden></p>
          <div class="ops-tabs" role="tablist" aria-label="${esc(L('출발 목록 정렬', 'Departure list order'))}">
            <button type="button" role="tab" data-tab="sec" id="op-tab-sec" aria-controls="op-dep" aria-selected="true">${esc(L('구역별 퇴장', 'By exit'))}</button>
            <button type="button" role="tab" data-tab="time" id="op-tab-time" aria-controls="op-dep" aria-selected="false" tabindex="-1">${esc(L('시간순', 'By time'))}</button>
          </div>
          <div id="op-dep" role="tabpanel" data-role="dep"></div>
          <div class="ops-fill"></div>
          <div class="ops-btns">
            <button type="button" class="btn btn-primary btn-cta btn-block" data-act="depart"></button>
            <p class="ops-hint" data-role="dep-take"></p>
            <div class="ops-adv" data-role="adv"></div>
          </div>
        </section>
      </div>
      <section class="ops-card ops-q" aria-labelledby="op-q-h">
        <h3 class="ops-h" id="op-q-h">${esc(L('역 앞 대기 예측', 'Forecast queue outside the station'))}</h3>
        <div data-role="q">${skel(240)}</div>
        <p class="ops-cap" data-role="q-take"></p>
      </section>
      <section class="ops-card ops-wide" aria-labelledby="op-shop-h">
        <h3 class="ops-h" id="op-shop-h">${esc(L('거점', 'Shops'))} <span class="ops-h-n num" data-role="shop-take"></span></h3>
        <div data-role="shops"></div>
      </section>
      <div class="ops-low" data-role="demo"></div>`;
    body.querySelector('[data-act="depart"]').addEventListener('click', (e) => act(e.currentTarget, async () => {
      const r = await orgDepartures(eventId);
      return L(`예약 ${num(r.assigned)}팀에 출발 시각을 배정했어요.`, `Assigned departure times to ${num(r.assigned)} bookings.`);
    }));
    const tabs = [...body.querySelectorAll('.ops-tabs [role="tab"]')];
    tabs.forEach((t) => t.addEventListener('click', () => {
      tab = t.dataset.tab;
      tabs.forEach((x) => { x.setAttribute('aria-selected', String(x === t)); x.tabIndex = x === t ? 0 : -1; });
      if (last) drawDep(last);
    }));
    body.querySelector('.ops-tabs').addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      e.preventDefault();
      const n = tabs.find((x) => x !== document.activeElement) || tabs[0];
      n.focus();
      n.click();
    });
    map = stageMap($('[data-role="map"]'), { zoom: 14 });
    layer = map ? window.L.layerGroup().addTo(map) : null;
  }

  /** 거점 좌표는 /api/shops?event_id= 에서. 예약하면서 새 거점이 생기면 다시 부른다. */
  function needGeo(shops) {
    if (geoWait || shops.every((s) => geo.has(s.shop_id))) return;
    geoWait = listShops(eventId).then((r) => {
      (r && r.shops ? r.shops : r || []).forEach((s) => { if (typeof s.lat === 'number') geo.set(s.shop_id, { lat: s.lat, lng: s.lng }); });
    }).catch(() => {}).finally(() => { geoWait = null; if (alive && last) drawMap(last); });
  }

  function drawMap(d) {
    const box = $('[data-role="map"]');
    if (!box) return;
    const { gates, assigned, next: nextWave, now, atOf } = wavesOf(d);
    const st = stationOf(d);
    const venue = venueOf(d, gates);
    const pts = (d.station_forecast && d.station_forecast.points) || [];
    const peak = pts.reduce((a, p) => (!a || p.queue_people > a.queue_people ? p : a), null);
    const shops = d.shops.map((s) => ({ ...s, ...(geo.get(s.shop_id) || {}) }));
    const inAll = d.shops.reduce((a, s) => a + s.checked_in, 0);
    box.setAttribute('aria-label', L(
      `지도: ${d.event.venue_name || ''}${gates.length ? `, 구역 출구 ${gates.length}곳` : ''}${st ? `, ${st.name}역${peak ? ` 최대 대기 ${num(Math.round(peak.queue_people))}명` : ''}` : ''}, 거점 ${d.shops.length}곳 체크인 ${inAll}건`,
      `Map: ${d.event.venue_name || ''}${gates.length ? `, ${gates.length} exits` : ''}${st ? `, ${st.name} station${peak ? ` peak queue ${num(Math.round(peak.queue_people))}` : ''}` : ''}, ${d.shops.length} shops with ${inAll} check-ins`));
    needGeo(d.shops);
    if (!map || !layer) return;
    const wide = box.clientWidth >= 520;
    const key0 = JSON.stringify([wide, d.server_time && d.server_time.slice(0, 16), gates, st, venue, peak && Math.round(peak.queue_people), d.departures.by_section, shops.map((s) => [s.lat, s.lng, s.checked_in, s.expected])]);
    if (key0 === drawKey) return; // 15초마다 같은 값이면 지도를 다시 그리지 않는다
    drawKey = key0;
    const put = (m) => { if (m) { map.removeLayer(m); layer.addLayer(m); } return m; };
    layer.clearLayers();
    if (venue && st) put(window.L.polyline([[venue.lat, venue.lng], [st.lat, st.lng]], { className: 'rt rt-approx', weight: 4, interactive: false }).addTo(map));
    if (st) { // 역 라벨을 먼저 놓아 겹칠 때 다른 라벨이 비키게 한다. 좁은 지도에서는 역 이름을 빼고 숫자만
      const n = peak ? num(Math.round(peak.queue_people)) : '';
      put(mark(map, [st.lat, st.lng], 'station'));
      put(chip(map, [st.lat, st.lng], n ? (wide ? L(`${st.name}역 최대 ${n}명`, `${st.name} peak ${n}`) : L(`최대 ${n}명`, `peak ${n}`)) : L(`${st.name}역`, st.name), { tone: 'ink', side: wide ? 'r' : 'b' }));
    }
    if (venue) put(mark(map, [venue.lat, venue.lng], 'venue')); // 출구 점이 공연장 표시 위에 오도록 먼저
    // 출구는 공연장 둘레에 몰려 있어 점으로만 찍고, 다음에 나갈 구역 하나만 크게 + 시각 라벨. 나머지 시각은 옆 목록에.
    // 배정 전(sections_assigned: false)에는 미리보기 계획의 출구라 흰 점으로만 찍고 "다음" 라벨을 달지 않는다(#88).
    const nextGate = nextWave && gates.find((g) => g.id === nextWave.id);
    gates.forEach((g) => {
      if (g === nextGate) return;
      put(mark(map, [g.lat, g.lng], !assigned ? 'gate-plan' : Date.parse(atOf(g)) <= now ? 'gate-past' : 'gate', g.id));
    });
    // 다음 출구 라벨: 출구 점 사이에는 자리가 없어, 공연장에서 그 출구 쪽으로 2.4배 나간 자리부터 45°씩 돌려 가며
    // 빈 자리를 찾고(settle), 출구 점과 가는 선으로 잇는다. 첫 구역은 엔진이 역 쪽에 두므로 역 라벨과 자주 겹친다.
    let nextChip = null;
    let lead = null;
    const spots = [];
    if (nextGate) {
      const g = nextGate;
      const t = hm(atOf(g));
      if (venue) {
        const k = Math.cos((venue.lat * Math.PI) / 180);
        const dx = (g.lng - venue.lng) * k * 2.4;
        const dy = (g.lat - venue.lat) * 2.4;
        [0, 45, -45, 90, -90, 135, -135, 180].forEach((deg) => {
          const a = (deg * Math.PI) / 180;
          const x = dx * Math.cos(a) - dy * Math.sin(a);
          const y = dx * Math.sin(a) + dy * Math.cos(a);
          spots.push({ at: [venue.lat + y, venue.lng + x / k], side: Math.abs(x) > Math.abs(y) ? (x > 0 ? 'r' : 'l') : (y > 0 ? 't' : 'b') });
        });
        lead = put(window.L.polyline([[g.lat, g.lng], spots[0].at], { className: 'ops-lead', weight: 2, interactive: false }).addTo(map));
      }
      put(mark(map, [g.lat, g.lng], 'gate-next', g.id));
      const first = spots[0] || { at: [g.lat, g.lng], side: wide ? 't' : 'r' };
      nextChip = put(chip(map, first.at, wide ? L(`다음 ${g.id}구역 ${t}`, `Next: ${g.id} ${t}`) : `${g.id} ${t}`, { tone: 'blue', side: first.side }));
    }
    if (venue) put(chip(map, [venue.lat, venue.lng], String(d.event.venue_name || 'KSPO DOME').replace(/\(.*\)$/, ''), { tone: 'ink', side: 'l' }));
    // 같은 골목의 거점은 붙어 있어 라벨을 하나로 합친다(250m 안). 체크인 있는 무리의 라벨이 먼저 자리를 잡게.
    const groups = [];
    shops.filter(isLL).forEach((s) => {
      put(mark(map, [s.lat, s.lng], s.checked_in ? 'shop-in' : 'shop'));
      const g = groups.find((x) => distM(x.at, s) < 250);
      if (g) { g.inN += s.checked_in; g.exp += s.expected; } else groups.push({ at: s, inN: s.checked_in, exp: s.expected });
    });
    const short = [];
    groups.filter((g) => g.exp > 0).sort((a, b) => b.inN - a.inN).forEach((g) => { // 올 예약이 없는 거점은 점만
      const m = put(chip(map, [g.at.lat, g.at.lng], L(`체크인 ${g.inN}/${g.exp}`, `${g.inN}/${g.exp} in`), { tone: g.inN ? 'blue' : '', side: 'r' }));
      if (m) short.push([m, `${g.inN}/${g.exp}`]);
    });
    // 지도 맞춤이 끝난 뒤: 다음 출구 라벨의 빈 자리를 찾고, 자리가 없어 숨은 거점 라벨은 숫자만 남겨 다시 놓는다.
    const chipEl = (m) => m && m.getElement && m.getElement() && m.getElement().querySelector('.chip-in');
    setTimeout(() => {
      if (!map || !map._loaded) return;
      const el = chipEl(nextChip);
      if (el && spots.length) {
        for (const sp of spots) {
          nextChip.setLatLng(sp.at);
          el.dataset.side = sp.side;
          if (lead) lead.setLatLngs([[nextGate.lat, nextGate.lng], sp.at]);
          declutter(map);
          if (el.style.visibility !== 'hidden') break;
        }
        if (el.style.visibility === 'hidden' && lead) lead.setStyle({ opacity: 0 });
      }
      let n = 0;
      short.forEach(([m, t]) => { const c = chipEl(m); if (c && c.style.visibility === 'hidden') { c.querySelector('b').textContent = t; n += 1; } });
      if (n) declutter(map);
    }, 450);
    const all = [venue, st, ...gates, ...shops.filter(isLL)].filter(isLL).map((p) => [p.lat, p.lng]);
    const key = JSON.stringify(all);
    if (all.length && key !== frameKey) {
      frameKey = key;
      fitMap(map, all, { top: 40, under: 44, side: wide ? 48 : 72, maxZoom: 16 });
    }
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
      series: [{ label: L('대기 인원 (관객 전원 이 역 가정)', 'People waiting (all attendees, this station)'), data: pts.map((p) => p.queue_people), color, width: 2.5 }],
      band: band ? { lo: pts.map((p) => p.p10), hi: pts.map((p) => p.p90), color, label: L('도착 ±30% 가정 범위', 'Arrivals ±30% (assumed)') } : null,
      yFmt: (v) => num(v), tipFmt: (v) => `${num(Math.round(v))}${L('명', '')}`,
    }));
  }

  let last = null;
  const isNumber = (n) => typeof n === 'number' && Number.isFinite(n);
  const asOf = (d) => Date.parse(d.server_time || '') || Date.now();
  // 귀가 예측은 행사 끝나는 날짜(xf.date, KST) 값이다. 오늘이면 "오늘 밤", 아니면 그 날짜로 말한다.
  const xfWhen = (date, nowMs, lang) => {
    const today = new Date(nowMs + 9 * 3600e3).toISOString().slice(0, 10);
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date || '');
    if (!m || date === today) return lang === 'ko' ? '오늘 밤' : 'tonight';
    return lang === 'ko' ? `${+m[2]}월 ${+m[3]}일 밤` : `on the night of ${date}`;
  };

  /** 단계 선: 공연 끝 -> 퇴장 -> 역 정점(예측 최대 대기 시각). 지난 단계는 체크, 지금 단계는 파란 숫자. */
  function drawSteps(d, peak, waves, assigned) {
    const end = Date.parse(d.event.end_time);
    const now = asOf(d);
    const peakAt = peak ? Date.parse(peak.t) : NaN;
    const stage = !(now >= end) ? 0 : isNumber(peakAt) && now >= peakAt ? 2 : 1;
    const range = assigned && waves.length ? `${hm(waves[0].at)}–${hm(waves[waves.length - 1].at)}` : L('배정 전', 'Not assigned');
    const steps = [
      [L('공연 끝', 'Show ends'), hm(d.event.end_time)],
      [L('퇴장', 'Exit'), range],
      [L('역 정점', 'Station peak'), peak ? hm(peak.t) : '—'],
    ];
    const ol = $('[data-role="steps"]');
    ol.style.setProperty('--p', String(stage / 2));
    ol.innerHTML = steps.map(([t, sub], i) => `<li class="${i < stage ? 'done' : i === stage ? 'on' : ''}"${i === stage ? ' aria-current="step"' : ''}><span class="ops-sd">${i < stage ? '<i class="ops-ck"></i><span class="sr-only">' + esc(L('끝남', 'Done')) + '</span>' : i + 1}</span><span class="ops-sn"><b>${esc(t)}</b><span class="num">${esc(sub)}</span></span></li>`).join('');
    return { end, now, stage };
  }

  /** 구역별(구역 이름순) 또는 시간순 출발 목록. */
  function drawDep(d) {
    const { list: waves, next, now } = wavesOf(d);
    const rows = d.departures.assigned && waves.length ? (tab === 'sec' ? [...waves].sort((x, y) => String(x.id).localeCompare(String(y.id))) : waves) : [];
    $('[data-role="dep"]').innerHTML = rows.length
      ? `<ol class="ops-waves">${rows.map((w) => {
        const past = Date.parse(w.at) <= now;
        const st = past ? L('출발함', 'Left') : w === next ? L('다음', 'Next') : '';
        const ct = w.count ? L(`예약 ${num(w.count)}팀`, `${num(w.count)} bookings`) : L('예약 없음', 'No bookings');
        return `<li class="${past ? 'past' : w === next ? 'next' : ''}"><span class="ops-bd" aria-hidden="true">${esc(w.id)}</span><span class="ops-nm">${esc(L(`${w.id}구역 출구`, `Exit ${w.id}`))}</span><span class="ops-ct num">${esc(st ? `${st} · ${ct}` : ct)}</span><b class="ops-tm num">${esc(hm(w.at))}</b></li>`;
      }).join('')}</ol>`
      : `<p class="ops-empty">${esc(L('아직 배정한 출발이 없어요.', 'No departures assigned yet.'))}</p>`;
  }

  function draw(d) {
    if (!$('[data-role="kpis"]')) frame();
    last = d;
    const { event: ev, bookings: bk, shops, departures: dep, station_forecast: fc } = d;
    answer(`${ev.title} · ${ev.venue_name} · ${L(`${hm(ev.end_time)} 종료`, `ends ${hm(ev.end_time)}`)}`);
    const sk = JSON.stringify(d.concurrent_events || []);
    if (sk !== stripKey) { stripKey = sk; $('[data-role="strip"]').innerHTML = stripHTML(d.concurrent_events, orgArea); }
    const pts = (fc && fc.points) || [];
    const peak = pts.reduce((a, p) => (!a || p.queue_people > a.queue_people ? p : a), null);
    const active = (bk.confirmed || 0) + (bk.checked_in_any || 0);
    // 핵심 숫자 띠: 서버가 준 값만. 관객 수가 없는 행사는 그 칸을 뺀다.
    const cell = (k, v, unit, cls = '') => `<div class="${cls}"><dt>${esc(k)}</dt><dd><b class="num">${esc(v)}</b>${unit ? `<small>${esc(unit)}</small>` : ''}</dd></div>`;
    $('[data-role="kpis"]').innerHTML = [
      cell(L('공연 끝', 'Show ends'), hm(ev.end_time), '', 'key'),
      isNumber(ev.attendance) ? cell(L('관객', 'Attendance'), num(ev.attendance), L('명', '')) : '',
      cell(L('예약', 'Bookings'), num(active), L('팀', '')),
      cell(L('체크인', 'Checked in'), num(bk.checked_in_any || 0), L('팀', '')),
    ].join('');
    const { list: waves, next, assigned } = wavesOf(d);
    const { end, now } = drawSteps(d, peak, waves, assigned);
    $('[data-role="asof"]').textContent = L(`${hm(new Date(now).toISOString())} 기준`, `as of ${hm(new Date(now).toISOString())}`);
    $('[data-role="exit-msg"]').textContent = !(now >= end)
      ? L(`${hm(ev.end_time)}에 공연이 끝나요.`, `The show ends at ${hm(ev.end_time)}.`)
      : !assigned ? L('공연이 끝났어요. 퇴장 배정을 하면 관객에게 출발 시각이 가요.', 'The show is over. Assign departures to send visitors their times.')
        : next ? L(`공연이 끝났어요. ${next.id}구역 출구가 ${hm(next.at)}에 나가요.`, `The show is over. Exit ${next.id} leaves at ${hm(next.at)}.`)
          : L('공연이 끝났어요. 모든 구역이 출발했어요.', 'The show is over. Every exit has left.');
    $('[data-role="peak"]').innerHTML = peak
      ? L(`역 앞 최대 대기 예측 <b class="num">${esc(num(Math.round(peak.queue_people)))}명</b> · ${esc(hm(peak.t))} · ${esc(fc.station)}역`, `Peak queue forecast <b class="num">${esc(num(Math.round(peak.queue_people)))}</b> · ${esc(hm(peak.t))} · ${esc(fc.station)}`)
      : esc(L('역 앞 대기 예측이 아직 없어요.', 'No station queue forecast yet.'));
    // 귀가 인원 예측(ml.exit_total, #274): 학습한 행사장만 값이 오고, 없으면(null) 줄을 숨긴다.
    const xf = d.exit_forecast;
    const xfEl = $('[data-role="exit-fc"]');
    const okXf = xf && isNumber(xf.total);
    xfEl.hidden = !okXf;
    xfEl.innerHTML = okXf
      ? L(`${esc(xfWhen(xf.date, asOf(d), 'ko'))} 귀가 예상 <b class="num">${esc(num(Math.round(xf.total)))}명</b>${isNumber(xf.lo80) && isNumber(xf.hi80) ? ` <span class="num">(80% 범위 ${esc(num(Math.round(xf.lo80)))}~${esc(num(Math.round(xf.hi80)))}명)</span>` : ''}`,
        `Expected riders ${esc(xfWhen(xf.date, asOf(d), 'en'))} <b class="num">${esc(num(Math.round(xf.total)))}</b>${isNumber(xf.lo80) && isNumber(xf.hi80) ? ` <span class="num">(80% range ${esc(num(Math.round(xf.lo80)))}–${esc(num(Math.round(xf.hi80)))})</span>` : ''}`)
      : '';
    if (okXf && xf.note) xfEl.title = xf.note; else xfEl.removeAttribute('title');
    const go = $('[data-act="depart"]');
    if (go) go.textContent = dep.assigned ? L('퇴장 다시 배정', 'Assign again') : active ? L(`${num(active)}팀에 출발 시각 보내기`, `Send departure times to ${num(active)} bookings`) : L('퇴장 배정 실행', 'Assign departures');
    $('[data-role="dep-take"]').textContent = dep.assigned
      ? (dep.unassigned ? L(`새 예약 ${num(dep.unassigned)}팀이 아직 배정 전이에요. 다시 배정하면 지금 예약 기준으로 덮어써요.`, `${num(dep.unassigned)} new bookings are not assigned. Assigning again overwrites with the current bookings.`) : L('다시 배정하면 지금 예약 기준으로 덮어써요.', 'Assigning again overwrites with the current bookings.'))
      : L('실행하면 관객 화면에 출발 시각과 출구가 떠요.', 'Visitors see their departure time and exit once you run it.');
    drawDep(d);
    // 역 앞 대기는 관객 전원이 이 역 한 곳으로 온다는 가정의 값이다. 실측 역 승차로 잡으면 개찰 대기는 거의 0이다(ml/README.md, #108).
    $('[data-role="q-take"]').textContent = fc ? `${fc.station}${L('역', ' Stn')} · ${fc.source === 'ml' ? L('예측 모델(베이스라인) 값', 'baseline model') : L('규칙 기반 계산 값', 'rule-based estimate')}${L('이에요. 관객 전원이 이 역으로 온다고 가정한 값이라 실측이 아니에요.', '. Assumes every attendee uses this station; not a measurement.')}` : '';
    drawChart(fc);
    const inAll = shops.reduce((a, s) => a + s.checked_in, 0);
    $('[data-role="shop-take"]').textContent = L(`${num(shops.length)}곳 · 체크인 ${num(inAll)}건`, `${num(shops.length)} · ${num(inAll)} check-ins`);
    $('[data-role="shops"]').innerHTML = shops.length
      ? `<ul class="ops-shops">${shops.map((s) => `<li class="${s.closed_at ? 'closed' : ''}">
          <b class="num os-n${s.checked_in ? '' : ' zero'}">${esc(num(s.checked_in))}<small>/${esc(num(s.expected))}</small></b>
          <span class="row-text"><span class="row-title">${esc(String(s.name || '').replace(VIRTUAL, ''))}</span>${s.pin ? `<span class="row-sub num">PIN ${esc(s.pin)}</span>` : ''}</span>
          ${s.closed_at ? `<span class="os-st">${esc(L(`${hm(s.closed_at)} 마감`, `closed ${hm(s.closed_at)}`))}</span>` : ''}</li>`).join('')}</ul>
        <p class="ops-cap">${esc(L('왼쪽 숫자는 체크인한 예약 / 올 예약이에요.', 'Left: checked-in / expected bookings.'))}</p>`
      : `<p class="ops-empty">${esc(L('이 행사에 가게가 없어요.', 'This event has no shops.'))}</p>`;
    drawMap(d);
    const demo = $('[data-role="demo"]');
    const adv = $('[data-role="adv"]');
    if (!ev.is_demo) { demo.innerHTML = ''; adv.innerHTML = ''; return; }
    if (!demo.firstChild) {
      adv.innerHTML = `<button type="button" class="btn btn-secondary btn-cta btn-block" data-act="end">${esc(L('시간 당기기: 지금 공연 종료', 'Skip ahead: end the show now'))}</button><button type="button" class="btn btn-secondary btn-cta btn-block" data-act="go">${esc(L('시간 당기기: 지금 첫 출발', 'Skip ahead: first departure now'))}</button>`;
      demo.innerHTML = `<section class="ops-card ops-demo" aria-labelledby="op-demo-h"><h3 class="ops-h" id="op-demo-h">${esc(L('시연 도구', 'Demo tools'))}</h3>
        <div class="ops-tools"><button type="button" class="btn btn-secondary btn-block" data-act="reset">${esc(L('시연 초기화', 'Reset the demo'))}</button></div></section>
        <section class="ops-card ops-demo" aria-labelledby="op-pref-h"><h3 class="ops-h" id="op-pref-h">${esc(L('취향 시연', 'Preference demo'))}</h3>
        <div class="ops-tools"><button type="button" class="btn btn-secondary btn-block" data-act="pref-seed">${esc(L('시연 일행 만들기', 'Create demo parties'))}</button>
        <button type="button" class="btn btn-secondary btn-block" data-act="pref-dessert">${esc(L('디저트 일행으로 보기', 'View as the dessert party'))}</button>
        <button type="button" class="btn btn-secondary btn-block" data-act="pref-pub">${esc(L('술집 일행으로 보기', 'View as the pub party'))}</button>
        <button type="button" class="btn btn-secondary btn-block" data-act="pref-new">${esc(L('새 일행으로 보기', 'View as a new party'))}</button></div>
        <p class="ops-hint" data-role="pref-now" role="status">${esc(L('일행을 고른 뒤 관객 화면에서 같은 문장으로 다시 찾아 보세요.', 'Pick a party, then search the same sentence in the audience view.'))}</p>
        <a class="btn-text" href="#/start">${esc(L('관객 화면 열기', 'Open the audience view'))}</a></section>`;
      const go2 = (to) => async () => { const r = await demoAdvance(to); return L(`종료 ${hm(r.end_time)}${r.first_depart_at ? `, 첫 출발 ${hm(r.first_depart_at)}` : ''}로 당겼어요.`, `Moved: ends ${hm(r.end_time)}${r.first_depart_at ? `, first departure ${hm(r.first_depart_at)}` : ''}.`); };
      adv.querySelector('[data-act="end"]').addEventListener('click', (e) => act(e.currentTarget, go2('end')));
      adv.querySelector('[data-act="go"]').addEventListener('click', (e) => act(e.currentTarget, go2('depart')));
      demo.querySelector('[data-act="reset"]').addEventListener('click', (e) => askReset(e.currentTarget));
      const now = demo.querySelector('[data-role="pref-now"]');
      demo.querySelector('[data-act="pref-seed"]').addEventListener('click', (e) => act(e.currentTarget, async () => { await prefSeed(); now.textContent = L('시연 일행 3팀(디저트·술집·새 일행)을 만들었어요.', 'Created 3 demo parties (dessert, pub, new).'); return L('시연 일행을 만들었어요.', 'Demo parties created.'); }));
      ['dessert', 'pub', 'new'].forEach((k) => demo.querySelector(`[data-act="pref-${k}"]`).addEventListener('click', (e) => act(e.currentTarget, async () => { const r = await prefParty(k); now.textContent = L(`지금 이 브라우저: ${r.label}`, `This browser is now: ${r.label}`); return L('일행을 바꿨어요.', 'Party switched.'); })));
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
      else if (first) { stop(); body.classList.add('ops-state'); body.innerHTML = errorHTML(err); body.querySelector('[data-retry]')?.addEventListener('click', boot); }
    }
  }
  /** 행사 목록(드롭다운)을 불러와 고른 행사를 정한다. 목록을 못 받아도 시연 행사 ID로 계속한다(주최사 로그인 필요는 로그인 화면으로). */
  async function fetchEvents() {
    const r = await loadOrgEvents();
    if (!alive) return;
    orgArea = r.area;
    const id = pickEvent(r.events, r.defaultId);
    if (id) eventId = id;
    const box = pickBox();
    box.innerHTML = pickerHTML(r.events, eventId);
    const sel = box.querySelector('select');
    if (sel) sel.addEventListener('change', () => switchTo(sel.value));
  }
  /** 행사를 바꾸면 지도, 그래프, 거점 좌표, 15초 갱신을 새 행사 기준으로 처음부터 다시 그린다. */
  function switchTo(id) {
    if (!id || id === eventId) return;
    eventId = id;
    saveEvent(id);
    geo.clear();
    last = null;
    stripKey = '';
    $('[data-role="strip"]').innerHTML = '';
    say('');
    start();
  }
  async function boot() {
    try { await fetchEvents(); } catch (err) {
      if (err.code === 'forbidden') { drawLogin(); return; }
      pickBox().innerHTML = ''; // 목록이 없으면 시연 행사 하나로 간다
    }
    if (alive) start();
  }
  function start() {
    stop();
    body.classList.remove('ops-state');
    body.innerHTML = skelKpis(4);
    timer = setInterval(() => { if (!document.hidden) load(); }, POLL_MS);
    load(true);
  }
  boot();
  return () => { alive = false; stop(); closeSheet(); if (ctx.top) ctx.top.innerHTML = ''; };
}
