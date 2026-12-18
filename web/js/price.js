// Bundle price display: list total struck through, package price, saving, and who pays for the saving.
import { getLang, t, tt } from './i18n.js';
import { esc, won, wonHTML, pct } from './format.js';

const CAT_LABEL = {
  ko: { ride: '동승 요금 분담', shop: '골목 가게 할인', disperse: '분산 보상', partner: '제휴·정책 지원', sponsor: 'ESG 스폰서', other: '기타', fee: '서비스 이용료' },
  en: { ride: 'Shared fare', shop: 'Alley shop discount', disperse: 'Off-peak reward', partner: 'Partners & policy', sponsor: 'ESG sponsor', other: 'Other', fee: 'Service fee' },
};
const CAT_ORDER = ['ride', 'shop', 'disperse', 'partner', 'sponsor', 'other'];

function category(line) {
  const s = `${line.funded_by || ''} ${line.name || ''}`;
  if (/분산 보상|역혼잡|off-peak|pigou/i.test(s)) return 'disperse';
  if (/동승|요금 분담|택시|share|ride|taxi/i.test(s)) return 'ride';
  if (/ESG|스폰서|sponsor/i.test(s)) return 'sponsor';
  if (/가게|상품권|달빛야장|store|shop/i.test(s)) return 'shop';
  if (/제휴|정책|partner|policy|보관함|따릉이/i.test(s)) return 'partner';
  return 'other';
}

const isFee = (r) => !(Number(r.list) || 0) && (Number(r.package) || 0) > 0;

/**
 * Who pays for a line's discount, as shown. The API writes it in Korean ("가게 20%", "동승 요금 분담"); in English
 * the same category label as the funding bar, with the share when there is one ("Alley shop discount 20%", #75).
 */
export function funderText(r) {
  if (!r || !r.funded_by) return '';
  if (getLang() !== 'en' || !/[가-힣]/.test(r.funded_by)) return r.funded_by;
  const share = r.funded_by.match(/(\d+(?:\.\d+)?)\s*%/);
  return `${CAT_LABEL.en[category(r)]}${share ? ` ${share[1]}%` : ''}`;
}

/** A receipt line's name: the service fee line comes from the API in Korean, so English shows "Service fee" (#75). */
export function lineName(r) {
  return getLang() === 'en' && isFee(r) && /[가-힣]/.test(r.name || '') ? CAT_LABEL.en.fee : (r.name || '');
}

/** Group the per-line saving (list − package) by who pays for it. Service fees come out negative. */
export function fundingParts(price) {
  const rows = (price && price.breakdown) || [];
  const sums = new Map();
  for (const r of rows) {
    const list = Number(r.list) || 0;
    const pkg = Number(r.package) || 0;
    const diff = list - pkg;
    if (diff === 0) continue;
    const sp = r.split;   // 등급 할인(#651): 가게 몫과 제휴·정책 지원 몫이 따로 온다
    if (sp && diff > 0 && (Number(sp.shop) || 0) + (Number(sp.partner) || 0) === diff) {
      for (const [cat, v] of [['shop', Number(sp.shop) || 0], ['partner', Number(sp.partner) || 0]]) if (v) sums.set(cat, (sums.get(cat) || 0) + v);
      continue;
    }
    const cat = diff < 0 && isFee(r) ? 'fee' : category(r);
    sums.set(cat, (sums.get(cat) || 0) + diff);
  }
  const lang = getLang();
  return [...sums.entries()]
    .map(([cat, amount]) => ({ cat, amount, label: CAT_LABEL[lang][cat] || cat }))
    .sort((a, b) => (a.cat === 'fee') - (b.cat === 'fee') || CAT_ORDER.indexOf(a.cat) - CAT_ORDER.indexOf(b.cat));
}

/**
 * Who funds the discount: a stacked bar of the discount sources only, a legend that carries the numbers
 * (colour is never the only cue), then costs the buyer pays on top (service fee) as their own "+" line,
 * so discount − costs = the saving shown above (list − package).
 */
export function fundBarHTML(price, { compact = false, fold = false } = {}) {
  const parts = fundingParts(price);
  const pos = parts.filter((p) => p.amount > 0);
  const costs = parts.filter((p) => p.amount < 0);
  const discount = pos.reduce((s, p) => s + p.amount, 0);
  if (!discount) return '';
  const cost = costs.reduce((s, p) => s - p.amount, 0);
  const saving = (Number(price.list_total) || 0) - (Number(price.package_total) || 0);
  console.assert(discount - cost === saving, 'funding: discount − costs must equal list − package', { discount, cost, saving });
  const bar = pos.map((p) => `<span class="f-${p.cat}" style="flex-grow:${p.amount}"></span>`).join('');
  const legend = pos.map((p) => `<li><i class="f-${p.cat}" aria-hidden="true"></i><span>${esc(p.label)}</span><b class="num">${esc(won(p.amount))}</b></li>`).join('');
  const costLines = costs.map((p) => `<li><span>${esc(p.label)}</span><b class="num">+${esc(won(-p.amount))}</b></li>`).join('');
  const head = esc(tt(`할인 ${won(discount)}을 내는 곳`, `Who funds the ${won(discount)} discount`));
  const body = `<ul class="fund-legend">${legend}</ul>
    ${cost ? `<ul class="fund-costs">${costLines}<li class="net"><span>${esc(tt('할인에서 이용료를 빼고 아끼는 돈', 'Saving after the fee'))}</span><b class="num">${esc(won(saving))}</b></li></ul>` : ''}`;
  if (fold) {
    // package cards: the bar stays as a glance, the lines open on request
    return `<details class="fund fund-fold${compact ? ' compact' : ''}">
    <summary><span class="fund-h">${head}</span><span class="fund-more">${esc(tt('내역', 'Details'))}<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 9.5l6 6 6-6"/></svg></span><span class="fundbar" aria-hidden="true">${bar}</span></summary>
    ${body}
  </details>`;
  }
  return `<div class="fund${compact ? ' compact' : ''}">
    <p class="fund-h">${head}</p>
    <div class="fundbar" aria-hidden="true">${bar}</div>
    ${body}
  </div>`;
}

/** 가격 내역 한 줄(#651): "숨은 핫플 ○○를 들러서 핫플 △△도 10% 싸게". 서버 price.tier_line 그대로, 없으면 ''. */
export function tierLineHTML(price) {
  const line = getLang() === 'en' ? '' : String((price && price.tier_line) || '');
  return line ? `<p class="why tier-line">${esc(line)}</p>` : '';
}

/** The off-peak (reverse congestion charge) reward on a package, or null. */
export function offPeak(pkg) {
  const pg = pkg && pkg.pigouvian;
  if (pg && pg.applied === false) return null;
  const line = ((pkg && pkg.price && pkg.price.breakdown) || []).find((r) => category(r) === 'disperse');
  const amount = pg && pg.applied && pg.discount_won ? pg.discount_won : (line ? Math.abs(Number(line.package) || 0) : 0);
  if (!amount) return null;
  return { amount, relief: pg && pg.relief_won, rate: pg && pg.refund_rate, cap: pg && pg.cap_won, funded: line && line.funded_by };
}

/** The package is in an event plan but the engine predicts no crowding to relieve, so the reward is ~0. */
export function offPeakNone(pkg) {
  const pg = pkg && pkg.pigouvian;
  return !!(pg && !offPeak(pkg) && Math.abs(Number(pg.discount_won) || 0) < 100);
}
export const OFFPEAK_NONE = { ko: '이 공연은 역이 붐비지 않을 것으로 예측돼 분산 보상이 없어요.', en: 'No off-peak reward here: the station is not expected to be crowded after this show.' };

export const OFFPEAK_TIP = {
  ko: '붐비는 시간에 한 명이 더 오면 모두가 더 기다려요. 그 혼잡 비용을 계산해, 내가 그 시간을 피한 만큼 일부를 돌려드려요. 재원은 행사 주최·서울시예요 (가정).',
  en: 'One more person in the crowded hour makes everyone wait longer. We price that crowding and give part of it back when you avoid the hour. Funded by the organiser and the city (assumption).',
};

/** Big price block used on the start screen, the cards and the detail page. */
export function priceBlockHTML(price, { funding = true, size = 'm', fold = false } = {}) {
  if (!price) return '';
  const saving = Number(price.saving) || 0;
  return `<div class="price price-${size}">
    <p class="price-row">
      <span class="price-now num">${wonHTML(price.package_total)}</span>
      <span class="price-list num"><span class="sr-only">${esc(t('pkg.list'))} </span><s>${esc(won(price.list_total))}</s></span>
      <span class="price-per">${esc(t('common.person'))}</span>
    </p>
    ${saving > 0 ? `<p class="price-save"><b class="num">${esc(won(saving))}</b> ${esc(t('pkg.saving'))} <span class="rate num">${esc(pct(price.saving_rate))}</span></p>` : ''}
    ${funding ? fundBarHTML(price, { fold }) : ''}
  </div>`;
}

/**
 * Two bars on one scale: bought separately (muted) vs the package (ink), the gap marked as the saving.
 * `scale` lets several packages share one axis.
 */
export function compareBarsHTML(price, { scale, label } = {}) {
  if (!price) return '';
  const max = scale || price.list_total || 1;
  const w = (v) => `${Math.max(2, Math.min(100, (v / max) * 100)).toFixed(2)}%`;
  const saving = Math.max(0, (price.list_total || 0) - (price.package_total || 0));
  const aria = tt(
    `${label ? `${label}: ` : ''}따로 사면 ${won(price.list_total)}, N차로 ${won(price.package_total)}, ${won(saving)} 절감`,
    `${label ? `${label}: ` : ''}separately ${won(price.list_total)}, N-charo ${won(price.package_total)}, ${won(saving)} saved`,
  );
  return `<div class="cmp" role="img" aria-label="${esc(aria)}">
    <div class="cmp-row"><span class="cmp-k">${esc(tt('따로 사면', 'Separately'))}</span><span class="cmp-track"><span class="cmp-bar list" style="width:${w(price.list_total)}"></span></span><span class="cmp-v num">${esc(won(price.list_total))}</span></div>
    <div class="cmp-row"><span class="cmp-k">N차로</span><span class="cmp-track"><span class="cmp-bar pkg" style="width:${w(price.package_total)}"></span><span class="cmp-gap" style="left:${w(price.package_total)};width:calc(${w(price.list_total)} - ${w(price.package_total)})"></span></span><span class="cmp-v num"><b>${esc(won(price.package_total))}</b></span></div>
  </div>`;
}

/** Receipt-style rows: item, list price struck, package price, who funds it. */
export function receiptHTML(price) {
  const rows = (price && price.breakdown) || [];
  const en = getLang() === 'en';
  return `<table class="receipt">
    <caption class="sr-only">${esc(t('detail.price'))}</caption>
    <thead><tr><th scope="col">${esc(t('detail.item'))}</th><th scope="col" class="num">${esc(t('detail.listPrice'))}</th><th scope="col" class="num">${esc(t('detail.pkgPrice'))}</th></tr></thead>
    <tbody>${rows.filter((r) => r.list || r.package).map((r) => `<tr>
      <th scope="row">${esc(lineName(r))}${r.funded_by ? `<small>${esc(funderText(r))}</small>` : ''}</th>
      <td class="num">${r.list ? `<s>${esc(won(r.list))}</s>` : '<span class="dash">—</span>'}</td>
      <td class="num">${r.package ? esc(won(r.package)) : (en ? 'incl.' : '포함')}</td></tr>`).join('')}</tbody>
    <tfoot><tr><th scope="row">${esc(t('detail.total'))}</th><td class="num"><s>${esc(won(price.list_total))}</s></td><td class="num"><b>${esc(won(price.package_total))}</b></td></tr></tfoot>
  </table>`;
}
