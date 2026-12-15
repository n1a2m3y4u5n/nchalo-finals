// 패키지: three cards, each with one tag, the alley name, the 1차 → 2차 → 귀가 line, the way home, and the
// price (big package price, struck list price, blue saving). A card opens the detail screen. When the ride
// home needs a gender to form a same-gender group, an inline choice re-plans in place.
import { t, tt, getLang, setLang } from '../i18n.js';
import { api, MOCK } from '../api.js';
import { getState, setState, nearestHome } from '../state.js';
import { esc, won, wonHTML, hm, dateLabel, people } from '../format.js';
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

function card(p, i, all) {
  const home = homeLine(p);
  const saving = (p.price && Number(p.price.saving)) || 0;
  return `<li class="pkg-card" id="pkg-${i}">
    <div class="pc-top">
      <h2 class="pc-title"><a class="pc-link" href="#/package/${encodeURIComponent(p.id)}">${esc(shortTitle(p))}</a></h2>
      ${ICON.chevR}
    </div>
    <p class="pc-price">
      <span class="pc-now num">${wonHTML(p.price.package_total)}</span>
      <s class="pc-was num"><span class="sr-only">${esc(t('pkg.list'))} </span>${esc(won(p.price.list_total))}</s>
      ${saving > 0 ? `<span class="pc-save num">${esc(tt(`${won(saving)} 아껴요`, `${won(saving)} less`))}</span>` : ''}
    </p>
    ${timeBarHTML(p)}
    <p class="pc-route">${esc(routeLine(p))}</p>
    ${home ? `<p class="pc-home${home.warn ? ' warn' : ''}">${home.icon}<span>${esc(home.text)}</span></p>` : ''}
    ${soldOutHTML(p, { short: true })}
  </li>`;
}

export async function render(root) {
  const st = getState();
  const en = getLang() === 'en';
  root.innerHTML = `
    <header class="page-head stacked">
      <div class="ph-row"><h1 tabindex="-1" data-role="h1">${esc(tt('오늘 밤 3가지 동선', 'Three ways to spend tonight'))}</h1><a class="btn-text" href="#/start">${esc(t('pkg.change'))}</a></div>
      <p class="sub sum-topic" data-role="topic">${esc(requestTopic(st.request))}</p><p class="sub sum-facts num" data-role="sum">${esc(requestSummary(st.request))}</p>
    </header>
    <div data-role="body"></div>`;
  const body = root.querySelector('[data-role="body"]');
  let events = [];

  const draw = (packages) => {
    if (!packages || !packages.length) {
      emptyBlock(body, t('pkg.empty'), `<a class="btn btn-primary btn-cta" href="#/start">${esc(t('pkg.goStart'))}</a>`);
      return;
    }
    const req = getState().request || {};
    const offerEn = req.lang === 'en' && !en;
    body.innerHTML = `
      <div class="stack">
        ${offerEn ? `<div class="notice"><p>${esc('외국인 패키지는 영문으로 만들었어요.')}</p><button type="button" class="btn btn-sm btn-secondary" data-role="to-en" lang="en">English</button></div>` : ''}
        ${needsGender(packages) ? genderAskHTML('pk-g') : ''}
        <ul class="pkg-list" aria-label="${esc(tt('패키지 목록', 'Packages'))}">${packages.map((p, i) => card(p, i, packages)).join('')}</ul>
      </div>
      <p class="foot-note">${esc(t('pkg.priceNote'))}${req.event_id && !/^sc-|^kopis/.test(String(req.event_id)) ? ` ${esc(tt('행사 일정은 샘플이에요.', 'Event dates are samples.'))}` : ''}</p>`;
    body.querySelectorAll('[data-gender]').forEach((b) => b.addEventListener('click', () => pickGender(b.dataset.gender, b)));
    body.querySelector('[data-role="to-en"]')?.addEventListener('click', () => setLang('en'));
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
    body.innerHTML = `<div class="pkg-list">${'<div class="sk-card" aria-hidden="true"></div>'.repeat(3)}</div>`;
    try {
      const req = await api.post('/api/parse', { text: SAMPLE_TEXT });
      const res = await api.post('/api/plan', req);
      setState({ request: res.request, packages: res.packages, text: SAMPLE_TEXT });
      root.querySelector('[data-role="sum"]').textContent = requestSummary(res.request, events);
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
  return () => {};
}
