// 패키지: three cards, each with one tag, the alley name, the 1차 → 2차 → 귀가 line, the way home, and the
// price (big package price, struck list price, blue saving). A card opens the detail screen. When the ride
// home needs a gender to form a same-gender group, an inline choice re-plans in place.
import { t, tt, getLang, setLang } from '../i18n.js';
import { api, MOCK } from '../api.js';
import { getState, setState, nearestHome } from '../state.js';
import { esc, won, wonHTML, hm, dateLabel, people } from '../format.js';
import { drawPackage } from '../map.js';
import { stageMap, chip, frame } from '../stage.js';
import { emptyBlock, errorBlock, ICON, modeLabel, toast, pickLang, homePlan, soldOutHTML, kindLabel } from '../ui.js';

const SAMPLE_TEXT = '12월 12일 잠실 콘서트 끝나고 둘이서 3시간, 1인 5만원, 마곡 귀가';

export function requestSummary(req, events = []) {
  if (!req) return '';
  const en = getLang() === 'en';
  const h = nearestHome(req.home);
  const homeName = h ? (en ? h.en : h.ko).replace(/\s*\(.*\)$/, '') : (req.home_name || (req.home && req.home.name) || null);
  return [
    req.start ? `${dateLabel(req.start)} ${hm(req.start)}` : null,
    req.party_size ? people(req.party_size) : null,
    req.budget_per_person ? `${t('common.person')} ${won(req.budget_per_person)}` : null,
    homeName ? tt(`${homeName} 귀가`, `home: ${homeName}`) : null,
  ].filter(Boolean).join(' · ');
}
/** The event (or the package type) the plan is for, shown as one line above the facts. */
export function requestTopic(req, events = []) {
  if (!req) return '';
  const ev = events.find((e) => e.id === req.event_id);
  return ev ? String(ev.title || '').replace(/^\[샘플\]\s*/, '') : modeLabel(req.mode);
}

const needsGender = (pkgs) => (pkgs || []).some((p) => p.ride_home && p.ride_home.needs_gender && !p.ride_home.matched);

/** Card / detail title: the engine title without the repeated "공연 끝, " / "After the concert: " lead-in. */
export function shortTitle(p) {
  const full = pickLang(p, 'title') || p.title || '';
  return full.replace(/^[^,]{1,10}\s끝,\s*/, '').replace(/^After the [^:]{1,24}:\s*/i, '') || full;
}

/** One tag per card: the cheapest gets "가장 저렴" unless it is the balanced pick, otherwise the theme. */
export function pkgTag(p, all = []) {
  const prices = all.map((x) => (x.price && x.price.package_total) || Infinity);
  const cheapest = all.length > 1 && p.price && p.price.package_total === Math.min(...prices);
  if (p.theme === '균형') return { label: tt('추천', 'Top pick'), top: true };
  if (cheapest) return { label: tt('가장 저렴', 'Lowest price'), top: false };
  const map = { 한적: tt('조용한 골목', 'Quiet alley'), '골목 깊이': tt('숨은 골목', 'Hidden alley') };
  return p.theme ? { label: map[p.theme] || p.theme, top: false } : null;
}

/** One line for the way home on a card: last train, shared taxi, or a warning after the last train. */
export function homeLine(p) {
  const h = homePlan(p);
  if (h) return { text: h.warn ? `${h.v} · ${h.sub}` : h.v, warn: !!h.warn, icon: h.warn ? ICON.alert : (ICON[h.icon] || ICON.home) };
  const r = p.ride_home;
  if (r && r.matched && r.group_size > 1) return { text: tt(`${r.group_size}인 동승 택시 · 1인 ${won(r.fare_each)}`, `${r.group_size} share a taxi · ${won(r.fare_each)} each`), icon: ICON.car };
  return null;
}

/** "잠실종합운동장 → 꼬쟁이 → 메가커피 → 마곡" */
function routeLine(p) {
  const home = (s) => (!s.name || /^(집|home)$/i.test(s.name) ? tt('귀가', 'home') : tt(`${s.name} 귀가`, `home to ${s.name}`));
  return (p.stops || []).map((s) => (s.kind === 'home' ? home(s) : s.name)).join(' → ');
}

/**
 * The night as one time bar: thick orange blocks are the alley stops (2차, 3차 ...), thin grey lines are the moves
 * between them, from leaving the venue to arriving home. A tick marks the last train when it falls inside the span.
 */
export function timeBarHTML(p) {
  const stops = p.stops || [];
  const ms = (x) => (x ? new Date(x).getTime() : NaN);
  const first = stops[0];
  const last = stops[stops.length - 1];
  if (!first || !last) return '';
  const t0 = ms(first.depart || first.arrive);
  const t1 = ms(last.kind === 'home' ? last.arrive : (last.depart || last.arrive));
  if (!(t1 > t0)) return '';
  const pct = (t) => Math.max(0, Math.min(100, ((t - t0) / (t1 - t0)) * 100));
  let round = 1;
  const blocks = stops.slice(1).filter((s) => s.kind !== 'home').map((s) => {
    const a = ms(s.arrive);
    const d = ms(s.depart);
    if (!(d > a)) return '';
    round += 1;
    const label = s.kind === 'alley' ? tt(`${round}차`, `#${round}`) : kindLabel(s.kind);
    return `<span class="tb-stay k-${esc(s.kind)}" style="left:${pct(a).toFixed(2)}%;width:${(pct(d) - pct(a)).toFixed(2)}%"><span class="tb-lab">${esc(label)}</span></span>`;
  }).join('');
  const hp = p.home_plan || (p.ride_home && p.ride_home.home_plan) || null;
  let tick = '';
  if (hp && hp.last_train && /^\d{1,2}:\d{2}$/.test(hp.last_train)) {
    const [hh, mm] = hp.last_train.split(':').map(Number);
    const base = new Date(t0);
    const kst = new Date(base.getTime() + 9 * 3600e3);
    let lt = Date.UTC(kst.getUTCFullYear(), kst.getUTCMonth(), kst.getUTCDate(), hh, mm) - 9 * 3600e3;
    if (lt < t0 - 3600e3) lt += 86400e3;
    if (lt > t0 && lt < t1) tick = `<span class="tb-tick" style="left:${pct(lt).toFixed(2)}%"><span>${esc(tt(`막차 ${hp.last_train}`, `last train ${hp.last_train}`))}</span></span>`;
  }
  const endLabel = last.kind === 'home' ? tt(`${hm(last.arrive)} 집`, `home ${hm(last.arrive)}`) : hm(last.depart || last.arrive);
  return `<div class="timebar" role="img" aria-label="${esc(tt(`${hm(first.depart || first.arrive)} 출발, ${endLabel} 도착`, `Leave ${hm(first.depart || first.arrive)}, arrive ${endLabel}`))}">
    <div class="tb-track">${blocks}${tick}<span class="tb-start num">${esc(hm(first.depart || first.arrive))}</span><span class="tb-end num">${esc(endLabel)}</span></div>
  </div>`;
}

/** Inline gender choice that re-plans. Used here and on the detail screen. */
export function genderAskHTML(id, { card = false } = {}) {
  return `<div class="ask-gender${card ? ' card' : ''}" role="group" aria-labelledby="${id}-h">
    <div class="ag-text">
      <p class="ag-h" id="${id}-h">${ICON.car}<span>${esc(tt('동승 택시는 같은 성별끼리 묶어요', 'Shared rides pair the same gender only'))}</span></p>
      <p class="ag-sub">${esc(tt('고르면 같은 방향 그룹을 찾아 귀가 요금을 다시 계산해요.', 'Pick one and we re-price the ride home with a group heading your way.'))}</p>
    </div>
    <div class="ag-btns">
      <button type="button" class="btn btn-secondary" data-gender="F">${esc(t('gender.F'))}</button>
      <button type="button" class="btn btn-secondary" data-gender="M">${esc(t('gender.M'))}</button>
    </div>
  </div>`;
}

/** Re-plan the current request with a gender; returns the new packages. */
export async function replanWithGender(gender) {
  const st = getState();
  const req = { ...(st.request || {}), gender };
  delete req.parsed;
  const res = await api.post('/api/plan', req);
  const packages = (res && res.packages) || [];
  setState({ request: res.request || req, packages, gender, form: { ...(st.form || {}), gender } });
  return packages;
}

/** The floating bar: "2명 · 1인 5만 원 · 마곡 귀가" (no date: the map already shows the night). */
function barSummary(req) {
  if (!req) return '';
  const en = getLang() === 'en';
  const h = nearestHome(req.home);
  const homeName = h ? (en ? h.en : h.ko).replace(/\s*\(.*\)$/, '') : (req.home_name || (req.home && req.home.name) || null);
  const b = Number(req.budget_per_person) || 0;
  const budget = b && !en && b % 10000 === 0 ? `${b / 10000}만 원` : (b ? won(b) : null);
  // 영어는 같은 말이 길어(떠 있는 바 132px에서 "2 people · per pe…"로 잘림, #75) 짧게: "2 · ₩50k pp · to Magok"
  if (en) {
    const k = b && b % 1000 === 0 ? `₩${(b / 1000).toLocaleString('en-US')}k` : budget;
    return [req.party_size || null, k ? `${k} pp` : null, homeName ? `to ${homeName}` : null].filter(Boolean).join(' · ');
  }
  return [req.party_size ? people(req.party_size) : null, budget ? `${t('common.person')} ${budget}` : null,
    homeName ? `${homeName} 귀가` : null].filter(Boolean).join(' · ');
}

const KIND_KO = { dessert: '디저트', cafe: '카페', bar: '주점', pub: '주점', restaurant: '식당', food: '식당', bakery: '빵집' };

/** When the night ends for the tile: home arrival, else the last stop. */
function endText(p) {
  const stops = p.stops || [];
  const last = stops[stops.length - 1];
  if (!last) return '';
  if (last.kind === 'home') return tt(`귀가 ${hm(last.arrive)}`, `home ${hm(last.arrive)}`);
  return tt(`${hm(last.depart || last.arrive)} 끝`, `ends ${hm(last.depart || last.arrive)}`);
}

function tile(p, i, sel) {
  const saving = (p.price && Number(p.price.saving)) || 0;
  return `<li><button type="button" class="pick${i === sel ? ' on' : ''}" data-pick="${i}" aria-pressed="${i === sel}">
    <span class="pk-l"><span class="pk-t">${esc(shortTitle(p))}</span>${saving > 0 ? `<span class="pk-save num">${esc(tt(`${won(saving)} 아껴요`, `${won(saving)} less`))}</span>` : ''}</span>
    <span class="pk-r"><span class="pk-price num">${wonHTML(p.price.package_total)}</span><span class="pk-end num">${esc(endText(p))}</span></span>
  </button>${soldOutHTML(p, { short: true })}</li>`;
}

/** The selected package on the map: real walking lines, numbered stops, and the times as labels. */
export function drawOnMap(map, layer, p) {
  if (!map) return;
  layer.clearLayers();
  const L = window.L;
  const drawn = drawPackage(map, p);
  layer.addLayer(drawn.group);
  let round = 1;
  (p.stops || []).forEach((s, i) => {
    let text = '';
    let tone = '';
    if (i === 0) { text = tt(`${hm(s.depart || s.arrive)} 출발`, `leave ${hm(s.depart || s.arrive)}`); tone = 'ink'; } else if (s.kind === 'home') {
      text = tt(`귀가 ${hm(s.arrive)}`, `home ${hm(s.arrive)}`);
    } else {
      round += 1;
      text = tt(`${round}차 ${KIND_KO[s.poi_kind] || ''} ${hm(s.arrive)}`.replace(/\s+/g, ' '), `#${round} ${hm(s.arrive)}`);
      tone = 'blue';
    }
    const m = chip(map, [s.lat, s.lng], text, { tone, side: i === 0 ? 'b' : (i % 2 ? 'r' : 'l') });
    if (m) { map.removeLayer(m); layer.addLayer(m); }
  });
  const b = drawn.localBounds;
  if (b && b.isValid()) frame(map, [b.getSouthWest(), b.getNorthEast()], { top: 112, under: 64, side: 40 });
  void L;
}

export async function render(root) {
  const st = getState();
  const en = getLang() === 'en';
  let sel = Math.max(0, Number(st.pick) || 0);
  root.innerHTML = `
    <div class="scr scr-pk">
      <div class="stage stage-pk">
        <div class="float-bar">
          <a class="fb-back" href="#/start" aria-label="${esc(tt('홈으로', 'Back'))}">${ICON.chevL}</a>
          <span class="fb-t num" data-role="sum">${esc(barSummary(st.request))}</span>
          <a class="fb-act" href="#/start">${esc(t('pkg.change'))}</a>
        </div>
        <div class="stage-el" data-role="map" aria-label="${esc(tt('고른 동선 지도', 'Map of the selected route'))}"></div>
      </div>
      <div class="panel">
        <span class="grab" aria-hidden="true"></span>
        <h1 class="panel-h" tabindex="-1" data-role="h1">${esc(tt('오늘 밤 3가지 동선', 'Three ways to spend tonight'))}</h1>
        <p class="panel-sub" data-role="topic">${esc(requestTopic(st.request))}</p>
        <div data-role="body"></div>
      </div>
    </div>`;
  const body = root.querySelector('[data-role="body"]');
  const map = stageMap(root.querySelector('[data-role="map"]'), { zoom: 15 });
  const layer = map ? window.L.layerGroup().addTo(map) : null;
  let events = [];

  const draw = (packages) => {
    if (!packages || !packages.length) { // A안 빈 상태: 제목 한 줄 + 큰 단추(설명 줄 없음)
      root.querySelector('[data-role="h1"]').textContent = tt('아직 만든 동선이 없어요', 'No routes yet');
      const topic = root.querySelector('[data-role="topic"]');
      if (topic) topic.hidden = true;
      emptyBlock(body, '', `<a class="btn btn-primary btn-cta btn-block" href="#/start">${esc(t('pkg.goStart'))}</a>`);
      return;
    }
    if (sel >= packages.length) sel = 0;
    const req = getState().request || {};
    const offerEn = req.lang === 'en' && !en;
    const party = Math.max(1, Number(req.party_size) || 1);
    const cur = packages[sel];
    const total = (cur.price.package_total || 0) * (cur.price.per_person === false ? 1 : party);
    body.innerHTML = `
      ${offerEn ? `<div class="notice"><p>${esc('외국인 패키지는 영문으로 만들었어요.')}</p><button type="button" class="btn btn-sm btn-secondary" data-role="to-en" lang="en">English</button></div>` : ''}
      <ul class="picks" aria-label="${esc(tt('패키지 목록', 'Packages'))}">${packages.map((p, i) => tile(p, i, sel)).join('')}</ul>
      ${needsGender(packages) ? genderAskHTML('pk-g') : ''}
      <div class="cta-row">
        <a class="btn btn-primary btn-cta btn-block" data-role="book" href="#/book/${encodeURIComponent(cur.id)}">${esc(tt(`${people(party)} ${won(total)} 예약하기`, `Book for ${party} · ${won(total)}`))}</a>
        <a class="btn-text cta-more" href="#/package/${encodeURIComponent(cur.id)}">${esc(tt('동선과 가격 자세히 보기', 'Route and price details'))}${ICON.chevR}</a>
      </div>
      <p class="foot-note">${esc(t('pkg.priceNote'))}${req.event_id && !/^sc-|^kopis/.test(String(req.event_id)) ? ` ${esc(tt('가게 이름과 결제는 시연용 가상이에요.', 'Shops and payment are virtual for the demo.'))}` : ''}</p>`;
    body.querySelectorAll('[data-pick]').forEach((btn) => btn.addEventListener('click', () => {
      sel = Number(btn.dataset.pick);
      setState({ pick: sel });
      draw(getState().packages);
      body.querySelector(`[data-pick="${sel}"]`)?.focus({ preventScroll: true });
    }));
    body.querySelectorAll('[data-gender]').forEach((b) => b.addEventListener('click', () => pickGender(b.dataset.gender, b)));
    body.querySelector('[data-role="to-en"]')?.addEventListener('click', () => setLang('en'));
    drawOnMap(map, layer, cur);
  };
  async function pickGender(g, btn) {
    const box = body.querySelector('.ask-gender');
    const before = (getState().packages || []).map((p) => p.price.package_total);
    box?.querySelectorAll('button').forEach((b) => { b.disabled = true; });
    if (btn) btn.classList.add('is-busy');
    try {
      const pkgs = await replanWithGender(g);
      draw(pkgs);
      root.querySelector('[data-role="h1"]')?.focus({ preventScroll: false });
      const r = pkgs[0] && pkgs[0].ride_home;
      const diff = before[0] != null && pkgs[0] ? before[0] - pkgs[0].price.package_total : 0;
      toast(r && r.matched && r.group_size > 1
        ? tt(`같은 방향 ${r.group_size}인 그룹을 찾았어요${diff > 0 ? `. 1인 ${won(diff)} 내려갔어요` : ''}.`, `Found a ${r.group_size}-person group heading your way${diff > 0 ? `, ${won(diff)} less each` : ''}.`)
        : tt('같은 방향 그룹을 아직 못 찾았어요. 일행끼리 타는 요금으로 보여 드려요.', 'No group yet; showing your party-only fare.'));
    } catch (err) {
      if (box) errorBlock(box, err, () => pickGender(g));
    }
  }

  if (st.packages && st.packages.length) {
    draw(st.packages);
  } else if (MOCK) {
    // In mock mode, show the sample plan directly so every screen is reachable.
    body.innerHTML = `<div class="picks">${'<div class="sk-card" aria-hidden="true"></div>'.repeat(3)}</div>`;
    try {
      const req = await api.post('/api/parse', { text: SAMPLE_TEXT });
      const res = await api.post('/api/plan', req);
      setState({ request: res.request, packages: res.packages, text: SAMPLE_TEXT });
      root.querySelector('[data-role="sum"]').textContent = barSummary(res.request);
      root.querySelector('[data-role="topic"]').textContent = requestTopic(res.request, events);
      draw(res.packages);
    } catch (err) {
      errorBlock(body, err, () => render(root));
    }
  } else {
    draw([]);
  }

  // Enrich the summary with the event name (non-blocking).
  const req = getState().request;
  if (req && req.event_id) {
    api.events(req.area || 'jamsil')
      .then((evs) => { events = evs || []; const el = root.querySelector('[data-role="topic"]'); if (el) el.textContent = requestTopic(getState().request, events); })
      .catch(() => {});
  }
  return () => { if (map) map.remove(); };
}
