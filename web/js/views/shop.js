// 골목 거점 화면 (contracts/api.md 2절).
//   #/shop                  PIN 로그인 -> 오늘 예약 목록, 당일 마감
//   #/shop/scan             QR 스캔과 예약 번호 입력으로 체크인
//   #/checkin/<ticket>.<sig>  QR을 기본 카메라로 열었을 때: 거점 기기면 체크인, 아니면 안내
// A안 (#71): 큰 스캔 단추, 오늘 올 예약은 예정 시각을 큰 숫자로, 체크인 결과는 할인 금액까지 크게.
import { tt } from '../i18n.js';
import { ordinal } from '../trip.js';
import { esc, hm, people, wonHTML } from '../format.js';
import { errorBlock, ICON, toast, openSheet, closeSheet, loadScript } from '../ui.js';
import { listShops, shopLogin, shopToday, shopClose, checkin, myBookings, isLocal, demoShops, demoShopLogin, demoExit, demoWhoami, shopChangeRequests } from '../booking.js';
import { shopPendingHTML, shopRowMark, bindShopAnswers } from '../change-req.js';

const JSQR = 'https://cdn.jsdelivr.net/npm/jsqr@1.4.0/dist/jsQR.js'; // 아이폰 사파리에는 내장 QR 인식이 없다
const JSQR_INTEGRITY = 'sha256-vEDIoVGWI2sjFNsIVvcsoLSZgM1UE7jIUqc0n1/uCFk=';
const NEXT_KEY = 'nchalo.shop.next'; // 로그인 뒤 돌아갈 주소(#/checkin/...)
const POLL_MS = 15000;
const backHTML = `<a class="back" href="#/shop">${ICON.chevL}<span>${esc(tt('오늘 예약', 'Today'))}</span></a>`;
/** 데모 중 맨 위 한 줄. 나가기는 데모 세션만 끝낸다. */
const demoLineHTML = () => `<p class="demo-line" data-role="demo-line">${esc(tt('데모로 보는 중', 'Viewing the demo'))} · <button type="button" data-role="demo-exit">${esc(tt('나가기', 'Leave'))}</button></p>`;
function bindDemoExit(root, after) {
  const b = root.querySelector('[data-role="demo-exit"]');
  if (b) b.addEventListener('click', async () => { b.disabled = true; try { await demoExit('shop'); } catch (_) { /* 쿠키가 이미 없으면 그대로 나간다 */ } after(); });
}
const inlineError = (msg) => `<div class="state-error" role="alert">${ICON.alert}<div class="msg"><p>${esc(msg)}</p></div></div>`;

export async function render(root, { params }) {
  return params[0] === 'scan' ? renderScan(root) : renderToday(root);
}

// ------------------------------------------------------------------ 로그인
async function renderLogin(root) {
  root.innerHTML = `<h1 class="scr-h">${esc(tt('거점 로그인', 'Shop sign-in'))}</h1><div data-role="body"></div>`;
  const body = root.querySelector('[data-role="body"]');
  let shops;
  try { shops = (await listShops()).shops || []; } catch (err) { errorBlock(body, err, () => renderLogin(root)); return undefined; }
  const demoHTML = (await isLocal().catch(() => true)) ? '' : `<div class="sh-demo">
      <button type="button" class="btn btn-secondary btn-block" data-role="demo">${esc(tt('데모 거점으로 둘러보기', 'Explore a demo shop'))}</button>
      <p class="demo-note">${esc(tt('시연용 가게로 들어가요. 실제 예약에는 영향이 없어요', 'Opens a demo shop. Real bookings are not affected'))}</p>
      <div data-role="demo-err"></div></div>`;
  const afterLogin = () => {
    let next = null;
    try { next = sessionStorage.getItem(NEXT_KEY); sessionStorage.removeItem(NEXT_KEY); } catch (_) { /* 무시 */ }
    if (next) location.hash = next; else renderToday(root);
  };
  const bindDemo = () => {
    const btn = body.querySelector('[data-role="demo"]');
    if (!btn) return;
    const errBox = body.querySelector('[data-role="demo-err"]');
    const go = async (id) => {
      btn.disabled = true;
      try { await demoShopLogin(id); closeSheet(); afterLogin(); } catch (err) { btn.disabled = false; closeSheet(); errBox.innerHTML = inlineError(err.message); }
    };
    btn.addEventListener('click', async () => {
      errBox.innerHTML = '';
      let list = [];
      try { list = (await demoShops()).shops || []; } catch (err) { errBox.innerHTML = inlineError(err.message); return; }
      if (!list.length) { errBox.innerHTML = inlineError(tt('시연 거점이 아직 없어요.', 'No demo shops yet.')); return; }
      if (list.length === 1) { go(list[0].shop_id); return; }
      const dlg = openSheet({
        title: tt('둘러볼 시연 가게를 골라 주세요', 'Pick a demo shop'),
        body: `<div class="demo-pick">${list.map((x) => `<button type="button" class="btn btn-secondary btn-block" data-shop="${esc(x.shop_id)}">${esc([String(x.name || '').replace(/\s*\(가상\)\s*$/, ''), x.alley_name].filter(Boolean).join(' · '))}</button>`).join('')}</div>`,
      });
      dlg.querySelectorAll('[data-shop]').forEach((b) => b.addEventListener('click', () => go(b.dataset.shop)));
    });
  };
  if (!shops.length) {
    body.innerHTML = `<div class="state-empty"><p>${esc(tt('아직 등록된 가게가 없어요. 주최 측이 행사를 준비하면 여기에 나와요.', 'No shops yet. They appear once the organiser sets up the event.'))}</p></div>${demoHTML}`;
    bindDemo();
    return undefined;
  }
  body.innerHTML = `<form class="stack sh-form" novalidate>
      <div class="field"><label for="sh-id">${esc(tt('가게', 'Shop'))}</label>
        <select id="sh-id" class="input">${shops.map((s) => `<option value="${esc(s.shop_id)}">${esc([s.name, s.alley_name].filter(Boolean).join(' · '))}</option>`).join('')}</select></div>
      <div class="field"><label for="sh-pin">${esc(tt('인증번호 6자리', '6-digit code'))}</label>
        <input id="sh-pin" class="input num sh-pin" inputmode="numeric" maxlength="6" autocomplete="off" required></div>
      <div data-role="err"></div>
      <button type="submit" class="btn btn-primary btn-cta btn-block">${esc(tt('로그인', 'Sign in'))}</button>
    </form>${demoHTML}`;
  bindDemo();
  body.querySelector('form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = body.querySelector('button[type="submit"]');
    btn.disabled = true;
    try {
      await shopLogin(body.querySelector('#sh-id').value, body.querySelector('#sh-pin').value.trim());
      afterLogin();
    } catch (err) {
      btn.disabled = false;
      body.querySelector('[data-role="err"]').innerHTML = inlineError(err.message);
      body.querySelector('#sh-pin').select();
    }
  });
  return undefined;
}

// ------------------------------------------------------------------ 오늘 예약
async function renderToday(root) {
  let alive = true;
  let timer = null;
  const draw = (d, reqs = []) => {
    const { shop, items, counts } = d;
    const rows = [...items].sort((a, b) => (!!a.checked_in_at - !!b.checked_in_at) || String(a.eta).localeCompare(String(b.eta)));
    root.innerHTML = `${shop.demo ? demoLineHTML() : ''}
      <h1 class="scr-h">${esc(String(shop.name || '').replace(/\s*\(가상\)\s*$/, ''))}</h1>
      <section class="shop-counts" aria-label="${esc(tt('오늘 체크인', 'Check-ins today'))}">
        <p class="sc-k">${esc(tt('오늘 체크인', 'Checked in today'))}</p>
        <p class="sc-v num"><b>${esc(String(counts.checked_in))}</b><span> / ${esc(String(counts.expected))}${esc(tt('건', ''))}</span></p>
        <span class="sc-bar" aria-hidden="true"><span style="width:${counts.expected ? Math.round((counts.checked_in / counts.expected) * 100) : 0}%"></span></span>
      </section>
      ${shopPendingHTML(reqs)}
      ${shop.closed_at ? `<div class="notice"><p>${esc(tt(`${hm(shop.closed_at)}에 마감했어요. 새 체크인을 받지 않아요.`, `Closed at ${hm(shop.closed_at)}. No more check-ins.`))}</p></div>`
        : `<a class="btn btn-primary btn-cta btn-block sh-scan" href="#/shop/scan">${ICON.photo}<span>${esc(tt('QR 스캔 · 번호 입력', 'Scan QR or enter number'))}</span></a>`}
      <section class="shop-card" aria-labelledby="sh-list-h">
        <h2 class="sh-list-h" id="sh-list-h">${esc(tt('오늘 올 예약', 'Coming today'))}</h2>
        ${rows.length ? `<ul class="shop-list">${rows.map((i) => `<li class="${i.checked_in_at ? 'done' : ''}">
            <b class="num sh-eta"><span class="sr-only">${esc(tt('예정', 'Due'))} </span>${esc(hm(i.eta))}</b>
            <span class="row-text"><span class="row-title">${esc(i.nickname)} · ${esc(people(i.party_size))}</span><span class="row-sub num"><span class="shop-code">${esc(i.code)}</span> · ${esc(ordinal(i.stop_index))}</span></span>
            <span class="shop-state num">${i.checked_in_at ? `${ICON.check}${esc(hm(i.checked_in_at))}` : esc(tt('오기 전', 'Not yet'))}${shopRowMark(reqs, i)}</span></li>`).join('')}</ul>`
          : `<p class="sh-empty">${esc(tt('아직 이 가게로 오는 예약이 없어요.', 'No bookings for this shop yet.'))}</p>`}
      </section>
      ${shop.closed_at ? '' : `<button type="button" class="btn-text" data-role="close">${esc(tt('오늘 마감', 'Close for today'))}</button><p class="demo-why" data-role="close-why" role="status" hidden></p>`}`;
    const closeBtn = root.querySelector('[data-role="close"]');
    if (closeBtn) closeBtn.addEventListener('click', shop.demo ? () => {
      const why = root.querySelector('[data-role="close-why"]');
      why.textContent = tt('데모에서는 실제로 마감하지 않아요', 'The demo does not really close the shop');
      why.hidden = false;
    } : askClose);
    bindDemoExit(root, () => { alive = false; clearInterval(timer); renderLogin(root); });
    bindShopAnswers(root, () => { load(false); });
  };
  async function load(first) {
    try {
      const [d, cr] = await Promise.all([shopToday(), shopChangeRequests().catch(() => ({ requests: [] }))]); // 시간 변경 요청(#670)은 못 받아도 목록은 그린다
      if (alive) draw(d, cr.requests || []);
      return true;
    } catch (err) {
      if (!alive) return false;
      clearInterval(timer);
      if (err.code === 'forbidden') renderLogin(root); else if (first) errorBlock(root, err, () => renderToday(root));
      return false;
    }
  }
  function askClose() {
    const dlg = openSheet({
      title: tt('오늘 마감할까요?', 'Close for today?'),
      body: `<p>${esc(tt('마감하면 오늘은 이 가게에서 체크인을 더 받을 수 없어요. 되돌릴 수 없어요.', 'After closing, this shop takes no more check-ins today. This cannot be undone.'))}</p><div data-role="c-err"></div>`,
      foot: `<button type="button" class="btn btn-secondary" data-close>${esc(tt('계속 영업', 'Stay open'))}</button><button type="button" class="btn btn-primary" data-role="do">${esc(tt('오늘 마감', 'Close for today'))}</button>`,
    });
    dlg.querySelector('[data-role="do"]').addEventListener('click', async (e) => {
      e.currentTarget.disabled = true;
      try { await shopClose(); closeSheet(); await load(false); toast(tt('마감했어요.', 'Closed.')); } catch (err) { e.currentTarget.disabled = false; errorBlock(dlg.querySelector('[data-role="c-err"]'), err); }
    });
  }
  root.innerHTML = '<div class="card"><span class="sk sk-line" style="width:60%" aria-hidden="true"></span></div>';
  const who = await demoWhoami().catch(() => null);
  if (!alive) return () => { alive = false; clearInterval(timer); closeSheet(); };
  if (who && 'shop' in who && !who.shop) {
    renderLogin(root);
    return () => { alive = false; clearInterval(timer); closeSheet(); };
  }
  const ok = await load(true);
  if (alive && ok) timer = setInterval(() => { if (!document.hidden) load(false); }, POLL_MS);
  return () => { alive = false; clearInterval(timer); closeSheet(); };
}

// ------------------------------------------------------------------ 체크인 결과
function resultHTML(res, err) {
  if (res) {
    const b = res.booking;
    return `<div class="card scan-result ok" role="status"><p class="sr-h">${ICON.check}<span>${esc(tt('체크인 완료', 'Checked in'))}</span></p>
      ${res.discount_won ? `<p class="sr-disc num">${esc(tt('할인', 'Discount'))} ${wonHTML(res.discount_won)}</p>` : ''}
      <p class="sr-who">${esc(b.nickname)} · ${esc(people(b.party_size))} · <span class="num">${esc(b.code)}</span> · ${esc(ordinal(res.stop_index))}${b.status === 'completed' ? ` · ${esc(tt('마지막 거점', 'Last stop'))}` : ''}</p></div>`;
  }
  const at = err.detail && err.detail.at;
  if (err.code === 'invalid_qr' || err.code === 'not_found') {
    return `<div class="card scan-result bad" role="alert"><p class="sr-h">${ICON.alert}<span>${esc(tt('확인할 수 없는 QR이에요', 'This QR cannot be verified'))}</span></p></div>`;
  }
  const head = err.code === 'already_checked_in' ? tt('이미 체크인됨', 'Already checked in') : tt('체크인하지 못했어요', 'Not checked in');
  const why = err.code === 'already_checked_in' && at ? tt(`${hm(at)}에 체크인한 예약이에요.`, `This booking was checked in at ${hm(at)}.`) : err.message;
  return `<div class="card scan-result bad" role="alert"><p class="sr-h">${ICON.alert}<span>${esc(head)}</span></p><p class="sub">${esc(why)}</p></div>`;
}

/** 체크인을 시도하고 결과를 그린다. 거점 로그인이 풀렸으면 로그인으로 보낸다. */
async function tryCheckin(input, out) {
  out.innerHTML = '<div class="card"><span class="sk sk-line" style="width:50%" aria-hidden="true"></span></div>';
  try {
    out.innerHTML = resultHTML(await checkin(input), null);
    if (navigator.vibrate) navigator.vibrate(30);
    return true;
  } catch (err) {
    if (err.code === 'forbidden') { location.hash = '#/shop'; return false; }
    if (err.code) out.innerHTML = resultHTML(null, err); else errorBlock(out, err);
    if (navigator.vibrate) navigator.vibrate([80, 60, 80]);
    return false;
  }
}

// ------------------------------------------------------------------ 스캔
/** 카메라를 켜고 QR을 읽으면 onText를 한 번 부른 뒤 resume()까지 멈춘다. 상태: ok | none | denied | nolib */
async function startScanner(video, onText) {
  const idle = { state: 'none', stop() {}, resume() {} };
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return idle;
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false }); } catch (_) { return { ...idle, state: 'denied' }; }
  const stopStream = () => stream.getTracks().forEach((t) => t.stop());
  let detector = null;
  if ('BarcodeDetector' in window) { try { detector = new window.BarcodeDetector({ formats: ['qr_code'] }); } catch (_) { detector = null; } }
  if (!detector) { try { await loadScript(JSQR, JSQR_INTEGRITY); } catch (_) { stopStream(); return { ...idle, state: 'nolib' }; } }
  video.srcObject = stream;
  await video.play().catch(() => {});
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  let stopped = false;
  let paused = false;
  async function tick() {
    if (stopped) return;
    if (!paused && video.readyState >= 2 && video.videoWidth) {
      let text = null;
      try {
        if (detector) {
          const found = await detector.detect(video);
          text = found[0] ? found[0].rawValue : null;
        } else {
          const k = Math.min(1, 640 / video.videoWidth);
          canvas.width = Math.round(video.videoWidth * k);
          canvas.height = Math.round(video.videoHeight * k);
          ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
          const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
          const hit = window.jsQR(img.data, img.width, img.height, { inversionAttempts: 'dontInvert' });
          text = hit ? hit.data : null;
        }
      } catch (_) { /* 한 프레임 실패는 넘어간다 */ }
      if (text && !stopped) { paused = true; onText(text); }
    }
    setTimeout(tick, 250);
  }
  tick();
  return { state: 'ok', stop() { stopped = true; stopStream(); }, resume() { paused = false; } };
}

async function renderScan(root) {
  root.innerHTML = `${backHTML}
    <h1 class="scr-h">${esc(tt('체크인', 'Check in'))}</h1>
    <div data-role="result" aria-live="assertive"></div>
    <button type="button" class="btn btn-primary btn-cta btn-block sh-next" data-role="next" hidden>${esc(tt('다음 손님 스캔', 'Scan the next guest'))}</button>
    <section class="stack sh-scanbox">
      <div class="scan-box"><video playsinline muted aria-label="${esc(tt('QR 카메라', 'QR camera'))}"></video></div>
      <p class="caption" data-role="cam">${esc(tt('카메라를 켜는 중이에요.', 'Starting the camera.'))}</p>
      <form class="stack" novalidate>
        <div class="field"><label for="sc-code">${esc(tt('예약 번호로 체크인', 'Check in by booking number'))}</label>
          <input id="sc-code" class="input num sh-code-in" maxlength="6" autocapitalize="characters" autocomplete="off" spellcheck="false" placeholder="K7P3XM"></div>
        <button type="submit" class="btn btn-secondary btn-block sh-code-go">${esc(tt('번호로 체크인', 'Check in by number'))}</button>
      </form>
    </section>`;
  const $ = (s) => root.querySelector(s);
  demoWhoami().then((w) => {
    if (!w || !w.shop_demo || !root.isConnected || root.querySelector('[data-role="demo-line"]')) return;
    root.insertAdjacentHTML('afterbegin', demoLineHTML());
    bindDemoExit(root, () => { location.hash = '#/shop'; });
  }).catch(() => {});
  const out = $('[data-role="result"]');
  const nextBtn = $('[data-role="next"]');
  let alive = true;
  const scanner = await startScanner($('video'), async (text) => { await tryCheckin(text, out); nextBtn.hidden = false; nextBtn.focus(); });
  if (!alive) { scanner.stop(); return undefined; }
  const camNote = {
    ok: tt('손님의 QR을 화면 안에 맞춰 주세요.', 'Hold the guest’s QR inside the frame.'),
    none: tt('이 기기에서는 카메라를 쓸 수 없어요. 예약 번호로 체크인해 주세요.', 'No camera on this device. Use the booking number.'),
    denied: tt('카메라 권한이 꺼져 있어요. 브라우저 설정에서 허용하거나 예약 번호로 체크인해 주세요.', 'Camera permission is off. Allow it in the browser settings or use the booking number.'),
    nolib: tt('QR 인식 기능을 불러오지 못했어요. 예약 번호로 체크인해 주세요.', 'Could not load the QR reader. Use the booking number.'),
  };
  $('[data-role="cam"]').textContent = camNote[scanner.state];
  if (scanner.state !== 'ok') {
    $('.scan-box').hidden = true;
    const go = $('.sh-code-go');
    go.classList.remove('btn-secondary');
    go.classList.add('btn-primary');
  }
  nextBtn.addEventListener('click', () => { out.innerHTML = ''; nextBtn.hidden = true; scanner.resume(); });
  $('form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = $('#sc-code');
    const code = input.value.trim();
    if (code.length !== 6) { out.innerHTML = inlineError(tt('예약 번호 6자리를 넣어 주세요.', 'Enter the 6-character booking number.')); input.focus(); return; }
    if (await tryCheckin(code, out)) input.value = '';
    window.scrollTo(0, 0);
  });
  return () => { alive = false; scanner.stop(); };
}

// ------------------------------------------------------------------ QR 주소로 들어온 경우
export async function renderCheckin(root, { params }) {
  const raw = decodeURIComponent(params[0] || '');
  root.innerHTML = `<h1 class="scr-h">${esc(tt('체크인', 'Check in'))}</h1><div data-role="result" aria-live="assertive"></div><div data-role="more"></div>`;
  const out = root.querySelector('[data-role="result"]');
  const more = root.querySelector('[data-role="more"]');
  try {
    out.innerHTML = resultHTML(await checkin(`#/checkin/${raw}`), null);
    more.innerHTML = `<a class="btn btn-secondary btn-block" href="#/shop">${esc(tt('오늘 예약 보기', 'Bookings today'))}</a>`;
    if (navigator.vibrate) navigator.vibrate(30);
  } catch (err) {
    if (err.code !== 'forbidden') {
      if (err.code) out.innerHTML = resultHTML(null, err); else errorBlock(out, err, () => renderCheckin(root, { params }));
      more.innerHTML = `<a class="btn btn-secondary btn-block" href="#/shop">${esc(tt('오늘 예약 보기', 'Bookings today'))}</a>`;
      return undefined;
    }
    // 거점 기기가 아니다: 내 QR이면 내 예약으로, 아니면 안내
    const ticket = raw.split('.')[0];
    const mine = await myBookings().then((r) => (r.bookings || []).find((b) => b.qr && b.qr.ticket_id === ticket)).catch(() => null);
    if (mine) { location.replace(`#/my/${encodeURIComponent(mine.booking_id)}`); return undefined; }
    try { sessionStorage.setItem(NEXT_KEY, `#/checkin/${raw}`); } catch (_) { /* 무시 */ }
    out.innerHTML = `<div class="card stack"><p>${esc(tt('이 QR은 거점에서 체크인할 때 써요. 거점 직원에게 QR을 보여 주세요.', 'This QR is for checking in at a shop. Show it to the shop staff.'))}</p>
      <a class="btn btn-primary btn-cta btn-block" href="#/my">${esc(tt('내 예약 보기', 'My bookings'))}</a>
      <a class="btn-text" href="#/shop">${esc(tt('가게 직원 로그인', 'Shop staff sign-in'))}</a></div>`;
  }
  return undefined;
}
