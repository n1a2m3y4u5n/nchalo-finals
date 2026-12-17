// The product's own element: "중간은 흩어지고 끝은 모인다" (N차로 = N lanes).
// Buyers of one package leave the same venue, take different orders through the middle stops at
// staggered times, merge back at the ride-home group's alley and go home together.
// Drawn from the engine's real slot plan (dispersion.plan.slots: order, start offset, buyers) when it
// exists; otherwise from the slot rule, marked as an example.
import { getLang, tt } from './i18n.js';
import { esc, hm, won, people } from './format.js';

const LETTERS = 'ABCDEFGH';
const split = (s) => String(s || '').split(/→|->|>/).map((x) => x.trim()).filter(Boolean);

function permutations(arr) {
  if (arr.length <= 1) return [arr.slice()];
  const out = [];
  arr.forEach((x, i) => {
    const rest = arr.slice(0, i).concat(arr.slice(i + 1));
    for (const p of permutations(rest)) out.push([x, ...p]);
  });
  return out;
}

/** Normalise a package (or a hand-written example) into the lanes model. */
export function laneModel(pkg, { maxLanes = 4 } = {}) {
  const stops = pkg.stops || [];
  const out = stops.filter((s) => s.kind !== 'home');
  if (out.length < 2) return null;
  const d = pkg.dispersion || {};
  const mine = split(d.slot);
  const myOrder = mine.length ? mine : LETTERS.slice(0, Math.max(1, out.length - 1)).split('');
  // names per letter
  const names = { ...(d.letters || {}) };
  if (!Object.keys(names).length) {
    out.slice(1).forEach((s, i) => { if (myOrder[i]) names[myOrder[i]] = s.name; });
  }
  const offset = Number.isFinite(d.start_offset_min) ? d.start_offset_min : 0;
  let lanes;
  let real = false;
  const plan = d.plan;
  if (plan && Array.isArray(plan.slots) && plan.slots.length) {
    real = true;
    const key = (o, off) => `${o.join('')}|${off}`;
    const myKey = key(myOrder, offset);
    const all = plan.slots.map((s) => ({ order: split(s.slot), offset: Number(s.start_offset_min) || 0, buyers: Number(s.buyers) || 0 }))
      .map((l) => ({ ...l, me: key(l.order, l.offset) === myKey }));
    if (!all.some((l) => l.me)) all.push({ order: myOrder, offset, buyers: null, me: true });
    const others = all.filter((l) => !l.me).sort((a, b) => b.buyers - a.buyers).slice(0, maxLanes - 1);
    lanes = [...others, all.find((l) => l.me)].sort((a, b) => a.offset - b.offset || a.order.join('').localeCompare(b.order.join('')));
  } else {
    const step = pkg.mode === 'running' ? 5 : 15;
    const perms = permutations(myOrder).filter((p) => p.join('') !== myOrder.join(''));
    lanes = [
      { order: myOrder, offset, buyers: null, me: true },
      { order: perms[0] || myOrder, offset: offset + step, buyers: null, me: false },
      { order: perms[1] || perms[0] || myOrder, offset: Math.max(0, offset - step), buyers: null, me: false },
    ].sort((a, b) => a.offset - b.offset);
  }
  const ride = pkg.ride_home || null;
  const home = stops.find((s) => s.kind === 'home');
  return {
    start: out[0],
    departAt: out[0].depart,
    lanes,
    names,
    meet: d.end_alley || (ride && ride.end_alley) || out[out.length - 1].name,
    meetAt: d.end_time || (ride && ride.depart) || out[out.length - 1].depart,
    home: home ? home.name : null,
    ride,
    plan: plan || null,
    real,
    unit: getLang() === 'en' ? ' min' : '분',
  };
}

/**
 * Vertical lanes diagram sized to `width` px (text stays at true size on a phone).
 * Trunk on the left (venue → meet → home), lanes fan out to the right through the middle stops.
 */
export function lanesSVG(m, width = 340, { animate = false, callouts = false } = {}) {
  const W = Math.max(280, Math.min(560, Math.round(width)));
  const en = getLang() === 'en';
  const n = m.lanes.length;
  const k = Math.max(...m.lanes.map((l) => l.order.length), 1);
  const tx = 22; // trunk x
  const hubY = 22;
  const splitY = 46;
  const labY = 88;
  const row0 = 128;
  const rowGap = 46;
  const lastRow = row0 + rowGap * (k - 1);
  const joinY = lastRow + 46;
  const meetY = joinY + 24;
  const homeY = meetY + 58;
  const H = homeY + 22;
  const x1 = 92;
  const gut = callouts ? 30 : 0; // right gutter for the numbered callouts
  const x2 = W - 52 - gut;
  const xs = n === 1 ? [(x1 + x2) / 2] : Array.from({ length: n }, (_, i) => x1 + ((x2 - x1) * i) / (n - 1));
  const maxB = Math.max(1, ...m.lanes.map((l) => l.buyers || 0));
  const r = 12;

  let back = '';
  let front = '';
  m.lanes.forEach((lane, i) => {
    const x = xs[i];
    const wgt = lane.me ? 4 : (lane.buyers ? 1.6 + (lane.buyers / maxB) * 2.2 : 2);
    const d = `M${tx},${splitY} C${tx},${splitY + 26} ${x},${splitY + 6} ${x},${splitY + 36} L${x},${lastRow + 6} C${x},${lastRow + 36} ${tx},${joinY - 20} ${tx},${joinY}`;
    const path = `<path class="ln${lane.me ? ' me' : ''}${animate ? ' draw' : ''}" d="${d}" pathLength="1" style="stroke-width:${wgt.toFixed(2)};--i:${i}"/>`;
    const sub = [lane.me ? (en ? 'You' : '나') : null, lane.buyers != null ? (en ? `${lane.buyers} ppl` : `${lane.buyers}명`) : null].filter(Boolean).join(' · ');
    const lab = `<text class="ln-lab${lane.me ? ' me' : ''}" x="${x + 9}" y="${labY}">+${lane.offset}${esc(m.unit)}</text>`
      + (sub ? `<text class="ln-sub${lane.me ? ' me' : ''}" x="${x + 9}" y="${labY + 15}">${esc(sub)}</text>` : '');
    const nodes = lane.order.map((letter, j) => {
      const y = row0 + rowGap * j;
      return `<circle class="nd${lane.me ? ' me' : ''}" cx="${x}" cy="${y}" r="${r}"/><text class="nd-t${lane.me ? ' me' : ''}" x="${x}" y="${y}">${esc(letter)}</text>`;
    }).join('');
    if (lane.me) front += path + nodes + lab; else back += path + nodes + lab;
  });

  const ride = m.ride;
  const shared = ride && ride.matched && ride.group_size > 1;
  const trunkTop = `<path class="trunk-in" d="M${tx},${hubY} L${tx},${splitY}"/>`;
  const trunkMid = `<path class="trunk-in" d="M${tx},${joinY} L${tx},${meetY}"/>`;
  const trunkHome = `<path class="trunk${shared ? '' : ' solo'}" d="M${tx},${meetY} L${tx},${homeY}"/>`;
  const hub = `<circle class="hub" cx="${tx}" cy="${hubY}" r="7"/>
    <text class="tk-lab" x="${tx + 16}" y="${hubY + 1}"><tspan class="b">${esc(m.start.name)}</tspan><tspan class="num" dx="6">${esc(hm(m.departAt))}~</tspan></text>`;
  const meet = `<circle class="meet" cx="${tx}" cy="${meetY}" r="9"/>
    <text class="tk-lab" x="${tx + 18}" y="${meetY + 1}"><tspan class="b">${esc(m.meet)}</tspan><tspan class="num" dx="6">${esc(hm(m.meetAt))} ${esc(en ? 'meet' : '모임')}</tspan></text>`;
  const homeLab = shared
    ? (en ? `${ride.group_size} share a taxi · ${won(ride.fare_each)} each` : `${ride.group_size}인 동승 택시 · 1인 ${won(ride.fare_each)}`)
    : (ride && ride.home_plan && ride.home_plan.mode === 'subway' && ride.home_plan.last_train
      ? (en ? `last train ${ride.home_plan.last_train} from ${ride.home_plan.station}` : `${ride.home_plan.station}역 막차 ${ride.home_plan.last_train}`)
      : (en ? 'Home' : '귀가'));
  const homeName = m.home || (en ? 'Home' : '집');
  const homeSub = homeLab && homeLab.toLowerCase() !== String(homeName).toLowerCase() ? homeLab : '';   // "Home Home" 중복 방지
  const homeNode = `<rect class="home" x="${tx - 7}" y="${homeY - 7}" width="14" height="14" rx="3"/>
    <text class="tk-lab" x="${tx + 18}" y="${homeY + 1}"><tspan class="b">${esc(homeName)}</tspan>${homeSub ? `<tspan dx="6">${esc(homeSub)}</tspan>` : ''}</text>`;

  const aria = en
    ? `${n} slots leave ${m.start.name}, take different orders through the stops and meet at ${m.meet} at ${hm(m.meetAt)}`
    : `${n}개 슬롯이 ${m.start.name}에서 출발해 서로 다른 순서로 돌고 ${hm(m.meetAt)} ${m.meet}에서 모여요`;
  // numbered callouts in the right gutter: 1 where the lanes spread, 2 at the alley stops, 3 where everyone meets and rides home
  let co = '';
  const coY = [splitY + 22, (row0 + lastRow) / 2, (meetY + homeY) / 2];
  if (callouts) {
    const cx = W - 13;
    co = coY.map((y, i) => {
      const from = i === 2 ? tx + 14 : x2 + 16;
      return `<g class="co"><path class="co-l" d="M${from},${y} L${cx - 13},${y}"/><circle class="co-c" cx="${cx}" cy="${y}" r="10"/><text class="co-t" x="${cx}" y="${y}">${i + 1}</text></g>`;
    }).join('');
  }
  const svg = `<svg class="lanes${animate ? ' animate' : ''}" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(aria)}">
    ${trunkTop}${trunkMid}${back}${front}${trunkHome}${hub}${meet}${homeNode}${co}</svg>`;
  return callouts ? { svg, co: coY.map((y) => y / H) } : svg;
}

/** Full block: diagram + letter key + the plan's numbers. */
export function lanesHTML(pkg, width = 340, { animate = false, callouts = false } = {}) {
  const m = laneModel(pkg);
  if (!m) return '';
  const en = getLang() === 'en';
  const key = Object.entries(m.names).sort(([a], [b]) => a.localeCompare(b))
    .map(([l, name]) => `<li><span class="lk">${esc(l)}</span>${esc(name)}</li>`).join('');
  const p = m.plan;
  const stats = p ? `<dl class="lane-stats">
      <div><dt>${esc(tt('같은 패키지 구매자', 'Buyers of this package'))}</dt><dd class="num">${esc(people(p.n_buyers))}</dd></div>
      <div><dt>${esc(tt('가게별 15분 최대 인원', 'Peak per stop, 15 min'))}</dt><dd class="num">${p.peak_after < p.peak_before ? `${esc(people(p.peak_before))} → <b>${esc(people(p.peak_after))}</b>` : esc(people(p.peak_after))}</dd></div>
      <div><dt>${esc(tt('귀가 그룹 성사', 'Ride groups formed'))}</dt><dd class="num">${Math.round((p.match_rate || 0) * 100)}%</dd></div>
    </dl>` : '';
  const note = m.real
    ? tt('굵은 파란 선이 내 슬롯이에요. 회색 선은 같은 패키지의 다른 구매자 슬롯이고, 굵기는 배정 인원이에요. 시뮬레이션 값이에요.', 'The thick blue lane is your slot. Grey lanes are other buyers of this package; thickness is how many were assigned. Simulated.')
    : tt('굵은 파란 선이 내 슬롯이에요. 회색 선은 다른 구매자가 배정되는 방식을 보여 주는 예시예요.', 'The thick blue lane is your slot. Grey lanes show how other buyers are assigned (example).');
  const drawn = lanesSVG(m, width, { animate, callouts });
  const svg = callouts ? drawn.svg : drawn;
  return `<div class="lanes-wrap"${callouts ? ` data-co="${drawn.co.map((f) => f.toFixed(4)).join(',')}"` : ''}>${svg}</div>
    <ul class="lane-key">${key}</ul>
    ${stats}
    <p class="note">${esc(note)}</p>`;
}
