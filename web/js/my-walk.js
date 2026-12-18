// 내 예약 "이동 중" 화면 (Figma 145:700: 반 시트 131:379, 전체 시트 131:510, 태블릿 131:625, PC 131:766, 머무는 중 170:10).
// 전체 높이 지도, 길 안내 띠, 아래 시트(큰 남은 분, 시간 비례 오늘 밤 한 줄, 도착·출발 버튼, 남은 일정 목록).
// 걸음 분은 /api/route, 가게 도착·체류는 예약의 정거장 시각에서 온다. 알 수 없는 값은 지어내지 않고 그 칸을 뺀다.
// 예약에는 회전 안내(turn-by-turn)가 없어 띠에는 "<가게>까지 걷는 중"을 쓴다.
// b는 moveView()로 이 기기의 진행 상태(도착했어요·출발해요)와 고른 AI 안을 합친 예약이다.
import { tt } from './i18n.js';
import { esc, hm, fixJosa, won, fmtDur } from './format.js';
import { ICON, toast } from './ui.js';
import { api } from './api.js';
import { stageMap, frame } from './stage.js';
import { routeArrows } from './route-arrows.js';
import { drawPath, fadeIn, countUp, tickScan, reduced, dur } from './motion.js';
import { phaseOf, afterStop, nightModel, barHTML, needlePct, endsText, spanText, updateMove, stepMove, undoMove, canUndo } from './my-move.js';
import { attachDot, mountLocCtl, onLoc, locFix, isNear } from './live-loc.js';
import { homePlanOf } from './my-ticket.js';
import { homeRoute, legsHTML, drawHome, busLive } from './move-transit.js';
import { loadExits, drawExits } from './venue-exits.js';
import { openQrSheet } from './my-pass.js';
import { openPlaceSheet } from './place-sheet.js';
import { findPackage } from './state.js';
import { ACT_PIN, isActivity } from './activity-kinds.js';
import { partnerSlotHTML, partnerPinHTML, dismissPin } from './partner-ads.js';
import { walkSheetPerksHTML, mountPerkPins } from './route-perks.js';
import { isCourseNight } from './date-pick.js';
import { courseDateOf } from './trip.js';

const MIN = 60000;
const ms = (iso) => (iso ? new Date(iso).getTime() : NaN);
const t2 = (t) => hm(new Date(t).toISOString());

export function nextStop(b) { const p = phaseOf(b); return p ? p.stop : null; }
/** 진행 중이거나, 확정이어도 출발 시각이 지났으면 이동 중 화면이다(가게에 머무는 중도 포함). */
export function isWalking(b) {
  if ((b.status !== 'in_progress' && b.status !== 'confirmed') || !phaseOf(b)) return false;
  if (!isCourseNight(courseDateOf(b))) return false; // 예약한 날이 오기 전에는 이동 중 화면을 켜지 않는다(#633)
  return b.status === 'in_progress' || (b.checkins || []).length > 0 || !!(b.departure && Date.now() >= ms(b.departure.depart_at));
}
/** 길 안내를 열 수 있는 예약: 진행 중이거나 확정이고 가 볼 가게가 있다. */
export function canGuide(b) { return (b.status === 'in_progress' || b.status === 'confirmed') && !!phaseOf(b); }
/** 출발 전 미리보기: 길 안내는 열 수 있지만 아직 이동 중이 아니다. */
export function isPreview(b) { return canGuide(b) && !isWalking(b); }
const exitName = (b) => { const d = b.departure; return d ? (d.exit && d.exit.name) || d.gate || '' : ''; };
/** 미리보기 위 띠: 알고 있는 값만 이어 붙인다(공연 끝 시각·출구·출발 시각). */
function previewBanner(b, endIso) {
  const d = b.departure;
  if (!d || !d.depart_at) return tt('출발 시각과 출구는 공연이 끝나기 전에 정해져요', 'Your time and exit are set before the show ends');
  const ex = exitName(b);
  const end = endIso || null;
  const a = [end ? tt(`${hm(end)} 공연 끝나면`, `After the ${hm(end)} show ends,`) : '', ex ? tt(fixJosa(`${ex}(으)로 나가요`), `leave by ${ex}`) : ''].filter(Boolean).join(' ');
  return [a, tt(`출발 ${hm(d.depart_at)} 배정`, `Leave ${hm(d.depart_at)}`)].filter(Boolean).join(' · ');
}
function startPoint(b, phase) {
  if (phase.kind === 'stay') return { lat: phase.stop.lat, lng: phase.stop.lng };
  const stops = b.package.stops || [];
  const last = [...(b.checkins || [])].sort((x, y) => y.stop_index - x.stop_index)[0];
  const s = last && stops.find((x) => x.index === last.stop_index);
  if (s && typeof s.lat === 'number') return { lat: s.lat, lng: s.lng };
  const ex = b.departure && b.departure.exit;
  if (ex && typeof ex.lat === 'number' && typeof ex.lng === 'number') return { lat: ex.lat, lng: ex.lng }; // 첫 가게까지는 배정 출구에서 걷는다
  const o = b.package.origin;
  return o && typeof o.lat === 'number' ? { lat: o.lat, lng: o.lng } : null;
}

const eul = (w) => { const c = String(w || '').slice(-1).charCodeAt(0); return c >= 0xac00 && c <= 0xd7a3 && (c - 0xac00) % 28 !== 0 ? '을' : '를'; };
const QR = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><path d="M14 14h2.5v2.5H14zM18 18h2M18 14v2M14 19v1"/></svg>';
/** 막차 여유가 모자랄 때 줄일 수 있는 곳: 남은 머무는 시간이 가장 긴 가게를 최대 20분(10분은 남기고) 줄인다. 5분도 못 줄이면 null. */
function shortenBy(m) {
  const stays = m.segs.filter((x) => x.kind === 'stay').map((x) => ({ name: x.s.name, len: Math.round((x.b - x.a) / MIN) })).sort((x, y) => y.len - x.len);
  const c = stays[0];
  const cut = c ? Math.min(20, c.len - 10) : 0;
  return cut >= 5 ? { name: c.name, min: cut } : null;
}
const g = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">${d}</svg>`;
const GLYPH = {
  fork: g('<path d="M7 3v7a2 2 0 0 0 4 0V3M9 3v18M16 21V3c-2.2 1.5-3 4-3 7 0 2 1 3 3 3"/>'),
  cup: g('<path d="M5 9h11v5a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4zM16 10h1.5a2 2 0 0 1 0 4H16M8 4v2M12 4v2"/>'),
  beer: g('<path d="M6 7h9v11a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1zM15 9h2.5a1.5 1.5 0 0 1 1.5 1.5v3a1.5 1.5 0 0 1-1.5 1.5H15M6 7c0-2 2-3 4.5-3S15 5 15 7"/>'),
  note: g('<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>'),
  pin: g('<path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>'),
  train: g('<rect x="6" y="3.5" width="12" height="13" rx="3"/><path d="M6 10h12M9 20l1.5-3.5M15 20l-1.5-3.5"/>'),
  car: g('<path d="M5 16v-4.5L7 7h10l2 4.5V16M3.5 16h17v2.5h-17zM5.5 11.5h13"/>'),
  home: g('<path d="M4 11.5 12 5l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5h-5v5H5a1 1 0 0 1-1-1z"/>'),
};
/** 정거장 업종(poi_kind, 없으면 이름)으로 핀 모양을 고른다. 읽을 수 없으면 일반 핀. */
const KIND_GLYPH = { restaurant: 'fork', bar: 'beer', pub: 'beer', cafe: 'cup', dessert: 'cup', bakery: 'cup' };
export const glyphOf = (s) => (isActivity(s.poi_kind) ? `<img src="assets/icons/pin-${ACT_PIN[s.poi_kind]}.svg" alt="" width="18" height="18">` : KIND_GLYPH[s.poi_kind] ? GLYPH[KIND_GLYPH[s.poi_kind]] : /식당|고깃집|밥/.test(s.name) ? GLYPH.fork : /주점|술|포차/.test(s.name) ? GLYPH.beer : /카페|디저트|빵집|커피|찻집/.test(s.name) ? GLYPH.cup : GLYPH.pin);

/** /api/route 의 선택 필드 transit(걸어서 30분 초과 구간): 분이 있을 때만 쓴다. 없으면 기존 걷기 화면 그대로. */
export const transitOf = (r) => (r && r.transit && r.transit.recommended && Number.isFinite(r.transit.minutes) ? r.transit : null);
const stnName = (s) => (/역$/.test(s.name) ? s.name : tt(`${s.name}역`, `${s.name} Stn`));
const kmText = (km) => (Number.isFinite(km) ? (km < 1 ? `${Math.round(km * 100) * 10}m` : `${km.toFixed(1)}km`) : '');

function bannerText(b, ph) {
  if (ph.kind === 'stay') {
    const m = nightModel(b, ph, null, new Map(), Date.now());
    const seg = m.segs.find((s) => s.kind === 'stay' && s.s.index === ph.stop.index);
    return seg ? tt(`${ph.stop.name} · ${t2(seg.b)}까지 머묾`, `${ph.stop.name} · until ${t2(seg.b)}`) : tt(`${ph.stop.name}에 머무는 중`, `At ${ph.stop.name}`);
  }
  return tt(`${ph.stop.name}까지 걷는 중`, `Walking to ${ph.stop.name}`);
}

/** extra: 시트 맨 아래에 붙일 HTML(후기). aiPill: 지도 위 "AI에게 묻기"(AI 도움 모듈이 넣는다). */
export function walkHTML(b, extra = '', aiPill = '') {
  const ph = phaseOf(b);
  if (!ph) return '';
  const pv = isPreview(b);
  return `<section class="wk mv${pv ? ' is-preview' : ''}" data-phase="${ph.kind}" aria-label="${esc(tt('이동 중', 'On the way'))}">
    <div class="wk-map" data-role="wk-map" aria-label="${esc(tt('오늘 동선 지도', 'Map of tonight'))}"></div>
    <div class="wk-banner" role="status"><span class="wk-go">${pv || ph.kind === 'stay' ? ICON.clock : ICON.walk}</span><p data-role="wk-banner-text">${esc(pv ? previewBanner(b) : bannerText(b, ph))}</p></div>
    <div class="mv-fabs">
      <button type="button" class="wk-fab" data-walk-close aria-label="${esc(tt('닫고 티켓 보기', 'Close and show the ticket'))}">${ICON.close}</button>
      ${aiPill}
      <div class="loc-ctl" data-walk-loc></div>
    </div>
    <div class="wk-sheet mv-sheet" data-role="sheet">
      <button type="button" class="mv-grab" data-sheet-toggle aria-label="${esc(tt('남은 일정 펼치기', 'Expand the rest of tonight'))}"><span aria-hidden="true"></span></button>
      <div data-role="wk-body"></div>
      ${extra}
    </div>
  </section>`;
}

/** 남은 일정 목록(전체 시트 131:510): 지금 줄, 구간 줄, 가게 줄, 막차 줄, 도착 줄. */
function listHTML(b, m, walkInfo, hr) {
  const ph = m.phase;
  const rows = [];
  // 귀가 지하철 경로(#296): 역까지 걷기·타는 구간 줄 대신 노선색 레일 목록 하나를 넣는다.
  let tripDone = false;
  const trip = () => {
    if (!hr || tripDone) return;
    tripDone = true;
    const ride = m.segs.find((x) => x.kind === 'ride');
    rows.push(`<li class="mv-trip">${legsHTML(hr, { walk: m.hp && m.hp.walk_min, ride: ride ? (ride.b - ride.a) / MIN : NaN })}</li>`);
  };
  const nowText = m.preview ? tt(`출발 · ${exitName(b) ? `${exitName(b)}에서 ` : ''}${ph.stop.name}까지`, `Leave · to ${ph.stop.name}`) : ph.kind === 'walk' ? tt(`지금 · ${ph.stop.name}까지 걷는 중`, `Now · walking to ${ph.stop.name}`) : tt(`지금 · ${ph.stop.name}에 있어요`, `Now · at ${ph.stop.name}`);
  rows.push(`<li class="mv-row now"><span class="mv-t num">${esc(t2(m.now))}</span><span class="mv-dot now" aria-hidden="true"><i></i></span><span class="mv-name">${esc(nowText)}</span></li>`);
  const leg = (text, cls = '') => `<li class="mv-leg ${cls}"><span class="mv-line" aria-hidden="true"></span><span class="mv-legt">${cls.includes('ride') ? ICON.train : ICON.walk}${esc(text)}</span></li>`;
  // 걷는 줄에 거리도(12-19): 앞 가게 → 다음 가게 좌표 거리 × 1.3(길 굽이), 좌표가 없으면 걷는 분 × 75m
  let prevStop = null;
  const kmText = (km) => (km < 1 ? `${Math.max(10, Math.round((km * 1000) / 10) * 10)}m` : `${km.toFixed(1)}km`);
  const walkDist = (s) => {
    const a = prevStop, z = s.to;
    if (a && z && typeof a.lat === 'number' && typeof z.lat === 'number') {
      return kmText(Math.hypot(z.lat - a.lat, (z.lng - a.lng) * Math.cos((a.lat * Math.PI) / 180)) * 111.2 * 1.3);
    }
    return s.min ? kmText((s.min * 75) / 1000) : '';
  };
  m.segs.forEach((s) => {
    const wmin = Math.max(1, Math.round((s.b - s.a) / MIN));
    if (s.kind === 'stay') prevStop = s.s;
    if (s.kind === 'walk' && s.cur) rows.push(leg([tt(`걸어서 ${fmtDur(wmin)}`, `${fmtDur(wmin)} walk`), walkInfo.dist].filter(Boolean).join(' · '), 'cur'));
    else if (s.kind === 'walk' && s.toStation && hr) trip();
    else if (s.kind === 'walk') rows.push(leg(s.toStation && m.train ? tt(`걸어서 ${fmtDur(s.min)} · ${walkDist(s)} · ${m.train.station}`, `${fmtDur(s.min)} walk · ${walkDist(s)} · ${m.train.station}`) : [tt(`걸어서 ${fmtDur(s.min)}`, `${fmtDur(s.min)} walk`), walkDist(s)].filter(Boolean).join(' · ')));
    else if (s.kind === 'stay') {
      const target = s.s.index === ph.stop.index;
      const st = spanText(s.a, s.b);
      rows.push(`<li class="mv-row stop${target ? ' target' : ''}${s.s.local ? ' added' : ''}" data-stop-i="${esc(String(s.s.index))}" data-stop-name="${esc(s.s.name || '')}" role="button" tabindex="0" aria-haspopup="dialog"><span class="mv-t num">${esc(t2(s.a))}</span><span class="mv-dot${target ? ' on' : ''}" aria-hidden="true">${glyphOf(s.s)}</span><span class="mv-name">${esc(s.s.name)}</span>${st ? `<span class="mv-r num">${esc(tt(`${st} 머묾`, `${st} stay`))}</span>` : ''}</li>`);
    } else if (s.kind === 'ride' && hr) trip();
    else if (s.kind === 'ride' && m.train && !m.train.taxi) rows.push(leg([`${m.train.line}${m.train.dir ? tt(` ${m.train.dir}행`, ` to ${m.train.dir}`) : ''}`, tt(`약 ${fmtDur(Math.round((s.b - s.a) / MIN))}`, `~${fmtDur(Math.round((s.b - s.a) / MIN))}`)].join(' · '), 'ride'));
    if (s.kind === 'wait' || (s.kind === 'walk' && s.toStation && !m.segs.some((x) => x.kind === 'wait'))) {
      if (!m.train || m.train.taxi) return;
      const mg = m.train.margin;
      rows.push(`<li class="mv-row train"><span class="mv-t num">${esc(t2(m.train.at))}</span><span class="mv-dot train" aria-hidden="true">${GLYPH.train}</span><span class="mv-name">${esc(tt(`${m.train.station} ${m.train.line} 막차`, `Last ${m.train.line} at ${m.train.station}`))}</span>${Number.isFinite(mg) ? `<span class="mv-r num warn">${esc(mg >= 0 ? tt(`${fmtDur(mg)} 여유`, `${fmtDur(mg)} spare`) : tt('놓칠 수 있어요', 'At risk'))}</span>` : ''}</li>`);
    }
  });
  if (m.train && !m.train.taxi && !m.segs.some((x) => x.kind === 'wait' || x.toStation)) rows.push(`<li class="mv-row train"><span class="mv-t num">${esc(t2(m.train.at))}</span><span class="mv-dot train" aria-hidden="true">${GLYPH.train}</span><span class="mv-name">${esc(tt(`${m.train.station} 막차`, `Last train at ${m.train.station}`))}</span></li>`);
  trip();
  if (m.dest && m.dest.kind === 'home' && m.dest.at) rows.push(`<li class="mv-row end"><span class="mv-t num">${esc(hm(m.dest.at))}</span><span class="mv-dot" aria-hidden="true">${GLYPH.home}</span><span class="mv-name">${esc(tt(`${m.dest.name} 도착`, `Arrive ${m.dest.name}`))}</span></li>`);
  return `<ol class="mv-list">${rows.join('')}</ol>`;
}

/** 지도·시트를 붙인다. 반환: 정리 함수와 시간이 흐를 때 부르는 refresh. */
export function mountWalk(el, b) {
  const ph = phaseOf(b);
  if (!ph) return { refresh() {}, model: () => null, preview: false, watch: () => false, dispose() {} };
  const preview = isPreview(b); // 출발 시각 전: 같은 화면을 읽기 전용으로 보인다(도착·출발 버튼 없음)
  // 출발 시각이 아직 안 정해진 미리보기는 '첫 가게 도착 - 첫 구간 시간'에 나선다고 본다(12-19: 새벽 3시부터 걸어서 15시간 49분으로 보였다)
  const firstStop = ((b.package && b.package.stops) || []).find((s) => typeof s.lat === 'number' && s.eta);
  const firstLeg = ((b.package && b.package.legs) || [])[0];
  const planDep = firstStop ? ms(firstStop.eta) - Math.max(1, Number(firstLeg && firstLeg.minutes) || 10) * 60000 : NaN;
  const depMs = b.departure && Number.isFinite(ms(b.departure.depart_at)) ? ms(b.departure.depart_at) : planDep;
  const clock = () => (preview && Number.isFinite(depMs) ? Math.max(Date.now(), depMs) : Date.now()); // 미리보기는 출발 시각에 나선다고 보고 센다
  const next = ph.stop;
  const start = startPoint(b, ph);
  const area = b.package.area || 'jamsil';
  const body = el.querySelector('[data-role="wk-body"]');
  const bar = { W: 342 };
  let walkCur = null;
  let dist = '';
  let transit = null; // 걸어서 30분을 넘으면 서버가 주는 대중교통 제안(추정). 있으면 걷는 분 대신 이것을 보인다.
  const legs = new Map();
  let alive = true;
  const seen = new Map(); // 15초·20초 갱신에서 바뀐 값만 슬라이드하려고 지난 글자를 기억한다
  let cu = null; // 첫 분 표시의 count-up: 계획한 걸음(분)에서 남은 분으로
  let lineN = 0;
  const anims = [];

  const map = stageMap(el.querySelector('[data-role="wk-map"]'), { zoom: 16 });
  const L = window.L;
  const layer = map ? L.layerGroup().addTo(map) : null;
  const pad = () => {
    const ban = el.querySelector('.wk-banner');
    const sh = el.querySelector('.wk-sheet');
    const side = sh && getComputedStyle(sh).getPropertyValue('--mv-side').trim() === '1';
    return { top: (ban ? ban.getBoundingClientRect().bottom - el.getBoundingClientRect().top : 120) + 24, under: side ? 120 : (sh ? sh.offsetHeight : 320) + 72, right: side ? sh.offsetWidth + 48 : 48 };
  };
  const pinIcon = (cls, html) => L.divIcon({ className: 'wk-mk', html: `<span class="${cls}">${html}</span>`, iconSize: [36, 36], iconAnchor: [18, 18] });
  const pts = [];
  if (map) {
    const done = new Set((b.checkins || []).map((c) => c.stop_index));
    if (b.package.origin && typeof b.package.origin.lat === 'number') L.marker([b.package.origin.lat, b.package.origin.lng], { icon: pinIcon('night', GLYPH.note), interactive: false, keyboard: false }).addTo(layer);
    (b.package.stops || []).filter((s) => typeof s.lat === 'number').forEach((s) => {
      L.marker([s.lat, s.lng], { icon: pinIcon(s.index === next.index ? 'blue' : done.has(s.index) ? 'night' : 'white', glyphOf(s)), interactive: false, keyboard: false, zIndexOffset: 200 }).addTo(layer);
      pts.push([s.lat, s.lng]);
    });
    if (start) {
      pts.push([start.lat, start.lng]);
      if (!preview) L.marker([start.lat, start.lng], { icon: L.divIcon({ className: 'wk-me', html: '<span></span><i></i>', iconSize: [44, 44], iconAnchor: [22, 22] }), interactive: false, keyboard: false, zIndexOffset: 1000 }).addTo(layer);
    }
  }
  // 공연장 출구(#348): 모든 출구를 작게, 배정 출구는 파랗게 + 첫 가게까지 점선. 첫 가게에 닿기 전에만 화면에 담는다.
  const o = b.package.origin;
  const dep = b.departure;
  if (map && o && typeof o.lat === 'number') {
    const ex = dep && dep.exit;
    loadExits(ex ? ex.lat : o.lat, ex ? ex.lng : o.lng, o.name).then((doc) => {
      if (!alive || !doc) return;
      const s0 = (b.package.stops || []).find((s) => typeof s.lat === 'number');
      const at = drawExits(L, layer, doc, { assigned: ex, departAt: dep && dep.depart_at, walkTo: s0 ? [s0.lat, s0.lng] : null, avoid: [o.lat, o.lng] });
      if (at && !(b.checkins || []).length) { pts.push(at); fit(); }
    });
  }
  // 귀가 대중교통 경로(#296): 마지막 가게로 가는 중이거나 거기 머무는 중일 때는 타는 역까지 화면에 담는다.
  const hr = homeRoute(b, homePlanOf(b));
  let homeDraw = null;
  const bus = busLive(hr, () => (alive ? body : null), (p) => api.optional('GET', p)); // 버스 구간 실시간 도착(#321)
  if (map && hr) {
    const lastStop = (b.package.stops || []).filter((s) => typeof s.lat === 'number').pop();
    homeDraw = drawHome(L, layer, hr, map);
    if (lastStop && (preview || lastStop.index === next.index)) homeDraw.pts.forEach((p) => pts.push(p));
    map.on('moveend', () => homeDraw.place());
  }
  const fit = () => { if (map && pts.length) { const p = pad(); frame(map, pts, { top: p.top, under: p.under, side: 48, right: p.right, maxZoom: 17 }); } if (homeDraw) homeDraw.place(); };
  if (map) map.on('zoomstart', () => anims.splice(0).forEach((a) => a.skip())); // 확대가 시작되면 바로 끝 모습
  const arrowSrc = [];
  const arrows = map ? routeArrows(map, () => arrowSrc.map((p) => ({ pts: p.getLatLngs() })), { gap: 110 }) : null;
  const draw = (line, cls, weight) => {
    if (!map || !line) return;
    const halo = L.polyline(line, { className: 'rt-halo', weight: weight + 5, interactive: false });
    const ln = L.polyline(line, { className: cls, weight, interactive: false });
    layer.addLayer(halo);
    layer.addLayer(ln);
    if (!/rest|approx/.test(cls)) { arrowSrc.push(ln); arrows.update(); }
    if (/rest|approx/.test(cls)) { fadeIn(halo._path); fadeIn(ln._path); return; } // 점선은 길이로 그을 수 없어 옅게 나타낸다
    const delay = lineN * 120;
    lineN += 1;
    anims.push(drawPath(halo, { delay }), drawPath(ln, { delay }));
  };
  const minHTML = (n) => `${Math.max(1, n)}<span>${esc(tt('분', ' min'))}</span>`;
  /** 처음 남은 분이 나올 때만, 계획한 걸음에서 남은 분까지 센다. 다시 그려도 센 자리에서 이어 간다. */
  function countMin(node) {
    if (!node || walkCur == null || ph.kind !== 'walk') return;
    const to = Math.max(1, Math.round(walkCur));
    if (preview && !cu) cu = { done: true };
    if (!cu && !reduced() && !transit) {
      const dep = b.departure ? ms(b.departure.depart_at) : NaN;
      const plan = Math.round((ms(next.eta) - dep) / MIN);
      cu = Number.isFinite(plan) && plan > to && plan <= 90 ? { from: plan, to, t0: performance.now() } : { done: true };
    }
    if (!cu || cu.done) return;
    const total = dur('--nc-dur-4', 640);
    const k = (performance.now() - cu.t0) / total;
    if (k >= 1) return;
    const now = Math.round(cu.from + (cu.to - cu.from) * (1 - (1 - k) ** 3));
    countUp(node, now, cu.to, minHTML, { ms: total * (1 - k) });
  }
  const paint = () => {
    if (!alive) return;
    const now = clock();
    const m = nightModel(b, ph, walkCur, legs, now);
    m.preview = preview;
    const nx = afterStop(b, next);
    let big = '';
    let l1 = '';
    let l2 = '';
    let btn = '';
    // GPS가 켜져 있고 다음 곳 80m 안: 한 줄 안내 + 도착 단추(자동으로 넘기지 않는다)
    const nearTo = preview ? null : ph.kind === 'walk' ? (isNear(next) ? next : null) : (nx && isNear(nx) ? nx : null);
    if (ph.kind === 'walk') {
      const arr = m.segs.find((s) => s.cur);
      big = walkCur != null ? minHTML(Math.round(walkCur)) : '';
      l1 = tt(`${next.name}까지`, `To ${next.name}`);
      l2 = [tt(`${t2(arr.b)} 도착 예정${transit ? ' (추정)' : ''}`, `Arrive ${t2(arr.b)}${transit ? ' (est.)' : ''}`), dist].filter(Boolean).join(' · ');
      btn = tt(`${next.name}에 도착했어요`, `I'm at ${next.name}`);
    } else {
      const seg = m.segs.find((s) => s.kind === 'stay' && s.s.index === next.index);
      const left = Math.max(0, Math.round((seg.b - now) / MIN));
      big = minHTML(left);
      l1 = tt(`${next.name}에서 더 머물러요`, `More time at ${next.name}`);
      l2 = [tt(`${t2(seg.b)} 출발`, `Leave ${t2(seg.b)}`), nx ? tt(`다음은 ${nx.name}`, `Next: ${nx.name}`) : (m.train && !m.train.taxi ? tt(`다음은 ${m.train.station}`, `Next: ${m.train.station}`) : '')].filter(Boolean).join(' · ');
      btn = nx ? tt('이제 다음 곳으로 출발해요', 'Head to the next place') : tt('이제 집으로 출발해요', 'Head home now');
      const bt = el.querySelector('[data-role="wk-banner-text"]'); // 걸음 분이 들어오면 나가는 시각이 바뀌므로 띠도 같은 값으로
      if (bt) bt.textContent = tt(`${next.name} · ${t2(seg.b)}까지 머묾`, `${next.name} · until ${t2(seg.b)}`);
    }
    let trHTML = '';
    if (transit && ph.kind === 'walk') {
      const stn = transit.from_station && transit.to_station ? `${stnName(transit.from_station)} → ${stnName(transit.to_station)}` : '';
      const wm = Math.round(transit.walk_min);
      trHTML = `<p class="mv-tr" data-tick="tr2">${esc(stn ? tt(`대중교통 약 ${fmtDur(Math.round(transit.minutes))} (추정) · 도보 ${fmtDur(wm)}은 멀어요 · ${stn}`, `Transit ~${fmtDur(Math.round(transit.minutes))} (est.) · ${stn}`) : tt(`대중교통 약 ${fmtDur(Math.round(transit.minutes))} (추정) · 도보 ${fmtDur(wm)}은 멀어요`, `Transit ~${fmtDur(Math.round(transit.minutes))} (est.)`))}</p>`;
    }
    const [endL0, endR] = endsText(b, m);
    const endL = preview ? tt(`${t2(now)} 출발`, `Leave ${t2(now)}`) : endL0;
    const np = needlePct(m);
    // 막차 여유(확인 18 · 278:967): 큰 숫자 하나. 15분 아래일 때만 빨갛다. 여유를 모르면(택시·막차 없음) 예전 "남은 분" 머리를 그대로 쓴다.
    const tr = m.train;
    const hasM = !!tr && !tr.taxi && Number.isFinite(tr.margin);
    const tight = hasM && tr.margin < 15;
    const lastStop = m.stops[m.stops.length - 1];
    const leaveBy = hasM && tr.margin >= 0 && Number.isFinite(m.leaveLast) && lastStop ? m.leaveLast + tr.margin * MIN : NaN;
    const cut = tight ? shortenBy(m) : null;
    let lead;
    if (hasM) {
      lead = `<div class="mz-lead"><p class="mz-m num${tight ? ' urgent' : ''}" data-tick="mg">${tr.margin >= 0 ? minHTML(tr.margin) : esc(tt('놓칠 수 있어요', 'At risk'))}</p><p class="mz-k">${esc(tt(`${tr.station} 막차까지 여유`, `Until the last train at ${tr.station}`))}</p></div>
        ${Number.isFinite(leaveBy) ? `<p class="mz-leave num">${esc(tt(`${t2(leaveBy)}에 ${lastStop.name}에서 나오면 돼요`, `Leave ${lastStop.name} by ${t2(leaveBy)}`))}</p>` : ''}`;
    } else {
      lead = `<div class="mv-hero">
        ${big ? `<p class="mv-min num" data-tick="min">${big}</p>` : ''}
        <div class="mv-where"><p>${esc(l1)}</p><p class="num" data-tick="arr">${esc(l2)}</p></div>
      </div>`;
    }
    const advLabel = ph.kind === 'walk' ? tt('도착했어요', "I'm here") : nx ? tt('다음 곳으로 출발', 'Head to the next place') : tt('집으로 출발', 'Head home');
    const shorten = tight && !preview;
    const qrBtn = b.qr ? `<button type="button" class="mz-b" data-qr-open>${QR}<b>${esc(tt('체크인 QR', 'Check-in QR'))}</b></button>` : '';
    const advBtn = !preview ? `<button type="button" class="mz-b pri" data-move-advance aria-label="${esc(btn)}"><b>${esc(advLabel)}</b></button>` : '';
    const btns = `${qrBtn}${shorten ? `<button type="button" class="mz-b pri" data-ai-shorten><b>${esc(tt('줄인 일정 보기', 'See a shorter plan'))}</b></button>` : (hasM ? advBtn : '')}`;
    if (hasM && ph.kind === 'walk' && walkCur != null && !transit && !preview) { const bt = el.querySelector('[data-role="wk-banner-text"]'); if (bt) bt.textContent = tt(`${next.name}까지 걸어서 ${fmtDur(Math.max(1, Math.round(walkCur)))}`, `${fmtDur(Math.max(1, Math.round(walkCur)))} walk to ${next.name}`); }
    body.innerHTML = `${lead}
      ${hasM && cut ? `<hr class="mz-hr"><p class="mz-ai">${ICON.chat}<span>${esc(tt(`AI가 ${cut.name}${eul(cut.name)} ${fmtDur(cut.min)} 줄이면 여유가 ${fmtDur(tr.margin + cut.min)}으로 늘어요`, `If AI trims ${cut.name} by ${fmtDur(cut.min)}, you gain ${fmtDur(tr.margin + cut.min)}`))}</span></p>` : ''}
      ${nearTo ? `<div class="mv-near"><p>${esc(tt(`${nearTo.name} 근처예요 · 도착했어요?`, `Near ${nearTo.name} · are you there?`))}</p>${ph.kind === 'stay' ? `<button type="button" class="mz-b pri" data-move-arrive="${nearTo.index}"><b>${esc(tt('도착했어요', "I'm here"))}</b></button>` : ''}</div>` : ''}
      ${!preview && canUndo(b.booking_id) ? `<button type="button" class="mv-back" data-move-back>${esc(tt('되돌리기', 'Undo'))}</button>` : ''}
      ${hasM ? `<div class="mz-btns">${btns}</div>${shorten ? `<button type="button" class="mz-adv" data-move-advance aria-label="${esc(btn)}">${esc(advLabel)}</button>` : ''}` : (qrBtn ? `<div class="mz-btns one">${qrBtn}</div>` : '')}
      ${walkSheetPerksHTML(b, { walking: !preview && ph.kind === 'walk' && !transit, walkCur, next, atLast: !preview && ph.kind !== 'walk' && !nx })}
      ${ph.kind !== 'walk' && !nx && !preview ? partnerSlotHTML('home', b.package, { still: true }) : ''}
      <button type="button" class="mz-fold" data-sheet-toggle aria-label="${esc(tt('남은 일정·결제·예약 번호 펼치기', 'Show the rest, payment and booking number'))}"><span>${esc(tt('남은 일정·결제·예약 번호', 'Rest of tonight, payment, booking no.'))}</span>${ICON.chevD}</button>
      ${trHTML}
      <div class="mv-night">
        <p class="mv-nowlab num" style="--x:${np.toFixed(2)}">${esc(preview ? tt(`출발 ${t2(now)}`, `Leave ${t2(now)}`) : tt(`지금 ${t2(now)}`, `Now ${t2(now)}`))}</p>
        <div class="mv-bar" data-role="wk-bar" aria-hidden="true">${barHTML(m, bar.W)}</div>
        <p class="mv-ends num"><span>${esc(endL)}</span><span>${esc(endR)}</span></p>
      </div>
      <ol class="sr-only">${m.segs.filter((s) => s.kind === 'stay').map((s) => `<li>${esc(t2(s.a))} ${esc(s.s.name)}</li>`).join('')}</ol>
      ${preview ? `<p class="mv-hold" data-role="wk-hold">${esc(Number.isFinite(depMs) ? tt(`${t2(depMs)} 출발 시각이 되면 여기서 누를 수 있어요`, `You can tap here once it is ${t2(depMs)}`) : tt('출발 시각이 정해지면 여기서 누를 수 있어요', 'You can tap here once your time is set'))}</p>` : (hasM ? '' : `<button type="button" class="mv-primary" data-move-advance>${esc(btn)}</button>`)}
      <hr class="mv-hr">
      ${listHTML(b, m, { dist }, hr)}
      ${b.move && b.move.plan ? `<p class="mv-planned">${esc(tt('AI가 바꾼 일정으로 보고 있어요. 새 가게는 예약 할인·체크인에 들어 있지 않아요.', 'Showing the plan changed with AI. New places are not covered by the booking discount or check-in.'))} <button type="button" class="mv-undo" data-move-undo>${esc(tt('원래 일정 보기', 'Show the original plan'))}</button></p>` : ''}
      ${b.price && b.price.package_total != null ? `<p class="mz-kv"><span>${esc(tt('결제 금액', 'Paid'))}</span><b class="num">${esc(won(b.price.package_total))}</b></p>` : ''}${b.code ? `<p class="mz-kv"><span>${esc(tt('예약 번호', 'Booking no.'))}</span><b class="num">${esc(b.code)}</b></p>` : ''}
      ${preview ? '' : `<button type="button" class="mv-late" data-move-late>${ICON.chat}<span>${esc(tt('가게에 조금 늦는다고 알리기', 'Tell the shop I will be a bit late'))}</span></button>`}`;
    bus.apply();
    tickScan(body, seen);
    countMin(body.querySelector('.mv-min'));
    const fb = body.querySelector('.mz-fold'); // 휴대폰 반 시트는 접힌 칸까지만 보이게 높이를 맞춘다
    if (fb && window.matchMedia('(max-width: 699.98px)').matches) el.style.setProperty('--mv-half', `calc(${fb.offsetTop + fb.offsetHeight + 6}px + env(safe-area-inset-bottom))`);
    const barEl = body.querySelector('[data-role="wk-bar"]');
    if (barEl && barEl.clientWidth && Math.abs(barEl.clientWidth - bar.W) > 2) { bar.W = barEl.clientWidth; barEl.innerHTML = barHTML(m, bar.W); }
  };
  paint();
  fit();
  // 미리보기 띠에 공연 끝 시각을 더한다(행사 목록 /api/events 의 end). 못 받으면 띠는 그대로 둔다.
  if (preview && b.event_id && b.departure) {
    api.optional('GET', '/api/events').then((list) => {
      const e = Array.isArray(list) ? list.find((x) => x.id === b.event_id) : null;
      const bt = el.querySelector('[data-role="wk-banner-text"]');
      if (alive && e && e.end && bt) bt.textContent = previewBanner(b, e.end);
    }).catch(() => {});
  }

  const from = ph.kind === 'walk' ? start : null; // 미리보기는 출구(없으면 공연장)에서 첫 가게까지
  if (from) {
    api.route(area, from, next, 'walk').then((r) => {
      if (!alive) return;
      transit = transitOf(r);
      if (transit) {
        walkCur = transit.minutes;
        const bt = preview ? null : el.querySelector('[data-role="wk-banner-text"]');
        if (bt) bt.textContent = tt(`${next.name}까지 대중교통 추천`, `Take transit to ${next.name}`);
        const go = el.querySelector('.wk-go');
        if (go) go.innerHTML = ICON.train;
      } else if (r && Number.isFinite(r.minutes)) walkCur = r.minutes;
      if (r && !transit) dist = kmText(r.distance_km);
      (r ? r.line : []).forEach((p) => pts.push(p));
      paint(); fit();
      // 틀을 맞춘 뒤에 그어야 그리는 중 확대가 없다
      if (r) draw(r.line, 'rt', 5);
      else if (map) draw([[from.lat, from.lng], [next.lat, next.lng]], 'rt rt-approx', 4);
    }).catch(() => {});
  }
  const rem = (b.package.stops || []).filter((s) => s.index >= next.index && typeof s.lat === 'number');
  rem.slice(0, -1).forEach((s, k) => {
    api.route(area, s, rem[k + 1], 'walk').then((r) => {
      if (!alive || !r) return;
      if (Number.isFinite(r.minutes)) legs.set(s.index, r.minutes);
      draw(r.line, 'rt rt-rest', 4);
      paint();
    }).catch(() => {});
  });

  // 반 시트 ↔ 전체 시트: 손잡이·"올려서 남은 일정 보기"를 누르거나 시트를 위아래로 밀면 바뀐다.
  const setFull = (on) => { el.classList.toggle('is-full', on); el.querySelector('.mv-grab').setAttribute('aria-expanded', String(on)); if (!on) el.querySelector('.wk-sheet').scrollTop = 0; };
  el.querySelectorAll('[data-sheet-toggle]').forEach((x) => x.addEventListener('click', () => setFull(!el.classList.contains('is-full'))));
  const sheet = el.querySelector('.wk-sheet');
  let y0 = null;
  sheet.addEventListener('touchstart', (e) => { y0 = sheet.scrollTop <= 0 ? e.touches[0].clientY : null; }, { passive: true });
  sheet.addEventListener('touchend', (e) => {
    if (y0 == null) return;
    const dy = e.changedTouches[0].clientY - y0;
    if (dy < -40 && !el.classList.contains('is-full')) setFull(true);
    else if (dy > 60 && el.classList.contains('is-full')) setFull(false);
    y0 = null;
  }, { passive: true });

  body.addEventListener('click', (e) => {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.hasAttribute('data-sheet-toggle')) setFull(!el.classList.contains('is-full'));
    else if (t.hasAttribute('data-qr-open')) openQrSheet(b);
    else if (t.hasAttribute('data-move-back')) undoMove(b.booking_id);
    else if (t.hasAttribute('data-move-arrive')) {
      const i = Number(t.dataset.moveArrive);
      const s = (b.package.stops || []).find((x) => x.index === i);
      stepMove(b.booking_id, (v) => {
        if (ph.kind === 'stay' && !v.left.includes(next.index)) v.left.push(next.index);
        if (!v.arrived.some((a) => a.i === i)) v.arrived.push({ i, at: new Date().toISOString() });
      });
      if (s) toast(tt(`${s.name}에 도착했어요`, `Arrived at ${s.name}`));
    } else if (t.hasAttribute('data-move-advance')) {
      stepMove(b.booking_id, (v) => {
        if (ph.kind === 'walk') v.arrived.push({ i: next.index, at: new Date().toISOString() });
        else v.left.push(next.index);
      });
      toast(ph.kind === 'walk' ? tt(`${next.name}에 도착했어요`, `Arrived at ${next.name}`) : tt('다음 곳으로 출발해요', 'Off to the next place'));
    } else if (t.hasAttribute('data-move-undo')) {
      updateMove(b.booking_id, (v) => { v.plan = null; });
    } else if (t.hasAttribute('data-move-late')) {
      const text = tt(`안녕하세요, 오늘 ${next.name} 예약(${b.code || ''})한 ${b.nickname || '일행'}입니다. 조금 늦게 도착할 것 같아요.`, `Hi, this is ${b.nickname || 'our group'} (booking ${b.code || ''}). We will be a little late to ${next.name}.`);
      const done = () => toast(tt('가게에 보낼 말을 복사했어요. 문자나 메신저에 붙여 넣어 주세요.', 'Copied a message for the shop. Paste it into a text or chat.'));
      if (navigator.share) navigator.share({ text }).catch(() => {});
      else if (navigator.clipboard) navigator.clipboard.writeText(text).then(done, () => toast(text));
      else toast(text);
    }
  });

  const ro = 'ResizeObserver' in window ? new ResizeObserver(() => { const be = body.querySelector('[data-role="wk-bar"]'); if (be && be.clientWidth && Math.abs(be.clientWidth - bar.W) > 2) paint(); }) : null;
  if (ro) ro.observe(body);
  // 내 실시간 위치(누른 뒤에만): 파란 점 + 정확도 원, "내 위치로". 근처 판정이 바뀔 때만 시트를 다시 그린다.
  const perkPins = mountPerkPins(map, b); // 지쿠·배라 말풍선(#720)
  const dot = attachDot(map, { pin: () => partnerPinHTML(b.package), onPinClose: dismissPin }); // 점 위 작은 제휴 광고(#645)
  const locCtl = mountLocCtl(el.querySelector('[data-walk-loc]'), map);
  let nearKey = '';
  const offLoc = onLoc(() => {
    el.classList.toggle('has-live', !!locFix());
    const nx = afterStop(b, next);
    const k = preview ? '' : ph.kind === 'walk' ? (isNear(next) ? `${next.index}` : '') : (nx && isNear(nx) ? `${nx.index}` : '');
    if (k !== nearKey) { nearKey = k; paint(); }
  });
  el.classList.toggle('has-live', !!locFix());
  // 가게 줄을 누르면 가게 정보(이름·가격·도착·다음 곳·리뷰 링크)를 띄운다(12-19 사장님). 닫기는 시트의 ✕
  let placeHost = null;
  // 예약 스냅숏 가게(index·eta·category)를 가게 시트가 읽는 모양(order·arrive·biz·legs)으로 바꾼다(12-19: 이름만 나오던 것)
  const sheetPkg = () => {
    const list = ((b.package && b.package.stops) || []).filter((x) => typeof x.lat === 'number' && typeof x.lng === 'number');
    // 이 기기에 원래 코스(계획 때 받은 패키지)가 남아 있으면 가격(item)·카카오맵 리뷰·혼잡·머묾을 그대로 가져온다(예약 스냅숏엔 없다)
    const full = (b.package && b.package.package_id && findPackage(b.package.package_id)) || null;
    const fullStops = (full && full.stops) || [];
    const near = (x, y) => typeof y.lat === 'number' && Math.abs(y.lat - x.lat) < 0.0003 && Math.abs(y.lng - x.lng) < 0.0003;
    const stops = list.map((x, k) => {
      const nx = list[k + 1];
      const src = fullStops.find((y) => y.kind !== 'home' && (y.name === x.name || y.name_ko === x.name || near(x, y))) || {};
      const keep = {};
      ['item', 'review_url', 'real_place', 'source_url', 'congestion', 'dwell_min', 'name_ko', 'poi_kind', 'activity'].forEach((f) => { if (src[f] != null) keep[f] = src[f]; });
      // 예약에 저장한 가격(price_list·price_pay)이 있으면 시트의 item 모양으로(원래 코스가 이 기기에 없을 때)
      if (!keep.item && Number.isFinite(x.price_pay)) keep.item = { name: typeof x.item === 'string' ? x.item : '', list: x.price_list, package: x.price_pay };
      const out = { ...x, ...keep, kind: x.kind || 'alley', order: k + 1, biz: x.biz || x.category || '', arrive: x.arrive || x.eta || null };
      if (nx && x.eta && nx.eta) {
        const km = Math.hypot(nx.lat - x.lat, (nx.lng - x.lng) * Math.cos((x.lat * Math.PI) / 180)) * 111.2 * 1.3;
        const walk = Math.max(1, Math.round((km / 4.5) * 60));
        const gap = (ms(nx.eta) - ms(x.eta)) / MIN - walk;
        if (gap > 0 && out.dwell_min == null) out.dwell_min = Math.round(gap);
      }
      return out;
    });
    const legs = stops.slice(1).map((y, k) => {
      const x = stops[k];
      const km = Math.hypot(y.lat - x.lat, (y.lng - x.lng) * Math.cos((x.lat * Math.PI) / 180)) * 111.2 * 1.3;
      return { from: x.order, to: y.order, mode: 'walk', minutes: Math.max(1, Math.round((km / 4.5) * 60)), distance_km: Math.round(km * 100) / 100 };
    });
    return { ...b.package, stops, legs };
  };
  const openAt = (k) => {
    const pk = sheetPkg();
    if (!pk.stops.length) return;
    const stop = pk.stops[((k % pk.stops.length) + pk.stops.length) % pk.stops.length];
    if (!placeHost) { placeHost = document.createElement('div'); placeHost.className = 'pk-place-host wk-place-host'; el.appendChild(placeHost); }
    openPlaceSheet(stop, { anchor: placeHost, pkg: pk, idx: 0, party: b.party_size || 1, pick: false, onNext: () => openAt(stop.order) });   // 다음 가게(마지막이면 처음으로)
  };
  const openStop = (row) => {
    const i = Number(row.dataset.stopI);
    const name = row.dataset.stopName || '';
    const pk = sheetPkg();
    let k = pk.stops.findIndex((x) => x.index === i && (!name || x.name === name));
    if (k < 0) k = pk.stops.findIndex((x) => x.name === name);
    if (k < 0) k = pk.stops.findIndex((x) => x.index === i);
    if (k >= 0) openAt(k);
  };
  const onRow = (e) => {
    const row = e.target.closest && e.target.closest('.mv-row.stop[data-stop-i]');
    if (!row || !el.contains(row)) return;
    if (e.type === 'keydown' && e.key !== 'Enter' && e.key !== ' ') return;
    if (e.type === 'keydown') e.preventDefault();
    openStop(row);
  };
  el.addEventListener('click', onRow);
  el.addEventListener('keydown', onRow);
  return { refresh: paint, model: () => nightModel(b, ph, walkCur, legs, clock()), preview, watch: () => isWalking(b), dispose: () => { alive = false; el.removeEventListener('click', onRow); el.removeEventListener('keydown', onRow); if (placeHost) placeHost.remove(); offLoc(); dot(); perkPins(); locCtl(); bus.dispose(); if (ro) ro.disconnect(); if (map) map.remove(); } };
}
