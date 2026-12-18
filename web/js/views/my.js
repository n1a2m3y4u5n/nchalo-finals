// 내 예약(#/my, #/my/find): 상태, 출발 안내, QR과 예약 번호, 거점 체크인, 귀가, 예약 번호로 찾기.
// 15초마다 GET /api/bookings/me를 다시 부르고, 예약의 updated_at이 바뀌면 알림을 띄운다.
import { tt } from '../i18n.js';
import { esc, won, hm, fixJosa } from '../format.js';
import { errorBlock, ICON, toast, openSheet, closeSheet } from '../ui.js';
import { myBookings, lookupBooking, cancelBooking, localNoteHTML } from '../booking.js';
import { api } from '../api.js';
import { getState, setState } from '../state.js';
import { isWalking, canGuide, walkHTML, mountWalk } from '../my-walk.js';
import { moveView, stepMove, undoMove } from '../my-move.js';
import { locStop, locResume, onLoc } from '../live-loc.js';
import { aiPillHTML, mountAi } from '../my-move-ai.js';
import { reviewsHTML, reviewOneHTML, bindReviews, reviewsAvailable } from '../pref.js';
import { stagger } from '../motion.js';
import { isLive, nightOf, nightNow, nearOf, courseHTML, nightHTML, nowHTML, noneHTML, rowsHTML, emptyHTML, soonEvents, soonRowsHTML, receiptHTML, cancelBy, openBigQr, closeBigQr, mountNightMap, refineLegs } from '../my-night.js';
import { runOnboarding } from './onboard.js';

const POLL_MS = 15000;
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

export async function render(root, { params }) {
  reviewsOn = await reviewsAvailable();
  root.innerHTML = `
    <div class="my">
      <div class="tk-col">
        ${await localNoteHTML()}
        <div data-role="alert" aria-live="assertive"></div>
        <div data-role="hero"><span class="sk sk-line" style="width:70%" aria-hidden="true"></span></div>
        <div class="stack" data-role="list"></div>
        <details class="pz-find" data-role="find-fold"><summary><span>${esc(tt('예약 번호로 찾기', 'Find by booking number'))}</span><i aria-hidden="true">${ICON.chevR}</i></summary>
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
  bindReviews(root);
  root.addEventListener('nchalo:review', (e) => { // 한 곳에 답하면 잠깐 답을 보여 주고 다음 곳을 묻는다
    const b = known && known.get(e.detail.booking);
    const box = root.querySelector('[data-role="review"]');
    if (b && box) setTimeout(() => { if (box.isConnected) box.innerHTML = reviewOneHTML(b); }, 1100);
  });
  const $ = (s) => root.querySelector(s);
  const list = $('[data-role="list"]');
  let known = null; // booking_id -> 마지막으로 본 예약
  let alive = true;
  let mode = 'auto'; // 'ticket'이면 이동 중이어도 티켓을 보여 준다(✕를 눌렀을 때). 'preview'면 출발 전이어도 길 안내를 연다
  let walk = null;
  let listShown = false; // 다른 예약 목록은 처음 한 번만 차례로 올라온다(15초 갱신 때는 그대로)

  const hero = $('[data-role="hero"]');

  let passMap = () => {};
  let current = null; // 위 칸에 크게 보이는 예약
  function openGuide(m) { closeBigQr(); mode = m; draw([...known.values()]); window.scrollTo(0, 0); }
  const guideOf = (el) => (el.hasAttribute('data-walk-open') ? 'auto' : 'preview');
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
    // 집 정하기(확인 10): 첫 진입의 집 고르기 한 단계를 띄우고, 정하면 홈에서 그 집으로 다시 찾는다. 링크(#/start)는 대체 경로
    root.querySelectorAll('[data-sethome]').forEach((el) => el.addEventListener('click', async (e) => {
      e.preventDefault();
      const r = await runOnboarding({ event: false, home: true }, { single: true });
      if (r && r.done) location.hash = '#/start';
    }));
  }

  /** 빈 상태의 "곧 있는 공연": 홈과 같은 공연 목록에서 지금 이후 끝나는 3개. 없으면 칸을 숨긴다. */
  function fillSoon() {
    const box = hero.querySelector('[data-role="soon"]');
    if (!box) return;
    api.events().then((evs) => {
      const items = soonEvents(evs);
      if (!box.isConnected || !items.length) return;
      box.querySelector('[data-role="soon-list"]').innerHTML = soonRowsHTML(items);
      box.hidden = false;
      const wrap = hero.querySelector('.mn-empty');
      if (wrap) wrap.classList.add('has-soon');
      box.querySelectorAll('[data-mn-event]').forEach((btn) => btn.addEventListener('click', () => {
        const e = items.find((x) => x.id === btn.dataset.mnEvent);
        if (!e) return;
        const form = { ...((getState() || {}).form || {}), mode: 'event', event_id: e.id, picked: true };
        if (e.area) form.area = e.area;
        setState({ form });
        location.hash = '#/start';
      }));
    }).catch(() => {});
  }

  function draw(bookings) {
    passMap(); passMap = () => {};
    if (walk) { walk.dispose(); walk = null; }
    const shell = root.querySelector('.my');
    shell.classList.remove('is-walk', 'is-empty');
    document.body.classList.remove('my-walk');
    current = null;
    if (!bookings.length) {
      shell.classList.add('is-empty');
      hero.innerHTML = emptyHTML();
      list.innerHTML = '';
      fillSoon();
      return;
    }
    const now = Date.now();
    const order = (b) => { const t = nightOf(b, now).t0; return Number.isFinite(t) ? t : 0; };
    const ahead = bookings.filter((b) => isLive(b) && nightOf(b, now).phase !== 'past').sort((a, z) => order(a) - order(z));
    const main = ahead[0] || null;
    const mv = main ? moveView(main) : null; // 이 기기의 도착·출발 기록과 고른 AI 안을 합친 예약(서버 예약은 그대로)
    if (mv && ((mode === 'auto' && isWalking(mv)) || (mode === 'preview' && canGuide(mv)))) {
      shell.classList.add('is-walk');
      document.body.classList.add('my-walk');
      hero.innerHTML = walkHTML(mv, reviewsOn ? reviewsHTML(main) : '', aiPillHTML());
      const w = mountWalk(hero.querySelector('.wk'), mv);
      const ai = mountAi(hero.querySelector('.wk'), mv, w.model);
      walk = { refresh: w.refresh, preview: w.preview, watch: w.watch, dispose: () => { ai.dispose(); w.dispose(); } };
      hero.querySelector('[data-walk-close]').addEventListener('click', () => { mode = 'ticket'; draw([...known.values()]); window.scrollTo(0, 0); });
      list.innerHTML = '';
      return;
    }
    const up = ahead.slice(1).concat(bookings.filter((b) => b.status === 'pending_payment'));
    const past = bookings.filter((b) => !up.includes(b) && b !== main);
    if (main) {
      current = main;
      const warn = main.package.late_for_last_train ? `<p class="ht-warn">${ICON.alert}<span>${esc(lastTrainWarn(main))}</span></p>` : '';
      hero.innerHTML = nightHTML(main, { guide: guideAttr(main), warn, now });
    } else {
      const done = past.find((b) => b.status === 'completed');
      hero.innerHTML = noneHTML({ review: reviewsOn && done ? reviewOneHTML(done) : '' });
    }
    list.innerHTML = rowsHTML('up', up, { now }) + rowsHTML('past', past, { now });
    if (!listShown && list.children.length) { listShown = true; stagger(list.querySelectorAll('.mn-rows')); } // 처음 한 번만 차례로
    if (main) {
      passMap = mountNightMap(hero, main);
      refineLegs(main, () => { if (alive && known) draw([...known.values()]); }); // 걷는 시간이 경로 값으로 바뀌면 한 번 다시 그린다
    }
    bindCommon();
  }
  // 20초마다 지금 칸(남은 시간·막대)을 다시 센다. 단계(다음 가게로 옮김 등)가 바뀌면 화면 전체를 다시 그린다.
  // 이동 중 화면도 20초마다 다시 센다(지금 바늘·막차 여유가 AI 알림과 같은 값이게, 확인 15). 미리보기 중 출발 시각이 되면 이동 중 화면으로 바꾼다.
  const tick = setInterval(() => {
    if (walk) { if (walk.preview && known && walk.watch()) draw([...known.values()]); else walk.refresh(); return; }
    const el = hero.querySelector('[data-mn-now]');
    if (!el || !current) return;
    const m = nightNow(current);
    if (`${m.phase}${m.k != null ? m.k : ''}` !== el.dataset.mnNow) { draw([...known.values()]); return; }
    el.outerHTML = nowHTML(current, m);
  }, 20000);

  async function refresh({ first = false } = {}) {
    let res;
    try { res = await myBookings(); } catch (err) {
      if (first && alive) errorBlock(list, err, () => refresh({ first: true })); // 조회 실패는 첫 화면에서만 알린다
      return;
    }
    if (!alive) return;
    const bookings = res.bookings || [];
    const messages = known ? bookings.map((b) => changeMessage(known.get(b.booking_id), b)).filter(Boolean) : [];
    const changed = !known || bookings.length !== known.size || bookings.some((b) => { const p = known.get(b.booking_id); return !p || stamp(p) !== stamp(b); });
    known = new Map(bookings.map((b) => [b.booking_id, b]));
    if (changed) draw(bookings);
    if (messages.length) {
      // 출발 시각은 시트 맨 위에 크게 바뀌어 보이므로, 같은 문장은 화면 읽기 프로그램에만 읽어 주고, 화면 밖이면 토스트로 알린다.
      $('[data-role="alert"]').innerHTML = messages.map((m) => `<p class="sr-only" role="status">${esc(m)}</p>`).join('');
      const dep = root.querySelector('.tk, .pz-tk');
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
      await lookupBooking(code);
      input.value = '';
      await refresh();
      toast(tt('예약을 불러왔어요.', 'Booking found.'));
      window.scrollTo(0, 0);
    } catch (err) {
      // 없는 번호는 서버 장애가 아니므로 목 데이터 안내가 붙는 errorBlock을 쓰지 않는다
      if (err.code === 'not_found') errEl.innerHTML = `<div class="state-error" role="alert">${ICON.alert}<div class="msg"><p>${esc(err.message)}</p></div></div>`;
      else errorBlock(errEl, err);
    }
  });

  // 코스 타임라인의 "지금" 넘기기(도착했어요·다음 일정으로·출발했어요)와 되돌리기. 이 기기 localStorage에만 남는다.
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
  // GPS가 켜져 있으면 다음 가게 80m 안에 들었는지만 본다(위치는 서버로 보내지 않는다). 바뀔 때만 코스 칸을 다시 그린다.
  let nearKey = '';
  const offLoc = onLoc(() => {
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

  // 이동 중 화면에서 "도착했어요/출발해요"·AI 안 바꾸기를 누르면 이 기기 상태만 바뀌므로 바로 다시 그린다.
  const onMove = () => { if (alive && known) draw([...known.values()]); };
  window.addEventListener('nchalo:move', onMove);
  await refresh({ first: true });
  if (params[0] === 'find') { $('[data-role="find-fold"]').open = true; $('#bk-code-in').focus(); }
  const timer = setInterval(() => { if (!document.hidden) refresh(); }, POLL_MS);
  const onVisible = () => { if (!document.hidden) refresh(); };
  document.addEventListener('visibilitychange', onVisible);
  return () => { alive = false; offLoc(); locStop(); clearInterval(timer); clearInterval(tick); if (walk) walk.dispose(); closeBigQr(); document.body.classList.remove('my-ticket', 'my-walk'); document.removeEventListener('visibilitychange', onVisible); window.removeEventListener('nchalo:move', onMove); closeSheet(); };
}
