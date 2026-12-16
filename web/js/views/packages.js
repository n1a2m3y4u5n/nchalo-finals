// 홈 ② ③ (Figma 98:791, 98:952): 이 문장으로 찾은 동선 3가지를 한 지도에 색(1 파랑 / 2 빨강 / 3 주황)으로 겹쳐 보여 주고,
// 고른 동선만 밤 남색 카드로 펼친다(나머지는 한 줄). 줄을 누르면 그 동선이 펼쳐지고 지도에서 굵게 올라온다.
// 같은 성별 동승 그룹에 성별이 필요하면 안에서 바로 다시 계산한다.
import { t, tt, getLang, setLang } from '../i18n.js';
import { api, MOCK } from '../api.js';
import { getState, setState, nearestHome } from '../state.js';
import { esc, won, wonHTML, hm, dateLabel, people, matchChance } from '../format.js';
import { drawPackage } from '../map.js';
import { stageMap, chip, frame } from '../stage.js';
import { routeColor, inkOn, perPerson, routeOf, refineLegs, drawRoutes, venuePin } from '../routes-map.js';
import { homeBarHTML, bindHomeBar } from '../home-bar.js';
import { prefLineHTML, noneHTML, bindPref } from '../pref.js';
import { emptyBlock, errorBlock, ICON, modeLabel, toast, pickLang, homePlan, soldOutHTML, kindLabel, openSheet, closeSheet } from '../ui.js';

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
  // 모의 구매자를 한 번 뽑아 묶은 결과라 확정이 아니다(#134): '예상'과 '성사 시'를 붙이고, 안 되면 막차 안내로 간다
  if (r && r.matched && r.group_size > 1) {
    const chance = matchChance(r);
    return { text: tt(`${r.group_size}인 동승 택시 예상 · 성사 시 1인 ${won(r.fare_each)}`, `${r.group_size}-person shared taxi expected · ${won(r.fare_each)} each if matched`) + (chance ? ` · ${chance}` : ''), icon: ICON.car };
  }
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

const KIND_KO = { dessert: '디저트', cafe: '카페', bar: '주점', pub: '주점', restaurant: '식당', food: '식당', bakery: '빵집' };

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

/** 접힌 줄에서 "이 동선이 끝나는 때": 귀가 도착, 아니면 마지막 가게를 떠나는 때. */
function endText(p) {
  const stops = p.stops || [];
  const last = stops[stops.length - 1];
  if (!last) return '';
  if (last.kind === 'home') return tt(`귀가 ${hm(last.arrive)}`, `home ${hm(last.arrive)}`);
  return tt(`${hm(last.depart || last.arrive)} 끝`, `ends ${hm(last.depart || last.arrive)}`);
}

/** 귀가 막차: 막차 뒤에 끝나는 동선이면 null. */
function lastTrainOf(p) {
  const hp = p.home_plan || (p.ride_home && p.ride_home.home_plan) || null;
  return hp && hp.last_train && !p.after_last_train && hp.mode !== 'taxi_solo' && hp.mode !== 'night_bus' ? hp : null;
}

/** 펼친 카드의 순서: 가게 도착 시각 + 이름, 맨 끝은 귀가 막차(노랑). */
function stopRows(p) {
  const rows = (p.stops || []).filter((s, i) => i > 0 && s.kind !== 'home')
    .map((s) => `<li><time class="num">${esc(hm(s.arrive))}</time><span>${esc(s.name)}</span></li>`);
  const hp = lastTrainOf(p);
  if (hp) {
    const line = (hp.detail && hp.detail.lines && hp.detail.lines[0]) || null;
    const name = hp.station ? tt(`${hp.station}역${line ? ` ${line}호선` : ''} 막차`, `${hp.station} Stn last train`) : tt('막차', 'Last train');
    rows.push(`<li class="lt"><time class="num">${esc(hp.last_train)}</time><span>${esc(name)}</span></li>`);
  }
  return rows.join('');
}

function openCard(p, i, party) {
  const per = perPerson(p, party);
  const total = per == null ? null : per * party;
  const hp = lastTrainOf(p);
  const c = routeColor(i + 1);
  return `<section class="rt-open" aria-label="${esc(shortTitle(p))}">
    <div class="rt-name"><i class="rank" style="background:${c};color:${inkOn(c)}">${i + 1}</i><h3>${esc(shortTitle(p))}</h3></div>
    <div class="rt-price"><p class="big num">${wonHTML(per)}</p><p class="sum num">${esc(tt(`1인 · ${people(party)} ${won(total)}`, `per person · ${people(party)} ${won(total)}`))}</p></div>
    <ol class="rt-stops">${stopRows(p)}</ol>
    <div class="rt-book">
      <a class="btn btn-primary btn-cta" data-role="book" href="#/book/${encodeURIComponent(p.id)}">${esc(tt('이 동선 예약', 'Book this route'))}</a>
      <p class="rt-home">${hp ? `${esc(tt('귀가 막차', 'Last train home'))} <b class="num">${esc(hp.last_train)}</b>` : `<b>${esc(tt('막차 뒤에 끝나요', 'Ends after the last train'))}</b>`}</p>
    </div>
    ${soldOutHTML(p, { short: true })}
  </section>`;
}
function closedRow(p, i, party) {
  const c = routeColor(i + 1);
  const per = perPerson(p, party);
  return `<button type="button" class="rt-row" data-pick="${i}" aria-expanded="false"><i class="rank" style="background:${c};color:${inkOn(c)}">${i + 1}</i><span class="pt">${esc(shortTitle(p))}</span><b class="pp num">${esc(won(per))}</b></button>`;
}

/** 모두 비교: 세 동선을 한 줄씩. 누르면 그 동선을 펼친다. */
function openCompare(packages, party, onPick) {
  const dlg = openSheet({
    title: tt('세 동선 한눈에 비교', 'Compare the three routes'),
    body: `<ul class="cmp">${packages.map((p, i) => {
      const c = routeColor(i + 1);
      const saving = (p.price && Number(p.price.saving)) || 0;
      const hp = lastTrainOf(p);
      return `<li><button type="button" class="cmp-row" data-cmp="${i}"><i class="rank" style="background:${c};color:${inkOn(c)}">${i + 1}</i>
        <span class="cmp-t"><b>${esc(shortTitle(p))}</b><span>${esc([endText(p), hp ? tt(`막차 ${hp.last_train}`, `last train ${hp.last_train}`) : tt('막차 뒤에 끝나요', 'ends after the last train'), saving > 0 ? tt(`${won(saving)} 아껴요`, `${won(saving)} less`) : null].filter(Boolean).join(' · '))}</span></span>
        <b class="pp num">${esc(won(perPerson(p, party)))}</b></button></li>`;
    }).join('')}</ul>`,
  });
  dlg.querySelectorAll('[data-cmp]').forEach((b) => b.addEventListener('click', () => { closeSheet(); onPick(Number(b.dataset.cmp)); }));
}

export async function render(root) {
  const st = getState();
  const en = getLang() === 'en';
  let sel = Math.max(0, Number(st.pick) || 0);
  const said = st.text ? `“${st.text}”` : requestSummary(st.request);
  root.innerHTML = `
    <div class="scr scr-home scr-home2">
      ${homeBarHTML()}
      <div class="stage stage-home">
        <div class="stage-el" data-role="map" aria-label="${esc(tt('찾은 동선 세 가지를 색으로 겹쳐 본 지도', 'Map of the three routes, one colour each'))}"></div>
      </div>
      <div class="panel panel-home">
        <a class="said" href="#/start" data-role="said"><span class="said-t">${esc(said)}</span><b>${esc(tt('고치기', 'Edit'))}</b></a>
        <div data-role="body"></div>
      </div>
    </div>`;
  bindHomeBar(root);
  const body = root.querySelector('[data-role="body"]');
  const map = stageMap(root.querySelector('[data-role="map"]'), { zoom: 15 });
  let ctl = null;
  let pins = null;
  let mapSeq = 0;

  /** 위 세 동선을 한 지도에 그린다. 고른 동선은 굵게·맨 위로. */
  function drawMap(packages) {
    if (!map) return;
    if (ctl) ctl.remove();
    if (pins) pins.remove();
    const top = packages.slice(0, 3);
    const routes = top.map(routeOf);
    const o = routes[0] && routes[0].origin;
    if (o) pins = venuePin(map, [o.lat, o.lng]);
    ctl = drawRoutes(map, routes, { selected: sel, bubbles: true });
    const refit = () => frame(map, [...(o ? [[o.lat, o.lng]] : []), ...ctl.points()], { top: 44, under: 44, side: 56 });
    refit();
    const my = ++mapSeq;
    Promise.all(routes.map((r) => refineLegs(r, () => { if (my === mapSeq) ctl.sync(r); }))).then(() => { if (my === mapSeq) { ctl.sync(); refit(); } });
  }

  const draw = (packages) => {
    if (!packages || !packages.length) { // A안 빈 상태: 제목 한 줄 + 큰 단추(설명 줄 없음)
      root.querySelector('.stage').hidden = true;
      root.querySelector('[data-role="said"]').hidden = true;
      body.innerHTML = `<h1 class="hs-h" tabindex="-1" data-role="h1">${esc(tt('아직 만든 동선이 없어요', 'No routes yet'))}</h1>`;
      emptyBlock(body, '', `<a class="btn btn-primary btn-cta btn-block" href="#/start">${esc(t('pkg.goStart'))}</a>`);
      return;
    }
    if (sel >= packages.length) sel = 0;
    const req = getState().request || {};
    const offerEn = req.lang === 'en' && !en;
    const party = Math.max(1, Number(req.party_size) || 1);
    const cur = packages[sel];
    const shown = packages.slice(0, 3);
    body.innerHTML = `
      ${offerEn ? `<div class="notice"><p>${esc('외국인 패키지는 영문으로 만들었어요.')}</p><button type="button" class="btn btn-sm btn-secondary" data-role="to-en" lang="en">English</button></div>` : ''}
      <div class="hs-head"><h1 class="hs-h" tabindex="-1" data-role="h1">${esc(tt(`이 문장으로 찾은 동선 ${shown.length}가지`, `${shown.length} routes for your sentence`))}</h1>
        <button type="button" class="hs-more" data-role="compare">${esc(tt('모두 비교', 'Compare'))}</button></div>
      ${prefLineHTML(packages)}
      <ul class="rt-list" aria-label="${esc(tt('동선 목록', 'Routes'))}">${shown.map((p, i) => `<li>${i === sel ? openCard(p, i, party) : closedRow(p, i, party)}</li>`).join('')}</ul>
      ${noneHTML(packages)}
      ${needsGender(packages) ? genderAskHTML('pk-g', { card: true }) : ''}
      <a class="btn-text cta-more" href="#/package/${encodeURIComponent(cur.id)}">${esc(tt('동선과 가격 자세히 보기', 'Route and price details'))}${ICON.chevR}</a>
      <p class="foot-note">${esc(t('pkg.priceNote'))}${req.event_id && !/^sc-|^kopis/.test(String(req.event_id)) ? ` ${esc(tt('가게 이름과 결제는 시연용 가상이에요.', 'Shops and payment are virtual for the demo.'))}` : ''}</p>`;
    body.querySelectorAll('[data-pick]').forEach((btn) => btn.addEventListener('click', () => {
      sel = Number(btn.dataset.pick);
      setState({ pick: sel });
      draw(getState().packages);
      if (ctl) ctl.select(sel);
      body.querySelector('.rt-open')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }));
    body.querySelector('[data-role="compare"]').addEventListener('click', () => openCompare(shown, party, (i) => { sel = i; setState({ pick: sel }); draw(getState().packages); if (ctl) ctl.select(sel); }));
    bindPref(body, packages);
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
      drawMap(pkgs);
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
    drawMap(st.packages);
  } else if (MOCK) {
    // In mock mode, show the sample plan directly so every screen is reachable.
    body.innerHTML = `<div class="picks">${'<div class="sk-card" aria-hidden="true"></div>'.repeat(3)}</div>`;
    try {
      const req = await api.post('/api/parse', { text: SAMPLE_TEXT });
      const res = await api.post('/api/plan', req);
      setState({ request: res.request, packages: res.packages, text: SAMPLE_TEXT });
      root.querySelector('.said-t').textContent = `“${SAMPLE_TEXT}”`;
      draw(res.packages);
      drawMap(res.packages);
    } catch (err) {
      errorBlock(body, err, () => render(root));
    }
  } else {
    draw([]);
  }
  return () => { mapSeq += 1; closeSheet(); if (map) map.remove(); };
}
