// 내 예약: #/my(탑승권 목록), #/my/find(예약 번호로 찾기), #/my/<booking_id>(단건 상세).
// 15초마다 GET /api/bookings/me를 다시 부르고, 예약이 바뀌면 알림을 띄운다.
import { tt } from '../i18n.js';
import { esc, won, hm, fixJosa } from '../format.js';
import { errorBlock, ICON, toast, openSheet, closeSheet } from '../ui.js';
import { myBookings, lookupBooking, cancelBooking, localNoteHTML } from '../booking.js';
import { isWalking, canGuide, walkHTML, mountWalk } from '../my-walk.js';
import { moveView, stepMove, undoMove } from '../my-move.js';
import { locStop, locResume, onLoc } from '../live-loc.js';
import { aiPillHTML, mountAi, mountBookingAi } from '../my-move-ai.js';
import { detailAiButtonHTML, ensureTripChatStyle } from '../trip-chat.js';
import { reviewsHTML, reviewOneHTML, bindReviews, reviewsAvailable } from '../pref.js';
import { nightNow, nearOf, courseHTML, nightHTML, nowHTML, receiptHTML, cancelBy, openBigQr, closeBigQr, mountNightMap, refineLegs } from '../my-night.js';
import { parseMyRoute, bookingById, liveLineText, ticketListHTML } from '../my-list.js';
import { mountTicketQRs } from '../ticket.js';
import { runOnboarding } from './onboard.js';
import { mountChangeReq } from '../change-req.js';
import { mountRoutePerks, withPickup } from '../route-perks.js';

const POLL_MS = 15000;
const BACK_ICO = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>';
let reviewsOn = false; // 서버 예약이 있을 때만 후기 칸(#164)

/** 예약이 바뀌었는지 가리는 값. updated_at은 초 단위라 같은 초에 두 번 바뀌면 그대로일 수 있어 내용도 함께 본다. */
const stamp = (b) => [b.updated_at, b.status, (b.checkins || []).length, b.departure ? b.departure.depart_at : ''].join('|');

/** 무엇이 바뀌었는지 한 문장으로. 알릴 것이 없으면 null. */
function changeMessage(prev, next) {
  if (!prev || stamp(prev) === stamp(next) || next.status === 'cancelled') return null;
  if (next.checkins.length > prev.checkins.length) {
    return next.status === 'completed' ? tt('체크인 완료. 오늘 일정이 끝났어요.', 'Checked in. You are done for tonight.') : tt('체크인 완료, 할인 확정', 'Checked in, discount confirmed');
  }
  if (next.departure && !prev.departure) return fixJosa(next.departure.message);
  if (next.departure && prev.departure && next.departure.depart_at !== prev.departure.depart_at) return tt(`출발 시각이 바뀌었어요: ${hm(next.departure.depart_at)}`, `Your departure time changed: ${hm(next.departure.depart_at)}`);
  if (next.status === 'confirmed' && prev.status === 'pending_payment') return null;
  return tt('예약 내용이 바뀌었어요.', 'Your booking was updated.');
}

function lastTrainWarn(b) {
  const hp = b.package.home_plan || {};
  const by = hp.leave_by ? hm(hp.leave_by) : null;
  return by ? tt(`출발이 늦어져 막차를 타려면 ${by}에는 마지막 가게를 나서야 해요. 마지막 가게는 짧게 머물러 주세요.`, `Your departure moved; leave the last shop by ${by} for the last train.`)
    : tt('출발이 늦어져 막차 시간이 빠듯해요. 마지막 가게는 짧게 머물러 주세요.', 'Your departure moved; the last train is tight.');
}

/** 길 안내 단추 속성: 이동 중이면 이동 중 화면을, 출발 전이면 미리 보는 길 안내(읽기 전용)를 연다. 갈 가게가 없으면 없다. */
function guideAttr(b) {
  const mv = moveView(b);
  if (isWalking(mv)) return 'data-walk-open';
  if (canGuide(mv)) return 'data-walk-preview';
  return '';
}

function notFoundHTML() {
  return `<div class="mn mn-none">
    <a class="my-back" href="#/my">${BACK_ICO}<span>${esc(tt('내 예약 목록', 'My bookings'))}</span></a>
    <h1 class="mn-title">${esc(tt('내 예약', 'My bookings'))}</h1>
    <div class="my-empty">
      <p class="my-empty-p">${esc(tt('이 예약을 찾지 못했어요.', 'This booking was not found.'))}</p>
      <a class="btn btn-primary btn-cta my-empty-go" href="#/my">${esc(tt('내 예약 목록으로', 'Back to My bookings'))}</a>
    </div>
  </div>`;
}

export async function render(root, { params }) {
  const rawParam = params && params[0] ? String(params[0]) : '';
  const parsed = rawParam
    ? (rawParam === 'find' ? { view: 'list', find: true, bookingId: '' } : { view: 'detail', find: false, bookingId: decodeURIComponent(rawParam) })
    : (parseMyRoute(location.hash) || { view: 'list', find: false, bookingId: '' });
  const isDetail = parsed.view === 'detail';
  const targetId = parsed.bookingId;

  reviewsOn = isDetail ? await reviewsAvailable() : false;
  root.innerHTML = `
    <div class="my">
      <div class="tk-col">
        ${await localNoteHTML()}
        <div data-role="alert" aria-live="assertive"></div>
        <div data-role="hero"><span class="sk sk-line" style="width:70%" aria-hidden="true"></span></div>
        <details class="pz-find" data-role="find-fold" hidden><summary><span>${esc(tt('예약 번호로 찾기', 'Find by booking number'))}</span><i aria-hidden="true">${ICON.chevR}</i></summary>
        <form class="stack bk-find" data-role="find" novalidate>
          <div class="field"><label for="bk-code-in" class="sr-only">${esc(tt('예약 번호로 찾기', 'Find by booking number'))}</label>
            <input id="bk-code-in" class="input num" maxlength="6" autocapitalize="characters" autocomplete="off" spellcheck="false" placeholder="K7P3XM" aria-describedby="bk-code-h">
            <p class="hint" id="bk-code-h" style="margin-top:8px">${esc(tt('다른 브라우저에서 예약했다면 6자리 번호로 불러올 수 있어요.', 'Booked in another browser? Bring it here with the 6-character number.'))}</p></div>
          <div data-role="find-err"></div>
          <button type="submit" class="btn btn-secondary btn-block">${esc(tt('예약 찾기', 'Find booking'))}</button>
        </form></details>
      </div>
    </div>`;
  document.body.classList.add('my-ticket');
  if (isDetail) {
    bindReviews(root);
    root.addEventListener('nchalo:review', (e) => {
      const b = known && known.get(e.detail.booking);
      const box = root.querySelector('[data-role="review"]');
      if (b && box) setTimeout(() => { if (box.isConnected) box.innerHTML = reviewOneHTML(b); }, 1100);
    });
  }
  const $ = (s) => root.querySelector(s);
  const hero = $('[data-role="hero"]');
  const findFold = $('[data-role="find-fold"]');

  let known = null; // booking_id -> 마지막으로 본 예약
  let alive = true;
  let mode = 'detail'; // 'detail' | 'walk' | 'preview' (단건 상세에서 길 안내를 열었을 때만 walk/preview)
  let walk = null;
  let detailAi = { dispose() {} };
  let passMap = () => {};
  let perks = () => {}; // 가는 길 혜택 칸(#686): 1분 타이머를 다시 그릴 때·떠날 때 뗀다
  let current = null; // 단건 상세에서 현재 보고 있는 예약
  let pastOpen = false; // 목록의 "지난 예약" 접힘 상태 유지

  function openGuide(m) {
    closeBigQr();
    mode = m;
    if (known) draw([...known.values()]);
    window.scrollTo(0, 0);
  }
  const guideOf = (el) => (el.hasAttribute('data-walk-open') ? 'walk' : 'preview');

  function bindCommon() {
    root.querySelectorAll('[data-cancel]').forEach((btn) => btn.addEventListener('click', () => askCancel(btn.dataset.cancel)));
    root.querySelectorAll('[data-mn-receipt]').forEach((btn) => btn.addEventListener('click', () => {
      const b = known && known.get(btn.dataset.mnReceipt);
      if (b) openSheet({ title: tt('영수증', 'Receipt'), body: receiptHTML(b), key: 'receipt' });
    }));
    root.querySelectorAll('[data-mn-qr]').forEach((btn) => btn.addEventListener('click', () => {
      const b = known && known.get(btn.dataset.mnQr);
      const dlg = openBigQr(b, { guide: b === current ? guideAttr(b) : '' });
      if (dlg) dlg.querySelectorAll('[data-walk-open], [data-walk-preview]').forEach((g) => g.addEventListener('click', () => openGuide(guideOf(g))));
    }));
    hero.querySelectorAll('[data-walk-open], [data-walk-preview]').forEach((g) => g.addEventListener('click', () => openGuide(guideOf(g))));
    root.querySelectorAll('[data-sethome]').forEach((el) => el.addEventListener('click', async (e) => {
      e.preventDefault();
      const r = await runOnboarding({ event: false, home: true }, { single: true });
      if (r && r.done) location.hash = '#/start';
    }));
  }

  function drawList(bookings) {
    const shell = root.querySelector('.my');
    shell.classList.remove('is-walk', 'is-empty', 'is-list', 'is-detail');
    document.body.classList.remove('my-walk');
    current = null;
    const prevFold = hero.querySelector('[data-role="past-fold"]');
    if (prevFold) pastOpen = prevFold.open;
    const now = Date.now();
    if (!bookings.length) {
      shell.classList.add('is-empty');
      hero.innerHTML = ticketListHTML([], { now });
      findFold.hidden = !parsed.find;
      if (parsed.find) findFold.open = true;
      return;
    }
    shell.classList.add('is-list');
    hero.innerHTML = ticketListHTML(bookings, { now, pastOpen });
    mountTicketQRs(hero);
    const fold = hero.querySelector('[data-role="past-fold"]');
    if (fold) fold.addEventListener('toggle', () => { pastOpen = fold.open; });
    findFold.hidden = false;
    if (parsed.find) findFold.open = true;
  }

  function drawDetail(bookings) {
    const shell = root.querySelector('.my');
    shell.classList.remove('is-walk', 'is-empty', 'is-list', 'is-detail');
    document.body.classList.remove('my-walk');
    findFold.hidden = true;
    current = null;
    const found = bookingById(bookings, targetId);
    const target = found && withPickup(found); // 픽업을 요청했으면 마지막 가게 뒤에 픽업 정거장을 넣어 보인다(#697)
    if (!target) {
      shell.classList.add('is-empty');
      hero.innerHTML = notFoundHTML();
      return;
    }
    current = target;
    const mv = moveView(target);
    if ((mode === 'walk' && isWalking(mv)) || (mode === 'preview' && canGuide(mv))) {
      shell.classList.add('is-walk');
      document.body.classList.add('my-walk');
      hero.innerHTML = walkHTML(mv, reviewsOn ? reviewsHTML(target) : '', aiPillHTML());
      const w = mountWalk(hero.querySelector('.wk'), mv);
      const ai = mountAi(hero.querySelector('.wk'), mv, w.model);
      walk = { refresh: w.refresh, preview: w.preview, watch: w.watch, dispose: () => { ai.dispose(); w.dispose(); } };
      hero.querySelector('[data-walk-close]').addEventListener('click', () => { mode = 'detail'; draw([...known.values()]); window.scrollTo(0, 0); });
      return;
    }
    const now = Date.now();
    const warn = target.package && target.package.late_for_last_train
      ? `<p class="ht-warn">${ICON.alert}<span>${esc(lastTrainWarn(target))}</span></p>` : '';
    const review = reviewsOn && target.status === 'completed' ? reviewOneHTML(target) : '';
    shell.classList.add('is-detail');
    hero.innerHTML = nightHTML(target, { guide: guideAttr(target), warn, now, back: true, review });
    const aiBtnHtml = detailAiButtonHTML(target);
    const topBox = hero.querySelector('.mn-top');
    if (aiBtnHtml && topBox) {
      ensureTripChatStyle();
      const anchor = topBox.querySelector('.mn-qr-inline, .mn-btns, .pz-review');
      if (anchor) anchor.insertAdjacentHTML('beforebegin', aiBtnHtml);
      else topBox.insertAdjacentHTML('beforeend', aiBtnHtml);
      detailAi = mountBookingAi(hero, target);
    }
    mountTicketQRs(hero);
    passMap = mountNightMap(hero, target);
    // 가는 길 혜택(#686): 결제와 관리 바로 위. 오래 걷는 구간 킥보드 + 집 가는 길 픽업(시연 예시)
    const paySec0 = hero.querySelector('.mn-pay-sec');
    if (paySec0) { const box = document.createElement('div'); paySec0.before(box); perks = mountRoutePerks(box, target, { onChange: () => { if (alive && known) draw([...known.values()]); } }); }
    refineLegs(target, () => { if (alive && known) draw([...known.values()]); });
    bindCommon();
    // 시간 변경 요청 칸(#670): 결제와 관리 바로 위
    const paySec = hero.querySelector('.mn-pay-sec');
    if (paySec) { const box = document.createElement('div'); paySec.before(box); mountChangeReq(box, target); }
  }

  function draw(bookings) {
    passMap(); passMap = () => {};
    perks(); perks = () => {};
    detailAi.dispose(); detailAi = { dispose() {} };
    if (walk) { walk.dispose(); walk = null; }
    if (isDetail) drawDetail(bookings);
    else drawList(bookings);
  }

  // 목록에서 티켓 자체를 눌러도 상세(#/my/<id>)로 간다. 안의 링크·단추(집 정하기 등)는 그대로 동작한다.
  if (!isDetail) {
    hero.addEventListener('click', (e) => {
      if (e.target.closest('a, button, summary, input')) return;
      const tk = e.target.closest('.tk[data-href]');
      if (tk && tk.dataset.href) location.hash = tk.dataset.href;
    });
  }

  // 20초마다 지금 칸(남은 시간·막대) 또는 목록의 진행 한 줄을 다시 센다.
  const tick = setInterval(() => {
    if (!known) return;
    if (isDetail) {
      if (walk) {
        if (walk.preview && walk.watch()) { mode = 'walk'; draw([...known.values()]); }
        else walk.refresh();
        return;
      }
      const el = hero.querySelector('[data-mn-now]');
      if (!el || !current) return;
      const m = nightNow(current);
      if (`${m.phase}${m.k != null ? m.k : ''}` !== el.dataset.mnNow) { draw([...known.values()]); return; }
      el.outerHTML = nowHTML(current, m);
      return;
    }
    // 목록: 진행 한 줄만 조용히 갱신(QR은 다시 그리지 않는다). 진행 여부가 바뀌면 목록을 다시 그린다.
    const now = Date.now();
    let needRedraw = false;
    hero.querySelectorAll('.my-tk-item[data-item-id]').forEach((item) => {
      const b = known.get(item.dataset.itemId);
      if (!b) return;
      const nextText = liveLineText(b, now);
      const curEl = item.querySelector('.tk-live');
      if (!!nextText !== !!curEl) { needRedraw = true; return; }
      if (curEl && curEl.textContent !== nextText) curEl.textContent = nextText;
    });
    if (needRedraw) draw([...known.values()]);
  }, 20000);

  async function refresh({ first = false } = {}) {
    let res;
    try { res = await myBookings(); } catch (err) {
      if (first && alive) errorBlock(hero, err, () => refresh({ first: true }));
      return;
    }
    if (!alive) return;
    const bookings = res.bookings || [];
    const messages = known ? bookings.map((b) => changeMessage(known.get(b.booking_id), b)).filter(Boolean) : [];
    const changed = !known || bookings.length !== known.size || bookings.some((b) => { const p = known.get(b.booking_id); return !p || stamp(p) !== stamp(b); });
    known = new Map(bookings.map((b) => [b.booking_id, b]));
    if (changed) draw(bookings);
    if (messages.length) {
      $('[data-role="alert"]').innerHTML = messages.map((m) => `<p class="sr-only" role="status">${esc(m)}</p>`).join('');
      const dep = root.querySelector('.tk, .mn-now');
      const box = dep ? dep.getBoundingClientRect() : null;
      if (!(box && box.top < innerHeight && box.bottom > 0)) toast(messages[0]);
      if (navigator.vibrate) navigator.vibrate(200);
    }
  }

  function askCancel(id) {
    const bk = known && known.get(id);
    const paid = bk && bk.price && bk.price.package_total != null ? bk.price.package_total : null;
    const by = bk ? cancelBy(bk) : null;
    const dlg = openSheet({
      title: tt('예약을 취소할까요?', 'Cancel this booking?'),
      body: `${paid != null ? `<p class="mn-cx-amt num"><b>${esc(won(paid))}</b> ${esc(tt('환불', 'refund'))}</p>` : ''}
        <p class="cx-p">${esc(tt('결제한 수단으로 모두 돌려 드려요. 취소하면 QR과 잡아 둔 자리는 바로 풀려요.', 'You get it all back on the same card. The QR and held seats are released at once.'))}</p>
        ${by && new Date(by).getTime() > Date.now() ? `<p class="cx-p num">${esc(tt(`${hm(by)} 출발 전까지 취소할 수 있어요.`, `You can cancel until ${hm(by)}.`))}</p>` : `<p class="cx-p">${esc(tt('아직 체크인 전이라 지금 취소할 수 있어요.', 'No check-in yet, so you can still cancel.'))}</p>`}<div data-role="c-err"></div>`,
      foot: `<button type="button" class="btn btn-secondary" data-close>${esc(tt('그대로 두기', 'Keep it'))}</button><button type="button" class="btn btn-bad" data-role="do">${esc(tt('취소하고 환불받기', 'Cancel and refund'))}</button>`,
    });
    dlg.querySelector('[data-role="do"]').addEventListener('click', async (e) => {
      e.currentTarget.disabled = true;
      try { await cancelBooking(id); closeSheet(); await refresh(); toast(tt('예약을 취소했어요.', 'Booking cancelled.')); } catch (err) {
        e.currentTarget.disabled = false;
        errorBlock(dlg.querySelector('[data-role="c-err"]'), err);
      }
    });
  }

  $('[data-role="find"]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = $('#bk-code-in');
    const code = input.value.trim().toUpperCase();
    const errEl = $('[data-role="find-err"]');
    errEl.innerHTML = '';
    if (code.length !== 6) { errEl.innerHTML = `<div class="state-error" role="alert">${ICON.alert}<div class="msg"><p>${esc(tt('예약 번호 6자리를 넣어 주세요.', 'Enter the 6-character booking number.'))}</p></div></div>`; input.focus(); return; }
    try {
      const found = await lookupBooking(code);
      input.value = '';
      await refresh();
      toast(tt('예약을 불러왔어요.', 'Booking found.'));
      if (found && found.booking_id) location.hash = `#/my/${encodeURIComponent(found.booking_id)}`;
      else window.scrollTo(0, 0);
    } catch (err) {
      if (err.code === 'not_found') errEl.innerHTML = `<div class="state-error" role="alert">${ICON.alert}<div class="msg"><p>${esc(err.message)}</p></div></div>`;
      else errorBlock(errEl, err);
    }
  });

  // 단건 상세에서만: 코스 타임라인의 "지금" 넘기기·되돌리기, GPS 근처 판정.
  let offLoc = () => {};
  if (isDetail) {
    hero.addEventListener('click', (e) => {
      const t = e.target.closest('[data-where-adv], [data-where-undo]');
      if (!t || !current) return;
      const b = current;
      const id = b.booking_id;
      if (t.hasAttribute('data-where-undo')) { undoMove(id); return; }
      const m = nightNow(b);
      const idx = (k) => { const x = m.stops[k]; return x ? (x.s.index != null ? x.s.index : x.i) : null; };
      const act = t.dataset.whereAdv;
      const k = Number(t.dataset.k);
      const has = (v, i) => v.arrived.some((a) => a.i === i);
      const at = new Date().toISOString();
      if (act === 'depart') { stepMove(id, (v) => { if (!v.left.includes(-1)) v.left.push(-1); }); toast(tt('출발했어요', 'On your way')); }
      else if (act === 'arrive' && idx(k) != null) {
        stepMove(id, (v) => {
          if (m.phase === 'stay' && k === m.k + 1 && !v.left.includes(idx(m.k))) { if (!has(v, idx(m.k))) v.arrived.push({ i: idx(m.k), at }); v.left.push(idx(m.k)); }
          if (!has(v, idx(k))) v.arrived.push({ i: idx(k), at });
        });
        toast(tt(`${m.stops[k].s.name}에 도착했어요`, `Arrived at ${m.stops[k].s.name}`));
      } else if (act === 'leave' && idx(k) != null) {
        stepMove(id, (v) => { if (!has(v, idx(k)) && !(b.checkins || []).some((c) => c.stop_index === idx(k))) v.arrived.push({ i: idx(k), at }); if (!v.left.includes(idx(k))) v.left.push(idx(k)); });
        toast(m.stops[k + 1] ? tt('다음 일정으로 넘겼어요', 'Moved to the next stop') : tt('집으로 출발해요', 'Heading home'));
      }
    });
    let nearKey = '';
    offLoc = onLoc(() => {
      if (!current || walk) return;
      const m = nightNow(current);
      const nr = nearOf(m);
      const k = nr ? `${nr.k}` : '';
      if (k === nearKey) return;
      nearKey = k;
      const box = hero.querySelector('[data-mn-course]');
      if (box) box.innerHTML = courseHTML(current, m, { near: nr });
    });
    locResume();
  }

  const onMove = (e) => {
    if (!alive || !known) return;
    if (isDetail && e && e.detail && e.detail.id && e.detail.id !== targetId) return;
    draw([...known.values()]);
  };
  window.addEventListener('nchalo:move', onMove);
  await refresh({ first: true });
  if (parsed.find) { findFold.hidden = false; findFold.open = true; $('#bk-code-in').focus(); }
  const timer = setInterval(() => { if (!document.hidden) refresh(); }, POLL_MS);
  const onVisible = () => { if (!document.hidden) refresh(); };
  document.addEventListener('visibilitychange', onVisible);
  return () => {
    alive = false;
    passMap();
    perks();
    offLoc();
    if (isDetail) locStop();
    clearInterval(timer);
    clearInterval(tick);
    detailAi.dispose();
    if (walk) walk.dispose();
    closeBigQr();
    document.body.classList.remove('my-ticket', 'my-walk');
    document.removeEventListener('visibilitychange', onVisible);
    window.removeEventListener('nchalo:move', onMove);
    closeSheet();
  };
}
