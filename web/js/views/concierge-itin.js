// AI 대화 답 속 자세한 일정(Figma 확인 13 · 3차 A안, #394).
//  A1 276:4   답: 결론 한 줄 → 큰 숫자 세 칸(도착·1인·막차 여유) → 번호 일정(시각·이름·종류 / 1인 가격·머무는 시간) 사이사이 이동 줄 → 길 전체 보기 → 이 코스로 정하기
//  A2 276:119 가게를 누르면 장소 패널(아래 시트, PC는 오른쪽 패널)
//  A3 276:591 길 전체 보기를 누르면 작은 지도 + 단계 목록(구글 지도식)
// 서버가 준 패키지 값만 쓴다. 사진·별점·리뷰 수·영업시간은 서버에 없으니 그리지 않는다(없는 칸은 줄째 뺀다).
// B안에서 고른 읽기 규칙: 덩어리마다 첫 줄이 결론, 핵심 숫자는 큰 값 + 작은 라벨, 줄은 "아이콘 · 라벨 · 값(오른쪽)", 고른 이유는 한 줄.
import { tt } from '../i18n.js';
import { esc, hm, won } from '../format.js';
import { ICON, homePlan, openSheet, closeSheet, toast } from '../ui.js';
import { createMap, fit } from '../map.js';
import { routeOf, drawRoutes, pointsOf, perPerson } from '../routes-map.js';

const svg = (d) => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${d}</svg>`;
const IC = {
  ...ICON,
  share: svg('<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5"/><path d="M5 13v6h14v-6"/>'),
  copy: svg('<rect x="8" y="8" width="11.5" height="11.5" rx="2"/><path d="M15.5 8V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2"/>'),
  map: svg('<path d="M9 5 4 7v12l5-2 6 2 5-2V5l-5 2z"/><path d="M9 5v12M15 7v12"/>'),
  nav: svg('<path d="M12 3.5 19 20l-7-3.5L5 20z"/>'),
  dot: svg('<circle cx="12" cy="12" r="6"/>'),
};
const MODE_IC = { walk: 'walk', bike: 'bike', run: 'run', subway: 'train', bus: 'bus', taxi: 'car', taxi_share: 'car', car: 'car' };
const MODE_KO = { walk: ['걷기', 'Walk'], bike: ['따릉이', 'Bike'], run: ['달리기', 'Run'], subway: ['지하철', 'Subway'], bus: ['버스', 'Bus'], taxi: ['택시', 'Taxi'], taxi_share: ['동승 택시', 'Shared taxi'], car: ['차', 'Car'] };
const LINE_COLOR = { 1: '#0052a4', 2: '#00a84d', 3: '#ef7c1c', 4: '#00a5de', 5: '#996cac', 6: '#cd7c2f', 7: '#747f00', 8: '#e6186c', 9: '#bdb092' };
const KIND_KO = { restaurant: ['식당', 'Restaurant'], food: ['식당', 'Restaurant'], bar: ['술집', 'Bar'], pub: ['술집', 'Pub'], izakaya: ['이자카야', 'Izakaya'], cafe: ['카페', 'Cafe'], dessert: ['디저트', 'Dessert'], bakery: ['빵집', 'Bakery'] };

const noVirtual = (s) => String(s ?? '').replace(/\s*[(（]가상[)）]/g, '').replace(/가상\s*/g, '');
const isNum = (n) => typeof n === 'number' && Number.isFinite(n);
const isHttp = (u) => typeof u === 'string' && /^https?:\/\//i.test(u) && u.length <= 500;
const minOf = (n) => Math.max(1, Math.round(n));
const dist = (k) => (!isNum(k) || k <= 0 ? '' : k < 1 ? `${Math.round(k * 1000 / 10) * 10}m` : `${(Math.round(k * 10) / 10).toString()}km`);
const span = (m) => { const h = Math.floor(m / 60); const r = m % 60; return h ? tt(`${h}시간${r ? ` ${r}분` : ''}`, `${h} h${r ? ` ${r} min` : ''}`) : tt(`${r}분`, `${r} min`); };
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
const kindOf = (s) => {
  const rp = s.real_place || {};
  const k = KIND_KO[s.poi_kind];
  return noVirtual(s.biz || rp.category || (k ? tt(k[0], k[1]) : '')) || '';
};
const priceOf = (s) => (s.item && isNum(s.item.package) ? s.item.package : null);
const dwellOf = (s) => (isNum(s.dwell_min) && s.dwell_min > 0 ? minOf(s.dwell_min) : null);

/** 이동 한 구간 → "걷기 8분 · 550m". */
function legText(leg) {
  if (!leg) return '';
  const parts = [`${modeName(leg.mode)} ${tt(`${minOf(leg.minutes || 0)}분`, `${minOf(leg.minutes || 0)} min`)}`, dist(leg.distance_km)].filter(Boolean);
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

/** 결론 한 줄(B 규칙: 덩어리 첫 줄이 결론). */
function headline(pkg, r) {
  if (r.margin != null && r.station) return tt(`${r.station}역에서 막차 ${span(r.margin)} 전에 타요`, `Board at ${r.station} ${span(r.margin)} before the last train`);
  if (r.home && r.home.arrive) return tt(`${homeLabel(r)} ${hm(r.home.arrive)} 도착`, `Home in ${homeLabel(r)} by ${hm(r.home.arrive)}`);
  return noVirtual(pkg.title || '');
}

/** 큰 숫자 세 칸: 도착 · 1인 · 막차 여유. 값이 없는 칸은 뺀다. */
function statsHTML(pkg, r) {
  const cells = [];
  if (r.home && r.home.arrive) cells.push([tt(`${homeLabel(r)} 도착`, `Home by`), hm(r.home.arrive), '']);
  const pp = perPerson(pkg);
  if (pp != null) cells.push([tt('1인', 'Per person'), won(pp), '']);
  if (r.margin != null) cells.push([tt('막차 여유', 'Last train'), span(r.margin), 'is-accent']);
  if (!cells.length) return '';
  return `<dl class="ci-stats">${cells.map(([k, v, c]) => `<div><dt>${esc(k)}</dt><dd class="num ${c}">${esc(v)}</dd></div>`).join('')}</dl>`;
}

function stopSub(s) {
  const p = priceOf(s);
  const d = dwellOf(s);
  return [p != null ? tt(`1인 ${won(p)}`, `${won(p)} each`) : null, d != null ? tt(`${d}분 머물러요`, `${d} min stay`) : null,
    s.close_by ? tt(`${s.close_by} 전 마무리`, `wrap up by ${s.close_by}`) : null].filter(Boolean).join(' · ');
}

/** 답 속 일정(A1). i = 대화 속 메시지 번호. 그릴 게 없으면 ''. */
export function itinHTML(pkg, i, { more = '' } = {}) {
  const visits = visitsOf(pkg);
  if (!pkg || !visits.length) return '';
  const r = homeRide(pkg);
  const rows = [];
  visits.forEach((s, k) => {
    if (k > 0) {
      const leg = legTo(pkg, s.order);
      if (leg) rows.push(`<li class="ci-leg" style="--rail:${leg.mode === 'bike' ? 'var(--nc-mode-bike)' : '#c5cbd3'}">${ico(MODE_IC[leg.mode] || 'walk')}<span>${esc(legText(leg))}</span></li>`);
    }
    const kind = kindOf(s);
    const sub = stopSub(s);
    rows.push(`<li class="ci-stop"><button type="button" class="ci-stop-b" data-itin-place="${i}:${s.order}" aria-haspopup="dialog">
      <span class="ci-n num" aria-hidden="true">${k + 1}</span>
      <span class="ci-stop-t"><span class="ci-l1"><b class="ci-time num">${esc(hm(s.arrive))}</b> <span class="ci-name">${esc(placeName(s))}</span>${kind ? ` <span class="ci-kind">${esc(kind)}</span>` : ''}</span>
        ${sub ? `<span class="ci-l2">${esc(sub)}</span>` : ''}</span>
      ${ico('chevR')}</button></li>`);
  });
  if (r.station) {
    const walk = r.hp && isNum(r.hp.walk_min) ? r.hp.walk_min : null;
    if (walk != null) rows.push(`<li class="ci-leg" style="--rail:#c5cbd3">${ico('walk')}<span>${esc(tt(`걷기 ${minOf(walk)}분`, `Walk ${minOf(walk)} min`))}</span></li>`);
    const dir = r.hp.direction ? tt(`${r.hp.direction} 방면`, `towards ${r.hp.direction}`) : '';
    const lt = lastTrainLine(r);
    rows.push(`<li class="ci-stop is-station"><div class="ci-stop-b">
      <span class="ci-n num" aria-hidden="true">${visits.length + 1}</span>
      <span class="ci-stop-t"><span class="ci-l1">${r.board ? `<b class="ci-time num">${esc(hm(r.board))}</b> ` : ''}<span class="ci-name">${esc(tt(`${r.station}역`, `${r.station} Stn`))}${r.line ? ` ${esc(r.line)}` : ''}</span>${dir ? ` <span class="ci-kind">${esc(dir)}</span>` : ''}</span>
        ${lt ? `<span class="ci-l2">${esc(lt)}</span>` : ''}</span></div></li>`);
  } else {
    const h = homePlan(pkg);
    if (h) rows.push(`<li class="ci-leg is-home${h.warn ? ' is-warn' : ''}">${ico(h.icon || 'home')}<span>${esc(h.v)}</span></li>`);
  }
  const arrive = r.home && r.home.arrive ? tt(`${homeLabel(r)} ${hm(r.home.arrive)} 도착`, `${homeLabel(r)} by ${hm(r.home.arrive)}`) : tt('길 단계', 'Route steps');
  return `<section class="ci" aria-label="${esc(tt('오늘 밤 일정', 'Tonight’s plan'))}">
    <h3 class="ci-h">${esc(headline(pkg, r))}</h3>
    ${statsHTML(pkg, r)}
    <ol class="ci-list">${rows.join('')}</ol>
    <div class="ci-sum"><b>${esc(arrive)}</b><button type="button" class="ci-more" data-itin-route="${i}" aria-haspopup="dialog">${esc(tt('길 전체 보기', 'Full route'))}${ico('chevR')}</button></div>
    <a class="ci-go" href="#/package/${encodeURIComponent(pkg.id)}" data-open="${esc(pkg.id)}" data-msg="${i}">${esc(tt('이 코스로 정하기', 'Choose this plan'))}</a>
    <div class="ci-acts">
      <button type="button" class="ci-act" data-itin-act="share:${i}" aria-label="${esc(tt('일정 공유', 'Share plan'))}">${ico('share')}</button>
      <button type="button" class="ci-act" data-itin-act="copy:${i}" aria-label="${esc(tt('일정 복사', 'Copy plan'))}">${ico('copy')}</button>
      <button type="button" class="ci-act" data-itin-act="redo:${i}" aria-label="${esc(tt('다시 답하기', 'Answer again'))}">${ico('refresh')}</button>
    </div>
    ${more}
  </section>`;
}

/** 복사·공유용 글. */
export function itinText(pkg) {
  const r = homeRide(pkg);
  const lines = [headline(pkg, r)];
  visitsOf(pkg).forEach((s, k) => {
    if (k > 0) { const leg = legTo(pkg, s.order); if (leg) lines.push(`  ${legText(leg)}`); }
    lines.push(`${k + 1}. ${hm(s.arrive)} ${placeName(s)}${kindOf(s) ? ` (${kindOf(s)})` : ''}${stopSub(s) ? ` · ${stopSub(s)}` : ''}`);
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

// ------------------------------------------------------------------ A2 장소 패널
/** 고른 이유 한 줄: 서버 값으로만(할인·혼잡·막차 가드). */
function reasonOf(s) {
  const bits = [];
  const it = s.item;
  if (it && isNum(it.list) && isNum(it.package) && it.list > it.package) {
    const rate = isNum(it.discount_rate) ? Math.round(it.discount_rate * 100) : Math.round((1 - it.package / it.list) * 100);
    bits.push(tt(`정가보다 ${rate}% 싸요`, `${rate}% below list price`));
  }
  const lv = s.congestion && s.congestion.level;
  if (lv) bits.push(tt(`이 시간 혼잡은 ${lv}`, `crowd: ${lv}`));
  return bits.join(tt(', ', ', '));
}

function infoRow(icon, k, v) {
  return v ? `<div class="ci-row">${ico(icon)}<dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>` : '';
}

function placeBody(pkg, s) {
  const rp = s.real_place || {};
  const it = s.item || {};
  const cells = [[tt('도착', 'Arrive'), hm(s.arrive)]];
  if (priceOf(s) != null) cells.push([tt('1인', 'Per person'), won(priceOf(s))]);
  if (dwellOf(s) != null) cells.push([tt('머무는 시간', 'Stay'), tt(`${dwellOf(s)}분`, `${dwellOf(s)} min`)]);
  const why = reasonOf(s);
  const next = legFrom(pkg, s.order);
  const nextStop = next ? stopsOf(pkg).find((x) => x.order === next.to) : null;
  const nextText = next && nextStop && nextStop.kind !== 'home' ? `${legText(next)} → ${placeName(nextStop)}` : '';
  const menu = it.name ? [it.name, isNum(it.package) ? won(it.package) : null].filter(Boolean).join(' ') : '';
  const list = isNum(it.list) && isNum(it.package) && it.list > it.package ? won(it.list) : '';
  const rows = [
    infoRow('bag', tt('메뉴', 'Menu'), menu),
    infoRow('coin', tt('정가', 'List price'), list),
    infoRow('group', tt('이 시간 혼잡', 'Crowd'), s.congestion && s.congestion.level),
    infoRow('pin', tt('골목', 'Alley'), s.alley_name ? tt(`${noVirtual(s.alley_name)} 골목`, noVirtual(s.alley_name)) : ''),
    infoRow('clock', tt('마무리', 'Wrap up'), s.close_by ? tt(`${s.close_by} 전`, `by ${s.close_by}`) : ''),
    infoRow('store', tt('개업', 'Opened'), isNum(rp.opened_year) ? tt(`${rp.opened_year}년`, String(rp.opened_year)) : ''),
    infoRow('chat', tt('전화', 'Phone'), rp.phone || ''),
    infoRow('home', tt('주소', 'Address'), rp.address || ''),
    infoRow(MODE_IC[next && next.mode] || 'walk', tt('다음 이동', 'Next'), nextText),
  ].join('');
  const review = isHttp(s.review_url) ? s.review_url : isHttp(rp.place_url) ? rp.place_url : null;
  const ll = isNum(s.lat) && isNum(s.lng) ? `${encodeURIComponent(placeName(s))},${s.lat},${s.lng}` : null;
  const src = rp.source === 'license' ? tt('가게 정보: 지방행정 인허가 데이터', 'Shop data: local business licences') : '';
  return `<div class="ci-acts3">
      ${ll ? `<a class="ci-a3" href="https://map.kakao.com/link/map/${ll}" target="_blank" rel="noopener noreferrer">${ico('map')}<span>${esc(tt('지도', 'Map'))}</span></a>
      <a class="ci-a3" href="https://map.kakao.com/link/to/${ll}" target="_blank" rel="noopener noreferrer">${ico('nav')}<span>${esc(tt('길찾기', 'Directions'))}</span></a>` : ''}
      <button type="button" class="ci-a3" data-place-share>${ico('share')}<span>${esc(tt('공유', 'Share'))}</span></button>
    </div>
    <dl class="ci-stats">${cells.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd class="num">${esc(v)}</dd></div>`).join('')}</dl>
    ${why ? `<p class="ci-why"><b>${esc(tt('고른 이유', 'Why'))}</b> ${esc(why)}</p>` : ''}
    ${rows ? `<dl class="ci-rows">${rows}</dl>` : ''}
    ${review ? `<a class="ci-link" href="${esc(review)}" target="_blank" rel="noopener noreferrer">${esc(tt('카카오맵에서 리뷰 보기', 'Reviews on Kakao Map'))}</a>` : ''}
    ${src ? `<p class="ci-src">${esc(src)}</p>` : ''}`;
}

/** PC(1024px 이상): 오른쪽 패널이 열려 있는 동안 대화 칸을 왼쪽으로 비켜 둔다(A-PC 278:281). */
function dock(dlg) {
  document.body.classList.add('ci-docked');
  if (dlg._ciDock) return;
  dlg._ciDock = true;
  dlg.addEventListener('close', () => document.body.classList.remove('ci-docked'));
}

const pickPkg = (pkg, onPick) => { closeSheet('ci', { go: true }); onPick(pkg); };

/** 가게 하나의 장소 패널. onAlt(말) = 다른 곳 보기, onPick(pkg) = 이 코스로. */
export function openPlace(pkg, order, { onAlt, onPick } = {}) {
  const s = stopsOf(pkg).find((x) => x.order === order);
  if (!s) return;
  const kind = kindOf(s);
  const dlg = openSheet({
    key: 'ci', title: placeName(s), sub: [kind, s.alley_name ? noVirtual(s.alley_name) : ''].filter(Boolean).join(' · '),
    body: placeBody(pkg, s),
    foot: `<button type="button" class="btn btn-secondary" data-place-alt>${esc(tt('다른 곳 보기', 'Something else'))}</button>
      <button type="button" class="btn btn-primary" data-place-pick>${esc(tt('이 코스로 정하기', 'Choose this plan'))}</button>`,
  });
  dlg.classList.add('ci-panel');
  dlg.classList.remove('ci-route');
  dock(dlg);
  dlg.querySelector('.ci-map')?.remove();
  dlg.querySelector('[data-place-alt]').addEventListener('click', () => { closeSheet('ci'); if (onAlt) onAlt(tt(`${placeName(s)} 말고 다른 곳으로 바꿔 줘`, `Swap ${placeName(s)} for somewhere else`)); });
  dlg.querySelector('[data-place-pick]').addEventListener('click', () => pickPkg(pkg, onPick));
  dlg.querySelector('[data-place-share]').addEventListener('click', () => shareText([placeName(s), kind, hm(s.arrive), priceOf(s) != null ? tt(`1인 ${won(priceOf(s))}`, won(priceOf(s))) : ''].filter(Boolean).join(' · '), placeName(s)));
}

// ------------------------------------------------------------------ A3 길 단계
function step({ mark, title, time = '', timeAccent = false, sub = [], top = null, bottom = null }) {
  return `<li class="ci-st" style="${top ? `--top:${top};` : ''}${bottom ? `--bot:${bottom};` : ''}">
    <span class="ci-rail${top ? ' has-top' : ''}${bottom ? ' has-bot' : ''}" aria-hidden="true">${mark}</span>
    <span class="ci-st-b"><span class="ci-st-l1"><b>${esc(title)}</b>${time ? `<span class="num${timeAccent ? ' is-accent' : ''}">${esc(time)}</span>` : ''}</span>
    ${sub.filter(Boolean).join('')}</span></li>`;
}
function move(icon, text, color, wide) {
  return `<li class="ci-mv" style="--rail:${color};--rw:${wide ? 4 : 2}px"><span class="ci-rail" aria-hidden="true"></span><span class="ci-mv-b">${ico(icon)}<span>${esc(text)}</span></span></li>`;
}
const GRAY = '#c5cbd3';
const GREEN = 'var(--nc-mode-bike)';
const colorOf = (mode) => (mode === 'bike' ? GREEN : GRAY);

function routeSteps(pkg) {
  const st = stopsOf(pkg);
  const r = homeRide(pkg);
  const out = [];
  const summary = [];
  let n = 0;
  st.forEach((s, k) => {
    const inLeg = k > 0 ? legTo(pkg, s.order) : null;
    const outLeg = legFrom(pkg, s.order);
    const top = inLeg ? (inLeg.mode === 'subway' ? null : colorOf(inLeg.mode)) : null;
    if (s.kind === 'home') {
      const lastSeg = r.segs.filter((x) => x && x.minutes >= 0.5).pop();
      const color = lastSeg && lastSeg.mode === 'subway' ? lineColor(lastSeg.line) : GRAY;
      out.push(step({ mark: ico('pin'), title: tt(`${homeLabel(r)} 도착`, `Arrive ${homeLabel(r)}`), time: hm(s.arrive), top: color }));
      return;
    }
    const bottom = outLeg && outLeg.to && stopsOf(pkg).find((x) => x.order === outLeg.to && x.kind === 'home') && r.station ? GRAY : outLeg ? colorOf(outLeg.mode) : null;
    if (k === 0) {
      out.push(step({ mark: `<i class="ci-o"></i>`, title: placeName(s), time: hm(s.depart || s.arrive), bottom }));
    } else {
      n += 1;
      out.push(step({ mark: `<span class="ci-n num">${n}</span>`, title: placeName(s), time: hm(s.arrive), top, bottom }));
      const stay = [dwellOf(s) != null ? tt(`${dwellOf(s)}분 머물기`, `${dwellOf(s)} min stay`) : null, priceOf(s) != null ? tt(`1인 ${won(priceOf(s))}`, `${won(priceOf(s))} each`) : null].filter(Boolean).join(' · ');
      if (stay) out.push(move('clock', stay, GRAY, false));
    }
    if (!outLeg) return;
    const toHome = stopsOf(pkg).find((x) => x.order === outLeg.to && x.kind === 'home');
    if (toHome && r.segs.length && r.station) { // 집 가는 지하철: 구간을 풀어서
      let firstSub = true;
      r.segs.forEach((g, gi) => {
        if (!g) return;
        if (g.mode === 'walk') {
          if (g.minutes >= 0.5) {
            const t2 = gi === 0 ? tt(`걷기 ${minOf(g.minutes)}분`, `Walk ${minOf(g.minutes)} min`) : gi === r.segs.length - 1 ? tt(`내려서 걷기 ${minOf(g.minutes)}분`, `Walk ${minOf(g.minutes)} min`) : tt(`갈아타기 걷기 ${minOf(g.minutes)}분`, `Transfer walk ${minOf(g.minutes)} min`);
            out.push(move('walk', t2, GRAY, false));
            summary.push(['walk', String(minOf(g.minutes))]);
          }
          return;
        }
        if (g.mode !== 'subway') return;
        const c = lineColor(g.line);
        const subs = [`<span class="ci-st-s"><b style="color:${c}">${esc(g.line || '')}</b> ${esc(tt(`${g.to || ''}까지${isNum(g.stations) ? ` ${g.stations}개 역` : ''}`, `to ${g.to || ''}${isNum(g.stations) ? `, ${g.stations} stops` : ''}`))}</span>`];
        const lt = firstSub ? lastTrainLine(r) : (r.marginAt && r.marginAt.station === g.from ? '' : '');
        if (lt) subs.push(`<span class="ci-st-s is-accent">${esc(lt)}${esc(tt(' 타요', ''))}</span>`);
        out.push(step({ mark: `<span class="ci-n num" style="background:${c}">${esc(String(g.line || '').replace(/\D/g, '') || 'M')}</span>`, title: tt(`${g.from}역`, `${g.from} Stn`), time: firstSub && r.board ? hm(r.board) : '', timeAccent: true, sub: subs, top: GRAY, bottom: c }));
        out.push(move('train', tt(`열차 안 ${minOf(g.minutes)}분`, `${minOf(g.minutes)} min on the train`), c, true));
        summary.push(['train', `${g.line || ''} ${minOf(g.minutes)}`]);
        firstSub = false;
      });
      return;
    }
    let text = legText(outLeg);
    if (outLeg.mode === 'bike' && outLeg.bike_from) text += tt(`, ${noVirtual(outLeg.bike_from)}에서 빌려요`, `, from ${noVirtual(outLeg.bike_from)}`);
    out.push(move(MODE_IC[outLeg.mode] || 'walk', text, colorOf(outLeg.mode), outLeg.mode === 'bike'));
    summary.push([MODE_IC[outLeg.mode] || 'walk', String(minOf(outLeg.minutes || 0))]);
  });
  return { list: out.join(''), summary };
}

/** 길 전체 보기(A3): 작은 지도 + 단계 목록. */
export function openRoute(pkg, { onPick } = {}) {
  const r = homeRide(pkg);
  const { list, summary } = routeSteps(pkg);
  const title = r.home && r.home.arrive ? tt(`${homeLabel(r)} ${hm(r.home.arrive)} 도착`, `${homeLabel(r)} by ${hm(r.home.arrive)}`) : noVirtual(pkg.title || '');
  const sum = summary.length ? `<p class="ci-modes" aria-label="${esc(tt('이동 요약', 'Ways to go'))}">${summary.map(([icon, v], k) => `${k ? ico('chevR') : ''}<span>${ico(icon)}<b class="num">${esc(v.trim())}</b></span>`).join('')}</p>` : '';
  const dlg = openSheet({
    key: 'ci', title, label: title,
    body: `${sum}<ol class="ci-steps">${list}</ol>`,
    foot: `<button type="button" class="btn btn-primary" data-route-pick>${esc(tt('이 코스로 정하기', 'Choose this plan'))}</button>`,
  });
  dlg.classList.add('ci-panel', 'ci-route');
  dock(dlg);
  dlg.querySelector('.ci-map')?.remove();
  dlg.querySelector('[data-route-pick]').addEventListener('click', () => pickPkg(pkg, onPick));
  // 작은 지도: 걷기·따릉이 구간(routes-map 이 그리는 길) + 번호
  const el = document.createElement('div');
  el.className = 'ci-map';
  dlg.insertBefore(el, dlg.querySelector('.sheet-head'));
  const route = routeOf(pkg);
  const pts = pointsOf([route]);
  const visits = visitsOf(pkg).filter((s) => isNum(s.lat) && isNum(s.lng));
  if (!pts.length && !visits.length) { el.remove(); return; }
  const map = createMap(el, { center: (visits[0] && [visits[0].lat, visits[0].lng]) || pts[0], zoom: 15, interactive: false, label: tt('길 지도', 'Route map') });
  if (!map) { el.remove(); return; }
  const L = window.L;
  try { drawRoutes(map, [route], { selected: 0, intro: false }); } catch (e) { console.warn('route draw', e); }
  visits.forEach((s, k) => L.marker([s.lat, s.lng], { icon: L.divIcon({ className: 'ci-mk', html: `<span>${k + 1}</span>`, iconSize: [28, 28], iconAnchor: [14, 14] }), interactive: false, keyboard: false, zIndexOffset: 900 }).addTo(map));
  const o = stopsOf(pkg)[0];
  if (o && isNum(o.lat) && isNum(o.lng)) L.marker([o.lat, o.lng], { icon: L.divIcon({ className: 'ci-mk-o', html: '<i></i>', iconSize: [16, 16], iconAnchor: [8, 8] }), interactive: false, keyboard: false, zIndexOffset: 880 }).addTo(map);
  const all = [...pts, ...visits.map((s) => [s.lat, s.lng]), ...(o && isNum(o.lat) ? [[o.lat, o.lng]] : [])];
  fit(map, L.latLngBounds(all), { padding: [24, 24], maxZoom: 16 });
  const stop = () => { try { map.remove(); } catch (_) { /* gone */ } };
  dlg.addEventListener('close', stop, { once: true });
}
