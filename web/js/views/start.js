// 홈 ① (Figma 79:431): 지도에 이 공연 끝난 뒤 갈 수 있는 동선 여러 가지를 색별로 그리고, 아래 밤 남색 판이 AI 상담의 첫 입력칸이다.
// 보내면 #/concierge로 넘어가 그 말을 바로 보낸다(대화는 한 곳, 아래 탭 "AI 상담"과 같은 상태). 조건 확인·확정·실패 시 /api/parse 대체는 concierge.js.
// "바꾸기"는 오늘 밤 공연을 고르는 시트(①-1). 맨 아래 줄을 누르면 막차·날씨·혼잡 자세히 시트가 열린다.
import { t, tt, getLang } from '../i18n.js';
import { api, MOCK, isDemoEvent } from '../api.js';
import { getState, setState } from '../state.js';
import { esc, won, hm, dayKey } from '../format.js';
import { stageMap, frame, distM, KSPO, STATIONS } from '../stage.js';
import { routeColor, inkOn, venuePin, drawRoutes, loadSampleRoutes, pointsOf } from '../routes-map.js';
import { shortTitle } from './packages.js';
import { ICON, openSheet, closeSheet, congestionPill, levelFromIndex, levelLabel, levelRank, tag } from '../ui.js';
import { DEFAULT_FORM, FALLBACK_EVENT, NO_SHOW, evTitle, isNoShow, dailyStartText, openConditions } from '../conditions.js';

// 이렇게 말해 보세요: 누르면 그 문장으로 AI 상담을 시작한다(Figma 79:482). 공연 이름·날짜는 문장에 넣지 않는다 —
// 어느 공연인지는 "내 공연 줄"에서 고른 것을 쓴다.
const EXAMPLES = [
  { text: '공연 끝나고 친구 둘이랑 1인 5만 원 안쪽으로 먹고, 마곡 귀가', en: 'After the show, two friends, up to 50,000 won each for food, home to Magok' },
  { text: '콘서트 끝나고 둘이서 조용히 한잔만', en: 'Two of us after the concert, just one quiet drink' },
  { text: '공연 뒤 혼자 골목에서 가볍게 한 곳', en: 'Alone after the show, one light stop in an alley' },
];
const evName = (e) => `${evTitle(e)}${e.source === 'sample' || isDemoEvent(e) ? tt(' (가상)', ' (sample)') : ''}`;

/** 오늘 밤 공연 고르기 목록: 시연 행사, 오늘 끝나는 공연, 없으면 앞으로 가장 가까운 공연 몇 개. */
function tonightEvents(all) {
  const today = dayKey(new Date().toISOString());
  const rest = all.filter((e) => !isDemoEvent(e) && e.end);
  const tonight = rest.filter((e) => dayKey(e.end) === today);
  const soon = rest.filter((e) => new Date(e.end).getTime() >= Date.now()).sort((a, b) => new Date(a.end) - new Date(b.end)).slice(0, 5);
  return [...all.filter(isDemoEvent), ...(tonight.length ? tonight : soon)].slice(0, 6);
}

/** 막차(HH:MM)까지 남은 분. 04시 전 시각은 자정 넘은 막차로 본다. 이미 지났으면 0 이하. */
function minutesToLast(hhmm) {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm || '');
  if (!m) return null;
  const [h, mi] = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date()).split(':').map(Number);
  let now = h * 60 + mi;
  let last = Number(m[1]) * 60 + Number(m[2]);
  if (last < 240) last += 1440;
  if (now < 240) now += 1440;
  return last - now;
}
const leftText = (min) => (min == null ? '' : min <= 0 ? tt('막차가 끝났어요', 'Last train has gone')
  : tt(`막차까지 ${min >= 60 ? `${Math.floor(min / 60)}시간 ` : ''}${min % 60}분`, `${min >= 60 ? `${Math.floor(min / 60)} h ` : ''}${min % 60} min to the last train`).replace(' 0분', ''));

export async function render(root) {
  const st = getState();
  const en = getLang() === 'en';
  const form = { ...DEFAULT_FORM, ...(st.form || {}), gender: st.gender ?? (st.form && st.form.gender) ?? null };
  let events = [];
  let gone = false;

  root.innerHTML = `
  <div class="scr scr-home">
    <div class="stage stage-home">
      <div class="stage-el" data-role="map" aria-label="${esc(tt('공연장에서 갈 수 있는 동선 지도', 'Map of routes from the venue'))}"></div>
    </div>
    <div class="panel panel-home">
      <section class="slab" aria-labelledby="start-h">
        <button type="button" class="slab-show" data-role="show" aria-haspopup="dialog">
          <span class="ss-t" data-role="show-t"><span class="sk sk-pill" aria-hidden="true"></span></span><b>${esc(tt('바꾸기', 'Change'))}</b>
        </button>
        <form class="ask" novalidate>
          <h1 id="start-h" class="slab-h"><label for="q">${esc(tt('공연 끝나고,', 'After the show,'))}<br>${esc(tt('어떤 밤을 보낼까요?', 'what kind of night?'))}</label></h1>
          <div class="slab-say">
            <textarea id="q" rows="1" maxlength="600" placeholder="${esc(tt('AI에게 편하게 말해 보세요', 'Just tell the AI'))}" enterkeyhint="send">${esc(st.homeDraft || '')}</textarea>
            <button type="submit" class="slab-send" aria-label="${esc(tt('AI에게 보내기', 'Send to AI'))}">${ICON.send}</button>
          </div>
        </form>
        <button type="button" class="slab-foot" data-role="live-more" aria-haspopup="dialog" aria-label="${esc(tt('오늘 밤 막차와 날씨, 혼잡 자세히', 'Last train, weather and crowds tonight'))}">
          <span data-role="t-last"><span class="sk sk-pill" aria-hidden="true"></span></span><b data-role="t-left"></b>
        </button>
      </section>
      <section class="home-sec" aria-labelledby="ex-h">
        <h2 id="ex-h" class="hs-h">${esc(tt('이렇게 말해 보세요', 'Try saying'))}</h2>
        <ul class="home-card">
          ${EXAMPLES.map((x, i) => `<li><button type="button" class="ex-row" data-example="${i}"><span>${esc(en ? x.en : x.text)}</span><img src="assets/icons/fill-arrow.svg" alt="" width="20" height="20"></button></li>`).join('')}
        </ul>
      </section>
      <section class="home-sec" data-role="pop" aria-labelledby="pop-h" hidden>
        <div class="hs-head"><h2 id="pop-h" class="hs-h">${esc(tt('오늘 밤 추천 동선', 'Routes for tonight'))}</h2>
          <button type="button" class="hs-more" data-role="pop-more" aria-expanded="false">${esc(tt('모두 보기', 'See all'))}</button></div>
        <ul class="home-card" data-role="pop-list"></ul>
        <p class="home-note">${esc(tt('가격은 2명, 마곡 귀가를 기준으로 한 예시예요.', 'Prices assume 2 people heading home to Magok.'))}</p>
      </section>
      <ul class="home-card more-list">
        <li><a class="line-row" href="#/how">${ICON.coin}<span class="lr-t">${esc(t('start.howTitle'))}</span>${ICON.chevR}</a></li>
        <li><a class="line-row" href="#/shop">${ICON.store}<span class="lr-t">${esc(tt('거점 체크인 (가게 직원용)', 'Shop check-in (staff)'))}</span>${ICON.chevR}</a></li>
        <li><a class="line-row" href="#/sources">${ICON.db}<span class="lr-t">${esc(t('start.dataRow'))}</span>${ICON.chevR}</a></li>
      </ul>
      ${MOCK ? `<p class="caption home-foot">${esc(t('common.mockNotice'))}</p>` : ''}
    </div>
  </div>`;

  const $ = (sel) => root.querySelector(sel);
  const q = $('#q');

  const currentEvent = () => (isNoShow(form) ? null : events.find((e) => e.id === form.event_id) || null);
  // 내 공연 줄: "KSPO DOME 콘서트 (가상) · 22:10 끝"
  function drawShow() {
    const ev = currentEvent();
    if (gone) return; // 이미 다른 화면으로 넘어감(첫 말을 보내면 바로 AI 상담으로 간다)
    if (isNoShow(form)) { $('[data-role="show-t"]').textContent = tt(`공연 없이 · ${dailyStartText()}`, `No show · ${dailyStartText()}`); return; }
    $('[data-role="show-t"]').textContent = ev ? `${evName(ev)}${ev.end ? ` · ${tt(`${hm(ev.end)} 끝`, `ends ${hm(ev.end)}`)}` : ''}` : tt('공연을 골라 주세요', 'Pick a show');
  }

  // events (sample + real shows) for the show sheet, the conditions sheet and the map
  const eventsReady = (async () => {
    try {
      // KOPIS / Seoul culture showtimes (when the server has them) come merged with the sample events; the demo event is first.
      events = await api.events('jamsil');
      if (!isNoShow(form) && !events.some((e) => e.id === form.event_id)) {
        const pick = tonightEvents(events)[0] || events.find((e) => e.id === FALLBACK_EVENT) || events[0];
        form.event_id = pick ? pick.id : null;
        setState({ form: { ...form } }); // AI 상담도 같은 공연으로 묻는다
      }
    } catch (_) { events = []; }
    drawShow();
    drawStage();
  })();

  // ---------------------------------------------------------------- the map: venue pin + sample routes in their own colours
  const map = stageMap($('[data-role="map"]'), { zoom: 15 });
  // 휴대폰 첫 화면에 남색 판 전체(아래 가장자리까지)가 탭 바 위에 보이도록, 판 높이를 재서 지도 높이 계산에 넘긴다(#217)
  const scr = $('.scr-home');
  const slab = $('.slab');
  const fit = () => { scr.style.setProperty('--home-slab-h', `${Math.ceil(slab.getBoundingClientRect().height)}px`); if (map) map.invalidateSize(); };
  const ro = window.ResizeObserver ? new ResizeObserver(fit) : null;
  if (ro) ro.observe(slab); else fit();
  let ctl = null;
  let venuePinMarker = null;
  let routes = [];
  let picked = -1;
  let showAll = false;
  let routeSeq = 0;
  const ends = [];

  function drawPop() {
    if (gone) return;
    const box = $('[data-role="pop"]');
    box.hidden = !routes.length;
    if (!routes.length) return;
    $('[data-role="pop-more"]').hidden = routes.length <= 3;
    $('[data-role="pop-list"]').innerHTML = routes.slice(0, showAll ? 8 : 3).map((r, i) => {
      const c = routeColor(i + 1);
      return `<li><button type="button" class="pop-row" data-pop="${i}" aria-pressed="${picked === i}"><i class="rank" style="background:${c};color:${inkOn(c)}">${i + 1}</i><span class="pt">${esc(shortTitle(r.names))}</span>${r.price != null ? `<b class="pp num">${esc(tt(`1인 ${won(r.price)}`, `${won(r.price)} pp`))}</b>` : ''}</button></li>`;
    }).join('');
  }
  async function drawStage() {
    const ev = currentEvent();
    if (!map || gone) return;
    const v = ev && typeof ev.lat === 'number' ? { lat: ev.lat, lng: ev.lng } : KSPO;
    if (ctl) ctl.remove();
    if (venuePinMarker) venuePinMarker.remove();
    ctl = null; routes = []; picked = -1;
    drawPop();
    venuePinMarker = venuePin(map, [v.lat, v.lng]);
    map.setView([v.lat, v.lng], 15);
    drawLast(v);
    const my = ++routeSeq;
    const refit = () => frame(map, [[v.lat, v.lng], ...(ctl ? ctl.points() : [])], { top: 28, under: 64, side: 28, maxZoom: 17 });
    try {
      const rs = await loadSampleRoutes(ev, { onChange: (r) => { if (my === routeSeq && ctl) ctl.sync(r); } });
      if (my !== routeSeq) return;
      // 길 따라 다시 받는 동안 잠깐 기다려, 선이 한 번만(곧은 선이 길로 바뀌지 않고) 그려지게 한다
      if (rs.done) await Promise.race([rs.done, new Promise((ok) => setTimeout(ok, 1500))]);
      if (my !== routeSeq) return;
      routes = rs;
      map.invalidateSize();
      frame(map, [[v.lat, v.lng], ...pointsOf(rs)], { top: 28, under: 64, side: 28, maxZoom: 17 }); // 그리기 전에 틀을 맞춰 두면 그리는 중 확대가 없다
      ctl = drawRoutes(map, rs);
      drawPop();
      refit();
      rs.done?.then(() => { if (my === routeSeq) { ctl.sync(); refit(); } });
    } catch (_) { routes = []; drawPop(); }
  }
  /** 입력 판 맨 아래 줄: 공연장에서 가까운 역의 막차와 남은 시간. */
  async function drawLast(v) {
    const near = STATIONS.map((s) => ({ ...s, d: distM(v, s) })).sort((a, b) => a.d - b.d).slice(0, 2);
    const lastEl = $('[data-role="t-last"]');
    const leftEl = $('[data-role="t-left"]');
    if (!lastEl || !leftEl) return;
    leftEl.textContent = '';
    for (const s of near) {
      const r = await api.optional('GET', `/api/external/subway?station=${encodeURIComponent(s.name.replace(/역$/, ''))}`).catch(() => null);
      const tt0 = (r && r.timetable) || {};
      const last = [0, 6].includes(new Date().getDay()) && tt0.last_train_weekend ? tt0.last_train_weekend : tt0.last_train;
      if (!last) continue;
      lastEl.textContent = tt(`${s.name} 막차 ${last}`, `${s.en || s.name} last train ${last}`);
      const tick = () => { leftEl.textContent = leftText(minutesToLast(last)); };
      tick();
      ends.push(setInterval(tick, 30000));
      return;
    }
    lastEl.textContent = tt('막차 정보를 불러오지 못했어요', 'Last train unavailable');
  }

  // ---------------------------------------------------------------- 오늘 밤 어느 공연을 보셨나요? (①-1)
  function openShowSheet() {
    const list = tonightEvents(events);
    const daily = isNoShow(form);
    const pickId = daily ? NO_SHOW : list.some((e) => e.id === form.event_id) ? form.event_id : (list[0] && list[0].id);
    const dlg = openSheet({
      title: tt('오늘 밤 어느 공연을 보셨나요?', 'Which show did you see tonight?'),
      body: `<div class="show-list" role="radiogroup" aria-label="${esc(tt('공연', 'Show'))}">${list.map((e) => `<label class="show-opt"><input type="radio" name="show" value="${esc(e.id)}" ${e.id === pickId ? 'checked' : ''}><span class="so-t">${esc(evName(e))}</span>${e.end ? `<b class="so-end num">${esc(tt(`${hm(e.end)} 끝`, `${hm(e.end)} end`))}</b>` : ''}</label>`).join('')}
        <label class="show-opt"><input type="radio" name="show" value="${NO_SHOW}" ${pickId === NO_SHOW ? 'checked' : ''}><span class="so-t">${esc(tt('공연 없이 이용 (오늘 밤 골목만)', 'No show (just the alleys tonight)'))}</span><b class="so-end num">${esc(dailyStartText())}</b></label></div>
        <button type="button" class="show-other" data-role="show-other">${esc(tt('목록에 없는 공연이에요', 'My show is not listed'))}</button>`,
      foot: `<button type="button" class="btn btn-primary btn-cta" data-role="show-go">${esc(tt('이걸로 시작', 'Start with this'))}</button>`,
    });
    dlg.querySelector('[data-role="show-go"]').addEventListener('click', () => {
      const v = dlg.querySelector('input[name="show"]:checked');
      if (v && v.value === NO_SHOW && !isNoShow(form)) { form.mode = 'daily'; form.event_id = null; setState({ form: { ...form } }); drawShow(); drawStage(); }
      else if (v && v.value !== NO_SHOW && (v.value !== form.event_id || form.mode !== 'event')) { form.mode = 'event'; form.event_id = v.value; setState({ form: { ...form } }); drawShow(); drawStage(); }
      closeSheet();
    });
    dlg.querySelector('[data-role="show-other"]').addEventListener('click', () => { closeSheet(); editConditions(); });
  }
  $('[data-role="show"]').addEventListener('click', async () => { await eventsReady; openShowSheet(); });
  root.addEventListener('click', (e) => {
    const row = e.target.closest('[data-pop]');
    if (row) { picked = picked === Number(row.dataset.pop) ? -1 : Number(row.dataset.pop); if (ctl) ctl.select(picked); drawPop(); root.querySelector(`[data-pop="${row.dataset.pop}"]`)?.focus({ preventScroll: true }); }
  });
  $('[data-role="pop-more"]').addEventListener('click', (e) => {
    showAll = !showAll;
    e.currentTarget.textContent = showAll ? tt('접기', 'Show fewer') : tt('모두 보기', 'See all');
    e.currentTarget.setAttribute('aria-expanded', String(showAll));
    drawPop();
  });
  function editConditions() {
    const before = `${form.mode}:${form.event_id}`;
    openConditions({ form, events, onClose: () => { setState({ form: { ...form }, gender: form.gender || null }); if (`${form.mode}:${form.event_id}` !== before) { drawShow(); drawStage(); } } });
  }

  // ---------------------------------------------------------------- today in Jamsil
  const live = todayCard(root);
  $('[data-role="live-more"]').addEventListener('click', () => openLiveSheet(live));

  // ---------------------------------------------------------------- 보내기: AI 상담으로 넘어가 첫 말을 바로 보낸다(글은 잃지 않는다)
  function ask(text) {
    const s = String(text || '').trim();
    if (!s) { q.focus(); return; }
    setState({ pendingAsk: s, homeDraft: '' });
    location.hash = '#/concierge';
  }
  root.querySelectorAll('[data-example]').forEach((b) => b.addEventListener('click', () => {
    const ex = EXAMPLES[Number(b.dataset.example)];
    ask(en ? ex.en : ex.text);
  }));
  const autoSize = () => { q.style.height = 'auto'; q.style.height = `${Math.min(140, q.scrollHeight)}px`; };
  q.addEventListener('input', () => { autoSize(); setState({ homeDraft: q.value }); });
  q.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); root.querySelector('form').requestSubmit(); }
  });
  root.querySelector('form').addEventListener('submit', (e) => { e.preventDefault(); ask(q.value); });

  return () => { gone = true; if (ro) ro.disconnect(); routeSeq += 1; ends.forEach(clearInterval); closeSheet(); if (map) map.remove(); };
}


// ------------------------------------------------------------------ today in Jamsil
/** Fills the three cells and keeps what it fetched for the details sheet. Each cell falls back to "—". */
function todayCard(root) {
  const en = getLang() === 'en';
  const data = { train: null, weather: null, places: null };
  const cell = (role, v, s, cls = '') => {
    const el = root.querySelector(`[data-role="${role}"]`);
    const sub = root.querySelector(`[data-role="${role}-s"]`);
    if (!el || !el.isConnected) return;
    el.className = `v ${cls}`.trim();
    el.innerHTML = v;
    sub.textContent = s || ' ';
  };
  const dash = '<span class="dash">—</span>';

  api.optional('GET', `/api/external/subway?station=${encodeURIComponent('잠실')}`).then((s) => {
    data.train = s || null;
    const tt0 = (s && s.timetable) || {};
    const weekend = [0, 6].includes(new Date().getDay());
    const last = weekend && tt0.last_train_weekend ? tt0.last_train_weekend : tt0.last_train;
    if (!last) { cell('t-train', dash, tt('정보 없음', 'No data'), 'num'); return; }
    cell('t-train', esc(last), s.fallback ? tt(weekend ? '주말 시간표' : '평일 시간표', 'Timetable') : tt('실시간', 'Live'), 'num');
  }).catch(() => cell('t-train', dash, tt('정보 없음', 'No data'), 'num'));

  api.optional('GET', '/api/external/weather?area=jamsil').then((w) => {
    data.weather = w || null;
    const now = w && (w.now || (w.hours || [])[0]);
    if (!w || w.fallback || !now || now.tmp == null) { cell('t-temp', dash, tt('예보 없음', 'No forecast'), 'num'); return; }
    cell('t-temp', `${Math.round(now.tmp)}℃`, now.feels != null ? tt(`체감 ${Math.round(now.feels)}℃`, `feels ${Math.round(now.feels)}℃`) : tt('예보', 'Forecast'), 'num');
  }).catch(() => cell('t-temp', dash, tt('예보 없음', 'No forecast'), 'num'));

  api.get('/api/places?area=jamsil').then((rows) => {
    const top = (rows || []).filter((p) => p.congestion).sort((a, b) => (b.congestion.index || 0) - (a.congestion.index || 0));
    data.places = top;
    if (!top.length) { cell('t-crowd', dash, tt('정보 없음', 'No data')); return; }
    const c = top[0].congestion;
    const level = c.level || levelFromIndex(c.index);
    cell('t-crowd', `<span class="dot" aria-hidden="true"></span>${esc(levelLabel(level))}`, tt('예측', 'Forecast'), `cg-${levelRank(level) + 1}`);
  }).catch(() => cell('t-crowd', dash, tt('정보 없음', 'No data')));

  return data;
}

function openLiveSheet(data) {
  const en = getLang() === 'en';
  const parts = [];
  const s = data.train;
  if (s) {
    const tt0 = s.timetable || {};
    const trains = (s.trains || []).filter((x) => x.seconds != null || x.message).slice(0, 3);
    const weekend = [0, 6].includes(new Date().getDay());
    const last = weekend && tt0.last_train_weekend ? tt0.last_train_weekend : tt0.last_train;
    parts.push(`<section class="widget"><div class="w-head">${ICON.train}<h3>${esc(tt('잠실역 막차', 'Last train, Jamsil'))}</h3>${s.fallback ? tag('timetable') : tag('live')}</div>
      ${last ? `<p class="w-big num">${esc(last)}</p><p class="w-sub">${esc(tt(weekend ? '주말 시간표' : '평일 시간표', weekend ? 'Weekend timetable' : 'Weekday timetable'))}${(tt0.lines || []).length ? ` · ${esc((tt0.lines || []).map((l) => (en ? `Line ${l}` : `${l}호선`)).join(', '))}` : ''}</p>` : ''}
      ${trains.length ? `<ul class="w-list">${trains.map((x) => `<li><span>${esc(x.direction || x.destination || '')}</span><b class="num">${x.seconds != null ? esc(tt(`${Math.max(1, Math.round(x.seconds / 60))}분 뒤`, `in ${Math.max(1, Math.round(x.seconds / 60))} min`)) : esc(x.message || '')}</b></li>`).join('')}</ul>` : ''}
      ${(tt0.last_trains || []).length && !trains.length ? `<ul class="w-list">${tt0.last_trains.slice(0, 3).map((x) => `<li><span>${esc(x.to)} ${esc(tt('방면', ''))}</span><b class="num">${esc(x.time)}</b></li>`).join('')}</ul>` : ''}</section>`);
  }
  const w = data.weather;
  const now = w && (w.now || (w.hours || [])[0]);
  if (w && !w.fallback && now && now.tmp != null) {
    const rainy = w.flags && (w.flags.rain || w.flags.snow);
    const temps = (w.hours || []).map((h) => h.tmp).filter((x) => typeof x === 'number');
    const minT = temps.length ? Math.min(...temps) : null;
    parts.push(`<section class="widget"><div class="w-head">${rainy ? ICON.rain : ICON.cloud}<h3>${esc(tt('잠실 날씨', 'Jamsil weather'))}</h3>${w.sample ? tag('sampleData') : tag('forecast')}</div>
      <p class="w-big num">${Math.round(now.tmp)}℃</p>
      <p class="w-sub">${esc([now.feels != null ? tt(`체감 ${Math.round(now.feels)}℃`, `feels ${Math.round(now.feels)}℃`) : null, minT != null ? tt(`자정까지 최저 ${Math.round(minT)}℃`, `low ${Math.round(minT)}℃ by midnight`) : null].filter(Boolean).join(' · '))}</p>
      <p class="w-note">${esc(w.indoor_recommended ? tt('비·눈·한파 예보라 실내 위주 패키지를 권해요.', 'Rain, snow or cold ahead: indoor-heavy packages suggested.') : tt('비 소식은 없어요. 따릉이·러닝 구간도 괜찮아요.', 'No rain expected; bike and run legs are fine.'))}</p></section>`);
  }
  const top = (data.places || []).slice(0, 5);
  if (top.length) {
    parts.push(`<section class="widget"><div class="w-head">${ICON.group}<h3>${esc(tt('거점 혼잡', 'Hotspot crowding'))}</h3>${tag('forecast')}</div>
      <ul class="w-rows">${top.map((p) => `<li><span class="nm">${esc(en && p.name_en ? p.name_en : p.name)}</span>${congestionPill(p.congestion)}</li>`).join('')}</ul></section>`);
  }
  openSheet({
    title: t('start.liveTitle'),
    body: parts.join('') || `<p class="sub">${esc(tt('지금은 불러온 정보가 없어요. 잠시 뒤에 다시 열어 주세요.', 'Nothing has loaded yet. Try again in a moment.'))}</p>`,
  });
}
