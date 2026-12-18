// AI 대화 답 속 일정(Figma 확인 13 · B안 2차 "숫자 먼저, 글은 짧게").
//  B2차-1 285:206 답 카드: 지도 + 결론 한 줄 + 큰 숫자 셋 + 들르는 곳(번호 · 이름 · 시각) + 자료 · 길 단계 보기 → 이 코스로 정하기
//  B2차-2 286:15 / 286:130 장소 시트: 위 지도 + 개요·메뉴 탭(줄은 "아이콘 · 이름 · 값(오른쪽)")
//  B2차-4 288:19 길 단계: 막차 여유 한 줄 + 숫자 셋 + 수단 막대 + 시각 목록. PC 288:415 는 오른쪽 패널
// 서버가 준 패키지 값만 쓴다. 사진·별점·리뷰 수·영업시간은 서버에 없으니 그리지 않는다(없는 칸은 줄째 뺀다).
import { homeModesHTML, bindHomeModes } from '../home-modes.js';
import { tt } from '../i18n.js';
import { esc, hm, won, fmtDur, priceHTML, discountPct } from '../format.js';
import { ICON, homePlan, openSheet, closeSheet, toast } from '../ui.js';
import { createMap, fit } from '../map.js';
import { routeOf, drawRoutes, pointsOf, perPerson, listPerPerson } from '../routes-map.js';
import { ACT_WORD } from '../activity-kinds.js';
import { courseName } from '../course-name.js';

const svg = (d) => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${d}</svg>`;
const IC = {
  ...ICON,
  share: svg('<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5"/><path d="M5 13v6h14v-6"/>'),
  copy: svg('<rect x="8" y="8" width="11.5" height="11.5" rx="2"/><path d="M15.5 8V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2"/>'),
  map: svg('<path d="M9 5 4 7v12l5-2 6 2 5-2V5l-5 2z"/><path d="M9 5v12M15 7v12"/>'),
  nav: svg('<path d="M12 3.5 19 20l-7-3.5L5 20z"/>'),
  dot: svg('<circle cx="12" cy="12" r="6"/>'),
  doc: svg('<path d="M6.5 3.5h7l4 4v13h-11z"/><path d="M13.5 3.5v4h4"/>'),
};
const MODE_IC = { walk: 'walk', bike: 'bike', run: 'run', subway: 'train', bus: 'bus', taxi: 'car', taxi_share: 'car', car: 'car' };
const MODE_KO = { walk: ['걷기', 'Walk'], bike: ['따릉이', 'Bike'], run: ['달리기', 'Run'], subway: ['지하철', 'Subway'], bus: ['버스', 'Bus'], taxi: ['택시', 'Taxi'], taxi_share: ['동승 택시', 'Shared taxi'], car: ['차', 'Car'] };
const LINE_COLOR = { 1: '#0052a4', 2: '#00a84d', 3: '#ef7c1c', 4: '#00a5de', 5: '#996cac', 6: '#cd7c2f', 7: '#747f00', 8: '#e6186c', 9: '#bdb092' };
const KIND_KO = { restaurant: ['식당', 'Restaurant'], food: ['식당', 'Restaurant'], bar: ['술집', 'Bar'], pub: ['술집', 'Pub'], izakaya: ['이자카야', 'Izakaya'], cafe: ['카페', 'Cafe'], dessert: ['디저트', 'Dessert'], bakery: ['빵집', 'Bakery'], ...ACT_WORD };

const noVirtual = (s) => String(s ?? '').replace(/\s*[(（]가상[)）]/g, '').replace(/가상\s*/g, '');
const isNum = (n) => typeof n === 'number' && Number.isFinite(n);
const isHttp = (u) => typeof u === 'string' && /^https?:\/\//i.test(u) && u.length <= 500;
const minOf = (n) => Math.max(1, Math.round(n));
const dist = (k) => (!isNum(k) || k <= 0 ? '' : k < 1 ? `${Math.round(k * 1000 / 10) * 10}m` : `${(Math.round(k * 10) / 10).toString()}km`);
const span = (m) => fmtDur(m);
const diffMin = (a, b) => { const x = Date.parse(a); const y = Date.parse(b); return Number.isFinite(x) && Number.isFinite(y) ? Math.round((x - y) / 60000) : null; };
const addMin = (iso, m) => { const x = Date.parse(iso); return Number.isFinite(x) && isNum(m) ? new Date(x + m * 60000).toISOString() : null; };
const lineColor = (line) => { const d = String(line || '').match(/\d/); return (d && LINE_COLOR[d[0]]) || '#1f5bff'; };
const modeName = (m) => { const k = MODE_KO[m]; return k ? tt(k[0], k[1]) : tt('이동', 'Move'); };
const ico = (name) => IC[name] || '';

// ------------------------------------------------------------------ 패키지 읽기
const stopsOf = (pkg) => (Array.isArray(pkg && pkg.stops) ? pkg.stops : []);
const legsOf = (pkg) => (Array.isArray(pkg && pkg.legs) ? pkg.legs : []);
const legTo = (pkg, order) => legsOf(pkg).find((l) => l && l.to === order) || null;
const legFrom = (pkg, order) => legsOf(pkg).find((l) => l && l.from === order) || null;
/** 들르는 곳: 출발점(공연장·출발지)과 집을 뺀 정류장. */
const visitsOf = (pkg) => stopsOf(pkg).slice(1).filter((s) => s && s.kind !== 'home' && s.name);
const placeName = (s) => noVirtual(s.name || s.name_ko || '');
// 카카오 분류("제과,베이커리", "캔툰")는 그대로 쓰지 않고 짧은 말 하나로 바꾼다. 못 바꾸면 비운다.
const KIND_WORDS = [[/베이커리|제과|빵/, 'bakery'], [/디저트|케이크|아이스크림|빙수|도넛|마카롱|떡/, 'dessert'], [/카페|커피|다방|찻집|차전문/, 'cafe'],
  [/이자카야|일본식주점/, 'izakaya'], [/호프|주점|술집|포차|칵테일|와인|맥주|펍|bar|바$/i, 'bar'], [/음식점|식당|한식|중식|일식|양식|분식|치킨|고기|구이|국밥|면|찌개|뷔페|샤브|족발|해물|피자|버거/, 'restaurant']];
const kindOf = (s) => {
  const rp = s.real_place || {};
  const name = placeName(s);
  const word = (key) => { const k = KIND_KO[key]; return k ? tt(k[0], k[1]) : ''; };
  const raw = noVirtual([s.biz, rp.category].filter(Boolean).join(' '));
  const hit = KIND_WORDS.find(([re]) => re.test(raw));
  const out = (hit && word(hit[1])) || word(s.poi_kind) || '';
  return out && !name.includes(out) ? out : '';
};
const priceOf = (s) => (s.item && isNum(s.item.package) ? s.item.package : null);
const dwellOf = (s) => (isNum(s.dwell_min) && s.dwell_min > 0 ? minOf(s.dwell_min) : null);

/** 이동 한 구간 → "걷기 8분 · 550m". */
function legText(leg) {
  if (!leg) return '';
  const parts = [`${modeName(leg.mode)} ${fmtDur(minOf(leg.minutes || 0))}`, dist(leg.distance_km)].filter(Boolean);
  return parts.join(' · ');
}

/** 집 가는 길: 탈 역·노선·막차 여유. 지하철이 아니면 homePlan 한 줄. */
function homeRide(pkg) {
  const home = stopsOf(pkg).find((s) => s && s.kind === 'home') || null;
  const hp = (pkg && (pkg.home_plan || (pkg.ride_home && pkg.ride_home.home_plan))) || null;
  const leg = home ? legTo(pkg, home.order) : null;
  const prev = leg ? stopsOf(pkg).find((s) => s.order === leg.from) : null;
  const segs = leg && Array.isArray(leg.segments) ? leg.segments : [];
  const sub = segs.find((s) => s && s.mode === 'subway') || null;
  const out = { home, hp, leg, prev, segs, sub, station: null, line: null, board: null, margin: null, marginAt: null, last: null };
  if (hp && hp.mode === 'subway' && !pkg.after_last_train) {
    out.station = hp.station || (sub && sub.from) || (leg && leg.station) || null;
    out.line = sub && sub.line ? sub.line : (hp.detail && Array.isArray(hp.detail.lines) && hp.detail.lines[0] ? tt(`${hp.detail.lines[0]}호선`, `Line ${hp.detail.lines[0]}`) : null);
    const walk = isNum(hp.walk_min) ? hp.walk_min : (leg && isNum(leg.walk_min) ? leg.walk_min : null);
    out.board = prev && prev.depart && walk != null ? addMin(prev.depart, walk) : null;
    const b = hp.binding;
    if (b && b.last_train_iso && b.board_at) { // 가장 빠듯한 막차(갈아타는 역일 수 있다)
      out.margin = diffMin(b.last_train_iso, b.board_at);
      out.marginAt = b.station && b.station !== out.station ? { station: b.station, line: b.line, last: b.last_train } : null;
    } else if (hp.detail && hp.detail.last_train_iso && out.board) {
      out.margin = diffMin(hp.detail.last_train_iso, out.board);
    }
    if (!(out.margin > 0)) out.margin = null;
    out.last = hp.last_train || null;
  }
  return out;
}

function lastTrainLine(r) {
  if (r.margin == null) return '';
  if (r.marginAt) return tt(`${r.marginAt.station}역 갈아타는 막차 ${r.marginAt.last}보다 ${span(r.margin)} 일찍`, `${span(r.margin)} before the last connection at ${r.marginAt.station} (${r.marginAt.last})`);
  return r.last ? tt(`막차 ${r.last}보다 ${span(r.margin)} 일찍`, `${span(r.margin)} before the last train (${r.last})`) : '';
}

const homeLabel = (r) => (r.home ? noVirtual(r.home.name || '') : '');
const partyOf = (pkg, party) => (isNum(party) && party > 0 ? party : (pkg && isNum(pkg.party_size) ? pkg.party_size : 2));
const minText = (m) => fmtDur(m);
const lineNo = (line) => String(line || '').replace(/\D/g, '') || 'M';

/** 결론 한 줄(B2차: 첫 줄이 답). */
function headline(pkg, r) {
  if (r.margin != null && r.last) return tt(`막차 ${r.last} 전에 끝나요`, `Done before the last train at ${r.last}`);
  if (r.home && r.home.arrive) return tt(`${homeLabel(r)} ${hm(r.home.arrive)} 도착`, `Home in ${homeLabel(r)} by ${hm(r.home.arrive)}`);
  return courseName(pkg) || noVirtual(pkg.title || '');
}

/** 큰 숫자 한 줄(블록마다 숫자). cells = [[라벨, 값, 강조 클래스]]. */
function statsRow(cells) {
  const c = cells.filter((x) => x && x[1]);
  if (!c.length) return '';
  return `<dl class="ci-stats">${c.map(([k, v, cls]) => `<div><dt>${esc(k)}</dt><dd class="num ${cls || ''}">${esc(v)}</dd></div>`).join('')}</dl>`;
}

/** 1인 정가보다 싸면 그 줄(priceHTML), 아니면 ''. 서버가 준 정가·결제가만 쓴다. */
function dealLine(pkg, party) {
  const pp = perPerson(pkg, party);
  const list = listPerPerson(pkg, party);
  return pp != null && list != null && list > pp ? `<p class="ci-price">${priceHTML({ list, pay: pp, per: tt('1인', 'each'), save: true })}</p>` : '';
}

function mainStats(pkg, r, party) {
  const pp = perPerson(pkg, party);
  const deal = dealLine(pkg, party);
  return statsRow([
    r.home && r.home.arrive ? [tt(`${homeLabel(r)} 도착`, 'Home by'), hm(r.home.arrive)] : null,
    pp != null && !deal ? [tt('1인', 'Per person'), won(pp)] : null,
    r.margin != null ? [tt('막차 여유', 'Last train'), span(r.margin), 'is-accent'] : null,
  ]) + deal;
}

function walkLine(leg) {
  if (!leg) return '';
  const m = minOf(leg.minutes || 0);
  const t = leg.mode === 'walk' ? tt(`걸어서 ${fmtDur(m)}`, `${fmtDur(m)} walk`) : tt(`${modeName(leg.mode)} ${fmtDur(m)}`, `${modeName(leg.mode)} ${fmtDur(m)}`);
  return `<li class="ci-leg">${ico(MODE_IC[leg.mode] || 'walk')}<span>${esc(t)}</span></li>`;
}

/** 가게 하나의 정가→결제가(할인이 있을 때만). */
const stopDeal = (s) => (s.item && isNum(s.item.list) && isNum(s.item.package) && s.item.list > s.item.package
  ? `<span class="ci-stop-pr">${priceHTML({ list: s.item.list, pay: s.item.package, off: false })}</span>` : '');

/** 답 카드(B2차-1 285:206): 지도 + 결론 + 숫자 셋 + 들르는 곳 + 자료 · 길 단계 보기. i = 대화 속 메시지 번호. */
export function itinHTML(pkg, i, { more = '', party = null, sources = 0 } = {}) {
  const visits = visitsOf(pkg);
  if (!pkg || !visits.length) return '';
  const r = homeRide(pkg);
  const pt = partyOf(pkg, party);
  const rows = [];
  visits.forEach((s, k) => {
    if (k > 0) rows.push(walkLine(legTo(pkg, s.order)));
    const kind = kindOf(s);
    rows.push(`<li class="ci-stop"><button type="button" class="ci-stop-b" data-itin-place="${i}:${s.order}" aria-haspopup="dialog">
      <span class="ci-n num" aria-hidden="true">${k + 1}</span>
      <span class="ci-name">${esc(placeName(s))}${kind ? `<span class="ci-kind">${esc(kind)}</span>` : ''}</span>
      <b class="ci-time num">${esc(hm(s.arrive))}</b>${stopDeal(s)}</button></li>`);
  });
  if (r.station) {
    const dir = r.hp && r.hp.direction ? tt(`${r.hp.direction} 방면`, `towards ${r.hp.direction}`) : (r.line || '');
    rows.push(`<li class="ci-stop is-station"><div class="ci-stop-b">
      <span class="ci-n num" style="background:${lineColor(r.line)}" aria-hidden="true">${esc(lineNo(r.line))}</span>
      <span class="ci-name">${esc(tt(`${r.station}역${r.last ? ' 막차' : ''}`, `${r.station} Stn`))}${dir ? `<span class="ci-kind">${esc(dir)}</span>` : ''}</span>
      <b class="ci-time num is-plain">${esc(r.last || (r.board ? hm(r.board) : ''))}</b></div></li>`);
  } else {
    const h = homePlan(pkg);
    if (h) rows.push(`<li class="ci-leg is-home${h.warn ? ' is-warn' : ''}">${ico(h.icon || 'home')}<span>${esc(h.v)}</span></li>`);
  }
  return `<section class="ci" aria-label="${esc(tt('오늘 밤 일정', 'Tonight’s plan'))}">
    <div class="ci-card">
      <div class="ci-cmap" data-itin-map="${i}" aria-hidden="true"></div>
      <div class="ci-cin">
        <h3 class="ci-h">${esc(headline(pkg, r))}</h3>
        ${mainStats(pkg, r, pt)}
        <ol class="ci-list">${rows.join('')}</ol>
        <div class="ci-sum">${sources > 0 ? `<span class="ci-src-n">${ico('doc')}${esc(tt(`자료 ${sources}곳`, `${sources} sources`))}</span>` : '<span></span>'}
          <button type="button" class="ci-more" data-itin-route="${i}" aria-haspopup="dialog">${esc(tt('길 단계 보기', 'Route steps'))}${ico('chevR')}</button></div>
        ${homeModesHTML(pkg, { open: false })}
      </div>
    </div>
    <a class="ci-go" href="#/package/${encodeURIComponent(pkg.id)}" data-open="${esc(pkg.id)}" data-msg="${i}">${esc(tt('이 코스로 정하기', 'Choose this plan'))}</a>
    ${more}
  </section>`;
}

// ------------------------------------------------------------------ 지도(카드 · 시트 공용). 선은 routes-map 이 그린다
function drawMiniMap(el, pkg) {
  const route = routeOf(pkg);
  const pts = pointsOf([route]);
  const visits = visitsOf(pkg).filter((s) => isNum(s.lat) && isNum(s.lng));
  if (!window.L || (!pts.length && !visits.length)) { el.remove(); return null; }
  const map = createMap(el, { center: (visits[0] && [visits[0].lat, visits[0].lng]) || pts[0], zoom: 15, interactive: false, label: tt('길 지도', 'Route map') });
  if (!map) { el.remove(); return null; }
  const L = window.L;
  try { drawRoutes(map, [route], { selected: 0, intro: false }); } catch (e) { console.warn('route draw', e); }
  visits.forEach((s, k) => L.marker([s.lat, s.lng], { icon: L.divIcon({ className: 'ci-mk', html: `<span>${k + 1}</span>`, iconSize: [28, 28], iconAnchor: [14, 14] }), interactive: false, keyboard: false, zIndexOffset: 900 }).addTo(map));
  const o = stopsOf(pkg)[0];
  if (o && isNum(o.lat) && isNum(o.lng)) L.marker([o.lat, o.lng], { icon: L.divIcon({ className: 'ci-mk-o', html: `<i></i><b>${esc(placeName(o))}</b>`, iconSize: [16, 16], iconAnchor: [8, 8] }), interactive: false, keyboard: false, zIndexOffset: 880 }).addTo(map);
  const all = [...pts, ...visits.map((s) => [s.lat, s.lng]), ...(o && isNum(o.lat) ? [[o.lat, o.lng]] : [])];
  if (all.length > 1) fit(map, L.latLngBounds(all), { padding: [28, 28], maxZoom: 16 });
  return map;
}

/** 대화 속 답 카드 지도들을 그린다. 그린 지도 목록을 돌려준다(다시 그릴 때 remove). */
export function drawItinMaps(root, pkgOf) {
  const out = [];
  root.querySelectorAll('[data-itin-map]').forEach((el) => {
    const pkg = pkgOf(Number(el.dataset.itinMap));
    const card = el.closest('.ci-cin') ? el.closest('.ci-cin') : el.parentElement && el.parentElement.querySelector('.ci-cin');
    const m = pkg ? drawMiniMap(el, pkg) : (el.remove(), null);
    if (m) out.push(m);
    // 집까지 가는 방법 카드: 고르면 그 부분만 다시 그린다(코스 시트·예약과 같은 state.homePick)
    if (pkg && card) bindHomeModes(card, pkg, () => { const sec = card.querySelector('.hm'); if (sec) sec.outerHTML = homeModesHTML(pkg, { open: false }); });
  });
  return out;
}

function sheetMap(dlg, pkg) {
  dlg.querySelector('.ci-map')?.remove();
  const el = document.createElement('div');
  el.className = 'ci-map';
  dlg.insertBefore(el, dlg.firstChild);
  const map = drawMiniMap(el, pkg);
  if (map) dlg.addEventListener('close', () => { try { map.remove(); } catch (_) { /* gone */ } }, { once: true });
}

/** PC(1024px 이상): 오른쪽 패널이 열려 있는 동안 대화 칸을 왼쪽으로 비켜 둔다(B2차-PC 288:415). */
function dock(dlg) {
  document.body.classList.add('ci-docked');
  if (dlg._ciDock) return;
  dlg._ciDock = true;
  dlg.addEventListener('close', () => document.body.classList.remove('ci-docked'));
}

function roundHead(dlg, extra) {
  const close = dlg.querySelector('.sheet-head [data-close]');
  if (!close) return;
  close.classList.add('ci-round');
  if (extra) close.before(extra);
}

const pickPkg = (pkg, onPick) => { closeSheet('ci', { go: true }); onPick(pkg); };

// ------------------------------------------------------------------ 장소 시트(B2차-2 286:15 개요 · 286:130 메뉴)
function reasonOf(s) {
  const bits = [];
  const it = s.item;
  if (it && isNum(it.list) && isNum(it.package) && it.list > it.package) {
    const rate = discountPct(it.list, it.package);
    bits.push(tt(`정가보다 ${rate}% 싸요`, `${rate}% below list price`));
  }
  const lv = s.congestion && s.congestion.level;
  if (lv) bits.push(tt(`이 시간 혼잡은 ${lv}`, `crowd: ${lv}`));
  return bits.join(', ');
}

/** 줄: 아이콘 · 이름 · 값(오른쪽). */
function infoRow(icon, k, v, cls = '') {
  return v ? `<div class="ci-row ${cls}">${icon ? ico(icon) : ''}<dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>` : '';
}

/** 장소 시트 개요의 가격 줄: 정가보다 싸면 "1인 20% 15,200원 19,000원 3,800원 할인", 아니면 ''. */
function shopDeal(s) {
  const it = s.item;
  return it && isNum(it.list) && isNum(it.package) && it.list > it.package
    ? `<p class="ci-price">${priceHTML({ list: it.list, pay: it.package, per: tt('1인', 'each') })}</p>` : '';
}

function overviewTab(pkg, s) {
  const rp = s.real_place || {};
  const next = legFrom(pkg, s.order);
  const nextStop = next ? stopsOf(pkg).find((x) => x.order === next.to) : null;
  const why = reasonOf(s);
  const rows = [
    shopDeal(s) ? '' : infoRow('coin', tt('1인 가격', 'Per person'), priceOf(s) != null ? won(priceOf(s)) : ''),
    infoRow('group', tt('이 시간 혼잡', 'Crowd'), s.congestion && s.congestion.level),
    infoRow('pin', tt('위치', 'Location'), rp.address || (s.alley_name ? tt(`${noVirtual(s.alley_name)} 골목`, noVirtual(s.alley_name)) : '')),
    infoRow('clock', tt('마무리', 'Wrap up'), s.close_by ? tt(`${s.close_by} 전`, `by ${s.close_by}`) : ''),
    infoRow('chat', tt('전화', 'Phone'), rp.phone || ''),
    infoRow(MODE_IC[next && next.mode] || 'walk', tt('다음 곳까지', 'To next'), next && nextStop && nextStop.kind !== 'home' ? legText(next) : ''),
  ].join('');
  return `${statsRow([
      [tt('도착', 'Arrive'), hm(s.arrive), 'is-accent'],
      priceOf(s) != null && !shopDeal(s) ? [tt('1인', 'Per person'), won(priceOf(s))] : null,
      dwellOf(s) != null ? [tt('머무는 시간', 'Stay'), minText(dwellOf(s))] : null,
    ])}
    ${shopDeal(s)}
    ${why ? `<p class="ci-why"><b>${esc(tt('고른 이유', 'Why'))}</b>${esc(why)}</p>` : ''}
    ${rows ? `<dl class="ci-rows">${rows}</dl>` : ''}`;
}

function menuTab(pkg, s, party) {
  const it = s.item || {};
  if (!it.name) return '';
  const each = isNum(it.package) ? it.package : null;
  const total = each != null ? each * party : null;
  const who = party === 2 ? tt('둘이', 'For two,') : tt(`${party}명이`, `For ${party},`);
  const rp = s.real_place || {};
  const review = isHttp(s.review_url) ? s.review_url : isHttp(rp.place_url) ? rp.place_url : null;
  return `${total != null ? `<h3 class="ci-tab-h">${esc(tt(`${who} ${won(total)}이면 충분해요`, `${who} ${won(total)} is enough`))}</h3>` : ''}
    <p class="ci-sub-h">${esc(tt('AI 추천 주문', 'Suggested order'))}</p>
    <dl class="ci-rows">
      ${infoRow('', `${noVirtual(it.name)}${party > 1 ? ` × ${party}` : ''}`, total != null ? won(total) : tt('가게에서 확인', 'Ask at the shop'))}
      ${isNum(it.list) && each != null && it.list > each ? infoRow('', tt('정가로 사면', 'At list price'), won(it.list * party)) : ''}
      ${total != null ? infoRow('', tt(`합계 · ${party}명`, `Total · ${party}`), won(total), 'is-total') : ''}
    </dl>
    ${review ? `<a class="ci-link" href="${esc(review)}" target="_blank" rel="noopener noreferrer">${esc(tt('카카오맵에서 전체 메뉴 보기', 'Full menu on Kakao Map'))}${ico('chevR')}</a>` : ''}`;
}

/** 가게 하나의 장소 시트. onAlt(말) = 다른 곳, onPick(pkg) = 이 코스로. */
export function openPlace(pkg, order, { onAlt, onPick, party = null } = {}) {
  const s = stopsOf(pkg).find((x) => x.order === order);
  if (!s) return;
  const pt = partyOf(pkg, party);
  const kind = kindOf(s);
  const menu = menuTab(pkg, s, pt);
  const ll = isNum(s.lat) && isNum(s.lng) ? `${encodeURIComponent(placeName(s))},${s.lat},${s.lng}` : null;
  const tabs = [['ov', tt('개요', 'Overview'), overviewTab(pkg, s)], menu ? ['mn', tt('메뉴', 'Menu'), menu] : null].filter(Boolean);
  const dlg = openSheet({
    key: 'ci', title: placeName(s), sub: [kind, s.alley_name ? noVirtual(s.alley_name) : ''].filter(Boolean).join(' · '),
    body: `<div class="ci-tabs" role="tablist">${tabs.map(([k, l], n) => `<button type="button" role="tab" class="ci-tab" data-ci-tab="${k}" aria-selected="${n === 0}">${esc(l)}</button>`).join('')}${ll ? `<a class="ci-tab" href="https://map.kakao.com/link/to/${ll}" target="_blank" rel="noopener noreferrer">${esc(tt('길찾기', 'Directions'))}</a>` : ''}</div>
      ${tabs.map(([k, , html], n) => `<div class="ci-pane" role="tabpanel" data-ci-pane="${k}"${n ? ' hidden' : ''}>${html}</div>`).join('')}`,
    foot: `<button type="button" class="btn btn-secondary" data-place-alt>${esc(tt('다른 곳', 'Somewhere else'))}</button>
      <button type="button" class="btn btn-primary" data-place-pick>${esc(tt('여기 갈게요', 'Go here'))}</button>`,
  });
  dlg.classList.add('ci-panel');
  dlg.classList.remove('ci-route');
  dock(dlg);
  sheetMap(dlg, pkg);
  const share = document.createElement('button');
  share.type = 'button';
  share.className = 'icon-btn ci-round';
  share.setAttribute('aria-label', tt('공유', 'Share'));
  share.innerHTML = ico('share');
  share.addEventListener('click', () => shareText([placeName(s), kind, hm(s.arrive), priceOf(s) != null ? tt(`1인 ${won(priceOf(s))}`, won(priceOf(s))) : ''].filter(Boolean).join(' · '), placeName(s)));
  roundHead(dlg, share);
  dlg.querySelectorAll('[data-ci-tab]').forEach((b) => b.addEventListener('click', () => {
    dlg.querySelectorAll('[data-ci-tab]').forEach((x) => x.setAttribute('aria-selected', String(x === b)));
    dlg.querySelectorAll('[data-ci-pane]').forEach((p) => { p.hidden = p.dataset.ciPane !== b.dataset.ciTab; });
  }));
  dlg.querySelector('[data-place-alt]').addEventListener('click', () => { closeSheet('ci'); if (onAlt) onAlt(tt(`${placeName(s)} 말고 다른 곳으로 바꿔 줘`, `Swap ${placeName(s)} for somewhere else`)); });
  dlg.querySelector('[data-place-pick]').addEventListener('click', () => pickPkg(pkg, onPick));
}

// ------------------------------------------------------------------ 길 단계(B2차-4 288:19)
function stepRow({ time = '', mark = '', name, right = '', plain = false }) {
  return `<li class="ci-st"><span class="ci-st-t num${plain ? ' is-plain' : ''}">${esc(time)}</span><span class="ci-st-m" aria-hidden="true">${mark}</span><b class="ci-st-n">${esc(name)}</b>${right ? `<span class="ci-st-r">${esc(right)}</span>` : ''}</li>`;
}
const RING = '<i class="ci-o"></i>';
const lineMark = (line) => `<span class="ci-n num" style="background:${lineColor(line)}">${esc(lineNo(line))}</span>`;

/** 이동 구간들 [[mode, minutes, line]]: 막대와 요약 줄에 쓴다. */
function modeParts(pkg, r) {
  const out = [];
  legsOf(pkg).forEach((leg) => {
    if (!leg) return;
    const toHome = r.home && leg.to === r.home.order;
    if (toHome && r.segs.length && r.station) r.segs.forEach((g) => { if (g && g.minutes >= 0.5) out.push([g.mode, g.minutes, g.line]); });
    else out.push([leg.mode, leg.minutes || 0, leg.line]);
  });
  return out.filter(([, m]) => isNum(m) && m > 0);
}
const partColor = (mode, line) => (mode === 'subway' ? lineColor(line) : mode === 'bike' ? 'var(--nc-mode-bike)' : '#b0b8c1');

function routeList(pkg, r) {
  const out = [];
  let n = 0;
  stopsOf(pkg).forEach((s, k) => {
    if (s.kind === 'home') {
      out.push(stepRow({ time: hm(s.arrive), mark: ico('pin'), name: tt(`${homeLabel(r)} 도착`, `Arrive ${homeLabel(r)}`) }));
      return;
    }
    if (k === 0) out.push(stepRow({ time: hm(s.depart || s.arrive), mark: RING, name: placeName(s), right: tt('출발', 'Start') }));
    else {
      n += 1;
      out.push(stepRow({ time: hm(s.arrive), mark: `<span class="ci-n num">${n}</span>`, name: placeName(s), right: dwellOf(s) != null ? tt(`${fmtDur(dwellOf(s))} 머물기`, `${fmtDur(dwellOf(s))} stay`) : '' }));
    }
    const leg = legFrom(pkg, s.order);
    if (!leg) return;
    const toHome = r.home && leg.to === r.home.order;
    if (toHome && r.station && r.segs.length) {
      let first = true;
      r.segs.forEach((g, gi) => {
        if (!g) return;
        if (g.mode === 'walk') { if (g.minutes >= 0.5 && gi === 0) out.push(walkLine(g)); return; }
        if (g.mode !== 'subway') return;
        if (first) {
          out.push(stepRow({ time: r.board ? hm(r.board) : '', mark: RING, name: tt(`${g.from || r.station}역`, `${g.from || r.station} Stn`), right: r.last ? tt(`막차 ${r.last}`, `Last ${r.last}`) : '' }));
          const dir = r.hp && r.hp.direction ? tt(` · ${r.hp.direction} 방면`, ` towards ${r.hp.direction}`) : '';
          out.push(stepRow({ mark: lineMark(g.line), name: `${g.line || ''}${dir}`.trim(), right: minText(minOf(g.minutes)) }));
        } else {
          out.push(stepRow({ mark: lineMark(g.line), name: tt(`${g.from}역에서 ${g.line || ''} 갈아타기`, `Change at ${g.from} to ${g.line || ''}`), right: minText(minOf(g.minutes)) }));
        }
        first = false;
      });
      return;
    }
    out.push(walkLine(leg));
  });
  return out.join('');
}

/** 길 단계 보기(B2차-4): 위 지도 + 막차 여유 한 줄 + 숫자 셋 + 수단 막대 + 시각 목록. */
export function openRoute(pkg, { onPick, party = null } = {}) {
  const r = homeRide(pkg);
  const pt = partyOf(pkg, party);
  const o = stopsOf(pkg)[0];
  const parts = modeParts(pkg, r);
  const sumMin = parts.reduce((a, [, m]) => a + m, 0) || 1;
  const walk = parts.filter(([m]) => m === 'walk').reduce((a, [, m]) => a + m, 0);
  const byLine = [];
  parts.filter(([m]) => m === 'subway').forEach(([, m, line]) => { const f = byLine.find((x) => x[0] === line); if (f) f[1] += m; else byLine.push([line, m]); });
  const others = [];
  parts.filter(([m]) => m !== 'walk' && m !== 'subway').forEach(([m, v]) => { const f = others.find((x) => x[0] === m); if (f) f[1] += v; else others.push([m, v]); });
  const pp = perPerson(pkg, pt);
  const sumLine = [
    walk ? esc(tt(`걷기 ${fmtDur(minOf(walk))}`, `Walk ${fmtDur(minOf(walk))}`)) : '',
    ...others.map(([m, v]) => esc(`${modeName(m)} ${minText(minOf(v))}`)),
    ...byLine.map(([line, v]) => `<b style="color:${lineColor(line)}">${esc(`${line || modeName('subway')} ${minText(minOf(v))}`)}</b>`),
    pp != null ? esc(tt(`1인 ${won(pp)}`, `${won(pp)} each`)) : '',
  ].filter(Boolean).join(' · ');
  const stats = statsRow([
    o ? [tt('출발', 'Leave'), hm(o.depart || o.arrive)] : null,
    r.station && r.board ? [tt(`${r.station}역`, r.station), hm(r.board)] : null,
    r.home && r.home.arrive ? [tt(`${homeLabel(r)} 도착`, 'Home by'), hm(r.home.arrive)] : null,
  ]);
  const bar = parts.length ? `<div class="ci-bar" aria-hidden="true">${parts.map(([m, v, line]) => `<i style="flex:${Math.max(v / sumMin, 0.05).toFixed(3)};background:${partColor(m, line)}"></i>`).join('')}</div>` : '';
  const title = r.margin != null ? tt(`막차까지 ${span(r.margin)} 여유`, `${span(r.margin)} to the last train`) : (r.home && r.home.arrive ? tt(`${homeLabel(r)} ${hm(r.home.arrive)} 도착`, `${homeLabel(r)} by ${hm(r.home.arrive)}`) : tt('길 단계', 'Route steps'));
  const dlg = openSheet({
    key: 'ci', title, label: title,
    body: `${stats}${bar}${sumLine ? `<p class="ci-modes">${sumLine}</p>` : ''}<ol class="ci-steps">${routeList(pkg, r)}</ol>`,
    foot: `<button type="button" class="btn btn-primary" data-route-pick>${esc(tt('이 코스로 정하기', 'Choose this plan'))}</button>`,
  });
  if (r.margin != null) dlg.querySelector('.sheet-head h2').innerHTML = `${esc(tt('막차까지 ', 'Last train: '))}<span class="is-accent">${esc(tt(`${span(r.margin)} 여유`, `${span(r.margin)} to spare`))}</span>`;
  dlg.classList.add('ci-panel', 'ci-route');
  dock(dlg);
  roundHead(dlg, null);
  sheetMap(dlg, pkg);
  dlg.querySelector('[data-route-pick]').addEventListener('click', () => pickPkg(pkg, onPick));
}

/** 복사·공유용 글. */
export function itinText(pkg) {
  const r = homeRide(pkg);
  const lines = [headline(pkg, r)];
  visitsOf(pkg).forEach((s, k) => {
    if (k > 0) { const leg = legTo(pkg, s.order); if (leg) lines.push(`  ${legText(leg)}`); }
    lines.push(`${k + 1}. ${hm(s.arrive)} ${placeName(s)}${kindOf(s) ? ` (${kindOf(s)})` : ''}`);
  });
  if (r.station) lines.push(`${r.board ? `${hm(r.board)} ` : ''}${r.station}역${r.line ? ` ${r.line}` : ''}${lastTrainLine(r) ? ` · ${lastTrainLine(r)}` : ''}`);
  if (r.home && r.home.arrive) lines.push(tt(`${homeLabel(r)} ${hm(r.home.arrive)} 도착`, `${homeLabel(r)} by ${hm(r.home.arrive)}`));
  const pp = perPerson(pkg);
  if (pp != null) lines.push(tt(`1인 ${won(pp)}`, `${won(pp)} per person`));
  return lines.join('\n');
}

export async function shareText(text, title) {
  try {
    if (navigator.share) { await navigator.share({ title, text }); return; }
  } catch (e) { if (e && e.name === 'AbortError') return; }
  try { await navigator.clipboard.writeText(text); toast(tt('일정을 복사했어요', 'Plan copied')); } catch (_) { toast(tt('복사하지 못했어요', 'Could not copy')); }
}
