// 가게 시트(확인 16 A 3차 326:149): 이름·종류, 지도/길찾기/공유, 1인 정가→결제가와 할인 이유, 도착·머묾, 다음 곳까지, 혼잡, 카카오맵 리뷰.
// 서버가 준 값만 줄로 그린다(없으면 줄째 뺀다). 패키지 고르기 화면 말고도(홈 지도 핀 등) 쓸 수 있게 따로 뒀다.
//
//   openPlaceSheet(stop, { anchor, pkg, idx, party, pick, onClose, onNext })  -> { close(), el }   (pick: false 면 "N안으로 정하기" 단추를 뺀다)
//     anchor: 시트를 넣을 요소(안을 바꿔 채운다). pkg: 그 가게가 든 패키지(다음 곳 걷기·정하기 링크에 쓴다).
//   placeSheetHTML(pkg, stop, idx, party) + bindPlaceSheet(root, stop, { onClose, onNext }) 는 이미 그리는 화면 안에 끼워 넣을 때.
import { tt, getLang } from './i18n.js';
import { esc, hm, won, fmtDur, priceHTML, discountPct } from './format.js';
import { ICON, toast } from './ui.js';
import { findPackage } from './state.js';
import { ACT_WORD, actWord, actPriceLine, actHoursLine } from './activity-kinds.js';

const isNum = (n) => typeof n === 'number' && Number.isFinite(n);
const KM = (km) => (km < 1 ? `${Math.round(km * 1000)}m` : `${km.toFixed(1)}km`);
const MODE_WORD = { walk: ['걷기', 'Walk'], bike: ['따릉이', 'Bike'], taxi_share: ['동승 택시', 'Shared taxi'], taxi: ['택시', 'Taxi'], bus: ['버스', 'Bus'], subway: ['지하철', 'Subway'] };
const KIND_WORD = { restaurant: ['식당', 'Restaurant'], food: ['식당', 'Restaurant'], bar: ['술집', 'Bar'], pub: ['술집', 'Pub'], izakaya: ['이자카야', 'Izakaya'], cafe: ['카페', 'Cafe'], dessert: ['디저트', 'Dessert'], bakery: ['빵집', 'Bakery'], ...ACT_WORD };
const kindWord = (s) => { const k = KIND_WORD[s.poi_kind]; return k ? tt(k[0], k[1]) : ''; };

/** 가게 하나의 할인 이유 한 줄: 혼잡도·할인율·누가 깎는지(funded_by)로 짓는다. 할인이 없으면 null. */
export function stopReason(s) {
  const it = s && s.item;
  if (!it || !isNum(it.list) || !isNum(it.package) || it.list <= it.package) return null;
  const rate = discountPct(it.list, it.package);   // 가격 줄(priceHTML)과 같은 값: 계약 할인율이 아니라 실제 금액에서
  const by = String(it.funded_by || '').trim();
  const shop = !by || /^가게/.test(by);
  const quiet = s.congestion && s.congestion.level === '여유';
  const who = shop ? tt(`가게가 ${rate}% 깎아요`, `the shop takes ${rate}% off`) : tt(`${by.replace(/\s*[\d.]+%/, '')} 지원으로 ${rate}% 깎아요`, `${rate}% off, funded by ${by}`);
  return quiet ? tt(`덜 붐비는 시간이라 ${who}`, `Quieter hours, ${who}`) : who;
}
// ------------------------------------------------------------------ 가게 시트(확인 16 A 3차 326:149): 지도 라벨을 누르면 열린다
const PI = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">${d}</svg>`;
const PICON = {
  map: PI('<path d="M9 5 4 7v12l5-2 6 2 5-2V5l-5 2z"/><path d="M9 5v12M15 7v12"/>'),
  nav: PI('<path d="M12 3.5 19 20l-7-3.5L5 20z"/>'),
  share: PI('<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5"/><path d="M5 13v6h14v-6"/>'),
};
const isHttp = (u) => typeof u === 'string' && /^https?:\/\//i.test(u) && u.length <= 500;
export const stopName = (s) => String((s.name_ko && getLang() !== 'en' ? s.name_ko : s.name) || '').replace(/\s*\(.*\)\s*$/, '').trim();
const placeKind = (s) => String(actWord(s) || s.biz || (s.real_place && s.real_place.category) || kindWord(s) || '').replace(/\//g, '·');

/** 가게 시트: 이름·종류 → 지도/길찾기/공유 → 1인 정가→결제가, 할인 이유 → 도착·머묾, 다음 곳까지, 혼잡 → 카카오맵 리뷰. 서버에 있는 값만 줄로 그린다. */
export function placeSheetHTML(p, s, idx, party, { pick = true } = {}) {
  const name = stopName(s);
  const ll = isNum(s.lat) && isNum(s.lng) ? `${encodeURIComponent(name)},${s.lat},${s.lng}` : null;
  const it = s.item && isNum(s.item.package) ? s.item : null;
  const was = it && isNum(it.list) && it.list > it.package ? it.list : null;
  const why = stopReason(s);
  const setName = it && it.name ? String(it.name).replace(/\s*[(（].*$/, '').trim() : '';
  const price = it ? `<div class="pp-price"><div class="pp-pr"><span class="pp-set">${esc(setName || tt('1인', 'Per person'))}</span><span class="pp-amt">${priceHTML({ list: was, pay: it.package, big: true, off: false })}</span></div>
    ${was ? `<p class="pp-why"><b>${esc(tt(`${won(was - it.package)} 할인`, `${won(was - it.package)} off`))}</b>${why ? ` · ${esc(why)}` : ''}</p>` : ''}</div>` : '';
  // 놀거리(#activities): 1인 가격 기준('1인 6,000원 · 1시간 기준')과 영업 시각(업종 기준이면 그렇게 밝힌다)
  const actPrice = actPriceLine(s);
  const actHours = actHoursLine(s);
  const stay = Math.round(Number(s.dwell_min) || 0);
  const l = (p.legs || []).find((x) => x.from === s.order);
  const nx = l ? (p.stops || []).find((x) => x.order === l.to && x.kind !== 'home') : null;
  const legMin = l ? Math.max(1, Math.round(Number(l.minutes) || 0)) : 0;
  const legKm = l && isNum(l.distance_km) ? ` · ${KM(l.distance_km)}` : '';
  const rows = [
    s.arrive ? ['clock', `<b>${esc(hm(s.arrive))}</b> ${esc(tt(`도착${stay > 0 ? ` · ${fmtDur(stay)} 머물러요` : ''}`, `arrive${stay > 0 ? ` · stay ${fmtDur(stay)}` : ''}`))}`] : null,
    nx && l ? ['walk', esc(tt(`다음 곳 ${stopName(nx)}까지 ${l.mode === 'walk' ? '걸어서' : (MODE_WORD[l.mode] || ['이동'])[0]} ${fmtDur(legMin)}${legKm}`, `To ${stopName(nx)}: ${fmtDur(legMin)}${legKm}`))] : null,
    actPrice ? ['coin', `<b>${esc(actPrice)}</b>`] : null,
    actHours ? ['clock', esc(actHours)] : null,
    s.congestion && s.congestion.level ? ['group', esc(tt(`${hm(s.arrive)} 이 골목 혼잡 ${s.congestion.level}`, `Crowd at ${hm(s.arrive)}: ${s.congestion.level}`))] : null,
  ].filter(Boolean);
  const review = isHttp(s.review_url) ? s.review_url : isHttp(s.real_place && s.real_place.place_url) ? s.real_place.place_url : isHttp(s.source_url) ? s.source_url : null;
  const official = review && review === s.source_url && !/kakao\.com/.test(review);   // 전시·팝업: 공식 안내 페이지
  const kind = placeKind(s);
  return `<section class="pk-place" id="pk-place" role="dialog" aria-modal="false" aria-labelledby="pp-n">
    <div class="pp-grab" aria-hidden="true"><span></span></div>
    <div class="pp-head"><h2 class="pp-name" id="pp-n">${esc(name)}${kind ? `<span class="pp-kind">${esc(kind)}</span>` : ''}</h2>
      <button type="button" class="pp-x" data-role="place-x" aria-label="${esc(tt('닫기', 'Close'))}">${ICON.close}</button></div>
    <div class="pp-acts">
      ${ll ? `<a href="https://map.kakao.com/link/map/${ll}" target="_blank" rel="noopener noreferrer">${PICON.map}<span>${esc(tt('지도', 'Map'))}</span></a>
      <a class="is-main" href="https://map.kakao.com/link/to/${ll}" target="_blank" rel="noopener noreferrer">${PICON.nav}<span>${esc(tt('길찾기', 'Directions'))}</span></a>` : ''}
      <button type="button" data-role="place-share">${PICON.share}<span>${esc(tt('공유', 'Share'))}</span></button>
    </div>
    ${price}
    ${rows.length ? `<ul class="pp-rows">${rows.map(([ic, html]) => `<li><span class="pp-ic">${ICON[ic]}</span><span>${html}</span></li>`).join('')}</ul>` : ''}
    ${review ? `<a class="pp-link" href="${esc(review)}" target="_blank" rel="noopener noreferrer">${esc(official ? tt('행사 안내 보기', 'Official event page') : tt('카카오맵에서 리뷰 보기', 'Reviews on Kakao Map'))}${ICON.chevR}</a>` : ''}
    <div class="pp-pcact"><button type="button" class="btn btn-secondary btn-cta" data-role="place-next">${esc(tt('다음 가게', 'Next stop'))}</button>
      ${pick ? `<a class="btn btn-primary btn-cta" href="#/book/${encodeURIComponent(p.id)}">${esc(tt(`${idx + 1}안으로 정하기`, `Pick route ${idx + 1}`))}</a>` : ''}</div>
  </section>`;
}

/** 가게 공유: 기기 공유창, 없으면 글을 복사해 알린다. */
export async function sharePlace(s) {
  if (!s) return;
  const it = s.item && isNum(s.item.package) ? s.item : null;
  const text = [stopName(s), placeKind(s), s.arrive ? tt(`${hm(s.arrive)} 도착`, `arrive ${hm(s.arrive)}`) : '', it ? tt(`1인 ${won(it.package)}`, won(it.package)) : ''].filter(Boolean).join(' · ');
  const url = isNum(s.lat) && isNum(s.lng) ? `https://map.kakao.com/link/map/${encodeURIComponent(stopName(s))},${s.lat},${s.lng}` : location.href;
  try {
    if (navigator.share) { await navigator.share({ title: stopName(s), text, url }); return; }
    await navigator.clipboard.writeText(`${text}
${url}`);
    toast(tt('가게 정보를 복사했어요', 'Copied'));
  } catch (err) { if (!err || err.name !== 'AbortError') toast(tt('공유하지 못했어요', 'Could not share')); }
}

/** 이미 그린 시트(root 안)에 닫기·다음 가게·공유 단추를 잇는다. */
export function bindPlaceSheet(root, s, { onClose, onNext } = {}) {
  root.querySelector('[data-role="place-x"]')?.addEventListener('click', () => { if (onClose) onClose(); });
  root.querySelectorAll('[data-role="place-next"]').forEach((b) => b.addEventListener('click', () => { if (onNext) onNext(); }));
  root.querySelector('[data-role="place-share"]')?.addEventListener('click', () => sharePlace(s));
}

/** anchor 안에 가게 시트를 열고 단추를 잇는다. 닫으면 anchor 를 비운다. */
export function openPlaceSheet(stop, { anchor, pkg, idx = 0, party = 1, pick = true, onClose, onNext } = {}) {
  if (!anchor || !stop) return null;
  anchor.innerHTML = placeSheetHTML(pkg || { stops: [stop], legs: [] }, stop, idx, party, { pick });
  const close = () => { anchor.innerHTML = ''; if (onClose) onClose(); };
  bindPlaceSheet(anchor, stop, { onClose: close, onNext });
  return { close, el: anchor.firstElementChild };
}

/** 예약(b)의 가게를 가게 시트가 읽는 모양으로(내 예약 이동 화면·일정 화면 공용, 12-19). */
// 예약 스냅숏 가게(index·eta·category)를 가게 시트가 읽는 모양(order·arrive·biz·legs)으로 바꾼다(12-19: 이름만 나오던 것)
export function bookingSheetPkg(b) {
  const list = ((b.package && b.package.stops) || []).filter((x) => typeof x.lat === 'number' && typeof x.lng === 'number');
  // 이 기기에 원래 코스(계획 때 받은 패키지)가 남아 있으면 가격(item)·카카오맵 리뷰·혼잡·머묾을 그대로 가져온다(예약 스냅숏엔 없다)
  const full = (b.package && b.package.package_id && findPackage(b.package.package_id)) || null;
  const fullStops = (full && full.stops) || [];
  const near = (x, y) => typeof y.lat === 'number' && Math.abs(y.lat - x.lat) < 0.0003 && Math.abs(y.lng - x.lng) < 0.0003;
  const stops = list.map((x, k) => {
    const nx = list[k + 1];
    const src = fullStops.find((y) => y.kind !== 'home' && (y.name === x.name || y.name_ko === x.name || near(x, y))) || {};
    const keep = {};
    ['item', 'review_url', 'real_place', 'source_url', 'congestion', 'dwell_min', 'name_ko', 'poi_kind', 'activity'].forEach((f) => { if (src[f] != null) keep[f] = src[f]; });
    // 예약에 저장한 가격(price_list·price_pay)이 있으면 시트의 item 모양으로(원래 코스가 이 기기에 없을 때)
    if (!keep.item && Number.isFinite(x.price_pay)) keep.item = { name: typeof x.item === 'string' ? x.item : '', list: x.price_list, package: x.price_pay };
    // 리뷰 링크가 없는 예전 예약: 카카오맵에서 가게 이름으로 찾는 링크
    if (!keep.review_url && !x.review_url && !keep.real_place && x.name) keep.review_url = `https://map.kakao.com/link/search/${encodeURIComponent(x.name)}`;
    const out = { ...x, ...keep, kind: x.kind || 'alley', order: k + 1, biz: x.biz || x.category || '', arrive: x.arrive || x.eta || null };
    if (nx && x.eta && nx.eta) {
      const km = Math.hypot(nx.lat - x.lat, (nx.lng - x.lng) * Math.cos((x.lat * Math.PI) / 180)) * 111.2 * 1.3;
      const walk = Math.max(1, Math.round((km / 4.5) * 60));
      const gap = (new Date(nx.eta).getTime() - new Date(x.eta).getTime()) / 60000 - walk;
      if (gap > 0 && out.dwell_min == null) out.dwell_min = Math.round(gap);
    }
    return out;
  });
  const legs = stops.slice(1).map((y, k) => {
    const x = stops[k];
    const km = Math.hypot(y.lat - x.lat, (y.lng - x.lng) * Math.cos((x.lat * Math.PI) / 180)) * 111.2 * 1.3;
    return { from: x.order, to: y.order, mode: 'walk', minutes: Math.max(1, Math.round((km / 4.5) * 60)), distance_km: Math.round(km * 100) / 100 };
  });
  return { ...b.package, stops, legs };
}
