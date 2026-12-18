// 내 예약(#/my, #/my/find): 상태, 출발 안내, QR과 예약 번호, 거점 체크인, 귀가, 예약 번호로 찾기.
// 15초마다 GET /api/bookings/me를 다시 부르고, 예약의 updated_at이 바뀌면 알림을 띄운다.
import { t, tt } from '../i18n.js';
import { esc, wonHTML, won, hm, dateLabel, people, fmtDur } from '../format.js';
import { errorBlock, ICON, toast, openSheet, closeSheet, homePlan, homePlanHTML } from '../ui.js';
import { fixJosa } from '../format.js';
import { myBookings, lookupBooking, cancelBooking, statusOf, localNoteHTML } from '../booking.js';
import { api } from '../api.js';
import { isWalking, canGuide, walkHTML, mountWalk } from '../my-walk.js';
import { moveView } from '../my-move.js';
import { aiPillHTML, mountAi } from '../my-move-ai.js';
import { reviewsHTML, reviewOneHTML, bindReviews, reviewsAvailable } from '../pref.js';
import { ordinal, leftText, ticketHTML, leadHTML, metaCardsHTML, legCardHTML } from '../my-ticket.js';
import { passHTML, doneHTML, headText, paintQr, mountPassMap } from '../my-pass.js';
import { tickScan, tick as tickText, stagger } from '../motion.js';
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

function departHTML(b) {
  if (b.status === 'cancelled' || b.status === 'completed' || b.status === 'pending_payment') return '';
  if (!b.departure) return `<div class="bk-depart wait"><p>${esc(tt('주최 측이 출발 시각을 정하면 여기에 알려 드려요.', 'We will show your departure time here once the organiser sets it.'))}</p></div>`;
  return `<div class="bk-depart"><p class="bk-depart-k">${esc(tt('출발 시각', 'Leave at'))}</p><p class="bk-time num">${esc(hm(b.departure.depart_at))}</p><p class="bk-msg">${esc(fixJosa(b.departure.message))}</p></div>`;
}

function stopsHTML(b) {
  const done = new Map((b.checkins || []).map((c) => [c.stop_index, c]));
  return `<ol class="bk-stops">${(b.package.stops || []).map((s) => {
    const c = done.get(s.index);
    return `<li class="${c ? 'done' : ''}"><span class="bk-dot" aria-hidden="true">${c ? ICON.check : ''}</span>
      <span class="bk-stop"><b>${esc(ordinal(s.index))} · ${esc(s.name)}</b><span class="row-sub">${esc([s.alley_name, s.eta ? tt(`${hm(s.eta)} 예정`, `around ${hm(s.eta)}`) : null].filter(Boolean).join(' · '))}</span></span>
      <span class="bk-check num">${c ? `${esc(tt('체크인', 'In'))} ${esc(hm(c.at))}${c.discount_won ? ` · −${wonHTML(c.discount_won)}` : ''}` : esc(tt('체크인 전', 'Not yet'))}</span></li>`;
  }).join('')}</ol>`;
}

function cardHTML(b) {
  const st = statusOf(b);
  const live = b.status === 'confirmed' || b.status === 'in_progress';
  const first = (b.package.stops || [])[0];
  const ride = b.package.ride_home;
  return `<article class="card bk stack" data-id="${esc(b.booking_id)}" aria-labelledby="bk-h-${esc(b.booking_id)}">
    <p class="bk-top"><span class="pill${st.tone ? ` pill-${st.tone}` : ''}">${st.tone === 'good' ? ICON.check : ''}${esc(st.label)}</span><span class="caption">${esc(tt('예약 번호', 'Booking no.'))} <b class="num">${esc(b.code)}</b></span></p>
    <div><h2 id="bk-h-${esc(b.booking_id)}">${esc(b.package.title)}</h2>
      <p class="sub num">${esc([first && first.eta ? dateLabel(first.eta) : null, people(b.party_size), b.nickname].filter(Boolean).join(' · '))} · ${wonHTML(b.price.package_total)}</p></div>
    ${live && b.package.late_for_last_train ? `<p class="ht-warn">${ICON.alert}<span>${esc(lastTrainWarn(b))}</span></p>` : ''}
    ${b.status === 'pending_payment' ? `<a class="btn btn-primary btn-cta btn-block" href="#/book/${encodeURIComponent(b.package.package_id)}/pay/${encodeURIComponent(b.booking_id)}">${esc(tt('결제하기', 'Pay now'))}</a>` : ''}
    ${departHTML(b)}
    ${live && b.qr ? `<div class="bk-qr"><div data-qr="${esc(b.qr.url)}"></div><p class="bk-code-k">${esc(tt('예약 번호', 'Booking no.'))}</p><p class="bk-code num" aria-hidden="true">${esc(b.code)}</p><p class="bk-qr-note">${esc(tt('가게에서 이 QR을 보여 주세요. 스캔이 안 되면 예약 번호를 알려 주세요.', 'Show this QR at the shop. If it will not scan, read out the booking number.'))}</p></div>` : ''}
    ${b.status !== 'pending_payment' && (b.package.stops || []).length ? stopsHTML(b) : ''}
    ${reviewsOn ? reviewsHTML(b) : ''}
    ${live || b.status === 'completed' ? homePlanHTML({ ride_home: ride, home_plan: b.package.home_plan || (ride && ride.home_plan), after_last_train: b.package.after_last_train }) : ''}
    ${b.status === 'confirmed' && !(b.checkins || []).length ? `<button type="button" class="btn-text" data-cancel="${esc(b.booking_id)}">${esc(tt('예약 취소', 'Cancel booking'))}</button>` : ''}
  </article>`;
}

const isLive = (b) => b.status === 'confirmed' || b.status === 'in_progress';

function lastTrainWarn(b) {
  const hp = b.package.home_plan || {};
  const by = hp.leave_by ? hm(hp.leave_by) : null;
  return by ? tt(`출발이 늦어져 막차를 타려면 ${by}에는 마지막 가게를 나서야 해요. 마지막 가게는 짧게 머물러 주세요.`, `Your departure moved; leave the last shop by ${by} for the last train.`)
    : tt('출발이 늦어져 막차 시간이 빠듯해요. 마지막 가게는 짧게 머물러 주세요.', 'Your departure moved; the last train is tight.');
}

/** 길 안내 입구: 이동 중이면 "이동 중 화면 보기", 출발 전이면 미리 보는 "길 안내 보기"(읽기 전용). 갈 가게가 없으면 없다. */
function guideBtn(b) {
  const mv = moveView(b);
  if (isWalking(mv)) return `<button type="button" class="btn btn-secondary btn-block" data-walk-open>${ICON.walk}${esc(tt('이동 중 화면 보기', 'Show the walking view'))}</button>`;
  if (canGuide(mv)) return `<button type="button" class="btn btn-primary btn-cta btn-block" data-walk-preview>${ICON.walk}${esc(tt('길 안내 보기', 'See your route'))}</button>`;
  return '';
}

/** 티켓 화면: 상태 안내, 티켓, 모이는 곳·출발까지, 2차→3차, 막차 이후 안내, 취소. */
function heroHTML(b) {
  const st = statusOf(b);
  const live = isLive(b);
  const hp = homePlan({ ...b.package });
  const extraHome = live && hp && (hp.warn || hp.mode !== 'subway');
  if (b.status === 'cancelled') return pastHTML(b, true);
  if (b.status === 'completed') return doneHTML(b, { review: reviewsOn ? reviewOneHTML(b) : '' }); // 끝난 뒤: 회색 한 줄 + 후기 한 곳씩(확인 18)
  if (live) { // 출발 전: 파란 탑승권과 QR(확인 18), 길 안내 입구(#408)는 탑승권 바로 아래
    const g = guideBtn(b);
    return passHTML(b, { guide: g ? `<div class="pz-guide">${g}</div>` : '', warn: b.package.late_for_last_train ? `<p class="ht-warn">${ICON.alert}<span>${esc(lastTrainWarn(b))}</span></p>` : '' });
  }
  return `<div class="tk-wrap" data-id="${esc(b.booking_id)}">
    <h1 class="sr-only">${esc(tt('내 예약', 'My booking'))}</h1>
    <div class="tk-lead">${leadHTML(b, st)}${guideBtn(b)}</div>
    ${live && b.package.late_for_last_train ? `<p class="ht-warn">${ICON.alert}<span>${esc(lastTrainWarn(b))}</span></p>` : ''}
    ${ticketHTML(b)}
    ${metaCardsHTML(b)}
    ${legCardHTML(b)}
    ${reviewsOn ? reviewsHTML(b) : ''}
    ${extraHome ? homePlanHTML({ ride_home: b.package.ride_home, home_plan: b.package.home_plan || (b.package.ride_home && b.package.ride_home.home_plan), after_last_train: b.package.after_last_train }) : ''}
    ${b.status === 'confirmed' && !(b.checkins || []).length ? `<button type="button" class="btn-text tk-cancel" data-cancel="${esc(b.booking_id)}">${esc(tt('예약 취소', 'Cancel booking'))}</button>` : ''}
  </div>`;
}

/** 지난 예약(취소됨): 흐린 탑승권과 "같은 코스로 다시 찾기"(Figma 217:718). */
function pastHTML(b, first) {
  return `<div class="tk-wrap" data-id="${esc(b.booking_id)}">
    ${first ? `<h1 class="sr-only">${esc(tt('내 예약', 'My booking'))}</h1>` : ''}
    <h2 class="tk-sec">${esc(tt('취소한 예약', 'Cancelled bookings'))}</h2>
    ${ticketHTML(b)}
    ${first ? `<a class="btn btn-primary btn-cta btn-block tk-again" href="#/start">${esc(tt('같은 코스로 다시 찾기', 'Find the same course again'))}</a>` : ''}
  </div>`;
}

/** 두 가게 사이 걸음 시간. 서버가 경로를 계산해 주면 채우고, 아니면 비워 둔다. */
function fillWalk(root, b) {
  const el = root.querySelector('[data-walk-min]');
  const s = b.package.stops || [];
  if (!el || s.length < 2 || typeof s[0].lat !== 'number' || typeof s[1].lat !== 'number') return;
  api.route(b.package.area || 'jamsil', s[0], s[1], 'walk').then((r) => {
    if (!r || !el.isConnected || !Number.isFinite(r.minutes)) return;
    const tr = r.transit && r.transit.recommended && Number.isFinite(r.transit.minutes) ? r.transit : null; // 걸어서 30분 초과면 대중교통 추정(#203)
    el.innerHTML = tr ? `${ICON.train}${esc(tt(`대중교통 약 ${fmtDur(Math.round(tr.minutes))} (추정)`, `Transit ~${fmtDur(Math.round(tr.minutes))} (est.)`))}`
      : `${ICON.walk}${esc(tt(`걸어서 ${fmtDur(Math.round(r.minutes))}`, `${fmtDur(Math.round(r.minutes))} walk`))}`;
  }).catch(() => {});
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
  const seen = new Map(); // 15초 갱신에서 바뀐 값만 슬라이드하려고 지난 글자를 기억한다
  let seenId = null; // 지금 티켓을 보여 주는 예약(다른 예약이나 화면 전환이면 새로 등장시킨다)
  let listShown = false; // 다른 예약 목록은 처음 한 번만 차례로 올라온다(15초 갱신 때는 그대로)

  const hero = $('[data-role="hero"]');

  let passMap = () => {};
  function draw(bookings) {
    passMap(); passMap = () => {};
    if (walk) { walk.dispose(); walk = null; }
    root.querySelector('.my').classList.remove('is-walk');
    document.body.classList.remove('my-walk');
    if (!bookings.length) {
      seenId = null;
      hero.innerHTML = `<div class="bk-empty"><img class="malang-empty" src="assets/mascot/malang-empty.svg" alt="" width="120" height="120"><p class="panel-h">${esc(tt('아직 예약이 없어요', 'No bookings yet'))}</p><a class="btn btn-primary btn-cta btn-block" href="#/start">${esc(t('pkg.goStart'))}</a></div>`;
      list.innerHTML = '';
      return;
    }
    const main = bookings.find(isLive) || bookings[0];
    const mv = moveView(main); // 이 기기의 도착·출발 기록과 고른 AI 안을 합친 예약(서버 예약은 그대로)
    if ((mode === 'auto' && isWalking(mv)) || (mode === 'preview' && canGuide(mv))) {
      seenId = null;
      root.querySelector('.my').classList.add('is-walk');
      document.body.classList.add('my-walk');
      hero.innerHTML = walkHTML(mv, reviewsOn ? reviewsHTML(main) : '', aiPillHTML());
      const w = mountWalk(hero.querySelector('.wk'), mv);
      const ai = mountAi(hero.querySelector('.wk'), mv, w.model);
      walk = { refresh: w.refresh, preview: w.preview, watch: w.watch, dispose: () => { ai.dispose(); w.dispose(); } };
      hero.querySelector('[data-walk-close]').addEventListener('click', () => { mode = 'ticket'; draw([...known.values()]); window.scrollTo(0, 0); });
      return;
    }
    hero.innerHTML = heroHTML(main);
    // 티켓은 처음 나타날 때 한 번만 올라온다(위쪽 12px, QR 부분이 80ms 뒤). 15초 갱신으로 다시 그릴 때는 바뀐 값만 슬라이드한다.
    if (seenId !== main.booking_id) { seen.clear(); hero.querySelector('.tk, .pz-tk')?.classList.add('tk-in'); seenId = main.booking_id; }
    tickScan(hero, seen);
    hero.querySelector('[data-walk-open]')?.addEventListener('click', () => { mode = 'auto'; draw([...known.values()]); window.scrollTo(0, 0); });
    hero.querySelector('[data-walk-preview]')?.addEventListener('click', () => { mode = 'preview'; draw([...known.values()]); window.scrollTo(0, 0); });
    const rest = bookings.filter((b) => b !== main);
    const past = main.status === 'cancelled' ? [] : rest.filter((b) => b.status === 'cancelled').slice(0, 1); // 지난 예약은 가장 최근 하나만 탑승권으로
    const other = rest.filter((b) => b.status !== 'cancelled');
    list.innerHTML = (other.length ? `<h2 class="sec-h">${esc(tt('다른 예약', 'Other bookings'))}</h2>${other.map(cardHTML).join('')}` : '') + past.map((b) => pastHTML(b, false)).join('');
    if (!listShown && list.children.length) { listShown = true; stagger(list.querySelectorAll('.card, .tk-wrap')); } // 처음 한 번만 차례로
    paintQr(root);
    passMap = mountPassMap(hero, main);
    root.querySelectorAll('[data-cancel]').forEach((btn) => btn.addEventListener('click', () => askCancel(btn.dataset.cancel)));
    // 집 정하기(확인 10): 첫 진입의 집 고르기 한 단계를 띄우고, 정하면 홈에서 그 집으로 다시 찾는다. 링크(#/start)는 대체 경로
    root.querySelectorAll('.tk-sethome, [data-sethome]').forEach((el) => el.addEventListener('click', async (e) => {
      e.preventDefault();
      const r = await runOnboarding({ event: false, home: true }, { single: true });
      if (r && r.done) location.hash = '#/start';
    }));
    fillWalk(root, main);
  }
  // 이동 중 화면은 [data-left] 가 없어도 20초마다 다시 센다(지금 바늘·막차 여유가 AI 알림과 같은 값이게, 확인 15)
  const tick = setInterval(() => { root.querySelectorAll('[data-left]').forEach((el) => tickText(el, el.dataset.leftHead ? headText(el.dataset.left) : leftText(el.dataset.left))); if (walk) { if (walk.preview && known && walk.watch()) draw([...known.values()]); else walk.refresh(); } }, 20000); // 미리보기 중 출발 시각이 되면 이동 중 화면으로 바꾼다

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
    const dlg = openSheet({
      title: tt('예약을 취소할까요?', 'Cancel this booking?'),
      body: `<p class="cx-p">${esc(paid != null ? tt(`${won(paid)}을 모두 돌려 드려요. QR은 더 쓸 수 없어요.`, `You get all ${won(paid)} back. The QR stops working.`) : tt('QR은 더 쓸 수 없어요.', 'The QR stops working.'))}</p><div data-role="c-err"></div>`,
      foot: `<button type="button" class="btn btn-secondary" data-close>${esc(tt('그대로 두기', 'Keep it'))}</button><button type="button" class="btn btn-bad" data-role="do">${esc(tt('취소하기', 'Cancel it'))}</button>`,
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

  // 이동 중 화면에서 "도착했어요/출발해요"·AI 안 바꾸기를 누르면 이 기기 상태만 바뀌므로 바로 다시 그린다.
  const onMove = () => { if (alive && known) draw([...known.values()]); };
  window.addEventListener('nchalo:move', onMove);
  await refresh({ first: true });
  if (params[0] === 'find') { $('[data-role="find-fold"]').open = true; $('#bk-code-in').focus(); }
  const timer = setInterval(() => { if (!document.hidden) refresh(); }, POLL_MS);
  const onVisible = () => { if (!document.hidden) refresh(); };
  document.addEventListener('visibilitychange', onVisible);
  return () => { alive = false; clearInterval(timer); clearInterval(tick); if (walk) walk.dispose(); document.body.classList.remove('my-ticket', 'my-walk'); document.removeEventListener('visibilitychange', onVisible); window.removeEventListener('nchalo:move', onMove); closeSheet(); };
}
