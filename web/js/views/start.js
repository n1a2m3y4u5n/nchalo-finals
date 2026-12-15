// 홈: one sentence -> /api/parse infers the type and fills the conditions (live, debounced) -> /api/plan ->
// #/packages. The conditions are editable in a sheet; "오늘 잠실" is one compact card (last train,
// temperature, crowding) whose details open in a sheet; the explainer and the data page are list rows.
import { t, tt, getLang } from '../i18n.js';
import { api, MOCK, isDemoEvent } from '../api.js';
import { getState, setState, HOMES, nearestHome } from '../state.js';
import { esc, won, dateLabel, hm, people } from '../format.js';
import { stageMap, chip, mark, frame, distM, KSPO, STATIONS } from '../stage.js';
import { errorBlock, ICON, modeLabel, openSheet, closeSheet, congestionPill, levelFromIndex, levelLabel, levelRank, tag } from '../ui.js';

// Each example names its date so it lands on the intended event (checked against the live /api/parse).
// `expect` is also applied after parsing when that event is in the list, so a chip never drifts to another show.
const EXAMPLES = [
  { label: ['KSPO DOME 콘서트 뒤 둘이서', 'Two of us after the KSPO DOME show'],
    text: 'KSPO DOME 콘서트 끝나고 둘이서 조용한 데서 한잔, 11시 반엔 집 가야 해',
    en: 'Two of us after the KSPO DOME show, a quiet drink, home by 11:30', expect: null },
  { label: ['공연 뒤 혼자 골목 한잔', 'Alone after the show'],
    text: '공연 끝나고 혼자 조용한 골목에서 한잔, 1인 3만원, 강남 귀가',
    en: 'Alone after the show, a quiet alley drink, 30,000 won, home to Gangnam', expect: null },
  { label: ['석촌호수 5km 러닝', 'Seokchon Lake 5 km run'],
    text: '석촌호수 5km 플로깅 러닝', en: '5 km plogging run around Seokchon Lake', expect: null },
];
const MODES = ['event', 'running', 'daily', 'foreign'];
const PREFS = [['야경', 'Night view'], ['음식', 'Food'], ['디저트', 'Dessert'], ['조용한 곳', 'Quiet'], ['플로깅', 'Plogging']];
// event_id is picked once the event list arrives: the demo event (시연 행사, /api/events top) when there is one,
// otherwise FALLBACK_EVENT, otherwise the first event (#54).
const DEFAULT_FORM = { mode: 'event', event_id: null, party_size: 2, budget_per_person: 50000, home: 'magok', prefs: [], gender: null };
const FALLBACK_EVENT = 'ev-002';

function tonightIso(hour = 20) {
  const f = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit' });
  return `${f.format(new Date())}T${String(hour).padStart(2, '0')}:00:00+09:00`;
}
const PIN = '<svg viewBox="0 0 24 24"><path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.4"/></svg>';
const evTitle = (e) => String(e.title || '').replace(/^\[샘플\]\s*/, '');

export async function render(root) {
  const st = getState();
  const en = getLang() === 'en';
  const form = { ...DEFAULT_FORM, ...(st.form || {}), gender: st.gender ?? (st.form && st.form.gender) ?? null };
  let parsed = st.request || null;
  let lastParsedText = st.text || '';
  let understood = !!(parsed && st.text);
  let events = [];
  let parseTimer = null;
  let parseSeq = 0;
  let parsing = false;

  root.innerHTML = `
  <div class="scr scr-home">
    <div class="stage">
      <div class="float-bar">
        <span class="fb-pin" aria-hidden="true">${PIN}</span>
        <span class="fb-t" data-role="fb-venue">${esc(tt('잠실·송파', 'Jamsil'))}</span>
        <span class="fb-s num" data-role="fb-date"></span>
        <button type="button" class="fb-menu" data-role="open-menu" aria-label="${esc(tt('메뉴', 'Menu'))}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4.5 7h15M4.5 12h15M4.5 17h15"/></svg></button>
      </div>
      <div class="stage-el" data-role="map" aria-label="${esc(tt('공연장 주변 지도: 공연 끝 시각, 가까운 역 막차, 2차 골목', 'Map around the venue'))}"></div>
    </div>
    <div class="panel">
      <span class="grab" aria-hidden="true"></span>
      <form class="ask" novalidate>
        <h1 id="start-h" class="panel-h"><label for="q">${esc(tt('공연 끝나고, 어떤 밤을 보낼까요?', 'After the show, what kind of night?'))}</label></h1>
        <textarea id="q" class="ask-well" rows="2" maxlength="300" placeholder="${esc(en ? 'Two of us after the show, a quiet drink somewhere, home by 11:30' : '공연 끝나고 둘이서 조용한 데서 한잔, 11시 반엔 집 가야 해')}" aria-describedby="q-parsed" enterkeyhint="go">${esc(st.text || '')}</textarea>
        <p class="parsed" id="q-parsed" data-role="parsed" aria-live="polite"></p>
        <div class="ask-acts">
          <button class="btn btn-primary btn-cta" type="submit" data-role="submit">${esc(tt('이 문장으로 동선 만들기', 'Plan my night'))}</button>
          <button type="button" class="btn btn-secondary ask-edit" data-role="edit" aria-haspopup="dialog">${esc(tt('조건', 'Options'))}</button>
        </div>
        <p class="status" role="status" aria-live="polite" data-role="status"></p>
        <div data-role="submit-error"></div>
      </form>
      <section class="today" aria-labelledby="today-h">
        <div class="today-head"><h2 id="today-h">${esc(t('start.today'))}</h2>
          <button type="button" class="btn-text" data-role="live-more" aria-haspopup="dialog">${esc(tt('자세히', 'Details'))}${ICON.chevR}</button></div>
        <dl class="today-grid">
          <div class="tg-main"><dt>${esc(tt('잠실역 막차', 'Last train'))}</dt><dd class="v num" data-role="t-train"><span class="sk" aria-hidden="true"></span></dd><dd class="s" data-role="t-train-s">&nbsp;</dd></div>
          <div><dt>${esc(tt('기온', 'Temp'))}</dt><dd class="v num" data-role="t-temp"><span class="sk" aria-hidden="true"></span></dd><dd class="s" data-role="t-temp-s">&nbsp;</dd></div>
          <div><dt>${esc(tt('혼잡', 'Crowds'))}</dt><dd class="v" data-role="t-crowd"><span class="sk" aria-hidden="true"></span></dd><dd class="s" data-role="t-crowd-s">&nbsp;</dd></div>
        </dl>
      </section>
      <section class="examples" aria-labelledby="ex-h">
        <h2 id="ex-h" class="sec-h">${esc(tt('이렇게 써 보세요', 'Try one of these'))}</h2>
        <ul class="line-list">
          ${EXAMPLES.map((x, i) => `<li><button type="button" class="line-row" data-example="${i}"><span class="lr-t">${esc(en ? x.label[1] : x.label[0])}</span>${ICON.chevR}</button></li>`).join('')}
        </ul>
      </section>
      <ul class="line-list more-list">
        <li><a class="line-row" href="#/how">${ICON.coin}<span class="lr-t">${esc(t('start.howTitle'))}</span>${ICON.chevR}</a></li>
        <li><a class="line-row" href="#/shop">${ICON.store}<span class="lr-t">${esc(tt('거점 체크인 (가게 직원용)', 'Shop check-in (staff)'))}</span>${ICON.chevR}</a></li>
        <li><a class="line-row" href="#/sources">${ICON.db}<span class="lr-t">${esc(t('start.dataRow'))}</span>${ICON.chevR}</a></li>
      </ul>
      ${MOCK ? `<p class="caption home-foot">${esc(t('common.mockNotice'))}</p>` : ''}
    </div>
  </div>`;

  const $ = (sel) => root.querySelector(sel);
  const q = $('#q');
  const statusEl = $('[data-role="status"]');
  const submitBtn = $('[data-role="submit"]');
  const errEl = $('[data-role="submit-error"]');
  const parsedEl = $('[data-role="parsed"]');

  // ---------------------------------------------------------------- the "understood as" line
  function homeName() {
    const h = HOMES.find((x) => x.id === form.home);
    if (h) return (en ? h.en : h.ko).replace(/\s*\(.*\)$/, '');
    if (form.home === 'custom' && form.customHome) return form.customHome.name || tt('문장 속 위치', 'from your sentence');
    return null;
  }
  function summary() {
    const ev = events.find((e) => e.id === form.event_id);
    return [
      form.mode === 'event' && ev ? `${dateLabel(ev.start)} ${evTitle(ev)}` : modeLabel(form.mode),
      people(form.party_size),
      `${t('common.person')} ${won(form.budget_per_person)}`,
      parsed && parsed.duration_min && understood ? tt(`${Math.round(parsed.duration_min / 6) / 10}시간`, `${Math.round(parsed.duration_min / 6) / 10} h`) : null,
      homeName() ? tt(`${homeName()} 귀가`, `home: ${homeName()}`) : null,
      ...(form.prefs || []).map((p) => (en ? (PREFS.find(([k]) => k === p) || [p, p])[1] : p)),
    ].filter(Boolean).join(' · ');
  }
  function drawParsed() {
    if (parsing) {
      parsedEl.innerHTML = `<b>${esc(t('start.parsing'))}</b><span class="sk sk-pill" aria-hidden="true"></span>`;
      return;
    }
    parsedEl.innerHTML = understood ? `<b>${esc(t('start.parsed'))}</b>${esc(summary())}` : esc(t('start.inputHint'));
  }
  drawParsed();

  function applyParsed(req) {
    if (!req) return;
    if (MODES.includes(req.mode)) form.mode = req.mode;
    if (req.party_size) form.party_size = Math.max(1, Math.min(8, req.party_size));
    if (req.budget_per_person) form.budget_per_person = req.budget_per_person;
    const h = nearestHome(req.home);
    form.customHome = null;
    if (h) form.home = h.id;
    else if (req.home && typeof req.home.lat === 'number') {
      form.home = 'custom';
      form.customHome = { lat: req.home.lat, lng: req.home.lng, name: req.home.name || req.home_name || null };
    } else form.home = '';
    if (req.event_id && events.some((e) => e.id === req.event_id)) form.event_id = req.event_id;
    form.prefs = (req.prefs || []).filter((p) => PREFS.some(([ko]) => ko === p));
    if (req.gender === 'F' || req.gender === 'M') form.gender = req.gender;
    understood = true;
    drawParsed();
  }

  async function parseText(text) {
    const my = ++parseSeq;
    parsing = true;
    drawParsed();
    try {
      const req = await api.post('/api/parse', { text });
      if (my !== parseSeq) return parsed;
      parsed = req;
      lastParsedText = text;
      parsing = false;
      applyParsed(req);
      return req;
    } finally {
      if (my === parseSeq) { parsing = false; drawParsed(); }
    }
  }

  // events (sample + real shows) for the conditions sheet and the chips
  const eventsReady = (async () => {
    try {
      // KOPIS / Seoul culture showtimes (when the server has them) come merged with the sample events; the demo event is first.
      events = await api.events('jamsil');
      if (!events.some((e) => e.id === form.event_id)) {
        const pick = events.find(isDemoEvent) || events.find((e) => e.id === FALLBACK_EVENT) || events[0];
        form.event_id = pick ? pick.id : null;
      }
      drawParsed();
    } catch (_) { events = []; }
    drawStage();
  })();

  // ---------------------------------------------------------------- the map: venue, end time, stations, alleys
  const map = stageMap($('[data-role="map"]'), { zoom: 15 });
  async function drawStage() {
    const ev = events.find((e) => e.id === form.event_id) || events.find(isDemoEvent) || null;
    const v = ev && typeof ev.lat === 'number' ? { lat: ev.lat, lng: ev.lng } : KSPO;
    if (ev) {
      $('[data-role="fb-venue"]').textContent = ev.hall ? String(ev.hall).replace(/\(.*\)$/, '') : (ev.venue_name || evTitle(ev));
      $('[data-role="fb-date"]').textContent = dateLabel(ev.end || ev.start);
    }
    if (!map) return;
    const pts = [[v.lat, v.lng]];
    mark(map, [v.lat, v.lng], 'venue');
    if (ev && ev.end && (ev.times_known !== false || isDemoEvent(ev))) chip(map, [v.lat, v.lng], tt(`공연 끝 ${hm(ev.end)}`, `Show ends ${hm(ev.end)}`), { tone: 'ink', side: 'b' });
    const near = STATIONS.map((s) => ({ ...s, d: distM(v, s) })).filter((s) => s.d < 2200).sort((a, b) => a.d - b.d).slice(0, 2);
    let alleys = [];
    try { alleys = await api.get('/api/alleys?area=jamsil'); } catch (_) { alleys = []; }
    const picks = (alleys || []).filter((a) => typeof a.lat === 'number' && distM(v, a) < 1600 && distM(v, a) > 250)
      .sort((a, b) => (b.potential || 0) - (a.potential || 0)).slice(0, 2);
    near.forEach((s, i) => {
      mark(map, [s.lat, s.lng], 'station');
      pts.push([s.lat, s.lng]);
      const c = chip(map, [s.lat, s.lng], tt(s.name, s.en || s.name), { side: i ? 'r' : 'l' });
      api.optional('GET', `/api/external/subway?station=${encodeURIComponent(s.name.replace(/역$/, ''))}`).then((r) => {
        const tt0 = (r && r.timetable) || {};
        const weekend = [0, 6].includes(new Date().getDay());
        const last = weekend && tt0.last_train_weekend ? tt0.last_train_weekend : tt0.last_train;
        const b = c && c.getElement() && c.getElement().querySelector('b');
        if (last && b) b.textContent = tt(`${s.name} 막차 ${last}`, `${s.en || s.name} last ${last}`);
      }).catch(() => {});
    });
    // alleys after the stations: a last-train label outranks an alley name when space runs out
    picks.forEach((a, i) => { mark(map, [a.lat, a.lng], 'pin'); chip(map, [a.lat, a.lng], tt(`${a.name} 골목`, `${a.name_en || a.name} alley`), { side: i % 2 ? 'l' : 'r', tone: 'blue' }); pts.push([a.lat, a.lng]); });
    frame(map, pts, { top: 110, under: 60, side: 36 });
  }

  // ---------------------------------------------------------------- conditions sheet
  function openConditions() {
    const real = (e) => e.source === 'kopis' || e.source === 'seoul-culture';
    const label = (e) => `${dateLabel(e.start)} ${e.times_known === false ? '' : `${hm(e.end)} ${en ? 'ends' : '종료'} · `}${evTitle(e)}`;
    const groups = [[tt('실제 공연', 'Real shows'), events.filter(real)], [tt('샘플 행사', 'Sample events'), events.filter((e) => !real(e))]].filter(([, xs]) => xs.length);
    const evOpts = `<option value="">${esc(t('start.noEvent'))}</option>` + groups.map(([g, xs]) => `<optgroup label="${esc(g)}">${xs.map((e) => `<option value="${esc(e.id)}" ${e.id === form.event_id ? 'selected' : ''}>${esc(label(e))}</option>`).join('')}</optgroup>`).join('');
    const customOpt = form.home === 'custom' && form.customHome ? `<option value="custom" selected>${esc(form.customHome.name || tt('문장에서 찾은 위치', 'From your sentence'))}</option>` : '';
    const dlg = openSheet({
      title: t('start.details'),
      sub: tt('문장에서 읽은 조건을 바꿀 수 있어요.', 'Change what we read from your sentence.'),
      body: `
        <fieldset class="field"><legend>${esc(t('start.mode'))}</legend>
          <div class="seg seg-4">${MODES.map((m) => `<label><input type="radio" name="c-mode" value="${m}" ${form.mode === m ? 'checked' : ''}><span>${esc(m === 'running' ? t('nav.runShort') : m === 'foreign' ? tt('외국인', 'Visitor') : modeLabel(m))}</span></label>`).join('')}</div></fieldset>
        <div class="field" data-role="c-event" ${form.mode === 'event' ? '' : 'hidden'}>
          <label for="c-ev">${esc(t('start.event'))}</label>
          <select id="c-ev" class="input">${evOpts}</select>
        </div>
        <div class="field-grid two">
          <div class="field">
            <span class="label" id="c-party-l">${esc(t('start.party'))}</span>
            <div class="stepper" role="group" aria-labelledby="c-party-l">
              <button type="button" data-step="-1" aria-label="${esc(tt('한 명 줄이기', 'One fewer'))}">−</button>
              <output id="c-party" aria-live="polite" class="num">${esc(people(form.party_size))}</output>
              <button type="button" data-step="1" aria-label="${esc(tt('한 명 늘리기', 'One more'))}">+</button>
            </div>
          </div>
          <div class="field">
            <label for="c-budget">${esc(t('start.budget'))}</label>
            <div class="input-suffix"><input id="c-budget" class="input num" type="number" inputmode="numeric" min="5000" max="500000" step="5000" value="${form.budget_per_person}"><span>${en ? 'KRW' : '원'}</span></div>
          </div>
        </div>
        <div class="field">
          <label for="c-home">${esc(t('start.home'))}</label>
          <select id="c-home" class="input">
            <option value="">${esc(t('start.homeNone'))}</option>${customOpt}
            ${HOMES.map((h) => `<option value="${h.id}" ${form.home === h.id ? 'selected' : ''}>${esc(en ? h.en : h.ko)}</option>`).join('')}
          </select>
        </div>
        <fieldset class="field"><legend>${esc(t('start.gender'))}</legend>
          <div class="seg">${[['F', t('gender.F')], ['M', t('gender.M')], ['', t('start.genderNone')]].map(([v, l]) => `<label><input type="radio" name="c-gender" value="${v}" ${(form.gender || '') === v ? 'checked' : ''}><span>${esc(l)}</span></label>`).join('')}</div>
          <p class="hint" style="margin-top:8px">${esc(tt('동승 택시는 같은 성별끼리만 묶어요.', 'Shared taxis pair the same gender only.'))}</p></fieldset>
        <fieldset class="field"><legend>${esc(t('start.prefs'))}</legend>
          <div class="chip-wrap">${PREFS.map(([ko, enL]) => `<label class="chip chip-check"><input type="checkbox" name="c-prefs" value="${esc(ko)}" ${form.prefs.includes(ko) ? 'checked' : ''}><span>${esc(en ? enL : ko)}</span></label>`).join('')}</div></fieldset>
        ${events.some((e) => e.source === 'sample') ? `<p class="caption">${esc(tt('샘플 행사는 서버에 공연 일정 키가 없을 때 쓰는 가상 일정이에요.', 'Sample events are made-up dates used when the server has no showtime key.'))}</p>` : ''}`,
      foot: `<button type="button" class="btn btn-primary" data-close>${esc(t('start.done'))}</button>`,
      onClose: () => { understood = true; drawParsed(); },
    });
    const setParty = (n) => { form.party_size = Math.max(1, Math.min(8, n)); dlg.querySelector('#c-party').textContent = people(form.party_size); };
    dlg.querySelectorAll('input[name="c-mode"]').forEach((r) => r.addEventListener('change', () => { form.mode = r.value; dlg.querySelector('[data-role="c-event"]').hidden = r.value !== 'event'; }));
    dlg.querySelector('#c-ev').addEventListener('change', (e) => { form.event_id = e.target.value || null; });
    dlg.querySelectorAll('[data-step]').forEach((b) => b.addEventListener('click', () => setParty(form.party_size + Number(b.dataset.step))));
    dlg.querySelector('#c-budget').addEventListener('change', (e) => { form.budget_per_person = Math.max(5000, Number(e.target.value) || 50000); });
    dlg.querySelector('#c-home').addEventListener('change', (e) => { form.home = e.target.value; });
    dlg.querySelectorAll('input[name="c-gender"]').forEach((r) => r.addEventListener('change', () => { form.gender = r.value || null; }));
    dlg.querySelectorAll('input[name="c-prefs"]').forEach((c) => c.addEventListener('change', () => {
      form.prefs = [...dlg.querySelectorAll('input[name="c-prefs"]:checked')].map((x) => x.value);
    }));
  }
  $('[data-role="edit"]').addEventListener('click', async () => { await eventsReady; openConditions(); });

  // ---------------------------------------------------------------- today in Jamsil
  const live = todayCard(root);
  $('[data-role="live-more"]').addEventListener('click', () => openLiveSheet(live));

  // ---------------------------------------------------------------- events
  root.querySelectorAll('[data-example]').forEach((b) => b.addEventListener('click', async () => {
    const ex = EXAMPLES[Number(b.dataset.example)];
    q.value = en ? ex.en : ex.text;
    errEl.innerHTML = '';
    clearTimeout(parseTimer);
    try {
      await eventsReady;
      await parseText(q.value);
      // the chip means a specific event; keep it even if the parser picked a neighbouring show
      if (ex.expect && events.some((e) => e.id === ex.expect)) {
        parsed = { ...parsed, mode: 'event', event_id: ex.expect };
        const ev = events.find((e) => e.id === ex.expect);
        if (ev) parsed.start = ev.end;
        applyParsed(parsed);
      }
    } catch (err) { drawParsed(); errorBlock(errEl, err, () => b.click()); }
  }));
  q.addEventListener('input', () => {
    clearTimeout(parseTimer);
    const text = q.value.trim();
    if (text.length < 6 || text === lastParsedText) return;
    parseTimer = setTimeout(() => { parseText(text).catch(() => drawParsed()); }, 800);
  });
  q.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); root.querySelector('form').requestSubmit(); }
  });

  root.querySelector('form').addEventListener('submit', async (e) => {
    e.preventDefault();
    errEl.innerHTML = '';
    submitBtn.disabled = true;
    clearTimeout(parseTimer);
    try {
      await eventsReady;
      const text = q.value.trim();
      if (text && text !== lastParsedText) { statusEl.textContent = t('start.parsing'); await parseText(text); }
      const home = HOMES.find((h) => h.id === form.home);
      const ev = events.find((x) => x.id === form.event_id);
      const base = parsed || {};
      const req = {
        area: base.area || 'jamsil',
        mode: form.mode,
        event_id: form.mode === 'event' ? (form.event_id || null) : null,
        start: form.mode === 'event' && ev ? ev.end : (base.start && base.mode === form.mode ? base.start : tonightIso(20)),
        duration_min: base.duration_min || (form.mode === 'running' ? 150 : 180),
        party_size: form.party_size,
        budget_per_person: form.budget_per_person,
        prefs: [...new Set([...(form.prefs || []), ...((base.prefs || []).filter((p) => /km$/i.test(p)))])],
        home: home ? { lat: home.lat, lng: home.lng } : (form.home === 'custom' && form.customHome ? { lat: form.customHome.lat, lng: form.customHome.lng } : null),
        gender: form.gender || null,
        lang: form.mode === 'foreign' ? 'en' : getLang(),
      };
      statusEl.textContent = t('start.planning');
      submitBtn.classList.add('is-busy');
      const res = await api.post('/api/plan', req);
      const packages = (res && res.packages) || [];
      setState({ request: res.request || req, packages, text, form: { ...form }, gender: form.gender || null });
      statusEl.textContent = '';
      location.hash = '#/packages';
    } catch (err) {
      statusEl.textContent = '';
      errorBlock(errEl, err, () => root.querySelector('form').requestSubmit());
    } finally {
      submitBtn.disabled = false;
      submitBtn.classList.remove('is-busy');
    }
  });

  $('[data-role="open-menu"]').addEventListener('click', () => document.querySelector('.topbar [data-role="menu"]')?.click());
  return () => { clearTimeout(parseTimer); closeSheet(); if (map) map.remove(); };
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
