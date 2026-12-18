// 날짜 고르기(#633): 예약은 미리 하니 온보딩 1단계와 홈 탑승권이 같은 날짜 줄을 쓴다.
// 오늘, 내일, 그다음 12일을 "20일 토"처럼 보여 주는 밑줄 선택 줄 하나(칩·알약 없음). 값은 'YYYY-MM-DD'(한국 날짜)이고 앱 상태 form.date 에 둔다.
// 화면 없이 계산하는 부분(날짜 목록, 그날 끝나는 공연 거르기, 시작 시각, 실시간 사용 여부)은 순수 함수라 node 로 시험한다.
import { tt, getLang } from './i18n.js';
import { esc, dayKey, dateLabel } from './format.js';

export const DAYS = 14;               // 오늘, 내일, 그다음 12일
const DAY_MS = 86400000;
export const LIVE_SOON_MIN = 60;      // 시작이 이 분 안일 때만 실시간 값(서버 engine/plan_when.py 와 같은 값)
const WD_KO = ['일', '월', '화', '수', '목', '금', '토'];
const WD_EN = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

export const todayKey = (now = Date.now()) => dayKey(new Date(now).toISOString());
const noon = (key) => new Date(`${key}T12:00:00+09:00`);
const addDays = (key, n) => dayKey(new Date(noon(key).getTime() + n * DAY_MS).toISOString());

/** 날짜 목록: [{key, day, wd, label, sub, weekend}]. label 은 오늘·내일·20일, sub 은 요일(토·일은 weekend). */
export function dateOptions(now = Date.now(), n = DAYS) {
  const t0 = todayKey(now);
  const en = getLang() === 'en';
  return Array.from({ length: n }, (_, i) => {
    const key = addDays(t0, i);
    const d = noon(key);
    const dow = Number(new Date(d.getTime() + 9 * 3600000).getUTCDay());
    const day = Number(key.slice(8, 10));
    const label = i === 0 ? tt('오늘', 'Today') : i === 1 ? tt('내일', 'Tmrw') : en ? String(day) : `${day}일`;
    return { key, day, i, label, sub: (en ? WD_EN : WD_KO)[dow], weekend: dow === 0 || dow === 6, dow };
  });
}

/** 저장된 날짜가 지났거나 범위 밖이면 오늘로. */
export function activeDate(form, now = Date.now()) {
  const t0 = todayKey(now);
  const d = form && form.date;
  if (typeof d !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(d) || d < t0 || d > addDays(t0, DAYS - 1)) return t0;
  return d;
}
export const isFuture = (key, now = Date.now()) => !!key && key > todayKey(now);

/** "12월 20일 (토)" */
export const whenText = (key) => dateLabel(`${key}T12:00:00+09:00`);
/** 화면 제목용: 오늘이면 "오늘 밤", 아니면 "12월 20일 (토)". */
export const nightText = (key, now = Date.now()) => (key === todayKey(now) ? tt('오늘 밤', 'Tonight') : whenText(key));

/** 끝난 지 이만큼 지나면 목록에서 뺀다. 방금 끝나 나오는 사람은 그대로 고를 수 있게 30분은 남긴다. */
export const ENDED_GRACE_MIN = 30;
const demoEv = (e) => !!e && (e.is_demo === true || e.source === 'demo');
/** 끝 시각을 믿을 수 있나(공연 목록이 날짜만 준 공연은 아니다). */
const endKnown = (e) => !(e.times_known === false && e.source !== 'sample' && e.source !== 'demo' && !e.is_demo);
/** 이미 끝난 공연인가(끝 + 30분이 지금보다 앞). 시연 행사와 끝 시각을 모르는 공연은 빼지 않는다. */
export function isOver(e, now = Date.now()) {
  if (!e || !e.end || demoEv(e) || !endKnown(e)) return false;
  const t = new Date(e.end).getTime();
  return Number.isFinite(t) && t < now - ENDED_GRACE_MIN * 60000;
}
/** 끝났지만 아직 30분 안: "방금 끝남"으로 보인다. */
export function justEnded(e, now = Date.now()) {
  if (!e || !e.end || !endKnown(e)) return false;
  const t = new Date(e.end).getTime();
  return Number.isFinite(t) && t <= now && !isOver(e, now);
}

/** 그날 끝나는 공연(이미 끝난 지 30분 넘은 공연은 뺀다). 시연 행사(끝이 오늘 밤)도 같은 규칙. 끝 시각 순. */
export function eventsOn(events, key, now = Date.now()) {
  return (events || []).filter((e) => e && e.end && dayKey(e.end) === key && !isOver(e, now)).sort((a, b) => new Date(a.end) - new Date(b.end) || String(a.id).localeCompare(String(b.id)));
}
/** 찾기: 이름·공연장·구가 들어가는 공연 중 그날 끝나는 것만. 낱말이 없으면 그날 전부. */
export function searchOn(events, key, q, text = (e) => `${e.title || ''} ${e.venue_name || ''} ${e.hall || ''} ${e.gu || ''}`, now = Date.now()) {
  const s = String(q || '').trim().toLowerCase();
  const rows = eventsOn(events, key, now);
  return s ? rows.filter((e) => text(e).toLowerCase().includes(s)) : rows;
}
/** 날짜별 공연 수(날짜 줄 아래 안내용). */
export function countByDay(events) {
  const m = new Map();
  for (const e of events || []) if (e && e.end && !isOver(e)) { const k = dayKey(e.end); m.set(k, (m.get(k) || 0) + 1); }
  return m;
}

/** 'YYYY-MM-DD' + 'HH:MM' → 한국 시각 ISO. */
export const startIso = (key, hhmm = '21:00') => `${key}T${/^\d{2}:\d{2}$/.test(hhmm) ? hhmm : '21:00'}:00+09:00`;
/** 공연 없이 시작 시각 기본값: 오늘이면 지금(10분 올림), 다른 날은 21:00. */
export function defaultTime(key, now = Date.now()) {
  if (key !== todayKey(now)) return '21:00';
  const [h, m] = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date(now)).split(':').map(Number);
  const s = Math.ceil((h * 60 + m) / 10) * 10;
  return s >= 1440 ? '23:50' : `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}
/** 오늘인데 이미 지난 시각이면 지금으로 올린다. */
export function clampTime(key, hhmm, now = Date.now()) {
  const floor = defaultTime(key, now);
  return key === todayKey(now) && hhmm < floor ? floor : hhmm;
}

/** 실시간 값(따릉이 대수, 지하철 도착, 지금 혼잡)을 써도 되나: 시작이 60분 안이고 시작한 지 12시간이 안 됐을 때만. */
export function liveOk(startISO, now = Date.now()) {
  const t = new Date(startISO).getTime();
  if (!Number.isFinite(t)) return false;
  const m = (t - now) / 60000;
  return m <= LIVE_SOON_MIN && m >= -720;
}
/** 예약한 날의 밤인가(오늘 밤이거나 04시 전의 이어진 밤). 지난 날은 true: 막지 않고 시간으로만 판단한다. */
export function isCourseNight(dateKey, now = Date.now()) {
  if (!dateKey) return true;
  const night = dayKey(new Date(now - 4 * 3600000).toISOString());
  return dateKey <= night;
}

// ------------------------------------------------------------------ 화면: 날짜 줄
/** 밑줄 선택 줄. 7칸씩 두 줄(휴대폰 390px에서도 글자 15px 이상으로 한 칸에 "20일 / 토"가 들어간다). */
export function dateRowHTML(value, { now = Date.now(), name = 'dp', label = tt('날짜', 'Date'), counts = null } = {}) {
  const cur = activeDate({ date: value }, now);
  return `<div class="dp" role="radiogroup" aria-label="${esc(label)}" data-dp="${esc(name)}">${dateOptions(now).map((o) => {
    const on = o.key === cur;
    const c = counts && counts.get(o.key);
    const aria = `${whenText(o.key)}${counts ? (c ? tt(`, 공연 ${c}개`, `, ${c} shows`) : tt(', 공연 없음', ', no shows')) : ''}`;
    return `<button type="button" class="dp-d${on ? ' is-on' : ''}${o.weekend ? (o.dow === 0 ? ' is-sun' : ' is-sat') : ''}" role="radio" aria-checked="${on}" tabindex="${on ? 0 : -1}" data-date="${o.key}" aria-label="${esc(aria)}"><span class="dp-n">${esc(o.label)}</span><span class="dp-w">${esc(o.sub)}</span></button>`;
  }).join('')}</div>`;
}

/** 날짜 줄을 붙인다. 누르거나 화살표 키로 고르면 onPick(key). */
export function wireDateRow(root, onPick) {
  const row = root.querySelector('.dp');
  if (!row) return null;
  const btns = () => [...row.querySelectorAll('.dp-d')];
  const set = (b) => {
    btns().forEach((x) => { const on = x === b; x.classList.toggle('is-on', on); x.setAttribute('aria-checked', String(on)); x.tabIndex = on ? 0 : -1; });
    onPick(b.dataset.date);
  };
  row.addEventListener('click', (e) => { const b = e.target.closest('.dp-d'); if (b && b.getAttribute('aria-checked') !== 'true') set(b); });
  row.addEventListener('keydown', (e) => {
    const k = { ArrowRight: 1, ArrowDown: 7, ArrowLeft: -1, ArrowUp: -7 }[e.key];
    if (!k) return;
    const all = btns();
    const i = all.findIndex((x) => x.tabIndex === 0);
    const nx = all[i + k];
    if (!nx) return;
    e.preventDefault();
    set(nx);
    nx.focus();
  });
  return row;
}

/** 그 시각이 속한 밤(04시 전은 전날)이 토·일인가. 서버 시간표 값이 없을 때 막차 어림에만 쓴다(공휴일은 서버가 안다). */
export function isWeekendNight(iso) {
  const t = new Date(iso).getTime();
  const d = new Date((Number.isFinite(t) ? t : Date.now()) + 5 * 3600000).getUTCDay();
  return d === 0 || d === 6;
}
/** 시작 시각 ISO가 오늘 이후 날짜인가(실시간 값을 숨기는 기준). */
export const isFutureStart = (iso, now = Date.now()) => !!iso && dayKey(iso) > todayKey(now);
