// 예약 뒤 시간 변경 요청 (#670): 손님이 가게 사장님에게 "도착을 30분 늦춰도 될까요?"를 보내고, 사장님이 #/shop 에서 수락·거절한다.
// 예약(코스·가격·막차·다른 가게 시각)은 바뀌지 않는다. 그래서 손님 화면에도 그 말을 함께 둔다.
// 서버: POST/GET /api/bookings/{id}/change-requests, GET /api/shop/change-requests, POST /api/shop/change-requests/{rid} (contracts/api.md).
// 이 기기에만 예약이 있는 모드(서버 예약 API 없음)에서는 보내지 않고 칸을 숨긴다.
// #703: 요청은 AI 비서(이동 중 화면 'AI에게 묻기')에서 "1차 30분 늦게"처럼 말하면 확인 카드로 보낸다. 내 예약 상세 칸은 요청이 있을 때만 상태를 보인다.
import { tt } from './i18n.js';
import { esc, hm, people } from './format.js';
import { toast } from './ui.js';
import { askChange, myChangeRequests, answerChange, isLocal } from './booking.js';
import { ordinal } from './trip.js';

const STEPS = [-30, -15, 15, 30, 45, 60];
const STYLE_ID = 'cr-css';
const CSS = `
.cr{margin:16px 0 0;padding:16px;border-radius:16px;background:var(--nc-surface);box-shadow:inset 0 0 0 1px var(--nc-border)}
.cr-h{margin:0;font-size:17px;font-weight:800}
.cr-sub{margin:4px 0 12px;font-size:15px;color:var(--nc-text-2,#4e5968);word-break:keep-all}
.cr-list{list-style:none;margin:0 0 12px;padding:0;display:grid;gap:8px}
.cr-list li{display:grid;gap:2px;padding:10px 12px;border-radius:12px;background:var(--nc-surface-2)}
.cr-st{font-size:14px;font-weight:700}
.cr-st.pending{color:#b25e00}.cr-st.accepted{color:#0b7a4b}.cr-st.declined{color:#c0392b}
.cr-form{display:grid;gap:14px}
.cr-form fieldset{border:0;margin:0;padding:0;display:grid;gap:8px}
.cr-form legend{font-size:15px;font-weight:700;margin-bottom:6px}
.cr-form input[type=text]{min-height:48px;padding:0 12px;border-radius:12px;border:1px solid var(--nc-border-strong);font-size:16px}
.cr-shop{margin:0 0 14px;padding:14px;border-radius:14px;background:#FFF4E5;box-shadow:inset 0 0 0 1px #FFD8A8}
.cr-shop h2{margin:0 0 8px;font-size:17px}
.cr-shop ul{list-style:none;margin:0;padding:0;display:grid;gap:10px}
.cr-shop li{display:grid;gap:6px;padding:12px;border-radius:12px;background:#fff}
.cr-shop .cr-act{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.cr-when{font-size:17px;font-weight:800}
.cr-note{font-size:15px;color:#4e5968}
.cr-mark{display:block;font-size:14px;font-weight:700;color:#0b7a4b}
.cr-ai{display:grid;gap:10px;margin-top:8px;padding:12px;border-radius:14px;background:var(--nc-surface-2,#f2f4f6)}
.cr-ai .chip-wrap{display:flex;flex-wrap:wrap;gap:6px}
.cr-ai-l{font-size:14px;font-weight:700}
.cr-ai-n{margin:0;font-size:13px;color:#6b7684;word-break:keep-all}
`;
function ensureStyle() {
  if (typeof document === 'undefined' || document.getElementById(STYLE_ID)) return;
  const s = document.createElement('style');
  s.id = STYLE_ID;
  s.textContent = CSS;
  document.head.appendChild(s);
}

/** "30분 늦게" / "15분 일찍" */
export const shiftText = (m) => (m > 0 ? tt(`${m}분 늦게`, `${m} min later`) : tt(`${-m}분 일찍`, `${-m} min earlier`));
export const statusText = (s) => ({ pending: tt('사장님 답을 기다려요', 'Waiting for the shop'), accepted: tt('사장님이 수락했어요', 'The shop said yes'), declined: tt('사장님이 어렵다고 했어요', 'The shop said no'), replaced: tt('새 요청으로 바뀜', 'Replaced') }[s] || s);
const whenText = (r) => (r.eta && r.want_at ? `${hm(r.eta)} → ${hm(r.want_at)}` : shiftText(r.minutes));

/** 이 예약에서 시간을 물어볼 수 있는 가게(가게가 있고 아직 체크인 전). */
export function askableStops(b) {
  if (!b || !['confirmed', 'in_progress'].includes(b.status)) return [];
  const done = new Set((b.checkins || []).map((c) => c.stop_index));
  return ((b.package && b.package.stops) || []).filter((s) => s && s.shop_id && !done.has(s.index));
}

/** 손님 칸 HTML. reqs = 서버 요청 목록(최근 것부터). */
export function customerHTML(b, reqs) {
  ensureStyle();
  const stops = (b.package && b.package.stops) || [];
  const nameOf = (i) => (stops.find((s) => s.index === i) || {}).name || '';
  const shown = (reqs || []).filter((r) => r.status !== 'replaced');
  if (!shown.length) return ''; // 요청하기 전에는 칸을 띄우지 않는다(#703). 요청은 AI 비서에서
  return `<section class="cr" aria-labelledby="cr-h-${esc(b.booking_id)}">
    <h2 class="cr-h" id="cr-h-${esc(b.booking_id)}">${esc(tt('시간 변경 요청', 'Ask to change the time'))}</h2>
    <p class="cr-sub">${esc(tt('다시 물어보려면 길 안내의 \'AI에게 묻기\'에서 "1차 30분 늦게"처럼 말해 주세요. 수락돼도 다음 일정과 막차 시각은 그대로예요.', 'To ask again, tell "Ask AI" in the guide, e.g. "stop 1, 30 min later". Later stops and the last train stay the same.'))}</p>
    ${shown.length ? `<ul class="cr-list">${shown.map((r) => `<li><span><b>${esc(nameOf(r.stop_index))}</b> · <span class="num">${esc(whenText(r))}</span></span><span class="cr-st ${esc(r.status)}">${esc(statusText(r.status))}</span></li>`).join('')}</ul>` : ''}
  </section>`;
}

/** 내 예약 상세에 요청 상태 칸을 붙인다(요청이 없으면 비어 있다). box 는 빈 div. 반환: 떼는 함수. */
export function mountChangeReq(box, b) {
  let alive = true;
  if (!box || !b) return () => {};
  const paint = async () => {
    if (await isLocal()) { box.innerHTML = ''; return; }
    let reqs = [];
    try { reqs = (await myChangeRequests(b.booking_id)).requests || []; } catch (_) { /* 목록을 못 받아도 요청은 보낼 수 있다 */ }
    if (alive && box.isConnected) box.innerHTML = customerHTML(b, reqs);
  };
  paint();
  return () => { alive = false; };
}

// ------------------------------------------------------------------ AI 비서에서 요청(#703)
const SHIFT_WORD = /(늦게|늦춰|늦출|미뤄|미루|미룰|일찍|당겨|당길|땡겨|(시간|시각).{0,8}(바꾸|바꿔|바꿀|변경)|(바꾸|바꿔|변경).{0,8}(시간|시각))/;
const SHIFT_NOT = /막혀|막힘|정체|막차|따릉이|택시|버스/;
const EARLY = /일찍|당겨|당길|땡겨|앞당/;
const snap = (m) => Math.max(-60, Math.min(120, Math.round(m / 5) * 5));

/**
 * 말에서 시간 변경 요청을 읽는다. 아니면 null.
 * 돌려줌: {stop_index|null, minutes|null}. "30분 늦게", "한 시간 미뤄", "15분 일찍", "2차 11시 반으로", "플러디 23:30에".
 */
export function parseShift(text, b) {
  const t = String(text || '');
  const clock = t.match(/(\d{1,2})\s*(?:시\s*(반|(\d{1,2})\s*분)?|:(\d{2}))\s*(으로|로|에|까지)/);
  if (!(SHIFT_WORD.test(t) || (clock && /바꾸|바꿔|변경|옮겨|옮길/.test(t))) || SHIFT_NOT.test(t)) return null;
  const stops = askableStops(b);
  if (!stops.length) return null;
  const all = (b.package && b.package.stops) || [];
  let stop = stops.find((s) => s.name && t.includes(s.name.replace(/\s*\(.*\)$/, '')));
  const nth = t.match(/(\d)\s*차/);
  if (!stop && nth) { const s = all.filter((x) => x && x.shop_id)[Number(nth[1]) - 1]; if (s && stops.includes(s)) stop = s; }
  let minutes = null;
  const hr = t.match(/(한|1|두|2)\s*시간(\s*반)?/);
  const mn = t.match(/(\d{1,3})\s*분/);
  if (clock) {
    const s = stop || stops[0];
    const eta = Date.parse(s.eta || '');
    if (Number.isFinite(eta)) {
      const h = Number(clock[1]) % 12;
      const mm = clock[2] === '반' ? 30 : Number(clock[3] || clock[4] || 0);
      const d = new Date(eta);
      let best = null;
      for (const base of [0, 12]) for (const day of [-1, 0, 1]) {
        const w = new Date(d.getFullYear(), d.getMonth(), d.getDate() + day, h + base, mm).getTime();
        if (best == null || Math.abs(w - eta) < Math.abs(best - eta)) best = w;
      }
      minutes = snap((best - eta) / 60000);
      stop = s;
    }
  } else if (hr) minutes = (/한|1/.test(hr[1]) ? 60 : 120) + (hr[2] ? 30 : 0);
  else if (mn) minutes = Number(mn[1]);
  if (minutes != null && !clock && EARLY.test(t)) minutes = -minutes;
  if (minutes != null) minutes = snap(minutes);
  if (minutes === 0) minutes = null;
  return { stop_index: stop ? stop.index : null, minutes };
}

/** AI 대화에 넣을 확인 카드. guess = parseShift 결과. note = 손님이 한 말(사장님께 같이 보냄). */
export function shiftCardHTML(b, guess = {}, note = '') {
  ensureStyle();
  const stops = askableStops(b);
  const si = stops.some((s) => s.index === guess.stop_index) ? guess.stop_index : stops[0].index;
  const steps = [...new Set([...STEPS, ...(guess.minutes != null ? [guess.minutes] : [])])].sort((x, y) => x - y);
  const pick = guess.minutes != null ? guess.minutes : 30;
  const key = `cr${Date.now().toString(36)}`;
  return `<div class="cr-ai" data-cr-card data-note="${esc(String(note).slice(0, 100))}">
    <span class="cr-ai-l">${esc(tt('어느 가게에 물어볼까요?', 'Which shop?'))}</span><span class="chip-wrap">
      ${stops.map((s) => `<label class="chip chip-check"><input type="radio" name="${key}-s" value="${s.index}"${s.index === si ? ' checked' : ''}>${esc(s.name || ordinal(s.index))}${s.eta ? ` · <span class="num">${esc(hm(s.eta))}</span>` : ''}</label>`).join('')}</span>
    <span class="cr-ai-l">${esc(tt('얼마나 바꿀까요?', 'How much?'))}</span><span class="chip-wrap">
      ${steps.map((m) => `<label class="chip chip-check"><input type="radio" name="${key}-m" value="${m}"${m === pick ? ' checked' : ''}>${esc(shiftText(m))}</label>`).join('')}</span>
    <button type="button" class="btn btn-primary" data-cr-go>${esc(tt('사장님께 요청 보내기', 'Ask the shop'))}</button>
    <p class="cr-ai-n">${esc(tt('사장님이 수락하면 내 예약에 보여요. 수락돼도 다음 가게·막차 시각은 그대로예요.', 'The answer shows in My bookings. Later stops and the last train stay the same.'))}</p>
  </div>`;
}

/** 카드에서 고른 대로 요청을 보낸다. 돌려줌: 대화에 남길 한 줄. */
export async function sendShiftCard(card, b) {
  const s = card.querySelector('input[name$="-s"]:checked');
  const m = card.querySelector('input[name$="-m"]:checked');
  if (!s || !m) return tt('가게와 시간을 골라 주세요.', 'Pick a shop and a time.');
  if (await isLocal()) return tt('이 기기에만 저장된 예약이라 사장님께 보낼 수 없어요.', 'This booking lives only on this device, so it cannot be sent.');
  const stop = askableStops(b).find((x) => x.index === Number(s.value));
  try {
    const r = await askChange(b.booking_id, { stop_index: Number(s.value), minutes: Number(m.value), note: card.dataset.note || null });
    const when = r && r.eta && r.want_at ? ` (${hm(r.eta)} → ${hm(r.want_at)})` : '';
    return tt(`${stop ? stop.name : ''} 사장님께 '${shiftText(Number(m.value))}' 요청을 보냈어요${when}. 답이 오면 내 예약에 보여요.`, `Sent to ${stop ? stop.name : 'the shop'}${when}. The answer shows in My bookings.`);
  } catch (err) {
    const d = err && err.detail;
    const why = (d && typeof d === 'object' && (d.message || d.reason)) || (typeof d === 'string' ? d : '');
    return tt(`요청을 보내지 못했어요${why ? `: ${why}` : ''}. 잠시 뒤 다시 해 주세요.`, `Could not send${why ? `: ${why}` : ''}. Try again shortly.`);
  }
}

// ------------------------------------------------------------------ 사장님 화면(#/shop)
/** 기다리는 요청 칸 HTML. 없으면 ''. */
export function shopPendingHTML(reqs) {
  ensureStyle();
  const p = (reqs || []).filter((r) => r.status === 'pending');
  if (!p.length) return '';
  return `<section class="cr-shop" aria-labelledby="cr-shop-h"><h2 id="cr-shop-h">${esc(tt(`시간 변경 요청 ${p.length}건`, `${p.length} time change request${p.length > 1 ? 's' : ''}`))}</h2><ul>
    ${p.map((r) => `<li><span>${esc(r.nickname || '')} · ${esc(people(r.party_size))} · <span class="num">${esc(r.code || '')}</span></span>
      <span class="cr-when num">${esc(whenText(r))} <small>(${esc(shiftText(r.minutes))})</small></span>
      ${r.note ? `<span class="cr-note">“${esc(r.note)}”</span>` : ''}
      <span class="cr-act"><button type="button" class="btn btn-secondary" data-cr-ans="${esc(r.request_id)}" data-ok="0">${esc(tt('어려워요', 'Decline'))}</button><button type="button" class="btn btn-primary" data-cr-ans="${esc(r.request_id)}" data-ok="1">${esc(tt('수락', 'Accept'))}</button></span></li>`).join('')}
  </ul></section>`;
}
/** 오늘 올 예약 줄에 붙일 표시: 수락한 요청이 있으면 "22:13로 바뀜". */
export function shopRowMark(reqs, item) {
  const r = (reqs || []).find((x) => x.status === 'accepted' && x.booking_id === item.booking_id && x.stop_index === item.stop_index);
  return r ? `<span class="cr-mark num">${esc(r.want_at ? tt(`${hm(r.want_at)}로 바뀜`, `Moved to ${hm(r.want_at)}`) : shiftText(r.minutes))}</span>` : '';
}
/** 수락·거절 단추를 묶는다. done() = 답한 뒤 다시 불러오기. */
export function bindShopAnswers(root, done) {
  root.querySelectorAll('[data-cr-ans]').forEach((btn) => btn.addEventListener('click', async () => {
    root.querySelectorAll(`[data-cr-ans="${btn.dataset.crAns}"]`).forEach((x) => { x.disabled = true; });
    try {
      await answerChange(btn.dataset.crAns, btn.dataset.ok === '1');
      toast(btn.dataset.ok === '1' ? tt('수락했어요. 손님 화면에 바로 보여요.', 'Accepted. The guest sees it now.') : tt('어렵다고 답했어요.', 'Declined.'));
    } catch (err) {
      toast(err.message || tt('답하지 못했어요', 'Could not answer'));
    }
    done();
  }));
}
