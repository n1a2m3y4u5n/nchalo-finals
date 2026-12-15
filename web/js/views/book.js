// 예약 확정(#/book/<package_id>) -> 가상 결제(#/book/<package_id>/pay/<booking_id>) -> 내 예약(#/my).
// 예약은 "다음"에서 결제 대기로 만들어지고, "결제 완료"에서 확정된다. 실제 결제는 없다.
import { tt } from '../i18n.js';
import { findPackage, getState } from '../state.js';
import { esc, won, wonHTML, dateLabel, people } from '../format.js';
import { emptyBlock, errorBlock, ICON, spanText } from '../ui.js';
import { createBooking, payBooking, myBookings, isLocal, localNoteHTML } from '../booking.js';
import { shortTitle } from './packages.js';

const NICK_KEY = 'nchalo.nickname';
const savedNick = () => { try { return localStorage.getItem(NICK_KEY) || ''; } catch (_) { return ''; } };
const backHTML = (href, label) => `<a class="back" href="${esc(href)}">${ICON.chevL}<span>${esc(label)}</span></a>`;
const startOver = () => `<a class="btn btn-primary btn-cta" href="#/start">${esc(tt('패키지 다시 만들기', 'Build packages again'))}</a>`;

export async function render(root, { params }) {
  const pkgId = decodeURIComponent(params[0] || '');
  return params[1] ? renderPay(root, pkgId, decodeURIComponent(params[1])) : renderForm(root, pkgId);
}

async function renderForm(root, pkgId) {
  const pkg = findPackage(pkgId);
  const back = backHTML(`#/package/${encodeURIComponent(pkgId)}`, tt('패키지', 'Package'));
  if (!pkg || (!pkg.plan_id && !(await isLocal()))) {
    root.innerHTML = `${back}<header class="page-head"><div><h1>${esc(tt('예약 확정', 'Confirm booking'))}</h1></div></header><div data-role="e"></div>`;
    emptyBlock(root.querySelector('[data-role="e"]'), tt('이 패키지는 계산한 지 오래돼 예약할 수 없어요. 다시 만들어 주세요.', 'This package is too old to book. Please build it again.'), startOver());
    return undefined;
  }
  const per = (pkg.price && pkg.price.package_total) || 0;
  const first = (pkg.stops || [])[0];
  let party = Math.max(1, Math.min(8, (getState().request && getState().request.party_size) || 1));
  root.innerHTML = `${back}
    <header class="page-head"><div><h1>${esc(tt('예약 확정', 'Confirm booking'))}</h1><p class="sub">${esc(shortTitle(pkg))}${first ? ` · <span class="num">${esc(dateLabel(first.depart || first.arrive))} ${esc(spanText(pkg))}</span>` : ''}</p></div></header>
    ${await localNoteHTML()}
    <form class="card stack" novalidate>
      <div class="field">
        <span class="label" id="bk-party-l">${esc(tt('인원', 'People'))}</span>
        <div class="stepper" role="group" aria-labelledby="bk-party-l">
          <button type="button" data-step="-1" aria-label="${esc(tt('한 명 줄이기', 'One fewer'))}">−</button>
          <output id="bk-party" aria-live="polite" class="num"></output>
          <button type="button" data-step="1" aria-label="${esc(tt('한 명 늘리기', 'One more'))}">+</button>
        </div>
      </div>
      <div class="field">
        <label for="bk-nick">${esc(tt('닉네임', 'Nickname'))}</label>
        <input id="bk-nick" class="input" maxlength="12" required autocomplete="nickname" value="${esc(savedNick())}" aria-describedby="bk-nick-h">
        <p class="hint" id="bk-nick-h" style="margin-top:8px">${esc(tt('거점에서 예약을 확인할 때 보여요. 실명이 아니어도 돼요.', 'Shown at the shop when you check in. It need not be your real name.'))}</p>
      </div>
      <dl class="confirm"><div class="total"><dt>${esc(tt('합계', 'Total'))}</dt><dd class="num" data-role="total"></dd></div></dl>
      <p class="caption" data-role="calc"></p>
      <div data-role="err"></div>
      <button type="submit" class="btn btn-primary btn-cta btn-block">${esc(tt('다음: 결제', 'Next: payment'))}</button>
    </form>`;
  const $ = (s) => root.querySelector(s);
  const drawParty = () => {
    $('#bk-party').textContent = people(party);
    $('[data-role="total"]').innerHTML = wonHTML(per * party);
    $('[data-role="calc"]').textContent = tt(`1인 ${won(per)} × ${party}명. 가격은 서버가 다시 계산해요.`, `${won(per)} × ${party}. The server recalculates the price.`);
  };
  drawParty();
  root.querySelectorAll('[data-step]').forEach((b) => b.addEventListener('click', () => { party = Math.max(1, Math.min(8, party + Number(b.dataset.step))); drawParty(); }));
  $('form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const nick = $('#bk-nick').value.trim();
    const btn = $('button[type="submit"]');
    if (!nick) { $('[data-role="err"]').innerHTML = `<div class="state-error" role="alert">${ICON.alert}<div class="msg"><p>${esc(tt('닉네임을 넣어 주세요.', 'Please enter a nickname.'))}</p></div></div>`; $('#bk-nick').focus(); return; }
    btn.disabled = true;
    btn.classList.add('is-busy');
    try {
      const b = await createBooking({ plan_id: pkg.plan_id || null, package_id: pkg.id, party_size: party, nickname: nick });
      try { localStorage.setItem(NICK_KEY, nick); } catch (_) { /* 무시 */ }
      location.replace(`#/book/${encodeURIComponent(pkgId)}/pay/${encodeURIComponent(b.booking_id)}`);
    } catch (err) {
      btn.disabled = false;
      btn.classList.remove('is-busy');
      if (err.code === 'plan_expired') emptyBlock($('[data-role="err"]'), err.message, startOver());
      else errorBlock($('[data-role="err"]'), err, () => $('form').requestSubmit());
    }
  });
  return undefined;
}

async function renderPay(root, pkgId, bookingId) {
  // 뒤로는 패키지로 간다. 예약 확정 화면으로 돌아가면 같은 예약이 한 번 더 만들어진다.
  const head = `${backHTML(`#/package/${encodeURIComponent(pkgId)}`, tt('패키지', 'Package'))}<header class="page-head"><div><h1>${esc(tt('결제', 'Payment'))}</h1></div></header>`;
  root.innerHTML = `${head}<div data-role="body"></div>`;
  const body = root.querySelector('[data-role="body"]');
  let b;
  try {
    b = ((await myBookings()).bookings || []).find((x) => x.booking_id === bookingId);
  } catch (err) { errorBlock(body, err, () => renderPay(root, pkgId, bookingId)); return undefined; }
  if (!b) { emptyBlock(body, tt('이 예약을 찾지 못했어요.', 'This booking was not found.'), `<a class="btn btn-primary btn-cta" href="#/my">${esc(tt('내 예약 보기', 'My bookings'))}</a>`); return undefined; }
  if (b.status !== 'pending_payment') { location.replace('#/my'); return undefined; }
  body.innerHTML = `
    <section class="card stack">
      <dl class="confirm">
        <div><dt>${esc(tt('패키지', 'Package'))}</dt><dd>${esc(b.package.title)}</dd></div>
        <div><dt>${esc(tt('인원', 'People'))}</dt><dd class="num">${esc(people(b.party_size))}</dd></div>
        <div><dt>${esc(tt('닉네임', 'Nickname'))}</dt><dd>${esc(b.nickname)}</dd></div>
        <div class="total"><dt>${esc(tt('결제 금액', 'Amount'))}</dt><dd class="num">${wonHTML(b.price.package_total)}</dd></div>
      </dl>
      <div class="notice"><p>${esc(tt('가상 결제예요. 카드 정보를 받지 않고, 실제로 돈이 나가지 않아요.', 'This is a virtual payment. No card details are taken and nothing is charged.'))}</p></div>
      <div data-role="err"></div>
      <button type="button" class="btn btn-primary btn-cta btn-block" data-role="pay">${esc(tt('결제 완료', 'Complete payment'))}</button>
    </section>`;
  const btn = body.querySelector('[data-role="pay"]');
  btn.addEventListener('click', async () => {
    btn.disabled = true;
    btn.classList.add('is-busy');
    try {
      await payBooking(b.booking_id);
      location.replace('#/my'); // 뒤로 가기로 결제 화면에 돌아오지 않게
    } catch (err) {
      btn.disabled = false;
      btn.classList.remove('is-busy');
      errorBlock(body.querySelector('[data-role="err"]'), err, () => btn.click());
    }
  });
  return undefined;
}
