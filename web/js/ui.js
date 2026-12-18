// Shared view helpers: icons, pills, honesty tags, loading / error / empty states, toasts, lazy libraries.
import { t, tt, getLang } from './i18n.js';
import { esc, hm, won, fmtDur } from './format.js';
import { homeArriveOf } from './trip.js';
import { MOCK, mockHref } from './api.js';
import { reduced, dur } from './motion.js';

// ------------------------------------------------------------------ icons (one outline set, 24 grid)
const svg = (d, extra = '') => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false"${extra}>${d}</svg>`;
export const ICON = {
  grid: svg('<path d="M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z"/>'),
  logout: svg('<path d="M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4M10 16l4-4-4-4M14 12H4"/>'),
  car: svg('<path d="M5 16v-4.5L7 7h10l2 4.5V16"/><path d="M3.5 16h17v2.5h-17z"/><circle cx="7.5" cy="18.5" r="1.4"/><circle cx="16.5" cy="18.5" r="1.4"/><path d="M5.5 11.5h13"/>'),
  split: svg('<path d="M3 12h3.5c3 0 3-6 7-6H21M6.5 12c3 0 3 6 7 6H21M6.5 12H21"/>'),
  spark: svg('<path d="M12 4v4M12 16v4M4 12h4M16 12h4"/>'),
  photo: svg('<path d="M4 8h3l2-2.5h6L17 8h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>'),
  group: svg('<circle cx="9" cy="8" r="3"/><path d="M3.5 19c.6-3 2.8-4.5 5.5-4.5s4.9 1.5 5.5 4.5"/><circle cx="17" cy="9" r="2.4"/><path d="M15.5 14.6c2.3.2 4 1.6 4.5 4.4"/>'),
  pin: svg('<path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>'),
  ticket: svg('<path d="M4 7h16v3a2 2 0 0 0 0 4v3H4v-3a2 2 0 0 0 0-4z"/><path d="M14.5 7.5v9" stroke-dasharray="1.6 2.2"/>'),
  walk: svg('<circle cx="13" cy="4.5" r="1.8"/><path d="M10 21l2-6-2.5-2.5L11 8l3 2.5 3 1"/><path d="M11 8 8 10.5V14M12 15l3 2 1 4"/>'),
  bike: svg('<circle cx="6" cy="16" r="3.5"/><circle cx="18" cy="16" r="3.5"/><path d="M6 16l4-7h5l3 7M10 9 8.5 6H7M15 9l-3 7h-6"/>'),
  run: svg('<circle cx="14.5" cy="4.5" r="1.8"/><path d="M5 20l4-4.5 2.5 1.5L13 13l-3-3 3.5-2 2.5 3.5H19M10 10 7 11.5"/>'),
  bus: svg('<rect x="5" y="4" width="14" height="13" rx="2"/><path d="M5 11h14M8 20v-3M16 20v-3"/><circle cx="8.5" cy="14" r=".6"/><circle cx="15.5" cy="14" r=".6"/>'),
  clock: svg('<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>'),
  train: svg('<rect x="6" y="3.5" width="12" height="13" rx="3"/><path d="M6 10h12M9 20l1.5-3.5M15 20l-1.5-3.5"/><circle cx="9.5" cy="13.5" r=".6"/><circle cx="14.5" cy="13.5" r=".6"/>'),
  cloud: svg('<path d="M7 18a4 4 0 0 1-.6-7.96A5.5 5.5 0 0 1 17 9a4.5 4.5 0 0 1 .5 9z"/>'),
  rain: svg('<path d="M7 15a4 4 0 0 1-.6-7.96A5.5 5.5 0 0 1 17 6a4.5 4.5 0 0 1 .5 9z"/><path d="M8.5 18.5 8 20.5M12.5 18.5 12 20.5M16.5 18.5 16 20.5"/>'),
  check: svg('<path d="M5 12.5 10 17l9-10"/>'),
  alert: svg('<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5v5.5M12 16.5v.01"/>'),
  info: svg('<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.5v.01"/>'),
  chevR: svg('<path d="M9.5 6l6 6-6 6"/>'),
  chevL: svg('<path d="M14.5 6l-6 6 6 6"/>'),
  chevD: svg('<path d="M6 9.5l6 6 6-6"/>'),
  send: svg('<path d="M4.5 12 20 4.5 16.5 20l-4-6.5z"/><path d="m12.5 13.5 7.5-9"/>'),
  tool: svg('<path d="M14.5 5.5a4 4 0 0 0-5 5L4 16l4 4 5.5-5.5a4 4 0 0 0 5-5l-2.5 2.5-2.5-.5-.5-2.5z"/>'),
  shield: svg('<path d="M12 3.5 19 6v5.5c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6z"/><path d="m9 12 2 2 4-4"/>'),
  bin: svg('<path d="M5 7h14M10 7V4.5h4V7M6.5 7l1 13h9l1-13"/>'),
  bag: svg('<path d="M6 8h12l-1 12H7z"/><path d="M9 8a3 3 0 0 1 6 0"/>'),
  refresh: svg('<path d="M19 12a7 7 0 1 1-2.1-5"/><path d="M19 4.5V8h-3.5"/>'),
  chat: svg('<path d="M5 5h14a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-7l-4.5 3.5V16H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z"/>'),
  db: svg('<ellipse cx="12" cy="6" rx="7" ry="2.8"/><path d="M5 6v12c0 1.6 3.1 2.8 7 2.8s7-1.2 7-2.8V6M5 12c0 1.6 3.1 2.8 7 2.8s7-1.2 7-2.8"/>'),
  home: svg('<path d="M4 11.5 12 5l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5h-5v5H5a1 1 0 0 1-1-1z"/>'),
  light: svg('<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"/>'),
  water: svg('<path d="M12 3.5s5.5 6.2 5.5 10a5.5 5.5 0 0 1-11 0c0-3.8 5.5-10 5.5-10z"/>'),
  toilet: svg('<path d="M7 4h10v6H7zM5 10h14a7 7 0 0 1-14 0zM9.5 17l-1 3.5h7l-1-3.5"/>'),
  store: svg('<path d="M4 9.5 5.5 4h13L20 9.5M4 9.5h16M4 9.5a2.7 2.7 0 0 0 5.3 0 2.7 2.7 0 0 0 5.4 0 2.7 2.7 0 0 0 5.3 0M5.5 12v8h13v-8M10 20v-4.5h4V20"/>'),
  coin: svg('<circle cx="12" cy="12" r="8.5"/><path d="M8 8.5l1.6 7 2.4-5.5 2.4 5.5 1.6-7M7.5 11.5h9"/>'),
  menu: svg('<path d="M4.5 7h15M4.5 12h15M4.5 17h15"/>'),
  close: svg('<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>'),
  sparkle: svg('<path d="M12 4v16M4 12h16"/>'),
  route: svg('<circle cx="6" cy="18" r="2"/><circle cx="18" cy="6" r="2"/><path d="M8 18h6a3 3 0 0 0 0-6h-4a3 3 0 0 1 0-6h6"/>'),
};

export const MODE_ICON = { walk: ICON.walk, bike: ICON.bike, run: ICON.run, bus: ICON.bus, subway: ICON.train, taxi_share: ICON.car, taxi: ICON.car };

// ------------------------------------------------------------------ congestion
const LEVELS = ['여유', '보통', '약간 붐빔', '붐빔'];
const LEVEL_EN = { 여유: 'Quiet', 보통: 'Normal', '약간 붐빔': 'Busy', 붐빔: 'Crowded' };

export function levelFromIndex(ix) {
  if (typeof ix !== 'number') return null;
  if (ix < 0.35) return '여유';
  if (ix < 0.55) return '보통';
  if (ix < 0.75) return '약간 붐빔';
  return '붐빔';
}
export function levelRank(level) { return Math.max(0, LEVELS.indexOf(level)); }
export function levelLabel(level) { return getLang() === 'en' ? (LEVEL_EN[level] || level) : level; }

/** Congestion pill from {level, index}: a coloured dot plus the word (colour is never the only cue). */
export function congestionPill(c, { withIndex = false } = {}) {
  if (!c) return '';
  const level = c.level || levelFromIndex(c.index);
  if (!level) return '';
  const ix = withIndex && typeof c.index === 'number' ? ` <span class="num">${Math.round(c.index * 100)}</span>` : '';
  return `<span class="pill cg cg-${levelRank(level) + 1}"><span class="dot" aria-hidden="true"></span>${esc(levelLabel(level))}${ix}</span>`;
}

// ------------------------------------------------------------------ honesty tags
/** sim | sample | assumed | approx | sampleData | live | forecast | timetable */
export function tag(kind) {
  const map = { sim: 'common.sim', sample: 'common.sample', assumed: 'common.assumed', approx: 'common.approx', sampleData: 'common.sampleData', live: 'common.live', forecast: 'common.forecast', timetable: 'common.timetable' };
  const cls = kind === 'live' ? 'tag tag-live' : 'tag';
  return `<span class="${cls}">${esc(t(map[kind] || kind))}</span>`;
}

// ------------------------------------------------------------------ states
export function skeleton(kind = 'list', n = 3) {
  if (kind === 'box') return '<span class="sk sk-box" aria-hidden="true"></span>';
  if (kind === 'fig') return '<span class="sk sk-fig" aria-hidden="true"></span><span class="sk sk-line" style="width:70%" aria-hidden="true"></span>';
  return Array.from({ length: n }, (_, i) => `<span class="sk sk-line" style="width:${92 - i * 11}%" aria-hidden="true"></span>`).join('');
}

/** Error block rendered inside the panel that failed, with a retry and, in live mode, a way into mock mode. */
export function errorBlock(el, err, retry) {
  // 연결 실패·시간 초과는 브라우저 원문("Failed to fetch")을 보이지 않는다
  const raw = err && (err.kind === 'network' || err.kind === 'timeout');
  const detail = !raw && err && err.detail ? (typeof err.detail === 'string' ? err.detail : (err.detail.reason || err.detail.file || '')) : '';
  const offerMock = !MOCK && err && (err.kind === 'network' || [404, 502, 503, 504].includes(err.status));
  el.innerHTML = `
    <div class="state-error" role="alert">
      <img class="malang-oops" src="assets/mascot/malang-oops.svg" alt="" width="64" height="64">
      <div class="msg"><p>${esc(err && err.message ? err.message : t('common.error'))}</p>${detail ? `<p class="detail">${esc(String(detail).slice(0, 160))}</p>` : ''}
        <div class="acts">${retry ? `<button type="button" class="btn btn-sm btn-secondary" data-retry>${esc(t('common.retry'))}</button>` : ''}
        ${offerMock ? `<a class="link small" href="${esc(mockHref(true))}">${esc(t('common.useMock'))}</a>` : ''}</div>
      </div>
    </div>`;
  const b = el.querySelector('[data-retry]');
  if (b && retry) b.addEventListener('click', retry);
}

/** mascot: true면 말랑이 비어 있어요(120px)를 위에 둔다. 기본은 그림 없이. */
export function emptyBlock(el, message, action, { mascot = false } = {}) {
  el.innerHTML = `<div class="state-empty">${mascot ? '<img class="malang-empty" src="assets/mascot/malang-empty.svg" alt="" width="120" height="120">' : ''}${message ? `<p>${esc(message)}</p>` : ''}${action ? `<div class="se-act">${action}</div>` : ''}</div>`;
}

/**
 * Standard async block: shows a skeleton, runs the fetcher, renders data or an error with retry.
 * Returns the data (or null on error).
 */
export async function loadBlock(el, fetcher, render, { skel = 'list', lines = 3, isEmpty, emptyMessage } = {}) {
  el.setAttribute('aria-busy', 'true');
  el.innerHTML = skeleton(skel, lines);
  try {
    const data = await fetcher();
    el.removeAttribute('aria-busy');
    if (isEmpty && isEmpty(data)) { emptyBlock(el, emptyMessage || '—'); return data; }
    await render(data);
    return data;
  } catch (err) {
    el.removeAttribute('aria-busy');
    console.warn('[N차로]', err);
    errorBlock(el, err, () => loadBlock(el, fetcher, render, { skel, lines, isEmpty, emptyMessage }));
    return null;
  }
}

let toastTimer = null;
export function toast(message) {
  let el = document.querySelector('.toast');
  if (!el) {
    el = document.createElement('div');
    el.className = 'toast';
    el.setAttribute('role', 'status');
    el.setAttribute('aria-live', 'polite');
    document.body.appendChild(el);
  }
  el.textContent = message;
  el.hidden = false;
  el.classList.remove('show');
  void el.offsetWidth; // restart the entrance
  el.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.classList.remove('show'); el.hidden = true; }, 3600);
}

export const modeLabel = (mode) => t(`mode.${mode}`);
export const legLabel = (mode) => t(`leg.${mode}`);
export const kindLabel = (kind) => t(`kind.${kind}`);

/** Pick the Korean or English variant of an API field ({title, title_en}, {why, why_en}). */
export function pickLang(obj, key) {
  if (!obj) return '';
  if (getLang() === 'en') return obj[`${key}_en`] || obj[key] || '';
  return obj[`${key}_ko`] || obj[key] || '';
}

/** One-line honest label for a ride home: "4인 동승 · 1인 12,300원" or what is missing. */
export function rideSummary(r) {
  if (!r) return tt('동승 없이 귀가', 'No shared ride');
  const h = r.home_plan ? homePlan({ ride_home: r, home_plan: r.home_plan }) : null;
  if (h) return h.warn ? `${h.v} · ${h.sub}` : h.v;
  if (r.needs_gender && !r.matched) return tt('성별을 고르면 같은 방향 동승 그룹을 찾아요', 'Pick a gender to find a same-direction ride group');
  if (r.matched && r.group_size > 1) return tt(`${r.group_size}인 동승`, `${r.group_size} sharing`);
  return tt('일행끼리 탑승', 'Your party only');
}

// ------------------------------------------------------------------ seats (engine: seat capacity per alley)
/** Calm sold-out note for a package, or ''. */
export function soldOutHTML(pkg, { short = false } = {}) {
  if (!pkg || !pkg.sold_out_reason) return '';
  const head = tt('이 골목은 이 시간대 자리가 찼어요', 'This alley is full at this time');
  if (short) return `<p class="soldout short">${ICON.info}<span>${esc(head)}</span></p>`;
  return `<p class="soldout">${ICON.info}<span><b>${esc(head)}</b><span class="so-why">${esc(pkg.sold_out_reason)}</span></span></p>`;
}
/** Remaining seats at an alley stop when they are worth mentioning (few left), else ''. */
export function seatsLeftText(pkg, stop) {
  const cap = pkg && pkg.meta && pkg.meta.seat_capacity;
  const code = stop && (stop.alley_code || stop.ref);
  const c = cap && code != null ? cap[String(code)] : null;
  const n = c && typeof c.remaining_seats === 'number' ? c.remaining_seats : null;
  if (n == null || n >= 300) return '';
  return n <= 0 ? tt('자리 없음', 'no seats left') : tt(`남은 자리 ${n.toLocaleString('ko-KR')}석`, `${n} seats left`);
}

// ------------------------------------------------------------------ package time span
/** The package runs from the first departure to leaving the last stop; getting home is its own time. */
export function packageSpan(pkg) {
  const stops = (pkg && pkg.stops) || [];
  if (!stops.length) return null;
  const first = stops[0];
  const out = stops.filter((s) => s.kind !== 'home');
  const last = out[out.length - 1] || first;
  const home = stops.find((s) => s.kind === 'home');
  return { start: first.depart || first.arrive, end: last.depart || last.arrive, home: home ? (homeArriveOf(pkg) || home.arrive) : null };
}
export function spanText(pkg) {
  const sp = packageSpan(pkg);
  return sp ? `${hm(sp.start)}–${hm(sp.end)}` : '';
}
export function homeArrivalText(pkg) {
  const sp = packageSpan(pkg);
  return sp && sp.home ? tt(`집 도착 ${hm(sp.home)}`, `home by ${hm(sp.home)}`) : '';
}

// ------------------------------------------------------------------ the way home (engine: last-train guarantee)
/**
 * One calm line for how this package gets you home, from pkg.home_plan:
 *   subway      "23:08까지 봉은사역 → 막차 23:56"
 *   taxi_share  "4인 동승 택시 · 1인 6,400원" + "취소되면 23:20까지 봉은사역 → 막차 23:56"
 *   taxi_solo / night_bus (after_last_train) a warning with the alternatives.
 * Returns null when the package has no home plan (older payloads, no home given).
 */
const SCHEDULE_EN = { 평일: 'weekday', '주말·공휴일': 'weekend/holiday', 토요일: 'Saturday', 일요일: 'Sunday', 공휴일: 'holiday' }; // engine/homeplan.py 가 주는 두 값

/**
 * 지하철 귀가를 시간 순서로(사용성 시험 N09: '노원 도착 23:51'과 '잠실새내역 막차 23:48'을 보고 언제 나서야 할지 헷갈림).
 * 가게에서 나설 시각 → 역 도착 한계 → 막차 → 집 도착. 값이 없는 줄은 뺀다. 두 줄 미만이면 null(예전 한 줄 안내).
 */
function subwayRows(pkg, hp, stn) {
  const stops = Array.isArray(pkg.stops) ? pkg.stops : [];
  const shops = stops.filter((x) => x && x.kind === 'alley');
  const lastShop = shops[shops.length - 1];
  const home = stops.find((x) => x && x.kind === 'home');
  const rows = [];
  if (lastShop && lastShop.depart) rows.push(tt(`${hm(lastShop.depart)} ${lastShop.name || '마지막 가게'}에서 나서기`, `${hm(lastShop.depart)} leave ${lastShop.name || 'the last stop'}`));
  if (hp.leave_by && hp.station) rows.push(tt(`${hm(hp.leave_by)}까지 ${stn(hp.station)} 도착${hp.direction ? ` (${hp.direction} 방면)` : ''}`, `${hm(hp.leave_by)} be at ${stn(hp.station)}${hp.direction ? ` (towards ${hp.direction})` : ''}`));
  if (hp.last_train) rows.push(tt(`${hp.last_train} 막차 출발`, `${hp.last_train} last train leaves`));
  if (home && home.arrive) rows.push(tt(`${hm(home.arrive)} 집 도착`, `${hm(home.arrive)} home`));
  if (lastShop && lastShop.depart && hp.leave_by) {
    const slack = Math.round((new Date(hp.leave_by) - new Date(lastShop.depart)) / 60000);
    if (Number.isFinite(slack) && slack >= 0 && slack < 5) rows.push(tt(`역까지 여유가 ${slack}분뿐이에요. 마지막 가게에서 10분 일찍 나서면 안전해요.`, `Only ${slack} min to spare. Leave the last stop 10 min early to be safe.`));
  }
  return rows.length >= 2 ? rows : null;
}

export function homePlan(pkg) {
  const hp = pkg && (pkg.home_plan || (pkg.ride_home && pkg.ride_home.home_plan));
  if (!hp || !hp.mode) return null;
  const en = getLang() === 'en';
  const r = pkg.ride_home || {};
  const stn = (s) => (s ? (en ? `${s} Stn` : `${s}역`) : '');
  const train = (p) => (p && p.station && p.last_train
    ? (p.leave_by ? tt(`${hm(p.leave_by)}까지 ${stn(p.station)} → 막차 ${p.last_train}`, `Reach ${stn(p.station)} by ${hm(p.leave_by)} · last train ${p.last_train}`)
      : tt(`${stn(p.station)} 막차 ${p.last_train}`, `Last train ${p.last_train} from ${stn(p.station)}`))
    : '');
  const trainSub = (p) => [p.direction ? tt(`${p.direction} 방면`, `towards ${p.direction}`) : null,
    p.schedule ? tt(`${p.schedule_day || p.schedule} 시간표`, `${SCHEDULE_EN[p.schedule_day || p.schedule] || p.schedule} timetable`) : null,
    typeof p.walk_min === 'number' ? tt(`역까지 걸어서 ${fmtDur(Math.round(p.walk_min))}`, `${fmtDur(Math.round(p.walk_min))} walk to the station`) : null].filter(Boolean).join(' · ');
  const alts = (hp.alternatives || []).map((a) => a.desc + (typeof a.fare_won === 'number' ? ` ${won(a.fare_won)}` : '')).filter(Boolean);
  if (hp.mode === 'long_haul') { // 지방 출발·먼 집(#375): 귀가 구간 없이 안내만
    return { mode: 'long_haul', icon: 'train', v: tt('장거리 귀가 · 막차는 앱에서 확인', 'Long trip home · check the last departure'),
      sub: (hp.long_haul && hp.long_haul.message) || '', alts: [] };
  }
  if (hp.last_train_unknown && !pkg.after_last_train) { // 막차 시간표가 없는 지역(#375): 지어내지 않는다
    const fare = typeof r.taxi_solo_won === 'number' || typeof r.fare_solo === 'number' ? r.taxi_solo_won ?? r.fare_solo : null;
    const tx = hp.taxi && typeof hp.taxi.fare_won === 'number' ? hp.taxi.fare_won : fare;
    return { mode: 'taxi_solo', icon: 'car', v: tt(`택시 귀가${tx != null ? ` · 약 ${won(tx)}` : ''}`, `Taxi home${tx != null ? ` · about ${won(tx)}` : ''}`),
      sub: tt('이 지역 지하철·버스 막차 시간표는 앱에 없어요. 대중교통으로 가면 막차를 직접 확인해 주세요.', 'We have no last-train timetable for this area. Check it yourself if you take transit.'), alts: [] };
  }
  if (pkg.after_last_train || hp.mode === 'taxi_solo' || hp.mode === 'night_bus') {
    const reason = hp.station && hp.last_train
      ? tt(`이 동선은 ${stn(hp.station)} 막차(${hp.last_train})가 끊긴 뒤에 끝나요.`, `This route ends after the last train from ${stn(hp.station)} (${hp.last_train}).`)
      : tt('이 동선은 지하철 막차가 끊긴 뒤에 끝나요.', 'This route ends after the last train.');
    const how = hp.mode === 'night_bus' ? tt('심야버스·택시로 귀가', 'Night bus or taxi home')
      : tt(`단독 택시 귀가${typeof r.taxi_solo_won === 'number' || typeof r.fare_solo === 'number' ? ` · 약 ${won(r.taxi_solo_won ?? r.fare_solo)}` : ''}`, `Taxi home alone${typeof r.taxi_solo_won === 'number' || typeof r.fare_solo === 'number' ? ` · about ${won(r.taxi_solo_won ?? r.fare_solo)}` : ''}`);
    return { mode: hp.mode, warn: true, icon: 'alert', v: tt('막차 이후 귀가', 'Home after the last train'), sub: how, reason, alts };
  }
  if (hp.mode === 'intercity' && hp.intercity && hp.intercity.hsr && Array.isArray(hp.intercity.hsr.options) && hp.intercity.hsr.options.length) {
    const hs = hp.intercity.hsr; // 고속철도 막차(#628): 출발역·열차·소요·운임 한 줄씩
    const o0 = hs.options[0];
    return { mode: 'intercity', icon: 'train', warn: false, miss: !hs.catchable, v: `${o0.origin_name}에서 ${o0.kind}로 ${hs.dest_name}까지`,
      sub: hp.intercity.message || '', rows: hs.options.map((o) => o.text).filter(Boolean), alts: [] };
  }
  if (hp.mode === 'intercity' && hp.intercity) { // 수도권 밖 집: 방면 터미널까지(#318)
    const ic = hp.intercity;
    return { mode: 'intercity', icon: 'train', v: tt(`${ic.terminal}까지 · ${ic.kind} 막차는 앱에서 확인`, `To ${ic.terminal} · check the last ${ic.kind}`),
      sub: [train(hp), ic.message].filter(Boolean).join(' · '), alts: [] };
  }
  if (hp.mode === 'subway') {
    const lm = hp.last_mile; // 내린 역 → 집 문 앞(#375)
    const door = lm && lm.mode === 'walk' ? tt(`내려서 집 앞까지 도보 ${fmtDur(Math.max(1, Math.round(lm.minutes)))}`, `${fmtDur(Math.max(1, Math.round(lm.minutes)))} walk to your door`)
      : lm && lm.mode === 'taxi' ? tt(`내려서 집 앞까지 택시 약 ${fmtDur(Math.max(1, Math.round(lm.minutes)))}${typeof lm.fare_won === 'number' ? ` · 약 ${won(lm.fare_won)}` : ''}`, `Taxi ~${fmtDur(Math.max(1, Math.round(lm.minutes)))} to your door`) : '';
    return { mode: 'subway', icon: 'train', v: train(hp), sub: [trainSub(hp), door].filter(Boolean).join(' · '), alts: [], rows: subwayRows(pkg, hp, stn) };
  }
  if (hp.mode === 'taxi_share') {
    const fb = hp.fallback;
    const fbLine = fb && fb.mode === 'subway' ? tt(`취소되면 ${train(fb)}`, `If it falls through: ${train(fb)}`)
      : (fb && fb.note ? tt(`취소되면 ${fb.note}`, `If it falls through: ${fb.note}`) : '');
    const v = r.matched && r.group_size > 1
      ? tt(`${r.group_size}인 동승 택시 · 1인 ${won(r.fare_each)}`, `${r.group_size} share a taxi · ${won(r.fare_each)} each`)
      : tt('동승 택시', 'Shared taxi');
    return { mode: 'taxi_share', icon: 'car', v, sub: fbLine, alts: [] };
  }
  return null;
}

/** Block form of homePlan() for the detail screen and the sheet. */
export function homePlanHTML(pkg) {
  const h = homePlan(pkg);
  if (!h) return '';
  if (h.rows) {
    return `<div class="home-plan hsr${h.miss ? ' warn' : ''}">
      <p class="hp-h">${ICON[h.miss ? 'alert' : h.icon] || ''}<span>${esc(h.v)}</span></p>
      <ul class="hp-hsr">${h.rows.map((r) => `<li>${esc(r)}</li>`).join('')}</ul>
      ${h.sub ? `<p class="hp-sub">${esc(h.sub)}</p>` : ''}
    </div>`;
  }
  if (h.warn) {
    return `<div class="home-plan warn">
      <p class="hp-h">${ICON.alert}<span>${esc(h.v)}</span></p>
      <p class="hp-reason">${esc(h.reason)} ${esc(h.sub)}</p>
      ${h.alts.length ? `<p class="hp-alt-h">${esc(tt('이렇게 바꿀 수 있어요', 'Other ways home'))}</p><ul class="hp-alts">${h.alts.map((a) => `<li>${esc(a)}</li>`).join('')}</ul>` : ''}
    </div>`;
  }
  return `<div class="home-plan">
    <p class="hp-h">${ICON[h.icon] || ''}<span>${esc(h.v)}</span></p>
    ${h.sub ? `<p class="hp-sub">${esc(h.sub)}</p>` : ''}
  </div>`;
}

// ------------------------------------------------------------------ bottom sheet (native <dialog>: focus trap, Esc, inert page)
const isPhone = () => matchMedia('(max-width: 719.98px)').matches;
/** 닫힘 애니메이션 중이면 취소하고 원래 자리로. */
function abortClose(dlg) {
  if (!dlg._closeAnim) return;
  const a = dlg._closeAnim;
  dlg._closeAnim = null;
  a.cancel();
  dlg.classList.remove('is-closing');
}
/** 닫기 애니메이션(휴대폰은 아래로 내려가고, 넓은 화면은 옅어진다) 뒤에 진짜로 닫는다. from: 끌어내리다 놓은 위치(px). */
function animateClose(dlg, from = 0) {
  if (!dlg.open || dlg._closeAnim) return;
  if (reduced() || !dlg.animate) { dlg._nativeClose(); return; }
  const kf = isPhone() ? [{ transform: `translateY(${from}px)` }, { transform: 'translateY(100%)' }] : [{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'translateY(12px)' }];
  dlg.classList.add('is-closing');
  const a = dlg.animate(kf, { duration: dur('--nc-dur-2', 200), easing: 'cubic-bezier(0.4, 0, 1, 1)', fill: 'forwards' });
  dlg._closeAnim = a;
  a.onfinish = () => {
    if (dlg._closeAnim !== a) return;
    dlg._closeAnim = null;
    a.cancel();
    dlg.classList.remove('is-closing');
    dlg._nativeClose();
  };
}
/** 모든 닫힘(Esc, 바깥 탭, [data-close], closeSheet)을 애니메이션으로, 위쪽 손잡이를 끌어내리면 닫기. */
function wireSheetMotion(dlg) {
  dlg._nativeClose = HTMLDialogElement.prototype.close.bind(dlg);
  dlg.close = () => animateClose(dlg);
  dlg.addEventListener('cancel', (e) => { e.preventDefault(); animateClose(dlg); });
  let drag = null;
  dlg.addEventListener('pointerdown', (e) => {
    const grip = e.target.closest && e.target.closest('.sheet-grip');
    if (!grip || !isPhone() || dlg._closeAnim) return;
    grip.setPointerCapture(e.pointerId);
    drag = { id: e.pointerId, y0: e.clientY, t0: performance.now(), dy: 0, h: dlg.offsetHeight };
    dlg.style.transition = 'none';
  });
  dlg.addEventListener('pointermove', (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    drag.dy = Math.max(0, e.clientY - drag.y0);
    dlg.style.transform = `translateY(${drag.dy}px)`;
  });
  const end = (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    const { dy, t0, h } = drag;
    drag = null;
    const v = dy / Math.max(1, performance.now() - t0); // px/ms
    dlg.style.transition = '';
    if (e.type !== 'pointercancel' && (dy > h * 0.25 || (v > 0.5 && dy > 24))) { dlg.style.transform = ''; animateClose(dlg, dy); return; }
    dlg.style.transition = `transform ${dur('--nc-dur-2', 200)}ms cubic-bezier(0.2, 0, 0, 1)`;
    dlg.style.transform = '';
    setTimeout(() => { dlg.style.transition = ''; }, dur('--nc-dur-2', 200) + 20);
  };
  dlg.addEventListener('pointerup', end);
  dlg.addEventListener('pointercancel', end);
}
/**
 * openSheet({ title, sub, body, foot }) -> the dialog element. Closes on Esc, backdrop tap or [data-close].
 * Focus returns to the element that opened it.
 */
export function openSheet({ title, sub = '', body = '', foot = '', label, key = 'main', onClose } = {}) {
  const opener = document.activeElement;
  let dlg = document.querySelector(`dialog.sheet[data-key="${key}"]`);
  if (!dlg) {
    dlg = document.createElement('dialog');
    dlg.className = 'sheet';
    dlg.dataset.key = key;
    document.body.appendChild(dlg);
    wireSheetMotion(dlg);
    dlg.addEventListener('click', (e) => {
      if (e.target === dlg || (e.target.closest && e.target.closest('[data-close]'))) dlg.close();
    });
    dlg.addEventListener('close', () => {
      if (!document.querySelector('dialog.sheet[open]')) document.documentElement.style.overflow = '';
      if (typeof dlg._onClose === 'function') { try { dlg._onClose(); } catch (e) { console.warn(e); } }
      const back = dlg._opener;
      if (back && back.isConnected && !dlg._noReturn) back.focus({ preventScroll: true });
      dlg._noReturn = false;
    });
  }
  abortClose(dlg); // 닫히는 중에 같은 시트를 다시 열면 닫힘을 취소한다
  dlg._opener = opener;
  dlg._onClose = onClose || null;
  const hid = `sheet-h-${key}`;
  dlg.setAttribute('aria-labelledby', hid);
  if (label) dlg.setAttribute('aria-label', label); else dlg.removeAttribute('aria-label');
  dlg.innerHTML = `<div class="sheet-grip" aria-hidden="true"></div>
    <div class="sheet-head"><div class="sheet-title"><h2 id="${hid}">${esc(title || '')}</h2>${sub ? `<p class="sub">${esc(sub)}</p>` : ''}</div>
      <button type="button" class="icon-btn" data-close aria-label="${esc(t('common.close'))}">${ICON.close}</button></div>
    <div class="sheet-body" tabindex="0" role="region" aria-label="${esc(title || '')}">${body}</div>${foot ? `<div class="sheet-foot">${foot}</div>` : ''}`;
  if (!dlg.open) {
    document.documentElement.style.overflow = 'hidden';
    if (typeof dlg.showModal === 'function') dlg.showModal(); else dlg.setAttribute('open', '');
  }
  dlg.querySelector('.sheet-body').scrollTop = 0;
  return dlg;
}
/** Close a sheet. `go` = true when the close comes with a navigation, so focus is not pulled back to the opener. */
export function closeSheet(key = 'main', { go = false } = {}) {
  const d = document.querySelector(`dialog.sheet[data-key="${key}"]`);
  if (d && d.open) { d._noReturn = go; d.close(); }
}

// ------------------------------------------------------------------ inline explanation toggle
let tipSeq = 0;
/** A small (i) button that shows a short explanation inline. Wired once by document-level delegation. */
export function tipHTML(text, label) {
  const id = `tip-${++tipSeq}`;
  return `<button type="button" class="tip-btn" aria-expanded="false" aria-controls="${id}" aria-label="${esc(label || tt('설명 보기', 'Explain'))}">${ICON.info}</button><span class="tip" id="${id}" role="note" hidden>${esc(text)}</span>`;
}
if (typeof document !== 'undefined' && !window.__ncTip) {
  window.__ncTip = true;
  document.addEventListener('click', (e) => {
    const b = e.target.closest && e.target.closest('.tip-btn');
    if (!b) return;
    const tip = document.getElementById(b.getAttribute('aria-controls'));
    if (!tip) return;
    const open = b.getAttribute('aria-expanded') !== 'true';
    b.setAttribute('aria-expanded', String(open));
    tip.hidden = !open;
  });
}

// ------------------------------------------------------------------ lazy libraries (pinned CDN versions)
const LIBS = {
  leaflet: {
    css: 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css',
    cssIntegrity: 'sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=',
    js: 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js',
    jsIntegrity: 'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=',
    ready: () => typeof window.L !== 'undefined',
  },
  chart: {
    js: 'https://cdn.jsdelivr.net/npm/chart.js@4.4.4/dist/chart.umd.min.js',
    ready: () => typeof window.Chart !== 'undefined',
  },
};
const loading = new Map();

const styles = new Map();
/**
 * 화면별 스타일시트를 늘 끝까지 받은 뒤에 화면을 그린다.
 * - 이미 받는 중이면 같은 약속을 기다린다(예전에는 링크가 있으면 바로 끝난 것으로 쳐서, 받기 전에 그려 글자만 늘어놓은 화면이 나왔다).
 * - 받기에 실패하면 죽은 링크를 지우고 두 번 더 시도한다(예전에는 죽은 링크가 남아 그 탭에서 다시는 받지 않았다).
 *   그래도 안 되면 화면은 막지 않는다.
 */
/** 화면별 CSS 주소: 상대 경로(css/chat.css)는 이 파일과 같은 빌드(/b/<빌드>/)에서 받는다(12-19).
 *  예전에는 문서 기준 /css/chat.css(버전 없음, 4시간 캐시)로 받아, 고친 CSS 가 새로고침해도 몇 시간씩 안 보였다. */
export function styleURL(href, base = import.meta.url) {
  if (/^([a-z]+:)?\/\//i.test(href) || href.startsWith('/')) return href;
  try { return new URL(`../${href}`, base).href; } catch { return href; }
}

export function loadStyle(href, integrity, tries = 3) {
  if (styles.has(href)) return styles.get(href);
  const done = document.querySelector(`link[data-lazy="${href}"][data-ok]`);
  if (done) return Promise.resolve();
  const p = new Promise((resolve) => {
    const attempt = (left) => {
      const l = document.createElement('link');
      l.rel = 'stylesheet';
      l.href = styleURL(href);
      l.dataset.lazy = href;
      if (integrity) { l.integrity = integrity; l.crossOrigin = ''; }
      l.onload = () => { l.dataset.ok = '1'; resolve(); };
      l.onerror = () => {
        l.remove();
        if (left > 1) setTimeout(() => attempt(left - 1), 400);
        else { styles.delete(href); resolve(); }
      };
      document.head.appendChild(l);
    };
    attempt(tries);
  });
  styles.set(href, p);
  p.then(() => { if (document.querySelector(`link[data-lazy="${href}"][data-ok]`)) return; styles.delete(href); });
  return p;
}

export function loadScript(src, integrity) {
  if (loading.has(src)) return loading.get(src);
  const p = new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = src;
    s.async = true;
    if (integrity) { s.integrity = integrity; s.crossOrigin = ''; }
    s.onload = () => resolve();
    s.onerror = () => { loading.delete(src); reject(new Error(`load failed: ${src}`)); };
    document.head.appendChild(s);
  });
  loading.set(src, p);
  return p;
}

/** Load named libraries ('leaflet', 'chart') once. Never throws: views check leafletReady()/chartReady(). */
export async function ensureLibs(names = []) {
  await Promise.all(names.map(async (n) => {
    const lib = LIBS[n];
    if (!lib || lib.ready()) return;
    try {
      await Promise.all([lib.css ? loadStyle(lib.css, lib.cssIntegrity) : null, loadScript(lib.js, lib.jsIntegrity)]);
    } catch (e) { console.warn('[N차로] 라이브러리를 불러오지 못했습니다', n, e); }
  }));
  if (names.includes('leaflet')) guardLeaflet(window.L);
}

/**
 * 지도를 지운 뒤 늦게 도는 Leaflet 내부 처리(확대 애니메이션 끝, 다시 그리기 프레임)가 `this._map.getZoom()` 으로 터지지 않게 막는다
 * (사용성 시험 N11: 12명, "Cannot read properties of null (reading 'getZoom')", 상담→상세 전환 중). 지도가 떨어진 층은 그냥 건너뛴다.
 * 진짜 Leaflet 에만 건다(카카오 호환 층은 L.Renderer 가 없다). 한 번만.
 */
export function guardLeaflet(L) {
  if (!L || !L.Renderer || L.__nchaloGuard) return;
  L.__nchaloGuard = true;
  const wrap = (C, names) => {
    if (!C || !C.prototype) return;
    names.forEach((k) => {
      const f = C.prototype[k];
      if (typeof f !== 'function') return;
      const pub = k[0] !== '_'; // 공개 메서드(update·redraw)는 원래처럼 자기 자신을 돌려 이어 쓰기를 깨지 않는다
      C.prototype[k] = function guarded(...a) { return this._map ? f.apply(this, a) : (pub ? this : undefined); };
    });
  };
  wrap(L.Renderer, ['_onZoom', '_update', '_updateTransform', '_onZoomEnd', '_onAnimZoom', '_reset']);
  wrap(L.Canvas, ['_update', '_redraw', '_onZoom', '_updatePaths']);
  wrap(L.SVG, ['_update', '_onZoom']);
  wrap(L.GridLayer, ['redraw', '_resetView', '_animateZoom', '_onMoveEnd', '_update', '_updateLevels', '_resetGrid']);
  wrap(L.Marker, ['_animateZoom', 'update', '_updateZIndex']);
  wrap(L.DivOverlay, ['update', '_updatePosition', '_animateZoom', '_updateLayout']);
  wrap(L.ImageOverlay, ['_animateZoom', '_reset']);
  wrap(L.Path, ['redraw', '_reset', '_update']);
  wrap(L.Control && L.Control.Layers, ['_checkDisabledLayers']);
}
