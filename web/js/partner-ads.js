// 제휴·광고 자리(#578): 귀가 택시, 역까지 먼 걸음, 결제 완료 순간에 제휴 광고 카드 한 장.
// 지금 카드의 브랜드·혜택은 시연 예시다(계약 전). 그래서 모든 카드에 '광고'와 '시연 예시'를 붙이고, 로고 대신 직접 그린 그림(web/assets/partners, #592)과 브랜드 색만 쓴다.
// 실제 제휴가 생기면 PARTNERS 의 offer·cta 만 바꾸면 된다. 화면은 slot 이름으로만 부른다: partnerSlotHTML('home-taxi', pkg) 등.
import { tt } from './i18n.js';
import { esc } from './format.js';

const num = (v) => typeof v === 'number' && Number.isFinite(v);
const STYLE_ID = 'pa-css';
const CSS = `
.pa{position:relative;margin:14px 0 0;padding:16px 16px 14px;border-radius:16px;background:var(--pa-bg,#f2f4f6);display:grid;grid-template-columns:minmax(0,1fr) 104px;grid-template-areas:"top img" "offer img" "sub img" "terms terms" "cta cta" "note note";column-gap:8px;row-gap:4px;overflow:hidden;box-shadow:0 1px 0 rgba(0,0,0,.04)}
.pa-top{grid-area:top;display:flex;align-items:center;gap:8px}
.pa-brand{font-size:15px;font-weight:800;color:var(--pa-ink,#191f28)}
.pa-ad{font-size:15px;font-weight:600;color:var(--pa-ink,#191f28);opacity:.55;white-space:nowrap}
.pa-offer{grid-area:offer;margin:2px 0 0;font-size:19px;line-height:1.35;font-weight:800;color:#191f28;word-break:keep-all;letter-spacing:-.01em}
.pa-offer b{color:var(--pa-accent,#3182f6)}
.pa-sub{grid-area:sub;margin:0;font-size:15px;line-height:1.45;color:#4e5968;word-break:keep-all}
.pa-img{grid-area:img;align-self:center;justify-self:end;width:104px;height:78px;object-fit:contain}
.pa-cta{grid-area:cta;display:flex;align-items:center;justify-content:center;min-height:48px;margin-top:10px;border-radius:12px;background:var(--pa-btn,#191f28);color:var(--pa-btn-ink,#fff);font-weight:800;font-size:16px;text-decoration:none}
.pa-note{grid-area:note;margin:8px 0 0;font-size:15px;color:#6b7684}
.pa-demo{font-size:13px;font-weight:700;padding:2px 8px;border-radius:999px;background:rgba(0,0,0,.08);color:var(--pa-ink,#191f28);white-space:nowrap}
.pa-terms{grid-area:terms;display:grid;gap:2px;margin:8px 0 0;padding:8px 10px;border-radius:10px;background:rgba(255,255,255,.6);font-size:14px;line-height:1.45;color:#333d4b;word-break:keep-all}
.pa-terms dt{display:inline;font-weight:700}.pa-terms dd{display:inline;margin:0}
.pa-more{color:inherit;text-decoration:underline;text-underline-offset:2px}
.pa.pa-still .pa-img{animation:none}
.pab{position:relative;display:grid;grid-template-rows:minmax(0,1fr);margin:12px 0;border-radius:16px;overflow:hidden;text-decoration:none;color:#191f28;min-height:76px}
.pab-s{grid-area:1/1;align-self:stretch;display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;align-content:center;gap:10px;padding:12px 16px;background:var(--pab-bg);animation:pab-rot 9s infinite;opacity:0;visibility:hidden}
.pab-s:nth-child(1){animation-delay:0s}.pab-s:nth-child(2){animation-delay:-6s}.pab-s:nth-child(3){animation-delay:-3s}
.pab-t{display:grid;gap:2px;min-width:0;align-content:center;align-self:center}
.pab-k{font-size:14px;font-weight:600;color:#4e5968}
.pab-h{font-size:18px;font-weight:800;line-height:1.3;word-break:keep-all;color:var(--pab-ink)}
.pab-s img{width:56px;height:42px;object-fit:contain}
.pab-ad{position:absolute;top:6px;right:8px;z-index:2;font-size:9px;font-weight:700;letter-spacing:.04em;line-height:1;padding:2px 4px;border-radius:4px;color:#4e5968;background:rgba(255,255,255,.7)}
.pab-dots{position:absolute;left:16px;bottom:6px;z-index:2;display:flex;gap:4px}
.pab-dots i{width:5px;height:5px;border-radius:50%;background:rgba(25,31,40,.25);animation:pab-dot 9s infinite}
.pab-dots i:nth-child(2){animation-delay:-6s}.pab-dots i:nth-child(3){animation-delay:-3s}
@keyframes pab-rot{0%{opacity:1;visibility:visible}30%{opacity:1;visibility:visible}33.3%{opacity:0;visibility:hidden}97%{opacity:0;visibility:hidden}100%{opacity:1;visibility:visible}}
@keyframes pab-dot{0%,30%{background:rgba(25,31,40,.7)}33.3%,100%{background:rgba(25,31,40,.25)}}
.pap-w{position:absolute;left:0;top:0;transform:translate(-50%,calc(-100% - 20px));display:flex;align-items:center;gap:2px;pointer-events:auto;filter:drop-shadow(0 2px 6px rgba(25,31,40,.28))}
.pap{display:flex;align-items:center;gap:6px;min-height:44px;padding:4px 10px 4px 6px;border-radius:22px;background:var(--pa-bg,#fff);color:#191f28;text-decoration:none;white-space:nowrap}
.pap img{width:36px;height:27px;object-fit:contain}
.pap-t{display:grid;line-height:1.2}
.pap-ad{font-size:12px;font-weight:600;color:#4e5968}
.pap-o{font-size:15px;font-weight:800;color:var(--pa-accent,#191f28)}
.pap-x{width:32px;height:32px;border:0;border-radius:50%;background:rgba(255,255,255,.92);color:#4e5968;font-size:18px;line-height:1;cursor:pointer}
.pap-w::after{content:"";position:absolute;left:50%;bottom:-7px;width:12px;height:12px;margin-left:-6px;transform:rotate(45deg);background:var(--pa-bg,#fff);z-index:-1}
@media (prefers-reduced-motion:no-preference){.pa-img{animation:pa-in .5s ease-out both}@keyframes pa-in{from{transform:translateX(10px);opacity:0}to{transform:none;opacity:1}}}
`;
function ensureStyle() {
  if (typeof document === 'undefined' || !document.head || document.getElementById(STYLE_ID)) return;
  const s = document.createElement('style');
  s.id = STYLE_ID;
  s.textContent = CSS;
  document.head.appendChild(s);
}

// 귀가 방법에서 택시를 막 고른 순간(#649): 택시 광고 카드가 화면 아래에 있어 안 보이면 살짝 끌어올려 보여 준다.
// 고르기 클릭·방향키 직후 1.5초 안에 새로 그려진 택시 카드만 대상이라, 화면을 처음 열 때는 움직이지 않는다.
let picked = 0;
let watching = false;
function watchPick() {
  if (watching || typeof document === 'undefined' || !document.body || typeof MutationObserver === 'undefined') return;
  watching = true;
  const mark = (e) => { if (e.target && e.target.closest && e.target.closest('[data-hm-pick], [data-home]')) picked = performance.now(); };
  document.addEventListener('click', mark, true);
  document.addEventListener('keydown', (e) => { if (/^Arrow/.test(e.key)) mark(e); }, true);
  new MutationObserver((muts) => {
    if (performance.now() - picked > 1500) return;
    for (const m of muts) {
      for (const n of m.addedNodes) {
        if (n.nodeType !== 1) continue;
        const el = n.matches && n.matches('.pa[data-pa="taxi"]') ? n : n.querySelector && n.querySelector('.pa[data-pa="taxi"]');
        if (el) { picked = 0; reveal(el); return; }
      }
    }
  }).observe(document.body, { childList: true, subtree: true });
}
function reveal(el) {
  requestAnimationFrame(() => {
    if (!el.isConnected) return;
    const r = el.getBoundingClientRect();
    const tab = document.querySelector('.tabbar');
    const bottom = window.innerHeight - (tab ? tab.offsetHeight : 0) - 8;
    if (r.top >= 0 && r.bottom <= bottom) return; // 이미 보인다
    const still = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
    el.scrollIntoView({ block: 'nearest', behavior: still ? 'auto' : 'smooth' }); // html 의 scroll-padding 이 탭 바·위 바를 비켜 준다
  });
}

/** 카카오 T 택시 호출 화면 열기. 공식 외부 호출 API 가 없어 앱을 여는 링크만 둔다(목적지 자동 입력은 보장 못 함). */
export const KAKAO_T_URL = 'https://t.kakao.com/launch?type=taxi';

/** 시연 예시 제휴처. kind = 화면 자리, fund = 할인 재원 분류(price.js CAT_LABEL 과 같은 말). */
export const PARTNERS = {
  taxi: {
    brand: '카카오 T 택시', fund: '제휴·정책 지원', img: 'taxi.svg',
    theme: { bg: '#FFF7B8', ink: '#3c3200', accent: '#D9480F', btn: '#FEE500', btnInk: '#191919' },
    offer: (c) => tt(`N차로 손님 귀가 택시 <b>${c.coupon.toLocaleString('ko-KR')}원</b> 할인`, `<b>₩${c.coupon.toLocaleString('en-US')}</b> off your taxi home`),
    sub: (c) => (num(c.fare) ? tt(`예상 ${c.fare.toLocaleString('ko-KR')}원 → ${Math.max(0, c.fare - c.coupon).toLocaleString('ko-KR')}원`, `Est. ₩${c.fare.toLocaleString('en-US')} → ₩${Math.max(0, c.fare - c.coupon).toLocaleString('en-US')}`) : ''),
    cta: () => ({ href: KAKAO_T_URL, label: tt('카카오 T로 택시 부르기', 'Call a taxi on Kakao T') }),
    coupon: 3000,
    terms: () => [[tt('조건', 'Who'), tt('N차로로 예약한 손님의 귀가 택시', 'Guests who booked on N-charo, ride home')], [tt('기한', 'When'), tt('예약한 날 밤, 새벽 5시까지', 'Booking night, until 5 am')], [tt('방법', 'How'), tt('카카오 T 결제 때 쿠폰 자동 적용', 'Applied automatically when paying in Kakao T')]],
  },
  scooter: {
    brand: '지쿠 GCOO', fund: '분산 보상', img: 'scooter.svg',
    theme: { bg: '#DDF7EC', ink: '#0b5d43', accent: '#0f9f72', btn: '#14C38E', btnInk: '#fff' },
    offer: (c) => tt(`역까지 걸어서 ${c.walk}분 대신 킥보드로 <b>잠금 해제 무료</b>`, `Skip the ${c.walk}-min walk: <b>free unlock</b>`),
    sub: () => tt('붐비는 역 대신 옆 역으로 가면 할인이 더 커져요', 'Bigger discount if you head to a quieter station'),
    cta: () => ({ href: 'https://gcoo.io', label: tt('지쿠 앱 열기', 'Open GCOO') }),
    terms: () => [[tt('조건', 'Who'), tt('코스 끝에서 역까지 타는 손님', 'Riding from your last stop to the station')], [tt('기한', 'When'), tt('예약한 날 밤', 'Booking night')], [tt('방법', 'How'), tt('지쿠 앱에서 잠금 해제할 때 적용', 'Applied when you unlock in the GCOO app')]],
  },
  franchise: {
    brand: '배스킨라빈스', fund: 'ESG 스폰서', img: 'icecream.svg',
    theme: { bg: '#FFE3EF', ink: '#8a1c4f', accent: '#FF4F9A', btn: '#FF4F9A', btnInk: '#fff' },
    offer: () => tt('공연 끝나고 마지막 한 곳, 파인트 <b>1+1</b>', 'One last stop: <b>buy one pint, get one</b>'),
    sub: (c) => (c.near ? tt(`${c.near} 근처 매장 · 체크인 QR 보여 주면 적용`, `Near ${c.near} · show your check-in QR`) : tt('가까운 매장에서 체크인 QR 보여 주면 적용', 'Show your check-in QR at a nearby store')),
    cta: null,
    terms: () => [[tt('조건', 'Who'), tt('체크인한 N차로 예약', 'A checked-in N-charo booking')], [tt('기한', 'When'), tt('예약한 날 매장 마감까지', 'Booking day, until the store closes')], [tt('방법', 'How'), tt('매장에서 체크인 QR 보여 주기', 'Show your check-in QR at the store')]],
  },
};

/** 그림 주소: 빌드 접두사(/b/<hash>/)를 따라가도록 이 모듈 위치 기준. */
function imgUrl(name) {
  try { return new URL(`../assets/partners/${name}`, import.meta.url).href; } catch (_) { return `assets/partners/${name}`; }
}

function card(p, ctx) {
  ensureStyle();
  if (p === PARTNERS.taxi) watchPick();
  const still = !!(ctx && ctx.still);
  const cta = p.cta ? p.cta(ctx) : null;
  const sub = p.sub ? p.sub(ctx) : '';
  const th = p.theme || {};
  const vars = `--pa-bg:${th.bg || '#f2f4f6'};--pa-ink:${th.ink || '#191f28'};--pa-accent:${th.accent || '#3182f6'};--pa-btn:${th.btn || '#191f28'};--pa-btn-ink:${th.btnInk || '#fff'}`;
  return `<aside class="pa${still ? ' pa-still' : ''}"${p === PARTNERS.taxi ? ' data-pa="taxi"' : ''} style="${esc(vars)}" aria-label="${esc(tt(`광고: ${p.brand}`, `Ad: ${p.brand}`))}">
    <div class="pa-top"><span class="pa-brand">${esc(p.brand)}</span><span class="pa-ad">${esc(tt('광고', 'Ad'))}</span><span class="pa-demo">${esc(tt('시연 예시 · 실제 사용 불가', 'Demo · not redeemable'))}</span></div>
    ${p.img ? `<img class="pa-img" src="${esc(imgUrl(p.img))}" alt="" width="104" height="78" loading="lazy" decoding="async">` : ''}
    <p class="pa-offer">${p.offer(ctx)}</p>
    ${sub ? `<p class="pa-sub">${esc(sub)}</p>` : ''}
    ${p.terms ? `<dl class="pa-terms">${p.terms(ctx).map(([k, v]) => `<div><dt>${esc(k)}</dt> <dd>${esc(v)}</dd></div>`).join('')}</dl>` : ''}
    ${cta ? `<a class="pa-cta" href="${esc(cta.href)}" target="_blank" rel="noopener noreferrer sponsored">${esc(cta.label)}</a>` : ''}
    <p class="pa-note">${esc(tt(`시연 예시(제휴 전) · 할인 재원: ${p.fund}`, `Demo example (no partnership yet) · funded by: ${p.fund}`))}${ctx && ctx.preview ? '' : ` · <a class="pa-more" href="#/partners">${esc(tt('제휴 안내', 'About partners'))}</a>`}</p>
  </aside>`;
}

/** 제휴 안내 화면(#/partners, #615)의 광고 지면 미리보기: 실제 카드와 같은 모양. kind = taxi|scooter|franchise. */
export function partnerPreviewHTML(kind, ctx = {}) {
  const p = PARTNERS[kind];
  return p ? card(p, { coupon: p.coupon, ...ctx, preview: true }) : '';
}

/** 홈 화면 띠(#619): 오늘 밤 제휴 혜택 3가지로 #/partners 를 연다. '광고' 표기. ?ads=0 이면 ''. */
export function partnerHomeBannerHTML() {
  // 3초마다 한 곳씩(#730): 택시 → 지쿠 → 배라. CSS 애니메이션만 써서 화면을 떠나도 지울 타이머가 없다. 'AD' 는 오른쪽 위에 아주 작게.
  try {
    if (typeof location !== 'undefined' && /[?&]ads=0/.test(location.search || '')) return '';
    ensureStyle();
    const slides = [
      ['taxi', tt('귀가 택시 3,000원 할인', '₩3,000 off a taxi home')],
      ['scooter', tt('킥보드 잠금 해제 무료', 'Free scooter unlock')],
      ['franchise', tt('파인트 1+1', 'Pint 1+1')],
    ];
    return `<a class="pab" href="#/partners" aria-label="${esc(tt('광고: 오늘 밤 제휴 혜택 — 귀가 택시 3,000원 할인, 킥보드 잠금 해제 무료, 파인트 1+1', 'Ad: tonight’s partner perks — ₩3,000 off a taxi, free scooter unlock, pint 1+1'))}">
      ${slides.map(([k, head]) => { const P = PARTNERS[k]; return `<span class="pab-s" aria-hidden="true" style="--pab-bg:${esc(P.theme.bg)};--pab-ink:${esc(P.theme.ink)}"><span class="pab-t"><span class="pab-k">${esc(tt(`오늘 밤 제휴 혜택 · ${P.brand}`, `Tonight · ${P.brand}`))}</span><span class="pab-h">${esc(head)}</span></span><img src="${esc(imgUrl(P.img))}" alt="" width="56" height="42" loading="lazy"></span>`; }).join('')}
      <span class="pab-ad" aria-hidden="true">AD</span><span class="pab-dots" aria-hidden="true"><i></i><i></i><i></i></span>
    </a>`;
  } catch (_) { return ''; }
}

const homePlan = (pkg) => (pkg && (pkg.home_plan || (pkg.ride_home && pkg.ride_home.home_plan))) || null;
const lastShop = (pkg) => {
  const st = (pkg && pkg.stops) || [];
  const i = st.map((s) => s && s.kind).lastIndexOf('home');
  const s = i > 0 ? st[i - 1] : st[st.length - 1];
  return s && s.kind !== 'anchor' ? s : null;
};
/** 대중교통 귀가의 첫 걸음(분). 경로 구간이 없으면 null. */
function firstWalk(hp) {
  const secs = hp && hp.route && Array.isArray(hp.route.sections) ? hp.route.sections : [];
  const w = secs.find((x) => x && x.mode === 'walk');
  return secs.length && w === secs[0] && num(w.minutes) ? Math.round(w.minutes) : null;
}
/** 고른 귀가 선택지의 택시 요금(home_options 의 default). */
const pickedFare = (pkg) => {
  const hp = homePlan(pkg) || {};
  const o = (hp.home_options || []).find((x) => x && x.default);
  return o && num(o.fare_won) ? o.fare_won : null;
};
/** 고른 귀가 선택지가 택시인가(결제 뒤 home_choice 또는 home_plan.mode). */
const pickedTaxi = (pkg) => !!((pkg && pkg.home_choice && pkg.home_choice.mode === 'taxi') || (homePlan(pkg) && /taxi/.test(homePlan(pkg).mode || '')));

/**
 * 코스 고르기 화면에서 귀가를 '택시'로 고른 순간(#578): 택시 제휴 광고 한 장. opts = course-b homeOptions(p), picked = 고른 번호.
 * 택시가 아니면 ''.
 */
export function partnerPickHTML(opts, picked) {
  try {
    if (typeof location !== 'undefined' && /[?&]ads=0\b/.test(location.search || '')) return '';
    const o = Array.isArray(opts) ? opts[picked] : null;
    if (!o || !/taxi/.test(String(o.kind || o.mode || ''))) return '';
    return card(PARTNERS.taxi, { fare: num(o.fare_won) ? o.fare_won : null, coupon: PARTNERS.taxi.coupon });
  } catch (_) { return ''; }
}

/**
 * slot: 'home' (집까지 가는 방법 아래 — 택시 줄이 있으면 택시, 역까지 10분 넘게 걸으면 킥보드)
 *       'done' (결제 완료 — 택시를 골랐으면 택시, 아니면 마지막 가게 근처 프랜차이즈)
 * 보여 줄 것이 없으면 ''. ?ads=0 이면 모두 끈다.
 */
export function partnerSlotHTML(slot, pkg, opts = {}) {
  try {
    if (typeof location !== 'undefined' && /[?&]ads=0\b/.test(location.search || '')) return '';
    const hp = homePlan(pkg) || {};
    const taxiFare = hp.taxi && num(hp.taxi.fare_won) ? hp.taxi.fare_won : null;
    if (slot === 'home') {
      // 택시 광고는 귀가를 택시로 골랐을 때만, 자차를 골랐으면 광고 없음, 대중교통이면 역까지 10분 넘게 걸을 때 킥보드
      const mode = pkg && pkg.home_choice ? pkg.home_choice.mode : 'transit';
      if (mode === 'taxi') return taxiFare || pickedFare(pkg) ? card(PARTNERS.taxi, { fare: taxiFare || pickedFare(pkg), coupon: PARTNERS.taxi.coupon, still: opts.still }) : '';
      if (mode === 'car') return '';
      const walk = firstWalk(hp);
      if (walk != null && walk >= 10) return card(PARTNERS.scooter, { walk, still: opts.still });
      return '';
    }
    if (slot === 'done') {
      if (pickedTaxi(pkg)) return card(PARTNERS.taxi, { fare: taxiFare, coupon: PARTNERS.taxi.coupon, still: opts.still });
      const s = lastShop(pkg);
      return card(PARTNERS.franchise, { near: s ? s.name : '' });
    }
  } catch (_) { /* 광고 자리는 본 화면을 깨지 않는다 */ }
  return '';
}

// ------------------------------------------------------------------ 지도 위 작은 광고(#645): 내 실시간 위치 점 위 말풍선 한 개
// 카카오 T 처럼 지도 위 내 위치 곁에 작게 띄운다. 고르는 기준은 위 'home' 자리와 같고(택시 골랐으면 택시, 역까지 10분 넘게 걸으면 킥보드),
// 그 밖에는 마지막 가게 근처 프랜차이즈. 위치는 이 기기에서만 쓴다(서버로 보내지 않음). 닫으면 이 탭에서는 다시 띄우지 않는다.
const PIN_OFF = 'nchalo.pin.off';
const PIN_TEXT = {
  taxi: () => tt(`귀가 택시 ${PARTNERS.taxi.coupon.toLocaleString('ko-KR')}원 할인`, `₩${PARTNERS.taxi.coupon.toLocaleString('en-US')} off a taxi home`),
  scooter: () => tt('킥보드 잠금 해제 무료', 'Free scooter unlock'),
  franchise: () => tt('근처 매장 파인트 1+1', 'Pint 1+1 nearby'),
};
export function pinDismissed() { try { return sessionStorage.getItem(PIN_OFF) === '1'; } catch (_) { return false; } }
export function dismissPin() { try { sessionStorage.setItem(PIN_OFF, '1'); } catch (_) { /* 저장소가 막혀도 이번 화면에서는 지운다 */ } }
/** 이 예약에 맞는 지도 말풍선 종류. 자차 귀가면 null. */
export function pinKind(pkg) {
  const mode = pkg && pkg.home_choice ? pkg.home_choice.mode : (pickedTaxi(pkg) ? 'taxi' : 'transit');
  if (mode === 'car') return null;
  if (mode === 'taxi') return 'taxi';
  const walk = firstWalk(homePlan(pkg));
  return walk != null && walk >= 10 ? 'scooter' : 'franchise';
}
/** 내 위치 점 위 말풍선 HTML. ?ads=0 이거나 닫았거나 맞는 광고가 없으면 ''. */
export function partnerPinHTML(pkg) {
  try {
    if (typeof location !== 'undefined' && /[?&]ads=0\b/.test(location.search || '')) return '';
    if (pinDismissed()) return '';
    const k = pinKind(pkg);
    const p = k && PARTNERS[k];
    if (!p) return '';
    ensureStyle();
    const cta = p.cta ? p.cta({}) : null;
    const th = p.theme || {};
    const head = `<img src="${esc(imgUrl(p.img))}" alt="" width="36" height="27"><span class="pap-t"><span class="pap-ad">${esc(tt(`광고 · ${p.brand}`, `Ad · ${p.brand}`))}</span><span class="pap-o">${esc(PIN_TEXT[k]())}</span></span>`;
    const link = cta ? `<a class="pap" href="${esc(cta.href)}" target="_blank" rel="noopener noreferrer sponsored">${head}</a>` : `<a class="pap" href="#/partners">${head}</a>`;
    return `<div class="pap-w" data-pin="${k}" style="${esc(`--pa-bg:${th.bg};--pa-accent:${th.accent}`)}" aria-label="${esc(tt(`광고: ${p.brand}`, `Ad: ${p.brand}`))}">${link}<button type="button" class="pap-x" data-pin-x aria-label="${esc(tt('광고 닫기', 'Close ad'))}">×</button></div>`;
  } catch (_) { return ''; }
}

watchPick(); // 화면 코드가 이 모듈을 불러오는 즉시 지켜보기 시작(첫 택시 고르기 클릭도 놓치지 않게)
