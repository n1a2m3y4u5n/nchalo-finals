// 어떻게 더 싸지나요: the explainer behind the home screen's list row. One worked example (1인 가격,
// marked as an example), the lanes diagram with its three callouts, and the research numbers with
// dataset IDs. Everything here used to sit on the v2 start screen. A안 (#81): body-colour lede, 44px price, plain numbers.
import { t, tt, getLang } from '../i18n.js';
import { esc, won, wonHTML, pct } from '../format.js';
import { ICON } from '../ui.js';
import { compareBarsHTML, receiptHTML } from '../price.js';
import { factsHTML } from '../evidence.js';
import { lanesHTML } from '../lanes.js';
import { countUp, reduced } from '../motion.js';

// The flagship example from concept-package.md §7 (illustrative assumptions, per person).
const SAMPLE_PRICE = {
  list_total: 65000, package_total: 38500, saving: 26500, saving_rate: 0.408,
  breakdown: [
    { name: '삼전동 골목 주점 · 금액권 2만 원', list: 20000, package: 16000, funded_by: '가게 20%' },
    { name: '골목 디저트 카페 · 금액권 5,000원', list: 5000, package: 4000, funded_by: '가게 20%' },
    { name: '따릉이 1시간권', list: 1000, package: 0, funded_by: '제휴·정책 지원' },
    { name: '귀가 택시 잠실→마곡 (3인 동승)', list: 39000, package: 17000, funded_by: '동승 요금 분담' },
    { name: '서비스 이용료', list: 0, package: 1500, funded_by: '' },
  ],
};
// The same lines in English (#75: the English page showed the Korean receipt).
const SAMPLE_PRICE_EN = {
  ...SAMPLE_PRICE,
  breakdown: [
    { name: 'Samjeon alley pub set (1 pax)', list: 22000, package: 17600, funded_by: 'Shop 20%' },
    { name: 'Alley dessert café', list: 7000, package: 5600, funded_by: 'Shop 20%' },
    { name: 'Seoul Bike (Ttareungyi), 1 hour', list: 1000, package: 0, funded_by: 'Partners & policy' },
    { name: 'Shared taxi home, Jamsil → Magok (3 people)', list: 39000, package: 17000, funded_by: 'Shared fare' },
    { name: 'Service fee', list: 0, package: 1500, funded_by: '' },
  ],
};
console.assert(SAMPLE_PRICE.breakdown.reduce((s, r) => s + r.list, 0) === SAMPLE_PRICE.list_total, 'sample list total');
console.assert(SAMPLE_PRICE.breakdown.reduce((s, r) => s + r.package, 0) === SAMPLE_PRICE.package_total, 'sample package total');
console.assert(SAMPLE_PRICE.list_total - SAMPLE_PRICE.package_total === SAMPLE_PRICE.saving, 'sample saving');

// The same example as a lanes diagram (illustrative: no slot plan behind it).
const SAMPLE_PKG = {
  mode: 'event',
  stops: [
    { order: 1, kind: 'anchor', name: '잠실종합운동장', depart: '2026-12-12T21:40:00+09:00' },
    { order: 2, kind: 'alley', name: '삼전동 골목 주점' },
    { order: 3, kind: 'alley', name: '골목 디저트 카페' },
    { order: 4, kind: 'home', name: '마곡' },
  ],
  dispersion: { slot: 'A→B', start_offset_min: 10, letters: { A: '삼전동 골목 주점', B: '골목 디저트 카페' }, end_alley: '삼전동 골목', end_time: '2026-12-12T23:20:00+09:00' },
  ride_home: { matched: true, group_size: 3, fare_each: 17000, fare_solo: 39000 },
};
const SAMPLE_PKG_EN = {
  ...SAMPLE_PKG,
  stops: [
    { order: 1, kind: 'anchor', name: 'Jamsil Sports Complex', depart: '2026-12-12T21:40:00+09:00' },
    { order: 2, kind: 'alley', name: 'Samjeon alley pub' },
    { order: 3, kind: 'alley', name: 'Alley dessert café' },
    { order: 4, kind: 'home', name: 'Magok' },
  ],
  dispersion: { ...SAMPLE_PKG.dispersion, letters: { A: 'Samjeon alley pub', B: 'Alley dessert café' }, end_alley: 'Samjeon alley' },
};

const CALLOUTS = [
  ['중간은 흩어져요', '같은 패키지를 산 사람도 출발 시각(+0·+10·+25분)과 가게 순서가 달라서 역과 가게가 한꺼번에 붐비지 않아요.',
    'The middle spreads out', 'People on one package start at different times (+0, +10, +25 min) and take the stops in a different order, so stations and shops never fill at once.'],
  ['한산한 골목 가게가 20% 안팎을 내요', 'A·B는 행사장에서 1~3km 떨어진 골목 가게예요. 빈 시간대에 새 손님을 받는 대가로 할인하고, 따릉이나 도보로 이어요.',
    'Quiet alley shops fund about 20%', 'A and B are alley shops 1–3 km from the venue. They discount in return for guests in empty hours; you get there by bike or on foot.'],
  ['끝은 모여서 같이 가요', '같은 방향·같은 성별 2~4명이 마지막 골목에서 만나 택시를 나눠 타요. 동승이 안 잡히면 막차 시간에 맞춰 끝내요.',
    'The end comes together', '2–4 people heading the same way (same gender) meet at the last alley and share a taxi. If no group forms, the night ends in time for the last train.'],
];

// 숨은 핫플이 뭐예요?(#651): 찾는 재미로 말한다. 낙인 말(비활성·죽은 상권 등)은 쓰지 않는다.
const HIDDEN = [
  ['밤에 문 연, 아직 덜 알려진 가게', '서울시 상권 자료의 밤 9시~자정 유동인구·매출이 이 동네 가운데보다 조용하면서, 밤 장사 매출이 꾸준하고 문 닫는 가게가 적은 상권의 가게예요. 평점은 지어내지 않고 이 자료로만 골라요.',
    'Open late, not yet well known', 'Shops in areas where Seoul’s 9pm–midnight footfall and sales are below the local middle, but night sales are steady and few shops close. We never make up ratings.'],
  ['코스마다 핫플과 같이 넣어요', '이름난 핫플 한 곳과 숨은 핫플 한 곳을 한 코스에 섞어요. 영업시간, 막차, 예산, 고른 취향은 그대로 지켜요.',
    'Paired with a hot spot', 'Each course mixes one well-known hot spot with one hidden gem, keeping opening hours, the last train, your budget and your picks.'],
  ['들르면 핫플도 싸져요', '숨은 핫플은 20~30% 할인이에요. 숨은 핫플을 들르는 코스라면 핫플도 10% 싸져요. 할인은 가게와 제휴·정책 지원이 나눠 내요.',
    'Stop by, and the hot spot gets cheaper too', 'Hidden gems are 20–30% off, and with one in the course the hot spot is 10% off too. Shops and partner/policy funds share the cost.'],
];

export async function render(root) {
  const en = getLang() === 'en';
  const p = en ? SAMPLE_PRICE_EN : SAMPLE_PRICE;
  const legs = en
    ? [['1st', 'Jamsil Sports Complex', 'show ends'], ['2nd', 'Samjeon alley pub, café', 'bike 10 min'], ['Home', 'Magok', '3 share a taxi']]
    : [['1차', '잠실종합운동장', '공연 끝'], ['2차', '삼전동 골목 주점·카페', '따릉이 10분'], ['귀가', '마곡', '3인 동승 택시']];

  root.innerHTML = `
    <div class="how">
      <h1 class="scr-h how-h1">${esc(t('start.howTitle'))}</h1>
      <p class="how-lede">${esc(t('brand.tagline'))}</p>

      <section class="card" aria-labelledby="ex-h">
        <div class="card-head"><h2 id="ex-h">${esc(tt('잠실 공연 뒤, 1인 예시', 'After a Jamsil show, per person'))}</h2></div>
        <ol class="ex-route">${legs.map(([k, name, how]) => `<li><b>${esc(k)}</b><span>${esc(name)} <span class="how-h">· ${esc(how)}</span></span></li>`).join('')}</ol>
        <div class="price how-price">
          <p class="price-row"><span class="price-now num">${wonHTML(p.package_total)}</span><span class="price-list num"><span class="sr-only">${esc(t('pkg.list'))} </span><s>${esc(won(p.list_total))}</s></span></p>
          <p class="price-save num">${esc(tt(`${won(p.saving)} 아껴요`, `${won(p.saving)} less`))}<span class="rate">${esc(pct(p.saving_rate))}</span></p>
        </div>
        ${compareBarsHTML(p)}
        <p class="caption" style="margin-top:14px">${esc(tt('예시 가격이에요. 할인의 대부분은 동승에서 나오고, 가게가 내는 몫은 1인 약 6,000원이에요.', 'Example prices. Most of the saving comes from the shared taxi; shops chip in about 6,000 won per person.'))}</p>
      </section>

      <div class="card folds-card">
        <details class="fold">
          <summary><span class="row-text"><span class="row-title">${esc(tt('항목별 가격', 'Each item'))}</span><span class="row-sub num">${esc(tt(`따로 사면 ${won(p.list_total)}`, `Separately ${won(p.list_total)}`))}</span></span>${ICON.chevD}</summary>
          <div class="fold-body">${receiptHTML(p)}</div>
        </details>
      </div>

      <section class="card" aria-labelledby="how-h">
        <div class="card-head"><h2 id="how-h">${esc(tt('세 가지가 값을 낮춰요', 'Three things bring the price down'))}</h2></div>
        <div class="how-grid">
          <div class="how-lanes" data-role="lanes"></div>
          <ol class="how-co" data-role="co">
            ${CALLOUTS.map(([hk, pk, he, pe], i) => `<li><span class="co-n" aria-hidden="true">${i + 1}</span><div><h3>${esc(en ? he : hk)}</h3><p>${esc(en ? pe : pk)}</p></div></li>`).join('')}
          </ol>
        </div>
      </section>

      <section class="card" aria-labelledby="hidden-h">
        <div class="card-head"><h2 id="hidden-h">${esc(tt('숨은 핫플이 뭐예요?', 'What is a hidden gem?'))}</h2></div>
        <ol class="how-co">
          ${HIDDEN.map(([hk, pk, he, pe], i) => `<li><span class="co-n" aria-hidden="true">${i + 1}</span><div><h3>${esc(en ? he : hk)}</h3><p>${esc(en ? pe : pk)}</p></div></li>`).join('')}
        </ol>
      </section>

      <section class="card" aria-labelledby="facts-h">
        <div class="card-head"><h2 id="facts-h">${esc(t('start.factsTitle'))}</h2></div>
        ${factsHTML()}
      </section>

      <div class="card rows-card">
        <a class="row" href="#/sources"><span class="row-ico">${ICON.db}</span><span class="row-text"><span class="row-title">${esc(t('start.dataRow'))}</span><span class="row-sub">${esc(t('start.dataSub'))}</span></span>${ICON.chevR}</a>
      </div>
    </div>`;

  // lanes sized to its column; in two columns each callout starts level with its number on the diagram
  const lanesEl = root.querySelector('[data-role="lanes"]');
  const coList = root.querySelector('[data-role="co"]');
  const alignCallouts = () => {
    const items = [...coList.children];
    items.forEach((li) => { li.style.marginTop = ''; });
    const wrap = lanesEl.querySelector('.lanes-wrap');
    const svg = wrap && wrap.querySelector('svg');
    if (!svg || !wrap.dataset.co || !matchMedia('(min-width: 720px)').matches) return;
    const fr = wrap.dataset.co.split(',').map(Number);
    const box = svg.getBoundingClientRect();
    items.forEach((li, i) => {
      const want = box.top + fr[i] * box.height - 11;
      const at = li.getBoundingClientRect().top;
      if (want > at + 1) li.style.marginTop = `${Math.round(want - at)}px`;
    });
  };
  const drawLanes = (animate) => {
    lanesEl.innerHTML = lanesHTML(en ? SAMPLE_PKG_EN : SAMPLE_PKG, lanesEl.clientWidth || 320, { animate, callouts: true });
    requestAnimationFrame(alignCallouts);
  };
  drawLanes(true);
  let lastW = lanesEl.clientWidth;
  const ro = 'ResizeObserver' in window ? new ResizeObserver(() => {
    if (Math.abs(lanesEl.clientWidth - lastW) > 16) { lastW = lanesEl.clientWidth; drawLanes(false); } else alignCallouts();
  }) : null;
  if (ro) ro.observe(lanesEl);
  // 예시 가격: '따로 사면' 값에서 패키지 가격까지 내려와 아끼는 폭이 보이게(화면이 올라온 뒤 시작)
  const priceEl = root.querySelector('.how-price .price-now');
  let stopCount = () => {};
  if (priceEl && !reduced()) priceEl.innerHTML = wonHTML(p.list_total); // 시작 전에 패키지 가격이 먼저 보였다가 바뀌지 않게
  const startCount = setTimeout(() => { stopCount = countUp(priceEl, p.list_total, p.package_total, (n) => wonHTML(n)); }, 240);
  return () => { if (ro) ro.disconnect(); clearTimeout(startCount); stopCount(); };
}
