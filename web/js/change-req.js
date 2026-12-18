// 예약 뒤 시간 변경 요청 (#670): 손님이 가게 사장님에게 "도착을 30분 늦춰도 될까요?"를 보내고, 사장님이 #/shop 에서 수락·거절한다.
// 예약(코스·가격·막차·다른 가게 시각)은 바뀌지 않는다. 그래서 손님 화면에도 그 말을 함께 둔다.
// 서버: POST/GET /api/bookings/{id}/change-requests, GET /api/shop/change-requests, POST /api/shop/change-requests/{rid} (contracts/api.md).
// 이 기기에만 예약이 있는 모드(서버 예약 API 없음)에서는 보내지 않고 칸을 숨긴다.
import { tt } from './i18n.js';
import { esc, hm, people } from './format.js';
import { toast, openSheet, closeSheet, errorBlock } from './ui.js';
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
  const can = askableStops(b).length > 0;
  if (!can && !shown.length) return '';
  return `<section class="cr" aria-labelledby="cr-h-${esc(b.booking_id)}">
    <h2 class="cr-h" id="cr-h-${esc(b.booking_id)}">${esc(tt('시간 변경 요청', 'Ask to change the time'))}</h2>
    <p class="cr-sub">${esc(tt('계획이 바뀌면 가게 사장님에게 도착 시간을 바꿔 달라고 물어볼 수 있어요. 수락돼도 다음 일정과 막차 시각은 그대로예요.', 'Plans changed? Ask the shop to move your arrival. Even if they agree, later stops and the last train stay the same.'))}</p>
    ${shown.length ? `<ul class="cr-list">${shown.map((r) => `<li><span><b>${esc(nameOf(r.stop_index))}</b> · <span class="num">${esc(whenText(r))}</span></span><span class="cr-st ${esc(r.status)}">${esc(statusText(r.status))}</span></li>`).join('')}</ul>` : ''}
    ${can ? `<button type="button" class="btn btn-secondary btn-block" data-cr-open>${esc(tt('시간 바꿔 달라고 요청하기', 'Ask the shop'))}</button>` : ''}
  </section>`;
}

function formHTML(b) {
  const stops = askableStops(b);
  return `<form class="cr-form" data-cr-form>
    <fieldset><legend>${esc(tt('어느 가게에 물어볼까요?', 'Which shop?'))}</legend><div class="chip-wrap">
      ${stops.map((s, i) => `<label class="chip chip-check"><input type="radio" name="cr-stop" value="${s.index}"${i === 0 ? ' checked' : ''}>${esc(s.name || ordinal(s.index))}${s.eta ? ` · <span class="num">${esc(hm(s.eta))}</span>` : ''}</label>`).join('')}
    </div></fieldset>
    <fieldset><legend>${esc(tt('얼마나 바꿀까요?', 'How much?'))}</legend><div class="chip-wrap">
      ${STEPS.map((m) => `<label class="chip chip-check"><input type="radio" name="cr-min" value="${m}"${m === 30 ? ' checked' : ''}>${esc(shiftText(m))}</label>`).join('')}
    </div></fieldset>
    <label class="field"><span class="label">${esc(tt('사장님께 한마디 (선택)', 'Note to the shop (optional)'))}</span><input type="text" name="cr-note" maxlength="100" placeholder="${esc(tt('예: 공연이 늦게 끝나요', 'e.g. The show ends late'))}"></label>
    <div data-cr-err></div>
  </form>`;
}

/** 내 예약 상세에 칸을 붙인다. box 는 빈 div. 반환: 떼는 함수. */
export function mountChangeReq(box, b) {
  let alive = true;
  if (!box || !b) return () => {};
  const paint = async () => {
    if (await isLocal()) { box.innerHTML = ''; return; }
    let reqs = [];
    try { reqs = (await myChangeRequests(b.booking_id)).requests || []; } catch (_) { /* 목록을 못 받아도 요청은 보낼 수 있다 */ }
    if (alive && box.isConnected) box.innerHTML = customerHTML(b, reqs);
  };
  const openForm = () => {
    const dlg = openSheet({
      key: 'cr', title: tt('시간 변경 요청', 'Ask to change the time'),
      sub: tt('사장님이 수락하거나 거절하면 여기에 보여요.', 'The shop’s answer shows up here.'),
      body: formHTML(b),
      foot: `<button type="button" class="btn btn-secondary" data-close>${esc(tt('닫기', 'Close'))}</button><button type="button" class="btn btn-primary" data-cr-send>${esc(tt('요청 보내기', 'Send'))}</button>`,
    });
    dlg.querySelector('[data-cr-send]').addEventListener('click', async (e) => {
      const f = dlg.querySelector('[data-cr-form]');
      const stop = f.querySelector('input[name="cr-stop"]:checked');
      const min = f.querySelector('input[name="cr-min"]:checked');
      if (!stop || !min) return;
      e.currentTarget.disabled = true;
      try {
        await askChange(b.booking_id, { stop_index: Number(stop.value), minutes: Number(min.value), note: f.querySelector('input[name="cr-note"]').value.trim() || null });
        closeSheet('cr');
        toast(tt('사장님께 요청을 보냈어요', 'Sent to the shop'));
        paint();
      } catch (err) {
        e.currentTarget.disabled = false;
        errorBlock(dlg.querySelector('[data-cr-err]'), err);
      }
    });
  };
  const onClick = (e) => { if (e.target.closest('[data-cr-open]')) openForm(); };
  box.addEventListener('click', onClick);
  paint();
  return () => { alive = false; box.removeEventListener('click', onClick); };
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
