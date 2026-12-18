// 패키지 고르기 (Figma 63:841): 위는 고른 동선의 실제 걷는 길 지도(뒤로 버튼), 아래는 "오늘 밤 동선 고르기" 시트.
// 고른 동선은 파란 테두리 카드(출발→귀가, 구간 막대, 1인 가격), 나머지는 한 줄씩. 줄을 누르면 그 동선으로 바뀌고 지도도 다시 그린다.
// 인원 바꾸기와 같은 성별 동승 그룹 다시 계산은 같은 요청을 /api/plan으로 다시 보낸다. 이전 홈 ②③(98:791)의 세 동선 겹침 지도는 이 화면에서 뺐다.
import { t, tt, getLang, setLang } from '../i18n.js';
import { api, MOCK } from '../api.js';
import { getState, setState, nearestHome } from '../state.js';
import { esc, won, hm, dateLabel, matchChance, fmtDur } from '../format.js';
import { drawPackage } from '../map.js';
import { stageMap, chip, frame } from '../stage.js';
import { perPerson, routeOf, refineLegs, drawRoutes, venuePin, pointsOf } from '../routes-map.js';
import { routeTags, placeLabels } from '../route-tags.js';
import { placeSheetHTML, bindPlaceSheet, stopName } from '../place-sheet.js';
import { wave } from '../wave.js';
import { prefLineHTML, origToggleHTML, noneHTML, bindPref, reorderTo, rectsOf, flipFrom } from '../pref.js';
import { venueNowForRequest, fillWhenReady } from '../venue-now.js';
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

/** 귀가 막차: 막차 뒤에 끝나는 동선이면 null. */
function lastTrainOf(p) {
  const hp = p.home_plan || (p.ride_home && p.ride_home.home_plan) || null;
  return hp && hp.last_train && !p.after_last_train && hp.mode !== 'taxi_solo' && hp.mode !== 'night_bus' ? hp : null;
}

/** 시각 문자열 -> 밀리초(없으면 NaN). */
const msOf = (x) => (x ? new Date(x).getTime() : NaN);
const KM = (km) => (km < 1 ? `${Math.round(km * 1000)}m` : `${km.toFixed(1)}km`);
const shopsOf = (p) => (p.stops || []).filter((s) => s.kind !== 'home');
/** 집에 닿는 시각(없으면 마지막 가게를 떠나는 시각). */
function homeAt(p) {
  const stops = p.stops || [];
  const last = stops[stops.length - 1];
  return last ? (last.kind === 'home' ? last.arrive : (last.depart || last.arrive)) : null;
}
/** 지도 꼬리표에 쓰는 한 줄: "귀가 00:26"(집에 안 닿으면 "00:26 끝"). */
function homeTag(p) {
  const last = (p.stops || [])[(p.stops || []).length - 1];
  if (!last) return '';
  return last.kind === 'home' ? tt(`귀가 ${hm(last.arrive)}`, `Home ${hm(last.arrive)}`) : tt(`${hm(last.depart || last.arrive)} 끝`, `Ends ${hm(last.depart || last.arrive)}`);
}
/** 걷는 거리(km): 가게 사이 걷기 구간만 더한다. 따릉이·택시는 세지 않는다. */
function walkKm(p) {
  const shop = new Set(shopsOf(p).map((s) => s.order));
  return (p.legs || []).filter((l) => l.mode === 'walk' && shop.has(l.from) && shop.has(l.to)).reduce((n, l) => n + (Number(l.distance_km) || 0), 0);
}
/** 막차 여유(분): 마지막 가게를 떠나 역까지 걸어가 닿는 때부터 막차까지. 막차가 없는 귀가(택시)는 분이 없다. */
function marginOf(p) {
  const hp = lastTrainOf(p);
  const last = shopsOf(p).slice(-1)[0];
  if (hp && last) {
    const dep = msOf(last.depart || last.arrive);
    let lt = msOf(hp.detail && hp.detail.last_train_iso);
    const m = /^(\d{1,2}):(\d{2})$/.exec(hp.last_train || '');
    if (Number.isNaN(lt) && m && !Number.isNaN(dep)) {
      const kst = new Date(dep + 9 * 3600e3);
      lt = Date.UTC(kst.getUTCFullYear(), kst.getUTCMonth(), kst.getUTCDate(), Number(m[1]), Number(m[2])) - 9 * 3600e3;
      if (lt < dep - 3600e3) lt += 86400e3;
    }
    if (!Number.isNaN(lt) && !Number.isNaN(dep)) {
      const min = Math.round((lt - dep) / 60000 - (Number(hp.walk_min) || 0));
      return { min, text: min >= 0 ? fmtDur(min) : tt('막차 뒤', 'After'), bad: min < 15 };
    }
  }
  if (p.after_last_train) return { min: null, text: tt('막차 뒤', 'After'), bad: true };
  return { min: null, text: tt('택시', 'Taxi'), bad: false };
}
/** 왜 이 코스인지 한 줄: 세 코스를 견줘 이 코스가 앞서는 것만 말한다. 막차 여유가 얇으면 그것도 말한다. */
function whyLine(p, all, party) {
  const idx = all.indexOf(p);
  const rows = all.map((q) => ({ walk: walkKm(q), per: perPerson(q, party), home: msOf(homeAt(q)), mg: marginOf(q).min }));
  const me = rows[idx];
  const best = (key, dir) => {
    const vs = rows.map((r) => r[key]).filter((v) => typeof v === 'number' && !Number.isNaN(v));
    if (vs.length < 2 || typeof me[key] !== 'number' || Number.isNaN(me[key])) return false;
    const top = dir < 0 ? Math.min(...vs) : Math.max(...vs);
    return me[key] === top && vs.some((v) => v !== top);
  };
  const good = [];
  if (best('walk', -1)) good.push([tt('걷기가 가장 적고', 'Least walking,'), tt('걷기가 가장 적어요', 'Least walking')]);
  if (best('per', -1)) good.push([tt('가장 저렴하고', 'cheapest,'), tt('가장 저렴해요', 'cheapest')]);
  if (best('home', -1)) good.push([tt('가장 일찍 귀가하고', 'earliest home,'), tt('가장 일찍 귀가해요', 'earliest home')]);
  if (best('mg', 1)) good.push([tt('막차 여유가 가장 넉넉하고', 'most time before the last train,'), tt('막차 여유가 가장 넉넉해요', 'most time before the last train')]);
  const later = shopsOf(p).slice(1);
  if (later.length && later.every((s) => s.congestion && s.congestion.level === '여유')) good.push([tt('가게가 모두 한산하고', 'quiet venues,'), tt('가게가 모두 한산해요', 'quiet venues')]);
  const use = good.slice(0, 2);
  const thin = me.mg != null && me.mg <= 5 ? tt(`막차 여유가 ${fmtDur(me.mg)}뿐이에요`, `only ${fmtDur(me.mg)} before the last train`) : '';
  if (use.length) {
    const head = use.map((g, i) => (i < use.length - 1 || thin ? g[0] : g[1])).join(' ');
    return thin ? `${head} ${tt('다만', 'but')} ${thin}` : head;
  }
  return thin || tt(`${later.length}곳을 들러 ${hm(homeAt(p))}에 귀가해요`, `${later.length} stops, home ${hm(homeAt(p))}`);
}

const MODE_WORD = { walk: ['걷기', 'Walk'], bike: ['따릉이', 'Bike'], taxi_share: ['동승 택시', 'Shared taxi'], taxi: ['택시', 'Taxi'], bus: ['버스', 'Bus'], subway: ['지하철', 'Subway'] };
const KIND_WORD = { restaurant: ['식당', 'Restaurant'], food: ['식당', 'Restaurant'], bar: ['술집', 'Bar'], pub: ['술집', 'Pub'], izakaya: ['이자카야', 'Izakaya'], cafe: ['카페', 'Cafe'], dessert: ['디저트', 'Dessert'], bakery: ['빵집', 'Bakery'] };
const kindWord = (s) => { const k = KIND_WORD[s.poi_kind]; return k ? tt(k[0], k[1]) : ''; };

const isNum = (n) => typeof n === 'number' && Number.isFinite(n);
/** 서버가 일행 합계로 준 값(per_person === false)이면 한 사람 몫으로 나눈다. */
const eachOf = (p, n, party) => (isNum(n) ? (p.price && p.price.per_person === false ? Math.round(n / Math.max(1, party)) : n) : null);
/**
 * 값 하나로 모은 가격(확인 16 A 3차): 1인 결제, 정가(따로 샀을 때), 아끼는 돈, 몇 % 싼지.
 * 정가보다 싸지 않으면 정가·아끼는 돈은 null 이라 줄째 그리지 않는다.
 */
function priceOf(p, party) {
  const pr = p && p.price;
  if (!pr || !isNum(pr.package_total)) return null;
  const pay = eachOf(p, pr.package_total, party);
  const list = eachOf(p, pr.list_total, party);
  const save = isNum(pr.saving) ? eachOf(p, pr.saving, party) : (list != null ? list - pay : null);
  const good = list != null && save != null && save > 0 && list > pay;
  return { pay, list: good ? list : null, save: good ? save : null, rate: good ? Math.round((save / list) * 100) : null };
}
const breakdownOf = (p) => (p.price && Array.isArray(p.price.breakdown) ? p.price.breakdown : []);
/** 귀가 지하철 요금(1인). */
function fareOf(p, party) {
  const row = breakdownOf(p).find((b) => /^귀가/.test(String(b.name || '')) && isNum(b.package) && b.package > 0);
  return row ? eachOf(p, row.package, party) : null;
}
/** 코스 전체의 "왜 싸요" 한 줄: 가게 할인(덜 붐비는 시간이면 그것도), 분산 보상. 이유가 될 것이 없으면 ''. */
function priceWhy(p, party) {
  const pr = priceOf(p, party);
  if (!pr || pr.save == null) return '';
  const shops = shopsOf(p).slice(1).filter((s) => s.item && isNum(s.item.list) && s.item.list > s.item.package);
  const quiet = shops.some((s) => s.congestion && s.congestion.level === '여유');
  const reward = breakdownOf(p).some((b) => /분산/.test(String(b.name || '')) && isNum(b.package) && b.package < 0);
  const A = shops.length ? tt(`${quiet ? '덜 붐비는 시간·골목이라 ' : ''}가게가 깎아 주고`, `${quiet ? 'quiet hours, ' : ''}shops take money off`) : '';
  const B = reward ? tt('붐비는 역을 피해 가서 분산 보상을 받아요', 'you avoid the crowded station and get a dispersal reward') : '';
  if (A && B) return `${A}, ${B}`;
  if (A) return A.replace('깎아 주고', '깎아 줘요');
  return B;
}
/** 자세히의 가격 합계: 서비스 이용료·분산 보상 줄(있을 때) → 따로 살 때 합계 → 아끼는 돈 → 1인 결제. 수수료는 숨기지 않는다. */
function priceSumHTML(p, party) {
  const pr = priceOf(p, party);
  if (!pr) return '';
  const fees = breakdownOf(p).filter((b) => isNum(b.package) && b.package !== 0 && (!isNum(b.list) || b.list === 0) && !/^귀가/.test(String(b.name || '')));
  const feeRows = fees.map((b) => {
    const v = eachOf(p, b.package, party);
    const dispersal = /분산/.test(String(b.name || ''));
    const name = dispersal ? tt(`분산 보상${v < 0 ? ' · 붐비는 역을 피해 가서' : ''}`, 'Dispersal reward') : String(b.name || '').replace(/\s*\(.*\)\s*$/, '');
    return `<div class="sm-r"><dt>${esc(name)}</dt><dd class="num${v < 0 ? ' is-save' : ''}">${esc(v < 0 ? `−${won(-v)}` : `+${won(v)}`)}</dd></div>`;
  }).join('');
  return `<dl class="ps-sum">
    ${feeRows}
    ${pr.list != null ? `<div class="sm-r${feeRows ? ' sep' : ''}"><dt>${esc(tt('따로 살 때 합계', 'Buying separately'))}</dt><dd class="num sm-list">${esc(won(pr.list))}</dd></div>
    <div class="sm-r sm-save"><dt>${esc(tt('아끼는 돈', 'You save'))}</dt><dd class="num">${esc(won(pr.save))}</dd></div>` : ''}
    <div class="sm-r sm-pay${feeRows || pr.list != null ? ' sep' : ''}"><dt>${esc(tt('1인 결제', 'You pay'))}</dt><dd class="num">${esc(won(pr.pay))}</dd></div>
  </dl>`;
}

/**
 * 순서 목록(확인 16 A 2차): "시각 · 표시 · 이름 · 값(오른쪽)" 한 줄씩, 사이에는 머묾과 이동만 짧게.
 * 가게 줄은 data-place 로 구분하고 이름·종류·값을 따로 둔다(다음 라운드에서 가게 상세·할인 강조를 얹기 쉽게).
 */
function stepsHTML(p, party) {
  const shops = shopsOf(p);
  const rows = [];
  const mv = (cls, text) => `<li class="st st-mv ${cls}"><span class="st-t"></span><span class="st-ln" aria-hidden="true"></span><span class="st-tx">${esc(text)}</span></li>`;
  const move = (a, b) => {
    const l = (p.legs || []).find((x) => x.from === a.order && x.to === b.order);
    const mode = (l && l.mode) || 'walk';
    const w = MODE_WORD[mode] || [legLabel(mode), legLabel(mode)];
    const mins = Math.max(1, Math.round(l && typeof l.minutes === 'number' ? l.minutes : (msOf(b.arrive) - msOf(a.depart || a.arrive)) / 60000));
    const km = l && typeof l.distance_km === 'number' ? ` · ${KM(l.distance_km)}` : '';
    return mv(mode === 'walk' || mode === 'bike' ? 'on-foot' : 'ride', `${tt(w[0], w[1])} ${fmtDur(mins)}${km}`);
  };
  shops.forEach((s, i) => {
    if (i > 0) rows.push(move(shops[i - 1], s));
    const first = i === 0;
    const price = !first && s.item && typeof s.item.package === 'number' ? s.item : null;
    rows.push(`<li class="st st-stop" data-place="${esc(String(s.ref || s.order))}"><b class="st-t num">${esc(hm(first ? (s.depart || s.arrive) : s.arrive))}</b>
      <span class="st-mk"><img src="assets/icons/${first ? 'step-start' : 'step-stop'}.svg" alt="" width="${first ? 22 : 24}" height="${first ? 22 : 24}"></span>
      <span class="st-nm"><b class="st-name">${esc(s.name_ko && getLang() !== 'en' ? s.name_ko : s.name)}</b><span class="st-kind">${esc(first ? tt('출발', 'Start') : kindWord(s))}</span></span>
      ${price ? `<span class="st-val num">${typeof price.list === 'number' && price.list > price.package ? `<s class="st-was">${esc(won(price.list))}</s>` : ''}<b class="st-pay">${esc(won(price.package))}</b></span>` : ''}</li>`);
    const stay = Math.round(Number(s.dwell_min) || (msOf(s.depart) - msOf(s.arrive)) / 60000);
    if (!first && stay > 0) rows.push(mv('stay', tt(`${fmtDur(stay)} 머물러요`, `Stay ${fmtDur(stay)}`)));
  });
  const hp = lastTrainOf(p);
  const last = shops[shops.length - 1];
  const mg = marginOf(p);
  const fare = fareOf(p, party);
  const fareHTML = fare != null ? `<span class="st-val num"><b class="st-pay">${esc(won(fare))}</b></span>` : '';
  if (hp && last) {
    const walk = Math.round(Number(hp.walk_min) || 0);
    const at = msOf(last.depart || last.arrive) + (Number(hp.walk_min) || 0) * 60000;
    if (walk >= 1) rows.push(mv('on-foot', tt(`걷기 ${fmtDur(walk)}`, `Walk ${fmtDur(walk)}`)));
    rows.push(`<li class="st st-stop st-stn"><b class="st-t num">${esc(hm(new Date(at).toISOString()))}</b>
      <span class="st-mk"><span class="st-stn-mk" aria-hidden="true">${esc(tt('역', 'M'))}</span></span>
      <span class="st-nm"><b class="st-name">${esc(tt(`${hp.station}역`, `${hp.station} Stn`))}</b>${hp.direction ? `<span class="st-kind">${esc(tt(`${hp.direction} 방면`, `to ${hp.direction}`))}</span>` : ''}<span class="st-lastt${mg.bad ? ' bad' : ''}">${esc(tt(`막차 ${hp.last_train}`, `Last ${hp.last_train}`))}</span></span>${fareHTML}</li>`);
  } else {
    const hl = homeLine(p);
    if (hl) rows.push(mv(`ride${hl.warn ? ' warn' : ''}`, hl.text));
    const home = (p.stops || []).find((s) => s.kind === 'home');
    rows.push(`<li class="st st-stop"><b class="st-t num">${esc(hm(home ? home.arrive : homeAt(p)))}</b>
      <span class="st-mk"><span class="st-home" aria-hidden="true">${ICON.home}</span></span>
      <span class="st-nm"><b class="st-name">${esc(tt('집', 'Home'))}</b></span>${fareHTML}</li>`);
  }
  return `<ol class="ps-steps" aria-label="${esc(tt('코스 순서', 'Route order'))}">${rows.join('')}</ol>`;
}

/** 코스 비교 탭(확인 16 A 3차, 324:138): 코스마다 귀가·1인 결제·정가(취소선)·아끼는 돈(파랑)·막차 여유(15분 아래는 빨강)를 세로로. 펼치면 "1안 00:26" 한 줄로 줄어든다. */
function tabsHTML(shown, sel, party) {
  const prices = shown.map((p) => priceOf(p, party));
  const hasList = prices.some((x) => x && x.list != null);
  const rows = [
    ['h', tt('귀가', 'Home')],
    ['p', tt('1인 결제', 'You pay')],
    ...(hasList ? [['l', tt('정가', 'List price')], ['s', tt('아끼는 돈', 'You save')]] : []),
    ['m', tt('막차 여유', 'Margin')],
  ];
  const cols = shown.map((p, i) => {
    const mg = marginOf(p);
    const pr = prices[i];
    const home = hm(homeAt(p));
    const cell = {
      h: `<span class="t-h num">${esc(home)}</span>`,
      p: `<span class="t-p num">${esc(pr ? won(pr.pay) : '-')}</span>`,
      l: `<span class="t-l num">${pr && pr.list != null ? esc(won(pr.list)) : '-'}</span>`,
      s: `<span class="t-s num">${pr && pr.save != null ? esc(won(pr.save)) : '-'}</span>`,
      m: `<span class="t-m num${mg.bad ? ' bad' : ''}">${esc(mg.text)}</span>`,
    };
    return `<button type="button" role="tab" id="pk-tab-${i}" class="ps-tab${i === sel ? ' on' : ''}" data-pick="${i}" aria-selected="${i === sel}" aria-controls="pk-panel" tabindex="${i === sel ? 0 : -1}"
      aria-label="${esc(tt(`${i + 1}안, 귀가 ${home}, 1인 결제 ${pr ? won(pr.pay) : '-'}${pr && pr.save != null ? `, ${won(pr.save)} 아껴요` : ''}, 막차 여유 ${mg.text}`, `Route ${i + 1}, home ${home}, ${pr ? won(pr.pay) : '-'}${pr && pr.save != null ? `, save ${won(pr.save)}` : ''}, last-train margin ${mg.text}`))}">
      <b class="t-n">${esc(tt(`${i + 1}안`, `#${i + 1}`))}</b>${rows.map(([k]) => cell[k]).join('')}</button>`;
  }).join('');
  return `<div class="ps-tabs" role="tablist" aria-label="${esc(tt('코스 비교', 'Compare routes'))}"><div class="ps-axis" aria-hidden="true">${rows.map(([, l]) => `<span>${esc(l)}</span>`).join('')}</div>${cols}</div>`;
}

/** 고른 코스의 핵심 값 한 줄(다 펼쳤을 때): 귀가 · 막차 여유. */
function keyValsHTML(p) {
  const mg = marginOf(p);
  return `<p class="ps-keys num"><span>${esc(tt('귀가', 'Home'))} <b class="at">${esc(hm(homeAt(p)))}</b></span><span>${esc(tt('막차 여유', 'Margin'))} <b${mg.bad ? ' class="bad"' : ''}>${esc(mg.text)}</b></span></p>`;
}

/** 아껴요 한 줄: "10,300원 아껴요 · 정가보다 23% 싸요". 정가보다 싸지 않으면 ''. */
function saveLineHTML(p, party) {
  const pr = priceOf(p, party);
  if (!pr || pr.save == null) return '';
  return `<p class="ps-save num"><b>${esc(tt(`${won(pr.save)} 아껴요`, `Save ${won(pr.save)}`))}</b><span> · ${esc(tt(`정가보다 ${pr.rate}% 싸요`, `${pr.rate}% below list price`))}</span></p>`;
}

/** "왜" 줄: 코스가 정가보다 싼 이유가 있으면 그것, 없으면 세 코스를 견준 한 줄. */
function whyHTML(p, all, party) {
  const price = priceWhy(p, party);
  if (price) return `<p class="ps-why"><b>${esc(tt('왜 싸', 'Why cheaper'))}</b>${esc(tt('요', ':'))} <span>${esc(price)}</span></p>`;
  return `<p class="ps-why"><b>${esc(tt('왜', 'Why'))}</b> <span>${esc(whyLine(p, all, party))}</span></p>`;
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

/** 지도에 겹쳐 그린 세 코스: 고른 코스만 파랑, 나머지는 회색(확인 16 A 2차). */
const MUTE = { on: '#1f5bff', off: '#b0b8c1' };
/** 코스 제목: 가게 이름을 → 로 이은 한 줄(괄호 안 지점 이름은 뺀다). */
function courseName(p) {
  const names = shopsOf(p).slice(1).map((s) => String((s.name_ko && getLang() !== 'en' ? s.name_ko : s.name) || '').replace(/\s*\(.*\)\s*$/, '').trim()).filter(Boolean);
  return names.join(' → ') || shortTitle(p);
}

export async function render(root) {
  const st = getState();
  let sel = Math.max(0, Number(st.pick) || 0);
  let open = false; // 폰: 반쯤 펼침(false) ↔ 다 펼침(true). 넓은 화면은 CSS가 항상 펼쳐 보인다.
  const said = st.text ? `“${st.text}”` : requestSummary(st.request);
  // 확인 16 A 2차: 지도에 세 코스를 겹쳐 그리고(고른 코스만 파랑), 시트 위쪽에 코스 비교 탭, 아래에 자세히 보기.
  root.innerHTML = `
    <div class="scr scr-pk2">
      <div class="stage stage-pk2">
        <div class="stage-el" data-role="map" aria-label="${esc(tt('세 코스의 걷는 길 지도', 'Map of the three routes'))}"></div>
      </div>
      <div class="panel panel-pk2">
        <a class="said" href="#/start" data-role="said"><span class="said-t">${esc(said)}</span><b>${esc(tt('고치기', 'Edit'))}</b></a>
        <div data-role="body"></div>
      </div>
    </div>`;
  const scr = root.querySelector('.scr-pk2');
  const body = root.querySelector('[data-role="body"]');
  const map = stageMap(root.querySelector('[data-role="map"]'), { zoom: 15 });
  let ctl = null;
  let pins = null;
  let tags = null;
  let labels = null;
  let placeAt = null; // 가게 시트가 열린 가게의 order(없으면 null)
  let refit = () => {};
  let mapSeq = 0;
  let venueNowCache = '';
  root.addEventListener('keydown', (e) => { if (e.key === 'Escape' && placeAt != null) closePlaceSheet(); });
  const wide = () => window.matchMedia('(min-width: 1024px)').matches;
  const pad = () => (wide() ? { top: 72, under: 72, side: 72, maxZoom: 17 } : open ? { top: 40, under: 36, side: 40, maxZoom: 17 } : { top: 64, under: 72, side: 48, maxZoom: 17 });

  let mapRoutes = [];
  const relayout = () => { if (labels) labels.layout(); if (tags) tags.layout(); };
  /** 고른 코스의 가게마다 "이름 >" 라벨(확인 16 A 3차). 누르면 가게 시트. */
  function mountLabels(shown) {
    if (labels) labels.remove();
    const cur = shown[sel];
    labels = placeLabels(map, shopsOf(cur).slice(1).map((s) => ({ order: s.order, name: stopName(s), lat: s.lat, lng: s.lng })), { onPick: (order) => openPlaceSheet(order), pins: mapRoutes.flatMap((r) => r.pins) });
    labels.setActive(placeAt);
  }
  /** 세 코스를 한 지도에: 선·핀은 routes-map.js, 코스마다 "번호 + 귀가 시각" 꼬리표는 route-tags.js. */
  function drawMap(packages) {
    const shown = (packages || []).slice(0, 3);
    if (!map || !shown[sel]) return;
    if (ctl) ctl.remove();
    if (pins) pins.remove();
    if (tags) tags.remove();
    if (labels) labels.remove();
    const routes = shown.map(routeOf);
    const o = routes[sel].origin || routes[0].origin;
    if (o) pins = venuePin(map, [o.lat, o.lng]);
    map.invalidateSize();
    frame(map, [...(o ? [[o.lat, o.lng]] : []), ...pointsOf(routes)], pad()); // 그리기 전에 틀을 맞춰 두면 선이 그려지는 중 확대가 없다
    ctl = drawRoutes(map, routes, { selected: sel, bubbles: false, mute: MUTE });
    mapRoutes = routes;
    mountLabels(shown);
    tags = routeTags(map, routes, shown.map(homeTag), { selected: sel, onPick: (i) => pickIndex(i), avoid: () => (labels ? labels.rects() : []) });
    refit = () => { map.invalidateSize(); frame(map, [...(o ? [[o.lat, o.lng]] : []), ...ctl.points()], pad()); relayout(); };
    refit();
    const my = ++mapSeq;
    Promise.all(routes.map((r) => refineLegs(r, () => { if (my === mapSeq) { ctl.sync(r); relayout(); } }, { alive: () => my === mapSeq }))).then(() => { if (my === mapSeq) { routes.forEach((r) => ctl.sync(r)); refit(); } });
  }

  /** 코스를 바꾼다: 목록·탭을 다시 그리고 지도는 다시 그리지 않고 색과 꼬리표만 바꾼다. */
  function pickIndex(i, { focus = false } = {}) {
    if (i === sel) return;
    sel = i;
    placeAt = null;
    setState({ pick: sel });
    const y = window.scrollY;
    draw(getState().packages);
    if (ctl) ctl.select(sel);
    mountLabels(getState().packages.slice(0, 3));
    if (tags) tags.select(sel);
    relayout();
    window.scrollTo(0, y);
    if (focus) body.querySelector('.ps-tab.on')?.focus({ preventScroll: true });
  }
  function setOpen(v) {
    open = !!v;
    scr.classList.toggle('is-open', open);
    const g = body.querySelector('[data-role="grab"]');
    if (g) { g.setAttribute('aria-expanded', String(open)); g.setAttribute('aria-label', open ? tt('접기', 'Collapse') : tt('자세히 보기', 'Show details')); }
    body.querySelector('[data-role="more"]')?.setAttribute('aria-expanded', String(open));
    if (open) window.scrollTo(0, 0);
    refit();
  }

  /** 가게 시트를 열고(라벨은 파랑), 닫으면 코스 비교로 돌아간다. */
  function openPlaceSheet(order) {
    placeAt = order;
    if (labels) labels.setActive(order);
    draw(getState().packages);
    refit();
    const el = body.querySelector('#pk-place');
    if (el && !wide()) { window.scrollTo(0, 0); }
    el?.querySelector('.pp-x')?.focus({ preventScroll: true });
  }
  function closePlaceSheet() {
    const last = placeAt;
    placeAt = null;
    if (labels) labels.setActive(null);
    draw(getState().packages);
    refit();
    void last;
  }
  function nextPlace() {
    const cur = (getState().packages || [])[sel];
    const order = cur ? shopsOf(cur).slice(1).map((x) => x.order) : [];
    if (!order.length) return;
    openPlaceSheet(order[(Math.max(0, order.indexOf(placeAt)) + 1) % order.length]);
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
    const party = Math.max(1, Number(req.party_size) || 1);
    const ages = agesOf(req);
    const shown = packages.slice(0, 3);
    if (sel >= shown.length) sel = 0;
    const cur = shown[sel];
    const placeStop = placeAt != null ? shopsOf(cur).slice(1).find((x) => x.order === placeAt) : null;
    if (!placeStop) placeAt = null;
    scr.classList.toggle('is-open', open);
    scr.classList.toggle('has-place', !!placeStop);
    body.innerHTML = `
      <button type="button" class="ps-grab-btn" data-role="grab" aria-expanded="${open}" aria-controls="pk-detail" aria-label="${esc(open ? tt('접기', 'Collapse') : tt('자세히 보기', 'Show details'))}"><span class="ps-grab"></span></button>
      <h1 class="ps-h sr-only" tabindex="-1" data-role="h1">${esc(tt('오늘 밤 동선 고르기', 'Pick tonight’s route'))}</h1>
      ${placeStop ? placeSheetHTML(cur, placeStop, sel, party) : ''}
      ${shown.length > 1 ? tabsHTML(shown, sel, party) : ''}
      <div id="pk-panel" class="ps-panel" role="${shown.length > 1 ? 'tabpanel' : 'group'}" aria-labelledby="pk-tab-${sel}">
        <div class="ps-head2">
          <h2 class="ps-title"><span class="pre">${esc(tt(`${sel + 1}안 · `, `#${sel + 1} · `))}</span>${esc(courseName(cur))}</h2>
          ${keyValsHTML(cur)}
          ${saveLineHTML(cur, party)}
          ${whyHTML(cur, shown, party)}
          ${soldOutHTML(cur, { short: true })}
        </div>
        <div class="ps-detail" id="pk-detail">
          ${stepsHTML(cur, party)}
          ${priceSumHTML(cur, party)}
          <div class="ps-extra">
            ${needsGender(packages) ? genderAskHTML('pk-g', { card: true }) : ''}
            ${prefLineHTML(packages)}
            <div data-role="venue-now">${venueNowCache}</div>
            ${origToggleHTML(packages)}
            ${ageNoteHTML(ages)}
            ${noneHTML(packages)}
            <button type="button" class="ps-party" data-role="party"><span class="ps-pico" aria-hidden="true">${ICON.group}</span><b>${esc(tt(`${partyLabel(ages)}이 함께 가요`, `${partyLabel(ages)} going together`))}</b><span class="ps-pc">${esc(tt('인원 바꾸기', 'Change'))}</span><span class="ps-chev" aria-hidden="true">${ICON.chevR}</span></button>
            <div class="ps-more"><a class="hs-more" href="#/package/${encodeURIComponent(cur.id)}">${esc(tt('동선과 가격 자세히 보기', 'Route and price details'))}</a><a class="hs-more" href="#/start">${esc(tt('조건 고치기', 'Edit request'))}</a></div>
          </div>
        </div>
      </div>
      <div class="ps-foot"><div class="ps-act">
        <button type="button" class="btn btn-secondary btn-cta ps-open" data-role="more" aria-expanded="${open}" aria-controls="pk-detail">${esc(tt('자세히', 'Details'))}</button>
        <button type="button" class="btn btn-secondary btn-cta ps-next" data-role="place-next">${esc(tt('다음 가게', 'Next stop'))}</button>
        <a class="btn btn-primary btn-cta" data-role="book" href="#/book/${encodeURIComponent(cur.id)}">${esc(tt(`${sel + 1}안으로 정하기`, `Pick route ${sel + 1}`))}</a>
      </div></div>`;
    body.querySelectorAll('[data-pick]').forEach((btn) => {
      btn.addEventListener('click', () => pickIndex(Number(btn.dataset.pick), { focus: true }));
      btn.addEventListener('keydown', (e) => {
        const d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
        if (!d) return;
        e.preventDefault();
        pickIndex((sel + d + shown.length) % shown.length, { focus: true });
      });
    });
    body.querySelector('[data-role="grab"]').addEventListener('click', () => setOpen(!open));
    bindPlaceSheet(body, placeStop, { onClose: closePlaceSheet, onNext: nextPlace });
    body.querySelector('[data-role="more"]').addEventListener('click', () => setOpen(true));
    body.querySelector('[data-role="party"]').addEventListener('click', () => openParty(ages, replanWithParty));
    bindPref(body, packages, { onOrder: reorder, onRetaste: retaste });
    fillVenueNow(body.querySelector('[data-role="venue-now"]'), req);
    body.querySelectorAll('[data-gender]').forEach((b) => b.addEventListener('click', () => pickGender(b.dataset.gender, b)));
    body.querySelector('[data-role="to-en"]')?.addEventListener('click', () => setLang('en'));
  };
  /** 공연장 오늘 밤 카드(#374·#403). 계산이 끝난 순간 화면에 있는 자리에 넣는다(기다리는 동안 다시 그려져도 남게). */
  async function fillVenueNow(el, req) {
    if (!el) return;
    const p = venueNowForRequest(req);
    await fillWhenReady(() => body.querySelector('[data-role="venue-now"]'), p);
    venueNowCache = (await p) || '';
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
