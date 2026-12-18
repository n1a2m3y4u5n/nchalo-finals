// 패키지 고르기 (Figma 63:841): 위는 고른 동선의 실제 걷는 길 지도(뒤로 버튼), 아래는 "오늘 밤 동선 고르기" 시트.
// 고른 동선은 파란 테두리 카드(출발→귀가, 구간 막대, 1인 가격), 나머지는 한 줄씩. 줄을 누르면 그 동선으로 바뀌고 지도도 다시 그린다.
// 인원 바꾸기와 같은 성별 동승 그룹 다시 계산은 같은 요청을 /api/plan으로 다시 보낸다. 이전 홈 ②③(98:791)의 세 동선 겹침 지도는 이 화면에서 뺐다.
import { t, tt, getLang, setLang } from '../i18n.js';
import { api, goodRoute } from '../api.js';
import { stepSummary } from '../flow.js';
import { planEmptyHTML, fillPlanSoon } from '../plan-empty.js';
import { getState, setState, nearestHome } from '../state.js';
import { esc, won, hm, dateLabel, matchChance } from '../format.js';
import { drawPackage } from '../map.js';
import { stageMap, chip, frame } from '../stage.js';
import { routeArrows } from '../route-arrows.js';
import { routeOf, refineLegs, drawRoutes, venuePin, pointsOf, stopKind } from '../routes-map.js';
import { routeTags, placeLabels } from '../route-tags.js';
import { routeLineHTML, switcherHTML, timelineHTML, homeChooserHTML, priceSummaryHTML, payListHTML, homeMapOf, pickedIndex, homeOptions, withHomePick } from '../course-b.js';
import { partnerPickHTML } from '../partner-ads.js';
import { sectionMarks, addMarks } from '../mode-marks.js';
import { lineColor } from '../line-color.js';
import { upgradeHome } from '../home-upgrade.js';
import { placeSheetHTML, bindPlaceSheet, stopName } from '../place-sheet.js';
import { wave, HOLD } from '../wave.js';
import { prefLineHTML, origToggleHTML, noneHTML, bindPref, reorderTo, rectsOf, flipFrom } from '../pref.js';
import { venueNowForRequest, fillWhenReady } from '../venue-now.js';
import { runOnboarding } from './onboard.js';
import { agesOf, bindParty, hasMinor, partyLabel, partyRowsHTML, totalOf } from '../party.js';
import { courseName } from '../course-name.js';
import { emptyBlock, errorBlock, ICON, modeLabel, toast, pickLang, homePlan, soldOutHTML, kindLabel, openSheet, closeSheet, legLabel } from '../ui.js';
import { ACT_KO, actWord } from '../activity-kinds.js';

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

/** The engine title without the repeated "공연 끝, " / "After the concert: " lead-in (화살표 제목 그대로). */
export function rawTitle(p) {
  const full = pickLang(p, 'title') || p.title || '';
  return full.replace(/^[^,]{1,10}\s끝,\s*/, '').replace(/^After the [^:]{1,24}:\s*/i, '') || full;
}
/** Card / detail title: 정거장 종류로 지은 패키지 이름('노래방 패키지', course-name.js). 이름이 없는 예전 패키지는 엔진 제목. */
export function shortTitle(p) {
  return courseName(p) || rawTitle(p);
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
  const noTrain = p.home_choice && p.home_choice.mode !== 'transit'; // 택시·자차로 고른 귀가는 막차 표시 없음
  if (!noTrain && hp && hp.last_train && /^\d{1,2}:\d{2}$/.test(hp.last_train)) {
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
  const res = await wave(() => api.post('/api/plan', req), 'plan', HOLD);
  const packages = (res && res.packages) || [];
  setState({ request: res.request || req, packages, gender, form: { ...(st.form || {}), gender } });
  return packages;
}

const KIND_KO = { dessert: '디저트', cafe: '카페', bar: '주점', pub: '주점', restaurant: '식당', food: '식당', bakery: '빵집', ...ACT_KO };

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
      text = tt(`${round}차 ${actWord(s) || KIND_KO[s.poi_kind] || ''} ${hm(s.arrive)}`.replace(/\s+/g, ' '), `#${round} ${hm(s.arrive)}`);
      tone = 'blue';
    }
    const m = chip(map, [s.lat, s.lng], text, { tone, side: i === 0 ? 'b' : (i % 2 ? 'r' : 'l') });
    if (m) { map.removeLayer(m); layer.addLayer(m); }
  });
  const b = drawn.localBounds;
  if (b && b.isValid()) frame(map, [b.getSouthWest(), b.getNorthEast()], { top: 112, under: 64, side: 40 });
  void L;
}

/** 시각 문자열 -> 밀리초(없으면 NaN). */
const msOf = (x) => (x ? new Date(x).getTime() : NaN);
const shopsOf = (p) => (p.stops || []).filter((s) => s.kind !== 'home');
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
  // 아끼는 돈 = 정가 − 결제가(서비스 이용료가 들어간 순절약, #521). priceHTML save 와 같은 값이다.
  const save = list != null ? list - pay : null;
  const good = list != null && save != null && save > 0 && list > pay;
  return { pay, list: good ? list : null, save: good ? save : null };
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
    const btn = e.currentTarget; // await 뒤에는 currentTarget이 null이라 먼저 잡아 둔다
    btn.disabled = true;
    try { await onApply(next); closeSheet('party'); } catch (err) { btn.disabled = false; errorBlock(dlg.querySelector('[data-role="err"]'), err, () => btn.click()); }
  });
}

/** 지도에 겹쳐 그린 세 코스: 고른 코스만 파랑, 나머지는 회색(확인 16 A 2차). */
const MUTE = { on: '#1f5bff', off: '#b0b8c1' };
export async function render(root) {
  const st = getState();
  let sel = Math.max(0, Number(st.pick) || 0);
  let open = false; // 폰: 반쯤 펼침(false) ↔ 다 펼침(true). 넓은 화면은 CSS가 항상 펼쳐 보인다.
  const said = stepSummary(st.request) || (st.text ? `“${st.text}”` : '');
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
  // 폰: 시트가 지도 아래 24px 를 덮고 그 위에 출처 표기가 있어, 이름표는 지도 아래 56px 안에 두지 않는다(확인 25 B 후속).
  const sheetGap = () => (wide() ? 30 : 56);
  let farGap = 0; // 집이 먼 날 지도 아래 '집 27km · 전체 보기' 단추 자리
  const pad = () => { const q = wide() ? { top: 72, under: 72, side: 72, maxZoom: 17 } : open ? { top: 40, under: 64, side: 40, maxZoom: 17 } : { top: 56, under: 88, side: 48, maxZoom: 17 }; q.under += farGap; return q; };

  let mapRoutes = [];
  const choices = { ...(st.homePick || {}) }; // 코스 id → 고른 귀가 선택지 번호(이 세션의 계획 상태)
  let homeLayer = null;
  let homeMarks = null;
  const relayout = () => { if (labels) labels.layout(); if (tags) tags.layout(); };
  /** 고른 코스의 이름표(확인 25 B · 348:1925): 출발 · 공연장, 가게 "이름 · 종류"(누르면 가게 시트), 첫 승차역 "혜화역 · 막차 00:49". */
  function mountLabels(shown) {
    if (labels) labels.remove();
    const cur = shown[sel];
    const items = [
      ...shopsOf(cur).slice(1).map((s, i) => ({ order: s.order, no: i + 1, name: stopName(s), kind: stopKind(s), lat: s.lat, lng: s.lng })),
      // 출발 이름표는 routes-map.js(drawRoutes)가 그린다
      // 첫 승차역 이름표도 routes-map.js(drawRoutes)가 그린다
    ];
    labels = placeLabels(map, items, { onPick: (order) => openPlaceSheet(order), pins: (mapRoutes[sel] || { pins: [] }).pins, bottom: sheetGap() });
    labels.setActive(placeAt);
  }
  let homeArrows = null;
  let homeTags = [];
  /** 귀가 이름표가 지도 오른쪽(확대 단추 자리)을 넘으면 핀 왼쪽으로 돌린다. */
  const sideTags = () => {
    if (!map) return;
    const W = map.getSize().x;
    homeTags.forEach(({ ll, m }) => { const el = m.getElement() && m.getElement().firstElementChild; if (!el) return; const c = map.latLngToContainerPoint(ll); el.classList.toggle('is-left', c.x + 20 + el.offsetWidth > W - 60); });
  };
  /** 집 좌표: 요청의 home, 없으면 귀가 구간 끝. */
  function homeLL(cur) {
    const h = (getState().request || {}).home;
    if (h && isNum(h.lat) && isNum(h.lng)) return [h.lat, h.lng];
    const hp = cur && cur.home_plan;
    const g = hp && hp.last_mile && Array.isArray(hp.last_mile.geometry) ? hp.last_mile.geometry : null;
    return g && g.length ? g[g.length - 1] : null;
  }
  /** 고른 귀가 선택지의 선 조각들: [{ path, mode, color }]. 택시는 길 모양이 없으면 타는 곳 → 집 곧은 선(실선, 설명 글에만 '대략'). */
  function homeLines(cur) {
    const hmap = cur ? homeMapOf(cur, choices[cur.id]) : null;
    if (!hmap) return { hmap: null, lines: [], home: null };
    const home = homeLL(cur);
    const lines = [];
    const secs = hmap.sections;
    const lastShop = shopsOf(cur).filter((x) => isNum(x.lat)).pop();
    secs.forEach((sec, i) => {
      let path = Array.isArray(sec.path) && sec.path.length >= 2 ? sec.path : null;
      // 택시: 서버가 붙인 차 길(home_options[i].path, feat/taxi-path · kakao_navi/estimate)이 있으면 그 길, 없으면 타는 곳 → 집 곧은 실선
      const okPath = (x) => Array.isArray(x) && x.length >= 2 && x.every((q) => Array.isArray(q) && isNum(q[0]) && isNum(q[1]));
      if (!path && sec.mode === 'taxi' && hmap.option && okPath(hmap.option.path)) path = hmap.option.path;
      // 길 좌표가 없는 택시·자차는 선을 긋지 않는다(곧은 가짜 선 금지, 사장님 12-18). 집 핀만 남는다.
      // 서버 도보 구간(첫 걸음·환승)에는 좌표가 없다. 앞뒤 구간의 끝점(첫 걸음은 마지막 가게)을 이어 그린다. 마지막 걸음은 아래에서 집까지 잇는다.
      if (!path && sec.mode === 'walk' && i < secs.length - 1) {
        const prev = secs[i - 1];
        const next = secs[i + 1];
        const a = i === 0 ? (lastShop ? [lastShop.lat, lastShop.lng] : null) : prev && Array.isArray(prev.path) && prev.path.length >= 2 ? prev.path[prev.path.length - 1] : null;
        const z = next && Array.isArray(next.path) && next.path.length >= 2 ? next.path[0] : null;
        if (a && z) { lines.push({ path: [a, z], mode: 'walk', color: '#1F5BFF', weight: 5, follow: true }); return; }
      }
      if (!path) return;
      const walk = sec.mode === 'walk';
      lines.push({ path, mode: sec.mode, color: walk ? '#1F5BFF' : sec.mode === 'taxi' || sec.mode === 'car' ? '#111827' : lineColor(sec), weight: walk ? 5 : 6.5 });
    });
    // 대중교통은 마지막 정류장 → 집 걷기를 잇는다
    const last = lines[lines.length - 1];
    if (last && last.mode !== 'taxi' && last.mode !== 'car' && home) {
      const end = last.path[last.path.length - 1];
      if (Math.hypot(end[0] - home[0], (end[1] - home[1]) * 0.8) > 0.0003) lines.push({ path: [end, home], mode: 'walk', color: '#1F5BFF', weight: 5 });
    }
    return { hmap, lines, home };
  }
  /** 집까지 직선거리(km)가 15km 넘으면 틀에 넣지 않는다(코스가 한 점으로 줄어든다). */
  const FAR_KM = 15;
  const kmTo = (a, b) => Math.hypot((a[0] - b[0]) * 111, (a[1] - b[1]) * 88.2);
  function homeFramePts(cur) {
    const { lines, home } = homeLines(cur);
    const pts = lines.flatMap((l) => l.path);
    if (home) pts.push(home);
    const o = shopsOf(cur)[0];
    const far = !!(o && isNum(o.lat) && home && kmTo([o.lat, o.lng], home) > FAR_KM);
    farGap = far ? 52 : 0;
    if (!pts.length || far) return [];
    return pts;
  }
  /** 고른 코스의 귀가 구간(고른 선택지): 지하철·버스는 노선 색, 걷기 파랑, 택시 #111827 실선(흰 테두리), 진행 방향 쉐브론, 첫 승차역 이름표, 집 핀 "집 · 23:56 도착". */
  function drawHomeLeg(cur) {
    if (homeLayer) { homeLayer.remove(); homeLayer = null; }
    if (homeMarks) { homeMarks.stop(); homeMarks = null; }
    if (homeArrows) { homeArrows.remove(); homeArrows = null; }
    const L = window.L;
    if (!map || !cur) return;
    const { hmap, lines, home } = homeLines(cur);
    if (!hmap) return;
    homeLayer = L.layerGroup().addTo(map);
    // 점선 없음(사장님 규칙 12-18)
    lines.forEach((l) => {
      const style = { interactive: false, lineCap: 'round', lineJoin: 'round' };
      const polys = [
        L.polyline(l.path, { ...style, color: '#fff', weight: l.weight + 4, opacity: 0.95 }).addTo(homeLayer),
        L.polyline(l.path, { ...style, color: l.color, weight: l.weight, opacity: 1 }).addTo(homeLayer),
      ];
      if (!l.follow) return;
      // 서버 도보 구간은 좌표가 없어 앞뒤 끝점을 곧게 이었다. 길 따라 받으면 그 길로 옮긴다(move-transit.js drawHome 과 같은 규칙).
      const [a, z] = [l.path[0], l.path[l.path.length - 1]];
      const m = Math.hypot(a[0] - z[0], (a[1] - z[1]) * 0.8) * 111000;
      if (m < 60 || m > 5500) return; // 60m 안(역 안 환승)은 따라갈 길이 없고, 5.5km 넘는 도보는 서버가 길을 찾지 않는다
      const layer = homeLayer;
      const ar = { lat: a[0], lng: a[1] };
      const zr = { lat: z[0], lng: z[1] };
      const apply = (r) => { if (goodRoute(r) && homeLayer === layer) { polys.forEach((x) => x.setLatLngs(r.line)); l.path = r.line; } };
      api.route('auto', ar, zr, 'walk').then((r) => {
        if (goodRoute(r)) { apply(r); return; }
        api.routeRetry('auto', ar, zr, 'walk', { alive: () => homeLayer === layer }).then(apply);
      });
    });
    const avoid = shopsOf(cur).filter((s) => isNum(s.lat)).map((s) => [s.lat, s.lng]);
    homeArrows = routeArrows(map, () => lines.map((l) => ({ pts: l.path, gap: 120 })), { avoid: () => avoid });
    const taxi = hmap.sections.some((x) => x.mode === 'taxi' || x.mode === 'car'); // 택시·자차는 막차 이름표·갈아타는 표지가 없다
    if (!taxi) homeMarks = addMarks(L, map, homeLayer, sectionMarks(hmap.sections, { home: false }), { avoid });
    const tag = (ll, html, cls = '') => homeTags.push({ ll, m: L.marker(ll, { icon: L.divIcon({ className: 'rend-wrap', iconSize: [0, 0], html: `<span class="rlbl cb-hl${cls}">${html}</span>` }), interactive: false, keyboard: false, zIndexOffset: 1200 }).addTo(homeLayer) });
    homeTags = [];
    if (!taxi && hmap.label) tag(hmap.label.ll, `<span class="rlbl-i">${ICON.train}</span>${esc(hmap.label.name)} · ${esc(hmap.label.sub)}`, ' is-stn');
    if (home) {
      const at = hmap.option && hmap.option.arrive_at ? hm(hmap.option.arrive_at) : '';
      L.marker(home, { icon: L.divIcon({ className: 'rend-wrap', iconSize: [0, 0], html: `<span class="cb-home-pin">${ICON.home}</span>` }), interactive: false, keyboard: false, zIndexOffset: 1100 }).addTo(homeLayer);
      tag(home, esc(at ? tt(`집 · ${at} 도착`, `Home · ${at}`) : tt('집', 'Home')), ' is-home');
    }
    // 집이 15km 넘게 멀면 틀은 코스에 두고, 지도 위 글 단추로 집까지 한 번에 보여 준다
    const o0 = shopsOf(cur)[0];
    if (home && o0 && isNum(o0.lat) && kmTo([o0.lat, o0.lng], home) > FAR_KM) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'cb-far';
      b.style.bottom = `${sheetGap() + 8}px`;
      b.textContent = tt(`집 ${Math.round(kmTo([o0.lat, o0.lng], home))}km · 전체 보기`, `Home ${Math.round(kmTo([o0.lat, o0.lng], home))} km · show all`);
      b.addEventListener('click', () => frame(map, [...lines.flatMap((l) => l.path), home, ...avoid], pad()));
      L.DomEvent.disableClickPropagation(b);
      map.getContainer().appendChild(b);
      homeLayer.on('remove', () => b.remove());
    }
    sideTags();
    if (!map.__cbSide) { map.__cbSide = true; map.on('moveend zoomend', sideTags); }
  }
  /** 세 코스를 한 지도에: 고른 코스는 파랑 굵게, 나머지는 회색 가늘게(번호 꼬리표만). */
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
    // 틀은 고른 코스에 맞춘다(확인 25 B): 세 코스를 다 넣으면 가게가 한 점으로 뭉친다. 다른 코스는 가장자리로 지나가도 된다.
    frame(map, [...(o ? [[o.lat, o.lng]] : []), ...pointsOf([routes[sel]]), ...homeFramePts(shown[sel])], pad());
    drawHomeLeg(shown[sel]);
    ctl = drawRoutes(map, routes, { selected: sel, bubbles: false, mute: MUTE, showEnds: false, bottom: sheetGap() });
    mapRoutes = routes;
    mountLabels(shown);
    tags = routeTags(map, routes, shown.map(() => ''), { selected: sel, onPick: (i) => pickIndex(i), avoid: () => (labels ? labels.rects() : []), bottom: sheetGap() });
    refit = () => { map.invalidateSize(); const r = mapRoutes[sel] || routes[0]; const oo = r.origin || o; frame(map, [...(oo ? [[oo.lat, oo.lng]] : []), ...pointsOf([r]), ...homeFramePts((getState().packages || [])[sel])], pad()); relayout(); };
    refit();
    const my = ++mapSeq;
    Promise.all(routes.map((r) => refineLegs(r, () => { if (my === mapSeq) { ctl.sync(r); relayout(); } }, { alive: () => my === mapSeq }))).then(() => { if (my === mapSeq) { routes.forEach((r) => ctl.sync(r)); refit(); } });
  }
  /** 귀가 선택지를 바꾼다: 타임라인·위 한 줄·코스 고르기 시각·지도 귀가 구간을 다시 그린다. */
  function pickHome(i) {
    const shown = (getState().packages || []).slice(0, 3);
    const cur = shown[sel];
    if (!cur || i === pickedIndex(cur, choices[cur.id])) return;
    choices[cur.id] = i;
    setState({ homePick: { ...choices } });
    const y = window.scrollY;
    draw(getState().packages);
    drawHomeLeg(cur);
    mountLabels(shown);
    refit();
    window.scrollTo(0, y);
    body.querySelector(`[data-home="${i}"]`)?.focus({ preventScroll: true });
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
    drawHomeLeg(getState().packages[sel]);
    mountLabels(getState().packages.slice(0, 3));
    if (tags) tags.select(sel);
    refit();
    upgradeSel();
    window.scrollTo(0, y);
    if (focus) body.querySelector('.cb-sw-b.on')?.focus({ preventScroll: true });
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
      // 탭이 아니라 흐름의 한 단계라서, 계획 없이 열면(딥링크) 자동으로 만들지 않고, 홈으로 가는 단추만 둔다
      scr.classList.add('is-empty');
      body.innerHTML = planEmptyHTML();
      fillPlanSoon(body);
      return;
    }
    if (sel >= packages.length) sel = 0;
    const req = getState().request || {};
    const party = Math.max(1, Number(req.party_size) || 1);
    const ages = agesOf(req);
    const shown = packages.slice(0, 3);
    if (sel >= shown.length) sel = 0;
    const cur0 = shown[sel];
    const cur = withHomePick(cur0, choices[cur0.id] != null ? choices[cur0.id] : null); // 고른 귀가로 결제·집 도착(코스 시트 = 예약과 같은 값)
    const placeStop = placeAt != null ? shopsOf(cur).slice(1).find((x) => x.order === placeAt) : null;
    if (!placeStop) placeAt = null;
    const pr = priceOf(cur, party);
    scr.classList.toggle('is-open', open);
    scr.classList.toggle('has-place', !!placeStop);
    body.innerHTML = `
      <button type="button" class="ps-grab-btn" data-role="grab" aria-expanded="${open}" aria-controls="pk-detail" aria-label="${esc(open ? tt('접기', 'Collapse') : tt('자세히 보기', 'Show details'))}"><span class="ps-grab"></span></button>
      <h1 class="ps-h cb-title" tabindex="-1" data-role="h1">${esc(tt('코스 고르기', 'Choose a route'))}</h1>
      <p class="pk-sum">${esc(stepSummary(req))}</p>
      ${placeStop ? placeSheetHTML(cur, placeStop, sel, party) : ''}
      <div class="cb-top">
        ${courseName(cur) ? `<h2 class="cb-h cb-name">${esc(shortTitle(cur))}</h2>` : ''}
        ${routeLineHTML(cur, choices[cur.id])}
        ${switcherHTML(shown, sel, choices)}
      </div>
      <div id="pk-panel" class="ps-panel cb" role="${shown.length > 1 ? 'tabpanel' : 'group'}" aria-labelledby="pk-tab-${sel}">
        ${soldOutHTML(cur, { short: true })}
        <div class="cb-half">
          ${timelineHTML(cur, choices[cur.id], { compact: true })}
          ${priceSummaryHTML(pr)}
        </div>
        <div class="ps-detail cb-detail" id="pk-detail">
          ${homeChooserHTML(cur, choices[cur.id])}${partnerPickHTML(homeOptions(cur), pickedIndex(cur, choices[cur.id]))}
          <section class="cb-sec" aria-labelledby="cb-tl-h"><h2 class="cb-h" id="cb-tl-h">${esc(tt('일정', 'Schedule'))}</h2>${timelineHTML(cur, choices[cur.id])}</section>
          <div class="cb-rule"></div>
          <div class="cb-paysec">${payListHTML(cur, pr, (n) => eachOf(cur, n, party), choices[cur.id])}</div>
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
    const opts = body.querySelectorAll('[data-home]');
    opts.forEach((btn) => {
      btn.addEventListener('click', () => pickHome(Number(btn.dataset.home)));
      btn.addEventListener('keydown', (e) => {
        const d = e.key === 'ArrowDown' || e.key === 'ArrowRight' ? 1 : e.key === 'ArrowUp' || e.key === 'ArrowLeft' ? -1 : 0;
        if (!d) return;
        e.preventDefault();
        pickHome((Number(btn.dataset.home) + d + opts.length) % opts.length);
      });
    });
    body.querySelectorAll('.cb-r[data-place]').forEach((li) => li.addEventListener('click', () => openPlaceSheet(Number(li.dataset.place))));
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
      const res = await wave(() => api.post('/api/plan', req), 'plan', HOLD);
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
    const res = await wave(() => api.post('/api/plan', req), 'plan', HOLD);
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

  /** 고른 코스의 귀가 구간이 자체 계산(직선)이면 서버가 카카오 실제 경로로 올려 주고, 그 코스만 다시 그린다. */
  function upgradeSel() {
    const cur = (getState().packages || [])[sel];
    if (!cur) return;
    upgradeHome(cur).then((np) => {
      if (!np || !root.isConnected) return;
      const list = (getState().packages || []).map((p) => (p.id === np.id ? np : p));
      setState({ packages: list });
      const shown = list.slice(0, 3);
      if (!shown[sel] || shown[sel].id !== np.id) return;
      const y = window.scrollY;
      draw(list);
      drawHomeLeg(shown[sel]);
      mountLabels(shown);
      refit();
      window.scrollTo(0, y);
    });
  }
  if (st.packages && st.packages.length) {
    draw(st.packages);
    drawMap(st.packages);
    upgradeSel();
  } else {
    draw([]);
  }
  return () => { window.removeEventListener('nchalo:taste', onTaste); mapSeq += 1; closeSheet(); closeSheet('party'); if (homeArrows) { homeArrows.remove(); homeArrows = null; } if (ctl) { ctl.remove(); ctl = null; } if (map) { map.stop(); map.remove(); } };
}
