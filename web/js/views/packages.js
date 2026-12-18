// 패키지 고르기 (Figma 63:841): 위는 고른 동선의 실제 걷는 길 지도(뒤로 버튼), 아래는 "오늘 밤 동선 고르기" 시트.
// 고른 동선은 파란 테두리 카드(출발→귀가, 구간 막대, 1인 가격), 나머지는 한 줄씩. 줄을 누르면 그 동선으로 바뀌고 지도도 다시 그린다.
// 인원 바꾸기와 같은 성별 동승 그룹 다시 계산은 같은 요청을 /api/plan으로 다시 보낸다. 이전 홈 ②③(98:791)의 세 동선 겹침 지도는 이 화면에서 뺐다.
import { t, tt, getLang, setLang } from '../i18n.js';
import { api, MOCK } from '../api.js';
import { getState, setState, nearestHome } from '../state.js';
import { esc, won, wonHTML, hm, dateLabel, people, matchChance } from '../format.js';
import { drawPackage } from '../map.js';
import { stageMap, chip, frame } from '../stage.js';
import { routeColor, inkOn, perPerson, routeOf, refineLegs, drawRoutes, venuePin, pointsOf } from '../routes-map.js';
import { stagger } from '../motion.js';
import { wave } from '../wave.js';
import { prefLineHTML, origToggleHTML, noneHTML, bindPref, playReorder, reorderTo, rectsOf, flipFrom } from '../pref.js';
import { renderVenueNow } from '../venue-now.js';
import { runOnboarding } from './onboard.js';
import { agesOf, bindParty, hasMinor, partyLabel, partyRowsHTML, totalOf } from '../party.js';
import { emptyBlock, errorBlock, ICON, modeLabel, toast, pickLang, homePlan, soldOutHTML, kindLabel, openSheet, closeSheet, legLabel } from '../ui.js';

const SAMPLE_TEXT = '12월 12일 잠실 콘서트 끝나고 둘이서 3시간, 1인 5만원, 마곡 귀가';

export function requestSummary(req, events = []) {
  if (!req) return '';
  const en = getLang() === 'en';
  const h = nearestHome(req.home);
  const homeName = h ? (en ? h.en : h.ko).replace(/\s*\(.*\)$/, '') : (req.home_name || (req.home && req.home.name) || null);
  return [
    req.start ? `${dateLabel(req.start)} ${hm(req.start)}` : null,
    req.party_size ? partyLabel(agesOf(req)) : null,
    req.budget_per_person ? `${t('common.person')} ${won(req.budget_per_person)}` : null,
    homeName ? tt(`${homeName} 귀가`, `home: ${homeName}`) : null,
  ].filter(Boolean).join(' · ');
}
/** The event (or the package type) the plan is for, shown as one line above the facts. */
export function requestTopic(req, events = []) {
  if (!req) return '';
  const ev = events.find((e) => e.id === req.event_id);
  return ev ? String(ev.title || '').replace(/^\[(?:샘플|시연|가상)\]\s*/, '') : modeLabel(req.mode);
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
  const res = await wave(() => api.post('/api/plan', req), 'plan');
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

/** 시각 문자열 -> 밀리초(없으면 NaN). */
const msOf = (x) => (x ? new Date(x).getTime() : NaN);
/** 동선이 끝나는 시각 라벨: 집에 도착하면 "00:05 귀가", 아니면 "00:05 끝". */
function endLabel(p) {
  const last = (p.stops || [])[(p.stops || []).length - 1];
  if (!last) return '';
  return last.kind === 'home' ? tt(`${hm(last.arrive)} 귀가`, `home ${hm(last.arrive)}`) : tt(`${hm(last.depart || last.arrive)} 끝`, `ends ${hm(last.depart || last.arrive)}`);
}
/** 출발부터 끝까지 걸리는 분(알 수 없으면 null). */
function spanMin(p) {
  const stops = p.stops || [];
  const first = stops[0];
  const last = stops[stops.length - 1];
  if (!first || !last) return null;
  const t0 = msOf(first.depart || first.arrive);
  const t1 = msOf(last.kind === 'home' ? last.arrive : (last.depart || last.arrive));
  return t1 > t0 ? Math.round((t1 - t0) / 60000) : null;
}
const durText = (m) => {
  if (m == null) return '';
  const h = Math.floor(m / 60);
  const r = m % 60;
  return getLang() === 'en' ? (h ? `${h} hr ${r} min` : `${r} min`) : (h ? `${h}시간${r ? ` ${r}분` : ''}` : `${r}분`);
};

/**
 * 구간 막대(Figma 63:868, Transit식): 출발부터 귀가까지를 한 줄로, 이동은 회색, 가게에 머무는 때는 색(2차 파랑, 3차 진한 파랑, 그 뒤 밤 남색).
 * 길이는 실제 분에 비례하고, 이름은 막대 아래에 둔다. 시각이 없으면 그리지 않는다.
 */
function segBarHTML(p) {
  const stops = p.stops || [];
  if (stops.length < 2) return '';
  const segs = [];
  let round = 1;
  for (let i = 1; i < stops.length; i += 1) {
    const prev = stops[i - 1];
    const s = stops[i];
    const from = msOf(prev.depart || prev.arrive);
    const a = msOf(s.arrive);
    if (a > from) segs.push({ move: true, min: (a - from) / 60000, label: i === 1 ? (legOf(p, prev, s) || tt('도보', 'Walk')) : '' });
    if (s.kind === 'home') continue;
    const d = msOf(s.depart);
    if (d > a) {
      round += 1;
      segs.push({ min: (d - a) / 60000, round, label: `${tt(`${round}차`, `#${round}`)}${KIND_KO[s.poi_kind] && getLang() !== 'en' ? ` ${KIND_KO[s.poi_kind]}` : ''}` });
    }
  }
  if (!segs.length) return '';
  const color = (r) => (r === 2 ? 'var(--nc-accent)' : r === 3 ? 'var(--nc-accent-ink)' : 'var(--nc-night)');
  const bars = segs.map((s) => `<span class="sg${s.move ? ' mv' : ''}${s.label ? ' lb' : ''}" style="flex:${Math.max(1, s.min).toFixed(1)} 1 0"><i style="${s.move ? '' : `background:${color(s.round)}`}"></i><b${s.move ? '' : ` style="color:${color(s.round)}"`}>${esc(s.label)}</b></span>`).join('');
  const first = stops[0];
  return `<div class="segbar" role="img" aria-label="${esc(tt(`${hm(first.depart || first.arrive)} 출발, ${endLabel(p)}`, `Leave ${hm(first.depart || first.arrive)}, ${endLabel(p)}`))}">${bars}</div>`;
}
function legOf(p, a, b) {
  const l = (p.legs || []).find((x) => x.from === a.order && x.to === b.order);
  return l && l.mode ? legLabel(l.mode) : '';
}

/** 1인 기준 "따로 살 때보다 N원 덜 내요". 서버가 준 saving만 쓰고, 없으면 null. */
function savingText(p, party) {
  const s = p.price && Number(p.price.saving);
  if (!(s > 0)) return null;
  const per = p.price.per_person === false ? Math.round(s / Math.max(1, party)) : s;
  return tt(`따로 살 때보다 ${won(per)} 덜 내요`, `${won(per)} less than buying separately`);
}

/** 고른 동선: 파란 테두리 카드(Figma 63:867). 출발→귀가, 구간 막대, 제목·1인 가격, 아끼는 돈, 귀가 안내. */
function selCard(p, party) {
  const per = perPerson(p, party);
  const stops = p.stops || [];
  const first = stops[0];
  const span = spanLabel(p);
  const sav = savingText(p, party);
  const hl = homeLine(p);
  const hp = lastTrainOf(p);
  const home = hl ? `<span class="ps-hico${hl.warn ? ' warn' : ''}" aria-hidden="true">${hl.icon || ''}</span><span>${esc(hl.text)}</span>`
    : (hp ? `<span>${esc(tt('귀가 막차', 'Last train home'))} <b class="num">${esc(hp.last_train)}</b></span>` : `<span><b>${esc(tt('막차 뒤에 끝나요', 'Ends after the last train'))}</b></span>`);
  return `<section class="ps-card on" aria-label="${esc(shortTitle(p))}" aria-current="true">
    <div class="ps-top"><p class="ps-when num">${esc(tt(`${hm(first && (first.depart || first.arrive))} 출발 → ${endLabel(p)}`, `Leave ${hm(first && (first.depart || first.arrive))} → ${endLabel(p)}`))}</p>${span ? `<p class="ps-span num">${esc(span)}</p>` : ''}</div>
    ${segBarHTML(p)}
    <div class="ps-mid"><h2 class="ps-name">${esc(shortTitle(p))}</h2><p class="ps-price num">${wonHTML(per)}</p></div>
    <div class="ps-low">${sav ? `<p class="ps-save">${esc(sav)}</p>` : '<span></span>'}<p class="ps-per">${esc(tt('1인', 'per person'))}</p></div>
    <p class="ps-home">${home}</p>
    ${soldOutHTML(p, { short: true })}
  </section>`;
}
function spanLabel(p) { return durText(spanMin(p)); }

/** 고르지 않은 동선: 이름·1인 가격, 출발 ── 걸리는 시간 ── 끝 시각(Figma 63:891). 누르면 고른다. */
function pickRow(p, i, party) {
  const first = (p.stops || [])[0];
  const span = spanLabel(p);
  return `<button type="button" class="ps-row" data-pick="${i}" aria-label="${esc(`${shortTitle(p)} ${won(perPerson(p, party))}`)}">
    <span class="ps-mid"><span class="ps-name">${esc(shortTitle(p))}</span><span class="ps-price num">${wonHTML(perPerson(p, party))}</span></span>
    <span class="ps-tl num"><b>${esc(hm(first && (first.depart || first.arrive)))}</b><span class="ln"></span>${span ? `<em>${esc(span)}</em><span class="ln"></span>` : ''}<b>${esc(endLabel(p))}</b></span>
  </button>`;
}

/** 청소년·어린이가 함께일 때 결과가 어떻게 달라졌는지 한 줄(#379). 엔진 규칙과 같다: 술 중심 가게 제외, 어린이는 22:30 귀가 목표(가정). */
function ageNoteHTML(ages) {
  if (!hasMinor(ages)) return '';
  const ko = `청소년·어린이가 함께라서 술 중심 가게(호프·주점·바)는 빼고 짰어요.${ages.child ? ' 귀가는 22시 30분을 목표로 일찍 끝나게 맞췄어요(서비스 가정치).' : ''}`;
  const en = `With teens or children along, bars and pubs are left out.${ages.child ? ' The plan aims to be home by 10:30 pm (our assumption).' : ''}`;
  return `<p class="ps-agenote">${esc(tt(ko, en))}</p>`;
}

/** 인원 바꾸기 시트: 성인·청소년·어린이를 고쳐 같은 요청으로 다시 계산한다(#379). */
function openParty(ages, onApply) {
  const dlg = openSheet({
    title: tt('인원 바꾸기', 'Change party size'), key: 'party',
    body: `<span class="label" id="pp-l">${esc(tt('인원', 'Party size'))}</span>${partyRowsHTML(ages, 'pp-l')}<div data-role="err"></div>`,
    foot: `<button type="button" class="btn btn-primary btn-cta" data-role="apply">${esc(tt('이 인원으로 다시 계산', 'Recalculate'))}</button>`,
  });
  const next = { ...ages };
  bindParty(dlg, next);
  dlg.querySelector('[data-role="apply"]').addEventListener('click', async (e) => {
    if (['adult', 'teen', 'child'].every((k) => next[k] === ages[k])) { closeSheet('party'); return; }
    e.currentTarget.disabled = true;
    try { await onApply(next); closeSheet('party'); } catch (err) { e.currentTarget.disabled = false; errorBlock(dlg.querySelector('[data-role="err"]'), err, () => dlg.querySelector('[data-role="apply"]').click()); }
  });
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
  // Figma 63:841: 위는 실제 보행 경로 지도(뒤로 버튼), 아래는 동선을 고르는 시트. 넓은 화면은 지도 왼쪽, 시트 오른쪽.
  root.innerHTML = `
    <div class="scr scr-pk2">
      <div class="stage stage-pk2">
        <div class="stage-el" data-role="map" aria-label="${esc(tt('고른 동선의 걷는 길 지도', 'Map of the walking route you picked'))}"></div>
      </div>
      <div class="panel panel-pk2">
        <a class="said" href="#/start" data-role="said"><span class="said-t">${esc(said)}</span><b>${esc(tt('고치기', 'Edit'))}</b></a>
        <div data-role="body"></div>
      </div>
    </div>`;
  const body = root.querySelector('[data-role="body"]');
  const map = stageMap(root.querySelector('[data-role="map"]'), { zoom: 15 });
  let ctl = null;
  let pins = null;
  let chips = [];
  let mapSeq = 0;
  let firstList = true;
  let venueNowKey = null;
  let venueNowCache = '';

  /** 고른 동선의 걷는 길만 지도에 그린다: 공연장 핀 + "출발" 라벨, 가게마다 핀 + "N차 종류 시각" 라벨. */
  function drawMap(packages) {
    if (!map || !packages || !packages[sel]) return;
    if (ctl) ctl.remove();
    if (pins) pins.remove();
    chips.forEach((c) => c.remove());
    chips = [];
    const p = packages[sel];
    const route = routeOf(p);
    const o = route.origin;
    if (o) pins = venuePin(map, [o.lat, o.lng]);
    map.invalidateSize();
    frame(map, [...(o ? [[o.lat, o.lng]] : []), ...pointsOf([route])], { top: 112, under: 72, side: 72, maxZoom: 17 }); // 그리기 전에 틀을 맞춰 두면 선이 그려지는 중 확대가 없다
    ctl = drawRoutes(map, [route], { selected: 0, bubbles: false });
    let round = 1;
    (p.stops || []).forEach((s, i) => {
      if (i === 0) { const m = chip(map, [s.lat, s.lng], tt(`${hm(s.depart || s.arrive)} 출발`, `leave ${hm(s.depart || s.arrive)}`), { tone: 'ink', side: 't' }); if (m) chips.push(m); return; }
      if (s.kind === 'home' || typeof s.lat !== 'number') return;
      round += 1;
      const kind = !en && KIND_KO[s.poi_kind] ? ` ${KIND_KO[s.poi_kind]}` : '';
      const m = chip(map, [s.lat, s.lng], tt(`${round}차${kind} ${hm(s.arrive)}`, `#${round} ${hm(s.arrive)}`), { tone: 'blue', side: round % 2 ? 'r' : 'l' });
      if (m) chips.push(m);
    });
    const refit = () => frame(map, [...(o ? [[o.lat, o.lng]] : []), ...ctl.points()], { top: 112, under: 72, side: 72, maxZoom: 17 });
    refit();
    const my = ++mapSeq;
    refineLegs(route, () => { if (my === mapSeq) ctl.sync(route); }).then(() => { if (my === mapSeq) { ctl.sync(route); refit(); } });
  }

  const draw = (packages) => {
    if (!packages || !packages.length) { // A안 빈 상태: 제목 한 줄 + 큰 단추(설명 줄 없음)
      root.querySelector('.stage').hidden = true;
      root.querySelector('[data-role="said"]').hidden = true;
      body.innerHTML = `<div class="ps-empty"><h1 class="hs-h" tabindex="-1" data-role="h1">${esc(tt('아직 만든 동선이 없어요', 'No routes yet'))}</h1></div>`;
      emptyBlock(body.firstElementChild, '', `<a class="btn btn-primary btn-cta btn-block" href="#/start">${esc(t('pkg.goStart'))}</a>`);
      return;
    }
    if (sel >= packages.length) sel = 0;
    const req = getState().request || {};
    const offerEn = req.lang === 'en' && !en;
    const party = Math.max(1, Number(req.party_size) || 1);
    const ages = agesOf(req);
    const shown = packages.slice(0, 3);
    if (sel >= shown.length) sel = 0;
    const cur = packages[sel];
    const per = perPerson(cur, party);
    const total = per == null ? null : per * party;
    body.innerHTML = `
      <header class="ps-head"><span class="ps-grab" aria-hidden="true"></span><h1 class="ps-h" tabindex="-1" data-role="h1">${esc(tt('오늘 밤 동선 고르기', 'Pick tonight’s route'))}</h1><a class="ps-edit" href="#/start">${esc(tt('고치기', 'Edit'))}</a></header>
      <div class="ps-list-wrap">
      
      ${prefLineHTML(packages)}
      <div data-role="venue-now">${venueNowCache}</div>
      <ul class="ps-list" aria-label="${esc(tt('동선 목록', 'Routes'))}">${shown.map((p, i) => `<li data-pid="${esc(String(p.id))}">${i === sel ? selCard(p, party) : pickRow(p, i, party)}</li>`).join('')}</ul>
      ${origToggleHTML(packages)}
      <div class="ps-more">${shown.length > 1 ? `<button type="button" class="hs-more" data-role="compare">${esc(tt('모두 비교', 'Compare'))}</button>` : '<span></span>'}<a class="hs-more" href="#/package/${encodeURIComponent(cur.id)}">${esc(tt('동선과 가격 자세히 보기', 'Route and price details'))}</a></div>
      ${ageNoteHTML(ages)}
      ${noneHTML(packages)}
      ${needsGender(packages) ? genderAskHTML('pk-g', { card: true }) : ''}
      </div>
      <div class="ps-foot">
        <button type="button" class="ps-party" data-role="party"><span class="ps-pico" aria-hidden="true">${ICON.group}</span><b>${esc(tt(`${partyLabel(ages)}이 함께 가요`, `${partyLabel(ages)} going together`))}</b><span class="ps-pc">${esc(tt('인원 바꾸기', 'Change'))}</span><span class="ps-chev" aria-hidden="true">${ICON.chevR}</span></button>
        <div class="ps-cta"><a class="btn btn-primary btn-cta btn-block" data-role="book" href="#/book/${encodeURIComponent(cur.id)}">${esc(total != null ? tt(`${people(party)} ${won(total)} 예약하기`, `Book for ${people(party)} · ${won(total)}`) : tt('이 동선 예약', 'Book this route'))}</a></div>
      </div>`;
    if (firstList) { firstList = false; stagger(body.querySelectorAll('.ps-list > li')); } // 처음 한 번만 차례로(고를 때마다 다시 움직이지 않는다)
    body.querySelectorAll('[data-pick]').forEach((btn) => btn.addEventListener('click', () => {
      sel = Number(btn.dataset.pick);
      setState({ pick: sel });
      draw(getState().packages);
      drawMap(getState().packages);
      body.querySelector('.ps-card')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }));
    body.querySelector('[data-role="compare"]')?.addEventListener('click', () => openCompare(shown, party, (i) => { sel = i; setState({ pick: sel }); draw(getState().packages); drawMap(getState().packages); }));
    body.querySelector('[data-role="party"]').addEventListener('click', () => openParty(ages, replanWithParty));
    bindPref(body, packages, { onOrder: reorder, onRetaste: retaste });
    fillVenueNow(body.querySelector('[data-role="venue-now"]'), req);
    playReorder(body, packages); // 새 목록 처음 한 번: 엔진 순서 자리 → 취향 순서 자리(확인 14 · 2차)
    body.querySelectorAll('[data-gender]').forEach((b) => b.addEventListener('click', () => pickGender(b.dataset.gender, b)));
    body.querySelector('[data-role="to-en"]')?.addEventListener('click', () => setLang('en'));
  };
  /** 공연장 오늘 밤 카드(#374). 같은 요청이면 한 번만 계산하고, 다시 그릴 때는 그려 둔 것을 쓴다. */
  async function fillVenueNow(el, req) {
    if (!el) return;
    const key = JSON.stringify([req.event_id || null, req.center || null]);
    if (key === venueNowKey) return;
    venueNowKey = key;
    let at = null;
    let day = new Date();
    try {
      const evs = req.event_id ? await api.events() : [];
      const ev = (evs || []).find((e) => e.id === req.event_id);
      const c = ev && typeof ev.lat === 'number' ? { lat: ev.lat, lng: ev.lng, name: ev.venue_name || ev.place } : req.center;
      if (c && typeof c.lat === 'number') at = { lat: c.lat, lng: c.lng, name: c.name || (ev && ev.venue_name) || null, code: ev && ev.venue_code };
      if (ev && ev.start && !Number.isNaN(new Date(ev.start).getTime())) day = new Date(ev.start);
    } catch { at = null; }
    if (!at) return;
    await renderVenueNow(el, at, day);
    venueNowCache = el.innerHTML;
  }
  /** 원래 순서(엔진) ↔ 취향 순서. 고른 동선은 그대로 두고 자리만 옮긴다(FLIP, transform 만). */
  function reorder(mode) {
    const cur = getState().packages || [];
    const next = reorderTo(cur, mode);
    if (next === cur) return;
    const keep = cur[sel] && String(cur[sel].id);
    const before = rectsOf(body.querySelector('.ps-list'));
    sel = Math.max(0, next.findIndex((x) => String(x.id) === keep));
    setState({ packages: next, pick: sel });
    draw(next);
    flipFrom(body.querySelector('.ps-list'), before);
    body.querySelector('[data-role="pref-orig"]')?.focus({ preventScroll: true });
  }
  /** 취향 바꾸기: 설문만 1/1로 열고, 바꿨으면 같은 요청으로 다시 찾는다(새 순서가 다시 움직인다). */
  async function retaste() {
    const r = await runOnboarding({ taste: true }, { single: true });
    if (r && r.done && r.taste) await replanSame();
  }
  async function replanSame() {
    const cur = getState();
    const req = { ...(cur.request || {}) };
    delete req.parsed;
    if (!req.area) return;
    try {
      const res = await wave(() => api.post('/api/plan', req), 'plan');
      const pkgs = (res && res.packages) || [];
      sel = 0;
      setState({ request: res.request || req, packages: pkgs, pick: 0 });
      draw(pkgs);
      drawMap(pkgs);
    } catch (err) { errorBlock(body, err, replanSame); }
  }
  const onTaste = () => { replanSame(); };
  window.addEventListener('nchalo:taste', onTaste);
  /** 인원만 바꿔 같은 요청을 다시 계산한다(성별 다시 묻기와 같은 길). */
  async function replanWithParty(a) {
    const cur = getState();
    const n = totalOf(a);
    const req = { ...(cur.request || {}), party_size: n, party_ages: { ...a } };
    delete req.parsed;
    const res = await wave(() => api.post('/api/plan', req), 'plan');
    const pkgs = (res && res.packages) || [];
    setState({ request: res.request || req, packages: pkgs, form: { ...(cur.form || {}), party_size: n, party_ages: { ...a } } });
    draw(pkgs);
    drawMap(pkgs);
    root.querySelector('[data-role="h1"]')?.focus({ preventScroll: true });
  }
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
    body.innerHTML = `<div class="ps-list-wrap"><div class="picks">${'<div class="sk-card" aria-hidden="true"></div>'.repeat(3)}</div></div>`;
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
  return () => { window.removeEventListener('nchalo:taste', onTaste); mapSeq += 1; closeSheet(); closeSheet('party'); if (map) map.remove(); };
}
