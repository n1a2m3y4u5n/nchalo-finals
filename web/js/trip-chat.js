// 예약 상세·AI 상담 탭에서 "내 일정 AI에게 묻기"를 쓰는 공용 순수 도우미와 스타일.
// DOM·지도 없이 Node 단위 테스트로 검증할 수 있게 순수 함수를 먼저 둔다.
import { esc, hm, dayKey } from './format.js';
import { ICON } from './ui.js';
import { departOf, homeArriveOf, startNameOf, courseDateOf } from './trip.js';
import { isFuture, todayKey } from './date-pick.js';
import { lastTrainBlock, dayText } from './my-ticket.js';
import { partitionBookings } from './my-list.js';
import { labelForName } from './place-label.js';

/** 출발 전·예약 상세에서 바로 누를 수 있는 질문 4개(평문 버튼). 답은 서버(/api/concierge)가 만든다. */
export const PRE_TRIP_ASKS = [
  ['depart', '몇 시에 어디서 출발해요?', '몇 시에 어디서 출발해요?'],
  ['last_train', '막차는 몇 시예요?', '막차는 몇 시예요?'],
  ['rain', '비 오면 어떻게 해요?', '비 오면 어떻게 해요?'],
  ['swap', '한 곳만 바꾸고 싶어요', '한 곳만 바꾸고 싶어요'],
];

const STYLE_ID = 'nc-trip-chat-css';
const CSS = `
/* 예약 상세 "AI에게 내 일정 묻기" 단추 */
.mn-ai-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 8px;
  width: 100%; min-height: 52px; padding: 0 18px;
  border: 0; border-radius: 14px;
  background: var(--nc-btn2-bg, #fff); color: var(--nc-btn2-ink, var(--nc-text));
  box-shadow: inset 0 0 0 1px var(--nc-btn2-line, #e1e5ec), 0 3px 0 var(--nc-btn2-line, #e1e5ec), 0 2px 6px rgba(18, 26, 51, 0.06);
  transition: background-color var(--nc-dur-1, 120ms), transform var(--nc-dur-1, 120ms) var(--nc-ease-out, ease-out), box-shadow var(--nc-dur-1, 120ms) var(--nc-ease-out, ease-out);
  font: inherit; font-size: 16px; line-height: 1.4; font-weight: 700;
  cursor: pointer; white-space: nowrap;
}
/* 보조 버튼과 같은 입체감(buttons.css .btn-secondary): 흰 면 + 회색 받침, 누르면 2px 내려간다 */
.mn-ai-btn:hover { background: var(--nc-btn2-bg-pressed, #f4f6f9); }
.mn-ai-btn:active { transform: translateY(2px); background: var(--nc-btn2-bg-pressed, #f4f6f9); box-shadow: inset 0 0 0 1px var(--nc-btn2-line, #e1e5ec), 0 1px 0 var(--nc-btn2-line, #e1e5ec); }
@media (prefers-reduced-motion: reduce) { .mn-ai-btn:active { transform: none; } }
.mn-ai-btn:focus-visible { outline: 2px solid var(--nc-accent); outline-offset: 2px; }
.mn-ai-btn .ico { width: 20px; height: 20px; flex: none; color: var(--nc-accent-ink); }

/* 예약 상세에서 여는 AI 대화 시트: 전체 화면 위에 고정(휴대폰 바텀시트 · PC 오른쪽 패널) */
.ai-layer.is-detail-chat { position: fixed; inset: 0; z-index: 1100; }
.ai-layer.is-detail-chat .ai-head h2 { color: var(--nc-text); }
.ai-layer.is-detail-chat .ai-pin { background: var(--nc-surface-2); border-color: var(--nc-border); }
.ai-layer.is-detail-chat .ai-pin-top { color: var(--nc-text-sub); }
.ai-layer.is-detail-chat .ai-pin-top b { color: var(--nc-text); }
.ai-layer.is-detail-chat .ai-pin-line { color: var(--nc-text-sub); }
.ai-layer.is-detail-chat .ai-pin-line b { color: var(--nc-text); }
.ai-layer.is-detail-chat .ai-say p { margin: 0; white-space: pre-wrap; word-break: keep-all; overflow-wrap: anywhere; }
.ai-layer.is-detail-chat .ai-me { background: var(--nc-accent-fill); }
.ai-layer.is-detail-chat .ai-input input { background: var(--nc-surface-2); color: var(--nc-text); }
.ai-layer.is-detail-chat .ai-input button { background: var(--nc-accent-fill); box-shadow: none; }
@media (min-width: 1024px) {
  .ai-layer.is-detail-chat .ai-panel { width: 460px; box-shadow: -1px 0 0 var(--nc-border); }
  .ai-layer.is-detail-chat .ai-scrim { right: 460px; }
}
@media (min-width: 1400px) {
  .ai-layer.is-detail-chat .ai-panel { width: 480px; }
  .ai-layer.is-detail-chat .ai-scrim { right: 480px; }
}

/* AI 상담 탭 상단 한 줄: 예약한 일정으로 전환 / 새 동선 짜기 복귀 */
.ac-trip-bar { border-bottom: 1px solid var(--nc-border); background: var(--nc-surface); }
.ac-trip-bar[hidden] { display: none; }
.ac-trip-btn, .ac-trip-on {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  width: min(100%, calc(var(--ac-col, 720px) + 32px)); margin: 0 auto;
  min-height: 48px; padding: 10px 16px; box-sizing: border-box;
  font: inherit; font-size: 15px; line-height: 1.45; color: var(--nc-text);
}
.ac-trip-btn {
  border: 0; background: transparent; text-align: left; cursor: pointer;
}
.ac-trip-btn:hover { background: var(--nc-surface-2); }
.ac-trip-btn:focus-visible, .ac-trip-back:focus-visible { outline: 2px solid var(--nc-accent); outline-offset: -2px; }
.ac-trip-btn-t { flex: 1 1 auto; min-width: 0; word-break: keep-all; overflow-wrap: anywhere; }
.ac-trip-btn-t b { display: inline-block; color: var(--nc-accent-ink); font-weight: 700; white-space: nowrap; }
.ac-trip-btn .ico { flex: none; width: 18px; height: 18px; color: var(--nc-accent-ink); }
.ac-trip-cur { flex: 1 1 auto; min-width: 0; font-weight: 600; color: var(--nc-text); word-break: keep-all; }
.ac-trip-back {
  flex: none; min-height: 44px; padding: 0 4px; border: 0; background: none;
  font: inherit; font-size: 15px; font-weight: 700; color: var(--nc-accent-ink);
  cursor: pointer; white-space: nowrap; text-decoration: underline; text-underline-offset: 3px;
}
`;

export function ensureTripChatStyle() {
  if (typeof document === 'undefined' || document.getElementById(STYLE_ID)) return;
  const s = document.createElement('style');
  s.id = STYLE_ID;
  s.textContent = CSS;
  document.head.appendChild(s);
}

const okT = (iso) => !!iso && !Number.isNaN(new Date(iso).getTime());
const shortShop = (name) => String(name || '').replace(/^\S+\s(?=\S)/, (w) => (/^(방이|송리단|석촌|잠실)\s$/.test(w) ? '' : w));

/** 이 예약이 미래 날짜(오늘 이후)인지. date-pick.js isFuture 를 그대로 쓴다. */
export function isFutureBooking(b, now = Date.now()) {
  if (!b) return false;
  return isFuture(courseDateOf(b), now);
}

/** 실시간 위치(geolocation)를 붙여도 되는지: 미래 날짜 예약이면 생략한다. */
export function shouldUsePosition(b, now = Date.now()) {
  return !isFutureBooking(b, now);
}

/** 예약만으로 시트 상단 요약(날짜·출발 시각 · 도착/막차 · 들를 곳 한 줄)을 계산한다. 이동 중 모델 없이 동작한다. */
export function bookingPinnedData(b, now = Date.now()) {
  const p = (b && b.package) || {};
  const t0 = departOf(b);
  const future = isFutureBooking(b, now);
  const day = t0
    ? (!future && dayKey(t0) === todayKey(now) ? '오늘' : dayText(t0))
    : '';
  const left = t0 ? `${day ? `${day} ` : ''}${hm(t0)} 출발` : '예약한 일정';
  const homeArr = homeArriveOf(b);
  const homeName = p.home && p.home.name ? (p.home.name === '집' ? '집' : labelForName(p.home.name)) : '';
  const lt = lastTrainBlock(b);
  let right = '';
  if (okT(homeArr)) right = homeName ? `${hm(homeArr)} ${homeName} 도착` : `${hm(homeArr)} 도착`;
  else if (lt && lt.time) right = `${lt.time} 막차`;

  const parts = (p.stops || []).map((s) => {
    const t = okT(s && s.eta) ? `${hm(s.eta)} ` : '';
    return `${t}${shortShop(s && s.name)}`.trim();
  }).filter(Boolean);
  if (lt && lt.time) parts.push(`${lt.time} 막차`);
  return { left, right, parts, future };
}

/** 예약 상세 대화 시트 상단 고정 요약 HTML(이동 중 모델·실시간 위치 없이 동작). */
export function bookingPinnedHTML(b, now = Date.now()) {
  const d = bookingPinnedData(b, now);
  return `<div class="ai-pin">
    <p class="ai-pin-top num"><b>${esc(d.left)}</b>${d.right ? `<span>${esc(d.right)}</span>` : ''}</p>
    ${d.parts.length ? `<p class="ai-pin-line num">${d.parts.map((x, i) => (i === 0 ? `<b>${esc(x)}</b>` : esc(x))).join('<span aria-hidden="true">  ·  </span>')}</p>` : ''}
  </div>`;
}

/** 예약 상세 화면 상단 "AI에게 내 일정 묻기" 단추 HTML. 취소된 예약에는 붙이지 않는다. */
export function detailAiButtonHTML(b) {
  if (!b || b.status === 'cancelled') return '';
  return `<button type="button" class="mn-ai-btn" data-ai-open>${ICON.chat}<span>AI에게 내 일정 묻기</span></button>`;
}

/** 오늘 또는 다가오는 활성 예약 중 가장 가까운 하나. 없으면 null. */
export function pickActiveBooking(bookings, now = Date.now()) {
  if (!Array.isArray(bookings) || !bookings.length) return null;
  const { active } = partitionBookings(bookings, now);
  return active.find((b) => b && (b.status === 'confirmed' || b.status === 'in_progress')) || null;
}

/** "12월 19일" 형식의 한국어 월·일(날짜 키나 ISO에서). */
function monthDayKo(b) {
  const cd = courseDateOf(b);
  if (cd && /^\d{4}-\d{2}-\d{2}$/.test(cd)) {
    const m = Number(cd.slice(5, 7));
    const d = Number(cd.slice(8, 10));
    if (m >= 1 && d >= 1) return `${m}월 ${d}일`;
  }
  const t0 = departOf(b);
  if (okT(t0)) {
    const kst = new Date(new Date(t0).getTime() + 9 * 3600000);
    return `${kst.getUTCMonth() + 1}월 ${kst.getUTCDate()}일`;
  }
  return '';
}

/** "12월 19일 잠실 → 마곡" 형식의 짧은 예약 요약. */
export function bookingBannerSummary(b) {
  if (!b) return '';
  const p = b.package || {};
  const md = monthDayKo(b);
  const start = startNameOf({ event_id: b.event_id, area: p.area, venue: p.origin && p.origin.name });
  const rawHome = p.home && p.home.name ? String(p.home.name).trim() : '';
  const home = rawHome ? (rawHome === '집' ? '집' : labelForName(rawHome)) : '';
  const route = home ? `${start} → ${home}` : start;
  return [md, route].filter(Boolean).join(' ');
}

/** AI 상담 탭 상단 한 줄 문구: "예약한 일정에 대해 물어볼까요? 12월 19일 잠실 → 마곡". */
export function bookingBannerText(b) {
  const summary = bookingBannerSummary(b);
  return summary ? `예약한 일정에 대해 물어볼까요? ${summary}` : '예약한 일정에 대해 물어볼까요?';
}

/** AI 상담 탭 상단 전환 줄 HTML. activeMode=true 면 "새 동선 짜기" 복귀 줄을 그린다. */
export function conciergeTripBarHTML(b, { activeMode = false } = {}) {
  if (!b) return '';
  const summary = bookingBannerSummary(b);
  if (activeMode) {
    return `<div class="ac-trip-on">
      <span class="ac-trip-cur">${esc(summary ? `${summary} 일정` : '예약한 일정')}</span>
      <button type="button" class="ac-trip-back" data-role="trip-exit">새 동선 짜기</button>
    </div>`;
  }
  return `<button type="button" class="ac-trip-btn" data-role="trip-enter">
    <span class="ac-trip-btn-t">예약한 일정에 대해 물어볼까요? <b>${esc(summary)}</b></span>${ICON.chevR}
  </button>`;
}
