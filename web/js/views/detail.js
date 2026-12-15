// 패키지 상세: summary header (title, time, price) -> route map -> steps (1차 · 2차 · 귀가) -> the way home
// (last-train plan, shared ride, inline gender choice) -> folded details (price breakdown with who funds it
// and the off-peak reward, crowd spreading, reasons, data) -> sticky "이 패키지로 예약하기" -> confirm sheet.
import { t, tt, getLang } from '../i18n.js';
import { api, MOCK } from '../api.js';
import { getState, setState, findPackage } from '../state.js';
import { esc, won, wonHTML, hm, dateLabel, mins, km, pct, people } from '../format.js';
import { congestionPill, tag, emptyBlock, errorBlock, skeleton, toast, ICON, MODE_ICON, modeLabel, legLabel, kindLabel, tipHTML, homePlan, homePlanHTML, spanText, homeArrivalText, soldOutHTML, seatsLeftText, openSheet, closeSheet } from '../ui.js';
import { receiptHTML, fundBarHTML, offPeak, OFFPEAK_TIP, offPeakNone, OFFPEAK_NONE } from '../price.js';
import { createMap, drawPackage, modeLegend, fit } from '../map.js';
import { lanesHTML } from '../lanes.js';
import { genderAskHTML, replanWithGender, shortTitle, pkgTag } from './packages.js';

const SAMPLE_TEXT = '12월 12일 잠실 콘서트 끝나고 둘이서 3시간, 1인 5만원, 마곡 귀가';

async function getPackage(id) {
  let pkg = findPackage(id);
  if (pkg || !MOCK) return pkg;
  const req = await api.post('/api/parse', { text: SAMPLE_TEXT });
  const res = await api.post('/api/plan', req);
  setState({ request: res.request, packages: res.packages, text: SAMPLE_TEXT });
  pkg = findPackage(id) || (res.packages || [])[0] || null;
  return pkg;
}

const ordinal = (i) => (getLang() === 'en' ? `${i}${['th', 'st', 'nd', 'rd'][i] || 'th'}` : `${i}차`);

export function timelineHTML(pkg, alleyByCode) {
  const en = getLang() === 'en';
  const legsFrom = new Map((pkg.legs || []).map((l) => [l.from, l]));
  let round = 0;
  return (pkg.stops || []).map((s) => {
    const a = s.kind === 'alley' && alleyByCode ? alleyByCode.get(String(s.alley_code || s.ref)) : null;
    const potential = typeof s.potential === 'number' && s.potential > 0 ? s.potential : (a && typeof a.potential === 'number' ? a.potential : null);
    const item = s.item;
    const leg = legsFrom.get(s.order);
    const time = s.kind === 'home' ? hm(s.arrive) : (s.order === 1 ? hm(s.depart) : hm(s.arrive));
    const step = s.kind === 'home' ? tt('귀가', 'Home') : ordinal(++round);
    const seats = s.kind === 'alley' ? seatsLeftText(pkg, s) : '';
    const stopRow = `<li class="tl-stop k-${esc(s.kind)}">
      <span class="tl-time num">${esc(time)}${s.kind !== 'home' && s.order !== 1 ? `<small>~${esc(hm(s.depart))}</small>` : ''}</span>
      <span class="tl-node" aria-hidden="true">${s.kind === 'home' ? '' : esc(s.order)}</span>
      <div class="tl-body">
        <p class="tl-step">${esc(step)} · ${esc(kindLabel(s.kind))}${s.alley_name ? ` · ${esc(s.alley_name)}${s.alley_type ? ` ${esc(s.alley_type)}` : ''}` : ''}</p>
        <p class="tl-name">${esc(s.name)}</p>
        ${s.congestion || potential != null || seats ? `<p class="tl-meta">${congestionPill(s.congestion)}${potential != null ? `<span class="pill pill-pot">${esc(tt('야간 잠재력', 'Night potential'))} <b class="num">${Math.round(potential)}</b></span>` : ''}${seats ? `<span class="seats num">${esc(seats)}</span>` : ''}</p>` : ''}
        ${item ? `<p class="tl-item"><span>${esc(item.name)}</span>${item.list ? `<s class="num">${esc(won(item.list))}</s>` : ''}<b class="num">${item.package ? esc(won(item.package)) : (en ? 'included' : '포함')}</b>${item.funded_by ? `<span class="who">${esc(item.funded_by)}</span>` : ''}</p>` : ''}
      </div></li>`;
    const bikeNote = leg && leg.mode === 'bike' && leg.bike_from ? tt(`${leg.bike_from} 대여소 → ${leg.bike_to}`, `dock ${leg.bike_from} → ${leg.bike_to}`) : '';
    const legRow = leg ? `<li class="tl-leg m-${esc(leg.mode)}"><span class="tl-time"></span><span class="tl-bar" aria-hidden="true"></span>
      <p class="tl-legtxt">${MODE_ICON[leg.mode] || ''}<b>${esc(legLabel(leg.mode))}</b> <span class="num">${esc(mins(leg.minutes))} · ${esc(km(leg.distance_km))}</span>${bikeNote ? `<span>${esc(bikeNote)}</span>` : ''}</p></li>` : '';
    return stopRow + legRow;
  }).join('');
}

export function rideHTML(pkg) {
  const r = pkg.ride_home;
  const en = getLang() === 'en';
  const plan = homePlanHTML(pkg);
  if (!r) {
    const last = (pkg.legs || [])[pkg.legs.length - 1];
    if (plan) return plan;
    return `<p>${esc(tt('이 패키지는 동승 택시 없이 귀가해요.', 'This package goes home without a shared taxi.'))}${last ? ` ${esc(legLabel(last.mode))} ${esc(mins(last.minutes))}` : ''}</p>`;
  }
  const lt = r.last_train;
  const lastTrain = lt && lt.time ? `<p class="ride-alt">${ICON.train}<span>${esc(tt(`놓쳐도 대안이 있어요. ${lt.station}역 막차 ${lt.time}${lt.walk_min != null ? `, 모이는 곳에서 걸어서 ${Math.round(lt.walk_min)}분` : ''}`, `Fallback: last train from ${lt.station} at ${lt.time}${lt.walk_min != null ? ` (${Math.round(lt.walk_min)} min walk)` : ''}`))}</span></p>` : '';
  const hp = pkg.home_plan || r.home_plan || null;
  if (hp && hp.mode === 'subway') {
    // unmatched or not worth sharing: home by the last train; the taxi is shown only as a reference
    const taxiRef = r.taxi_solo_won ?? r.fare_solo;
    const subLine = ((pkg.price && pkg.price.breakdown) || []).find((x) => /귀가 지하철|subway home/i.test(x.name || ''));
    return `${plan}
      <dl class="ride-figs">
        <div><dt>${esc(tt('귀가 지하철', 'Subway home'))}</dt><dd class="num">${wonHTML(subLine ? subLine.package : null)}</dd></div>
        <div><dt>${esc(tt('역으로 출발', 'Leave for the station'))}</dt><dd class="num">${esc(hm(hp.leave_by))}</dd></div>
        <div><dt>${esc(tt('택시라면', 'By taxi'))}</dt><dd class="num">${wonHTML(taxiRef)}</dd></div>
      </dl>${r.needs_gender && !r.matched ? genderAskHTML('ride-g') : ''}`;
  }
  if (r.needs_gender && !r.matched) {
    return `${plan}
      <dl class="ride-figs">
        <div><dt>${esc(tt('지금 요금', 'Now'))}</dt><dd class="num">${wonHTML(r.fare_each ?? r.fare_solo ?? r.taxi_solo_won)}</dd></div>
        <div><dt>${esc(t('detail.depart'))}</dt><dd class="num">${esc(hm(r.depart))}</dd></div>
        <div><dt>${esc(t('detail.meetAt'))}</dt><dd class="txt">${esc(r.end_alley || '—')}</dd></div>
      </dl>${genderAskHTML('ride-g')}${lastTrain}`;
  }
  const shared = r.matched && r.group_size > 1;
  const saved = typeof r.fare_solo === 'number' && typeof r.fare_each === 'number' ? r.fare_solo - r.fare_each : 0;
  const party = (getState().request && getState().request.party_size) || 1;
  const others = Math.max(0, (r.group_size || 1) - party);
  return `${plan}<div class="ride">
    <div class="ride-people" role="img" aria-label="${esc(en ? `${r.group_size} people: your party of ${party} and ${others} others` : `${r.group_size}명: 내 일행 ${party}명과 다른 구매자 ${others}명`)}">
      ${Array.from({ length: party }, (_, i) => `<span class="person me">${i === 0 ? esc(t('detail.me')) : esc(tt('일행', '+1'))}</span>`).join('')}
      ${Array.from({ length: others }, (_, i) => `<span class="person">${String.fromCharCode(65 + i)}</span>`).join('')}
    </div>
    <p class="ride-what">${esc([r.gender_rule || r.vehicle, r.direction ? tt(`${r.direction} 방향`, `heading ${r.direction}`) : null].filter(Boolean).join(' · '))}</p>
    <p class="ride-when"><b class="num">${esc(hm(r.depart))}</b> ${esc(tt(`${r.end_alley || ''}에서 함께 출발`, `leave together from ${r.end_alley || ''}`))}${r.minutes ? ` · ${esc(tt(`약 ${Math.round(r.minutes)}분`, `about ${Math.round(r.minutes)} min`))}` : ''}</p>
    </div>
    <dl class="ride-figs">
      <div><dt>${esc(t('pkg.solo'))}</dt><dd class="num">${typeof r.fare_solo === 'number' ? `<s>${esc(won(r.fare_solo))}</s>` : '<span class="dash">—</span>'}</dd></div>
      <div><dt>${esc(shared ? tt('동승 1인', 'Shared, each') : tt('일행끼리 1인', 'Your party, each'))}</dt><dd class="num accent">${wonHTML(r.fare_each)}</dd></div>
      <div><dt>${esc(tt('아끼는 돈', 'You save'))}</dt><dd class="num">${saved > 0 ? `${wonHTML(saved)} <small>${esc(pct(r.saving_rate ?? saved / r.fare_solo))}</small>` : '<span class="dash">—</span>'}</dd></div>
    </dl>
    ${lastTrain}
    <p class="note">${esc(tt('같은 성별·실명 인증 동승이 기본이고, 목적지는 서로 공개돼요. 그룹이 깨지면 막차·심야버스·따릉이 대안을 안내해요.', 'Same-gender, ID-verified sharing by default; destinations are shown to each other. If the group falls apart we suggest the last train, night bus or a bike.'))}${r.driver_premium ? ` ${esc(tt(`요금은 합승 미터요금에 기사 몫 ${Math.round(r.driver_premium * 100)}%를 얹어 거리 비례로 나눈 추정이에요. 심야할증을 반영했어요.`, `The fare is an estimate: the shared meter fare plus a ${Math.round(r.driver_premium * 100)}% driver share, split by distance, late-night surcharge included.`))}` : ''}</p>`;
}

function offPeakHTML(pkg) {
  const o = offPeak(pkg);
  if (!o && offPeakNone(pkg)) return `<div class="offpeak none"><p class="op-h"><span>${esc(tt('분산 보상', 'Off-peak reward'))}</span><b class="num">${esc(tt('없음', 'None'))}</b></p><p class="op-sub">${esc(getLang() === 'en' ? OFFPEAK_NONE.en : OFFPEAK_NONE.ko)}</p></div>`;
  if (!o) return '';
  const en = getLang() === 'en';
  const extra = o.relief ? tt(` 이 동선이 줄인 혼잡 비용 추정 ${won(o.relief)} 중 ${Math.round((o.rate || 0.5) * 100)}%를 최대 ${won(o.cap || 5000)}까지 돌려드려요.`, ` Estimated crowding cost avoided: ${won(o.relief)}; ${Math.round((o.rate || 0.5) * 100)}% comes back, up to ${won(o.cap || 5000)}.`) : '';
  return `<div class="offpeak">
    <p class="op-h"><span>${esc(tt('분산 보상', 'Off-peak reward'))}${tipHTML((en ? OFFPEAK_TIP.en : OFFPEAK_TIP.ko) + extra, tt('분산 보상 설명', 'About the off-peak reward'))}</span><b class="num">−${esc(won(o.amount))}</b></p>
    <p class="op-sub">${esc(tt('붐비는 시간을 피해 준 만큼 돌려받는 보상이에요.', 'Paid back for keeping out of the crowded hour.'))}</p>
  </div>`;
}

function foldHTML(id, title, sub, body) {
  return `<details class="fold" data-fold="${id}"><summary><span class="row-text"><span class="row-title">${esc(title)}</span>${sub ? `<span class="row-sub">${sub}</span>` : ''}</span>${ICON.chevD}</summary><div class="fold-body">${body}</div></details>`;
}

export async function render(root, { params }) {
  const id = decodeURIComponent(params[0] || '');
  const en = getLang() === 'en';
  const back = `<a class="back" href="#/packages">${ICON.chevL}<span>${esc(tt('패키지', 'Packages'))}</span></a>`;
  root.innerHTML = `${back}<div class="card">${skeleton('list', 5)}</div>`;
  let pkg;
  try { pkg = await getPackage(id); } catch (err) { errorBlock(root, err, () => render(root, { params })); return; }
  if (!pkg) {
    root.innerHTML = `${back}<header class="page-head"><div><h1>${esc(t('detail.notFound'))}</h1></div></header><div data-role="e"></div>`;
    emptyBlock(root.querySelector('[data-role="e"]'), t('pkg.empty'), `<a class="btn btn-primary btn-cta" href="#/start">${esc(t('pkg.goStart'))}</a>`);
    return;
  }
  const stops = pkg.stops || [];
  const first = stops[0];
  const modes = (pkg.legs || []).map((l) => l.mode);
  const hasFarHome = stops.some((s) => s.kind === 'home');
  const why = pkg.dispersion ? (getLang() === 'en' ? (pkg.dispersion.why_en || pkg.dispersion.why) : pkg.dispersion.why) : '';
  const all = getState().packages || [];
  const tg = pkgTag(pkg, all.some((p) => p.id === pkg.id) ? all : [pkg]);
  const price = pkg.price || {};
  const saving = Number(price.saving) || 0;
  const r = pkg.ride_home;
  const rideTitle = homePlan(pkg) && !(r && r.matched && r.group_size > 1) ? tt('귀가', 'Getting home') : t('detail.ride');
  const disc = ((price.breakdown || []).reduce((s, x) => s + Math.max(0, (Number(x.list) || 0) - (Number(x.package) || 0)), 0));
  const priceHTML = (cls) => `<div class="price ${cls}">
        <p class="price-row"><span class="price-now num">${wonHTML(price.package_total)}</span><span class="price-list num"><span class="sr-only">${esc(t('pkg.list'))} </span><s>${esc(won(price.list_total))}</s></span></p>
        ${saving > 0 ? `<p class="price-save num">${esc(tt(`${won(saving)} 아껴요`, `${won(saving)} less`))}<span class="rate">${esc(pct(price.saving_rate))}</span></p>` : ''}
        <p class="price-per">${esc(tt('1인 · 예시 가격', 'Per person · example price'))}</p>
      </div>`;

  root.innerHTML = `
    ${back}
    <header class="d-head">
      <div class="d-head-l">
        <p class="d-kicker">${tg ? `<span class="pc-tag${tg.top ? ' top' : ''}">${esc(tg.label)}</span>` : ''}<span>${esc(modeLabel(pkg.mode))}</span></p>
        <h1>${esc(shortTitle(pkg))}</h1>
        <p class="d-when num">${first ? `${esc(dateLabel(first.depart || first.arrive))} ${esc(spanText(pkg))}${homeArrivalText(pkg) ? ` · ${esc(homeArrivalText(pkg))}` : ''}` : ''}</p>
      </div>
      ${priceHTML('d-price d-price-m')}
    </header>
    ${soldOutHTML(pkg)}
    <div class="detail-grid">
      <div class="d-main">
        <section class="card map-card" aria-labelledby="map-h">
          <div class="card-head"><h2 id="map-h" class="h-s">${esc(t('detail.map'))}</h2>
            ${hasFarHome ? `<button type="button" class="btn btn-sm btn-secondary" data-role="zoom" aria-pressed="false">${esc(t('detail.showAll'))}</button>` : ''}</div>
          <div class="map" data-role="map" aria-describedby="map-alt"></div>
          <p class="sr-only" id="map-alt">${esc(tt('지도에 그린 동선은 아래 동선 목록에 같은 순서와 번호로 적혀 있어요. 지도는 방향키로 움직이고 +, - 키로 확대해요.', 'The route on the map is listed below with the same numbers. Use arrow keys to pan and + / - to zoom.'))}</p>
          <div class="map-foot"><div data-role="legend">${modeLegend(modes)}</div><span data-role="route-status"></span></div>
        </section>
      </div>
      <div class="d-side">
        <section class="card d-price-card" aria-label="${esc(tt('1인 가격', 'Price per person'))}">
          ${priceHTML('d-price')}
          <button type="button" class="btn btn-primary btn-cta btn-block d-buy" data-role="buy" aria-haspopup="dialog">${esc(t('detail.buy'))}</button>
        </section>
        <section class="card" aria-labelledby="tl-h">
          <div class="card-head"><h2 id="tl-h">${esc(tt('동선', 'Route'))}</h2>${tag('forecast')}</div>
          <ol class="timeline" data-role="tl">${timelineHTML(pkg, null)}</ol>
        </section>
        <section class="card ride-card" aria-labelledby="ride-h">
          <div class="card-head"><h2 id="ride-h">${esc(rideTitle)}</h2>${r ? tag('assumed') : ''}</div>
          <div data-role="ride">${rideHTML(pkg)}</div>
        </section>
        <div class="card folds-card">
          ${foldHTML('price', t('detail.price'), esc(tt(`따로 사면 ${won(price.list_total)} · 할인 ${won(disc)}`, `Separately ${won(price.list_total)} · ${won(disc)} off`)),
            `${receiptHTML(price)}${fundBarHTML(price)}${offPeakHTML(pkg)}<p class="caption">${esc(tt('가격·할인율은 설명용 예시예요.', 'Prices and discount rates are examples.'))}</p>`)}
          ${pkg.dispersion ? foldHTML('lanes', t('detail.dispersion'), esc(tt('같은 패키지 구매자와 시간과 순서를 나눠요', 'Buyers of this package split times and order')),
            `<p class="finding">${esc(tt('중간은 흩어지고, 끝은 모여요.', 'The middle spreads out, the end comes together.'))}</p><div data-role="lanes"></div>${why ? `<p class="why">${esc(why)}</p>` : ''}`) : ''}
          ${(pkg.explain || []).length ? foldHTML('why', t('detail.explain'), esc(tt(`근거 ${pkg.explain.length}가지`, `${pkg.explain.length} reasons`)),
            `<ul class="explain">${pkg.explain.map((x) => `<li><span>${esc(x)}</span></li>`).join('')}</ul>${(pkg.assumptions || []).length ? `<p class="caption">${esc(pkg.assumptions.join(' · '))}</p>` : ''}`) : ''}
          ${foldHTML('src', t('detail.sources'), esc(tt(`데이터셋 ${(pkg.data_sources || []).length}종`, `${(pkg.data_sources || []).length} datasets`)),
            `<ul class="ds-list" data-role="src">${(pkg.data_sources || []).map((d) => `<li><a class="ds-id" href="#/sources">${esc(d)}</a></li>`).join('') || '<li class="dash">—</li>'}</ul>`)}
        </div>
      </div>
    </div>
    <div class="buybar" data-role="buybar">
      <button type="button" class="btn btn-primary btn-cta" data-role="buy" aria-haspopup="dialog">${esc(t('detail.buy'))}</button>
    </div>`;
  document.body.classList.add('has-buybar');

  // crowd spreading lanes: drawn when the fold first opens (sized to its width so labels stay legible)
  const lanesFold = root.querySelector('[data-fold="lanes"]');
  let ro = null;
  if (lanesFold) {
    const lanesEl = lanesFold.querySelector('[data-role="lanes"]');
    const drawLanes = () => { lanesEl.innerHTML = lanesHTML(pkg, lanesEl.clientWidth || 320); };
    lanesFold.addEventListener('toggle', () => {
      if (!lanesFold.open) return;
      drawLanes();
      if (!ro && 'ResizeObserver' in window) {
        let lastW = lanesEl.clientWidth;
        ro = new ResizeObserver(() => { if (Math.abs(lanesEl.clientWidth - lastW) > 16) { lastW = lanesEl.clientWidth; drawLanes(); } });
        ro.observe(lanesEl);
      }
    });
  }

  // booking: a confirmation sheet (prototype, no payment)
  const openConfirm = () => {
    const party = (getState().request && getState().request.party_size) || 1;
    const h = homePlan(pkg);
    const dlg = openSheet({
      title: t('detail.confirm'),
      body: `<dl class="confirm">
          <div><dt>${esc(tt('패키지', 'Package'))}</dt><dd>${esc(shortTitle(pkg))}</dd></div>
          <div><dt>${esc(tt('일시', 'When'))}</dt><dd class="num">${first ? `${esc(dateLabel(first.depart || first.arrive))} ${esc(spanText(pkg))}` : '—'}</dd></div>
          <div><dt>${esc(tt('인원', 'People'))}</dt><dd class="num">${esc(people(party))}</dd></div>
          ${h ? `<div><dt>${esc(tt('귀가', 'Home'))}</dt><dd>${esc(h.v)}</dd></div>` : ''}
          <div class="total"><dt>${esc(tt('합계', 'Total'))}</dt><dd class="num">${wonHTML((price.package_total || 0) * party)}</dd></div>
        </dl>
        <p class="caption">${esc(tt(`1인 ${won(price.package_total)} × ${party}명, 예시 가격이에요. 시제품이라 결제와 택시 호출은 일어나지 않아요.`, `${won(price.package_total)} × ${party}, example prices. This is a prototype: nothing is charged and no taxi is called.`))}</p>`,
      foot: `<button type="button" class="btn btn-secondary" data-close>${esc(t('common.cancel'))}</button><button type="button" class="btn btn-primary" data-role="book">${esc(t('detail.book'))}</button>`,
    });
    dlg.querySelector('[data-role="book"]').addEventListener('click', () => { closeSheet(); toast(t('detail.buyMock')); });
  };
  root.querySelectorAll('[data-role="buy"]').forEach((b) => b.addEventListener('click', openConfirm));

  // inline gender choice: re-plan, then reopen the package with the same theme
  root.querySelectorAll('[data-gender]').forEach((b) => b.addEventListener('click', async () => {
    const box = b.closest('.ask-gender');
    box.querySelectorAll('button').forEach((x) => { x.disabled = true; });
    b.classList.add('is-busy');
    try {
      const pkgs = await replanWithGender(b.dataset.gender);
      const next = pkgs.find((p) => p.theme && p.theme === pkg.theme) || pkgs[0];
      if (!next) throw new Error(tt('다시 계산한 패키지가 없어요.', 'No package came back.'));
      const rr = next.ride_home;
      toast(rr && rr.matched && rr.group_size > 1
        ? tt(`같은 방향 ${rr.group_size}인 그룹을 찾았어요. 귀가 1인 ${won(rr.fare_each)}.`, `Found a ${rr.group_size}-person group: ${won(rr.fare_each)} each home.`)
        : tt('같은 방향 그룹을 아직 못 찾았어요.', 'No group found yet.'));
      if (next.id === pkg.id) render(root, { params }); else location.replace(`#/package/${encodeURIComponent(next.id)}`);
    } catch (err) {
      errorBlock(box, err, () => render(root, { params }));
    }
  }));

  // map
  const mapEl = root.querySelector('[data-role="map"]');
  const status = root.querySelector('[data-role="route-status"]');
  const map = createMap(mapEl, { center: first ? [first.lat, first.lng] : undefined, zoom: 14 });
  if (map) {
    const { localBounds, allBounds, routed } = drawPackage(map, pkg);
    fit(map, localBounds);
    routed.then(({ real, straight }) => {
      if (!status.isConnected) return;
      status.innerHTML = real > 0 && !straight ? `<span class="tag tag-live">${esc(tt('실제 길 경로', 'Real street paths'))}</span>` : tag('approx');
      if (straight) root.querySelector('[data-role="legend"]').innerHTML = modeLegend(modes, { approx: true });
    });
    const zb = root.querySelector('[data-role="zoom"]');
    if (zb) {
      zb.addEventListener('click', () => {
        const on = zb.getAttribute('aria-pressed') !== 'true';
        zb.setAttribute('aria-pressed', String(on));
        zb.textContent = on ? t('detail.showLocal') : t('detail.showAll');
        fit(map, on ? allBounds : localBounds);
      });
    }
  }

  // enrich: dataset names next to the IDs (non-blocking, cached)
  api.get('/api/sources').then((src) => {
    const names = datasetNames(src);
    const el = root.querySelector('[data-role="src"]');
    if (el && (pkg.data_sources || []).length) {
      el.innerHTML = pkg.data_sources.map((d) => `<li><a class="ds-id" href="#/sources">${esc(d)}</a><span>${esc(names.get(d) || '')}</span></li>`).join('');
    }
  }).catch(() => {});

  return () => {
    document.body.classList.remove('has-buybar');
    closeSheet();
    if (ro) ro.disconnect();
    if (map) map.remove();
  };
}

/** id -> dataset name, from /api/sources in either list or {sources:[...]} form. */
export function datasetNames(src) {
  const files = Array.isArray(src) ? src : (src && (src.sources || src.files)) || [];
  const m = new Map();
  for (const f of files) for (const d of f.datasets || []) if (d.id && d.name) m.set(d.id, d.name);
  return m;
}
