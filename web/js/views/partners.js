// 제휴·혜택 화면(#/partners, #615). 관객에게는 "지금 받는 혜택과 받는 법", 사장님·브랜드에게는 "함께하는 방법(광고 지면·정산)과 신청".
// 브랜드·혜택은 모두 시연 예시다(계약 전). 화면 맨 위와 카드마다 그렇게 적는다. 신청서는 서버로 보내지 않고 이 기기에만 저장한다.
import { tt } from '../i18n.js';
import { esc } from '../format.js';
import { PARTNERS, partnerPreviewHTML } from '../partner-ads.js';

const STYLE_ID = 'pt-css';
const APPLY_KEY = 'nchalo.partner.apply.v1';
const CSS = `
.pt{max-width:720px;margin:0 auto;padding:20px 16px 48px;display:grid;gap:28px}
.pt h1{margin:0;font-size:26px;line-height:1.3;font-weight:800;letter-spacing:-.02em;word-break:keep-all}
.pt h2{margin:0 0 12px;font-size:20px;font-weight:800;word-break:keep-all}
.pt p{margin:0;font-size:16px;line-height:1.55;color:var(--nc-text-sub,#4e5968);word-break:keep-all}
.pt-lede{display:grid;gap:8px}
.pt-demo{font-size:15px;color:var(--nc-text-sub,#6b7684)}
.pt-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.pt-tile{display:grid;grid-template-columns:56px 1fr;gap:12px;align-items:center;padding:14px;border-radius:16px;background:var(--pt-bg)}
.pt-tile img{width:56px;height:42px;object-fit:contain}
.pt-tile b{display:block;font-size:15px;color:var(--pt-ink)}
.pt-tile span{display:block;font-size:16px;font-weight:700;color:#191f28;line-height:1.35;word-break:keep-all}
.pt-tile small{display:block;margin-top:2px;font-size:15px;color:#4e5968}
.pt-steps{list-style:none;margin:0;padding:0;display:grid;gap:10px;counter-reset:s}
.pt-steps li{counter-increment:s;display:grid;grid-template-columns:32px 1fr;gap:12px;align-items:start;font-size:16px;line-height:1.5;word-break:keep-all}
.pt-steps li::before{content:counter(s);display:grid;place-items:center;width:32px;height:32px;border-radius:50%;background:var(--nc-primary-weak,#e8f3ff);color:var(--nc-primary,#3182f6);font-weight:800}
.pt-prods{display:grid;gap:14px}
.pt-prod{border:1px solid var(--nc-border,#e5e8eb);border-radius:16px;padding:16px;display:grid;gap:10px;background:var(--nc-surface,#fff)}
.pt-prod h3{margin:0;font-size:18px;font-weight:800}
.pt-prod dl{margin:0;display:grid;grid-template-columns:auto 1fr;gap:6px 12px;font-size:16px;line-height:1.5}
.pt-prod dt{color:var(--nc-text-sub,#6b7684);white-space:nowrap}
.pt-prod dd{margin:0;word-break:keep-all}
.pt-prod details summary{cursor:pointer;font-size:16px;font-weight:700;color:var(--nc-primary,#3182f6);min-height:44px;display:flex;align-items:center}
.pt-prod details .pa{margin-top:4px}
.pt-form{display:grid;gap:12px}
.pt-form label{display:grid;gap:6px;font-size:16px;font-weight:600}
.pt-form input,.pt-form select,.pt-form textarea{font:inherit;font-size:16px;padding:12px;border:1px solid var(--nc-border,#d1d6db);border-radius:12px;background:var(--nc-surface,#fff);color:inherit}
.pt-form button{min-height:52px;border:0;border-radius:14px;background:var(--nc-primary,#3182f6);color:#fff;font-size:17px;font-weight:800;cursor:pointer}
.pt-done{padding:14px 16px;border-radius:14px;background:var(--nc-primary-weak,#e8f3ff);font-size:16px;line-height:1.5}
`;
function ensureStyle() {
  if (document.getElementById(STYLE_ID)) return;
  const s = document.createElement('style');
  s.id = STYLE_ID;
  s.textContent = CSS;
  document.head.appendChild(s);
}
const img = (name) => new URL(`../../assets/partners/${name}`, import.meta.url).href;

/** 관객 혜택 타일: 제휴처 · 혜택 한 줄 · 언제 뜨는지. */
const PERKS = [
  { k: 'taxi', when: () => tt('코스에서 귀가를 택시로 고르면', 'When you pick a taxi home'), what: () => tt('귀가 택시 3,000원 할인', '₩3,000 off the taxi home') },
  { k: 'scooter', when: () => tt('역까지 10분 넘게 걸을 때', 'When the station is 10+ min away'), what: () => tt('킥보드 잠금 해제 무료', 'Free scooter unlock') },
  { k: 'franchise', when: () => tt('결제를 마치면 마지막 가게 근처에서', 'After you pay, near your last stop'), what: () => tt('파인트 1+1', 'Buy one pint, get one') },
];

/** 사장님·브랜드용 제휴 상품. 금액은 정하지 않았다(협의) — 지어낸 단가를 쓰지 않는다. */
const PRODUCTS = [
  {
    id: 'shop', title: () => tt('골목 가게 · 체크인 제휴', 'Alley shops · check-in partner'),
    get: () => tt('공연이 끝난 뒤 빈 시간대에 손님이 코스로 들어와요. 몇 시에 몇 명이 올지 미리 알 수 있어요.', 'Guests arrive in your quiet hours through a route, with arrival time and party size known in advance.'),
    pay: () => tt('할인율은 가게가 정하고, 체크인 QR로 확인된 손님 1팀당 수수료(협의).', 'You set the discount; a fee per checked-in party (negotiable).'),
    where: () => tt('코스 카드 · 상세 일정 · 체크인 화면', 'Route cards · itinerary · check-in screen'),
  },
  {
    id: 'move', title: () => tt('이동 · 귀가 순간 광고', 'Mobility · the ride-home moment'),
    get: () => tt('손님이 택시를 고른 바로 그 순간, 역까지 먼 걸음 앞에서 내 서비스가 보여요. 누르면 앱이 바로 열려요.', 'Shown right when a guest picks a taxi, or faces a long walk to the station; one tap opens your app.'),
    pay: () => tt('노출·호출 연결 건수 기준(협의). 할인 재원은 제휴·정책 지원으로 나눠 낼 수 있어요.', 'By impressions or ride hand-offs (negotiable); discounts can be co-funded with policy support.'),
    where: () => tt('코스 고르기 · 집까지 가는 방법', 'Choose a route · Ways home'),
    preview: 'taxi',
  },
  {
    id: 'brand', title: () => tt('브랜드 · 스폰서 할인', 'Brands · sponsored perk'),
    get: () => tt('결제를 마친 손님에게 코스 마지막 가게 근처 매장 혜택을 보여 줘요. 체크인 QR로 사용을 확인해요.', 'After payment, guests see a perk at your store near their last stop, redeemed with the check-in QR.'),
    pay: () => tt('혜택 비용 + 사용 건당 수수료(협의). ESG 스폰서로 표시돼요.', 'Perk cost plus a fee per redemption (negotiable), shown as an ESG sponsor.'),
    where: () => tt('결제 완료 화면', 'Payment complete'),
    preview: 'franchise',
  },
  {
    id: 'policy', title: () => tt('지자체·공연장 · 분산 보상', 'City & venues · dispersal reward'),
    get: () => tt('붐비는 역 대신 옆 역으로, 조금 늦게 출발하는 손님에게 보상을 줘 퇴장 인파를 나눠요. 효과는 정책 콘솔에서 봐요.', 'Reward guests who use a quieter station or leave a little later, spreading the crowd; track it in the policy console.'),
    pay: () => tt('보상 예산(정책 지원)을 정하면 N차로가 손님에게 나눠 줘요.', 'Set a reward budget; N차로 hands it out to guests.'),
    where: () => tt('집까지 가는 방법 · 정책 콘솔', 'Ways home · policy console'),
    preview: 'scooter',
  },
];

function perksHTML() {
  return `<div class="pt-tiles">${PERKS.map((x) => {
    const p = PARTNERS[x.k];
    const th = p.theme || {};
    return `<div class="pt-tile" style="--pt-bg:${esc(th.bg || '#f2f4f6')};--pt-ink:${esc(th.ink || '#191f28')}">
      <img src="${esc(img(p.img))}" alt="" width="56" height="42" loading="lazy">
      <div><b>${esc(p.brand)}</b><span>${esc(x.what())}</span><small>${esc(x.when())}</small></div></div>`;
  }).join('')}</div>`;
}

function productsHTML() {
  return `<div class="pt-prods">${PRODUCTS.map((x) => `<article class="pt-prod" data-prod="${x.id}">
    <h3>${esc(x.title())}</h3>
    <dl><dt>${esc(tt('얻는 것', 'You get'))}</dt><dd>${esc(x.get())}</dd>
        <dt>${esc(tt('내는 것', 'You pay'))}</dt><dd>${esc(x.pay())}</dd>
        <dt>${esc(tt('뜨는 곳', 'Shown in'))}</dt><dd>${esc(x.where())}</dd></dl>
    ${x.preview ? `<details><summary>${esc(tt('손님 화면 미리보기', 'Preview the guest screen'))}</summary>${partnerPreviewHTML(x.preview, x.preview === 'taxi' ? { fare: 31000 } : x.preview === 'scooter' ? { walk: 13 } : { near: tt('코스 마지막 가게', 'your last stop') })}</details>` : ''}
  </article>`).join('')}</div>`;
}

function formHTML() {
  const opt = (v, ko, en) => `<option value="${v}">${esc(tt(ko, en))}</option>`;
  return `<form class="pt-form" data-role="apply" novalidate>
    <label>${esc(tt('제휴 종류', 'Partnership type'))}<select name="kind" required>
      ${opt('shop', '골목 가게 · 체크인 제휴', 'Alley shop · check-in')}${opt('move', '이동 · 귀가 순간 광고', 'Mobility · ride-home ad')}
      ${opt('brand', '브랜드 · 스폰서 할인', 'Brand · sponsored perk')}${opt('policy', '지자체·공연장 · 분산 보상', 'City / venue · dispersal reward')}</select></label>
    <label>${esc(tt('가게·회사 이름', 'Business name'))}<input name="name" required maxlength="60" autocomplete="organization"></label>
    <label>${esc(tt('지역', 'Area'))}<select name="area">${opt('jamsil', '잠실', 'Jamsil')}${opt('mapo', '마포', 'Mapo')}${opt('yeouido', '여의도', 'Yeouido')}${opt('other', '그 밖의 서울', 'Elsewhere in Seoul')}</select></label>
    <label>${esc(tt('주고 싶은 혜택 (선택)', 'Perk you would offer (optional)'))}<textarea name="offer" rows="2" maxlength="200" placeholder="${esc(tt('예: 공연 끝난 손님 맥주 1잔 무료', 'e.g. a free beer for concert guests'))}"></textarea></label>
    <p class="pt-demo">${esc(tt('시연용 신청서예요. 서버로 보내지 않고 이 기기에만 저장해요. 연락처는 받지 않아요.', 'Demo form: saved on this device only, never sent. No contact details collected.'))}</p>
    <button type="submit">${esc(tt('제휴 신청하기', 'Apply'))}</button>
  </form>`;
}

export function savedApplications() {
  try { return JSON.parse(localStorage.getItem(APPLY_KEY) || '[]') || []; } catch (_) { return []; }
}

export async function render(root) {
  ensureStyle();
  root.innerHTML = `<div class="pt">
    <header class="pt-lede">
      <h1>${esc(tt('제휴·혜택', 'Partners & perks'))}</h1>
      <p>${esc(tt('N차로로 코스를 정하면 이동·브랜드·골목 가게 제휴 혜택이 알맞은 순간에 붙어요.', 'Plan your night with N차로 and partner perks show up at the right moment.'))}</p>
      <p class="pt-demo">${esc(tt('아래 브랜드와 혜택은 시연 예시예요. 아직 실제 제휴 계약은 없어요.', 'Brands and perks below are demo examples. No partnership contracts yet.'))}</p>
    </header>
    <section><h2>${esc(tt('지금 받을 수 있는 혜택', 'Perks you can get'))}</h2>${perksHTML()}</section>
    <section><h2>${esc(tt('혜택 받는 법', 'How to get them'))}</h2><ol class="pt-steps">
      <li>${esc(tt('홈이나 AI 상담에서 오늘 밤 코스를 정해요.', 'Plan tonight’s route on Home or in AI chat.'))}</li>
      <li>${esc(tt('귀가 수단을 고르면 맞는 이동 혜택이 바로 보여요.', 'Pick how you get home and the matching ride perk appears.'))}</li>
      <li>${esc(tt('가게에서 체크인 QR을 보여 주면 할인이 적용돼요.', 'Show your check-in QR at the shop to redeem.'))}</li></ol></section>
    <section><h2>${esc(tt('사장님·브랜드: 이렇게 함께해요', 'For businesses: how to partner'))}</h2>${productsHTML()}</section>
    <section><h2>${esc(tt('제휴 신청', 'Apply'))}</h2><div data-role="apply-host">${formHTML()}</div></section>
  </div>`;
  const form = root.querySelector('[data-role="apply"]');
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const f = new FormData(form);
    const name = String(f.get('name') || '').trim();
    if (!name) { form.querySelector('[name="name"]').focus(); return; }
    const row = { kind: String(f.get('kind')), name: name.slice(0, 60), area: String(f.get('area')), offer: String(f.get('offer') || '').slice(0, 200), at: Date.now() };
    try { localStorage.setItem(APPLY_KEY, JSON.stringify([...savedApplications(), row].slice(-20))); } catch (_) { /* 저장 못 해도 안내는 보인다 */ }
    root.querySelector('[data-role="apply-host"]').innerHTML = `<div class="pt-done" role="status">${esc(tt(`${row.name} 신청을 받았어요(시연). 실제 서비스라면 담당자가 연락드려요.`, `Got it, ${row.name} (demo). In the real service our team would reach out.`))}</div>`;
  });
  return () => {};
}
