// 예약과 결제(#/book/<package_id>): 확인 17 · B안 "탑승권이 먼저 채워지는 한 장".
// 예전의 예약 확인(#/book/…)과 결제(#/book/…/pay/…)를 한 화면으로 합쳤다. 맨 위에 결제 전 탑승권이 있고,
// 그 아래에서 인원·결제 수단·요금을 고쳐 "결제하기"를 누르면 같은 화면이 QR이 붙은 탑승권으로 바뀐다(실제 돈은 나가지 않는 시연 결제).
// 예약은 결제하기를 누를 때 만들어 바로 결제한다(같은 멱등 키라 두 번 눌러도 한 건). 결제 대기 예약을 다시 열면(#/book/…/pay/…) 그 예약으로 이어서 결제한다.
// 인원은 확인 20 · A안의 나이대 표(party.js)를 쓴다.
import { getLang, tt } from '../i18n.js';
import { findPackage, getState, HOMES, setState } from '../state.js';
import { esc, won, people, hm, diffMin, fmtDur, priceHTML } from '../format.js';
import { emptyBlock, errorBlock, ICON, toast } from '../ui.js';
import { createBooking, newIdempotencyKey, payBooking, myBookings, planSeats, isLocal, localNoteHTML } from '../booking.js';
import { wave, HOLD } from '../wave.js';
import { api } from '../api.js';
import { tasteToast } from '../taste.js';
import { agesOf, bindParty, hasMinor, partyLabel, partyRowsHTML, totalOf, MAX_PARTY } from '../party.js';
import { lastTrainBlock, dayText } from '../my-ticket.js';
import { ticketHTML, mountTicketQRs } from '../ticket.js';
import { labelForName } from '../place-label.js';
import { withHomePick, apartText } from '../course-b.js';
import { withFaces, vouchersForBooking } from '../voucher.js';
import { bookingFromPackage, ordinal, startNameOf, startRowOf, exitWaveRowOf, departOf, homeArriveOf, tripSpan } from '../trip.js';
import { partnerSlotHTML } from '../partner-ads.js';
import { openQrSheet } from '../my-pass.js';

const NICK_KEY = 'nchalo.nickname';
const HOLD_MIN = 30; // server/booking.py PENDING_HOLD_MIN: 결제 대기 예약이 자리를 잡아 두는 시간
const savedNick = () => { try { return localStorage.getItem(NICK_KEY) || ''; } catch (_) { return ''; } };
const store = {
  get: (k) => { try { return sessionStorage.getItem(k); } catch (_) { return null; } },
  set: (k, v) => { try { sessionStorage.setItem(k, v); } catch (_) { /* 무시 */ } return v; },
  del: (k) => { try { sessionStorage.removeItem(k); } catch (_) { /* 무시 */ } },
};
const slotOf = (pkg) => `nc_idem_${pkg.plan_id || ''}_${pkg.id}`;
const startOver = () => `<a class="btn btn-primary btn-cta" href="#/start">${esc(tt('패키지 다시 만들기', 'Build packages again'))}</a>`;

const I = {
  demo: '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m10.5 9.5 4 2.5-4 2.5z"/></svg>',
  card: '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="3" y="5.5" width="18" height="13" rx="2"/><path d="M3 10h18M6.5 15h4"/></svg>',
  easy: '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11.5 18h1"/></svg>',
};

/** 탑승권 도착지(집, 확인 10): 이번 검색 요청의 집 좌표와 이름(홈 탑승권에서 고른 집). 집을 정하지 않았으면 보내지 않는다. */
function homeForBooking() {
  const st = getState();
  const req = st.request || {};
  const form = st.form || {};
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem('nchalo.home.v1')); } catch (_) { /* 무시 */ }
  const ll = req.home && typeof req.home.lat === 'number' ? req.home : !st.request && saved && typeof saved.lat === 'number' ? saved : null;
  if (!ll) return {};
  // 이름은 좌표와 같은 곳일 때만 빌린다(#757): 대화에서 상도동으로 바꿨는데 예전 핀(시청) 이름이 탑승권에 붙지 않게
  const close = (p) => p && typeof p.lat === 'number' && Math.hypot(p.lat - ll.lat, p.lng - ll.lng) < 0.01;
  const preset = HOMES.find((h) => h.id === form.home);
  const near = close(saved) ? saved.name : null;
  const name = req.home_name || ll.name || (close(preset) ? preset.ko.replace(/\s*\(.*\)$/, '') : null) || (close(form.customHome) ? form.customHome.name : null) || near || null;
  return { home: { lat: ll.lat, lng: ll.lng }, ...(name ? { home_name: String(name).slice(0, 40) } : {}) };
}

export async function render(root, { params }) {
  const pkgId = decodeURIComponent(params[0] || '');
  return renderBook(root, pkgId, params[1] ? decodeURIComponent(params[1]) : '');
}

// ------------------------------------------------------------------ 탑승권(결제 전) 값
// 값은 모두 trip.js·my-ticket.js 한 곳에서 온다(결제 완료·내 예약과 같은 값, 같은 차수 표기). 여기서 따로 셈하지 않는다.
const shopsOf = (pkg) => ((pkg && pkg.stops) || []).filter((s) => s.kind !== 'anchor' && s.kind !== 'home');

/** 결제 전 탑승권 값. bk = 예약 모양(예약 이어 결제하면 그 예약, 아니면 패키지를 예약 모양으로 바꾼 것). */
function ticketModel(bk, rawShops) {
  const p = bk.package;
  const t0 = departOf(bk);
  const t1 = homeArriveOf(bk);
  const lt = lastTrainBlock(bk);
  const home = p.home && p.home.name && !/^(집|home)$/i.test(p.home.name) ? p.home.name : '';
  const rows = [];
  const ew = !bk.departure && exitWaveRowOf(bk); // 퇴장 순서(#688): "퇴장 · 2번째 순서 · ○○역 덜 붐벼요"
  if (ew) rows.push({ t: hm(t0 || ew.t), text: [ew.text, ...ew.more].join(' · ') });
  else if (t0) rows.push({ t: hm(t0), text: startRowOf(bk).text });
  (p.stops || []).forEach((s, i) => rows.push({ t: hm(s.eta), text: `${ordinal(i)} · ${s.name}`, stop: rawShops[i] }));
  if (lt && lt.time) rows.push({ t: lt.time, accent: true, text: `${lt.title}${lt.margin ? ` · ${lt.margin}` : ''}` });
  if (t1) rows.push({ t: hm(t1), text: home ? tt(`${home} 집 도착`, `Home, ${home}`) : tt('집 도착', 'Home') });
  return {
    from: startNameOf({ event_id: bk.event_id, area: p.area, venue: p.origin && p.origin.name }),
    to: home ? labelForName(home) : tt('집', 'Home'),
    dur: tripSpan(bk).text, day: t0 ? dayText(t0) : '', rows,
    inner: rawShops, barStops: rawShops.filter((x) => x.poi_kind === 'bar'),
  };
}

function ticketPreHTML(m, { failStop } = {}) {
  return `<article class="bx-tk" aria-label="${esc(tt('결제 전 탑승권', 'Boarding pass before payment'))}">
    <div class="bx-tk-top">
      <div class="bx-tk-head"><span class="bx-tk-logo"><img src="assets/mark-ticket-sm.svg" alt="" width="28" height="20"><b>${esc(tt('N차로 탑승권', 'N-charo boarding pass'))}</b></span>${m.day ? `<span class="bx-tk-day">${esc(m.day)}</span>` : ''}</div>
      <div class="bx-tk-route"><b>${esc(m.from)}</b>${m.dur ? `<span>${esc(m.dur)}</span>` : ''}<b>${esc(m.to)}</b></div>
      <ol class="bx-tk-rows">${m.rows.map((r) => {
        const bad = failStop && r.stop === failStop;
        return `<li class="${r.accent ? 'is-end' : ''}${bad ? ' is-bad' : ''}"><b class="num">${esc(r.t)}</b><span>${esc(r.text)}${bad ? esc(tt(' · 마감', ' · full')) : ''}</span></li>`;
      }).join('')}</ol>
    </div>
    <div class="bx-tk-tear"><i aria-hidden="true"></i><p>${esc(tt('결제하면 여기에 QR이 생겨요', 'Your QR appears here once you pay'))}</p></div>
  </article>`;
}

// ------------------------------------------------------------------ 값 계산
/** 1인 가격과 정가·할인(1인). 서버가 준 값만 쓴다. */
function priceOf(price, party) {
  const per = price.per_person === false ? Math.round((price.package_total || 0) / Math.max(1, party)) : (price.package_total || 0);
  const list = price.per_person === false ? Math.round((price.list_total || 0) / Math.max(1, party)) : (price.list_total || 0);
  const saving = Math.max(0, list - per);
  return { per, list: saving > 0 ? list : per, saving };
}

/**
 * 요금 줄: 서버 price.breakdown(1인 기준 항목)을 가게별 · 교통비 · 이용료 묶음으로 나눈다.
 * 줄 값의 합이 패키지 합계와 맞지 않거나(예전 예약 등 항목이 없을 때) 나눌 수 없으면 null → 한 줄 요약으로 대신한다.
 */
function feeLines(price) {
  const rows = Array.isArray(price && price.breakdown) ? price.breakdown : [];
  if (!rows.length) return null;
  const per = price.per_person !== false;
  const sumP = rows.reduce((a, r) => a + (Number(r.package) || 0), 0);
  const sumL = rows.reduce((a, r) => a + (Number(r.list) || 0), 0);
  if (!per || sumP !== Number(price.package_total) || sumL !== Number(price.list_total)) return null;
  const clean = (nm) => String(nm || '').replace(/\s*\(.*\)\s*$/, '').trim();
  const shops = []; const ride = { list: 0, pay: 0, n: 0 }; const extra = []; const apart = [];
  for (const r of rows) {
    const list = Number(r.list) || 0; const pay = Number(r.package) || 0;
    const name = String(r.name || '');
    if (r.separate_won > 0 || (r.kind === 'car' && r.separate_won != null)) { apart.push({ name: r.kind === 'car' ? tt('자차', 'Car') : tt('택시', 'Taxi'), list: 0, pay: 0, apart: apartText(r) }); continue; }
    if (list === 0 && pay === 0) continue;
    if (/귀가|따릉이|택시|지하철|버스|교통|ride home|bike|subway|taxi/i.test(name) && list >= 0 && !/물품보관함/.test(name)) { ride.list += list; ride.pay += pay; ride.n += 1; continue; }
    if (list > 0 && !/물품보관함|locker/i.test(name)) { shops.push({ name: clean(name.split(' · ')[0]), list, pay }); continue; }
    const fee = list === 0 && pay > 0;
    extra.push({ name: fee ? (getLang() === 'en' ? 'Service fee' : clean(name)) : clean(name), list, pay, fee });
  }
  extra.sort((x, y) => Number(y.fee) - Number(x.fee));
  const groups = [];
  if (shops.length) groups.push({ title: tt('가게별', 'By shop'), lines: shops });
  if (ride.n) groups.push({ lines: [{ name: tt('교통비', 'Transport'), list: ride.list, pay: ride.pay }] });
  if (apart.length) groups.push({ lines: apart });
  if (extra.length) groups.push({ lines: extra });
  return groups;
}

function feeHTML(pr, n, price, open) {
  const groups = feeLines(price) || [{ lines: [{ name: tt('패키지 (가게·교통)', 'Package'), list: pr.list, pay: pr.per }] }];
  const count = groups.reduce((a, g) => a + g.lines.length, 0);
  const fold = count > 6;
  const line = (l) => {
    if (l.apart) return `<li class="bx-fee-row is-apart"><span class="bx-fee-nm">${esc(l.name)}</span><span class="bx-fee-v">${esc(l.apart)}</span></li>`;
    const free = l.pay === 0;
    const deal = l.list > 0 && l.list > l.pay && l.pay > 0;
    const val = l.pay < 0 ? `−${won(-l.pay)}` : free ? tt('무료', 'Free') : won(l.pay);
    return `<li class="bx-fee-row${l.pay < 0 ? ' is-save' : ''}"><span class="bx-fee-nm">${esc(l.name)}${l.fee && l.pay > 0 ? `<span class="bx-fee-sub">${esc(tt('N차로 이용료', 'N-charo fee'))}</span>` : ''}</span><span class="bx-fee-v">${deal ? priceHTML({ list: l.list, pay: l.pay, off: false }) : `<b class="num">${esc(val)}</b>`}</span></li>`;
  };
  const body = groups.map((g) => `<div class="bx-fee-grp">${g.title ? `<h3>${esc(g.title)}</h3>` : ''}<ul>${g.lines.map(line).join('')}</ul></div>`).join('');
  return `<div class="bx-fee-hd"><h2 id="bx-h-fee">${esc(tt('요금', 'Price'))}<span class="bx-fee-unit">${esc(tt(' · 1인 기준', ' · per person'))}</span></h2>${fold ? `<button type="button" class="bx-fee-tg" aria-expanded="${open}" aria-controls="bx-fee-body">${esc(open ? tt('접기', 'Hide') : tt('자세히', 'Details'))}</button>` : ''}</div>
    <div class="bx-fee-body" id="bx-fee-body"${fold && !open ? ' hidden' : ''}>${body}</div>
    <div class="bx-fee-tot">
      <div class="bx-fee-pay"><span>${esc(tt('1인 결제', 'You pay'))}</span>${priceHTML({ list: pr.saving > 0 ? pr.list : null, pay: pr.per, big: true, save: true, cls: 'bx-fee-pv' })}</div>
      <p class="bx-fee-all num">${esc(tt(`총 ${people(n)} · 합계 ${won(pr.per * n)}`, `${people(n)} total · ${won(pr.per * n)}`))}</p>
    </div>
    <p class="bx-note">${esc(tt('첫 가게에 체크인하기 전까지 전액 환불돼요.', 'Full refund until your first check-in.'))}</p>`;
}

// ------------------------------------------------------------------ 한 장
async function renderBook(root, pkgId, bookingId) {
  let resumed = null;
  let src = findPackage(pkgId);
  const homePick = src ? ((getState().homePick || {})[src.id]) : undefined; // 코스 시트에서 고른 귀가 선택지
  if (src) src = withFaces(withHomePick(src, homePick)); // 고른 금액권 액면(#698)
  let serverNow = Date.now();
  if (bookingId) {
    root.innerHTML = '<div class="bx"><div data-role="e"></div></div>';
    try {
      const mine = await myBookings();
      if (mine.server_time && !Number.isNaN(Date.parse(mine.server_time))) serverNow = Date.parse(mine.server_time);
      resumed = (mine.bookings || []).find((x) => x.booking_id === bookingId) || null;
    } catch (err) { errorBlock(root.querySelector('[data-role="e"]'), err, () => renderBook(root, pkgId, bookingId)); return undefined; }
    if (!resumed) { emptyBlock(root.querySelector('[data-role="e"]'), tt('이 예약을 찾지 못했어요.', 'This booking was not found.'), `<a class="btn btn-primary btn-cta" href="#/my">${esc(tt('내 예약 보기', 'My bookings'))}</a>`, { mascot: true }); return undefined; }
    if (resumed.status !== 'pending_payment') { location.replace(`#/my/${encodeURIComponent(resumed.booking_id)}`); return undefined; }
    src = src || resumed.package;
  }
  if (!src || (!resumed && !src.plan_id && !(await isLocal()))) {
    root.innerHTML = '<div class="bx"><div data-role="e"></div></div>';
    emptyBlock(root.querySelector('[data-role="e"]'), tt('이 패키지는 계산한 지 오래돼 예약할 수 없어요. 다시 만들어 주세요.', 'This package is too old to book. Please build it again.'), startOver());
    return undefined;
  }
  const req0 = getState().request || {};
  const bkNow = (n) => (resumed ? { ...resumed, party_size: n } : bookingFromPackage(src, { party: n, homeName: homeForBooking().home_name || '', eventId: req0.event_id || null, mode: req0.mode || '' }));
  const model = ticketModel(bkNow(0), shopsOf(resumed ? resumed.package : src));
  const KEY_SLOT = slotOf(src);
  const PARTY_SLOT = `${KEY_SLOT}_party`;
  const price = resumed ? resumed.price : (src.price || {});
  const planAges = agesOf(getState().request || {});
  let ages;
  try { const j = JSON.parse(store.get(PARTY_SLOT)); ages = j && typeof j === 'object' ? agesOf({ party_ages: j }) : null; } catch (_) { ages = null; }
  if (resumed) ages = agesOf({ party_ages: (resumed.package || {}).party_ages, party_size: resumed.party_size });
  ages = ages || { ...planAges };
  if (totalOf(ages) > MAX_PARTY) ages = { adult: MAX_PARTY, teen: 0, child: 0 };
  const startAges = { ...ages };
  const holdEnd = resumed ? Date.parse(resumed.created_at) + HOLD_MIN * 60000 : NaN;
  const skew = serverNow - Date.now();
  const pr = () => priceOf(price, totalOf(ages));
  let failStop = null;
  let feeOpen = false;

  const card = (id, ico, label, right, on) => `<div class="bx-pm${on ? ' is-on' : ''}" ${on ? 'aria-current="true"' : 'aria-disabled="true"'}>${ico}<span class="bx-pm-t">${esc(label)}</span>${right ? `<span class="bx-pm-r">${esc(right)}</span>` : on ? '<i class="bx-pm-dot" aria-hidden="true"></i>' : ''}</div>`;
  root.innerHTML = `<div class="bx">
    <header class="bx-head"><h1>${esc(tt('예약과 결제', 'Book and pay'))}</h1></header>
    ${await localNoteHTML()}
    <div class="bx-grid">
      <div class="bx-left">
        <section class="bx-band" data-role="band" aria-label="${esc(tt('탑승권', 'Boarding pass'))}">
          <div data-role="tk">${ticketPreHTML(model)}</div>
          <p class="bx-hold" data-role="hold" role="timer"></p>
        </section>
        <div data-role="fail"></div>
        <section class="bx-sec" aria-labelledby="bx-h-party">
          <h2 id="bx-h-party">${esc(tt('인원', 'People'))}</h2>
          <div data-role="party"${((resumed ? resumed.package : src) || {}).home_choice && ((resumed ? resumed.package : src) || {}).home_choice.mode !== 'transit' ? ' class="is-taxi-home"' : ''}>${partyRowsHTML(ages, 'bx-party-l')}</div>
          <div class="bx-nick">
            <label for="bk-nick">${esc(tt('예약자 닉네임', 'Booked under'))}</label>
            <input id="bk-nick" class="input" maxlength="12" required autocomplete="nickname" value="${esc(resumed ? resumed.nickname : savedNick())}" aria-describedby="bk-nick-h">
            <p class="bx-hint" id="bk-nick-h" data-hint="${esc(tt('가게에서 이 이름으로 불러 드려요', 'The shop calls you by this name'))}">${esc(tt('가게에서 이 이름으로 불러 드려요', 'The shop calls you by this name'))}</p>
          </div>
        </section>
        <section class="bx-sec" aria-labelledby="bx-h-pay">
          <h2 id="bx-h-pay">${esc(tt('결제 수단', 'Payment method'))}</h2>
          <div class="bx-pms">
            ${card('demo', I.demo, tt('시연 결제 · 돈이 나가지 않아요', 'Demo payment · no money moves'), '', true)}
            ${card('card', I.card, tt('카드', 'Card'), tt('본선 뒤 열려요', 'Opens after the finals'), false)}
            ${card('easy', I.easy, tt('간편결제', 'Easy pay'), tt('본선 뒤 열려요', 'Opens after the finals'), false)}
          </div>
        </section>
      </div>
      <aside class="bx-side">
        <section class="bx-sec bx-fee" aria-labelledby="bx-h-fee">
          <div data-role="fee"></div>
        </section>
        <div class="bx-bar">
          <div data-role="err" class="bx-err"></div>
          <div class="bx-bar-in">
            <div class="bx-bar-sum"><span data-role="bar-n"></span><strong class="num" data-role="bar-total"></strong></div>
            <button type="button" class="btn btn-primary btn-cta" data-role="pay"></button>
          </div>
        </div>
      </aside>
    </div>
  </div>`;
  document.body.classList.add('has-buybar');
  const $ = (s) => root.querySelector(s);
  const btn = $('[data-role="pay"]');
  /** 술 중심 가게가 든 동선을 미성년 일행으로 바꾸면 이 동선은 쓸 수 없다(엔진 규칙, #379). 동선을 다시 짜야 한다. */
  const blocked = () => hasMinor(ages) && !hasMinor(planAges) && model.barStops.length > 0;
  const paint = () => {
    const n = totalOf(ages);
    const p = pr();
    const feeEl = $('[data-role="fee"]');
    feeEl.innerHTML = feeHTML(p, n, price, feeOpen);
    const tg = feeEl.querySelector('.bx-fee-tg');
    if (tg) tg.onclick = () => { feeOpen = !feeOpen; paint(); const again = $('.bx-fee-tg'); if (again) again.focus(); };
    $('[data-role="bar-n"]').textContent = tt(`${people(n)} 합계`, `${people(n)} total`);
    $('[data-role="bar-total"]').textContent = won(p.per * n);
    const bad = blocked();
    btn.disabled = bad || !!failStop;
    btn.textContent = failStop ? tt(`${failStop.n}를 바꾸면 결제돼요`, 'Change that stop to pay') : bad ? tt('동선을 다시 짜야 결제돼요', 'Rebuild the route to pay') : tt('결제하기', 'Pay');
    btn.setAttribute('aria-label', `${btn.textContent} ${people(n)} ${won(p.per * n)}`);
    $('[data-role="tk"]').innerHTML = ticketPreHTML(model, { failStop: failStop && failStop.stop });
    $('[data-role="fail"]').innerHTML = failStop ? failHTML(failStop) : bad
      ? `<section class="bx-fail"><h2>${esc(tt('이 동선에는 술 중심 가게가 있어요', 'This route has a bar'))}</h2><p>${esc(tt('청소년·어린이가 함께면 술 중심 가게는 뺄 수밖에 없어요. 인원에 맞춰 다시 짜 드릴게요.', 'Bars are left out when teens or children come along. We will plan again for your party.'))}</p><a class="bx-fail-link" href="#/start">${esc(tt('다시 짜기', 'Plan again'))}</a></section>` : '';
  };
  const failHTML = (f) => `<section class="bx-fail" role="alert"><h2>${esc(f.title)}</h2><p>${esc(f.text)}</p><a class="bx-fail-link" href="#/packages">${esc(tt('다른 동선 보기', 'See other routes'))}</a></section>`;
  const tick = () => {
    const el = $('[data-role="hold"]');
    if (!el) return;
    if (!resumed || Number.isNaN(holdEnd)) {
      el.innerHTML = `${ICON.clock}<span>${esc(failStop ? tt('자리가 찬 가게를 바꾸면 이어서 결제할 수 있어요', 'Swap the full stop to pay') : tt('결제하는 순간 자리를 잡아요', 'Seats are held the moment you pay'))}</span>`;
      return;
    }
    const ms = holdEnd - (Date.now() + skew);
    if (ms <= 0) { el.innerHTML = `${ICON.clock}<span>${esc(tt('자리를 잡아 둔 30분이 지났어요. 서둘러 결제해 주세요.', 'The 30-minute hold has run out. Please pay soon.'))}</span>`; return; }
    const left = Math.ceil(ms / 60000);
    el.innerHTML = `${ICON.clock}<span>${esc(tt(`${hm(new Date(holdEnd).toISOString())}까지 자리를 잡아 뒀어요 · ${fmtDur(left)} 남음`, `Seats held until ${hm(new Date(holdEnd).toISOString())} · ${fmtDur(left)} left`))}</span>`;
  };
  // 자리가 모자라 409 가 난 뒤 '다른 동선 보기': 같은 인원이 그대로 예약되는 코스만 보여 준다(#649). 모자란 코스는 목록에서 뺀다
  $('[data-role="fail"]').addEventListener('click', async (e) => {
    const a = e.target.closest('.bx-fail-link');
    if (!a || !failStop || !src.plan_id) return;
    e.preventDefault();
    const n = totalOf(ages);
    try {
      const seats = await planSeats(src.plan_id, n);
      const rows = (seats && seats.packages) || [];
      const ok = new Set(rows.filter((x) => x.bookable).map((x) => x.package_id));
      const mine = getState().packages || [];
      const keep = mine.filter((p) => ok.has(p.id));
      if (rows.length && !keep.length) {
        const f = $('[data-role="fail"]').querySelector('p');
        if (f) f.textContent = tt(`지금은 ${n}명이 한 번에 예약되는 동선이 없어요. 인원을 줄여서 다시 해 주세요.`, `No route has seats for ${n} right now. Lower the party and try again.`);
        return;
      }
      if (keep.length && keep.length < mine.length) {
        setState({ packages: keep, pick: 0 });
        toast(tt(`${n}명 자리가 모자란 동선 ${mine.length - keep.length}개는 뺐어요`, `Hid ${mine.length - keep.length} route(s) without seats for ${n}`));
      }
    } catch (_) { /* 확인이 안 되면 예전처럼 목록으로 */ }
    location.hash = '#/packages';
  });
  bindParty($('[data-role="party"]'), ages, () => { failStop = null; $('[data-role="err"]').innerHTML = ''; paint(); tick(); });
  paint();
  tick();
  const timer = setInterval(tick, 20000);

  let idemKey = store.get(KEY_SLOT) || store.set(KEY_SLOT, newIdempotencyKey());
  const nickEl = $('#bk-nick');
  const nickHint = $('#bk-nick-h');
  const nickOk = () => { nickEl.classList.remove('is-bad'); nickEl.removeAttribute('aria-invalid'); nickHint.classList.remove('is-bad'); nickHint.textContent = nickHint.dataset.hint; };
  nickEl.addEventListener('input', nickOk);
  const say = (msg, more = '') => { $('[data-role="err"]').innerHTML = `<div class="state-error" role="alert">${ICON.alert}<div class="msg"><p>${esc(msg)}</p>${more}</div></div>`; };
  const sameAsResumed = (nick) => resumed && nick === resumed.nickname && ['adult', 'teen', 'child'].every((k) => (ages[k] || 0) === (startAges[k] || 0));

  btn.addEventListener('click', async () => {
    const nick = $('#bk-nick').value.trim();
    $('[data-role="err"]').innerHTML = '';
    if (!nick) {
      nickEl.classList.add('is-bad'); nickEl.setAttribute('aria-invalid', 'true');
      nickHint.classList.add('is-bad'); nickHint.textContent = tt('닉네임을 넣어 주세요', 'Please enter a nickname');
      nickEl.scrollIntoView({ block: 'center', behavior: 'smooth' });
      nickEl.focus({ preventScroll: true });
      return;
    }
    btn.disabled = true;
    btn.classList.add('is-busy');
    try {
      const n = totalOf(ages);
      const body = { plan_id: src.plan_id || null, package_id: src.id || pkgId, party_size: n, nickname: nick, ...(hasMinor(ages) ? { party_ages: { ...ages } } : {}), ...homeForBooking(), ...vouchersForBooking(src), ...(homePick != null ? { home_option: homePick, ...(src.home_choice ? { home_kind: src.home_choice.mode } : {}) } : {}) };
      const paid = await wave(async () => {
        let bk = sameAsResumed(nick) ? resumed : null;
        if (!bk) {
          try { bk = await createBooking(body, idemKey); } catch (err) {
            if (err.code !== 'idempotency_conflict') throw err;
            idemKey = store.set(KEY_SLOT, newIdempotencyKey()); // 인원·닉네임을 바꿔 내용이 달라졌으면 새 예약으로 한 번 더
            bk = await createBooking(body, idemKey);
          }
        }
        const r = await payBooking(bk.booking_id);
        if (r && r.booking_id && r.status === 'confirmed') return r;
        const mine = await myBookings();
        return (mine.bookings || []).find((x) => x.booking_id === bk.booking_id) || r;
      }, 'pay', HOLD);
      try { localStorage.setItem(NICK_KEY, nick); } catch (_) { /* 무시 */ }
      store.del(KEY_SLOT);
      store.del(PARTY_SLOT);
      clearInterval(timer);
      renderDone(root, paid, src);
    } catch (err) {
      btn.classList.remove('is-busy');
      btn.disabled = false;
      const d = err.detail && typeof err.detail === 'object' ? err.detail : {};
      if (err.code === 'plan_expired') emptyBlock($('[data-role="err"]'), err.message, startOver());
      else if (err.code === 'sold_out' || err.code === 'closed') {
        const msg = String(err.message || '');
        const stop = model.inner.find((s) => s.name && msg.includes(s.name)) || null;
        const idx = stop ? model.inner.indexOf(stop) : -1;
        const nm = idx >= 0 ? ordinal(idx) : tt('가게', 'stop');
        const few = err.code === 'sold_out' && typeof d.remaining === 'number' && d.remaining > 0;
        failStop = {
          stop, n: nm,
          title: err.code === 'closed' ? tt(`${nm}가 오늘 문을 닫았어요`, `${nm} has closed for today`) : tt(`${nm} 자리가 방금 찼어요`, `${nm} just filled up`),
          text: few ? tt(`남은 자리가 ${d.remaining}석이에요. 인원을 줄이거나 다른 동선을 골라 주세요.`, `${d.remaining} seats left. Lower the party or pick another route.`)
            : tt('같은 시간에 갈 수 있는 다른 동선을 골라 주세요.', 'Pick another route that fits the same time.'),
        };
        if (few) failStop = { ...failStop, n: tt('인원', 'party') };
        paint(); tick();
        $('[data-role="fail"]').scrollIntoView({ block: 'center', behavior: 'smooth' });
      } else errorBlock($('[data-role="err"]'), err, () => btn.click());
    }
  });
  return () => { clearInterval(timer); document.body.classList.remove('has-buybar'); };
}

// ------------------------------------------------------------------ 완료: QR이 붙은 탑승권(확인 17 · B3)
function renderDone(root, b, src) {
  document.body.classList.remove('has-buybar');
  const total = b.price && b.price.package_total != null ? b.price.package_total : 0;
  const detailHref = b.booking_id ? `#/my/${encodeURIComponent(b.booking_id)}` : '#/my';
  // 결제를 마치면 이 화면은 '내 예약'에 속한다: 왼쪽 메뉴·아래 탭도 내 예약에 불을 켠다(다음 화면 이동 때 main.js 가 다시 맞춘다)
  document.querySelectorAll('[data-route]').forEach((a) => { if (a.dataset.route === 'my') a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
  root.innerHTML = `<div class="bx bx-done">
    <div class="bx-done-top"><p class="bx-done-p">${esc(tt(`${won(total)} 결제를 마쳤어요.`, `${won(total)} paid.`))}</p>${b.qr ? `<button type="button" class="btn btn-secondary bx-done-qr" data-role="open-qr">${esc(tt('체크인 QR 보기', 'Show check-in QR'))}</button>` : ''}</div>
    <div class="bx-done-tk">${ticketHTML(b)}
      <div class="bx-done-act">
        <a class="btn btn-secondary btn-block" href="${detailHref}" data-role="to-my">${esc(tt('자세히 보기 · 길 안내', 'Details and route guide'))}</a>
      </div>
    </div>
    <div class="bx-done-ad">${partnerSlotHTML('done', b.package)}</div>
  </div>`;   // 버튼은 탑승권 바로 아래(이 예약의 버튼으로 읽히게), 광고는 맨 아래(12-18 사장님)
  window.scrollTo(0, 0);
  const tk = root.querySelector('.tk');
  if (tk) tk.classList.add('tk-in');
  // 상세 단추를 탑승권 안 파란 QR 칸 맨 아래로 옮긴다(예약 표 안의 단추로 읽히게, 예약이 여럿이어도 각자 자기 표 안)
  const stub = root.querySelector('.bx-done-tk .tk-stub');
  const act = root.querySelector('.bx-done-act');
  if (stub && act) { stub.appendChild(act); act.classList.add('in-stub'); }
  mountTicketQRs(root);
  // 작은 화면(390×844)에서 탑승권 아래 QR이 하단 메뉴에 잘려(사용성 시험 N16) 위에서 한 번에 크게 여는 단추를 둔다
  const qrBtn = root.querySelector('[data-role="open-qr"]');
  if (qrBtn) qrBtn.addEventListener('click', () => openQrSheet(b));
  // 내 예약으로 가면서: 길 안내 입구 안내, 취향 모델이 쓰인 목록이면 "다음 추천에 반영"(되돌릴 수 있게, 262:1478)
  root.querySelector('[data-role="to-my"]').addEventListener('click', () => {
    const pf = src && src.preference;
    if (!(pf && pf.applied && src.plan_id)) toast(tt('예약했어요. 길 안내는 여기서 볼 수 있어요', 'Booked. Your route guide is here'));
    else {
      tasteToast(tt('다음 추천 순서에 반영할게요', 'We will use this pick for the next order'), {
        undo: async () => {
          const r = await api.post(`/api/preference/choice/${encodeURIComponent(src.plan_id)}/undo`, {});
          return r && r.undone ? tt('반영하지 않을게요', 'This pick will not be used') : tt('그 뒤 기록이 있어 취소하지 못했어요', 'Could not undo after newer history');
        },
      });
    }
  });
}
