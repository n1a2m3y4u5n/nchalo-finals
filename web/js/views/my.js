// 내 예약(#/my, #/my/find): 상태, 출발 안내, QR과 예약 번호, 거점 체크인, 귀가, 예약 번호로 찾기.
// 15초마다 GET /api/bookings/me를 다시 부르고, 예약의 updated_at이 바뀌면 알림을 띄운다.
import { tt } from '../i18n.js';
import { esc, wonHTML, hm, dateLabel, people } from '../format.js';
import { errorBlock, ICON, toast, openSheet, closeSheet, homePlanHTML } from '../ui.js';
import { fixJosa } from '../format.js';
import { myBookings, lookupBooking, cancelBooking, statusOf, localNoteHTML } from '../booking.js';
import { qrSvg } from '../qr.js';
import { api } from '../api.js';
import { stageMap, chip, mark, frame, KSPO } from '../stage.js';

const POLL_MS = 15000;
const ordinal = (i) => tt(`${i + 1}차`, `Stop ${i + 1}`);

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
      <span class="bk-stop"><b>${esc(ordinal(s.index + 1))} · ${esc(s.name)}</b><span class="row-sub">${esc([s.alley_name, s.eta ? tt(`${hm(s.eta)} 예정`, `around ${hm(s.eta)}`) : null].filter(Boolean).join(' · '))}</span></span>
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
    ${live && b.qr ? `<div class="bk-qr"><div data-qr="${esc(b.qr.url)}"></div><p class="bk-code-k">${esc(tt('예약 번호', 'Booking no.'))}</p><p class="bk-code num" aria-hidden="true">${esc(b.code)}</p><p class="bk-qr-note">${esc(tt('거점에서 이 QR을 보여 주세요. 스캔이 안 되면 예약 번호를 알려 주세요.', 'Show this QR at the shop. If it will not scan, read out the booking number.'))}</p></div>` : ''}
    ${b.status !== 'pending_payment' && (b.package.stops || []).length ? stopsHTML(b) : ''}
    ${live || b.status === 'completed' ? homePlanHTML({ ride_home: ride, home_plan: b.package.home_plan || (ride && ride.home_plan), after_last_train: b.package.after_last_train }) : ''}
    ${b.status === 'confirmed' && !(b.checkins || []).length ? `<button type="button" class="btn-text" data-cancel="${esc(b.booking_id)}">${esc(tt('예약 취소', 'Cancel booking'))}</button>` : ''}
  </article>`;
}

const isLive = (b) => b.status === 'confirmed' || b.status === 'in_progress';

function leftText(iso) {
  const m = Math.round((new Date(iso).getTime() - Date.now()) / 60000);
  if (!Number.isFinite(m)) return '';
  if (m > 0) return m >= 60 ? tt(`${Math.floor(m / 60)}시간 ${m % 60}분 남음`, `in ${Math.floor(m / 60)} h ${m % 60} min`) : tt(`${m}분 남음`, `in ${m} min`);
  if (m > -30) return tt('지금 출발', 'Leave now');
  return '';
}

/** 출발 → 2차 → 3차 → 귀가 as circles; a stop with a check-in is filled. */
function stepsHTML(b) {
  const done = new Set((b.checkins || []).map((c) => c.stop_index));
  const steps = [];
  if (b.departure) steps.push({ t: hm(b.departure.depart_at), l: tt('출발', 'Leave'), on: true });
  (b.package.stops || []).forEach((s, i) => steps.push({ t: s.eta ? hm(s.eta) : '', l: ordinal(i + 1), on: done.has(s.index) }));
  const hp = b.package.home_plan || (b.package.ride_home && b.package.ride_home.home_plan) || null;
  steps.push({ t: hp && hp.leave_by ? hm(hp.leave_by) : (hp && hp.last_train ? hp.last_train : ''), l: tt('귀가', 'Home'), on: b.status === 'completed' });
  return `<ol class="steps" aria-label="${esc(tt('오늘 일정', 'Tonight'))}">${steps.map((x) => `<li class="${x.on ? 'on' : ''}"><i aria-hidden="true"></i><b class="num">${esc(x.t || ' ')}</b><span>${esc(x.l)}</span></li>`).join('')}</ol>`;
}

function lastTrainWarn(b) {
  const hp = b.package.home_plan || {};
  const by = hp.leave_by ? hm(hp.leave_by) : null;
  return by ? tt(`출발이 늦어져 막차를 타려면 ${by}에는 마지막 가게를 나서야 해요. 3차는 짧게 머물러 주세요.`, `Your departure moved; leave the last shop by ${by} for the last train.`)
    : tt('출발이 늦어져 막차 시간이 빠듯해요. 마지막 가게는 짧게 머물러 주세요.', 'Your departure moved; the last train is tight.');
}

function heroHTML(b) {
  const st = statusOf(b);
  const live = isLive(b);
  const d = b.departure;
  const top = d && live
    ? `<div class="hero-time"><p class="ht-big num">${esc(hm(d.depart_at))}<span>${esc(tt(' 출발', ' leave'))}</span></p><p class="ht-left num" data-left="${esc(d.depart_at)}">${esc(leftText(d.depart_at))}</p></div>
       <p class="ht-msg">${esc(fixJosa(d.message))}</p>`
    : `<div class="hero-time"><p class="ht-big ht-word">${esc(b.status === 'pending_payment' ? tt('결제 대기', 'Awaiting payment') : live ? tt('배정 대기', 'Waiting') : st.label)}</p></div>
       <p class="ht-msg">${esc(b.status === 'pending_payment' ? tt('가상 결제를 마치면 QR이 나와요.', 'Finish the virtual payment to get your QR.') : live ? tt('공연이 끝나기 전에 주최 측이 출발 시각과 출구를 정해 여기에 띄워요.', 'Before the show ends, the organiser sets your time and exit here.') : '')}</p>`;
  return `<article class="bk-hero" data-id="${esc(b.booking_id)}" aria-labelledby="bk-h-${esc(b.booking_id)}">
    <h1 class="sr-only" id="bk-h-${esc(b.booking_id)}">${esc(tt('내 예약', 'My booking'))}: ${esc(b.package.title)}</h1>
    ${top}
    ${b.status === 'pending_payment' ? `<a class="btn btn-primary btn-cta btn-block" href="#/book/${encodeURIComponent(b.package.package_id)}/pay/${encodeURIComponent(b.booking_id)}">${esc(tt('결제하기', 'Pay now'))}</a>` : ''}
    ${live && b.qr ? `<div class="qr-row"><div class="qr-box" data-qr="${esc(b.qr.url)}"></div>
      <div class="qr-side"><p class="qr-k">${esc(tt('거점에서 보여 주면 할인 확정', 'Show it at the shop to lock the discount'))}</p>
        <p class="qr-code num">${esc(b.code)}</p>
        <p class="qr-meta num">${esc([people(b.party_size), b.nickname].filter(Boolean).join(' · '))} · ${wonHTML(b.price.package_total)}</p></div></div>` : ''}
    ${b.status !== 'pending_payment' ? stepsHTML(b) : ''}
    ${b.status !== 'pending_payment' && (b.package.stops || []).length ? stopsHTML(b) : ''}
    ${live || b.status === 'completed' ? homePlanHTML({ ride_home: b.package.ride_home, home_plan: b.package.home_plan || (b.package.ride_home && b.package.ride_home.home_plan), after_last_train: b.package.after_last_train }) : ''}
    ${b.status === 'confirmed' && !(b.checkins || []).length ? `<button type="button" class="btn-text" data-cancel="${esc(b.booking_id)}">${esc(tt('예약 취소', 'Cancel booking'))}</button>` : ''}
  </article>`;
}

/** Map: venue (and exit), the alley stops in order, with real walking lines when the server routes them. */
async function drawStage(map, layer, b, events) {
  if (!map) return;
  layer.clearLayers();
  const L = window.L;
  const ev = (events || []).find((e) => e.id === b.event_id);
  const o = b.package.origin;
  const v = o && typeof o.lat === 'number' ? o : ev && typeof ev.lat === 'number' ? { lat: ev.lat, lng: ev.lng } : KSPO;
  const stops = (b.package.stops || []).filter((s) => typeof s.lat === 'number');
  const add = (m) => { if (m) { map.removeLayer(m); layer.addLayer(m); } return m; };
  const chain = [v, ...stops];
  const pts = chain.map((x) => [x.lat, x.lng]);
  const legs = [];
  for (let i = 0; i < chain.length - 1; i += 1) {
    const straight = L.polyline([[chain[i].lat, chain[i].lng], [chain[i + 1].lat, chain[i + 1].lng]], { className: 'rt rt-approx', weight: 5, interactive: false });
    layer.addLayer(straight);
    legs.push(api.route('jamsil', chain[i], chain[i + 1], 'night_safe').then((r) => {
      if (!r || !map._loaded) return;
      layer.removeLayer(straight);
      layer.addLayer(L.polyline(r.line, { className: 'rt-halo', weight: 10, interactive: false }));
      layer.addLayer(L.polyline(r.line, { className: 'rt', weight: 5, interactive: false }));
      pts.push(...r.line);
      layer.eachLayer((x) => { if (x instanceof L.Marker) x.setZIndexOffset(1000); });
    }));
  }
  add(mark(map, [v.lat, v.lng], 'venue'));
  const gate = b.departure && b.departure.gate ? b.departure.gate : null;
  add(chip(map, [v.lat, v.lng], gate ? (/출구$/.test(gate) ? gate : tt(`${gate} 출구`, `Exit ${gate}`)) : (ev && ev.hall ? String(ev.hall).replace(/\(.*\)$/, '') : (o && o.name) || (ev && ev.venue_name) || 'KSPO DOME'), { tone: gate ? 'blue' : 'ink', side: 'r' }));
  const done = new Set((b.checkins || []).map((c) => c.stop_index));
  stops.forEach((s, i) => {
    add(mark(map, [s.lat, s.lng], done.has(s.index) ? 'num-done' : 'num', String(i + 2)));
    add(chip(map, [s.lat, s.lng], String(s.name || '').replace(s.alley_name || '#', '').replace(/\(가상\)/, '').trim() || ordinal(i + 1), { side: i % 2 ? 'l' : 'r' }));
  });
  frame(map, pts, { top: 56, under: 60, side: 48, maxZoom: 16 });
  await Promise.all(legs);
  frame(map, pts, { top: 56, under: 60, side: 48, maxZoom: 16 });
}

export async function render(root, { params }) {
  root.innerHTML = `
    <div class="scr scr-my">
      <div class="stage stage-my"><div class="stage-el" data-role="map" aria-label="${esc(tt('오늘 동선 지도', 'Map of tonight'))}"></div></div>
      <div class="panel">
        <span class="grab" aria-hidden="true"></span>
        ${await localNoteHTML()}
        <div data-role="alert" aria-live="assertive"></div>
        <div data-role="hero"><span class="sk sk-line" style="width:70%" aria-hidden="true"></span></div>
        <div class="stack" data-role="list"></div>
        <form class="stack bk-find" data-role="find" novalidate>
          <div class="field"><label for="bk-code-in">${esc(tt('예약 번호로 찾기', 'Find by booking number'))}</label>
            <input id="bk-code-in" class="input num" maxlength="6" autocapitalize="characters" autocomplete="off" spellcheck="false" placeholder="K7P3XM" aria-describedby="bk-code-h">
            <p class="hint" id="bk-code-h" style="margin-top:8px">${esc(tt('다른 브라우저에서 예약했다면 6자리 번호로 불러올 수 있어요.', 'Booked in another browser? Bring it here with the 6-character number.'))}</p></div>
          <div data-role="find-err"></div>
          <button type="submit" class="btn btn-secondary btn-block">${esc(tt('예약 찾기', 'Find booking'))}</button>
        </form>
      </div>
    </div>`;
  const $ = (s) => root.querySelector(s);
  const list = $('[data-role="list"]');
  let known = null; // booking_id -> 마지막으로 본 예약
  let alive = true;

  const map = stageMap($('[data-role="map"]'), { zoom: 15 });
  const layer = map ? window.L.layerGroup().addTo(map) : null;
  let events = [];
  api.events('jamsil').then((xs) => { events = xs || []; if (known && known.size) draw([...known.values()]); }).catch(() => {});
  if (map) frame(map, [[KSPO.lat, KSPO.lng]], { top: 40, under: 40, maxZoom: 15 });
  const hero = $('[data-role="hero"]');

  function draw(bookings) {
    if (!bookings.length) {
      hero.innerHTML = `<div class="bk-empty"><p class="panel-h">${esc(tt('아직 예약이 없어요', 'No bookings yet'))}</p><p class="panel-sub">${esc(tt('한 문장으로 오늘 밤 동선을 만들고 예약해 보세요.', 'Plan tonight in one sentence and book it.'))}</p><a class="btn btn-primary btn-cta btn-block" href="#/start">${esc(tt('동선 만들기', 'Plan my night'))}</a></div>`;
      list.innerHTML = '';
      if (map) { layer.clearLayers(); layer.addLayer(mark(map, [KSPO.lat, KSPO.lng], 'venue')); }
      return;
    }
    const main = bookings.find(isLive) || bookings[0];
    hero.innerHTML = heroHTML(main);
    const rest = bookings.filter((b) => b !== main);
    list.innerHTML = rest.length ? `<h2 class="sec-h">${esc(tt('다른 예약', 'Other bookings'))}</h2>${rest.map(cardHTML).join('')}` : '';
    root.querySelectorAll('[data-qr]').forEach((el) => {
      qrSvg(el.dataset.qr, tt('체크인 QR', 'Check-in QR')).then((svg) => { if (el.isConnected) el.innerHTML = svg; })
        .catch(() => { el.innerHTML = `<p class="caption">${esc(tt('QR을 그리지 못했어요. 예약 번호로 체크인해 주세요.', 'Could not draw the QR. Use the booking number to check in.'))}</p>`; });
    });
    root.querySelectorAll('[data-cancel]').forEach((btn) => btn.addEventListener('click', () => askCancel(btn.dataset.cancel)));
    drawStage(map, layer, main, events).catch(() => {});
  }
  const tick = setInterval(() => root.querySelectorAll('[data-left]').forEach((el) => { el.textContent = leftText(el.dataset.left); }), 20000);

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
      const dep = root.querySelector('.hero-time');
      const box = dep ? dep.getBoundingClientRect() : null;
      if (!(box && box.top < innerHeight && box.bottom > 0)) toast(messages[0]);
      root.querySelector('.bk-hero')?.classList.add('flash');
      if (navigator.vibrate) navigator.vibrate(200);
    }
  }

  function askCancel(id) {
    const dlg = openSheet({
      title: tt('예약을 취소할까요?', 'Cancel this booking?'),
      body: `<p>${esc(tt('취소하면 QR을 더 쓸 수 없어요. 가상 결제라 환불할 금액은 없어요.', 'The QR stops working. It was a virtual payment, so there is nothing to refund.'))}</p><div data-role="c-err"></div>`,
      foot: `<button type="button" class="btn btn-secondary" data-close>${esc(tt('그대로 두기', 'Keep it'))}</button><button type="button" class="btn btn-primary" data-role="do">${esc(tt('예약 취소', 'Cancel booking'))}</button>`,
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

  await refresh({ first: true });
  if (params[0] === 'find') $('#bk-code-in').focus();
  const timer = setInterval(() => { if (!document.hidden) refresh(); }, POLL_MS);
  const onVisible = () => { if (!document.hidden) refresh(); };
  document.addEventListener('visibilitychange', onVisible);
  return () => { alive = false; clearInterval(timer); clearInterval(tick); if (map) map.remove(); document.removeEventListener('visibilitychange', onVisible); closeSheet(); };
}
