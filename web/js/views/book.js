// 예약 확정(#/book/<package_id>) -> 결제(#/book/<package_id>/pay/<booking_id>) -> 내 예약(#/my).
// 예약은 "다음"에서 결제 대기로 만들어지고, "결제 완료"에서 확정된다. 실제 결제는 없다.
// 화면은 Figma 확정안(64:119, 12-16): 왼쪽 단계 카드(1 인원·닉네임, 2 결제 수단, 3 예약 검토) + 오른쪽 요약 카드.
// 폰에서는 같은 카드를 한 줄로 쌓는다. 두 경로가 같은 틀(.bx)을 쓰고 열려 있는 단계만 다르다.
import { tt } from '../i18n.js';
import { findPackage, getState, HOMES } from '../state.js';
import { esc, won, dateLabel, people, hm } from '../format.js';
import { emptyBlock, errorBlock, ICON, spanText, homePlan, toast } from '../ui.js';
import { createBooking, newIdempotencyKey, payBooking, myBookings, isLocal, localNoteHTML } from '../booking.js';
import { shortTitle } from './packages.js';
import { wave } from '../wave.js';
import { api } from '../api.js';
import { tasteToast } from '../taste.js';
import { leafletReady } from '../map.js';
import { routeOf } from '../routes-map.js';
import { agesOf, hasMinor, totalOf } from '../party.js';

const NICK_KEY = 'nchalo.nickname';
const HOLD_MIN = 30; // server/booking.py PENDING_HOLD_MIN: 결제 대기 예약이 자리를 잡아 두는 시간
const savedNick = () => { try { return localStorage.getItem(NICK_KEY) || ''; } catch (_) { return ''; } };
const PAY_ICON = {
  card: '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="3" y="5.5" width="18" height="13" rx="2"/><path d="M3 10h18M6.5 15h4"/></svg>',
  easy: '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11.5 18h1"/></svg>',
  bank: '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3.5 9.5 12 4l8.5 5.5M5.5 10v7M9.5 10v7M14.5 10v7M18.5 10v7M3.5 20h17"/></svg>',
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
  const preset = HOMES.find((h) => h.id === form.home);
  const near = saved && typeof saved.lat === 'number' && Math.hypot(saved.lat - ll.lat, saved.lng - ll.lng) < 0.01 ? saved.name : null;
  const name = req.home_name || ll.name || (preset ? preset.ko.replace(/\s*\(.*\)$/, '') : null) || (form.customHome && form.customHome.name) || near || null;
  return { home: { lat: ll.lat, lng: ll.lng }, ...(name ? { home_name: String(name).slice(0, 40) } : {}) };
}
const startOver = () => `<a class="btn btn-primary btn-cta" href="#/start">${esc(tt('패키지 다시 만들기', 'Build packages again'))}</a>`;
const slotOf = (pkg) => `nc_idem_${pkg.plan_id || ''}_${pkg.id}`;
const store = {
  get: (k) => { try { return sessionStorage.getItem(k); } catch (_) { return null; } },
  set: (k, v) => { try { sessionStorage.setItem(k, v); } catch (_) { /* 무시 */ } return v; },
  del: (k) => { try { sessionStorage.removeItem(k); } catch (_) { /* 무시 */ } },
};

/** 연령 구성이 청소년·어린이를 포함하고 인원을 바꾸지 않았을 때만 예약에 싣는다(#379). 합계는 늘 party_size. */
function agesForBooking(party) {
  const a = agesOf(getState().request || {});
  return hasMinor(a) && totalOf(a) === party ? { party_ages: a } : {};
}

export async function render(root, { params }) {
  const pkgId = decodeURIComponent(params[0] || '');
  return params[1] ? renderPay(root, pkgId, decodeURIComponent(params[1])) : renderForm(root, pkgId);
}

// ------------------------------------------------------------------ 틀: 머리, 요약 카드, 단계 카드
const head = (pkgId) => `<header class="bx-head">
  <h1>${esc(tt('예약 확인과 결제', 'Review and pay'))}</h1>
</header>`;

const stepH = (n, text) => `<h2 class="bx-step-h">${n}. ${esc(text)}</h2>`;
const T = {
  s1: () => tt('인원과 결제 시기', 'People and when to pay'),
  s2: () => tt('결제 수단 선택', 'Payment method'),
  s3: () => tt('예약 검토', 'Review'),
};
const stepClosed = (n, text) => `<section class="bx-card bx-step" aria-labelledby="bx-s${n}">${stepH(n, text).replace('<h2', `<h2 id="bx-s${n}"`)}</section>`;

/** 요약 카드에 필요한 값을 패키지(예약 전)나 예약(결제 전) 어느 쪽에서든 같은 모양으로 만든다. */
function viewOf(src, { party, per, total }) {
  const stops = src.stops || [];
  const first = stops[0] || {};
  const inner = stops.filter((s) => s.kind !== 'home' && s.kind !== 'anchor');
  const home = stops.find((s) => s.kind === 'home');
  const when = (s) => s.arrive || s.eta || s.depart;
  const hp = (src.home_plan || (src.ride_home && src.ride_home.home_plan)) || null;
  return {
    pkg: src, party, per, total,
    title: src.title ? shortTitle(src) : '',
    stops: inner.map((s) => ({ name: s.name, at: when(s) })),
    day: first.depart || first.arrive || first.eta,
    span: first.kind ? spanText(src) : (inner[0] ? tt(`첫 가게 ${hm(when(inner[0]))} 도착`, `First stop at ${hm(when(inner[0]))}`) : ''),
    eventEnd: src.mode === 'event' && first.kind === 'anchor' ? first.depart : null,
    home, hp, plan: src.after_last_train !== undefined || hp || src.ride_home ? homePlan(src) : null,
  };
}
const nth = (i) => tt(`${i + 2}차`, `Stop ${i + 2}`);
const subLine = (v) => {
  const n = v.stops.length;
  const ords = v.stops.map((_, i) => nth(i)).join(' · ');
  const way = v.plan ? (v.plan.mode === 'subway' ? tt('막차 귀가', 'last-train ride home') : v.plan.mode === 'taxi_share' ? tt('동승 택시 귀가', 'shared taxi home') : tt('귀가', 'ride home')) : '';
  return [n ? ords : '', way].filter(Boolean).join(' · ');
};

function rowsHTML(v) {
  const row = (k, t) => `<li class="bx-row"><span>${esc(k)}</span>${t ? `<span class="num">${esc(t)}</span>` : ''}</li>`;
  const out = v.stops.map((s, i) => row(`${nth(i)} ${s.name}`, hm(s.at)));
  if (v.plan) {
    if (v.plan.mode === 'subway' && v.hp && v.hp.station && v.hp.last_train) out.push(row(tt(`${v.hp.station}역 막차`, `${v.hp.station} Stn last train`), v.hp.last_train));
    else out.push(row(v.plan.v, ''));
  }
  if (v.home && v.home.arrive) {
    const generic = !v.home.name || /^(집|home)$/i.test(v.home.name);
    out.push(row(generic ? tt('집 도착', 'Arrive home') : tt(`${v.home.name} 도착`, `Home: ${v.home.name}`), hm(v.home.arrive)));
  }
  return out.join('');
}

/** 합계까지 바뀌는 부분. 인원을 바꾸면 이것만 다시 그린다. */
function itemsHTML(v, { change }) {
  const chg = change ? `<a class="bx-chg" href="#/book/${encodeURIComponent(v.pkgId)}" aria-label="${esc(tt('인원 변경', 'Change people'))}">${esc(tt('변경', 'Change'))}</a>` : '';
  const day = v.day ? dateLabel(v.day) : '';
  const dayLine = v.eventEnd ? `${day} · ${tt('공연 끝', 'Show ends')} ${hm(v.eventEnd)}` : day;
  return `
    <section class="bx-item"><h3>${esc(tt('무료 취소', 'Free cancellation'))}</h3>
      <p>${esc(tt('첫 가게에 체크인하기 전까지 전액 환불돼요', 'Full refund until your first check-in'))}</p></section>
    <section class="bx-item"><h3>${esc(tt('날짜', 'Date'))}</h3>
      ${dayLine ? `<p class="num">${esc(dayLine)}</p>` : ''}${v.span ? `<p class="num">${esc(v.span)}</p>` : ''}</section>
    <section class="bx-item bx-item-split"><div><h3>${esc(tt('인원', 'People'))}</h3><p class="num" data-role="s-party">${esc(people(v.party))}</p></div>${chg}</section>
    <section class="bx-item"><h3>${esc(tt('동선', 'Route'))}</h3><ul class="bx-rows">${rowsHTML(v)}</ul></section>
    <section class="bx-item"><h3>${esc(tt('요금 내역', 'Price'))}</h3><ul class="bx-rows">
      <li class="bx-row"><span class="num">${esc(tt(`1인 ${won(v.per)} × ${v.party}명`, `${won(v.per)} × ${v.party}`))}</span><span class="num">${esc(won(v.total))}</span></li>
      <li class="bx-row"><span>${esc(tt('결제 수수료', 'Payment fee'))}</span><span class="num">${esc(won(0))}</span></li></ul></section>
    <div class="bx-total"><span>${esc(tt('합계', 'Total'))}</span><strong class="num" data-role="s-total">${esc(won(v.total))}</strong></div>`;
}

function summaryHTML(v, { change }) {
  return `<section class="bx-card bx-sum" aria-label="${esc(tt('예약 요약', 'Booking summary'))}">
    <div class="bx-sum-in">
      <div class="bx-sum-head">
        <div class="bx-thumb" data-role="thumb" aria-hidden="true" hidden></div>
        <div class="bx-sum-name"><p class="bx-sum-title">${esc(v.title)}</p>${subLine(v) ? `<p>${esc(subLine(v))}</p>` : ''}</div>
      </div>
    </div>
    <div data-role="sum-items">${itemsHTML(v, { change })}</div>
  </section>`;
}

/** 오른쪽 카드 머리의 코스 지도 조각. 지도를 못 불러오면 칸째 숨긴다. */
function drawThumb(el, v) {
  const pts = [];
  const first = (v.pkg.stops || []).find((s) => typeof s.lat === 'number');
  if (first && first.kind === 'anchor') pts.push([first.lat, first.lng]);
  const stops = (v.pkg.stops || []).filter((s) => s.kind !== 'home' && s.kind !== 'anchor' && typeof s.lat === 'number');
  stops.forEach((s) => pts.push([s.lat, s.lng]));
  if (!leafletReady() || !stops.length) return () => {};
  const L = window.L;
  el.hidden = false;
  const map = L.map(el, { zoomControl: false, attributionControl: true, dragging: false, scrollWheelZoom: false, doubleClickZoom: false, touchZoom: false, boxZoom: false, keyboard: false, tap: false });
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" tabindex="-1">OSM</a>' }).addTo(map);
  map.attributionControl.setPrefix(false);
  const legs = v.pkg.legs ? routeOf(v.pkg).legs.map((l) => l.line) : [];
  (legs.length ? legs : [pts]).forEach((line) => L.polyline(line, { color: '#1f5bff', weight: 4, opacity: 0.95, interactive: false }).addTo(map));
  stops.forEach((s) => L.marker([s.lat, s.lng], { interactive: false, keyboard: false, icon: L.divIcon({ className: 'bx-pin', html: '', iconSize: [14, 14], iconAnchor: [7, 7] }) }).addTo(map));
  const bounds = L.latLngBounds(stops.map((s) => [s.lat, s.lng]));
  map.fitBounds(bounds, { padding: [14, 14], maxZoom: 16 });
  setTimeout(() => { try { map.invalidateSize(); map.fitBounds(bounds, { padding: [14, 14], maxZoom: 16 }); } catch (_) { /* 지도 제거됨 */ } }, 160);
  return () => map.remove();
}

/** 요약 카드 아래: 남은 자리가 적을 때만 보이는 안내. 서버가 준 값이 없으면 그리지 않는다. */
function seatsNote(pkg) {
  const cap = pkg && pkg.meta && pkg.meta.seat_capacity;
  if (!cap) return '';
  const low = (pkg.stops || []).filter((s) => s.kind === 'alley').map((s) => {
    const c = cap[String(s.alley_code ?? s.ref)];
    return c && typeof c.remaining_seats === 'number' && c.remaining_seats < 300 ? { name: s.name, n: c.remaining_seats } : null;
  }).filter(Boolean);
  if (!low.length) return '';
  return `<div class="bx-note"><span class="bx-note-ico">${ICON.clock}</span><div>
    <p class="bx-note-h">${esc(tt('남은 자리가 많지 않아요', 'Seats are running low'))}</p>
    ${low.map((x) => `<p>${esc(x.name)} · ${esc(x.n <= 0 ? tt('자리 없음', 'no seats left') : tt(`남은 자리 ${x.n.toLocaleString('ko-KR')}석`, `${x.n} seats left`))}</p>`).join('')}
  </div></div>`;
}

// ------------------------------------------------------------------ 1. 예약 확정
async function renderForm(root, pkgId) {
  const pkg = findPackage(pkgId);
  if (!pkg || (!pkg.plan_id && !(await isLocal()))) {
    root.innerHTML = `<div class="bx">${head(pkgId)}<div data-role="e"></div></div>`;
    emptyBlock(root.querySelector('[data-role="e"]'), tt('이 패키지는 계산한 지 오래돼 예약할 수 없어요. 다시 만들어 주세요.', 'This package is too old to book. Please build it again.'), startOver());
    return undefined;
  }
  const per = (pkg.price && pkg.price.package_total) || 0;
  // 두 번 누름·재시도·응답을 못 받고 새로고침해도 예약은 한 건: 결제를 마칠 때까지 키를 이 탭에 유지한다
  // (결제 화면의 "변경"으로 돌아와 그대로 다시 눌러도 같은 예약이다)
  const KEY_SLOT = slotOf(pkg);
  const PARTY_SLOT = `${KEY_SLOT}_party`;
  const savedParty = Number(store.get(PARTY_SLOT));
  let party = Math.max(1, Math.min(8, savedParty || (getState().request && getState().request.party_size) || 1));
  const v = { ...viewOf(pkg, { party, per, total: per * party }), pkgId };
  root.innerHTML = `<div class="bx">${head(pkgId)}
    ${await localNoteHTML()}
    <div class="bx-grid">
      <form class="bx-left" novalidate>
        <div class="bx-steps">
          <section class="bx-card bx-step" aria-labelledby="bx-s1">
            ${stepH(1, T.s1()).replace('<h2', '<h2 id="bx-s1"')}
            <div class="bx-fields">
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
                <p class="hint" id="bk-nick-h">${esc(tt('거점에서 예약을 확인할 때 보여요. 실명이 아니어도 돼요.', 'Shown at the shop when you check in. It need not be your real name.'))}</p>
              </div>
            </div>
          </section>
          ${stepClosed(2, T.s2())}
          ${stepClosed(3, T.s3())}
        </div>
        <div class="bx-go">
          <div data-role="err"></div>
          <button type="submit" class="btn btn-primary btn-cta btn-block">${esc(tt('결제로 넘어가기', 'Go to payment'))}</button>
        </div>
      </form>
      <aside class="bx-side">${summaryHTML(v, { change: false })}${seatsNote(pkg)}</aside>
    </div></div>`;
  const $ = (s) => root.querySelector(s);
  const closeThumb = drawThumb($('[data-role="thumb"]'), v);
  const drawParty = () => {
    $('#bk-party').textContent = people(party);
    const nv = { ...v, party, total: per * party };
    $('[data-role="sum-items"]').innerHTML = itemsHTML(nv, { change: false });
    const go = $('button[type="submit"]');
    go.setAttribute('aria-label', `${tt('결제로 넘어가기', 'Go to payment')}, ${people(party)} ${won(per * party)}`);
  };
  drawParty();
  root.querySelectorAll('[data-step]').forEach((b) => b.addEventListener('click', () => { party = Math.max(1, Math.min(8, party + Number(b.dataset.step))); drawParty(); }));
  let idemKey = store.get(KEY_SLOT) || store.set(KEY_SLOT, newIdempotencyKey());
  const say = (msg, more = '') => { $('[data-role="err"]').innerHTML = `<div class="state-error" role="alert">${ICON.alert}<div class="msg"><p>${esc(msg)}</p>${more}</div></div>`; };
  $('form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const nick = $('#bk-nick').value.trim();
    const btn = $('button[type="submit"]');
    if (!nick) { say(tt('닉네임을 넣어 주세요.', 'Please enter a nickname.')); $('#bk-nick').focus(); return; }
    btn.disabled = true;
    btn.classList.add('is-busy');
    try {
      const body = { plan_id: pkg.plan_id || null, package_id: pkg.id, party_size: party, nickname: nick, ...agesForBooking(party), ...homeForBooking() };
      const b = await wave(async () => {
        try { return await createBooking(body, idemKey); } catch (err) {
          if (err.code !== 'idempotency_conflict') throw err;
          idemKey = store.set(KEY_SLOT, newIdempotencyKey()); // 인원·닉네임을 바꿔 내용이 달라졌으면 새 예약으로 한 번 더
          return createBooking(body, idemKey);
        }
      }, 'book');
      try { localStorage.setItem(NICK_KEY, nick); } catch (_) { /* 무시 */ }
      store.set(PARTY_SLOT, String(party));
      location.replace(`#/book/${encodeURIComponent(pkgId)}/pay/${encodeURIComponent(b.booking_id)}`);
    } catch (err) {
      btn.disabled = false;
      btn.classList.remove('is-busy');
      const d = err.detail && typeof err.detail === 'object' ? err.detail : {};
      if (err.code === 'plan_expired') emptyBlock($('[data-role="err"]'), err.message, startOver());
      else if (err.code === 'sold_out') say(typeof d.remaining === 'number' && d.remaining > 0
        ? tt(`남은 자리가 ${d.remaining}석이라 다른 패키지를 골라 주세요. 인원을 줄여도 돼요.`, `Only ${d.remaining} seats left. Pick another package or fewer people.`)
        : tt('자리가 다 찼어요. 다른 패키지를 골라 주세요.', 'Sold out. Please pick another package.'), startOver());
      else if (err.code === 'closed') say(tt('이 가게는 오늘 마감했어요. 다른 패키지를 골라 주세요.', 'This shop has closed for today. Please pick another package.'), startOver());
      else errorBlock($('[data-role="err"]'), err, () => $('form').requestSubmit());
    }
  });
  return closeThumb;
}

// ------------------------------------------------------------------ 2. 결제
async function renderPay(root, pkgId, bookingId) {
  // 뒤로는 패키지로 간다. 인원을 바꾸려면 단계 1의 "변경"으로 예약 확정 화면에 돌아간다(같은 내용이면 같은 예약).
  root.innerHTML = `<div class="bx">${head(pkgId)}<div data-role="body"></div></div>`;
  const body = root.querySelector('[data-role="body"]');
  let b;
  let serverNow = Date.now();
  try {
    const mine = await myBookings();
    if (mine.server_time && !Number.isNaN(Date.parse(mine.server_time))) serverNow = Date.parse(mine.server_time);
    b = (mine.bookings || []).find((x) => x.booking_id === bookingId);
  } catch (err) { errorBlock(body, err, () => renderPay(root, pkgId, bookingId)); return undefined; }
  if (!b) { emptyBlock(body, tt('이 예약을 찾지 못했어요.', 'This booking was not found.'), `<a class="btn btn-primary btn-cta" href="#/my">${esc(tt('내 예약 보기', 'My bookings'))}</a>`, { mascot: true }); return undefined; }
  if (b.status !== 'pending_payment') { location.replace('#/my'); return undefined; }
  const skew = serverNow - Date.now();
  const holdEnd = Date.parse(b.created_at) + HOLD_MIN * 60000;
  const total = b.price.package_total;
  const v = { ...viewOf(b.package, { party: b.party_size, per: b.price.per_person, total }), pkgId, title: shortTitle(b.package) };
  const payLabel = tt(`${people(b.party_size)} ${won(total)} 결제하기`, `Pay ${won(total)} for ${people(b.party_size)}`);
  const radio = (id, ico, label, on) => `<label class="bx-pm"><span class="bx-pm-ico">${PAY_ICON[ico]}</span><span class="bx-pm-t">${esc(label)}</span><input type="radio" name="bx-pm" value="${id}" ${on ? 'checked' : ''}></label>`;
  body.innerHTML = `
    <div class="bx-grid">
      <div class="bx-left">
        ${Number.isNaN(holdEnd) ? '' : '<p class="bx-hold" role="timer" data-role="hold"></p>'}
        <div class="bx-steps">
          <section class="bx-card bx-step bx-step-split" aria-labelledby="bx-s1">
            <div>${stepH(1, T.s1()).replace('<h2', '<h2 id="bx-s1"')}<p>${esc(tt(`${people(b.party_size)} · 지금 ${won(total)} 결제`, `${people(b.party_size)} · pay ${won(total)} now`))}</p></div>
            <a class="bx-chg" href="#/book/${encodeURIComponent(pkgId)}" aria-label="${esc(tt('인원과 결제 시기 변경', 'Change people and payment timing'))}">${esc(tt('변경', 'Change'))}</a>
          </section>
          <section class="bx-card bx-step" aria-labelledby="bx-s2">
            ${stepH(2, T.s2()).replace('<h2', '<h2 id="bx-s2"')}
            <fieldset class="bx-pms">
              <legend class="sr-only">${esc(T.s2())}</legend>
              ${radio('card', 'card', tt('카드 결제', 'Card'), true)}
              <div class="bx-card-in" data-role="card-in">
                <div class="bx-cardbox">
                  <input class="bx-cf" disabled placeholder="${esc(tt('카드 번호', 'Card number'))}" aria-label="${esc(tt('카드 번호', 'Card number'))}">
                  <div class="bx-cf2"><input class="bx-cf" disabled placeholder="${esc(tt('만료일 MM/YY', 'Expiry MM/YY'))}" aria-label="${esc(tt('만료일', 'Expiry'))}"><input class="bx-cf" disabled placeholder="CVC" aria-label="CVC"></div>
                </div>
                <div class="bx-nick"><span>${esc(tt('예약자 닉네임', 'Booked under'))}</span><strong>${esc(b.nickname)}</strong></div>
              </div>
              ${radio('easy', 'easy', tt('간편 결제', 'Easy pay'), false)}
              ${radio('bank', 'bank', tt('계좌 이체', 'Bank transfer'), false)}
            </fieldset>
          </section>
          ${stepClosed(3, T.s3())}
        </div>
        <div class="bx-go">
          <p class="bx-legal">${esc(tt('이 화면에서는 카드 정보를 받지 않아요.', 'No card details are taken on this screen.'))}</p>
          <div data-role="err"></div>
          <button type="button" class="btn btn-primary btn-cta btn-block" data-role="pay">${esc(payLabel)}</button>
        </div>
      </div>
      <aside class="bx-side">${summaryHTML(v, { change: true })}</aside>
    </div>`;
  const closeThumb = drawThumb(body.querySelector('[data-role="thumb"]'), v);
  const holdEl = body.querySelector('[data-role="hold"]');
  const tick = () => {
    if (!holdEl) return;
    const ms = holdEnd - (Date.now() + skew);
    if (ms <= 0) { holdEl.textContent = tt(`자리를 잡아 둔 ${HOLD_MIN}분이 지났어요. 서둘러 결제해 주세요.`, `The ${HOLD_MIN}-minute seat hold has run out. Please pay soon.`); holdEl.classList.add('is-over'); return; }
    const m = Math.floor(ms / 60000);
    const s = Math.floor((ms % 60000) / 1000);
    holdEl.innerHTML = `${ICON.clock}<span>${esc(tt(`자리를 ${m}분 ${s}초 동안 잡아 두었어요.`, `Your seats are held for ${m} min ${s} s.`))}</span>`;
  };
  tick();
  const timer = holdEl ? setInterval(tick, 1000) : null;
  // 카드 칸은 카드를 고른 때만 보인다(입력은 받지 않는다)
  body.querySelectorAll('input[name="bx-pm"]').forEach((r) => r.addEventListener('change', () => { body.querySelector('[data-role="card-in"]').hidden = r.value !== 'card'; }));
  const btn = body.querySelector('[data-role="pay"]');
  btn.addEventListener('click', async () => {
    btn.disabled = true;
    btn.classList.add('is-busy');
    try {
      await wave(() => payBooking(b.booking_id), 'pay');
      const pkg = findPackage(pkgId);
      if (pkg) { store.del(slotOf(pkg)); store.del(`${slotOf(pkg)}_party`); }
      location.replace('#/my'); // 뒤로 가기로 결제 화면에 돌아오지 않게
      // 고른 코스는 다음 추천 순서에 쓰인다(서버가 결제 확정 때 반영). 취향 모델이 쓰인 목록에서만, 취소할 수 있게(262:1478)
      const pf = pkg && pkg.preference;
      if (!(pf && pf.applied && pkg.plan_id)) toast(tt('예약했어요. 길 안내는 여기서 볼 수 있어요', 'Booked. Your route guide is here'));
      else {
        tasteToast(tt('다음 추천 순서에 반영할게요', 'We will use this pick for the next order'), {
          undo: async () => {
            const r = await api.post(`/api/preference/choice/${encodeURIComponent(pkg.plan_id)}/undo`, {});
            return r && r.undone ? tt('반영하지 않을게요', 'This pick will not be used') : tt('그 뒤 기록이 있어 취소하지 못했어요', 'Could not undo after newer history');
          },
        });
      }
    } catch (err) {
      btn.disabled = false;
      btn.classList.remove('is-busy');
      errorBlock(body.querySelector('[data-role="err"]'), err, () => btn.click());
    }
  });
  return () => { if (timer) clearInterval(timer); closeThumb(); };
}
