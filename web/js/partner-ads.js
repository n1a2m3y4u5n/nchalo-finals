// 제휴·광고 자리(#578): 귀가 택시, 역까지 먼 걸음, 결제 완료 순간에 제휴 광고 카드 한 장.
// 지금 카드의 브랜드·혜택은 시연 예시다(계약 전). 그래서 모든 카드에 '광고'와 '시연 예시'를 붙이고 로고 그림은 쓰지 않는다.
// 실제 제휴가 생기면 PARTNERS 의 offer·cta 만 바꾸면 된다. 화면은 slot 이름으로만 부른다: partnerSlotHTML('home-taxi', pkg) 등.
import { tt } from './i18n.js';
import { esc } from './format.js';

const num = (v) => typeof v === 'number' && Number.isFinite(v);
const STYLE_ID = 'pa-css';
const CSS = `
.pa{position:relative;margin:12px 0 0;padding:14px 16px;border:1px solid var(--nc-border,#e5e8eb);border-radius:14px;background:var(--nc-surface,#fff);display:grid;gap:6px}
.pa-top{display:flex;align-items:center;justify-content:space-between;gap:8px}
.pa-brand{font-size:15px;font-weight:700;color:var(--nc-text,#191f28)}
.pa-ad{font-size:12px;font-weight:600;color:var(--nc-text-sub,#6b7684);border:1px solid var(--nc-border,#e5e8eb);border-radius:6px;padding:1px 6px;white-space:nowrap}
.pa-offer{margin:0;font-size:16px;line-height:1.45;font-weight:600;color:var(--nc-text,#191f28);word-break:keep-all}
.pa-offer b{color:var(--nc-primary,#3182f6)}
.pa-sub{margin:0;font-size:14px;line-height:1.45;color:var(--nc-text-sub,#6b7684);word-break:keep-all}
.pa-cta{justify-self:start;display:inline-flex;align-items:center;min-height:44px;padding:0 16px;margin-top:2px;border-radius:10px;background:var(--nc-primary-weak,#e8f3ff);color:var(--nc-primary,#3182f6);font-weight:700;font-size:15px;text-decoration:none}
.pa-note{margin:0;font-size:12px;color:var(--nc-text-sub,#8b95a1)}
`;
function ensureStyle() {
  if (typeof document === 'undefined' || !document.head || document.getElementById(STYLE_ID)) return;
  const s = document.createElement('style');
  s.id = STYLE_ID;
  s.textContent = CSS;
  document.head.appendChild(s);
}

/** 카카오 T 택시 호출 화면 열기. 공식 외부 호출 API 가 없어 앱을 여는 링크만 둔다(목적지 자동 입력은 보장 못 함). */
export const KAKAO_T_URL = 'https://t.kakao.com/launch?type=taxi';

/** 시연 예시 제휴처. kind = 화면 자리, fund = 할인 재원 분류(price.js CAT_LABEL 과 같은 말). */
export const PARTNERS = {
  taxi: {
    brand: '카카오 T 택시', fund: '제휴·정책 지원',
    offer: (c) => tt(`N차로 손님 귀가 택시 <b>${c.coupon.toLocaleString('ko-KR')}원</b> 할인`, `<b>₩${c.coupon.toLocaleString('en-US')}</b> off your taxi home`),
    sub: (c) => (num(c.fare) ? tt(`예상 ${c.fare.toLocaleString('ko-KR')}원 → ${Math.max(0, c.fare - c.coupon).toLocaleString('ko-KR')}원`, `Est. ₩${c.fare.toLocaleString('en-US')} → ₩${Math.max(0, c.fare - c.coupon).toLocaleString('en-US')}`) : ''),
    cta: () => ({ href: KAKAO_T_URL, label: tt('카카오 T로 택시 부르기', 'Call a taxi on Kakao T') }),
    coupon: 3000,
  },
  scooter: {
    brand: '지쿠 GCOO', fund: '분산 보상',
    offer: (c) => tt(`역까지 걸어서 ${c.walk}분 대신 킥보드로 <b>잠금 해제 무료</b>`, `Skip the ${c.walk}-min walk: <b>free unlock</b>`),
    sub: () => tt('붐비는 역 대신 옆 역으로 가면 할인이 더 커져요', 'Bigger discount if you head to a quieter station'),
    cta: () => ({ href: 'https://gcoo.io', label: tt('지쿠 앱 열기', 'Open GCOO') }),
  },
  franchise: {
    brand: '배스킨라빈스', fund: 'ESG 스폰서',
    offer: () => tt('공연 끝나고 마지막 한 곳, 파인트 <b>1+1</b>', 'One last stop: <b>buy one pint, get one</b>'),
    sub: (c) => (c.near ? tt(`${c.near} 근처 매장 · 체크인 QR 보여 주면 적용`, `Near ${c.near} · show your check-in QR`) : tt('가까운 매장에서 체크인 QR 보여 주면 적용', 'Show your check-in QR at a nearby store')),
    cta: null,
  },
};

function card(p, ctx) {
  ensureStyle();
  const cta = p.cta ? p.cta(ctx) : null;
  const sub = p.sub ? p.sub(ctx) : '';
  return `<aside class="pa" aria-label="${esc(tt(`광고: ${p.brand}`, `Ad: ${p.brand}`))}">
    <div class="pa-top"><span class="pa-brand">${esc(p.brand)}</span><span class="pa-ad">${esc(tt('광고', 'Ad'))}</span></div>
    <p class="pa-offer">${p.offer(ctx)}</p>
    ${sub ? `<p class="pa-sub">${esc(sub)}</p>` : ''}
    ${cta ? `<a class="pa-cta" href="${esc(cta.href)}" target="_blank" rel="noopener noreferrer sponsored">${esc(cta.label)}</a>` : ''}
    <p class="pa-note">${esc(tt(`시연 예시(제휴 전) · 할인 재원: ${p.fund}`, `Demo example (no partnership yet) · funded by: ${p.fund}`))}</p>
  </aside>`;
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
export function partnerSlotHTML(slot, pkg) {
  try {
    if (typeof location !== 'undefined' && /[?&]ads=0\b/.test(location.search || '')) return '';
    const hp = homePlan(pkg) || {};
    const taxiFare = hp.taxi && num(hp.taxi.fare_won) ? hp.taxi.fare_won : null;
    if (slot === 'home') {
      const walk = firstWalk(hp);
      if (walk != null && walk >= 10) return card(PARTNERS.scooter, { walk });
      if (taxiFare) return card(PARTNERS.taxi, { fare: taxiFare, coupon: PARTNERS.taxi.coupon });
      return '';
    }
    if (slot === 'done') {
      if (pickedTaxi(pkg)) return card(PARTNERS.taxi, { fare: taxiFare, coupon: PARTNERS.taxi.coupon });
      const s = lastShop(pkg);
      return card(PARTNERS.franchise, { near: s ? s.name : '' });
    }
  } catch (_) { /* 광고 자리는 본 화면을 깨지 않는다 */ }
  return '';
}
