// 패키지 상세 (A안): the route on a real map up top; the sheet: title, big price, time bar -> steps (1차 · 2차 · 귀가) -> the way home
// (last-train plan, shared ride, inline gender choice) -> folded details (price breakdown with who funds it
// and the off-peak reward, crowd spreading, reasons, data) -> sticky "N명 X원 예약하기" -> booking (views/book.js).
import { homeModesHTML, bindHomeModes, homePickOf, homePlanOf } from '../home-modes.js';
import { homeRoute, stepItems } from '../move-transit.js';
import { withHomePick, homeChoiceOf } from '../course-b.js';
import { extMapsHTML, estimateNote } from '../ext-maps.js';
import { t, tt, getLang } from '../i18n.js';
import { withTier } from '../tier-word.js';
import { withFaces, faceSelectHTML, setFace, LINE as VOUCHER_LINE } from '../voucher.js';
import { api, MOCK } from '../api.js';
import { getState, setState, findPackage } from '../state.js';
import { esc, won, wonHTML, hm, dateLabel, mins, km, pct, people, matchChance, fmtDur, priceHTML, bikeDockText } from '../format.js';
import { levelFromIndex, levelLabel, tag, emptyBlock, errorBlock, skeleton, toast, ICON, MODE_ICON, legLabel, tipHTML, homePlan, homePlanHTML, spanText, soldOutHTML, seatsLeftText, closeSheet } from '../ui.js';
import { receiptHTML, fundBarHTML, offPeak, OFFPEAK_TIP, offPeakNone, OFFPEAK_NONE, funderText, tierLineHTML } from '../price.js';
import { stageMap, chip, frame } from '../stage.js';
import { drawPackage } from '../map.js';
import { upgradeHome } from '../home-upgrade.js';
import { lanesHTML } from '../lanes.js';
import { genderAskHTML, replanWithGender, shortTitle, rawTitle, timeBarHTML } from './packages.js';
import { courseName } from '../course-name.js';
import { recordView } from '../recent.js';
import { ACT_KO, actWord } from '../activity-kinds.js';
import { reviseSlotHTML, bindRevise, queueFlash, disposeRevise } from '../revise.js';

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

const KIND_KO = { dessert: '디저트', cafe: '카페', bar: '주점', pub: '주점', restaurant: '식당', food: '식당', bakery: '빵집', izakaya: '주점', ...ACT_KO };
const BRANCH = /\s+\S*(?:점|지점)$/;

/** "에그마카슈 대학로점" -> "에그마카슈": a branch suffix after a space is noise in a title. */
const bareName = (n) => { const x = String(n || '').trim(); const y = x.replace(BRANCH, ''); return y && y !== x && !/^\d/.test(y) ? y : x; };

/** { name: "하이제씨 → 캔툰 → 하이디라오", where: "대학로스타릿홀 근처" } — the long "장소 근처: A → B → C" title split in two plain lines. */
export function detailTitle(pkg) {
  const full = rawTitle(pkg);
  const own = courseName(pkg); // 패키지 이름이 있으면 제목은 이름만(가게는 아래 동선 목록에 있다)
  if (!full.includes('→')) return { name: own || full, where: '' };
  const m = full.match(/^(.{1,40}?)\s*:\s*(.+)$/);
  const where = m ? m[1] : '';
  const names = (m ? m[2] : full).split(/\s*→\s*/).map(bareName).filter(Boolean);
  return { name: own || names.join(' → '), where };
}

/** What kind of place and how long you stay ("디저트 · 35분 머묾"). */
function kindLine(s, step) {
  if (s.kind === 'home') return tt('귀가 도착', 'Arrive home');
  if (s.kind === 'anchor' || s.order === 1) return tt('출발', 'Start');
  const kind = getLang() === 'en' ? '' : withTier(s, actWord(s) || KIND_KO[s.poi_kind] || s.biz || '');   // 숨은 핫플 · 노래방(#651)
  const dwell = Number(s.dwell_min) || Math.round((new Date(s.depart) - new Date(s.arrive)) / 60000) || 0;
  return [kind, dwell > 0 ? tt(`${fmtDur(Math.round(dwell))} 머묾`, `${fmtDur(Math.round(dwell))} stay`) : ''].filter(Boolean).join(' · ');
}

const rowHTML = (icon, label, value) => `<div class="tl-row"><dt>${icon}<span>${esc(label)}</span></dt><dd class="num">${value}</dd></div>`;

/** Detail rows of one stop: icon, name, value on the right. Only what helps a decision (crowd, one-person price, seats, night hours). */
function stopRows(pkg, s) {
  const rows = [];
  const level = s.congestion ? (s.congestion.level || levelFromIndex(s.congestion.index)) : null;
  if (level) rows.push(rowHTML(ICON.group, tt('혼잡', 'Crowd'), esc(levelLabel(level))));
  const it = s.item;
  if (it) {
    const price = it.package ? priceHTML({ list: it.list, pay: it.package, off: false }) : `<b>${esc(tt('포함', 'included'))}</b>`;
    const pick = it.voucher ? faceSelectHTML(s) : '';   // 금액권(#698): 액면을 여기서 고른다
    rows.push(pick ? `<div class="tl-row is-vc"><dt>${ICON.coin}${pick}</dt><dd class="num">${price}</dd></div>` : rowHTML(ICON.coin, `${it.name}`, price));
  }
  const seats = s.kind === 'alley' ? seatsLeftText(pkg, s) : '';
  if (seats) rows.push(rowHTML(ICON.ticket, tt('남은 자리', 'Seats'), esc(seats.replace(/^남은 자리\s*/, '').replace(/ seats left$/, ''))));
  const r = s.real_place;
  if (r && r.source === 'license') rows.push(rowHTML(ICON.clock, tt('밤 영업', 'Open at night'), esc(tt('확인 필요', 'Check first'))));
  return rows.length ? `<dl class="tl-rows">${rows.join('')}</dl>` : '';
}

/** 영수증 아래 한 줄(#698): 금액권이 있을 때만. */
const voucherNoteHTML = (pkg) => ((pkg.stops || []).some((s) => s.item && s.item.voucher) ? `<p class="why">${esc(VOUCHER_LINE())}</p>` : '');

/** Kakao Map link of a real shop: a quiet text link. */
function placeLinkHTML(s) {
  const r = s.real_place;
  const url = r && typeof r.place_url === 'string' && /^https?:\/\//.test(r.place_url) ? r.place_url : '';
  return url ? `<a class="tl-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(tt('카카오맵에서 보기', 'Open in Kakao Map'))}${ICON.chevR}</a>` : '';
}

/** Disclosure under the route when real shops are named (the shops are not partners). */
export function realNoteHTML(pkg) {
  const vc = (pkg.stops || []).some((s) => s.item && s.item.voucher)
    ? `<p class="tl-note">${esc(VOUCHER_LINE())}</p>` : '';
  return vc + ((pkg.stops || []).some((s) => s.real_place && s.real_place.name)
    ? `<p class="tl-note">${esc(tt('가게 정보는 공개 자료 기준이에요. 제휴 매장이 아니에요.', 'Shop details come from public data. These shops are not partners.'))}</p>` : '');
}

/**
 * 고른 귀가(home_choice)가 택시·자차면 집으로 가는 마지막 구간을 그 수단으로 바꾼 사본. 이미 받은 값만 쓴다(새 길찾기 없음).
 * 길 좌표(고른 선택지의 path)가 있으면 그 길, 없으면 선 없이 집 핀만(map: true 일 때 그 구간을 뺀다). 지도에는 귀가 대중교통 구간도 그리지 않는다.
 */
export function withHomeLeg(pkg, { map = false } = {}) {
  const ch = pkg && pkg.home_choice;
  if (!ch || ch.mode === 'transit') return pkg;
  const hc = homeChoiceOf(pkg);
  const home = (pkg.stops || []).find((s) => s.kind === 'home');
  if (!hc || hc.mode === 'transit' || !home) return pkg;
  const path = hc.path;
  const legs = [];
  (pkg.legs || []).forEach((l) => {
    if (l.to !== home.order) { legs.push(l); return; }
    if (map && !path) return;
    legs.push({ from: l.from, to: l.to, mode: hc.mode, minutes: hc.minutes != null ? hc.minutes : l.minutes,
      distance_km: hc.km, ...(path ? { line: path, line_approx: false } : {}) });
  });
  const out = { ...pkg, legs };
  if (map) { out.home_plan = null; if (pkg.ride_home) out.ride_home = { ...pkg.ride_home, home_plan: null }; }
  return out;
}

export function timelineHTML(pkg) {
  pkg = withHomeLeg(pkg);
  const legsFrom = new Map((pkg.legs || []).map((l) => [l.from, l]));
  return (pkg.stops || []).map((s) => {
    const leg = legsFrom.get(s.order);
    const time = s.kind === 'home' ? hm(s.arrive) : (s.order === 1 ? hm(s.depart) : hm(s.arrive));
    const name = s.kind === 'home' ? tt('집', 'Home') : (s.name || '');
    const kind = kindLine(s);
    const stopRow = `<li class="tl-stop k-${esc(s.kind)}${leg ? ` nx-${esc(leg.mode)}` : ''}" data-order="${esc(s.order)}">
      <span class="tl-time num">${esc(time)}</span>
      <span class="tl-node" aria-hidden="true">${s.kind === 'home' ? '' : esc(s.order)}</span>
      <div class="tl-body">
        <p class="tl-name">${esc(name)}</p>
        ${kind ? `<p class="tl-kind">${esc(kind)}</p>` : ''}
        ${stopRows(pkg, s)}
        ${placeLinkHTML(s)}
      </div></li>`;
    const bikeNote = leg && leg.mode === 'bike' && leg.bike_from ? `${bikeDockText(leg)} → ${leg.bike_to}` : '';
    const legRow = leg ? `<li class="tl-leg m-${esc(leg.mode)}"><span class="tl-time"></span><span class="tl-bar" aria-hidden="true"></span>
      <p class="tl-legtxt">${MODE_ICON[leg.mode] || (leg.mode === 'car' ? ICON.car : '')}<b>${esc(leg.mode === 'car' ? tt('자차', 'Car') : legLabel(leg.mode))}</b> <span class="num">${esc([mins(leg.minutes), leg.distance_km == null ? '' : km(leg.distance_km)].filter(Boolean).join(' · '))}</span>${bikeNote ? `<span>${esc(bikeNote)}</span>` : ''}</p></li>` : '';
    // 경로를 못 받은 버스 구간(가게 사이): 외부 지도 대중교통 길 링크(#433). 귀가 구간은 아래 "집까지 가는 방법"이 맡는다.
    const nextStop = leg ? (pkg.stops || [])[leg.to - 1] : null;
    const xm = leg && leg.mode === 'bus' && !leg.routed && Number(leg.distance_km) >= 1.5 && nextStop && nextStop.kind !== 'home' && typeof s.lat === 'number' && typeof nextStop.lat === 'number'
      ? `<li class="tl-leg tl-xm m-bus"><span class="tl-time"></span><span class="tl-bar" aria-hidden="true"></span><div>${extMapsHTML(s, nextStop, estimateNote('local'))}</div></li>` : '';
    // 귀가 대중교통: 한 줄("대중교통 30분") 대신 도보 → 9호선 → 환승 → 버스 → 도보를 같은 타임라인에 줄줄이(12-19)
    const steps = nextStop && nextStop.kind === 'home' && (!pkg.home_choice || pkg.home_choice.mode === 'transit') ? homeSteps(pkg) : '';
    return stopRow + (steps || legRow) + xm;
  }).join('');
}

function homeSteps(pkg) {
  const items = stepItems(homeRoute({ package: pkg }, homePlanOf(pkg)));
  if (!items.length) return '';
  return items.map((x) => `<li class="tl-leg tl-step m-${esc(x.kind)}" style="--c:${esc(x.color)}"><span class="tl-time"></span><span class="tl-bar" aria-hidden="true"></span>
      <p class="tl-legtxt">${x.kind === 'ride' || x.kind === 'taxi' ? '' : (MODE_ICON.walk || '')}<b>${esc(x.title)}</b> <span class="num">${esc(fmtDur(x.minutes))}${x.dist ? ` · ${esc(x.dist)}` : ''}</span>${x.sub ? ` <span class="tl-stepsub">${esc(x.sub)}</span>` : ''}</p></li>`).join('');
}

/**
 * The route on the map: numbered stops (tap one for its name and time), "출발" and "귀가" labels, and the
 * "2차 주점 21:22" labels of the stops only when every one of them finds a free side (stage.js declutter keeps
 * them off the markers and off each other, all or none).
 */
function drawDetailMap(map, layer, pkg) {
  layer.clearLayers();
  const drawn = drawPackage(map, withHomeLeg(pkg, { map: true }));
  layer.addLayer(drawn.group);
  let round = 1;
  (pkg.stops || []).forEach((s, i) => {
    let text; let tone = ''; let group = '';
    let side = i % 2 ? 'r' : 'l';
    if (i === 0) { text = tt(`${hm(s.depart || s.arrive)} 출발`, `leave ${hm(s.depart || s.arrive)}`); tone = 'ink'; side = 'b'; } else if (s.kind === 'home') {
      text = tt(`귀가 ${hm(s.arrive)}`, `home ${hm(s.arrive)}`);
    } else {
      round += 1;
      const kind = getLang() === 'en' ? '' : (actWord(s) || KIND_KO[s.poi_kind] || '');
      text = tt(`${round}차 ${kind} ${hm(s.arrive)}`.replace(/\s+/g, ' '), `#${round} ${hm(s.arrive)}`);
      tone = 'blue'; group = 'stops';
    }
    const m = chip(map, [s.lat, s.lng], text, { tone, side, group });
    if (m) { map.removeLayer(m); layer.addLayer(m); }
  });
  const b = drawn.localBounds;
  if (b && b.isValid()) frame(map, [b.getSouthWest(), b.getNorthEast()], { top: 112, under: 64, side: 64 });
}

export function rideHTML(pkg) {
  const r = pkg.ride_home;
  const en = getLang() === 'en';
  // 택시·자차를 골랐으면 막차·귀가 지하철 대신 그 수단 한 값(homeChoiceOf)으로: 수단·출발·집 도착·따로 내는 돈
  const hc = homeChoiceOf(pkg);
  if (hc && hc.mode !== 'transit') {
    const car = hc.mode === 'car';
    const what = [hc.label, hc.minutes != null ? `${hc.costApprox ? tt('약 ', 'about ') : ''}${fmtDur(hc.minutes)}` : '', hc.km != null ? km(hc.km) : ''].filter(Boolean).join(' · ');
    const cost = typeof hc.cost === 'number' && hc.cost > 0 ? `${hc.costApprox ? tt('약 ', 'about ') : ''}${won(hc.cost)} · ${tt('따로 내요', 'paid separately')}` : tt('따로 내요', 'paid separately');
    return `<dl class="ride-figs confirm">
      <div><dt>${esc(tt('수단', 'By'))}</dt><dd class="txt">${esc(what)}</dd></div>
      <div><dt>${esc(tt('출발', 'Leave'))}</dt><dd class="num">${esc(hm(hc.depart))}</dd></div>
      <div><dt>${esc(tt('집 도착', 'Home'))}</dt><dd class="num">${esc(hm(hc.arrive))}</dd></div>
      <div><dt>${esc(car ? tt('유류·통행료', 'Fuel and tolls') : tt('택시 요금', 'Taxi fare'))}</dt><dd class="txt">${esc(cost)}</dd></div>
    </dl>`;
  }
  const plan = homePlanHTML(pkg);
  if (!r) {
    const last = (pkg.legs || [])[pkg.legs.length - 1];
    if (plan) return plan;
    return last ? `<p>${esc(tt('귀가', 'Home'))} ${esc(legLabel(last.mode))} ${esc(mins(last.minutes))}</p>` : '';
  }
  const lt = r.last_train;
  const lastTrain = lt && lt.time ? `<p class="ride-alt">${ICON.train}<span>${esc(tt(`놓쳐도 대안이 있어요. ${lt.station}역 막차 ${lt.time}${lt.walk_min != null ? `, 모이는 곳에서 걸어서 ${fmtDur(Math.round(lt.walk_min))}` : ''}`, `Fallback: last train from ${lt.station} at ${lt.time}${lt.walk_min != null ? ` (${fmtDur(Math.round(lt.walk_min))} walk)` : ''}`))}</span></p>` : '';
  const hp = pkg.home_plan || r.home_plan || null;
  if (hp && hp.mode === 'subway') {
    // unmatched or not worth sharing: home by the last train; the taxi is shown only as a reference
    const taxiRef = r.taxi_solo_won ?? r.fare_solo;
    const subLine = ((pkg.price && pkg.price.breakdown) || []).find((x) => /귀가 지하철|subway home/i.test(x.name || ''));
    return `${plan}
      <dl class="ride-figs confirm">
        <div><dt>${esc(tt('귀가 지하철', 'Subway home'))}</dt><dd class="num">${wonHTML(subLine ? subLine.package : null)}</dd></div>
        <div><dt>${esc(tt('역으로 출발', 'Leave for the station'))}</dt><dd class="num">${esc(hm(hp.leave_by))}</dd></div>
        <div><dt>${esc(tt('택시라면', 'By taxi'))}</dt><dd class="num">${wonHTML(taxiRef)}</dd></div>
      </dl>${r.needs_gender && !r.matched ? genderAskHTML('ride-g') : ''}`;
  }
  if (r.needs_gender && !r.matched) {
    return `${plan}
      <dl class="ride-figs confirm">
        <div><dt>${esc(tt('지금 요금', 'Now'))}</dt><dd class="num">${wonHTML(r.fare_each ?? r.fare_solo ?? r.taxi_solo_won)}</dd></div>
        <div><dt>${esc(t('detail.depart'))}</dt><dd class="num">${esc(hm(r.depart))}</dd></div>
        <div><dt>${esc(t('detail.meetAt'))}</dt><dd class="txt">${esc(r.end_alley || '—')}</dd></div>
      </dl>${genderAskHTML('ride-g')}${lastTrain}`;
  }
  const shared = r.matched && r.group_size > 1;
  if (!shared) return `${plan}${lastTrain}`; // 동승을 뺐다(12-19): 묶인 조가 없으면 귀가 계획과 막차 대안만
  const saved = typeof r.fare_solo === 'number' && typeof r.fare_each === 'number' ? r.fare_solo - r.fare_each : 0;
  const party = (getState().request && getState().request.party_size) || 1;
  const others = Math.max(0, (r.group_size || 1) - party);
  return `${plan}<div class="ride">
    <div class="ride-people" role="img" aria-label="${esc(en ? `${r.group_size} people: your party of ${party} and ${others} others` : `${r.group_size}명: 내 일행 ${party}명과 다른 구매자 ${others}명`)}">
      ${Array.from({ length: party }, (_, i) => `<span class="person me">${i === 0 ? esc(t('detail.me')) : esc(tt('일행', '+1'))}</span>`).join('')}
      ${Array.from({ length: others }, (_, i) => `<span class="person">${String.fromCharCode(65 + i)}</span>`).join('')}
    </div>
    <p class="ride-what">${esc([shared ? tt('예상 조 (모의 구매자 기준, 확정 아님)', 'Expected group (simulated buyers, not confirmed)') : null, r.gender_rule || r.vehicle, r.direction ? tt(`${r.direction} 방향`, `heading ${r.direction}`) : null].filter(Boolean).join(' · '))}</p>
    <p class="ride-when"><b class="num">${esc(hm(r.depart))}</b> ${esc(tt(`${r.end_alley || ''}에서 함께 출발`, `leave together from ${r.end_alley || ''}`))}${r.minutes ? ` · ${esc(tt(`약 ${fmtDur(Math.round(r.minutes))}`, `about ${fmtDur(Math.round(r.minutes))}`))}` : ''}</p>
    </div>
    <dl class="ride-figs confirm">
      <div><dt>${esc(t('pkg.solo'))}</dt><dd class="num">${typeof r.fare_solo === 'number' ? `<s>${esc(won(r.fare_solo))}</s>` : '<span class="dash">—</span>'}</dd></div>
      <div><dt>${esc(shared ? tt('동승 성사 시 1인', 'Each, if matched') : tt('일행끼리 1인', 'Your party, each'))}</dt><dd class="num accent">${wonHTML(r.fare_each)}</dd></div>
      <div><dt>${esc(tt('아끼는 돈', 'You save'))}</dt><dd class="num">${saved > 0 ? `${wonHTML(saved)} <small>${esc(pct(r.saving_rate ?? saved / r.fare_solo))}</small>` : '<span class="dash">—</span>'}</dd></div>
    </dl>
    ${lastTrain}
    ${matchChance(r) ? `<p class="note">${esc(matchChance(r))}${esc(tt('. 모의 구매자 기준 값이고 실제 성사율이 아니에요. 성사되지 않으면 막차 또는 혼자 타는 택시로 안내해요.', '. Based on simulated buyers, not an observed rate. If no group forms, we guide you to the last train or a solo taxi.'))}</p>` : ''}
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
  root.innerHTML = `<div class="card">${skeleton('list', 5)}</div>`;
  let pkg;
  try { pkg = await getPackage(id); } catch (err) { errorBlock(root, err, () => render(root, { params })); return; }
  if (!pkg) {
    root.innerHTML = `<div class="dt-missing"><header class="page-head"><div><h1>${esc(t('detail.notFound'))}</h1></div></header><div data-role="e"></div></div>`;
    emptyBlock(root.querySelector('[data-role="e"]'), tt('이 링크의 패키지는 끝났거나 바뀌었어요', 'This package has ended or changed'), `<a class="btn btn-primary btn-cta" href="#/start">${esc(t('pkg.goStart'))}</a>`, { mascot: true });
    return;
  }
  recordView(pkg);
  // 귀가 구간이 자체 계산(직선)이면 카카오 실제 경로로 올린다: 1.5초 안에 오면 바로 반영, 늦으면 그리고 난 뒤 다시 그린다
  const up = upgradeHome(pkg);
  if (up) {
    const quick = await Promise.race([up, new Promise((r) => setTimeout(() => r('late'), 1500))]);
    const apply = (np) => setState({ packages: (getState().packages || []).map((p) => (p.id === np.id ? np : p)) });
    if (quick && quick !== 'late') { apply(quick); pkg = quick; } else if (quick === 'late') {
      up.then((np) => { if (np && root.isConnected && window.scrollY < 80 && location.hash.includes(encodeURIComponent(np.id))) { apply(np); render(root, { params }); } else if (np) apply(np); });
    }
  }
  const base = pkg;
  pkg = withFaces(withHomePick(pkg, homePickOf(pkg))); // 고른 귀가(코스 시트·집까지 가는 방법 공용)대로 가격·집 도착, 고른 금액권 액면(#698)
  const stops = pkg.stops || [];
  const first = stops[0];
  const head = detailTitle(pkg);
  const modes = (pkg.legs || []).map((l) => l.mode);
  const hasFarHome = stops.some((s) => s.kind === 'home');
  const why = pkg.dispersion ? (getLang() === 'en' ? (pkg.dispersion.why_en || pkg.dispersion.why) : pkg.dispersion.why) : '';
  const price = pkg.price || {};
  const r = pkg.ride_home;
  const rideTitle = homePlan(pkg) && !(r && r.matched && r.group_size > 1) ? tt('귀가', 'Getting home') : t('detail.ride');
  // 맨 위 "N원 할인"과 같은 숫자(따로 산 값 - 결제가). 항목별 할인 합은 이용료를 빼기 전 값이라 달라 보인다.
  const disc = typeof price.list_total === 'number' && typeof price.package_total === 'number' ? Math.max(0, price.list_total - price.package_total) : ((price.breakdown || []).reduce((s, x) => s + Math.max(0, (Number(x.list) || 0) - (Number(x.package) || 0)), 0));
  const party = Math.max(1, Math.min(8, Number((getState().request || {}).party_size) || 1));
  const total = (Number(price.package_total) || 0) * (price.per_person === false ? 1 : party);
  const soldOut = !!pkg.sold_out_reason; // 매진이면 예약 단추를 막는다(#759, N04)
  const buyLabel = tt(`${people(party)} ${won(total)} 예약하기`, `Book for ${party} · ${won(total)}`);

  // A안: the route on a real map up top, the sheet below; one primary action ("N명 X원 예약하기").
  root.innerHTML = `
    <div class="scr scr-dt">
      <div class="stage stage-dt">
        <div class="stage-el" data-role="map" aria-label="${esc(tt('이 패키지 동선 지도', 'Map of this route'))}" aria-describedby="map-alt"></div>
      </div>
      <div class="panel">
        <span class="grab" aria-hidden="true"></span>
        <h1 class="panel-h" tabindex="-1">${esc(head.name)}</h1>
        ${first ? `<p class="dt-when">${head.where ? `${esc(head.where)} · ` : ''}<span class="num">${esc(`${dateLabel(first.depart || first.arrive)} ${spanText(pkg)}`)}</span></p>` : ''}
        <p class="sr-only" id="map-alt">${esc(tt('지도에 그린 동선은 아래 동선 목록에 같은 순서와 번호로 적혀 있어요.', 'The route on the map is listed below with the same numbers.'))}</p>
        <div class="dt-price" data-tour="detail-price">
          ${priceHTML({ list: price.list_total, pay: price.package_total, per: tt('1인 기준', 'per person'), big: true, save: true, cls: 'dt-pv' })}
        </div>
        ${soldOutHTML(pkg)}
        ${timeBarHTML(pkg)}
        <button type="button" class="btn btn-primary btn-cta btn-block dt-buy" data-role="buy"${soldOut ? ' disabled aria-disabled="true"' : ''}>${esc(soldOut ? tt('이 시간대는 예약할 수 없어요', 'Not bookable at this time') : buyLabel)}</button>
        ${reviseSlotHTML()}
        <section class="dt-sec" aria-labelledby="tl-h">
          <div class="dt-sec-h"><h2 id="tl-h">${esc(tt('동선', 'Route'))}</h2></div>
          <ol class="timeline" data-role="tl">${timelineHTML(pkg)}</ol>
          ${realNoteHTML(pkg)}
        </section>
        <section class="dt-sec ride-card" aria-labelledby="ride-h">
          <div class="dt-sec-h"><h2 id="ride-h">${esc(rideTitle)}</h2></div>
          <div data-role="ride">${rideHTML(pkg)}${homeModesHTML(pkg, { steps: false })}</div>
        </section>
        <div class="dt-folds">
          ${foldHTML('price', t('detail.price'), esc(tt(`따로 사면 ${won(price.list_total)} · ${won(disc)} 아껴요`, `Separately ${won(price.list_total)} · save ${won(disc)}`)),
            `${receiptHTML(price)}${voucherNoteHTML(pkg)}${tierLineHTML(price)}${fundBarHTML(price)}${offPeakHTML(pkg)}`)}
          ${pkg.dispersion && pkg.mode !== 'daily' ? foldHTML('lanes', t('detail.dispersion'), esc(tt('구매자끼리 시간 나누기', 'Buyers split the times')),
            `<p class="finding">${esc(tt('중간은 흩어지고, 끝은 모여요.', 'The middle spreads out, the end comes together.'))}</p><div data-role="lanes"></div>${why ? `<p class="why">${esc(why)}</p>` : ''}`) : ''}
          ${(pkg.explain || []).length ? foldHTML('why', t('detail.explain'), esc(tt(`근거 ${pkg.explain.length}가지`, `${pkg.explain.length} reasons`)),
            `<ul class="explain">${pkg.explain.map((x) => `<li><span>${esc(x)}</span></li>`).join('')}</ul>${(pkg.assumptions || []).length ? `<p class="caption">${esc(pkg.assumptions.join(' · '))}</p>` : ''}`) : ''}
          ${foldHTML('src', t('detail.sources'), esc(tt(`데이터셋 ${(pkg.data_sources || []).length}종`, `${(pkg.data_sources || []).length} datasets`)),
            `<ul class="ds-list" data-role="src">${(pkg.data_sources || []).map((d) => `<li><a class="ds-id" href="#/sources">${esc(d)}</a></li>`).join('') || '<li class="dash">—</li>'}</ul>`)}
        </div>
      </div>
    </div>
    <div class="buybar" data-role="buybar">
      <button type="button" class="btn btn-primary btn-cta" data-role="buy"${soldOut ? ' disabled aria-disabled="true"' : ''}>${esc(soldOut ? tt('이 시간대는 예약할 수 없어요', 'Not bookable at this time') : buyLabel)}</button>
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

  // booking: people and nickname, then the payment (views/book.js)
  root.querySelectorAll('[data-role="buy"]').forEach((b) => b.addEventListener('click', () => { if (!soldOut) location.hash = `#/book/${encodeURIComponent(pkg.id)}`; }));
  // AI에게 바꿔 달라고 하기(#641): 고친 코스의 주소로 바꿔 화면을 다시 그린다(스크롤 자리·바뀐 줄 표시는 revise.js 가 이어 준다)
  bindRevise(root, { pkg: () => base, apply: (pkgs, info) => { queueFlash(info.flash, window.scrollY); location.replace(`#/package/${encodeURIComponent(info.pkg.id)}`); } });
  // 집까지 가는 방법을 고르면 그 자리에서 가격·귀가·광고만 바꾼다(지도와 스크롤은 그대로)
  const refresh = () => {
    const v = withFaces(withHomePick(base, homePickOf(base)));
    const vp = v.price || {};
    const ride = root.querySelector('[data-role="ride"]');
    if (ride) ride.innerHTML = `${rideHTML(v)}${homeModesHTML(base, { steps: false })}`;
    const tl = root.querySelector('[data-role="tl"]');
    if (tl) tl.innerHTML = timelineHTML(v);
    const tb = root.querySelector('.timebar');
    if (tb) { const h = timeBarHTML(v); if (h) tb.outerHTML = h; }
    if (map && layer) drawDetailMap(map, layer, v);
    const dp = root.querySelector('.dt-price');
    if (dp) dp.innerHTML = priceHTML({ list: vp.list_total, pay: vp.package_total, per: tt('1인 기준', 'per person'), big: true, save: true, cls: 'dt-pv' });
    const tot = (Number(vp.package_total) || 0) * (vp.per_person === false ? 1 : party);
    if (!soldOut) root.querySelectorAll('[data-role="buy"]').forEach((x) => { x.textContent = tt(`${people(party)} ${won(tot)} 예약하기`, `Book for ${party} · ${won(tot)}`); });
    const fold = root.querySelector('[data-fold="price"] .fold-body');
    if (fold) fold.innerHTML = `${receiptHTML(vp)}${voucherNoteHTML(v)}${tierLineHTML(vp)}${fundBarHTML(vp)}${offPeakHTML(v)}`;
    const sub = root.querySelector('[data-fold="price"] .row-sub');
    if (sub) sub.textContent = tt(`따로 사면 ${won(vp.list_total)} · ${won(Math.max(0, vp.list_total - vp.package_total))} 아껴요`, `Separately ${won(vp.list_total)} · save ${won(Math.max(0, vp.list_total - vp.package_total))}`);
  };
  bindHomeModes(root.querySelector('[data-role="ride"]'), base, () => {
    refresh();
    root.querySelector('.hm [aria-checked="true"]')?.focus({ preventScroll: true });
  });
  // 금액권 액면을 바꾸면 그 자리에서 합계·할인·버튼 금액을 다시 센다(서버 apply_faces 와 같은 계산, 예약 때 같은 값을 보낸다)
  root.addEventListener('change', (e) => {
    const sel = e.target.closest && e.target.closest('select[data-voucher]');
    if (!sel) return;
    setFace(base, Number(sel.dataset.voucher), Number(sel.value));
    refresh();
    root.querySelector(`select[data-voucher="${sel.dataset.voucher}"]`)?.focus({ preventScroll: true });
  });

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

  // map: the same drawing as the package list (real walking lines, numbered stops, time labels)
  const map = stageMap(root.querySelector('[data-role="map"]'), { zoom: 15 });
  const layer = map ? window.L.layerGroup().addTo(map) : null;
  if (map) drawDetailMap(map, layer, pkg);
  // enrich: dataset names next to the IDs (non-blocking, cached)
  api.get('/api/sources').then((src) => {
    const names = datasetNames(src);
    const el = root.querySelector('[data-role="src"]');
    if (el && (pkg.data_sources || []).length) {
      el.innerHTML = pkg.data_sources.map((d) => `<li><a class="ds-id" href="#/sources">${esc(d)}</a><span>${esc(names.get(d) || '')}</span></li>`).join('');
    }
  }).catch(() => {});

  return () => {
    disposeRevise();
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
